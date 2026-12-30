"""Pedidos do abrigo, do aberto ao recebido (handoff da fatia 2a, item 5; sprint regional-pedidos).

O gestor pede uma quantidade; o Regional escolhe a fonte; o estoque muda sozinho (a origem ao enviar, o destino ao receber;
o doador não conta). Os abrigos daqui não têm pessoas registradas, então o status é o marcado à mão (ADR 0019)."""
import threading
from types import SimpleNamespace

import pytest

from middleware.brasil import db
from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)

from . import marcacao

POA, CANOAS = 4314902, 4304606
PONTOS = {"poa": {"lat": -30.0346, "lon": -51.2177}, "canoas": {"lat": -29.9177, "lon": -51.1836}}
DOADOR = {"tipo": "doador", "nome": "Doador Fictício"}
NOMES = ("Ana Fictícia Teste", "Mãe Fictícia Teste", "Bruno Fictício Teste", "Mãe Fictícia Dois")
CPF = "12345678909"


def como(uid) -> dict:
    return identidade(uid)


def de_abrigo(aid: int) -> dict:
    return {"tipo": "abrigo", "abrigo_id": aid}


# ── cena e ajudantes ───────────────────────────────────────────────────
def cobrir(cli, uid, *municipios):
    r = cli.put("/brasil/regional/municipios", json={"municipios": list(municipios)}, headers=como(uid))
    assert r.status_code == 200, r.text


def novo_abrigo(cli, gestor, onde, nome, sensivel=False) -> int:
    corpo = {"nome": nome, "endereco": "Rua de Teste, 1", **PONTOS[onde], "capacidade": 50, "tipo": "temporario",
             "ativo": True, "sensivel": sensivel}
    r = cli.post("/brasil/abrigos", json=corpo, headers=como(gestor))
    assert r.status_code == 200, r.text
    return r.json()["id"]


@pytest.fixture
def cena(api):
    """`regional` cobre Porto Alegre; `a` (origem, do `gestor`) e `b` (destino, do `gestor2`) ficam lá."""
    cli, rotas = api
    ids = {p: cli.post(f"/brasil/dev/usuario/{p}").json()["id"]
           for p in ("regional", "regional2", "regional_pendente", "gestor", "gestor2", "admin", "voluntario", "ong")}
    cobrir(cli, ids["regional"], POA)
    a = novo_abrigo(cli, ids["gestor"], "poa", "Abrigo Origem Fictício")
    b = novo_abrigo(cli, ids["gestor2"], "poa", "Abrigo Destino Fictício")
    return SimpleNamespace(cli=cli, rotas=rotas, ids=ids, reg=ids["regional"], reg2=ids["regional2"],
                           ga=ids["gestor"], gb=ids["gestor2"], a=a, b=b)


def item(c, nome_busca) -> int:
    return marcacao.item_id(nome_busca)


def marcar(c, gestor, aid, nome_busca, status, quantidade=None):
    marcacao.marcar(c.cli, como(gestor), aid, item(c, nome_busca), status, quantidade)


def tirar(c, gestor, aid, nome_busca):
    r = c.cli.put(f"/brasil/abrigos/{aid}/estoque/{item(c, nome_busca)}/uso", json={"usa": False}, headers=como(gestor))
    assert r.status_code == 200, r.text


def desfazer(c, gestor, aid, nome_busca):
    marcacao.desfazer(c.cli, como(gestor), aid, item(c, nome_busca))


def estoque(c, gestor, aid) -> dict:
    """{nome do item: (status, quantidade)} como o gestor vê."""
    r = c.cli.get(f"/brasil/abrigos/{aid}/estoque", headers=como(gestor))
    assert r.status_code == 200, r.text
    return marcacao.em_uso(r.json())


def historico(c, gestor, aid, nome_busca) -> list[dict]:
    """Todos os pedidos deste item no abrigo, em qualquer estado, como o gestor do destino vê."""
    r = c.cli.get(f"/brasil/abrigos/{aid}/pedidos", headers=como(gestor))
    assert r.status_code == 200, r.text
    return [p for p in r.json() if p["item_id"] == item(c, nome_busca)]


def fila(c, gestor, aid, nome_busca) -> list[tuple]:
    """[(estado, quantidade)] deste item no abrigo, por estado."""
    return sorted((p["estado"], p["quantidade"]) for p in historico(c, gestor, aid, nome_busca))


def estados(c, gestor, aid, nome_busca) -> list[str]:
    return sorted(p["estado"] for p in historico(c, gestor, aid, nome_busca))


def pedido(c, gestor, aid, nome_busca, estado) -> dict:
    achados = [p for p in historico(c, gestor, aid, nome_busca) if p["estado"] == estado]
    assert len(achados) == 1, achados
    return achados[0]


def enviar(c, regional, pid, quantidade, fonte, sai=True):
    """O Regional manda. Quando a origem é um abrigo, o gestor dele já confirma "Saiu" (ADR 0020), e o envio fica a caminho;
    com `sai=False`, ele ainda aguarda a saída. A resposta certa vem com o envio no lugar da lista de um só."""
    r = c.cli.post(f"/brasil/regional/pedidos/{pid}/enviar", json={"envios": [{"quantidade": quantidade, "fonte": fonte}]},
                   headers=como(regional))
    if r.status_code != 200:
        return r
    [envio] = r.json()
    if sai and fonte["tipo"] == "abrigo":
        conn = db.conectar(c.rotas.CFG)
        dono = conn.execute("SELECT gestor_id FROM abrigos WHERE id=?", (fonte["abrigo_id"],)).fetchone()[0]
        conn.close()
        saida = c.cli.post(f"/brasil/abrigos/{fonte['abrigo_id']}/saidas/{envio['id']}/saiu", headers=como(dono))
        assert saida.status_code == 200, saida.text
    return SimpleNamespace(status_code=200, text=r.text, json=lambda: envio)


def escalar(c, regional, pid):
    return c.cli.post(f"/brasil/regional/pedidos/{pid}/escalar", headers=como(regional))


def receber(c, gestor, aid, pid):
    return c.cli.post(f"/brasil/abrigos/{aid}/pedidos/{pid}/receber", headers=como(gestor))


