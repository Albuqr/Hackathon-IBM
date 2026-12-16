"""Cadastro fechado (BRASIL_CADASTRO=fechado): a API não cria conta nem diz se o e-mail existe; valor inválido não sobe.
O cadastro aberto (padrão) já tem testes em test_abrigos.py e test_regionais.py."""
import importlib

import pytest

from middleware.brasil import db
from middleware.brasil.config import ConfigInvalida, carregar

GESTOR = {"name": "Maria Fictícia", "email": "maria@exemplo.org", "senha": "senha-forte-1"}
REGIONAL = {**GESTOR, "orgao": "Defesa Civil Fictícia"}


@pytest.fixture
def fechada(ambiente, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import middleware.brasil.rotas as rotas
    monkeypatch.setenv("BRASIL_CADASTRO", "fechado")
    importlib.reload(rotas)
    app = FastAPI()
    app.include_router(rotas.router)
    return TestClient(app), rotas


def usuarios(rotas) -> list[str]:
    conn = db.conectar(rotas.CFG)
    try:
        return sorted(r[0] for r in conn.execute("SELECT email FROM users"))
    finally:
        conn.close()


@pytest.mark.parametrize("rota,corpo", [("/brasil/cadastro", GESTOR), ("/brasil/cadastro/regional", REGIONAL)])
def test_cadastro_fechado_responde_404_igual_para_email_que_existe_e_que_nao_existe(fechada, rota, corpo):
    cli, rotas = fechada
    existente = rotas.dev_usuario("gestor")["email"]  # a conta já está no banco
    antes = usuarios(rotas)

    com_conta = cli.post(rota, json={**corpo, "email": existente})
    sem_conta = cli.post(rota, json={**corpo, "email": "novo@exemplo.org"})

    assert (com_conta.status_code, sem_conta.status_code) == (404, 404)
    assert com_conta.json() == sem_conta.json()
    assert "Já existe" not in com_conta.text
    assert usuarios(rotas) == antes  # nada foi gravado


@pytest.mark.parametrize("valor", ["talvez", "fechada"])
def test_valor_invalido_de_brasil_cadastro_impede_a_subida_e_nomeia_a_opcao(tmp_path, valor):
    env = {"DB_PATH": str(tmp_path / "crisis.db"), "BRASIL_CADASTRO": valor}
    with pytest.raises(ConfigInvalida, match=f"BRASIL_CADASTRO={valor}"):
        carregar(env)
