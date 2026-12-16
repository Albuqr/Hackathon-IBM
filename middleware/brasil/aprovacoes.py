"""Aprovações de abrigo sensível (ADR 0011, "Abrigo sensível só com aprovação").

Pela API, único módulo que lê ou grava `abrigo_aprovacoes` e o registro `abrigo_aprovacoes_log` (a semente de teste
apaga as linhas dos abrigos de teste, e o merge as copia): quais aprovações valem, aprovar, revogar, conferir a
mudança de endereço e o que a edição do abrigo e a troca de cobertura fazem com elas. Quem vê o quê com as aprovações
válidas fica em cobertura.py (`visao`).
Só biblioteca padrão: abrigos.py importa este módulo no topo, e cobertura.py importa abrigos.py.
Os ajudantes não dão commit; quem abre a transação fecha.
"""
import json
from datetime import datetime, timezone

# a aprovação vale para o abrigo ainda sensível e no município em que foi dada
_SQL_APROVACOES = (
    "SELECT ap.regional_id, ap.abrigo_id FROM abrigo_aprovacoes ap "
    "JOIN vista_abrigos a ON a.id = ap.abrigo_id AND a.sensivel = 1 AND a.municipio_ibge = ap.municipio_ibge"
)
# a mudança de endereço mais recente depois da aprovação e da última conferência do par (Q9, Q10): o admin vê e
# decide se revoga ou mantém
_SQL_ENDERECO_ALTERADO = (
    "SELECT ap.regional_id, ap.abrigo_id, MAX(l.em) FROM abrigo_aprovacoes ap "
    "JOIN abrigo_aprovacoes_log l ON l.regional_id = ap.regional_id AND l.abrigo_id = ap.abrigo_id "
    "AND l.acao = 'endereco_alterado' AND l.em > ap.aprovado_em "
    "AND l.em > COALESCE((SELECT MAX(c.em) FROM abrigo_aprovacoes_log c WHERE c.regional_id = ap.regional_id "
    "AND c.abrigo_id = ap.abrigo_id AND c.acao = 'endereco_conferido'), '') "
    "GROUP BY ap.regional_id, ap.abrigo_id"
)


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def aprovacoes(conn) -> set[tuple[int, int]]:
    """(Regional, abrigo) de cada aprovação que vale: o abrigo continua sensível e no município em que foi aprovado."""
    return {tuple(x) for x in conn.execute(_SQL_APROVACOES)}


def enderecos_alterados(conn) -> dict[tuple[int, int], str]:
    """(Regional, abrigo) → quando o endereço ou o ponto mudou pela última vez depois da aprovação e da última
    conferência do admin (Q9, Q10)."""
    return {(rid, aid): em for rid, aid, em in conn.execute(_SQL_ENDERECO_ALTERADO)}


def _registrar(conn, regional_id: int, abrigo_id: int, acao: str, por: int, em: str):
    conn.execute("INSERT INTO abrigo_aprovacoes_log (regional_id, abrigo_id, acao, por, em) VALUES (?,?,?,?,?)",
                 (regional_id, abrigo_id, acao, por, em))


def aprovar(conn, regional_id: int, abrigo_id: int, municipio_ibge: int, por: int):
    """Aprova o par Regional + abrigo sensível no município atual do abrigo. Aprovar de novo não muda quem aprovou
    nem grava outra linha no registro."""
    agora = _agora()
    novo = conn.execute("""INSERT INTO abrigo_aprovacoes
                           (regional_id, abrigo_id, municipio_ibge, aprovado_por, aprovado_em)
                           VALUES (?,?,?,?,?) ON CONFLICT(regional_id, abrigo_id) DO NOTHING""",
                        (regional_id, abrigo_id, municipio_ibge, por, agora)).rowcount
    if novo:
        _registrar(conn, regional_id, abrigo_id, "aprovou", por, agora)


def conferir(conn, regional_id: int, abrigo_id: int, por: int) -> bool:
    """O admin conferiu a mudança de endereço e mantém a aprovação ("Manter aprovação", Q10): grava
    "endereco_conferido", e o alerta some até a próxima mudança. Sem aprovação que valha para o par (a mesma regra de
    `aprovacoes`) → False, sem gravar."""
    if (regional_id, abrigo_id) not in aprovacoes(conn):
        return False
    _registrar(conn, regional_id, abrigo_id, "endereco_conferido", por, _agora())
    return True


def revogar(conn, pares: list[tuple[int, int]], por: int) -> int:
    """Apaga as aprovações (Regional, abrigo) e grava "revogou" para cada uma que existia. Devolve quantas apagou."""
    agora = _agora()
    apagadas = 0
    for regional_id, abrigo_id in pares:
        if conn.execute("DELETE FROM abrigo_aprovacoes WHERE regional_id=? AND abrigo_id=?",
                        (regional_id, abrigo_id)).rowcount:
            _registrar(conn, regional_id, abrigo_id, "revogou", por, agora)
            apagadas += 1
    return apagadas


def revogar_municipios(conn, regional_id: int, municipios: list[int], por: int) -> int:
    """Revoga as aprovações do Regional para os abrigos aprovados nesses municípios (pelo município guardado na
    aprovação, sensível ou não hoje), com registro. Lista vazia não faz nada. Devolve quantas revogou."""
    if not municipios:
        return 0
    pares = conn.execute("SELECT regional_id, abrigo_id FROM abrigo_aprovacoes WHERE regional_id=? "
                         "AND municipio_ibge IN (SELECT value FROM json_each(?)) ORDER BY abrigo_id",
                         (regional_id, json.dumps(list(municipios))))
    return revogar(conn, [tuple(x) for x in pares], por)


def abrigo_editado(conn, antes: dict, depois: dict, por: int):
    """Chamado pela edição do abrigo (abrigos.py), na mesma transação. A aprovação vale para o abrigo sensível no
    município em que foi dada: deixou de ser sensível ou mudou de município, as aprovações dele são revogadas (remarcar
    ou voltar pede aprovação nova). Endereço ou ponto mudou no mesmo município: a aprovação fica e o registro ganha um
    "endereco_alterado" por Regional aprovado, para o admin ver e poder revogar (Q9)."""
    if not antes["sensivel"]:
        return  # não era sensível: não há aprovação dele
    pares = [tuple(x) for x in conn.execute("SELECT regional_id, abrigo_id FROM abrigo_aprovacoes WHERE abrigo_id=?",
                                            (antes["id"],))]
    if not depois["sensivel"] or depois["municipio_ibge"] != antes["municipio_ibge"]:
        revogar(conn, pares, por)
    elif any(antes[k] != depois[k] for k in ("endereco", "lat", "lon")):
        agora = _agora()
        for regional_id, abrigo_id in pares:
            _registrar(conn, regional_id, abrigo_id, "endereco_alterado", por, agora)
