"""Gestor Regional no frontend: cadastro, espera como pendente e confirmação pelo admin (ADR 0010);
painel e municípios cobertos (ADR 0011)."""
import re

import pytest

URL_MAPA = 'href="/brasil/mapa"'
REGIONAL = {"id": 21, "role": "gestor_regional", "name": "Regional Fictícia", "email": "r@teste.brasil"}


def test_cadastro_de_regional_envia_o_orgao_entra_e_vai_para_a_tela_do_regional(front):
    cli, api = front
    html = cli.get("/brasil/entrar").get_data(as_text=True)
    assert "Sou da Defesa Civil" in html and "/brasil/cadastro/regional" in html
    assert 'name="orgao"' in cli.get("/brasil/cadastro/regional").get_data(as_text=True)
    api.respostas[("POST", "/cadastro/regional")] = (200, REGIONAL)
    r = cli.post("/brasil/cadastro/regional", data={"nome": "Regional Fictícia", "email": "r@teste.brasil", "telefone": "",
                                                    "orgao": "Defesa Civil Fictícia", "senha": "senha-forte-1"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/regional")
    assert api.chamadas[-1][:2] == ("POST", "/cadastro/regional")
    assert api.chamadas[-1][3] == {"name": "Regional Fictícia", "email": "r@teste.brasil", "phone": None,
                                   "orgao": "Defesa Civil Fictícia", "senha": "senha-forte-1"}
    with cli.session_transaction() as s:
        assert s["br_user_id"] == 21 and s["br_role"] == "gestor_regional"


def test_cadastro_de_regional_sem_orgao_nao_chega_a_api(front):
    cli, api = front
    html = cli.post("/brasil/cadastro/regional", data={"nome": "Regional", "email": "r@teste.brasil", "orgao": "",
                                                       "senha": "senha-forte-1"}).get_data(as_text=True)
    assert "Informe o órgão" in html and api.chamadas == []


def test_regional_pendente_ve_so_o_proprio_status(front, logar):
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "pendente", "orgao": "Defesa Civil Fictícia"})
    html = cli.get("/brasil/regional").get_data(as_text=True)
    assert "Cadastro em análise" in html and "Defesa Civil Fictícia" in html
    assert [c[1] for c in api.chamadas] == ["/regional/eu"]  # nada além do próprio status
    assert 'id="mapa' not in html and URL_MAPA not in html
    assert 'class="status-legenda"' not in html  # nem a legenda do mapa de crises


def test_regional_confirmado_ve_o_mapa_de_crises_so_para_ler(front, logar):
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "confirmado", "orgao": "Defesa Civil Fictícia"})
    api.respostas[("GET", "/regional/painel")] = (200, {"municipios": [], "abrigos": []})
    assert URL_MAPA in cli.get("/brasil/regional").get_data(as_text=True)  # o menu passa a ter o Mapa
    assert cli.get("/brasil/mapa").status_code == 200
    api.respostas[("GET", "/crises")] = (200, [])
    assert cli.post("/brasil/acao/crises", json={}).status_code == 200
    assert cli.get("/brasil/previsoes").status_code == 403


def test_regional_pendente_nao_ve_o_mapa_nem_as_previsoes(front, logar):
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "pendente", "orgao": "Defesa Civil Fictícia"})
    r = cli.get("/brasil/mapa")
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/regional")
    assert cli.get("/brasil/previsoes").status_code == 403
    assert [c[1] for c in api.chamadas] == ["/regional/eu"]  # não buscou crises
    assert cli.get("/brasil/").headers["Location"].endswith("/brasil/regional")


COMPARTILHADAS = {  # o que o Regional alcança junto com o gestor de abrigo (estoque, recebimento) ou com o admin (centros)
    "grupos_itens": ("GET", "/itens/grupos"), "criar_item": ("POST", "/itens"),
    "estoque_abrigo": ("GET", "/abrigos/{abrigo_id}/estoque"),
    "contar_item": ("PUT", "/abrigos/{abrigo_id}/estoque/{item_id}/contagem"),
    "marcar_item": ("PUT", "/abrigos/{abrigo_id}/estoque/{item_id}/status"),
    "pedir_item": ("PUT", "/abrigos/{abrigo_id}/estoque/{item_id}/pedido"),
    "usar_item": ("PUT", "/abrigos/{abrigo_id}/estoque/{item_id}/uso"),
    "cancelar_pedido_item": ("DELETE", "/abrigos/{abrigo_id}/estoque/{item_id}/pedido"),
    "pedido_receber": ("POST", "/abrigos/{abrigo_id}/pedidos/{pedido_id}/receber"),
    "criar_centro": ("POST", "/centros"), "editar_centro": ("PUT", "/centros/{centro_id}"),
    "municipio_centro": ("GET", "/centros/municipio")}


