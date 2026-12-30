"""Tabelas e vista do estoque por cobertura (ADR 0019 e 0020): só acréscimo, e chegam a um banco que já existia."""
import json
import sqlite3
from pathlib import Path

import pytest

from middleware.brasil import db
from middleware.brasil.config import carregar
from middleware.brasil.merge_brasil import ORDEM, REFERENCIAS

ANTES = json.loads((Path(__file__).parent / "fixtures" / "esquema_antes_cobertura.json").read_text(encoding="utf-8"))
NOVAS = {"itens_tipo", "abrigo_estoque", "estoque_contagens", "abrigo_taxas", "abrigo_margem", "pedido_saidas",
         "pedido_recebimentos", "pedido_contestacoes", "abrigos_aparencia", "fontes_config"}
T = "2026-12-28T12:00:00+00:00"


@pytest.fixture
def cfg(ambiente):
    return carregar()


@pytest.fixture
def conn(cfg):
    c = db.conectar(cfg)
    c.execute("INSERT INTO users (id, email, password_hash, role) VALUES (1, 'g@teste.br', 'x', 'gestor_abrigo')")
    c.executemany("INSERT INTO abrigos (id, gestor_id, nome, endereco, lat, lon, capacidade, tipo) "
                  "VALUES (?, 1, ?, 'Rua Fictícia', -30, -51, 100, 'temporario')", [(1, "A"), (2, "B")])
    yield c
    c.close()


def item(conn, nome):
    return conn.execute("SELECT id FROM itens WHERE nome=?", (nome,)).fetchone()[0]


def tabelas(c):
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}


def dados(c):
    return {linha for linha in c.iterdump() if linha.startswith("INSERT") and "sqlite_sequence" not in linha}


def test_so_entram_as_tabelas_novas_e_nenhuma_outra_muda(conn):
    assert tabelas(conn) - set(ANTES) == NOVAS
    for tabela, colunas in ANTES.items():
        assert [list(r)[1:] for r in conn.execute(f"PRAGMA table_info({tabela})")] == colunas, tabela


def test_um_banco_de_antes_ganha_as_tabelas_sem_perder_nem_mudar_dado(cfg):
    inicio, fim = db.ESQUEMA.index("-- estoque por cobertura (ADR 0019)"), db.ESQUEMA.index("-- índices medidos (ADR 0016)")
    antigo = sqlite3.connect(cfg.db_path)
    antigo.executescript(db.ESQUEMA[:inicio] + db.ESQUEMA[fim:])
    assert tabelas(antigo) == set(ANTES)  # o banco de fato é o de antes
    antigo.executescript("""
        INSERT INTO users (id, email, password_hash, role) VALUES (1, 'g@teste.br', 'x', 'gestor_abrigo');
        INSERT INTO abrigos (id, gestor_id, nome, lat, lon, capacidade, tipo) VALUES (1, 1, 'A', -30, -51, 100, 'temporario');
        INSERT INTO abrigo_itens (abrigo_id, item_id, status, quantidade) VALUES (1, 3, 'urgente', 300);
        INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado) VALUES (1, 3, 300, 'a_caminho');""")
    antes = dados(antigo)
    assert any("abrigo_itens" in linha for linha in antes)
    antigo.close()
    novo = db.conectar(cfg)
    try:
        assert antes <= dados(novo)
        assert all("itens_tipo" in linha or "abrigo_estoque" in linha for linha in dados(novo) - antes)
        assert tabelas(novo) == set(ANTES) | NOVAS
        assert novo.execute("SELECT COUNT(*) FROM itens_tipo").fetchone()[0] == 17
        assert novo.execute("SELECT estado FROM vista_pedidos").fetchone()[0] == "a_caminho"
        assert [tuple(x) for x in novo.execute("SELECT estoque, status_manual, pedida FROM abrigo_estoque")] == [(None, "urgente", 300)]
    finally:
        novo.close()


def test_as_sete_entram_no_merge_depois_do_que_referenciam(conn):
    for tabela in NOVAS:
        chaves = {r["from"]: r["table"] for r in conn.execute(f"PRAGMA foreign_key_list({tabela})")}
        assert REFERENCIAS[tabela] == chaves, tabela
        for alvo in set(chaves.values()) - {"users"}:
            assert ORDEM.index(alvo) < ORDEM.index(tabela), (tabela, alvo)


def test_tipo_e_taxa_de_fabrica(conn):
    linhas = {r["nome"]: tuple(r)[1:] for r in conn.execute(
        "SELECT i.nome, t.tipo, t.base, t.taxa, t.extra_saude FROM itens_tipo t JOIN itens i ON i.id = t.item_id "
        "WHERE t.situacao = 'aprovado'")}
    so_pedido = ("so_pedido", None, None, 0)
    assert linhas == {
        "Água": ("consumo_dia", "pessoa", 15, 5),
        # sem valor inventado: a taxa fica vazia até o João dar o número com a fonte
        "Alimentos": ("consumo_dia", "pessoa", None, 0), "Cesta básica": ("consumo_dia", "pessoa", None, 0),
        "Roupas": ("por_pessoa", "pessoa", None, 0),
        "Colchões": ("por_pessoa", "pessoa", 1, 0), "Cobertores": ("por_pessoa", "pessoa", 1, 0),
        **{n: ("consumo_dia", "abrigo", None, 0) for n in ("Gasolina", "Etanol", "Diesel", "AVGAS")},
        **{n: so_pedido for n in ("Equipe de saúde", "Bombeiros", "Polícia", "Carro", "Caminhão", "Ambulância", "Ferramentas")},
    }
    assert "Sphere" in conn.execute("SELECT fonte FROM itens_tipo WHERE item_id=?", (item(conn, "Água"),)).fetchone()[0]


