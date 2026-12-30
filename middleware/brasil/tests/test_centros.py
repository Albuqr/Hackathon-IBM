"""Centros de distribuição (ADR 0013): lugar com estoque, status e sobra, sem pessoas, criado e gerido pelo Regional e
pelo admin. Guardado como linha de `abrigos` marcada pela tabela `centros`.

Tudo pela API (TestClient), na mesma `cena` do test_pedidos: `regional` cobre Porto Alegre, e os abrigos `a` e `b` são
de `gestor` e `gestor2`. O banco é lido (ou preparado) só onde a API não mostra o que se quer provar: a tabela, o que
foi gravado em `abrigos` e a linha "mal vista" do teste de exclusão."""
import ast
import re
import sqlite3
from collections import Counter
from pathlib import Path

import pytest

from middleware.brasil import db
from middleware.brasil.config import carregar

from . import marcacao, test_pedidos
from .test_pedidos import (CANOAS, DOADOR, POA, PONTOS, agua_sobrando_na_origem, agua_urgente_no_destino, cobrir, como,
                           de_abrigo, enviar, enviar_e_receber, escalar, estoque, fila, fonte_do_regional, item, marcar,
                           novo_abrigo, pedido, pedidos_do_regional, receber, tirar)

cena = test_pedidos.cena  # a mesma cena dos pedidos: `regional` cobre Porto Alegre e os abrigos `a` e `b` estão lá

ELDORADO_IBGE = 4306767
LOCAIS = {**PONTOS, "eldorado": {"lat": -30.08, "lon": -51.38},  # Eldorado do Sul, sem Regional
          "fora": {"lat": -34.9, "lon": -56.16}}  # Montevidéu
NOME = "Centro Fictício Norte"
ROTULO = f"Centro de distribuição: {NOME}"
OUTRO_ABRIGO = "Outro abrigo da região"
CAMPOS_CENTRO = {"id", "nome", "endereco", "lat", "lon", "municipio_ibge", "municipio", "uf", "ativo", "necessidades",
                 "sobras", "visao"}
CAMPOS_SAIDA = {"item_nome", "unidade", "quantidade", "enviado_em", "destino"}
SO_DE_ABRIGO = {"capacidade", "tipo", "presentes", "lotacao", "livres", "lotado", "acima"}


# ── ajudantes ──────────────────────────────────────────────────────────
def de_centro(cid: int) -> dict:
    return {"tipo": "centro", "centro_id": cid}


def admin(c) -> int:
    return c.ids["admin"]


def corpo(onde="poa", nome=NOME, **extra) -> dict:
    return {"nome": nome, "endereco": "Rua do Centro, 10", **LOCAIS[onde], "ativo": True, **extra}


def criar(c, quem, onde="poa", nome=NOME, **extra):
    return c.cli.post("/brasil/centros", json=corpo(onde, nome, **extra), headers=como(quem))


def novo_centro(c, quem, onde="poa", nome=NOME, **extra) -> int:
    r = criar(c, quem, onde, nome, **extra)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def ler(c, quem, cid):
    return c.cli.get(f"/brasil/centros/{cid}", headers=como(quem))


def editar(c, quem, cid, onde="poa", nome=NOME, **extra):
    return c.cli.put(f"/brasil/centros/{cid}", json=corpo(onde, nome, **extra), headers=como(quem))


def listar(c, quem) -> list[dict]:
    r = c.cli.get("/brasil/centros", headers=como(quem))
    assert r.status_code == 200, r.text
    return r.json()


def painel_centros(c, quem) -> list[dict]:
    r = c.cli.get("/brasil/regional/painel", headers=como(quem))
    assert r.status_code == 200, r.text
    return r.json()["centros"]


def assumir(c, quem, cid):
    return c.cli.post(f"/brasil/regional/abrigos/{cid}/assumir", headers=como(quem))


def ids_de(lista) -> set[int]:
    return {x["id"] for x in lista}


