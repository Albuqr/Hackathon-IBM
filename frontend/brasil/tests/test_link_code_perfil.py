"""O perfil do voluntário, num banco antigo sem link_code, grava o código que mostra (antes, o ALTER com UNIQUE falhava calado)."""
import sqlite3


def test_perfil_em_banco_antigo_grava_o_codigo_que_mostra(front, tmp_path, monkeypatch):
    import app as crisis_app
    antigo = tmp_path / "antigo.db"
    db = sqlite3.connect(antigo)
    # a tabela users do init_db.py, sem a coluna link_code
    db.execute("""CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
                  role TEXT, name TEXT, phone TEXT, telegram_id INTEGER, username TEXT, skills TEXT DEFAULT '[]',
                  languages TEXT DEFAULT '[]', lat REAL DEFAULT 0, lon REAL DEFAULT 0, radius_km REAL DEFAULT 500,
                  org_name TEXT, org_cnpj TEXT, available BOOLEAN DEFAULT 1, approved BOOLEAN DEFAULT 1, created_at TEXT)""")
    db.execute("INSERT INTO users (id, email, password_hash, role, name) VALUES (1, 'a@x.org', 'h', 'volunteer', 'Ana Fictícia')")
    db.commit()
    monkeypatch.setattr(crisis_app, "DB", str(antigo))
    monkeypatch.setattr(crisis_app, "api_get", lambda *a, **k: [])
    cli, _ = front
    with cli.session_transaction() as s:
        s["user_id"], s["role"], s["name"] = 1, "volunteer", "Ana Fictícia"
    html = cli.get("/volunteer/profile").get_data(as_text=True)
    [(codigo,)] = db.execute("SELECT link_code FROM users WHERE id=1")
    assert codigo and codigo in html
    assert ("idx_users_link_code", 1) in [(r[1], r[2]) for r in db.execute("PRAGMA index_list(users)")]
    db.close()
