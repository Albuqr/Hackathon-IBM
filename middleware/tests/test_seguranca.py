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


def _token_api():
    sys.path.insert(0, os.path.join(RAIZ, "frontend"))
    import token_api
    return token_api


def test_frontend_e_api_concordam_sobre_chave_valida_e_modo_dev():
    """frontend/token_api.py é uma cópia mínima de middleware/seguranca.py: as regras não podem divergir."""
    from middleware import seguranca
    token_api = _token_api()
    casos = [{}, {"SECRET_KEY": ""}, {"SECRET_KEY": "hktn26-dev-secret"}, {"SECRET_KEY": "x" * 31},
             {"SECRET_KEY": "x" * 32}, {"SECRET_KEY": CHAVE}, {"CRISIS_MODO_DEV": "1"}, {"CRISIS_MODO_DEV": "true"},
             {"CRISIS_MODO_DEV": "1", "SECRET_KEY": CHAVE}]
    for env in casos:
        assert token_api.segredo(env) == seguranca.segredo(env), env
        assert token_api.modo_dev(env) == seguranca.modo_dev(env), env
    assert token_api.SEM_SEGREDO == seguranca.SEM_SEGREDO and token_api.AVISO_DEV == seguranca.AVISO_DEV


SUBIDA = {  # pasta e código que importa o serviço e imprime SUBIU
    "frontend": ("frontend", "import app, os; print('SUBIU', app.app.secret_key == os.environ['SECRET_KEY'])"),
    "bot": ("telegram_bot", "import bot; print('SUBIU', bot.requests.headers.get('X-Crisis-Token', '-'))"),
}


def _subir(servico, **env):
    """Importa o frontend ou o bot num processo novo, sem .env (as variáveis vazias não são sobrescritas)."""
    base = {k: v for k, v in os.environ.items() if k not in ("SECRET_KEY", "CRISIS_MODO_DEV", "BRASIL_DEV_LOGIN")}
    base.update({"SECRET_KEY": "", "CRISIS_MODO_DEV": "", "TG_TOKEN": "", **env})
    pasta, codigo = SUBIDA[servico]
    return subprocess.run([sys.executable, "-c", codigo], cwd=os.path.join(RAIZ, pasta), env=base,
                          capture_output=True, text=True, timeout=120)


@pytest.mark.parametrize("chave", ["", "hktn26-dev-secret", "curta"])
def test_frontend_nao_sobe_sem_secret_key_valida(chave):
    from middleware.seguranca import SEM_SEGREDO
    out = _subir("frontend", SECRET_KEY=chave)
    assert out.returncode != 0 and "SUBIU" not in out.stdout
    assert SEM_SEGREDO in out.stderr


def test_frontend_sobe_com_chave_valida_e_usa_a_propria_chave_na_sessao():
    out = _subir("frontend", SECRET_KEY=CHAVE)
    assert out.returncode == 0, out.stderr
    assert "SUBIU True" in out.stdout and "Modo de desenvolvimento" not in out.stderr


def test_frontend_no_modo_dev_sobe_sem_chave_com_aviso():
    out = _subir("frontend", CRISIS_MODO_DEV="1")
    assert out.returncode == 0, out.stderr
    assert "SUBIU" in out.stdout and "Modo de desenvolvimento" in out.stderr


@pytest.mark.parametrize("chave", ["", "hktn26-dev-secret", "curta"])
def test_bot_nao_sobe_sem_secret_key_valida(chave):
    from middleware.seguranca import SEM_SEGREDO
    out = _subir("bot", SECRET_KEY=chave)
    assert out.returncode != 0 and "SUBIU" not in out.stdout
    assert SEM_SEGREDO in out.stderr


def test_bot_no_modo_dev_sobe_sem_chave_com_aviso_e_sem_token():
    out = _subir("bot", CRISIS_MODO_DEV="1")
    assert out.returncode == 0, out.stderr
    assert "SUBIU -" in out.stdout and "Modo de desenvolvimento" in out.stderr


def test_frontend_e_bot_mandam_o_mesmo_token_que_a_api_aceita(monkeypatch):
    """O bot e o frontend usam frontend/token_api.py; a API valida com middleware/seguranca.py."""
    from middleware.seguranca import token
    monkeypatch.setenv("SECRET_KEY", CHAVE)
    monkeypatch.setenv("TG_TOKEN", "")
    token_api = _token_api()
    assert token_api.cabecalhos() == {"X-Crisis-Token": token(CHAVE)}
    import importlib.util
    spec = importlib.util.spec_from_file_location("bot_teste", os.path.join(RAIZ, "telegram_bot", "bot.py"))
    bot = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(bot)
    except ModuleNotFoundError as e:  # python-telegram-bot não está no ambiente de teste
        pytest.skip(f"bot sem dependências: {e}")
    assert bot.requests.headers["X-Crisis-Token"] == token(CHAVE)
