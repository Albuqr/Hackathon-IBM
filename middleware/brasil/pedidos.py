"""Pedidos do abrigo, do aberto ao recebido (ADR 0012).

Marcar um item Urgente/Precisa com quantidade é o pedido. O que fica aberto é sempre "precisa de" menos o que já está
a caminho (`_sincronizar`, a única conta). O Regional escolhe a fonte (sobra de outro abrigo, centro ou doador), escala ou
manda; o abrigo de destino confirma a chegada. O estoque muda sozinho: a origem perde ao enviar, o destino ganha ao
receber, o doador não conta; um envio a caminho cancelado volta para a origem e o pedido reabre (ADR 0014). O centro de distribuição (ADR 0013) pede e manda como um
abrigo, com duas diferenças: o que chega entra como Sobrando, e o inativo não manda nem abre pedido.

Este módulo é o único que grava `abrigo_itens` (o estoque valida e chama `gravar`/`tirar`; a semente de teste também
passa por `gravar`, `enviar`, `escalar` e `receber`) e nunca importa o estoque.
Só um pedido aberto ou escalado por (abrigo, item): a regra mora aqui, não num índice do banco (ADR 0012), então toda
gravação abre BEGIN IMMEDIATE antes da primeira leitura e confere e grava na mesma transação. Os ajudantes não dão
commit; quem abre a transação fecha.
"""
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .abrigos import PAPEL, SQL_CENTRO_INATIVO
from .acesso import GEREM_CENTROS, Acesso
from .cobertura import abrigo_do_regional, centro_de, lugar_do_gestor, lugar_do_regional, lugares_visiveis
from .config import Config

PRECISA = ("urgente", "precisa")  # status do item que são pedido
ABERTOS = ("aberto", "escalado")  # estados do pedido que ainda esperam envio
# o que o Regional e o gestor do destino veem de um pedido; cada visão junta a fonte do seu jeito (ADR 0011, Q13)
CAMPOS = ("id", "abrigo_id", "abrigo_nome", "item_id", "item_nome", "unidade", "so_necessidade", "prioridade",
          "quantidade", "estado", "criado_em", "enviado_em", "escalado_em", "recebido_em", "fechado_em")
ROTULOS = {"doador": "Doador", "centro": "Centro de distribuição"}
NAO_ENCONTRADO = "Pedido não encontrado"
OUTRO_ABRIGO = "Outro abrigo da região"  # a outra ponta de um envio, sem nome (Q14)
LIMITE_SAIDAS = 50

