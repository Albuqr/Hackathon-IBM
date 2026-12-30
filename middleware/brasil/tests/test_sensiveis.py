"""Abrigo sensível só com aprovação (ADR 0011): o abrigo sensível entra na visão do Regional se estiver num município
que ele cobre E o admin aprovou o par Regional + abrigo. Sem isso, para o Regional o abrigo não existe.

Tudo pela API (TestClient). As tabelas `abrigo_aprovacoes` e `abrigo_aprovacoes_log` não têm rota de leitura: os
testes que conferem a aprovação ou o registro leem o banco, como test_cobertura.py faz com `regional_municipios_log`."""
import os
import runpy
import sqlite3
from datetime import datetime

import pytest
from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)

from middleware.brasil import db
from middleware.brasil.config import carregar
from middleware.brasil.merge_brasil import _preparar_crisis, unir

POA, CANOAS, ESTEIO, ELDORADO = 4314902, 4304606, 4307708, 4306767
PONTOS = {  # um ponto dentro de cada município (IBGE)
    "poa": {"lat": -30.0346, "lon": -51.2177},
    "canoas": {"lat": -29.9177, "lon": -51.1836},
    "eldorado": {"lat": -30.08, "lon": -51.38},  # Eldorado do Sul, sem Regional
}
RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
ENDERECO = "Rua Reservada Fictícia, 77"
NAO_ENCONTRADO = {"detail": "Abrigo não encontrado"}
DOADOR = {"tipo": "doador", "nome": "Doador Fictício"}


def como(uid) -> dict:
    return identidade(uid)


@pytest.fixture
def cena(api):
    """`regional` e `regional2` confirmados, `regional_pendente` esperando, dois gestores de abrigo e o admin."""
    cli, rotas = api
    ids = {p: cli.post(f"/brasil/dev/usuario/{p}").json()["id"]
           for p in ("regional", "regional2", "regional_pendente", "gestor", "gestor2", "admin")}
    return cli, rotas, ids


def cobrir(cli, uid, *municipios):
    r = cli.put("/brasil/regional/municipios", json={"municipios": list(municipios)}, headers=como(uid))
    assert r.status_code == 200, r.text


def abrigo(cli, gestor, onde, **kw) -> int:
    corpo = {"nome": f"Abrigo Fictício {onde}", "endereco": ENDERECO, **PONTOS[onde], "capacidade": 50,
             "tipo": "temporario", "ativo": True, "sensivel": False, **kw}
    r = cli.post("/brasil/abrigos", json=corpo, headers=como(gestor))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def editar(cli, gestor, aid, **mudancas):
    """Edita pela rota do gestor: parte do abrigo como está e troca só o que veio."""
    atual = cli.get(f"/brasil/abrigos/{aid}", headers=como(gestor)).json()
    corpo = {k: atual[k] for k in ("nome", "endereco", "lat", "lon", "capacidade", "tipo", "ativo", "sensivel")}
    r = cli.put(f"/brasil/abrigos/{aid}", json={**corpo, **mudancas}, headers=como(gestor))
    assert r.status_code == 200, r.text


def rota_aprovar(regional, aid) -> str:
    return f"/brasil/admin/sensiveis/{regional}/{aid}/aprovar"


def rota_revogar(regional, aid) -> str:
    return f"/brasil/admin/sensiveis/{regional}/{aid}/revogar"


def aprovar(cli, ids, regional, aid):
    r = cli.post(rota_aprovar(regional, aid), headers=como(ids["admin"]))
    assert r.status_code == 200, r.text


def revogar(cli, ids, regional, aid):
    r = cli.post(rota_revogar(regional, aid), headers=como(ids["admin"]))
    assert r.status_code == 200, r.text


def painel(cli, uid) -> dict:
    r = cli.get("/brasil/regional/painel", headers=como(uid))
    assert r.status_code == 200, r.text
    return r.json()


def no_painel(cli, uid) -> dict[int, dict]:
    return {x["id"]: x for x in painel(cli, uid)["abrigos"]}


def item(cli, gestor, nome_busca) -> int:
    return cli.get("/brasil/itens/sugestoes", params={"q": nome_busca}, headers=como(gestor)).json()["exato"]


def marcar(cli, gestor, aid, nome_busca, status, quantidade=None):
    r = cli.put(f"/brasil/abrigos/{aid}/estoque/{item(cli, gestor, nome_busca)}",
                json={"status": status, "quantidade": quantidade}, headers=como(gestor))
    assert r.status_code == 200, r.text


def pedido_aberto(cli, gestor, aid, nome_busca) -> int:
    lista = cli.get(f"/brasil/abrigos/{aid}/pedidos", headers=como(gestor)).json()
    (achado,) = [p for p in lista if p["item_id"] == item(cli, gestor, nome_busca) and p["estado"] == "aberto"]
    return achado["id"]


def aprovacoes(rotas) -> list[tuple]:
    """(regional_id, abrigo_id, municipio_ibge, aprovado_por) de cada aprovação de pé."""
    conn = db.conectar(rotas.CFG)
    try:
        return [tuple(x) for x in conn.execute(
            "SELECT regional_id, abrigo_id, municipio_ibge, aprovado_por FROM abrigo_aprovacoes ORDER BY regional_id, abrigo_id")]
    finally:
        conn.close()


def registro(rotas) -> list[tuple]:
    """(regional_id, abrigo_id, acao, por) do registro, na ordem em que aconteceu."""
    conn = db.conectar(rotas.CFG)
    try:
        return [tuple(x) for x in conn.execute(
            "SELECT regional_id, abrigo_id, acao, por FROM abrigo_aprovacoes_log ORDER BY id")]
    finally:
        conn.close()


def sql(rotas, comando, *params):
    """Escreve direto no banco o que nenhuma rota faz (preparar um estado ou simular uma linha antiga)."""
    conn = db.conectar(rotas.CFG)
    try:
        cur = conn.execute(comando, params)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def visao_de(cli, uid, aid) -> dict:
    return no_painel(cli, uid)[aid]["visao"]


# ── 1. sensível em município coberto, sem aprovação: para o Regional, não existe ──────────────────
def test_sensivel_sem_aprovacao_nao_aparece_no_painel_do_regional(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA, CANOAS)
    comum = abrigo(cli, ids["gestor"], "poa", nome="Ginásio Comum Fictício", endereco="Avenida Aberta Fictícia, 10")
    abrigo(cli, ids["gestor2"], "canoas", nome="Casa Protegida Fictícia", sensivel=True)  # só ele tem ENDERECO
    r = cli.get("/brasil/regional/painel", headers=como(ids["regional"]))
    assert [x["id"] for x in r.json()["abrigos"]] == [comum]
    assert "Casa Protegida Fictícia" not in r.text and ENDERECO not in r.text