def test_acoes_do_regional_na_politica():
    """Tudo que o navegador do Regional alcança; as escritas são as da cobertura (ADR 0011), as dos pedidos (ADR 0012),
    o estoque e os centros (ADR 0013)."""
    from brasil.encaminhador import POLITICA
    do_regional = {n: (r.metodo, r.caminho) for n, r in POLITICA.items() if "gestor_regional" in r.papeis}
    assert do_regional == {"crises": ("GET", "/crises"), "meu_status_regional": ("GET", "/regional/eu"),
                           "mapa_regional": ("GET", "/regional/mapa"), "buscar_municipios": ("GET", "/municipios"),
                           "salvar_municipios": ("PUT", "/regional/municipios"),
                           "assumir_abrigo": ("POST", "/regional/abrigos/{abrigo_id}/assumir"),
                           "verificar_abrigo": ("POST", "/regional/abrigos/{abrigo_id}/verificar"),
                           "pedidos_regional": ("GET", "/regional/pedidos"),
                           "pedido_enviar": ("POST", "/regional/pedidos/{pedido_id}/enviar"),
                           "pedido_escalar": ("POST", "/regional/pedidos/{pedido_id}/escalar"),
                           "pedido_cancelar": ("POST", "/regional/pedidos/{pedido_id}/cancelar"),
                           "necessidades_regional": ("GET", "/regional/necessidades"),
                           "envios_regional": ("GET", "/regional/envios"),
                           "regional_contar": ("PUT", "/regional/abrigos/{abrigo_id}/estoque/{item_id}/contagem"),
                           "regional_pedir": ("PUT", "/regional/abrigos/{abrigo_id}/estoque/{item_id}/pedido"),
                           "buscar_pessoas_regional": ("POST", "/regional/busca"),
                           "painel_regional": ("GET", "/regional/painel"), **COMPARTILHADAS}
    for nome in do_regional.keys() - {"crises"} - COMPARTILHADAS.keys():
        assert POLITICA[nome].papeis == ("gestor_regional",), nome
    for nome in COMPARTILHADAS:
        assert set(POLITICA[nome].papeis) - {"gestor_abrigo"} == {"gestor_regional", "admin"}, nome


PAINEL = {"municipios": [{"id": 4314902, "nome": "Porto Alegre", "uf": "RS"}],
          "abrigos": [{"id": 5, "nome": "Ginásio Fictício", "lat": -30.03, "lon": -51.21, "municipio": "Porto Alegre",
                       "uf": "RS", "capacidade": 60, "presentes": 5, "verificado": False, "sensivel": False, "ativo": True,
                       "necessidades": [], "sobras": [], "visao": {"motivo": "cobertura"}}]}


def embutido(html: str, id_: str):
    """O JSON que a página entrega ao regional.js."""
    import json
    import re
    return json.loads(re.search(rf'<script id="{id_}" type="application/json">(.*?)</script>', html, re.S).group(1))


def confirmado(cli, api, logar):
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "confirmado", "orgao": "Defesa Civil Fictícia"})


