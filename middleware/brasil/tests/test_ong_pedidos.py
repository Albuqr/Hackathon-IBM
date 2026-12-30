"""Pedido da ONG para vários abrigos (ADR 0018, critérios 24 a 32, 38 e 39 e a parte 3 e 4): tudo ou nada, a regra do Q45
revista (P3), a situação sem estoque e o abrigo que saiu da ONG. Os vínculos entram direto em `ong_abrigos`."""
import json
from types import SimpleNamespace

import pytest

from middleware.brasil.merge_brasil import _sql
from token_api import identidade

from . import marcacao

POA = 4314902
AGORA = "2026-12-16T10:00:00+00:00"
DOADOR = {"tipo": "doador", "nome": "Doador Fictício"}
TABELAS = ("abrigo_estoque", "pedidos", "ong_pedidos", "ong_pedido_partes")


def como(uid) -> dict:
    return identidade(uid)


def sql(rotas, comando, params=()):
    from middleware.brasil import db
    conn = db.conectar(rotas.CFG)
    try:
        cur = conn.execute(comando, params)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def consulta(rotas, comando, params=()):
    from middleware.brasil import db
    conn = db.conectar(rotas.CFG)
    try:
        return [tuple(r) for r in conn.execute(comando, params)]
    finally:
        conn.close()


def instantaneo(c):
    return {t: consulta(c.rotas, _sql("SELECT * FROM {t} ORDER BY 1, 2", t=t)) for t in TABELAS}


@pytest.fixture
def cena(api):
    """A ONG com três abrigos em Porto Alegre: a (gestor), b (gestor2) e s (sem gestor); o regional cobre o município."""
    cli, rotas = api
    ids = {p: cli.post(f"/brasil/dev/usuario/{p}").json()["id"] for p in ("ong", "gestor", "gestor2", "regional", "admin")}
    ids["ong2"] = sql(rotas, "INSERT INTO users (email, password_hash, role, name) VALUES ('ong2@teste.brasil', 'h', 'org', 'ONG Dois')")
    assert cli.put("/brasil/regional/municipios", json={"municipios": [POA]}, headers=como(ids["regional"])).status_code == 200
    c = SimpleNamespace(cli=cli, rotas=rotas, ids=ids, ong=ids["ong"], ga=ids["gestor"], gb=ids["gestor2"], reg=ids["regional"])

    def abrigo(nome, gestor, ong=None, relacao="trazido", encerrado=None):
        aid = sql(rotas, "INSERT INTO abrigos (gestor_id, nome, endereco, lat, lon, municipio_ibge, uf, capacidade, tipo) "
                         "VALUES (?, ?, 'Rua Fictícia, 1', -30.03, -51.21, ?, 'RS', 50, 'temporario')", (gestor, nome, POA))
        if ong:
            sql(rotas, "INSERT INTO ong_abrigos (abrigo_id, ong_id, relacao, desde, encerrado_em) VALUES (?,?,?,?,?)",
                (aid, ong, relacao, AGORA, encerrado))
        return aid

    c.abrigo = abrigo
    c.a = abrigo("Abrigo A Fictício", c.ga, c.ong)
    c.b = abrigo("Abrigo B Fictício", c.gb, c.ong)
    c.s = abrigo("Abrigo S Fictício", c.ong, c.ong, "criado")
    c.agua = consulta(rotas, "SELECT id FROM itens WHERE nome_busca='agua'")[0][0]
    return c


def marcar(c, gestor, aid, status, quantidade=None, item=None):
    marcacao.marcar(c.cli, como(gestor), aid, item or c.agua, status, quantidade)


def linha(c, aid, item=None):
    r = consulta(c.rotas, "SELECT status_manual, COALESCE(pedida, estoque) FROM abrigo_estoque WHERE abrigo_id=? AND item_id=?",
                 (aid, item or c.agua))
    return r[0] if r else None


