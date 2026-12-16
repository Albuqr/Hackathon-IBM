"""Convites da ONG (ADR 0018): a única leitura e gravação de `ong_convites`. O que aceitar faz com o abrigo está em ong.py.

Dois tipos: "gestor" (uma pessoa passa a gerir um abrigo da ONG) e "abrigo" (um gestor traz os dele). O de gestor pede um
código, porque o cadastro não confirma o e-mail: quem se cadastra com o e-mail de outro não passa sem ele. O código aparece
uma vez, para a ONG mandar; aqui fica só o hash. O e-mail nunca é procurado em `users` ao convidar: a resposta é a mesma
para quem tem e quem não tem conta.

O e-mail é apagado quando o convite termina. O expirado é calculado na leitura, sem tarefa agendada, e limpo na próxima
gravação da ONG. Os ajudantes recebem a hora (`agora`, de `ong._agora`) e não dão commit; quem abre a transação fecha.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from fastapi import HTTPException

ALFABETO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # sem 0, O, 1, I e L, que se confundem ao digitar
TAMANHO_CODIGO = 10  # 31^10 combinações: adivinhar em 7 dias não é possível, então não há limite de tentativas
VALIDADE = timedelta(days=7)
NAO_ENCONTRADO = "Convite não encontrado"
NAO_PENDENTE = "Este convite não vale mais: já foi respondido, foi cancelado ou expirou"
JA_CONVIDADO = "Este abrigo já tem um convite pendente. Cancele-o antes de convidar outra pessoa."
CODIGO_ERRADO = "Código errado. Confira com a ONG."

SQL_DA_ONG = (
    "SELECT id, tipo, abrigo_id, NULLIF(email, '') AS email, "
    "CASE WHEN estado = 'pendente' AND expira_em <= ? THEN 'expirado' ELSE estado END AS estado, criado_em, expira_em "
    "FROM ong_convites WHERE ong_id=? ORDER BY id DESC"
)
SQL_DO_GESTOR = (
    "SELECT c.id, c.tipo, COALESCE(NULLIF(o.org_name, ''), o.name) AS ong_nome, c.expira_em FROM ong_convites c "
    "JOIN users o ON o.id = c.ong_id JOIN users eu ON lower(eu.email) = c.email "
    "WHERE eu.id=? AND c.estado = 'pendente' AND c.expira_em > ? ORDER BY c.id DESC"
)
SQL_UM = (
    "SELECT id, ong_id, tipo, abrigo_id, email, codigo_hash, expira_em, "
    "(SELECT lower(email) FROM users WHERE id=?) AS meu_email FROM ong_convites WHERE id=?"
)
SQL_PENDENTE_DO_ABRIGO = "SELECT 1 FROM ong_convites WHERE abrigo_id=? AND estado='pendente' AND expira_em > ?"


def _hash(codigo: str) -> str:
    return hashlib.sha256(codigo.encode()).hexdigest()


def da_ong(conn, ong_id: int, agora: str) -> list[dict]:
    """Todos os convites da ONG, do mais novo ao mais antigo, sem o código."""
    return [dict(x) for x in conn.execute(SQL_DA_ONG, (agora, ong_id))]


def do_gestor(conn, uid: int, agora: str) -> list[dict]:
    """Os convites que valem para o e-mail desta conta. Só o nome da ONG: o do abrigo pede o código."""
    return [dict(x) for x in conn.execute(SQL_DO_GESTOR, (uid, agora))]


def criar(conn, ong_id: int, tipo: str, email: str, abrigo_id: int | None, agora: str) -> dict:
    """Grava o convite. Um pendente por abrigo: a regra mora aqui, não num índice, que se perderia no merge (ADR 0002)."""
    if abrigo_id and conn.execute(SQL_PENDENTE_DO_ABRIGO, (abrigo_id, agora)).fetchone():
        raise HTTPException(409, JA_CONVIDADO)
    codigo = "".join(secrets.choice(ALFABETO) for _ in range(TAMANHO_CODIGO)) if tipo == "gestor" else None
    expira = (datetime.fromisoformat(agora) + VALIDADE).isoformat()
    cid = conn.execute(
        """INSERT INTO ong_convites (ong_id, tipo, email, abrigo_id, codigo_hash, criado_em, expira_em)
           VALUES (?,?,?,?,?,?,?)""",
        (ong_id, tipo, email, abrigo_id, _hash(codigo) if codigo else None, agora, expira)).lastrowid
    convite = {"id": cid, "mensagem": "Convite criado", "expira_em": expira}
    return {**convite, "codigo": codigo} if codigo else convite


def convite_para(conn, convite_id: int, uid: int, agora: str) -> dict:
    """O convite pendente, se é para o e-mail desta conta. Inexistente ou de outro e-mail → o mesmo 404. O que terminou
    já não tem e-mail, então não dá para saber de quem era: 409 para qualquer gestor, que só revela que o número existiu."""
    c = conn.execute(SQL_UM, (uid, convite_id)).fetchone()
    if c and not c["email"]:
        raise HTTPException(409, NAO_PENDENTE)
    if not c or c["email"] != c["meu_email"]:
        raise HTTPException(404, NAO_ENCONTRADO)
    if c["expira_em"] <= agora:
        raise HTTPException(409, NAO_PENDENTE)
    return dict(c)


def exigir_codigo(convite: dict, codigo: str):
    """Código errado → 403. Aceita minúsculas e espaços, que aparecem ao copiar de uma mensagem."""
    if not hmac.compare_digest(_hash("".join(codigo.split()).upper()), convite["codigo_hash"] or ""):
        raise HTTPException(403, CODIGO_ERRADO)


def encerrar(conn, convite_id: int, estado: str, por: int, agora: str):
    """Aceito, recusado ou cancelado, com quem e quando, e o e-mail apagado. Só vale para um pendente: o segundo a
    responder recebe 409."""
    cur = conn.execute("UPDATE ong_convites SET estado=?, email='', respondido_por=?, respondido_em=? "
                       "WHERE id=? AND estado='pendente' AND expira_em > ?", (estado, por, agora, convite_id, agora))
    if cur.rowcount != 1:
        raise HTTPException(409, NAO_PENDENTE)


def cancelar(conn, convite_id: int, ong_id: int, agora: str):
    """A ONG cancela um convite dela. Inexistente ou de outra ONG → o mesmo 404."""
    if not conn.execute("SELECT 1 FROM ong_convites WHERE id=? AND ong_id=?", (convite_id, ong_id)).fetchone():
        raise HTTPException(404, NAO_ENCONTRADO)
    encerrar(conn, convite_id, "cancelado", ong_id, agora)


def cancelar_do_abrigo(conn, abrigo_id: int, por: int, agora: str):
    """O abrigo saiu da ONG: ninguém mais pode ser gestor dele por um convite antigo."""
    conn.execute("UPDATE ong_convites SET estado='cancelado', email='', respondido_por=?, respondido_em=? "
                 "WHERE abrigo_id=? AND estado='pendente'", (por, agora, abrigo_id))


def limpar_expirados(conn, ong_id: int, agora: str):
    """Apaga o e-mail dos convites expirados da ONG: é dado de quem talvez nem tenha conta."""
    conn.execute("UPDATE ong_convites SET email='' WHERE ong_id=? AND estado='pendente' AND expira_em <= ? AND email != ''",
                 (ong_id, agora))
