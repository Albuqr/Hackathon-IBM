"""ADR 0004: segredo da API no app do Crisis inteiro (FR-025, FR-026, FR-027)."""
import importlib
import logging
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CHAVE = "chave-de-teste-" + "0123456789abcdef" * 2  # fictícia, com mais de 32 caracteres


@pytest.fixture
def app_crisis(tmp_path, monkeypatch):
    def montar(secret_key=None, modo_dev=False):
        (tmp_path / "data").mkdir(exist_ok=True)
        subprocess.run([sys.executable, os.path.join(RAIZ, "init_db.py")], cwd=tmp_path, check=True, capture_output=True)
        monkeypatch.setenv("DB_PATH", str(tmp_path / "data" / "crisis.db"))
        monkeypatch.setenv("BRASIL_DB_PATH", str(tmp_path / "brasil.db"))
        if secret_key is None:
            monkeypatch.delenv("SECRET_KEY", raising=False)
        else:
            monkeypatch.setenv("SECRET_KEY", secret_key)
        if modo_dev:
            monkeypatch.setenv("CRISIS_MODO_DEV", "1")
        else:
            monkeypatch.delenv("CRISIS_MODO_DEV", raising=False)
        monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
        sys.path.insert(0, os.path.join(RAIZ, "tools"))
        import middleware.main as main
        return TestClient(importlib.reload(main).app)
    return montar


# AC-025.1 (brasil-app)
def test_ac_025_1_sem_token_401_com_token_200_saude_livre(app_crisis):
    from middleware.seguranca import token
    cli = app_crisis(CHAVE)
    assert cli.get("/events").status_code == 401
    assert cli.get("/events", headers={"X-Crisis-Token": "errado"}).status_code == 401
    assert cli.get("/events", headers={"X-Crisis-Token": token(CHAVE)}).status_code == 200
    assert cli.get("/").status_code == 200
    assert cli.get("/brasil/saude").status_code == 200
    assert cli.get("/brasil/crises").status_code == 401


# AC-026.1 (brasil-app), atualizado em 2026-12-08: sem SECRET_KEY válida a API só sobe no modo de desenvolvimento
@pytest.mark.parametrize("chave", [None, "", "hktn26-dev-secret", "curta-demais-" + "x" * 18])
def test_ac_026_1_sem_secret_key_valida_a_api_nao_sobe(app_crisis, chave):
    with pytest.raises(SystemExit) as erro:
        app_crisis(chave)
    msg = str(erro.value.code)
    assert "SECRET_KEY" in msg and "32" in msg
    assert 'python -c "import secrets; print(secrets.token_hex(32))"' in msg
    assert "CRISIS_MODO_DEV=1" in msg


def test_ac_026_1_modo_dev_sem_secret_key_api_aberta_com_aviso(app_crisis, caplog):
    with caplog.at_level(logging.WARNING, logger="crisis.seguranca"):
        cli = app_crisis(None, modo_dev=True)
    assert cli.get("/events").status_code == 200
    assert "Modo de desenvolvimento" in caplog.text and "API sem proteção" in caplog.text


def test_modo_dev_conta_o_padrao_de_desenvolvimento_como_sem_chave(app_crisis):
    assert app_crisis("hktn26-dev-secret", modo_dev=True).get("/events").status_code == 200


def test_modo_dev_com_chave_valida_continua_exigindo_o_token(app_crisis, caplog):
    from middleware.seguranca import token
    with caplog.at_level(logging.WARNING, logger="crisis.seguranca"):
        cli = app_crisis(CHAVE, modo_dev=True)
    assert "Modo de desenvolvimento" in caplog.text and "API sem proteção" not in caplog.text
    assert cli.get("/events").status_code == 401
    assert cli.get("/events", headers={"X-Crisis-Token": token(CHAVE)}).status_code == 200


