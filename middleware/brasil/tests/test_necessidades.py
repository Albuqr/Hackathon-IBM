"""Necessidades do Regional (ADR 0021): a ordem, as origens sugeridas, vários envios de uma vez, a contagem e o pedido do
Regional. Pela API, na `cena` do test_pedidos com o relógio injetado; as pessoas entram direto no banco."""
import sqlite3
from datetime import timedelta

import pytest

from middleware.brasil import cartoes, db
from middleware.brasil.necessidades import sugerir

from . import test_envio_com_saida, test_pedidos
from .test_centros import de_centro, executar, novo_centro
from .test_envio_com_saida import AGORA, DUAS_HORAS, UM_DIA, chegou, litros, mandar, recusar
from .test_pedidos import CANOAS, DOADOR, POA, cobrir, como, de_abrigo, escalar, fila, item, marcar, novo_abrigo, pedido, tirar

cena, c = test_pedidos.cena, test_envio_com_saida.c
MINUTO = timedelta(minutes=1)


# ── ajudantes ──────────────────────────────────────────────────────────
def necessidades(c, uid=None) -> dict:
    r = c.cli.get("/brasil/regional/necessidades", headers=como(uid or c.reg))
    assert r.status_code == 200, r.text
    return r.json()


def lista(c, uid=None) -> list[dict]:
    return necessidades(c, uid)["necessidades"]


def da_agua(c) -> dict:
    [n] = [n for n in lista(c) if n["item_nome"] == "Água"]
    return n


def pessoas(c, aid, quantas, extra="[]"):
    for _ in range(quantas):
        executar(c, "INSERT INTO abrigados (abrigo_id, nome, nome_mae, nome_busca, entrada_em, necessidades) VALUES (?,?,?,?,?,?)",
                 aid, "Pessoa Fictícia", "Mãe Fictícia", "pessoa ficticia", (AGORA - UM_DIA).isoformat(), extra)


def mover(c, aid, km_ao_norte):
    """Põe o lugar a tantos km do destino, que fica no ponto de Porto Alegre."""
    executar(c, "UPDATE abrigos SET lat = -30.0346 + ? / 111.195 WHERE id=?", km_ao_norte, aid)


def origem(c, nome, km, sobra, nome_busca="agua") -> int:
    aid = novo_abrigo(c.cli, c.ga, "poa", nome)
    mover(c, aid, km)
    marcar(c, c.ga, aid, nome_busca, "sobrando", sobra)
    return aid


def do_regional(c, aid, nome_busca, acao, quantidade, uid=None):
    return c.cli.put(f"/brasil/regional/abrigos/{aid}/estoque/{item(c, nome_busca)}/{acao}",
                     json={"quantidade": quantidade}, headers=como(uid or c.reg))


def enviar_varios(c, pid, *envios, uid=None):
    return c.cli.post(f"/brasil/regional/pedidos/{pid}/enviar", headers=como(uid or c.reg),
                      json={"envios": [{"quantidade": q, "fonte": f} for q, f in envios]})


def da_ong(c) -> int:
    """Um abrigo que a ONG criou e que ainda não tem gestor."""
    r = c.cli.post("/brasil/ong/abrigos", headers=como(c.ids["ong"]),
                   json={"nome": "Abrigo da ONG Fictício", "endereco": "Rua de Teste, 9", "lat": -30.0346, "lon": -51.2177,
                         "capacidade": 40, "tipo": "temporario", "ativo": True, "sensivel": False})
    assert r.status_code == 200, r.text
    return r.json()["id"]


# ── a divisão entre origens ────────────────────────────────────────────
def cedem(*quanto):
    return [{"id": i, "cede": q} for i, q in enumerate(quanto)]


