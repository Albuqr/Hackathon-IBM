"""Relatório do Gestor Regional no frontend (sprint regional-lote-1, contrato B): a página, o filtro de período e o
download do CSV, tudo pelo Flask com a identidade da sessão. O navegador nunca fala com a API.

O CSV é um corpo que não é JSON: a API falsa ganhou `arquivo(caminho, usuario, params=...)`, que devolve
(status, corpo em bytes, cabeçalhos) e registra a chamada como as outras. O adapter HTTP real precisa de um método igual."""
import json
import re
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest

PAGINA, ARQUIVO = "/brasil/regional/relatorio", "/brasil/regional/relatorio.csv"
API_PAGINA, API_ARQUIVO = "/regional/relatorio", "/regional/relatorio.csv"
GRUPOS = {g: {"urgente": 0, "precisa": 0} for g in ("sustento", "profissionais", "energia_mobilidade", "estrutura_ativos")}
RELATORIO = {
    "periodo": {"de": "2026-12-10", "ate": "2026-12-16"},
    "lugares": [
        {"id": 5, "tipo": "abrigo", "nome": "Ginásio Fictício", "municipio": "Porto Alegre", "uf": "RS", "ativo": True,
         "pessoas": 5, "capacidade": 60, "grupos": {**GRUPOS, "sustento": {"urgente": 2, "precisa": 1}},
         "pedidos": {"abertos": 3, "a_caminho": 1, "recebidos": 1}},
        {"id": 9, "tipo": "centro", "nome": "Centro Fictício Norte", "municipio": "Porto Alegre", "uf": "RS", "ativo": True,
         "pessoas": None, "capacidade": None, "grupos": GRUPOS, "pedidos": {"abertos": 0, "a_caminho": 0, "recebidos": 0}}],
    "totais": {"pessoas": 5, "capacidade": 60, "grupos": {**GRUPOS, "sustento": {"urgente": 2, "precisa": 1}},
               "pedidos": {"abertos": 3, "a_caminho": 1, "recebidos": 1}},
    "tem_municipios": True}
CSV = "﻿Tipo;Nome\r\nabrigo;Ginásio Fictício\r\n".encode()
CABECALHOS_DO_CSV = {"Content-Type": "text/csv; charset=utf-8",
                     "Content-Disposition": "attachment; filename=relatorio-regional-2026-12-01-2026-12-07.csv"}
PERIODO = {"de": "2026-12-01", "ate": "2026-12-07"}
SEM_PAPEL_DE_REGIONAL = ("volunteer", "org", "admin", "gestor_abrigo")
ENDERECO_DA_API = "http://api-interna-ficticia:9000"
MENSAGEM_422 = "A data inicial não pode ser depois da data final."
NAO_CARREGOU = "Não foi possível carregar o relatório"


def confirmado(cli, api, logar):
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "confirmado", "orgao": "Defesa Civil Fictícia"})


def campo(html: str, nome: str) -> str:
    """O valor do campo de formulário `nome`."""
    tag = re.search(rf'<input[^>]*\bname="{nome}"[^>]*>', html).group(0)
    return re.search(r'value="([^"]*)"', tag).group(1)


def link_do_csv(html: str) -> tuple[str, dict]:
    href = unescape(re.search(r'href="(/brasil/regional/relatorio\.csv[^"]*)"', html).group(1))
    partes = urlsplit(href)
    return partes.path, {k: v[0] for k, v in parse_qs(partes.query).items()}


def sem_datas(chamada) -> dict:
    """Os parâmetros de uma chamada à API que não são vazios."""
    return {k: v for k, v in (chamada[4] or {}).items() if v}


# ── quem alcança ───────────────────────────────────────────────────────
@pytest.mark.parametrize("url", [PAGINA, ARQUIVO])
def test_relatorio_do_regional_pendente_volta_ao_status_sem_chamar_mais_nada(front, logar, url):
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "pendente", "orgao": "Defesa Civil Fictícia"})
    r = cli.get(url)
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/regional")
    assert [c[1] for c in api.chamadas] == ["/regional/eu"]


@pytest.mark.parametrize("url", [PAGINA, ARQUIVO])
@pytest.mark.parametrize("papel", SEM_PAPEL_DE_REGIONAL)
def test_relatorio_so_para_o_regional(front, logar, papel, url):
    cli, api = front
    logar(cli, papel)
    assert cli.get(url).status_code == 403
    assert api.chamadas == []


@pytest.mark.parametrize("url", [PAGINA, ARQUIVO])
def test_relatorio_sem_login_vai_para_a_entrada(front, url):
    cli, api = front
    r = cli.get(url)
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/entrar")
    assert api.chamadas == []


