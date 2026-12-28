"""Estoque por cobertura no abrigo ou centro (ADR 0019): contagem, urgência, "Pedir", uso, taxas e margem.

A leitura é de `cartoes` e o pedido, de `pedidos`; aqui ficam as rotas do gestor e o que se grava em `abrigo_estoque`,
`estoque_contagens`, `abrigo_taxas` e `abrigo_margem`. `estoque` vale em `estoque_em`: quem muda taxa ou margem fixa antes
a estimativa daquele instante, para não mudar o que já foi consumido. Toda gravação abre BEGIN IMMEDIATE antes de ler.
"""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from . import cartoes, db, pedidos
from .abrigos import PAPEL, abrigo_do_gestor
from .acesso import GEREM_CENTROS, Acesso
from .cobertura import lugar_do_gestor
from .config import Config
from .necessidade import GRAVIDADE

MARGEM_MINIMA, MARGEM_MAXIMA = 0.1, 1  # sempre para mais: zero não pode (João, 28/12/2026)
NOMES = {"urgente": "Urgente", "precisa": "Precisa", "ok": "OK", "sobrando": "Sobrando"}
SO_PEDIDO_MSG = "Este item é só pedido: não há estoque para contar."
SO_PEDIDO_STATUS_MSG = "Este item é só pedido: marque Urgente ou Precisa, ou desfaça."
NAO_BAIXA_MSG = "O estoque dá {}. Você pode aumentar a urgência, mas não diminuir. Se o número está errado, conte de novo."


class Contagem(BaseModel):
    quantidade: float = Field(ge=0, le=1_000_000_000, allow_inf_nan=False)


class Urgencia(BaseModel):
    status: Literal["urgente", "precisa", "ok", "sobrando"] | None  # None desfaz


class Quantidade(BaseModel):
    quantidade: float = Field(gt=0, le=1_000_000_000, allow_inf_nan=False)  # tudo o que falta chegar, com o que já vem


class Uso(BaseModel):
    usa: bool


class TaxaDoItem(BaseModel):
    item_id: int
    taxa: float | None = Field(ge=0.001, le=1_000_000, allow_inf_nan=False)  # None volta ao padrão
    extra_saude: float | None = Field(None, ge=0, le=1_000_000, allow_inf_nan=False)  # None mantém o padrão


class Taxas(BaseModel):
    itens: list[TaxaDoItem] = Field([], max_length=100)
    margem: float | None = Field(None, ge=MARGEM_MINIMA, le=MARGEM_MAXIMA, allow_inf_nan=False)  # null volta ao padrão; ausente não muda

    @field_validator("itens")
    @classmethod
    def _sem_repetir(cls, itens):
        if len({t.item_id for t in itens}) != len(itens):
            raise ValueError("Item repetido")
        return itens


def _item(conn, lugar: dict, u: dict, item_id: int):
    achado = cartoes.linhas(conn, [lugar["id"]], item_id, quem=u["id"])
    if not achado:
        raise HTTPException(404, "Item não encontrado")
    return achado[0]


def _pessoas(conn, lugar: dict) -> list:
    return cartoes.estadias(conn, [lugar["id"]])[lugar["id"]]


def _cartao(conn, lugar: dict, r, agora: datetime) -> dict:
    return cartoes.cartao(r, _pessoas(conn, lugar), agora)


# ── gravação (quem chama abre a transação e dá o commit) ──────────────
def contar(conn, lugar: dict, item_id: int, quantidade: float, u: dict, agora: datetime):
    """A contagem real: vira o estoque, zera o relógio dos 2 dias e fica no histórico com o que se estimava."""
    r = _item(conn, lugar, u, item_id)
    if r["tipo"] == "so_pedido":
        raise HTTPException(422, SO_PEDIDO_MSG)
    antes = _cartao(conn, lugar, r, agora)
    em = agora.isoformat()
    conn.execute("INSERT INTO estoque_contagens (abrigo_id, item_id, quantidade, estimado_antes, por, em) VALUES (?,?,?,?,?,?)",
                 (lugar["id"], item_id, quantidade, cartoes.estimado(r, _pessoas(conn, lugar), agora), u["id"], em))
    conn.execute(
        """INSERT INTO abrigo_estoque (abrigo_id, item_id, estoque, estoque_em, contado_em, contado_por, atualizado_em)
           VALUES (?,?,?,?,?,?,?) ON CONFLICT(abrigo_id, item_id) DO UPDATE SET estoque=excluded.estoque,
           estoque_em=excluded.estoque_em, contado_em=excluded.contado_em, contado_por=excluded.contado_por, nao_usa=0,
           atualizado_em=excluded.atualizado_em""", (lugar["id"], item_id, quantidade, em, em, u["id"], em))
    pedidos.trocar_marca_pela_conta(conn, lugar["id"], item_id, antes, agora)
    pedidos.fechar_se_sobrando(conn, lugar["id"], item_id, agora)


