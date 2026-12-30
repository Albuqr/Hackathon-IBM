"""Frontend /brasil com a API simulada: entrada, papéis e o encaminhador (FR-023, ADR 0004)."""
import gzip
import json
import re

import pytest

USUARIO = {"id": 3, "role": "org", "name": "ONG de Teste", "org_name": "ONG Brasil Solidário", "email": "ong@teste.brasil"}


def test_rotas_do_crisis_continuam_e_brasil_existe(front):
    cli, _ = front
    regras = {r.rule for r in cli.application.url_map.iter_rules()}
    assert {"/map", "/login", "/org/dashboard", "/api/events"} <= regras
    assert {"/brasil/", "/brasil/mapa", "/brasil/acao/<nome>", "/brasil/ong/nova"} <= regras
    assert not [r for r in regras if r.startswith("/brasil/api/")]  # as rotas JSON rasas saíram
    assert cli.get("/login").status_code == 200


def test_dev_login_entra_e_abre_o_mapa(front, monkeypatch):
    monkeypatch.setenv("BRASIL_DEV_LOGIN", "1")
    cli, api = front
    api.respostas[("POST", "/dev/usuario/ong")] = (200, USUARIO)
    r = cli.get("/brasil/dev-login/ong")
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/mapa")
    with cli.session_transaction() as s:
        assert s["br_user_id"] == 3 and s["br_role"] == "org" and s["br_nome"] == "ONG Brasil Solidário"
        assert "user_id" not in s  # não mistura com a sessão do Crisis


def test_entrar_mostra_logins_de_teste_sem_o_nome_da_variavel(front, monkeypatch):
    cli, _ = front
    monkeypatch.setenv("BRASIL_DEV_LOGIN", "1")
    html = cli.get("/brasil/entrar").get_data(as_text=True)
    assert ">Só para teste<" in html and "/brasil/dev-login/gestor" in html
    assert "BRASIL_DEV_LOGIN" not in html
    monkeypatch.delenv("BRASIL_DEV_LOGIN")
    html = cli.get("/brasil/entrar").get_data(as_text=True)
    assert "Só para teste" not in html and "/brasil/dev-login/" not in html and "BRASIL_DEV_LOGIN" not in html


def test_dev_login_desligado_da_404(front, monkeypatch):
    monkeypatch.delenv("BRASIL_DEV_LOGIN", raising=False)
    cli, api = front
    assert cli.get("/brasil/dev-login/admin").status_code == 404
    assert api.chamadas == []


def test_login_de_teste_some_fora_do_modo_dev_mesmo_com_dev_login(front, logar, monkeypatch):
    monkeypatch.setenv("BRASIL_DEV_LOGIN", "1")
    monkeypatch.delenv("CRISIS_MODO_DEV")
    cli, api = front
    html = cli.get("/brasil/entrar").get_data(as_text=True)
    assert "Só para teste" not in html and "/brasil/dev-login/" not in html
    assert cli.get("/brasil/dev-login/admin").status_code == 404
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert "data-verificar" not in html and "Marcar como" not in html
    api.respostas[("POST", "/dev/abrigos/4/verificar")] = (200, {"verificado": True})
    assert cli.post("/brasil/acao/dev_verificar_abrigo", json={"p": {"abrigo_id": 4}}).status_code == 404
    assert [c for c in api.chamadas if "/dev/" in c[1]] == []


def test_paginas_exigem_login_e_papel(front, logar):
    cli, _ = front
    assert cli.get("/brasil/mapa").headers["Location"].endswith("/brasil/entrar")
    assert cli.post("/brasil/acao/crises", json={}).status_code == 401
    logar(cli, "volunteer")
    assert cli.get("/brasil/admin").status_code == 403
    assert cli.get("/brasil/ong/nova").status_code == 403


# AC-023.1 — cada linha da POLITICA: quem pode chega à API com a identidade da sessão; quem não pode recebe 403.
def _params(caminho):
    import re
    return {n: "x1" for n in re.findall(r"\{(\w+)\}", caminho) if n != "eu"}


def _casos():
    from importlib import import_module
    import os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
    pol = import_module("brasil.encaminhador").POLITICA
    for nome, regra in pol.items():
        for papel in ("volunteer", "org", "admin", "gestor_abrigo", "gestor_regional"):
            yield nome, regra, papel


@pytest.mark.parametrize("nome,regra,papel", list(_casos()), ids=lambda v: v if isinstance(v, str) else "")
def test_ac_023_1_politica_do_encaminhador(front, logar, monkeypatch, nome, regra, papel):
    monkeypatch.setenv("BRASIL_DEV_LOGIN", "1")  # as ações dev_* só existem com o login de teste
    cli, api = front
    logar(cli, papel, uid=7)
    caminho = regra.caminho.replace("{eu}", "7")
    for k, v in _params(regra.caminho).items():
        caminho = caminho.replace("{" + k + "}", v)
    api.respostas[(regra.metodo, caminho)] = (200, {"ok": True})
    r = cli.post(f"/brasil/acao/{nome}", json={"p": _params(regra.caminho), "corpo": {"user_id": 999, "org_id": 999}})
    if papel in regra.papeis:
        assert r.status_code == 200
        metodo, chamado, usuario, corpo, _ = api.chamadas[-1]
        assert (metodo, chamado, usuario) == (regra.metodo, caminho, 7)
    else:
        assert r.status_code == 403 and api.chamadas == []


def test_status_da_coleta_so_para_o_admin(front, logar):
    cli, api = front
    assert cli.post("/brasil/acao/status_coleta", json={}).status_code == 401 and api.chamadas == []
    for papel in ("volunteer", "org", "gestor_abrigo"):
        logar(cli, papel)
        assert cli.post("/brasil/acao/status_coleta", json={}).status_code == 403, papel
    assert api.chamadas == []
    api.respostas[("GET", "/ingestao/status")] = (200, [])
    logar(cli, "admin", uid=1)
    assert cli.post("/brasil/acao/status_coleta", json={}).status_code == 200
    assert api.chamadas[-1][:3] == ("GET", "/ingestao/status", 1)


def test_acao_desconhecida_e_parametro_que_escapa_do_caminho(front, logar):
    cli, api = front
    logar(cli, "admin", uid=1)
    assert cli.post("/brasil/acao/apagar_tudo", json={}).status_code == 403
    api.respostas[("PUT", "/crises/")] = (200, {"ok": True})
    cli.post("/brasil/acao/verificar", json={"p": {"crisis_id": "../usuarios/1"}, "corpo": {"acao": "confirmar"}})
    assert api.chamadas[-1][1] == "/crises/..%2Fusuarios%2F1/verificacao"
    n = len(api.chamadas)
    assert cli.post("/brasil/acao/verificar", json={"corpo": {}}).status_code == 400
    assert cli.post("/brasil/acao/verificar", json={"p": {"crisis_id": ".."}}).status_code == 400
    assert cli.post("/brasil/acao/crises", json=[1]).status_code == 400
    assert cli.post("/brasil/acao/crises", json={"p": "x"}).status_code == 400
    assert len(api.chamadas) == n  # nada disso chega à API


def test_encaminhador_so_aceita_json_csrf(front, logar):
    cli, api = front
    logar(cli, "admin", uid=1)
    r = cli.post("/brasil/acao/atualizar_dados", data="x", content_type="text/plain")
    assert r.status_code == 415 and api.chamadas == []
    assert cli.application.config["SESSION_COOKIE_SAMESITE"] == "Lax"


def test_consulta_e_corpo_sao_repassados(front, logar):
    cli, api = front
    logar(cli, "org", uid=3)
    api.respostas[("GET", "/crises")] = (200, [])
    cli.post("/brasil/acao/crises", json={"q": {"uf": "RS", "q": "porto"}})
    assert api.chamadas[-1][4] == {"uf": "RS", "q": "porto"}
    api.respostas[("POST", "/campanhas")] = (200, {"id": 9})
    cli.post("/brasil/acao/criar_campanha", json={"corpo": {"title": "Apoio", "crisis_id": "c1"}})
    assert api.chamadas[-1][3] == {"title": "Apoio", "crisis_id": "c1"} and api.chamadas[-1][2] == 3


