"""Base comum das correções de 29/12 (F0): telas que não ficam no aparelho, Sair que limpa, erros sem detalhe interno,
falha da API que não vira "Página não encontrada", sessão que terminou, iniciais e nome do topo, filtro de milhar e as
regras comuns de brasil.css."""
import os
import re
import socket

import pytest
import requests

PASTA = os.path.join(os.path.dirname(__file__), "..")
CSS = os.path.join(PASTA, "static", "brasil.css")
MOLDES = os.path.join(PASTA, "templates", "brasil")
NEUTRO = "Serviço indisponível no momento. Tente de novo."
CONFIRA = "O serviço demorou a responder. Confira antes de repetir."
ABRIGO = {"id": 4, "gestor_id": 9, "nome": "Ginásio Fictício", "endereco": "Rua de Teste, 1", "lat": -30.03, "lon": -51.22,
          "municipio_ibge": 4314902, "municipio": "Porto Alegre", "uf": "RS", "capacidade": 120, "presentes": 3,
          "verificado": False, "ativo": True, "sensivel": False, "tipo": "temporario", "necessidades": [], "sobras": []}


def _ler(caminho):
    with open(caminho, encoding="utf-8") as f:
        return f.read()


def _css():
    return _ler(CSS)


def _blocos_media(css: str, condicao: str) -> str:
    """O texto de todos os blocos @media com essa condição (as chaves casadas)."""
    partes = []
    for m in re.finditer(r"@media\s+" + re.escape(condicao) + r"\s*\{", css):
        nivel, i = 1, m.end()
        while nivel:
            nivel += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        partes.append(css[m.end():i - 1])
    return "\n".join(partes)


def _regra(css: str, seletor: str) -> str:
    m = re.search(re.escape(seletor) + r"\s*\{([^}]*)\}", css)
    assert m, seletor
    return m.group(1)


# ── telas e dados não ficam no aparelho (PWA-1, R7-1, P1-1) ──────────────────────────────────────────
@pytest.mark.parametrize("papel,url,respostas", [
    ("gestor_abrigo", "/brasil/abrigo", {("GET", "/abrigos"): (200, [ABRIGO])}),
    ("gestor_regional", "/brasil/regional", {("GET", "/regional/eu"): (200, {"status": "pendente", "orgao": "Defesa Civil"})}),
    ("admin", "/brasil/admin", {}),
])
def test_telas_com_sessao_saem_com_no_store(front, logar, papel, url, respostas):
    cli, api = front
    logar(cli, papel, uid=9)
    api.respostas.update(respostas)
    r = cli.get(url)
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store", url


def test_erro_entrar_e_encaminhador_saem_com_no_store(front, logar):
    cli, api = front
    assert cli.get("/brasil/nao-existe").headers["Cache-Control"] == "no-store"
    assert cli.get("/brasil/entrar").headers["Cache-Control"] == "no-store"
    r = cli.post("/brasil/acao/crises", json={})  # sem sessão: 401
    assert r.status_code == 401 and r.headers["Cache-Control"] == "no-store"
    logar(cli, "volunteer", uid=3)
    api.respostas[("GET", "/crises")] = (200, [])
    r = cli.post("/brasil/acao/crises", json={})
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"


def test_quem_ja_diz_como_guardar_fica_como_esta(front, logar):
    cli, api = front
    assert cli.get("/brasil/sw.js").headers["Cache-Control"] == "no-cache"
    assert cli.get("/brasil/manifest.webmanifest").headers["Cache-Control"] == "no-cache"
    r = cli.get("/brasil/offline")  # o service worker guarda esta página
    assert "no-store" not in r.headers.get("Cache-Control", "")
    r = cli.get("/brasil/static/brasil.css")
    assert "no-store" not in r.headers.get("Cache-Control", "")
    r.close()
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "confirmado", "orgao": "Defesa Civil"})
    api.arquivos["/regional/relatorio.csv"] = (200, b"a;b\n", {"Content-Type": "text/csv", "Content-Disposition": "attachment"})
    assert cli.get("/brasil/regional/relatorio.csv").headers["Cache-Control"] == "no-store"


