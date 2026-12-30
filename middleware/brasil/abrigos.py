"""Abrigos do gestor de abrigo (ADR 0005).

O abrigo funciona assim que é criado, marcado "não verificado". Só o gestor dono vê e edita o abrigo;
abrigo de outro gestor responde 404 (não revela que existe). A verificação de verdade ainda não existe:
`POST /dev/abrigos/{id}/verificar` só existe com BRASIL_DEV_LOGIN=1 e CRISIS_MODO_DEV=1; em produção, 404.

`abrigo_do_gestor` é reusado pelos módulos de abrigados e estoque.

Um centro de distribuição é uma linha de `abrigos` marcada em `centros` (ADR 0013). O filtro mora no esquema (db.py): toda
leitura passa por `vista_abrigos` (sem os centros, o padrão) ou por `vista_lugares` (com eles), menos a do merge, que copia
a tabela inteira; gravar é na tabela.
"""
import math
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from . import db, ingestao, malha
from .acesso import Acesso
from .aprovacoes import abrigo_editado
from .config import Config

PAPEL = "gestor_abrigo"
TIPOS = ("permanente", "temporario")
KM_MAPA = 10  # o mapa da tela do abrigo mostra as crises a até ~10 km dele, para cada lado
KM_MALHA = 40  # e o fundo (municípios e UFs) até ~40 km, para cobrir a tela no zoom inicial
CAMPOS_CRISE_MAPA = ("id", "title", "lat", "lon", "severity", "crisis_type", "source", "verificacao")

SQL_ABRIGO = (
    "SELECT id, gestor_id, nome, endereco, lat, lon, municipio_ibge, uf, capacidade, tipo, ativo, sensivel, "
    "verificado, verificado_em, criado_em FROM vista_abrigos WHERE id=?"
)
SQL_MEUS = (
    "SELECT id, gestor_id, nome, endereco, lat, lon, municipio_ibge, uf, capacidade, tipo, ativo, sensivel, "
    "verificado, verificado_em, criado_em FROM vista_abrigos WHERE gestor_id=? ORDER BY id"
)
SQL_LUGAR = "SELECT * FROM vista_lugares WHERE id=?"
SQL_LUGARES = "SELECT * FROM vista_lugares ORDER BY nome, id"
SQL_CENTROS = "SELECT * FROM vista_lugares WHERE centro ORDER BY nome, id"
SQL_CENTRO_INATIVO = "SELECT 1 FROM vista_lugares WHERE id=? AND centro AND NOT ativo"
SQL_SENSIVEIS = "SELECT id, nome, municipio_ibge, uf, ativo FROM vista_abrigos WHERE sensivel = 1"
SQL_MUNICIPIO_SENSIVEL = "SELECT municipio_ibge FROM vista_abrigos WHERE id=? AND sensivel=1"
SQL_CRISES_DO_ABRIGO = ("SELECT c.id, c.title, c.uf, c.severity FROM abrigo_crises ac JOIN crises c ON c.id=ac.crisis_id "
                        "WHERE ac.abrigo_id=? ORDER BY c.title")
SEM_MUNICIPIO = "Não achamos o município deste ponto. Confira o local."
NOME_CURTO = "Informe o nome do abrigo (2 letras ou mais)."
MUDOU = "Este abrigo mudou em outra tela. Recarregue para ver o que mudou."


class DadosAbrigo(BaseModel):
    nome: str = Field(min_length=2, max_length=200)
    endereco: str = Field("", max_length=300)
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    capacidade: int = Field(gt=0, le=100000)
    tipo: Literal["permanente", "temporario"]
    ativo: bool = True
    sensivel: bool = False
    crises: list[str] | None = None  # None na edição = mantém os vínculos
    # Na edição, o abrigo como a tela o carregou (os campos acima, com crises = ids em ordem). Se o abrigo mudou desde
    # então, 409 sem gravar nada. Sem `antes` (tela antiga), grava como veio.
    antes: dict | None = None


def nome_limpo(nome: str, msg: str) -> str:
    """O nome com os espaços juntos; menos de 2 caracteres → 422 com `msg` (a validação do pydantic conta os espaços)."""
    limpo = " ".join(nome.split())
    if len(limpo) < 2:
        raise HTTPException(422, msg)
    return limpo


def abrigo_do_gestor(conn, abrigo_id: int, u: dict) -> dict:
    """O abrigo, se for deste gestor. Inexistente, de outro gestor ou centro → 404 (mesma resposta, não revela)."""
    r = conn.execute(SQL_ABRIGO, (abrigo_id,)).fetchone()
    if not r or r["gestor_id"] != u["id"]:
        raise HTTPException(404, "Abrigo não encontrado")
    return dict(r)