@pytest.mark.parametrize("falta, origens, manda, aberto", [
    (1200, (500, 400), [(0, 500), (1, 400)], 300),  # o exemplo do handoff
    (300, (100, 500, 900), [(1, 300)], 0),  # a mais perto que cobre tudo sozinha, mesmo com outra mais perto
    (300, (100, 100, 100, 100), [(0, 100), (1, 100), (2, 100)], 0),
    (900, (100, 200, 300, 800), [(0, 100), (1, 200), (2, 300)], 300),  # no máximo três, da mais perto para a mais longe
    (150, (100, 100, 100), [(0, 100), (1, 50)], 0),  # para quando fecha a conta
    (0.3, (0.1, 0.2), [(0, 0.1), (1, 0.2)], 0),  # sem sobra de arredondamento
    (50, (), [], 50),
])
def test_divide_a_falta_entre_as_origens(falta, origens, manda, aberto):
    sugeridas, em_aberto = sugerir(falta, cedem(*origens))
    assert ([(o["id"], o["quantidade"]) for o in sugeridas], em_aberto) == (manda, aberto)


def test_sugere_as_duas_origens_por_distancia_e_diz_o_que_fica_em_aberto(c):
    perto = origem(c, "Origem Perto Fictícia", 4, 500)
    centro = novo_centro(c, c.reg)
    mover(c, centro, 9)
    marcar(c, c.reg, centro, "agua", "ok", 400)
    marcar(c, c.gb, c.b, "agua", "urgente", 1200)
    n = da_agua(c)
    assert [(o["tipo"], o["id"], o["quantidade"], o["km"]) for o in n["origens"]] == [
        ("abrigo", perto, 500, 4.0), ("centro", centro, 400, 9.0)]
    assert (n["quantidade"], n["em_aberto"], n["abrigo_id"], n["status"]) == (1200, 300, c.b, "urgente")


def test_so_sugere_quem_pode_mesmo_ceder(c):
    """Fora: o próprio destino, a contagem com mais de 2 dias, o centro inativo e o que já aguarda saída."""
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    velho = origem(c, "Origem Velha Fictícia", 2, 900)
    centro = novo_centro(c, c.reg)
    marcar(c, c.reg, centro, "agua", "ok", 900)
    executar(c, "UPDATE abrigos SET ativo=0 WHERE id=?", centro)
    c.relogio.agora += timedelta(days=2)
    assert [o["id"] for o in da_agua(c)["origens"]] == [velho]
    c.relogio.agora += MINUTO
    assert da_agua(c)["origens"] == []


def test_so_pedido_nao_tem_origem_sugerida(c):
    marcar(c, c.gb, c.b, "bombeiros", "urgente", 4)
    [n] = lista(c)
    assert (n["tipo_item"], n["origens"], n["em_aberto"]) == ("so_pedido", [], 4)


# ── a ordem ────────────────────────────────────────────────────────────
def test_ordem_status_depois_pessoas_depois_espera(c):
    cheio = novo_abrigo(c.cli, c.gb, "poa", "Abrigo Cheio Fictício")
    pessoas(c, cheio, 5)
    pessoas(c, c.b, 2)
    marcar(c, c.gb, c.b, "bombeiros", "urgente", 2)
    marcar(c, c.gb, c.b, "policia", "urgente", 2)
    marcar(c, c.gb, cheio, "bombeiros", "urgente", 2)
    marcar(c, c.gb, cheio, "policia", "precisa", 2)
    executar(c, "UPDATE pedidos SET criado_em='2026-12-01 10:00:00' WHERE abrigo_id=? AND item_id=?", c.b, item(c, "policia"))
    assert [(n["abrigo_id"], n["item_nome"], n["status"], n["pessoas"]) for n in lista(c)] == [
        (cheio, "Bombeiros", "urgente", 5), (c.b, "Polícia", "urgente", 2), (c.b, "Bombeiros", "urgente", 2),
        (cheio, "Polícia", "precisa", 5)]


def test_no_item_por_pessoa_conta_so_quem_esta_sem(c):
    pessoas(c, c.b, 10)
    marcar(c, c.gb, c.b, "colchoes", "urgente", 10)
    r = c.cli.put(f"/brasil/abrigos/{c.b}/estoque/{item(c, 'colchoes')}/contagem", json={"quantidade": 7}, headers=como(c.gb))
    assert r.status_code == 200
    [n] = lista(c)
    assert (n["item_nome"], n["pessoas"]) == ("Colchões", 3)


