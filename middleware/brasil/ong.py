"""A ONG e os abrigos dela (ADR 0018): escopo, convites e gestores.

`abrigos_da_ong` e `abrigo_da_ong` são os únicos lugares que leem `ong_abrigos` para a ONG: os dois filtram pelo vínculo
atual (`encerrado_em IS NULL`) e passam por `vista_abrigos`, então nem abrigo que saiu da ONG nem centro aparecem.

Convites (parte A): a ONG cria o convite e entrega o código; o sistema não manda e-mail. O código (12 caracteres,
`XXXX-XXXX-XXXX`) é sorteado com `secrets`, devolvido uma única vez e guardado só em SHA-256. Toda falha do gestor ao usar
um código é o mesmo 404 (não revela se o código existe). Abrigo sem gestor = `abrigos.gestor_id` aponta para a própria ONG
(ADR 0018, P1): toda rota de gestor exige o papel `gestor_abrigo`, então a conta `org` nunca chega a `abrigo_do_gestor`.
"""
import hashlib
import hmac
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import abrigos, db, malha
from .acesso import Acesso
from .config import Config

PAPEL_ONG = "org"
VALIDADE_CONVITE_DIAS = 7  # P10
MAX_TENTATIVAS = 5  # P10: o 5º erro cancela os convites pendentes do e-mail
ALFABETO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # 31 símbolos: sem 0 O 1 I L
TAMANHO_CODIGO = 12
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CONVITE_404 = "Convite não encontrado ou vencido"

SQL_ABRIGOS_DA_ONG = (
    "SELECT a.*, o.relacao, o.desde FROM ong_abrigos o JOIN vista_abrigos a ON a.id = o.abrigo_id "
    "WHERE o.ong_id = ? AND o.encerrado_em IS NULL ORDER BY a.id")
SQL_ABRIGO_DA_ONG = (
    "SELECT a.*, o.relacao, o.desde FROM ong_abrigos o JOIN vista_abrigos a ON a.id = o.abrigo_id "
    "WHERE o.abrigo_id = ? AND o.ong_id = ? AND o.encerrado_em IS NULL")


def abrigos_da_ong(conn, ong_id: int) -> list[dict]:
    """Os abrigos com vínculo atual com esta ONG, com `relacao` e `desde`."""
    return [dict(r) for r in conn.execute(SQL_ABRIGOS_DA_ONG, (ong_id,))]


def abrigo_da_ong(conn, abrigo_id: int, u: dict) -> dict:
    """O abrigo, se tem vínculo atual com esta ONG. Inexistente, de outra ONG, sem ONG, que saiu ou centro → o mesmo 404."""
    r = conn.execute(SQL_ABRIGO_DA_ONG, (abrigo_id, u["id"])).fetchone()
    if not r:
        raise HTTPException(404, "Abrigo não encontrado")
    return dict(r)


# ---------- código e relógio ----------

def agora() -> datetime:
    """O relógio dos convites; os testes o trocam para vencer um convite."""
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def gerar_codigo() -> str:
    """12 símbolos sorteados com `secrets` (~59 bits), sem formatação."""
    return "".join(secrets.choice(ALFABETO) for _ in range(TAMANHO_CODIGO))


def mostrar_codigo(codigo: str) -> str:
    return "-".join(codigo[i:i + 4] for i in range(0, TAMANHO_CODIGO, 4))


def hash_codigo(codigo: str) -> str:
    """SHA-256 do código normalizado (maiúsculas, sem hífen nem espaço). O código nunca é guardado."""
    return hashlib.sha256(re.sub(r"[\s-]", "", codigo or "").upper().encode()).hexdigest()


def zerar_verificacao(conn, abrigo_id: int) -> None:
    """Q40: toda troca de gestor derruba a verificação. `abrigo_verificacoes` (o histórico) não é tocada."""
    conn.execute("UPDATE abrigos SET verificado=0, verificado_em=NULL WHERE id=?", (abrigo_id,))


class _Persistir(HTTPException):
    """404 que não desfaz a transação: o contador de tentativas e as expirações precisam ficar gravados."""