SQL_PEDIDO = "SELECT id, abrigo_id, item_id, quantidade, estado FROM pedidos WHERE id=?"
SQL_ABERTO = "SELECT id FROM pedidos WHERE abrigo_id=? AND item_id=? AND estado IN ('aberto','escalado')"
SQL_A_CAMINHO = "SELECT COALESCE(SUM(quantidade), 0) FROM pedidos WHERE abrigo_id=? AND item_id=? AND estado='a_caminho'"
SQL_SITUACAO = "SELECT status, quantidade FROM abrigo_itens WHERE abrigo_id=? AND item_id=?"
# o item como ficou depois da chegada, com a hora: a tela guarda o atualizado_em para o Salvar seguinte conferir (G1-9)
SQL_ITEM_AGORA = "SELECT status, quantidade, atualizado_em FROM abrigo_itens WHERE abrigo_id=? AND item_id=?"
SQL_ATUALIZADO = "SELECT atualizado_em FROM abrigo_itens WHERE abrigo_id=? AND item_id=?"
SEM_CONFERIR = object()  # gravar sem conferir o que a tela viu (a semente e as telas antigas)
ITEM_MUDOU = "Este item mudou em outra tela."
SQL_TIRAR = "DELETE FROM abrigo_itens WHERE abrigo_id=? AND item_id=?"
SQL_SO_NECESSIDADE = "SELECT so_necessidade FROM itens WHERE id=?"
SQL_ORIGEM = "SELECT p.fonte_abrigo_id AS id, l.centro FROM pedidos p JOIN vista_lugares l ON l.id = p.fonte_abrigo_id WHERE p.id=?"
SQL_LISTA = (
    "SELECT p.id, p.abrigo_id, a.nome AS abrigo_nome, p.item_id, i.nome AS item_nome, i.unidade, i.so_necessidade, "
    "CASE WHEN ai.status IN ('urgente','precisa') THEN ai.status END AS prioridade, p.quantidade, p.estado, "
    "p.fonte_tipo, p.fonte_abrigo_id, (SELECT o.nome FROM vista_lugares o WHERE o.id = p.fonte_abrigo_id) AS fonte_abrigo_nome, "
    "p.fonte_nome, p.criado_em, p.enviado_em, "
    "p.escalado_em, p.recebido_em, p.fechado_em "
    "FROM pedidos p JOIN vista_lugares a ON a.id = p.abrigo_id JOIN itens i ON i.id = p.item_id "
    "LEFT JOIN abrigo_itens ai ON ai.abrigo_id = p.abrigo_id AND ai.item_id = p.item_id "
    "WHERE (:pedido IS NULL OR p.id = :pedido) AND (:abrigo IS NULL OR p.abrigo_id = :abrigo) "
    "AND (:so_ativos = 0 OR p.estado IN ('aberto','escalado','a_caminho')) ORDER BY p.id"
)
SQL_SAIDAS = (
    "SELECT i.nome AS item_nome, i.unidade, p.quantidade, p.enviado_em FROM pedidos p JOIN itens i ON i.id = p.item_id "
    "WHERE p.fonte_abrigo_id=? AND p.estado IN ('a_caminho','recebido') ORDER BY p.enviado_em DESC, p.id DESC LIMIT ?"
)


class FonteAbrigo(BaseModel):
    tipo: Literal["abrigo"]
    abrigo_id: int


class FonteCentro(BaseModel):
    tipo: Literal["centro"]
    centro_id: int


class FonteDoador(BaseModel):
    tipo: Literal["doador"]
    nome: str = Field(max_length=200)


class Envio(BaseModel):
    quantidade: float = Field(gt=0, le=1_000_000_000, allow_inf_nan=False)
    fonte: Annotated[FonteAbrigo | FonteCentro | FonteDoador, Field(discriminator="tipo")]


class Cancelamento(BaseModel):
    motivo: str = Field(max_length=5000)  # o limite de verdade vale depois de juntar os espaços


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _so_necessidade(conn, item_id: int) -> bool:
    """Profissional ou veículo: só pedido, nunca estoque."""
    return bool(conn.execute(SQL_SO_NECESSIDADE, (item_id,)).fetchone()["so_necessidade"])


# ── estoque e pedido aberto ───────────────────────────────────────────
def _sincronizar(conn, abrigo_id: int, item_id: int):
    """A única conta do pedido aberto: "precisa de" menos a soma do que está a caminho. Faltando algo, cria ou
    atualiza o único aberto/escalado (o escalado continua escalado). Não faltando (tudo a caminho, sem quantidade,
    OK, Sobrando, linha tirada ou centro inativo), fecha o aberto/escalado."""
    situacao = conn.execute(SQL_SITUACAO, (abrigo_id, item_id)).fetchone()
    aberto = conn.execute(SQL_ABERTO, (abrigo_id, item_id)).fetchone()
    falta = 0
    if (situacao and situacao["status"] in PRECISA and situacao["quantidade"] is not None
            and not conn.execute(SQL_CENTRO_INATIVO, (abrigo_id,)).fetchone()):
        falta = situacao["quantidade"] - conn.execute(SQL_A_CAMINHO, (abrigo_id, item_id)).fetchone()[0]
    if falta > 0 and aberto:
        conn.execute("UPDATE pedidos SET quantidade=? WHERE id=?", (falta, aberto["id"]))
    elif falta > 0:
        conn.execute("INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado) VALUES (?,?,?,'aberto')",
                     (abrigo_id, item_id, falta))
    elif aberto:
        conn.execute("UPDATE pedidos SET estado='fechado', fechado_em=? WHERE id=?", (_agora(), aberto["id"]))