@pytest.mark.parametrize("rota", ["assumir", "verificar"])
def test_assumir_e_verificar_sensivel_sem_aprovacao_dao_o_mesmo_404_do_abrigo_inexistente(cena, rota):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    s = abrigo(cli, ids["gestor"], "poa", sensivel=True)
    do_sensivel = cli.post(f"/brasil/regional/abrigos/{s}/{rota}", headers=como(ids["regional"]))
    inexistente = cli.post(f"/brasil/regional/abrigos/999999/{rota}", headers=como(ids["regional"]))
    assert (do_sensivel.status_code, do_sensivel.json()) == (inexistente.status_code, inexistente.json()) == (404, NAO_ENCONTRADO)
    assert cli.get(f"/brasil/abrigos/{s}", headers=como(ids["gestor"])).json()["verificado"] is False


def test_pedido_do_sensivel_sem_aprovacao_nao_aparece_na_lista_de_pedidos_do_regional(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    comum = abrigo(cli, ids["gestor"], "poa", nome="Ginásio Comum Fictício")
    s = abrigo(cli, ids["gestor2"], "poa", nome="Casa Protegida Fictícia", sensivel=True)
    marcar(cli, ids["gestor"], comum, "agua", "urgente", 100)
    marcar(cli, ids["gestor2"], s, "colchoes", "urgente", 20)
    r = cli.get("/brasil/regional/pedidos", headers=como(ids["regional"]))
    assert [p["abrigo_id"] for p in r.json()] == [comum]
    assert "Casa Protegida Fictícia" not in r.text


def test_enviar_para_pedido_de_sensivel_sem_aprovacao_da_o_mesmo_404_do_pedido_inexistente(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    s = abrigo(cli, ids["gestor2"], "poa", sensivel=True)
    marcar(cli, ids["gestor2"], s, "agua", "urgente", 300)
    pid = pedido_aberto(cli, ids["gestor2"], s, "agua")
    h = como(ids["regional"])
    do_sensivel = cli.post(f"/brasil/regional/pedidos/{pid}/enviar", json={"quantidade": 300, "fonte": DOADOR}, headers=h)
    inexistente = cli.post("/brasil/regional/pedidos/999999/enviar", json={"quantidade": 300, "fonte": DOADOR}, headers=h)
    assert (do_sensivel.status_code, do_sensivel.json()) == (inexistente.status_code, inexistente.json()) == (
        404, {"detail": "Pedido não encontrado"})
    assert cli.get(f"/brasil/abrigos/{s}/pedidos", headers=como(ids["gestor2"])).json()[0]["estado"] == "aberto"


def test_sensivel_sem_aprovacao_nao_serve_de_origem_e_a_sobra_dele_fica_intacta(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    destino = abrigo(cli, ids["gestor"], "poa", nome="Ginásio Destino Fictício")
    s = abrigo(cli, ids["gestor2"], "poa", nome="Casa Protegida Fictícia", sensivel=True)
    marcar(cli, ids["gestor"], destino, "agua", "urgente", 300)
    marcar(cli, ids["gestor2"], s, "agua", "sobrando", 500)
    pid = pedido_aberto(cli, ids["gestor"], destino, "agua")
    h = como(ids["regional"])
    de_sensivel = cli.post(f"/brasil/regional/pedidos/{pid}/enviar",
                           json={"quantidade": 300, "fonte": {"tipo": "abrigo", "abrigo_id": s}}, headers=h)
    de_inexistente = cli.post(f"/brasil/regional/pedidos/{pid}/enviar",
                              json={"quantidade": 300, "fonte": {"tipo": "abrigo", "abrigo_id": 999999}}, headers=h)
    assert (de_sensivel.status_code, de_sensivel.json()) == (de_inexistente.status_code, de_inexistente.json()) == (
        404, NAO_ENCONTRADO)
    estoque = cli.get(f"/brasil/abrigos/{s}/estoque", headers=como(ids["gestor2"])).json()
    assert [(x["nome"], x["status"], x["quantidade"]) for x in estoque] == [("Água", "sobrando", 500)]


# ── 2. depois da aprovação ───────────────────────────────────────────────────────────────────────
def test_sensivel_aprovado_aparece_no_painel_com_endereco_e_ponto(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, ids["regional"], s)
    x = no_painel(cli, ids["regional"])[s]
    assert (x["endereco"], x["lat"], x["lon"], x["sensivel"]) == (ENDERECO, PONTOS["canoas"]["lat"], PONTOS["canoas"]["lon"], True)
    assert x["visao"] == {"motivo": "cobertura"}


def test_assumir_sensivel_aprovado_para_os_dois_funciona(cena):
    cli, _, ids = cena
    r1, r2 = ids["regional"], ids["regional2"]
    cobrir(cli, r1, CANOAS)
    cobrir(cli, r2, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, r1, s)
    aprovar(cli, ids, r2, s)
    r = cli.post(f"/brasil/regional/abrigos/{s}/assumir", headers=como(r1))
    assert r.status_code == 200
    assert r.json()["visao"] == {"motivo": "cobertura", "dividido": True, "dono": "voce"}
    assert r.json()["endereco"] == ENDERECO
    assert s not in no_painel(cli, r2)


def test_verificar_sensivel_aprovado_funciona(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    s = abrigo(cli, ids["gestor"], "poa", sensivel=True)
    aprovar(cli, ids, ids["regional"], s)
    r = cli.post(f"/brasil/regional/abrigos/{s}/verificar", headers=como(ids["regional"]))
    assert r.status_code == 200 and r.json()["verificado"] is True and r.json()["endereco"] == ENDERECO


def test_sensivel_aprovado_serve_de_origem_de_pedido(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    destino = abrigo(cli, ids["gestor"], "poa", nome="Ginásio Destino Fictício")
    s = abrigo(cli, ids["gestor2"], "poa", nome="Casa Protegida Fictícia", sensivel=True)
    marcar(cli, ids["gestor"], destino, "agua", "urgente", 300)
    marcar(cli, ids["gestor2"], s, "agua", "sobrando", 500)
    aprovar(cli, ids, ids["regional"], s)
    pid = pedido_aberto(cli, ids["gestor"], destino, "agua")
    r = cli.post(f"/brasil/regional/pedidos/{pid}/enviar",
                 json={"quantidade": 300, "fonte": {"tipo": "abrigo", "abrigo_id": s}}, headers=como(ids["regional"]))
    assert r.status_code == 200 and r.json()["estado"] == "a_caminho"


# ── 3. dois Regionais cobrem o município, só um foi aprovado ─────────────────────────────────────
def test_so_o_regional_aprovado_ve_o_sensivel_e_a_visao_dele_nao_tem_dividido(cena):
    cli, _, ids = cena
    r1, r2 = ids["regional"], ids["regional2"]
    cobrir(cli, r1, CANOAS)
    cobrir(cli, r2, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, r1, s)
    assert visao_de(cli, r1, s) == {"motivo": "cobertura"}  # sem "dividido" nem dono "ninguem" por causa do R2
    assert s not in no_painel(cli, r2)


def test_sensivel_visto_so_por_um_regional_nao_pode_ser_assumido(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    cobrir(cli, ids["regional2"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, ids["regional"], s)
    assert cli.post(f"/brasil/regional/abrigos/{s}/assumir", headers=como(ids["regional"])).status_code == 409
    assert cli.post(f"/brasil/regional/abrigos/{s}/assumir", headers=como(ids["regional2"])).status_code == 404


def test_dono_que_perde_a_aprovacao_deixa_o_sensivel_com_o_regional_que_continua_aprovado(cena):
    cli, _, ids = cena
    r1, r2 = ids["regional"], ids["regional2"]
    cobrir(cli, r1, CANOAS)
    cobrir(cli, r2, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, r1, s)
    aprovar(cli, ids, r2, s)
    assert cli.post(f"/brasil/regional/abrigos/{s}/assumir", headers=como(r2)).status_code == 200
    assert s not in no_painel(cli, r1)  # o dono é o R2
    revogar(cli, ids, r2, s)
    assert visao_de(cli, r1, s) == {"motivo": "cobertura"}
    assert s not in no_painel(cli, r2)


# ── 4. sensível fora da cobertura ("mais próximo"): nunca ────────────────────────────────────────
def test_sensivel_em_municipio_sem_cobertura_nunca_aparece_nem_com_aprovacao_gravada(cena):
    cli, rotas, ids = cena
    r1, r2 = ids["regional"], ids["regional2"]
    cobrir(cli, r1, POA, CANOAS)
    cobrir(cli, r2, CANOAS, ESTEIO)
    s = abrigo(cli, ids["gestor"], "eldorado", sensivel=True)  # o mais próximo seria o R1 (Porto Alegre a 20,8 km)
    assert s not in no_painel(cli, r1) and s not in no_painel(cli, r2)
    for rid in (r1, r2):
        sql(rotas, "INSERT INTO abrigo_aprovacoes (regional_id, abrigo_id, municipio_ibge, aprovado_por, aprovado_em) "
                   "VALUES (?,?,?,?,'2026-12-15T10:00:00+00:00')", rid, s, ELDORADO, ids["admin"])
    assert s not in no_painel(cli, r1) and s not in no_painel(cli, r2)


def test_sensivel_fora_da_cobertura_nao_estica_o_mapa(cena):
    """Nem a vista (`limites`) nem a malha em volta (`fundo` e `vizinhos`) mudam por causa de um sensível que o
    Regional não vê: a caixa diria onde ele fica."""
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA, CANOAS)

    def vista():
        m = cli.get("/brasil/regional/mapa", headers=como(ids["regional"])).json()
        return m["limites"], m["fundo"], sorted(f["properties"]["id"] for f in m["vizinhos"]["features"])
    so_a_cobertura = vista()
    abrigo(cli, ids["gestor"], "eldorado", nome="Casa Protegida Fictícia", sensivel=True)
    assert vista() == so_a_cobertura
    abrigo(cli, ids["gestor2"], "eldorado", nome="Escola Comum Fictícia")
    assert vista()[0] != so_a_cobertura[0]  # prova que Eldorado estica a vista quando o abrigo é comum
    assert vista()[1] != so_a_cobertura[1]  # e o fundo junto


@pytest.mark.parametrize("rota", ["assumir", "verificar"])
def test_assumir_e_verificar_sensivel_fora_da_cobertura_dao_404_mesmo_com_aprovacao_gravada(cena, rota):
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], POA)
    s = abrigo(cli, ids["gestor"], "eldorado", sensivel=True)
    sql(rotas, "INSERT INTO abrigo_aprovacoes (regional_id, abrigo_id, municipio_ibge, aprovado_por, aprovado_em) "
               "VALUES (?,?,?,?,'2026-12-15T10:00:00+00:00')", ids["regional"], s, ELDORADO, ids["admin"])
    r = cli.post(f"/brasil/regional/abrigos/{s}/{rota}", headers=como(ids["regional"]))
    assert (r.status_code, r.json()) == (404, NAO_ENCONTRADO)


# ── 5. abrigo comum: nada muda (caracterização) ──────────────────────────────────────────────────
def test_abrigo_nao_sensivel_aparece_com_endereco_e_ponto_sem_aprovacao(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    a = abrigo(cli, ids["gestor"], "poa")
    x = no_painel(cli, ids["regional"])[a]
    assert (x["endereco"], x["lat"], x["lon"]) == (ENDERECO, PONTOS["poa"]["lat"], PONTOS["poa"]["lon"])
    assert x["visao"] == {"motivo": "cobertura"}
    assert cli.post(f"/brasil/regional/abrigos/{a}/verificar", headers=como(ids["regional"])).status_code == 200


def test_abrigo_nao_sensivel_fora_da_cobertura_continua_aparecendo_como_mais_proximo(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA, CANOAS)
    a = abrigo(cli, ids["gestor"], "eldorado")
    assert visao_de(cli, ids["regional"], a) == {"motivo": "mais_proximo", "km": 20.8, "referencia": "Porto Alegre"}


# ── 6. aprovar, aprovar de novo e revogar ────────────────────────────────────────────────────────
def test_aprovar_grava_a_aprovacao_com_o_municipio_do_abrigo_e_uma_linha_no_registro(cena):
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, ids["regional"], s)
    assert aprovacoes(rotas) == [(ids["regional"], s, CANOAS, ids["admin"])]
    assert registro(rotas) == [(ids["regional"], s, "aprovou", ids["admin"])]


def test_aprovar_de_novo_mantem_quem_aprovou_primeiro_e_nao_repete_o_registro(cena):
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    segundo_admin = sql(rotas, "INSERT INTO users (email, password_hash, role, name) VALUES ('admin2@teste.brasil','h','admin','Admin 2')")
    aprovar(cli, ids, ids["regional"], s)
    r = cli.post(rota_aprovar(ids["regional"], s), headers=como(segundo_admin))
    assert r.status_code == 200
    assert aprovacoes(rotas) == [(ids["regional"], s, CANOAS, ids["admin"])]
    assert registro(rotas) == [(ids["regional"], s, "aprovou", ids["admin"])]


def test_revogar_tira_o_sensivel_do_painel_de_novo_e_o_registro_tem_aprovou_e_revogou(cena):
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, ids["regional"], s)
    assert s in no_painel(cli, ids["regional"])
    revogar(cli, ids, ids["regional"], s)
    assert s not in no_painel(cli, ids["regional"])
    assert aprovacoes(rotas) == []
    assert registro(rotas) == [(ids["regional"], s, "aprovou", ids["admin"]), (ids["regional"], s, "revogou", ids["admin"])]


def test_revogar_sem_aprovacao_responde_404_e_nao_registra_nada(cena):
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    assert cli.post(rota_revogar(ids["regional"], s), headers=como(ids["admin"])).status_code == 404
    aprovar(cli, ids, ids["regional"], s)
    revogar(cli, ids, ids["regional"], s)
    assert cli.post(rota_revogar(ids["regional"], s), headers=como(ids["admin"])).status_code == 404  # já foi revogada
    assert [x[2] for x in registro(rotas)] == ["aprovou", "revogou"]


def test_revogar_a_aprovacao_de_um_regional_nao_mexe_na_do_outro(cena):
    cli, rotas, ids = cena
    r1, r2 = ids["regional"], ids["regional2"]
    cobrir(cli, r1, CANOAS)
    cobrir(cli, r2, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, r1, s)
    aprovar(cli, ids, r2, s)
    revogar(cli, ids, r1, s)
    assert aprovacoes(rotas) == [(r2, s, CANOAS, ids["admin"])]
    assert s in no_painel(cli, r2) and s not in no_painel(cli, r1)


# ── 6b. aprovar: quando é 404 ────────────────────────────────────────────────────────────────────
def test_aprovar_para_regional_que_nao_esta_confirmado_responde_404(cena):
    cli, rotas, ids = cena
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    for quem in (ids["regional_pendente"], ids["gestor"]):  # a cobertura gravada à força não basta
        sql(rotas, "INSERT INTO regional_municipios (regional_id, municipio_ibge) VALUES (?,?)", quem, CANOAS)
        assert cli.post(rota_aprovar(quem, s), headers=como(ids["admin"])).status_code == 404, quem
    assert cli.post(rota_aprovar(999999, s), headers=como(ids["admin"])).status_code == 404
    assert aprovacoes(rotas) == [] and registro(rotas) == []


def test_aprovar_abrigo_nao_sensivel_ou_inexistente_responde_404(cena):
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], POA)
    comum = abrigo(cli, ids["gestor"], "poa")
    assert cli.post(rota_aprovar(ids["regional"], comum), headers=como(ids["admin"])).status_code == 404
    assert cli.post(rota_aprovar(ids["regional"], 999999), headers=como(ids["admin"])).status_code == 404
    assert aprovacoes(rotas) == [] and registro(rotas) == []


def test_aprovar_sensivel_em_municipio_que_o_regional_nao_cobre_responde_404(cena):
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], POA)
    em_canoas = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    em_eldorado = abrigo(cli, ids["gestor2"], "eldorado", sensivel=True)  # seria "mais próximo": não há cobertura a aprovar
    for s in (em_canoas, em_eldorado):
        assert cli.post(rota_aprovar(ids["regional"], s), headers=como(ids["admin"])).status_code == 404, s
    assert aprovacoes(rotas) == [] and registro(rotas) == []


