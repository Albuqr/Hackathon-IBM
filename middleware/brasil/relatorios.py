"""Relatório do Gestor Regional: uma linha por abrigo e centro que ele vê, e os totais, em JSON e em CSV.

Só contagens, nunca nome nem dado de abrigado. Quem aparece é quem `cobertura.lugares_visiveis` devolve, a mesma visão do
painel (sensível só com aprovação válida). O centro não tem pessoas nem capacidade, e nunca entra nessas somas (ADR 0013).
De cada grupo vai o pior item, por escrito, com a mesma regra da página do abrigo (`cartoes.cobertura`, ADR 0021); a linha da
região é o pior item e quantos abrigos estão Urgentes, porque uma média esconderia o abrigo sem água. Os pedidos recebidos
são os do período; os outros, os de agora. Os dias são os de Brasília.
"""
import csv
import io
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response

from . import db, malha
from .abrigados import BRASILIA, presentes_por_abrigo
from .acesso import Acesso
from .cartoes import PRECISA, cobertura
from .cobertura import cartoes_de, lugares_visiveis
from .config import Config
from .estoque import GRUPOS
from .necessidade import GRAVIDADE

DIAS_PADRAO, DIAS_NO_MAXIMO = 7, 366
PEDIDOS = {"abertos": "Pedidos abertos", "escalados": "Pedidos escalados", "aguardando_saida": "Pedidos aguardando saída",
           "a_caminho": "Pedidos a caminho", "recebidos": "Pedidos recebidos"}
STATUS = {"urgente": "Urgente", "precisa": "Precisa", "ok": "OK", "sobrando": "Sobrando"}
FORMULA = ("=", "+", "-", "@", "\t", "\r", "\n")  # começo que uma planilha leria como fórmula

# lê a tabela, e não a vista, para usar o índice (ADR 0016): nela o que aguarda saída também é 'a_caminho' (ADR 0020)
SQL_PEDIDOS = (
    "SELECT p.abrigo_id, SUM(p.estado = 'aberto'), SUM(p.estado = 'escalado'), "
    "SUM(p.estado = 'a_caminho' AND s.pedido_id IS NOT NULL AND s.saiu_em IS NULL), "
    "SUM(p.estado = 'a_caminho' AND (s.pedido_id IS NULL OR s.saiu_em IS NOT NULL)), SUM(p.estado = 'recebido') "
    "FROM pedidos p LEFT JOIN pedido_saidas s ON s.pedido_id = p.id "
    "WHERE p.estado IN ('aberto','escalado','a_caminho') OR (p.estado = 'recebido' AND p.recebido_em >= ? AND p.recebido_em < ?) "
    "GROUP BY p.abrigo_id"
)


def periodo(de: date | None, ate: date | None) -> tuple[date, date]:
    """O período pedido, com os dois dias incluídos; sem datas, os últimos 7 dias, com hoje."""
    ate = ate or datetime.now(BRASILIA).date()
    if not all(2000 <= d.year <= 2100 for d in (de, ate) if d):
        raise HTTPException(422, "Escolha um período entre 2000 e 2100.")
    de = de or ate - timedelta(days=DIAS_PADRAO - 1)
    if de > ate:
        raise HTTPException(422, "A data inicial não pode ser depois da data final.")
    if (ate - de).days >= DIAS_NO_MAXIMO:
        raise HTTPException(422, f"Escolha um período de até {DIAS_NO_MAXIMO} dias.")
    return de, ate


def _inicio_do_dia(dia: date) -> str:
    """A meia-noite de Brasília no formato em que o banco guarda as horas (UTC)."""
    return datetime.combine(dia, time(), BRASILIA).astimezone(timezone.utc).isoformat()


def _gravidade(c: dict) -> tuple:
    """Do pior para o melhor: o status, e nele o que cobre menos. Quem não tem status fica por último."""
    parte = c["dias"] / 7 if c["dias"] is not None else c["parte"] if c["parte"] is not None else float("inf")
    return GRAVIDADE.index(c["status"]) if c["status"] else len(GRAVIDADE), parte


def _escrito(c: dict) -> dict:
    """O item como o relatório o mostra: "Água: 1 dia", "Bombeiros: pedido aberto", "Alimentos: sem referência"."""
    quanto = (cobertura(c) or ("pedido aberto" if c["aberto"] else "pedido a caminho" if c["vindo"] else None)
              or ("nunca contado" if c["falta_para_calcular"] == "nunca_contado" else "sem referência"))
    return {"status": c["status"], "texto": f"{c['nome']}: {quanto}"}


def _pior_do_grupo(itens: list[dict], centro: bool) -> dict | None:
    """None sem nada a dizer. O centro não consome: dele só interessa o que falta. O só pedido entra quando há pedido ou marca."""
    if centro:
        itens = [c for c in itens if c["status"] in PRECISA]
    itens = [c for c in itens if c["status"] or c["tipo_item"] != "so_pedido" or c["aberto"] or c["vindo"]]
    return _escrito(min(itens, key=_gravidade)) if itens else None


