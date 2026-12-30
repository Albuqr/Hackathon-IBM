"""Item novo com aprovação do Regional (ADR 0022): a fila sem o abrigo, aprovar com tipo e taxa, e juntar levando estoque e
pedidos. Pela API, na `cena` do test_pedidos com o relógio injetado: `b` cria "Mantas", em pacotes, e "Cobertores" já existe."""
import json
from datetime import timedelta

import pytest

from . import test_envio_com_saida, test_pedidos
from .test_centros import consultar, executar
from .test_envio_com_saida import AGORA, DUAS_HORAS, UM_DIA, chegou
from .test_necessidades import pessoas
from .test_pedidos import DOADOR, como, enviar, escalar, fila, item, marcar, pedido

cena, c = test_pedidos.cena, test_envio_com_saida.c
ROTA = "/brasil/regional/itens-novos"
APROVADO = {"nome": "Mantas", "grupo": "estrutura_ativos", "tipo": "por_pessoa", "taxa": 1}


# ── ajudantes ──────────────────────────────────────────────────────────
def criar(c, nome="Mantas", unidade="pacotes", quem=None, aid=None) -> int:
    r = c.cli.post("/brasil/itens", json={"nome": nome, "grupo": "estrutura_ativos", "unidade": unidade,
                                          "abrigo_id": aid or c.b, "mesmo_assim": True}, headers=como(quem or c.gb))
    assert r.status_code == 200, r.text
    return r.json()["item"]["id"]


def pedir(c, item_id, quantidade, quem=None, aid=None):
    r = c.cli.put(f"/brasil/abrigos/{aid or c.b}/estoque/{item_id}/pedido", json={"quantidade": quantidade}, headers=como(quem or c.gb))
    assert r.status_code == 200, r.text


def fila_de_itens(c, uid=None) -> dict:
    r = c.cli.get(ROTA, headers=como(uid or c.reg))
    assert r.status_code == 200, r.text
    return r.json()


def aprovar(c, item_id, uid=None, **corpo):
    return c.cli.post(f"{ROTA}/{item_id}/aprovar", json={**APROVADO, **corpo}, headers=como(uid or c.reg))


def juntar(c, item_id, fica="cobertores", fator=10, uid=None):
    return c.cli.post(f"{ROTA}/{item_id}/juntar", json={"item_id": item(c, fica) if isinstance(fica, str) else fica, "fator": fator},
                      headers=como(uid or c.reg))


def cartoes(c, quem=None, aid=None) -> dict:
    r = c.cli.get(f"/brasil/abrigos/{aid or c.b}/estoque", headers=como(quem or c.gb))
    assert r.status_code == 200, r.text
    return {x["nome"]: x for x in r.json()}


def do_item(c, item_id) -> list[tuple]:
    """[(estado, quantidade)] de um item, pela tabela: o juntado não aparece mais em tela nenhuma."""
    return sorted(tuple(x) for x in consultar(c, "SELECT estado, quantidade FROM vista_pedidos WHERE item_id=?", item_id))


# ── a fila ─────────────────────────────────────────────────────────────
def test_a_fila_mostra_nome_grupo_e_unidade_e_nunca_de_onde_veio(c):
    novo = criar(c, "Cobertor térmico")
    r = c.cli.get(ROTA, headers=como(c.reg))
    [x] = r.json()["itens"]
    assert x == {"id": novo, "nome": "Cobertor térmico", "grupo": "estrutura_ativos", "grupo_nome": "Estrutura e Ativos",
                 "unidade": "pacotes", "parecidos": [item(c, "cobertores")]}
    assert {tuple(a) for a in r.json()["aprovados"]} == {("id", "nome", "grupo", "unidade")}
    assert "Abrigo Destino Fictício" not in r.text and "abrigo" not in r.text.lower() and "criado" not in r.text


def test_qualquer_regional_confirmado_ve_a_fila_mesmo_sem_cobrir_o_abrigo(c):
    criar(c)
    assert [x["nome"] for x in fila_de_itens(c, c.reg2)["itens"]] == ["Mantas"]


@pytest.mark.parametrize("perfil,status", [("regional_pendente", 403), ("gestor", 403), ("ong", 403), ("voluntario", 403),
                                           ("admin", 403), (None, 401)])
def test_so_o_regional_confirmado_ve_e_decide(c, perfil, status):
    novo = criar(c)
    quem = como(c.ids[perfil]) if perfil else {}
    assert c.cli.get(ROTA, headers=quem).status_code == status
    assert c.cli.post(f"{ROTA}/{novo}/aprovar", json=APROVADO, headers=quem).status_code == status
    assert c.cli.post(f"{ROTA}/{novo}/juntar", json={"item_id": item(c, "cobertores"), "fator": 10}, headers=quem).status_code == status