# ── 6c. só quem confirma Regional (admin) ────────────────────────────────────────────────────────
@pytest.mark.parametrize("perfil,status", [("regional", 403), ("regional_pendente", 403), ("gestor", 403),
                                           ("voluntario", 403), ("ong", 403), (None, 401)])
def test_rotas_dos_sensiveis_so_para_quem_confirma_regional(cena, perfil, status):
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    if perfil and perfil not in ids:
        ids[perfil] = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
    h = como(ids[perfil]) if perfil else {}
    assert cli.get("/brasil/admin/sensiveis", headers=h).status_code == status
    assert cli.post(rota_aprovar(ids["regional"], s), headers=h).status_code == status
    assert cli.post(rota_revogar(ids["regional"], s), headers=h).status_code == status
    assert aprovacoes(rotas) == [] and registro(rotas) == []


# ── 7. tirar o município da cobertura revoga as aprovações dele ──────────────────────────────────
def test_tirar_o_municipio_da_cobertura_revoga_a_aprovacao_dali_e_registra_quem_tirou(cena):
    cli, rotas, ids = cena
    r = ids["regional"]
    cobrir(cli, r, POA, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, r, s)
    cobrir(cli, r, POA)
    assert aprovacoes(rotas) == []
    assert registro(rotas) == [(r, s, "aprovou", ids["admin"]), (r, s, "revogou", r)]