def local(lat: float, lon: float) -> dict:
    """Município IBGE do ponto de um abrigo ou centro. A malha mínima corta o litoral: um ponto até KM_COSTA fora dela
    fica no município mais perto, e a etapa Local mostra qual é antes de seguir. Nenhum → 422."""
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise HTTPException(422, "Latitude e longitude inválidas")
    cod = malha.carregar().municipio_em(lat, lon, malha.KM_COSTA)
    if cod is None:
        raise HTTPException(422, SEM_MUNICIPIO)
    info = malha.carregar().info(cod) or {}
    return {"municipio_ibge": cod, "municipio": info.get("nome"), "uf": info.get("uf")}


def _crises_validas(conn, ids: list[str]) -> list[str]:
    limpos = list(dict.fromkeys(i.strip() for i in ids if i and i.strip()))
    faltam = [i for i in limpos if not conn.execute("SELECT 1 FROM crises WHERE id=?", (i,)).fetchone()]
    if faltam:
        raise HTTPException(422, f"Crise não encontrada: {', '.join(faltam)}")
    return limpos


def _vincular(conn, abrigo_id: int, ids: list[str]):
    conn.execute("DELETE FROM abrigo_crises WHERE abrigo_id=?", (abrigo_id,))
    conn.executemany("INSERT INTO abrigo_crises (abrigo_id, crisis_id) VALUES (?,?)", [(abrigo_id, i) for i in ids])


def completo(conn, a: dict) -> dict:
    """Abrigo para a resposta: booleanos, nome do município e crises vinculadas."""
    a = dict(a)
    for k in ("ativo", "sensivel", "verificado"):
        a[k] = bool(a[k])
    info = malha.carregar().info(a["municipio_ibge"]) if a.get("municipio_ibge") else None
    a["municipio"] = info.get("nome") if info else None
    a["crises"] = [dict(r) for r in conn.execute(SQL_CRISES_DO_ABRIGO, (a["id"],))]
    # abrigados (ADR 0006): só a contagem, nunca dados das pessoas
    a["presentes"] = conn.execute("SELECT COUNT(*) FROM abrigados WHERE abrigo_id=? AND saida_em IS NULL", (a["id"],)).fetchone()[0]
    return a


def _mesmo(campo: str, visto, agora) -> bool:
    """O valor que a tela viu bate com o do banco? Com os tipos de cada lado normalizados (no banco, ativo e sensível são
    0/1; no JSON, booleanos). Valor que não dá para comparar conta como diferente."""
    try:
        if campo in ("nome", "endereco"):
            return str(visto or "").strip() == str(agora or "").strip()
        if campo in ("lat", "lon"):
            if visto is None or agora is None:
                return visto is None and agora is None
            return abs(float(visto) - float(agora)) <= 1e-9
        if campo == "capacidade":
            return int(visto) == int(agora)
        if campo in ("ativo", "sensivel"):
            return bool(visto) == bool(agora)
        if campo == "crises":
            return isinstance(visto, list) and sorted(str(x) for x in visto) == sorted(agora)
        return visto == agora
    except (TypeError, ValueError):
        return False


def conferir_antes(conn, atual: dict, visto: dict):
    """409 se o abrigo mudou desde que a tela o carregou (G1-2): um rascunho velho não desfaz o que outra tela gravou,
    como desmarcar Sensível sem a aprovação do admin (ADR 0011). Compara só os campos que a tela mandou."""
    agora = {**atual, "crises": [r["id"] for r in conn.execute(SQL_CRISES_DO_ABRIGO, (atual["id"],))]}
    for campo in ("nome", "endereco", "lat", "lon", "capacidade", "tipo", "ativo", "sensivel", "crises"):
        if campo in visto and not _mesmo(campo, visto[campo], agora.get(campo)):
            raise HTTPException(409, MUDOU)