def test_o_escalado_continua_na_lista_e_o_que_ja_vem_nao(c):
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    marcar(c, c.gb, c.b, "roupas", "urgente", 20)
    assert escalar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"]).status_code == 200
    assert enviar_varios(c, pedido(c, c.gb, c.b, "roupas", "aberto")["id"], (20, DOADOR)).status_code == 200
    assert [(n["item_nome"], n["estado"]) for n in lista(c)] == [("Água", "escalado")]


# ── o que falta sem pedido ─────────────────────────────────────────────
def contar(c, uid, aid, nome_busca, quantidade):
    r = c.cli.put(f"/brasil/abrigos/{aid}/estoque/{item(c, nome_busca)}/contagem", json={"quantidade": quantidade}, headers=como(uid))
    assert r.status_code == 200, r.text


def sem_pedido(c, uid=None) -> list[tuple]:
    return [(s["abrigo_id"], [(i["nome"], i["status"]) for i in s["itens"]]) for s in necessidades(c, uid)["sem_pedido"]]


def test_falta_que_ninguem_pediu_aparece_a_parte_e_some_quando_alguem_pede(c):
    pessoas(c, c.b, 10)
    contar(c, c.gb, c.b, "colchoes", 2)
    assert (lista(c), sem_pedido(c)) == ([], [(c.b, [("Colchões", "urgente")])])
    marcar(c, c.gb, c.b, "colchoes", "urgente", 8)
    assert ([n["item_nome"] for n in lista(c)], sem_pedido(c)) == (["Colchões"], [])
    # a caminho também já foi pedido
    assert enviar_varios(c, pedido(c, c.gb, c.b, "colchoes", "aberto")["id"], (8, DOADOR)).status_code == 200
    assert (lista(c), sem_pedido(c)) == ([], [])


def test_sem_pedido_vem_do_pior_e_com_mais_pessoas_e_so_do_que_o_regional_ve(c):
    cheio = novo_abrigo(c.cli, c.gb, "poa", "Abrigo Cheio Fictício")
    fechado = novo_abrigo(c.cli, c.gb, "poa", "Abrigo Fechado Fictício")
    protegido = novo_abrigo(c.cli, c.ga, "poa", "Casa Protegida Fictícia", sensivel=True)
    for uid, aid, quantas in ((c.gb, c.b, 5), (c.gb, cheio, 8), (c.gb, fechado, 9), (c.ga, protegido, 9)):
        pessoas(c, aid, quantas)
        contar(c, uid, aid, "colchoes", 0)
    contar(c, c.gb, c.b, "cobertores", 5)
    executar(c, "UPDATE abrigos SET ativo=0 WHERE id=?", fechado)
    assert sem_pedido(c) == [(cheio, [("Colchões", "urgente")]), (c.b, [("Colchões", "urgente")])]


# ── a origem que não confirmou ─────────────────────────────────────────
@pytest.mark.parametrize("como_falha", ["venceu", "recusou"])
def test_origem_que_nao_confirmou_sai_da_sugestao_por_24_horas(c, como_falha):
    pid = mandar(c)
    pessoas(c, c.b, 1)
    marcar(c, c.gb, c.b, "bombeiros", "urgente", 1)
    executar(c, "UPDATE pedidos SET criado_em='2026-12-01 10:00:00' WHERE item_id=?", item(c, "bombeiros"))
    assert [n["item_nome"] for n in lista(c)] == ["Bombeiros", "Água"]
    if como_falha == "venceu":
        c.relogio.agora += DUAS_HORAS
    else:
        assert recusar(c, pid).status_code == 200
    falhou = c.relogio.agora
    n = lista(c)[0]
    assert (n["item_nome"], n["quantidade"], n["nao_saiu"], n["origens"]) == ("Água", 300, ["Abrigo Origem Fictício"], [])
    c.relogio.agora = falhou + UM_DIA - MINUTO
    assert da_agua(c)["origens"] == []
    c.relogio.agora = falhou + UM_DIA
    n = da_agua(c)
    assert ([o["id"] for o in n["origens"]], n["nao_saiu"]) == ([c.a], [])


