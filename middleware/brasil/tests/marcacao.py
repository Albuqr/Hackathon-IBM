"""O gesto antigo "marcar status com quantidade" feito pelas rotas do estoque por cobertura (ADR 0019), para os testes que só
precisam de um lugar pedindo, tendo ou cedendo um item."""
from middleware.brasil import db
from middleware.brasil.config import carregar

PRECISA = ("urgente", "precisa")


def item_id(nome_busca: str) -> int:
    """O id do item cujo nome, sem acento, é `nome_busca`."""
    conn = db.conectar(carregar())
    try:
        return conn.execute("SELECT id FROM itens WHERE nome_busca=?", (nome_busca,)).fetchone()[0]
    finally:
        conn.close()


def marcar(cli, headers, aid, item_id, status, quantidade=None):
    """Urgente/Precisa com quantidade pede; OK/Sobrando com quantidade conta e desiste do pedido. O status vai junto."""
    url = f"/brasil/abrigos/{aid}/estoque/{item_id}"
    if status not in PRECISA or quantidade is None:
        passos = [("DELETE", "pedido", None)]
        if quantidade is not None:
            passos.append(("PUT", "contagem", {"quantidade": quantidade}))
    else:
        passos = [("PUT", "pedido", {"quantidade": quantidade})]
    for metodo, acao, corpo in [*passos, ("PUT", "status", {"status": status})]:
        r = cli.request(metodo, f"{url}/{acao}", json=corpo, headers=headers)
        assert r.status_code == 200, (acao, r.text)


def desfazer(cli, headers, aid, item_id):
    """O gestor desfaz a própria marca: ela não sai sozinha, nem quando chega tudo o que faltava (P7)."""
    r = cli.put(f"/brasil/abrigos/{aid}/estoque/{item_id}/status", json={"status": None}, headers=headers)
    assert r.status_code == 200, r.text


def resumido(c: dict) -> tuple:
    """(status, quantidade): o que falta chegar em Urgente/Precisa; senão, o que há."""
    return c["status"], c["pedida"] if c["status"] in PRECISA else c["estoque"]


def em_uso(cartoes: list[dict]) -> dict:
    """{nome: (status, quantidade)} dos itens que o lugar contou, marcou ou pediu."""
    return {c["nome"]: resumido(c) for c in cartoes if c["usa"] and (c["status"] or c["pedida"] or c["estoque"] is not None)}
