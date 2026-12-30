"""Pedido da ONG para vários abrigos, tudo ou nada (ADR 0018, seção 5).

A ONG pede um item a seus abrigos. Cada parte vira o pedido normal do abrigo, pela conta única de `pedidos._sincronizar`
(via `pedidos.gravar_na_transacao`): o Regional o vê, manda e escala, o gestor recebe. Tudo numa transação só
(`BEGIN IMMEDIATE`): qualquer erro desfaz todos os abrigos. A situação que a ONG lê (Q43) é só o rótulo do status do item e
a fase do pedido, nunca o estoque; o abrigo que saiu da ONG aparece com `saiu: true` e sem nada dele.
"""
import math

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError, model_validator

from . import cartoes, db, pedidos
from .acesso import Acesso
from .config import Config
from .ong import abrigo_da_ong, abrigos_da_ong

PAPEL = "org"
LIMITE_ABRIGOS = 100
LIMITE_QUANTIDADE = 1_000_000_000
LIMITE_PEDIDOS = 50
BARRADO_MSG = "O item já está atendido ou sobrando nestes abrigos; tire-os do pedido e repita."

# o que a ONG lê no lugar do efeito gravado: `mantido` e `aumentado` diriam se o abrigo já pedia mais ou menos que ela (Q43)
EFEITO_PUBLICO = {"mantido": "ja_pedido", "aumentado": "ja_pedido"}

SQL_ITEM = (  # só o aprovado: o pendente é de quem o criou e de quem já o usa (ADR 0019)
    "SELECT i.id, i.nome, i.unidade FROM itens i JOIN itens_tipo t ON t.item_id = i.id WHERE i.id=? AND t.situacao = 'aprovado'"
)
SQL_PEDIDOS = (
    "SELECT p.id, p.item_id, i.nome AS item_nome, i.unidade, p.modo, p.total, p.criado_em, q.abrigo_id, q.quantidade, q.efeito "
    "FROM ong_pedidos p JOIN itens i ON i.id = p.item_id JOIN ong_pedido_partes q ON q.ong_pedido_id = p.id "
    "WHERE p.id IN (SELECT id FROM ong_pedidos WHERE ong_id=? ORDER BY id DESC LIMIT ?) ORDER BY p.id DESC, q.abrigo_id"
)
# a fase do (abrigo, item), na hora: a caminho, senão aberto (aberto ou escalado), senão recebido depois do pedido da ONG
SQL_FASE = (
    "SELECT CASE WHEN SUM(estado IN ('aguardando_saida','a_caminho')) > 0 THEN 'a_caminho' WHEN SUM(estado IN ('aberto','escalado')) > 0 THEN 'aberto' "
    "WHEN SUM(estado='recebido' AND julianday(recebido_em) > julianday(?)) > 0 THEN 'recebido' END "
    "FROM vista_pedidos WHERE abrigo_id=? AND item_id=?"
)


class Parte(BaseModel):
    abrigo_id: int
    quantidade: float = Field(gt=0, le=LIMITE_QUANTIDADE, allow_inf_nan=False)


class Pedido(BaseModel):
    item_id: int
    partes: list[Parte] | None = Field(None, min_length=1, max_length=LIMITE_ABRIGOS)
    abrigos: list[int] | None = Field(None, min_length=1, max_length=LIMITE_ABRIGOS)
    total: float | None = Field(None, gt=0, le=LIMITE_QUANTIDADE, allow_inf_nan=False)

    @model_validator(mode="after")
    def _uma_forma(self):
        por_abrigo, igual = self.partes is not None, self.abrigos is not None
        if por_abrigo == igual:
            raise ValueError("Informe `partes` (quantidade por abrigo) ou `abrigos` com `total`, não os dois nem nenhum")
        if igual != (self.total is not None):
            raise ValueError("`total` vai junto com `abrigos`, e só com ele")
        ids = [p.abrigo_id for p in self.partes] if por_abrigo else self.abrigos
        if len(set(ids)) != len(ids):
            raise ValueError("Abrigo repetido")
        return self


def _dividir(total: float, ids: list[int]) -> dict[int, float]:
    """Parte o total em partes inteiras iguais; o resto vai, um a um, aos primeiros por id (10 em 3 = 4, 3, 3)."""
    if total != math.floor(total):
        raise HTTPException(422, "O total precisa ser um número inteiro para dividir igual")
    if total < len(ids):
        raise HTTPException(422, "O total é menor que o número de abrigos")
    base, resto = divmod(int(total), len(ids))
    return {a: float(base + (1 if i < resto else 0)) for i, a in enumerate(sorted(ids))}


def _plano(c: dict, q: float) -> str:
    """Q45 revisto (P3): o efeito num abrigo. 'barrado' quando o item está Sobrando, ou OK com estoque conhecido."""
    if (c["status"] == "sobrando" or (c["status"] == "ok" and c["estoque"] is not None)):
        return "barrado"
    if c["pedida"] is None:
        return "criado"
    return "mantido" if q <= c["pedida"] else "aumentado"