def pedidos_do_regional(c, uid) -> list[dict]:
    r = c.cli.get("/brasil/regional/pedidos", headers=como(uid))
    assert r.status_code == 200, r.text
    return r.json()


def agua_urgente_no_destino(c, quantidade=300):
    marcar(c, c.gb, c.b, "agua", "urgente", quantidade)


def agua_sobrando_na_origem(c, quantidade=500):
    marcar(c, c.ga, c.a, "agua", "sobrando", quantidade)


def enviar_e_receber(c, quantidade, fonte, nome_busca="agua"):
    pid = pedido(c, c.gb, c.b, nome_busca, "aberto")["id"]
    assert enviar(c, c.reg, pid, quantidade, fonte).status_code == 200
    a_caminho = pedido(c, c.gb, c.b, nome_busca, "a_caminho")["id"]
    assert receber(c, c.gb, c.b, a_caminho).status_code == 200


# ── 1. o pedido nasce, muda e fecha junto com o estoque ───────────────
@pytest.mark.parametrize("status", ["urgente", "precisa"])
def test_marcar_urgente_ou_precisa_com_quantidade_abre_um_pedido_aberto(cena, status):
    c = cena
    marcar(c, c.gb, c.b, "agua", status, 300)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]


def test_gravar_de_novo_com_outra_quantidade_atualiza_o_mesmo_pedido(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    antes = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    marcar(c, c.gb, c.b, "agua", "urgente", 450)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 450)]
    assert pedido(c, c.gb, c.b, "agua", "aberto")["id"] == antes


@pytest.mark.parametrize("novo", [{"status": "urgente", "quantidade": None},
                                  {"status": "ok", "quantidade": 20},
                                  {"status": "sobrando", "quantidade": 20}])
def test_tirar_a_quantidade_ou_marcar_ok_ou_sobrando_fecha_o_pedido_aberto(cena, novo):
    c = cena
    agua_urgente_no_destino(c, 300)
    marcar(c, c.gb, c.b, "agua", novo["status"], novo["quantidade"])
    assert estados(c, c.gb, c.b, "agua") == ["fechado"]


def test_tirar_o_item_da_lista_fecha_o_pedido_aberto(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    tirar(c, c.gb, c.b, "agua")
    assert estados(c, c.gb, c.b, "agua") == ["fechado"]


# ── 2. envio parcial (handoff, "done when" 5) ─────────────────────────
def test_envio_parcial_da_um_a_caminho_de_200_deixa_100_aberto_e_a_origem_com_300(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    agua_sobrando_na_origem(c, 500)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 200, de_abrigo(c.a)).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 200), ("aberto", 100)]
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 300)
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", 300)  # o destino só ganha ao receber


def test_receber_o_parcial_deixa_o_destino_precisando_de_100_e_ok_fecha_o_resto(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    agua_sobrando_na_origem(c, 500)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    enviar(c, c.reg, pid, 200, de_abrigo(c.a))
    a_caminho = pedido(c, c.gb, c.b, "agua", "a_caminho")["id"]
    assert receber(c, c.gb, c.b, a_caminho).status_code == 200
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", 100)  # "precisa de" 100
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 100), ("recebido", 200)]
    marcar(c, c.gb, c.b, "agua", "ok", 50)
    assert estados(c, c.gb, c.b, "agua") == ["fechado", "recebido"]


# ── 3. fonte doador: só o destino muda, só na chegada ─────────────────
def test_doador_nao_mexe_em_nenhum_estoque_ao_enviar_e_o_destino_so_muda_ao_receber(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    agua_sobrando_na_origem(c, 500)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 300, DOADOR).status_code == 200
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", 300)
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 500)
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 300)]
    assert receber(c, c.gb, c.b, pedido(c, c.gb, c.b, "agua", "a_caminho")["id"]).status_code == 200
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", None)  # a marca é do gestor
    desfazer(c, c.gb, c.b, "agua")
    assert estoque(c, c.gb, c.b)["Água"] == (None, 300)
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 500)


# ── 4. o que faltava chega inteiro ─────────────────────────
def test_receber_exatamente_o_que_faltava_guarda_o_que_chegou_e_a_marca_do_gestor_fica(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    agua_sobrando_na_origem(c, 500)
    enviar_e_receber(c, 300, de_abrigo(c.a))
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", None)  # a marca é do gestor
    desfazer(c, c.gb, c.b, "agua")
    assert estoque(c, c.gb, c.b)["Água"] == (None, 300)
    assert estados(c, c.gb, c.b, "agua") == ["recebido"]


# ── 5. chegou mais do que faltava ─────────────────────────────────
def test_pedido_reduzido_com_o_envio_a_caminho_para_em_zero_e_tudo_o_que_chegou_vai_ao_estoque(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    enviar(c, c.reg, pid, 300, DOADOR)
    marcar(c, c.gb, c.b, "agua", "urgente", 100)  # em trânsito o gestor reduz o que precisa
    assert estados(c, c.gb, c.b, "agua") == ["a_caminho"]  # 100 - 300 a caminho: nada fica aberto
    assert receber(c, c.gb, c.b, pedido(c, c.gb, c.b, "agua", "a_caminho")["id"]).status_code == 200
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", None)  # a marca é do gestor
    desfazer(c, c.gb, c.b, "agua")
    assert estoque(c, c.gb, c.b)["Água"] == (None, 300)


# ── 6. receber numa linha que já está OK ou Sobrando ──────────────────
@pytest.mark.parametrize("status,antes,depois", [("ok", 50, 150), ("sobrando", 40, 140), ("ok", None, 100)])
def test_receber_numa_linha_ok_ou_sobrando_soma_o_que_chegou(cena, status, antes, depois):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    enviar(c, c.reg, pid, 100, DOADOR)
    marcar(c, c.gb, c.b, "agua", status, antes)  # o gestor já tinha resolvido por conta própria
    assert receber(c, c.gb, c.b, pedido(c, c.gb, c.b, "agua", "a_caminho")["id"]).status_code == 200
    assert estoque(c, c.gb, c.b)["Água"] == (status, depois)


# ── 7. regras do abrigo de origem ─────────────────────────────────────
def test_origem_fora_da_visao_do_regional_404_e_nada_muda(cena):
    c = cena
    cobrir(c.cli, c.reg2, CANOAS)  # com Canoas coberta por outro Regional, ela fica fora da visão do `regional`
    longe = novo_abrigo(c.cli, c.ga, "canoas", "Abrigo Fora da Visão Fictício")
    marcar(c, c.ga, longe, "agua", "sobrando", 500)
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 100, de_abrigo(longe)).status_code == 404
    assert estoque(c, c.ga, longe)["Água"] == ("sobrando", 500)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]