def test_sair_limpa_o_cache_do_site_e_vai_para_entrar(front, logar):
    cli, _ = front
    logar(cli, "gestor_abrigo", uid=9)
    r = cli.get("/brasil/sair")
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/entrar")
    assert r.headers["Clear-Site-Data"] == '"cache"'  # só o cache: o tema e as preferências ficam (D3)
    with cli.session_transaction() as s:
        assert "br_user_id" not in s and "br_nome" not in s


# ── api_cliente: nada de host, porta ou exceção na tela (R1-4, R3-V1, P1-5) ───────────────────────────
def test_api_fora_do_ar_da_503_sem_o_endereco_interno(front, monkeypatch):
    from brasil.api_cliente import ApiHttp

    def recusar(self, endereco):
        raise ConnectionRefusedError(10061, "conexão recusada")
    monkeypatch.setattr(socket.socket, "connect", recusar)
    st, d = ApiHttp("http://127.0.0.1:1")("POST", "/regional/abrigos/5/verificar?nome=Fulana", usuario=1)
    assert st == 503 and d == {"detail": NEUTRO}
    assert "127.0.0.1" not in str(d) and "/regional" not in str(d)


def _requests_que_lanca(monkeypatch, erro):
    def falso(*a, **kw):
        raise erro
    monkeypatch.setattr(requests, "request", falso)


@pytest.mark.parametrize("erro", [
    requests.ReadTimeout("HTTPConnectionPool(host='127.0.0.1', port=8233): Read timed out."),
    requests.ConnectionError(__import__("urllib3").exceptions.ProtocolError(
        "Connection aborted.", __import__("http.client", fromlist=["RemoteDisconnected"]).RemoteDisconnected("fechou"))),
    requests.exceptions.ChunkedEncodingError("cortou no meio"),
])
def test_resposta_perdida_depois_do_envio_pede_para_conferir(front, monkeypatch, caplog, erro):
    """A API pode ter gravado: 504 com "Confira antes de repetir" (proposta 1.1). O log fica sem a query."""
    from brasil.api_cliente import ApiHttp
    _requests_que_lanca(monkeypatch, erro)
    with caplog.at_level("WARNING"):
        st, d = ApiHttp("http://127.0.0.1:8233")("POST", "/abrigos/4/busca?nome=Fulana", usuario=1)
    assert st == 504 and d == {"detail": CONFIRA}
    assert "Fulana" not in caplog.text and "/abrigos/4/busca" in caplog.text and type(erro).__name__ in caplog.text


def test_prazo_de_conexao_da_503(front, monkeypatch):
    from brasil.api_cliente import ApiHttp
    _requests_que_lanca(monkeypatch, requests.ConnectTimeout("conectando"))
    assert ApiHttp("http://x")("GET", "/crises") == (503, {"detail": NEUTRO})


def test_erro_500_em_texto_vira_a_mensagem_neutra(front, monkeypatch):
    from brasil.api_cliente import ApiHttp
    resposta = requests.Response()
    resposta.status_code, resposta._content = 500, b"Internal Server Error"
    monkeypatch.setattr(requests, "request", lambda *a, **kw: resposta)
    st, d = ApiHttp("http://x")("GET", "/crises")
    assert st == 500 and d == {"detail": NEUTRO} and "Resposta inválida" not in str(d)
    resposta.status_code = 404  # abaixo de 500, como antes
    assert ApiHttp("http://x")("GET", "/crises") == (404, {"detail": "Resposta inválida da API (404)"})