def test_regional_confirmado_ve_o_painel_com_os_abrigos(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", "/regional/painel")] = (200, PAINEL)
    html = cli.get("/brasil/regional").get_data(as_text=True)
    assert "Cadastro em análise" not in html and embutido(html, "br-painel") == PAINEL
    assert 'id="mapa-regional"' in html and "/brasil/regional/municipios" in html
    assert [c[1] for c in api.chamadas] == ["/regional/eu", "/regional/painel"]


VAZIOS = {"area", "base", "br", "col", "hr", "img", "input", "link", "meta", "source", "wbr"}


def elementos(html: str):
    """Cada elemento da página como (tag, atributos, texto, atributos dos ancestrais), para olhar o que o leitor de tela anuncia."""
    from html.parser import HTMLParser

    class Lista(HTMLParser):
        def __init__(self):
            super().__init__()
            self.pilha, self.achados = [], []

        def handle_starttag(self, tag, attrs):
            item = {"tag": tag, "attrs": dict(attrs), "texto": "", "ancestrais": [i["attrs"] for i in self.pilha]}
            self.achados.append(item)
            if tag not in VAZIOS:
                self.pilha.append(item)

        def handle_endtag(self, tag):
            if self.pilha and self.pilha[-1]["tag"] == tag:
                self.pilha.pop()

        def handle_data(self, dado):
            for item in self.pilha:
                item["texto"] += dado

    lista = Lista()
    lista.feed(html)
    return lista.achados


def painel_html(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", "/regional/painel")] = (200, PAINEL)
    return elementos(cli.get("/brasil/regional").get_data(as_text=True))


def por_id(achados, id_):
    encontrados = [e for e in achados if e["attrs"].get("id") == id_]
    assert len(encontrados) == 1, f"esperava um elemento com id={id_!r} na página, achei {len(encontrados)}"
    return encontrados[0]


def test_painel_mostra_ha_quanto_tempo_atualizou_sem_anunciar_a_cada_minuto(front, logar):
    texto = por_id(painel_html(front, logar), "atualizado")
    assert "Atualizado" in texto["texto"]
    for atributos in [texto["attrs"], *texto["ancestrais"]]:
        assert "aria-live" not in atributos and atributos.get("role") not in {"status", "alert", "log"}


def test_painel_anuncia_quando_nao_deu_para_atualizar(front, logar):
    aviso = por_id(painel_html(front, logar), "atualizacao-aviso")
    assert aviso["attrs"].get("role") in {"status", "alert"} or aviso["attrs"].get("aria-live") in {"polite", "assertive"}


def test_painel_tem_o_botao_atualizar(front, logar):
    botoes = [e for e in painel_html(front, logar) if e["tag"] == "button" and e["texto"].strip() == "Atualizar"]
    assert [b["attrs"].get("type") for b in botoes] == ["button"]


def test_painel_que_nao_carrega_avisa(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", "/regional/painel")] = (502, {"detail": "fora"})
    html = cli.get("/brasil/regional").get_data(as_text=True)
    assert "Não foi possível carregar seus abrigos agora" in html


def test_tela_de_municipios_traz_a_cobertura_atual(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", "/regional/municipios")] = (200, PAINEL["municipios"])
    html = cli.get("/brasil/regional/municipios").get_data(as_text=True)
    assert embutido(html, "br-cobertura") == PAINEL["municipios"]
    assert "iniciarMunicipios" in html and "regional.js" in html


def test_municipios_do_pendente_volta_ao_status(front, logar):
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "pendente", "orgao": "Defesa Civil Fictícia"})
    r = cli.get("/brasil/regional/municipios")
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/regional")
    assert [c[1] for c in api.chamadas] == ["/regional/eu"]


@pytest.mark.parametrize("papel", ["volunteer", "org", "admin", "gestor_abrigo"])
def test_municipios_so_para_o_regional(front, logar, papel):
    cli, _ = front
    logar(cli, papel)
    assert cli.get("/brasil/regional/municipios").status_code == 403


def test_verificar_abrigo_passa_pelo_encaminhador_com_a_identidade_da_sessao(front, logar):
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("POST", "/regional/abrigos/5/verificar")] = (200, PAINEL["abrigos"][0])
    r = cli.post("/brasil/acao/verificar_abrigo", json={"p": {"abrigo_id": 5}})
    assert r.status_code == 200 and api.chamadas[-1][:3] == ("POST", "/regional/abrigos/5/verificar", 21)
    logar(cli, "gestor_abrigo", uid=3)
    assert cli.post("/brasil/acao/verificar_abrigo", json={"p": {"abrigo_id": 5}}).status_code == 403


@pytest.mark.parametrize("papel", ["volunteer", "org", "admin", "gestor_abrigo"])
def test_tela_do_regional_so_para_o_regional(front, logar, papel):
    cli, _ = front
    assert cli.get("/brasil/regional").headers["Location"].endswith("/brasil/entrar")
    logar(cli, papel)
    assert cli.get("/brasil/regional").status_code == 403


def test_login_de_teste_do_regional_vai_para_a_tela_do_regional(front, monkeypatch):
    monkeypatch.setenv("BRASIL_DEV_LOGIN", "1")
    cli, api = front
    html = cli.get("/brasil/entrar").get_data(as_text=True)
    for perfil in ("regional", "regional2", "regional_pendente"):
        assert f"/brasil/dev-login/{perfil}\"" in html, perfil
    api.respostas[("POST", "/dev/usuario/regional_pendente")] = (200, REGIONAL)
    r = cli.get("/brasil/dev-login/regional_pendente")
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/regional")


def test_quem_confirma_regional_e_o_mesmo_na_politica_e_na_api():
    """A regra mora em acesso.QUEM_CONFIRMA_REGIONAL; a POLITICA não pode divergir dela (ADR 0010)."""
    from brasil.encaminhador import POLITICA
    from middleware.brasil.acesso import QUEM_CONFIRMA_REGIONAL
    for nome in ("regionais_pendentes", "confirmar_regional"):
        assert POLITICA[nome].papeis == QUEM_CONFIRMA_REGIONAL, nome
    assert (POLITICA["confirmar_regional"].metodo, POLITICA["confirmar_regional"].caminho) == (
        "POST", "/admin/regionais/{uid}/confirmar")
    assert POLITICA["meu_status_regional"] == ("GET", "/regional/eu", ("gestor_regional",), 30)


def test_quem_gere_centros_e_o_mesmo_na_politica_e_na_api():
    """A regra mora em acesso.GEREM_CENTROS; o encaminhador não pode divergir dela (ADR 0013)."""
    from brasil import encaminhador
    from middleware.brasil import acesso
    assert encaminhador.GEREM_CENTROS == acesso.GEREM_CENTROS


def test_acoes_de_quem_confirma_regional_na_politica():
    """O que o navegador do admin alcança em /admin/regionais e /admin/sensiveis (ADR 0010, 0011): exatamente estas seis,
    todas só para quem confirma Regional."""
    from brasil.encaminhador import POLITICA
    from middleware.brasil.acesso import QUEM_CONFIRMA_REGIONAL
    sobre_regionais = {n: (r.metodo, r.caminho, r.papeis) for n, r in POLITICA.items()
                       if r.caminho.startswith(("/admin/regionais", "/admin/sensiveis"))}
    assert sobre_regionais == {
        "regionais_pendentes": ("GET", "/admin/regionais", QUEM_CONFIRMA_REGIONAL),
        "confirmar_regional": ("POST", "/admin/regionais/{uid}/confirmar", QUEM_CONFIRMA_REGIONAL),
        "sensiveis_pendentes": ("GET", "/admin/sensiveis", QUEM_CONFIRMA_REGIONAL),
        "aprovar_sensivel": ("POST", "/admin/sensiveis/{regional_id}/{abrigo_id}/aprovar", QUEM_CONFIRMA_REGIONAL),
        "revogar_sensivel": ("POST", "/admin/sensiveis/{regional_id}/{abrigo_id}/revogar", QUEM_CONFIRMA_REGIONAL),
        "conferir_sensivel": ("POST", "/admin/sensiveis/{regional_id}/{abrigo_id}/conferir", QUEM_CONFIRMA_REGIONAL)}


def test_admin_carrega_a_fila_de_regionais_pela_politica(front, logar):
    cli, api = front
    logar(cli, "admin", uid=1)
    html = cli.get("/brasil/admin").get_data(as_text=True)
    assert 'acao("regionais_pendentes")' in html and 'acao("confirmar_regional"' in html
    api.respostas[("POST", "/admin/regionais/21/confirmar")] = (200, {"id": 21, "status": "confirmado"})
    r = cli.post("/brasil/acao/confirmar_regional", json={"p": {"uid": 21}})
    assert r.status_code == 200 and api.chamadas[-1][:3] == ("POST", "/admin/regionais/21/confirmar", 1)


def test_entrar_com_outra_conta_limpa_o_mapa_do_regional(front, logar):
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "confirmado", "orgao": "Defesa Civil Fictícia"})
    cli.get("/brasil/regional")
    api.respostas[("POST", "/cadastro/regional")] = (200, {**REGIONAL, "id": 22})
    cli.post("/brasil/cadastro/regional", data={"nome": "Outra Regional", "email": "o@teste.brasil", "orgao": "Defesa Civil",
                                                "senha": "senha-forte-1"})
    with cli.session_transaction() as s:
        assert s["br_user_id"] == 22 and "br_regional_confirmado" not in s