def direto(c, aid, status, quantidade):
    """A linha como o gestor a deixaria: o que pediu em Urgente/Precisa, o que tem em OK/Sobrando."""
    pediu = quantidade if status in marcacao.PRECISA else None
    tem = quantidade if status not in marcacao.PRECISA else None
    sql(c.rotas, "INSERT INTO abrigo_estoque (abrigo_id, item_id, status_manual, pedida, estoque, estoque_em) VALUES (?,?,?,?,?,?)",
        (aid, c.agua, status, pediu, tem, "2026-12-01T00:00:00+00:00" if tem is not None else None))


def pedir(c, corpo, uid=None):
    return c.cli.post("/brasil/ong/pedidos", json=corpo, headers=como(uid or c.ong))


def por_abrigo(c, **qtd):
    """por_abrigo(c, a=100, b=50) → corpo com item água."""
    return {"item_id": c.agua, "partes": [{"abrigo_id": getattr(c, k), "quantidade": v} for k, v in qtd.items()]}


def abertos(c, aid):
    return consulta(c.rotas, "SELECT estado, quantidade FROM pedidos WHERE abrigo_id=? ORDER BY id", (aid,))


def situacao(c, uid=None):
    r = c.cli.get("/brasil/ong/pedidos", headers=como(uid or c.ong))
    assert r.status_code == 200, r.text
    return r


# ── acesso (3 e 4) ─────────────────────────────────────────────────────
def test_pedidos_exigem_identidade_e_papel_org(cena):
    corpo = por_abrigo(cena, a=1)
    assert cena.cli.post("/brasil/ong/pedidos", json=corpo).status_code == 401
    assert cena.cli.get("/brasil/ong/pedidos").status_code == 401
    for perfil in ("gestor", "regional", "admin"):
        assert pedir(cena, corpo, cena.ids[perfil]).status_code == 403, perfil
        assert cena.cli.get("/brasil/ong/pedidos", headers=como(cena.ids[perfil])).status_code == 403, perfil
    assert instantaneo(cena)["ong_pedidos"] == []


def test_abrigo_fora_do_escopo_da_ong_da_o_mesmo_404_e_nada_grava(cena):
    outra = cena.abrigo("De Outra ONG", cena.ids["ong2"], cena.ids["ong2"], "criado")
    sem_ong = cena.abrigo("Sem ONG", cena.ga)
    saiu = cena.abrigo("Saiu da ONG", cena.ga, cena.ong, encerrado=AGORA)
    centro = cena.abrigo("Centro", cena.ong, cena.ong, "criado")
    sql(cena.rotas, "INSERT INTO centros (abrigo_id) VALUES (?)", (centro,))
    antes = instantaneo(cena)
    mensagens = set()
    for alheio in (outra, sem_ong, saiu, centro, 99999):
        corpo = {"item_id": cena.agua, "partes": [{"abrigo_id": cena.a, "quantidade": 5}, {"abrigo_id": alheio, "quantidade": 5}]}
        r = pedir(cena, corpo)
        assert r.status_code == 404, alheio
        mensagens.add(r.text)
    assert len(mensagens) == 1 and instantaneo(cena) == antes


# ── 24: o pedido vira pedido normal do abrigo ──────────────────────────
def test_por_abrigo_grava_precisa_regional_manda_e_gestor_recebe(cena):
    r = pedir(cena, por_abrigo(cena, a=200, b=50))
    assert r.status_code == 200, r.text
    assert [(p["abrigo_id"], p["quantidade"], p["efeito"]) for p in r.json()["partes"]] == [
        (cena.a, 200, "criado"), (cena.b, 50, "criado")]
    assert r.json()["item"]["id"] == cena.agua
    assert linha(cena, cena.a) == ("precisa", 200) and linha(cena, cena.b) == ("precisa", 50)
    fila = cena.cli.get("/brasil/regional/pedidos", headers=como(cena.reg)).json()
    do_a = next(p for p in fila if p["abrigo_id"] == cena.a)
    assert (do_a["estado"], do_a["quantidade"]) == ("aberto", 200)
    assert cena.cli.post(f"/brasil/regional/pedidos/{do_a['id']}/enviar",
                         json={"envios": [{"quantidade": 200, "fonte": DOADOR}]}, headers=como(cena.reg)).status_code == 200
    assert situacao(cena).json()[0]["partes"][0]["fase"] == "a_caminho"  # (30) depois do envio
    assert cena.cli.post(f"/brasil/abrigos/{cena.a}/pedidos/{do_a['id']}/receber", headers=como(cena.ga)).status_code == 200
    partes = {p["abrigo_id"]: p for p in situacao(cena).json()[0]["partes"]}
    assert partes[cena.a]["fase"] == "recebido" and partes[cena.b]["fase"] == "aberto"
    assert partes[cena.a]["item_status"] is None and partes[cena.b]["item_status"] == "precisa"