def test_origem_igual_ao_destino_422_e_nada_muda(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 100, de_abrigo(c.b)).status_code == 422
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", 300)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]


@pytest.mark.parametrize("status,quantidade", [("ok", 500), ("sobrando", 100), ("sobrando", None)])
def test_origem_sem_sobra_suficiente_409_e_nada_muda(cena, status, quantidade):
    c = cena
    marcar(c, c.ga, c.a, "agua", status, quantidade)
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 200, de_abrigo(c.a)).status_code == 409
    assert estoque(c, c.ga, c.a)["Água"] == (status, quantidade)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]


def test_origem_que_chega_a_exatamente_zero_deixa_de_estar_sobrando(cena):
    c = cena
    agua_sobrando_na_origem(c, 200)
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 200, de_abrigo(c.a)).status_code == 200
    assert estoque(c, c.ga, c.a)["Água"] == (None, 0)


# ── 8. profissionais e veículos: pedido que nunca vira estoque ────────
def test_ambulancia_nao_pode_vir_de_outro_abrigo_422(cena):
    c = cena
    marcar(c, c.gb, c.b, "ambulancia", "precisa", 3)
    pid = pedido(c, c.gb, c.b, "ambulancia", "aberto")["id"]
    assert enviar(c, c.reg, pid, 1, de_abrigo(c.a)).status_code == 422
    assert fila(c, c.gb, c.b, "ambulancia") == [("aberto", 3)]


def test_ambulancia_de_doador_nao_mexe_em_estoque_ao_enviar_e_a_necessidade_cai_ao_receber(cena):
    c = cena
    agua_sobrando_na_origem(c, 500)
    marcar(c, c.gb, c.b, "ambulancia", "precisa", 3)
    antes_a, antes_b = estoque(c, c.ga, c.a), estoque(c, c.gb, c.b)
    pid = pedido(c, c.gb, c.b, "ambulancia", "aberto")["id"]
    assert enviar(c, c.reg, pid, 1, DOADOR).status_code == 200
    assert (estoque(c, c.ga, c.a), estoque(c, c.gb, c.b)) == (antes_a, antes_b)
    assert fila(c, c.gb, c.b, "ambulancia") == [("a_caminho", 1), ("aberto", 2)]
    assert receber(c, c.gb, c.b, pedido(c, c.gb, c.b, "ambulancia", "a_caminho")["id"]).status_code == 200
    assert estoque(c, c.gb, c.b)["Ambulância"] == ("precisa", 2)


def test_ambulancia_recebida_ate_zerar_some_da_lista_do_abrigo(cena):
    c = cena
    marcar(c, c.gb, c.b, "ambulancia", "precisa", 2)
    desfazer(c, c.gb, c.b, "ambulancia")  # só o pedido, sem marca do gestor
    enviar_e_receber(c, 2, DOADOR, "ambulancia")
    assert "Ambulância" not in estoque(c, c.gb, c.b)
    assert estados(c, c.gb, c.b, "ambulancia") == ["recebido"]


# ── 9. escalar ────────────────────────────────────────────────────────
def test_escalar_grava_quem_e_quando_sem_mostrar_ao_gestor_e_escalar_de_novo_409(cena):
    from middleware.brasil import db
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert escalar(c, c.reg, pid).status_code == 200
    escalado = pedido(c, c.gb, c.b, "agua", "escalado")
    assert "escalado_por" not in escalado and escalado["escalado_em"]  # Q13: o gestor não vê o id do Regional
    conn = db.conectar(c.rotas.CFG)
    gravado = conn.execute("SELECT escalado_por FROM pedidos WHERE id=?", (pid,)).fetchone()[0]
    conn.close()
    assert gravado == c.reg
    assert escalar(c, c.reg, pid).status_code == 409
    assert fila(c, c.gb, c.b, "agua") == [("escalado", 300)]


def test_pedido_escalado_ainda_pode_ser_atendido_pelo_regional(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    escalar(c, c.reg, pid)
    assert enviar(c, c.reg, pid, 300, DOADOR).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 300)]


def test_envio_parcial_de_pedido_escalado_deixa_o_resto_escalado(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    escalar(c, c.reg, pid)
    assert enviar(c, c.reg, pid, 200, DOADOR).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 200), ("escalado", 100)]


def test_marcar_ok_fecha_o_pedido_escalado(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    escalar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"])
    marcar(c, c.gb, c.b, "agua", "ok", 10)
    assert estados(c, c.gb, c.b, "agua") == ["fechado"]


# ── 10. validação do envio ────────────────────────────────────────────
def test_enviar_mais_do_que_esta_aberto_409_e_nada_muda(cena):
    c = cena
    agua_sobrando_na_origem(c, 500)
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 301, de_abrigo(c.a)).status_code == 409
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 500)


@pytest.mark.parametrize("quantidade", [0, -5])
def test_enviar_quantidade_zero_ou_negativa_422(cena, quantidade):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, quantidade, DOADOR).status_code == 422
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]


def test_enviar_de_pedido_a_caminho_409(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    enviar(c, c.reg, pid, 300, DOADOR)  # a própria linha passou a a_caminho
    assert enviar(c, c.reg, pid, 100, DOADOR).status_code == 409
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 300)]