def refazer(conn, abrigo_id: int):
    """Refaz os pedidos abertos do lugar a partir do estoque, quando ele é ativado ou desativado. Quem chama abre a
    transação e dá o commit."""
    for (item_id,) in conn.execute("SELECT item_id FROM abrigo_itens WHERE abrigo_id=?", (abrigo_id,)).fetchall():
        _sincronizar(conn, abrigo_id, item_id)


def _escrever(conn, abrigo_id: int, item_id: int, status: str, quantidade: float | None):
    """Grava a linha do estoque como veio."""
    conn.execute(
        """INSERT INTO abrigo_itens (abrigo_id, item_id, status, quantidade, atualizado_em) VALUES (?,?,?,?,?)
           ON CONFLICT(abrigo_id, item_id) DO UPDATE SET status=excluded.status, quantidade=excluded.quantidade,
           atualizado_em=excluded.atualizado_em""",
        (abrigo_id, item_id, status, quantidade, _agora()))


def _mover(conn, abrigo_id: int, item_id: int, status: str, quantidade: float, excedente: str = "ok"):
    """Movimento automático (envio ou chegada) com a regra do Q1: nunca grava 0. Necessidade que chega a 0 vira OK
    sem quantidade; abaixo de 0, o que passou entra no status `excedente`; profissional ou veículo nessas condições sai da lista. Estoque
    em 0: OK sem quantidade. O que o gestor digita não passa por aqui (Q7)."""
    if quantidade <= 0:
        precisa = status in PRECISA
        if precisa and _so_necessidade(conn, item_id):
            conn.execute(SQL_TIRAR, (abrigo_id, item_id))
            return
        status, quantidade = (excedente, -quantidade) if precisa and quantidade < 0 else ("ok", None)
    _escrever(conn, abrigo_id, item_id, status, quantidade)


def gravar(conn, abrigo_id: int, item_id: int, status: str, quantidade: float | None, antes=SEM_CONFERIR):
    """O gestor marca o item; grava como ele digitou (o estoque já validou). Abre a transação (BEGIN IMMEDIATE);
    quem chama dá o commit. `antes`: o atualizado_em que a tela viu (None = o item não estava na lista). Se o item mudou
    desde então (um envio, um cancelamento, uma chegada ou outra tela), 409 sem gravar: o valor velho não volta por
    cima do movimento (X1-1)."""
    conn.execute("BEGIN IMMEDIATE")
    if antes is not SEM_CONFERIR:
        linha = conn.execute(SQL_ATUALIZADO, (abrigo_id, item_id)).fetchone()
        if (linha["atualizado_em"] if linha else None) != antes:
            raise HTTPException(409, ITEM_MUDOU)
    _escrever(conn, abrigo_id, item_id, status, quantidade)
    _sincronizar(conn, abrigo_id, item_id)


def tirar(conn, abrigo_id: int, item_id: int) -> bool:
    """O gestor tira o item da lista do abrigo; fecha o pedido aberto. Abre a transação; quem chama dá o commit."""
    conn.execute("BEGIN IMMEDIATE")
    n = conn.execute(SQL_TIRAR, (abrigo_id, item_id)).rowcount
    _sincronizar(conn, abrigo_id, item_id)
    return bool(n)


