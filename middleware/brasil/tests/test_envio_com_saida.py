"""Envio que sai de um abrigo (ADR 0020): "Aguardando saída", "Saiu", "Não vai sair", o prazo e "Chegou" com quantidade.

Pela API, na `cena` do test_pedidos (`a` é a origem, `b` o destino, os dois sem pessoas: status à mão), com o relógio injetado."""
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from middleware.brasil import cartoes, pedidos

from . import test_pedidos
from .test_cancelar_envio import cancelar, cancelamentos
from .test_centros import admin, consultar, executar, fonte_de, novo_centro, saidas
from .test_pedidos import (DOADOR, como, de_abrigo, desfazer, enviar, escalar, estoque, fila, historico, marcar, novo_abrigo,
                           pedido, pedidos_do_regional, receber)

cena = test_pedidos.cena
AGORA = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
DUAS_HORAS, DOZE_HORAS, UM_DIA = timedelta(hours=2), timedelta(hours=12), timedelta(hours=24)
MINUTO = timedelta(minutes=1)


@pytest.fixture
def c(cena, monkeypatch):
    cena.relogio = SimpleNamespace(agora=AGORA)
    monkeypatch.setattr(cartoes, "agora", lambda: cena.relogio.agora)
    return cena


# ── ajudantes ──────────────────────────────────────────────────────────
def mandar(c, quantidade=200, precisa=300, status="urgente", tem=500, fonte=None) -> int:
    """A origem tem `tem` L sobrando, o destino precisa de `precisa`, e o Regional manda `quantidade`. Devolve o id do envio."""
    marcar(c, c.ga, c.a, "agua", "sobrando", tem)
    marcar(c, c.gb, c.b, "agua", status, precisa)
    r = enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], quantidade, fonte or de_abrigo(c.a), sai=False)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def saiu(c, pid, quem=None, aid=None):
    return c.cli.post(f"/brasil/abrigos/{aid or c.a}/saidas/{pid}/saiu", headers=como(quem or c.ga))


def recusar(c, pid, quem=None, aid=None):
    return c.cli.post(f"/brasil/abrigos/{aid or c.a}/saidas/{pid}/recusar", headers=como(quem or c.ga))


def chegou(c, pid, quantidade=None):
    corpo = None if quantidade is None else {"quantidade": quantidade}
    return c.cli.post(f"/brasil/abrigos/{c.b}/pedidos/{pid}/receber", json=corpo, headers=como(c.gb))


def avisos(c, quem=None, aid=None) -> dict:
    r = c.cli.get(f"/brasil/abrigos/{aid or c.a}/avisos", headers=como(quem or c.ga))
    assert r.status_code == 200, r.text
    return r.json()


def litros(c, quem, aid):
    """O estoque de água no lugar, com qualquer status."""
    r = c.cli.get(f"/brasil/abrigos/{aid}/estoque", headers=como(quem))
    return next(x["estoque"] for x in r.json() if x["nome"] == "Água")


def os_dois(c) -> tuple:
    """(água na origem, água no destino); None no destino é "nunca contou nem recebeu"."""
    return litros(c, c.ga, c.a), litros(c, c.gb, c.b)


def do_destino(c, pid) -> dict:
    return next(p for p in historico(c, c.gb, c.b, "agua") if p["id"] == pid)


# ── a tabela de transições (desenho, seção 4): o caminho, os pedidos do destino e o estoque dos dois lados ─────
def _nada(c, pid):
    return None


def _vence(c, pid):
    c.relogio.agora += DUAS_HORAS


def _chegou_mesmo_assim(c, pid):
    _vence(c, pid)
    return chegou(c, pid)


def _saiu_e_chegou(c, pid):
    assert saiu(c, pid).status_code == 200
    return chegou(c, pid)


def _saiu_e_cancelado(c, pid):
    assert saiu(c, pid).status_code == 200
    return cancelar(c, c.reg, pid)