def test_limite_de_municipios_e_o_mesmo_na_tela_e_na_api():
    import re
    from pathlib import Path
    from middleware.brasil.cobertura import MUNICIPIOS_POR_REGIONAL
    js = (Path(__file__).parents[1] / "static" / "regional.js").read_text(encoding="utf-8")
    assert int(re.search(r"export const MAXIMO_MUNICIPIOS = (\d+);", js).group(1)) == MUNICIPIOS_POR_REGIONAL


def test_municipios_que_nao_carregam_nao_mostram_o_editor(front, logar):
    """Sem a lista atual, salvar trocaria a cobertura por uma lista vazia: a página só avisa."""
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", "/regional/municipios")] = (502, {"detail": "fora"})
    html = cli.get("/brasil/regional/municipios").get_data(as_text=True)
    assert "Não foi possível carregar seus municípios agora" in html
    assert "iniciarMunicipios" not in html and 'id="br-cobertura"' not in html


def test_painel_sem_abrigos_e_aviso_de_municipios_salvos(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", "/regional/painel")] = (200, {"municipios": [], "abrigos": []})
    html = cli.get("/brasil/regional?salvo=1").get_data(as_text=True)
    assert "Municípios salvos." in html and "Você ainda não escolheu municípios." in html
    assert embutido(html, "br-painel") == {"municipios": [], "abrigos": []}


# ── pedidos pela tela (ADR 0012): quem alcança cada rota ─────────────
PAPEIS = ("volunteer", "org", "admin", "gestor_abrigo", "gestor_regional")
ACOES_DE_PEDIDOS = {  # ação: (método, caminho na API, papéis que a alcançam)
    "pedidos_regional": ("GET", "/regional/pedidos", ("gestor_regional",)),
    "pedido_enviar": ("POST", "/regional/pedidos/{pedido_id}/enviar", ("gestor_regional",)),
    "pedido_escalar": ("POST", "/regional/pedidos/{pedido_id}/escalar", ("gestor_regional",)),
    "pedido_cancelar": ("POST", "/regional/pedidos/{pedido_id}/cancelar", ("gestor_regional",)),
    "painel_regional": ("GET", "/regional/painel", ("gestor_regional",)),
    "pedido_receber": ("POST", "/abrigos/{abrigo_id}/pedidos/{pedido_id}/receber",
                       ("gestor_abrigo", "gestor_regional", "admin")),  # Regional e admin só em centro (ADR 0013)
}


def test_politica_dos_pedidos_tem_as_cinco_acoes_e_nenhuma_do_pedidos_abrigo():
    """O gestor do abrigo recebe os pedidos a caminho embutidos na página (Q20): `pedidos_abrigo` não existe aqui."""
    from brasil.encaminhador import POLITICA
    achadas = {n: (r.metodo, r.caminho, r.papeis) for n, r in POLITICA.items() if "pedidos" in r.caminho and not r.caminho.startswith("/ong")}
    esperadas = {n: (m, c, papeis) for n, (m, c, papeis) in ACOES_DE_PEDIDOS.items() if "pedidos" in c and not c.startswith("/ong")}
    assert len(esperadas) == 5
    assert achadas == esperadas
    assert POLITICA["painel_regional"][:3] == ("GET", "/regional/painel", ("gestor_regional",))
    assert "pedidos_abrigo" not in POLITICA


@pytest.mark.parametrize("papel", PAPEIS)
@pytest.mark.parametrize("nome", ACOES_DE_PEDIDOS)
def test_acao_de_pedidos_so_para_o_papel_certo_e_a_identidade_vem_da_sessao(front, logar, nome, papel):
    cli, api = front
    metodo, caminho, certos = ACOES_DE_PEDIDOS[nome]
    logar(cli, papel, uid=21)
    destino = caminho.replace("{pedido_id}", "8").replace("{abrigo_id}", "5")
    api.respostas[(metodo, destino)] = (200, {"ok": True})
    r = cli.post(f"/brasil/acao/{nome}", json={"p": {"pedido_id": 8, "abrigo_id": 5}, "corpo": {"user_id": 999}})
    if papel in certos:
        assert r.status_code == 200
        assert api.chamadas[-1][:3] == (metodo, destino, 21)
    else:
        assert r.status_code == 403 and api.chamadas == []



# ── centros de distribuição (ADR 0013): o Regional pendente não passa ─
@pytest.mark.parametrize("url", ["/brasil/centros/novo", "/brasil/centros/8/editar", "/brasil/centros/8/estoque"])
def test_paginas_do_centro_do_regional_pendente_voltam_ao_status_sem_chamar_mais_nada(front, logar, url):
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "pendente", "orgao": "Defesa Civil Fictícia"})
    r = cli.get(url)
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/regional")
    assert [c[1] for c in api.chamadas] == ["/regional/eu"]