def test_tirar_o_municipio_revoga_tambem_a_aprovacao_de_abrigo_que_ja_nao_e_sensivel(cena):
    cli, rotas, ids = cena
    r = ids["regional"]
    cobrir(cli, r, POA, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, r, s)
    sql(rotas, "UPDATE abrigos SET sensivel=0 WHERE id=?", s)  # sem passar pela rota de edição, que já apagaria a aprovação
    cobrir(cli, r, POA)
    assert aprovacoes(rotas) == []
    assert registro(rotas)[-1] == (r, s, "revogou", r)


def test_repor_o_municipio_nao_devolve_a_aprovacao(cena):
    cli, _, ids = cena
    r = ids["regional"]
    cobrir(cli, r, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, r, s)
    cobrir(cli, r)
    cobrir(cli, r, CANOAS)
    assert s not in no_painel(cli, r)
    aprovar(cli, ids, r, s)
    assert s in no_painel(cli, r)


def test_tirar_um_municipio_mantem_as_aprovacoes_dos_outros_municipios_e_dos_outros_regionais(cena):
    cli, rotas, ids = cena
    r1, r2 = ids["regional"], ids["regional2"]
    cobrir(cli, r1, POA, CANOAS)
    cobrir(cli, r2, CANOAS)
    em_poa = abrigo(cli, ids["gestor"], "poa", sensivel=True)
    em_canoas = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, r1, em_poa)
    aprovar(cli, ids, r1, em_canoas)
    aprovar(cli, ids, r2, em_canoas)
    cobrir(cli, r1, POA)  # o R1 tira Canoas
    assert aprovacoes(rotas) == [(r1, em_poa, POA, ids["admin"]), (r2, em_canoas, CANOAS, ids["admin"])]
    assert em_poa in no_painel(cli, r1) and em_canoas in no_painel(cli, r2)


