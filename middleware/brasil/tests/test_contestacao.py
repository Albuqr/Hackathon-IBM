"""Chegou mais do que o enviado (ADR 0026): só o enviado entra, e o que passa espera a decisão de um Regional. Pela API, na
`cena` do test_pedidos com o relógio injetado."""
from datetime import timedelta

import pytest

from . import test_envio_com_saida, test_pedidos
from .test_centros import admin, consultar, de_centro, novo_centro
from .test_envio_com_saida import MINUTO, avisos, chegou, litros, mandar, os_dois, saiu, saidas
from .test_itens_novos import criar, juntar, pedir
from .test_pedidos import DOADOR, POA, cobrir, como, de_abrigo, enviar, fila, item, marcar, pedido

cena, c = test_pedidos.cena, test_envio_com_saida.c
MOTIVO = "Vieram duas caixas a mais"


def contestados(c, uid=None) -> list[dict]:
    r = c.cli.get("/brasil/regional/contestacoes", headers=como(uid or c.reg))
    assert r.status_code == 200, r.text
    return r.json()


def decidir(c, pid, aceita, uid=None):
    return c.cli.post(f"/brasil/regional/pedidos/{pid}/contestacao", json={"aceita": aceita}, headers=como(uid or c.reg))


def contar(c, uid, aid, quantidade):
    r = c.cli.put(f"/brasil/abrigos/{aid}/estoque/{item(c, 'agua')}/contagem", json={"quantidade": quantidade}, headers=como(uid))
    assert r.status_code == 200, r.text


def test_so_o_enviado_entra_e_o_que_passa_espera_o_regional(c):
    pid = mandar(c, 200)
    assert chegou(c, pid, 5000, MOTIVO).status_code == 200  # sem o "Saiu": um número errado não esvazia a origem
    assert os_dois(c) == (300, 200)
    [x] = contestados(c)
    assert (x["id"], x["quantidade"], x["extra"], x["motivo"], x["abrigo_id"]) == (pid, 200, 4800, MOTIVO, c.b)
    assert avisos(c, c.gb, c.b)["contestacoes"] == [{"item_nome": "Água", "unidade": "litros", "extra": 4800, "aceita": None}]


@pytest.mark.parametrize("motivo", [None, "  ", "ab"])
def test_sem_motivo_nada_e_gravado(c, motivo):
    pid = mandar(c, 200)
    assert chegou(c, pid, 250, motivo).status_code == 422
    assert (os_dois(c), contestados(c)) == ((500, None), [])
    assert chegou(c, pid, 200).status_code == 200  # o que foi enviado não pede motivo


@pytest.mark.parametrize("com_saiu", [True, False])
def test_aceita_soma_no_destino_tira_da_origem_e_baixa_o_pedido(c, com_saiu):
    pid = mandar(c, 200, precisa=300)
    if com_saiu:
        assert saiu(c, pid).status_code == 200
    chegou(c, pid, 250, MOTIVO)
    r = decidir(c, pid, True)
    assert (r.status_code, r.json()) == (200, [])
    assert os_dois(c) == (250, 250)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 50), ("recebido", 200)]
    assert [s["quantidade"] for s in saidas(c, c.ga, c.a)] == [250]
    assert [x["aceita"] for x in avisos(c, c.gb, c.b)["contestacoes"]] == [True]


def test_recusada_nao_muda_nada_e_a_resposta_some_dos_avisos_em_48_horas(c):
    pid = mandar(c, 200)
    chegou(c, pid, 250, MOTIVO)
    assert decidir(c, pid, False).status_code == 200
    assert (os_dois(c), [s["quantidade"] for s in saidas(c, c.ga, c.a)]) == ((300, 200), [200])
    assert [x["aceita"] for x in avisos(c, c.gb, c.b)["contestacoes"]] == [False]
    c.relogio.agora += timedelta(hours=48)
    assert avisos(c, c.gb, c.b)["contestacoes"] == []
    assert consultar(c, "SELECT extra, por, aceita, decidido_por FROM pedido_contestacoes") == [(50, c.gb, 0, c.reg)]


def test_a_origem_para_em_zero(c):
    pid = mandar(c, 200, tem=220)
    chegou(c, pid, 250, MOTIVO)
    assert decidir(c, pid, True).status_code == 200
    assert os_dois(c) == (0, 250)


def test_quem_contou_depois_ja_tem_o_numero_certo(c):
    """A contagem depois da carga já inclui o que veio, ou não tem o que saiu: aceitar não soma nem tira outra vez, nem
    mexe no pedido, que pode ter sido refeito com esse número."""
    pid = mandar(c, 200, precisa=300)
    assert saiu(c, pid).status_code == 200
    c.relogio.agora += MINUTO
    contar(c, c.ga, c.a, 240)
    chegou(c, pid, 250, MOTIVO)
    c.relogio.agora += MINUTO
    contar(c, c.gb, c.b, 255)
    assert decidir(c, pid, True).status_code == 200
    assert os_dois(c) == (240, 255)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 100), ("recebido", 200)]


