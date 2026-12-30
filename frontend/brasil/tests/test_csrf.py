"""CSRF na tela de entrar: token na sessão, campo oculto no formulário, modos report/enforce."""
import os

ENTRAR = "/brasil/entrar"
TEMPLATE = os.path.join(os.path.dirname(__file__), "..", "templates", "brasil", "entrar.html")
DADOS = {"email": "r@teste.brasil", "senha": "senha-forte-1"}  # a API é simulada (conftest): sem resposta combinada ela devolve 404 e a página volta com o erro


def _token_da_sessao(cli):
    with cli.session_transaction() as s:
        return s.get("_csrf")


def _abrir_a_tela(cli):
    r = cli.get(ENTRAR)
    assert r.status_code == 200
    token = _token_da_sessao(cli)
    assert token, "a página não criou o token na sessão"
    return token


def test_entrar_mostra_o_campo_oculto_com_o_token_da_sessao(front):
    cli, _ = front
    r = cli.get(ENTRAR)
    assert r.status_code == 200
    token = _token_da_sessao(cli)
    assert token and f'<input type="hidden" name="csrf_token" value="{token}">'.encode() in r.data


def test_template_de_entrar_usa_a_tag_csrf_token():
    with open(TEMPLATE, encoding="utf-8") as f:
        assert "{% csrf_token %}" in f.read()


def test_enforce_bloqueia_o_entrar_sem_token(front, monkeypatch):
    monkeypatch.setenv("CSRF_MODE", "enforce")
    cli, api = front
    assert cli.post(ENTRAR, data=DADOS).status_code == 400
    assert api.chamadas == []


def test_enforce_bloqueia_o_entrar_com_token_errado(front, monkeypatch):
    monkeypatch.setenv("CSRF_MODE", "enforce")
    cli, api = front
    _abrir_a_tela(cli)
    assert cli.post(ENTRAR, data={**DADOS, "csrf_token": "token-errado"}).status_code == 400
    assert api.chamadas == []


def test_enforce_aceita_o_entrar_com_o_token_da_sessao(front, monkeypatch):
    monkeypatch.setenv("CSRF_MODE", "enforce")
    cli, api = front
    token = _abrir_a_tela(cli)
    assert cli.post(ENTRAR, data={**DADOS, "csrf_token": token}).status_code != 400
    assert [c[:2] for c in api.chamadas] == [("POST", "/login")]


def test_modo_padrao_report_nao_bloqueia_o_entrar_e_registra_o_aviso(front, monkeypatch, caplog):
    monkeypatch.delenv("CSRF_MODE", raising=False)
    cli, api = front
    with caplog.at_level("WARNING", logger="crisis.csrf"):
        r = cli.post(ENTRAR, data=DADOS)
    assert r.status_code != 400 and [c[:2] for c in api.chamadas] == [("POST", "/login")]
    assert f"CSRF: verificação falhou em POST {ENTRAR} (modo report)" in caplog.text