# ── 8. abrigo marcado ou desmarcado como sensível depois ─────────────────────────────────────────
def test_abrigo_marcado_como_sensivel_depois_some_do_painel_ate_ser_aprovado(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    a = abrigo(cli, ids["gestor"], "poa")
    assert a in no_painel(cli, ids["regional"])
    editar(cli, ids["gestor"], a, sensivel=True)
    assert a not in no_painel(cli, ids["regional"])
    aprovar(cli, ids, ids["regional"], a)
    assert a in no_painel(cli, ids["regional"])


def test_tirar_a_marca_de_sensivel_apaga_as_aprovacoes_do_abrigo_com_registro(cena):
    cli, rotas, ids = cena
    r1, r2 = ids["regional"], ids["regional2"]
    cobrir(cli, r1, CANOAS)
    cobrir(cli, r2, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, r1, s)
    aprovar(cli, ids, r2, s)
    editar(cli, ids["gestor2"], s, sensivel=False)
    assert aprovacoes(rotas) == []
    assert sorted(x[:3] for x in registro(rotas)) == sorted([(r1, s, "aprovou"), (r2, s, "aprovou"),
                                                            (r1, s, "revogou"), (r2, s, "revogou")])


def test_abrigo_marcado_de_novo_como_sensivel_fica_oculto_ate_uma_nova_aprovacao(cena):
    cli, _, ids = cena
    r = ids["regional"]
    cobrir(cli, r, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, r, s)
    editar(cli, ids["gestor2"], s, sensivel=False)
    assert s in no_painel(cli, r)
    editar(cli, ids["gestor2"], s, sensivel=True)
    assert s not in no_painel(cli, r)
    aprovar(cli, ids, r, s)
    assert s in no_painel(cli, r)


def test_editar_um_abrigo_sensivel_sem_mexer_na_marca_nem_no_municipio_mantem_a_aprovacao(cena):
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, ids["regional"], s)
    editar(cli, ids["gestor2"], s, capacidade=80, nome="Casa Protegida Renomeada Fictícia")
    assert s in no_painel(cli, ids["regional"])
    assert len(aprovacoes(rotas)) == 1


# ── 9. abrigo sensível que muda de município ─────────────────────────────────────────────────────
def test_sensivel_que_muda_para_outro_municipio_coberto_some_ate_nova_aprovacao(cena):
    cli, rotas, ids = cena
    r = ids["regional"]
    cobrir(cli, r, POA, CANOAS)
    s = abrigo(cli, ids["gestor"], "poa", sensivel=True)
    aprovar(cli, ids, r, s)
    assert s in no_painel(cli, r)
    editar(cli, ids["gestor"], s, **PONTOS["canoas"])  # o Regional cobre os dois municípios
    assert s not in no_painel(cli, r)
    aprovar(cli, ids, r, s)
    assert s in no_painel(cli, r)
    assert aprovacoes(rotas) == [(r, s, CANOAS, ids["admin"])]  # a aprovação guarda o município atual


# ── 10. lista do admin ───────────────────────────────────────────────────────────────────────────
def lista_do_admin(cli, ids) -> dict:
    r = cli.get("/brasil/admin/sensiveis", headers=como(ids["admin"]))
    assert r.status_code == 200, r.text
    return r.json()


def cena_da_lista(cli, rotas, ids):
    """Dois Regionais cobrem Porto Alegre e Canoas. Três sensíveis: Zeta (Canoas, item Urgente), Alfa (Porto Alegre,
    item Precisa) e Beta (Porto Alegre, inativo, sem itens). Os nomes dos Regionais ficam na ordem inversa dos ids."""
    sql(rotas, "UPDATE users SET name='Regional Teste Zeta' WHERE id=?", ids["regional"])
    sql(rotas, "UPDATE users SET name='Regional Teste Alfa' WHERE id=?", ids["regional2"])
    cobrir(cli, ids["regional"], POA, CANOAS)
    cobrir(cli, ids["regional2"], POA, CANOAS)
    zeta = abrigo(cli, ids["gestor2"], "canoas", nome="Casa Zeta Fictícia", sensivel=True)
    alfa = abrigo(cli, ids["gestor"], "poa", nome="Casa Alfa Fictícia", sensivel=True)
    beta = abrigo(cli, ids["gestor"], "poa", nome="Casa Beta Fictícia", sensivel=True, ativo=False)
    marcar(cli, ids["gestor2"], zeta, "agua", "urgente", 300)
    marcar(cli, ids["gestor2"], zeta, "colchoes", "sobrando", 20)
    marcar(cli, ids["gestor"], alfa, "cobertores", "precisa", 50)
    marcar(cli, ids["gestor"], alfa, "cesta basica", "ok", 5)
    return zeta, alfa, beta


def test_lista_do_admin_poe_primeiro_o_abrigo_com_item_urgente_depois_nome_do_abrigo_e_do_regional(cena):
    cli, rotas, ids = cena
    cena_da_lista(cli, rotas, ids)
    pendentes = lista_do_admin(cli, ids)["pendentes"]
    assert [(p["abrigo"]["nome"], p["regional"]["nome"]) for p in pendentes] == [
        ("Casa Zeta Fictícia", "Regional Teste Alfa"), ("Casa Zeta Fictícia", "Regional Teste Zeta"),
        ("Casa Alfa Fictícia", "Regional Teste Alfa"), ("Casa Alfa Fictícia", "Regional Teste Zeta"),
        ("Casa Beta Fictícia", "Regional Teste Alfa"), ("Casa Beta Fictícia", "Regional Teste Zeta")]


def test_lista_do_admin_traz_regional_abrigo_e_so_as_necessidades_urgentes_e_precisa(cena):
    cli, rotas, ids = cena
    zeta, alfa, _ = cena_da_lista(cli, rotas, ids)
    pendentes = lista_do_admin(cli, ids)["pendentes"]
    do_zeta = next(p for p in pendentes if p["abrigo"]["id"] == zeta and p["regional"]["id"] == ids["regional"])
    assert do_zeta["regional"] == {"id": ids["regional"], "nome": "Regional Teste Zeta",
                                   "orgao": "Defesa Civil Fictícia, Região Metropolitana"}
    assert do_zeta["abrigo"] == {"id": zeta, "nome": "Casa Zeta Fictícia", "municipio": "Canoas", "uf": "RS", "ativo": True}
    assert [(n["nome_busca"], n["status"], n["quantidade"]) for n in do_zeta["necessidades"]] == [("agua", "urgente", 300)]
    do_alfa = next(p for p in pendentes if p["abrigo"]["id"] == alfa)
    assert [(n["nome_busca"], n["status"], n["quantidade"]) for n in do_alfa["necessidades"]] == [("cobertores", "precisa", 50)]


def test_lista_do_admin_inclui_sensivel_inativo(cena):
    cli, rotas, ids = cena
    _, _, beta = cena_da_lista(cli, rotas, ids)
    inativos = [p for p in lista_do_admin(cli, ids)["pendentes"] if p["abrigo"]["id"] == beta]
    assert [(p["abrigo"]["ativo"], p["necessidades"]) for p in inativos] == [(False, []), (False, [])]


def test_lista_do_admin_nao_tem_endereco_nem_ponto_do_abrigo(cena):
    cli, rotas, ids = cena
    zeta, *_ = cena_da_lista(cli, rotas, ids)
    aprovar(cli, ids, ids["regional"], zeta)  # a lista de aprovados também
    r = cli.get("/brasil/admin/sensiveis", headers=como(ids["admin"]))
    assert r.json()["pendentes"] and r.json()["aprovados"]
    assert ENDERECO not in r.text
    for chave in ('"endereco"', '"lat"', '"lon"'):
        assert chave not in r.text, chave