TRANSICOES = [
    pytest.param(_nada, [("aberto", 100), ("aguardando_saida", 200)], (500, None), id="aguardando-saida"),
    pytest.param(saiu, [("a_caminho", 200), ("aberto", 100)], (300, None), id="saiu"),
    pytest.param(lambda c, pid: cancelar(c, c.reg, pid), [("aberto", 300), ("cancelado", 200)], (500, None), id="cancelado-antes-de-sair"),
    pytest.param(_vence, [("aberto", 300), ("cancelado", 200)], (500, None), id="venceu"),
    pytest.param(_chegou_mesmo_assim, [("aberto", 100), ("recebido", 200)], (300, 200), id="chegou-mesmo-assim"),
    pytest.param(chegou, [("aberto", 100), ("recebido", 200)], (300, 200), id="chegou-antes-do-saiu"),
    pytest.param(recusar, [("aberto", 300), ("cancelado", 200)], (500, None), id="nao-vai-sair"),
    pytest.param(_saiu_e_chegou, [("aberto", 100), ("recebido", 200)], (300, 200), id="saiu-e-chegou"),
    pytest.param(_saiu_e_cancelado, [("aberto", 300), ("cancelado", 200)], (500, None), id="cancelado-depois-de-sair"),
]


@pytest.mark.parametrize("passo,fica,estoques", TRANSICOES)
def test_cada_transicao_deixa_os_pedidos_e_o_estoque_dos_dois_lados_como_no_desenho(c, passo, fica, estoques):
    pid = mandar(c)
    r = passo(c, pid)
    assert r is None or r.status_code == 200, r.text
    assert fila(c, c.gb, c.b, "agua") == fica
    assert os_dois(c) == estoques


@pytest.mark.parametrize("tipo", ["centro", "doador"])
def test_centro_e_doador_pulam_o_saiu_e_o_centro_perde_no_envio(c, tipo):
    cid = novo_centro(c, admin(c))
    marcar(c, admin(c), cid, "agua", "sobrando", 500)
    pid = mandar(c, fonte=fonte_de("centro", cid) if tipo == "centro" else DOADOR)
    assert do_destino(c, pid)["estado"] == "a_caminho"
    assert litros(c, admin(c), cid) == (300 if tipo == "centro" else 500)
    c.relogio.agora += UM_DIA  # e nunca vence
    assert do_destino(c, pid)["estado"] == "a_caminho"


# ── a reserva ─────────────────────────────────────────────────────────
def test_o_que_aguarda_saida_fica_reservado_e_nao_e_prometido_duas_vezes(c):
    mandar(c, 200, tem=250)
    aberto = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    r = enviar(c, c.reg, aberto, 100, de_abrigo(c.a), sai=False)
    assert (r.status_code, r.json()["detail"]) == (409, "O abrigo de origem não tem essa sobra")
    assert enviar(c, c.reg, aberto, 50, de_abrigo(c.a), sai=False).status_code == 200


def test_cancelar_solta_a_reserva(c):
    pid = mandar(c, 200, tem=200)
    assert cancelar(c, c.reg, pid).status_code == 200
    assert enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 200, de_abrigo(c.a), sai=False).status_code == 200


def test_o_painel_do_regional_so_oferece_o_que_nao_esta_reservado(c):
    mandar(c, 200)
    painel = c.cli.get("/brasil/regional/painel", headers=como(c.reg)).json()
    origem = next(a for a in painel["abrigos"] if a["id"] == c.a)
    assert [x["quantidade"] for x in origem["sobras"] if x["nome"] == "Água"] == [300]


def test_saiu_com_menos_estoque_do_que_o_envio_para_em_zero(c):
    pid = mandar(c, 200)
    marcar(c, c.ga, c.a, "agua", "ok", 50)
    assert saiu(c, pid).status_code == 200
    assert litros(c, c.ga, c.a) == 0


