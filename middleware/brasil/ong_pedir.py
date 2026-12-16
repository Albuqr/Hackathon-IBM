"""A ONG pede um item para vários abrigos dela de uma vez (ADR 0018).

Tudo ou nada, numa transação: confere todos os abrigos e só então marca. A tela manda o que a pessoa viu de cada um; se algo
mudou desde então, 409 e nada é gravado. O pedido nunca diminui o que o gestor pediu (fica o maior), então repetir não dobra.
O que nasce é um pedido comum (ADR 0012): `pedidos.marcar` grava o item e abre o que falta, já descontado o que está a
caminho, e o gestor confirma a chegada. `ong_pedidos` guarda o que a ONG pediu, para o gestor ver quem mexeu no item.
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, estoque, ong, pedidos
from .acesso import Acesso
from .config import Config

ABRIGOS_POR_PEDIDO = 100
SOBRANDO = "O item está sobrando neste abrigo; quem decide é o gestor."
NAO_RECEBE = "Um dos abrigos está inativo ou sem gestor. Nada foi pedido; confira de novo."
MUDOU = "O item mudou em um dos abrigos desde a conferência. Nada foi pedido; confira de novo."

# um item em cada abrigo que pode receber pedido: sem gestor ninguém confirmaria a chegada, e o inativo não recebe
SQL_SITUACAO = (
    "SELECT a.id AS abrigo_id, a.nome, ai.status, ai.quantidade, (SELECT COALESCE(SUM(p.quantidade), 0) FROM pedidos p "
    "WHERE p.abrigo_id = a.id AND p.item_id = :item AND p.estado = 'a_caminho') AS a_caminho "
    "FROM ong_abrigos o JOIN vista_abrigos a ON a.id = o.abrigo_id "
    "LEFT JOIN abrigo_itens ai ON ai.abrigo_id = a.id AND ai.item_id = :item "
    "WHERE o.ong_id = :ong AND a.ativo = 1 AND a.gestor_id != o.ong_id ORDER BY a.nome, a.id"
)


class Visto(BaseModel):
    """A linha da situação como a pessoa a viu; os três campos são obrigatórios, mesmo vazios."""
    status: Literal["urgente", "precisa", "ok", "sobrando"] | None
    quantidade: float | None
    a_caminho: float


class ParaAbrigo(BaseModel):
    abrigo_id: int
    quantidade: float = Field(gt=0, le=1_000_000_000, allow_inf_nan=False)
    visto: Visto


class PedidoDaOng(BaseModel):
    item_id: int
    prioridade: Literal["precisa", "urgente"] = "precisa"
    abrigos: list[ParaAbrigo] = Field(min_length=1, max_length=ABRIGOS_POR_PEDIDO)


def situacao(conn, item_id: int, ong_id: int) -> list[dict]:
    """O item em cada abrigo da ONG que pode receber pedido, em ordem de nome. Nada além deste item."""
    return [{**dict(x), "pode_pedir": x["status"] != "sobrando", "motivo": SOBRANDO if x["status"] == "sobrando" else None}
            for x in conn.execute(SQL_SITUACAO, {"item": item_id, "ong": ong_id})]


def _conferir(conn, p: ParaAbrigo, linha: dict | None, ong_id: int):
    """O abrigo é da ONG (senão 404), pode receber e está como a pessoa viu (senão 409)."""
    if linha is None:
        ong.abrigo_da_ong(conn, p.abrigo_id, ong_id)
        raise HTTPException(409, NAO_RECEBE)
    if p.visto.model_dump() != {k: linha[k] for k in ("status", "quantidade", "a_caminho")}:
        raise HTTPException(409, MUDOU)
    if not linha["pode_pedir"]:
        raise HTTPException(409, SOBRANDO)


def _como_fica(linha: dict, prioridade: str, quantidade: float) -> tuple[str, float]:
    """Já em Urgente ou Precisa: a maior quantidade, e a prioridade só sobe. Fora da lista ou OK: o que a ONG pediu."""
    if linha["status"] not in pedidos.PRECISA:
        return prioridade, quantidade
    return "urgente" if "urgente" in (linha["status"], prioridade) else "precisa", max(linha["quantidade"] or 0, quantidade)


def pedir(conn, d: PedidoDaOng, ong_id: int) -> dict:
    """Grava o pedido em todos os abrigos ou em nenhum. Devolve como o item ficou em cada um."""
    if len({p.abrigo_id for p in d.abrigos}) != len(d.abrigos):
        raise HTTPException(422, "O mesmo abrigo aparece duas vezes")
    agora = ong.abrir(conn, ong_id)
    item = estoque.obter_item(conn, d.item_id)
    linhas = {x["abrigo_id"]: x for x in situacao(conn, d.item_id, ong_id)}
    for p in d.abrigos:
        _conferir(conn, p, linhas.get(p.abrigo_id), ong_id)
        estoque.validar(item, d.prioridade, p.quantidade)
    ficou = []
    for p in d.abrigos:
        status, quantidade = _como_fica(linhas[p.abrigo_id], d.prioridade, p.quantidade)
        pedidos.marcar(conn, p.abrigo_id, d.item_id, status, quantidade)
        conn.execute("INSERT INTO ong_pedidos (ong_id, abrigo_id, item_id, status, quantidade, em) VALUES (?,?,?,?,?,?)",
                     (ong_id, p.abrigo_id, d.item_id, d.prioridade, p.quantidade, agora))
        ficou.append({"abrigo_id": p.abrigo_id, "status": status, "quantidade": quantidade})
    conn.commit()
    return {"abrigos": ficou}


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    da_ong = acesso.exige(ong.PAPEL_ONG)

    @r.get("/ong/itens")
    def itens(q: str = "", u: dict = Depends(da_ong)):
        """Procura na lista compartilhada; a ONG não cria item."""
        conn = db.conectar(cfg)
        try:
            return estoque.procurar_itens(conn, q)
        finally:
            conn.close()

    @r.get("/ong/situacao")
    def rota_situacao(item_id: int, u: dict = Depends(da_ong)):
        conn = db.conectar(cfg)
        try:
            return {"item": estoque.obter_item(conn, item_id), "abrigos": situacao(conn, item_id, u["id"])}
        finally:
            conn.close()

    @r.post("/ong/pedir")
    def rota_pedir(d: PedidoDaOng, u: dict = Depends(da_ong)):
        conn = db.conectar(cfg)
        try:
            return pedir(conn, d, u["id"])
        finally:
            conn.close()

    return r