def marcar(conn, lugar: dict, item_id: int, status: str | None, u: dict, agora: datetime):
    """Aumenta a urgência, marca o status de um item sem conta, ou desfaz (None). Melhor que o calculado: 422."""
    r = _item(conn, lugar, u, item_id)
    if r["tipo"] == "so_pedido" and status in ("ok", "sobrando"):
        raise HTTPException(422, SO_PEDIDO_STATUS_MSG)
    calculado = _cartao(conn, lugar, r, agora)["status_calculado"]
    if status and calculado and GRAVIDADE.index(status) > GRAVIDADE.index(calculado):
        raise HTTPException(422, NAO_BAIXA_MSG.format(NOMES[calculado]))
    em = agora.isoformat()
    conn.execute(
        """INSERT INTO abrigo_estoque (abrigo_id, item_id, status_manual, status_manual_em, atualizado_em) VALUES (?,?,?,?,?)
           ON CONFLICT(abrigo_id, item_id) DO UPDATE SET status_manual=excluded.status_manual,
           status_manual_em=excluded.status_manual_em, nao_usa=0, atualizado_em=excluded.atualizado_em""",
        (lugar["id"], item_id, status, em if status else None, em))
    pedidos.fechar_se_sobrando(conn, lugar["id"], item_id, agora)


def usar(conn, lugar: dict, item_id: int, usa: bool, u: dict, agora: datetime):
    """"Não usamos" tira o item da frente, desfaz a marca e fecha o pedido, sem apagar a contagem."""
    _item(conn, lugar, u, item_id)
    conn.execute(
        """INSERT INTO abrigo_estoque (abrigo_id, item_id, nao_usa, atualizado_em) VALUES (?,?,?,?)
           ON CONFLICT(abrigo_id, item_id) DO UPDATE SET nao_usa=excluded.nao_usa, atualizado_em=excluded.atualizado_em,
           status_manual=NULL, status_manual_em=NULL""",
        (lugar["id"], item_id, int(not usa), agora.isoformat()))
    if not usa:
        pedidos.fechar(conn, lugar["id"], item_id, agora)


def _editavel(r) -> bool:
    """Só o consumo por dia com referência, e o combustível. Alimentos ficam de fora até haver um valor com fonte."""
    return r["tipo"] == "consumo_dia" and r["situacao"] == "aprovado" and (r["base"] == "abrigo" or r["taxa_padrao"] is not None)


def ler_taxas(conn, lugar: dict, u: dict) -> dict:
    itens = cartoes.linhas(conn, [lugar["id"]], quem=u["id"])
    editaveis = sorted((r for r in itens if _editavel(r)), key=lambda r: r["base"] == "abrigo")  # água antes dos combustíveis
    campos = ("id", "nome", "unidade", "base", "taxa", "extra_saude", "taxa_padrao", "extra_padrao", "fonte")
    return {"margem": itens[0]["margem"], "margem_padrao": cartoes.MARGEM_PADRAO, "itens": [{k: r[k] for k in campos} for r in editaveis]}


