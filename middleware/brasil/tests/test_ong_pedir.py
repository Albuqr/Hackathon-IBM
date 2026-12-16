"""A ONG pede um item para vários abrigos de uma vez (desenho ong-abrigos, seção 5; Contrato F).

Mesma `cena` do test_pedidos, mais a ONG com dois abrigos que têm gestor: `alfa` (do `gestor`) e `beta` (do `gestor2`).
Os resultados vêm do que o gestor e o Regional veem: o estoque e a fila de pedidos do abrigo.

Formas que o desenho deixou abertas e que estes testes fixam (rotas sob /brasil; as de test_ong.py valem aqui):
- GET /ong/itens?q= -> lista de {id, nome, grupo, grupo_nome, unidade, so_necessidade}, sem criar item.
- GET /ong/situacao?item_id= -> {"item": {...}, "abrigos": [{abrigo_id, nome, status, quantidade, a_caminho,
  pode_pedir, motivo}]}: um por abrigo da ONG com gestor e ativo (os outros nem entram); `status` e `quantidade` são
  os da linha do item no abrigo (null se está fora da lista) e `a_caminho` a soma do que vem. Item Sobrando traz
  pode_pedir false e o motivo.
- POST /ong/pedir {"item_id", "prioridade": "precisa" (padrão) | "urgente", "abrigos": [{"abrigo_id", "quantidade",
  "visto": {status, quantidade, a_caminho}}]} -> {"abrigos": [{"abrigo_id", ...}]}. `visto` é a linha da situação como
  a pessoa a viu. Abrigo com gestor ausente, inativo ou Sobrando, ou que mudou desde a prévia: 409; abrigo de outra
  ONG, sem ONG, centro ou inexistente: 404; corpo fora da forma ou dos limites: 422. Em qualquer erro, nada é gravado."""
import pytest

from . import test_pedidos
from .test_centros import NOME as NOME_DO_CENTRO
from .test_centros import centro_com_agua, consultar
from .test_ong import (CAMPOS_PEDIDO_DA_ONG, EMAIL_GESTOR, EMAIL_GESTOR2, ONG_NOME, abrigo_com_gestor, chegar, convidar,
                       desativar_pelo_gestor, get, novo_da_ong, ong_de, outra_ong, post)
from .test_pedidos import DOADOR, de_abrigo, enviar, estoque, fila, item, marcar, pedido, pedidos_do_regional, receber, tirar

cena = test_pedidos.cena  # a mesma cena dos pedidos

SEM_LINHA = {"status": None, "quantidade": None, "a_caminho": 0}  # o que a prévia mostra de um abrigo fora da lista
CAMPOS_SITUACAO = {"abrigo_id", "nome", "status", "quantidade", "a_caminho", "pode_pedir", "motivo"}
CAMPOS_ITEM = {"id", "nome", "grupo", "grupo_nome", "unidade", "so_necessidade"}


@pytest.fixture
def ong_com_abrigos(cena):
    c = cena
    c.alfa = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR, nome="Abrigo Alfa Fictício")
    c.beta = abrigo_com_gestor(c, c.gb, EMAIL_GESTOR2, nome="Abrigo Beta Fictício")
    return c


def situacao(c, nome_busca="agua") -> dict:
    r = get(c, ong_de(c), "/ong/situacao", item_id=item(c, nome_busca))
    assert r.status_code == 200, r.text
    return r.json()


def previa(c, nome_busca="agua") -> dict[int, dict]:
    """A prévia que a tela mostra: a linha do item em cada abrigo que se pode escolher, por id de abrigo."""
    return {x["abrigo_id"]: x for x in situacao(c, nome_busca)["abrigos"]}


def pedir(c, quantidades: dict[int, float], nome_busca="agua", previa_=None, **extra):
    """Pede como a tela: cada abrigo leva a linha que a pessoa viu (a de agora, se não vier outra prévia)."""
    linhas = previa(c, nome_busca) if previa_ is None else previa_
    visto = {a: {k: linhas[a][k] for k in ("status", "quantidade", "a_caminho")} if a in linhas else SEM_LINHA for a in quantidades}
    corpo = {"item_id": item(c, nome_busca), "abrigos": [{"abrigo_id": a, "quantidade": q, "visto": visto[a]}
                                                       for a, q in quantidades.items()], **extra}
    return post(c, ong_de(c), "/ong/pedir", corpo)