def test_a_falha_vale_so_para_aquele_item_e_o_cancelado_pelo_regional_nao_conta(c):
    marcar(c, c.ga, c.a, "roupas", "sobrando", 50)
    marcar(c, c.gb, c.b, "roupas", "urgente", 20)
    pid = mandar(c)
    r = c.cli.post(f"/brasil/regional/pedidos/{pid}/cancelar", json={"motivo": "Mandei errado"}, headers=como(c.reg))
    assert r.status_code == 200
    assert [o["id"] for o in da_agua(c)["origens"]] == [c.a]
    assert enviar_varios(c, da_agua(c)["pedido_id"], (200, de_abrigo(c.a))).status_code == 200
    c.relogio.agora += DUAS_HORAS
    assert {n["item_nome"]: [o["id"] for o in n["origens"]] for n in lista(c)} == {"Água": [], "Roupas": [c.a]}


def test_vencido_que_chegou_mesmo_assim_nao_conta_como_falha(c):
    pid = mandar(c)
    c.relogio.agora += DUAS_HORAS
    assert chegou(c, pid, 200).status_code == 200
    n = da_agua(c)
    assert (n["quantidade"], n["nao_saiu"], [o["id"] for o in n["origens"]]) == (100, [], [c.a])


def test_origem_fora_da_visao_aparece_sem_nome_no_nao_saiu(c):
    cobrir(c.cli, c.reg2, CANOAS)
    mandar(c)
    c.relogio.agora += DUAS_HORAS
    executar(c, "UPDATE abrigos SET municipio_ibge=? WHERE id=?", CANOAS, c.a)
    assert da_agua(c)["nao_saiu"] == ["Outro abrigo da região"]


# ── vários envios de uma vez ───────────────────────────────────────────
def test_manda_de_tres_fontes_e_o_resto_continua_aberto(c):
    centro = novo_centro(c, c.reg)
    marcar(c, c.reg, centro, "agua", "ok", 400)
    marcar(c, c.ga, c.a, "agua", "sobrando", 500)
    marcar(c, c.gb, c.b, "agua", "urgente", 1200)
    r = enviar_varios(c, da_agua(c)["pedido_id"], (500, de_abrigo(c.a)), (400, de_centro(centro)), (100, DOADOR))
    assert r.status_code == 200, r.text
    assert [(p["quantidade"], p["estado"], p["fonte_tipo"]) for p in r.json()] == [
        (500, "aguardando_saida", "abrigo"), (400, "a_caminho", "centro"), (100, "a_caminho", "doador")]
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 100), ("a_caminho", 400), ("aberto", 200), ("aguardando_saida", 500)]
    em_curso = c.cli.get("/brasil/regional/envios", headers=como(c.reg)).json()
    assert sorted((p["quantidade"], p["prazo"]) for p in em_curso) == [
        (100, None), (400, None), (500, (AGORA + DUAS_HORAS).isoformat())]


def test_os_envios_que_completam_o_pedido_nao_deixam_nada_aberto(c):
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    assert enviar_varios(c, da_agua(c)["pedido_id"], (100, DOADOR), (200, DOADOR)).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 100), ("a_caminho", 200)]
    assert lista(c) == []


@pytest.mark.parametrize("ultimo, status", [
    ((501, "origem"), 409),  # a origem não tem essa sobra
    ((700, "doador"), 409),  # passa do pedido
    ((100, "fora"), 404),
])
def test_se_um_envio_nao_vale_nenhum_vale(c, ultimo, status):
    centro = novo_centro(c, c.reg)
    marcar(c, c.reg, centro, "agua", "ok", 400)
    marcar(c, c.ga, c.a, "agua", "sobrando", 500)
    marcar(c, c.gb, c.b, "agua", "urgente", 1000)
    fonte = {"origem": de_abrigo(c.a), "doador": DOADOR, "fora": de_abrigo(999999)}[ultimo[1]]
    r = enviar_varios(c, da_agua(c)["pedido_id"], (400, de_centro(centro)), (ultimo[0], fonte))
    assert r.status_code == status, r.text
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 1000)]
    assert litros(c, c.reg, centro) == 400


