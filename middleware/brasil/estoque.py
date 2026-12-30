"""A lista compartilhada de itens (ADR 0007).

Uma só para todos os abrigos e cresce: o gestor que não acha o item cria um novo (nome, grupo, unidade), que nasce pendente
e só pedido (ADR 0019). O que cada lugar tem e pede fica em `estoque_calculado`.

Duplicados: o mesmo nome normalizado reaproveita o item que existe; nomes parecidos ("agua" e "Água mineral") só são
sinalizados pelo agente `itens_duplicados` (regra local em `orquestracao`). Quem junta ou corrige o nome é o Regional, em
`itens_novos`.
"""
import difflib
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, orquestracao
from .abrigos import PAPEL
from .acesso import GEREM_CENTROS, Acesso
from .cobertura import lugar_do_gestor
from .config import Config
from .texto import normalizar

GRUPOS = {
    "sustento": "Sustento",
    "profissionais": "Profissionais",
    "energia_mobilidade": "Energia e Mobilidade",
    "estrutura_ativos": "Estrutura e Ativos",
}
LIMITE_DUPLICADOS = 5
SEMELHANCA = 0.8
_VAZIAS = {"a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "para", "com"}

SQL_ITEM = "SELECT id, nome, grupo, unidade, so_necessidade FROM itens WHERE id=?"
# o pendente de outro lugar não aparece entre os parecidos: só o de quem o criou ou o que este lugar já usa
SQL_VISIVEIS = (
    "SELECT i.id, i.nome, i.grupo, i.unidade, i.so_necessidade FROM itens i JOIN itens_tipo t ON t.item_id = i.id "
    "LEFT JOIN abrigo_estoque e ON e.item_id = i.id AND e.abrigo_id = ? "
    "WHERE t.situacao = 'aprovado' OR (t.situacao = 'pendente' AND (i.criado_por = ? OR e.item_id IS NOT NULL)) ORDER BY i.id"
)
# o item pendente passa a existir no lugar que o pediu; o aprovado já existe em todos
SQL_USAR_PENDENTE = (
    "INSERT INTO abrigo_estoque (abrigo_id, item_id) SELECT ?, item_id FROM itens_tipo WHERE item_id = ? AND situacao = 'pendente' "
    "ON CONFLICT(abrigo_id, item_id) DO UPDATE SET nao_usa = 0"
)


# ── nomes ─────────────────────────────────────────────────────────────
def _singular(t: str) -> str:
    """Plural simples do português, só para comparar ("colchoes" → "colchao", "cobertores" → "cobertor")."""
    if len(t) <= 3:
        return t
    for fim, troca in (("oes", "ao"), ("aes", "ao"), ("ns", "m"), ("res", "r"), ("zes", "z")):
        if t.endswith(fim):
            return t[: -len(fim)] + troca
    return t[:-1] if t.endswith("s") else t


def _palavras(nome: str) -> list[str]:
    return [_singular(t) for t in normalizar(nome).split() if t not in _VAZIAS]


def duplicados(nome: str, itens: list[dict], limite: int = LIMITE_DUPLICADOS) -> list[dict]:
    """Itens que parecem o mesmo que `nome`: igual sem acento/plural, um contido no outro ("agua" e "Água mineral"),
    um começo do outro, ou muito parecidos (difflib ≥ 0,8). Só sinaliza; quem decide é a pessoa."""
    a = _palavras(nome)
    if not a:
        return []
    sa, ta = " ".join(a), set(a)
    achados = []
    for it in itens:
        b = _palavras(it.get("nome", ""))
        if not b:
            continue
        sb, tb = " ".join(b), set(b)
        if sa == sb:
            nota = 1.0
        elif ta <= tb or tb <= ta:
            nota = 0.9
        elif min(len(sa), len(sb)) >= 4 and (sa.startswith(sb) or sb.startswith(sa)):
            nota = 0.85
        else:
            nota = difflib.SequenceMatcher(None, sa, sb).ratio()
            if nota < SEMELHANCA:
                continue
        achados.append((nota, it))
    achados.sort(key=lambda x: (-x[0], normalizar(x[1].get("nome", ""))))
    return [it for _, it in achados[:limite]]


# ── formato das respostas ─────────────────────────────────────────────
def _item(r) -> dict:
    d = dict(r)
    d["so_necessidade"] = bool(d["so_necessidade"])
    d["grupo_nome"] = GRUPOS.get(d["grupo"], d["grupo"])
    return d


def grupos() -> list[dict]:
    return [{"id": k, "nome": v} for k, v in GRUPOS.items()]


def possiveis_duplicados(cfg: Config, conn, nome: str, abrigo_id: int | None, u: dict) -> list[dict]:
    """Pergunta ao agente `itens_duplicados` (regra local; outro provedor cai para o local)."""
    itens = [_item(r) for r in conn.execute(SQL_VISIVEIS, (abrigo_id, u["id"]))]
    res = orquestracao.executar(cfg, "itens_duplicados", nome, {"itens": itens})
    return list(res.dados or [])[:LIMITE_DUPLICADOS]


# ── entrada ───────────────────────────────────────────────────────────
class NovoItem(BaseModel):
    nome: str = Field(min_length=2, max_length=80)
    grupo: Literal["sustento", "profissionais", "energia_mobilidade", "estrutura_ativos"]
    unidade: str = Field(min_length=1, max_length=30)
    so_necessidade: bool | None = None  # vale só em Energia e Mobilidade (veículo = só pedido)
    abrigo_id: int | None = None  # o abrigo ou centro onde o item passa a valer na hora
    mesmo_assim: bool = False  # já viu os parecidos e quer criar


def _so_necessidade(d: NovoItem) -> int:
    if d.grupo == "profissionais":
        return 1
    if d.grupo == "energia_mobilidade":
        return int(bool(d.so_necessidade))
    return 0


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    gestor = acesso.exige_confirmado(PAPEL, *GEREM_CENTROS)

    @r.get("/itens/grupos")
    def grupos_itens(u: dict = Depends(gestor)):
        return grupos()

    @r.post("/itens")
    def criar_item(d: NovoItem, u: dict = Depends(gestor)):
        """ "Outro item": funciona na hora no lugar que criou e nasce pendente para os outros (ADR 0019). Mesmo nome
        normalizado → devolve o que já existe (`existente`). Nome parecido → `item` vem vazio, com os parecidos, até a pessoa
        confirmar com `mesmo_assim`."""
        nome = " ".join(d.nome.split())
        busca = normalizar(nome)
        if len(busca) < 2:
            raise HTTPException(422, "Informe o nome do item")
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            if d.abrigo_id is not None:
                lugar_do_gestor(conn, d.abrigo_id, u)
            # o nome de um item juntado leva ao que ficou (ADR 0022)
            achado = conn.execute("SELECT COALESCE(t.juntado_em, i.id) AS id FROM itens i JOIN itens_tipo t ON t.item_id = i.id "
                                  "WHERE i.nome_busca=?", (busca,)).fetchone()
            if achado:
                item_id = achado["id"]
            else:
                parecidos = [] if d.mesmo_assim else possiveis_duplicados(cfg, conn, nome, d.abrigo_id, u)
                if parecidos:
                    return {"item": None, "existente": False, "possiveis_duplicados": parecidos}
                item_id = conn.execute(
                    "INSERT INTO itens (nome, nome_busca, grupo, unidade, so_necessidade, criado_por) VALUES (?,?,?,?,?,?)",
                    (nome, busca, d.grupo, " ".join(d.unidade.split()), _so_necessidade(d), u["id"])).lastrowid
                conn.execute("INSERT INTO itens_tipo (item_id, tipo) VALUES (?, 'so_pedido')", (item_id,))  # pendente
            if d.abrigo_id is not None:
                conn.execute(SQL_USAR_PENDENTE, (d.abrigo_id, item_id))
            conn.commit()
            return {"item": _item(conn.execute(SQL_ITEM, (item_id,)).fetchone()), "existente": bool(achado), "possiveis_duplicados": []}
        finally:
            conn.close()

    return r
