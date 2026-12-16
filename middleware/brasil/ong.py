"""ONG acima dos abrigos que ela mantém (ADR 0018).

A ONG cria abrigos, convida quem vai gerir cada um, traz abrigos que já existem e pede um item para vários de uma vez. O
vínculo mora em `ong_abrigos`, só de abrigos, nunca de centro. Enquanto ninguém aceita o convite, o `gestor_id` do abrigo é
a conta da própria ONG ("sem gestor"); ela não ganha nada com isso, porque as rotas do gestor exigem o papel antes do dono.

A ONG vê contagens, nunca pessoas, endereço, ponto nem o estoque inteiro. Contagem de necessidade especial de 1 a 4 sai
como "menos de 5", porque é dado de saúde e o número pequeno identifica. Abrigo que não é dela responde 404,
como se não existisse.

Trocar o gestor derruba a verificação: ela libera a busca em todos os abrigos (ADR 0009), e o Regional conferiu outra
pessoa. Os convites ficam em ong_convites.py, e o pedir para vários abrigos, em ong_pedir.py; a hora dos três vem daqui
(`_agora`). Toda gravação abre BEGIN IMMEDIATE antes da primeira leitura.
"""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import abrigos, db, malha, ong_convites
from .abrigados import NECESSIDADES, contar_necessidades, contar_presentes
from .abrigos import PAPEL, DadosAbrigo, abrigo_do_gestor, local
from .acesso import Acesso
from .config import Config
from .texto import EMAIL

PAPEL_ONG = "org"
CONTAGEM_EXATA = 5  # abaixo disso (menos o 0), a contagem de necessidade especial não sai
MENOS_DE_5 = "menos de 5"
LIMITE_PEDIDOS = 50  # os mais recentes que o gestor vê
NAO_ENCONTRADO = "Abrigo não encontrado"
FORA_DE_ONG = "Este abrigo não faz parte de uma ONG"
JA_EM_ONG = "Um destes abrigos já faz parte de uma ONG. Nada foi mudado."
SEM_GESTOR_NAO_SAI = "Este abrigo está sem gestor. Convide alguém para geri-lo antes de tirá-lo da ONG."
COM_GESTOR_NAO_DESATIVA = "Este abrigo tem gestor: só ele pode desativar."
TROCA_PEDE_SAIDA = "Este abrigo foi trazido por um gestor. A ONG só convida outra pessoa depois que ele deixar a gestão."
SO_QUEM_TROUXE = "Só quem trouxe o abrigo para a ONG, ou a própria ONG, pode tirá-lo."

# os abrigos da ONG, ou um só (:abrigo), os sem gestor primeiro. Sem endereço nem ponto
SQL_ABRIGOS = (
    "SELECT a.id, a.gestor_id, a.nome, a.municipio_ibge, a.capacidade, a.ativo, a.verificado, a.sensivel, "
    "CASE WHEN a.gestor_id != o.ong_id THEN g.name END AS gestor, a.gestor_id = o.ong_id AS sem_gestor "
    "FROM ong_abrigos o JOIN vista_abrigos a ON a.id = o.abrigo_id JOIN users g ON g.id = a.gestor_id "
    "WHERE o.ong_id = :ong AND (:abrigo IS NULL OR a.id = :abrigo) ORDER BY sem_gestor DESC, a.nome, a.id"
)
SQL_ONG_DO_ABRIGO = "SELECT ong_id FROM ong_abrigos WHERE abrigo_id=?"
SQL_CHEGADA = ("SELECT acao, por FROM ong_abrigos_log WHERE ong_id=? AND abrigo_id=? AND acao IN ('criou','entrou') "
               "ORDER BY id DESC LIMIT 1")
SQL_DO_GESTOR = (
    "SELECT a.id AS abrigo_id, a.nome, o.ong_id, COALESCE(NULLIF(u.org_name, ''), u.name) AS ong_nome "
    "FROM ong_abrigos o JOIN vista_abrigos a ON a.id = o.abrigo_id JOIN users u ON u.id = o.ong_id "
    "WHERE a.gestor_id=? ORDER BY a.nome, a.id"
)
SQL_PEDIDOS_DA_ONG = (
    "SELECT i.nome AS item_nome, i.unidade, p.status, p.quantidade, p.em FROM ong_pedidos p "
    "JOIN itens i ON i.id = p.item_id WHERE p.ong_id=? AND p.abrigo_id=? ORDER BY p.id DESC LIMIT ?"
)


