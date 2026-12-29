"""Entrar e cadastros: um envio só, nada perdido sem internet (R7-2, R7-3, P1-4), e-mail mantido depois do erro (P1-11)
e o limite da senha no próprio campo (R7-9)."""
import re

PAGINAS = {"/brasil/entrar": ("Entrando…", "Entrar"), "/brasil/cadastro": ("Criando conta…", "Criar conta"),
           "/brasil/cadastro/regional": ("Criando conta…", "Criar conta")}


def test_entrar_com_senha_errada_volta_com_o_email_preenchido(front):
    cli, api = front
    api.respostas[("POST", "/login")] = (401, {"detail": "E-mail ou senha inválidos."})
    html = cli.post("/brasil/entrar", data={"email": "gestor@teste.brasil", "senha": "x1234567"}).get_data(as_text=True)
    assert "E-mail ou senha inválidos." in html
    assert 'value="gestor@teste.brasil"' in html and "x1234567" not in html
    with cli.session_transaction() as s:
        assert "br_user_id" not in s


def test_entrar_sem_post_tem_o_email_vazio(front):
    cli, _ = front
    html = cli.get("/brasil/entrar").get_data(as_text=True)
    assert re.search(r'<input type="email" name="email"[^>]*value=""', html)


def test_as_tres_paginas_carregam_a_trava_de_envio_com_os_textos_de_cada_uma(front):
    cli, _ = front
    for url, (enviando, botao) in PAGINAS.items():
        html = cli.get(url).get_data(as_text=True)
        assert re.search(r'<script type="module">\s*import \{ protegerEnvio \} from "/brasil/static/formulario\.js', html), url
        assert f'enviando: "{enviando}"' in html, url
        assert f"Sem conexão. Seus dados continuam aqui; toque em {botao} quando a internet voltar." in html, url
        assert f"A internet voltou. Toque em {botao}." in html, url
        assert f'type="submit">{botao}</button>' in html, url


def test_a_senha_dos_cadastros_tem_o_limite_da_api(front):
    cli, _ = front
    for url in ("/brasil/cadastro", "/brasil/cadastro/regional"):
        html = cli.get(url).get_data(as_text=True)
        senha = re.search(r'<input type="password" name="senha"[^>]*>', html).group(0)
        assert 'maxlength="200"' in senha and 'minlength="8"' in senha, url