# ── o prazo ───────────────────────────────────────────────────────────
@pytest.mark.parametrize("status,prazo", [("urgente", DUAS_HORAS), ("precisa", DOZE_HORAS)])
def test_o_prazo_vem_do_status_no_envio_e_nao_muda_depois(c, status, prazo):
    pid = mandar(c, 200, status=status)
    marcar(c, c.gb, c.b, "agua", "precisa" if status == "urgente" else "urgente", 300)
    assert do_destino(c, pid)["prazo"] == (AGORA + prazo).isoformat()
    c.relogio.agora += prazo - MINUTO
    assert do_destino(c, pid)["estado"] == "aguardando_saida"
    c.relogio.agora += MINUTO
    assert do_destino(c, pid)["estado"] == "cancelado"


def test_o_vencimento_guarda_a_hora_do_prazo_e_nao_a_da_leitura(c):
    pid = mandar(c)
    c.relogio.agora += 3 * UM_DIA
    do_destino(c, pid)
    assert consultar(c, "SELECT expirou_em FROM pedido_saidas WHERE pedido_id=?", pid) == [((AGORA + DUAS_HORAS).isoformat(),)]
    assert cancelamentos(c) == []  # ninguém cancelou: não há pessoa nem motivo


LEITURAS = [
    pytest.param("reg", "/brasil/regional/pedidos", id="lista-do-regional"),
    pytest.param("reg", "/brasil/regional/painel", id="painel"),
    pytest.param("reg", "/brasil/regional/relatorio", id="relatorio"),
    pytest.param("gb", "/brasil/abrigos/{b}/estoque", id="estoque-do-destino"),
    pytest.param("gb", "/brasil/abrigos/{b}/pedidos", id="pedidos-do-destino"),
    pytest.param("ga", "/brasil/abrigos/{a}/saidas", id="o-que-saiu"),
    pytest.param("ga", "/brasil/abrigos/{a}/avisos", id="avisos"),
    pytest.param("ong", "/brasil/ong/abrigos", id="ong-abrigos"),
    pytest.param("ong", "/brasil/ong/pedidos", id="ong-pedidos"),
    pytest.param("adm", "/brasil/centros", id="centros"),
]


@pytest.mark.parametrize("quem,rota", LEITURAS)
def test_toda_leitura_de_pedidos_ou_estoque_primeiro_vence_os_atrasados(c, quem, rota):
    pid = mandar(c)
    c.relogio.agora += DUAS_HORAS
    uid = {"ong": c.ids["ong"], "adm": c.ids["admin"]}.get(quem) or getattr(c, quem)
    assert c.cli.get(rota.format(a=c.a, b=c.b), headers=como(uid)).status_code == 200
    assert consultar(c, "SELECT estado FROM pedidos WHERE id=?", pid) == [("cancelado",)]


def test_o_que_reabre_mantem_a_data_do_pedido_original_e_o_escalado(c):
    marcar(c, c.ga, c.a, "agua", "sobrando", 500)
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    aberto = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    executar(c, "UPDATE pedidos SET criado_em='2026-12-20 08:00:00' WHERE id=?", aberto)
    assert escalar(c, c.reg, aberto).status_code == 200
    assert enviar(c, c.reg, aberto, 300, de_abrigo(c.a), sai=False).status_code == 200
    c.relogio.agora += DUAS_HORAS
    reaberto = pedido(c, c.gb, c.b, "agua", "escalado")
    assert (reaberto["quantidade"], reaberto["criado_em"]) == (300, "2026-12-20 08:00:00")


# ── "Chegou mesmo assim" ──────────────────────────────────────────────
@pytest.mark.parametrize("depois_do_prazo,status", [(UM_DIA - MINUTO, 200), (UM_DIA + MINUTO, 409)])
def test_chegou_mesmo_assim_vale_por_24_horas_depois_do_prazo(c, depois_do_prazo, status):
    pid = mandar(c)
    c.relogio.agora += DUAS_HORAS + depois_do_prazo
    assert bool(do_destino(c, pid)["chegou_ate"]) == (status == 200)
    assert chegou(c, pid).status_code == status
    assert os_dois(c) == ((300, 200) if status == 200 else (500, None))