def deixar_assim(c, aid, antes):
    """O item no estado em que o gestor o deixou antes do pedido; None = fora da lista."""
    if antes:
        marcar(c, c.ga, aid, "agua", *antes)


# ── 1. cada linha da tabela ────────────────────────────────────────────
LINHAS = [
    pytest.param(None, 300, {}, ("precisa", 300), id="fora_da_lista_pede_Q"),
    pytest.param(("ok", None), 300, {}, ("precisa", 300), id="ok_sem_quantidade_pede_Q"),
    pytest.param(("precisa", None), 300, {}, ("precisa", 300), id="precisa_sem_quantidade_pede_Q"),
    pytest.param(("urgente", None), 300, {}, ("urgente", 300), id="urgente_sem_quantidade_pede_Q_e_continua_urgente"),
    pytest.param(("precisa", 100), 300, {}, ("precisa", 300), id="precisa_N_menor_fica_Q"),
    pytest.param(("precisa", 500), 300, {}, ("precisa", 500), id="precisa_N_maior_fica_N"),
    pytest.param(("urgente", 200), 300, {}, ("urgente", 300), id="urgente_N_pedido_comum_fica_o_maior_e_urgente"),
    pytest.param(("precisa", 200), 100, {"prioridade": "urgente"}, ("urgente", 200), id="precisa_N_pedido_urgente_sobe_a_prioridade"),
    pytest.param(("ok", 50), 300, {}, ("precisa", 300), id="ok_N_vira_precisa_Q_e_perde_a_contagem"),
    pytest.param(None, 300, {"prioridade": "urgente"}, ("urgente", 300), id="fora_da_lista_com_urgente"),
]


@pytest.mark.parametrize("antes,pedido_de,extra,fica", LINHAS)
def test_pedir_para_um_abrigo_segue_a_tabela_do_desenho(ong_com_abrigos, antes, pedido_de, extra, fica):
    c = ong_com_abrigos
    deixar_assim(c, c.alfa, antes)
    assert pedir(c, {c.alfa: pedido_de}, **extra).status_code == 200
    assert estoque(c, c.ga, c.alfa)["Água"] == fica
    assert fila(c, c.ga, c.alfa, "agua") == [("aberto", fica[1])]


def test_o_que_ja_esta_a_caminho_entra_na_conta_e_o_aberto_e_o_total_menos_o_que_vem(ong_com_abrigos):
    c = ong_com_abrigos
    marcar(c, c.gb, c.beta, "agua", "urgente", 300)
    assert enviar(c, c.reg, pedido(c, c.gb, c.beta, "agua", "aberto")["id"], 200, DOADOR).status_code == 200
    assert pedir(c, {c.beta: 400}).status_code == 200
    assert estoque(c, c.gb, c.beta)["Água"] == ("urgente", 400)
    assert fila(c, c.gb, c.beta, "agua") == [("a_caminho", 200), ("aberto", 200)]


def test_pedir_ambulancia_ou_outro_item_so_de_pedido_abre_o_pedido(ong_com_abrigos):
    c = ong_com_abrigos
    assert pedir(c, {c.alfa: 2}, "ambulancia").status_code == 200
    assert estoque(c, c.ga, c.alfa)["Ambulância"] == ("precisa", 2)


def test_pedir_para_dois_abrigos_grava_os_dois(ong_com_abrigos):
    c = ong_com_abrigos
    r = pedir(c, {c.alfa: 300, c.beta: 200})
    assert r.status_code == 200
    assert {x["abrigo_id"] for x in r.json()["abrigos"]} == {c.alfa, c.beta}
    assert estoque(c, c.ga, c.alfa)["Água"] == ("precisa", 300) and estoque(c, c.gb, c.beta)["Água"] == ("precisa", 200)