def test_pares_do_admin_so_tem_sensivel_em_municipio_coberto_por_regional_confirmado(cena):
    """Pendentes e aprovados são pares (Regional confirmado, abrigo). O sensível de município sem Regional confirmado
    não vira par: vai para sem_regional, com o admin (ADR 0011)."""
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], POA)
    abrigo(cli, ids["gestor"], "poa", nome="Ginásio Comum Fictício")  # comum
    fora = abrigo(cli, ids["gestor"], "eldorado", nome="Casa Fora Fictícia", sensivel=True)  # ninguém cobre
    pendente = abrigo(cli, ids["gestor2"], "canoas", nome="Casa Pendente Fictícia", sensivel=True)  # só o Regional pendente "cobre" Canoas
    sql(rotas, "INSERT INTO regional_municipios (regional_id, municipio_ibge) VALUES (?,?)", ids["regional_pendente"], CANOAS)
    lista = lista_do_admin(cli, ids)
    assert (lista["pendentes"], lista["aprovados"]) == ([], [])
    assert [x["abrigo"]["id"] for x in lista["sem_regional"]] == [fora, pendente]
    sensivel_em_poa = abrigo(cli, ids["gestor"], "poa", nome="Casa Coberta Fictícia", sensivel=True)
    lista = lista_do_admin(cli, ids)
    assert [(p["abrigo"]["id"], p["regional"]["id"]) for p in lista["pendentes"]] == [(sensivel_em_poa, ids["regional"])]
    assert sensivel_em_poa not in {x["abrigo"]["id"] for x in lista["sem_regional"]}


def test_sensivel_sem_regional_confirmado_aparece_para_o_admin_sem_endereco(cena):
    """X2-1: o sensível num município sem Regional confirmado (ninguém cobre, ou só um Regional pendente) sumia para
    todos, e o Urgente dele ficava sem ninguém que visse. Agora fica com o admin, sem endereço nem ponto."""
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], POA)
    fora = abrigo(cli, ids["gestor"], "eldorado", nome="Casa Fora Fictícia", sensivel=True)
    marcar(cli, ids["gestor"], fora, "roupas", "urgente", 30)
    pendente = abrigo(cli, ids["gestor2"], "canoas", nome="Casa Alfa Pendente Fictícia", sensivel=True)
    marcar(cli, ids["gestor2"], pendente, "cobertores", "precisa", 10)
    sql(rotas, "INSERT INTO regional_municipios (regional_id, municipio_ibge) VALUES (?,?)", ids["regional_pendente"], CANOAS)
    r = cli.get("/brasil/admin/sensiveis", headers=como(ids["admin"]))
    assert r.status_code == 200
    lista = r.json()
    sem = lista["sem_regional"]
    assert [x["abrigo"] for x in sem] == [  # Urgente primeiro, depois o nome
        {"id": fora, "nome": "Casa Fora Fictícia", "municipio": "Eldorado do Sul", "uf": "RS", "ativo": True},
        {"id": pendente, "nome": "Casa Alfa Pendente Fictícia", "municipio": "Canoas", "uf": "RS", "ativo": True}]
    assert [[(n["nome_busca"], n["status"], n["quantidade"]) for n in x["necessidades"]] for x in sem] == [
        [("roupas", "urgente", 30)], [("cobertores", "precisa", 10)]]
    assert {fora, pendente}.isdisjoint({p["abrigo"]["id"] for p in lista["pendentes"] + lista["aprovados"]})
    assert ENDERECO not in r.text
    for chave in ('"endereco"', '"lat"', '"lon"'):
        assert chave not in r.text, chave