def test_enviar_de_pedido_recebido_409(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    enviar_e_receber(c, 300, DOADOR)
    assert enviar(c, c.reg, pid, 100, DOADOR).status_code == 409
    assert estados(c, c.gb, c.b, "agua") == ["recebido"]


def test_enviar_de_pedido_fechado_409(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    marcar(c, c.gb, c.b, "agua", "ok", 10)
    assert enviar(c, c.reg, pid, 100, DOADOR).status_code == 409
    assert estados(c, c.gb, c.b, "agua") == ["fechado"]


# ── 11. receber: só o gestor do destino ───────────────────────────────
def a_caminho_para_o_destino(c) -> int:
    agua_urgente_no_destino(c, 300)
    enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, DOADOR)
    return pedido(c, c.gb, c.b, "agua", "a_caminho")["id"]


def test_outro_gestor_nao_recebe_pedido_do_abrigo_alheio_404(cena):
    c = cena
    pid = a_caminho_para_o_destino(c)
    assert receber(c, c.ga, c.b, pid).status_code == 404
    assert estados(c, c.gb, c.b, "agua") == ["a_caminho"]
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", 300)


def test_receber_duas_vezes_409_e_o_estoque_so_muda_uma_vez(cena):
    c = cena
    pid = a_caminho_para_o_destino(c)
    assert receber(c, c.gb, c.b, pid).status_code == 200
    assert receber(c, c.gb, c.b, pid).status_code == 409
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", None)  # a marca é do gestor
    desfazer(c, c.gb, c.b, "agua")
    assert estoque(c, c.gb, c.b)["Água"] == (None, 300)


def test_receber_pedido_aberto_409(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert receber(c, c.gb, c.b, pid).status_code == 409
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", 300)


def test_receber_pedido_escalado_409(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    escalar(c, c.reg, pid)
    assert receber(c, c.gb, c.b, pid).status_code == 409
    assert estoque(c, c.gb, c.b)["Água"] == ("urgente", 300)


@pytest.mark.parametrize("perfil,status", [("regional", 404), ("regional_pendente", 403), ("voluntario", 403),
                                           ("ong", 403), ("admin", 404), (None, 401)])
def test_so_o_gestor_de_abrigo_usa_as_rotas_de_pedidos_do_abrigo(cena, perfil, status):
    c = cena
    pid = a_caminho_para_o_destino(c)
    h = como(c.ids[perfil]) if perfil else {}
    assert c.cli.get(f"/brasil/abrigos/{c.b}/pedidos", headers=h).status_code == status
    assert c.cli.post(f"/brasil/abrigos/{c.b}/pedidos/{pid}/receber", headers=h).status_code == status
    assert estados(c, c.gb, c.b, "agua") == ["a_caminho"]


# ── 12. cobertura do Regional ─────────────────────────────────────────
def test_regional_fora_da_visao_recebe_404_igual_ao_de_pedido_inexistente(cena):
    c = cena
    cobrir(c.cli, c.reg2, CANOAS)
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    for rota, corpo in (("enviar", {"envios": [{"quantidade": 100, "fonte": DOADOR}]}), ("escalar", None)):
        fora = c.cli.post(f"/brasil/regional/pedidos/{pid}/{rota}", json=corpo, headers=como(c.reg2))
        nada = c.cli.post(f"/brasil/regional/pedidos/999999/{rota}", json=corpo, headers=como(c.reg2))
        assert fora.status_code == 404, rota
        assert (fora.status_code, fora.json()) == (nada.status_code, nada.json()), rota
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]


def test_lista_do_regional_traz_so_pedidos_de_abrigos_da_visao_dele(cena):
    c = cena
    cobrir(c.cli, c.reg2, CANOAS)
    longe = novo_abrigo(c.cli, c.ga, "canoas", "Abrigo de Canoas Fictício")
    agua_urgente_no_destino(c, 300)
    marcar(c, c.ga, longe, "colchoes", "precisa", 20)
    assert {p["abrigo_id"] for p in pedidos_do_regional(c, c.reg)} == {c.b}
    assert {p["abrigo_id"] for p in pedidos_do_regional(c, c.reg2)} == {longe}


def test_lista_do_regional_traz_aberto_escalado_e_a_caminho_mas_nao_recebido_nem_fechado(cena):
    c = cena
    marcar(c, c.gb, c.b, "agua", "urgente", 300)  # fica aberto
    marcar(c, c.gb, c.b, "colchoes", "urgente", 20)  # será escalado
    marcar(c, c.gb, c.b, "cobertores", "urgente", 30)  # irá a caminho
    marcar(c, c.gb, c.b, "roupas", "urgente", 40)  # será recebido
    marcar(c, c.gb, c.b, "ferramentas", "urgente", 50)  # será fechado
    escalar(c, c.reg, pedido(c, c.gb, c.b, "colchoes", "aberto")["id"])
    enviar(c, c.reg, pedido(c, c.gb, c.b, "cobertores", "aberto")["id"], 30, DOADOR)
    enviar_e_receber(c, 40, DOADOR, "roupas")
    tirar(c, c.gb, c.b, "ferramentas")
    visiveis = {(p["item_id"], p["estado"]) for p in pedidos_do_regional(c, c.reg)}
    assert visiveis == {(item(c, "agua"), "aberto"), (item(c, "colchoes"), "escalado"),
                        (item(c, "cobertores"), "a_caminho")}


ROTAS_DO_REGIONAL = [("GET", "/brasil/regional/pedidos", None),
                     ("POST", "/brasil/regional/pedidos/{p}/enviar", {"envios": [{"quantidade": 100, "fonte": DOADOR}]}),
                     ("POST", "/brasil/regional/pedidos/{p}/escalar", None)]


@pytest.mark.parametrize("perfil,status", [("regional_pendente", 403), ("gestor", 403), ("voluntario", 403),
                                           ("ong", 403), ("admin", 403), (None, 401)])
def test_rotas_de_pedidos_do_regional_so_para_o_regional_confirmado(cena, perfil, status):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    h = como(c.ids[perfil]) if perfil else {}
    for metodo, rota, corpo in ROTAS_DO_REGIONAL:
        r = c.cli.request(metodo, rota.format(p=pid), json=corpo, headers=h)
        assert r.status_code == status, (metodo, rota, r.status_code)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]


# ── 13. concorrência: dois Regionais, um só envio ─────────────────────
@pytest.mark.parametrize("nome_busca,nome", [("agua", "Água"), ("colchoes", "Colchões"), ("cobertores", "Cobertores"),
                                              ("alimentos", "Alimentos"), ("roupas", "Roupas")])  # 5 rodadas da corrida
def test_dois_regionais_enviando_ao_mesmo_tempo_so_um_envio_vale(cena, nome_busca, nome):
    """O pedido aberto é de 300 e cada Regional manda 200: a conferência "não mandar mais do que está aberto" tem
    de estar na mesma transação da gravação. A origem tem 500, então só essa conferência impede os dois envios."""
    from fastapi.testclient import TestClient
    c = cena
    cobrir(c.cli, c.reg2, POA)  # município dividido: os dois confirmados veem o mesmo pedido
    marcar(c, c.ga, c.a, nome_busca, "sobrando", 500)
    marcar(c, c.gb, c.b, nome_busca, "urgente", 300)
    pid = pedido(c, c.gb, c.b, nome_busca, "aberto")["id"]
    barreira = threading.Barrier(2)
    respostas, erros = {}, []

    def mandar(quem):
        try:
            cliente = TestClient(c.cli.app)  # um cliente (e uma conexão com o banco por pedido) para cada thread
            barreira.wait(timeout=10)
            r = cliente.post(f"/brasil/regional/pedidos/{pid}/enviar",
                             json={"envios": [{"quantidade": 200, "fonte": de_abrigo(c.a)}]}, headers=como(quem))
            respostas[quem] = r.status_code
        except Exception as e:  # a thread não pode morrer calada: a causa vai para `erros`, conferido abaixo
            erros.append(repr(e))

    threads = [threading.Thread(target=mandar, args=(quem,)) for quem in (c.reg, c.reg2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert erros == []
    assert sorted(respostas.values()) == [200, 409]
    assert fila(c, c.gb, c.b, nome_busca) == [("aberto", 100), ("aguardando_saida", 200)]
    assert estoque(c, c.ga, c.a)[nome] == ("sobrando", 500)  # só cai no "Saiu" (ADR 0020)


@pytest.mark.parametrize("nome_busca", ["agua", "colchoes", "cobertores", "alimentos", "roupas"])  # 5 rodadas da corrida
def test_gestor_pedindo_o_mesmo_item_duas_vezes_ao_mesmo_tempo_deixa_um_so_pedido_aberto(cena, nome_busca):
    """Regra do produto (2026-12-14): só um pedido aberto (ou escalado) por (abrigo, item). A regra mora no código, não
    num índice do banco, então a conferência e a gravação têm de estar na mesma transação. Os dois toques têm
    quantidades diferentes (300 e 400) para o pedido que sobra ser de uma delas, sem somar nem duplicar."""
    from fastapi.testclient import TestClient
    c = cena
    iid = item(c, nome_busca)
    barreira = threading.Barrier(2)
    respostas, erros = [], []

    def pedir(quantidade):
        try:
            cliente = TestClient(c.cli.app)  # um cliente (e uma conexão com o banco por pedido) para cada thread
            barreira.wait(timeout=10)
            r = cliente.put(f"/brasil/abrigos/{c.b}/estoque/{iid}/pedido", json={"quantidade": quantidade}, headers=como(c.gb))
            respostas.append(r.status_code)
        except Exception as e:  # a thread não pode morrer calada: a causa vai para `erros`, conferido abaixo
            erros.append(repr(e))

    threads = [threading.Thread(target=pedir, args=(q,)) for q in (300, 400)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert erros == []
    assert respostas == [200, 200]
    abertos = [p for p in historico(c, c.gb, c.b, nome_busca) if p["estado"] == "aberto"]
    assert len(abertos) == 1, abertos
    assert abertos[0]["quantidade"] in (300, 400)


# ── 14. nenhum nome de abrigado chega ao Regional ─────────────────────
def test_nenhuma_resposta_de_pedidos_ao_regional_tem_nome_de_abrigado(cena):
    c = cena
    na_origem = [{"nome": NOMES[0], "nome_mae": NOMES[1], "cpf": CPF}]
    no_destino = [{"nome": NOMES[2], "nome_mae": NOMES[3]}]
    for gestor, aid, pessoas in ((c.ga, c.a, na_origem), (c.gb, c.b, no_destino)):
        chegada = c.cli.post(f"/brasil/abrigos/{aid}/chegadas", json={"pessoas": pessoas}, headers=como(gestor))
        assert chegada.status_code == 200 and pessoas[0]["nome"] in chegada.text  # o dado existe; só não chega ao Regional
    agua_sobrando_na_origem(c, 500)
    agua_urgente_no_destino(c, 300)
    marcar(c, c.gb, c.b, "colchoes", "urgente", 20)
    assert pedidos_do_regional(c, c.reg)  # a lista tem pedidos: a ausência dos nomes não é por vazio
    r_enviar = enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 200, de_abrigo(c.a))
    r_escalar = escalar(c, c.reg, pedido(c, c.gb, c.b, "colchoes", "aberto")["id"])
    assert (r_enviar.status_code, r_escalar.status_code) == (200, 200)
    lista = c.cli.get("/brasil/regional/pedidos", headers=como(c.reg)).text
    tudo = "\n".join([lista, r_enviar.text, r_escalar.text])
    assert [d for d in (*NOMES, CPF, "123.456.789-09") if d in tudo] == []


# ── 15. o Regional não tem pista de um abrigo fora da visão dele ──────
def test_regional_nao_ve_o_id_do_abrigo_de_origem_fora_da_visao_dele(cena):
    c = cena
    cobrir(c.cli, c.reg, POA, CANOAS)  # Canoas só o `regional` cobre: o abrigo de lá é invisível ao `regional2`
    cobrir(c.cli, c.reg2, POA)  # Porto Alegre é dividida: o destino é visto pelos dois
    origem = novo_abrigo(c.cli, c.ga, "canoas", "Abrigo de Canoas Fictício")
    marcar(c, c.ga, origem, "agua", "sobrando", 500)
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 300, de_abrigo(origem)).status_code == 200
    do_reg2 = [p for p in pedidos_do_regional(c, c.reg2) if p["id"] == pid]
    assert [(p["estado"], p["fonte_tipo"], p["fonte_abrigo_id"]) for p in do_reg2] == [("a_caminho", "abrigo", None)]
    assert "Abrigo de Canoas Fictício" not in str(do_reg2)
    do_reg = [p for p in pedidos_do_regional(c, c.reg) if p["id"] == pid]
    assert [(p["estado"], p["fonte_tipo"], p["fonte_abrigo_id"]) for p in do_reg] == [("a_caminho", "abrigo", origem)]


# ── 16. item tirado da lista com o pedido a caminho ───────────────────
def test_item_tirado_da_lista_com_o_pedido_a_caminho_volta_a_lista_ao_receber(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 300, DOADOR).status_code == 200
    tirar(c, c.gb, c.b, "agua")
    assert "Água" not in estoque(c, c.gb, c.b)
    assert receber(c, c.gb, c.b, pedido(c, c.gb, c.b, "agua", "a_caminho")["id"]).status_code == 200
    assert estoque(c, c.gb, c.b)["Água"] == (None, 300)


def test_ambulancia_tirada_da_lista_com_o_pedido_a_caminho_continua_fora_da_lista_ao_receber(cena):
    c = cena
    marcar(c, c.gb, c.b, "ambulancia", "precisa", 1)
    pid = pedido(c, c.gb, c.b, "ambulancia", "aberto")["id"]
    assert enviar(c, c.reg, pid, 1, DOADOR).status_code == 200
    tirar(c, c.gb, c.b, "ambulancia")
    assert receber(c, c.gb, c.b, pedido(c, c.gb, c.b, "ambulancia", "a_caminho")["id"]).status_code == 200
    assert "Ambulância" not in estoque(c, c.gb, c.b)
    assert estados(c, c.gb, c.b, "ambulancia") == ["recebido"]


# ── 17. Q13: o gestor do abrigo vê a fonte como texto, nunca o id do Regional nem o do abrigo de origem ──
ESCONDIDOS_DO_GESTOR = ("enviado_por", "escalado_por", "fonte_abrigo_id", "fonte_nome", "fonte_tipo")


def test_gestor_ve_a_fonte_doador_como_texto_no_pedido_a_caminho(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    assert enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, DOADOR).status_code == 200
    assert pedido(c, c.gb, c.b, "agua", "a_caminho").get("fonte") == "Doador: Doador Fictício"


def test_gestor_ve_a_fonte_doador_como_texto_na_resposta_de_receber(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, DOADOR)
    r = receber(c, c.gb, c.b, pedido(c, c.gb, c.b, "agua", "a_caminho")["id"])
    assert r.status_code == 200
    assert r.json()["pedido"].get("fonte") == "Doador: Doador Fictício"


def test_gestor_ve_abrigo_comum_de_origem_so_como_outro_abrigo_da_regiao_sem_nome_nem_id(cena):
    c = cena
    agua_sobrando_na_origem(c, 500)
    agua_urgente_no_destino(c, 300)
    assert enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, de_abrigo(c.a)).status_code == 200
    lista = c.cli.get(f"/brasil/abrigos/{c.b}/pedidos", headers=como(c.gb))
    a_caminho = pedido(c, c.gb, c.b, "agua", "a_caminho")
    assert a_caminho.get("fonte") == "Outro abrigo da região"
    assert "fonte_abrigo_id" not in a_caminho
    r = receber(c, c.gb, c.b, a_caminho["id"])
    assert r.json()["pedido"].get("fonte") == "Outro abrigo da região"
    assert "Abrigo Origem Fictício" not in lista.text
    assert "Abrigo Origem Fictício" not in r.text


def test_origem_sensivel_aparece_ao_gestor_so_como_outro_abrigo_da_regiao_sem_o_nome(cena):
    c = cena
    secreto = novo_abrigo(c.cli, c.ga, "poa", "Casa Abrigo Sigilosa Fictícia", sensivel=True)
    aprovado = c.cli.post(f"/brasil/admin/sensiveis/{c.reg}/{secreto}/aprovar", headers=como(c.ids["admin"]))
    assert aprovado.status_code == 200, aprovado.text  # sem aprovação do admin o Regional nem vê o abrigo sensível
    marcar(c, c.ga, secreto, "agua", "sobrando", 500)
    agua_urgente_no_destino(c, 300)
    assert enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, de_abrigo(secreto)).status_code == 200
    lista = c.cli.get(f"/brasil/abrigos/{c.b}/pedidos", headers=como(c.gb))
    assert [p.get("fonte") for p in lista.json() if p["estado"] == "a_caminho"] == ["Outro abrigo da região"]
    chegada = receber(c, c.gb, c.b, pedido(c, c.gb, c.b, "agua", "a_caminho")["id"])
    assert chegada.json()["pedido"].get("fonte") == "Outro abrigo da região"
    assert [n for n in ("Casa Abrigo Sigilosa", "Sigilosa") if n in lista.text + chegada.text] == []