# ── aprovar ────────────────────────────────────────────────────────────
def test_aprovado_o_item_aparece_para_todos_com_o_nome_corrigido_e_passa_a_ter_conta(c):
    novo = criar(c, "mantaz")
    assert "mantaz" not in cartoes(c, c.ga, c.a)  # pendente: só no abrigo que criou
    r = aprovar(c, novo, nome="  Mantas   térmicas ")
    assert r.status_code == 200 and r.json()["itens"] == []
    assert "Mantas térmicas" in cartoes(c, c.ga, c.a)
    pessoas(c, c.b, 10)
    assert c.cli.put(f"/brasil/abrigos/{c.b}/estoque/{novo}/contagem", json={"quantidade": 5}, headers=como(c.gb)).status_code == 200
    x = cartoes(c)["Mantas térmicas"]
    assert (x["tipo_item"], x["parte"], x["status"], x["pendente"]) == ("por_pessoa", 0.5, "urgente", False)
    [dec] = consultar(c, "SELECT situacao, decidido_por, decidido_em FROM itens_tipo WHERE item_id=?", novo)
    assert tuple(dec) == ("aprovado", c.reg, AGORA.isoformat())


def test_o_pedido_do_abrigo_continua_igual_depois_da_aprovacao(c):
    novo = criar(c)
    pedir(c, novo, 3)
    assert aprovar(c, novo).status_code == 200
    assert do_item(c, novo) == [("aberto", 3)] and cartoes(c)["Mantas"]["status"] == "precisa"


def test_sem_taxa_o_item_fica_sem_referencia_como_os_alimentos(c):
    novo = criar(c, "Leite em pó")
    assert aprovar(c, novo, nome="Leite em pó", tipo="consumo_dia", taxa=None, grupo="sustento").status_code == 200
    x = cartoes(c)["Leite em pó"]
    assert (x["tipo_item"], x["falta_para_calcular"], x["grupo"]) == ("consumo_dia", "sem_taxa", "sustento")


def test_o_estoque_guardado_antes_so_comeca_a_ser_gasto_na_aprovacao(c):
    """O item que já tinha estoque antes de ser só pedido (cópia do banco antigo) não perde os dias que passaram sem taxa."""
    novo = criar(c, "Leite em pó")
    executar(c, "UPDATE abrigo_estoque SET estoque=100, estoque_em=? WHERE item_id=?", (AGORA - timedelta(days=30)).isoformat(), novo)
    pessoas(c, c.b, 10)
    assert aprovar(c, novo, nome="Leite em pó", tipo="consumo_dia", taxa=1).status_code == 200
    assert cartoes(c)["Leite em pó"]["estoque"] == 100


@pytest.mark.parametrize("corpo,status", [
    ({"nome": "Cobertores"}, 409), ({"nome": "cobertôres!"}, 409), ({"nome": "--"}, 422), ({"nome": "x" * 81}, 422),
    ({"tipo": "so_pedido", "taxa": 1}, 422), ({"taxa": 0}, 422), ({"taxa": -1}, 422), ({"grupo": "outro"}, 422), ({"tipo": "outro"}, 422)])
def test_aprovacao_invalida_nao_muda_nada(c, corpo, status):
    novo = criar(c)
    assert aprovar(c, novo, **corpo).status_code == status
    assert [x["nome"] for x in fila_de_itens(c)["itens"]] == ["Mantas"]


def test_quem_decide_depois_recebe_409_e_item_que_nao_existe_404(c):
    novo = criar(c)
    assert aprovar(c, novo).status_code == 200
    assert aprovar(c, novo, uid=c.reg2).status_code == 409 and juntar(c, novo, uid=c.reg2).status_code == 409
    assert aprovar(c, 9999).status_code == 404 and juntar(c, 9999).status_code == 404


# ── juntar ─────────────────────────────────────────────────────────────
def test_juntar_soma_os_pedidos_convertidos_e_guarda_o_item_e_a_conversao(c):
    novo = criar(c)
    pedir(c, novo, 3)
    marcar(c, c.gb, c.b, "cobertores", "urgente", 50)
    assert juntar(c, novo).status_code == 200
    assert fila(c, c.gb, c.b, "cobertores") == [("aberto", 80)]
    x = cartoes(c)
    assert (x["Cobertores"]["pedida"], x["Cobertores"]["status"]) == (80, "urgente") and "Mantas" not in x
    assert do_item(c, novo) == [("fechado", 3)]  # o que havia no item antigo continua registrado
    [dec] = consultar(c, "SELECT situacao, juntado_em, fonte, decidido_por FROM itens_tipo WHERE item_id=?", novo)
    assert tuple(dec) == ("juntado", item(c, "cobertores"), "1 pacotes = 10 unidades", c.reg)
    assert consultar(c, "SELECT nome FROM itens WHERE id=?", novo)[0][0] == "Mantas"