class NovoConvite(BaseModel):
    tipo: Literal["gestor", "abrigo"]
    email: str = Field(max_length=254)
    abrigo_id: int | None = None  # só no tipo gestor


class Codigo(BaseModel):
    codigo: str = Field(max_length=40)


class Aceite(BaseModel):
    codigo: str = Field("", max_length=40)  # tipo gestor
    abrigos: list[int] = Field([], max_length=100)  # tipo abrigo


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── o que a ONG vê ────────────────────────────────────────────────────
def _contagem(n: int) -> int | str:
    return MENOS_DE_5 if 0 < n < CONTAGEM_EXATA else n


def _total(parcelas: list[int | str]) -> int | str:
    """Soma do que já foi escondido, nunca dos números de verdade: com uma parcela escondida, o total exato a
    entregaria por diferença, então sai "pelo menos N" (as visíveis mais 1 por escondida)."""
    escondidas = parcelas.count(MENOS_DE_5)
    soma = sum(p for p in parcelas if p != MENOS_DE_5)
    return f"pelo menos {soma + escondidas}" if escondidas else soma


def _resumo(conn, r) -> dict:
    """Lista fechada de campos do abrigo para a ONG."""
    return {"id": r["id"], "nome": r["nome"], "municipio": (malha.carregar().info(r["municipio_ibge"]) or {}).get("nome"),
            "presentes": contar_presentes(conn, r["id"]), "capacidade": r["capacidade"],
            "necessidades_especiais": {k: _contagem(n) for k, n in contar_necessidades(conn, r["id"]).items()},
            "ativo": bool(r["ativo"]), "verificado": bool(r["verificado"]), "sensivel": bool(r["sensivel"]),
            "gestor": r["gestor"], "sem_gestor": bool(r["sem_gestor"])}


def painel(conn, ong_id: int) -> dict:
    """Os abrigos da ONG, os totais dos ativos e os convites dela."""
    lista = [_resumo(conn, x) for x in conn.execute(SQL_ABRIGOS, {"ong": ong_id, "abrigo": None}).fetchall()]
    ativos = [a for a in lista if a["ativo"]]
    return {"abrigos": lista,
            "totais": {"abrigos": len(ativos), "presentes": sum(a["presentes"] for a in ativos),
                       "capacidade": sum(a["capacidade"] for a in ativos),
                       "necessidades_especiais": {k: _total([a["necessidades_especiais"][k] for a in ativos])
                                                  for k in NECESSIDADES}},
            "convites": ong_convites.da_ong(conn, ong_id, _agora())}


def abrigo_da_ong(conn, abrigo_id: int, ong_id: int) -> dict:
    """O abrigo, se tem vínculo com esta ONG. Inexistente, de outra ONG, sem ONG ou centro → o mesmo 404."""
    r = conn.execute(SQL_ABRIGOS, {"ong": ong_id, "abrigo": abrigo_id}).fetchone()
    if not r:
        raise HTTPException(404, NAO_ENCONTRADO)
    return dict(r)


# ── vínculo e gestor (cada movimento abre a transação e dá o commit) ──
def abrir(conn, ong_id: int) -> str:
    """Abre a gravação da ONG, limpa os e-mails dos convites expirados dela e devolve a hora."""
    conn.execute("BEGIN IMMEDIATE")
    agora = _agora()
    ong_convites.limpar_expirados(conn, ong_id, agora)
    return agora


def _registrar(conn, ong_id: int, abrigo_id: int, acao: str, por: int, em: str):
    conn.execute("INSERT INTO ong_abrigos_log (ong_id, abrigo_id, acao, por, em) VALUES (?,?,?,?,?)",
                 (ong_id, abrigo_id, acao, por, em))


def _vincular(conn, ong_id: int, abrigo_id: int, acao: str, por: int, em: str):
    conn.execute("INSERT INTO ong_abrigos (abrigo_id, ong_id, desde) VALUES (?,?,?)", (abrigo_id, ong_id, em))
    _registrar(conn, ong_id, abrigo_id, acao, por, em)


