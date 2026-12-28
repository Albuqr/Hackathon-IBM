"""O get_db acrescenta link_code a um banco antigo: SQLite não aceita ADD COLUMN com UNIQUE, então o único vem num índice."""
import os
import sqlite3
import subprocess
import sys

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def test_banco_antigo_ganha_link_code_unico(app_db, tmp_path, monkeypatch):
    antigo = tmp_path / "antigo.db"
    c = sqlite3.connect(antigo)
    c.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT, role TEXT)")
    c.execute("CREATE TABLE missions (id INTEGER PRIMARY KEY)")
    c.commit(); c.close()
    monkeypatch.setattr(app_db, "DB", str(antigo))
    db = app_db.get_db()
    assert "link_code" in [r[1] for r in db.execute("PRAGMA table_info(users)")]
    db.execute("INSERT INTO users (email, role, link_code) VALUES ('a@x.org', 'volunteer', 'ABC123')")
    try:
        db.execute("INSERT INTO users (email, role, link_code) VALUES ('b@x.org', 'volunteer', 'ABC123')")
        repetiu = True
    except sqlite3.IntegrityError:
        repetiu = False
    assert not repetiu, "dois usuários com o mesmo link_code"


def test_init_db_poe_link_code_unico_num_banco_antigo(tmp_path):
    (tmp_path / "data").mkdir()
    db = sqlite3.connect(tmp_path / "data" / "crisis.db")
    db.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE, password_hash TEXT, role TEXT, name TEXT)")
    db.commit()
    for _ in range(2):  # rodar de novo não falha
        subprocess.run([sys.executable, os.path.join(RAIZ, "init_db.py")], cwd=tmp_path, check=True, capture_output=True)
    assert "link_code" in [r[1] for r in db.execute("PRAGMA table_info(users)")]
    assert ("idx_users_link_code", 1) in [(r[1], r[2]) for r in db.execute("PRAGMA index_list(users)")]
    db.close()