def caixa_em_volta(lat: float, lon: float, km: float = KM_MAPA) -> tuple[float, float, float, float]:
    """(sul, oeste, norte, leste) da caixa de ~km para cada lado do ponto."""
    dlat = km / 111.32
    dlon = km / (111.32 * math.cos(math.radians(lat)))
    return lat - dlat, lon - dlon, lat + dlat, lon + dlon


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    gestor = acesso.exige(PAPEL)

    def conectar():
        return db.conectar(cfg)

    @r.get("/abrigos")
    def meus_abrigos(u: dict = Depends(gestor)):
        conn = conectar()
        try:
            return [completo(conn, a) for a in conn.execute(SQL_MEUS, (u["id"],))]
        finally:
            conn.close()

    @r.get("/abrigos/municipio")
    def municipio_do_ponto(lat: float, lon: float, u: dict = Depends(gestor)):
        """Para a etapa Local: mostra o município antes de criar."""
        return local(lat, lon)

    @r.post("/abrigos")
    def criar_abrigo(d: DadosAbrigo, u: dict = Depends(gestor)):
        nome = nome_limpo(d.nome, NOME_CURTO)
        lugar = local(d.lat, d.lon)
        conn = conectar()
        try:
            crises = _crises_validas(conn, d.crises or [])
            cur = conn.execute(
                """INSERT INTO abrigos (gestor_id, nome, endereco, lat, lon, municipio_ibge, uf, capacidade, tipo, ativo, sensivel)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (u["id"], nome, d.endereco.strip(), d.lat, d.lon, lugar["municipio_ibge"], lugar["uf"],
                 d.capacidade, d.tipo, int(d.ativo), int(d.sensivel)))
            _vincular(conn, cur.lastrowid, crises)
            conn.commit()
            return completo(conn, abrigo_do_gestor(conn, cur.lastrowid, u))
        finally:
            conn.close()

    @r.get("/abrigos/{abrigo_id}")
    def obter_abrigo(abrigo_id: int, u: dict = Depends(gestor)):
        conn = conectar()
        try:
            return completo(conn, abrigo_do_gestor(conn, abrigo_id, u))
        finally:
            conn.close()

    @r.get("/abrigos/{abrigo_id}/mapa")
    def mapa_do_abrigo(abrigo_id: int, u: dict = Depends(gestor)):
        """Mapa da tela do abrigo: só este abrigo e as crises ativas na caixa de ~10 km em volta,
        sobre a malha IBGE de ~40 km em volta. Nenhum outro abrigo (nem outro do mesmo gestor) e nenhuma pessoa, até existir a regra do mapa público."""
        conn = conectar()
        try:
            a = abrigo_do_gestor(conn, abrigo_id, u)
        finally:
            conn.close()
        sul, oeste, norte, leste = caixa_em_volta(a["lat"], a["lon"])
        crises = [{k: c.get(k) for k in CAMPOS_CRISE_MAPA} for c in ingestao.crises_ativas(cfg)
                  if c.get("lat") is not None and c.get("lon") is not None
                  and sul <= c["lat"] <= norte and oeste <= c["lon"] <= leste]
        fundo = caixa_em_volta(a["lat"], a["lon"], KM_MALHA)
        return {"abrigo": {k: a[k] for k in ("id", "nome", "lat", "lon")}, "limites": [[sul, oeste], [norte, leste]],
                "crises": crises, "municipios": malha.carregar().na_caixa(*fundo),
                "estados": malha.carregar().na_caixa(*fundo, ufs=True)}

    @r.put("/abrigos/{abrigo_id}")
    def editar_abrigo(abrigo_id: int, d: DadosAbrigo, u: dict = Depends(gestor)):
        """Edita os dados do abrigo; a verificação não muda por aqui. As aprovações de abrigo sensível seguem a
        edição na mesma transação (`aprovacoes.abrigo_editado`). BEGIN IMMEDIATE antes de ler o "antes": a leitura, a
        edição e as aprovações ficam numa transação só, sem outra escrita no meio. Com `antes`, o abrigo que mudou
        desde que a tela abriu dá 409 e nada é gravado, nem os vínculos com as crises."""
        nome = nome_limpo(d.nome, NOME_CURTO)
        conn = conectar()
        try:
            conn.execute("BEGIN IMMEDIATE")
            antes = abrigo_do_gestor(conn, abrigo_id, u)
            if d.antes is not None:
                conferir_antes(conn, antes, d.antes)
            lugar = local(d.lat, d.lon)
            crises = _crises_validas(conn, d.crises) if d.crises is not None else None
            conn.execute(
                """UPDATE abrigos SET nome=?, endereco=?, lat=?, lon=?, municipio_ibge=?, uf=?, capacidade=?, tipo=?,
                   ativo=?, sensivel=? WHERE id=?""",
                (nome, d.endereco.strip(), d.lat, d.lon, lugar["municipio_ibge"], lugar["uf"], d.capacidade,
                 d.tipo, int(d.ativo), int(d.sensivel), abrigo_id))
            if crises is not None:
                _vincular(conn, abrigo_id, crises)
            depois = abrigo_do_gestor(conn, abrigo_id, u)
            abrigo_editado(conn, antes, depois, u["id"])
            conn.commit()
            return completo(conn, depois)
        finally:
            conn.close()

    def dev_verificar(abrigo_id: int, x_brasil_usuario: str | None = Header(None)):
        """Só para testes (login de teste: BRASIL_DEV_LOGIN=1 e CRISIS_MODO_DEV=1): alterna verificado/não
        verificado do próprio abrigo. Sem o login de teste a rota nem é registrada (404)."""
        u =acesso.identidade(x_brasil_usuario)
        if u["role"] != PAPEL:
            raise HTTPException(404, "Não encontrado")
        conn = conectar()
        try:
            a = abrigo_do_gestor(conn, abrigo_id, u)
            novo = 0 if a["verificado"] else 1
            conn.execute("UPDATE abrigos SET verificado=?, verificado_em=? WHERE id=?",
                         (novo, datetime.now(timezone.utc).isoformat() if novo else None, abrigo_id))
            conn.commit()
            return completo(conn, abrigo_do_gestor(conn, abrigo_id, u))
        finally:
            conn.close()

    if cfg.dev_login:
        r.post("/dev/abrigos/{abrigo_id}/verificar")(dev_verificar)
    return r
