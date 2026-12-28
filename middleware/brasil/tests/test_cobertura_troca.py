"""A troca para o estoque por cobertura (ADR 0019): a cópia única de `abrigo_itens`, "Pedir" e o que muda no pedido, na
chegada e na origem. Dados fictícios."""
from datetime import timedelta

import pytest

from middleware.brasil import db

from . import test_estoque_calculado as base
from .test_estoque_calculado import AGORA, contar, item, por, sql

c = base.c  # 60 pessoas no abrigo; a água gasta 1.116 L por dia
SEM_TAXA = "Cesta básica"


def pedir(c, nome, quantidade, **k):
    return por(c, nome, "pedido", {"quantidade": quantidade}, **k)


def desistir(c, nome):
    return c.cli.delete(f"/brasil/abrigos/{c.aid}/estoque/{item(c, nome)}/pedido", headers=base.como(c.g))


def cartao(c, nome) -> dict:
    r = c.cli.get(f"/brasil/abrigos/{c.aid}/estoque", headers=base.como(c.g))
    assert r.status_code == 200, r.text
    return next(x for x in r.json() if x["nome"] == nome)


def abertos(c) -> list:
    return sql(c, "SELECT estado, quantidade FROM pedidos ORDER BY id")


def executar(c, comando, *valores):
    conn = db.conectar(c.rotas.CFG)
    conn.execute(comando, valores)
    conn.commit()
    conn.close()


def envio(c, nome, quantidade) -> int:
    """Um envio de doador a caminho, como o Regional deixaria."""
    executar(c, "INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado, fonte_tipo, fonte_nome) "
                "VALUES (?, ?, ?, 'a_caminho', 'doador', 'Doador Fictício')", c.aid, item(c, nome), quantidade)
    return sql(c, "SELECT MAX(id) FROM pedidos")[0][0]


def chegou(c, pid):
    r = c.cli.post(f"/brasil/abrigos/{c.aid}/pedidos/{pid}/receber", headers=base.como(c.g))
    assert r.status_code == 200, r.text
    return r.json()["item_agora"]


# ── cópia única ───────────────────────────────────────────────────────
EM, EM_UTC = "2026-12-20 10:00:00", "2026-12-20T10:00:00+00:00"
COPIA = [  # (item, status, quantidade) → (estoque, contado_em, status_manual, pedida); None = não é copiada
    (("Água", "ok", 500), (500, EM_UTC, None, None)),  # há conta: o OK antigo não esconde uma sobra calculada
    (("Água", "sobrando", 500), (500, EM_UTC, "sobrando", None)),
    ((SEM_TAXA, "ok", 30), (30, EM_UTC, "ok", None)),
    (("Água", "urgente", 300), (None, None, "urgente", 300)),
    (("Água", "precisa", 0), (None, None, "precisa", None)),
    (("Água", "ok", None), (None, None, "ok", None)),
    (("Bombeiros", "precisa", 2), (None, None, "precisa", 2)),
    (("Ferramentas", "precisa", 5), (None, None, "precisa", 5)),
    (("Ferramentas", "ok", 9), None),
    (("Fralda Fictícia", "sobrando", 40), (40, EM_UTC, "sobrando", None)),
]


@pytest.mark.parametrize("antiga,nova", COPIA)
def test_cada_linha_antiga_e_copiada_uma_vez(c, antiga, nova):
    base.novo_item(c, c.g)
    nome, status, quantidade = antiga
    executar(c, "INSERT INTO abrigo_itens (abrigo_id, item_id, status, quantidade, atualizado_em) VALUES (?,?,?,?,?)",
             c.aid, item(c, nome), status, quantidade, EM)
    ler = "SELECT estoque, contado_em, status_manual, pedida FROM abrigo_estoque"
    db._prontos.clear()  # o próximo processo
    assert sql(c, ler) == ([nova] if nova else [])
    executar(c, "UPDATE abrigo_estoque SET status_manual='precisa'")
    db._prontos.clear()  # abrir de novo não desfaz o que mudou depois
    assert [x[2] for x in sql(c, ler)] == (["precisa"] if nova else [])


def test_o_estoque_copiado_de_item_pendente_fica_fora_da_tela(c):
    base.novo_item(c, c.g)
    executar(c, "INSERT INTO abrigo_itens (abrigo_id, item_id, status, quantidade) VALUES (?,?,'ok',40)", c.aid,
             item(c, "Fralda Fictícia"))
    db._prontos.clear()
    d = cartao(c, "Fralda Fictícia")
    assert (d["estoque"], d["status"], d["pendente"]) == (None, "ok", True)


