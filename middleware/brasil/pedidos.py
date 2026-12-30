"""Pedidos do abrigo, do aberto ao recebido (ADR 0012, 0019, 0020).

O gestor pede uma quantidade (`abrigo_estoque.pedida`: o que falta chegar). O que fica aberto é sempre isso menos o que já
está a caminho (`_sincronizar`, a única conta). O Regional escolhe a fonte (sobra de outro abrigo, centro ou doador), escala
ou manda; o destino confirma a chegada, com a quantidade que chegou. O estoque muda sozinho: o destino ganha ao receber, o
doador não conta, o centro perde ao enviar e o abrigo de origem, quando o gestor dele confirma "Saiu". Até lá o envio
aguarda saída e a quantidade fica só reservada; sem resposta no prazo, ele se cancela sozinho (`em_dia`, na leitura
seguinte). Um envio cancelado devolve à origem o que ela perdeu, e o pedido reabre (ADR 0014). O pedido só diminui
sozinho, nunca fica negativo. O centro de distribuição (ADR 0013) pede e manda como um abrigo, com duas diferenças: o que
chega entra como Sobrando, e o inativo não manda nem abre pedido.

A leitura do item é de `cartoes`; quem conta e marca é `estoque_calculado`, que chama este módulo, nunca o contrário.
Só um pedido aberto ou escalado por (abrigo, item): a regra mora aqui, não num índice do banco (ADR 0012), então toda
gravação abre BEGIN IMMEDIATE antes da primeira leitura e confere e grava na mesma transação. Os ajudantes não dão
commit; quem abre a transação fecha.
"""
import json
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from . import cartoes, db
from .abrigos import PAPEL, SQL_CENTRO_INATIVO, abrigo_do_gestor
from .acesso import GEREM_CENTROS, Acesso
from .cobertura import abrigo_do_regional, centro_de, lugar_do_gestor, lugar_do_regional, lugares_visiveis
from .config import Config
from .necessidade import pior

ABERTOS = ("aberto", "escalado")  # estados do pedido que ainda esperam envio
EM_CURSO = ("aguardando_saida", "a_caminho")
# o que o Regional e o gestor do destino veem de um pedido; cada visão junta a fonte do seu jeito (ADR 0011, Q13)
CAMPOS = ("id", "abrigo_id", "abrigo_nome", "item_id", "item_nome", "unidade", "so_necessidade", "prioridade",
          "quantidade", "estado", "criado_em", "enviado_em", "escalado_em", "recebido_em", "fechado_em",
          "prazo", "chegou_ate", "recebida")
ROTULOS = {"doador": "Doador", "centro": "Centro de distribuição"}
NAO_ENCONTRADO = "Pedido não encontrado"
OUTRO_ABRIGO = "Outro abrigo da região"  # a outra ponta de um envio, sem nome (Q14)
LIMITE_SAIDAS = 50
PRAZO_URGENTE, PRAZO = timedelta(hours=2), timedelta(hours=12)  # para a origem confirmar "Saiu"
CHEGOU_MESMO_ASSIM = timedelta(hours=24)  # depois do prazo
CONTESTACAO_VISIVEL = timedelta(hours=48)  # quanto tempo a resposta fica nos avisos de quem contestou
MOTIVO_RECUSA = "A origem avisou que não vai sair"

SQL_PEDIDO = ("SELECT id, abrigo_id, item_id, quantidade, estado, fonte_abrigo_id, criado_em, escalado_por, escalado_em, "
              "saida_expirou_em FROM vista_pedidos WHERE id=?")
