"""Cancelar um envio a caminho (ADR 0014; Contrato A da sprint regional-lote-1).

`POST /brasil/regional/pedidos/{id}/cancelar` com `{"motivo": texto}`: só o envio a caminho cancela; o destino é refeito
pela conta única dos pedidos, a quantidade volta à origem (abrigo ou centro) e o doador não mexe em estoque nenhum. O
motivo fica em `pedido_cancelamentos` e nunca chega a gestor de abrigo.

Tudo pela API (TestClient), na mesma `cena` do test_pedidos: `regional` cobre Porto Alegre, `a` é a origem (do `ga`) e `b`
o destino (do `gb`). O banco é lido só onde a API não mostra o que se quer provar: o registro do cancelamento."""
import threading
from datetime import datetime, timezone

import pytest

from . import test_pedidos
from .test_centros import admin, consultar, desativar_abrigo, fonte_de, mudar_ativo, novo_centro, origem, saidas
from .test_pedidos import (CANOAS, DOADOR, POA, agua_sobrando_na_origem, agua_urgente_no_destino, cobrir, como,
                           de_abrigo, enviar, escalar, estoque, fila, historico, marcar, novo_abrigo, pedido, receber, tirar)

cena = test_pedidos.cena  # a mesma cena dos pedidos

MOTIVO = "Carga errada, volta para o estoque"
NAO_ENCONTRADO = {"detail": "Pedido não encontrado"}
SO_A_CAMINHO = {"detail": "Só um envio a caminho pode ser cancelado"}
OUTRO_ABRIGO = "Outro abrigo da região"


# ── ajudantes ──────────────────────────────────────────────────────────
def cancelar(c, quem, pid, motivo=MOTIVO):
    """O cancelamento como `quem` (id do usuário; None é sem login)."""
    return c.cli.post(f"/brasil/regional/pedidos/{pid}/cancelar", json={"motivo": motivo},
                      headers=como(quem) if quem else {})


def a_caminho(c, quantidade, fonte, nome_busca="agua", precisa=300) -> int:
    """O destino precisa de `precisa`, o Regional manda `quantidade`; devolve o id do envio a caminho."""
    marcar(c, c.gb, c.b, nome_busca, "urgente", precisa)
    aberto = pedido(c, c.gb, c.b, nome_busca, "aberto")["id"]
    assert enviar(c, c.reg, aberto, quantidade, fonte).status_code == 200
    return pedido(c, c.gb, c.b, nome_busca, "a_caminho")["id"]


def cancelamentos(c) -> list[tuple]:
    return consultar(c, "SELECT pedido_id, motivo, cancelado_por, origem FROM pedido_cancelamentos ORDER BY pedido_id")


def abertos(c, quem, aid, nome_busca="agua") -> list[tuple]:
    """[(estado, quantidade)] dos pedidos abertos ou escalados do item neste lugar."""
    return [(e, q) for e, q in fila(c, quem, aid, nome_busca) if e in ("aberto", "escalado")]


def deixar_a_origem(c, quem, aid, agora):
    """O gestor da origem mexe no item depois do envio: `agora` é (status, quantidade), ou None para tirá-lo da lista."""
    if agora is None:
        tirar(c, quem, aid, "agua")
    else:
        marcar(c, quem, aid, "agua", *agora)


def desativar(c, tipo, oid, quem):
    """Desliga o abrigo ou o centro de origem."""
    if tipo == "abrigo":
        desativar_abrigo(c, quem, oid, "Abrigo Origem Fictício")
    else:
        mudar_ativo(c, oid, False)


def situacao(c) -> tuple:
    """Pedidos do destino e estoque dos dois lugares, como os gestores veem."""
    return fila(c, c.gb, c.b, "agua"), estoque(c, c.ga, c.a), estoque(c, c.gb, c.b)


# ── 1. o que o cancelamento faz ────────────────────────────────────────
def test_cancelar_envio_inteiro_de_abrigo_devolve_a_sobra_a_origem_e_o_destino_volta_a_pedir(cena):
    c = cena
    agua_sobrando_na_origem(c, 500)
    pid = a_caminho(c, 300, de_abrigo(c.a))
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 200)
    r = cancelar(c, c.reg, pid)
    assert r.status_code == 200, r.text
    assert (r.json()["id"], r.json()["estado"]) == (pid, "cancelado")
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 500)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300), ("cancelado", 300)]
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", 300)  # o destino nunca chegou a ganhar nada