def test_envio_minusculo_depois_do_que_completa_e_recusado(c):
    marcar(c, c.gb, c.b, "agua", "urgente", 100)
    assert enviar_varios(c, da_agua(c)["pedido_id"], (100, DOADOR), (1e-7, DOADOR)).status_code == 409
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 100)]


def test_dois_envios_da_mesma_origem_nao_passam_do_que_ela_cede(c):
    marcar(c, c.ga, c.a, "agua", "sobrando", 500)
    marcar(c, c.gb, c.b, "agua", "urgente", 1000)
    pid = da_agua(c)["pedido_id"]
    assert enviar_varios(c, pid, (300, de_abrigo(c.a)), (300, de_abrigo(c.a))).status_code == 409
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 1000)]


@pytest.mark.parametrize("envios", [[], [{"quantidade": 1, "fonte": DOADOR}] * 11,
                                    [{"quantidade": 1, "fonte": {"tipo": "doador", "nome": "   "}}]])
def test_lista_vazia_grande_demais_ou_doador_sem_nome_e_422(c, envios):
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    r = c.cli.post(f"/brasil/regional/pedidos/{da_agua(c)['pedido_id']}/enviar", json={"envios": envios}, headers=como(c.reg))
    assert r.status_code == 422


# ── sem contagem: o Regional conta e pede ──────────────────────────────
def sem_contagem(c) -> dict:
    return {a["abrigo_id"]: a for a in necessidades(c)["sem_contagem"]}


def test_abrigo_com_contagem_de_mais_de_2_dias_aparece_e_a_contagem_do_regional_o_tira(c):
    for aid in (c.a, c.b):
        marcar(c, c.ga if aid == c.a else c.gb, aid, "agua", "ok", 100)
    c.relogio.agora += timedelta(days=2)
    assert sem_contagem(c) == {}
    assert do_regional(c, c.a, "agua", "contagem", 80).status_code == 409  # 2 dias certos ainda valem
    c.relogio.agora += MINUTO
    achado = sem_contagem(c)[c.a]
    assert (achado["sem_gestor"], [(i["nome"], i["contado_em"]) for i in achado["itens"]]) == (False, [("Água", AGORA.isoformat())])
    r = do_regional(c, c.a, "agua", "contagem", 80)
    assert (r.status_code, r.json()["estoque"], r.json()["precisa_contar"]) == (200, 80, False)
    assert litros(c, c.ga, c.a) == 80
    assert set(sem_contagem(c)) == {c.b}
    assert do_regional(c, c.a, "agua", "contagem", 70).status_code == 409  # já está em dia


def test_a_contagem_do_regional_fica_no_nome_dele(c):
    assert do_regional(c, c.a, "agua", "contagem", 80).status_code == 200  # nunca contado
    from .test_centros import consultar
    assert consultar(c, "SELECT por, quantidade FROM estoque_contagens WHERE abrigo_id=?", c.a) == [(c.reg, 80)]


def test_quem_so_pediu_bombeiros_continua_sem_contagem(c):
    marcar(c, c.ga, c.a, "bombeiros", "urgente", 2)
    assert "Água" in {i["nome"] for i in sem_contagem(c)[c.a]["itens"]}


def test_item_pendente_de_outro_abrigo_nao_aparece_no_sem_gestor(c):
    aid, s = da_ong(c), novo_abrigo(c.cli, c.ga, "poa", "Casa Protegida Fictícia", sensivel=True)
    r = c.cli.post("/brasil/itens", headers=como(c.ga), json={"abrigo_id": s, "nome": "Fechadura Fictícia", "unidade": "unidades",
                                                              "grupo": "estrutura_ativos"})
    assert r.status_code == 200, r.text
    assert aid in sem_contagem(c) and "Fechadura" not in str(necessidades(c))


