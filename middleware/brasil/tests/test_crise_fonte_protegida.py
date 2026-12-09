"""Item 15 do BACKLOG: a gravação de crise respeita a fonte e a decisão do admin (ingestão interna e externa).

Os três testes de fonte divergente e os dois de notícia confirmada foram escritos antes da correção
e falhavam no código antigo.
"""
from datetime import datetime, timedelta, timezone

import pytest

from middleware.brasil import db, ingestao, noticias as mod_noticias
from token_api import identidade

from .test_ingestao_externa import TOKEN
POA = {"lat": -30.03, "lon": -51.2}          # Porto Alegre
CAXIAS = {"lat": -29.17, "lon": -51.18}      # Caxias do Sul
AGORA = datetime.now(timezone.utc).replace(microsecond=0)


def ev(id_, source, title, severity, **kw):
    return {"id": id_, "source": source, "title": title, "severity": severity, **POA, **kw}


def noticia(title="Deslizamento em Porto Alegre", link="https://g1.globo.com/rs/a", **kw):
    return ev("noticia-1", "noticias", title, 3, link_fonte=link, verificacao="nao_verificada", **kw)


def gravar(cfg, fonte, *eventos):
    return ingestao.executar(cfg, fontes={fonte: lambda: list(eventos)}, agora=AGORA)


def linha(cfg, id_, source):
    conn = db.conectar(cfg)
    try:
        r = conn.execute("SELECT * FROM crises WHERE id=? AND source=?", (id_, source)).fetchone()
        return dict(r) if r else None
    finally:
        conn.close()


@pytest.fixture
def api_com_token(api, monkeypatch):
    monkeypatch.setenv("BRASIL_INGESTAO_TOKEN", TOKEN)
    return api


def enviar(cli, *eventos):
    return cli.post("/brasil/eventos", json=list(eventos), headers={"X-Brasil-Ingestao": TOKEN})


def confirmar(cli, cid, severity):
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    r = cli.put(f"/brasil/crises/{cid}/verificacao", json={"acao": "confirmar", "severity": severity},
                headers=identidade(admin))
    assert r.status_code == 200


# ── uma crise nunca é sobrescrita por evento de outra fonte ──────────
def test_ingestao_interna_evento_de_outra_fonte_nao_sobrescreve_a_crise(api):
    _, rotas = api
    gravar(rotas.CFG, "cemaden", ev("cemaden-1", "cemaden", "Alerta de chuva", 2))
    gravar(rotas.CFG, "inpe", ev("cemaden-1", "inpe", "Queimada inventada", 5))
    c = linha(rotas.CFG, "cemaden-1", "cemaden")
    assert c is not None and (c["title"], c["severity"]) == ("Alerta de chuva", 2)


def test_ingestao_interna_noticia_nao_verificada_nao_passa_do_teto_por_evento_de_outra_fonte(api):
    _, rotas = api
    gravar(rotas.CFG, "noticias", noticia())
    gravar(rotas.CFG, "inpe", ev("noticia-1", "inpe", "Outra coisa", 5))
    c = linha(rotas.CFG, "noticia-1", "noticias")
    assert c is not None and c["verificacao"] == "nao_verificada" and c["severity"] == 3


def test_ingestao_externa_evento_de_outra_fonte_nao_sobrescreve_a_crise(api_com_token):
    cli, rotas = api_com_token
    gravar(rotas.CFG, "cemaden", ev("cemaden-1", "cemaden", "Alerta de chuva", 2))
    assert enviar(cli, ev("cemaden-1", "inpe", "Queimada inventada", 5)).status_code == 200
    c = linha(rotas.CFG, "cemaden-1", "cemaden")
    assert c is not None and (c["title"], c["severity"]) == ("Alerta de chuva", 2)


# ── notícia confirmada pelo admin fica congelada ──────────────────────
CONGELADOS = ("title", "lat", "lon", "municipio_ibge", "uf", "municipios_afetados", "link_fonte", "severity",
              "crisis_type", "urgency", "people_affected", "verificacao")