def _desvincular(conn, ong_id: int, abrigo_id: int, por: int, em: str):
    """O abrigo sai da ONG. Gestor, verificação, estoque, pedidos e pessoas ficam como estão."""
    conn.execute("DELETE FROM ong_abrigos WHERE abrigo_id=?", (abrigo_id,))
    ong_convites.cancelar_do_abrigo(conn, abrigo_id, por, em)
    _registrar(conn, ong_id, abrigo_id, "saiu", por, em)


def _chegada(conn, ong_id: int, abrigo_id: int) -> tuple[str, int]:
    """Como o abrigo chegou à ONG da última vez ("criou" ou "entrou") e quem o criou ou trouxe."""
    return tuple(conn.execute(SQL_CHEGADA, (ong_id, abrigo_id)).fetchone())


def criar(conn, d: DadosAbrigo, ong_id: int) -> dict:
    """O abrigo nasce na ONG e sem gestor: abrigo, vínculo e registro na mesma transação."""
    abrigo_id = abrigos.criar(conn, d, ong_id)  # abre a transação
    agora = _agora()
    _vincular(conn, ong_id, abrigo_id, "criou", ong_id, agora)
    ong_convites.limpar_expirados(conn, ong_id, agora)
    conn.commit()
    return _resumo(conn, abrigo_da_ong(conn, abrigo_id, ong_id))


def convidar(conn, d: NovoConvite, ong_id: int) -> dict:
    """Convite de gestor: num abrigo sem gestor ou que a ONG criou; no que um gestor trouxe, só depois que ele sair."""
    email = d.email.strip().lower()
    if not EMAIL.match(email):
        raise HTTPException(422, "Informe um e-mail válido")
    if (d.tipo == "gestor") != (d.abrigo_id is not None):
        raise HTTPException(422, "O convite de gestor é para um abrigo; o de abrigo não leva nenhum")
    agora = abrir(conn, ong_id)
    if d.tipo == "gestor":
        a = abrigo_da_ong(conn, d.abrigo_id, ong_id)
        if not a["sem_gestor"] and _chegada(conn, ong_id, a["id"])[0] != "criou":
            raise HTTPException(409, TROCA_PEDE_SAIDA)
    convite = ong_convites.criar(conn, ong_id, d.tipo, email, d.abrigo_id, agora)
    conn.commit()
    return convite


def retirar(conn, abrigo_id: int, ong_id: int):
    agora = abrir(conn, ong_id)
    if abrigo_da_ong(conn, abrigo_id, ong_id)["sem_gestor"]:
        raise HTTPException(409, SEM_GESTOR_NAO_SAI)
    _desvincular(conn, ong_id, abrigo_id, ong_id, agora)
    conn.commit()


def desativar(conn, abrigo_id: int, ong_id: int):
    """Só sem gestor: com gestor, quem decide é ele."""
    abrir(conn, ong_id)
    if not abrigo_da_ong(conn, abrigo_id, ong_id)["sem_gestor"]:
        raise HTTPException(409, COM_GESTOR_NAO_DESATIVA)
    conn.execute("UPDATE abrigos SET ativo=0 WHERE id=?", (abrigo_id,))
    conn.commit()


def _trocar_gestor(conn, convite: dict, u: dict, agora: str):
    """Quem aceitou passa a ser o gestor, e a verificação cai (o histórico fica em `abrigo_verificacoes`). Quem já era o
    gestor continua sendo, sem mudar nada."""
    ong_id, abrigo_id = convite["ong_id"], convite["abrigo_id"]
    a = abrigo_da_ong(conn, abrigo_id, ong_id)
    if a["gestor_id"] == u["id"]:
        return
    if not a["sem_gestor"]:
        _registrar(conn, ong_id, abrigo_id, "gestor_saiu", u["id"], agora)
    conn.execute("UPDATE abrigos SET gestor_id=?, verificado=0, verificado_em=NULL WHERE id=?", (u["id"], abrigo_id))
    _registrar(conn, ong_id, abrigo_id, "gestor_entrou", u["id"], agora)