def test_malha_js_vira_script_e_fica_em_cache(front):
    cli, api = front
    for _ in range(2):
        assert cli.get("/brasil/malha.js").get_data() == b'window.MALHA={"geojson":{}};'
    assert api.malha_pedidos == 1


GZIP = {"Accept-Encoding": "gzip"}


def test_malha_e_json_vao_comprimidos_para_quem_aceita(front, logar):
    cli, api = front
    api.malha = b'{"geojson":{"features":[' + b"1," * 2000 + b"1]}}"
    r = cli.get("/brasil/malha.js", headers=GZIP)
    assert r.headers["Content-Encoding"] == "gzip" and gzip.decompress(r.get_data()) == b"window.MALHA=" + api.malha + b";"
    assert "max-age=86400" in r.headers["Cache-Control"] and "Accept-Encoding" in r.headers["Vary"]
    logar(cli, "volunteer")
    crises = [{"id": f"c{i}", "title": "Chuva forte"} for i in range(200)]
    api.respostas[("GET", "/crises")] = (200, crises)
    r = cli.post("/brasil/acao/crises", json={}, headers=GZIP)
    assert r.headers["Content-Encoding"] == "gzip" and json.loads(gzip.decompress(r.get_data())) == crises
    assert "Content-Encoding" not in cli.post("/brasil/acao/crises", json={}).headers  # quem não aceita recebe como antes


def test_html_nao_vai_comprimido_por_causa_do_token_csrf(front):
    r = front[0].get("/brasil/entrar", headers=GZIP)
    assert r.status_code == 200 and "Content-Encoding" not in r.headers


def test_estatico_tem_a_versao_no_endereco_e_fica_guardado_so_em_producao(front, monkeypatch):
    cli, _ = front
    css = re.search(r'href="(/brasil/static/[0-9a-f]{12}/brasil\.css)"', cli.get("/brasil/entrar").get_data(as_text=True))[1]
    assert "max-age" not in cli.get(css).headers["Cache-Control"]  # no modo de desenvolvimento o arquivo muda sem o endereço mudar
    monkeypatch.delenv("CRISIS_MODO_DEV")
    r = cli.get(css, headers=GZIP)
    assert "max-age=31536000" in r.headers["Cache-Control"] and gzip.decompress(r.get_data()).startswith(cli.get(css).get_data()[:200])
    assert cli.get(css, headers=GZIP | {"If-None-Match": r.headers["ETag"]}).status_code == 304


def test_malha_indisponivel_responde_503_sem_cache(front):
    cli, api = front
    api.malha = None
    r = cli.get("/brasil/malha.js")
    assert r.status_code == 503 and r.get_data() == b"window.MALHA=null;"


def test_campanha_de_outra_ong_da_404(front, logar):
    cli, api = front
    logar(cli, "org", uid=3)
    api.respostas[("GET", "/campanhas/5")] = (403, {"detail": "Esta campanha é de outra ONG"})
    assert cli.get("/brasil/ong/campanhas/5").status_code == 404
    assert api.chamadas[-1][2] == 3  # a API recebeu a identidade da sessão


def test_chat_antigo_redireciona(front, logar):
    cli, _ = front
    logar(cli, "volunteer")
    assert cli.get("/brasil/chat").headers["Location"].endswith("/brasil/perfil")


@pytest.mark.parametrize("papel,url", [
    ("volunteer", "/brasil/mapa"), ("volunteer", "/brasil/perfil"), ("volunteer", "/brasil/campanhas"),
    ("org", "/brasil/mapa"), ("org", "/brasil/ong"), ("org", "/brasil/ong/nova"), ("org", "/brasil/ong/campanhas/5"),
    ("admin", "/brasil/mapa"), ("admin", "/brasil/admin"), ("admin", "/brasil/previsoes"),
])
def test_ac_014_1_paginas_renderizam_no_shell_com_o_menu_do_perfil(front, logar, papel, url):
    cli, api = front
    logar(cli, papel, uid=3)
    api.respostas[("GET", "/usuarios/3")] = (200, {"id": 3, "name": "Ana", "skills": ["resgate"], "lat": -30, "lon": -51, "radius_km": 100, "available": 1, "link_code": "AB12-CD34"})
    api.respostas[("GET", "/ong/3/painel")] = (200, {"campanhas": [], "habilidades": {}, "voluntarios_disponiveis": 4})
    api.respostas[("GET", "/campanhas/5")] = (200, {"id": 5, "org_id": 3, "title": "Apoio", "status": "active", "crisis_id": "c1", "skills_needed": [],
                                                    "target_volunteers": 10, "selecionados": 0, "confirmados": 0, "urgency": "media"})
    api.respostas[("GET", "/previsoes")] = (200, {"dados": [], "texto": "", "avisos": [], "provedor": "local"})
    html = cli.get(url).get_data(as_text=True)
    assert 'class="app' in html and "cliente.js" in html
    assert ("statusbar" in html) == url.endswith("/mapa")  # o rodapé só tem a legenda de crises, que é do mapa
    assert ("Minhas campanhas" in html) == (papel == "volunteer")
    assert (">Nova campanha<" in html) == (papel == "org")
    assert ('href="/brasil/admin"' in html) == (papel == "admin")
    assert ('id="lateral"' in html) == url.endswith("/mapa")  # só o mapa tem barra lateral


def test_dev_login_de_gestor_de_abrigo(front, monkeypatch):
    monkeypatch.setenv("BRASIL_DEV_LOGIN", "1")
    cli, api = front
    api.respostas[("POST", "/dev/usuario/gestor2")] = (200, {"id": 9, "role": "gestor_abrigo", "name": "Gestor 2", "email": "gestor2@teste.brasil"})
    assert cli.get("/brasil/dev-login/gestor2").status_code == 302
    with cli.session_transaction() as s:
        assert s["br_role"] == "gestor_abrigo" and s["br_user_id"] == 9


# ── gestor de abrigo (ADR 0005) ──────────────────────────────────────
ABRIGO = {"id": 4, "gestor_id": 9, "nome": "Ginásio Fictício", "endereco": "Rua de Teste, 1", "lat": -30.03, "lon": -51.22,
          "municipio_ibge": 4314902, "municipio": "Porto Alegre", "uf": "RS", "capacidade": 120, "tipo": "temporario",
          "ativo": True, "sensivel": False, "verificado": False, "verificado_em": None, "crises": []}


def test_gestor_entra_e_cai_no_abrigo(front, monkeypatch, logar):
    monkeypatch.setenv("BRASIL_DEV_LOGIN", "1")
    cli, api = front
    api.respostas[("POST", "/dev/usuario/gestor")] = (200, {"id": 9, "role": "gestor_abrigo", "name": "Gestora", "email": "gestor@teste.brasil"})
    assert cli.get("/brasil/dev-login/gestor").headers["Location"].endswith("/brasil/abrigo")
    assert cli.get("/brasil/").headers["Location"].endswith("/brasil/abrigo")
    api.respostas[("POST", "/login")] = (200, {"id": 9, "role": "gestor_abrigo", "name": "Gestora", "email": "gestor@teste.brasil"})
    assert cli.post("/brasil/entrar", data={"email": "gestor@teste.brasil", "senha": "x"}).headers["Location"].endswith("/brasil/abrigo")