def pedir(conn, d: Pedido, u: dict):
    """Valida e grava tudo ou nada; devolve a resposta 200 ou a 409 com os abrigos barrados. A transação é aberta aqui."""
    conn.execute("BEGIN IMMEDIATE")
    item = conn.execute(SQL_ITEM, (d.item_id,)).fetchone()
    if not item:
        raise HTTPException(404, "Item não encontrado")
    pedidos_ids = [p.abrigo_id for p in d.partes] if d.partes is not None else d.abrigos
    abrigos = {a: abrigo_da_ong(conn, a, u) for a in sorted(pedidos_ids)}  # 404 igual para todo abrigo fora do escopo
    hora = cartoes.agora()
    cartao = {a: cartoes.um(conn, a, item["id"], hora) for a in abrigos}
    usam = [a for a in abrigos if cartao[a]["usa"]]  # quem marcou "Não usamos" fica de fora, só para este item
    if d.partes is not None:
        quantidades = {p.abrigo_id: p.quantidade for p in d.partes}
        modo, total = "por_abrigo", None
    else:
        quantidades = _dividir(d.total, usam) if usam else {}
        modo, total = "igual", d.total
    planos = {a: _plano(cartao[a], quantidades[a]) for a in usam}
    barrados = [{"abrigo_id": a, "abrigo_nome": abrigos[a]["nome"]} for a, efeito in planos.items() if efeito == "barrado"]
    if barrados:
        conn.rollback()
        return JSONResponse({"detail": BARRADO_MSG, "abrigos": barrados}, status_code=409)
    partes = [{"abrigo_id": a, "abrigo_nome": abrigos[a]["nome"], "quantidade": None, "efeito": "nao_usa"}
              for a in abrigos if a not in planos]
    if not planos:
        conn.rollback()
        return {"id": None, "item": dict(item), "criado_em": None, "partes": partes}
    agora = hora.isoformat()
    pid = conn.execute("INSERT INTO ong_pedidos (ong_id, item_id, modo, total, criado_em) VALUES (?,?,?,?,?)",
                       (u["id"], item["id"], modo, total, agora)).lastrowid
    for a, efeito in planos.items():
        if efeito != "mantido":
            pedidos.pedir(conn, a, item["id"], quantidades[a], hora)
        conn.execute("INSERT INTO ong_pedido_partes (ong_pedido_id, abrigo_id, quantidade, efeito) VALUES (?,?,?,?)",
                     (pid, a, quantidades[a], efeito))
        partes.append({"abrigo_id": a, "abrigo_nome": abrigos[a]["nome"], "quantidade": quantidades[a],
                       "efeito": EFEITO_PUBLICO.get(efeito, efeito)})
    conn.commit()
    return {"id": pid, "item": dict(item), "criado_em": agora, "partes": sorted(partes, key=lambda p: p["abrigo_id"])}


def situacao(conn, u: dict) -> list[dict]:
    """Os últimos pedidos da ONG com a situação de cada parte. Parte de abrigo sem vínculo atual não lê nada do abrigo."""
    atuais = {a["id"]: a["nome"] for a in abrigos_da_ong(conn, u["id"])}
    status = {(a, c["id"]): c["status"] for a, itens in cartoes.por_lugar(conn, atuais, cartoes.agora()).items() for c in itens}
    saida: dict[int, dict] = {}
    for r in conn.execute(SQL_PEDIDOS, (u["id"], LIMITE_PEDIDOS)):
        p = saida.setdefault(r["id"], {"id": r["id"], "item": {"id": r["item_id"], "nome": r["item_nome"], "unidade": r["unidade"]},
                                       "modo": r["modo"], "total": r["total"], "criado_em": r["criado_em"], "partes": []})
        if r["abrigo_id"] in atuais:
            parte = {"abrigo_id": r["abrigo_id"], "abrigo_nome": atuais[r["abrigo_id"]], 
                     "item_status": status.get((r["abrigo_id"], r["item_id"])),
                     "fase": conn.execute(SQL_FASE, (r["criado_em"], r["abrigo_id"], r["item_id"])).fetchone()[0], "saiu": False}
        else:
            parte = {"abrigo_id": None, "abrigo_nome": None, "item_status": None, "fase": None, "saiu": True}
        p["partes"].append({"abrigo_id": parte.pop("abrigo_id"), "abrigo_nome": parte.pop("abrigo_nome"),
                            "quantidade": r["quantidade"], "efeito": EFEITO_PUBLICO.get(r["efeito"], r["efeito"]), **parte})
    return list(saida.values())


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    ong = acesso.exige(PAPEL)

    @r.post("/ong/pedidos")
    def pedir_aos_abrigos(corpo: dict = Body(...), u: dict = Depends(ong)):
        """Pede um item a vários abrigos da ONG: tudo ou nada. 404 abrigo ou item; 409 item já atendido ou sobrando.
        O corpo é validado aqui, e o 422 não repete o valor recebido: NaN e infinito não cabem em JSON de resposta."""
        try:
            d = Pedido.model_validate(corpo)
        except ValidationError as e:
            erros = e.errors(include_url=False, include_context=False, include_input=False)
            raise HTTPException(422, [{"loc": list(x["loc"]), "msg": x["msg"]} for x in erros]) from None
        conn = db.conectar(cfg)
        try:
            return pedir(conn, d, u)
        finally:
            conn.close()  # sem commit, fecha desfazendo a transação aberta

    @r.get("/ong/pedidos")
    def pedidos_da_ong(u: dict = Depends(ong)):
        """Os últimos 50 pedidos da ONG com o rótulo do item e a fase por abrigo (Q43): nunca estoque."""
        conn = db.conectar(cfg)
        try:
            return situacao(conn, u)
        finally:
            conn.close()

    return r