def test_gestor_ve_o_centro_de_distribuicao_pelo_nome(cena):
    """A API ainda recusa 'centro' (422), então a linha entra direto no banco, como os outros testes do módulo fazem."""
    from middleware.brasil import db
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    conn = db.conectar(c.rotas.CFG)
    conn.execute("UPDATE pedidos SET estado='a_caminho', fonte_tipo='centro', fonte_nome='Centro Fictício Norte' "
                 "WHERE id=?", (pid,))
    conn.commit()
    conn.close()
    a_caminho = pedido(c, c.gb, c.b, "agua", "a_caminho")
    assert a_caminho.get("fonte") == "Centro de distribuição: Centro Fictício Norte"
    assert "fonte_nome" not in a_caminho


def test_pedido_aberto_ou_escalado_nao_tem_fonte_na_visao_do_gestor(cena):
    c = cena
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    marcar(c, c.gb, c.b, "colchoes", "urgente", 20)
    escalar(c, c.reg, pedido(c, c.gb, c.b, "colchoes", "aberto")["id"])
    aberto, escalado = pedido(c, c.gb, c.b, "agua", "aberto"), pedido(c, c.gb, c.b, "colchoes", "escalado")
    assert [("fonte" in p, p.get("fonte")) for p in (aberto, escalado)] == [(True, None), (True, None)]