def test_o_pedido_que_so_existia_no_item_novo_leva_a_data_a_marca_e_a_escalada(c):
    novo = criar(c)
    pedir(c, novo, 3)
    [antigo] = consultar(c, "SELECT id FROM pedidos WHERE item_id=?", novo)
    executar(c, "UPDATE pedidos SET criado_em='2026-12-20T10:00:00+00:00' WHERE id=?", antigo[0])
    assert escalar(c, c.reg, antigo[0]).status_code == 200
    assert juntar(c, novo).status_code == 200
    p = pedido(c, c.gb, c.b, "cobertores", "escalado")
    assert (p["quantidade"], p["criado_em"]) == (30, "2026-12-20T10:00:00+00:00")
    assert cartoes(c)["Cobertores"]["status"] == "precisa"


def test_o_envio_em_curso_muda_de_item_e_ao_chegar_sobe_o_estoque_do_que_ficou(c):
    novo = criar(c)
    pedir(c, novo, 3)
    [aberto] = consultar(c, "SELECT id FROM pedidos WHERE item_id=?", novo)
    r = enviar(c, c.reg, aberto[0], 2, DOADOR)
    assert r.status_code == 200, r.text
    assert juntar(c, novo).status_code == 200
    assert fila(c, c.gb, c.b, "cobertores") == [("a_caminho", 20), ("aberto", 10)]
    assert chegou(c, r.json()["id"]).status_code == 200
    x = cartoes(c)["Cobertores"]
    assert (x["estoque"], x["pedida"]) == (20, 10)


def test_o_envio_que_venceu_ainda_pode_chegar_no_item_que_ficou(c):
    novo = criar(c)
    pedir(c, novo, 3)
    [p] = consultar(c, "SELECT id FROM pedidos WHERE item_id=?", novo)
    executar(c, "UPDATE pedidos SET estado='a_caminho', fonte_tipo='abrigo', fonte_abrigo_id=? WHERE id=?", c.a, p[0])
    executar(c, "INSERT INTO pedido_saidas (pedido_id, urgente, prazo) VALUES (?, 1, ?)", p[0], (AGORA + DUAS_HORAS).isoformat())
    c.relogio.agora += DUAS_HORAS
    assert juntar(c, novo).status_code == 200  # a leitura vence o envio antes de juntar
    assert fila(c, c.gb, c.b, "cobertores") == [("aberto", 30), ("cancelado", 30)]
    c.relogio.agora += UM_DIA - timedelta(minutes=1)
    assert chegou(c, p[0]).status_code == 200
    assert cartoes(c)["Cobertores"]["estoque"] == 30


def test_o_estoque_dos_dois_soma_e_o_que_ja_foi_recebido_nao_muda(c):
    novo = criar(c)
    pedir(c, novo, 1)
    [p] = consultar(c, "SELECT id FROM pedidos WHERE item_id=?", novo)
    envio = enviar(c, c.reg, p[0], 1, DOADOR)
    assert chegou(c, envio.json()["id"]).status_code == 200
    executar(c, "UPDATE abrigo_estoque SET estoque=4, estoque_em=? WHERE item_id=?", AGORA.isoformat(), novo)
    assert c.cli.put(f"/brasil/abrigos/{c.b}/estoque/{item(c, 'cobertores')}/contagem", json={"quantidade": 7},
                     headers=como(c.gb)).status_code == 200
    assert juntar(c, novo).status_code == 200
    assert cartoes(c)["Cobertores"]["estoque"] == 47
    assert do_item(c, novo) == [("recebido", 1)]


def test_cada_abrigo_soma_o_seu_e_quem_nao_usa_fica_de_fora(c):
    novo = criar(c)
    pedir(c, novo, 3)
    assert criar(c, quem=c.ga, aid=c.a) == novo
    pedir(c, novo, 1, c.ga, c.a)
    outro = test_pedidos.novo_abrigo(c.cli, c.ga, "poa", "Abrigo Que Não Usa Fictício")
    criar(c, quem=c.ga, aid=outro)
    assert c.cli.put(f"/brasil/abrigos/{outro}/estoque/{novo}/uso", json={"usa": False}, headers=como(c.ga)).status_code == 200
    assert juntar(c, novo).status_code == 200
    assert fila(c, c.gb, c.b, "cobertores") == [("aberto", 30)] and fila(c, c.ga, c.a, "cobertores") == [("aberto", 10)]
    assert consultar(c, "SELECT 1 FROM abrigo_estoque WHERE abrigo_id=? AND item_id=?", outro, item(c, "cobertores")) == []


