"""O que a ONG vê dos seus abrigos: contagens, nunca nomes (ADR 0018, Q42, Q43, Q44).

`GET /ong/abrigos` devolve uma lista fechada, abrigo a abrigo: número de pessoas só a partir de 5 (de 1 a 4 sai "menos
de 5"), sem totais nem "vagas" (somar ou subtrair devolveria o número escondido), sem lat, lon, nome, família ou estoque, e
sem endereço no abrigo sensível. De cada grupo de itens vai só o status do pior, a cor da bolinha (ADR 0023): nunca o item,
os dias, a sugestão ou o estoque. Os abrigos vêm só de `ong.abrigos_da_ong` (vínculo atual, sem centro); este módulo não lê
a tabela de abrigos nem a do vínculo.
"""
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from . import abrigados, cartoes, db, malha
from .acesso import Acesso
from .config import Config
from .estoque import GRUPOS
from .ong import abrigos_da_ong

PAPEL = "org"
NECESSIDADES = ("idoso", "deficiencia", "saude", "gestante")
LIMITE_EXATO = 5  # abaixo disso o número não sai do servidor (Q44)
MENOS = "menos de 5"

# só abrigo, necessidade e contagem: nenhuma coluna de nome entra no SELECT
SQL_NECESSIDADES = (
    "SELECT a.abrigo_id, j.value AS necessidade, COUNT(*) AS n FROM abrigados a, json_each(a.necessidades) j "
    "WHERE a.saida_em IS NULL AND a.abrigo_id IN (SELECT value FROM json_each(?)) GROUP BY a.abrigo_id, j.value"
)
SQL_CONVITES = (
    "SELECT id, abrigo_id, email, estado, expira_em FROM ong_convites "
    "WHERE ong_id=? AND tipo='gestao' AND abrigo_id IS NOT NULL AND estado IN ('pendente','aceito') "
    "AND (estado='pendente' OR encerrado_em IS NULL) ORDER BY id"
)
SQL_ITENS = (
    "SELECT i.id, i.nome, i.grupo, i.unidade, i.so_necessidade FROM itens i JOIN itens_tipo t ON t.item_id = i.id "
    "WHERE t.situacao = 'aprovado' ORDER BY i.nome_busca"
)


def contagem(n: int) -> dict:
    """Q44: 0 e 5 ou mais saem exatos; de 1 a 4 só o rótulo, o número nunca sai."""
    if 1 <= n < LIMITE_EXATO:
        return {"n": None, "rotulo": MENOS}
    return {"n": n, "rotulo": str(n)}


def _vencido(expira_em: str) -> bool:
    try:
        t = datetime.fromisoformat(expira_em)
    except ValueError:
        return True
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t <= datetime.now(timezone.utc)


def _convites(conn, ong_id: int) -> tuple[dict, dict]:
    """Por abrigo: o e-mail do gestor que a ONG convidou e o convite ainda pendente (o vencido não conta)."""
    gestores, pendentes = {}, {}
    for c in conn.execute(SQL_CONVITES, (ong_id,)):
        if c["estado"] == "aceito":
            gestores[c["abrigo_id"]] = c["email"]
        elif not _vencido(c["expira_em"]):
            pendentes[c["abrigo_id"]] = {"id": c["id"], "email": c["email"], "expira_em": c["expira_em"]}
    return gestores, pendentes


def abrigos_para_ong(conn, ong_id: int) -> list[dict]:
    """A lista fechada da seção 4 do desenho, sem gestor primeiro e depois por nome."""
    meus = abrigos_da_ong(conn, ong_id)
    ids = [a["id"] for a in meus]
    presentes = abrigados.presentes_por_abrigo(conn)
    especiais = {}
    for r in conn.execute(SQL_NECESSIDADES, (json.dumps(ids),)):
        especiais.setdefault(r["abrigo_id"], {})[r["necessidade"]] = r["n"]
    gestores, pendentes = _convites(conn, ong_id)
    itens = cartoes.por_lugar(conn, ids, cartoes.agora())
    malha_br = malha.carregar()
    saida = []
    for a in meus:
        info = malha_br.info(a["municipio_ibge"]) if a["municipio_ibge"] else None
        sem_gestor = a["gestor_id"] == ong_id
        item = {
            "id": a["id"], "nome": a["nome"], "municipio": info.get("nome") if info else None, "uf": a["uf"],
            "tipo": a["tipo"], "ativo": bool(a["ativo"]), "verificado": bool(a["verificado"]),
            "sensivel": bool(a["sensivel"]), "relacao": a["relacao"], "sem_gestor": sem_gestor,
            "gestor_email": None if sem_gestor else gestores.get(a["id"]),
            "convite_pendente": pendentes.get(a["id"]) if sem_gestor else None,
            "capacidade": a["capacidade"], "presentes": contagem(presentes.get(a["id"], 0)),
            "necessidades_especiais": {k: contagem(especiais.get(a["id"], {}).get(k, 0)) for k in NECESSIDADES},
            "grupos": {g: cartoes.pior_status([c for c in itens[a["id"]] if c["grupo"] == g]) for g in GRUPOS},
        }
        if not a["sensivel"]:  # Q42: o abrigo sensível não leva endereço
            item["endereco"] = a["endereco"]
        saida.append(item)
    return sorted(saida, key=lambda x: (not x["sem_gestor"], x["nome"].casefold(), x["id"]))


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    ong = acesso.exige(PAPEL)

    @r.get("/ong/abrigos")
    def meus_abrigos(u: dict = Depends(ong)):
        """Os abrigos desta ONG com vínculo atual, sem gestor primeiro; só contagens (Q44), nunca pessoas."""
        conn = db.conectar(cfg)
        try:
            return abrigos_para_ong(conn, u["id"])
        finally:
            conn.close()

    @r.get("/ong/itens")
    def itens(u: dict = Depends(ong)):
        """A lista de itens que existe, só leitura: a ONG não cria item (P11)."""
        conn = db.conectar(cfg)
        try:
            return [{**dict(i), "so_necessidade": bool(i["so_necessidade"])} for i in conn.execute(SQL_ITENS)]
        finally:
            conn.close()

    return r