@contextmanager
def _transacao(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except _Persistir:
        conn.commit()
        raise
    except BaseException:
        conn.rollback()
        raise
    else:
        conn.commit()


def _expirar(conn, agora_iso: str, ong_id: int | None = None, email: str | None = None) -> None:
    """Pendente vencido vira `expirado` na escrita que tocar nele (sem tarefa de fundo)."""
    # NULL no filtro = sem filtro; o e-mail, quando vem, manda (como antes)
    if email is not None:
        ong_id = None
    conn.execute("UPDATE ong_convites SET estado='expirado', resolvido_em=? WHERE estado='pendente' AND expira_em<=? "
                 "AND (? IS NULL OR ong_id=?) AND (? IS NULL OR email=?)",
                 [agora_iso, agora_iso, ong_id, ong_id, email, email])


def _email_da_conta(conn, uid: int) -> str:
    return (conn.execute("SELECT email FROM users WHERE id=?", (uid,)).fetchone()["email"] or "").strip().lower()


def _convite_do_codigo(conn, u: dict, codigo: str) -> dict:
    """O convite pendente da conta com este código, ou o 404 único. Código errado soma 1 em `tentativas` de todos os
    pendentes do e-mail da conta; no 5º erro eles viram `cancelado`. Dentro de uma transação já aberta."""
    agora_iso = _iso(agora())
    email = _email_da_conta(conn, u["id"])
    _expirar(conn, agora_iso, email=email)
    h = hash_codigo(codigo)
    pendentes = [dict(r) for r in conn.execute("SELECT * FROM ong_convites WHERE email=? AND estado='pendente' ORDER BY id", (email,))]
    for c in pendentes:
        if hmac.compare_digest(c["codigo_hash"], h):
            return c
    conn.execute("UPDATE ong_convites SET tentativas = tentativas + 1 WHERE email=? AND estado='pendente'", (email,))
    conn.execute("UPDATE ong_convites SET estado='cancelado', resolvido_em=? WHERE email=? AND estado='pendente' AND tentativas >= ?",
                 (agora_iso, email, MAX_TENTATIVAS))
    raise _Persistir(404, CONVITE_404)


def _lugar(a: dict) -> dict:
    info = malha.carregar().info(a["municipio_ibge"]) if a.get("municipio_ibge") else None
    return {"municipio": info.get("nome") if info else None, "uf": a.get("uf")}


def _item(a: dict, ong_id: int) -> dict:
    """Subconjunto do item da seção 4 que a parte A devolve (sem contagens: lista e contagens são da `ong_visao`)."""
    return {"id": a["id"], "nome": a["nome"], **_lugar(a), "tipo": a["tipo"], "ativo": bool(a["ativo"]),
            "verificado": bool(a["verificado"]), "sensivel": bool(a["sensivel"]), "relacao": a["relacao"],
            "sem_gestor": a["gestor_id"] == ong_id}


class ConviteNovo(BaseModel):
    tipo: Literal["gestao", "entrada"]
    abrigo_id: int | None = None
    email: str = Field(max_length=254)


class Codigo(BaseModel):
    codigo: str = Field(min_length=1, max_length=64)


class Aceite(Codigo):
    abrigo_id: int | None = None


class Saida(BaseModel):
    confirmar: bool = False


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    org = acesso.exige(PAPEL_ONG)
    gestor = acesso.exige(abrigos.PAPEL)

    def conectar():
        return db.conectar(cfg)

    # ---------- a ONG ----------

    @r.get("/ong/abrigos/municipio")
    def ong_municipio(lat: float, lon: float, u: dict = Depends(org)):
        return abrigos.local(lat, lon)

    @r.post("/ong/abrigos")
    def ong_criar_abrigo(d: abrigos.DadosAbrigo, u: dict = Depends(org)):
        """O abrigo nasce sem gestor (`gestor_id` = a ONG), `criado` por ela e não verificado."""
        lugar = abrigos.local(d.lat, d.lon)
        conn = conectar()
        try:
            with _transacao(conn):
                crises = abrigos._crises_validas(conn, d.crises or [])
                cur = conn.execute(
                    """INSERT INTO abrigos (gestor_id, nome, endereco, lat, lon, municipio_ibge, uf, capacidade, tipo, ativo, sensivel)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (u["id"], d.nome.strip(), d.endereco.strip(), d.lat, d.lon, lugar["municipio_ibge"], lugar["uf"],
                     d.capacidade, d.tipo, int(d.ativo), int(d.sensivel)))
                abrigos._vincular(conn, cur.lastrowid, crises)
                abrigos._aparencia(conn, cur.lastrowid, d)
                conn.execute("INSERT INTO ong_abrigos (abrigo_id, ong_id, relacao, desde) VALUES (?,?,'criado',?)",
                             (cur.lastrowid, u["id"], _iso(agora())))
            return _item(abrigo_da_ong(conn, cur.lastrowid, u), u["id"])
        finally:
            conn.close()

    @r.post("/ong/convites")
    def ong_convidar(d: ConviteNovo, u: dict = Depends(org)):
        email = d.email.strip().lower()
        if not EMAIL.match(email):
            raise HTTPException(422, "E-mail inválido")
        if d.tipo == "gestao" and d.abrigo_id is None:
            raise HTTPException(422, "Informe o abrigo do convite de gestão")
        if d.tipo == "entrada" and d.abrigo_id is not None:
            raise HTTPException(422, "O convite de entrada não leva abrigo: o gestor escolhe o dele ao aceitar")
        conn = conectar()
        try:
            if email == _email_da_conta(conn, u["id"]):
                raise HTTPException(422, "Use o e-mail do gestor, não o da própria ONG")
            codigo = gerar_codigo()
            t = agora()
            with _transacao(conn):
                _expirar(conn, _iso(t), ong_id=u["id"])
                if d.tipo == "gestao":
                    a = abrigo_da_ong(conn, d.abrigo_id, u)
                    if a["gestor_id"] != u["id"]:
                        raise HTTPException(409, "Este abrigo já tem gestor")
                    if conn.execute("SELECT 1 FROM ong_convites WHERE abrigo_id=? AND tipo='gestao' AND estado='pendente'",
                                    (d.abrigo_id,)).fetchone():
                        raise HTTPException(409, "Já há um convite pendente para este abrigo; cancele-o para criar outro")
                expira = _iso(t + timedelta(days=VALIDADE_CONVITE_DIAS))
                cur = conn.execute(
                    "INSERT INTO ong_convites (ong_id, tipo, abrigo_id, email, codigo_hash, criado_em, expira_em) VALUES (?,?,?,?,?,?,?)",
                    (u["id"], d.tipo, d.abrigo_id, email, hash_codigo(codigo), _iso(t), expira))
            return {"id": cur.lastrowid, "tipo": d.tipo, "abrigo_id": d.abrigo_id, "email": email, "estado": "pendente",
                    "expira_em": expira, "codigo": mostrar_codigo(codigo)}
        finally:
            conn.close()

    @r.get("/ong/convites")
    def ong_convites(u: dict = Depends(org)):
        """Os convites da ONG, sem código nem hash. Pendente vencido sai como `expirado`. O abrigo que saiu da ONG não
        aparece (nem id nem nome)."""
        conn = conectar()
        try:
            agora_iso = _iso(agora())
            nomes = {a["id"]: a["nome"] for a in abrigos_da_ong(conn, u["id"])}
            saida = []
            for c in conn.execute(
                    "SELECT id, tipo, abrigo_id, email, estado, criado_em, expira_em FROM ong_convites WHERE ong_id=? ORDER BY id DESC",
                    (u["id"],)):
                c = dict(c)
                if c["estado"] == "pendente" and c["expira_em"] <= agora_iso:
                    c["estado"] = "expirado"
                c["abrigo_nome"] = nomes.get(c["abrigo_id"])
                if c["abrigo_id"] is not None and c["abrigo_id"] not in nomes:
                    c["abrigo_id"] = None
                saida.append(c)
            return saida
        finally:
            conn.close()

    @r.post("/ong/convites/{convite_id}/cancelar")
    def ong_cancelar_convite(convite_id: int, u: dict = Depends(org)):
        conn = conectar()
        try:
            try:
                with _transacao(conn):
                    c = conn.execute("SELECT estado, expira_em FROM ong_convites WHERE id=? AND ong_id=?", (convite_id, u["id"])).fetchone()
                    if not c:
                        raise HTTPException(404, "Convite não encontrado")
                    agora_iso = _iso(agora())
                    _expirar(conn, agora_iso, ong_id=u["id"])
                    if conn.execute("SELECT estado FROM ong_convites WHERE id=?", (convite_id,)).fetchone()["estado"] != "pendente":
                        raise _Persistir(409, "O convite não está mais pendente")
                    conn.execute("UPDATE ong_convites SET estado='cancelado', resolvido_em=? WHERE id=?", (agora_iso, convite_id))
            except _Persistir as e:
                raise HTTPException(e.status_code, e.detail)
            return {"id": convite_id, "estado": "cancelado"}
        finally:
            conn.close()

    @r.post("/ong/abrigos/{abrigo_id}/gestor/remover")
    def ong_remover_gestor(abrigo_id: int, u: dict = Depends(org)):
        """Q41: só no abrigo que a ONG criou; o gestor sai sem aceite dele. O novo entra por convite, num segundo passo."""
        conn = conectar()
        try:
            with _transacao(conn):
                a = abrigo_da_ong(conn, abrigo_id, u)
                if a["relacao"] == "trazido":
                    raise HTTPException(409, "Este abrigo entrou na ONG pelo gestor: ela não troca o gestor dele")
                if a["gestor_id"] == u["id"]:
                    raise HTTPException(409, "Este abrigo já está sem gestor")
                _trocar_para_ong(conn, a, u["id"], "trocado_pela_ong")
            return _item(abrigo_da_ong(conn, abrigo_id, u), u["id"])
        finally:
            conn.close()

    def _trocar_para_ong(conn, a: dict, ong_id: int, motivo: str) -> None:
        """O gestor atual deixa o abrigo: `gestor_id` volta para a ONG, a verificação cai e o período de gestão se encerra."""
        if conn.execute("UPDATE abrigos SET gestor_id=? WHERE id=? AND gestor_id=?", (ong_id, a["id"], a["gestor_id"])).rowcount != 1:
            raise HTTPException(409, "O gestor do abrigo mudou; tente de novo")
        zerar_verificacao(conn, a["id"])
        conn.execute(
            "UPDATE ong_convites SET estado='encerrado', encerrado_em=?, encerrado_motivo=? "
            "WHERE abrigo_id=? AND tipo='gestao' AND estado='aceito' AND encerrado_em IS NULL",
            (_iso(agora()), motivo, a["id"]))

    # ---------- o gestor de abrigo ----------

    def _ong_e_abrigo(conn, c: dict) -> tuple[str, dict | None]:
        ong = conn.execute("SELECT COALESCE(NULLIF(org_name,''), name) AS n FROM users WHERE id=?", (c["ong_id"],)).fetchone()
        a = None
        if c["tipo"] == "gestao":
            row = conn.execute("SELECT * FROM vista_abrigos WHERE id=?", (c["abrigo_id"],)).fetchone()
            if not row:
                raise HTTPException(404, CONVITE_404)
            a = {"nome": row["nome"], **_lugar(dict(row))}
        return ong["n"], a

    @r.post("/convites-gestao/consultar")
    def convite_consultar(d: Codigo, u: dict = Depends(gestor)):
        conn = conectar()
        try:
            with _transacao(conn):
                c = _convite_do_codigo(conn, u, d.codigo)
                nome, a = _ong_e_abrigo(conn, c)
            return {"tipo": c["tipo"], "ong": nome, "abrigo": a, "expira_em": c["expira_em"]}
        finally:
            conn.close()

    @r.post("/convites-gestao/recusar")
    def convite_recusar(d: Codigo, u: dict = Depends(gestor)):
        conn = conectar()
        try:
            with _transacao(conn):
                c = _convite_do_codigo(conn, u, d.codigo)
                conn.execute("UPDATE ong_convites SET estado='recusado', resolvido_em=? WHERE id=? AND estado='pendente'",
                             (_iso(agora()), c["id"]))
            return {"ok": True}
        finally:
            conn.close()

    @r.post("/convites-gestao/aceitar")
    def convite_aceitar(d: Aceite, u: dict = Depends(gestor)):
        conn = conectar()
        try:
            with _transacao(conn):
                c = _convite_do_codigo(conn, u, d.codigo)
                if conn.execute("UPDATE ong_convites SET estado='aceito', gestor_id=?, resolvido_em=?, abrigo_id=COALESCE(abrigo_id, ?) "
                                "WHERE id=? AND estado='pendente'", (u["id"], _iso(agora()), d.abrigo_id, c["id"])).rowcount != 1:
                    raise _Persistir(404, CONVITE_404)  # uso único: perdeu a corrida
                if c["tipo"] == "gestao":
                    abrigo_id = c["abrigo_id"]
                    if not conn.execute("SELECT 1 FROM vista_abrigos WHERE id=?", (abrigo_id,)).fetchone():
                        raise HTTPException(404, CONVITE_404)
                    if conn.execute("UPDATE abrigos SET gestor_id=? WHERE id=? AND gestor_id=?", (u["id"], abrigo_id, c["ong_id"])).rowcount != 1:
                        raise HTTPException(409, "Este abrigo já tem gestor")
                    zerar_verificacao(conn, abrigo_id)  # Q40
                else:
                    abrigo_id = _trazer(conn, c, d.abrigo_id, u)
            return abrigos.completo(conn, abrigos.abrigo_do_gestor(conn, abrigo_id, u))
        finally:
            conn.close()

    def _trazer(conn, c: dict, abrigo_id: int | None, u: dict) -> int:
        """Convite `entrada`: o gestor escolhe um abrigo dele; gestor e verificação não mudam."""
        if abrigo_id is None:
            raise HTTPException(422, "Escolha o abrigo que entra na ONG")
        abrigos.abrigo_do_gestor(conn, abrigo_id, u)
        v = conn.execute("SELECT encerrado_em FROM ong_abrigos WHERE abrigo_id=?", (abrigo_id,)).fetchone()
        if v and v["encerrado_em"] is None:
            raise HTTPException(409, "Este abrigo já está em uma ONG")
        desde = _iso(agora())
        if v:  # saiu de uma ONG antes: reaproveita a linha (a data da saída anterior se perde)
            conn.execute("UPDATE ong_abrigos SET ong_id=?, relacao='trazido', desde=?, encerrado_em=NULL WHERE abrigo_id=?",
                         (c["ong_id"], desde, abrigo_id))
        else:
            conn.execute("INSERT INTO ong_abrigos (abrigo_id, ong_id, relacao, desde) VALUES (?,?,'trazido',?)",
                         (abrigo_id, c["ong_id"], desde))
        return abrigo_id

    @r.post("/abrigos/{abrigo_id}/gestor/sair")
    def gestor_sair(abrigo_id: int, d: Saida | None = None, u: dict = Depends(gestor)):
        """Q46: o gestor deixa o abrigo criado pela ONG, que fica sem gestor. Com gente presente, só com `confirmar`.
        O `trazido` não passa à ONG: ela convidaria outro gestor, que veria as pessoas registradas antes dela (ADR 0018)."""
        confirmar = bool(d and d.confirmar)
        conn = conectar()
        try:
            with _transacao(conn):
                a = abrigos.abrigo_do_gestor(conn, abrigo_id, u)
                v = conn.execute("SELECT ong_id, relacao FROM ong_abrigos WHERE abrigo_id=? AND encerrado_em IS NULL", (abrigo_id,)).fetchone()
                if not v:
                    raise HTTPException(409, "Este abrigo não está em uma ONG: não há para quem passar a gestão")
                if v["relacao"] == "trazido":
                    raise HTTPException(409, "Você trouxe este abrigo para a ONG: a gestão não passa para ela; use Sair da ONG")
                presentes = conn.execute("SELECT COUNT(*) FROM abrigados WHERE abrigo_id=? AND saida_em IS NULL", (abrigo_id,)).fetchone()[0]
                if presentes and not confirmar:
                    return JSONResponse(status_code=409, content={
                        "detail": f"Há {presentes} pessoas neste abrigo. Ao sair você deixa de ver e de registrar as pessoas, e o "
                                  "abrigo fica sem gestor até a ONG indicar outro.",
                        "presentes": presentes, "precisa_confirmar": True})
                _trocar_para_ong(conn, a, v["ong_id"], "saiu")
            return {"ok": True}
        finally:
            conn.close()

    @r.post("/abrigos/{abrigo_id}/ong/sair")
    def gestor_sair_ong(abrigo_id: int, u: dict = Depends(gestor)):
        """P8: só o abrigo `trazido`. Nada além do vínculo muda: gestor, verificação, pessoas, estoque e pedidos ficam."""
        conn = conectar()
        try:
            with _transacao(conn):
                abrigos.abrigo_do_gestor(conn, abrigo_id, u)
                v = conn.execute("SELECT relacao FROM ong_abrigos WHERE abrigo_id=? AND encerrado_em IS NULL", (abrigo_id,)).fetchone()
                if not v:
                    raise HTTPException(409, "Este abrigo não está em uma ONG")
                if v["relacao"] != "trazido":
                    raise HTTPException(409, "Este abrigo foi criado pela ONG e não sai dela; use Sair da gestão")
                if conn.execute("UPDATE ong_abrigos SET encerrado_em=? WHERE abrigo_id=? AND relacao='trazido' AND encerrado_em IS NULL",
                                (_iso(agora()), abrigo_id)).rowcount != 1:
                    raise HTTPException(409, "Este abrigo não está em uma ONG")
            return {"ok": True}
        finally:
            conn.close()

    return r
