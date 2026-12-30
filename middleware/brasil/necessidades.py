"""Necessidades do Regional (ADR 0021): o que falta em todos os abrigos e centros que ele vê, do pior para o menos grave,
com as origens sugeridas; e os abrigos sem contagem, em que ele pode contar e pedir.

A lista é só leitura e não reserva nada: quem confere e grava o envio é `pedidos.enviar`. O item vem de `cartoes`, então o
status é o mesmo que o gestor vê. As respostas são listas fechadas: do abrigo sai o total de pessoas, nunca quantas têm
problema de saúde ou são gestantes, nem o consumo e a sugestão de pedido, de onde esse número sai por conta.
"""
import json
import math
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException

from . import cartoes, db, estoque_calculado, pedidos
from .acesso import PAPEL_REGIONAL, Acesso
from .assistentes import haversine_km
from .cobertura import abrigo_do_regional, lugares_visiveis
from .config import Config
from .necessidade import GRAVIDADE
from .ong import PAPEL_ONG

MAX_ORIGENS = 3
EM_FALTA = ("urgente", "precisa")
CAMPOS_DO_ITEM = ("id", "nome", "grupo", "unidade", "tipo_item", "status", "contado_em", "precisa_contar", "pedida")
FORA_DA_SUGESTAO = timedelta(hours=24)  # a origem que não confirmou a saída daquele item
SQL_ABERTOS = ("SELECT id, abrigo_id, item_id, quantidade, estado, criado_em FROM vista_pedidos "
               "WHERE estado IN ('aberto','escalado') AND abrigo_id IN (SELECT value FROM json_each(?))")
# os envios que a origem deixou vencer ou avisou que não vão sair; o vencido que chegou mesmo assim está 'recebido'
SQL_NAO_SAIRAM = (
    "SELECT p.abrigo_id, p.item_id, p.criado_em, p.fonte_abrigo_id, o.nome AS fonte_nome FROM pedido_saidas s "
    "JOIN vista_pedidos p ON p.id = s.pedido_id JOIN vista_abrigos o ON o.id = p.fonte_abrigo_id "
    "LEFT JOIN pedido_cancelamentos c ON c.pedido_id = p.id WHERE p.estado = 'cancelado' "
    "AND (s.expirou_em > :desde OR (c.motivo = :recusa AND c.cancelado_em > :desde)) ORDER BY p.id"
)
# o abrigo que a ONG criou e ainda não tem gestor é da própria ONG (ADR 0018)
SQL_SEM_GESTOR = "SELECT a.id FROM vista_abrigos a JOIN users u ON u.id = a.gestor_id WHERE u.role = ?"
SQL_QUEM_CONTOU = ("SELECT u.role FROM abrigo_estoque e JOIN users u ON u.id = e.contado_por "
                   "WHERE e.abrigo_id = ? AND e.item_id = ?")


def sugerir(falta: float, origens: list[dict]) -> tuple[list[dict], float]:
    """(o que mandar de cada origem, o que fica em aberto). `origens` da mais perto para a mais longe, cada uma com o que
    `cede`. A mais perto que cobre tudo sozinha; se nenhuma cobre, até três, da mais perto para a mais longe."""
    sozinha = next((o for o in origens if o["cede"] >= falta), None)
    sugeridas = []
    for o in [sozinha] if sozinha else origens[:MAX_ORIGENS]:
        quantidade = min(o["cede"], falta)
        sugeridas.append({**o, "quantidade": quantidade})
        falta = round(falta - quantidade, 6)
        if not falta:
            break
    return sugeridas, falta


def _afetadas(c: dict) -> int:
    """Quem sente a falta: no item por pessoa, as pessoas sem ele; nos outros, todas as presentes."""
    if c["parte"] is None:
        return c["pessoas"]
    return max(0, math.ceil(round(c["pessoas"] * (1 - c["parte"]), 6)))


def _origens(destino: dict, item_id: int, cedem: list[tuple[dict, float]], fora: set[tuple[int, int]]) -> list[dict]:
    """Os lugares que cedem o item, da mais perto para a mais longe do destino, sem ele e sem os que não confirmaram."""
    achadas = [{"tipo": "centro" if o["centro"] else "abrigo", "id": o["id"], "nome": o["nome"], "cede": cede,
                "km": round(haversine_km(destino["lat"], destino["lon"], o["lat"], o["lon"]), 1)}
               for o, cede in cedem if o["id"] != destino["id"] and (o["id"], item_id) not in fora]
    return sorted(achadas, key=lambda o: (o["km"], o["id"]))