@pytest.mark.parametrize("fim", [lambda c, pid: cancelar(c, c.reg, pid), recusar], ids=["regional-cancelou", "origem-recusou"])
def test_chegou_mesmo_assim_nao_vale_para_o_que_alguem_cancelou(c, fim):
    pid = mandar(c)
    assert fim(c, pid).status_code == 200
    assert do_destino(c, pid)["chegou_ate"] is None
    assert chegou(c, pid).status_code == 409
    assert os_dois(c) == (500, None)


def test_chegando_os_dois_envios_o_pedido_para_em_zero_e_o_excedente_so_sobe_o_estoque(c):
    pid = mandar(c, 300)
    c.relogio.agora += DUAS_HORAS
    outro = enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, DOADOR).json()["id"]
    assert chegou(c, pid).status_code == 200
    assert chegou(c, outro).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("recebido", 300), ("recebido", 300)]
    assert os_dois(c) == (200, 600)


# ── "Chegou" com a quantidade real ────────────────────────────────────
def test_chegou_160_de_200_sobe_160_registra_a_diferenca_e_deixa_40_abertos(c):
    pid = mandar(c, 200, precisa=200)
    saiu(c, pid)
    r = chegou(c, pid, 160)
    assert (r.status_code, r.json()["pedido"]["quantidade"], r.json()["pedido"]["recebida"]) == (200, 200, 160)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 40), ("recebido", 200)]
    assert os_dois(c) == (300, 160)  # a diferença não volta para a origem
    assert consultar(c, "SELECT enviada, recebida, por FROM pedido_recebimentos") == [(200, 160, c.gb)]


def test_nada_chegou_nao_inventa_estoque_e_reabre_tudo(c):
    pid = mandar(c, 200, precisa=200)
    saiu(c, pid)
    assert chegou(c, pid, 0).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 200), ("recebido", 200)]
    assert os_dois(c) == (300, None)


def test_chegou_mais_do_que_foi_enviado(c):
    pid = mandar(c, 200, precisa=200)
    saiu(c, pid)
    assert chegou(c, pid, 250).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("recebido", 200)]
    assert os_dois(c) == (300, 250)


def test_a_origem_perde_o_que_chegou_quando_ninguem_tocou_saiu(c):
    pid = mandar(c, 200)
    assert chegou(c, pid, 160).status_code == 200
    assert os_dois(c) == (340, 160)
    assert [s["quantidade"] for s in saidas(c, c.ga, c.a)] == [160]


def test_a_origem_nunca_perde_mais_do_que_foi_enviado(c):
    """Um número errado no "Chegou" do destino não pode esvaziar o estoque de outro abrigo."""
    pid = mandar(c, 200)
    assert chegou(c, pid, 5000).status_code == 200
    assert os_dois(c) == (300, 5000)
    assert [s["quantidade"] for s in saidas(c, c.ga, c.a)] == [200]


def test_profissional_so_diminui_o_que_foi_pedido(c):
    marcar(c, c.gb, c.b, "bombeiros", "urgente", 5)
    pid = enviar(c, c.reg, pedido(c, c.gb, c.b, "bombeiros", "aberto")["id"], 5, DOADOR).json()["id"]
    assert chegou(c, pid, 3).json()["item_agora"]["pedida"] == 2


@pytest.mark.parametrize("quantidade", [-1, "muito", 2_000_000_000])
def test_quantidade_recebida_invalida_e_recusada(c, quantidade):
    pid = mandar(c)
    assert chegou(c, pid, quantidade).status_code == 422
    assert os_dois(c) == (500, None)