def test_o_gestor_ve_o_pedido_da_ong_e_pode_tirar_ou_corrigir(cena):
    pedir(cena, por_abrigo(cena, a=200))
    vistos = cena.cli.get(f"/brasil/abrigos/{cena.a}/pedidos", headers=como(cena.ga)).json()
    assert [(p["estado"], p["quantidade"]) for p in vistos] == [("aberto", 200)]
    marcar(cena, cena.ga, cena.a, "precisa", 80)
    assert abertos(cena, cena.a) == [("aberto", 80)]
    assert cena.cli.delete(f"/brasil/abrigos/{cena.a}/estoque/{cena.agua}/pedido", headers=como(cena.ga)).status_code == 200
    assert abertos(cena, cena.a) == [("fechado", 80)]


# ── 25 e 26: Q45 ───────────────────────────────────────────────────────
@pytest.mark.parametrize("status, pede, gravado, fica", [
    ("precisa", 60, "mantido", ("precisa", 100)), ("urgente", 60, "mantido", ("urgente", 100)),
    ("precisa", 250, "aumentado", ("precisa", 250)), ("urgente", 250, "aumentado", ("urgente", 250)),
    ("precisa", 100, "mantido", ("precisa", 100))])
def test_o_maior_fica_e_a_ong_nao_sabe_qual_era(cena, status, pede, gravado, fica):
    marcar(cena, cena.ga, cena.a, status, 100)
    r = pedir(cena, por_abrigo(cena, a=pede))
    assert r.status_code == 200 and r.json()["partes"][0]["efeito"] == "ja_pedido"
    assert r.json()["partes"][0]["quantidade"] == pede  # o que a ONG pediu, mesmo se `mantido`
    assert situacao(cena).json()[0]["partes"][0]["efeito"] == "ja_pedido"
    assert "mantido" not in r.text + situacao(cena).text and "aumentado" not in r.text + situacao(cena).text
    assert consulta(cena.rotas, "SELECT efeito FROM ong_pedido_partes") == [(gravado,)]  # no banco, o efeito real
    assert linha(cena, cena.a) == fica


def test_com_40_a_caminho_pedir_250_deixa_o_aberto_em_210(cena):
    marcar(cena, cena.ga, cena.a, "precisa", 100)
    pid = abertos_id = consulta(cena.rotas, "SELECT id FROM pedidos WHERE abrigo_id=?", (cena.a,))[0][0]
    assert cena.cli.post(f"/brasil/regional/pedidos/{pid}/enviar", json={"envios": [{"quantidade": 40, "fonte": DOADOR}]},
                         headers=como(cena.reg)).status_code == 200
    assert pedir(cena, por_abrigo(cena, a=250)).json()["partes"][0]["efeito"] == "ja_pedido"
    assert sorted(abertos(cena, cena.a)) == [("a_caminho", 40), ("aberto", 210)]
    assert abertos_id


@pytest.mark.parametrize("antes, depois", [
    (None, ("precisa", 30)), (("ok", None), ("precisa", 30)), (("precisa", None), ("precisa", 30)),
    (("urgente", None), ("urgente", 30))])
def test_sem_linha_ok_sem_quantidade_ou_sem_quantidade_vira_criado(cena, antes, depois):
    if antes:
        direto(cena, cena.s, *antes)
    r = pedir(cena, por_abrigo(cena, s=30))
    assert r.status_code == 200 and r.json()["partes"][0]["efeito"] == "criado"
    assert linha(cena, cena.s) == depois
    assert abertos(cena, cena.s) == [("aberto", 30)]