# ── telas com a API fora do ar (P1-6, P1-7) e sessão que terminou ──────────────────────────────────
@pytest.mark.parametrize("papel,url,caminho", [
    ("org", "/brasil/ong/campanhas/5", "/campanhas/5"),
    ("gestor_abrigo", "/brasil/abrigo/4/estoque", "/abrigos/4"),
    ("gestor_abrigo", "/brasil/abrigo/4/editar", "/abrigos/4"),
    ("admin", "/brasil/centros/8/editar", "/centros/8"),
    ("admin", "/brasil/centros/8/estoque", "/centros/8"),
])
def test_api_fora_do_ar_nao_diz_pagina_nao_encontrada(front, logar, papel, url, caminho):
    cli, api = front
    logar(cli, papel, uid=9)
    api.respostas[("GET", caminho)] = (503, {"detail": NEUTRO})
    r = cli.get(url)
    html = r.get_data(as_text=True)
    assert r.status_code == 502 and "Algo deu errado." in html and "Página não encontrada" not in html
    api.respostas[("GET", caminho)] = (404, {"detail": "Não encontrado"})
    assert cli.get(url).status_code == 404  # item que não existe (ou de outra pessoa) continua 404


def test_painel_da_ong_com_a_api_fora_nao_diz_tudo_em_dia(front, logar):
    cli, api = front
    logar(cli, "org", uid=7)
    api.respostas[("GET", "/ong/7/painel")] = (503, {"detail": NEUTRO})
    r = cli.get("/brasil/ong")
    assert r.status_code == 502 and "Tudo em dia" not in r.get_data(as_text=True)


@pytest.mark.parametrize("papel,url,caminho", [
    ("org", "/brasil/ong/campanhas/5", "/campanhas/5"),
    ("org", "/brasil/ong", "/ong/7/painel"),
])
def test_api_que_nao_reconhece_a_sessao_leva_a_entrar(front, logar, papel, url, caminho):
    """401 da API (identidade vencida ou usuário que não existe mais): sem página do Werkzeug em inglês."""
    cli, api = front
    logar(cli, papel, uid=7)
    api.respostas[("GET", caminho)] = (401, {"detail": "Entre para continuar"})
    r = cli.get(url)
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/entrar")
    with cli.session_transaction() as s:
        assert not [k for k in s if k.startswith("br_")]


def test_acao_sem_sessao_diz_que_a_sessao_terminou(front):
    cli, _ = front
    r = cli.post("/brasil/acao/painel_regional", json={})
    assert r.status_code == 401 and r.get_json() == {"detail": "Sua sessão terminou. Entre de novo."}


def test_previsoes_com_a_api_fora_avisa_sem_o_detalhe_tecnico(front, logar):
    """AD1-V1: a página fica de pé com o aviso em `erro` (o G8 o mostra), sem o detail da falha."""
    from flask import template_rendered
    cli, api = front
    logar(cli, "volunteer", uid=3)
    api.respostas[("GET", "/previsoes")] = (503, {"detail": "API indisponível: ConnectionError em http://api-interna:9000"})
    vistos = []
    with template_rendered.connected_to(lambda app, template, context, **kw: vistos.append(context), cli.application):
        r = cli.get("/brasil/previsoes")
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert vistos[0]["erro"] == "Não deu para carregar as previsões agora. Tente de novo."
    assert "API indisponível" not in html and "api-interna" not in html and "9000" not in html


def test_entrar_com_detalhe_que_nao_e_texto_mostra_a_frase_padrao(front):
    cli, api = front
    falta = [{"type": "missing", "loc": ["body", "email"], "msg": "Field required"}]
    api.respostas[("POST", "/login")] = (422, {"detail": falta})
    html = cli.post("/brasil/entrar", data={"email": "ana@exemplo.br", "senha": "x"}).get_data(as_text=True)
    assert "Não foi possível entrar." in html and "Field required" not in html


# ── topo: iniciais, nome, badge (P1-12, V1-12, V1-18, V1-V1) ───────────────────────────────────────
@pytest.mark.parametrize("nome,esperado", [
    ("Maria da Silva", "MS"), ("ONG Amigos do Bem", "OB"), ("Admin", "A"), ("", "?"),
    ("Voluntária de Teste", "VT"), ("Regional de Teste 2", "RT"), ("Gestora de Abrigo de Teste", "GT")])