SQL_VENCIDOS = (
    "SELECT p.id, p.abrigo_id, p.item_id, p.criado_em, p.escalado_por, p.escalado_em, s.prazo FROM pedido_saidas s "
    "JOIN pedidos p ON p.id = s.pedido_id WHERE s.saiu_em IS NULL AND s.expirou_em IS NULL AND s.prazo <= ? AND p.estado = 'a_caminho'"
)
SQL_ABERTO = "SELECT id FROM pedidos WHERE abrigo_id=? AND item_id=? AND estado IN ('aberto','escalado')"
# na tabela, o que aguarda saída também é 'a_caminho': os dois contam como o que já vem
SQL_A_CAMINHO = "SELECT COALESCE(SUM(quantidade), 0) FROM pedidos WHERE abrigo_id=? AND item_id=? AND estado='a_caminho'"
SQL_ORIGEM = "SELECT p.fonte_abrigo_id AS id, l.centro FROM pedidos p JOIN vista_lugares l ON l.id = p.fonte_abrigo_id WHERE p.id=?"
SQL_LISTA = (
    "SELECT p.id, p.abrigo_id, a.nome AS abrigo_nome, p.item_id, i.nome AS item_nome, i.unidade, "
    "t.tipo = 'so_pedido' AS so_necessidade, p.quantidade, p.estado, "
    "p.fonte_tipo, p.fonte_abrigo_id, (SELECT o.nome FROM vista_lugares o WHERE o.id = p.fonte_abrigo_id) AS fonte_abrigo_nome, "
    "p.fonte_nome, p.criado_em, p.enviado_em, "
    "p.escalado_em, p.recebido_em, p.fechado_em, p.saida_prazo, p.saida_expirou_em, r.recebida "
    "FROM vista_pedidos p LEFT JOIN pedido_recebimentos r ON r.pedido_id = p.id JOIN vista_lugares a ON a.id = p.abrigo_id JOIN itens i ON i.id = p.item_id "
    "JOIN itens_tipo t ON t.item_id = p.item_id "
    "WHERE (:pedido IS NULL OR p.id = :pedido) AND (:abrigos IS NULL OR p.abrigo_id IN (SELECT value FROM json_each(:abrigos))) "
    "AND (:so_ativos = 0 OR p.estado IN ('aberto','escalado','aguardando_saida','a_caminho')) ORDER BY p.id"
)
# o que chegou sem ninguém confirmar "Saiu" (tem prazo e não tem saída) tirou da origem o que chegou, na hora em que chegou
SQL_SAIDAS = (
    "SELECT i.nome AS item_nome, i.unidade, CASE WHEN p.saida_prazo IS NOT NULL AND p.saiu_em IS NULL "
    "THEN MIN(r.recebida, p.quantidade) ELSE p.quantidade END + COALESCE(c.extra, 0) AS quantidade, CASE WHEN p.saida_prazo IS NULL THEN p.enviado_em "
    "ELSE COALESCE(p.saiu_em, p.recebido_em) END AS saiu FROM vista_pedidos p JOIN itens i ON i.id = p.item_id "
    "LEFT JOIN pedido_recebimentos r ON r.pedido_id = p.id "
    "LEFT JOIN pedido_contestacoes c ON c.pedido_id = p.id AND c.aceita = 1 "
    "WHERE p.fonte_abrigo_id=? AND p.estado IN ('a_caminho','recebido') ORDER BY saiu DESC, p.id DESC LIMIT ?"
)
# de todos os abrigos de quem gere este: o prazo é curto, e a tela mostra um abrigo por vez
SQL_A_CONFIRMAR = (
    "SELECT p.id, a.id AS abrigo_id, a.nome AS abrigo_nome, i.nome AS item_nome, i.unidade, p.quantidade, "
    "p.saida_urgente AS urgente, p.saida_prazo AS prazo "
    "FROM vista_abrigos a JOIN vista_pedidos p ON p.fonte_abrigo_id = a.id JOIN itens i ON i.id = p.item_id "
    "WHERE a.gestor_id = (SELECT gestor_id FROM vista_abrigos WHERE id=?) AND p.estado = 'aguardando_saida' ORDER BY p.saida_prazo, p.id"
)

SQL_CONTESTADOS = ("SELECT c.pedido_id, c.extra, c.motivo, c.em, c.por FROM pedido_contestacoes c JOIN pedidos p ON p.id = c.pedido_id "
                   "WHERE c.aceita IS NULL AND p.abrigo_id IN (SELECT value FROM json_each(?)) ORDER BY c.em, c.pedido_id")
