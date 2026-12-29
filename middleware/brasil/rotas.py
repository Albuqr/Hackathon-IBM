"""Rotas /brasil/... da API (ADR 0001). Só abre o brasil.db."""
import hashlib
import json
import re
import secrets
import sqlite3
import string
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import (abrigados, abrigos, busca_regional, campanhas, centros, cobertura, db, estoque, ingestao, inteligencia, malha,
               noticias, ong, ong_pedidos, ong_visao, pedidos, regionais, relatorios)
from .acesso import Acesso
from .assistentes import _norm
from .config import carregar

CFG = carregar()  # falha rápido na subida da API se a configuração for inválida
noticias.carregar_fontes()  # CFG-008: lista de fontes de notícia inválida também impede a subida

ACESSO = Acesso(CFG)
router = APIRouter(prefix="/brasil", tags=["brasil"])
router.include_router(campanhas.criar_router(CFG, ACESSO))
router.include_router(inteligencia.criar_router(CFG, ACESSO))
router.include_router(abrigos.criar_router(CFG, ACESSO))
router.include_router(centros.criar_router(CFG, ACESSO))  # ADR 0013
router.include_router(estoque.criar_router(CFG, ACESSO))  # ADR 0007
router.include_router(abrigados.criar_router(CFG, ACESSO))  # ADR 0006
router.include_router(regionais.criar_router(CFG, ACESSO))  # ADR 0010
router.include_router(cobertura.criar_router(CFG, ACESSO))  # ADR 0011
router.include_router(pedidos.criar_router(CFG, ACESSO))  # ADR 0012
router.include_router(relatorios.criar_router(CFG, ACESSO))
router.include_router(busca_regional.criar_router(CFG, ACESSO))  # ADR 0017
router.include_router(ong.criar_router(CFG, ACESSO))  # ADR 0018
router.include_router(ong_visao.criar_router(CFG, ACESSO))
router.include_router(ong_pedidos.criar_router(CFG, ACESSO))
_PARAR_AUTO = ingestao.iniciar_automatico(CFG)  # FR-016; None quando BRASIL_INGESTAO_AUTO_MIN=0

USUARIOS_TESTE = {
    "voluntario": {"email": "voluntario@teste.brasil", "role": "volunteer", "name": "Voluntária de Teste",
                   "skills": ["primeiros socorros", "logística"], "lat": -30.0346, "lon": -51.2177},
    "ong": {"email": "ong@teste.brasil", "role": "org", "name": "ONG de Teste", "org_name": "ONG Brasil Solidário",
            "lat": -23.5505, "lon": -46.6333},
    "admin": {"email": "admin@teste.brasil", "role": "admin", "name": "Admin de Teste", "lat": -15.7939, "lon": -47.8828},
    # dois gestores de abrigo fictícios no RS, para testar que um não vê o abrigo do outro
    "gestor": {"email": "gestor@teste.brasil", "role": "gestor_abrigo", "name": "Gestora de Abrigo de Teste",
               "lat": -30.0346, "lon": -51.2177},
    "gestor2": {"email": "gestor2@teste.brasil", "role": "gestor_abrigo", "name": "Gestor de Abrigo de Teste 2",
                "lat": -29.9177, "lon": -51.1836},
    # Gestores Regionais fictícios (ADR 0010): dois confirmados, para dividir um município, e um pendente
    "regional": {"email": "regional@teste.brasil", "role": "gestor_regional", "name": "Regional de Teste",
                 "orgao": "Defesa Civil Fictícia, Região Metropolitana", "status": "confirmado",
                 "lat": -30.0346, "lon": -51.2177},
    "regional2": {"email": "regional2@teste.brasil", "role": "gestor_regional", "name": "Regional de Teste 2",
                  "orgao": "Defesa Civil Fictícia, Vale do Sinos", "status": "confirmado",
                  "lat": -29.9177, "lon": -51.1836},
    "regional_pendente": {"email": "regional.pendente@teste.brasil", "role": "gestor_regional",
                          "name": "Regional Pendente de Teste", "orgao": "Defesa Civil Fictícia, Serra",
                          "status": "pendente", "lat": -29.1678, "lon": -51.1794},
}

