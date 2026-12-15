"""Nenhuma chave ou token chega ao navegador, nunca (ADR 0004, atualização 2026-12-09).

Abre todas as páginas GET do Crisis e do Brasil, em todos os perfis, todos os arquivos estáticos e todas as
ações do encaminhador, e confere que nenhuma resposta (corpo e cabeçalhos) traz o valor de uma chave ou de um token.
"""
import base64
import re
from pathlib import Path
from urllib.parse import quote

import pytest

RAIZ = Path(__file__).resolve().parents[3]
SEGREDOS = {
    "SECRET_KEY": "segredo-de-teste-" + "s" * 40,
    "ANTHROPIC_API_KEY": "sk-ant-teste-" + "a" * 40,
    "BRASIL_IDENTIDADE_KEY": "identidade-de-teste-" + "i" * 40,
    "BRASIL_INGESTAO_TOKEN": "ingestao-de-teste-" + "g" * 40,
}
IDENTIDADE_ASSINADA = re.compile(r"\b\d+\.\d{10}\.[0-9a-f]{64}\b")  # formato do X-Brasil-Usuario assinado
PAPEIS_CRISIS = ("admin", "volunteer", "org")
PAPEIS_BRASIL = ("volunteer", "org", "admin", "gestor_abrigo", "gestor_regional")
CAMPANHA = {"id": 1, "org_id": 1, "title": "Apoio", "status": "active", "crisis_id": "c1", "skills_needed": "[]",
            "target_volunteers": 10, "description": "", "urgency": "media"}

PAINEL_REGIONAL = {"municipios": [{"id": 4314902, "nome": "Porto Alegre", "uf": "RS"}],
                   "abrigos": [{"id": 5, "nome": "Ginásio Fictício", "lat": -30.03, "lon": -51.21, "municipio": "Porto Alegre",
                                "uf": "RS", "capacidade": 60, "presentes": 5, "verificado": False, "sensivel": False,
                                "ativo": True, "necessidades": [], "sobras": [], "visao": {"motivo": "cobertura"}}]}


def _banco_do_crisis(caminho: Path):
    """Cria o banco do Crisis com o esquema de init_db.py (o script grava em data/, então só o SQL é reaproveitado)."""
    import sqlite3
    sql = re.search(r"executescript\('''(.*?)'''\)", (RAIZ / "init_db.py").read_text(encoding="utf-8"), re.S).group(1)
    conn = sqlite3.connect(caminho)
    conn.executescript(sql)
    conn.execute("INSERT INTO users (id, email, password_hash, role, name) VALUES (1, 'a@teste', 'x', 'admin', 'Ana')")
    conn.commit()
    conn.close()


@pytest.fixture
def navegador(front, logar, monkeypatch, tmp_path):
    """Devolve (respostas, segredos): todo texto que o navegador recebe, com uma descrição de onde veio."""
    for nome, valor in SEGREDOS.items():
        monkeypatch.setenv(nome, valor)
    monkeypatch.setenv("BRASIL_DEV_LOGIN", "1")  # as rotas de teste também entram na varredura
    cli, api = front
    import app as crisis_app
    from brasil.encaminhador import POLITICA
    from token_api import cabecalhos, chave_sessao, identidade

    banco = tmp_path / "crisis-navegador.db"
    _banco_do_crisis(banco)
    monkeypatch.setattr(crisis_app, "DB", str(banco))
    api_get = crisis_app.api_get
    monkeypatch.setattr(crisis_app, "api_get", lambda path, *a, **kw: CAMPANHA if path == "/campaigns/1" else api_get(path, *a, **kw))
    api.respostas[("GET", "/usuarios/1")] = (200, {"id": 1, "name": "Ana", "skills": [], "lat": -30, "lon": -51,
                                                  "radius_km": 100, "available": 1, "link_code": "AB12-CD34"})
    # Regional confirmado: sem estas respostas a API falsa dá 404 e a varredura só veria a página de erro.
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "confirmado", "orgao": "Defesa Civil Fictícia"})
    api.respostas[("GET", "/regional/painel")] = (200, PAINEL_REGIONAL)
    api.respostas[("GET", "/regional/municipios")] = (200, PAINEL_REGIONAL["municipios"])

    respostas = []

    def guardar(descr, r):
        cab = "\n".join(f"{k}: {v}" for k, v in r.headers.items())
        respostas.append((descr, r.get_data().decode("utf-8", "replace") + "\n" + cab))

    regras = [r for r in cli.application.url_map.iter_rules() if "GET" in r.methods and not r.endpoint.endswith("static")]

    def url(regra):
        return re.sub(r"<(?:(\w+):)?(\w+)>", lambda m: "1" if m.group(1) == "int" else "x1", regra.rule)

    def sessao(crisis=None, brasil=None):
        with cli.session_transaction() as s:
            s.clear()
            if crisis:
                s["user_id"], s["role"], s["name"], s["initials"] = 1, crisis, "Ana", "AN"
        if brasil:
            logar(cli, brasil, uid=1)

    for crisis, brasil in [(None, None)] + [(p, None) for p in PAPEIS_CRISIS] + [(None, p) for p in PAPEIS_BRASIL]:
        for regra in regras:
            sessao(crisis, brasil)
            guardar(f"GET {regra.rule} como {crisis or brasil or 'anônimo'}", cli.get(url(regra)))

    for pasta, prefixo in ((RAIZ / "frontend" / "static", "/static"), (RAIZ / "frontend" / "brasil" / "static", "/brasil/static")):
        for arq in pasta.rglob("*"):
            if arq.is_file():  # todo arquivo, inclusive .map, .svg e .txt
                guardar(f"estático {arq.relative_to(RAIZ)}", cli.get(f"{prefixo}/{arq.relative_to(pasta).as_posix()}"))

    for nome, regra in POLITICA.items():
        sessao(brasil=regra.papeis[0])
        params = {n: "x1" for n in re.findall(r"\{(\w+)\}", regra.caminho) if n != "eu"}
        guardar(f"POST /brasil/acao/{nome}", cli.post(f"/brasil/acao/{nome}", json={"p": params, "corpo": {}}))

    segredos = dict(SEGREDOS) | {"X-Crisis-Token": cabecalhos()["X-Crisis-Token"], "chave da sessão": chave_sessao(),
                                 "X-Brasil-Usuario": identidade(1)["X-Brasil-Usuario"]}
    return respostas, segredos


