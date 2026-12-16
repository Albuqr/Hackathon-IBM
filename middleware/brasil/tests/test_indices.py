"""Índices do brasil.db (Contrato C da sprint regional-lote-1, ADR 0016): só `CREATE INDEX IF NOT EXISTS`, então chegam
aos bancos novos e, quando a API abre o banco, aos que já existiam. Cada índice só vale se a consulta para a qual foi
feito passar a usá-lo: o plano (EXPLAIN QUERY PLAN) da constante SQL do próprio módulo cita o índice."""
import re
import sqlite3
from dataclasses import replace

import pytest

from middleware.brasil import abrigados, abrigos, aprovacoes, db, pedidos
from middleware.brasil.config import carregar

# (nome, tabela, colunas na ordem do índice)
INDICES = [
    pytest.param("pedidos_abrigo_item", "pedidos", ["abrigo_id", "item_id"], id="pedidos_abrigo_item"),
    pytest.param("pedidos_estado_recebido", "pedidos", ["estado", "recebido_em", "abrigo_id"], id="pedidos_estado_recebido"),
    pytest.param("pedidos_fonte", "pedidos", ["fonte_abrigo_id", "enviado_em"], id="pedidos_fonte"),
    pytest.param("abrigo_aprovacoes_log_regional_abrigo", "abrigo_aprovacoes_log", ["regional_id", "abrigo_id"],
                 id="abrigo_aprovacoes_log_regional_abrigo"),
    pytest.param("abrigos_gestor", "abrigos", ["gestor_id"], id="abrigos_gestor"),
    pytest.param("buscas_abrigados_log_user", "buscas_abrigados_log", ["user_id", "buscado_em"], id="buscas_abrigados_log_user"),
    pytest.param("classifications_log_crisis", "classifications_log", ["crisis_id", "classified_at"],
                 id="classifications_log_crisis"),
]
NOMES = [p.values[0] for p in INDICES]

# Consultas que não têm constante no módulo: o relatório de recebidos do período (ainda não existe nesta base) e a
# leitura da severidade no início da campanha (assistentes.py, `situacao`).
RECEBIDOS_DO_PERIODO = ("SELECT abrigo_id, COUNT(*) FROM pedidos WHERE estado='recebido' AND recebido_em >= ? "
                        "AND recebido_em < ? GROUP BY abrigo_id")
SEVERIDADE_NO_INICIO = ("SELECT severity FROM classifications_log WHERE crisis_id=? AND classified_at <= ? "
                        "ORDER BY classified_at DESC LIMIT 1")

# (índice que a consulta tem de usar, a consulta, os parâmetros)
CONSULTAS = [
    pytest.param("pedidos_abrigo_item", pedidos.SQL_ABERTO, (1, 1), id="pedido-aberto-do-item"),
    pytest.param("pedidos_abrigo_item", pedidos.SQL_A_CAMINHO, (1, 1), id="soma-a-caminho-do-item"),
    pytest.param("pedidos_estado_recebido", RECEBIDOS_DO_PERIODO, ("2026-12-09", "2026-12-16"), id="recebidos-do-periodo"),
    pytest.param("pedidos_fonte", pedidos.SQL_SAIDAS, (1, pedidos.LIMITE_SAIDAS), id="o-que-saiu"),
    pytest.param("abrigo_aprovacoes_log_regional_abrigo", aprovacoes._SQL_ENDERECO_ALTERADO, (), id="endereco-alterado"),
    pytest.param("abrigos_gestor", abrigos.SQL_MEUS, (1,), id="abrigos-do-gestor"),
    pytest.param("buscas_abrigados_log_user", abrigados.SQL_BUSCAS_RECENTES, (1, "2026-12-16T10:00:00"), id="buscas-recentes"),
    pytest.param("classifications_log_crisis", SEVERIDADE_NO_INICIO, ("crise-1", "2026-12-16T10:00:00"),
                 id="severidade-no-inicio-da-campanha"),
]


def esquema_antigo() -> str:
    """O esquema como era antes desta mudança: o de hoje sem os sete `CREATE INDEX`."""
    nomes = "|".join(re.escape(n) for n in NOMES)
    return re.sub(rf"CREATE INDEX IF NOT EXISTS (?:{nomes})\b[^;]*;", "", db.ESQUEMA)


def indice(conn, nome):
    """(tabela, colunas, sql) do índice, ou None se o banco não o tem."""
    achado = conn.execute("SELECT tbl_name, sql FROM sqlite_master WHERE type='index' AND name=?", (nome,)).fetchone()
    if achado is None:
        return None
    colunas = [r[0] for r in conn.execute("SELECT name FROM pragma_index_info(?) ORDER BY seqno", (nome,))]
    return achado[0], colunas, achado[1]


@pytest.fixture
def banco_novo(ambiente):
    conn = db.conectar(carregar())
    yield conn
    conn.close()


@pytest.fixture
def banco_antigo(ambiente):
    """Um banco criado antes da mudança (sem os índices), que só depois é aberto por db.conectar."""
    cfg = replace(carregar(), db_path=str(ambiente / "antigo.db"))
    antigo = sqlite3.connect(cfg.db_path)
    antigo.executescript(esquema_antigo())
    antigo.commit()
    assert [n for n in NOMES if indice(antigo, n)] == []  # o ajudante de fato tira os índices
    antigo.close()
    conn = db.conectar(cfg)
    yield conn
    conn.close()


@pytest.mark.parametrize("nome,tabela,colunas", INDICES)
def test_indice_existe_no_banco_novo_na_tabela_e_nas_colunas_combinadas(banco_novo, nome, tabela, colunas):
    achado = indice(banco_novo, nome)
    assert achado is not None, f"falta o índice {nome}"
    assert achado[:2] == (tabela, colunas)


@pytest.mark.parametrize("nome,tabela,colunas", INDICES)
def test_indice_chega_ao_banco_que_ja_existia_quando_a_api_o_abre(banco_antigo, nome, tabela, colunas):
    achado = indice(banco_antigo, nome)
    assert achado is not None, f"falta o índice {nome}"
    assert achado[:2] == (tabela, colunas)


def test_indice_de_pedidos_por_origem_so_cobre_as_linhas_com_origem(banco_novo):
    achado = indice(banco_novo, "pedidos_fonte")
    assert achado is not None
    assert " ".join(achado[2].upper().split()).endswith("WHERE FONTE_ABRIGO_ID IS NOT NULL")


@pytest.mark.parametrize("nome,sql,parametros", CONSULTAS)
def test_consulta_do_modulo_usa_o_indice_feito_para_ela(banco_novo, nome, sql, parametros):
    plano = [r["detail"] for r in banco_novo.execute("EXPLAIN QUERY PLAN " + sql, parametros)]
    assert [d for d in plano if f"INDEX {nome}" in d], plano