def test_visao_do_gestor_nunca_traz_id_de_regional_nem_do_abrigo_de_origem_em_nenhum_estado(cena):
    c = cena
    agua_sobrando_na_origem(c, 500)
    marcar(c, c.ga, c.a, "cobertores", "sobrando", 500)
    agua_urgente_no_destino(c, 300)  # fica aberto
    marcar(c, c.gb, c.b, "colchoes", "urgente", 20)  # será escalado
    marcar(c, c.gb, c.b, "cobertores", "urgente", 30)  # irá a caminho de um abrigo
    marcar(c, c.gb, c.b, "roupas", "urgente", 40)  # será recebido de um doador
    escalar(c, c.reg, pedido(c, c.gb, c.b, "colchoes", "aberto")["id"])
    enviar(c, c.reg, pedido(c, c.gb, c.b, "cobertores", "aberto")["id"], 30, de_abrigo(c.a))
    enviar(c, c.reg, pedido(c, c.gb, c.b, "roupas", "aberto")["id"], 40, DOADOR)
    chegada = receber(c, c.gb, c.b, pedido(c, c.gb, c.b, "roupas", "a_caminho")["id"])
    lista = c.cli.get(f"/brasil/abrigos/{c.b}/pedidos", headers=como(c.gb)).json()
    assert {p["estado"] for p in lista} == {"aberto", "escalado", "a_caminho", "recebido"}
    assert [(p["estado"], k) for p in [*lista, chegada.json()["pedido"]] for k in ESCONDIDOS_DO_GESTOR if k in p] == []