def test_do_centro_tira_do_centro_e_do_doador_so_o_destino_muda(c):
    cid = novo_centro(c, admin(c))
    marcar(c, admin(c), cid, "agua", "sobrando", 500)
    pid = mandar(c, 200, fonte=de_centro(cid))
    chegou(c, pid, 250, MOTIVO)
    assert decidir(c, pid, True).status_code == 200
    assert consultar(c, "SELECT estoque FROM abrigo_estoque WHERE abrigo_id=? AND item_id=?", cid, item(c, "agua")) == [(250,)]
    outro = enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 10, DOADOR).json()["id"]
    chegou(c, outro, 15, MOTIVO)
    assert decidir(c, outro, True).status_code == 200
    assert os_dois(c) == (500, 265)


def test_so_vale_uma_resposta_e_so_do_regional_que_ve_o_destino(c):
    pid = mandar(c, 200)
    assert decidir(c, pid, True).status_code == 404  # nada contestado
    chegou(c, pid, 250, MOTIVO)
    assert contestados(c, c.reg2) == []
    assert decidir(c, pid, True, c.reg2).status_code == 404
    for quem in (c.gb, c.ga, c.ids["ong"]):
        assert decidir(c, pid, True, quem).status_code == 403
    assert decidir(c, pid, False).status_code == 200
    assert decidir(c, pid, True).status_code == 409
    assert os_dois(c) == (300, 200)


def test_no_centro_quem_contestou_pode_recusar_mas_nao_aceitar(c):
    cobrir(c.cli, c.reg2, POA)
    cid = novo_centro(c, admin(c))  # o do admin é visto por todos os Regionais do município
    marcar(c, c.ga, c.a, "agua", "sobrando", 500)

    def contestado(quantidade) -> int:
        marcar(c, c.reg, cid, "agua", "urgente", 100)
        pid = enviar(c, c.reg, pedido(c, c.reg, cid, "agua", "aberto")["id"], 100, de_abrigo(c.a)).json()["id"]
        r = c.cli.post(f"/brasil/abrigos/{cid}/pedidos/{pid}/receber", json={"quantidade": quantidade, "motivo": MOTIVO}, headers=como(c.reg))
        assert r.status_code == 200, r.text
        return pid

    pid = contestado(150)
    assert ([x["propria"] for x in contestados(c)], [x["propria"] for x in contestados(c, c.reg2)]) == ([True], [False])
    assert decidir(c, pid, True).status_code == 403
    assert (litros(c, c.ga, c.a), len(contestados(c))) == (400, 1)
    assert decidir(c, pid, True, c.reg2).status_code == 200
    assert litros(c, c.ga, c.a) == 350
    assert decidir(c, contestado(120), False).status_code == 200
    assert litros(c, c.ga, c.a) == 250


def test_no_centro_que_e_so_de_um_regional_a_contestacao_espera(c):
    """O centro criado por um Regional é só dele: ninguém mais aceita até existir o Gestor de Área."""
    cobrir(c.cli, c.reg2, POA)
    cid = novo_centro(c, c.reg)
    marcar(c, c.reg, cid, "agua", "urgente", 100)
    pid = enviar(c, c.reg, pedido(c, c.reg, cid, "agua", "aberto")["id"], 100, DOADOR).json()["id"]
    r = c.cli.post(f"/brasil/abrigos/{cid}/pedidos/{pid}/receber", json={"quantidade": 150, "motivo": MOTIVO}, headers=como(c.reg))
    assert r.status_code == 200, r.text
    assert (decidir(c, pid, True).status_code, decidir(c, pid, True, c.reg2).status_code) == (403, 404)
    assert [x["propria"] for x in contestados(c)] == [True]


def test_juntar_o_item_leva_a_contestacao_sem_resposta(c):
    novo = criar(c)
    pedir(c, novo, 3)
    [(aberto,)] = consultar(c, "SELECT id FROM pedidos WHERE item_id=?", novo)
    pid = enviar(c, c.reg, aberto, 3, DOADOR).json()["id"]
    assert chegou(c, pid, 4, MOTIVO).status_code == 200
    assert juntar(c, novo, "cobertores", 10).status_code == 200
    [x] = contestados(c)
    assert (x["item_nome"], x["quantidade"], x["extra"]) == ("Cobertores", 30, 10)
    assert decidir(c, pid, True).status_code == 200
    assert consultar(c, "SELECT estoque FROM abrigo_estoque WHERE abrigo_id=? AND item_id=?", c.b, item(c, "cobertores")) == [(10,)]