def listar(conn, lugares: list[dict], itens: dict[int, list[dict]], agora: datetime) -> list[dict]:
    """Os pedidos abertos e escalados destes lugares, na ordem: status, o que não saiu da origem, pessoas, espera."""
    lugar = {a["id"]: a for a in lugares}
    cedem: dict[int, list[tuple[dict, float]]] = {}
    for a in lugares:
        for c in itens[a["id"]]:
            # do abrigo sem contagem a sobra pode não existir; o centro inativo não manda
            if c["cede"] and (a["ativo"] if a["centro"] else not c["precisa_contar"]):
                cedem.setdefault(c["id"], []).append((a, c["cede"]))
    falhas = conn.execute(SQL_NAO_SAIRAM, {"desde": (agora - FORA_DA_SUGESTAO).isoformat(),
                                           "recusa": pedidos.MOTIVO_RECUSA}).fetchall()
    fora = {(f["fonte_abrigo_id"], f["item_id"]) for f in falhas}
    cartao = {(aid, c["id"]): c for aid, deles in itens.items() for c in deles}
    saida = []
    for p in conn.execute(SQL_ABERTOS, (json.dumps(list(lugar)),)):
        destino, c = lugar[p["abrigo_id"]], cartao[p["abrigo_id"], p["item_id"]]
        # o que reabre fica com a data do pedido original: um pedido feito depois da falha não a herda
        nao_saiu = {f["fonte_nome"] if f["fonte_abrigo_id"] in lugar else pedidos.OUTRO_ABRIGO for f in falhas
                    if (f["abrigo_id"], f["item_id"]) == (p["abrigo_id"], p["item_id"]) and p["criado_em"] <= f["criado_em"]}
        origens, em_aberto = sugerir(p["quantidade"], _origens(destino, p["item_id"], cedem.get(p["item_id"], []), fora))
        saida.append({"pedido_id": p["id"], "abrigo_id": destino["id"], "abrigo_nome": destino["nome"],
                      "centro": bool(destino["centro"]),
                      "item_id": c["id"], "item_nome": c["nome"], "grupo": c["grupo"], "unidade": c["unidade"],
                      "tipo_item": c["tipo_item"],
                      "status": c["status"], "quantidade": p["quantidade"], "estado": p["estado"], "pessoas": _afetadas(c),
                      "criado_em": p["criado_em"], "nao_saiu": sorted(nao_saiu), "origens": origens, "em_aberto": em_aberto})
    return sorted(saida, key=lambda n: (GRAVIDADE.index(n["status"]) if n["status"] else len(GRAVIDADE), not n["nao_saiu"],
                                        -n["pessoas"], n["criado_em"], n["pedido_id"]))


def _sem_gestor(conn) -> set[int]:
    return {r[0] for r in conn.execute(SQL_SEM_GESTOR, (PAPEL_ONG,))}


def _sem_contagem(conn, lugares: list[dict], itens: dict[int, list[dict]], u: dict, agora: datetime) -> list[dict]:
    """Os abrigos ativos com contagem vencida, e todos os sem gestor. Onde ninguém nunca contou, vale a lista inteira."""
    sem_gestor = _sem_gestor(conn)
    abrigos = [a for a in lugares if not a["centro"] and a["ativo"]]
    inteira = cartoes.por_lugar(conn, [a["id"] for a in abrigos if a["id"] in sem_gestor or not any(
        c["contado_em"] for c in itens[a["id"]])], agora, usados=False, quem=u["id"])
    saida = []
    for a in abrigos:
        orfao = a["id"] in sem_gestor
        mostra = [c for c in inteira.get(a["id"], itens[a["id"]]) if c["usa"] and (orfao or c["precisa_contar"])]
        if mostra:
            saida.append({"abrigo_id": a["id"], "abrigo_nome": a["nome"], "sem_gestor": orfao, "itens": [
                {k: c[k] for k in CAMPOS_DO_ITEM} for c in mostra]})
    return saida


