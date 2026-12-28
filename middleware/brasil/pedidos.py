"""Pedidos do abrigo, do aberto ao recebido (ADR 0012, 0019).

O gestor pede uma quantidade (`abrigo_estoque.pedida`: o que falta chegar). O que fica aberto é sempre isso menos o que já
está a caminho (`_sincronizar`, a única conta). O Regional escolhe a fonte (sobra de outro abrigo, centro ou doador), escala
ou manda; o destino confirma a chegada. O estoque muda sozinho: a origem perde ao enviar, o destino ganha ao receber, o
doador não conta; um envio a caminho cancelado volta para a origem e o pedido reabre (ADR 0014). O pedido só diminui
sozinho, nunca fica negativo. O centro de distribuição (ADR 0013) pede e manda como um abrigo, com duas diferenças: o que
chega entra como Sobrando, e o inativo não manda nem abre pedido.

A leitura do item é de `cartoes`; quem conta e marca é `estoque_calculado`, que chama este módulo, nunca o contrário.
Só um pedido aberto ou escalado por (abrigo, item): a regra mora aqui, não num índice do banco (ADR 0012), então toda
gravação abre BEGIN IMMEDIATE antes da primeira leitura e confere e grava na mesma transação. Os ajudantes não dão
commit; quem abre a transação fecha.
"""
import json
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import cartoes, db
from .abrigos import PAPEL, SQL_CENTRO_INATIVO
from .acesso import GEREM_CENTROS, Acesso
from .cobertura import abrigo_do_regional, centro_de, lugar_do_gestor, lugar_do_regional, lugares_visiveis
from .config import Config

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
SQL_ORIGEM = "SELECT p.fonte_abrigo_id AS id, l.centro FROM pedidos p JOIN vista_lugares l ON l.id = p.fonte_abrigo_id WHERE p.id=?"
SQL_LISTA = (
    "SELECT p.id, p.abrigo_id, a.nome AS abrigo_nome, p.item_id, i.nome AS item_nome, i.unidade, "
    "t.tipo = 'so_pedido' AS so_necessidade, p.quantidade, p.estado, "
    "p.fonte_tipo, p.fonte_abrigo_id, (SELECT o.nome FROM vista_lugares o WHERE o.id = p.fonte_abrigo_id) AS fonte_abrigo_nome, "
    "p.fonte_nome, p.criado_em, p.enviado_em, "
    "p.escalado_em, p.recebido_em, p.fechado_em "
    "FROM pedidos p JOIN vista_lugares a ON a.id = p.abrigo_id JOIN itens i ON i.id = p.item_id "
    "JOIN itens_tipo t ON t.item_id = p.item_id "
    "WHERE (:pedido IS NULL OR p.id = :pedido) AND (:abrigos IS NULL OR p.abrigo_id IN (SELECT value FROM json_each(:abrigos))) "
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
    return cartoes.agora().isoformat()


# ── estoque e pedido aberto (dentro da transação que quem chama abriu) ──
def _sincronizar(conn, abrigo_id: int, item_id: int):
    """A única conta do pedido aberto: o que foi pedido menos o que está a caminho. Faltando algo, cria ou atualiza o único
    aberto/escalado (o escalado continua escalado). Não faltando (tudo a caminho, nada pedido ou centro inativo), fecha."""
    linha = conn.execute("SELECT pedida FROM abrigo_estoque WHERE abrigo_id=? AND item_id=?", (abrigo_id, item_id)).fetchone()
    aberto = conn.execute(SQL_ABERTO, (abrigo_id, item_id)).fetchone()
    falta = 0
    if linha and linha["pedida"] is not None and not conn.execute(SQL_CENTRO_INATIVO, (abrigo_id,)).fetchone():
        falta = round(linha["pedida"] - conn.execute(SQL_A_CAMINHO, (abrigo_id, item_id)).fetchone()[0], 6)
    if falta > 0 and aberto:
        conn.execute("UPDATE pedidos SET quantidade=? WHERE id=?", (falta, aberto["id"]))
    elif falta > 0:
        conn.execute("INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado) VALUES (?,?,?,'aberto')",
                     (abrigo_id, item_id, falta))
    elif aberto:
        conn.execute("UPDATE pedidos SET estado='fechado', fechado_em=? WHERE id=?", (_agora(), aberto["id"]))


def refazer(conn, abrigo_id: int):
    """Refaz os pedidos abertos do lugar a partir do que ele pediu, quando ele é ativado ou desativado."""
    for (item_id,) in conn.execute("SELECT item_id FROM abrigo_estoque WHERE abrigo_id=?", (abrigo_id,)).fetchall():
        _sincronizar(conn, abrigo_id, item_id)


def _marcar(conn, abrigo_id: int, item_id: int, status: str | None, agora: datetime):
    """O status que o sistema põe, sem a data de quem marca: não é a marca do gestor (`estoque_calculado.marcar`)."""
    conn.execute("UPDATE abrigo_estoque SET status_manual=?, status_manual_em=NULL, atualizado_em=? WHERE abrigo_id=? AND item_id=?",
                 (status, agora.isoformat(), abrigo_id, item_id))


def pedir(conn, abrigo_id: int, item_id: int, quantidade: float, agora: datetime):
    """`quantidade` é tudo o que falta chegar, com o que já vem. Quem pede um item sem conta precisa dele: sem Urgente nem
    Precisa marcado, passa a Precisa. Mudar um pedido que já existe não mexe no status: a ONG saberia se pediu mais que o abrigo."""
    novo = cartoes.um(conn, abrigo_id, item_id, agora)["pedida"] is None
    conn.execute(
        """INSERT INTO abrigo_estoque (abrigo_id, item_id, pedida, atualizado_em) VALUES (?,?,?,?)
           ON CONFLICT(abrigo_id, item_id) DO UPDATE SET pedida=excluded.pedida, nao_usa=0, atualizado_em=excluded.atualizado_em""",
        (abrigo_id, item_id, quantidade, agora.isoformat()))
    c = cartoes.um(conn, abrigo_id, item_id, agora)
    if novo and c["status_calculado"] is None and c["status"] not in cartoes.PRECISA:
        _marcar(conn, abrigo_id, item_id, "precisa", agora)
    _sincronizar(conn, abrigo_id, item_id)


def fechar(conn, abrigo_id: int, item_id: int, agora: datetime):
    """O lugar não quer mais nada além do que já vem. O item só pedido fica sem status: não há mais o que atender."""
    conn.execute("UPDATE abrigo_estoque SET pedida=NULL WHERE abrigo_id=? AND item_id=?", (abrigo_id, item_id))
    if cartoes.um(conn, abrigo_id, item_id, agora)["tipo_item"] == "so_pedido":
        _marcar(conn, abrigo_id, item_id, None, agora)
    _sincronizar(conn, abrigo_id, item_id)


def fechar_se_sobrando(conn, abrigo_id: int, item_id: int, agora: datetime):
    if cartoes.um(conn, abrigo_id, item_id, agora)["status"] == "sobrando":
        fechar(conn, abrigo_id, item_id, agora)


def _somar(conn, abrigo_id: int, item_id: int, quantidade: float, agora: datetime):
    """Fixa a estimativa deste instante e soma (ou tira) a quantidade, sem passar de zero. Não conta como contagem."""
    r = cartoes.linhas(conn, [abrigo_id], item_id)[0]
    antes = cartoes.estimado(r, cartoes.estadias(conn, [abrigo_id])[abrigo_id], agora) or 0
    em = agora.isoformat()
    conn.execute(
        """INSERT INTO abrigo_estoque (abrigo_id, item_id, estoque, estoque_em, atualizado_em) VALUES (?,?,?,?,?)
           ON CONFLICT(abrigo_id, item_id) DO UPDATE SET estoque=excluded.estoque, estoque_em=excluded.estoque_em, nao_usa=0,
           atualizado_em=excluded.atualizado_em""", (abrigo_id, item_id, max(0.0, round(antes + quantidade, 6)), em, em))


def trocar_marca_pela_conta(conn, abrigo_id: int, item_id: int, agora: datetime):
    """O status que veio da cópia ou do sistema vale até haver conta. O que o gestor marcou vale até ele desfazer (P7)."""
    c = cartoes.um(conn, abrigo_id, item_id, agora)
    if c["status_calculado"] and c["status_manual"] and not c["status_manual_em"]:
        _marcar(conn, abrigo_id, item_id, None, agora)


def _sem_falta(c: dict, centro: bool) -> str | None:
    """O status à mão de um item que já não falta. Onde há conta ou ela ainda pode vir, nenhum: um OK gravado aqui esconderia
    depois uma sobra calculada."""
    return "ok" if c["tipo_item"] != "so_pedido" and (centro or c["taxa"] is None) else None


def _receber_no_destino(conn, abrigo_id: int, item_id: int, quantidade: float, centro: bool, agora: datetime):
    """O estoque sobe e o pedido cai no que chegou; o que passa do pedido só sobe o estoque. O item sem conta que foi atendido
    deixa de ser Urgente ou Precisa, menos se foi o gestor que marcou: aí vale até ele desfazer (P7). No centro, que existe
    para redistribuir, vira Sobrando (ADR 0013)."""
    antes = cartoes.um(conn, abrigo_id, item_id, agora)
    so_pedido = antes["tipo_item"] == "so_pedido"
    if not so_pedido:
        _somar(conn, abrigo_id, item_id, quantidade, agora)
    falta = round((antes["pedida"] or 0) - quantidade, 6)
    conn.execute("UPDATE abrigo_estoque SET pedida=? WHERE abrigo_id=? AND item_id=?",
                 (falta if falta > 0 else None, abrigo_id, item_id))
    precisava, marcou = antes["status"] in cartoes.PRECISA, antes["status_manual_em"]
    if centro and not so_pedido and falta <= 0 and (antes["pedida"] or not precisava):
        _marcar(conn, abrigo_id, item_id, "sobrando", agora)
    elif antes["status_calculado"] is None and not marcou and falta <= 0 and (
            antes["pedida"] if precisava else antes["status"] is None):
        _marcar(conn, abrigo_id, item_id, _sem_falta(antes, centro), agora)
    trocar_marca_pela_conta(conn, abrigo_id, item_id, agora)
    _sincronizar(conn, abrigo_id, item_id)


def _devolver_a_origem(conn, pedido_id: int, item_id: int, quantidade: float, agora: datetime):
    """O envio cancelado volta ao estoque da origem. Sem conta, volta como Sobrando, menos se o gestor marcou outro
    status (P7) ou se o abrigo, nesse meio-tempo, contou de novo: ele separou o que tem para si (ADR 0014). Doador: nada volta."""
    origem = conn.execute(SQL_ORIGEM, (pedido_id,)).fetchone()
    if not origem:
        return
    lugar = origem["id"]
    antes = cartoes.um(conn, lugar, item_id, agora)
    _somar(conn, lugar, item_id, quantidade, agora)
    if (cartoes.um(conn, lugar, item_id, agora)["status_calculado"] is None and antes["status"] not in cartoes.PRECISA
            and not antes["status_manual_em"] and (origem["centro"] or not antes["estoque"])):
        _marcar(conn, lugar, item_id, "sobrando", agora)


# ── leitura ───────────────────────────────────────────────────────────
def _comum(r: dict) -> dict:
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


def _lista(conn, pedido: int | None = None, abrigos=None, so_ativos: bool = False) -> list[dict]:
    """Pedidos com abrigo e item; cada filtro vazio não filtra. A prioridade é o status do item agora, se ele falta."""
    achados = [dict(x) for x in conn.execute(SQL_LISTA, {
        "pedido": pedido, "abrigos": None if abrigos is None else json.dumps(list(abrigos)), "so_ativos": int(so_ativos)})]
    cartao = {(lugar, c["id"]): c["status"] for lugar, itens in
              cartoes.por_lugar(conn, {x["abrigo_id"] for x in achados}, cartoes.agora()).items() for c in itens}
    for x in achados:
        status = cartao.get((x["abrigo_id"], x["item_id"]))
        x["prioridade"] = status if status in cartoes.PRECISA else None
    return achados


def _um(conn, pedido_id: int) -> dict:
    return _lista(conn, pedido=pedido_id)[0]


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


def _descontar_da_origem(conn, p: dict, f: FonteAbrigo | FonteCentro, quantidade: float, u: dict, agora: datetime) -> dict:
    """Tira a quantidade do estoque da origem e a devolve: na visão do Regional, do tipo que a fonte diz, outra que não o
    destino, item que é estoque, e só até o que ela pode ceder (`cartoes`)."""
    tipo = f.tipo
    origem, _ = abrigo_do_regional(conn, f.abrigo_id, u) if tipo == "abrigo" else centro_de(conn, f.centro_id, u)
    if tipo == "centro" and not origem["ativo"]:
        raise HTTPException(409, "O centro de origem está inativo")
    if origem["id"] == p["abrigo_id"]:
        raise HTTPException(422, f"A origem precisa ser outro {tipo}")
    antes = cartoes.um(conn, origem["id"], p["item_id"], agora)
    if antes["tipo_item"] == "so_pedido":
        raise HTTPException(422, f"Este item é só pedido: vem de um doador ou órgão, não de outro {tipo}")
    if antes["cede"] < quantidade:
        raise HTTPException(409, f"O {tipo} de origem não tem essa sobra")
    _somar(conn, origem["id"], p["item_id"], -quantidade, agora)
    depois = cartoes.um(conn, origem["id"], p["item_id"], agora)
    if depois["status_calculado"] is None and depois["status"] == "sobrando" and not depois["estoque"]:
        _marcar(conn, origem["id"], p["item_id"], _sem_falta(depois, tipo == "centro"), agora)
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
        origem = _descontar_da_origem(conn, p, d.fonte, d.quantidade, u, cartoes.agora())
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
    _devolver_a_origem(conn, p["id"], p["item_id"], p["quantidade"], cartoes.agora())
    _sincronizar(conn, p["abrigo_id"], p["item_id"])
    # o envio de um pedido escalado guarda quem o escalou: o que reabre volta para a Área também
    conn.execute("""UPDATE pedidos SET estado='escalado', escalado_por=c.escalado_por, escalado_em=c.escalado_em
                    FROM (SELECT escalado_por, escalado_em FROM pedidos WHERE id=? AND escalado_em IS NOT NULL) c
                    WHERE abrigo_id=? AND item_id=? AND estado='aberto'""", (p["id"], p["abrigo_id"], p["item_id"]))
    conn.commit()
    return _para_regional(_um(conn, p["id"]), {a["id"] for a, _ in lugares_visiveis(conn, u["id"])})


def receber(conn, abrigo_id: int, pedido_id: int, u: dict) -> dict:
    """O gestor do destino confirma a chegada: o pedido a caminho vira recebido e o estoque do destino muda.
    Devolve o pedido e o cartão do item como ficou (`item_agora`), lidos na mesma transação."""
    conn.execute("BEGIN IMMEDIATE")
    lugar = lugar_do_gestor(conn, abrigo_id, u)
    p = conn.execute(SQL_PEDIDO, (pedido_id,)).fetchone()
    if not p or p["abrigo_id"] != abrigo_id:
        raise HTTPException(404, NAO_ENCONTRADO)
    cur = conn.execute("UPDATE pedidos SET estado='recebido', recebido_em=? WHERE id=? AND estado='a_caminho'",
                       (_agora(), pedido_id))
    if cur.rowcount != 1:
        raise HTTPException(409, "Só um pedido a caminho pode ser recebido")
    agora = cartoes.agora()
    _receber_no_destino(conn, abrigo_id, p["item_id"], p["quantidade"], bool(lugar["centro"]), agora)
    saida = {"pedido": _para_gestor(_um(conn, pedido_id)), "item_agora": cartoes.um(conn, abrigo_id, p["item_id"], agora, do_gestor=True)}
    conn.commit()
    return saida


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
            return [_para_regional(x, ids) for x in _lista(conn, abrigos=ids, so_ativos=True)]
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
            return [_para_gestor(x) for x in _lista(conn, abrigos=[abrigo_id])]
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