def _regiao(abrigos: list[tuple[dict, list[dict]]]) -> dict:
    """O pior item em falta nos abrigos ativos, e em quantos deles há item Urgente (P8)."""
    faltas = [(c, a["nome"]) for a, itens in abrigos for c in itens if c["status"] in PRECISA]
    pior, onde = min(faltas, key=lambda x: _gravidade(x[0]), default=(None, None))
    return {"abrigos": len(abrigos), "urgentes": sum(any(c["status"] == "urgente" for c in itens) for _, itens in abrigos),
            "pior": pior and {**_escrito(pior), "abrigo": onde}}


def relatorio(conn, regional_id: int, de: date, ate: date) -> dict:
    """Listas fechadas de campos. As contagens vêm agrupadas do banco; a visão escolhe de quem."""
    presentes = presentes_por_abrigo(conn)
    visiveis = sorted(lugares_visiveis(conn, regional_id), key=lambda x: x[0]["centro"])
    itens = cartoes_de(conn, [a for a, _ in visiveis])
    janela = (_inicio_do_dia(de), _inicio_do_dia(ate + timedelta(days=1)))
    pedidos = {lugar: dict(zip(PEDIDOS, n)) for lugar, *n in conn.execute(SQL_PEDIDOS, janela)}
    m = malha.carregar()
    lugares = [{"id": a["id"], "tipo": "centro" if a["centro"] else "abrigo", "nome": a["nome"],
                "municipio": (m.info(a["municipio_ibge"]) or {}).get("nome"), "uf": a["uf"], "ativo": bool(a["ativo"]),
                "pessoas": None if a["centro"] else presentes.get(a["id"], 0), "capacidade": a["capacidade"],
                "grupos": {g: _pior_do_grupo([c for c in itens[a["id"]] if c["grupo"] == g], bool(a["centro"])) for g in GRUPOS},
                "pedidos": pedidos.get(a["id"]) or dict.fromkeys(PEDIDOS, 0)}
               for a, _ in visiveis]
    abrigos = [x for x in lugares if x["tipo"] == "abrigo"]
    totais = {"pessoas": sum(x["pessoas"] for x in abrigos), "capacidade": sum(x["capacidade"] for x in abrigos),
              "pedidos": {e: sum(x["pedidos"][e] for x in lugares) for e in PEDIDOS}}
    return {"periodo": {"de": de.isoformat(), "ate": ate.isoformat()}, "lugares": lugares, "totais": totais,
            "regiao": _regiao([(a, itens[a["id"]]) for a, _ in visiveis if a["ativo"] and not a["centro"]])}


def _texto(valor: str | None) -> str:
    """Texto que uma planilha não executa como fórmula."""
    valor = valor or ""
    return f"'{valor}" if valor.startswith(FORMULA) else valor


def em_csv(r: dict) -> bytes:
    """Uma linha por lugar, a de total e a da região. BOM e ";" para a planilha em português abrir direto."""
    saida = io.StringIO()
    linhas = csv.writer(saida, delimiter=";")
    cabecalho = ["Tipo", "Nome", "Município", "UF", "Ativo", "Pessoas", "Capacidade",
                 *(titulo for nome in GRUPOS.values() for titulo in (f"{nome} status", f"{nome} pior item")), *PEDIDOS.values()]
    linhas.writerow(cabecalho)

    def numeros(x: dict, grupos: dict) -> list:
        piores = [grupos.get(g) or {"status": None, "texto": None} for g in GRUPOS]
        return [x["pessoas"], x["capacidade"], *(v for p in piores for v in (STATUS.get(p["status"]), _texto(p["texto"]))),
                *(x["pedidos"][e] for e in PEDIDOS)]
    for x in r["lugares"]:
        linhas.writerow(["Centro" if x["tipo"] == "centro" else "Abrigo", _texto(x["nome"]), _texto(x["municipio"]),
                         x["uf"], "Sim" if x["ativo"] else "Não", *numeros(x, x["grupos"])])
    linhas.writerow(["", "Total", "", "", "", *numeros(r["totais"], {})])
    regiao, pior = r["regiao"], r["regiao"]["pior"]
    linhas.writerow(["", f"Região: {regiao['urgentes']} de {regiao['abrigos']} abrigos com item Urgente. Pior item: "
                         + (f"{pior['texto']} ({pior['abrigo']})" if pior else "nenhum em falta"), *[""] * (len(cabecalho) - 2)])
    return saida.getvalue().encode("utf-8-sig")


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    regional = acesso.regional_confirmado()

    def montar(de: date | None, ate: date | None, u: dict) -> dict:
        dias = periodo(de, ate)
        conn = db.conectar(cfg)
        try:
            return relatorio(conn, u["id"], *dias)
        finally:
            conn.close()

    @r.get("/regional/relatorio")
    def resumo(de: date | None = None, ate: date | None = None, u: dict = Depends(regional)):
        return montar(de, ate, u)

    @r.get("/regional/relatorio.csv")
    def arquivo(de: date | None = None, ate: date | None = None, u: dict = Depends(regional)):
        dados = montar(de, ate, u)
        nome = "relatorio-regional-{de}-{ate}.csv".format(**dados["periodo"])
        return Response(em_csv(dados), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f"attachment; filename={nome}", "Cache-Control": "no-store"})

    return r
