"""R7-9: as mensagens de Entrar e do cadastro seguem o padrão das outras (frase com ponto final)."""


def test_login_errado_diz_email_ou_senha_invalidos(api):
    cli, _ = api
    r = cli.post("/brasil/login", json={"email": "ninguem@teste.brasil", "senha": "x1234567"})
    assert r.status_code == 401 and r.json()["detail"] == "E-mail ou senha inválidos."


def test_cadastro_com_email_invalido(api):
    cli, _ = api
    for caminho, extra in (("/brasil/cadastro", {}), ("/brasil/cadastro/regional", {"orgao": "Defesa Civil"})):
        r = cli.post(caminho, json={"name": "Ana Souza", "email": "x@local", "senha": "senha-boa-1", **extra})
        assert r.status_code == 422 and r.json()["detail"] == "Informe um e-mail válido.", caminho