def marca_e_contagem(c, item_id, status=None, conta=None):
    for rota, corpo in (("contagem", {"quantidade": conta}), ("status", {"status": status})):
        if None not in corpo.values():
            r = c.cli.put(f"/brasil/abrigos/{c.b}/estoque/{item_id}/{rota}", json=corpo, headers=como(c.gb))
            assert r.status_code == 200, r.text


def test_o_que_o_gestor_guardou_com_ok_continua_guardado(c):
    """P7: o "Precisa" que o sistema pôs ao pedir o item novo não apaga o OK que o gestor marcou no que fica."""
    novo = criar(c)
    pessoas(c, c.b, 10)
    marca_e_contagem(c, item(c, "cobertores"), "ok", 100)
    pedir(c, novo, 1)
    assert juntar(c, novo).status_code == 200
    x = cartoes(c)["Cobertores"]
    assert (x["status"], x["cede"], x["pedida"]) == ("ok", 0, 10)


def test_a_marca_do_gestor_no_item_novo_vale_depois_da_contagem(c):
    novo = criar(c)
    pessoas(c, c.b, 10)
    pedir(c, item(c, "cobertores"), 5)
    pedir(c, novo, 1)
    marca_e_contagem(c, novo, "precisa")
    assert juntar(c, novo).status_code == 200
    marca_e_contagem(c, item(c, "cobertores"), conta=100)
    x = cartoes(c)["Cobertores"]
    assert (x["status"], x["pedida"]) == ("precisa", 15)


def test_sem_nada_a_passar_o_nao_usamos_do_que_fica_continua(c):
    novo, cobertores = criar(c), item(c, "cobertores")
    marca_e_contagem(c, cobertores, conta=500)
    assert c.cli.put(f"/brasil/abrigos/{c.b}/estoque/{cobertores}/uso", json={"usa": False}, headers=como(c.gb)).status_code == 200
    assert juntar(c, novo).status_code == 200
    assert cartoes(c)["Cobertores"]["usa"] is False


def test_o_nome_de_um_item_juntado_diz_a_quem_ele_leva(c):
    assert juntar(c, criar(c)).status_code == 200
    r = aprovar(c, criar(c, "Lonas"), nome="Mantas")
    assert r.status_code == 409 and "do item Cobertores" in r.json()["detail"]


def test_a_conversao_fica_guardada_sem_arredondar(c):
    novo = criar(c)
    assert juntar(c, novo, fator=123456.7).status_code == 200
    assert consultar(c, "SELECT fonte FROM itens_tipo WHERE item_id=?", novo)[0][0] == "1 pacotes = 123456.7 unidades"


def test_unidades_diferentes_pedem_a_conversao_e_iguais_nao_a_usam(c):
    novo = criar(c)
    r = juntar(c, novo, fator=None)
    assert r.status_code == 422 and "Cobertores (unidades)" in r.json()["detail"] and "Mantas (pacotes)" in r.json()["detail"]
    igual = criar(c, "Cobertas", "Unidades")
    pedir(c, igual, 5)
    assert juntar(c, igual, fator=10).status_code == 200
    assert fila(c, c.gb, c.b, "cobertores") == [("aberto", 5)]


def test_so_se_junta_a_um_item_da_lista(c):
    novo, outro = criar(c), criar(c, "Lonas")
    assert [juntar(c, novo, fica=x).status_code for x in (outro, novo, 9999)] == [422] * 3
    assert len(fila_de_itens(c)["itens"]) == 2


def test_criar_de_novo_com_o_nome_juntado_leva_ao_item_que_ficou(c):
    novo = criar(c)
    assert juntar(c, novo).status_code == 200
    r = c.cli.post("/brasil/itens", json={"nome": "mantas", "grupo": "sustento", "unidade": "x", "abrigo_id": c.a}, headers=como(c.ga))
    assert (r.json()["existente"], r.json()["item"]["nome"]) == (True, "Cobertores")


def test_desativar_e_ativar_o_lugar_nao_reabre_o_pedido_do_item_juntado(c):
    from middleware.brasil import db, pedidos
    novo = criar(c)
    pedir(c, novo, 3)
    assert juntar(c, novo).status_code == 200
    conn = db.conectar(c.rotas.CFG)
    pedidos.refazer(conn, c.b)
    conn.commit()
    conn.close()
    assert do_item(c, novo) == [("fechado", 3)] and fila(c, c.gb, c.b, "cobertores") == [("aberto", 30)]


def test_a_resposta_da_decisao_e_a_fila_como_ficou(c):
    um, dois = criar(c), criar(c, "Lonas")
    r = aprovar(c, um)
    assert [x["id"] for x in r.json()["itens"]] == [dois] and "Mantas" in json.dumps(r.json()["aprovados"], ensure_ascii=False)