def test_iniciais_pulam_as_particulas(front, nome, esperado):
    from brasil import iniciais
    assert iniciais(nome) == esperado


def test_nome_trocado_no_perfil_aparece_no_topo(front, logar):
    cli, api = front
    logar(cli, "volunteer", uid=3)
    api.respostas[("PUT", "/usuarios/3")] = (422, {"detail": "A localização precisa estar no Brasil"})
    cli.post("/brasil/acao/salvar_perfil", json={"corpo": {"name": "Maria Souza"}})
    html = cli.get("/brasil/campanhas").get_data(as_text=True)
    assert "Maria Souza" not in html  # com erro, nada muda
    api.respostas[("PUT", "/usuarios/3")] = (200, {"id": 3, "name": "Maria Souza", "role": "volunteer"})
    assert cli.post("/brasil/acao/salvar_perfil", json={"corpo": {"name": "Maria Souza"}}).status_code == 200
    html = cli.get("/brasil/campanhas").get_data(as_text=True)
    assert '<span class="quem-nome" title="Maria Souza">Maria Souza</span>' in html
    assert '<span class="avatar" aria-hidden="true">MS</span>' in html


def test_badge_de_convites_tem_texto_para_o_leitor_de_tela(front, logar):
    cli, _ = front
    logar(cli, "volunteer", uid=3)
    html = cli.get("/brasil/campanhas").get_data(as_text=True)
    assert html.count('data-badge="convites" aria-hidden="true" hidden></span>'
                      '<span class="so-leitor" data-badge-leitor="convites" hidden></span>') == 2
    js = _ler(os.path.join(PASTA, "static", "cliente.js"))
    assert "marcarConvites(ok && Array.isArray(dados) ? dados.filter(convitePendente).length : 0)" in js


def test_nome_comprido_encurta_no_topo_com_o_inteiro_no_title():
    assert '<span class="quem-nome" title="{{ br_nome }}">{{ br_nome }}</span>' in _ler(os.path.join(MOLDES, "base.html"))
    css = _css()
    assert "min-width: 0" in _regra(css, ".quem ")
    nome = _regra(css, ".quem-nome ")
    assert "max-width: 24ch" in nome and "overflow: hidden" in nome and "text-overflow: ellipsis" in nome


@pytest.mark.parametrize("valor,esperado", [(12000, "12.000"), (1000000, "1.000.000"), (7, "7"), (None, ""), ("abc", "abc")])
def test_filtro_milhar(front, valor, esperado):
    cli, _ = front
    assert cli.application.jinja_env.filters["milhar"](valor) == esperado


@pytest.mark.parametrize("valor,esperado", [("CrisisMonitorBot", "CrisisMonitorBot"), ("@CrisisMonitorBot", "CrisisMonitorBot"),
                                            ("@a b", ""), ("", "")])
def test_perfil_recebe_o_nome_do_bot_do_telegram(front, logar, monkeypatch, valor, esperado):
    from flask import template_rendered
    cli, api = front
    monkeypatch.setenv("TG_BOT_USUARIO", valor)
    logar(cli, "volunteer", uid=3)
    api.respostas[("GET", "/usuarios/3")] = (200, {"id": 3, "name": "Ana", "skills": [], "lat": -30, "lon": -51,
                                                  "radius_km": 100, "available": 1})
    vistos = []
    with template_rendered.connected_to(lambda app, template, context, **kw: vistos.append(context), cli.application):
        assert cli.get("/brasil/perfil").status_code == 200
    assert vistos[0]["tg_bot"] == esperado


# ── brasil.css: regras comuns que os grupos usam ──────────────────────────────────────────────────
def _contraste(a, b):
    def lum(c):
        c = [x / 255 for x in c]
        c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    claro, escuro = sorted((lum(a), lum(b)), reverse=True)
    return (claro + 0.05) / (escuro + 0.05)