def mudar_taxas(conn, lugar: dict, d: Taxas, u: dict, agora: datetime):
    """Fixa a estimativa dos itens que mudam de consumo e só então acrescenta as linhas de taxa e margem. O que não muda
    não gera linha."""
    lid, em = lugar["id"], agora.isoformat()
    itens = {r["id"]: r for r in cartoes.linhas(conn, [lid], quem=u["id"])}
    novas = {}  # item → (taxa, extra) a gravar; (None, None) volta à de fábrica
    for t in d.itens:
        r = itens.get(t.item_id)
        if r is None or not _editavel(r):
            raise HTTPException(422, "A taxa deste item não pode ser mudada")
        if t.extra_saude and r["base"] == "abrigo":
            raise HTTPException(422, "Este item não tem consumo a mais por saúde")
        if t.taxa is None:
            if r["taxa_propria"]:
                novas[r["id"]] = (None, None)
            continue
        nova = (t.taxa, r["extra_padrao"] if t.extra_saude is None else t.extra_saude)
        if nova != (r["taxa"], r["extra_saude"]):
            novas[r["id"]] = nova
    atual = next(iter(itens.values()))
    muda_margem = "margem" in d.model_fields_set and (
        bool(atual["margem_propria"]) if d.margem is None else d.margem != atual["margem"])
    pessoas = _pessoas(conn, lugar)
    for r in itens.values():
        if (muda_margem or r["id"] in novas) and r["tipo"] == "consumo_dia" and r["estoque"] is not None:
            conn.execute("UPDATE abrigo_estoque SET estoque=?, estoque_em=? WHERE abrigo_id=? AND item_id=?",
                         (cartoes.estimado(r, pessoas, agora), em, lid, r["id"]))
    for item_id, (taxa, extra) in novas.items():
        antes = itens[item_id]
        conn.execute("""INSERT INTO abrigo_taxas (abrigo_id, item_id, taxa_anterior, taxa, extra_anterior, extra_saude, por, em)
                        VALUES (?,?,?,?,?,?,?,?)""",
                     (lid, item_id, antes["taxa"], taxa, antes["extra_saude"], extra, u["id"], em))
        pedidos.trocar_marca_pela_conta(conn, lid, item_id, cartoes.cartao(antes, pessoas, agora), agora)
    if muda_margem:
        conn.execute("INSERT INTO abrigo_margem (abrigo_id, margem_anterior, margem, por, em) VALUES (?,?,?,?,?)",
                     (lid, atual["margem"], d.margem, u["id"], em))


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    gere_lugar = acesso.exige_confirmado(PAPEL, *GEREM_CENTROS)
    gestor = acesso.exige(PAPEL)

    def mudar(abrigo_id: int, item_id: int, u: dict, gravar) -> dict:
        """Confere o lugar, grava e devolve o cartão, tudo na mesma transação e no mesmo instante."""
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            lugar, agora = lugar_do_gestor(conn, abrigo_id, u), cartoes.agora()
            gravar(conn, lugar, agora)
            cartao = _cartao(conn, lugar, _item(conn, lugar, u, item_id), agora)
            conn.commit()
            return cartao
        finally:
            conn.close()  # sem commit, fecha desfazendo a transação aberta

    @r.get("/abrigos/{abrigo_id}/estoque")
    def rota_estoque(abrigo_id: int, u: dict = Depends(gere_lugar)):
        """Todos os itens que este lugar pode usar, por nome, inclusive os nunca contados e os que ele não usa."""
        conn = db.conectar(cfg)
        try:
            lugar_do_gestor(conn, abrigo_id, u)
            return cartoes.por_lugar(conn, [abrigo_id], cartoes.agora(), usados=False, quem=u["id"])[abrigo_id]
        finally:
            conn.close()

    @r.put("/abrigos/{abrigo_id}/estoque/{item_id}/contagem")
    def rota_contar(abrigo_id: int, item_id: int, d: Contagem, u: dict = Depends(gere_lugar)):
        return mudar(abrigo_id, item_id, u, lambda conn, lugar, agora: contar(conn, lugar, item_id, d.quantidade, u, agora))

    @r.put("/abrigos/{abrigo_id}/estoque/{item_id}/status")
    def rota_marcar(abrigo_id: int, item_id: int, d: Urgencia, u: dict = Depends(gere_lugar)):
        return mudar(abrigo_id, item_id, u, lambda conn, lugar, agora: marcar(conn, lugar, item_id, d.status, u, agora))

    @r.put("/abrigos/{abrigo_id}/estoque/{item_id}/pedido")
    def rota_pedir(abrigo_id: int, item_id: int, d: Quantidade, u: dict = Depends(gere_lugar)):
        def gravar(conn, lugar, agora):
            _item(conn, lugar, u, item_id)
            pedidos.pedir(conn, lugar["id"], item_id, d.quantidade, agora)
        return mudar(abrigo_id, item_id, u, gravar)

    @r.delete("/abrigos/{abrigo_id}/estoque/{item_id}/pedido")
    def rota_cancelar_pedido(abrigo_id: int, item_id: int, u: dict = Depends(gere_lugar)):
        def gravar(conn, lugar, agora):
            _item(conn, lugar, u, item_id)
            pedidos.fechar(conn, lugar["id"], item_id, agora)
        return mudar(abrigo_id, item_id, u, gravar)

    @r.put("/abrigos/{abrigo_id}/estoque/{item_id}/uso")
    def rota_usar(abrigo_id: int, item_id: int, d: Uso, u: dict = Depends(gere_lugar)):
        return mudar(abrigo_id, item_id, u, lambda conn, lugar, agora: usar(conn, lugar, item_id, d.usa, u, agora))

    @r.get("/abrigos/{abrigo_id}/taxas")
    def rota_taxas(abrigo_id: int, u: dict = Depends(gestor)):
        conn = db.conectar(cfg)
        try:
            return ler_taxas(conn, abrigo_do_gestor(conn, abrigo_id, u), u)
        finally:
            conn.close()

    @r.put("/abrigos/{abrigo_id}/taxas")
    def rota_mudar_taxas(abrigo_id: int, d: Taxas, u: dict = Depends(gestor)):
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            lugar = abrigo_do_gestor(conn, abrigo_id, u)
            mudar_taxas(conn, lugar, d, u, cartoes.agora())
            conn.commit()
            return ler_taxas(conn, lugar, u)
        finally:
            conn.close()

    return r