# ── 2. tudo ou nada, e a prévia contra o que há agora ──────────────────
def abrigo_sem_gestor(c):
    return novo_da_ong(c, nome="Abrigo Sem Gestor Fictício")


def abrigo_inativo(c):
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR, nome="Abrigo Inativo Fictício")
    desativar_pelo_gestor(c, c.ga, aid)
    return aid


def abrigo_sobrando(c):
    marcar(c, c.gb, c.beta, "agua", "sobrando", 100)
    return c.beta


INVALIDOS = {
    "sem_gestor": (abrigo_sem_gestor, 409), "inativo": (abrigo_inativo, 409), "sobrando": (abrigo_sobrando, 409),
    "de_outra_ong": (lambda c: novo_da_ong(c, outra_ong(c)), 404), "de_gestor_sem_ong": (lambda c: c.b, 404),
    "inexistente": (lambda c: 999999, 404),
}


@pytest.mark.parametrize("invalido", list(INVALIDOS))
def test_um_abrigo_invalido_desfaz_o_pedido_inteiro(ong_com_abrigos, invalido):
    c = ong_com_abrigos
    fabrica, esperado = INVALIDOS[invalido]
    aid = fabrica(c)
    assert pedir(c, {c.alfa: 300, aid: 300}).status_code == esperado
    assert "Água" not in estoque(c, c.ga, c.alfa) and fila(c, c.ga, c.alfa, "agua") == []
    assert [p for a in get(c, c.ga, "/gestor/ong").json()["abrigos"] for p in a["pedidos"]] == []


MUDANCAS = {
    "gestor_mudou_a_quantidade": (lambda c: marcar(c, c.gb, c.beta, "agua", "urgente", 50), ("urgente", 50)),
    "algo_passou_a_caminho": (lambda c: enviar(c, c.reg, pedido(c, c.gb, c.beta, "agua", "aberto")["id"], 100, DOADOR),
                              ("urgente", 300)),
    "item_saiu_da_lista": (lambda c: tirar(c, c.gb, c.beta, "agua"), None),
}


@pytest.mark.parametrize("mudanca", list(MUDANCAS))
def test_se_algo_mudou_desde_a_previa_da_409_e_nada_e_gravado(ong_com_abrigos, mudanca):
    c = ong_com_abrigos
    marcar(c, c.gb, c.beta, "agua", "urgente", 300)
    vista = previa(c)
    mudar, beta_agora = MUDANCAS[mudanca]
    mudar(c)
    assert pedir(c, {c.alfa: 300, c.beta: 300}, previa_=vista).status_code == 409
    assert "Água" not in estoque(c, c.ga, c.alfa)
    assert estoque(c, c.gb, c.beta).get("Água") == beta_agora


def test_repetir_o_pedido_nao_dobra_e_o_clique_repetido_com_a_previa_velha_da_409(ong_com_abrigos):
    c = ong_com_abrigos
    vista = previa(c)
    assert pedir(c, {c.alfa: 300}, previa_=vista).status_code == 200
    assert pedir(c, {c.alfa: 300}, previa_=vista).status_code == 409  # a tela mandou o mesmo corpo outra vez
    assert pedir(c, {c.alfa: 300}).status_code == 200  # a prévia recarregada
    assert estoque(c, c.ga, c.alfa)["Água"] == ("precisa", 300) and fila(c, c.ga, c.alfa, "agua") == [("aberto", 300)]


# ── 3. limites ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("quantidade", [0, -5, 1_000_000_001])
def test_quantidade_fora_dos_limites_da_422_e_nada_e_gravado(ong_com_abrigos, quantidade):
    c = ong_com_abrigos
    assert pedir(c, {c.alfa: quantidade}).status_code == 422
    assert "Água" not in estoque(c, c.ga, c.alfa)


def test_a_quantidade_maxima_de_um_bilhao_passa(ong_com_abrigos):
    c = ong_com_abrigos
    assert pedir(c, {c.alfa: 1_000_000_000}).status_code == 200
    assert estoque(c, c.ga, c.alfa)["Água"] == ("precisa", 1_000_000_000)