def test_cancelar_envio_parcial_soma_o_que_volta_ao_pedido_aberto_que_ficou(cena):
    c = cena
    agua_sobrando_na_origem(c, 500)
    pid = a_caminho(c, 200, de_abrigo(c.a))
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 200), ("aberto", 100)]
    assert cancelar(c, c.reg, pid).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300), ("cancelado", 200)]
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 500)


def test_cancelar_envio_parcial_de_pedido_escalado_deixa_o_escalado_com_a_soma(cena):
    c = cena
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    assert escalar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"]).status_code == 200
    assert enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "escalado")["id"], 100, DOADOR).status_code == 200
    pid = pedido(c, c.gb, c.b, "agua", "a_caminho")["id"]
    assert cancelar(c, c.reg, pid).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("cancelado", 100), ("escalado", 300)]


def escalado_e_enviado_inteiro(c, quantidade=300) -> int:
    """O destino precisa de `quantidade`, o Regional escala o pedido e manda tudo; devolve o id do envio a caminho."""
    marcar(c, c.gb, c.b, "agua", "urgente", quantidade)
    assert escalar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"]).status_code == 200
    assert enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "escalado")["id"], quantidade, DOADOR).status_code == 200
    return pedido(c, c.gb, c.b, "agua", "a_caminho")["id"]


def test_cancelar_envio_inteiro_de_pedido_escalado_volta_escalado_com_a_mesma_quantidade(cena):
    c = cena
    pid = escalado_e_enviado_inteiro(c)
    assert cancelar(c, c.reg, pid).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("cancelado", 300), ("escalado", 300)]


def test_cancelar_envio_de_pedido_escalado_refaz_o_escalado_com_o_que_ainda_falta(cena):
    c = cena
    pid = escalado_e_enviado_inteiro(c)
    marcar(c, c.gb, c.b, "agua", "urgente", 200)  # a necessidade encolheu
    assert cancelar(c, c.reg, pid).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("cancelado", 300), ("escalado", 200)]


def test_cancelar_envio_de_pedido_escalado_sem_nada_faltando_nao_abre_pedido(cena):
    c = cena
    pid = escalado_e_enviado_inteiro(c)
    marcar(c, c.gb, c.b, "agua", "ok", 50)
    assert cancelar(c, c.reg, pid).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("cancelado", 300)]


def test_cancelar_envio_de_pedido_escalado_com_outro_aberto_do_item_deixa_um_so_pedido_escalado(cena):
    c = cena
    pid = escalado_e_enviado_inteiro(c)
    marcar(c, c.gb, c.b, "agua", "urgente", 500)  # a necessidade cresceu: nasce um aberto de 200
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 300), ("aberto", 200)]
    assert cancelar(c, c.reg, pid).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("cancelado", 300), ("escalado", 500)]


def test_cancelar_o_primeiro_envio_parcial_de_pedido_escalado_reabre_um_so_escalado(cena):
    c = cena
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    assert escalar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"]).status_code == 200
    assert enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "escalado")["id"], 100, DOADOR).status_code == 200
    assert enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "escalado")["id"], 200, DOADOR).status_code == 200  # o resto
    primeiro = next(p["id"] for p in historico(c, c.gb, c.b, "agua") if p["quantidade"] == 100)
    assert cancelar(c, c.reg, primeiro).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 200), ("cancelado", 100), ("escalado", 100)]


def test_cancelar_envio_do_doador_nao_mexe_em_estoque_nenhum(cena):
    c = cena
    agua_sobrando_na_origem(c, 500)
    pid = a_caminho(c, 300, DOADOR)
    assert cancelar(c, c.reg, pid).status_code == 200
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 500)
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", 300)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300), ("cancelado", 300)]


@pytest.mark.parametrize("depois,esperado", [
    pytest.param(("ok", 50), [("cancelado", 300)], id="destino-ficou-ok"),
    pytest.param(("urgente", None), [("cancelado", 300)], id="destino-sem-quantidade"),
    pytest.param(("urgente", 150), [("aberto", 150), ("cancelado", 300)], id="destino-precisa-de-menos"),
])
def test_cancelar_refaz_o_destino_pelo_que_ele_precisa_agora(cena, depois, esperado):
    c = cena
    pid = a_caminho(c, 300, DOADOR)
    marcar(c, c.gb, c.b, "agua", *depois)
    assert cancelar(c, c.reg, pid).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == esperado
    assert estoque(c, c.gb, c.b)["Água"] == depois