def test_aviso_de_dois_dedos_tem_contraste_mesmo_sobre_mapa_branco():
    """R2-8: texto branco sobre o véu preto, no pior caso (mapa branco), com pelo menos 4,5:1."""
    alfa = float(re.search(r"background: rgb\(0 0 0 / ([0-9.]+)\)", _regra(_css(), ".mapa-dois-dedos ")).group(1))
    fundo = [round(255 * (1 - alfa))] * 3
    assert _contraste((255, 255, 255), fundo) >= 4.5


def test_controles_do_leaflet_ficam_dentro_do_mapa():
    """R1-2, R2-4: os +/- do mapa não passam por cima da linha presa do Regional."""
    css = _css()
    assert "isolation: isolate" in _regra(css, ".abrigo-mapa ") and "isolation: isolate" in _regra(css, ".regional-mapa ")
    assert "top: calc(16px + var(--altura-presa, 0px))" in css


def test_impressao_solta_a_rolagem_e_tira_o_shell():
    """R5-3: impresso, o relatório sai inteiro, sem topo, abas e botões, e com as cores do tema claro."""
    css = _css()
    imp = _blocos_media(css, "print")
    assert re.search(r"body\.app \{[^}]*display: block; height: auto; overflow: visible;", imp)
    assert re.search(r"\.corpo, \.principal, \.rolagem, \.tabela-caixa \{[^}]*height: auto; overflow: visible;", imp)
    for parte in (".topo", ".abas", ".statusbar", ".modo-dev", ".voltar", "#relatorio-periodo .botao", ".aviso-sessao"):
        assert parte in imp.split("display: none")[0].rsplit("}", 1)[-1], parte
    tela = _blocos_media(css, "not print")
    assert ':root[data-theme="dark"] {' in tela  # o escuro só vale na tela
    assert not re.search(r'^:root\[data-theme="dark"\]', css, re.M)  # nenhuma regra do escuro solta


def test_seta_dos_links_nao_cola_no_texto_e_toque_de_44px():
    css = _css()
    assert 'content: "\\00a0›"' in _regra(css, ".texto-link.seta::after")  # P1-13
    celular = _blocos_media(css, "(max-width: 860px)")
    assert "min-height: 44px" in _regra(celular, ".pessoa-campos .item")  # G2-11
    assert "grid-template-columns: minmax(0, 1fr)" in _regra(celular, ".revisao ")  # G2-1
    assert "overflow-wrap: anywhere" in _regra(celular, ".revisao dt")


def test_aviso_quebra_palavra_longa_e_tem_espaco_na_pagina():
    css = _css()
    aviso = _regra(css, ".aviso ")
    assert "overflow-wrap: anywhere" in aviso and "scroll-margin-top: 16px" in aviso
    assert "margin-bottom: 16px" in _regra(css, ".pagina > .aviso")  # G1-11
    assert "position: fixed" in _regra(css, ".aviso-sessao ")


def test_botao_que_e_link_no_popup_do_mapa_tem_a_cor_do_botao():
    """O1-V1: a regra do Leaflet para links (0,1,1) perde para a do botão dentro do mapa (0,2,1)."""
    css = _css()
    assert "color: var(--sobre-verde)" in _regra(css, ".leaflet-container a:is(.botao-primario, .pilula)")
    assert "color: var(--tinta)" in _regra(css, ".leaflet-container a:is(.botao-neutro, .botao-secundario, .contorno)")


def test_tabela_que_vira_cartoes_no_celular():
    """Parte do V1-14 (o G8 põe a classe nas Previsões)."""
    celular = _blocos_media(_css(), "(max-width: 860px)")
    assert "content: attr(data-rotulo)" in _regra(celular, ".tabela-cartoes td::before")
    assert "clip-path: inset(50%)" in _regra(celular, ".tabela-cartoes thead")
    assert "display: block" in _regra(celular, ".tabela-cartoes tr")
