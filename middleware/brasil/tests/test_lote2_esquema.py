"""Lote 2, passo 0: tabelas novas da busca do Regional (ADR 0017) e da ONG (ADR 0018), sem mudar as que existem."""
import json
import sqlite3
from pathlib import Path

import pytest

from middleware.brasil import db
from middleware.brasil.merge_brasil import ORDEM, REFERENCIAS
from .test_cobertura_esquema import NOVAS as COBERTURA

ANTES = json.loads((Path(__file__).parent / "fixtures" / "esquema_antes_lote2.json").read_text(encoding="utf-8"))
NOVAS = ["buscas_abrigados_resultados", "ong_abrigos", "ong_convites", "ong_pedidos", "ong_pedido_partes"]
# tabelas do ESQUEMA fora de ORDEM, porque o merge as trata à parte (merge_brasil.unir)
FORA_DE_ORDEM = {
    "users": "unificados por e-mail antes de tudo",
    "crises": "ids de texto mantidos, a versão do Brasil prevalece",
    "fontes_status": "copiada no fim, a linha do Brasil prevalece",
}


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    c.executescript(db.ESQUEMA)
    yield c
    c.close()


def tabelas(c):
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}


def test_nenhuma_tabela_que_ja_existia_mudou(conn):
    for tabela, colunas in ANTES.items():
        assert [list(r[1:]) for r in conn.execute(f"PRAGMA table_info({tabela})")] == colunas, tabela


def test_as_tabelas_novas_sao_so_as_cinco(conn):
    assert tabelas(conn) - set(ANTES) - COBERTURA == set(NOVAS)


def test_toda_tabela_do_esquema_esta_no_merge(conn):
    faltando = sorted(tabelas(conn) - set(ORDEM) - set(FORA_DE_ORDEM))
    assert not faltando, f"tabela sem lugar em merge_brasil.ORDEM: {faltando}"
    assert not set(FORA_DE_ORDEM) & set(ORDEM)


def test_tabelas_novas_tem_referencias_no_merge():
    assert REFERENCIAS["buscas_abrigados_resultados"] == {"busca_id": "buscas_abrigados_log", "abrigo_id": "abrigos"}
    assert REFERENCIAS["ong_abrigos"] == {"abrigo_id": "abrigos", "ong_id": "users"}
    assert REFERENCIAS["ong_convites"] == {"ong_id": "users", "abrigo_id": "abrigos", "gestor_id": "users"}
    assert REFERENCIAS["ong_pedidos"] == {"ong_id": "users", "item_id": "itens"}
    assert REFERENCIAS["ong_pedido_partes"] == {"ong_pedido_id": "ong_pedidos", "abrigo_id": "abrigos"}
    # cada tabela vem depois das que ela referencia
    for tabela in NOVAS:
        for alvo in REFERENCIAS[tabela].values():
            if alvo != "users":
                assert ORDEM.index(alvo) < ORDEM.index(tabela), (tabela, alvo)
    assert ORDEM.index("buscas_abrigados_resultados") == ORDEM.index("buscas_abrigados_log") + 1