def test_data_ilegivel_ou_linha_orfa_nao_perde_o_estoque_nem_impede_o_app_de_abrir(c):
    conn = db.conectar(c.rotas.CFG)
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.executemany("INSERT INTO abrigo_itens (abrigo_id, item_id, status, quantidade, atualizado_em) VALUES (?,?,'ok',30,'')",
                     [(c.aid, item(c, SEM_TAXA)), (999999, item(c, SEM_TAXA))])
    conn.commit()
    conn.close()
    db._prontos.clear()
    assert sql(c, "SELECT abrigo_id, estoque FROM abrigo_estoque") == [(c.aid, 30)]


# ── pedir ─────────────────────────────────────────────────────────────
def test_pedir_abre_o_pedido_sem_mudar_o_estoque_e_marcar_urgente_nao_pede(c):
    contar(c, "Água", 1500)
    por(c, "Água", "status", {"status": "urgente"})
    assert abertos(c) == []
    d = pedir(c, "Água", 800).json()
    assert (d["estoque"], d["pedida"], d["aberto"], d["vindo"]) == (1500, 800, 800, 0)
    assert abertos(c) == [("aberto", 800)]


def test_o_que_ja_vem_sai_do_aberto_e_da_sugestao(c):
    contar(c, "Água", 1500)
    pedir(c, "Água", 800)
    envio(c, "Água", 300)
    d = pedir(c, "Água", 1000).json()
    assert (d["aberto"], d["vindo"], d["sugestao"]) == (700, 300, 6020)  # faltavam 6.312


def test_item_sem_conta_pedido_passa_a_precisa_mas_urgente_continua(c):
    assert pedir(c, "Bombeiros", 2).json()["status"] == "precisa"
    por(c, "Bombeiros", "status", {"status": "urgente"})
    assert pedir(c, "Bombeiros", 3).json()["status"] == "urgente"


def test_cancelar_o_pedido_fecha_so_o_que_esta_aberto(c):
    pedir(c, "Água", 800)
    pid = envio(c, "Água", 300)
    d = desistir(c, "Água").json()
    assert (d["pedida"], d["aberto"], d["vindo"]) == (None, 0, 300)
    assert abertos(c) == [("fechado", 800), ("a_caminho", 300)]
    assert chegou(c, pid)["estoque"] == 300
    assert desistir(c, "Água").status_code == 200  # de novo, nada muda


@pytest.mark.parametrize("quantidade", [0, -1, None])
def test_pedir_sem_quantidade_e_recusado(c, quantidade):
    assert pedir(c, "Água", quantidade).status_code == 422
    assert abertos(c) == []


def test_so_quem_gere_o_lugar_pede_e_cancela(c):
    outro = c.cli.post("/brasil/dev/usuario/gestor2").json()["id"]
    assert pedir(c, "Água", 10, uid=outro).status_code == 404
    url = f"/brasil/abrigos/{c.aid}/estoque/{item(c, 'Água')}/pedido"
    assert c.cli.delete(url, headers=base.como(outro)).status_code == 404
    assert c.cli.get(f"/brasil/abrigos/{c.aid}/estoque", headers=base.como(outro)).status_code == 404


def test_contagem_que_deixa_sobrando_fecha_o_resto_e_as_outras_nao(c):
    pedir(c, "Água", 800)
    contar(c, "Água", 1500)
    assert abertos(c) == [("aberto", 800)]
    assert contar(c, "Água", 9000).json()["status"] == "sobrando"
    assert abertos(c) == [("fechado", 800)]


def copiar(c, nome, status, quantidade=None):
    """Um item do sistema antigo, trazido pela cópia ao abrir o banco."""
    conn = db.conectar(c.rotas.CFG)
    conn.execute("INSERT INTO abrigo_itens (abrigo_id, item_id, status, quantidade, atualizado_em) VALUES (?,?,?,?,?)",
                 (c.aid, item(c, nome), status, quantidade, "2026-12-01T10:00:00+00:00"))
    conn.commit()
    conn.close()
    db._prontos.clear()


def informar_consumo(c, nome, taxa):
    base.taxas(c, {"itens": [{"item_id": item(c, nome), "taxa": taxa}]})
    return cartao(c, nome)


def test_status_da_copia_vale_ate_a_primeira_contagem_que_permita_calcular(c):
    copiar(c, "Água", "urgente")
    assert (cartao(c, "Água")["status"], cartao(c, "Água")["status_manual_em"]) == ("urgente", None)
    d = contar(c, "Água", 5000).json()
    assert (d["status_manual"], d["status"]) == (None, "ok")


def test_status_da_copia_vale_ate_a_primeira_chegada_que_permita_calcular(c):
    copiar(c, "Água", "urgente", 500)
    d = chegou(c, envio(c, "Água", 200))
    assert (d["status_manual"], d["status"], d["pedida"]) == (None, "urgente", 300)  # 200 L dão para menos de 1 dia
    assert contar(c, "Água", 100000).json()["status"] == "sobrando"
    assert [e for e, _ in abertos(c) if e == "aberto"] == []