def _sem_pedido(lugares: list[dict], itens: dict[int, list[dict]]) -> list[dict]:
    """Os lugares ativos com item em falta que ninguém pediu, do pior para o menos grave e, no empate, com mais pessoas. Vai
    só o status: a quantidade sugerida deixaria calcular quantas pessoas têm problema de saúde (ADR 0021)."""
    saida = []
    for a in lugares:
        faltam = [c for c in itens[a["id"]] if a["ativo"] and c["usa"] and c["status"] in EM_FALTA and not c["pedida"]]
        if faltam:
            saida.append({"abrigo_id": a["id"], "abrigo_nome": a["nome"], "centro": bool(a["centro"]), "pessoas": faltam[0]["pessoas"],
                          "itens": [{k: c[k] for k in ("id", "nome", "status")}
                                    for c in sorted(faltam, key=lambda c: GRAVIDADE.index(c["status"]))]})
    return sorted(saida, key=lambda s: (GRAVIDADE.index(s["itens"][0]["status"]), -s["pessoas"], s["abrigo_id"]))


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    regional = acesso.exige_confirmado(PAPEL_REGIONAL)

    def mudar(abrigo_id: int, item_id: int, u: dict, gravar) -> dict:
        """Confere o abrigo e o item, grava e devolve o item, tudo na mesma transação."""
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            abrigo, _ = abrigo_do_regional(conn, abrigo_id, u)
            if not abrigo["ativo"]:
                raise HTTPException(409, "O abrigo está inativo")
            if not cartoes.linhas(conn, [abrigo_id], item_id, quem=u["id"]):
                raise HTTPException(404, "Item não encontrado")
            agora = cartoes.agora()
            gravar(conn, abrigo, agora)
            c = cartoes.um(conn, abrigo_id, item_id, agora)
            conn.commit()
            return {k: c[k] for k in ("estoque", *CAMPOS_DO_ITEM)}
        finally:
            conn.close()  # sem commit, fecha desfazendo a transação aberta

    @r.get("/regional/necessidades")
    def rota_necessidades(u: dict = Depends(regional)):
        """O que falta, do pior para o menos grave, com as origens sugeridas; e, à parte, o que falta sem pedido e os abrigos
        sem contagem."""
        conn = db.conectar(cfg)
        try:
            lugares = [a for a, _ in lugares_visiveis(conn, u["id"])]
            # itens e pedidos do mesmo instante: quem grava espera. A visão, que é o mais demorado, fica fora da espera
            conn.execute("BEGIN")
            agora = cartoes.agora()
            itens = cartoes.por_lugar(conn, [a["id"] for a in lugares], agora, do_gestor=True)
            return {"necessidades": listar(conn, lugares, itens, agora), "sem_pedido": _sem_pedido(lugares, itens),
                    "sem_contagem": _sem_contagem(conn, lugares, itens, u, agora)}
        finally:
            conn.close()

    @r.put("/regional/abrigos/{abrigo_id}/estoque/{item_id}/contagem")
    def rota_contar(abrigo_id: int, item_id: int, d: estoque_calculado.Contagem, u: dict = Depends(regional)):
        """A contagem no nome do Regional, só onde a do gestor venceu ou nunca existiu, ou onde não há gestor."""
        def gravar(conn, abrigo, agora):
            c = cartoes.um(conn, abrigo_id, item_id, agora)
            if c["tipo_item"] != "so_pedido" and not c["precisa_contar"] and abrigo_id not in _sem_gestor(conn):
                raise HTTPException(409, "Só dá para contar aqui o item sem contagem há mais de 2 dias")
            estoque_calculado.contar(conn, abrigo, item_id, d.quantidade, u, agora)
        return mudar(abrigo_id, item_id, u, gravar)

    @r.put("/regional/abrigos/{abrigo_id}/estoque/{item_id}/pedido")
    def rota_pedir(abrigo_id: int, item_id: int, d: estoque_calculado.Quantidade, u: dict = Depends(regional)):
        """O pedido em nome do abrigo sem gestor, ou do item que um Regional contou por último (P3)."""
        def gravar(conn, _abrigo, agora):
            contou = conn.execute(SQL_QUEM_CONTOU, (abrigo_id, item_id)).fetchone()
            if abrigo_id not in _sem_gestor(conn) and (contou is None or contou[0] != PAPEL_REGIONAL):
                raise HTTPException(409, "Quem pede este item é o gestor do abrigo")
            if not cartoes.um(conn, abrigo_id, item_id, agora)["usa"]:
                raise HTTPException(409, "O abrigo avisou que não usa este item")
            pedidos.pedir(conn, abrigo_id, item_id, d.quantidade, agora)
        return mudar(abrigo_id, item_id, u, gravar)

    return r