def corpo_cru(c, **mudancas) -> dict:
    base = {"item_id": item(c, "agua"), "abrigos": [{"abrigo_id": c.alfa, "quantidade": 10, "visto": SEM_LINHA}]}
    return {k: v for k, v in {**base, **mudancas}.items() if v is not None}


@pytest.mark.parametrize("mudanca,esperado", [
    pytest.param(lambda c: {"item_id": None}, 422, id="sem_item"),
    pytest.param(lambda c: {"item_id": 999999}, 404, id="item_inexistente"),
    pytest.param(lambda c: {"abrigos": []}, 422, id="nenhum_abrigo"),
    pytest.param(lambda c: {"prioridade": "ok"}, 422, id="prioridade_que_nao_e_pedido"),
    pytest.param(lambda c: {"abrigos": [{"abrigo_id": c.alfa, "quantidade": 10}]}, 422, id="sem_o_que_a_pessoa_viu"),
    pytest.param(lambda c: {"abrigos": [{"abrigo_id": c.alfa, "quantidade": 10, "visto": SEM_LINHA}] * 2}, 422,
                 id="abrigo_repetido"),
    pytest.param(lambda c: {"abrigos": [{"abrigo_id": 900000 + i, "quantidade": 1, "visto": SEM_LINHA} for i in range(101)]},
                 422, id="cento_e_um_abrigos"),
    pytest.param(lambda c: {"abrigos": [{"abrigo_id": 900000 + i, "quantidade": 1, "visto": SEM_LINHA} for i in range(100)]},
                 404, id="cem_abrigos_passam_do_limite_e_param_no_primeiro_que_nao_existe"),
])
def test_corpo_fora_da_forma_ou_dos_limites_e_recusado_sem_gravar_nada(ong_com_abrigos, mudanca, esperado):
    c = ong_com_abrigos
    r = post(c, ong_de(c), "/ong/pedir", corpo_cru(c, **mudanca(c)))
    assert r.status_code == esperado
    assert "Água" not in estoque(c, c.ga, c.alfa)


# ── 4. os pedidos são os de sempre ─────────────────────────────────────
def test_as_partes_viram_pedidos_comuns_que_o_regional_manda_e_o_gestor_recebe(ong_com_abrigos):
    c = ong_com_abrigos
    pedir(c, {c.alfa: 300, c.beta: 200})
    assert {p["abrigo_id"]: (p["estado"], p["quantidade"]) for p in pedidos_do_regional(c, c.reg)} == {
        c.alfa: ("aberto", 300), c.beta: ("aberto", 200)}
    assert enviar(c, c.reg, pedido(c, c.ga, c.alfa, "agua", "aberto")["id"], 300, DOADOR).status_code == 200
    assert receber(c, c.ga, c.alfa, pedido(c, c.ga, c.alfa, "agua", "a_caminho")["id"]).status_code == 200
    assert estoque(c, c.ga, c.alfa)["Água"] == ("ok", None)


def test_o_gestor_ve_o_que_a_ong_pediu_no_abrigo_dele_e_so_no_dele(ong_com_abrigos):
    c = ong_com_abrigos
    pedir(c, {c.alfa: 300, c.beta: 200}, prioridade="urgente")
    do_alfa = get(c, c.ga, "/gestor/ong").json()["abrigos"]
    do_beta = get(c, c.gb, "/gestor/ong").json()["abrigos"]
    assert [(a["abrigo_id"], a["ong_nome"], [(p["item_nome"], p["unidade"], p["status"], p["quantidade"]) for p in a["pedidos"]])
            for a in do_alfa] == [(c.alfa, ONG_NOME, [("Água", "litros", "urgente", 300)])]
    assert [(a["abrigo_id"], a["pedidos"][0]["quantidade"]) for a in do_beta] == [(c.beta, 200)]
    assert set(do_alfa[0]["pedidos"][0]) == CAMPOS_PEDIDO_DA_ONG