# ── 2. a origem recebe de volta (tabela do contrato, X = 200) ──────────
# (como o item está na origem depois do envio, o que o gestor da origem fez, o que fica, os pedidos que a origem tem)
LINHAS = [
    pytest.param(("sobrando", 100), ("sobrando", 300), [], id="sobrando-N"),
    pytest.param(("ok", None), ("sobrando", 200), [], id="ok-sem-quantidade-o-que-fica-quando-levou-tudo"),
    pytest.param(None, ("sobrando", 200), [], id="fora-da-lista"),
    pytest.param(("sobrando", None), ("sobrando", None), [], id="sobrando-sem-quantidade"),
    pytest.param(("urgente", 500), ("urgente", 300), [("aberto", 300)], id="urgente-N-maior-que-X"),
    pytest.param(("urgente", 200), ("ok", None), [], id="urgente-N-igual-a-X"),
    pytest.param(("precisa", 150), ("sobrando", 50), [], id="precisa-N-menor-que-X-o-excedente-vira-sobrando"),
    pytest.param(("urgente", None), ("urgente", None), [], id="urgente-sem-quantidade"),
    pytest.param(("precisa", None), ("precisa", None), [], id="precisa-sem-quantidade"),
]


@pytest.mark.parametrize("agora,fica,pedidos_da_origem", [*LINHAS, pytest.param(("ok", 50), ("ok", 250), [], id="ok-N")])
def test_cancelar_devolve_ao_abrigo_de_origem_pela_tabela_do_contrato(cena, agora, fica, pedidos_da_origem):
    c = cena
    marcar(c, c.ga, c.a, "agua", "sobrando", 200)
    pid = a_caminho(c, 200, de_abrigo(c.a))
    deixar_a_origem(c, c.ga, c.a, agora)
    assert cancelar(c, c.reg, pid).status_code == 200
    assert estoque(c, c.ga, c.a).get("Água") == fica
    assert abertos(c, c.ga, c.a) == pedidos_da_origem


def test_cancelar_devolve_ao_centro_de_origem_ok_com_quantidade_como_sobrando(cena):
    c = cena
    cid = novo_centro(c, admin(c))
    marcar(c, admin(c), cid, "agua", "sobrando", 200)
    pid = a_caminho(c, 200, fonte_de("centro", cid))
    marcar(c, admin(c), cid, "agua", "ok", 50)
    assert cancelar(c, c.reg, pid).status_code == 200
    assert estoque(c, admin(c), cid)["Água"] == ("sobrando", 250)  # no abrigo seria ("ok", 250)


@pytest.mark.parametrize("tipo,pedidos_da_origem", [
    pytest.param("abrigo", [("aberto", 300)], id="abrigo-inativo-continua-pedindo"),
    pytest.param("centro", [], id="centro-inativo-nao-abre-pedido"),
])
def test_origem_inativa_recebe_de_volta_do_mesmo_jeito(cena, tipo, pedidos_da_origem):
    c = cena
    oid, quem = origem(c, tipo)
    marcar(c, quem, oid, "agua", "sobrando", 200)
    pid = a_caminho(c, 200, fonte_de(tipo, oid))
    marcar(c, quem, oid, "agua", "urgente", 500)
    desativar(c, tipo, oid, quem)
    assert cancelar(c, c.reg, pid).status_code == 200
    assert estoque(c, quem, oid)["Água"] == ("urgente", 300)
    assert abertos(c, quem, oid) == pedidos_da_origem


# ── 3. só o envio a caminho cancela ────────────────────────────────────
def _aberto(c) -> int:
    agua_urgente_no_destino(c, 300)
    return pedido(c, c.gb, c.b, "agua", "aberto")["id"]


def _escalado(c) -> int:
    pid = _aberto(c)
    assert escalar(c, c.reg, pid).status_code == 200
    return pid


def _recebido(c) -> int:
    pid = a_caminho(c, 300, de_abrigo(c.a))
    assert receber(c, c.gb, c.b, pid).status_code == 200
    return pid


def _fechado(c) -> int:
    pid = _aberto(c)
    marcar(c, c.gb, c.b, "agua", "ok", 50)
    return pid


def _cancelado(c) -> int:
    pid = a_caminho(c, 300, de_abrigo(c.a))
    assert cancelar(c, c.reg, pid).status_code == 200
    return pid