def consultar(c, sql, *params) -> list[tuple]:
    conn = db.conectar(c.rotas.CFG)
    try:
        return [tuple(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def executar(c, sql, *params) -> int:
    """Grava direto no banco o que a API nunca grava (linha de teste) e devolve o id da linha criada."""
    conn = db.conectar(c.rotas.CFG)
    try:
        cur = conn.execute(sql, params)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def centro_com_agua(c, quantidade=500) -> int:
    """Centro do admin em Porto Alegre com `quantidade` de água sobrando."""
    cid = novo_centro(c, admin(c))
    marcar(c, admin(c), cid, "agua", "sobrando", quantidade)
    return cid


def pedido_de_agua(c) -> int:
    agua_urgente_no_destino(c, 300)
    return pedido(c, c.gb, c.b, "agua", "aberto")["id"]


# ── 1. criar, ler, editar e listar ─────────────────────────────────────
def test_regional_cria_centro_no_municipio_que_cobre_e_le_com_os_campos_combinados(cena):
    c = cena
    r = criar(c, c.reg)
    assert r.status_code == 200, r.text
    novo = r.json()
    assert set(novo) == CAMPOS_CENTRO
    assert (novo["nome"], novo["endereco"], novo["municipio_ibge"], novo["municipio"], novo["uf"], novo["ativo"]) == (
        NOME, "Rua do Centro, 10", POA, "Porto Alegre", "RS", True)
    assert (novo["lat"], novo["lon"]) == (PONTOS["poa"]["lat"], PONTOS["poa"]["lon"])
    assert (novo["necessidades"], novo["sobras"]) == ([], [])
    assert ler(c, c.reg, novo["id"]).json() == novo
    assert listar(c, c.reg) == [novo]


def test_admin_cria_centro_em_qualquer_municipio_e_o_ve_sem_visao(cena):
    c = cena
    longe = novo_centro(c, admin(c), "eldorado")  # nenhum Regional cobre Eldorado do Sul
    r = ler(c, admin(c), longe)
    assert r.status_code == 200 and set(r.json()) == CAMPOS_CENTRO and r.json()["visao"] is None
    do_regional = novo_centro(c, c.reg, nome="Centro Fictício do Regional")
    assert ids_de(listar(c, admin(c))) == {longe, do_regional}


@pytest.mark.parametrize("perfil,status", [("voluntario", 403), ("ong", 403), ("gestor", 403),
                                           ("regional_pendente", 403), (None, 401)])
def test_so_regional_confirmado_e_admin_usam_as_rotas_de_centro(cena, perfil, status):
    c = cena
    cid = novo_centro(c, admin(c))
    h = como(c.ids[perfil]) if perfil else {}
    respostas = [c.cli.post("/brasil/centros", json=corpo(nome="Outro Centro Fictício"), headers=h),
                 c.cli.get("/brasil/centros", headers=h),
                 c.cli.get(f"/brasil/centros/{cid}", headers=h),
                 c.cli.put(f"/brasil/centros/{cid}", json=corpo(nome="Nome Trocado Fictício"), headers=h)]
    assert [r.status_code for r in respostas] == [status] * 4
    assert [x["nome"] for x in listar(c, admin(c))] == [NOME]


@pytest.mark.parametrize("onde", ["eldorado", "canoas"])  # sem Regional; coberta só por outro Regional
def test_regional_nao_cria_centro_em_municipio_que_nao_cobre_422_e_nada_e_gravado(cena, onde):
    c = cena
    cobrir(c.cli, c.reg2, CANOAS)
    assert criar(c, c.reg, onde).status_code == 422
    assert consultar(c, "SELECT COUNT(*) FROM abrigos") == [(2,)]  # só os abrigos `a` e `b` da cena
    assert listar(c, admin(c)) == []


@pytest.mark.parametrize("perfil", ["regional", "admin"])
def test_centro_com_ponto_fora_do_brasil_422(cena, perfil):
    c = cena
    assert criar(c, c.ids[perfil], "fora").status_code == 422
    assert listar(c, admin(c)) == []


def test_editar_centro_troca_nome_endereco_ponto_e_ativo(cena):
    c = cena
    cobrir(c.cli, c.reg, POA, CANOAS)
    cid = novo_centro(c, c.reg)
    r = editar(c, c.reg, cid, "canoas", nome="Centro Fictício Sul", endereco="Av. Nova, 5", ativo=False)
    assert r.status_code == 200, r.text
    assert set(r.json()) == CAMPOS_CENTRO
    assert (r.json()["nome"], r.json()["endereco"], r.json()["municipio_ibge"], r.json()["municipio"],
            r.json()["ativo"]) == ("Centro Fictício Sul", "Av. Nova, 5", CANOAS, "Canoas", False)
    assert ler(c, c.reg, cid).json() == r.json()


def test_editar_sem_mudar_de_municipio_nao_exige_cobertura(cena):
    c = cena
    cid = novo_centro(c, c.reg)
    cobrir(c.cli, c.reg, CANOAS)  # deixa de cobrir Porto Alegre; sem outro Regional lá, o centro segue com ele
    r = editar(c, c.reg, cid, nome="Centro Fictício Renomeado")
    assert r.status_code == 200, r.text
    assert r.json()["nome"] == "Centro Fictício Renomeado"


@pytest.mark.parametrize("perfil,onde,status", [("regional", "eldorado", 422), ("regional", "canoas", 422),
                                                ("regional", "fora", 422), ("admin", "eldorado", 200),
                                                ("admin", "fora", 422)])
def test_editar_o_ponto_do_centro_confere_a_cobertura_do_regional_e_o_brasil(cena, perfil, onde, status):
    c = cena
    cobrir(c.cli, c.reg2, CANOAS)
    cid = novo_centro(c, c.reg)
    assert editar(c, c.ids[perfil], cid, onde, nome="Centro Fictício Movido").status_code == status
    depois = ler(c, admin(c), cid).json()
    assert (depois["nome"], depois["municipio_ibge"]) == (
        ("Centro Fictício Movido", ELDORADO_IBGE) if status == 200 else (NOME, POA))


@pytest.mark.parametrize("perfil", ["regional", "admin"])
def test_ler_e_editar_com_id_de_abrigo_da_o_mesmo_404_do_id_inexistente(cena, perfil):
    c = cena
    h = como(c.ids[perfil])
    assert ler(c, admin(c), novo_centro(c, admin(c))).status_code == 200  # a rota existe: o 404 abaixo é do id
    leituras = [c.cli.get(f"/brasil/centros/{x}", headers=h) for x in (c.a, 999999)]
    edicoes = [c.cli.put(f"/brasil/centros/{x}", json=corpo(nome="Renomeado Fictício"), headers=h) for x in (c.a, 999999)]
    assert [r.status_code for r in (*leituras, *edicoes)] == [404] * 4
    assert leituras[0].json() == leituras[1].json() and edicoes[0].json() == edicoes[1].json()
    assert c.cli.get(f"/brasil/abrigos/{c.a}", headers=como(c.ga)).json()["nome"] == "Abrigo Origem Fictício"


@pytest.mark.parametrize("quando", ["criar", "editar"])
def test_sensivel_capacidade_e_tipo_no_corpo_nao_tem_efeito_e_o_centro_nunca_e_sensivel(cena, quando):
    c = cena
    extra = {"sensivel": True, "capacidade": 777, "tipo": "temporario"}
    if quando == "criar":
        cid = novo_centro(c, c.reg, **extra)
    else:
        cid = novo_centro(c, c.reg)
        assert editar(c, c.reg, cid, **extra).status_code == 200
    [(sensivel, capacidade, tipo)] = consultar(c, "SELECT sensivel, capacidade, tipo FROM abrigos WHERE id=?", cid)
    assert sensivel == 0
    assert (capacidade, tipo) != (777, "temporario")
    assert cid in ids_de(listar(c, c.reg))  # sem aprovação do admin: um abrigo sensível nem apareceria


def test_tabela_centros_tem_abrigo_id_como_chave_para_abrigos_e_origem(cena):
    c = cena
    colunas = consultar(c, "PRAGMA table_info(centros)")  # (cid, nome, tipo, notnull, padrão, chave)
    assert [(x[1], x[4], x[5]) for x in colunas] == [("abrigo_id", None, 1), ("origem", "'brasil'", 0)]
    assert [(x[2], x[3], x[4]) for x in consultar(c, "PRAGMA foreign_key_list(centros)")] == [
        ("abrigos", "abrigo_id", "id")]


def test_se_a_linha_do_centro_falha_nao_sobra_linha_de_abrigo(cena):
    from fastapi.testclient import TestClient
    c = cena
    executar(c, "CREATE TRIGGER centros_falham BEFORE INSERT ON centros BEGIN SELECT RAISE(ABORT, 'falha de teste'); END")
    r = TestClient(c.cli.app, raise_server_exceptions=False).post("/brasil/centros", json=corpo(), headers=como(c.reg))
    assert r.status_code >= 400
    assert consultar(c, "SELECT COUNT(*) FROM abrigos") == [(2,)]  # só os abrigos `a` e `b` da cena


def test_lista_de_centros_traz_so_os_da_visao_do_regional_e_todos_para_o_admin(cena):
    c = cena
    cobrir(c.cli, c.reg2, CANOAS)
    em_poa = novo_centro(c, admin(c))
    em_canoas = novo_centro(c, admin(c), "canoas", nome="Centro Fictício Canoas")
    assert ids_de(listar(c, c.reg)) == {em_poa}
    assert ids_de(listar(c, c.reg2)) == {em_canoas}
    assert ids_de(listar(c, admin(c))) == {em_poa, em_canoas}


# ── 2. o centro criado por um Regional nasce assumido por ele ───────────
def centro_do_regional_no_municipio_dividido(c) -> int:
    cobrir(c.cli, c.reg2, POA)  # Porto Alegre dividida entre `regional` e `regional2`
    return novo_centro(c, c.reg)


def test_centro_criado_por_regional_nasce_assumido_e_o_outro_do_municipio_dividido_nao_o_ve(cena):
    c = cena
    cid = centro_do_regional_no_municipio_dividido(c)
    assert (ids_de(painel_centros(c, c.reg)), ids_de(painel_centros(c, c.reg2))) == ({cid}, set())
    assert (ids_de(listar(c, c.reg)), listar(c, c.reg2)) == ({cid}, [])
    assert ler(c, c.reg, cid).json()["visao"]["dono"] == "voce"
    fora, nada = ler(c, c.reg2, cid), ler(c, c.reg2, 999999)
    assert (fora.status_code, fora.json()) == (nada.status_code, nada.json()) and fora.status_code == 404
    assert editar(c, c.reg2, cid, nome="Tomado Fictício").status_code == 404
    assert ler(c, c.reg, cid).json()["nome"] == NOME


def test_outro_regional_do_municipio_dividido_nao_manda_do_centro_assumido_por_quem_criou(cena):
    c = cena
    cid = centro_do_regional_no_municipio_dividido(c)
    marcar(c, c.reg, cid, "agua", "sobrando", 500)
    pid = pedido_de_agua(c)
    assert enviar(c, c.reg2, pid, 100, de_centro(cid)).status_code == 404
    assert estoque(c, c.reg, cid)["Água"] == ("sobrando", 500)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]
    assert enviar(c, c.reg, pid, 100, de_centro(cid)).status_code == 200  # quem criou manda


def test_pedido_do_centro_assumido_nao_aparece_nem_e_atendido_pelo_outro_regional(cena):
    c = cena
    cid = centro_do_regional_no_municipio_dividido(c)
    marcar(c, c.reg, cid, "agua", "urgente", 300)
    pid = pedido(c, c.reg, cid, "agua", "aberto")["id"]
    assert [p["abrigo_id"] for p in pedidos_do_regional(c, c.reg)] == [cid]
    assert pedidos_do_regional(c, c.reg2) == []
    assert (enviar(c, c.reg2, pid, 100, DOADOR).status_code, escalar(c, c.reg2, pid).status_code) == (404, 404)
    assert fila(c, c.reg, cid, "agua") == [("aberto", 300)]


def test_se_quem_criou_deixa_de_cobrir_o_centro_volta_a_quem_cobre(cena):
    c = cena
    cid = centro_do_regional_no_municipio_dividido(c)
    cobrir(c.cli, c.reg, CANOAS)
    assert (ler(c, c.reg2, cid).status_code, ler(c, c.reg, cid).status_code) == (200, 404)


def test_centro_do_admin_segue_a_regra_normal_e_o_regional_pode_assumir(cena):
    c = cena
    cobrir(c.cli, c.reg2, POA)
    cid = novo_centro(c, admin(c))
    assert (ler(c, c.reg, cid).status_code, ler(c, c.reg2, cid).status_code) == (200, 200)
    r = assumir(c, c.reg, cid)
    assert r.status_code == 200, r.text
    assert set(r.json()) == CAMPOS_CENTRO and r.json()["visao"]["dono"] == "voce"
    assert ler(c, c.reg2, cid).status_code == 404


def test_assumir_centro_que_so_um_regional_ve_409(cena):
    c = cena
    cid = novo_centro(c, admin(c))
    assert assumir(c, c.reg, cid).status_code == 409


# ── 3. painel e verificação ────────────────────────────────────────────
def test_painel_do_regional_traz_centros_separados_dos_abrigos_com_a_lista_fechada(cena):
    c = cena
    cid = novo_centro(c, c.reg)
    marcar(c, c.reg, cid, "agua", "sobrando", 40)
    marcar(c, c.reg, cid, "colchoes", "urgente", 20)
    p = c.cli.get("/brasil/regional/painel", headers=como(c.reg)).json()
    assert (ids_de(p["abrigos"]), ids_de(p["centros"])) == ({c.a, c.b}, {cid})
    [centro] = p["centros"]
    assert set(centro) == CAMPOS_CENTRO
    assert [(n["nome_busca"], n["quantidade"]) for n in centro["necessidades"]] == [("colchoes", 20)]
    assert [(n["nome_busca"], n["quantidade"]) for n in centro["sobras"]] == [("agua", 40)]


def test_verificar_centro_404_e_nada_e_registrado(cena):
    c = cena
    cid = novo_centro(c, c.reg)
    assert c.cli.post(f"/brasil/regional/abrigos/{cid}/verificar", headers=como(c.reg)).status_code == 404
    assert consultar(c, "SELECT verificado, verificado_em FROM abrigos WHERE id=?", cid) == [(0, None)]
    assert consultar(c, "SELECT COUNT(*) FROM abrigo_verificacoes") == [(0,)]


# ── 4. a porta do estoque ──────────────────────────────────────────────
@pytest.mark.parametrize("perfil", ["regional", "admin"])
def test_regional_e_admin_usam_o_estoque_os_pedidos_e_o_recebimento_do_centro(cena, perfil):
    c = cena
    quem = c.ids[perfil]
    cid = novo_centro(c, admin(c))
    marcar(c, quem, cid, "agua", "sobrando", 500)
    assert estoque(c, quem, cid)["Água"] == ("sobrando", 500)
    tirar(c, quem, cid, "agua")
    assert "Água" not in estoque(c, quem, cid)
    marcar(c, quem, cid, "agua", "urgente", 300)
    assert fila(c, quem, cid, "agua") == [("aberto", 300)]
    assert enviar(c, c.reg, pedido(c, quem, cid, "agua", "aberto")["id"], 300, DOADOR).status_code == 200
    assert receber(c, quem, cid, pedido(c, quem, cid, "agua", "a_caminho")["id"]).status_code == 200
    assert estoque(c, quem, cid)["Água"] == ("sobrando", 800)  # os 500 contados e os 300 que chegaram


ROTAS_DO_LUGAR = [("GET", "/brasil/abrigos/{a}/estoque", None),
                  ("PUT", "/brasil/abrigos/{a}/estoque/{i}/contagem", {"quantidade": 1}),
                  ("PUT", "/brasil/abrigos/{a}/estoque/{i}/pedido", {"quantidade": 1}),
                  ("DELETE", "/brasil/abrigos/{a}/estoque/{i}/pedido", None),
                  ("GET", "/brasil/abrigos/{a}/pedidos", None),
                  ("POST", "/brasil/abrigos/{a}/pedidos/{p}/receber", None),
                  ("GET", "/brasil/abrigos/{a}/saidas", None)]


@pytest.mark.parametrize("quem,alvo,status", [("regional", "abrigo", 404), ("admin", "abrigo", 404),
                                               ("gestor", "centro", 404), ("regional2", "centro", 404),
                                               ("voluntario", "centro", 403), ("ong", "centro", 403),
                                               ("regional_pendente", "centro", 403), (None, "centro", 401)])
def test_estoque_pedidos_recebimento_e_saidas_so_para_quem_gere_o_lugar(cena, quem, alvo, status):
    """Abrigo comum, mesmo na visão do Regional, é 404 para Regional e admin; o gestor de abrigo não entra num centro;
    Regional sem o centro na visão (`regional2` cobre só Canoas) leva o mesmo 404."""
    c = cena
    cobrir(c.cli, c.reg2, CANOAS)
    aid, dono = (c.b, c.gb) if alvo == "abrigo" else (novo_centro(c, admin(c)), admin(c))
    marcar(c, dono, aid, "agua", "urgente", 300)
    enviar(c, c.reg, pedido(c, dono, aid, "agua", "aberto")["id"], 300, DOADOR)
    a_caminho = pedido(c, dono, aid, "agua", "a_caminho")["id"]
    antes = (estoque(c, dono, aid), fila(c, dono, aid, "agua"))
    h = como(c.ids[quem]) if quem else {}
    respostas = [c.cli.request(m, rota.format(a=aid, i=item(c, "agua"), p=a_caminho), json=corpo_, headers=h)
                 for m, rota, corpo_ in ROTAS_DO_LUGAR]
    assert [r.status_code for r in respostas] == [status] * len(ROTAS_DO_LUGAR)
    assert (estoque(c, dono, aid), fila(c, dono, aid, "agua")) == antes


@pytest.mark.parametrize("perfil,status", [("regional", 200), ("admin", 200), ("regional_pendente", 403)])
def test_catalogo_de_itens_abre_para_regional_confirmado_e_admin_e_fecha_para_pendente(cena, perfil, status):
    c = cena
    h = como(c.ids[perfil])
    respostas = [c.cli.get("/brasil/itens/grupos", headers=h),
                 c.cli.post("/brasil/itens", json={"nome": "Fraldas fictícias", "grupo": "sustento", "unidade": "pacotes"},
                            headers=h)]
    assert [r.status_code for r in respostas] == [status] * 2


def municipio_do_centro(c, quem, onde="poa"):
    return c.cli.get("/brasil/centros/municipio", params=LOCAIS[onde],
                      headers=como(quem) if quem else {})


@pytest.mark.parametrize("perfil", ["regional", "admin"])
def test_busca_de_municipio_do_centro_traz_o_municipio_do_ponto_para_regional_confirmado_e_admin(cena, perfil):
    c = cena
    r = municipio_do_centro(c, c.ids[perfil])
    assert r.status_code == 200, r.text
    assert r.json() == {"municipio_ibge": POA, "municipio": "Porto Alegre", "uf": "RS"}


@pytest.mark.parametrize("perfil,status", [("regional_pendente", 403), ("gestor", 403), ("voluntario", 403),
                                           ("ong", 403), (None, 401)])
def test_busca_de_municipio_do_centro_fecha_para_o_resto(cena, perfil, status):
    c = cena
    assert municipio_do_centro(c, c.ids[perfil] if perfil else None).status_code == status


@pytest.mark.parametrize("perfil", ["regional", "admin"])
def test_busca_de_municipio_do_centro_fora_do_brasil_422(cena, perfil):
    c = cena
    assert municipio_do_centro(c, c.ids[perfil], "fora").status_code == 422


@pytest.mark.parametrize("perfil,status", [("gestor", 200), ("regional", 403), ("admin", 403)])
def test_busca_de_municipio_do_abrigo_segue_so_do_gestor_de_abrigo(cena, perfil, status):
    c = cena
    r = c.cli.get("/brasil/abrigos/municipio", params=PONTOS["poa"], headers=como(c.ids[perfil]))
    assert r.status_code == status


# ── 5. mandar a partir de um centro ────────────────────────────────────
def test_envio_do_pedido_inteiro_a_partir_do_centro_desconta_da_sobra(cena):
    c = cena
    cid = centro_com_agua(c, 500)
    pid = pedido_de_agua(c)
    assert enviar(c, c.reg, pid, 300, de_centro(cid)).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 300)]
    assert estoque(c, c.reg, cid)["Água"] == ("sobrando", 200)