# o que este lugar contestou: o que espera resposta e o que foi decidido há pouco
SQL_CONTESTACOES_DO_LUGAR = (
    "SELECT i.nome AS item_nome, i.unidade, c.extra, c.aceita FROM pedido_contestacoes c JOIN pedidos p ON p.id = c.pedido_id "
    "JOIN itens i ON i.id = p.item_id WHERE p.abrigo_id=? AND (c.aceita IS NULL OR c.decidido_em > ?) ORDER BY c.em, c.pedido_id"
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

    @field_validator("nome")
    @classmethod
    def _sem_espacos_a_mais(cls, nome):
        if not nome.split():
            raise ValueError("Informe o nome do doador")
        return " ".join(nome.split())


class Envio(BaseModel):
    quantidade: float = Field(gt=0, le=1_000_000_000, allow_inf_nan=False)
    fonte: Annotated[FonteAbrigo | FonteCentro | FonteDoador, Field(discriminator="tipo")]


class Envios(BaseModel):
    envios: list[Envio] = Field(min_length=1, max_length=10)


class Cancelamento(BaseModel):
    motivo: str = Field(max_length=5000)  # o limite de verdade vale depois de juntar os espaços


class Chegada(BaseModel):
    quantidade: float | None = Field(None, ge=0, le=1_000_000_000, allow_inf_nan=False)  # ausente: chegou o que foi enviado
    motivo: str = Field("", max_length=5000)  # só quando chegou mais do que o enviado


class Decisao(BaseModel):
    aceita: bool


def _motivo(texto: str) -> str:
    motivo = " ".join(texto.split())
    if not 3 <= len(motivo) <= 500:
        raise HTTPException(422, "Escreva o motivo, com 3 a 500 caracteres")
    return motivo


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


def _reabrir(conn, p):
    """O que um envio não entregou volta a ser pedido, com a data do pedido original. O envio de um pedido escalado guarda
    quem o escalou: o que reabre volta para a Área também."""
    _sincronizar(conn, p["abrigo_id"], p["item_id"])
    conn.execute("UPDATE pedidos SET criado_em=MIN(criado_em, ?) WHERE abrigo_id=? AND item_id=? AND estado IN ('aberto','escalado')",
                 (p["criado_em"], p["abrigo_id"], p["item_id"]))
    if p["escalado_em"]:
        conn.execute("UPDATE pedidos SET estado='escalado', escalado_por=?, escalado_em=? WHERE abrigo_id=? AND item_id=? "
                     "AND estado='aberto'", (p["escalado_por"], p["escalado_em"], p["abrigo_id"], p["item_id"]))


def _comecar(conn) -> datetime:
    """Abre a transação de um movimento e cancela os envios que passaram do prazo sem "Saiu", com a hora do prazo. Devolve
    a hora que vale para o movimento inteiro."""
    conn.execute("BEGIN IMMEDIATE")
    agora = cartoes.agora()
    for p in conn.execute(SQL_VENCIDOS, (agora.isoformat(),)).fetchall():
        conn.execute("UPDATE pedidos SET estado='cancelado' WHERE id=?", (p["id"],))
        conn.execute("UPDATE pedido_saidas SET expirou_em=prazo WHERE pedido_id=?", (p["id"],))
        _reabrir(conn, p)
    return agora


def em_dia(cfg: Config):
    """Dependência das rotas que leem ou gravam pedidos ou estoque: vence antes os atrasados. Nada roda em segundo plano,
    e para quem olha é igual a um relógio."""
    def vencer() -> None:
        conn = db.conectar(cfg)
        try:
            if conn.execute(SQL_VENCIDOS, (_agora(),)).fetchone():
                _comecar(conn)
                conn.commit()
        finally:
            conn.close()
    return vencer


def refazer(conn, abrigo_id: int):
    """Refaz os pedidos abertos do lugar a partir do que ele pediu, quando ele é ativado ou desativado."""
    for (item_id,) in conn.execute("SELECT item_id FROM abrigo_estoque WHERE abrigo_id=?", (abrigo_id,)).fetchall():
        _sincronizar(conn, abrigo_id, item_id)


def juntar_item(conn, sai: int, fica: int, fator: float, agora: datetime):
    """Passa para `fica` o estoque, a marca e os pedidos do item `sai` em todos os lugares, somando com o que já havia (ADR
    0022). `fator`: quantas unidades de `fica` há em uma de `sai`. O pedido aberto fecha no item antigo e abre no outro, com a
    data e a escalada dele; o que está em curso, venceu e ainda pode chegar, ou tem contestação sem resposta muda de item. O que já terminou não muda."""
    abertos = conn.execute("SELECT abrigo_id, criado_em, escalado_por, escalado_em FROM pedidos WHERE item_id=? "
                           "AND estado IN ('aberto','escalado')", (sai,)).fetchall()
    conn.execute("UPDATE pedidos SET estado='fechado', fechado_em=? WHERE item_id=? AND estado IN ('aberto','escalado')",
                 (agora.isoformat(), sai))
    em_curso = conn.execute(
        "SELECT p.id, p.abrigo_id FROM pedidos p LEFT JOIN pedido_saidas s ON s.pedido_id = p.id WHERE p.item_id=? "
        "AND (p.estado = 'a_caminho' OR (p.estado = 'cancelado' AND s.expirou_em >= ?) "
        "OR p.id IN (SELECT pedido_id FROM pedido_contestacoes WHERE aceita IS NULL))",
        (sai, (agora - CHEGOU_MESMO_ASSIM).isoformat())).fetchall()
    conn.executemany("UPDATE pedidos SET item_id=?, quantidade=quantidade*? WHERE id=?", [(fica, fator, p["id"]) for p in em_curso])
    # destes, só o contestado já foi recebido
    conn.executemany("UPDATE pedido_recebimentos SET enviada=enviada*?, recebida=recebida*? WHERE pedido_id=?",
                     [(fator, fator, p["id"]) for p in em_curso])
    conn.executemany("UPDATE pedido_contestacoes SET extra=extra*? WHERE pedido_id=?", [(fator, p["id"]) for p in em_curso])
    # quem não tem nada a passar fica como está, até com o outro item em "Não usamos"
    usam = conn.execute("SELECT abrigo_id, estoque, status_manual, status_manual_em, pedida FROM abrigo_estoque WHERE item_id=? "
                        "AND nao_usa=0 AND (pedida > 0 OR estoque > 0 OR status_manual IN ('urgente','precisa'))", (sai,)).fetchall()
    for x in usam:
        lugar, antes = x["abrigo_id"], cartoes.um(conn, x["abrigo_id"], fica, agora)
        conn.execute(
            """INSERT INTO abrigo_estoque (abrigo_id, item_id, pedida, atualizado_em) VALUES (?,?,?,?)
               ON CONFLICT(abrigo_id, item_id) DO UPDATE SET pedida=excluded.pedida, nao_usa=0, atualizado_em=excluded.atualizado_em""",
            (lugar, fica, (antes["pedida"] or 0) + (x["pedida"] or 0) * fator or None, agora.isoformat()))
        if x["estoque"] and antes["tipo_item"] != "so_pedido":
            _somar(conn, lugar, fica, x["estoque"] * fator, agora)
        trocar_marca_pela_conta(conn, lugar, fica, agora)
        # a marca do gestor passa com a data dela; a do sistema, só onde não há conta, para nunca apagar a do gestor (P7)
        c, marca = cartoes.um(conn, lugar, fica, agora), x["status_manual"]
        if (marca in cartoes.PRECISA and (x["status_manual_em"] or c["status_calculado"] is None)
                and pior(marca, c["status_manual"]) == marca and not (marca == c["status_manual"] and c["status_manual_em"])):
            conn.execute("UPDATE abrigo_estoque SET status_manual=?, status_manual_em=? WHERE abrigo_id=? AND item_id=?",
                         (marca, x["status_manual_em"], lugar, fica))
    # sem isto, `refazer` abriria de novo o pedido do item juntado
    conn.execute("UPDATE abrigo_estoque SET pedida=NULL, status_manual=NULL, status_manual_em=NULL WHERE item_id=?", (sai,))
    for lugar in {x["abrigo_id"] for x in (*usam, *em_curso)}:
        _sincronizar(conn, lugar, fica)
    for p in abertos:
        _reabrir(conn, {**dict(p), "item_id": fica})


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
    """Fixa a estimativa deste instante e soma (ou tira) a quantidade, sem passar de zero. Não conta como contagem. O que
    chega volta a ser usado; o que sai não mexe em "Não usamos"."""
    r = cartoes.linhas(conn, [abrigo_id], item_id)[0]
    antes = cartoes.estimado(r, cartoes.estadias(conn, [abrigo_id])[abrigo_id], agora) or 0
    em = agora.isoformat()
    conn.execute(
        """INSERT INTO abrigo_estoque (abrigo_id, item_id, estoque, estoque_em, atualizado_em) VALUES (?,?,?,?,?)
           ON CONFLICT(abrigo_id, item_id) DO UPDATE SET estoque=excluded.estoque, estoque_em=excluded.estoque_em,
           nao_usa=CASE WHEN ? > 0 THEN 0 ELSE nao_usa END, atualizado_em=excluded.atualizado_em""",
        (abrigo_id, item_id, max(0.0, round(antes + quantidade, 6)), em, em, quantidade))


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
    """O estoque sobe e o pedido cai no que chegou (nada chegou, nada muda); o que passa do pedido só sobe o estoque.
    O item sem conta que foi atendido
    deixa de ser Urgente ou Precisa, menos se foi o gestor que marcou: aí vale até ele desfazer (P7). No centro, que existe
    para redistribuir, vira Sobrando (ADR 0013)."""
    if not quantidade:
        return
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


def _ate_quando_chega(p) -> datetime | None:
    """Até quando vale "Chegou mesmo assim": só no envio que venceu, nunca no que alguém cancelou."""
    if p["estado"] != "cancelado" or not p["saida_expirou_em"]:
        return None
    return datetime.fromisoformat(p["saida_expirou_em"]) + CHEGOU_MESMO_ASSIM


def _lista(conn, pedido: int | None = None, abrigos=None, so_ativos: bool = False) -> list[dict]:
    """Pedidos com abrigo e item; cada filtro vazio não filtra. A prioridade é o status do item agora, se ele falta."""
    agora = cartoes.agora()
    achados = [dict(x) for x in conn.execute(SQL_LISTA, {
        "pedido": pedido, "abrigos": None if abrigos is None else json.dumps(list(abrigos)), "so_ativos": int(so_ativos)})]
    cartao = {(lugar, c["id"]): c["status"] for lugar, itens in
              cartoes.por_lugar(conn, {x["abrigo_id"] for x in achados}, agora).items() for c in itens}
    for x in achados:
        status = cartao.get((x["abrigo_id"], x["item_id"]))
        x["prioridade"] = status if status in cartoes.PRECISA else None
        x["prazo"] = x["saida_prazo"] if x["estado"] == "aguardando_saida" else None
        limite = _ate_quando_chega(x)
        x["chegou_ate"] = limite.isoformat() if limite and agora < limite else None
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


def _origem(conn, p: dict, f: FonteAbrigo | FonteCentro, quantidade: float, u: dict, agora: datetime) -> dict:
    """A origem do envio: na visão do Regional, do tipo que a fonte diz, outra que não o destino, item que é estoque, e só
    até o que ela pode ceder, sem o que já aguarda saída (`cartoes`)."""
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
    return origem


def _tirar_da_origem(conn, pedido_id: int, item_id: int, quantidade: float, agora: datetime):
    """O estoque da origem cai, sem passar de zero. Zerado, o Sobrando à mão deixa de valer. Doador: nada muda."""
    origem = conn.execute(SQL_ORIGEM, (pedido_id,)).fetchone()
    if not origem or not quantidade:
        return
    _somar(conn, origem["id"], item_id, -quantidade, agora)
    depois = cartoes.um(conn, origem["id"], item_id, agora)
    if depois["status_calculado"] is None and depois["status"] == "sobrando" and not depois["estoque"]:
        _marcar(conn, origem["id"], item_id, _sem_falta(depois, bool(origem["centro"])), agora)


def _cancelar_envio(conn, p: dict, motivo: str, u: dict, agora: datetime):
    """Cancela o envio com o motivo e quem cancelou, e o que ele não entregou reabre. A origem só recebe de volta o que já
    tinha perdido: o que aguardava saída apenas solta a reserva."""
    conn.execute("UPDATE pedidos SET estado='cancelado' WHERE id=?", (p["id"],))
    conn.execute("INSERT INTO pedido_cancelamentos (pedido_id, motivo, cancelado_por, cancelado_em) VALUES (?,?,?,?)",
                 (p["id"], motivo, u["id"], agora.isoformat()))
    if p["estado"] == "a_caminho":
        _devolver_a_origem(conn, p["id"], p["item_id"], p["quantidade"], agora)
    _reabrir(conn, p)


# ── movimentos (as rotas e a semente de teste chamam estas; cada uma abre a transação e dá o commit) ──
def enviar(conn, pedido_id: int, envios: list[Envio], u: dict) -> list[dict]:
    """Manda o pedido aberto ou escalado, em um ou mais envios: valem todos ou nenhum. O que completa o pedido leva o próprio
    pedido a caminho; cada um dos outros é um pedido novo a caminho, e o resto continua aberto (ou escalado). De um abrigo,
    o envio aguarda o "Saiu" da origem, com prazo pelo status do item neste momento. Conferência e gravação na mesma
    transação: dois Regionais mandando ao mesmo tempo não passam do que está aberto."""
    agora = _comecar(conn)
    p = _pedido_do_regional(conn, pedido_id, u)
    if p["estado"] not in ABERTOS:
        raise HTTPException(409, "Este pedido não está aberto")
    if round(sum(d.quantidade for d in envios), 6) > p["quantidade"]:
        raise HTTPException(409, "Mais do que o pedido aberto")
    urgente = cartoes.um(conn, p["abrigo_id"], p["item_id"], agora)["status"] == "urgente"
    resto, enviados = p["quantidade"], {}  # id do envio -> id da origem
    for d in envios:
        if not resto:  # a soma arredondada passou, mas o anterior já completou o pedido
            raise HTTPException(409, "Mais do que o pedido aberto")
        resto = round(resto - d.quantidade, 6)
        if isinstance(d.fonte, FonteDoador):
            fonte = ("doador", None, d.fonte.nome)
        else:
            origem = _origem(conn, p, d.fonte, d.quantidade, u, agora)  # já sem o que os envios anteriores levaram dela
            fonte = (d.fonte.tipo, origem["id"], origem["nome"] if d.fonte.tipo == "centro" else None)
        if not resto:
            conn.execute("""UPDATE pedidos SET quantidade=?, estado='a_caminho', fonte_tipo=?, fonte_abrigo_id=?, fonte_nome=?,
                            enviado_por=?, enviado_em=? WHERE id=?""", (d.quantidade, *fonte, u["id"], agora.isoformat(), p["id"]))
            enviado = p["id"]
        else:
            enviado = conn.execute(
                """INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado, fonte_tipo, fonte_abrigo_id,
                   fonte_nome, enviado_por, enviado_em, escalado_por, escalado_em, criado_em)
                   SELECT abrigo_id, item_id, ?, 'a_caminho', ?, ?, ?, ?, ?, escalado_por, escalado_em, criado_em FROM pedidos WHERE id=?""",
                (d.quantidade, *fonte, u["id"], agora.isoformat(), p["id"])).lastrowid
        if d.fonte.tipo == "abrigo":
            conn.execute("INSERT INTO pedido_saidas (pedido_id, urgente, prazo) VALUES (?,?,?)",
                         (enviado, int(urgente), (agora + (PRAZO_URGENTE if urgente else PRAZO)).isoformat()))
        else:
            _tirar_da_origem(conn, enviado, p["item_id"], d.quantidade, agora)
        enviados[enviado] = fonte[1]
    _sincronizar(conn, p["abrigo_id"], p["item_id"])
    conn.commit()
    return [_para_regional(_um(conn, x), {origem}) for x, origem in enviados.items()]  # as origens já passaram pela visão


def escalar(conn, pedido_id: int, u: dict) -> dict:
    """Manda o pedido aberto para a Área (a tela da Área vem na fatia 3). Continua atendível pelo Regional."""
    agora = _comecar(conn)
    p = _pedido_do_regional(conn, pedido_id, u)
    cur = conn.execute("UPDATE pedidos SET estado='escalado', escalado_por=?, escalado_em=? "
                       "WHERE id=? AND estado='aberto'", (u["id"], agora.isoformat(), p["id"]))
    if cur.rowcount != 1:
        raise HTTPException(409, "Só um pedido aberto pode ser escalado")
    conn.commit()
    return _para_regional(_um(conn, p["id"]), set())  # só um aberto escala, e o aberto não tem origem


def cancelar(conn, pedido_id: int, d: Cancelamento, u: dict) -> dict:
    """Cancela um envio aguardando saída ou a caminho, com motivo. Receber e cancelar ao mesmo tempo: a transação deixa valer
    só o primeiro."""
    motivo = _motivo(d.motivo)
    agora = _comecar(conn)
    p = _pedido_do_regional(conn, pedido_id, u)
    if p["estado"] not in EM_CURSO:
        raise HTTPException(409, "Só um envio a caminho pode ser cancelado")
    _cancelar_envio(conn, p, motivo, u, agora)
    conn.commit()
    return _para_regional(_um(conn, p["id"]), {a["id"] for a, _ in lugares_visiveis(conn, u["id"])})


def _a_confirmar(conn, abrigo_id: int, pedido_id: int, u: dict) -> dict:
    """O envio que sai deste abrigo, do gestor da origem, enquanto aguarda a saída."""
    abrigo_do_gestor(conn, abrigo_id, u)
    p = conn.execute(SQL_PEDIDO, (pedido_id,)).fetchone()
    if not p or p["fonte_abrigo_id"] != abrigo_id:
        raise HTTPException(404, NAO_ENCONTRADO)
    if p["estado"] != "aguardando_saida":
        raise HTTPException(409, "Este envio não espera mais a sua resposta")
    return dict(p)


def saiu(conn, abrigo_id: int, pedido_id: int, u: dict) -> dict:
    """O gestor da origem confirma a saída: só agora o estoque dela cai. Devolve os avisos que ficaram."""
    agora = _comecar(conn)
    p = _a_confirmar(conn, abrigo_id, pedido_id, u)
    conn.execute("UPDATE pedido_saidas SET saiu_em=?, saiu_por=? WHERE pedido_id=?", (agora.isoformat(), u["id"], p["id"]))
    _tirar_da_origem(conn, p["id"], p["item_id"], p["quantidade"], agora)
    conn.commit()
    return avisos(conn, abrigo_id)


def recusar(conn, abrigo_id: int, pedido_id: int, u: dict) -> dict:
    """ "Não vai sair": o gestor da origem cancela, sem esperar o prazo. Devolve os avisos que ficaram."""
    agora = _comecar(conn)
    _cancelar_envio(conn, _a_confirmar(conn, abrigo_id, pedido_id, u), MOTIVO_RECUSA, u, agora)
    conn.commit()
    return avisos(conn, abrigo_id)


def avisos(conn, abrigo_id: int) -> dict:
    """O que espera uma ação do gestor: as saídas a confirmar em todos os abrigos dele (destino sem nome, Q14) e
    quantos itens contar e pedir neste. E as contestações deste, com a resposta do Regional."""
    itens = cartoes.por_lugar(conn, [abrigo_id], cartoes.agora(), usados=False)[abrigo_id]
    return {"saidas": [{**dict(x), "urgente": bool(x["urgente"]), "destino": OUTRO_ABRIGO}
                       for x in conn.execute(SQL_A_CONFIRMAR, (abrigo_id,))],
            "contestacoes": [{**dict(x), "aceita": None if x["aceita"] is None else bool(x["aceita"])} for x in conn.execute(
                SQL_CONTESTACOES_DO_LUGAR, (abrigo_id, (cartoes.agora() - CONTESTACAO_VISIVEL).isoformat()))],
            "contar": sum(c["precisa_contar"] for c in itens),
            "pedir": sum((c["sugestao"] or 0) > c["aberto"] for c in itens if c["usa"])}


def receber(conn, abrigo_id: int, pedido_id: int, u: dict, quantidade: float | None = None, motivo: str = "") -> dict:
    """O gestor do destino confirma a chegada, com a quantidade real (sem ela, a enviada): o estoque do destino sobe e a
    diferença reabre. Sem o "Saiu" da origem, ou até 24 horas depois do prazo dela, vale pelos dois passos: a origem perde o
    que chegou. O que passa do enviado não muda estoque nenhum: vira uma contestação, com motivo, para um Regional decidir
    (ADR 0026). Devolve o pedido e o cartão do item como ficou (`item_agora`), lidos na mesma
    transação."""
    agora = _comecar(conn)
    lugar = lugar_do_gestor(conn, abrigo_id, u)
    p = conn.execute(SQL_PEDIDO, (pedido_id,)).fetchone()
    if not p or p["abrigo_id"] != abrigo_id:
        raise HTTPException(404, NAO_ENCONTRADO)
    limite = _ate_quando_chega(p)
    if limite and agora >= limite:
        raise HTTPException(409, "Passou o prazo para confirmar esta chegada. Conte o estoque de novo.")
    if p["estado"] not in EM_CURSO and not limite:
        raise HTTPException(409, "Este envio já foi recebido ou cancelado.")
    recebida = p["quantidade"] if quantidade is None else min(quantidade, p["quantidade"])
    extra = round((quantidade or 0) - p["quantidade"], 6)
    if extra > 0:
        conn.execute("INSERT INTO pedido_contestacoes (pedido_id, extra, motivo, por, em) VALUES (?,?,?,?,?)",
                     (pedido_id, extra, _motivo(motivo), u["id"], agora.isoformat()))
    conn.execute("UPDATE pedidos SET estado='recebido', recebido_em=? WHERE id=?", (agora.isoformat(), pedido_id))
    conn.execute("INSERT INTO pedido_recebimentos (pedido_id, enviada, recebida, por, em) VALUES (?,?,?,?,?)",
                 (pedido_id, p["quantidade"], recebida, u["id"], agora.isoformat()))
    if p["estado"] != "a_caminho":
        _tirar_da_origem(conn, pedido_id, p["item_id"], recebida, agora)
    _receber_no_destino(conn, abrigo_id, p["item_id"], recebida, bool(lugar["centro"]), agora)
    if recebida < p["quantidade"]:
        _reabrir(conn, p)
    saida = {"pedido": _para_gestor(_um(conn, pedido_id)), "item_agora": cartoes.um(conn, abrigo_id, p["item_id"], agora, do_gestor=True)}
    conn.commit()
    return saida


def contestacoes(conn, u: dict) -> list[dict]:
    """As chegadas maiores que o envio que esperam resposta, nos lugares que este Regional vê, da mais antiga à mais nova."""
    ids = {a["id"] for a, _ in lugares_visiveis(conn, u["id"])}
    return [{**_para_regional(_um(conn, x["pedido_id"]), ids), "extra": x["extra"], "motivo": x["motivo"], "contestado_em": x["em"],
             "propria": x["por"] == u["id"]}
            for x in conn.execute(SQL_CONTESTADOS, (json.dumps(list(ids)),)).fetchall()]


def decidir(conn, pedido_id: int, aceita: bool, u: dict) -> list[dict]:
    """O Regional aceita ou recusa o que chegou a mais. Aceito: o destino ganha e a origem perde, sem passar de zero. Quem
    contou o item depois de a carga chegar (ou sair) já tem o número certo, e nada muda para ele. Ninguém
    aceita a própria contestação, só recusa. Devolve as que ficaram."""
    agora = _comecar(conn)
    p = _pedido_do_regional(conn, pedido_id, u)
    x = conn.execute("SELECT c.extra, c.em, c.por, c.aceita, CASE WHEN p.saida_prazo IS NULL THEN p.enviado_em "
                     "ELSE COALESCE(p.saiu_em, p.recebido_em) END AS saiu FROM pedido_contestacoes c "
                     "JOIN vista_pedidos p ON p.id = c.pedido_id WHERE c.pedido_id=?", (pedido_id,)).fetchone()
    if not x:
        raise HTTPException(404, NAO_ENCONTRADO)
    if x["aceita"] is not None:
        raise HTTPException(409, "Outra pessoa já respondeu a esta contestação")
    if aceita and x["por"] == u["id"]:  # no centro, quem recebe é um Regional
        raise HTTPException(403, "Foi você quem registrou esta chegada, então não pode aceitar. Ela espera outro Regional ou o Gestor de Área")
    conn.execute("UPDATE pedido_contestacoes SET aceita=?, decidido_por=?, decidido_em=? WHERE pedido_id=?",
                 (int(aceita), u["id"], agora.isoformat(), pedido_id))
    if aceita:
        def contou_depois(lugar: int, em: str) -> bool:
            return (cartoes.um(conn, lugar, p["item_id"], agora)["contado_em"] or "") > em
        if p["fonte_abrigo_id"] and not contou_depois(p["fonte_abrigo_id"], x["saiu"]):
            _tirar_da_origem(conn, pedido_id, p["item_id"], x["extra"], agora)
        if not contou_depois(p["abrigo_id"], x["em"]):
            centro = conn.execute("SELECT centro FROM vista_lugares WHERE id=?", (p["abrigo_id"],)).fetchone()["centro"]
            _receber_no_destino(conn, p["abrigo_id"], p["item_id"], x["extra"], bool(centro), agora)
    conn.commit()
    return contestacoes(conn, u)


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    regional = acesso.regional_confirmado()
    gestor = acesso.exige_confirmado(PAPEL, *GEREM_CENTROS)
    so_gestor = acesso.exige(PAPEL)  # a saída e os avisos são do abrigo: o centro pula o "Saiu"

    @r.get("/regional/pedidos")
    def pedidos_do_regional(u: dict = Depends(regional)):
        """Pedidos abertos, escalados, aguardando saída e a caminho dos abrigos e centros que este Regional vê."""
        conn = db.conectar(cfg)
        try:
            ids = {a["id"] for a, _ in lugares_visiveis(conn, u["id"])}
            return [_para_regional(x, ids) for x in _lista(conn, abrigos=ids, so_ativos=True)]
        finally:
            conn.close()

    @r.get("/regional/envios")
    def envios_do_regional(u: dict = Depends(regional)):
        """O que aguarda saída ou está a caminho dos abrigos e centros que este Regional vê, com o prazo da saída."""
        return [p for p in pedidos_do_regional(u) if p["estado"] in EM_CURSO]

    @r.post("/regional/pedidos/{pedido_id}/enviar")
    def rota_enviar(pedido_id: int, d: Envios, u: dict = Depends(regional)):
        conn = db.conectar(cfg)
        try:
            return enviar(conn, pedido_id, d.envios, u)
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

    @r.get("/regional/contestacoes")
    def rota_contestacoes(u: dict = Depends(regional)):
        conn = db.conectar(cfg)
        try:
            return contestacoes(conn, u)
        finally:
            conn.close()

    @r.post("/regional/pedidos/{pedido_id}/contestacao")
    def rota_decidir(pedido_id: int, d: Decisao, u: dict = Depends(regional)):
        conn = db.conectar(cfg)
        try:
            return decidir(conn, pedido_id, d.aceita, u)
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
            return [{"item_nome": x["item_nome"], "unidade": x["unidade"], "quantidade": x["quantidade"], "enviado_em": x["saiu"],
                     "destino": OUTRO_ABRIGO} for x in conn.execute(SQL_SAIDAS, (abrigo_id, LIMITE_SAIDAS)) if x["quantidade"]]
        finally:
            conn.close()

    @r.get("/abrigos/{abrigo_id}/avisos")
    def rota_avisos(abrigo_id: int, u: dict = Depends(so_gestor)):
        conn = db.conectar(cfg)
        try:
            abrigo_do_gestor(conn, abrigo_id, u)
            return avisos(conn, abrigo_id)
        finally:
            conn.close()

    @r.post("/abrigos/{abrigo_id}/saidas/{pedido_id}/saiu")
    def rota_saiu(abrigo_id: int, pedido_id: int, u: dict = Depends(so_gestor)):
        conn = db.conectar(cfg)
        try:
            return saiu(conn, abrigo_id, pedido_id, u)
        finally:
            conn.close()

    @r.post("/abrigos/{abrigo_id}/saidas/{pedido_id}/recusar")
    def rota_recusar(abrigo_id: int, pedido_id: int, u: dict = Depends(so_gestor)):
        conn = db.conectar(cfg)
        try:
            return recusar(conn, abrigo_id, pedido_id, u)
        finally:
            conn.close()

    @r.post("/abrigos/{abrigo_id}/pedidos/{pedido_id}/receber")
    def rota_receber(abrigo_id: int, pedido_id: int, d: Chegada | None = None, u: dict = Depends(gestor)):
        conn = db.conectar(cfg)
        try:
            return receber(conn, abrigo_id, pedido_id, u, *((d.quantidade, d.motivo) if d else ()))
        finally:
            conn.close()

    return r