SQL_USUARIO = (
    "SELECT id, email, role, name, phone, skills, languages, lat, lon, radius_km, org_name, "
    "available, link_code FROM users WHERE id=?"
)
# One literal statement per editable field, so no SQL is built from strings.
ATUALIZAR_USUARIO = {
    "name": "UPDATE users SET name=? WHERE id=?",
    "phone": "UPDATE users SET phone=? WHERE id=?",
    "skills": "UPDATE users SET skills=? WHERE id=?",
    "languages": "UPDATE users SET languages=? WHERE id=?",
    "lat": "UPDATE users SET lat=? WHERE id=?",
    "lon": "UPDATE users SET lon=? WHERE id=?",
    "radius_km": "UPDATE users SET radius_km=? WHERE id=?",
    "available": "UPDATE users SET available=? WHERE id=?",
}


def _hash(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()  # mesmo formato do Crisis, para o merge (ADR 0002)


def _link_code() -> str:
    raw = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(8))
    return raw[:4] + "-" + raw[4:]


def _usuario(conn, uid: int) -> dict:
    r = conn.execute(SQL_USUARIO, (uid,)).fetchone()
    if not r:
        raise HTTPException(404, "Usuário não encontrado")
    u = dict(r)
    for k in ("skills", "languages"):
        u[k] = json.loads(u[k] or "[]")
    return u


@router.get("/saude")
def saude():
    return {"ok": True, "orquestrador": CFG.orquestrador, "notificacoes": CFG.notificacoes}


@router.get("/malha")
def obter_malha():
    return FileResponse(malha.ARQUIVO, media_type="application/json")


# ── usuários e login ──────────────────────────────────────────────────
class Login(BaseModel):
    email: str
    senha: str


@router.post("/login")
def login(d: Login):
    conn = db.conectar(CFG)
    try:
        r = conn.execute("SELECT id FROM users WHERE email=? AND password_hash=?", (d.email.strip().lower(), _hash(d.senha))).fetchone()
        if not r:
            raise HTTPException(401, "E-mail ou senha inválidos.")
        return _usuario(conn, r["id"])
    finally:
        conn.close()