# ── 39: a regra revista (P3) barra o pedido inteiro ────────────────────
@pytest.mark.parametrize("status, quantidade", [("ok", 50), ("sobrando", 50), ("sobrando", None)])
def test_ok_ou_sobrando_barra_o_pedido_inteiro_e_so_lista_o_afetado(cena, status, quantidade):
    direto(cena, cena.b, status, quantidade)
    antes = instantaneo(cena)
    r = pedir(cena, por_abrigo(cena, a=10, b=20, s=30))
    assert r.status_code == 409
    assert r.json()["abrigos"] == [{"abrigo_id": cena.b, "abrigo_nome": "Abrigo B Fictício"}]
    texto = r.text.lower()
    assert "sobrando" not in texto.replace("sobrando nestes", "") and '"ok"' not in texto and "50" not in texto
    assert instantaneo(cena) == antes


def test_dois_abrigos_barrados_vem_os_dois_e_nada_grava(cena):
    direto(cena, cena.a, "ok", 5)
    direto(cena, cena.s, "sobrando", None)
    antes = instantaneo(cena)
    r = pedir(cena, por_abrigo(cena, a=10, b=20, s=30))
    assert r.status_code == 409 and {x["abrigo_id"] for x in r.json()["abrigos"]} == {cena.a, cena.s}
    assert instantaneo(cena) == antes


# ── ADR 0019: item ainda não aprovado, e o status não conta quanto o abrigo já pedia ──
def test_a_ong_nao_ve_nem_pede_item_ainda_nao_aprovado(cena):
    novo = cena.cli.post("/brasil/itens", json={"nome": "Fralda Fictícia", "grupo": "sustento", "unidade": "unidades"},
                         headers=como(cena.gb)).json()["item"]["id"]
    antes = instantaneo(cena)
    itens = cena.cli.get("/brasil/ong/itens", headers=como(cena.ong)).json()
    assert cena.agua in {i["id"] for i in itens} and novo not in {i["id"] for i in itens}
    assert pedir(cena, {"item_id": novo, "partes": [{"abrigo_id": cena.a, "quantidade": 5}]}).status_code == 404
    assert instantaneo(cena) == antes


@pytest.mark.parametrize("quantidade", [40, 60])
def test_o_status_nao_diz_a_ong_se_o_abrigo_pedia_mais_ou_menos(cena, quantidade):
    marcar(cena, cena.ga, cena.a, "precisa", 50)
    url = f"/brasil/abrigos/{cena.a}/estoque/{cena.agua}/status"
    assert cena.cli.put(url, json={"status": None}, headers=como(cena.ga)).status_code == 200
    pedir(cena, por_abrigo(cena, a=quantidade))
    assert situacao(cena).json()[0]["partes"][0]["item_status"] is None


# ── o abrigo que marcou "Não usamos" fica de fora, só para aquele item ──
def nao_usar(c, quem, abrigo):
    r = c.cli.put(f"/brasil/abrigos/{abrigo}/estoque/{c.agua}/uso", json={"usa": False}, headers=como(quem))
    assert r.status_code == 200, r.text


def test_pedido_da_ong_nao_reativa_o_item_que_o_abrigo_nao_usa(cena):
    c = cena
    marcar(c, c.ga, c.a, "sobrando", 777)
    nao_usar(c, c.ga, c.a)
    r = pedir(c, por_abrigo(c, a=50, b=60))
    assert r.status_code == 200, r.text
    fora, dentro = r.json()["partes"]
    assert set(fora) == set(dentro) and (fora["abrigo_id"], fora["efeito"], fora["quantidade"]) == (c.a, "nao_usa", None)
    assert (dentro["abrigo_id"], dentro["efeito"], dentro["quantidade"]) == (c.b, "criado", 60)
    assert "777" not in r.text and "sobrando" not in r.text
    agua = next(i for i in c.cli.get(f"/brasil/abrigos/{c.a}/estoque", headers=como(c.ga)).json() if i["id"] == c.agua)
    assert (agua["usa"], agua["pedida"], agua["estoque"]) == (False, None, 777)
    assert [p["abrigo_id"] for p in situacao(c).json()[0]["partes"]] == [c.b]