DEPOIS = (AGORA + timedelta(days=2)).isoformat()  # a fonte vê a notícia de novo dois dias depois


def test_ingestao_interna_nao_mexe_em_noticia_confirmada(api):
    cli, rotas = api
    gravar(rotas.CFG, "noticias", noticia())
    confirmar(cli, "noticia-1", 4)
    antes = linha(rotas.CFG, "noticia-1", "noticias")
    gravar(rotas.CFG, "noticias", noticia(title="Título trocado", link="https://g1.globo.com/rs/b", visto_em=DEPOIS,
                                          crisis_type="geological", urgency="imediata", **CAXIAS))
    depois = linha(rotas.CFG, "noticia-1", "noticias")
    assert {k: depois[k] for k in CONGELADOS} == {k: antes[k] for k in CONGELADOS}
    # o que ainda muda: a última visita e, na confirmada, a validade de 7 dias contada dela
    assert ingestao.utc(depois["visto_em"], AGORA) == ingestao.utc(DEPOIS, AGORA)
    assert ingestao.utc(depois["expira_em"], AGORA) == ingestao.utc(DEPOIS, AGORA) + mod_noticias.VALIDADE


def test_ingestao_externa_nao_mexe_em_noticia_confirmada(api_com_token):
    cli, rotas = api_com_token
    gravar(rotas.CFG, "noticias", noticia())
    confirmar(cli, "noticia-1", 4)
    antes = linha(rotas.CFG, "noticia-1", "noticias")
    r = enviar(cli, noticia(title="Título trocado", link="https://g1.globo.com/rs/b", **CAXIAS))
    assert r.status_code == 200
    depois = linha(rotas.CFG, "noticia-1", "noticias")
    assert {k: depois[k] for k in CONGELADOS} == {k: antes[k] for k in CONGELADOS}
    # a rota externa grava a visita como "agora" (visto_em no futuro não vale); a validade conta dela
    assert ingestao.utc(depois["expira_em"], AGORA) == ingestao.utc(depois["visto_em"], AGORA) + mod_noticias.VALIDADE


def test_confirmada_sai_do_mapa_uma_semana_depois_da_ultima_visita(api):
    cli, rotas = api
    gravar(rotas.CFG, "noticias", noticia(visto_em=AGORA.isoformat()))
    confirmar(cli, "noticia-1", 4)
    ativas = lambda quando: [c["id"] for c in ingestao.crises_ativas(rotas.CFG, quando)]
    assert "noticia-1" in ativas(AGORA + timedelta(days=6))
    assert "noticia-1" not in ativas(AGORA + timedelta(days=7, seconds=1))


def test_descartada_tambem_fica_congelada_e_continua_fora_do_mapa(api):
    cli, rotas = api
    gravar(rotas.CFG, "noticias", noticia())
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    cli.put("/brasil/crises/noticia-1/verificacao", json={"acao": "descartar"}, headers=identidade(admin))
    antes = linha(rotas.CFG, "noticia-1", "noticias")
    gravar(rotas.CFG, "noticias", noticia(title="Título trocado", visto_em=DEPOIS, **CAXIAS))
    depois = linha(rotas.CFG, "noticia-1", "noticias")
    assert {k: depois[k] for k in CONGELADOS + ("expira_em",)} == {k: antes[k] for k in CONGELADOS + ("expira_em",)}
    assert depois["verificacao"] == "descartada"
    assert "noticia-1" not in [c["id"] for c in ingestao.crises_ativas(rotas.CFG, AGORA)]


def test_historico_da_confirmada_usa_a_severidade_do_admin(api):
    cli, rotas = api
    gravar(rotas.CFG, "noticias", noticia())
    confirmar(cli, "noticia-1", 5)
    amanha = AGORA + timedelta(days=1)
    ingestao.executar(rotas.CFG, fontes={"noticias": lambda: [noticia()]}, agora=amanha)
    conn = db.conectar(rotas.CFG)
    try:
        sev = conn.execute("SELECT severity FROM classifications_log WHERE crisis_id='noticia-1' AND classified_at=?",
                           (ingestao.iso(amanha),)).fetchone()[0]
    finally:
        conn.close()
    assert sev == 5