def test_a_diferenca_de_um_pedido_escalado_reabre_escalada_mas_a_chegada_inteira_nao_escala_nada(c):
    marcar(c, c.gb, c.b, "agua", "urgente", 200)
    aberto = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    escalar(c, c.reg, aberto)
    enviar(c, c.reg, aberto, 200, DOADOR)
    marcar(c, c.gb, c.b, "agua", "urgente", 300)  # nasce um aberto de 100, que ninguém escalou
    assert chegou(c, aberto).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 100), ("recebido", 200)]
    pid = enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 100, DOADOR).json()["id"]
    escalar(c, c.reg, pid)  # a caminho não escala
    assert chegou(c, pid, 60).status_code == 200
    assert ("aberto", 40) in fila(c, c.gb, c.b, "agua")


# ── "O que saiu", avisos e recusa ─────────────────────────────────────
def test_o_que_saiu_so_mostra_depois_da_saida_com_a_hora_dela(c):
    pid = mandar(c)
    assert saidas(c, c.ga, c.a) == []
    c.relogio.agora += timedelta(hours=1)
    saiu(c, pid)
    assert [(s["quantidade"], s["enviado_em"]) for s in saidas(c, c.ga, c.a)] == [(200, c.relogio.agora.isoformat())]


def test_avisos_trazem_as_saidas_a_confirmar_sem_dizer_o_destino(c):
    antes = avisos(c)
    pid = mandar(c)
    d = avisos(c)
    assert d["saidas"] == [{"id": pid, "abrigo_id": c.a, "abrigo_nome": d["saidas"][0]["abrigo_nome"], "item_nome": "Água", "unidade": "litros", "quantidade": 200, "urgente": True,
                            "prazo": (AGORA + DUAS_HORAS).isoformat(), "destino": "Outro abrigo da região"}]
    assert d["contar"] == antes["contar"] - 1  # a água foi contada
    assert avisos(c, c.gb, c.b)["saidas"] == []
    assert saiu(c, pid).json() == {**d, "saidas": []}  # a resposta já traz os avisos que ficaram


def test_avisos_juntam_as_saidas_de_todos_os_abrigos_do_gestor_e_de_mais_ninguem(c):
    outro = novo_abrigo(c.cli, c.ga, "poa", "Segundo Abrigo Fictício")
    pid = mandar(c)
    d = avisos(c, aid=outro)
    assert [(s["id"], s["abrigo_id"]) for s in d["saidas"]] == [(pid, c.a)]
    assert d["contar"] == avisos(c)["contar"] + 1  # as contagens são só do abrigo pedido: aqui a água não foi contada
    assert avisos(c, c.gb, c.b)["saidas"] == []
    assert saiu(c, pid, aid=outro).status_code == 404  # a resposta é pelo abrigo de onde sai


def test_avisos_contam_os_itens_com_pedido_sugerido(c):
    from middleware.brasil import db
    conn = db.conectar(c.rotas.CFG)
    conn.executemany("INSERT INTO abrigados (abrigo_id, nome, nome_mae, nome_busca, entrada_em) VALUES (?,'P','M','p',?)",
                     [(c.a, AGORA.isoformat())] * 10)
    conn.commit()
    conn.close()
    marcar(c, c.ga, c.a, "agua", "urgente")
    r = c.cli.put(f"/brasil/abrigos/{c.a}/estoque/{test_pedidos.item(c, 'agua')}/contagem", json={"quantidade": 10}, headers=como(c.ga))
    assert r.json()["sugestao"] > 0
    assert avisos(c)["pedir"] == 1
    c.cli.put(f"/brasil/abrigos/{c.a}/estoque/{test_pedidos.item(c, 'agua')}/pedido", json={"quantidade": r.json()["sugestao"]},
              headers=como(c.ga))
    assert avisos(c)["pedir"] == 0


def test_a_recusa_fica_no_nome_do_gestor_da_origem(c):
    pid = mandar(c)
    assert recusar(c, pid).status_code == 200
    assert cancelamentos(c) == [(pid, "A origem avisou que não vai sair", c.ga, "brasil")]