def _entrar(conn, abrigo_id: int, item_id: int, quantidade: float, entra: str, ok_muda: bool):
    """O lugar ganha a quantidade: Urgente/Precisa cai (regra do Q1 em `_mover`); OK/Sobrando soma, e sem quantidade
    continua sem; item fora da lista volta com a quantidade (profissional ou veículo: nada). O que não cobre uma falta
    entra no status `entra`; com `ok_muda`, o item OK também passa a ele, com a soma."""
    situacao = conn.execute(SQL_SITUACAO, (abrigo_id, item_id)).fetchone()
    if situacao is None:
        if not _so_necessidade(conn, item_id):
            _mover(conn, abrigo_id, item_id, entra, quantidade)
    elif ok_muda and situacao["status"] == "ok":
        _mover(conn, abrigo_id, item_id, entra, (situacao["quantidade"] or 0) + quantidade)
    elif situacao["quantidade"] is not None:
        sinal = -1 if situacao["status"] in PRECISA else 1
        _mover(conn, abrigo_id, item_id, situacao["status"], situacao["quantidade"] + sinal * quantidade, entra)
    _sincronizar(conn, abrigo_id, item_id)


def _receber_no_destino(conn, abrigo_id: int, item_id: int, quantidade: float, centro: bool):
    """A chegada: no abrigo entra como OK; no centro, que existe para redistribuir, como Sobrando (ADR 0013)."""
    _entrar(conn, abrigo_id, item_id, quantidade, "sobrando" if centro else "ok", ok_muda=centro)


def _devolver_a_origem(conn, pedido_id: int, item_id: int, quantidade: float):
    """O envio cancelado volta à origem como Sobrando. O abrigo que marcou OK com quantidade depois do envio fica OK com a
    soma: num status só, marcar Sobrando ofereceria também o que ele separou para si (ADR 0014). Doador: nada volta."""
    origem = conn.execute(SQL_ORIGEM, (pedido_id,)).fetchone()
    if not origem:
        return
    agora = conn.execute(SQL_SITUACAO, (origem["id"], item_id)).fetchone()
    separou = not origem["centro"] and agora is not None and agora["quantidade"] is not None
    _entrar(conn, origem["id"], item_id, quantidade, "sobrando", ok_muda=not separou)


# ── leitura ───────────────────────────────────────────────────────────
def _comum(r) -> dict:
    """O que as duas visões veem de um pedido; nenhuma rota devolve a linha crua."""
    return {**{k: r[k] for k in CAMPOS}, "so_necessidade": bool(r["so_necessidade"])}


def _fonte(r, origem_na_visao: bool) -> str | None:
    """A fonte em texto, nunca um id (Q13). O abrigo de origem tem nome só para o Regional que o vê; para os outros e
    para o gestor do destino é sempre "Outro abrigo da região" (Q14: um rótulo só para o sensível seria o sinal que a
    ADR 0008 recusa)."""
    if r["fonte_tipo"] == "abrigo":
        return f"Outro abrigo: {r['fonte_abrigo_nome']}" if origem_na_visao else OUTRO_ABRIGO
    if r["fonte_tipo"] in ROTULOS:
        return f"{ROTULOS[r['fonte_tipo']]}: {r['fonte_nome']}"
    return None


def _para_regional(r, visiveis: set[int]) -> dict:
    """Lista fechada para o Regional: pedido, abrigo, item e fonte, sem ids de Regionais e sem dado de abrigado. O
    abrigo de origem aparece como "Outro abrigo: <nome>" se ele o vê; fora da visão, só como "Outro abrigo da região",
    sem id nem nome (ADR 0011, 0012)."""
    na_visao = r["fonte_abrigo_id"] in visiveis
    return {**_comum(r), "fonte_tipo": r["fonte_tipo"], "fonte_nome": r["fonte_nome"],
            "fonte_abrigo_id": r["fonte_abrigo_id"] if na_visao else None, "fonte": _fonte(r, na_visao)}


def _para_gestor(r) -> dict:
    """Lista fechada para o gestor do destino: sem id de Regional e sem id do abrigo de origem (Q13)."""
    return {**_comum(r), "fonte": _fonte(r, False)}


def _lista(conn, pedido: int | None = None, abrigo: int | None = None, so_ativos: bool = False):
    """Pedidos com abrigo e item, num SQL só; cada filtro vazio não filtra."""
    return conn.execute(SQL_LISTA, {"pedido": pedido, "abrigo": abrigo, "so_ativos": int(so_ativos)})


