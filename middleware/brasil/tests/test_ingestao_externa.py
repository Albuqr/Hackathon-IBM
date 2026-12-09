"""Item 14 do BACKLOG: POST /brasil/eventos com token próprio da ingestão e corpo validado (ADR 0004)."""
import logging
from datetime import datetime, timedelta, timezone

import pytest

TOKEN = "token-ingestao-de-teste-" + "t" * 40
CAB = "X-Brasil-Ingestao"
POA = {"lat": -30.03, "lon": -51.2}  # Porto Alegre


def ev(id_, source="cemaden", **kw):
    return {"id": id_, "title": f"Crise {id_}", "source": source, "severity": 3, **POA, **kw}


@pytest.fixture
def cli(api, monkeypatch):
    monkeypatch.setenv("BRASIL_INGESTAO_TOKEN", TOKEN)
    cli, _ = api
    return cli


def enviar(cli, corpo, token=TOKEN):
    return cli.post("/brasil/eventos", json=corpo, headers={} if token is None else {CAB: token})


def crise(id_):
    import middleware.brasil.rotas as rotas
    from middleware.brasil import db
    conn = db.conectar(rotas.CFG)  # cria o esquema se nada foi gravado ainda
    try:
        r = conn.execute("SELECT * FROM crises WHERE id=?", (id_,)).fetchone()
        return dict(r) if r else None
    finally:
        conn.close()


def horas_ate(expira_em: str) -> float:
    return (datetime.fromisoformat(expira_em) - datetime.now(timezone.utc)).total_seconds() / 3600


# ── token ─────────────────────────────────────────────────────────────
def test_com_o_token_certo_grava(cli):
    r = enviar(cli, [ev("c1")])
    assert r.status_code == 200 and r.json()["gravadas"] == 1
    assert crise("c1")["title"] == "Crise c1"


@pytest.mark.parametrize("token", [None, "", "errado", TOKEN[:-1], TOKEN + "x"])
def test_sem_token_ou_token_errado_da_401_e_nao_grava(cli, token):
    assert enviar(cli, [ev("c1")], token=token).status_code == 401
    assert crise("c1") is None


def test_token_nao_ascii_da_401_e_nao_500(cli):
    r = cli.post("/brasil/eventos", json=[ev("c1")], headers={CAB: "é".encode("latin-1") + TOKEN.encode()})
    assert r.status_code == 401


def test_sem_token_o_corpo_nem_e_validado(cli):
    """Quem não tem o token não descobre nada sobre o formato aceito."""
    assert enviar(cli, [{"lixo": 1}], token=None).status_code == 401


def _token_da_api():
    from middleware.seguranca import token
    return token("chave-de-teste-" + "s" * 40)


@pytest.mark.parametrize("configurado", [None, "", "curto", "chave-de-teste-" + "s" * 40, _token_da_api()],
                         ids=["ausente", "vazio", "curto", "igual-ao-secret-key", "igual-ao-x-crisis-token"])
def test_sem_token_valido_configurado_da_503(cli, monkeypatch, configurado):
    monkeypatch.setenv("SECRET_KEY", "chave-de-teste-" + "s" * 40)  # o token não pode ser uma das outras chaves
    if configurado is None:
        monkeypatch.delenv("BRASIL_INGESTAO_TOKEN")
    else:
        monkeypatch.setenv("BRASIL_INGESTAO_TOKEN", configurado)
    assert enviar(cli, [ev("c1")], token=configurado or TOKEN).status_code == 503
    assert crise("c1") is None


def test_o_token_nunca_vai_para_o_log(cli, caplog):
    with caplog.at_level(logging.DEBUG):
        enviar(cli, [ev("c1")])
        enviar(cli, [ev("c2")], token="errado-" + "e" * 40)
    assert TOKEN not in caplog.text and "errado-" + "e" * 40 not in caplog.text


# ── corpo: um item inválido derruba o envio inteiro ──────────────────
@pytest.mark.parametrize("corpo", [
    {"id": "c1"},                                   # não é lista
    ["texto"],
    [{k: v for k, v in ev("c1").items() if k != "id"}],
    [{k: v for k, v in ev("c1").items() if k != "lat"}],
    [{k: v for k, v in ev("c1").items() if k != "source"}],
    [ev("")],
    [ev("c1", lat="abc")],
    [ev("c1", lat=91)],
    [ev("c1", lon=-181)],
    [ev("c1", source="externa")],                   # fonte fora da lista
    [ev("c1", source="CEMADEN")],
    [ev("c1", severity=6)],
    [ev("c1", severity=-1)],
    [ev("c1", people_affected=-5)],
    [ev("c1", municipio_ibge=123)],
    [ev("c1", municipios_afetados=[4314902, 1])],
    [ev("c1", expira_em="amanhã")],
    [ev("c1", verificacao="verificada")],
    [ev("c1", title="x" * 301)],
    [ev("c1"), ev("c2", lat="abc")],                # um bom e um ruim: nada grava
], ids=lambda c: str(c)[:40])
def test_corpo_invalido_da_422_e_nao_grava_nada(cli, corpo):
    assert enviar(cli, corpo).status_code == 422
    assert crise("c1") is None


