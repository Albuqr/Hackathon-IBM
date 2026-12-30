"""A fila dos itens que os gestores criaram (ADR 0022): qualquer Regional confirmado aprova ou junta a um que já existe.

A fila mostra nome, grupo e unidade, nunca o abrigo nem quem criou. Aprovado, o item aparece para todos e passa a ter conta.
Juntado, ele fica guardado apontando para o que ficou, e o estoque e os pedidos dele passam para esse (`pedidos.juntar_item`).
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import cartoes, db, pedidos
from .acesso import Acesso
from .config import Config
from .estoque import GRUPOS, duplicados
from .texto import normalizar

FONTE = "Definida por um Gestor Regional"
SQL_ITENS = ("SELECT i.id, i.nome, i.grupo, i.unidade FROM itens i JOIN itens_tipo t ON t.item_id = i.id "
             "WHERE t.situacao = ? ORDER BY i.nome_busca")


class Aprovacao(BaseModel):
    nome: str = Field(min_length=2, max_length=80)
    grupo: Literal["sustento", "profissionais", "energia_mobilidade", "estrutura_ativos"]
    tipo: Literal["consumo_dia", "por_pessoa", "so_pedido"]
    taxa: float | None = Field(None, ge=0.001, le=1_000_000, allow_inf_nan=False)  # por pessoa; vazia = sem referência


class Juncao(BaseModel):
    item_id: int  # o que fica
    fator: float | None = Field(None, ge=0.001, le=1_000_000, allow_inf_nan=False)  # quantas unidades do que fica há em uma do outro


def _pendente(conn, item_id: int):
    item = conn.execute("SELECT i.id, i.nome, i.unidade, t.situacao FROM itens i JOIN itens_tipo t ON t.item_id = i.id WHERE i.id=?",
                        (item_id,)).fetchone()
    if not item:
        raise HTTPException(404, "Item não encontrado")
    if item["situacao"] != "pendente":
        raise HTTPException(409, "Outro Regional já decidiu este item")
    return item


def fila(conn) -> dict:
    """Os pendentes, cada um com os aprovados de nome parecido primeiro, e todos os aprovados, para escolher a qual juntar."""
    novos, aprovados = ([dict(r) for r in conn.execute(SQL_ITENS, (s,))] for s in ("pendente", "aprovado"))
    return {"itens": [{**x, "grupo_nome": GRUPOS[x["grupo"]], "parecidos": [p["id"] for p in duplicados(x["nome"], aprovados)]}
                      for x in novos], "aprovados": aprovados}


def aprovar(conn, item_id: int, d: Aprovacao, u: dict):
    _pendente(conn, item_id)
    nome, so_pedido = " ".join(d.nome.split()), d.tipo == "so_pedido"
    busca = normalizar(nome)
    if len(busca) < 2:
        raise HTTPException(422, "Informe o nome do item")
    if so_pedido and d.taxa is not None:
        raise HTTPException(422, "Item só pedido não tem consumo")
    dono = conn.execute("SELECT f.nome FROM itens i JOIN itens_tipo t ON t.item_id = i.id JOIN itens f ON f.id = COALESCE(t.juntado_em, i.id) "
                        "WHERE i.nome_busca=? AND i.id!=?", (busca, item_id)).fetchone()
    if dono:
        raise HTTPException(409, f"Esse nome já é do item {dono['nome']}. Junte os dois ou mude o nome.")
    agora = cartoes.agora()
    conn.execute("UPDATE itens SET nome=?, nome_busca=?, grupo=?, so_necessidade=? WHERE id=?", (nome, busca, d.grupo, int(so_pedido), item_id))
    conn.execute("UPDATE itens_tipo SET tipo=?, base=?, taxa=?, fonte=?, situacao='aprovado', decidido_por=?, decidido_em=? WHERE item_id=?",
                 (d.tipo, None if so_pedido else "pessoa", d.taxa, FONTE if d.taxa else None, u["id"], agora.isoformat(), item_id))
    # o consumo começa a contar agora: o que o abrigo tinha não foi gasto por uma taxa que não existia
    conn.execute("UPDATE abrigo_estoque SET estoque_em=? WHERE item_id=? AND estoque IS NOT NULL", (agora.isoformat(), item_id))
    for (lugar,) in conn.execute("SELECT abrigo_id FROM abrigo_estoque WHERE item_id=?", (item_id,)).fetchall():
        pedidos.trocar_marca_pela_conta(conn, lugar, item_id, agora)


def juntar(conn, item_id: int, d: Juncao, u: dict):
    sai = _pendente(conn, item_id)
    fica = conn.execute("SELECT i.id, i.nome, i.unidade FROM itens i JOIN itens_tipo t ON t.item_id = i.id "
                        "WHERE i.id=? AND t.situacao = 'aprovado'", (d.item_id,)).fetchone()
    if not fica:
        raise HTTPException(422, "Escolha um item que já está na lista")
    mesma_unidade = normalizar(sai["unidade"]) == normalizar(fica["unidade"])
    if not mesma_unidade and d.fator is None:
        raise HTTPException(422, f"Diga quantas unidades de {fica['nome']} ({fica['unidade']}) há em 1 de {sai['nome']} ({sai['unidade']})")
    fator, agora = 1 if mesma_unidade else d.fator, cartoes.agora()
    pedidos.juntar_item(conn, item_id, fica["id"], fator, agora)
    # a conversão fica escrita no item juntado: é o que explica depois as quantidades que mudaram
    conn.execute("UPDATE itens_tipo SET situacao='juntado', juntado_em=?, fonte=?, decidido_por=?, decidido_em=? WHERE item_id=?",
                 (fica["id"], f"1 {sai['unidade']} = {fator:.15g} {fica['unidade']}", u["id"], agora.isoformat(), item_id))


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    regional = acesso.regional_confirmado()

    def decidir(gravar) -> dict:
        """Grava e devolve a fila como ficou, tudo na mesma transação."""
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            gravar(conn)
            como_ficou = fila(conn)
            conn.commit()
            return como_ficou
        finally:
            conn.close()  # sem commit, fecha desfazendo a transação aberta

    @r.get("/regional/itens-novos")
    def rota_fila(u: dict = Depends(regional)):
        conn = db.conectar(cfg)
        try:
            return fila(conn)
        finally:
            conn.close()

    @r.post("/regional/itens-novos/{item_id}/aprovar")
    def rota_aprovar(item_id: int, d: Aprovacao, u: dict = Depends(regional)):
        return decidir(lambda conn: aprovar(conn, item_id, d, u))

    @r.post("/regional/itens-novos/{item_id}/juntar")
    def rota_juntar(item_id: int, d: Juncao, u: dict = Depends(regional)):
        return decidir(lambda conn: juntar(conn, item_id, d, u))

    return r
