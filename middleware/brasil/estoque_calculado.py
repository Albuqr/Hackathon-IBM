"""Estoque por cobertura no abrigo ou centro (ADR 0019): contagem, urgência, uso, taxas e margem.

A conta é de `necessidade`; aqui ficam a leitura do banco, as rotas e o que se grava em `abrigo_estoque`,
`estoque_contagens`, `abrigo_taxas` e `abrigo_margem`. `estoque` vale em `estoque_em`: quem muda taxa ou margem fixa antes
a estimativa daquele instante, para não mudar o que já foi consumido. Toda gravação abre BEGIN IMMEDIATE antes de ler.
"""
import json
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from . import db
from .abrigados import _em_utc
from .abrigos import PAPEL, abrigo_do_gestor
from .acesso import GEREM_CENTROS, Acesso
from .cobertura import lugar_do_gestor
from .config import Config
from .necessidade import GRAVIDADE, Estadia, Regra, calcular, consumo_dia, estimar, pior, um_decimal

MARGEM_PADRAO, MARGEM_MINIMA, MARGEM_MAXIMA = 0.2, 0.1, 1  # sempre para mais: zero não pode (João, 28/12/2026)
VALIDADE_DA_CONTAGEM = timedelta(days=2)
COM_EXTRA = {"saude", "gestante"}
NOMES = {"urgente": "Urgente", "precisa": "Precisa", "ok": "OK", "sobrando": "Sobrando"}
SO_PEDIDO_MSG = "Este item é só pedido: não há estoque para contar."
SO_PEDIDO_STATUS_MSG = "Este item é só pedido: marque Urgente ou Precisa, ou desfaça."
NAO_BAIXA_MSG = "O estoque dá {}. Você pode aumentar a urgência, mas não diminuir. Se o número está errado, conte de novo."

# o item como este lugar o vê: a última taxa do abrigo, senão a de fábrica. O pendente só existe para quem o criou ou já o usa
SQL_ITEM = """
SELECT i.id, i.nome, i.grupo, i.unidade, t.tipo, t.base, t.situacao, t.fonte,
    COALESCE(x.taxa, t.taxa) AS taxa, CASE WHEN x.taxa IS NULL THEN t.extra_saude ELSE x.extra_saude END AS extra_saude,
    t.taxa AS taxa_padrao, t.extra_saude AS extra_padrao, COALESCE(m.margem, :padrao) AS margem,
    e.estoque, e.estoque_em, e.contado_em, e.status_manual, e.status_manual_em,
    COALESCE(e.nao_usa, 0) AS nao_usa, x.taxa IS NOT NULL AS taxa_propria, m.margem IS NOT NULL AS margem_propria
FROM itens i JOIN itens_tipo t ON t.item_id = i.id
LEFT JOIN abrigo_taxas x ON x.item_id = i.id AND x.id IN (SELECT MAX(id) FROM abrigo_taxas WHERE abrigo_id = :lugar GROUP BY item_id)
LEFT JOIN abrigo_margem m ON m.id = (SELECT MAX(id) FROM abrigo_margem WHERE abrigo_id = :lugar)
LEFT JOIN abrigo_estoque e ON e.item_id = i.id AND e.abrigo_id = :lugar
WHERE (:item IS NULL OR i.id = :item)
AND (t.situacao = 'aprovado' OR (t.situacao = 'pendente' AND (e.item_id IS NOT NULL OR i.criado_por = :quem)))
ORDER BY i.nome_busca"""


class Contagem(BaseModel):
    quantidade: float = Field(ge=0, le=1_000_000_000, allow_inf_nan=False)


class Urgencia(BaseModel):
    status: Literal["urgente", "precisa", "ok", "sobrando"] | None  # None desfaz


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


def _agora() -> datetime:
    return datetime.now(timezone.utc)


# ── leitura ───────────────────────────────────────────────────────────
def _itens(conn, lugar: dict, u: dict, item_id: int | None = None) -> list:
    return conn.execute(SQL_ITEM, {"lugar": lugar["id"], "quem": u["id"], "item": item_id,
                                   "padrao": MARGEM_PADRAO}).fetchall()


def _item(conn, lugar: dict, u: dict, item_id: int):
    achado = _itens(conn, lugar, u, item_id)
    if not achado:
        raise HTTPException(404, "Item não encontrado")
    return achado[0]


def _estadias(conn, lugar_id: int) -> list[Estadia]:
    return [Estadia(_em_utc(e), _em_utc(s) if s else None, bool(COM_EXTRA & set(json.loads(n or "[]"))))
            for e, s, n in conn.execute("SELECT entrada_em, saida_em, necessidades FROM abrigados WHERE abrigo_id=?", (lugar_id,))]