def test_abrigo_sem_abrigo_mostra_o_cadastro_em_etapas(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert 'id="etapas"' in html and "abrigo.js" in html and "leaflet" not in html.lower()
    assert ">Meu abrigo<" in html and api.chamadas[-1][:3] == ("GET", "/abrigos", 9)


def test_abrigo_com_abrigos_mostra_o_painel_e_marca_nao_verificado(front, logar, monkeypatch):
    monkeypatch.delenv("BRASIL_DEV_LOGIN", raising=False)
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO, {**ABRIGO, "id": 5, "nome": "Escola Fictícia", "verificado": True}])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    # um abrigo por vez: o primeiro, até escolher outro no seletor
    assert 'id="etapas"' not in html and "Ginásio Fictício" in html and "Porto Alegre · RS" in html
    assert html.count('aria-label="Não verificado"') == 1 and 'aria-label="Verificado"' not in html
    assert html.count("não verificado") + html.count("Não verificado") == 1  # um ícone, sem repetir no texto
    assert html.count("A busca de pessoas fica restrita a este abrigo até ele ser verificado.") == 1  # ADR 0009
    assert 'href="/brasil/abrigo/4/pessoas"' in html and 'href="/brasil/abrigo/4/estoque"' in html
    assert 'href="/brasil/abrigo/4/editar"' in html and "Novo abrigo" in html
    html = cli.get("/brasil/abrigo?abrigo=5").get_data(as_text=True)
    assert html.count('aria-label="Verificado"') == 1 and "Não verificado" not in html and "restrita a este abrigo" not in html
    assert 'href="/brasil/abrigo/5/pessoas"' in html and 'href="/brasil/abrigo/4/pessoas"' not in html
    assert cli.get("/brasil/abrigo?abrigo=77").status_code == 404  # não é dele (a API não devolveu)
    assert 'id="etapas"' in cli.get("/brasil/abrigo?novo=1").get_data(as_text=True)


def test_linha_de_teste_so_com_login_de_teste_e_sem_o_nome_da_variavel(front, logar, monkeypatch):
    monkeypatch.delenv("BRASIL_DEV_LOGIN", raising=False)
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert "data-verificar" not in html and "Marcar como" not in html and "BRASIL_DEV_LOGIN" not in html
    monkeypatch.setenv("BRASIL_DEV_LOGIN", "1")
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert 'data-verificar="4"' in html and "Marcar como verificado" in html
    assert "BRASIL_DEV_LOGIN" not in html


def test_abrigo_sem_coordenadas_mostra_aviso_com_link_e_nenhum_mapa(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [{**ABRIGO, "lat": None, "lon": None}])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert "Este abrigo ainda não tem localização" in html and 'href="/brasil/abrigo/4/editar">Informar o local<' in html
    assert 'id="mapa-abrigo"' not in html and "leaflet" not in html.lower()
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert 'id="mapa-abrigo" data-abrigo="4"' in html and "leaflet.min.js" in html
    assert ">Crises ativas a até 10 km</h3>" in html and 'id="crises-perto"' in html  # a lista vem dos dados do mapa
    assert "Este abrigo ainda não tem localização" not in html


def test_seletor_de_abrigo_so_com_dois_ou_mais(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert 'name="abrigo"' not in html and ">Meu abrigo</h1>" in html
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO, {**ABRIGO, "id": 5, "nome": "Escola Fictícia"}])
    html = cli.get("/brasil/abrigo?abrigo=5").get_data(as_text=True)
    assert '<select name="abrigo" id="escolher-abrigo">' in html and ">Meus abrigos</h1>" in html
    assert '<option value="4">Ginásio Fictício</option>' in html and '<option value="5" selected>Escola Fictícia</option>' in html