def test_envio_parcial_a_partir_do_centro_da_um_a_caminho_de_200_deixa_100_aberto_e_o_centro_com_300(cena):
    c = cena
    cid = centro_com_agua(c, 500)
    pid = pedido_de_agua(c)
    assert enviar(c, c.reg, pid, 200, de_centro(cid)).status_code == 200
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 200), ("aberto", 100)]
    assert estoque(c, c.reg, cid)["Água"] == ("sobrando", 300)


def test_centro_que_manda_tudo_fica_ok_com_zero(cena):
    c = cena
    cid = centro_com_agua(c, 200)
    assert enviar(c, c.reg, pedido_de_agua(c), 200, de_centro(cid)).status_code == 200
    assert estoque(c, c.reg, cid)["Água"] == ("ok", 0)


@pytest.mark.parametrize("status,quantidade", [("ok", 100), ("sobrando", 100), ("sobrando", None), ("urgente", 500)])
def test_centro_sem_estoque_suficiente_409_e_nada_muda(cena, status, quantidade):
    c = cena
    cid = novo_centro(c, admin(c))
    marcar(c, admin(c), cid, "agua", status, quantidade)
    pid = pedido_de_agua(c)
    assert enviar(c, c.reg, pid, 200, de_centro(cid)).status_code == 409
    assert estoque(c, c.reg, cid)["Água"] == (status, quantidade)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]


def test_ambulancia_nao_pode_vir_de_um_centro_422(cena):
    c = cena
    cid = novo_centro(c, admin(c))
    marcar(c, c.gb, c.b, "ambulancia", "precisa", 3)
    pid = pedido(c, c.gb, c.b, "ambulancia", "aberto")["id"]
    assert enviar(c, c.reg, pid, 1, de_centro(cid)).status_code == 422
    assert fila(c, c.gb, c.b, "ambulancia") == [("aberto", 3)]


def test_centro_nao_manda_para_si_mesmo_422(cena):
    c = cena
    cid = novo_centro(c, admin(c))
    marcar(c, admin(c), cid, "agua", "urgente", 300)
    pid = pedido(c, admin(c), cid, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 100, de_centro(cid)).status_code == 422
    assert fila(c, admin(c), cid, "agua") == [("aberto", 300)]


@pytest.mark.parametrize("direcao", ["centro_com_id_de_abrigo", "abrigo_com_id_de_centro"])
def test_tipo_e_id_que_nao_combinam_dao_404_e_nada_muda(cena, direcao):
    c = cena
    cid = centro_com_agua(c, 500)
    agua_sobrando_na_origem(c, 500)
    pid = pedido_de_agua(c)
    fonte = de_centro(c.a) if direcao == "centro_com_id_de_abrigo" else de_abrigo(cid)
    assert enviar(c, c.reg, pid, 100, fonte).status_code == 404
    assert (estoque(c, c.ga, c.a)["Água"], estoque(c, c.reg, cid)["Água"]) == (("sobrando", 500), ("sobrando", 500))
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]


def test_destino_e_regional_veem_o_envio_do_centro_como_centro_de_distribuicao_com_o_nome(cena):
    c = cena
    cid = centro_com_agua(c)
    pid = pedido_de_agua(c)
    enviado = enviar(c, c.reg, pid, 300, de_centro(cid))
    assert enviado.status_code == 200
    assert enviado.json()["fonte"] == ROTULO
    assert fonte_do_regional(c, c.reg, pid) == ROTULO
    a_caminho = pedido(c, c.gb, c.b, "agua", "a_caminho")
    assert a_caminho["fonte"] == ROTULO
    assert [k for k in ("fonte_abrigo_id", "fonte_nome", "fonte_tipo") if k in a_caminho] == []
    assert receber(c, c.gb, c.b, pid).json()["pedido"]["fonte"] == ROTULO
    assert consultar(c, "SELECT fonte_tipo, fonte_abrigo_id, fonte_nome FROM pedidos WHERE id=?", pid) == [
        ("centro", cid, NOME)]


def test_renomear_o_centro_depois_do_envio_nao_muda_o_nome_que_o_destino_e_o_regional_veem(cena):
    c = cena
    cid = centro_com_agua(c)
    pid = pedido_de_agua(c)
    assert enviar(c, c.reg, pid, 300, de_centro(cid)).status_code == 200
    assert editar(c, c.reg, cid, nome="Centro Fictício Renomeado").status_code == 200
    assert pedido(c, c.gb, c.b, "agua", "a_caminho")["fonte"] == ROTULO
    assert fonte_do_regional(c, c.reg, pid) == ROTULO


# ── 6. chegada num centro ──────────────────────────────────────────────
def chegar(c, aid, dono, antes, x):
    """Chegam `x` de água em `aid` (envio de um doador). Em trânsito, o `dono` deixa a linha da água como `antes`
    ((status, quantidade), ou None para tirá-la da lista). Devolve a resposta de receber."""
    marcar(c, dono, aid, "agua", "urgente", x)
    enviar(c, c.reg, pedido(c, dono, aid, "agua", "aberto")["id"], x, DOADOR)
    if antes is None:
        tirar(c, dono, aid, "agua")
    else:
        marcar(c, dono, aid, "agua", *antes)
    return receber(c, dono, aid, pedido(c, dono, aid, "agua", "a_caminho")["id"])


@pytest.mark.parametrize("antes,x,depois", [
    pytest.param(None, 200, ("sobrando", 200), id="fora da lista"),
    pytest.param(("ok", None), 200, ("sobrando", 200), id="OK sem quantidade"),
    pytest.param(("ok", 100), 200, ("sobrando", 300), id="OK com quantidade soma"),
    pytest.param(("sobrando", 40), 100, ("sobrando", 140), id="Sobrando com quantidade soma"),
    pytest.param(("sobrando", None), 100, ("sobrando", 100), id="Sobrando sem quantidade ganha o que chegou"),
    pytest.param(("urgente", 300), 100, ("urgente", 200), id="Urgente cai para N menos X"),
    pytest.param(("precisa", 300), 300, ("sobrando", 300), id="Precisa atendida vira Sobrando"),
    pytest.param(("urgente", 100), 300, ("sobrando", 300), id="Urgente mais que atendida vira Sobrando com tudo"),
    pytest.param(("precisa", 100), 300, ("sobrando", 300), id="Precisa mais que atendida vira Sobrando com tudo"),
    pytest.param(("urgente", None), 100, ("urgente", None), id="Urgente sem quantidade não muda"),
    pytest.param(("precisa", None), 100, ("precisa", None), id="Precisa sem quantidade não muda"),
])
def test_o_que_chega_no_centro_segue_a_regra_do_centro(cena, antes, x, depois):
    c = cena
    cid = novo_centro(c, admin(c))
    r = chegar(c, cid, admin(c), antes, x)
    assert r.status_code == 200, r.text
    assert estoque(c, admin(c), cid)["Água"] == depois
    assert marcacao.resumido(r.json()["item_agora"]) == depois