def test_enviar_grava_o_regional_que_enviou_sem_mostrar_ao_gestor(cena):
    from middleware.brasil import db
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 300, DOADOR).status_code == 200
    conn = db.conectar(c.rotas.CFG)
    gravado = conn.execute("SELECT enviado_por FROM pedidos WHERE id=?", (pid,)).fetchone()[0]
    conn.close()
    assert gravado == c.reg
    assert "enviado_por" not in pedido(c, c.gb, c.b, "agua", "a_caminho")


# ── 18. campos fechados (ADR 0011/0012): uma coluna nova no SQL não chega a nenhum público sem querer ──
COMUNS = {"id", "abrigo_id", "abrigo_nome", "item_id", "item_nome", "unidade", "so_necessidade", "prioridade",
          "quantidade", "estado", "criado_em", "enviado_em", "escalado_em", "recebido_em", "fechado_em",
          "prazo", "chegou_ate", "recebida"}
CAMPOS_DO_REGIONAL = COMUNS | {"fonte_tipo", "fonte_abrigo_id", "fonte_nome", "fonte"}
CAMPOS_DO_GESTOR = COMUNS | {"fonte"}


def test_visao_do_regional_tem_exatamente_os_campos_combinados_na_lista_e_nas_respostas(cena):
    c = cena
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    marcar(c, c.gb, c.b, "colchoes", "urgente", 20)
    lista = pedidos_do_regional(c, c.reg)
    enviado = enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, DOADOR)
    escalado = escalar(c, c.reg, pedido(c, c.gb, c.b, "colchoes", "aberto")["id"])
    assert (enviado.status_code, escalado.status_code) == (200, 200)
    assert len(lista) == 2
    assert [set(p) for p in [*lista, enviado.json(), escalado.json()]] == [CAMPOS_DO_REGIONAL] * 4


def test_visao_do_gestor_tem_exatamente_os_campos_combinados_na_lista_e_em_receber(cena):
    c = cena
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    marcar(c, c.gb, c.b, "colchoes", "urgente", 20)
    enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, DOADOR)
    chegada = receber(c, c.gb, c.b, pedido(c, c.gb, c.b, "agua", "a_caminho")["id"])
    lista = c.cli.get(f"/brasil/abrigos/{c.b}/pedidos", headers=como(c.gb)).json()
    assert chegada.status_code == 200
    assert len(lista) == 2
    assert [set(p) for p in [*lista, chegada.json()["pedido"]]] == [CAMPOS_DO_GESTOR] * 3


# ── 19. receber devolve o pedido e o item como ficou, relido na mesma transação (Q15) ────
def item_agora(r):
    """O `item_agora` da resposta de receber (o cartão do item), como (status, quantidade)."""
    assert r.status_code == 200, r.text
    return marcacao.resumido(r.json()["item_agora"])


def receber_a_caminho(c, nome_busca="agua"):
    return receber(c, c.gb, c.b, pedido(c, c.gb, c.b, nome_busca, "a_caminho")["id"])


def test_receber_devolve_o_pedido_recebido_e_o_cartao_do_item_como_ficou(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, DOADOR)
    r = receber_a_caminho(c)
    assert r.status_code == 200
    assert set(r.json()) == {"pedido", "item_agora"}
    assert r.json()["pedido"].get("estado") == "recebido"
    agora = c.cli.get(f"/brasil/abrigos/{c.b}/estoque", headers=como(c.gb)).json()
    assert r.json()["item_agora"]["estoque"] == 300 and set(r.json()["item_agora"]) == set(agora[0])


@pytest.mark.parametrize("status", ["urgente", "precisa"])
def test_receber_parte_do_pedido_devolve_o_item_ainda_com_o_que_falta(cena, status):
    c = cena
    marcar(c, c.gb, c.b, "agua", status, 300)
    enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 200, DOADOR)
    assert item_agora(receber_a_caminho(c)) == (status, 100)


def test_receber_exatamente_o_que_faltava_devolve_o_que_chegou(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, DOADOR)
    assert item_agora(receber_a_caminho(c)) == ("urgente", None)  # a marca é do gestor
    desfazer(c, c.gb, c.b, "agua")
    assert estoque(c, c.gb, c.b)["Água"] == (None, 300)


def test_receber_mais_do_que_faltava_devolve_tudo_o_que_chegou(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, DOADOR)
    marcar(c, c.gb, c.b, "agua", "urgente", 100)  # em trânsito o gestor reduz o que precisa
    assert item_agora(receber_a_caminho(c)) == ("urgente", None)  # a marca é do gestor
    desfazer(c, c.gb, c.b, "agua")
    assert estoque(c, c.gb, c.b)["Água"] == (None, 300)


@pytest.mark.parametrize("status,antes,depois", [("ok", 50, 150), ("sobrando", 40, 140), ("ok", None, 100)])
def test_receber_numa_linha_ok_ou_sobrando_devolve_a_soma(cena, status, antes, depois):
    c = cena
    agua_urgente_no_destino(c, 300)
    enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 100, DOADOR)
    marcar(c, c.gb, c.b, "agua", status, antes)
    assert item_agora(receber_a_caminho(c)) == (status, depois)