class Cadastro(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    email: str = Field(max_length=254)
    phone: str | None = Field(None, max_length=40)
    senha: str = Field(min_length=8, max_length=200)


EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
EMAIL_REPETIDO = "Já existe uma conta com este e-mail. Entre com a sua senha."


def _criar_conta(conn, d: Cadastro, papel: str) -> int:
    """Insere o usuário com o papel fixado pela rota (nunca pelo corpo); não faz commit."""
    email = d.email.strip().lower()
    if not EMAIL.match(email):
        raise HTTPException(422, "Informe um e-mail válido.")
    if conn.execute("SELECT 1 FROM users WHERE lower(email)=?", (email,)).fetchone():
        raise HTTPException(409, EMAIL_REPETIDO)
    try:
        cur = conn.execute("INSERT INTO users (email, password_hash, role, name, phone, lat, lon) VALUES (?,?,?,?,?,?,?)",
                           (email, _hash(d.senha), papel, d.name.strip(), (d.phone or "").strip() or None, 0, 0))
    except sqlite3.IntegrityError:  # e-mail repetido (também na corrida entre dois cadastros)
        raise HTTPException(409, EMAIL_REPETIDO)
    return cur.lastrowid


@router.post("/cadastro")
def cadastro(d: Cadastro):
    """Cadastro aberto, só de gestor de abrigo (ADR 0005). Voluntário, ONG e admin continuam como estão."""
    conn = db.conectar(CFG)
    try:
        uid = _criar_conta(conn, d, "gestor_abrigo")
        conn.commit()
        return _usuario(conn, uid)
    finally:
        conn.close()


class CadastroRegional(Cadastro):
    orgao: str = Field(min_length=2, max_length=200)


@router.post("/cadastro/regional")
def cadastro_regional(d: CadastroRegional):
    """Cadastro aberto de Gestor Regional (ADR 0010): a conta nasce pendente e não vê nada até ser confirmada."""
    conn = db.conectar(CFG)
    try:
        uid = _criar_conta(conn, d, regionais.PAPEL)
        conn.execute("INSERT INTO regionais (user_id, orgao) VALUES (?,?)", (uid, d.orgao.strip()))
        conn.commit()
        return _usuario(conn, uid)
    finally:
        conn.close()


def dev_usuario(perfil: str):
    """FR-005: cria (se preciso) e devolve o usuário de teste do perfil. A rota só existe com o login de teste
    (BRASIL_DEV_LOGIN=1 e CRISIS_MODO_DEV=1); a semente de teste chama a função direto."""
    if not CFG.dev_login or perfil not in USUARIOS_TESTE:
        raise HTTPException(404, "Não encontrado")
    t = USUARIOS_TESTE[perfil]
    conn = db.conectar(CFG)
    try:
        r = conn.execute("SELECT id FROM users WHERE email=?", (t["email"],)).fetchone()
        if r:
            uid = r["id"]
        else:
            cur = conn.execute(
                """INSERT INTO users (email, password_hash, role, name, skills, lat, lon, radius_km, org_name, link_code)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (t["email"], _hash(secrets.token_hex(16)), t["role"], t["name"], json.dumps(t.get("skills", [])),
                 t["lat"], t["lon"], 300, t.get("org_name"), _link_code() if t["role"] == "volunteer" else None),
            )
            uid = cur.lastrowid
            if t["role"] == regionais.PAPEL:
                conn.execute("INSERT INTO regionais (user_id, orgao, status) VALUES (?,?,?)", (uid, t["orgao"], t["status"]))
            conn.commit()
        return _usuario(conn, uid)
    finally:
        conn.close()


if CFG.dev_login:  # fora do modo de desenvolvimento a rota nem existe (404)
    router.post("/dev/usuario/{perfil}")(dev_usuario)


def _com_local(d: dict) -> dict:
    """O perfil com o município e a UF do ponto salvo, calculados na hora (sem coluna nova): a tela mostra onde a pessoa
    ficou, para conferir. Mesma tolerância do no_brasil (ponto de pessoa no litoral). Sem local, None."""
    cod = None
    if d.get("lat") is not None and d.get("lon") is not None and (d["lat"], d["lon"]) != (0, 0):
        cod = malha.carregar().municipio_em(d["lat"], d["lon"], malha.KM_COSTA)
    info = (malha.carregar().info(cod) or {}) if cod is not None else {}
    return {**d, "municipio": info.get("nome"), "uf": info.get("uf")}


@router.get("/usuarios/{uid}")
def obter_usuario(uid: int, u: dict = Depends(ACESSO.identidade)):
    ACESSO.proprio(u, uid)
    conn = db.conectar(CFG)
    try:
        return _com_local(_usuario(conn, uid))
    finally:
        conn.close()


class Perfil(BaseModel):
    name: str | None = None
    phone: str | None = None
    skills: list[str] | None = None
    languages: list[str] | None = None
    lat: float | None = None
    lon: float | None = None
    radius_km: float | None = None
    available: bool | None = None


TELEFONE = re.compile(r"^[0-9+()\s.-]*$")


def _sem_repetir(itens: list[str]) -> list[str]:
    """Habilidades e idiomas sem repetição pela mesma chave (sem acento, minúscula), com a primeira grafia."""
    vistos, saida = set(), []
    for s in (s.strip() for s in itens):
        if s and _norm(s) not in vistos:
            vistos.add(_norm(s))
            saida.append(s)
    return saida


@router.put("/usuarios/{uid}")
def atualizar_usuario(uid: int, p: Perfil, u: dict = Depends(ACESSO.identidade)):
    """FR-010: a localização precisa estar dentro do Brasil. Nome e telefone com as regras do cadastro."""
    ACESSO.proprio(u, uid)
    dados = p.model_dump(exclude_none=True)
    if "name" in dados:
        dados["name"] = " ".join(dados["name"].split())
        if not 2 <= len(dados["name"]) <= 200:
            raise HTTPException(422, "Informe seu nome (2 a 200 letras).")
    if "phone" in dados:
        dados["phone"] = dados["phone"].strip()
        if len(dados["phone"]) > 40 or not TELEFONE.match(dados["phone"]):
            raise HTTPException(422, "Telefone: use até 40 caracteres, só números, espaços e + ( ) - .")
    if ("lat" in dados) != ("lon" in dados):
        raise HTTPException(422, "Informe latitude e longitude juntas")
    if "lat" in dados and not malha.carregar().no_brasil(dados["lat"], dados["lon"]):
        raise HTTPException(422, "Não achamos o município deste ponto. Confira o local.")
    if "radius_km" in dados and not (1 <= dados["radius_km"] <= 5000):
        raise HTTPException(422, "O raio precisa estar entre 1 e 5000 km")
    for k in ("skills", "languages"):
        if k in dados:
            dados[k] = json.dumps(_sem_repetir(dados[k]), ensure_ascii=False)
    conn = db.conectar(CFG)
    try:
        _usuario(conn, uid)
        if dados:
            for campo, valor in dados.items():
                conn.execute(ATUALIZAR_USUARIO[campo], (valor, uid))
            conn.commit()
        return _com_local(_usuario(conn, uid))
    finally:
        conn.close()


# ── crises ────────────────────────────────────────────────────────────
@router.get("/crises", dependencies=[Depends(ACESSO.sem_regional_pendente)])
def listar_crises(sev_min: float = 0, uf: str = "", tipo: str = "", fonte: str = "", verificacao: str = "",
                  q: str = "", limite: int = 0):
    """FR-022: mesmos filtros do mapa; UF = qualquer município da crise na UF (FR-009).
    Regional pendente: 403 (ADR 0010); o confirmado só lê."""
    return ingestao.filtrar(ingestao.crises_ativas(CFG), sev_min=sev_min, uf=uf, tipo=tipo, fonte=fonte,
                            verificacao=verificacao, q=q, limite=limite)


def _agora() -> str:
    return ingestao.iso(datetime.now(timezone.utc))


def _crise_ativa(conn, crise_id: str) -> bool:
    """A regra de crise ativa da listagem (ingestao.crises_ativas): sem validade ou com validade no futuro, e não
    descartada. A mesma condição está em inscricoes()."""
    return conn.execute("""SELECT 1 FROM crises c WHERE c.id=?
                           AND (c.expira_em IS NULL OR c.expira_em > ?) AND c.verificacao != 'descartada'""",
                        (crise_id, _agora())).fetchone() is not None


@router.post("/crises/{crisis_id}/inscrever")
def inscrever(crisis_id: str, u: dict = Depends(ACESSO.exige("volunteer", "org"))):
    """FR-009: voluntário ou ONG se inscreve numa crise BR que ainda está no mapa (o popup pode ter ficado aberto
    depois de a crise vencer ou de o admin descartar a notícia). Cancelar continua valendo para qualquer crise."""
    conn = db.conectar(CFG)
    try:
        if not conn.execute("SELECT 1 FROM crises WHERE id=?", (crisis_id,)).fetchone():
            raise HTTPException(404, "Crise não encontrada")
        if not _crise_ativa(conn, crisis_id):
            raise HTTPException(409, "Esta crise não está mais ativa.")
        conn.execute("INSERT OR IGNORE INTO crisis_associations (crisis_id, user_id, role) VALUES (?,?,?)",
                     (crisis_id, u["id"], u["role"]))
        conn.commit()
        return {"ok": True, **ingestao.associados(conn, crisis_id)}
    finally:
        conn.close()


@router.post("/crises/{crisis_id}/cancelar")
def cancelar(crisis_id: str, u: dict = Depends(ACESSO.exige("volunteer", "org"))):
    conn = db.conectar(CFG)
    try:
        conn.execute("DELETE FROM crisis_associations WHERE crisis_id=? AND user_id=?", (crisis_id, u["id"]))
        conn.commit()
        return {"ok": True, **ingestao.associados(conn, crisis_id)}
    finally:
        conn.close()


@router.get("/usuarios/{uid}/inscricoes")
def inscricoes(uid: int, u: dict = Depends(ACESSO.identidade)):
    ACESSO.proprio(u, uid)
    conn = db.conectar(CFG)
    try:  # só as crises que ainda estão no mapa; a verificação leva o selo de notícia não verificada à tela
        return [dict(r) for r in conn.execute(
            """SELECT c.id, c.title, c.severity, c.crisis_type, c.uf, c.lat, c.lon, c.verificacao, c.source, a.created_at
               FROM crisis_associations a JOIN crises c ON c.id=a.crisis_id
               WHERE a.user_id=? AND (c.expira_em IS NULL OR c.expira_em > ?) AND c.verificacao != 'descartada'
               ORDER BY a.created_at DESC""",
            (uid, _agora()))]
    finally:
        conn.close()


# ── ingestão ──────────────────────────────────────────────────────────
@router.get("/ingestao/status")
def status_ingestao(u: dict = Depends(ACESSO.exige("admin"))):
    return ingestao.status(CFG)
