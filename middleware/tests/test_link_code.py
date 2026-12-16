"""O get_db acrescenta link_code a um banco antigo: SQLite não aceita ADD COLUMN com UNIQUE, então o único vem num índice."""
import sqlite3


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