def test_ambulancia_que_chega_no_centro_com_a_linha_tirada_nao_entra_na_lista(cena):
    c = cena
    cid = novo_centro(c, admin(c))
    marcar(c, admin(c), cid, "ambulancia", "precisa", 2)
    enviar(c, c.reg, pedido(c, admin(c), cid, "ambulancia", "aberto")["id"], 2, DOADOR)
    tirar(c, admin(c), cid, "ambulancia")
    r = receber(c, admin(c), cid, pedido(c, admin(c), cid, "ambulancia", "a_caminho")["id"])
    assert r.status_code == 200 and marcacao.resumido(r.json()["item_agora"]) == (None, None)
    assert "Ambulância" not in estoque(c, admin(c), cid)


@pytest.mark.parametrize("antes,x,depois", [
    pytest.param(None, 200, (None, 200), id="fora da lista volta com o que chegou"),
    pytest.param(("ok", None), 200, ("ok", 200), id="OK sem quantidade ganha o que chegou"),
    pytest.param(("ok", 100), 200, ("ok", 300), id="OK com quantidade soma e continua OK"),
    pytest.param(("urgente", 100), 300, ("urgente", None), id="Urgente mais que atendida: a marca do gestor fica"),
])
def test_o_que_chega_num_abrigo_segue_a_regra_de_sempre(cena, antes, x, depois):
    c = cena
    r = chegar(c, c.b, c.gb, antes, x)
    assert r.status_code == 200, r.text
    assert estoque(c, c.gb, c.b)["Água"] == depois


# ── 7. o centro como destino ───────────────────────────────────────────
@pytest.mark.parametrize("status", ["urgente", "precisa"])
def test_centro_que_marca_urgente_ou_precisa_com_quantidade_abre_pedido_que_o_regional_ve_e_atende(cena, status):
    c = cena
    cid = novo_centro(c, admin(c))
    agua_sobrando_na_origem(c, 500)
    marcar(c, admin(c), cid, "agua", status, 300)
    [p] = [p for p in pedidos_do_regional(c, c.reg) if p["abrigo_id"] == cid]
    assert (p["abrigo_nome"], p["estado"], p["quantidade"], p["prioridade"]) == (NOME, "aberto", 300, status)
    assert enviar(c, c.reg, p["id"], 300, de_abrigo(c.a)).status_code == 200
    assert fila(c, admin(c), cid, "agua") == [("a_caminho", 300)]
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 200)


# ── 8. o que saiu ──────────────────────────────────────────────────────
ORIGENS = ["abrigo", "centro"]


def origem(c, tipo) -> tuple[int, int]:
    """(id, quem lê as saídas) de um abrigo ou de um centro que pode mandar."""
    return (c.a, c.ga) if tipo == "abrigo" else (novo_centro(c, admin(c)), admin(c))


def fonte_de(tipo, oid) -> dict:
    return de_abrigo(oid) if tipo == "abrigo" else de_centro(oid)


def saidas(c, quem, oid) -> list[dict]:
    r = c.cli.get(f"/brasil/abrigos/{oid}/saidas", headers=como(quem))
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("tipo", ORIGENS)
def test_saidas_traz_so_a_caminho_e_recebido_com_campos_fechados_e_destino_generico(cena, tipo):
    c = cena
    oid, quem = origem(c, tipo)
    marcar(c, quem, oid, "agua", "sobrando", 500)
    agua_urgente_no_destino(c, 300)
    enviar_e_receber(c, 100, fonte_de(tipo, oid))  # recebido
    assert enviar(c, c.reg, pedido(c, c.gb, c.b, "agua", "aberto")["id"], 200, fonte_de(tipo, oid)).status_code == 200
    executar(c, "INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado, fonte_tipo, fonte_abrigo_id, enviado_em) "
                "VALUES (?,?,?,?,?,?,?)", c.b, item(c, "agua"), 50, "cancelado", tipo, oid, "2026-12-15T10:00:00+00:00")
    lista = saidas(c, quem, oid)
    assert [set(s) for s in lista] == [CAMPOS_SAIDA] * 2
    assert sorted(s["quantidade"] for s in lista) == [100, 200]  # o cancelado, de 50, não conta
    assert {(s["item_nome"], s["unidade"], s["destino"]) for s in lista} == {("Água", "litros", OUTRO_ABRIGO)}


@pytest.mark.parametrize("tipo", ORIGENS)
def test_saidas_traz_as_50_mais_recentes_primeiro(cena, tipo):
    c = cena
    oid, quem = origem(c, tipo)
    minuto = lambda k: (k * 7) % 52  # noqa: E731 -- embaralha 1..51: nem a ordem do id nem a inversa dá a ordem certa
    linhas = [(c.b, item(c, "agua"), k, "a_caminho" if k % 2 else "recebido", tipo, oid,
                        f"2026-12-15T10:{minuto(k):02d}:00+00:00") for k in range(1, 52)]
    conn = db.conectar(c.rotas.CFG)
    conn.executemany("INSERT INTO pedidos (abrigo_id, item_id, quantidade, estado, fonte_tipo, fonte_abrigo_id, enviado_em) "
                     "VALUES (?,?,?,?,?,?,?)", linhas)
    conn.commit()
    conn.close()
    esperado = sorted(range(1, 52), key=minuto, reverse=True)[:50]  # o mais antigo (minuto 1) fica de fora
    assert [s["quantidade"] for s in saidas(c, quem, oid)] == esperado


@pytest.mark.parametrize("tipo", ORIGENS)
def test_saidas_de_envio_a_destino_sensivel_mostra_so_outro_abrigo_da_regiao(cena, tipo):
    c = cena
    secreto = novo_abrigo(c.cli, c.gb, "poa", "Casa Abrigo Sigilosa Fictícia", sensivel=True)
    aprovado = c.cli.post(f"/brasil/admin/sensiveis/{c.reg}/{secreto}/aprovar", headers=como(admin(c)))
    assert aprovado.status_code == 200, aprovado.text  # sem aprovação o Regional nem vê o abrigo sensível
    oid, quem = origem(c, tipo)
    marcar(c, quem, oid, "agua", "sobrando", 500)
    marcar(c, c.gb, secreto, "agua", "urgente", 300)
    pid = pedido(c, c.gb, secreto, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 300, fonte_de(tipo, oid)).status_code == 200
    lista = saidas(c, quem, oid)
    assert [(set(s), s["destino"]) for s in lista] == [(CAMPOS_SAIDA, OUTRO_ABRIGO)]
    assert "Sigilosa" not in str(lista)


# ── 9. a exclusão de centros ───────────────────────────────────────────
def forma(rota: str) -> str:
    """A rota sem os nomes dos parâmetros: `{abrigo_id}` e `{id}` são o mesmo."""
    return re.sub(r"\{[^}]*\}", "{}", rota)


def rotas_get_e_post(app) -> set[tuple[str, str]]:
    return {(m.upper(), forma(p)) for p, ops in app.openapi()["paths"].items() for m in ops if m in ("get", "post")}