def test_resumo_do_abrigo_sem_cidade_repetida_e_crises_com_rotulo(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    crises = [{"id": "c1", "title": "Chuva fictícia POA", "uf": "RS", "severity": 4.0}]
    api.respostas[("GET", "/abrigos")] = (200, [{**ABRIGO, "endereco": "Rua de Teste, 1 – Porto Alegre", "crises": crises}])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert "Rua de Teste, 1 · Porto Alegre · RS" in html and html.count("Porto Alegre") == 1
    assert "Crise: Chuva fictícia POA (sev 4)" in html


def test_avatar_em_toda_pagina_e_nome_repetido_so_fora_de_meu_abrigo(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert '<span class="avatar" aria-hidden="true">T</span>' in html and 'class="quem-nome"' not in html
    html = cli.get("/brasil/mapa").get_data(as_text=True)
    assert '<span class="avatar" aria-hidden="true">T</span>' in html and '<span class="quem-nome">Teste</span>' in html


def test_legenda_fica_embaixo_do_mapa_em_meu_abrigo_e_no_rodape_do_mapa(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert "<footer" not in html  # a legenda era a única coisa do rodapé
    assert html.count('class="status-legenda"') == 1
    assert html.index('id="crises-perto"') < html.index('class="status-legenda"')
    html = cli.get("/brasil/mapa").get_data(as_text=True)
    assert html.count('class="status-legenda"') == 1 and "status-legenda" in html[html.index('<footer class="statusbar">'):]


@pytest.mark.parametrize("papel, url", [("gestor_abrigo", "/brasil/abrigo/4/estoque"), ("gestor_abrigo", "/brasil/abrigo/4/pessoas"),
                                        ("gestor_abrigo", "/brasil/abrigo?novo=1"), ("volunteer", "/brasil/campanhas"),
                                        ("volunteer", "/brasil/perfil"), ("org", "/brasil/ong"), ("org", "/brasil/ong/nova"),
                                        ("admin", "/brasil/admin"), ("admin", "/brasil/previsoes")])
def test_tela_sem_mapa_nao_mostra_a_legenda_de_crises(front, logar, papel, url):
    cli, api = front
    logar(cli, papel, uid=9)
    api.respostas[("GET", "/usuarios/9")] = (200, {"id": 9, "name": "Ana Fictícia", "skills": [], "radius_km": 100, "available": 1})
    api.respostas[("GET", "/abrigos/4/estoque")] = (200, [])
    api.respostas[("GET", "/abrigos/4")] = (200, ABRIGO)
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    r = cli.get(url)
    assert r.status_code == 200 and "status-legenda" not in r.get_data(as_text=True)


def test_painel_da_ong_diz_o_tipo_da_crise_por_escrito(front, logar):
    """A cor do ponto sozinha não diz nada: a legenda só existe no mapa."""
    cli, api = front
    logar(cli, "org", uid=3)
    lacuna = {"crisis_id": "c1", "title": "Chuva fictícia", "severity": 4, "distancia_km": 12, "voluntarios": 1, "meta": 5}
    api.respostas[("GET", "/ong/3/painel")] = (200, {"campanhas": [], "habilidades": {}, "lacunas_perto": [
        {**lacuna, "crisis_type": "hydrological"}, {**lacuna, "crisis_type": "drought"}]})
    html = cli.get("/brasil/ong").get_data(as_text=True)
    assert "Hidrológico · 12 km" in html and "Seca · 12 km" in html


def test_abrigo_sem_coordenadas_nao_tem_legenda_nem_no_rodape(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [{**ABRIGO, "lat": None, "lon": None}])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert "Este abrigo ainda não tem localização" in html and "status-legenda" not in html
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert html.count('class="status-legenda"') == 1 and "<footer" not in html
    assert html.index('id="mapa-abrigo"') < html.index('class="status-legenda"')


@pytest.mark.parametrize("papel,url", [
    ("volunteer", "/brasil/mapa"), ("org", "/brasil/ong"), ("admin", "/brasil/admin"), ("gestor_abrigo", "/brasil/abrigo"),
])
def test_nenhuma_pagina_mostra_a_linha_de_status_do_rodape(front, logar, papel, url):
    cli, api = front
    logar(cli, papel, uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    api.respostas[("GET", "/ong/9/painel")] = (200, {"campanhas": [], "habilidades": {}, "voluntarios_disponiveis": 0})
    html = cli.get(url).get_data(as_text=True)
    assert 'class="app' in html
    for texto in ("SISTEMA ONLINE", "status-sistema", "status-coleta"):  # "Última coleta" segue na tabela de fontes do admin
        assert texto not in html, texto


def test_templates_e_scripts_nao_tem_a_linha_de_status_do_rodape():
    from pathlib import Path
    raiz = Path(__file__).resolve().parents[2]  # frontend/
    arquivos = [*raiz.rglob("*.html"), *raiz.rglob("*.js")]
    assert any(a.name == "base.html" for a in arquivos)
    assert [str(a) for a in arquivos if "SISTEMA ONLINE" in a.read_text(encoding="utf-8")] == []

def test_nome_e_endereco_do_abrigo_saem_escapados(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    xss = "<img src=x onerror=alert(1)>"
    api.respostas[("GET", "/abrigos")] = (200, [{**ABRIGO, "nome": xss, "endereco": f"Rua {xss}"}])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert xss not in html
    assert "&lt;img src=x onerror=alert(1)&gt;" in html


@pytest.mark.parametrize("endereco,esperado", [
    ("Rua de Teste, 1 – Porto Alegre", "Rua de Teste, 1"),
    ("Av. Fictícia, 5, Porto Alegre/RS", "Av. Fictícia, 5"),
    ("Rua Porto Alegre, 10", "Rua Porto Alegre, 10"),
    ("Porto Alegre", ""),
    ("", ""),
])
def test_endereco_sem_o_municipio_no_fim(endereco, esperado):
    from brasil import sem_municipio
    assert sem_municipio(endereco, "Porto Alegre", "RS") == esperado


def test_politica_do_mapa_do_abrigo_so_para_gestor():
    from brasil.encaminhador import POLITICA
    r = POLITICA["mapa_abrigo"]
    assert (r.metodo, r.caminho, r.papeis) == ("GET", "/abrigos/{abrigo_id}/mapa", ("gestor_abrigo",))


def test_editar_abrigo_de_outro_gestor_da_404(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos/4")] = (200, ABRIGO)
    html = cli.get("/brasil/abrigo/4/editar").get_data(as_text=True)
    assert '"municipio_ibge": 4314902' in html and 'id="etapas"' in html  # o abrigo vai para as etapas já preenchidas
    assert cli.get("/brasil/abrigo/77/editar").status_code == 404  # a API respondeu 404


@pytest.mark.parametrize("papel", ["volunteer", "org", "admin"])
def test_paginas_do_abrigo_so_para_gestor(front, logar, papel):
    cli, api = front
    logar(cli, papel)
    assert cli.get("/brasil/abrigo").status_code == 403
    assert cli.get("/brasil/abrigo/4/editar").status_code == 403
    assert ">Meu abrigo<" not in cli.get("/brasil/mapa").get_data(as_text=True)
    assert api.chamadas == []


def test_abrigo_exige_login(front):
    cli, _ = front
    assert cli.get("/brasil/abrigo").headers["Location"].endswith("/brasil/entrar")


@pytest.mark.parametrize("url", ["/brasil/cadastro", "/brasil/cadastro/regional"])
def test_o_cadastro_aberto_nao_existe_mais(front, url):
    cli, api = front
    assert "/brasil/cadastro" not in cli.get("/brasil/entrar").get_data(as_text=True)
    assert cli.get(url).status_code == 404 and cli.post(url, data={"nome": "Maria"}).status_code == 404
    assert api.chamadas == []


def test_admin_cadastra_gestor_de_abrigo_e_regional(front, logar):
    cli, api = front
    logar(cli, "admin", uid=1)
    assert 'href="/brasil/admin/contas"' in cli.get("/brasil/admin").get_data(as_text=True)
    html = cli.get("/brasil/admin/contas").get_data(as_text=True)
    assert 'data-acao="cadastrar_gestor"' in html and 'data-acao="cadastrar_regional"' in html and 'name="orgao"' in html
    for nome, caminho in (("cadastrar_gestor", "/admin/gestores-abrigo"), ("cadastrar_regional", "/admin/regionais")):
        api.respostas[("POST", caminho)] = (200, {"id": 30, "senha": "abcd-efgh-jkmn-pqrs"})
        r = cli.post(f"/brasil/acao/{nome}", json={"corpo": {"name": "Maria Fictícia", "email": "m@teste.brasil"}})
        assert r.status_code == 200 and api.chamadas[-1][:3] == ("POST", caminho, 1)


@pytest.mark.parametrize("papel", ["volunteer", "org", "gestor_abrigo", "gestor_regional"])
def test_so_o_admin_abre_a_tela_e_as_acoes_de_cadastrar_gestor(front, logar, papel):
    cli, api = front
    logar(cli, papel, uid=9)
    assert cli.get("/brasil/admin/contas").status_code == 403
    antes = len(api.chamadas)
    for nome in ("cadastrar_gestor", "cadastrar_regional"):
        assert cli.post(f"/brasil/acao/{nome}", json={"corpo": {}}).status_code == 403
    assert len(api.chamadas) == antes


# ── estoque do abrigo (ADR 0007) ─────────────────────────────────────
GRUPOS = [{"id": "sustento", "nome": "Sustento"}, {"id": "profissionais", "nome": "Profissionais"},
          {"id": "energia_mobilidade", "nome": "Energia e Mobilidade"}, {"id": "estrutura_ativos", "nome": "Estrutura e Ativos"}]


def test_estoque_do_abrigo_renderiza_leve_com_a_lista_e_os_grupos(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    agua = {"id": 3, "nome": "Água", "grupo": "sustento", "grupo_nome": "Sustento", "unidade": "litros", "so_necessidade": False,
            "status": "urgente", "status_nome": "Urgente", "quantidade": 500, "atualizado_em": "2026-11-18T10:00:00+00:00"}
    api.respostas[("GET", "/abrigos/4/pedidos")] = (200, [])  # antes de "/abrigos/4": a ApiFalsa casa por prefixo
    api.respostas[("GET", "/abrigos/4/saidas")] = (200, [])
    api.respostas[("GET", "/abrigos/4/estoque")] = (200, [agua])
    api.respostas[("GET", "/abrigos/4")] = (200, ABRIGO)
    api.respostas[("GET", "/itens/grupos")] = (200, GRUPOS)
    html = cli.get("/brasil/abrigo/4/estoque").get_data(as_text=True)
    assert "estoque.js" in html and "leaflet" not in html.lower() and "Ginásio Fictício" in html
    import json, re
    dados = json.loads(re.search(r'<script id="br-estoque" type="application/json">(.*?)</script>', html, re.S).group(1))
    assert dados == {"abrigo": {"id": 4, "nome": "Ginásio Fictício"}, "estoque": [agua], "grupos": GRUPOS, "pedidos": [],
                     "saidas": []}
    assert 'href="/brasil/abrigo"' in html
    assert [c[:3] for c in api.chamadas] == [("GET", "/abrigos/4", 9), ("GET", "/abrigos/4/estoque", 9), ("GET", "/itens/grupos", 9),
                                             ("GET", "/abrigos/4/pedidos", 9), ("GET", "/abrigos/4/saidas", 9)]
    assert 'aria-current=page' in html and ">Meu abrigo<" in html


def pedido_do_abrigo(id_, estado, fonte, **extra):
    """Um pedido como a API o entrega ao gestor do destino (lista fechada; a fonte já vem em texto, Q13)."""
    return {"id": id_, "abrigo_id": 4, "abrigo_nome": "Ginásio Fictício", "item_id": 3, "item_nome": "Água", "unidade": "litros",
            "so_necessidade": False, "prioridade": "urgente", "quantidade": 200, "estado": estado, "criado_em": "2026-11-18T10:00:00+00:00",
            "enviado_em": None, "escalado_em": None, "recebido_em": None, "fechado_em": None, "fonte": fonte, **extra}


def test_estoque_traz_embutidos_so_os_pedidos_a_caminho_com_a_fonte_em_texto(front, logar):
    """Q20: os a caminho vêm na página, como o estoque; nenhum outro estado e nenhuma chamada nova pelo navegador."""
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    a_caminho = pedido_do_abrigo(11, "a_caminho", "Doador: Doador Fictício", enviado_em="2026-11-18T11:00:00+00:00")
    do_abrigo = [pedido_do_abrigo(10, "aberto", None), a_caminho, pedido_do_abrigo(12, "recebido", "Outro abrigo da região"),
                 pedido_do_abrigo(13, "escalado", None), pedido_do_abrigo(14, "fechado", None)]
    api.respostas[("GET", "/abrigos/4/pedidos")] = (200, do_abrigo)  # antes de "/abrigos/4": a ApiFalsa casa por prefixo
    api.respostas[("GET", "/abrigos/4/estoque")] = (200, [])
    api.respostas[("GET", "/abrigos/4")] = (200, ABRIGO)
    api.respostas[("GET", "/itens/grupos")] = (200, GRUPOS)
    import json, re
    html = cli.get("/brasil/abrigo/4/estoque").get_data(as_text=True)
    dados = json.loads(re.search(r'<script id="br-estoque" type="application/json">(.*?)</script>', html, re.S).group(1))
    assert dados.get("pedidos") == [a_caminho]
    assert ("GET", "/abrigos/4/pedidos", 9) in [c[:3] for c in api.chamadas]


def test_estoque_com_a_lista_de_pedidos_fora_do_ar_ainda_mostra_o_estoque_e_marca_a_falha_com_null(front, logar):
    """`pedidos: null` diz "não deu para carregar"; `[]` diz "não há nenhum a caminho"."""
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos/4/pedidos")] = (503, {"detail": "fora"})  # antes de "/abrigos/4": a ApiFalsa casa por prefixo
    api.respostas[("GET", "/abrigos/4/estoque")] = (200, [])
    api.respostas[("GET", "/abrigos/4")] = (200, ABRIGO)
    api.respostas[("GET", "/itens/grupos")] = (200, GRUPOS)
    import json, re
    r = cli.get("/brasil/abrigo/4/estoque")
    dados = json.loads(re.search(r'<script id="br-estoque" type="application/json">(.*?)</script>', r.get_data(as_text=True), re.S).group(1))
    assert r.status_code == 200 and dados["estoque"] == []
    assert "pedidos" in dados and dados["pedidos"] is None


def test_estoque_de_abrigo_de_outro_gestor_da_404_e_outros_perfis_403(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    assert cli.get("/brasil/abrigo/77/estoque").status_code == 404  # a API respondeu 404
    for papel in ("volunteer", "org", "admin"):
        logar(cli, papel)
        n = len(api.chamadas)
        assert cli.get("/brasil/abrigo/4/estoque").status_code == 403 and len(api.chamadas) == n


def test_estoque_com_api_fora_mostra_aviso(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos/4/estoque")] = (503, {"detail": "fora"})
    api.respostas[("GET", "/abrigos/4")] = (200, ABRIGO)
    assert "Não foi possível carregar o estoque agora" in cli.get("/brasil/abrigo/4/estoque").get_data(as_text=True)


def test_politica_do_estoque_para_gestor_de_abrigo_regional_e_admin():
    from importlib import import_module
    pol = import_module("brasil.encaminhador").POLITICA
    do_item = {"contar_item": ("PUT", "contagem"), "marcar_item": ("PUT", "status"), "pedir_item": ("PUT", "pedido"),
               "cancelar_pedido_item": ("DELETE", "pedido"), "usar_item": ("PUT", "uso")}
    for nome in ("grupos_itens", "criar_item", "estoque_abrigo", *do_item):
        assert set(pol[nome].papeis) == {"gestor_abrigo", "gestor_regional", "admin"}, nome
    for nome, (metodo, fim) in do_item.items():
        assert (pol[nome].metodo, pol[nome].caminho) == (metodo, "/abrigos/{abrigo_id}/estoque/{item_id}/" + fim)
    assert not {"sugerir_itens", "atualizar_estoque", "remover_estoque"} & set(pol)  # saíram com a ADR 0019


TAXAS = {"margem": 0.2, "margem_padrao": 0.2, "itens": [{"id": 1, "nome": "Água", "unidade": "litros", "base": "pessoa", "taxa": 15,
         "extra_saude": 5, "taxa_padrao": 15, "extra_padrao": 5, "fonte": "Padrão Sphere"}]}


def test_taxas_do_abrigo_trazem_os_dados_e_o_link_para_o_estoque(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos/4/taxas")] = (200, TAXAS)  # antes de "/abrigos/4": a ApiFalsa casa por prefixo
    api.respostas[("GET", "/abrigos/4")] = (200, ABRIGO)
    html = cli.get("/brasil/abrigo/4/taxas").get_data(as_text=True)
    import json, re
    dados = json.loads(re.search(r'<script id="br-taxas" type="application/json">(.*?)</script>', html, re.S).group(1))
    assert dados == {"abrigo_id": 4, "taxas": TAXAS}
    assert "taxas.js" in html and 'href="/brasil/abrigo/4/estoque"' in html and "Ginásio Fictício" in html


def test_taxas_so_para_o_gestor_do_proprio_abrigo(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    assert cli.get("/brasil/abrigo/77/taxas").status_code == 404  # a API respondeu 404
    for papel in ("volunteer", "org", "admin", "gestor_regional"):
        logar(cli, papel)
        n = len(api.chamadas)
        assert cli.get("/brasil/abrigo/4/taxas").status_code == 403 and len(api.chamadas) == n


def test_taxas_com_api_fora_mostra_aviso_e_nenhum_formulario(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos/4/taxas")] = (503, {"detail": "fora"})
    api.respostas[("GET", "/abrigos/4")] = (200, ABRIGO)
    html = cli.get("/brasil/abrigo/4/taxas").get_data(as_text=True)
    assert "Não foi possível carregar as taxas agora" in html and "taxas.js" not in html


def test_politica_das_taxas_so_para_gestor_de_abrigo():
    from importlib import import_module
    assert import_module("brasil.encaminhador").POLITICA["mudar_taxas"][:3] == ("PUT", "/abrigos/{abrigo_id}/taxas", ("gestor_abrigo",))


# ── pessoas do abrigo (ADR 0006) ─────────────────────────────────────
def test_pessoas_do_abrigo_mostra_lotacao_etapas_e_escopo_da_busca(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [{**ABRIGO, "presentes": 3}])
    r = cli.get("/brasil/abrigo/4/pessoas")
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and api.chamadas[-1][:3] == ("GET", "/abrigos", 9)
    assert "Ginásio Fictício" in html and "3 de 120" in html and "pessoas.js" in html and "leaflet" not in html.lower()
    assert 'id="lot-aviso" role="status" hidden' in html and "Registrar chegada" in html
    assert "Buscando só neste abrigo até ele ser verificado." in html
    assert 'aria-current=page>Meu abrigo<' in html.replace('"', "")


def test_pessoas_do_abrigo_lotado_avisa_e_verificado_busca_em_todos(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [{**ABRIGO, "presentes": 125, "verificado": True}, {**ABRIGO, "id": 5}])
    html = cli.get("/brasil/abrigo/4/pessoas").get_data(as_text=True)
    assert "125 de 120" in html and "Acima da capacidade: 5 pessoas a mais." in html
    assert 'id="lot-aviso" role="status" hidden' not in html and "Buscando em todos os abrigos, menos os sensíveis. De outros abrigos aparece só o nome." in html
    # ADR 0009: a liberação é do abrigo; outro abrigo verificado do mesmo gestor não libera este
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO, {**ABRIGO, "id": 5, "verificado": True}])
    html = cli.get("/brasil/abrigo/4/pessoas").get_data(as_text=True)
    assert "Buscando só neste abrigo até ele ser verificado." in html and "Buscando em todos" not in html
    api.respostas[("GET", "/abrigos")] = (200, [{**ABRIGO, "presentes": 120}])
    html = cli.get("/brasil/abrigo/4/pessoas").get_data(as_text=True)
    assert "Abrigo lotado: não há vagas livres." in html and 'id="lot-aviso" role="status" hidden' not in html


def test_pessoas_de_abrigo_inativo_pede_para_reativar_em_vez_de_registrar_chegada(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [{**ABRIGO, "ativo": False, "presentes": 2}])
    r = cli.get("/brasil/abrigo/4/pessoas")
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "2 de 120" in html and " · Inativo" in html
    assert "Este abrigo está inativo. Reative o abrigo antes de registrar chegadas." in html
    assert 'href="/brasil/abrigo/4/editar"' in html
    assert 'id="abrir-chegada"' not in html and "Procurar uma pessoa" in html
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    html = cli.get("/brasil/abrigo/4/pessoas").get_data(as_text=True)
    assert 'id="abrir-chegada"' in html and "Este abrigo está inativo" not in html


def test_pessoas_de_abrigo_que_nao_e_do_gestor_da_404(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    assert cli.get("/brasil/abrigo/77/pessoas").status_code == 404
    api.respostas[("GET", "/abrigos")] = (503, {"detail": "fora"})
    assert cli.get("/brasil/abrigo/4/pessoas").status_code == 502


def test_pessoas_e_estoque_de_abrigo_alheio_dao_404_quando_a_api_diz_que_nao_e_dele(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    # ordem importa: a ApiFalsa casa por prefixo, "/abrigos/77" antes de "/abrigos"
    api.respostas[("GET", "/abrigos/77")] = (404, {"detail": "Abrigo não encontrado"})
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])  # a lista do gestor não tem o 77
    r = cli.get("/brasil/abrigo/77/pessoas")
    assert r.status_code == 404 and "Ginásio Fictício" not in r.get_data(as_text=True)
    assert api.chamadas[-1][:3] == ("GET", "/abrigos", 9)
    assert cli.get("/brasil/abrigo/77/estoque").status_code == 404
    assert api.chamadas[-1][:3] == ("GET", "/abrigos/77", 9)  # parou no 404: nem estoque nem grupos


@pytest.mark.parametrize("papel", ["volunteer", "org", "admin"])
def test_pessoas_do_abrigo_so_para_gestor(front, logar, papel):
    cli, api = front
    logar(cli, papel)
    assert cli.get("/brasil/abrigo/4/pessoas").status_code == 403
    assert api.chamadas == []


def test_pessoas_do_abrigo_exige_login(front):
    cli, _ = front
    assert cli.get("/brasil/abrigo/4/pessoas").headers["Location"].endswith("/brasil/entrar")


def test_politica_de_abrigados_so_para_gestor_de_abrigo():
    from importlib import import_module
    pol = import_module("brasil.encaminhador").POLITICA
    esperado = {
        "registrar_chegada": ("POST", "/abrigos/{abrigo_id}/chegadas"),
        "pessoas_abrigo": ("GET", "/abrigos/{abrigo_id}/pessoas"),
        "registrar_saida": ("POST", "/abrigados/{pessoa_id}/saida"),
        "lotacao_abrigo": ("GET", "/abrigos/{abrigo_id}/lotacao"),
        "buscar_abrigados": ("POST", "/abrigos/{abrigo_id}/busca"),
    }
    for nome, (metodo, caminho) in esperado.items():
        assert (pol[nome].metodo, pol[nome].caminho, pol[nome].papeis) == (metodo, caminho, ("gestor_abrigo",))
    # nenhuma outra ação alcança as rotas de pessoas (a busca do Regional, ADR 0017, é outra rota: /regional/busca)
    assert {n for n, r in pol.items() if n != "buscar_pessoas_regional" and ("/abrigados" in r.caminho or r.caminho.endswith(("/chegadas", "/pessoas", "/lotacao", "/busca")))} == set(esperado)


def test_busca_de_abrigados_vai_no_corpo_e_nunca_na_url(front, logar):
    """O nome buscado não pode cair no log de acesso: o encaminhador manda no corpo do POST, e a tela usa `corpo`."""
    import os
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("POST", "/abrigos/4/busca")] = (200, {"escopo": "este_abrigo", "resultados": [], "limite": 50})
    r = cli.post("/brasil/acao/buscar_abrigados", json={"p": {"abrigo_id": 4}, "corpo": {"nome": "Joana Fictícia"}})
    assert r.status_code == 200
    assert api.chamadas[-1] == ("POST", "/abrigos/4/busca", 9, {"nome": "Joana Fictícia"}, None)
    js = open(os.path.join(os.path.dirname(__file__), "..", "static", "pessoas.js"), encoding="utf-8").read()
    assert 'acao("buscar_abrigados", { p: { abrigo_id: abrigo.id }, corpo: { nome: termo } })' in js
    assert 'este_abrigo: "Buscando só neste abrigo até ele ser verificado."' in js and "meus_abrigos:" not in js
    assert 'r.dados.aviso' in js and 'r.dados.limite_outros' in js  # dica de nome e sobrenome; limite de outros abrigos


def test_data_da_chegada_e_da_saida_passam_pelo_encaminhador_sem_mudar(front, logar):
    """A tela manda a hora em UTC (`Z`); o encaminhador repassa o corpo como veio, sem tocar na data."""
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("POST", "/abrigos/4/chegadas")] = (200, {"pessoas": [], "lotacao": {}, "avisos": []})
    api.respostas[("POST", "/abrigados/7/saida")] = (200, {"pessoa": {}, "lotacao": {}})
    chegada = {"pessoas": [{"nome": "Fulano Fictício", "nome_mae": "Mãe Fictícia", "cpf": None, "necessidades": []}],
               "entrada_em": "2026-11-18T13:05:00.000Z"}
    assert cli.post("/brasil/acao/registrar_chegada", json={"p": {"abrigo_id": 4}, "corpo": chegada}).status_code == 200
    assert api.chamadas[-1] == ("POST", "/abrigos/4/chegadas", 9, chegada, None)
    saida = {"saida_em": "2026-11-19T10:40:00.000Z"}
    assert cli.post("/brasil/acao/registrar_saida", json={"p": {"pessoa_id": 7}, "corpo": saida}).status_code == 200
    assert api.chamadas[-1] == ("POST", "/abrigados/7/saida", 9, saida, None)


def test_tela_de_pessoas_nao_usa_dialogos_do_navegador_nem_console():
    import os
    js = open(os.path.join(os.path.dirname(__file__), "..", "static", "pessoas.js"), encoding="utf-8").read()
    for proibido in ("alert(", "confirm(", "prompt(", "console."):
        assert proibido not in js


def test_busca_de_outro_abrigo_mostra_so_nome_e_contato():
    """ADR 0008: resultado de outro abrigo só tem nome, meu_abrigo e contato; a tela não lê abrigo/datas dele."""
    import os
    import re
    js = open(os.path.join(os.path.dirname(__file__), "..", "static", "pessoas.js"), encoding="utf-8").read()
    bloco = js[js.index("resultados.replaceChildren(...achados.map"):]
    bloco = bloco[:bloco.index("}));")]
    outro, meu = re.match(r".*?const meta = !x\.meu_abrigo \? (.*?) : (.*)", bloco, re.S).groups()
    assert set(re.findall(r"x\.(\w+)", outro)) == {"contato"}
    assert {"nome_mae", "cpf", "abrigo", "entrada_em", "presente", "saida_em"} <= set(re.findall(r"x\.(\w+)", meu))


def test_cpf_aparece_sempre_no_span_cpf_que_nao_quebra():
    """Em 390px o CPF não pode quebrar no meio: todo CPF exibido passa por cpfParte (span.cpf, nowrap no CSS)."""
    import os
    import re
    base = os.path.join(os.path.dirname(__file__), "..", "static")
    js = open(os.path.join(base, "pessoas.js"), encoding="utf-8").read()
    css = open(os.path.join(base, "brasil.css"), encoding="utf-8").read()
    assert re.search(r"\.cpf\s*\{[^}]*white-space:\s*nowrap", css)
    assert 'class: "cpf"' in js and js.count("cpfFormatado(") == 1  # só o helper formata
    assert "`CPF ${" not in js  # nenhum "CPF 000..." montado como texto puro
    assert js.count("cpfParte(") == 3  # lista, confirmação e busca


def test_registro_de_buscas_nao_tem_acao_nem_pagina(front):
    """ADR 0008: o registro das buscas entre abrigos não é visível para gestor, voluntário, ONG ou admin."""
    from importlib import import_module
    cli, _ = front
    import re

    def suspeito(texto):  # `/brasil/login` não conta
        return any(p in ("log", "logs", "auditoria", "buscas", "historico") for p in re.split(r"[/_\-]", texto.lower()))
    pol = import_module("brasil.encaminhador").POLITICA
    assert "buscar_abrigados" in pol and not [n for n, r in pol.items() if suspeito(n) or suspeito(r.caminho)]
    regras = [r.rule for r in cli.application.url_map.iter_rules() if r.rule.startswith("/brasil")]
    assert regras and not [r for r in regras if suspeito(r)]


# ── faixa do modo de desenvolvimento (CRISIS_MODO_DEV=1) ─────────────
def _paginas(cli, logar):
    """Uma página de cada molde que não herda de outro: Brasil e o Crisis antigo."""
    yield "/brasil/entrar", cli.get("/brasil/entrar")
    yield "/", cli.get("/")
    yield "/login", cli.get("/login")
    yield "/register", cli.get("/register")
    logar(cli, "admin", uid=1)
    yield "/brasil/admin", cli.get("/brasil/admin")
    with cli.session_transaction() as s:
        s["user_id"], s["role"], s["name"] = 1, "admin", "Admin de Teste"
    yield "/map", cli.get("/map")
    yield "/org/campaigns/new", cli.get("/org/campaigns/new")


def test_faixa_do_modo_dev_em_todas_as_paginas(front, logar):
    cli, _ = front
    for url, r in _paginas(cli, logar):
        html = r.get_data(as_text=True)
        assert r.status_code == 200, url
        assert html.count('class="modo-dev"') == 1 and ">Modo de desenvolvimento<" in html, url
        assert 'role="note"' in html, url


def test_sem_modo_dev_nao_ha_faixa(front, logar, monkeypatch):
    monkeypatch.delenv("CRISIS_MODO_DEV")
    cli, _ = front
    for url, r in _paginas(cli, logar):
        html = r.get_data(as_text=True)
        assert r.status_code == 200, url
        assert "modo-dev" not in html and "Modo de desenvolvimento" not in html, url


def test_todo_molde_de_pagina_inclui_a_faixa():
    """Página nova que não herda de base.html/layout_base.html precisa incluir a faixa também."""
    import glob
    import os
    raiz = os.path.join(os.path.dirname(__file__), "..", "..")
    moldes = [*glob.glob(os.path.join(raiz, "templates", "*.html")),
              *glob.glob(os.path.join(raiz, "brasil", "templates", "brasil", "*.html"))]
    textos = {os.path.relpath(m, raiz): open(m, encoding="utf-8").read() for m in moldes}
    soltos = [n for n, t in textos.items() if "<body" in t and "{% extends" not in t]
    assert len(soltos) >= 7
    assert not [n for n in soltos if '{% include "_modo_dev.html" %}' not in textos[n]]


# ── centros de distribuição (ADR 0013) ───────────────────────────────
def test_politica_dos_centros_e_do_recebimento_para_regional_e_admin():
    from brasil.encaminhador import POLITICA
    for nome, metodo, caminho in (("criar_centro", "POST", "/centros"), ("editar_centro", "PUT", "/centros/{centro_id}"),
                                  ("municipio_centro", "GET", "/centros/municipio")):
        assert (POLITICA[nome].metodo, POLITICA[nome].caminho) == (metodo, caminho), nome
        assert set(POLITICA[nome].papeis) == {"gestor_regional", "admin"}, nome
    assert (POLITICA["centros"].metodo, POLITICA["centros"].caminho, POLITICA["centros"].papeis) == ("GET", "/centros", ("admin",))
    assert set(POLITICA["pedido_receber"].papeis) == {"gestor_abrigo", "gestor_regional", "admin"}
    assert POLITICA["municipio_abrigo"].papeis == ("gestor_abrigo",)  # a busca do abrigo segue só do gestor


CENTRO = {"id": 8, "nome": "Centro Fictício Norte", "endereco": "Rua do Centro, 10", "lat": -30.03, "lon": -51.22,
          "municipio_ibge": 4314902, "municipio": "Porto Alegre", "uf": "RS", "ativo": True, "necessidades": [], "sobras": [],
          "visao": None}
SAIDAS = [{"item_nome": "Água", "unidade": "litros", "quantidade": 200, "enviado_em": "2026-12-15T10:00:00+00:00",
           "destino": "Outro abrigo da região"}]
PAGINAS_DO_CENTRO = ("/brasil/centros/novo", "/brasil/centros/8/editar", "/brasil/centros/8/estoque")
VOLTAR = r'class="voltar" href="([^"]+)">‹ ([^<]+)<'


def api_do_centro(api, saidas=(200, SAIDAS)):
    """O que a API entrega ao centro 8 (a ApiFalsa casa por prefixo: o caminho mais longo vai primeiro)."""
    api.respostas[("GET", "/abrigos/8/pedidos")] = (200, [pedido_do_abrigo(11, "a_caminho", "Doador: Doador Fictício"),
                                                          pedido_do_abrigo(10, "aberto", None)])
    api.respostas[("GET", "/abrigos/8/saidas")] = saidas
    api.respostas[("GET", "/abrigos/8/estoque")] = (200, [])
    api.respostas[("GET", "/centros/8")] = (200, CENTRO)
    api.respostas[("GET", "/itens/grupos")] = (200, GRUPOS)


def entrar_no_centro(cli, api, logar, papel):
    logar(cli, papel, uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "confirmado", "orgao": "Defesa Civil Fictícia"})
    api_do_centro(api)


def dados_do_estoque(html: str) -> dict:
    import json, re
    return json.loads(re.search(r'<script id="br-estoque" type="application/json">(.*?)</script>', html, re.S).group(1))


@pytest.mark.parametrize("url", PAGINAS_DO_CENTRO)
@pytest.mark.parametrize("papel", ["gestor_regional", "admin"])
def test_paginas_do_centro_abrem_para_regional_confirmado_e_admin(front, logar, papel, url):
    cli, api = front
    entrar_no_centro(cli, api, logar, papel)
    assert cli.get(url).status_code == 200


@pytest.mark.parametrize("url", PAGINAS_DO_CENTRO)
@pytest.mark.parametrize("papel", ["volunteer", "org", "gestor_abrigo"])
def test_paginas_do_centro_fecham_para_os_outros_perfis_sem_chamar_a_api(front, logar, papel, url):
    cli, api = front
    logar(cli, papel)
    assert cli.get(url).status_code == 403
    assert api.chamadas == []


@pytest.mark.parametrize("url", PAGINAS_DO_CENTRO)
def test_paginas_do_centro_exigem_login(front, url):
    cli, _ = front
    assert cli.get(url).headers["Location"].endswith("/brasil/entrar")


@pytest.mark.parametrize("url", ("/brasil/centros/77/editar", "/brasil/centros/77/estoque"))
@pytest.mark.parametrize("papel", ["gestor_regional", "admin"])
def test_centro_que_a_api_recusa_da_404(front, logar, papel, url):
    cli, api = front
    entrar_no_centro(cli, api, logar, papel)
    assert cli.get(url.replace("77", "8")).status_code == 200  # a página existe: o 404 abaixo é do id
    assert cli.get(url).status_code == 404  # a API respondeu 404 ao id 77


@pytest.mark.parametrize("papel", ["gestor_regional", "admin"])
def test_estoque_do_centro_traz_embutidos_o_estoque_os_a_caminho_e_as_saidas(front, logar, papel):
    cli, api = front
    entrar_no_centro(cli, api, logar, papel)
    html = cli.get("/brasil/centros/8/estoque").get_data(as_text=True)
    dados = dados_do_estoque(html)
    assert dados["abrigo"] == {"id": 8, "nome": "Centro Fictício Norte"} and dados["estoque"] == []
    assert [p["id"] for p in dados["pedidos"]] == [11]  # só o a caminho
    assert dados["saidas"] == SAIDAS
    assert ("GET", "/abrigos/8/saidas", 21) in [c[:3] for c in api.chamadas]
    assert "estoque.js" in html


def test_estoque_do_centro_com_as_saidas_fora_do_ar_ainda_mostra_o_estoque_e_marca_a_falha_com_null(front, logar):
    """`saidas: null` diz "não deu para carregar"; `[]` diz "nada saiu"."""
    cli, api = front
    entrar_no_centro(cli, api, logar, "gestor_regional")
    api.respostas[("GET", "/abrigos/8/saidas")] = (503, {"detail": "fora"})
    r = cli.get("/brasil/centros/8/estoque")
    dados = dados_do_estoque(r.get_data(as_text=True))
    assert r.status_code == 200 and dados["estoque"] == []
    assert "saidas" in dados and dados["saidas"] is None


def api_do_abrigo_4(api, saidas):
    api.respostas[("GET", "/abrigos/4/saidas")] = saidas  # antes de "/abrigos/4": a ApiFalsa casa por prefixo
    api.respostas[("GET", "/abrigos/4/pedidos")] = (200, [])
    api.respostas[("GET", "/abrigos/4/estoque")] = (200, [])
    api.respostas[("GET", "/abrigos/4")] = (200, ABRIGO)
    api.respostas[("GET", "/itens/grupos")] = (200, GRUPOS)


def test_estoque_do_abrigo_traz_embutidas_as_saidas_e_o_null_quando_a_api_falha(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api_do_abrigo_4(api, (200, SAIDAS))
    assert dados_do_estoque(cli.get("/brasil/abrigo/4/estoque").get_data(as_text=True))["saidas"] == SAIDAS
    assert ("GET", "/abrigos/4/saidas", 9) in [c[:3] for c in api.chamadas]
    api_do_abrigo_4(api, (503, {"detail": "fora"}))
    dados = dados_do_estoque(cli.get("/brasil/abrigo/4/estoque").get_data(as_text=True))
    assert "saidas" in dados and dados["saidas"] is None


@pytest.mark.parametrize("papel,url,destino,texto", [
    ("gestor_abrigo", "/brasil/abrigo/4/estoque", "/brasil/abrigo", "Meus abrigos"),
    ("gestor_regional", "/brasil/centros/8/estoque", "/brasil/regional/centros", "Centros de distribuição"),
    ("admin", "/brasil/centros/8/estoque", "/brasil/admin", "Rotina")])
def test_o_link_de_volta_do_estoque_leva_cada_perfil_para_a_sua_tela(front, logar, papel, url, destino, texto):
    import re
    cli, api = front
    entrar_no_centro(cli, api, logar, papel)
    api_do_abrigo_4(api, (200, SAIDAS))
    html = cli.get(url).get_data(as_text=True)
    assert re.search(VOLTAR, html).groups() == (destino, texto)


# ── a ONG e seus abrigos (ADR 0018) ──────────────────────────────────
ACOES_DA_ONG = {
    "ong_abrigos": ("GET", "/ong/abrigos"), "ong_municipio": ("GET", "/ong/abrigos/municipio"),
    "ong_criar_abrigo": ("POST", "/ong/abrigos"), "ong_convidar": ("POST", "/ong/convites"),
    "ong_convites": ("GET", "/ong/convites"), "ong_cancelar_convite": ("POST", "/ong/convites/{convite_id}/cancelar"),
    "ong_remover_gestor": ("POST", "/ong/abrigos/{abrigo_id}/gestor/remover"), "ong_itens": ("GET", "/ong/itens"),
    "ong_pedir": ("POST", "/ong/pedidos"), "ong_pedidos": ("GET", "/ong/pedidos"),
}
ACOES_DO_GESTOR_DA_ONG = {
    "convite_consultar": ("POST", "/convites-gestao/consultar"), "convite_aceitar": ("POST", "/convites-gestao/aceitar"),
    "convite_recusar": ("POST", "/convites-gestao/recusar"), "gestor_sair": ("POST", "/abrigos/{abrigo_id}/gestor/sair"),
    "gestor_sair_ong": ("POST", "/abrigos/{abrigo_id}/ong/sair"),
}


def test_politica_da_ong_so_para_org_e_a_do_gestor_so_para_gestor_de_abrigo():
    from brasil.encaminhador import POLITICA
    for nome, (metodo, caminho) in ACOES_DA_ONG.items():
        assert (POLITICA[nome].metodo, POLITICA[nome].caminho, POLITICA[nome].papeis) == (metodo, caminho, ("org",)), nome
    for nome, (metodo, caminho) in ACOES_DO_GESTOR_DA_ONG.items():
        assert (POLITICA[nome].metodo, POLITICA[nome].caminho, POLITICA[nome].papeis) == (metodo, caminho, ("gestor_abrigo",)), nome


@pytest.mark.parametrize("papel", ("volunteer", "admin", "gestor_regional", "gestor_abrigo"))
def test_acoes_da_ong_dao_403_a_quem_nao_e_ong_sem_chamar_a_api(front, logar, papel):
    cli, api = front
    logar(cli, papel)
    for nome in ACOES_DA_ONG:
        assert cli.post(f"/brasil/acao/{nome}", json={"p": {"convite_id": 1, "abrigo_id": 1}}).status_code == 403, nome
    assert api.chamadas == []


@pytest.mark.parametrize("papel", ("volunteer", "org", "admin", "gestor_regional"))
def test_acoes_do_gestor_da_ong_dao_403_a_quem_nao_e_gestor_de_abrigo_sem_chamar_a_api(front, logar, papel):
    cli, api = front
    logar(cli, papel)
    for nome in ACOES_DO_GESTOR_DA_ONG:
        assert cli.post(f"/brasil/acao/{nome}", json={"p": {"abrigo_id": 1}, "corpo": {"codigo": "X"}}).status_code == 403, nome
    assert api.chamadas == []


def test_sair_da_ong_chega_a_api_sem_corpo_e_o_codigo_vai_no_corpo(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("POST", "/abrigos/4/ong/sair")] = (200, {"ok": True})
    api.respostas[("POST", "/convites-gestao/consultar")] = (200, {"tipo": "gestao", "ong": "ONG X", "abrigo": None, "expira_em": "x"})
    assert cli.post("/brasil/acao/gestor_sair_ong", json={"p": {"abrigo_id": 4}}).status_code == 200
    assert api.chamadas[-1] == ("POST", "/abrigos/4/ong/sair", 9, None, None)
    cli.post("/brasil/acao/convite_consultar", json={"corpo": {"codigo": "7KQM-2WXP-4DNF"}})
    assert api.chamadas[-1][1:4] == ("/convites-gestao/consultar", 9, {"codigo": "7KQM-2WXP-4DNF"})  # o código nunca vai na URL
    assert "7KQM" not in api.chamadas[-1][1]


PAGINAS_DA_ONG = (("org", "/brasil/ong/abrigos"), ("org", "/brasil/ong/abrigos/novo"), ("org", "/brasil/ong/pedido"),
                  ("gestor_abrigo", "/brasil/convite"))


@pytest.mark.parametrize("papel,url", PAGINAS_DA_ONG)
def test_paginas_da_ong_e_do_convite_abrem_para_o_papel_certo(front, logar, papel, url):
    cli, _ = front
    assert cli.get(url).headers["Location"].endswith("/brasil/entrar")
    logar(cli, papel)
    r = cli.get(url)
    assert r.status_code == 200 and "cliente.js" in r.get_data(as_text=True)
    for outro in ("volunteer", "admin", "gestor_regional", "org" if papel != "org" else "gestor_abrigo"):
        logar(cli, outro)
        assert cli.get(url).status_code == 403, (outro, url)


def test_menu_da_ong_tem_abrigos_e_o_do_gestor_tem_o_codigo_de_convite(front, logar):
    cli, api = front
    logar(cli, "org")
    html = cli.get("/brasil/ong/abrigos").get_data(as_text=True)
    assert 'href="/brasil/ong/abrigos"' in html and 'href="/brasil/ong/pedido"' in html
    api.respostas[("GET", "/abrigos")] = (200, [])
    logar(cli, "gestor_abrigo")
    assert 'href="/brasil/convite"' in cli.get("/brasil/abrigo").get_data(as_text=True)


def test_abrigo_da_ong_mostra_sair_da_gestao_e_so_o_trazido_mostra_sair_da_ong(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    criado = {**ABRIGO, "presentes": 3, "ong": {"nome": "ONG Brasil Solidário", "relacao": "criado"}}
    api.respostas[("GET", "/abrigos")] = (200, [criado])
    html = cli.get("/brasil/abrigo").get_data(as_text=True)
    assert "Faz parte de ONG Brasil Solidário" in html and 'id="ong-gestor"' in html and 'data-relacao="criado"' in html
    assert "Sair da ONG" not in html  # o botão vem do script, e só para o trazido: a tela leva o tipo no data-relacao
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    assert 'id="ong-gestor"' not in cli.get("/brasil/abrigo").get_data(as_text=True)
