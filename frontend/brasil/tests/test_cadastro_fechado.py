"""Cadastro fechado (BRASIL_CADASTRO=fechado) no site: as páginas somem e a de entrar não leva a elas.
Com o cadastro aberto (padrão), as páginas e os links já têm testes em test_frontend.py e test_regional.py."""
import pytest

GESTOR = {"nome": "Maria Fictícia", "email": "m@teste.brasil", "telefone": "", "senha": "senha-forte-1"}
REGIONAL = {**GESTOR, "orgao": "Defesa Civil Fictícia"}


@pytest.fixture
def fechado(monkeypatch):
    monkeypatch.setenv("BRASIL_CADASTRO", "fechado")


@pytest.mark.parametrize("caminho,formulario", [("/brasil/cadastro", GESTOR), ("/brasil/cadastro/regional", REGIONAL)])
def test_cadastro_fechado_da_404_no_get_e_no_post_sem_chamar_a_api(fechado, front, caminho, formulario):
    cli, api = front

    abrir = cli.get(caminho)
    enviar = cli.post(caminho, data=formulario)

    assert (abrir.status_code, enviar.status_code) == (404, 404)
    assert api.chamadas == []
    with cli.session_transaction() as s:
        assert "br_user_id" not in s  # nem entrou


def test_cadastro_fechado_tira_os_links_de_cadastro_da_pagina_de_entrar(fechado, front):
    cli, _ = front

    html = cli.get("/brasil/entrar").get_data(as_text=True)

    assert "/brasil/cadastro" not in html
    assert "Cadastrar meu abrigo" not in html and "Cadastro de Gestor Regional" not in html