def test_mais_de_5000_eventos_da_422(cli):
    assert enviar(cli, [ev(f"c{i}") for i in range(5001)]).status_code == 422


def test_campos_desconhecidos_sao_ignorados_e_o_log_so_tem_a_contagem(cli, caplog):
    with caplog.at_level(logging.INFO, logger="crisis.brasil.ingestao_externa"):
        r = enviar(cli, [ev("c1", pais="valor-secreto-1", extra={"a": "valor-secreto-2"}), ev("c2")])
    assert r.status_code == 200 and r.json()["gravadas"] == 2
    assert "2 eventos, 2 campos ignorados" in caplog.text
    assert "valor-secreto" not in caplog.text and "pais" not in caplog.text


# ── o servidor decide a verificação ───────────────────────────────────
@pytest.mark.parametrize("extra", [{}, {"verificacao": "nao_verificada"}])
def test_noticia_entra_sempre_nao_verificada_com_teto_3(cli, extra):
    assert enviar(cli, [ev("noticia-1", source="noticias", severity=5, **extra)]).status_code == 200
    c = crise("noticia-1")
    assert c["verificacao"] == "nao_verificada" and c["severity"] == 3


def test_fonte_de_api_entra_verificada_mesmo_se_o_chamador_mandar_nao_verificada(cli):
    assert enviar(cli, [ev("c1", verificacao="nao_verificada", severity=5)]).status_code == 200
    c = crise("c1")
    assert c["verificacao"] == "verificada" and c["severity"] == 5


# ── só grava e atualiza; nada fica no mapa para sempre ───────────────
def test_envio_parcial_nao_tira_do_mapa_as_crises_que_nao_vieram(cli):
    assert enviar(cli, [ev("c1"), ev("c2")]).status_code == 200
    assert enviar(cli, [ev("c1", title="Atualizada")]).status_code == 200
    assert crise("c1")["title"] == "Atualizada"
    assert horas_ate(crise("c2")["expira_em"]) > 23  # c2 continua com a validade que tinha


@pytest.mark.parametrize("source,id_,horas", [
    ("cemaden", "c1", 24), ("inmet", "inmet-1", 24), ("usgs", "u1", 24), ("inpe", "inpe-1", 48),
    ("noticias", "noticia-1", 7 * 24),
])
def test_evento_sem_expira_em_recebe_a_validade_da_fonte(cli, source, id_, horas):
    assert enviar(cli, [ev(id_, source=source)]).status_code == 200
    gravado = crise(id_ if source in ("cemaden", "inmet", "inpe", "noticias") else f"br-{id_}")
    assert horas - 0.1 < horas_ate(gravado["expira_em"]) <= horas


def test_visto_em_no_futuro_nao_estende_a_validade(cli):
    longe = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(timespec="seconds")
    assert enviar(cli, [ev("inpe-1", source="inpe", visto_em=longe), ev("c1", visto_em=longe)]).status_code == 200
    assert horas_ate(crise("inpe-1")["expira_em"]) <= 48 and horas_ate(crise("c1")["expira_em"]) <= 24


def test_toda_fonte_aceita_tem_validade_na_tabela():
    from middleware.brasil.ingestao import FONTES_BR, FONTES_GLOBAIS
    from middleware.brasil.ingestao_externa import VALIDADE_POR_FONTE
    assert set(VALIDADE_POR_FONTE) == set(FONTES_BR + FONTES_GLOBAIS)


def test_expira_em_informado_e_respeitado(cli):
    fim = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat(timespec="seconds")
    assert enviar(cli, [ev("inmet-1", source="inmet", expira_em=fim)]).status_code == 200
    assert 5.9 < horas_ate(crise("inmet-1")["expira_em"]) <= 6


# ── a ferramenta manda os dois tokens ─────────────────────────────────
def test_br_salvar_eventos_manda_o_token_da_api_e_o_da_ingestao(monkeypatch):
    import br_salvar_eventos as mod
    from middleware.brasil.ingestao import executar_ferramenta
    enviados = {}

    class Resposta:
        def raise_for_status(self):
            pass

        def json(self):
            return {"gravadas": 0}

    def post(url, json, timeout, headers):
        enviados.update(url=url, headers=headers)
        return Resposta()

    monkeypatch.setattr(mod.requests, "post", post)
    monkeypatch.setenv("CRISIS_API_TOKEN", "tok-api")
    monkeypatch.setenv("BRASIL_INGESTAO_TOKEN", TOKEN)
    assert executar_ferramenta(mod.br_salvar_eventos, api_url="http://api", eventos=[]) == {"gravadas": 0}
    assert enviados == {"url": "http://api/brasil/eventos", "headers": {"X-Crisis-Token": "tok-api", CAB: TOKEN}}
