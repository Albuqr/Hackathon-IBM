"""A ONG e os abrigos dela (ADR 0018): escopo, convites e gestores.

`abrigos_da_ong` e `abrigo_da_ong` são os únicos lugares que leem `ong_abrigos` para a ONG: os dois filtram pelo vínculo
atual (`encerrado_em IS NULL`) e passam por `vista_abrigos`, então nem abrigo que saiu da ONG nem centro aparecem.
"""
from fastapi import APIRouter, HTTPException

from .acesso import Acesso
from .config import Config

SQL_ABRIGOS_DA_ONG = (
    "SELECT a.*, o.relacao, o.desde FROM ong_abrigos o JOIN vista_abrigos a ON a.id = o.abrigo_id "
    "WHERE o.ong_id = ? AND o.encerrado_em IS NULL ORDER BY a.id")
SQL_ABRIGO_DA_ONG = (
    "SELECT a.*, o.relacao, o.desde FROM ong_abrigos o JOIN vista_abrigos a ON a.id = o.abrigo_id "
    "WHERE o.abrigo_id = ? AND o.ong_id = ? AND o.encerrado_em IS NULL")


def abrigos_da_ong(conn, ong_id: int) -> list[dict]:
    """Os abrigos com vínculo atual com esta ONG, com `relacao` e `desde`."""
    return [dict(r) for r in conn.execute(SQL_ABRIGOS_DA_ONG, (ong_id,))]


def abrigo_da_ong(conn, abrigo_id: int, u: dict) -> dict:
    """O abrigo, se tem vínculo atual com esta ONG. Inexistente, de outra ONG, sem ONG, que saiu ou centro → o mesmo 404."""
    r = conn.execute(SQL_ABRIGO_DA_ONG, (abrigo_id, u["id"])).fetchone()
    if not r:
        raise HTTPException(404, "Abrigo não encontrado")
    return dict(r)


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    return APIRouter()