def test_sensivel_que_muda_para_municipio_sem_regional_vai_para_sem_regional(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", nome="Casa Zeta Fictícia", sensivel=True)
    assert [p["abrigo"]["id"] for p in lista_do_admin(cli, ids)["pendentes"]] == [s]
    assert lista_do_admin(cli, ids)["sem_regional"] == []
    editar(cli, ids["gestor2"], s, **PONTOS["eldorado"])  # muda para Eldorado do Sul, que ninguém cobre
    lista = lista_do_admin(cli, ids)
    assert lista["pendentes"] == [] and lista["aprovados"] == []
    assert [(x["abrigo"]["id"], x["abrigo"]["municipio"]) for x in lista["sem_regional"]] == [(s, "Eldorado do Sul")]


def test_aprovar_passa_o_par_de_pendentes_para_aprovados_e_revogar_devolve(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", nome="Casa Zeta Fictícia", sensivel=True)
    par = lambda lista: [(p["regional"]["id"], p["abrigo"]["id"]) for p in lista]
    assert par(lista_do_admin(cli, ids)["pendentes"]) == [(ids["regional"], s)] and lista_do_admin(cli, ids)["aprovados"] == []
    aprovar(cli, ids, ids["regional"], s)
    depois = lista_do_admin(cli, ids)
    assert depois["pendentes"] == [] and par(depois["aprovados"]) == [(ids["regional"], s)]
    revogar(cli, ids, ids["regional"], s)
    de_novo = lista_do_admin(cli, ids)
    assert par(de_novo["pendentes"]) == [(ids["regional"], s)] and de_novo["aprovados"] == []


# ── 10b. gestor muda endereço ou ponto do sensível no mesmo município: a aprovação fica, mas fica registrado ─────
OUTRO_PONTO_EM_CANOAS = {"lat": -29.93, "lon": -51.17}
OUTRO_ENDERECO = "Rua Nova Reservada Fictícia, 88"


def aprovado_na_lista(cli, ids, regional, aid) -> dict:
    (achado,) = [p for p in lista_do_admin(cli, ids)["aprovados"]
                 if (p["regional"]["id"], p["abrigo"]["id"]) == (regional, aid)]
    return achado


def enderecos_alterados(rotas) -> list[tuple]:
    return [x for x in registro(rotas) if x[2] == "endereco_alterado"]


def aprovado_por_dois_regionais_em_canoas(cli, ids) -> int:
    for r in (ids["regional"], ids["regional2"]):
        cobrir(cli, r, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, ids["regional"], s)
    aprovar(cli, ids, ids["regional2"], s)
    return s


def test_gestor_muda_so_o_endereco_do_sensivel_aprovado_a_aprovacao_fica_e_o_admin_ve_a_mudanca(cena):
    cli, rotas, ids = cena
    r1, r2, g = ids["regional"], ids["regional2"], ids["gestor2"]
    s = aprovado_por_dois_regionais_em_canoas(cli, ids)
    assert aprovado_na_lista(cli, ids, r1, s)["endereco_alterado_em"] is None
    editar(cli, g, s, endereco=OUTRO_ENDERECO)
    assert no_painel(cli, r1)[s]["endereco"] == OUTRO_ENDERECO and s in no_painel(cli, r2)
    assert len(aprovacoes(rotas)) == 2
    assert sorted(enderecos_alterados(rotas)) == sorted([(r1, s, "endereco_alterado", g), (r2, s, "endereco_alterado", g)])
    em = aprovado_na_lista(cli, ids, r1, s)["endereco_alterado_em"]
    assert em is not None and datetime.fromisoformat(em)


def test_gestor_muda_so_o_ponto_do_sensivel_aprovado_dentro_do_municipio_a_aprovacao_fica_e_o_admin_ve_a_mudanca(cena):
    cli, rotas, ids = cena
    r1, r2, g = ids["regional"], ids["regional2"], ids["gestor2"]
    s = aprovado_por_dois_regionais_em_canoas(cli, ids)
    editar(cli, g, s, **OUTRO_PONTO_EM_CANOAS)
    visto = no_painel(cli, r1)[s]
    assert (visto["lat"], visto["lon"]) == (OUTRO_PONTO_EM_CANOAS["lat"], OUTRO_PONTO_EM_CANOAS["lon"]) and s in no_painel(cli, r2)
    assert aprovacoes(rotas) == [(r1, s, CANOAS, ids["admin"]), (r2, s, CANOAS, ids["admin"])]
    assert sorted(enderecos_alterados(rotas)) == sorted([(r1, s, "endereco_alterado", g), (r2, s, "endereco_alterado", g)])
    em = aprovado_na_lista(cli, ids, r2, s)["endereco_alterado_em"]
    assert em is not None and datetime.fromisoformat(em)


def test_editar_sensivel_aprovado_sem_mexer_no_endereco_nem_no_ponto_nao_registra_mudanca_de_endereco(cena):
    cli, rotas, ids = cena
    s = aprovado_por_dois_regionais_em_canoas(cli, ids)
    editar(cli, ids["gestor2"], s, capacidade=80)
    assert enderecos_alterados(rotas) == []
    assert aprovado_na_lista(cli, ids, ids["regional"], s)["endereco_alterado_em"] is None


def test_mudar_o_endereco_de_abrigo_nao_sensivel_nao_registra_nada(cena):
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    a = abrigo(cli, ids["gestor2"], "canoas")
    editar(cli, ids["gestor2"], a, endereco=OUTRO_ENDERECO, **OUTRO_PONTO_EM_CANOAS)
    assert enderecos_alterados(rotas) == []


def test_mudanca_de_endereco_anterior_a_aprovacao_nao_conta_para_o_endereco_alterado_em(cena):
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    editar(cli, ids["gestor2"], s, endereco=OUTRO_ENDERECO, **OUTRO_PONTO_EM_CANOAS)
    aprovar(cli, ids, ids["regional"], s)
    assert enderecos_alterados(rotas) == []
    assert aprovado_na_lista(cli, ids, ids["regional"], s)["endereco_alterado_em"] is None



# ── 10c. "Manter aprovação" (Q10): o admin confere a mudança de endereço e o alerta some até a próxima mudança ─────
def rota_conferir(regional, aid) -> str:
    return f"/brasil/admin/sensiveis/{regional}/{aid}/conferir"


def conferir(cli, ids, regional, aid):
    return cli.post(rota_conferir(regional, aid), headers=como(ids["admin"]))


def conferidos(rotas) -> list[tuple]:
    return [x for x in registro(rotas) if x[2] == "endereco_conferido"]


def test_conferir_apaga_o_alerta_de_endereco_alterado_registra_quem_conferiu_e_mantem_a_aprovacao(cena):
    cli, rotas, ids = cena
    r, admin = ids["regional"], ids["admin"]
    cobrir(cli, r, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, r, s)
    editar(cli, ids["gestor2"], s, endereco=OUTRO_ENDERECO)
    assert aprovado_na_lista(cli, ids, r, s)["endereco_alterado_em"] is not None
    resposta = conferir(cli, ids, r, s)
    assert resposta.status_code == 200, resposta.text
    assert resposta.json() == lista_do_admin(cli, ids)
    assert aprovado_na_lista(cli, ids, r, s)["endereco_alterado_em"] is None
    assert conferidos(rotas) == [(r, s, "endereco_conferido", admin)]
    assert aprovacoes(rotas) == [(r, s, CANOAS, admin)] and s in no_painel(cli, r)


def test_nova_mudanca_de_endereco_depois_de_conferir_acende_o_alerta_de_novo(cena):
    cli, rotas, ids = cena
    r = ids["regional"]
    cobrir(cli, r, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, r, s)
    editar(cli, ids["gestor2"], s, endereco=OUTRO_ENDERECO)
    assert conferir(cli, ids, r, s).status_code == 200
    assert aprovado_na_lista(cli, ids, r, s)["endereco_alterado_em"] is None
    editar(cli, ids["gestor2"], s, endereco="Travessa Outra Reservada Fictícia, 99")
    em = aprovado_na_lista(cli, ids, r, s)["endereco_alterado_em"]
    assert em is not None and datetime.fromisoformat(em)
    assert len(enderecos_alterados(rotas)) == 2 and len(conferidos(rotas)) == 1


def test_conferir_o_par_de_um_regional_nao_apaga_o_alerta_do_outro(cena):
    cli, rotas, ids = cena
    r1, r2 = ids["regional"], ids["regional2"]
    s = aprovado_por_dois_regionais_em_canoas(cli, ids)
    editar(cli, ids["gestor2"], s, endereco=OUTRO_ENDERECO)
    assert conferir(cli, ids, r1, s).status_code == 200
    assert aprovado_na_lista(cli, ids, r1, s)["endereco_alterado_em"] is None
    assert aprovado_na_lista(cli, ids, r2, s)["endereco_alterado_em"] is not None
    assert [x[:2] for x in conferidos(rotas)] == [(r1, s)]


def test_conferir_sem_aprovacao_responde_404_e_nao_registra_nada(cena):
    cli, rotas, ids = cena
    r = ids["regional"]
    cobrir(cli, r, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)  # pendente: ninguém aprovou
    assert conferir(cli, ids, r, s).status_code == 404
    aprovar(cli, ids, r, s)
    assert conferir(cli, ids, r, s).status_code == 200  # a rota existe: o 404 de cima era por falta de aprovação
    revogar(cli, ids, r, s)
    assert conferir(cli, ids, r, s).status_code == 404  # aprovação revogada
    assert [x[2] for x in registro(rotas)] == ["aprovou", "endereco_conferido", "revogou"]


@pytest.mark.parametrize("perfil,status", [("regional", 403), ("regional_pendente", 403), ("gestor", 403),
                                           ("voluntario", 403), ("ong", 403), (None, 401)])
def test_conferir_so_para_quem_confirma_regional(cena, perfil, status):
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar(cli, ids, ids["regional"], s)
    editar(cli, ids["gestor2"], s, endereco=OUTRO_ENDERECO)
    if perfil and perfil not in ids:
        ids[perfil] = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
    h = como(ids[perfil]) if perfil else {}
    assert cli.post(rota_conferir(ids["regional"], s), headers=h).status_code == status
    assert conferidos(rotas) == []
    assert aprovado_na_lista(cli, ids, ids["regional"], s)["endereco_alterado_em"] is not None


def test_conferir_com_aprovacao_velha_de_outro_municipio_responde_404_e_nao_registra_nada(cena):
    cli, rotas, ids = cena
    r = ids["regional"]
    cobrir(cli, r, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)  # o abrigo está em Canoas
    sql(rotas, "INSERT INTO abrigo_aprovacoes (regional_id, abrigo_id, municipio_ibge, aprovado_por, aprovado_em) "
               "VALUES (?,?,?,?,?)", r, s, POA, ids["admin"], "2020-01-01T00:00:00")  # linha de quando ele estava em Porto Alegre
    assert conferir(cli, ids, r, s).status_code == 404
    assert registro(rotas) == []


def test_aprovados_da_lista_do_admin_trazem_primeiro_os_de_endereco_alterado_e_conferir_devolve_a_ordem_normal(cena):
    cli, _, ids = cena
    r = ids["regional"]
    cobrir(cli, r, CANOAS)
    alfa = abrigo(cli, ids["gestor2"], "canoas", nome="Casa Alfa Fictícia", sensivel=True)
    zeta = abrigo(cli, ids["gestor2"], "canoas", nome="Casa Zeta Fictícia", sensivel=True)
    aprovar(cli, ids, r, alfa)
    aprovar(cli, ids, r, zeta)
    ordem = lambda: [p["abrigo"]["id"] for p in lista_do_admin(cli, ids)["aprovados"]]
    assert ordem() == [alfa, zeta]  # sem mudança: pelo nome do abrigo
    editar(cli, ids["gestor2"], zeta, endereco=OUTRO_ENDERECO)
    assert ordem() == [zeta, alfa]  # o de endereço alterado vai para o topo, mesmo vindo depois pelo nome
    assert conferir(cli, ids, r, zeta).status_code == 200
    assert ordem() == [alfa, zeta]  # conferido: volta à ordem normal


# ── 11. merge ────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def bancos(tmp_path, monkeypatch):
    """O mesmo cenário de test_merge.py: Crisis com o esquema real e um Brasil com usuários ids 1, 2 e 3 (Ana)."""
    monkeypatch.chdir(tmp_path)
    runpy.run_path(os.path.join(RAIZ, "init_db.py"))
    crisis = str(tmp_path / "data" / "crisis.db")
    c = sqlite3.connect(crisis)
    for i in range(2, 7):
        c.execute("INSERT INTO users (email, password_hash, role, name) VALUES (?,?,?,?)", (f"u{i}@x.org", "h", "volunteer", f"U{i}"))
    c.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('ana@x.org','h','org','Ana Crisis')")  # id 7
    c.commit(); c.close()
    brasil = str(tmp_path / "data" / "brasil.db")
    monkeypatch.setenv("DB_PATH", crisis)
    monkeypatch.setenv("BRASIL_DB_PATH", brasil)
    db._prontos.clear()
    b = db.conectar(carregar())
    for email, papel in (("x@br.org", "volunteer"), ("y@br.org", "volunteer")):  # ids 1 e 2
        b.execute("INSERT INTO users (email, password_hash, role, name) VALUES (?,'h',?,'F')", (email, papel))
    b.execute("INSERT INTO users (email, password_hash, role, name, org_name) VALUES ('ana@x.org','h','org','Ana','ONG Ana')")  # id 3
    b.commit(); b.close()
    return crisis, brasil


def linhas(path, comando, *p):
    c = sqlite3.connect(path)
    try:
        return c.execute(comando, p).fetchall()
    finally:
        c.close()


def test_aprovacoes_de_sensiveis_e_o_registro_entram_no_merge_com_ids_remapeados(bancos):
    """Regional, abrigo, quem aprovou e quem registrou apontam para os ids novos."""
    crisis, brasil = bancos
    b = sqlite3.connect(brasil)
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('regional@br.org','h','gestor_regional','R')")  # id 4
    b.execute("INSERT INTO users (email, password_hash, role, name) VALUES ('gestor@br.org','h','gestor_abrigo','G')")  # id 5
    b.execute("INSERT INTO regionais (user_id, orgao, status) VALUES (4, 'Defesa Civil Fictícia', 'confirmado')")
    b.execute("""INSERT INTO abrigos (gestor_id, nome, lat, lon, municipio_ibge, uf, capacidade, tipo, sensivel)
                 VALUES (5, 'Casa Protegida Fictícia', -29.91, -51.18, 4304606, 'RS', 12, 'permanente', 1)""")  # id 1
    b.execute("""INSERT INTO abrigo_aprovacoes (regional_id, abrigo_id, municipio_ibge, aprovado_por, aprovado_em)
                 VALUES (4, 1, 4304606, 3, '2026-12-15T10:00:00+00:00')""")  # 3: Ana, id 7 no Crisis
    b.execute("""INSERT INTO abrigo_aprovacoes_log (regional_id, abrigo_id, acao, por, em)
                 VALUES (4, 1, 'aprovou', 3, '2026-12-15T10:00:00+00:00')""")
    b.execute("""INSERT INTO abrigo_aprovacoes_log (regional_id, abrigo_id, acao, por, em)
                 VALUES (4, 1, 'revogou', 4, '2026-12-15T11:00:00+00:00')""")  # o próprio Regional tirou o município
    b.commit(); b.close()
    c = sqlite3.connect(crisis)  # o Crisis já tem um abrigo com id 1: o do Brasil ganha outro id
    _preparar_crisis(c)
    c.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (7,'Do Crisis',-23,-46,10,'permanente')")
    c.commit(); c.close()
    rel = unir(crisis, brasil)
    assert (rel["abrigo_aprovacoes"], rel["abrigo_aprovacoes_log"]) == (1, 2)
    [(r,)] = linhas(crisis, "SELECT id FROM users WHERE email='regional@br.org'")
    [(aid,)] = linhas(crisis, "SELECT id FROM abrigos WHERE nome='Casa Protegida Fictícia'")
    assert r != 4 and aid != 1
    assert linhas(crisis, "SELECT regional_id, abrigo_id, municipio_ibge, aprovado_por, origem FROM abrigo_aprovacoes") == [
        (r, aid, 4304606, 7, "brasil")]
    assert linhas(crisis, "SELECT regional_id, abrigo_id, acao, por, origem FROM abrigo_aprovacoes_log ORDER BY id") == [
        (r, aid, "aprovou", 7, "brasil"), (r, aid, "revogou", r, "brasil")]
