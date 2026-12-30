"""O item como a tela mostra (ADR 0019): estoque estimado, status, sugestão e pedido, lidos num lugar só.

Só leitura. A conta é de `necessidade`; quem grava é `pedidos` e `estoque_calculado`. Pedidos, painel do Regional, relatório
e ONG leem daqui, então o mesmo item tem o mesmo status em toda parte. A ONG só pode mostrar o status, nunca o resto.
"""
import json
import math
from datetime import datetime, timedelta, timezone

from .abrigados import _em_utc
from .necessidade import GRAVIDADE, Estadia, Regra, calcular, consumo_dia, estimar, excedente, pior, um_decimal

MARGEM_PADRAO = 0.2
PRECISA = ("urgente", "precisa")
VALIDADE_DA_CONTAGEM = timedelta(days=2)
COM_EXTRA = {"saude", "gestante"}

# cada item como cada lugar o vê: a última taxa do abrigo, senão a de fábrica, e o que está aberto ou vindo. `usados`: só
# os que o lugar usa. `quem`: o pendente só aparece para quem o criou ou no lugar que já o tem; sem `quem`, aparece sempre
SQL_CARTOES = """
SELECT l.id AS lugar_id, l.centro, l.ativo AS lugar_ativo, i.id, i.nome, i.nome_busca, i.grupo, i.unidade,
    t.tipo, t.base, t.situacao, t.fonte,
    COALESCE(x.taxa, t.taxa) AS taxa, CASE WHEN x.taxa IS NULL THEN t.extra_saude ELSE x.extra_saude END AS extra_saude,
    t.taxa AS taxa_padrao, t.extra_saude AS extra_padrao, COALESCE(m.margem, :padrao) AS margem,
    e.estoque, e.estoque_em, e.contado_em, e.status_manual, e.status_manual_em, e.pedida,
    COALESCE(e.nao_usa, 0) AS nao_usa, x.taxa IS NOT NULL AS taxa_propria, m.margem IS NOT NULL AS margem_propria,
    COALESCE(p.aberto, 0) AS aberto, COALESCE(p.vindo, 0) AS vindo, COALESCE(s.reservado, 0) AS reservado
FROM vista_lugares l CROSS JOIN itens i JOIN itens_tipo t ON t.item_id = i.id
LEFT JOIN abrigo_estoque e ON e.abrigo_id = l.id AND e.item_id = i.id
LEFT JOIN (SELECT * FROM abrigo_taxas WHERE id IN (SELECT MAX(id) FROM abrigo_taxas GROUP BY abrigo_id, item_id)) x
    ON x.abrigo_id = l.id AND x.item_id = i.id
LEFT JOIN (SELECT * FROM abrigo_margem WHERE id IN (SELECT MAX(id) FROM abrigo_margem GROUP BY abrigo_id)) m ON m.abrigo_id = l.id
LEFT JOIN (SELECT abrigo_id, item_id, SUM(CASE WHEN estado IN ('aberto','escalado') THEN quantidade ELSE 0 END) AS aberto,
        SUM(CASE WHEN estado IN ('aguardando_saida','a_caminho') THEN quantidade ELSE 0 END) AS vindo
    FROM vista_pedidos WHERE estado IN ('aberto','escalado','aguardando_saida','a_caminho') GROUP BY abrigo_id, item_id) p
    ON p.abrigo_id = l.id AND p.item_id = i.id
LEFT JOIN (SELECT fonte_abrigo_id, item_id, SUM(quantidade) AS reservado FROM vista_pedidos WHERE estado = 'aguardando_saida'
    GROUP BY fonte_abrigo_id, item_id) s ON s.fonte_abrigo_id = l.id AND s.item_id = i.id
WHERE l.id IN (SELECT value FROM json_each(:lugares)) AND (:item IS NULL OR i.id = :item)
AND (:usados = 0 OR e.nao_usa = 0)
AND (t.situacao = 'aprovado' OR (t.situacao = 'pendente' AND (:quem IS NULL OR e.item_id IS NOT NULL OR i.criado_por = :quem)))
ORDER BY i.nome_busca"""
SQL_ESTADIAS = ("SELECT abrigo_id, entrada_em, saida_em, necessidades FROM abrigados "
                "WHERE abrigo_id IN (SELECT value FROM json_each(?))")


def agora() -> datetime:
    return datetime.now(timezone.utc)


def linhas(conn, lugares, item_id: int | None = None, quem: int | None = None, usados: bool = False) -> list:
    return conn.execute(SQL_CARTOES, {"lugares": json.dumps(list(lugares)), "item": item_id, "quem": quem,
                                      "usados": int(usados), "padrao": MARGEM_PADRAO}).fetchall()


def estadias(conn, lugares) -> dict[int, list[Estadia]]:
    por_lugar: dict[int, list[Estadia]] = {lugar: [] for lugar in lugares}
    for lugar, entrada, saida, necessidades in conn.execute(SQL_ESTADIAS, (json.dumps(list(por_lugar)),)):
        por_lugar[lugar].append(Estadia(_em_utc(entrada), _em_utc(saida) if saida else None,
                                        bool(COM_EXTRA & set(json.loads(necessidades or "[]")))))
    return por_lugar


def _regra(r) -> Regra:
    return Regra(r["tipo"], r["base"], r["taxa"], r["extra_saude"], r["margem"])


def estimado(r, pessoas: list[Estadia], em: datetime) -> float | None:
    if r["estoque"] is None:
        return None
    return estimar(_regra(r), r["estoque"], _em_utc(r["estoque_em"]), em, pessoas)