def _regra(r) -> Regra:
    return Regra(r["tipo"], r["base"], r["taxa"], r["extra_saude"], r["margem"])


def _estimado(r, estadias: list[Estadia], agora: datetime) -> float | None:
    if r["estoque"] is None:
        return None
    return estimar(_regra(r), r["estoque"], _em_utc(r["estoque_em"]), agora, estadias)


def _falta_para_calcular(r, presentes: int) -> str | None:
    """Por que o item está com status à mão; None quando há conta, ou quando ele nunca terá (só pedido)."""
    if r["tipo"] == "so_pedido":
        return None
    if r["taxa"] is None:
        return "sem_consumo" if r["base"] == "abrigo" else "sem_taxa"
    if r["estoque"] is None:
        return "nunca_contado"
    return "sem_pessoas" if r["base"] == "pessoa" and not presentes else None


def _cartao(r, estadias: list[Estadia], agora: datetime) -> dict:
    """O item como a tela mostra. O estoque de item só pedido (o pendente que já tinha um) fica guardado, fora daqui."""
    regra, so_pedido = _regra(r), r["tipo"] == "so_pedido"
    la = [e for e in estadias if e.entrada <= agora and (e.saida is None or e.saida > agora)]
    com_extra = sum(e.extra for e in la)
    estoque = None if so_pedido else _estimado(r, estadias, agora)
    conta = calcular(regra, estoque, len(la), com_extra)
    por_dia = consumo_dia(regra, len(la), com_extra)
    usa = not r["nao_usa"]
    return {
        "id": r["id"], "nome": r["nome"], "grupo": r["grupo"], "unidade": r["unidade"], "tipo": r["tipo"],
        "pendente": r["situacao"] == "pendente", "usa": usa,
        "estoque": None if estoque is None else round(estoque, 1),
        "estimado": estoque is not None and por_dia is not None and _em_utc(r["estoque_em"]) < agora,
        "contado_em": None if so_pedido else r["contado_em"],
        "precisa_contar": usa and not so_pedido and (
            r["contado_em"] is None or agora - _em_utc(r["contado_em"]) > VALIDADE_DA_CONTAGEM),
        "falta_para_calcular": _falta_para_calcular(r, len(la)),
        "status": pior(conta and conta.status, r["status_manual"]), "status_calculado": conta and conta.status,
        "status_manual": r["status_manual"], "status_manual_em": r["status_manual_em"],
        "dias": None if conta is None or conta.dias is None else um_decimal(conta.dias),
        "parte": None if conta is None else conta.parte,
        "consumo_dia": None if por_dia is None else round(por_dia, 1),
        "alvo": None if conta is None else round(conta.alvo, 1), "sugestao": None if conta is None else conta.sugestao,
        "taxa": r["taxa"], "extra_saude": r["extra_saude"], "margem": r["margem"], "fonte": r["fonte"],
    }


def _ler(conn, lugar: dict, u: dict, item_id: int, agora: datetime) -> dict:
    return _cartao(_item(conn, lugar, u, item_id), _estadias(conn, lugar["id"]), agora)


# ── gravação (quem chama abre a transação e dá o commit) ──────────────
def contar(conn, lugar: dict, item_id: int, quantidade: float, u: dict, agora: datetime):
    """A contagem real: vira o estoque, zera o relógio dos 2 dias e fica no histórico com o que se estimava."""
    r = _item(conn, lugar, u, item_id)
    if r["tipo"] == "so_pedido":
        raise HTTPException(422, SO_PEDIDO_MSG)
    em = agora.isoformat()
    conn.execute("INSERT INTO estoque_contagens (abrigo_id, item_id, quantidade, estimado_antes, por, em) VALUES (?,?,?,?,?,?)",
                 (lugar["id"], item_id, quantidade, _estimado(r, _estadias(conn, lugar["id"]), agora), u["id"], em))
    conn.execute(
        """INSERT INTO abrigo_estoque (abrigo_id, item_id, estoque, estoque_em, contado_em, contado_por, atualizado_em)
           VALUES (?,?,?,?,?,?,?) ON CONFLICT(abrigo_id, item_id) DO UPDATE SET estoque=excluded.estoque,
           estoque_em=excluded.estoque_em, contado_em=excluded.contado_em, contado_por=excluded.contado_por, nao_usa=0,
           atualizado_em=excluded.atualizado_em""", (lugar["id"], item_id, quantidade, em, em, u["id"], em))