def test_dividir_igual_reparte_so_entre_quem_usa_o_item(cena):
    c = cena
    nao_usar(c, c.ga, c.a)
    r = pedir(c, {"item_id": c.agua, "abrigos": [c.a, c.b], "total": 100})
    assert [(p["abrigo_id"], p["quantidade"]) for p in r.json()["partes"]] == [(c.a, None), (c.b, 100)]


def test_se_nenhum_abrigo_usa_o_item_nada_e_pedido(cena):
    c = cena
    nao_usar(c, c.ga, c.a)
    antes = instantaneo(c)
    r = pedir(c, por_abrigo(c, a=50))
    assert r.status_code == 200 and r.json()["id"] is None
    assert [p["efeito"] for p in r.json()["partes"]] == ["nao_usa"]
    assert instantaneo(c) == antes


# ── 27: tudo ou nada ───────────────────────────────────────────────────
def test_falha_no_terceiro_abrigo_desfaz_os_dois_primeiros(cena, monkeypatch):
    from middleware.brasil import ong_pedidos
    quarto = cena.abrigo("Quarto Fictício", cena.ga, cena.ong)
    marcar(cena, cena.ga, cena.a, "precisa", 10)
    antes = instantaneo(cena)
    original, chamadas = ong_pedidos.pedidos.pedir, []

    def com_falha(*args, **kw):
        chamadas.append(args[1])
        if len(chamadas) == 3:
            raise RuntimeError("falha injetada")
        return original(*args, **kw)

    monkeypatch.setattr(ong_pedidos.pedidos, "pedir", com_falha)
    corpo = {"item_id": cena.agua, "partes": [{"abrigo_id": x, "quantidade": 99} for x in (cena.a, cena.b, cena.s, quarto)]}
    with pytest.raises(RuntimeError):
        pedir(cena, corpo)
    assert len(chamadas) == 3
    assert instantaneo(cena) == antes


# ── 28 e 29: dividir igual e validações ────────────────────────────────
def test_dividir_10_entre_3_da_4_3_3_por_id_e_grava_o_pedido_igual(cena):
    r = pedir(cena, {"item_id": cena.agua, "abrigos": [cena.s, cena.a, cena.b], "total": 10})
    assert r.status_code == 200, r.text
    assert [(p["abrigo_id"], p["quantidade"]) for p in r.json()["partes"]] == [(cena.a, 4), (cena.b, 3), (cena.s, 3)]
    assert consulta(cena.rotas, "SELECT modo, total FROM ong_pedidos") == [("igual", 10.0)]


@pytest.mark.parametrize("total", [2, 10.5])
def test_total_menor_que_os_abrigos_ou_fracionado_422(cena, total):
    r = pedir(cena, {"item_id": cena.agua, "abrigos": [cena.a, cena.b, cena.s], "total": total})
    assert r.status_code == 422 and instantaneo(cena)["ong_pedidos"] == []


def _cru(c, texto):
    return c.cli.post("/brasil/ong/pedidos", content=texto, headers={**como(c.ong), "Content-Type": "application/json"})


@pytest.mark.parametrize("parte", [
    '{"abrigo_id": %(a)d, "quantidade": 0}', '{"abrigo_id": %(a)d, "quantidade": -3}', '{"abrigo_id": %(a)d, "quantidade": NaN}',
    '{"abrigo_id": %(a)d, "quantidade": Infinity}', '{"abrigo_id": %(a)d, "quantidade": 1000000001}'])
def test_quantidade_invalida_422_e_nada_grava(cena, parte):
    r = _cru(cena, '{"item_id": %d, "partes": [%s]}' % (cena.agua, parte % {"a": cena.a}))
    assert r.status_code == 422 and instantaneo(cena)["ong_pedidos"] == []