def _falta_para_calcular(r, presentes: int) -> str | None:
    """Por que o item está com status à mão; None quando há conta, ou quando ele nunca terá (só pedido, centro)."""
    if r["tipo"] == "so_pedido" or r["centro"]:
        return None
    if r["taxa"] is None:
        return "sem_consumo" if r["base"] == "abrigo" else "sem_taxa"
    if r["estoque"] is None:
        return "nunca_contado"
    return "sem_pessoas" if r["base"] == "pessoa" and not presentes else None


def _cede(r, regra: Regra, estoque: float | None, conta, status: str | None) -> float:
    """Quanto o lugar pode mandar a outro: o centro, tudo; o abrigo, o que passa da própria reserva (P6). Sem conta, só o
    que o gestor marcou Sobrando (P5). Quem marcou algo pior que Sobrando quer ficar com o que tem. O que já aguarda a saída
    está prometido (ADR 0020)."""
    if estoque is None:
        return 0
    if r["centro"]:
        return estoque
    if status != "sobrando":
        return 0
    return max(0, (excedente(regra, estoque, conta) if conta else estoque) - r["reservado"])


def cartao(r, pessoas: list[Estadia], em: datetime, do_gestor: bool = False) -> dict:
    """O estoque de item só pedido (o pendente que já tinha um) fica guardado, fora daqui. `do_gestor`: leva também quantas
    pessoas entram na conta, inclusive com saúde ou gestante; só as rotas do próprio lugar pedem isso."""
    regra, so_pedido = _regra(r), r["tipo"] == "so_pedido"
    la = [e for e in pessoas if e.entrada <= em and (e.saida is None or e.saida > em)]
    com_extra = sum(e.extra for e in la)
    estoque = None if so_pedido else estimado(r, pessoas, em)
    conta = calcular(regra, estoque, len(la), com_extra, r["vindo"])
    por_dia = consumo_dia(regra, len(la), com_extra)
    usa = not r["nao_usa"]
    status = pior(conta and conta.status, r["status_manual"])
    na_conta = {"pessoas": len(la), "pessoas_extra": com_extra} if do_gestor else {}
    return {
        "id": r["id"], "nome": r["nome"], "nome_busca": r["nome_busca"], "grupo": r["grupo"], "unidade": r["unidade"],
        "tipo_item": r["tipo"], "base": r["base"], "pendente": r["situacao"] == "pendente", "usa": usa,
        "estoque": None if estoque is None else round(estoque, 1),
        "estimado": estoque is not None and estoque != r["estoque"],  # algo já foi descontado
        "contado_em": None if so_pedido else r["contado_em"],
        "precisa_contar": usa and not so_pedido and (
            r["contado_em"] is None or em - _em_utc(r["contado_em"]) > VALIDADE_DA_CONTAGEM),
        "falta_para_calcular": _falta_para_calcular(r, len(la)),
        "status": status, "status_calculado": conta and conta.status,
        "status_manual": r["status_manual"], "status_manual_em": r["status_manual_em"],
        "dias": None if conta is None or conta.dias is None else um_decimal(conta.dias),
        "parte": None if conta is None else conta.parte,
        "consumo_dia": None if por_dia is None else round(por_dia, 1),
        "alvo": None if conta is None else round(conta.alvo, 1), "sugestao": None if conta is None else conta.sugestao,
        "pedida": r["pedida"], "aberto": r["aberto"], "vindo": r["vindo"],
        "cede": um_decimal(_cede(r, regra, estoque, conta, status)),
        "taxa": r["taxa"], "extra_saude": r["extra_saude"], "margem": r["margem"], "fonte": r["fonte"],
        "taxa_propria": bool(r["taxa_propria"]), **na_conta,
    }


def cobertura(c: dict) -> str | None:
    """Quanto dura ou quanto cobre, por escrito, para o Regional; None sem conta. Onde o consumo muda com a saúde das pessoas
    vão só dias inteiros, até 7: com o decimal e a quantidade pedida dá para calcular quantas têm problema de saúde."""
    if c["parte"] is not None:
        return f"{math.floor(round(c['parte'] * 100, 6))}%"
    if c["dias"] is None:
        return None
    if not c["extra_saude"]:
        return f"{c['dias']:g} {'dia' if c['dias'] < 2 else 'dias'}".replace(".", ",")
    if c["status_calculado"] == "sobrando":
        return "mais de 7 dias"
    dias = math.floor(c["dias"])
    return "menos de 1 dia" if not dias else f"{dias} {'dia' if dias == 1 else 'dias'}"


def pior_status(itens: list[dict]) -> str | None:
    """O status do lugar no mapa: o do pior item; None quando nenhum tem status."""
    return min((c["status"] for c in itens if c["status"]), key=GRAVIDADE.index, default=None)


def por_lugar(conn, lugares, em: datetime, usados: bool = True, quem: int | None = None,
              do_gestor: bool = False) -> dict[int, list[dict]]:
    """Os cartões de cada lugar, por nome; `usados` deixa só os itens que ele já contou, marcou ou pediu."""
    saida: dict[int, list[dict]] = {lugar: [] for lugar in lugares}
    pessoas = estadias(conn, saida)
    for r in linhas(conn, saida, quem=quem, usados=usados):
        saida[r["lugar_id"]].append(cartao(r, pessoas[r["lugar_id"]], em, do_gestor))
    return saida


def um(conn, lugar_id: int, item_id: int, em: datetime, do_gestor: bool = False) -> dict:
    """O cartão de um item que existe, neste lugar."""
    return cartao(linhas(conn, [lugar_id], item_id)[0], estadias(conn, [lugar_id])[lugar_id], em, do_gestor)