def _um(conn, pedido_id: int):
    return _lista(conn, pedido=pedido_id).fetchone()


def _pedido_do_regional(conn, pedido_id: int, u: dict) -> dict:
    """O pedido, se o abrigo de destino está na visão deste Regional. Inexistente ou fora da visão → o mesmo 404."""
    p = conn.execute(SQL_PEDIDO, (pedido_id,)).fetchone()
    if not p:
        raise HTTPException(404, NAO_ENCONTRADO)
    try:
        lugar_do_regional(conn, p["abrigo_id"], u)
    except HTTPException:
        raise HTTPException(404, NAO_ENCONTRADO) from None
    return dict(p)


def _descontar_da_origem(conn, p: dict, f: FonteAbrigo | FonteCentro, quantidade: float, u: dict) -> dict:
    """Desconta a quantidade da sobra do abrigo ou centro de origem (Q2) e o devolve: na visão do Regional, do tipo que a
    fonte diz, outro que não o destino, item que é estoque e Sobrando com pelo menos essa quantidade. Em 0, OK sem
    quantidade (regra do Q1)."""
    tipo = f.tipo
    origem, _ = abrigo_do_regional(conn, f.abrigo_id, u) if tipo == "abrigo" else centro_de(conn, f.centro_id, u)
    if tipo == "centro" and not origem["ativo"]:
        raise HTTPException(409, "O centro de origem está inativo")
    if origem["id"] == p["abrigo_id"]:
        raise HTTPException(422, f"A origem precisa ser outro {tipo}")
    if _so_necessidade(conn, p["item_id"]):
        raise HTTPException(422, f"Profissionais e veículos vêm de um doador ou órgão, não de outro {tipo}")
    sobra = conn.execute(SQL_SITUACAO, (origem["id"], p["item_id"])).fetchone()
    if not sobra or sobra["status"] != "sobrando" or sobra["quantidade"] is None or sobra["quantidade"] < quantidade:
        raise HTTPException(409, f"O {tipo} de origem não tem essa sobra")
    _mover(conn, origem["id"], p["item_id"], "sobrando", sobra["quantidade"] - quantidade)
    _sincronizar(conn, origem["id"], p["item_id"])
    return origem


# ── movimentos (as rotas e a semente de teste chamam estas; cada uma abre a transação e dá o commit) ──
def enviar(conn, pedido_id: int, d: Envio, u: dict) -> dict:
    """Manda X do pedido aberto ou escalado. X igual ao aberto: o próprio pedido vai a caminho; menor: um pedido
    novo a caminho e o resto continua aberto (ou escalado). Conferência e gravação na mesma transação: dois
    Regionais mandando ao mesmo tempo não passam do que está aberto."""
    nome = " ".join(d.fonte.nome.split()) if isinstance(d.fonte, FonteDoador) else None
    if nome == "":
        raise HTTPException(422, "Informe o nome do doador")
    conn.execute("BEGIN IMMEDIATE")
    p = _pedido_do_regional(conn, pedido_id, u)
    if p["estado"] not in ABERTOS:
        raise HTTPException(409, "Este pedido não está aberto")
    if d.quantidade > p["quantidade"]:
        raise HTTPException(409, "Mais do que o pedido aberto")
    if isinstance(d.fonte, FonteDoador):
        fonte = ("doador", None, nome)
    else:
        origem = _descontar_da_origem(conn, p, d.fonte, d.quantidade, u)
        fonte = (d.fonte.tipo, origem["id"], origem["nome"] if d.fonte.tipo == "centro" else None)
    agora = _agora()
    if d.quantidade == p["quantidade"]:
        conn.execute("""UPDATE pedidos SET estado='a_caminho', fonte_tipo=?, fonte_abrigo_id=?, fonte_nome=?,
                        enviado_por=?, enviado_em=? WHERE id=?""", (*fonte, u["id"], agora, p["id"]))
        enviado = p["id"]
    else:
        enviado = conn.execute(
            """INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado, fonte_tipo, fonte_abrigo_id,
               fonte_nome, enviado_por, enviado_em, escalado_por, escalado_em)
               SELECT abrigo_id, item_id, ?, 'a_caminho', ?, ?, ?, ?, ?, escalado_por, escalado_em FROM pedidos WHERE id=?""",
            (d.quantidade, *fonte, u["id"], agora, p["id"])).lastrowid
    _sincronizar(conn, p["abrigo_id"], p["item_id"])
    conn.commit()
    return _para_regional(_um(conn, enviado), {fonte[1]})  # a origem já passou pela visão do Regional