# ── 5. procurar o item e ver a situação ────────────────────────────────
def test_procurar_item_acha_sem_acento_e_nao_cria_item_novo(cena):
    c = cena
    antes = consultar(c, "SELECT COUNT(*) FROM itens")
    r = get(c, ong_de(c), "/ong/itens", q="agua")
    assert r.status_code == 200
    assert [(i["nome"], i["unidade"], set(i)) for i in r.json()] == [("Água", "litros", CAMPOS_ITEM)]
    assert get(c, ong_de(c), "/ong/itens", q="item que nao existe").json() == []
    assert consultar(c, "SELECT COUNT(*) FROM itens") == antes


def test_situacao_do_item_mostra_os_abrigos_com_gestor_e_ativos_e_nada_alem_do_item(ong_com_abrigos):
    c = ong_com_abrigos
    abrigo_sem_gestor(c)
    abrigo_inativo(c)
    marcar(c, c.ga, c.alfa, "agua", "urgente", 300)
    marcar(c, c.ga, c.alfa, "cobertores", "precisa", 20)  # outro item: não pode aparecer
    marcar(c, c.gb, c.beta, "agua", "sobrando", 100)
    marcar(c, c.ga, c.a, "agua", "sobrando", 500)  # a origem do envio, fora da ONG
    assert enviar(c, c.reg, pedido(c, c.ga, c.alfa, "agua", "aberto")["id"], 100, de_abrigo(c.a)).status_code == 200
    r = get(c, ong_de(c), "/ong/situacao", item_id=item(c, "agua"))
    assert r.status_code == 200
    assert set(r.json()) == {"item", "abrigos"} and r.json()["item"]["nome"] == "Água"
    linhas = {x["abrigo_id"]: x for x in r.json()["abrigos"]}
    assert set(linhas) == {c.alfa, c.beta} and set(linhas[c.alfa]) == CAMPOS_SITUACAO
    assert [linhas[c.alfa][k] for k in ("status", "quantidade", "a_caminho", "pode_pedir", "motivo")] == [
        "urgente", 300, 100, True, None]
    beta = linhas[c.beta]
    assert [beta[k] for k in ("status", "quantidade", "a_caminho", "pode_pedir")] == ["sobrando", 100, 0, False]
    assert beta["motivo"]
    assert "Cobertores" not in r.text and "Origem Fictício" not in r.text


def test_situacao_de_item_que_nao_existe_da_404(cena):
    c = cena
    assert get(c, ong_de(c), "/ong/situacao", item_id=item(c, "agua")).status_code == 200
    assert get(c, ong_de(c), "/ong/situacao", item_id=999999).status_code == 404


def test_centro_com_o_item_nao_aparece_na_situacao_e_nao_aceita_pedido(ong_com_abrigos):
    c = ong_com_abrigos
    centro = centro_com_agua(c)
    r = get(c, ong_de(c), "/ong/situacao", item_id=item(c, "agua"))
    assert {x["abrigo_id"] for x in r.json()["abrigos"]} == {c.alfa, c.beta} and NOME_DO_CENTRO not in r.text
    assert pedir(c, {c.alfa: 100, centro: 100}).status_code == 404
    assert "Água" not in estoque(c, c.ga, c.alfa)


# ── 6. nenhuma resposta traz dado de pessoa ────────────────────────────
def test_nenhuma_resposta_da_ong_nem_a_do_gestor_sobre_ela_traz_dado_de_pessoa(ong_com_abrigos):
    c = ong_com_abrigos
    chegar(c, c.ga, c.alfa, [{"nome": "Zenaide Sigilosa Fictícia", "nome_mae": "Cecília Reservada Fictícia",
                              "cpf": "12345678901", "necessidades": ["gestante", "saude"]}])
    respostas = [get(c, ong_de(c), "/ong/abrigos"), get(c, ong_de(c), "/ong/itens", q="agua"),
                 get(c, ong_de(c), "/ong/situacao", item_id=item(c, "agua")), pedir(c, {c.alfa: 100}),
                 convidar(c, ong_de(c), "abrigo", EMAIL_GESTOR2), get(c, c.ga, "/gestor/ong")]
    assert [r.status_code for r in respostas] == [200] * len(respostas)
    texto = " ".join(r.text for r in respostas)
    assert [d for d in ("Zenaide", "Sigilosa", "Cecília", "Reservada", "12345678901", "123.456") if d in texto] == []