OUTROS_ESTADOS = {"aberto": _aberto, "escalado": _escalado, "recebido": _recebido, "fechado": _fechado,
                  "cancelado": _cancelado}


@pytest.mark.parametrize("estado", OUTROS_ESTADOS)
def test_cancelar_pedido_que_nao_esta_a_caminho_da_409_e_nada_muda(cena, estado):
    c = cena
    agua_sobrando_na_origem(c, 500)
    pid = OUTROS_ESTADOS[estado](c)
    antes = situacao(c)
    r = cancelar(c, c.reg, pid, "Segundo pedido de cancelamento")
    assert (r.status_code, r.json()) == (409, SO_A_CAMINHO)
    assert situacao(c) == antes
    assert [x[0] for x in cancelamentos(c)] == {"cancelado": [pid]}.get(estado, [])  # só o primeiro cancelamento fica


# ── 4. quem pode cancelar ──────────────────────────────────────────────
def test_regional_fora_da_visao_recebe_o_mesmo_404_do_pedido_inexistente_e_nada_muda(cena):
    c = cena
    cobrir(c.cli, c.reg2, CANOAS)
    pid = a_caminho(c, 300, DOADOR)
    fora, nada = cancelar(c, c.reg2, pid), cancelar(c, c.reg2, 999999)
    assert (fora.status_code, fora.json()) == (404, NAO_ENCONTRADO)
    assert (nada.status_code, nada.json()) == (404, NAO_ENCONTRADO)
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 300)]
    assert cancelamentos(c) == []


def test_destino_sensivel_sem_aprovacao_da_o_mesmo_404_do_pedido_inexistente(cena):
    c = cena
    secreto = novo_abrigo(c.cli, c.gb, "poa", "Casa Abrigo Sigilosa Fictícia", sensivel=True)
    rota = f"/brasil/admin/sensiveis/{c.reg}/{secreto}"
    assert c.cli.post(f"{rota}/aprovar", headers=como(admin(c))).status_code == 200  # sem aprovação nem enviar dá
    marcar(c, c.gb, secreto, "agua", "urgente", 300)
    assert enviar(c, c.reg, pedido(c, c.gb, secreto, "agua", "aberto")["id"], 300, DOADOR).status_code == 200
    pid = pedido(c, c.gb, secreto, "agua", "a_caminho")["id"]
    assert c.cli.post(f"{rota}/revogar", headers=como(admin(c))).status_code == 200
    r = cancelar(c, c.reg, pid)
    assert (r.status_code, r.json()) == (404, NAO_ENCONTRADO)
    assert fila(c, c.gb, secreto, "agua") == [("a_caminho", 300)]
    assert cancelamentos(c) == []


@pytest.mark.parametrize("perfil,status", [("regional_pendente", 403), ("gestor", 403), ("gestor2", 403),
                                           ("voluntario", 403), ("ong", 403), ("admin", 403), (None, 401)])
def test_so_o_regional_confirmado_cancela_envio(cena, perfil, status):
    c = cena
    pid = a_caminho(c, 300, DOADOR)
    assert cancelar(c, c.ids.get(perfil), pid).status_code == status
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 300)]
    assert cancelamentos(c) == []


def test_outro_regional_que_ve_o_destino_cancela_e_o_registro_diz_quem_foi(cena):
    c = cena
    cobrir(c.cli, c.reg2, POA)  # Porto Alegre passa a ser vista pelos dois
    pid = a_caminho(c, 300, DOADOR)  # quem mandou foi `reg`
    antes = datetime.now(timezone.utc)
    assert cancelar(c, c.reg2, pid).status_code == 200
    depois = datetime.now(timezone.utc)
    assert cancelamentos(c) == [(pid, MOTIVO, c.reg2, "brasil")]
    [(quando,)] = consultar(c, "SELECT cancelado_em FROM pedido_cancelamentos WHERE pedido_id=?", pid)
    assert antes <= datetime.fromisoformat(quando) <= depois


