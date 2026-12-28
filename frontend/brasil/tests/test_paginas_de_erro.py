"""Página de erro do Dash Brasil: em português, com o visual do app e um caminho de volta. O encaminhador continua
respondendo JSON, e o Crisis, fora de /brasil, não muda."""
import pytest


@pytest.mark.parametrize("papel, url", [("gestor_abrigo", "/brasil/admin"), ("org", "/brasil/regional"), ("volunteer", "/brasil/ong/nova")])
def test_sem_permissao_mostra_a_pagina_do_app_em_portugues(front, logar, papel, url):
    cli, _ = front
    logar(cli, papel)
    r = cli.get(url)
    html = r.get_data(as_text=True)
    assert r.status_code == 403
    assert "Seu perfil não abre esta página" in html and "Forbidden" not in html
    assert "brasil.css" in html and 'class="topo"' in html  # o cabeçalho e o visual do app
    assert 'href="/brasil/">Voltar ao início</a>' in html


@pytest.mark.parametrize("url", ["/brasil/abrigo/77/estoque", "/brasil/nao-existe"])
def test_o_que_nao_existe_ou_nao_e_da_conta_da_pagina_nao_encontrada(front, logar, url):
    cli, _ = front
    logar(cli, "gestor_abrigo", uid=9)
    r = cli.get(url)
    html = r.get_data(as_text=True)
    assert r.status_code == 404
    assert "Página não encontrada" in html and "Not Found" not in html and "Voltar ao início" in html


def test_a_recusa_da_api_nao_diz_se_a_campanha_existe(front, logar):
    """De outra ONG (403 da API) e inexistente (404) dão a mesma página."""
    cli, api = front
    logar(cli, "org", uid=3)
    paginas = []
    for resposta in ((403, {"detail": "Esta campanha é de outra ONG"}), (404, {"detail": "Campanha não encontrada"})):
        api.respostas[("GET", "/campanhas/5")] = resposta
        paginas.append(cli.get("/brasil/ong/campanhas/5"))
    assert [r.status_code for r in paginas] == [404, 404]
    assert paginas[0].get_data() == paginas[1].get_data()


# cada página que carrega uma coisa pelo id
PELO_ID = [("gestor_abrigo", "/brasil/abrigo/4/pessoas"), ("gestor_abrigo", "/brasil/abrigo/4/estoque"),
           ("gestor_abrigo", "/brasil/abrigo/4/editar"), ("org", "/brasil/ong/campanhas/5"), ("admin", "/brasil/centros/8/estoque")]


@pytest.mark.parametrize("papel, url", PELO_ID)
def test_api_fora_do_ar_pede_para_tentar_de_novo(front, logar, papel, url):
    """Nunca "não encontrada": o gestor leria que o abrigo não é dele."""
    cli, api = front
    logar(cli, papel, uid=9)
    api.respostas[("GET", "/")] = (503, {"detail": "falhou"})
    r = cli.get(url)
    html = r.get_data(as_text=True)
    assert r.status_code == 502 and "Serviço indisponível no momento" in html and "Bad Gateway" not in html


@pytest.mark.parametrize("papel, url", PELO_ID)
def test_identidade_recusada_pela_api_leva_a_entrar_de_novo(front, logar, papel, url):
    cli, api = front
    logar(cli, papel, uid=9)
    api.respostas[("GET", "/")] = (401, {"detail": "Identidade inválida"})
    r = cli.get(url)
    assert r.status_code == 401 and 'href="/brasil/entrar">Entrar de novo</a>' in r.get_data(as_text=True)


def test_erro_inesperado_tambem_tem_o_visual_do_app(front, logar):
    cli, api = front
    logar(cli, "volunteer")
    cli.application.config["PROPAGATE_EXCEPTIONS"] = False
    try:
        api.respostas[("GET", "/")] = (200, None)  # resposta que a página não espera
        r = cli.get("/brasil/perfil")
    finally:
        cli.application.config["PROPAGATE_EXCEPTIONS"] = None
    html = r.get_data(as_text=True)
    assert r.status_code == 500 and "Algo deu errado" in html and "Internal Server Error" not in html


def test_sem_sessao_a_pagina_de_erro_nao_oferece_sair(front):
    cli, _ = front
    html = cli.get("/brasil/nao-existe").get_data(as_text=True)
    assert "Página não encontrada" in html and 'href="/brasil/sair"' not in html


def test_encaminhador_continua_respondendo_json(front, logar):
    cli, _ = front
    logar(cli, "gestor_abrigo")
    r = cli.post("/brasil/acao/apagar_tudo", json={})
    assert r.status_code == 403 and r.get_json() == {"detail": "Seu perfil não pode fazer isto"}


def test_erro_fora_do_brasil_nao_muda(front):
    cli, _ = front
    r = cli.get("/nao-existe")
    assert r.status_code == 404 and "Página não encontrada" not in r.get_data(as_text=True)