def escalar(conn, pedido_id: int, u: dict) -> dict:
    """Manda o pedido aberto para a Área (a tela da Área vem na fatia 3). Continua atendível pelo Regional."""
    conn.execute("BEGIN IMMEDIATE")
    p = _pedido_do_regional(conn, pedido_id, u)
    cur = conn.execute("UPDATE pedidos SET estado='escalado', escalado_por=?, escalado_em=? "
                       "WHERE id=? AND estado='aberto'", (u["id"], _agora(), p["id"]))
    if cur.rowcount != 1:
        raise HTTPException(409, "Só um pedido aberto pode ser escalado")
    conn.commit()
    return _para_regional(_um(conn, p["id"]), set())  # só um aberto escala, e o aberto não tem origem


def cancelar(conn, pedido_id: int, d: Cancelamento, u: dict) -> dict:
    """Cancela um envio a caminho, com motivo: a quantidade volta à origem, e o que o destino ainda precisa reabre. Receber e
    cancelar ao mesmo tempo: a transação deixa valer só o primeiro."""
    motivo = " ".join(d.motivo.split())
    if not 3 <= len(motivo) <= 500:
        raise HTTPException(422, "Escreva o motivo, com 3 a 500 caracteres")
    conn.execute("BEGIN IMMEDIATE")
    p = _pedido_do_regional(conn, pedido_id, u)
    if conn.execute("UPDATE pedidos SET estado='cancelado' WHERE id=? AND estado='a_caminho'", (p["id"],)).rowcount != 1:
        raise HTTPException(409, "Só um envio a caminho pode ser cancelado")
    conn.execute("INSERT INTO pedido_cancelamentos (pedido_id, motivo, cancelado_por, cancelado_em) VALUES (?,?,?,?)",
                 (p["id"], motivo, u["id"], _agora()))
    _devolver_a_origem(conn, p["id"], p["item_id"], p["quantidade"])
    _sincronizar(conn, p["abrigo_id"], p["item_id"])
    # o envio de um pedido escalado guarda quem o escalou: o que reabre volta para a Área também
    conn.execute("""UPDATE pedidos SET estado='escalado', escalado_por=c.escalado_por, escalado_em=c.escalado_em
                    FROM (SELECT escalado_por, escalado_em FROM pedidos WHERE id=? AND escalado_em IS NOT NULL) c
                    WHERE abrigo_id=? AND item_id=? AND estado='aberto'""", (p["id"], p["abrigo_id"], p["item_id"]))
    conn.commit()
    return _para_regional(_um(conn, p["id"]), {a["id"] for a, _ in lugares_visiveis(conn, u["id"])})