def test_abrir_de_novo_nao_desfaz_uma_decisao_e_poe_na_fila_o_item_de_gestor(cfg, conn):
    agua = item(conn, "Água")
    conn.execute("UPDATE itens_tipo SET taxa=20, fonte='outra' WHERE item_id=?", (agua,))
    conn.execute("INSERT INTO itens (nome, nome_busca, grupo, unidade, criado_por) VALUES ('Fralda','fralda','sustento','pacotes',1)")
    conn.commit()
    conn.executescript(db.ESQUEMA)
    assert conn.execute("SELECT taxa, fonte FROM itens_tipo WHERE item_id=?", (agua,)).fetchone()[:] == (20, "outra")
    assert conn.execute("SELECT tipo, situacao, taxa FROM itens_tipo WHERE item_id=?", (item(conn, "Fralda"),)).fetchone()[:] \
        == ("so_pedido", "pendente", None)
    assert conn.execute("SELECT COUNT(*) FROM itens_tipo").fetchone()[0] == 18


@pytest.mark.parametrize("sql", [
    "INSERT INTO abrigo_estoque (abrigo_id, item_id, estoque, estoque_em) VALUES (1, 1, -1, :t)",
    "INSERT INTO abrigo_estoque (abrigo_id, item_id, estoque) VALUES (1, 1, 5)",  # estoque sem a hora não dá para estimar
    "INSERT INTO abrigo_estoque (abrigo_id, item_id, pedida) VALUES (1, 1, 0)",
    "INSERT INTO abrigo_estoque (abrigo_id, item_id, status_manual) VALUES (1, 1, 'pessimo')",
    "INSERT INTO abrigo_taxas (abrigo_id, item_id, taxa, extra_saude, por, em) VALUES (1, 1, 0, 0, 1, :t)",
    "INSERT INTO abrigo_margem (abrigo_id, margem, por, em) VALUES (1, 0, 1, :t)",  # a margem é sempre para mais
    "INSERT INTO abrigo_margem (abrigo_id, margem, por, em) VALUES (1, 1.1, 1, :t)",
    "INSERT INTO pedido_saidas (pedido_id, urgente, prazo, saiu_em, expirou_em) VALUES (1, 1, :t, :t, :t)",
    "INSERT INTO pedido_recebimentos (pedido_id, enviada, recebida, por, em) VALUES (1, 200, -1, 1, :t)",
    "INSERT INTO pedido_contestacoes (pedido_id, extra, motivo, por, em) VALUES (1, 0, 'x', 1, :t)",
    "INSERT INTO pedido_contestacoes (pedido_id, extra, motivo, por, em, aceita) VALUES (1, 5, 'x', 1, :t, 1)",  # sem quem decidiu
    "UPDATE itens_tipo SET tipo='consumo_dia', base=NULL WHERE item_id=1",
    "UPDATE itens_tipo SET situacao='juntado', juntado_em=NULL WHERE item_id=1",
    "UPDATE itens_tipo SET situacao='juntado', juntado_em=1 WHERE item_id=1",  # nele mesmo
    "UPDATE itens_tipo SET tipo='por_pessoa', base='abrigo' WHERE item_id=1",
    "UPDATE itens_tipo SET tipo='so_pedido', base=NULL, taxa=5 WHERE item_id=1",
])
def test_o_banco_recusa_o_que_nao_faz_sentido(conn, sql):
    conn.execute("INSERT INTO pedidos (id, abrigo_id, item_id, quantidade) VALUES (1, 1, 1, 200)")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute(sql, {"t": T})


def test_a_vista_mostra_aguardando_saida_ate_o_saiu(conn):
    agua = item(conn, "Água")
    conn.executemany("INSERT INTO pedidos (id, abrigo_id, item_id, quantidade, estado) VALUES (?, 1, ?, 200, ?)",
                     [(1, agua, "aberto"), (2, agua, "a_caminho"), (3, agua, "a_caminho"), (4, agua, "a_caminho"),
                      (5, agua, "cancelado")])
    conn.execute("INSERT INTO pedido_saidas (pedido_id, urgente, prazo) VALUES (2, 1, ?)", (T,))
    conn.execute("INSERT INTO pedido_saidas (pedido_id, urgente, prazo, saiu_em, saiu_por) VALUES (3, 0, ?, ?, 1)", (T, T))
    conn.execute("INSERT INTO pedido_saidas (pedido_id, urgente, prazo, expirou_em) VALUES (5, 1, ?, ?)", (T, T))
    assert dict(tuple(r) for r in conn.execute("SELECT id, estado FROM vista_pedidos")) == {
        1: "aberto", 2: "aguardando_saida", 3: "a_caminho",
        4: "a_caminho",  # do centro ou de doador, e todo envio anterior a esta mudança: sem linha em pedido_saidas
        5: "cancelado"}


def test_a_vista_tem_todas_as_colunas_de_pedidos(conn):
    def colunas(nome):
        return [r[1] for r in conn.execute(f"PRAGMA table_info({nome})")]
    assert colunas("vista_pedidos") == colunas("pedidos") + ["saida_urgente", "saida_prazo", "saiu_em", "saida_expirou_em"]