def test_abrigo_onde_ninguem_mexeu_mostra_a_lista_inteira_e_o_inativo_nao_aparece(c):
    nomes = {i["nome"] for i in sem_contagem(c)[c.a]["itens"]}
    assert {"Água", "Colchões"} <= nomes and "Bombeiros" not in nomes  # só pedido não se conta
    executar(c, "UPDATE abrigos SET ativo=0 WHERE id=?", c.a)
    assert set(sem_contagem(c)) == {c.b}
    for acao in ("contagem", "pedido"):
        assert do_regional(c, c.a, "agua", acao, 5).status_code == 409


def test_sem_gestor_o_regional_corrige_a_propria_contagem(c):
    aid = da_ong(c)
    assert do_regional(c, aid, "agua", "contagem", 1000).status_code == 200
    r = do_regional(c, aid, "agua", "contagem", 100)
    assert (r.status_code, r.json()["estoque"]) == (200, 100)


def test_o_nao_usamos_do_gestor_vale_mesmo_depois_da_contagem_do_regional(c):
    assert do_regional(c, c.a, "agua", "contagem", 10).status_code == 200
    tirar(c, c.ga, c.a, "agua")
    assert do_regional(c, c.a, "agua", "pedido", 5).status_code == 409


def test_abrigo_sem_gestor_fica_na_lista_mesmo_contado_e_o_regional_pede_por_ele(c):
    aid = da_ong(c)
    assert do_regional(c, aid, "agua", "contagem", 10).status_code == 200
    achado = sem_contagem(c)[aid]
    assert achado["sem_gestor"] and {"Água", "Bombeiros"} <= {i["nome"] for i in achado["itens"]}
    assert do_regional(c, aid, "agua", "pedido", 200).status_code == 200
    assert do_regional(c, aid, "bombeiros", "pedido", 2).status_code == 200
    assert {(n["abrigo_id"], n["item_nome"], n["quantidade"]) for n in lista(c)} == {(aid, "Água", 200), (aid, "Bombeiros", 2)}


def test_com_gestor_o_regional_so_pede_o_item_que_um_regional_contou_por_ultimo(c):
    assert do_regional(c, c.a, "agua", "pedido", 200).status_code == 409
    assert do_regional(c, c.a, "agua", "contagem", 10).status_code == 200
    assert do_regional(c, c.a, "agua", "pedido", 200).status_code == 200
    assert do_regional(c, c.a, "roupas", "pedido", 5).status_code == 409
    marcar(c, c.ga, c.a, "agua", "ok", 50)  # o gestor contou: volta a ser dele
    assert do_regional(c, c.a, "agua", "pedido", 300).status_code == 409


def test_so_pedido_nao_se_conta_e_item_ou_centro_errado_e_404(c):
    assert do_regional(c, c.a, "bombeiros", "contagem", 3).status_code == 422
    centro = novo_centro(c, c.reg)
    for acao in ("contagem", "pedido"):
        assert do_regional(c, centro, "agua", acao, 3).status_code == 404
        r = c.cli.put(f"/brasil/regional/abrigos/{c.a}/estoque/999999/{acao}", json={"quantidade": 3}, headers=como(c.reg))
        assert (r.status_code, r.json()["detail"]) == (404, "Item não encontrado")


# ── escopo e privacidade ───────────────────────────────────────────────
def rotas_novas(c) -> list[tuple]:
    agua = item(c, "agua")
    return [("GET", "/brasil/regional/necessidades", None), ("GET", "/brasil/regional/envios", None),
            ("PUT", f"/brasil/regional/abrigos/{c.a}/estoque/{agua}/contagem", {"quantidade": 5}),
            ("PUT", f"/brasil/regional/abrigos/{c.a}/estoque/{agua}/pedido", {"quantidade": 5})]


@pytest.mark.parametrize("perfil, status", [("regional_pendente", 403), ("gestor", 403), ("voluntario", 403), ("ong", 403),
                                            ("admin", 403), (None, 401)])