@pytest.mark.parametrize("acao", [saiu, recusar])
def test_saiu_e_recusar_so_valem_uma_vez_e_so_enquanto_aguarda(c, acao):
    pid = mandar(c)
    assert acao(c, pid).status_code == 200
    antes = os_dois(c), fila(c, c.gb, c.b, "agua")
    assert (saiu(c, pid).status_code, recusar(c, pid).status_code) == (409, 409)
    assert (os_dois(c), fila(c, c.gb, c.b, "agua")) == antes


def test_depois_do_prazo_saiu_e_recusado_e_o_envio_ja_reabriu(c):
    pid = mandar(c)
    c.relogio.agora += DUAS_HORAS
    assert saiu(c, pid).status_code == 409
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300), ("cancelado", 200)]


# ── quem pode ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("acao", [saiu, recusar])
def test_so_o_gestor_da_origem_confirma_ou_recusa(c, acao):
    pid = mandar(c)
    assert acao(c, pid, quem=c.gb).status_code == 404  # abrigo de outro
    assert acao(c, pid, quem=c.gb, aid=c.b).status_code == 404  # o destino não confirma a saída
    for perfil in ("regional", "regional_pendente", "admin", "voluntario", "ong"):
        assert acao(c, pid, quem=c.ids[perfil]).status_code == 403
    assert acao(c, 999999).status_code == 404
    assert do_destino(c, pid)["estado"] == "aguardando_saida"


def test_avisos_so_para_o_gestor_do_abrigo(c):
    rota = f"/brasil/abrigos/{c.a}/avisos"
    assert c.cli.get(rota, headers=como(c.gb)).status_code == 404
    assert c.cli.get(rota, headers=como(c.reg)).status_code == 403
    assert c.cli.get(rota).status_code == 401


def test_o_destino_nao_ve_o_nome_da_origem_e_o_regional_ve_o_prazo(c):
    pid = mandar(c)
    assert do_destino(c, pid)["fonte"] == "Outro abrigo da região"
    no_regional = next(p for p in pedidos_do_regional(c, c.reg) if p["id"] == pid)
    assert (no_regional["estado"], no_regional["prazo"], no_regional["fonte"]) == (
        "aguardando_saida", (AGORA + DUAS_HORAS).isoformat(), "Outro abrigo: Abrigo Origem Fictício")


# ── corridas: só o primeiro toque vale ────────────────────────────────
def ao_mesmo_tempo(*chamadas) -> list[int]:
    largada, status = threading.Barrier(len(chamadas)), []

    def correr(chamar):
        largada.wait()
        status.append(chamar().status_code)
    fios = [threading.Thread(target=correr, args=(x,)) for x in chamadas]
    for f in fios:
        f.start()
    for f in fios:
        f.join()
    return sorted(status)


@pytest.mark.parametrize("rodada", range(3))
def test_dois_regionais_na_mesma_sobra_so_um_reserva(c, rodada):
    test_pedidos.cobrir(c.cli, c.reg2, test_pedidos.POA)
    outro = novo_abrigo(c.cli, c.gb, "poa", "Outro Destino Fictício")
    marcar(c, c.ga, c.a, "agua", "sobrando", 200)
    ids = []
    for aid in (c.b, outro):
        marcar(c, c.gb, aid, "agua", "urgente", 200)
        ids.append(pedido(c, c.gb, aid, "agua", "aberto")["id"])
    # o município dividido: cada Regional vê os dois abrigos
    assert ao_mesmo_tempo(*[lambda q=q, pid=pid: enviar(c, q, pid, 200, de_abrigo(c.a), sai=False)
                            for q, pid in zip((c.reg, c.reg2), ids)]) == [200, 409]


@pytest.mark.parametrize("rodada", range(3))
def test_saiu_contra_recusar_e_contra_cancelar_so_um_vale(c, rodada):
    pid = mandar(c)
    status = ao_mesmo_tempo(lambda: saiu(c, pid), lambda: recusar(c, pid))
    assert status == [200, 409]
    assert os_dois(c)[0] in (300, 500)