def test_chave_invalidada_com_a_api_no_ar_da_503_fora_das_isencoes(app_crisis, monkeypatch):
    from middleware.seguranca import token
    cli = app_crisis(CHAVE)
    for invalida in (None, "curta"):
        if invalida is None:
            monkeypatch.delenv("SECRET_KEY")
        else:
            monkeypatch.setenv("SECRET_KEY", invalida)
        assert cli.get("/events").status_code == 503
        assert cli.get("/events", headers={"X-Crisis-Token": token(CHAVE)}).status_code == 503
        assert cli.post("/save_event", json={"id": "x"}).status_code == 503
        assert cli.get("/").status_code == 200
        assert cli.get("/brasil/saude").status_code == 200
        preflight = cli.options("/events", headers={"Origin": "http://localhost:5000",
                                                    "Access-Control-Request-Method": "GET"})
        assert preflight.status_code == 200


def test_documentacao_da_api_so_no_modo_dev(app_crisis):
    from middleware.seguranca import token
    cli = app_crisis(CHAVE)
    for caminho in ("/docs", "/redoc", "/openapi.json"):
        assert cli.get(caminho, headers={"X-Crisis-Token": token(CHAVE)}).status_code == 404, caminho
    dev = app_crisis(None, modo_dev=True)
    for caminho in ("/docs", "/redoc", "/openapi.json"):
        assert dev.get(caminho).status_code == 200, caminho


def test_save_events_exige_token_apos_fim_da_transicao(app_crisis, monkeypatch):
    from middleware.seguranca import token
    chave = CHAVE
    cli = app_crisis(chave)
    evento = [{"id": "seg-1", "title": "T", "country_iso3": "CHL", "crisis_type": "seismic"}]
    assert cli.post("/save_events", json=evento).status_code == 401
    assert cli.post("/save_events", json=evento, headers={"X-Crisis-Token": "errado"}).status_code == 401
    r = cli.post("/save_events", json=evento, headers={"X-Crisis-Token": token(chave)})
    assert r.status_code == 200 and r.json()["saved"] == 1
    # /save_event (singular) segue exigindo o token; as rotas isentas continuam livres
    assert cli.post("/save_event", json=evento[0]).status_code == 401
    assert cli.post("/save_event", json=evento[0], headers={"X-Crisis-Token": token(chave)}).status_code == 200
    assert cli.get("/").status_code == 200 and cli.get("/brasil/saude").status_code == 200


# AC-027.1 (brasil-app)
def test_ac_027_1_comando_imprime_token_que_a_api_aceita(app_crisis):
    out = subprocess.run([sys.executable, "-m", "middleware.seguranca"], cwd=RAIZ, capture_output=True, text=True,
                         env={**os.environ, "SECRET_KEY": CHAVE})
    tok = out.stdout.strip()
    assert out.returncode == 0 and tok and CHAVE not in tok
    cli = app_crisis(CHAVE)
    assert cli.get("/events", headers={"X-Crisis-Token": tok}).status_code == 200


def test_token_nao_ascii_da_401_e_nao_500(app_crisis):
    cli = app_crisis(CHAVE)
    assert cli.get("/events", headers={"X-Crisis-Token": "é".encode("latin-1")}).status_code == 401


def test_frontend_e_bot_mandam_o_mesmo_token_que_a_api_aceita(monkeypatch):
    """O bot e o frontend usam frontend/token_api.py; a API valida com middleware/seguranca.py."""
    from middleware.seguranca import token
    monkeypatch.setenv("SECRET_KEY", "k-123-segredo")
    monkeypatch.setenv("TG_TOKEN", "")
    sys.path.insert(0, os.path.join(RAIZ, "frontend"))
    import token_api
    assert token_api.cabecalhos() == {"X-Crisis-Token": token("k-123-segredo")}
    import importlib.util
    spec = importlib.util.spec_from_file_location("bot_teste", os.path.join(RAIZ, "telegram_bot", "bot.py"))
    bot = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(bot)
    except ModuleNotFoundError as e:  # python-telegram-bot não está no ambiente de teste
        pytest.skip(f"bot sem dependências: {e}")
    assert bot.requests.headers["X-Crisis-Token"] == token("k-123-segredo")