# ── a página ───────────────────────────────────────────────────────────
def test_regional_confirmado_ve_os_lugares_e_o_periodo_padrao_vindo_da_api(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", API_PAGINA)] = (200, RELATORIO)
    r = cli.get(PAGINA)
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "Ginásio Fictício" in html and "Centro Fictício Norte" in html
    assert (campo(html, "de"), campo(html, "ate")) == ("2026-12-10", "2026-12-16")
    assert [c[1:3] for c in api.chamadas] == [("/regional/eu", 21), (API_PAGINA, 21)]
    assert sem_datas(api.chamadas[-1]) == {}


def test_periodo_escolhido_vai_para_a_api_e_fica_no_formulario_e_no_link_do_csv(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", API_PAGINA)] = (200, {**RELATORIO, "periodo": PERIODO})
    r = cli.get(PAGINA, query_string=PERIODO)
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and sem_datas(api.chamadas[-1]) == PERIODO
    assert (campo(html, "de"), campo(html, "ate")) == ("2026-12-01", "2026-12-07")
    assert link_do_csv(html) == (ARQUIVO, PERIODO)


def test_link_do_csv_aponta_para_a_rota_do_flask_e_nao_para_a_api(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", API_PAGINA)] = (200, RELATORIO)
    r = cli.get(PAGINA)
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "Baixar CSV" in html and link_do_csv(html)[0] == ARQUIVO


def test_erro_422_da_api_aparece_como_texto_e_o_formulario_guarda_o_que_a_pessoa_digitou(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", API_PAGINA)] = (422, {"detail": MENSAGEM_422})
    html = cli.get(PAGINA, query_string={"de": "2026-12-10", "ate": "2026-12-09"}).get_data(as_text=True)
    assert MENSAGEM_422 in html
    assert (campo(html, "de"), campo(html, "ate")) == ("2026-12-10", "2026-12-09")


@pytest.mark.parametrize("status", [500, 502, 503])
def test_api_fora_do_ar_avisa_sem_mostrar_o_endereco_nem_o_erro_cru(front, logar, status):
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", API_PAGINA)] = (status, {"detail": f"API indisponível: ConnectionError em {ENDERECO_DA_API}"})
    html = cli.get(PAGINA).get_data(as_text=True)
    assert NAO_CARREGOU in html
    assert "api-interna-ficticia" not in html and "ConnectionError" not in html


def pagina(cli, api, logar, relatorio) -> str:
    confirmado(cli, api, logar)
    api.respostas[("GET", API_PAGINA)] = (200, relatorio)
    r = cli.get(PAGINA)
    assert r.status_code == 200
    return r.get_data(as_text=True)


def texto(html: str) -> str:
    """O texto visível, sem as tags e com os espaços juntos."""
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html)))


def test_numeros_grandes_tem_ponto_de_milhar_como_no_painel(front, logar):
    cli, api = front
    grande = {**RELATORIO["lugares"][0], "capacidade": 12000, "grupos": {**GRUPOS, "sustento": {"urgente": 1200, "precisa": 1}},
              "pedidos": {"abertos": 1500, "a_caminho": 1, "recebidos": 1}}
    totais = {**RELATORIO["totais"], "pessoas": 9, "capacidade": 12082, "pedidos": {"abertos": 1500, "a_caminho": 1, "recebidos": 1}}
    visivel = texto(pagina(cli, api, logar, {**RELATORIO, "lugares": [grande], "totais": totais}))
    assert "5 de 12.000 vagas" in visivel and "9 de 12.082 vagas" in visivel
    assert "1.200 itens Urgente" in visivel and "1.500" in visivel
    assert "12000" not in visivel and "12082" not in visivel


def test_total_diz_que_as_vagas_sao_so_dos_abrigos_ativos(front, logar):
    cli, api = front
    assert "pessoas de todos os abrigos; vagas só dos ativos" in pagina(cli, api, logar, RELATORIO)


def test_pagina_traz_o_aviso_de_sem_conexao_do_csv(front, logar):
    """Sem rede, o clique em Baixar CSV não sai do relatório: o aviso fica junto do botão (PWA-7)."""
    cli, api = front
    html = pagina(cli, api, logar, RELATORIO)
    assert "Sem conexão: o CSV não foi baixado. Tente de novo quando a internet voltar." in html
    assert "navigator.onLine === false" in html and "erroPerto" in html


@pytest.mark.parametrize("tem_municipios,manda_escolher", [(True, False), (False, True)])
def test_sem_lugares_so_manda_escolher_municipios_quem_nao_tem_nenhum(front, logar, tem_municipios, manda_escolher):
    cli, api = front
    html = pagina(cli, api, logar, {**RELATORIO, "lugares": [], "tem_municipios": tem_municipios})
    assert ("Escolha os municípios que você cobre" in html) is manda_escolher
    assert ("Nenhum abrigo ou centro na sua visão agora." in html) is not manda_escolher
    assert "Baixar CSV" not in html


# ── o CSV ──────────────────────────────────────────────────────────────
def test_csv_passa_pela_identidade_da_sessao_e_devolve_status_corpo_e_cabecalhos_da_api(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.arquivos[API_ARQUIVO] = (200, CSV, CABECALHOS_DO_CSV)
    r = cli.get(ARQUIVO, query_string={**PERIODO, "user_id": "999"})
    assert r.status_code == 200 and r.get_data() == CSV
    assert r.headers["Content-Type"].lower().replace(" ", "") == "text/csv;charset=utf-8"
    assert r.headers["Content-Disposition"] == CABECALHOS_DO_CSV["Content-Disposition"]
    assert [c[1:3] for c in api.chamadas] == [("/regional/eu", 21), (API_ARQUIVO, 21)]
    assert api.chamadas[-1][4] == PERIODO  # só o período segue; a identidade é a da sessão


def test_csv_sem_datas_deixa_o_periodo_padrao_para_a_api(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.arquivos[API_ARQUIVO] = (200, CSV, CABECALHOS_DO_CSV)
    assert cli.get(ARQUIVO).status_code == 200
    assert sem_datas(api.chamadas[-1]) == {}


@pytest.mark.parametrize("status,detalhe,aparece", [
    (422, MENSAGEM_422, MENSAGEM_422),
    (503, f"API indisponível: ConnectionError em {ENDERECO_DA_API}", NAO_CARREGOU)])
def test_csv_recusado_pela_api_mostra_o_erro_da_pagina_e_nao_entrega_arquivo(front, logar, status, detalhe, aparece):
    cli, api = front
    confirmado(cli, api, logar)
    erro = {"detail": detalhe}
    api.arquivos[API_ARQUIVO] = (status, json.dumps(erro).encode(), {"Content-Type": "application/json"})
    api.respostas[("GET", API_PAGINA)] = (status, erro)  # a página, se o CSV mandar para ela, trata o mesmo erro
    r = cli.get(ARQUIVO, query_string=PERIODO, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert r.mimetype == "text/html" and "attachment" not in r.headers.get("Content-Disposition", "")
    assert aparece in html
    assert "api-interna-ficticia" not in html and "ConnectionError" not in html


# ── nenhum segredo no navegador ────────────────────────────────────────
def test_pagina_e_csv_nao_levam_chave_endereco_da_api_nem_identidade_assinada_ao_navegador(front, logar, monkeypatch):
    segredos = {"SECRET_KEY": "segredo-de-teste-" + "s" * 40, "BRASIL_IDENTIDADE_KEY": "identidade-de-teste-" + "i" * 40,
                "BRASIL_INGESTAO_TOKEN": "ingestao-de-teste-" + "g" * 40, "API_URL": ENDERECO_DA_API}
    for nome, valor in segredos.items():
        monkeypatch.setenv(nome, valor)
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", API_PAGINA)] = (200, RELATORIO)
    api.arquivos[API_ARQUIVO] = (200, CSV, CABECALHOS_DO_CSV)
    respostas = [cli.get(PAGINA), cli.get(ARQUIVO)]
    assert [r.status_code for r in respostas] == [200, 200]  # sem isto, a página de erro passaria sem vazar nada
    visto = "\n".join(r.get_data(as_text=True) + "\n".join(f"{k}: {v}" for k, v in r.headers.items()) for r in respostas)
    assert [v for v in (*segredos.values(), "api-interna-ficticia") if v in visto] == []
    assert re.search(r"\b\d+\.\d{10}\.[0-9a-f]{64}\b", visto) is None  # a identidade assinada (X-Brasil-Usuario)


# ── o link no painel ───────────────────────────────────────────────────
def test_painel_do_regional_confirmado_tem_o_link_do_relatorio(front, logar):
    cli, api = front
    confirmado(cli, api, logar)
    api.respostas[("GET", "/regional/painel")] = (200, {"municipios": [], "abrigos": []})
    assert f'href="{PAGINA}"' in cli.get("/brasil/regional").get_data(as_text=True)


def test_status_do_regional_pendente_nao_tem_o_link_do_relatorio(front, logar):
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "pendente", "orgao": "Defesa Civil Fictícia"})
    assert "relatorio" not in cli.get("/brasil/regional").get_data(as_text=True)