@pytest.mark.parametrize("rodada", range(3))
def test_chegou_contra_cancelar_so_um_vale_e_o_estoque_fica_de_um_lado_so(c, rodada):
    pid = mandar(c)
    assert ao_mesmo_tempo(lambda: chegou(c, pid), lambda: cancelar(c, c.reg, pid)) == [200, 409]
    assert os_dois(c) in ((300, 200), (500, None))


@pytest.mark.parametrize("rodada", range(3))
def test_duas_leituras_ao_mesmo_tempo_vencem_uma_vez_so(c, rodada):
    mandar(c)
    c.relogio.agora += DUAS_HORAS
    ler = lambda: c.cli.get("/brasil/regional/pedidos", headers=como(c.reg))  # noqa: E731 -- a mesma chamada, duas vezes
    assert ao_mesmo_tempo(ler, ler) == [200, 200]
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300), ("cancelado", 200)]


# ── o guarda: fora de pedidos.py, o estado vem de `vista_pedidos` ─────
# o relatório soma pelo índice de `pedidos`, e lá o que aguarda saída conta como a caminho; a semente só apaga
LEEM_A_TABELA = {"pedidos.py", "relatorios.py", "db.py", "semear_teste.py"}


def test_so_os_modulos_conferidos_leem_a_tabela_pedidos_sem_a_vista():
    pasta = Path(pedidos.__file__).parent
    leem = {f.name for f in pasta.glob("*.py") if re.search(r"\b(?:FROM|JOIN)\s+pedidos\b", f.read_text(encoding="utf-8"))}
    assert leem == LEEM_A_TABELA


def test_desfazer_a_marca_no_destino_depois_de_receber(c):
    pid = mandar(c, 300)
    saiu(c, pid)
    assert receber(c, c.gb, c.b, pid).status_code == 200
    desfazer(c, c.gb, c.b, "agua")
    assert estoque(c, c.gb, c.b)["Água"] == (None, 300)


@pytest.mark.parametrize("confirma", [saiu, chegou])
def test_a_saida_nao_desfaz_o_nao_usamos_da_origem(cena, confirma):
    c = cena
    pid = mandar(c)
    agua = next(x["id"] for x in c.cli.get(f"/brasil/abrigos/{c.a}/estoque", headers=como(c.ga)).json() if x["nome"] == "Água")
    r = c.cli.put(f"/brasil/abrigos/{c.a}/estoque/{agua}/uso", json={"usa": False}, headers=como(c.ga))
    assert r.status_code == 200, r.text
    assert confirma(c, pid).status_code == 200
    item = next(x for x in c.cli.get(f"/brasil/abrigos/{c.a}/estoque", headers=como(c.ga)).json() if x["id"] == agua)
    assert (item["usa"], item["estoque"]) == (False, 300)


def test_cancelar_depois_do_saiu_devolve_o_que_foi_enviado(cena):
    """O que saiu existia, mesmo que a recontagem dissesse menos: volta inteiro (ADR 0020)."""
    c = cena
    pid = mandar(c)
    agua = next(x["id"] for x in c.cli.get(f"/brasil/abrigos/{c.a}/estoque", headers=como(c.ga)).json() if x["nome"] == "Água")
    r = c.cli.put(f"/brasil/abrigos/{c.a}/estoque/{agua}/contagem", json={"quantidade": 50}, headers=como(c.ga))
    assert r.status_code == 200, r.text
    assert saiu(c, pid).status_code == 200 and litros(c, c.ga, c.a) == 0
    r = c.cli.post(f"/brasil/regional/pedidos/{pid}/cancelar", json={"motivo": "Caminhão voltou"}, headers=como(c.reg))
    assert r.status_code == 200 and litros(c, c.ga, c.a) == 200
