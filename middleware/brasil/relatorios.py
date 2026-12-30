"""Relatório do Gestor Regional: uma linha por abrigo e centro que ele vê, e os totais, em JSON e em CSV.

Só contagens, nunca nome nem dado de abrigado. Quem aparece é quem `cobertura.lugares_visiveis` devolve, a mesma visão do
painel (sensível só com aprovação válida). O centro não tem pessoas nem capacidade, e nunca entra nessas somas (ADR 0013).
No total, as pessoas são de todos os abrigos e as vagas só dos ativos: o inativo recusa chegadas, mas quem está lá continua.
Necessidades são contadas por item, porque as unidades diferem. Abertos (com os escalados) e a caminho são os de agora;
recebidos, os do período. Os dias são os de Brasília. O CSV termina com a nota da tela e a hora em que foi gerado.
"""
import csv
import io
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response

from . import db, malha
from .abrigados import BRASILIA, presentes_por_abrigo
from .acesso import Acesso
from .cobertura import lugares_visiveis
from .config import Config
from .estoque import GRUPOS

DIAS_PADRAO, DIAS_NO_MAXIMO = 7, 366
PRIORIDADES = ("urgente", "precisa")
PEDIDOS = ("abertos", "a_caminho", "recebidos")
FORMULA = ("=", "+", "-", "@", "\t", "\r", "\n")  # começo que uma planilha leria como fórmula

# o "+" tira o índice da chave do agrupamento: com ele o SQLite buscaria cada linha fora de ordem (48 → 23 ms na base da ADR 0016)
SQL_NECESSIDADES = (
    "SELECT ai.abrigo_id, i.grupo, ai.status, COUNT(*) FROM abrigo_itens ai JOIN itens i ON i.id = ai.item_id "
    "WHERE ai.status IN ('urgente','precisa') GROUP BY +ai.abrigo_id, i.grupo, ai.status"
)
SQL_PEDIDOS = (
    "SELECT abrigo_id, SUM(estado IN ('aberto','escalado')), SUM(estado = 'a_caminho'), SUM(estado = 'recebido') FROM pedidos "
    "WHERE estado IN ('aberto','escalado','a_caminho') OR (estado = 'recebido' AND recebido_em >= ? AND recebido_em < ?) "
    "GROUP BY abrigo_id"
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


def _sem_necessidades() -> dict:
    return {g: dict.fromkeys(PRIORIDADES, 0) for g in GRUPOS}


def relatorio(conn, regional_id: int, de: date, ate: date) -> dict:
    """Listas fechadas de campos. As contagens vêm agrupadas do banco; a visão escolhe de quem."""
    presentes = presentes_por_abrigo(conn)
    necessidades: dict[int, dict] = {}
    for lugar, grupo, status, n in conn.execute(SQL_NECESSIDADES):
        necessidades.setdefault(lugar, _sem_necessidades())[grupo][status] = n
    janela = (_inicio_do_dia(de), _inicio_do_dia(ate + timedelta(days=1)))
    pedidos = {lugar: dict(zip(PEDIDOS, n)) for lugar, *n in conn.execute(SQL_PEDIDOS, janela)}
    m = malha.carregar()
    lugares = [{"id": a["id"], "tipo": "centro" if a["centro"] else "abrigo", "nome": a["nome"],
                "municipio": (m.info(a["municipio_ibge"]) or {}).get("nome"), "uf": a["uf"], "ativo": bool(a["ativo"]),
                "pessoas": None if a["centro"] else presentes.get(a["id"], 0), "capacidade": a["capacidade"],
                "grupos": necessidades.get(a["id"]) or _sem_necessidades(),
                "pedidos": pedidos.get(a["id"]) or dict.fromkeys(PEDIDOS, 0)}
               for a, _ in sorted(lugares_visiveis(conn, regional_id), key=lambda x: x[0]["centro"])]
    abrigos = [x for x in lugares if x["tipo"] == "abrigo"]
    totais = {"pessoas": sum(x["pessoas"] for x in abrigos), "capacidade": sum(x["capacidade"] for x in abrigos if x["ativo"]),
              "grupos": {g: {p: sum(x["grupos"][g][p] for x in lugares) for p in PRIORIDADES} for g in GRUPOS},
              "pedidos": {e: sum(x["pedidos"][e] for x in lugares) for e in PEDIDOS}}
    # sem lugares, a tela só manda escolher municípios a quem não tem nenhum
    tem_municipios = conn.execute("SELECT 1 FROM regional_municipios WHERE regional_id=? LIMIT 1", (regional_id,)).fetchone()
    return {"periodo": {"de": de.isoformat(), "ate": ate.isoformat()}, "lugares": lugares, "totais": totais,
            "tem_municipios": tem_municipios is not None}


def _texto(valor: str | None) -> str:
    """Texto que uma planilha não executa como fórmula."""
    valor = valor or ""
    return f"'{valor}" if valor.startswith(FORMULA) else valor


def _dia(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def em_csv(r: dict, gerado: datetime) -> bytes:
    """Uma linha por lugar, a de total e, no fim, a nota da tela com a hora de geração (`gerado`, escrita em Brasília),
    no primeiro campo e com as outras colunas vazias. BOM e ";" para a planilha em português abrir direto."""
    saida = io.StringIO()
    linhas = csv.writer(saida, delimiter=";")
    cabecalho = ["Tipo", "Nome", "Município", "UF", "Ativo", "Pessoas", "Capacidade",
                 *(f"{nome} {p}" for nome in GRUPOS.values() for p in PRIORIDADES),
                 "Pedidos abertos agora", "Pedidos a caminho agora", "Pedidos recebidos no período"]
    linhas.writerow(cabecalho)

    def numeros(x: dict) -> list:
        return [x["pessoas"], x["capacidade"], *(x["grupos"][g][p] for g in GRUPOS for p in PRIORIDADES),
                *(x["pedidos"][e] for e in PEDIDOS)]
    for x in r["lugares"]:
        linhas.writerow(["Centro" if x["tipo"] == "centro" else "Abrigo", _texto(x["nome"]), _texto(x["municipio"]),
                         x["uf"], "Sim" if x["ativo"] else "Não", *numeros(x)])
    linhas.writerow(["", "Total", "", "", "", *numeros(r["totais"])])
    nota = (f"Gerado em {gerado.astimezone(BRASILIA):%d/%m/%Y %H:%M} (horário de Brasília). O período de "
            f"{_dia(r['periodo']['de'])} a {_dia(r['periodo']['ate'])} vale só para os pedidos recebidos; o resto é de agora.")
    linhas.writerow([nota, *[""] * (len(cabecalho) - 1)])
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
        return Response(em_csv(dados, datetime.now(BRASILIA)), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f"attachment; filename={nome}", "Cache-Control": "no-store"})

    return r