PESSOA_DO_CENTRO = "Pessoa Fictícia Do Centro"
NOVO_ABRIGO = {"nome": "Abrigo Novo Fictício", **PONTOS["poa"], "capacidade": 10, "tipo": "temporario"}
CHEGADA = {"pessoas": [{"nome": "Chegada Fictícia", "nome_mae": "Mãe Fictícia"}]}
BUSCA = {"nome": "Pessoa Fictícia"}
# Rotas que devolvem abrigos ou pessoas e nunca mostram um centro: (rota) -> [(quem chama, alvo, corpo)]. O alvo diz
# o que entra no caminho: "centro" (e "pessoa", a que está no centro) deve dar 404; "abrigo" e "nenhum" dão 200 sem o centro.
SEM_CENTRO = {
    ("GET", "/brasil/abrigos"): [("gestor", "nenhum", None)],
    ("POST", "/brasil/abrigos"): [("gestor", "nenhum", NOVO_ABRIGO)],
    ("GET", "/brasil/abrigos/{abrigo_id}"): [("gestor", "centro", None)],
    ("GET", "/brasil/abrigos/{abrigo_id}/mapa"): [("gestor", "centro", None)],
    ("POST", "/brasil/dev/abrigos/{abrigo_id}/verificar"): [("gestor", "centro", None)],
    ("GET", "/brasil/abrigos/{abrigo_id}/pessoas"): [("gestor", "centro", None)],
    ("GET", "/brasil/abrigos/{abrigo_id}/lotacao"): [("gestor", "centro", None)],
    ("GET", "/brasil/abrigos/{abrigo_id}/taxas"): [("gestor", "centro", None)],
    ("POST", "/brasil/abrigos/{abrigo_id}/chegadas"): [("gestor", "centro", CHEGADA)],
    ("POST", "/brasil/abrigos/{abrigo_id}/busca"): [("gestor", "centro", BUSCA), ("gestor", "abrigo", BUSCA)],
    ("POST", "/brasil/abrigados/{pessoa_id}/saida"): [("gestor", "pessoa", None)],
    ("GET", "/brasil/regional/abrigos/{abrigo_id}"): [("regional", "centro", None)],
    ("POST", "/brasil/regional/abrigos/{abrigo_id}/verificar"): [("regional", "centro", None)],
    ("GET", "/brasil/admin/sensiveis"): [("admin", "nenhum", None)],
    ("POST", "/brasil/admin/sensiveis/{regional_id}/{abrigo_id}/aprovar"): [("admin", "centro", None)],
    ("POST", "/brasil/admin/sensiveis/{regional_id}/{abrigo_id}/revogar"): [("admin", "centro", None)],
    ("POST", "/brasil/admin/sensiveis/{regional_id}/{abrigo_id}/conferir"): [("admin", "centro", None)],
    # a ONG e o gestor só chegam ao abrigo pelo vínculo de `ong_abrigos` sobre `vista_abrigos`: o centro dá 404
    ("GET", "/brasil/ong/abrigos"): [("ong", "nenhum", None)],
    ("POST", "/brasil/ong/abrigos"): [("ong", "nenhum", NOVO_ABRIGO)],
    ("POST", "/brasil/ong/abrigos/{abrigo_id}/gestor/remover"): [("ong", "centro", None)],
    ("POST", "/brasil/abrigos/{abrigo_id}/gestor/sair"): [("gestor", "centro", None)],
    ("POST", "/brasil/abrigos/{abrigo_id}/ong/sair"): [("gestor", "centro", None)],
    # a saída e os avisos (ADR 0020) são só do abrigo de origem: o centro pula o "Saiu"
    ("GET", "/brasil/abrigos/{abrigo_id}/avisos"): [("gestor", "centro", None)],
    ("POST", "/brasil/abrigos/{abrigo_id}/saidas/{pedido_id}/saiu"): [("gestor", "centro", None)],
    ("POST", "/brasil/abrigos/{abrigo_id}/saidas/{pedido_id}/recusar"): [("gestor", "centro", None)],
}
# Rotas que podem mostrar um centro (cada uma tem teste próprio acima ou em "nenhuma resposta traz capacidade").
MOSTRA_CENTRO = {
    ("GET", "/brasil/centros"), ("POST", "/brasil/centros"), ("GET", "/brasil/centros/{id}"),
    ("GET", "/brasil/regional/painel"), ("GET", "/brasil/regional/mapa"),
    ("GET", "/brasil/regional/relatorio"), ("GET", "/brasil/regional/relatorio.csv"),
    ("POST", "/brasil/regional/abrigos/{abrigo_id}/assumir"),
    ("GET", "/brasil/regional/pedidos"), ("POST", "/brasil/regional/pedidos/{pedido_id}/enviar"),
    ("GET", "/brasil/regional/necessidades"), ("GET", "/brasil/regional/envios"), ("GET", "/brasil/regional/contestacoes"),
    ("POST", "/brasil/regional/pedidos/{pedido_id}/contestacao"),
    ("POST", "/brasil/regional/pedidos/{pedido_id}/escalar"), ("POST", "/brasil/regional/pedidos/{pedido_id}/cancelar"),
    ("GET", "/brasil/abrigos/{abrigo_id}/estoque"), ("GET", "/brasil/abrigos/{abrigo_id}/pedidos"),
    ("POST", "/brasil/abrigos/{abrigo_id}/pedidos/{pedido_id}/receber"), ("GET", "/brasil/abrigos/{abrigo_id}/saidas"),
}
# Rotas que não devolvem abrigo nem pessoa abrigada: campanhas, crises, usuários, catálogo de itens, cadastro...
NAO_DEVOLVEM_LUGAR = {
    ("POST", "/brasil/regional/busca"),  # só pessoas de abrigos pela vista_abrigos; teste do centro em test_busca_regional.py
    ("GET", "/brasil/campanhas"), ("POST", "/brasil/campanhas"), ("GET", "/brasil/campanhas/{cid}"),
    ("GET", "/brasil/campanhas/{cid}/voluntarios"), ("POST", "/brasil/campanhas/{cid}/voluntarios"),
    ("POST", "/brasil/campanhas/{cid}/convites"), ("GET", "/brasil/campanhas/{cid}/situacao"),
    ("POST", "/brasil/convites/previa"), ("GET", "/brasil/voluntarios/disponiveis"),
    ("GET", "/brasil/voluntario/{uid}/campanhas"), ("GET", "/brasil/ong/{org_id}/painel"),
    ("POST", "/brasil/ingestao"), ("POST", "/brasil/eventos"), ("GET", "/brasil/crises/nao-verificadas"),
    ("POST", "/brasil/chat"), ("GET", "/brasil/crises/{crisis_id}/matching"), ("GET", "/brasil/crises/{crisis_id}/plano"),
    ("POST", "/brasil/crises/{crisis_id}/notificar"), ("GET", "/brasil/notificacoes"), ("GET", "/brasil/distribuicao"),
    ("GET", "/brasil/previsoes"), ("GET", "/brasil/abrigos/municipio"), ("GET", "/brasil/centros/municipio"),
    ("GET", "/brasil/itens/grupos"),
    # a fila não diz de qual abrigo o item veio (ADR 0022); teste próprio em test_itens_novos.py
    ("GET", "/brasil/regional/itens-novos"), ("POST", "/brasil/regional/itens-novos/{item_id}/aprovar"),
    ("POST", "/brasil/regional/itens-novos/{item_id}/juntar"),
    ("POST", "/brasil/itens"), ("GET", "/brasil/admin/regionais"),
    ("POST", "/brasil/admin/regionais/{uid}/confirmar"), ("GET", "/brasil/regional/eu"), ("GET", "/brasil/municipios"),
    ("GET", "/brasil/regional/municipios"), ("GET", "/brasil/saude"), ("GET", "/brasil/malha"), ("POST", "/brasil/login"),
    ("POST", "/brasil/admin/gestores-abrigo"), ("POST", "/brasil/admin/regionais"), ("POST", "/brasil/dev/usuario/{perfil}"),
    ("GET", "/brasil/usuarios/{uid}"), ("GET", "/brasil/crises"), ("POST", "/brasil/crises/{crisis_id}/inscrever"),
    ("POST", "/brasil/crises/{crisis_id}/cancelar"), ("GET", "/brasil/usuarios/{uid}/inscricoes"),
    ("GET", "/brasil/ingestao/status"),
    ("GET", "/brasil/admin/fontes"), ("POST", "/brasil/admin/fontes"), ("POST", "/brasil/admin/fontes/previa"),  # ADR 0028
    ("POST", "/brasil/admin/fontes/{fonte}/testar"),
    # ONG (ADR 0014): município de um ponto, convites de gestão, itens e pedidos da ONG; nenhum lê `vista_lugares`
    ("GET", "/brasil/ong/abrigos/municipio"), ("GET", "/brasil/ong/convites"), ("POST", "/brasil/ong/convites"),
    ("POST", "/brasil/ong/convites/{id}/cancelar"), ("GET", "/brasil/ong/itens"), ("GET", "/brasil/ong/pedidos"),
    ("POST", "/brasil/ong/pedidos"), ("POST", "/brasil/convites-gestao/consultar"),
    ("POST", "/brasil/convites-gestao/aceitar"), ("POST", "/brasil/convites-gestao/recusar"),
}


def test_toda_rota_get_e_post_da_api_esta_classificada_quanto_a_centros(cena):
    registradas = rotas_get_e_post(cena.cli.app)
    classificadas = {(m, forma(p)) for m, p in (*SEM_CENTRO, *MOSTRA_CENTRO, *NAO_DEVOLVEM_LUGAR)}
    assert (sorted(registradas - classificadas), sorted(classificadas - registradas)) == ([], [])


@pytest.fixture
def centro_mal_visto(cena):
    """Um centro com a pior linha possível em `abrigos`: do gestor `ga`, sensível, com uma pessoa gravada nele, e o
    abrigo `a` verificado (a busca então olha todos os abrigos do gestor). A API nunca grava isso; a exclusão tem de
    valer pela marca de `centros`, não por um acaso dos dados."""
    c = cena
    c.centro = novo_centro(c, c.reg)
    executar(c, "UPDATE abrigos SET gestor_id=?, sensivel=1 WHERE id=?", c.ga, c.centro)
    executar(c, "UPDATE abrigos SET verificado=1 WHERE id=?", c.a)
    c.pessoa = executar(c, "INSERT INTO abrigados (abrigo_id, nome, nome_mae, nome_busca, entrada_em) VALUES (?,?,?,?,?)",
                        c.centro, PESSOA_DO_CENTRO, "Mãe Fictícia", "pessoa ficticia do centro", "2026-12-15T10:00:00+00:00")
    return c


def test_centro_nunca_aparece_em_pessoas_busca_abrigos_de_protecao_nem_verificacao(centro_mal_visto):
    c = centro_mal_visto
    alvos = {"centro": c.centro, "abrigo": c.a, "pessoa": c.pessoa, "nenhum": 0}
    falhas = []
    for (metodo, rota), chamadas in SEM_CENTRO.items():
        for quem, alvo, corpo_ in chamadas:
            url = rota.format(abrigo_id=alvos[alvo], pessoa_id=c.pessoa, regional_id=c.reg, pedido_id=1)
            r = c.cli.request(metodo, url, json=corpo_, headers=como(c.ids[quem]))
            esperado = 404 if alvo in ("centro", "pessoa") else 200
            if r.status_code != esperado or NOME in r.text or PESSOA_DO_CENTRO in r.text:
                falhas.append((metodo, rota, alvo, r.status_code))
    assert falhas == []
    assert consultar(c, "SELECT verificado FROM abrigos WHERE id=?", c.centro) == [(0,)]
    assert consultar(c, "SELECT COUNT(*) FROM abrigo_verificacoes") == [(0,)]
    assert consultar(c, "SELECT COUNT(*) FROM abrigo_aprovacoes") == [(0,)]
    assert consultar(c, "SELECT COUNT(*), COUNT(saida_em) FROM abrigados WHERE abrigo_id=?", c.centro) == [(1, 0)]


def test_gestor_dono_da_linha_do_centro_nao_o_edita_pela_rota_do_abrigo(centro_mal_visto):
    c = centro_mal_visto
    r = c.cli.put(f"/brasil/abrigos/{c.centro}", json={**NOVO_ABRIGO, "nome": "Tomado Fictício"}, headers=como(c.ga))
    assert r.status_code == 404
    assert ler(c, c.reg, c.centro).json()["nome"] == NOME


# ── 10. toda consulta a `abrigos` passa por uma vista ───────────────────
MODULOS = Path(__file__).resolve().parent.parent
TABELA = r"""[\s"'`]+(?:\w+\.)?abrigos\b"""
ESCRITA = re.compile(r"\b(INSERT(?:\s+OR\s+\w+)?\s+INTO|REPLACE\s+INTO|UPDATE(?:\s+OR\s+\w+)?|DELETE\s+FROM)" + TABELA,
                     re.IGNORECASE)
# FROM e JOIN, e a lista com vírgula (`FROM pedidos p, abrigos a`); o subselect também cai aqui, é outro FROM
LEITURA = re.compile(r"\b(?:FROM|JOIN)" + TABELA + r"|\bFROM\s+(?:\w+(?:\s+(?:AS\s+)?\w+)?\s*,\s*)+abrigos\b",
                     re.IGNORECASE)
# a única leitura direta que existe: a definição das duas vistas, no esquema do db.py
VISTAS_DO_ESQUEMA = re.compile(r"CREATE\s+VIEW\s+IF\s+NOT\s+EXISTS\s+vista_(?:abrigos|lugares)\s+AS\b.*?;",
                               re.IGNORECASE | re.DOTALL)