def _trazer(conn, ong_id: int, ids: list[int], u: dict, agora: str):
    """Os abrigos escolhidos, todos deste gestor e fora de qualquer ONG, entram; um que não possa desfaz o aceite."""
    if not ids:
        raise HTTPException(422, "Escolha pelo menos um abrigo")
    for abrigo_id in dict.fromkeys(ids):
        abrigo_do_gestor(conn, abrigo_id, u)
        if conn.execute(SQL_ONG_DO_ABRIGO, (abrigo_id,)).fetchone():
            raise HTTPException(409, JA_EM_ONG)
        _vincular(conn, ong_id, abrigo_id, "entrou", u["id"], agora)


def aceitar(conn, convite_id: int, d: Aceite, u: dict):
    """Aceita o convite e faz o que ele diz, na mesma transação: dois aceites ao mesmo tempo, vale o primeiro."""
    conn.execute("BEGIN IMMEDIATE")
    agora = _agora()
    convite = ong_convites.convite_para(conn, convite_id, u["id"], agora)
    if convite["tipo"] == "gestor":
        ong_convites.exigir_codigo(convite, d.codigo)
        _trocar_gestor(conn, convite, u, agora)
    else:
        _trazer(conn, convite["ong_id"], d.abrigos, u, agora)
    ong_convites.encerrar(conn, convite_id, "aceito", u["id"], agora)
    conn.commit()


def recusar(conn, convite_id: int, u: dict):
    conn.execute("BEGIN IMMEDIATE")
    agora = _agora()
    ong_convites.convite_para(conn, convite_id, u["id"], agora)
    ong_convites.encerrar(conn, convite_id, "recusado", u["id"], agora)
    conn.commit()


def conferir(conn, convite_id: int, codigo: str, u: dict) -> dict:
    """Com o código certo, o convidado vê que abrigo é antes de aceitar. Não muda nada."""
    convite = ong_convites.convite_para(conn, convite_id, u["id"], _agora())
    ong_convites.exigir_codigo(convite, codigo)
    a = _resumo(conn, abrigo_da_ong(conn, convite["abrigo_id"], convite["ong_id"]))
    return {"abrigo": {"nome": a["nome"], "municipio": a["municipio"]}}


def _ong_do_meu_abrigo(conn, abrigo_id: int, u: dict) -> int:
    """A ONG de um abrigo deste gestor. Abrigo que não é dele → 404; fora de ONG → 409."""
    abrigo_do_gestor(conn, abrigo_id, u)
    r = conn.execute(SQL_ONG_DO_ABRIGO, (abrigo_id,)).fetchone()
    if not r:
        raise HTTPException(409, FORA_DE_ONG)
    return r["ong_id"]


def deixar_gestao(conn, abrigo_id: int, u: dict):
    """O gestor sai na hora e o abrigo fica sem gestor. A verificação só cai quando outra pessoa aceitar: até lá ninguém
    busca por ele."""
    conn.execute("BEGIN IMMEDIATE")
    ong_id = _ong_do_meu_abrigo(conn, abrigo_id, u)
    conn.execute("UPDATE abrigos SET gestor_id=? WHERE id=?", (ong_id, abrigo_id))
    _registrar(conn, ong_id, abrigo_id, "gestor_saiu", u["id"], _agora())
    conn.commit()


def sair_da_ong(conn, abrigo_id: int, u: dict):
    """Só quem trouxe o abrigo: quem gere um abrigo criado pela ONG pode deixar a gestão, não levá-lo embora."""
    conn.execute("BEGIN IMMEDIATE")
    ong_id = _ong_do_meu_abrigo(conn, abrigo_id, u)
    if _chegada(conn, ong_id, abrigo_id) != ("entrou", u["id"]):
        raise HTTPException(403, SO_QUEM_TROUXE)
    _desvincular(conn, ong_id, abrigo_id, u["id"], _agora())
    conn.commit()