def test_status_da_copia_vale_ate_a_primeira_taxa_que_permita_calcular(c):
    copiar(c, "Diesel", "ok", 5000)
    assert cartao(c, "Diesel")["status_manual"] == "ok"
    d = informar_consumo(c, "Diesel", 100)
    assert (d["status_manual"], d["status"]) == (None, "sobrando")


def test_status_marcado_pelo_gestor_vale_ate_ele_desfazer_mesmo_com_contagem_chegada_ou_taxa(c):
    pedir(c, "Água", 300)
    por(c, "Água", "status", {"status": "urgente"})
    d = chegou(c, envio(c, "Água", 300))
    assert (d["status"], d["pedida"]) == ("urgente", None)
    d = contar(c, "Água", 5000).json()
    assert (d["status_calculado"], d["status"]) == ("ok", "urgente") and d["status_manual_em"]
    assert por(c, "Água", "status", {"status": None}).json()["status"] == "ok"

    contar(c, "Diesel", 5000)
    por(c, "Diesel", "status", {"status": "urgente"})
    d = informar_consumo(c, "Diesel", 100)
    assert (d["status_calculado"], d["status"]) == ("sobrando", "urgente")


def test_o_precisa_que_veio_so_de_pedir_nao_e_marca_do_gestor(c):
    assert pedir(c, "Água", 300).json()["status"] == "precisa"
    assert contar(c, "Água", 5000).json()["status"] == "ok"


def test_nao_usamos_fecha_o_pedido_e_pedir_traz_o_item_de_volta(c):
    pedir(c, "Água", 800)
    por(c, "Água", "uso", {"usa": False})
    assert abertos(c) == [("fechado", 800)]
    assert pedir(c, "Água", 100).json()["usa"] is True


# ── chegada ───────────────────────────────────────────────────────────
def test_a_chegada_soma_ao_estimado_e_desconta_o_pedido(c):
    contar(c, "Água", 5000)
    pedir(c, "Água", 500)
    pid = envio(c, "Água", 200)
    c.relogio.agora += timedelta(days=1)
    d = chegou(c, pid)
    assert (d["estoque"], d["pedida"]) == (4084, 300)  # 5.000 − 1.116 + 200
    assert d["contado_em"] == AGORA.isoformat()  # só a contagem zera os 2 dias


def test_se_chegam_os_dois_envios_o_pedido_para_em_zero_e_o_excedente_so_sobe_o_estoque(c):
    contar(c, "Água", 1000)
    pedir(c, "Água", 200)
    primeiro, segundo = envio(c, "Água", 200), envio(c, "Água", 200)
    d = chegou(c, primeiro)
    assert (d["estoque"], d["pedida"], d["aberto"]) == (1200, None, 0)
    d = chegou(c, segundo)
    assert (d["estoque"], d["pedida"], d["aberto"]) == (1400, None, 0)
    assert [e for e, _ in abertos(c) if e in ("aberto", "escalado")] == []


def test_profissional_que_chega_so_diminui_o_pedido(c):
    pedir(c, "Bombeiros", 2)
    d = chegou(c, envio(c, "Bombeiros", 2))
    assert (d["estoque"], d["pedida"], d["status"]) == (None, None, None)


def test_urgencia_aumentada_num_item_com_conta_continua_depois_da_chegada(c):
    contar(c, "Água", 5000)
    por(c, "Água", "status", {"status": "urgente"})
    pedir(c, "Água", 200)
    assert chegou(c, envio(c, "Água", 200))["status"] == "urgente"  # até o gestor desfazer (P7)


# ── o que a origem cede ───────────────────────────────────────────────
@pytest.mark.parametrize("nome,estoque,cede", [
    ("Água", 9000, 1188),  # passa de 7 dias: 9.000 − 7.812
    ("Água", 7000, 0),
    ("Colchões", 100, 28),  # passa de 120% das 60 pessoas
    ("Colchões", 72, 0),
])
def test_o_abrigo_so_cede_o_que_passa_da_propria_reserva(c, nome, estoque, cede):
    assert contar(c, nome, estoque).json()["cede"] == cede


def test_quem_aumentou_a_urgencia_nao_cede(c):
    contar(c, "Água", 9000)
    assert por(c, "Água", "status", {"status": "ok"}).json()["cede"] == 0


def test_item_sem_taxa_so_e_cedido_se_o_gestor_marcou_sobrando(c):
    assert contar(c, SEM_TAXA, 40).json()["cede"] == 0
    assert por(c, SEM_TAXA, "status", {"status": "sobrando"}).json()["cede"] == 40