def test_formas_e_limites_invalidos_422_e_item_inexistente_404(cena):
    a, b = cena.a, cena.b
    parte = {"abrigo_id": a, "quantidade": 5}
    invalidos = [
        {"item_id": cena.agua, "partes": []}, {"item_id": cena.agua, "partes": [parte, parte]},
        {"item_id": cena.agua, "abrigos": [a, a], "total": 10},
        {"item_id": cena.agua, "abrigos": list(range(1, 102)), "total": 500},
        {"item_id": cena.agua, "partes": [parte], "abrigos": [a], "total": 10}, {"item_id": cena.agua},
        {"item_id": cena.agua, "abrigos": [a, b]}, {"item_id": cena.agua, "partes": [parte], "total": 10}]
    for corpo in invalidos:
        assert pedir(cena, corpo).status_code == 422, corpo
    assert pedir(cena, {"item_id": 99999, "partes": [parte]}).status_code == 404
    assert instantaneo(cena)["ong_pedidos"] == []


# ── 30: a situação nunca traz estoque, fonte, doador nem outro abrigo ──
def test_situacao_so_tem_o_rotulo_a_fase_e_as_chaves_fechadas(cena):
    cena.abrigo("Abrigo Alheio Fictício", cena.ids["ong2"], cena.ids["ong2"], "criado")
    marcar(cena, cena.ga, cena.a, "precisa", 100)
    pedir(cena, por_abrigo(cena, a=250, s=7))
    pid = consulta(cena.rotas, "SELECT id FROM pedidos WHERE abrigo_id=? AND estado='aberto'", (cena.a,))[0][0]
    cena.cli.post(f"/brasil/regional/pedidos/{pid}/enviar", json={"envios": [{"quantidade": 100, "fonte": DOADOR}]}, headers=como(cena.reg))
    r = situacao(cena)
    assert set(r.json()[0]) == {"id", "item", "modo", "total", "criado_em", "partes"}
    for p in r.json()[0]["partes"]:
        assert set(p) == {"abrigo_id", "abrigo_nome", "quantidade", "efeito", "item_status", "fase", "saiu"}
    for proibido in ("Doador", "doador", "fonte", "regional", "Alheio", "estoque"):
        assert proibido not in r.text, proibido
    assert situacao(cena, cena.ids["ong2"]).json() == []  # ONG dois não vê nada da ONG um


# ── 38: abrigo que saiu da ONG ─────────────────────────────────────────
def test_abrigo_que_saiu_vem_nulo_e_nada_mudado_nele_altera_a_resposta(cena):
    pedir(cena, por_abrigo(cena, a=100, b=50))
    sql(cena.rotas, "UPDATE ong_abrigos SET encerrado_em=? WHERE abrigo_id=?", (AGORA, cena.a))
    antes = situacao(cena)
    a, b = antes.json()[0]["partes"]
    assert a == {"abrigo_id": None, "abrigo_nome": None, "quantidade": 100, "efeito": "criado", "item_status": None,
                 "fase": None, "saiu": True}
    assert b["abrigo_id"] == cena.b and b["saiu"] is False and b["item_status"] == "precisa" and b["fase"] == "aberto"
    marcar(cena, cena.ga, cena.a, "sobrando", 900)  # o gestor mexe no estoque do abrigo que saiu
    sql(cena.rotas, "UPDATE pedidos SET quantidade=7 WHERE abrigo_id=?", (cena.a,))
    sql(cena.rotas, "UPDATE abrigos SET nome='Outro Nome' WHERE id=?", (cena.a,))
    assert situacao(cena).content == antes.content
    sql(cena.rotas, "UPDATE ong_abrigos SET encerrado_em=NULL WHERE abrigo_id=?", (cena.a,))  # o abrigo volta
    voltou = situacao(cena).json()[0]["partes"][0]
    assert (voltou["saiu"], voltou["item_status"], voltou["abrigo_nome"]) == (False, "sobrando", "Outro Nome")