def visao_do_gestor(conn, uid: int) -> dict:
    """Os convites para o e-mail do gestor, e a ONG de cada abrigo dele com o que ela pediu ali."""
    meus = conn.execute(SQL_DO_GESTOR, (uid,)).fetchall()
    return {"convites": ong_convites.do_gestor(conn, uid, _agora()),
            "abrigos": [{"abrigo_id": a["abrigo_id"], "nome": a["nome"], "ong_nome": a["ong_nome"],
                         "pedidos": [dict(x) for x in conn.execute(SQL_PEDIDOS_DA_ONG,
                                                                   (a["ong_id"], a["abrigo_id"], LIMITE_PEDIDOS))]}
                        for a in meus]}


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    ong = acesso.exige(PAPEL_ONG)
    gestor = acesso.exige(PAPEL)

    @r.get("/ong/abrigos")
    def meus_abrigos(u: dict = Depends(ong)):
        conn = db.conectar(cfg)
        try:
            return painel(conn, u["id"])
        finally:
            conn.close()

    @r.get("/ong/municipio")
    def municipio_do_ponto(lat: float, lon: float, u: dict = Depends(ong)):
        """Para a etapa Local: mostra o município antes de criar."""
        return local(lat, lon)

    @r.post("/ong/abrigos")
    def rota_criar(d: DadosAbrigo, u: dict = Depends(ong)):
        conn = db.conectar(cfg)
        try:
            return criar(conn, d, u["id"])
        finally:
            conn.close()

    @r.post("/ong/abrigos/{abrigo_id}/retirar")
    def rota_retirar(abrigo_id: int, u: dict = Depends(ong)):
        conn = db.conectar(cfg)
        try:
            retirar(conn, abrigo_id, u["id"])
            return {"ok": True}
        finally:
            conn.close()

    @r.post("/ong/abrigos/{abrigo_id}/desativar")
    def rota_desativar(abrigo_id: int, u: dict = Depends(ong)):
        conn = db.conectar(cfg)
        try:
            desativar(conn, abrigo_id, u["id"])
            return {"ok": True}
        finally:
            conn.close()

    @r.post("/ong/convites")
    def rota_convidar(d: NovoConvite, u: dict = Depends(ong)):
        """O código do convite de gestor só aparece nesta resposta."""
        conn = db.conectar(cfg)
        try:
            return convidar(conn, d, u["id"])
        finally:
            conn.close()

    @r.post("/ong/convites/{convite_id}/cancelar")
    def rota_cancelar(convite_id: int, u: dict = Depends(ong)):
        conn = db.conectar(cfg)
        try:
            agora = abrir(conn, u["id"])
            ong_convites.cancelar(conn, convite_id, u["id"], agora)
            conn.commit()
            return {"ok": True}
        finally:
            conn.close()

    @r.get("/gestor/ong")
    def ong_do_gestor(u: dict = Depends(gestor)):
        conn = db.conectar(cfg)
        try:
            return visao_do_gestor(conn, u["id"])
        finally:
            conn.close()

    @r.post("/gestor/convites/{convite_id}/conferir")
    def rota_conferir(convite_id: int, d: Codigo, u: dict = Depends(gestor)):
        conn = db.conectar(cfg)
        try:
            return conferir(conn, convite_id, d.codigo, u)
        finally:
            conn.close()

    @r.post("/gestor/convites/{convite_id}/aceitar")
    def rota_aceitar(convite_id: int, d: Aceite, u: dict = Depends(gestor)):
        conn = db.conectar(cfg)
        try:
            aceitar(conn, convite_id, d, u)
            return {"ok": True}
        finally:
            conn.close()

    @r.post("/gestor/convites/{convite_id}/recusar")
    def rota_recusar(convite_id: int, u: dict = Depends(gestor)):
        conn = db.conectar(cfg)
        try:
            recusar(conn, convite_id, u)
            return {"ok": True}
        finally:
            conn.close()

    @r.post("/abrigos/{abrigo_id}/deixar-gestao")
    def rota_deixar_gestao(abrigo_id: int, u: dict = Depends(gestor)):
        conn = db.conectar(cfg)
        try:
            deixar_gestao(conn, abrigo_id, u)
            return {"ok": True}
        finally:
            conn.close()

    @r.post("/abrigos/{abrigo_id}/sair-da-ong")
    def rota_sair_da_ong(abrigo_id: int, u: dict = Depends(gestor)):
        conn = db.conectar(cfg)
        try:
            sair_da_ong(conn, abrigo_id, u)
            return {"ok": True}
        finally:
            conn.close()

    return r