def test_item_que_nao_se_usava_volta_com_a_quantidade_que_chegou(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, DOADOR)
    tirar(c, c.gb, c.b, "agua")
    assert item_agora(receber_a_caminho(c)) == (None, 300)


def test_ambulancia_que_nao_se_usa_continua_sem_status_nem_quantidade(cena):
    c = cena
    marcar(c, c.gb, c.b, "ambulancia", "precisa", 1)
    enviar(c, c.reg, pedido(c, c.gb, c.b, "ambulancia", "aberto")["id"], 1, DOADOR)
    tirar(c, c.gb, c.b, "ambulancia")
    assert item_agora(receber_a_caminho(c, "ambulancia")) == (None, None)


def test_ambulancia_recebida_ate_zerar_fica_sem_status_nem_quantidade(cena):
    c = cena
    marcar(c, c.gb, c.b, "ambulancia", "precisa", 1)
    desfazer(c, c.gb, c.b, "ambulancia")  # só o pedido, sem marca do gestor
    enviar(c, c.reg, pedido(c, c.gb, c.b, "ambulancia", "aberto")["id"], 1, DOADOR)
    assert item_agora(receber_a_caminho(c, "ambulancia")) == (None, None)


@pytest.mark.parametrize("status", ["urgente", "precisa"])
def test_urgencia_marcada_sem_pedido_continua_ao_receber(cena, status):
    c = cena
    agua_urgente_no_destino(c, 300)
    enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 300, DOADOR)
    marcar(c, c.gb, c.b, "agua", status, None)  # em trânsito o gestor desiste do pedido
    assert item_agora(receber_a_caminho(c)) == (status, None)
    assert estoque(c, c.gb, c.b)["Água"] == (status, None)


# ── 20. o Regional vê a fonte em texto: na visão, o nome da origem; fora, "Outro abrigo da região" ──
def fonte_do_regional(c, uid, pid) -> str | None:
    achados = [p for p in pedidos_do_regional(c, uid) if p["id"] == pid]
    assert len(achados) == 1, achados
    assert "fonte" in achados[0], sorted(achados[0])
    return achados[0]["fonte"]


def test_regional_ve_o_doador_pelo_nome_na_lista_e_na_resposta_de_enviar(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    enviado = enviar(c, c.reg, pid, 300, DOADOR)
    assert enviado.status_code == 200
    assert enviado.json().get("fonte") == "Doador: Doador Fictício"
    assert fonte_do_regional(c, c.reg, pid) == "Doador: Doador Fictício"


def test_regional_ve_o_abrigo_de_origem_da_visao_dele_pelo_nome(cena):
    c = cena
    agua_sobrando_na_origem(c, 500)
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    enviado = enviar(c, c.reg, pid, 300, de_abrigo(c.a))
    assert enviado.status_code == 200
    assert enviado.json().get("fonte") == "Outro abrigo: Abrigo Origem Fictício"
    assert fonte_do_regional(c, c.reg, pid) == "Outro abrigo: Abrigo Origem Fictício"


def test_regional_ve_o_abrigo_de_origem_fora_da_visao_dele_so_como_outro_abrigo_da_regiao(cena):
    c = cena
    cobrir(c.cli, c.reg, POA, CANOAS)  # Canoas só o `regional` cobre
    cobrir(c.cli, c.reg2, POA)  # Porto Alegre é dividida: o destino é visto pelos dois
    origem = novo_abrigo(c.cli, c.ga, "canoas", "Abrigo de Canoas Fictício")
    marcar(c, c.ga, origem, "agua", "sobrando", 500)
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 300, de_abrigo(origem)).status_code == 200
    assert fonte_do_regional(c, c.reg2, pid) == "Outro abrigo da região"
    assert "Abrigo de Canoas Fictício" not in c.cli.get("/brasil/regional/pedidos", headers=como(c.reg2)).text


def test_origem_sensivel_aprovada_so_para_um_regional_aparece_ao_outro_sem_o_nome(cena):
    c = cena
    cobrir(c.cli, c.reg2, POA)  # Porto Alegre é dividida: o destino é visto pelos dois
    secreto = novo_abrigo(c.cli, c.ga, "poa", "Casa Abrigo Sigilosa Fictícia", sensivel=True)
    aprovado = c.cli.post(f"/brasil/admin/sensiveis/{c.reg}/{secreto}/aprovar", headers=como(c.ids["admin"]))
    assert aprovado.status_code == 200, aprovado.text  # aprovado só para `regional`; `regional2` não vê o abrigo
    marcar(c, c.ga, secreto, "agua", "sobrando", 500)
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 300, de_abrigo(secreto)).status_code == 200
    assert fonte_do_regional(c, c.reg, pid) == "Outro abrigo: Casa Abrigo Sigilosa Fictícia"
    assert fonte_do_regional(c, c.reg2, pid) == "Outro abrigo da região"
    assert "Sigilosa" not in c.cli.get("/brasil/regional/pedidos", headers=como(c.reg2)).text


def test_regional_ve_o_centro_de_distribuicao_pelo_nome(cena):
    """A API ainda recusa 'centro' (422), então a linha entra direto no banco, como no teste do gestor."""
    from middleware.brasil import db
    c = cena
    agua_urgente_no_destino(c, 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    conn = db.conectar(c.rotas.CFG)
    conn.execute("UPDATE pedidos SET estado='a_caminho', fonte_tipo='centro', fonte_nome='Centro Fictício Norte' "
                 "WHERE id=?", (pid,))
    conn.commit()
    conn.close()
    assert fonte_do_regional(c, c.reg, pid) == "Centro de distribuição: Centro Fictício Norte"


def test_pedido_aberto_ou_escalado_tem_fonte_nula_na_lista_do_regional(cena):
    c = cena
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    marcar(c, c.gb, c.b, "colchoes", "urgente", 20)
    escalado = pedido(c, c.gb, c.b, "colchoes", "aberto")["id"]
    assert escalar(c, c.reg, escalado).status_code == 200
    aberto = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert fonte_do_regional(c, c.reg, aberto) is None
    assert fonte_do_regional(c, c.reg, escalado) is None