def marcar(conn, lugar: dict, item_id: int, status: str | None, u: dict, agora: datetime):
    """Aumenta a urgência, marca o status de um item sem conta, ou desfaz (None). Melhor que o calculado: 422."""
    r = _item(conn, lugar, u, item_id)
    if r["tipo"] == "so_pedido" and status in ("ok", "sobrando"):
        raise HTTPException(422, SO_PEDIDO_STATUS_MSG)
    calculado = _cartao(r, _estadias(conn, lugar["id"]), agora)["status_calculado"]
    if status and calculado and GRAVIDADE.index(status) > GRAVIDADE.index(calculado):
        raise HTTPException(422, NAO_BAIXA_MSG.format(NOMES[calculado]))
    em = agora.isoformat()
    conn.execute(
        """INSERT INTO abrigo_estoque (abrigo_id, item_id, status_manual, status_manual_em, atualizado_em) VALUES (?,?,?,?,?)
           ON CONFLICT(abrigo_id, item_id) DO UPDATE SET status_manual=excluded.status_manual,
           status_manual_em=excluded.status_manual_em, atualizado_em=excluded.atualizado_em""",
        (lugar["id"], item_id, status, em if status else None, em))


def usar(conn, lugar: dict, item_id: int, usa: bool, u: dict, agora: datetime):
    """"Não usamos" tira o item da frente sem apagar a contagem."""
    _item(conn, lugar, u, item_id)
    conn.execute(
        """INSERT INTO abrigo_estoque (abrigo_id, item_id, nao_usa, atualizado_em) VALUES (?,?,?,?)
           ON CONFLICT(abrigo_id, item_id) DO UPDATE SET nao_usa=excluded.nao_usa, atualizado_em=excluded.atualizado_em""",
        (lugar["id"], item_id, int(not usa), agora.isoformat()))


def _editavel(r) -> bool:
    """Só o consumo por dia com referência, e o combustível. Alimentos ficam de fora até haver um valor com fonte."""
    return r["tipo"] == "consumo_dia" and r["situacao"] == "aprovado" and (r["base"] == "abrigo" or r["taxa_padrao"] is not None)


def ler_taxas(conn, lugar: dict, u: dict) -> dict:
    itens = _itens(conn, lugar, u)
    editaveis = sorted((r for r in itens if _editavel(r)), key=lambda r: r["base"] == "abrigo")  # água antes dos combustíveis
    campos = ("id", "nome", "unidade", "base", "taxa", "extra_saude", "taxa_padrao", "extra_padrao", "fonte")
    return {"margem": itens[0]["margem"], "margem_padrao": MARGEM_PADRAO, "itens": [{k: r[k] for k in campos} for r in editaveis]}


def mudar_taxas(conn, lugar: dict, d: Taxas, u: dict, agora: datetime):
    """Fixa a estimativa dos itens que mudam de consumo e só então acrescenta as linhas de taxa e margem. O que não muda
    não gera linha."""
    lid, em = lugar["id"], agora.isoformat()
    itens = {r["id"]: r for r in _itens(conn, lugar, u)}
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
    estadias = _estadias(conn, lid)
    for r in itens.values():
        if (muda_margem or r["id"] in novas) and r["tipo"] == "consumo_dia" and r["estoque"] is not None:
            conn.execute("UPDATE abrigo_estoque SET estoque=?, estoque_em=? WHERE abrigo_id=? AND item_id=?",
                         (_estimado(r, estadias, agora), em, lid, r["id"]))
    for item_id, (taxa, extra) in novas.items():
        antes = itens[item_id]
        conn.execute("""INSERT INTO abrigo_taxas (abrigo_id, item_id, taxa_anterior, taxa, extra_anterior, extra_saude, por, em)
                        VALUES (?,?,?,?,?,?,?,?)""",
                     (lid, item_id, antes["taxa"], taxa, antes["extra_saude"], extra, u["id"], em))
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
            lugar, agora = lugar_do_gestor(conn, abrigo_id, u), _agora()
            gravar(conn, lugar, agora)
            cartao = _ler(conn, lugar, u, item_id, agora)
            conn.commit()
            return cartao
        finally:
            conn.close()  # sem commit, fecha desfazendo a transação aberta

    @r.put("/abrigos/{abrigo_id}/estoque/{item_id}/contagem")
    def rota_contar(abrigo_id: int, item_id: int, d: Contagem, u: dict = Depends(gere_lugar)):
        return mudar(abrigo_id, item_id, u, lambda conn, lugar, agora: contar(conn, lugar, item_id, d.quantidade, u, agora))

    @r.put("/abrigos/{abrigo_id}/estoque/{item_id}/status")
    def rota_marcar(abrigo_id: int, item_id: int, d: Urgencia, u: dict = Depends(gere_lugar)):
        return mudar(abrigo_id, item_id, u, lambda conn, lugar, agora: marcar(conn, lugar, item_id, d.status, u, agora))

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
            mudar_taxas(conn, lugar, d, u, _agora())
            conn.commit()
            return ler_taxas(conn, lugar, u)
        finally:
            conn.close()

    return r