# (módulo, tipo) -> (quantas vezes, por que é seguro para o centro). Só escrita: vista não grava. Uma escrita a mais, em
# qualquer módulo (a semente incluída), falha o teste: quem a escreve decide, e registra aqui, se o centro entra.
DIRETAS = {
    ("abrigos.py", "INTO"): (1, "criar_abrigo: a linha é do gestor, nunca marcada em `centros`"),
    ("abrigos.py", "UPDATE"): (2, "editar_abrigo e dev_verificar: só chegam à linha por abrigo_do_gestor, que recusa o centro"),
    ("centros.py", "INTO"): (1, "criar_centro: a linha de `abrigos` e a marca em `centros`, na mesma transação"),
    ("centros.py", "UPDATE"): (1, "editar_centro: depois de centro_de, que só deixa passar centro"),
    ("cobertura.py", "UPDATE"): (1, "verificar: a linha vem de abrigo_do_regional, que recusa o centro com 404"),
    ("ong.py", "INTO"): (1, "ong_criar_abrigo: a linha nasce da ONG, nunca marcada em `centros`"),
    ("ong.py", "UPDATE"): (3, "zerar_verificacao, _trocar_para_ong e convite_aceitar: o abrigo vem de `vista_abrigos`, que recusa o centro"),
    ("semear_teste.py", "INTO"): (1, "cria os abrigos de teste, que nunca são centro; o centro nasce em centros.criar"),
    ("semear_teste.py", "DELETE FROM"): (1, "recria os abrigos de teste: apaga os de `gestor` e `gestor2` e os centros do `regional`"),
}
# Funções de cobertura.py que devolvem lugares (abrigos e centros); as constantes de consulta que
# trazem os centros saem de abrigos.py, ver `nomes_com_centros`.
FUNCOES_COM_CENTROS = {"lugares_visiveis", "lugar_do_regional"}
# Módulo -> por que lê os lugares (abrigos e centros). Escolher `vista_lugares` em vez de `vista_abrigos` é o que deixa
# o centro entrar.
LEEM_LUGARES = {
    "abrigos.py": "define as consultas prontas sobre `vista_lugares`",
    "cartoes.py": "o item no lugar: o centro não tem conta e cede tudo o que tem",
    "centros.py": "o centro é o objeto do módulo: lista, lê e confere o centro",
    "cobertura.py": "visão do Regional: abrigos de um lado, centros do outro",
    "db.py": "define as duas vistas no esquema",
    "necessidades.py": "o centro também pede e é origem sugerida; em \"Sem contagem\" só entram abrigos",
    "pedidos.py": "nome do destino e da origem do pedido: o centro entra como lugar",
    "relatorios.py": "uma linha por abrigo e centro da visão; pessoas e capacidade só dos abrigos",
    "semear_teste.py": "apaga também os centros do `regional` e o que depende deles: precisa ver abrigos e centros",
}


def textos(fonte: str) -> list[str]:
    """Os textos literais de um módulo (as partes fixas de f-string também)."""
    return [no.value for no in ast.walk(ast.parse(fonte)) if isinstance(no, ast.Constant) and isinstance(no.value, str)]


def leituras_de_abrigos(fonte: str, esquema: bool = False) -> int:
    """Quantas vezes o módulo lê a tabela `abrigos` direto. Com `esquema`, as duas vistas do db.py ficam de fora."""
    total = 0
    for texto in textos(fonte):
        if esquema:
            texto = VISTAS_DO_ESQUEMA.sub(" ", texto)
        total += len(LEITURA.findall(ESCRITA.sub(" ", texto)))  # sem a escrita, `DELETE FROM abrigos` não é leitura
    return total


def escritas_em_abrigos(fonte: str) -> Counter:
    """Cada escrita na tabela `abrigos` do módulo, por tipo: INTO, UPDATE ou DELETE FROM."""
    usos = Counter()
    for texto in textos(fonte):
        for m in ESCRITA.finditer(texto):
            inicio = m.group(1).split()[0].upper()
            usos["INTO" if inicio in ("INSERT", "REPLACE") else "UPDATE" if inicio == "UPDATE" else "DELETE FROM"] += 1
    return usos


def nomes_com_centros(fonte: str) -> set[str]:
    """As constantes do topo do módulo cujo valor nomeia `vista_lugares`."""
    return {alvo.id for no in ast.parse(fonte).body if isinstance(no, (ast.Assign, ast.AnnAssign)) and no.value is not None
            and "vista_lugares" in ast.unparse(no.value)
            for alvo in (no.targets if isinstance(no, ast.Assign) else [no.target]) if isinstance(alvo, ast.Name)}


def usa_lugares(fonte: str, nomes: set[str]) -> bool:
    """Um texto do módulo nomeia `vista_lugares`, ou o módulo usa um dos `nomes` que trazem os centros."""
    if any("vista_lugares" in t for t in textos(fonte)):
        return True
    return any(isinstance(no, ast.Name) and no.id in nomes
               or isinstance(no, ast.Attribute) and no.attr in nomes
               or isinstance(no, ast.alias) and no.name in nomes
               for no in ast.walk(ast.parse(fonte)))


def fontes_dos_modulos() -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(MODULOS.glob("*.py"))}


def leituras_diretas_por_modulo() -> dict[str, int]:
    achadas = {nome: leituras_de_abrigos(fonte, esquema=nome == "db.py") for nome, fonte in fontes_dos_modulos().items()}
    return {nome: quantas for nome, quantas in achadas.items() if quantas}


def escritas_por_modulo() -> dict[tuple[str, str], int]:
    return {(nome, tipo): quantas for nome, fonte in fontes_dos_modulos().items()
            for tipo, quantas in escritas_em_abrigos(fonte).items()}


def nomes_que_incluem_centros(fontes: dict[str, str]) -> set[str]:
    return nomes_com_centros(fontes["abrigos.py"]) | FUNCOES_COM_CENTROS


def modulos_que_usam_lugares() -> set[str]:
    fontes = fontes_dos_modulos()
    nomes = nomes_que_incluem_centros(fontes)
    return {nome for nome, fonte in fontes.items() if usa_lugares(fonte, nomes)}


def test_nenhum_modulo_le_a_tabela_abrigos_direto_so_as_vistas():
    assert leituras_diretas_por_modulo() == {}


def test_as_escritas_na_tabela_abrigos_sao_exatamente_as_conferidas():
    assert escritas_por_modulo() == {chave: quantas for chave, (quantas, _) in DIRETAS.items()}


def test_so_os_modulos_conferidos_leem_os_lugares_com_os_centros():
    assert sorted(modulos_que_usam_lugares()) == sorted(LEEM_LUGARES)


def test_as_consultas_de_abrigos_py_que_trazem_os_centros_sao_achadas_pelo_valor():
    assert nomes_com_centros(fontes_dos_modulos()["abrigos.py"]) != set()


# o próprio guarda, com módulos de mentira: a leitura direta reprova e a leitura pela vista passa
@pytest.mark.parametrize("fonte", [
    pytest.param('SQL = "SELECT * FROM abrigos WHERE id=?"', id="from"),
    pytest.param('SQL = "SELECT 1 FROM pedidos p JOIN abrigos a ON a.id = p.abrigo_id"', id="join"),
    pytest.param('SQL = "SELECT 1 FROM pedidos WHERE abrigo_id IN (SELECT id FROM abrigos WHERE uf=?)"', id="subselect"),
    pytest.param('SQL = "SELECT 1 FROM pedidos p, abrigos a WHERE a.id = p.abrigo_id"', id="virgula_depois"),
    pytest.param('SQL = "SELECT 1 FROM abrigos a, pedidos p WHERE a.id = p.abrigo_id"', id="virgula_antes"),
    pytest.param('SQL = "UPDATE abrigos SET nome=(SELECT nome FROM abrigos WHERE id=1) WHERE id=2"', id="dentro_de_escrita"),
    pytest.param('SQL = f"SELECT * FROM main.abrigos WHERE gestor_id={gestor}"', id="f_string_com_esquema"),
])
def test_o_guarda_reprova_a_leitura_direta_da_tabela(fonte):
    assert leituras_de_abrigos(fonte) == 1


@pytest.mark.parametrize("fonte", [
    pytest.param('SQL = "SELECT * FROM vista_abrigos WHERE id=?"', id="vista_abrigos"),
    pytest.param('SQL = "SELECT * FROM vista_lugares l JOIN centros c ON c.abrigo_id = l.id"', id="vista_lugares"),
    pytest.param('SQL = "SELECT 1 FROM pedidos p, vista_abrigos a WHERE a.id = p.abrigo_id"', id="vista_em_lista"),
    pytest.param('SQL = "INSERT INTO abrigos (nome) VALUES (?)"', id="insert"),
    pytest.param('SQL = "UPDATE abrigos SET nome=? WHERE id=?"', id="update"),
    pytest.param('SQL = "DELETE FROM abrigos WHERE id=?"', id="delete"),
])
def test_o_guarda_aceita_a_leitura_pela_vista_e_nao_confunde_escrita_com_leitura(fonte):
    assert leituras_de_abrigos(fonte) == 0


def test_o_guarda_conta_cada_escrita_na_tabela_por_tipo():
    fonte = ('A = "INSERT INTO abrigos (nome) VALUES (?)"\nB = "UPDATE abrigos SET nome=?"\n'
             'C = "DELETE FROM abrigos WHERE id=?"\nD = "SELECT * FROM vista_abrigos"')
    assert escritas_em_abrigos(fonte) == {"INTO": 1, "UPDATE": 1, "DELETE FROM": 1}


def test_o_guarda_so_perdoa_a_leitura_direta_dentro_das_duas_vistas_do_esquema():
    esquema = ('ESQUEMA = """CREATE VIEW IF NOT EXISTS vista_abrigos AS SELECT * FROM abrigos WHERE id NOT IN '
               '(SELECT abrigo_id FROM centros);\n'
               'CREATE VIEW IF NOT EXISTS vista_lugares AS SELECT l.id FROM abrigos l LEFT JOIN centros c ON c.abrigo_id = l.id;\n'
               'CREATE VIEW IF NOT EXISTS vista_outra AS SELECT * FROM abrigos;"""')
    assert leituras_de_abrigos(esquema, esquema=True) == 1  # só a vista que não é uma das duas
    assert leituras_de_abrigos(esquema) == 3  # fora do db.py, nenhuma é perdoada


@pytest.mark.parametrize("fonte", [
    pytest.param('SQL = "SELECT * FROM vista_lugares WHERE id=?"', id="texto_com_a_vista"),
    pytest.param('SQL_X = "SELECT 1"\nusa = SQL_LUGARES', id="nome_de_constante"),
    pytest.param('from .abrigos import lugares_visiveis', id="importa_funcao"),
    pytest.param('x = abrigos.lugar_do_regional(conn, 1)', id="atributo_de_funcao"),
])
def test_o_guarda_acha_o_modulo_que_traz_os_centros(fonte):
    assert usa_lugares(fonte, {"SQL_LUGARES", "lugares_visiveis", "lugar_do_regional"}) is True


def test_o_guarda_nao_acha_o_modulo_que_so_le_abrigos():
    fonte = 'from .abrigos import SQL_ABRIGO\nSQL = "SELECT * FROM vista_abrigos WHERE id=?"'
    assert usa_lugares(fonte, {"SQL_LUGARES", "lugares_visiveis", "lugar_do_regional"}) is False


