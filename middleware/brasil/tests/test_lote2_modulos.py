"""Lote 2, passo 0: módulos novos já ligados à API e o escopo da ONG (ADR 0017 e 0018)."""
import re
import sqlite3
from pathlib import Path

import pytest
from fastapi import HTTPException

from middleware.brasil import db, ong


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    c.executescript(db.ESQUEMA)
    yield c
    c.close()


def _cena(c):
    """ONG 1 e ONG 2, um gestor; abrigos: 1 criado pela ONG 1, 2 trazido e ainda nela, 3 trazido que saiu, 4 da ONG 2,
    5 sem ONG, 6 centro ligado por engano à ONG 1 (não pode aparecer)."""
    for email, papel in [("ong1@x.org", "org"), ("ong2@x.org", "org"), ("g@x.org", "gestor_abrigo")]:
        c.execute("INSERT INTO users (email, password_hash, role, name) VALUES (?, 'h', ?, ?)", (email, papel, email))
    for i, gestor in enumerate([1, 3, 3, 2, 3, 3], start=1):
        c.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (?, ?, -30, -51, 10, 'temporario')",
                  (gestor, f"Abrigo {i}"))
    c.execute("INSERT INTO centros (abrigo_id) VALUES (6)")
    linhas = [(1, 1, "criado", None), (2, 1, "trazido", None), (3, 1, "trazido", "2026-12-16T10:00:00+00:00"),
              (4, 2, "criado", None), (6, 1, "criado", None)]
    c.executemany("INSERT INTO ong_abrigos (abrigo_id, ong_id, relacao, desde, encerrado_em) "
                  "VALUES (?, ?, ?, '2026-12-01T10:00:00+00:00', ?)", linhas)


def test_abrigo_criado_pela_ong_nao_encerra(conn):
    _cena(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE ong_abrigos SET encerrado_em='2026-12-16' WHERE abrigo_id=1")


def test_abrigos_da_ong_so_o_vinculo_atual_sem_centro_nem_de_outra_ong(conn):
    _cena(conn)
    assert [(a["id"], a["relacao"]) for a in ong.abrigos_da_ong(conn, 1)] == [(1, "criado"), (2, "trazido")]
    assert [a["id"] for a in ong.abrigos_da_ong(conn, 2)] == [4]
    assert ong.abrigos_da_ong(conn, 3) == []


@pytest.mark.parametrize("abrigo_id", [3, 4, 5, 6, 99], ids=["saiu", "outra-ong", "sem-ong", "centro", "inexistente"])
def test_abrigo_da_ong_fora_do_vinculo_atual_e_o_mesmo_404(conn, abrigo_id):
    _cena(conn)
    with pytest.raises(HTTPException) as e:
        ong.abrigo_da_ong(conn, abrigo_id, {"id": 1})
    assert (e.value.status_code, e.value.detail) == (404, "Abrigo não encontrado")


def test_abrigo_da_ong_devolve_o_abrigo_com_a_relacao(conn):
    _cena(conn)
    a = ong.abrigo_da_ong(conn, 2, {"id": 1})
    assert (a["id"], a["nome"], a["relacao"]) == (2, "Abrigo 2", "trazido")


def test_modulos_novos_estao_ligados_na_api(api):
    _, rotas = api  # a fixture `api` dá o ambiente que a importação de rotas exige
    fonte = Path(rotas.__file__).read_text(encoding="utf-8")
    for nome in ("busca_regional", "ong", "ong_visao", "ong_pedidos"):
        assert re.search(rf"include_router\({nome}\.criar_router\(CFG, ACESSO\)\)", fonte), nome


def test_abrigo_do_gestor_diz_a_ong_e_a_relacao_so_com_vinculo_atual(conn):
    from middleware.brasil.abrigos import completo
    _cena(conn)
    conn.execute("UPDATE users SET org_name='ONG Um' WHERE id=1")

    def linha(i):
        return dict(conn.execute("SELECT * FROM vista_abrigos WHERE id=?", (i,)).fetchone())

    assert completo(conn, linha(2))["ong"] == {"nome": "ONG Um", "relacao": "trazido"}
    assert completo(conn, linha(1))["ong"] == {"nome": "ONG Um", "relacao": "criado"}
    assert completo(conn, linha(3))["ong"] is None  # saiu da ONG
    assert completo(conn, linha(5))["ong"] is None  # nunca teve ONG