def test_origem_fora_da_visao_do_regional_recebe_de_volta_sem_aparecer_na_resposta(cena):
    c = cena
    cobrir(c.cli, c.reg, POA, CANOAS)  # Canoas só `reg` cobre: o abrigo de lá é invisível ao `reg2`
    cobrir(c.cli, c.reg2, POA)
    longe = novo_abrigo(c.cli, c.ga, "canoas", "Abrigo de Canoas Fictício")
    marcar(c, c.ga, longe, "agua", "sobrando", 500)
    pid = a_caminho(c, 300, de_abrigo(longe))
    r = cancelar(c, c.reg2, pid)
    assert r.status_code == 200, r.text
    assert estoque(c, c.ga, longe)["Água"] == ("sobrando", 500)
    assert "Abrigo de Canoas Fictício" not in r.text
    assert r.json().get("fonte_abrigo_id") is None
    assert r.json().get("fonte") in (None, OUTRO_ABRIGO)


# ── 5. o motivo ────────────────────────────────────────────────────────
MOTIVOS_RECUSADOS = [
    pytest.param("", id="vazio"),
    pytest.param("   ", id="so-espacos"),
    pytest.param("ab", id="dois-caracteres"),
    pytest.param("  ab  ", id="dois-caracteres-entre-espacos"),
    pytest.param("x" * 501, id="501-caracteres"),
]


@pytest.mark.parametrize("motivo", MOTIVOS_RECUSADOS)
def test_motivo_fora_de_3_a_500_caracteres_da_422_e_nada_muda(cena, motivo):
    c = cena
    pid = a_caminho(c, 300, DOADOR)
    assert cancelar(c, c.reg, pid, motivo).status_code == 422
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 300)]
    assert cancelamentos(c) == []


@pytest.mark.parametrize("corpo", [pytest.param(None, id="sem-corpo"), pytest.param({}, id="sem-motivo"),
                                   pytest.param({"motivo": None}, id="motivo-nulo")])
def test_cancelar_sem_motivo_da_422_e_nada_muda(cena, corpo):
    c = cena
    pid = a_caminho(c, 300, DOADOR)
    r = c.cli.post(f"/brasil/regional/pedidos/{pid}/cancelar", json=corpo, headers=como(c.reg))
    assert r.status_code == 422
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 300)]
    assert cancelamentos(c) == []


@pytest.mark.parametrize("enviado,gravado", [
    pytest.param("abc", "abc", id="3-caracteres"),
    pytest.param("  abc  ", "abc", id="espacos-das-pontas-saem"),
    pytest.param("a   b", "a b", id="espacos-repetidos-viram-um"),
    pytest.param("x" * 500, "x" * 500, id="500-caracteres"),
    pytest.param("x" * 250 + "     " + "x" * 249, "x" * 250 + " " + "x" * 249, id="500-so-depois-de-juntar-os-repetidos"),
])
def test_motivo_de_3_a_500_caracteres_vale_e_fica_gravado_sem_os_espacos_a_mais(cena, enviado, gravado):
    c = cena
    pid = a_caminho(c, 300, DOADOR)
    assert cancelar(c, c.reg, pid, enviado).status_code == 200
    assert cancelamentos(c) == [(pid, gravado, c.reg, "brasil")]


def test_motivo_nao_aparece_em_resposta_nenhuma_ao_gestor_de_abrigo_mas_o_destino_ve_o_pedido_cancelado(cena):
    c = cena
    motivo = "Desvio para o Distrito Sul, pedido do Abrigo Origem Fictício"
    agua_sobrando_na_origem(c, 500)
    pid = a_caminho(c, 300, de_abrigo(c.a))
    assert cancelar(c, c.reg, pid, motivo).status_code == 200
    respostas = [c.cli.get(f"/brasil/abrigos/{aid}{fim}", headers=como(gestor))
                 for gestor, aid in ((c.ga, c.a), (c.gb, c.b)) for fim in ("", "/estoque", "/pedidos", "/saidas")]
    assert [r.status_code for r in respostas] == [200] * 8  # a ausência do motivo não é por falta de resposta
    assert [r.url.path for r in respostas if motivo in r.text or '"motivo"' in r.text] == []
    assert pedido(c, c.gb, c.b, "agua", "cancelado")["id"] == pid


# ── 6. o que saiu ──────────────────────────────────────────────────────
def test_o_que_saiu_da_origem_nao_mostra_o_envio_cancelado(cena):
    c = cena
    agua_sobrando_na_origem(c, 500)
    marcar(c, c.ga, c.a, "colchoes", "sobrando", 40)
    cancelado = a_caminho(c, 300, de_abrigo(c.a))
    a_caminho(c, 20, de_abrigo(c.a), nome_busca="colchoes", precisa=20)
    assert sorted(s["item_nome"] for s in saidas(c, c.ga, c.a)) == ["Colchões", "Água"]
    assert cancelar(c, c.reg, cancelado).status_code == 200
    assert [s["item_nome"] for s in saidas(c, c.ga, c.a)] == ["Colchões"]