def test_o_guarda_deriva_as_constantes_com_centros_do_valor():
    fonte = ('LUGARES = "SELECT * FROM vista_lugares"\nABRIGOS = "SELECT * FROM vista_abrigos"\n'
             'ANOTADA: str = "SELECT * FROM vista_lugares WHERE id=?"\n')
    assert nomes_com_centros(fonte) == {"LUGARES", "ANOTADA"}


# ── 11. capacidade, tipo e pessoas de centro nunca saem ─────────────────
def chaves(x) -> set[str]:
    if isinstance(x, dict):
        return set(x) | {k for v in x.values() for k in chaves(v)}
    if isinstance(x, list):
        return {k for v in x for k in chaves(v)}
    return set()


def test_nenhuma_resposta_sobre_o_centro_traz_capacidade_tipo_ou_pessoas(cena):
    c = cena
    cobrir(c.cli, c.reg2, POA)  # Porto Alegre dividida: o Regional pode assumir o centro do admin
    cid = novo_centro(c, admin(c))
    marcar(c, admin(c), cid, "agua", "urgente", 300)  # o centro pede
    marcar(c, admin(c), cid, "colchoes", "sobrando", 50)  # e manda
    marcar(c, c.gb, c.b, "colchoes", "urgente", 20)
    mandou = enviar(c, c.reg, pedido(c, c.gb, c.b, "colchoes", "aberto")["id"], 20, de_centro(cid))
    respostas = [criar(c, c.reg, nome="Outro Centro Fictício"), ler(c, c.reg, cid), editar(c, admin(c), cid),
                 c.cli.get("/brasil/centros", headers=como(c.reg)), c.cli.get("/brasil/regional/painel", headers=como(c.reg)),
                 c.cli.get("/brasil/regional/pedidos", headers=como(c.reg)), mandou,
                 c.cli.get(f"/brasil/abrigos/{cid}/estoque", headers=como(admin(c))),
                 c.cli.get(f"/brasil/abrigos/{cid}/pedidos", headers=como(admin(c))),
                 c.cli.get(f"/brasil/abrigos/{cid}/saidas", headers=como(admin(c))), assumir(c, c.reg, cid)]
    assert [r.status_code for r in respostas] == [200] * len(respostas)
    painel = respostas[4].json()["centros"]  # `abrigos`, ao lado, tem capacidade: é de abrigo
    assert chaves([*(r.json() for r in respostas[:4]), painel, *(r.json() for r in respostas[5:])]) & SO_DE_ABRIGO == set()


# ── 12. mudar o município do centro ────────────────────────────────────
OUTRO_PONTO_DE_POA = {"lat": -30.05, "lon": -51.2}


def centro_dividido_do_admin(c) -> int:
    """Centro do admin em Porto Alegre, que `regional` e `regional2` cobrem: os dois o veem e ninguém o assumiu.
    Os dois cobrem também Canoas."""
    cobrir(c.cli, c.reg, POA, CANOAS)
    cobrir(c.cli, c.reg2, POA, CANOAS)
    return novo_centro(c, admin(c))


@pytest.mark.parametrize("onde", ["eldorado", "canoas"])  # sem Regional; coberta só pelo outro Regional
def test_regional_que_muda_o_centro_compartilhado_para_fora_da_sua_cobertura_422_nada_muda_e_nao_o_assume(cena, onde):
    c = cena
    cobrir(c.cli, c.reg2, POA, CANOAS)
    cid = novo_centro(c, admin(c))
    antes = ler(c, c.reg, cid).json()
    assert editar(c, c.reg, cid, onde, nome="Centro Fictício Movido", endereco="Av. Nova, 5", ativo=False).status_code == 422
    assert ler(c, c.reg, cid).json() == antes
    assert antes["visao"]["dono"] == "ninguem" and ler(c, c.reg2, cid).status_code == 200


def test_regional_nao_muda_o_municipio_do_centro_que_outro_regional_tambem_ve_sem_assumir_409_e_nada_muda(cena):
    c = cena
    cid = centro_dividido_do_admin(c)
    antes = ler(c, c.reg, cid).json()
    r = editar(c, c.reg, cid, "canoas", nome="Centro Fictício Movido", endereco="Av. Nova, 5", ativo=False)
    assert r.status_code == 409, r.text
    assert ler(c, c.reg, cid).json() == antes
    assert ler(c, c.reg2, cid).status_code == 200


def test_regional_edita_nome_endereco_ativo_e_ponto_dentro_do_municipio_do_centro_que_outro_regional_tambem_ve(cena):
    c = cena
    cid = centro_dividido_do_admin(c)
    mudar_ativo(c, cid, False)  # desligar sem assumir é do admin; reativar fica livre para o Regional
    r = editar(c, c.reg, cid, nome="Centro Fictício Renomeado", endereco="Av. Nova, 5", ativo=True, **OUTRO_PONTO_DE_POA)
    assert r.status_code == 200, r.text
    assert (r.json()["nome"], r.json()["endereco"], r.json()["ativo"], r.json()["municipio_ibge"]) == (
        "Centro Fictício Renomeado", "Av. Nova, 5", True, POA)
    assert (r.json()["lat"], r.json()["lon"]) == (OUTRO_PONTO_DE_POA["lat"], OUTRO_PONTO_DE_POA["lon"])
    assert ler(c, c.reg2, cid).status_code == 200  # editar sem mudar de município não assume


def test_regional_que_assumiu_o_centro_compartilhado_muda_o_municipio_e_continua_com_ele(cena):
    c = cena
    cid = centro_dividido_do_admin(c)
    assert assumir(c, c.reg, cid).status_code == 200
    r = editar(c, c.reg, cid, "canoas", nome="Centro Fictício Movido")
    assert r.status_code == 200, r.text
    assert (r.json()["nome"], r.json()["municipio_ibge"], r.json()["visao"]["dono"]) == ("Centro Fictício Movido", CANOAS, "voce")
    assert ler(c, c.reg, cid).json() == r.json()


def test_depois_de_mudar_o_municipio_o_centro_fica_com_quem_mudou_mesmo_onde_outro_regional_o_veria(cena):
    c = cena
    cobrir(c.cli, c.reg, POA, CANOAS)
    cobrir(c.cli, c.reg2, CANOAS)
    cid = novo_centro(c, admin(c))  # só `regional` o vê em Porto Alegre
    r = editar(c, c.reg, cid, "canoas")
    assert r.status_code == 200, r.text
    assert r.json()["municipio_ibge"] == CANOAS and r.json()["visao"].get("dono") == "voce"
    assert (ler(c, c.reg2, cid).status_code, painel_centros(c, c.reg2)) == (404, [])


def test_regional_que_muda_o_municipio_leva_o_centro_mesmo_com_atribuicao_antiga_de_outro_regional_valida_no_destino(cena):
    c = cena
    cobrir(c.cli, c.reg2, POA, CANOAS)
    cid = novo_centro(c, c.reg2)  # nasce assumido por `regional2`
    cobrir(c.cli, c.reg2, CANOAS)  # `regional2` deixa Porto Alegre: a atribuição dele fica sem valor lá
    cobrir(c.cli, c.reg, POA, CANOAS)
    assert ler(c, c.reg, cid).status_code == 200  # agora só `regional` o vê, e a atribuição antiga continua gravada
    r = editar(c, c.reg, cid, "canoas", nome="Centro Fictício Movido")
    assert r.status_code == 200, r.text
    assert (r.json()["nome"], r.json()["municipio_ibge"], r.json()["visao"]["dono"]) == ("Centro Fictício Movido", CANOAS, "voce")
    assert ler(c, c.reg2, cid).status_code == 404


def test_admin_muda_o_municipio_do_centro_compartilhado_sem_assumir_e_sem_o_409(cena):
    c = cena
    cid = centro_dividido_do_admin(c)
    r = editar(c, admin(c), cid, "canoas", nome="Centro Fictício Movido")
    assert r.status_code == 200, r.text
    assert ler(c, admin(c), cid).json()["municipio_ibge"] == CANOAS
    assert [ler(c, q, cid).json()["visao"] for q in (c.reg, c.reg2)] == [
        {"motivo": "cobertura", "dividido": True, "dono": "ninguem"}] * 2


def test_admin_muda_o_municipio_do_centro_assumido_e_o_dono_continua_o_mesmo(cena):
    c = cena
    cobrir(c.cli, c.reg, POA, CANOAS)
    cobrir(c.cli, c.reg2, CANOAS)
    cid = novo_centro(c, c.reg)  # assumido por `regional`
    assert editar(c, admin(c), cid, "canoas").status_code == 200
    assert ler(c, c.reg, cid).json()["visao"]["dono"] == "voce"
    assert ler(c, c.reg2, cid).status_code == 404


# ── 13. centro inativo ─────────────────────────────────────────────────
def mudar_ativo(c, cid, ativo):
    """O admin liga ou desliga o centro (o nome e o ponto ficam os de `novo_centro`)."""
    r = editar(c, admin(c), cid, ativo=ativo)
    assert r.status_code == 200, r.text
    assert r.json()["ativo"] is ativo


def abertos_do_centro(c, cid) -> list[tuple]:
    """[(item, quantidade)] dos pedidos abertos ou escalados do centro, como o Regional os vê."""
    return sorted((p["item_nome"], p["quantidade"]) for p in pedidos_do_regional(c, c.reg)
                  if p["abrigo_id"] == cid and p["estado"] in ("aberto", "escalado"))


def test_centro_inativo_nao_manda_409_e_nem_o_estoque_nem_o_pedido_mudam(cena):
    c = cena
    cid = centro_com_agua(c, 500)
    pid = pedido_de_agua(c)
    mudar_ativo(c, cid, False)
    assert enviar(c, c.reg, pid, 100, de_centro(cid)).status_code == 409
    assert estoque(c, admin(c), cid)["Água"] == ("sobrando", 500)
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]
    mudar_ativo(c, cid, True)
    assert enviar(c, c.reg, pid, 100, de_centro(cid)).status_code == 200  # era só o interruptor


@pytest.mark.parametrize("status", ["urgente", "precisa"])
def test_centro_inativo_que_marca_urgente_ou_precisa_grava_a_linha_do_estoque_e_nao_abre_pedido(cena, status):
    c = cena
    cid = novo_centro(c, admin(c), ativo=False)
    marcar(c, admin(c), cid, "agua", status, 300)
    assert estoque(c, admin(c), cid)["Água"] == (status, 300)
    assert fila(c, admin(c), cid, "agua") == []
    assert abertos_do_centro(c, cid) == []