def test_a_varredura_cobre_crisis_brasil_estaticos_e_encaminhador(navegador):
    respostas, segredos = navegador
    descr = " ".join(d for d, _ in respostas)
    for esperado in ("GET /map ", "GET /org/campaigns/<int:campaign_id> ", "GET /brasil/mapa ", "estático ", "POST /brasil/acao/crises"):
        assert esperado in descr
    assert any('id="br-config"' in t for _, t in respostas)  # o br-config embutido na página está na varredura
    assert any("tiles.stadiamaps.com" in t for _, t in respostas)  # o mapa do Crisis também
    assert set(segredos) >= {"SECRET_KEY", "ANTHROPIC_API_KEY", "BRASIL_IDENTIDADE_KEY", "BRASIL_INGESTAO_TOKEN", "X-Crisis-Token",
                             "chave da sessão", "X-Brasil-Usuario"}


def test_a_varredura_viu_o_painel_e_os_municipios_do_regional_confirmado(navegador):
    """Sem isto a varredura só via a página de erro (a API falsa respondia 404 a /regional/eu)."""
    respostas, _ = navegador
    textos = dict(respostas)
    assert 'id="br-painel"' in textos["GET /brasil/regional como gestor_regional"]
    assert 'id="br-cobertura"' in textos["GET /brasil/regional/municipios como gestor_regional"]


def test_nenhuma_resposta_ao_navegador_tem_chave_ou_token(navegador):
    respostas, segredos = navegador
    formas = {(nome, forma) for nome, valor in segredos.items()  # o valor puro e as formas codificadas
              for forma in (valor, quote(valor, safe=""), base64.b64encode(valor.encode()).decode())}
    vazou = [(descr, nome) for descr, texto in respostas for nome, forma in formas if forma in texto]
    assert vazou == []


def test_nenhuma_resposta_ao_navegador_tem_api_key_na_url(navegador):
    """O mapa do Crisis usa autenticação por domínio da Stadia; nenhuma URL leva chave."""
    respostas, _ = navegador
    assert [descr for descr, texto in respostas if "api_key=" in texto] == []


def test_nenhuma_resposta_ao_navegador_tem_x_brasil_usuario_assinado(navegador):
    """Qualquer identidade assinada, de qualquer usuário e validade, e não só a do usuário da varredura."""
    respostas, _ = navegador
    assert [descr for descr, texto in respostas if IDENTIDADE_ASSINADA.search(texto)] == []


def test_o_padrao_reconhece_a_identidade_que_o_frontend_assina(monkeypatch):
    monkeypatch.setenv("BRASIL_IDENTIDADE_KEY", SEGREDOS["BRASIL_IDENTIDADE_KEY"])
    from token_api import identidade
    assert IDENTIDADE_ASSINADA.fullmatch(identidade(123)["X-Brasil-Usuario"])