# ── busca de pessoas pelo Regional (ADR 0017) ────────────────────────
def test_necessidades_so_para_o_regional_confirmado(front, logar):
    """A página não embute nada: a lista vem pela ação, com a identidade da sessão."""
    cli, api = front
    assert cli.get("/brasil/regional/necessidades").status_code == 302  # sem login
    logar(cli, "gestor_abrigo", uid=20)
    assert cli.get("/brasil/regional/necessidades").status_code in (302, 403)
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "pendente"})
    r = cli.get("/brasil/regional/necessidades")
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/regional")
    confirmado(cli, api, logar)
    html = cli.get("/brasil/regional/necessidades").get_data(as_text=True)
    assert "iniciarNecessidades" in html


PAGINA_BUSCA = "/brasil/regional/busca"


def test_busca_de_pessoas_so_para_o_regional_e_o_nome_vai_no_corpo(front, logar):
    cli, api = front
    api.respostas[("POST", "/regional/busca")] = (200, {"resultados": [], "limite": 10})
    logar(cli, "gestor_abrigo", uid=7)
    r = cli.post("/brasil/acao/buscar_pessoas_regional", json={"corpo": {"nome": "joana reis"}})
    assert r.status_code == 403 and api.chamadas == []
    logar(cli, "gestor_regional", uid=21)
    r = cli.post("/brasil/acao/buscar_pessoas_regional", json={"corpo": {"nome": "joana reis"}})
    assert r.status_code == 200
    metodo, chamado, usuario, corpo, consulta = api.chamadas[-1]
    assert (metodo, chamado, usuario, corpo) == ("POST", "/regional/busca", 21, {"nome": "joana reis"})
    assert "joana" not in chamado and not consulta