# ── o evento recusado é contado, não gravado ──────────────────────────
def test_ingestao_interna_conta_o_evento_de_fonte_divergente(api):
    _, rotas = api
    gravar(rotas.CFG, "cemaden", ev("cemaden-1", "cemaden", "Alerta de chuva", 2))
    rel = gravar(rotas.CFG, "inpe", ev("cemaden-1", "inpe", "Queimada inventada", 5), ev("inpe-1", "inpe", "Queimada", 3))
    assert rel["gravadas"] == 1 and rel["fonte_divergente"] == 1
    assert rel["fontes"]["inpe"] == {"ok": True, "eventos": 1, "fonte_divergente": 1}


def test_ingestao_externa_pula_o_evento_de_fonte_divergente_e_grava_o_resto(api_com_token):
    cli, rotas = api_com_token
    gravar(rotas.CFG, "cemaden", ev("cemaden-1", "cemaden", "Alerta de chuva", 2))
    r = enviar(cli, ev("cemaden-1", "inpe", "Queimada inventada", 5), ev("inpe-1", "inpe", "Queimada", 3))
    assert r.status_code == 200 and r.json()["gravadas"] == 1 and r.json()["fonte_divergente"] == 1
    assert linha(rotas.CFG, "inpe-1", "inpe")["title"] == "Queimada"


def test_evento_recusado_nao_faz_a_crise_da_outra_fonte_expirar(api):
    """_expirar_ausentes filtra pela fonte: a crise do inpe não é tratada como ausente do cemaden."""
    _, rotas = api
    gravar(rotas.CFG, "inpe", ev("inpe-1", "inpe", "Queimada", 3))
    gravar(rotas.CFG, "cemaden", ev("inpe-1", "cemaden", "Recusado", 2), ev("cemaden-2", "cemaden", "Chuva", 2))
    assert "inpe-1" in [c["id"] for c in ingestao.crises_ativas(rotas.CFG, AGORA)]


def test_ingestao_externa_visto_no_futuro_nao_estende_a_confirmada(api_com_token):
    cli, rotas = api_com_token
    gravar(rotas.CFG, "noticias", noticia())
    confirmar(cli, "noticia-1", 4)
    longe = (datetime.now(timezone.utc) + timedelta(days=60)).isoformat()
    assert enviar(cli, noticia(visto_em=longe)).status_code == 200
    expira = ingestao.utc(linha(rotas.CFG, "noticia-1", "noticias")["expira_em"], AGORA)
    assert expira <= datetime.now(timezone.utc) + mod_noticias.VALIDADE


def test_ingestao_externa_nao_revive_a_descartada(api_com_token):
    cli, rotas = api_com_token
    gravar(rotas.CFG, "noticias", noticia())
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    cli.put("/brasil/crises/noticia-1/verificacao", json={"acao": "descartar"}, headers=identidade(admin))
    assert enviar(cli, noticia(title="De volta")).status_code == 200
    c = linha(rotas.CFG, "noticia-1", "noticias")
    assert c["verificacao"] == "descartada" and c["title"] != "De volta"
    assert "noticia-1" not in [x["id"] for x in ingestao.crises_ativas(rotas.CFG, AGORA)]


def test_fonte_brasileira_nao_sobrescreve_crise_global_com_prefixo_br(api):
    """As fontes globais gravam com o prefixo br-; uma fonte brasileira com esse id é recusada."""
    _, rotas = api
    gravar(rotas.CFG, "usgs", ev("usgs-1", "usgs", "Terremoto", 4))
    rel = gravar(rotas.CFG, "cemaden", ev("br-usgs-1", "cemaden", "Inventado", 1))
    assert rel["fonte_divergente"] == 1
    assert linha(rotas.CFG, "br-usgs-1", "usgs")["title"] == "Terremoto"