def test_desativar_o_centro_fecha_os_pedidos_abertos_e_escalados_e_deixa_o_estoque_como_esta(cena):
    c = cena
    cid = novo_centro(c, admin(c))
    marcar(c, admin(c), cid, "agua", "urgente", 300)
    marcar(c, admin(c), cid, "colchoes", "precisa", 20)
    assert escalar(c, c.reg, pedido(c, admin(c), cid, "colchoes", "aberto")["id"]).status_code == 200
    mudar_ativo(c, cid, False)
    assert (fila(c, admin(c), cid, "agua"), fila(c, admin(c), cid, "colchoes")) == ([("fechado", 300)], [("fechado", 20)])
    assert estoque(c, admin(c), cid) == {"Água": ("urgente", 300), "Colchões": ("precisa", 20)}
    assert abertos_do_centro(c, cid) == []


def test_regional_nao_desativa_o_centro_que_outro_regional_tambem_ve_sem_assumir_409_e_nada_muda(cena):
    c = cena
    cid = centro_dividido_do_admin(c)
    marcar(c, admin(c), cid, "agua", "urgente", 300)
    marcar(c, admin(c), cid, "colchoes", "precisa", 20)
    marcar(c, admin(c), cid, "roupas", "sobrando", 40)
    assert escalar(c, c.reg, pedido(c, admin(c), cid, "colchoes", "aberto")["id"]).status_code == 200
    r = editar(c, c.reg, cid, ativo=False)
    assert r.status_code == 409, r.text
    assert ler(c, c.reg, cid).json()["ativo"] is True
    assert (fila(c, admin(c), cid, "agua"), fila(c, admin(c), cid, "colchoes")) == ([("aberto", 300)], [("escalado", 20)])
    assert abertos_do_centro(c, cid) == [("Colchões", 20), ("Água", 300)]
    assert estoque(c, admin(c), cid) == {"Água": ("urgente", 300), "Colchões": ("precisa", 20), "Roupas": ("sobrando", 40)}
    assert ler(c, c.reg2, cid).status_code == 200  # a tentativa não o assumiu


def test_regional_que_assumiu_o_centro_compartilhado_o_desativa(cena):
    c = cena
    cid = centro_dividido_do_admin(c)
    assert assumir(c, c.reg, cid).status_code == 200
    r = editar(c, c.reg, cid, ativo=False)
    assert r.status_code == 200, r.text
    assert r.json()["ativo"] is False and ler(c, c.reg, cid).json()["ativo"] is False


def test_regional_que_e_o_unico_a_ver_o_centro_o_desativa_sem_assumir(cena):
    c = cena
    cid = novo_centro(c, admin(c))  # só `regional` cobre Porto Alegre
    r = editar(c, c.reg, cid, ativo=False)
    assert r.status_code == 200, r.text
    assert r.json()["ativo"] is False and ler(c, c.reg, cid).json()["ativo"] is False


def test_admin_desativa_o_centro_compartilhado_sem_assumir_e_sem_o_409(cena):
    c = cena
    cid = centro_dividido_do_admin(c)
    mudar_ativo(c, cid, False)
    assert [ler(c, q, cid).json()["ativo"] for q in (c.reg, c.reg2)] == [False, False]


def test_o_que_ja_estava_a_caminho_do_centro_inativo_chega_pela_regra_da_chegada_sem_abrir_pedido(cena):
    c = cena
    cid = novo_centro(c, admin(c))
    marcar(c, admin(c), cid, "agua", "urgente", 300)
    assert enviar(c, c.reg, pedido(c, admin(c), cid, "agua", "aberto")["id"], 100, DOADOR).status_code == 200  # 200 ficam abertos
    mudar_ativo(c, cid, False)
    assert (fila(c, admin(c), cid, "agua"), abertos_do_centro(c, cid)) == ([("a_caminho", 100), ("fechado", 200)], [])
    r = receber(c, admin(c), cid, pedido(c, admin(c), cid, "agua", "a_caminho")["id"])
    assert r.status_code == 200, r.text
    assert estoque(c, admin(c), cid)["Água"] == ("urgente", 200)
    assert (fila(c, admin(c), cid, "agua"), abertos_do_centro(c, cid)) == ([("fechado", 200), ("recebido", 100)], [])


def test_reativar_o_centro_reabre_o_que_continua_urgente_ou_precisa_menos_o_que_esta_a_caminho(cena):
    c = cena
    cid = novo_centro(c, admin(c))
    marcar(c, admin(c), cid, "agua", "urgente", 300)
    marcar(c, admin(c), cid, "colchoes", "precisa", 20)
    marcar(c, admin(c), cid, "roupas", "urgente", 40)
    assert enviar(c, c.reg, pedido(c, admin(c), cid, "agua", "aberto")["id"], 100, DOADOR).status_code == 200
    mudar_ativo(c, cid, False)
    marcar(c, admin(c), cid, "roupas", "ok", 40)  # com o centro desligado, as roupas deixam de ser necessidade
    assert abertos_do_centro(c, cid) == []
    mudar_ativo(c, cid, True)
    assert abertos_do_centro(c, cid) == [("Colchões", 20), ("Água", 200)]


def desativar_abrigo(c, gestor, aid, nome):
    corpo_ = {"nome": nome, "endereco": "Rua de Teste, 1", **PONTOS["poa"], "capacidade": 50, "tipo": "temporario",
              "ativo": False}
    r = c.cli.put(f"/brasil/abrigos/{aid}", json=corpo_, headers=como(gestor))
    assert r.status_code == 200 and r.json()["ativo"] is False, r.text


def test_abrigo_inativo_continua_mandando_como_origem(cena):
    c = cena
    agua_sobrando_na_origem(c, 500)
    pid = pedido_de_agua(c)
    desativar_abrigo(c, c.ga, c.a, "Abrigo Origem Fictício")
    assert enviar(c, c.reg, pid, 300, de_abrigo(c.a)).status_code == 200
    assert estoque(c, c.ga, c.a)["Água"] == ("sobrando", 200)
    assert fila(c, c.gb, c.b, "agua") == [("a_caminho", 300)]


def test_abrigo_inativo_continua_pedindo_e_desativar_nao_fecha_o_pedido_aberto(cena):
    c = cena
    agua_urgente_no_destino(c, 300)
    desativar_abrigo(c, c.gb, c.b, "Abrigo Destino Fictício")
    assert fila(c, c.gb, c.b, "agua") == [("aberto", 300)]
    marcar(c, c.gb, c.b, "colchoes", "precisa", 20)
    assert fila(c, c.gb, c.b, "colchoes") == [("aberto", 20)]


# ── 14. as vistas `vista_abrigos` e `vista_lugares` ─────────────────────
# Direto no banco, por db.conectar: a API não mostra a vista, só o que as consultas tiram dela.


@pytest.fixture
def banco(ambiente):
    return carregar()


def consultar_banco(cfg, sql, *params) -> list[tuple]:
    conn = db.conectar(cfg)
    try:
        return [tuple(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def colunas_de(cfg, nome) -> list[str]:
    return [r[1] for r in consultar_banco(cfg, f"PRAGMA table_info({nome})")]


def gravar_um_abrigo_e_um_centro(cfg) -> tuple[int, int]:
    """Um abrigo (80 vagas, temporário) e um centro (999 vagas, permanente), os dois com sensivel=1 na tabela."""
    conn = db.conectar(cfg)
    try:
        gestor = conn.execute("INSERT INTO users (email, password_hash, role, name) "
                              "VALUES ('gestor@br.org','h','gestor_abrigo','G')").lastrowid
        sql = ("INSERT INTO abrigos (gestor_id, nome, lat, lon, municipio_ibge, uf, capacidade, tipo, sensivel) "
               "VALUES (?,?,-30.03,-51.22,4314902,'RS',?,?,1)")
        abrigo = conn.execute(sql, (gestor, "Abrigo Fictício", 80, "temporario")).lastrowid
        centro = conn.execute(sql, (gestor, "Centro Fictício", 999, "permanente")).lastrowid
        conn.execute("INSERT INTO centros (abrigo_id) VALUES (?)", (centro,))
        conn.commit()
        return abrigo, centro
    finally:
        conn.close()


def vistas_do_arquivo(cfg) -> set[str]:
    conn = sqlite3.connect(cfg.db_path)  # sem db.conectar: abrir por ele já cria as vistas
    try:
        return {nome for (nome,) in conn.execute("SELECT name FROM sqlite_master WHERE type='view'")}
    finally:
        conn.close()


def test_vista_abrigos_tem_todas_as_colunas_da_tabela(banco):
    assert set(colunas_de(banco, "abrigos")) - set(colunas_de(banco, "vista_abrigos")) == set()


def test_vista_lugares_tira_capacidade_e_tipo_e_zera_sensivel_do_centro_mesmo_com_sensivel_na_tabela(banco):
    _, centro = gravar_um_abrigo_e_um_centro(banco)
    assert consultar_banco(banco, "SELECT sensivel FROM abrigos WHERE id=?", centro) == [(1,)]
    assert consultar_banco(banco, "SELECT capacidade, tipo, sensivel FROM vista_lugares WHERE id=?", centro) == [(None, None, 0)]


def test_vista_lugares_mantem_capacidade_tipo_e_sensivel_do_abrigo(banco):
    abrigo, _ = gravar_um_abrigo_e_um_centro(banco)
    assert consultar_banco(banco, "SELECT capacidade, tipo, sensivel FROM vista_lugares WHERE id=?", abrigo) == [
        (80, "temporario", 1)]


@pytest.fixture
def banco_de_antes(banco):
    """Um brasil.db como era antes das vistas: as tabelas, um abrigo e um centro, e nenhuma vista."""
    abrigo, centro = gravar_um_abrigo_e_um_centro(banco)
    conn = sqlite3.connect(banco.db_path)
    conn.execute("DROP VIEW IF EXISTS vista_lugares")
    conn.execute("DROP VIEW IF EXISTS vista_abrigos")
    conn.commit()
    conn.close()
    assert not vistas_do_arquivo(banco) & {"vista_abrigos", "vista_lugares"}
    db._prontos.clear()  # a API que sobe de novo abre o arquivo como quem nunca o abriu
    return banco, abrigo, centro


def test_banco_de_antes_ganha_as_duas_vistas_ao_abrir_com_o_abrigo_e_o_centro_nos_lugares(banco_de_antes):
    cfg, abrigo, centro = banco_de_antes
    assert consultar_banco(cfg, "SELECT id FROM vista_abrigos") == [(abrigo,)]
    assert consultar_banco(cfg, "SELECT id, centro FROM vista_lugares ORDER BY id") == [(abrigo, 0), (centro, 1)]