def test_so_o_regional_confirmado(c, perfil, status):
    h = como(c.ids[perfil]) if perfil else {}
    for metodo, rota, corpo in rotas_novas(c):
        assert c.cli.request(metodo, rota, json=corpo, headers=h).status_code == status, rota


def test_fora_da_visao_nada_aparece_e_gravar_e_404_igual_ao_inexistente(c):
    cobrir(c.cli, c.reg2, CANOAS)
    mandar(c)
    assert necessidades(c, c.reg2) == {"necessidades": [], "sem_pedido": [], "sem_contagem": []}
    assert c.cli.get("/brasil/regional/envios", headers=como(c.reg2)).json() == []
    for acao in ("contagem", "pedido"):
        fora, nada = (do_regional(c, aid, "agua", acao, 5, c.reg2) for aid in (c.a, 999999))
        assert (fora.status_code, fora.json()) == (nada.status_code, nada.json()) and fora.status_code == 404


def test_sensivel_sem_aprovacao_nao_e_origem_nem_aparece(c):
    s = novo_abrigo(c.cli, c.ga, "poa", "Casa Protegida Fictícia", sensivel=True)
    marcar(c, c.ga, s, "agua", "sobrando", 900)
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    marcar(c, c.ga, s, "roupas", "urgente", 10)
    r = c.cli.get("/brasil/regional/necessidades", headers=como(c.reg))
    assert "Casa Protegida" not in r.text and da_agua(c)["origens"] == []
    assert do_regional(c, s, "alimentos", "contagem", 5).status_code == 404
    r = c.cli.post(f"/brasil/admin/sensiveis/{c.reg}/{s}/aprovar", headers=como(c.ids["admin"]))
    assert r.status_code == 200, r.text
    assert [o["id"] for o in da_agua(c)["origens"]] == [s]


def test_a_lista_nao_diz_quantos_tem_problema_de_saude(c):
    pessoas(c, c.b, 3, '["saude"]')
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    [n] = lista(c)
    assert set(n) == {"pedido_id", "abrigo_id", "abrigo_nome", "centro", "item_id", "item_nome", "grupo", "unidade", "tipo_item", "status",
                      "quantidade", "estado", "pessoas", "criado_em", "nao_saiu", "origens", "em_aberto"}
    r = do_regional(c, c.b, "agua", "contagem", 5)
    # consumo, taxa e sugestão deixariam calcular quantos são
    assert set(r.json()) == {"estoque", "id", "nome", "grupo", "unidade", "tipo_item", "status", "contado_em", "precisa_contar", "pedida"}
    novo_abrigo(c.cli, c.ga, "poa", "Abrigo Nunca Contado Fictício")
    contar(c, c.gb, c.b, "colchoes", 0)
    [s] = necessidades(c)["sem_pedido"]
    assert set(s) == {"abrigo_id", "abrigo_nome", "centro", "pessoas", "itens"} and set(s["itens"][0]) == {"id", "nome", "status"}
    for a in necessidades(c)["sem_contagem"]:
        assert all(set(i) == set(r.json()) - {"estoque"} for i in a["itens"])


def test_pedido_novo_no_meio_da_leitura_espera_a_lista_terminar(c, monkeypatch):
    por_lugar, tentou = cartoes.por_lugar, []

    def com_pedido_no_meio(*a, **k):
        saida = por_lugar(*a, **k)
        conn = db.conectar(c.rotas.CFG)
        try:
            conn.execute("PRAGMA busy_timeout=0")
            conn.execute("INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado) VALUES (?,?,5,'aberto')", (c.b, item(c, "roupas")))
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                conn.commit()
            tentou.append(True)
        finally:
            conn.close()
        return saida
    monkeypatch.setattr(cartoes, "por_lugar", com_pedido_no_meio)
    assert lista(c) == [] and tentou


def test_municipio_dividido_os_dois_regionais_veem_a_mesma_lista(c):
    cobrir(c.cli, c.reg2, POA)
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    assert necessidades(c) == necessidades(c, c.reg2)
