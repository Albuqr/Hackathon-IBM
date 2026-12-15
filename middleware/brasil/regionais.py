"""Gestor Regional (ADR 0010).

Todo mundo se cadastra sozinho; o Regional nasce "pendente" e, até ser confirmado, só vê o próprio status
(`GET /regional/eu`). Quem confirma está num lugar só, `acesso.QUEM_CONFIRMA_REGIONAL`.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from . import db
from .acesso import PAPEL_REGIONAL as PAPEL, QUEM_CONFIRMA_REGIONAL, Acesso
from .config import Config

SQL_PENDENTES = (
    "SELECT u.id, u.name, u.email, r.orgao, r.criado_em FROM regionais r JOIN users u ON u.id = r.user_id "
    "WHERE r.status = 'pendente' AND u.role = ? ORDER BY r.criado_em, u.id"
)

SQL_E_REGIONAL = "SELECT 1 FROM regionais r JOIN users u ON u.id = r.user_id WHERE r.user_id = ? AND u.role = ?"


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    regional = acesso.exige(PAPEL)
    confirmador = acesso.exige(*QUEM_CONFIRMA_REGIONAL)

    @r.get("/admin/regionais")
    def pendentes(u: dict = Depends(confirmador)):
        """Regionais esperando confirmação, mais antigos primeiro."""
        conn = db.conectar(cfg)
        try:
            return [dict(x) for x in conn.execute(SQL_PENDENTES, (PAPEL,))]
        finally:
            conn.close()

    @r.post("/admin/regionais/{uid}/confirmar")
    def confirmar(uid: int, u: dict = Depends(confirmador)):
        conn = db.conectar(cfg)
        try:
            # a linha sozinha não basta: só quem tem o papel de Regional é confirmado (ADR 0010)
            if not conn.execute(SQL_E_REGIONAL, (uid, PAPEL)).fetchone():
                raise HTTPException(404, "Regional não encontrado")
            conn.execute(
                "UPDATE regionais SET status='confirmado', confirmado_por=?, confirmado_em=? WHERE user_id=? AND status='pendente'",
                (u["id"], datetime.now(timezone.utc).isoformat(), uid))
            conn.commit()
            return dict(conn.execute("SELECT user_id AS id, status, confirmado_em FROM regionais WHERE user_id=?", (uid,)).fetchone())
        finally:
            conn.close()

    @r.get("/regional/eu")
    def eu(u: dict = Depends(regional)):
        """O próprio status. É a única rota que um Regional pendente alcança."""
        conn = db.conectar(cfg)
        try:
            linha = conn.execute("SELECT status, orgao FROM regionais WHERE user_id=?", (u["id"],)).fetchone()
            if not linha:
                raise HTTPException(404, "Cadastro de Regional não encontrado")
            return dict(linha)
        finally:
            conn.close()

    return r