# ── 7. receber e cancelar ao mesmo tempo ───────────────────────────────
def test_receber_um_envio_cancelado_da_409_e_o_estoque_nao_muda(cena):
    c = cena
    agua_sobrando_na_origem(c, 300)
    pid = a_caminho(c, 300, de_abrigo(c.a))
    assert cancelar(c, c.reg, pid).status_code == 200
    r = receber(c, c.gb, c.b, pid)
    # R3-3: diz que foi cancelado, e não que alguém recebeu
    assert (r.status_code, r.json()) == (409, {"detail": "Este envio foi cancelado pela região; o que falta voltou a ser pedido."})
    assert situacao(c) == ([("aberto", 300), ("cancelado", 300)], {"Água": ("sobrando", 300)}, {"Água": ("urgente", 300)})


@pytest.mark.parametrize("nome_busca,nome", [("agua", "Água"), ("colchoes", "Colchões"), ("cobertores", "Cobertores"),
                                              ("alimentos", "Alimentos"), ("roupas", "Roupas")])  # 5 rodadas da corrida
def test_cancelar_e_receber_ao_mesmo_tempo_so_um_vale_e_o_estoque_fica_de_um_lado_so(cena, nome_busca, nome):
    """Quem perde a corrida leva 409 e nada do que ele faria é gravado: o envio ou foi recebido (a origem perdeu, o destino
    ganhou) ou foi cancelado (a origem recuperou, o destino continua pedindo), nunca os dois."""
    from fastapi.testclient import TestClient
    c = cena
    marcar(c, c.ga, c.a, nome_busca, "sobrando", 300)
    pid = a_caminho(c, 300, de_abrigo(c.a), nome_busca=nome_busca)
    chamadas = {
        "cancelar": lambda cli: cli.post(f"/brasil/regional/pedidos/{pid}/cancelar", json={"motivo": MOTIVO},
                                         headers=como(c.reg)),
        "receber": lambda cli: cli.post(f"/brasil/abrigos/{c.b}/pedidos/{pid}/receber", headers=como(c.gb)),
    }
    barreira = threading.Barrier(2)
    respostas, erros = {}, []

    def agir(quem):
        try:
            cliente = TestClient(c.cli.app)  # um cliente (e uma conexão com o banco por pedido) para cada thread
            barreira.wait(timeout=10)
            respostas[quem] = chamadas[quem](cliente).status_code
        except Exception as e:  # a thread não pode morrer calada: a causa vai para `erros`, conferido abaixo
            erros.append(repr(e))

    threads = [threading.Thread(target=agir, args=(quem,)) for quem in chamadas]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert erros == []
    assert sorted(respostas.values()) == [200, 409]
    esperado = {"cancelar": ([("aberto", 300), ("cancelado", 300)], ("sobrando", 300), ("urgente", 300)),
                "receber": ([("recebido", 300)], ("ok", None), ("ok", None))}
    vencedor = next(quem for quem, status in respostas.items() if status == 200)
    assert (fila(c, c.gb, c.b, nome_busca), estoque(c, c.ga, c.a)[nome], estoque(c, c.gb, c.b)[nome]) == esperado[vencedor]


# ── 8. o Salvar de uma tela velha não desfaz o cancelamento (X1-1) ─────
def test_salvar_com_versao_velha_depois_de_cancelar_da_409_e_a_origem_fica_com_o_que_voltou(cena):
    c = cena
    agua_sobrando_na_origem(c, 500)
    pid = a_caminho(c, 300, de_abrigo(c.a))
    velho = next(x for x in c.cli.get(f"/brasil/abrigos/{c.a}/estoque", headers=como(c.ga)).json()
                 if x["nome"] == "Água")["atualizado_em"]
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 200)
    assert cancelar(c, c.reg, pid).status_code == 200
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 500)
    agua = test_pedidos.item(c, "agua")
    r = c.cli.put(f"/brasil/abrigos/{c.a}/estoque/{agua}", json={"status": "sobrando", "quantidade": 200, "antes": velho},
                  headers=como(c.ga))
    assert (r.status_code, r.json()) == (409, {"detail": "Este item mudou em outra tela."})
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 500)