def test_pagina_de_busca_do_regional_confirmado_com_campo_sem_name(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    html = cli.get(PAGINA_BUSCA).get_data(as_text=True)
    campo = re.search(r'<input[^>]*id="busca-nome"[^>]*>', html).group(0)
    assert "name=" not in campo and 'maxlength="200"' in campo and 'type="search"' in campo
    assert "Buscar pessoa" in html and "Cada busca fica registrada." in html
    assert [c[1] for c in api.chamadas] == ["/regional/eu"]


def test_pagina_de_busca_do_regional_pendente_volta_ao_status(front, logar):
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "pendente", "orgao": "Defesa Civil Fictícia"})
    r = cli.get(PAGINA_BUSCA)
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/regional")


@pytest.mark.parametrize("papel", ("volunteer", "org", "admin", "gestor_abrigo"))
def test_pagina_de_busca_recusa_outros_papeis_e_sem_login_vai_para_a_entrada(front, logar, papel):
    cli, api = front
    assert cli.get(PAGINA_BUSCA).status_code == 302
    logar(cli, papel)
    assert cli.get(PAGINA_BUSCA).status_code == 403 and api.chamadas == []


def test_painel_tem_o_botao_buscar_pessoa(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", "/regional/painel")] = (200, {"municipios": [], "abrigos": []})
    assert f'href="{PAGINA_BUSCA}">Buscar pessoa</a>' in cli.get("/brasil/regional").get_data(as_text=True)
