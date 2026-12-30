"""Prepara o banco publicado para a equipe testar: as contas de teste com senha própria, a semente fictícia (abrigos,
pessoas, estoque, Regionais, centro, pedidos e ONGs), as crises de verdade das fontes e duas campanhas da ONG de teste.

Uso: BRASIL_DB_PATH=... python -m middleware.brasil.contas_demo  (a senha é pedida na tela e não aparece)
Só roda em banco sem nenhuma conta, para nunca apagar nem trocar o que já existe. Se faltar o banco ou a senha for
curta, também recusa sem gravar nada. Não liga o login de teste.
"""
import getpass
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import db, ingestao
from .config import ConfigInvalida, carregar
from .semear_teste import abrigos_teste, centro_teste, ong_teste, pedidos_teste, regionais_teste, voluntarios

SENHA_MINIMA = 12
CAMPANHAS = 2


def _tem_contas(caminho: str) -> bool:
    """Só leitura, e só se o arquivo existe. Erro ao ler sobe e para o comando: nunca conta como banco vazio."""
    if not os.path.exists(caminho):
        return False
    conn = sqlite3.connect(Path(caminho).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone():
            return False
        return conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None
    finally:
        conn.close()


def preparar(cfg, senha: str, fontes: dict | None = None) -> dict:
    """Devolve só contagens e as fontes que falharam."""
    from . import rotas
    agora = datetime.now(timezone.utc)
    ids = {perfil: rotas.usuario_teste(perfil)["id"] for perfil in rotas.USUARIOS_TESTE}
    conn = db.conectar(cfg)
    try:
        conn.executemany("UPDATE users SET password_hash=? WHERE id=?", [(rotas._hash(senha), uid) for uid in ids.values()])
        conn.commit()
    finally:
        conn.close()
    voluntarios(cfg)
    abrigos = abrigos_teste(cfg, agora)
    regionais_teste(cfg)
    centro = centro_teste(cfg)
    pedidos_teste(cfg, centro)
    ong_teste(cfg, agora)
    rel = ingestao.executar(cfg, ingestao.fontes_padrao() if fontes is None else fontes, agora=agora)
    falhas = sorted(nome for nome, r in rel["fontes"].items() if not r["ok"])
    campanhas = _campanhas(cfg, ids["ong"], ids["voluntario"], agora)
    return {"contas": len(ids), "abrigos": abrigos["abrigos"], "pessoas": abrigos["pessoas"], "crises": rel["gravadas"],
            "campanhas": campanhas, "fontes_com_falha": falhas}


def _campanhas(cfg, ong: int, voluntaria: int, agora: datetime) -> int:
    """Cria as campanhas da ONG de teste para as crises ativas mais graves, as do RS primeiro."""
    conn = db.conectar(cfg)
    try:
        crises = conn.execute(
            """SELECT id, title FROM crises WHERE verificacao!='descartada' AND (expira_em IS NULL OR expira_em>?)
               ORDER BY (uf='RS') DESC, severity DESC, id LIMIT ?""", (ingestao.iso(agora), CAMPANHAS)).fetchall()
        for c in crises:
            cid = conn.execute("INSERT INTO campaigns (org_id, title, crisis_id, status, created_at) VALUES (?,?,?,'active',?)",
                               (ong, f"Campanha: {c['title']}", c["id"], agora.isoformat())).lastrowid
            conn.execute("INSERT INTO campaign_volunteers (campaign_id, volunteer_id, status, added_at) VALUES (?,?,'selected',?)",
                         (cid, voluntaria, agora.isoformat()))
        conn.commit()
        return len(crises)
    finally:
        conn.close()


def main():
    if not os.environ.get("BRASIL_DB_PATH"):
        sys.exit("defina BRASIL_DB_PATH (o banco da equipe)")
    os.environ["BRASIL_INGESTAO_AUTO_MIN"] = "0"  # importar as rotas ligaria aqui uma segunda coleta automática
    try:
        cfg = carregar()
    except ConfigInvalida as e:
        sys.exit(str(e))
    if _tem_contas(cfg.db_path):
        sys.exit(f"{cfg.db_path} já tem contas; aponte BRASIL_DB_PATH para um arquivo novo")
    senha = getpass.getpass(f"Senha das contas de teste ({SENHA_MINIMA}+ caracteres): ")
    if len(senha) < SENHA_MINIMA:
        sys.exit(f"a senha precisa de pelo menos {SENHA_MINIMA} caracteres")
    if getpass.getpass("Repita a senha: ") != senha:
        sys.exit("as senhas não são iguais")
    from . import rotas
    resumo = preparar(cfg, senha)
    print(f"contas prontas em {cfg.db_path}")
    print("contas (todas com a senha que você digitou): " + ", ".join(u["email"] for u in rotas.USUARIOS_TESTE.values()))
    print("abrigos: {abrigos}, pessoas: {pessoas}, crises: {crises}, campanhas: {campanhas}".format(**resumo))
    if resumo["fontes_com_falha"]:
        print("fontes que falharam: " + ", ".join(resumo["fontes_com_falha"]))


if __name__ == "__main__":
    main()