def receber(conn, abrigo_id: int, pedido_id: int, u: dict) -> dict:
    """O gestor do destino confirma a chegada: o pedido a caminho vira recebido e o estoque do destino muda.
    Devolve o pedido e o item como ficou (`item_agora`: status, quantidade e atualizado_em, lidos na mesma transação;
    None quando saiu da lista). Pedido que já não está a caminho: 409 dizendo se foi recebido ou cancelado."""
    conn.execute("BEGIN IMMEDIATE")
    lugar = lugar_do_gestor(conn, abrigo_id, u)
    p = conn.execute(SQL_PEDIDO, (pedido_id,)).fetchone()
    if not p or p["abrigo_id"] != abrigo_id:
        raise HTTPException(404, NAO_ENCONTRADO)
    cur = conn.execute("UPDATE pedidos SET estado='recebido', recebido_em=? WHERE id=? AND estado='a_caminho'",
                       (_agora(), pedido_id))
    if cur.rowcount != 1:  # o estado foi lido nesta mesma transação
        raise HTTPException(409, {"recebido": "Este pedido já foi recebido.",
                                  "cancelado": "Este envio foi cancelado pela região; o que falta voltou a ser pedido."}
                            .get(p["estado"], "Só um pedido a caminho pode ser recebido"))
    _receber_no_destino(conn, abrigo_id, p["item_id"], p["quantidade"], bool(lugar["centro"]))
    item = conn.execute(SQL_ITEM_AGORA, (abrigo_id, p["item_id"])).fetchone()
    conn.commit()
    return {"pedido": _para_gestor(_um(conn, pedido_id)), "item_agora": dict(item) if item else None}


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    regional = acesso.regional_confirmado()
    gestor = acesso.exige_confirmado(PAPEL, *GEREM_CENTROS)

    @r.get("/regional/pedidos")
    def pedidos_do_regional(u: dict = Depends(regional)):
        """Pedidos abertos, escalados e a caminho dos abrigos e centros que este Regional vê."""
        conn = db.conectar(cfg)
        try:
            ids = {a["id"] for a, _ in lugares_visiveis(conn, u["id"])}
            return [_para_regional(x, ids) for x in _lista(conn, so_ativos=True) if x["abrigo_id"] in ids]
        finally:
            conn.close()

    @r.post("/regional/pedidos/{pedido_id}/enviar")
    def rota_enviar(pedido_id: int, d: Envio, u: dict = Depends(regional)):
        conn = db.conectar(cfg)
        try:
            return enviar(conn, pedido_id, d, u)
        finally:
            conn.close()

    @r.post("/regional/pedidos/{pedido_id}/escalar")
    def rota_escalar(pedido_id: int, u: dict = Depends(regional)):
        conn = db.conectar(cfg)
        try:
            return escalar(conn, pedido_id, u)
        finally:
            conn.close()

    @r.post("/regional/pedidos/{pedido_id}/cancelar")
    def rota_cancelar(pedido_id: int, d: Cancelamento, u: dict = Depends(regional)):
        conn = db.conectar(cfg)
        try:
            return cancelar(conn, pedido_id, d, u)
        finally:
            conn.close()

    @r.get("/abrigos/{abrigo_id}/pedidos")
    def pedidos_do_abrigo(abrigo_id: int, u: dict = Depends(gestor)):
        """Todos os pedidos deste abrigo ou centro, em qualquer estado."""
        conn = db.conectar(cfg)
        try:
            lugar_do_gestor(conn, abrigo_id, u)
            return [_para_gestor(x) for x in _lista(conn, abrigo=abrigo_id)]
        finally:
            conn.close()

    @r.get("/abrigos/{abrigo_id}/saidas")
    def saidas(abrigo_id: int, u: dict = Depends(gestor)):
        """O que saiu deste abrigo ou centro, do mais recente ao mais antigo: o que, quanto e quando. O destino nunca tem
        nome nem id (Q14, Q18)."""
        conn = db.conectar(cfg)
        try:
            lugar_do_gestor(conn, abrigo_id, u)
            return [{**dict(x), "destino": OUTRO_ABRIGO} for x in conn.execute(SQL_SAIDAS, (abrigo_id, LIMITE_SAIDAS))]
        finally:
            conn.close()

    @r.post("/abrigos/{abrigo_id}/pedidos/{pedido_id}/receber")
    def rota_receber(abrigo_id: int, pedido_id: int, u: dict = Depends(gestor)):
        conn = db.conectar(cfg)
        try:
            return receber(conn, abrigo_id, pedido_id, u)
        finally:
            conn.close()

    return r
