"""Contagem, urgência, uso, taxas e margem do estoque por cobertura (ADR 0019), pelas rotas, com o relógio injetado."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from middleware.brasil import cartoes, db
from token_api import identidade as como  # o mesmo assinador do frontend (ADR 0004)

POA = {"lat": -30.0346, "lon": -51.2177}
AGORA = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)


@pytest.fixture
def c(api, monkeypatch):
    """Um abrigo com 60 pessoas presentes há 30 dias, 6 delas com saúde ou gestante, e um relógio que o teste adianta."""
    cli, rotas = api
    g, outro = (cli.post(f"/brasil/dev/usuario/{p}").json()["id"] for p in ("gestor", "gestor2"))
    aid = cli.post("/brasil/abrigos", json={"nome": "Ginásio Fictício", **POA, "capacidade": 80, "tipo": "temporario"},
                   headers=como(g)).json()["id"]
    relogio = SimpleNamespace(agora=AGORA)
    monkeypatch.setattr(cartoes, "agora", lambda: relogio.agora)
    x = SimpleNamespace(cli=cli, rotas=rotas, g=g, outro=outro, aid=aid, relogio=relogio)
    # saúde e gestante contam uma vez só; idoso não tem extra
    extras = ['["saude","gestante"]'] * 3 + ['["gestante"]'] * 3 + ['["idoso"]'] * 4
    conn = db.conectar(rotas.CFG)
    conn.executemany("INSERT INTO abrigados (abrigo_id, nome, nome_mae, nome_busca, entrada_em, necessidades) "
                     "VALUES (?, 'Pessoa Fictícia', 'Mãe Fictícia', 'pessoa ficticia', ?, ?)",
                     [(aid, (AGORA - timedelta(days=30)).isoformat(), n) for n in extras + ["[]"] * 50])
    conn.commit()
    conn.close()
    return x


def sql(c, comando, *valores):
    conn = db.conectar(c.rotas.CFG)
    try:
        linhas = [tuple(r) for r in conn.execute(comando, valores)]
        conn.commit()
        return linhas
    finally:
        conn.close()


def item(c, nome):
    return sql(c, "SELECT id FROM itens WHERE nome=?", nome)[0][0]


def por(c, nome, acao, corpo, uid=None, aid=None):
    return c.cli.put(f"/brasil/abrigos/{aid or c.aid}/estoque/{item(c, nome)}/{acao}", json=corpo, headers=como(uid or c.g))


def contar(c, nome, quantidade, **k):
    return por(c, nome, "contagem", {"quantidade": quantidade}, **k)


def taxas(c, corpo, uid=None):
    return c.cli.put(f"/brasil/abrigos/{c.aid}/taxas", json=corpo, headers=como(uid or c.g))


# ── contagem e estimativa ──
def test_contar_1500_litros_da_a_conta_do_handoff(c):
    r = contar(c, "Água", 1500)
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["estoque"], d["consumo_dia"], d["dias"], d["status"], d["sugestao"]) == (1500, 1116, 1.3, "precisa", 6320)
    assert (d["estimado"], d["precisa_contar"], d["falta_para_calcular"]) == (False, False, None)
    assert "Sphere" in d["fonte"]


def test_cada_contagem_fica_no_historico_com_o_estimado_e_no_nome_de_quem_contou(c):
    contar(c, "Água", 1500)
    c.relogio.agora += timedelta(hours=12)
    assert contar(c, "Água", 1000).json()["estoque"] == 1000
    assert sql(c, "SELECT quantidade, round(estimado_antes, 3), por FROM estoque_contagens ORDER BY id") == [
        (1500, None, c.g), (1000, 942, c.g)]


def test_so_o_gestor_do_abrigo_recebe_quantas_pessoas_entram_na_conta(c):
    """O número de pessoas com saúde ou gestante é do abrigo: o Regional e a ONG não o recebem (João, 28/12/2026)."""
    d = contar(c, "Água", 1500).json()
    assert (d["pessoas"], d["pessoas_extra"]) == (60, 6)
    lista = c.cli.get(f"/brasil/abrigos/{c.aid}/estoque", headers=como(c.g)).json()
    assert next((x["pessoas"], x["pessoas_extra"]) for x in lista if x["nome"] == "Água") == (60, 6)
    regional = c.cli.post("/brasil/dev/usuario/regional").json()["id"]
    c.cli.put("/brasil/regional/municipios", json={"municipios": [4314902]}, headers=como(regional))
    painel = c.cli.get("/brasil/regional/painel", headers=como(regional))
    assert "Ginásio Fictício" in painel.text
    for texto in (painel.text, c.cli.get("/brasil/regional/relatorio", headers=como(regional)).text):
        assert "pessoas_extra" not in texto
    assert c.cli.get(f"/brasil/abrigos/{c.aid}/estoque", headers=como(regional)).status_code == 404
    conn = db.conectar(c.rotas.CFG)
    try:  # quem lê os cartões para outra tela não recebe o número sem pedir
        assert all("pessoas_extra" not in x for x in cartoes.por_lugar(conn, [c.aid], AGORA)[c.aid])
    finally:
        conn.close()


def test_onde_ninguem_consome_o_numero_e_o_contado_e_nao_uma_estimativa(c):
    vazio = c.cli.post("/brasil/abrigos", json={"nome": "Escola Fictícia", **POA, "capacidade": 20, "tipo": "temporario"},
                       headers=como(c.g)).json()["id"]
    contar(c, "Água", 800, aid=vazio)
    c.relogio.agora += timedelta(days=1)
    agua = next(x for x in c.cli.get(f"/brasil/abrigos/{vazio}/estoque", headers=como(c.g)).json() if x["nome"] == "Água")
    assert (agua["estoque"], agua["estimado"]) == (800, False)


def test_o_estoque_e_estimado_e_depois_de_dois_dias_pede_nova_contagem(c):
    contar(c, "Água", 5000)
    c.relogio.agora += timedelta(days=2)
    d = por(c, "Água", "status", {"status": None}).json()
    assert (d["estoque"], d["estimado"], d["precisa_contar"]) == (2768, True, False)
    c.relogio.agora += timedelta(minutes=1)
    assert por(c, "Água", "status", {"status": None}).json()["precisa_contar"] is True


def test_colchao_conta_por_pessoa(c):
    d = contar(c, "Colchões", 48).json()
    assert (d["parte"], d["status"], d["sugestao"], d["dias"], d["estimado"]) == (0.8, "precisa", 12, None, False)


@pytest.mark.parametrize("nome, falta", [("Alimentos", "sem_taxa"), ("Roupas", "sem_taxa"), ("Diesel", "sem_consumo")])
def test_item_sem_conta_diz_o_que_falta_e_usa_o_status_marcado(c, nome, falta):
    d = contar(c, nome, 30).json()
    assert (d["estoque"], d["status"], d["falta_para_calcular"], d["sugestao"]) == (30, None, falta, None)
    assert por(c, nome, "status", {"status": "sobrando"}).json()["status"] == "sobrando"


def test_abrigo_sem_ninguem_registrado_nao_fica_sobrando(c):
    sql(c, "UPDATE abrigados SET saida_em=?", AGORA.isoformat())
    d = contar(c, "Água", 5000).json()
    assert (d["status"], d["falta_para_calcular"]) == (None, "sem_pessoas")


def test_so_pedido_nao_se_conta(c):
    assert contar(c, "Bombeiros", 3).status_code == 422


@pytest.mark.parametrize("quantidade", [-1, None, "x", 1e12])
def test_contagem_invalida(c, quantidade):
    assert contar(c, "Água", quantidade).status_code == 422
    assert sql(c, "SELECT COUNT(*) FROM estoque_contagens") == [(0,)]


# ── aumentar a urgência ──
def test_o_gestor_aumenta_a_urgencia_e_desfaz(c):
    contar(c, "Água", 5 * 1116)
    d = por(c, "Água", "status", {"status": "urgente"}).json()
    assert (d["status"], d["status_calculado"], d["status_manual"]) == ("urgente", "ok", "urgente")
    assert d["status_manual_em"] == AGORA.isoformat()
    assert por(c, "Água", "status", {"status": None}).json()["status"] == "ok"


def test_o_gestor_nao_baixa_a_urgencia(c):
    contar(c, "Água", 500)
    r = por(c, "Água", "status", {"status": "ok"})
    assert r.status_code == 422 and "Urgente" in r.json()["detail"]
    assert por(c, "Água", "status", {"status": None}).json()["status"] == "urgente"


def test_o_aumento_continua_valendo_depois_de_contar(c):
    contar(c, "Água", 5 * 1116)
    por(c, "Água", "status", {"status": "precisa"})
    assert contar(c, "Água", 6 * 1116).json()["status"] == "precisa"


@pytest.mark.parametrize("status, codigo", [("urgente", 200), ("precisa", 200), (None, 200), ("ok", 422), ("sobrando", 422)])
def test_so_pedido_e_precisa_urgente_ou_nada(c, status, codigo):
    assert por(c, "Bombeiros", "status", {"status": status}).status_code == codigo


# ── "Não usamos" ──
def test_nao_usamos_e_voltar_a_usar_sem_perder_a_contagem(c):
    contar(c, "Gasolina", 40)
    d = por(c, "Gasolina", "uso", {"usa": False}).json()
    assert (d["usa"], d["precisa_contar"]) == (False, False)
    d = por(c, "Gasolina", "uso", {"usa": True}).json()
    assert (d["usa"], d["estoque"]) == (True, 40)


def test_contar_um_item_que_nao_se_usava_volta_a_usar(c):
    por(c, "Gasolina", "uso", {"usa": False})
    assert contar(c, "Gasolina", 10).json()["usa"] is True


# ── taxas e margem ──
def test_taxas_de_fabrica_e_o_que_da_para_mudar(c):
    d = c.cli.get(f"/brasil/abrigos/{c.aid}/taxas", headers=como(c.g)).json()
    assert (d["margem"], d["margem_padrao"]) == (0.2, 0.2)
    assert [i["nome"] for i in d["itens"]] == ["Água", "AVGAS", "Diesel", "Etanol", "Gasolina"]  # nunca alimentos nem roupas
    agua = d["itens"][0]
    assert (agua["taxa"], agua["extra_saude"], agua["taxa_padrao"], agua["extra_padrao"]) == (15, 5, 15, 5)
    assert "Sphere" in agua["fonte"]


def test_consumo_informado_de_combustivel_passa_a_calcular(c):
    contar(c, "Diesel", 240)
    r = taxas(c, {"itens": [{"item_id": item(c, "Diesel"), "taxa": 100}]})
    assert r.status_code == 200, r.text
    d = por(c, "Diesel", "status", {"status": None}).json()
    assert (d["consumo_dia"], d["dias"], d["status"]) == (120, 2.0, "precisa")


def test_mudar_a_taxa_ou_a_margem_nao_muda_o_que_ja_foi_consumido(c):
    contar(c, "Água", 5000)
    c.relogio.agora += timedelta(days=1)  # 5.000 − 1.116 = 3.884
    taxas(c, {"itens": [{"item_id": item(c, "Água"), "taxa": 30, "extra_saude": 0}], "margem": 0.1})
    d = por(c, "Água", "status", {"status": None}).json()
    assert (d["estoque"], d["consumo_dia"]) == (3884, 1980)
    c.relogio.agora += timedelta(days=1)
    d = por(c, "Água", "status", {"status": None}).json()
    assert d["estoque"] == 1904
    c.relogio.agora += timedelta(minutes=1)  # mudar a taxa não conta como contagem
    assert por(c, "Água", "status", {"status": None}).json()["precisa_contar"] is True


def test_salvar_as_taxas_sem_mudar_nada_nao_regrava_o_estoque(c):
    """Uma saída registrada depois, com data passada, ainda corrige o consumo desse período."""
    contar(c, "Água", 5000)
    c.relogio.agora += timedelta(days=1)
    taxas(c, {"itens": [{"item_id": item(c, "Água"), "taxa": 15, "extra_saude": 5}], "margem": 0.2})
    taxas(c, {})
    assert sql(c, "SELECT estoque, estoque_em FROM abrigo_estoque") == [(5000, AGORA.isoformat())]


@pytest.mark.parametrize("margem", [0.1, 1])
def test_a_margem_vai_de_10_a_100_por_cento(c, margem):
    assert taxas(c, {"margem": margem}).json()["margem"] == margem


def test_cada_mudanca_de_taxa_fica_no_historico_e_a_ultima_vale(c):
    agua, diesel = item(c, "Água"), item(c, "Diesel")
    taxas(c, {"itens": [{"item_id": agua, "taxa": 18}, {"item_id": diesel, "taxa": 100}]})
    c.relogio.agora += timedelta(days=1)
    taxas(c, {"itens": [{"item_id": agua, "taxa": 20, "extra_saude": 6}]})
    taxas(c, {"itens": [{"item_id": agua, "taxa": 20, "extra_saude": 6}]})  # nada mudou: nenhuma linha
    d = taxas(c, {"itens": [{"item_id": agua, "taxa": None}]}).json()
    assert (d["itens"][0]["taxa"], d["itens"][0]["extra_saude"]) == (15, 5)
    dia1, dia2 = AGORA.isoformat(), c.relogio.agora.isoformat()
    assert sql(c, "SELECT item_id, taxa_anterior, taxa, extra_anterior, extra_saude, por, em FROM abrigo_taxas ORDER BY id") == [
        (agua, 15, 18, 5, 5, c.g, dia1), (diesel, None, 100, 0, 0, c.g, dia1),
        (agua, 18, 20, 5, 6, c.g, dia2), (agua, 20, None, 6, None, c.g, dia2)]  # vazio = voltou ao padrão


def test_cada_mudanca_de_margem_fica_no_historico_e_a_ultima_vale(c):
    for margem in (0.3, 0.3, 0.5, None, None):
        d = taxas(c, {"margem": margem}).json()
    assert d["margem"] == 0.2
    assert sql(c, "SELECT margem_anterior, margem, por, em FROM abrigo_margem ORDER BY id") == [
        (0.2, 0.3, c.g, AGORA.isoformat()), (0.3, 0.5, c.g, AGORA.isoformat()), (0.5, None, c.g, AGORA.isoformat())]


def test_item_repetido_na_lista_de_taxas_e_recusado(c):
    agua = item(c, "Água")
    assert taxas(c, {"itens": [{"item_id": agua, "taxa": 18}, {"item_id": agua, "taxa": 20}]}).status_code == 422


def test_voltar_ao_padrao(c):
    taxas(c, {"itens": [{"item_id": item(c, "Água"), "taxa": 18, "extra_saude": 1}], "margem": 0.5})
    d = taxas(c, {"itens": [{"item_id": item(c, "Água"), "taxa": None}], "margem": None}).json()
    assert (d["margem"], d["itens"][0]["taxa"], d["itens"][0]["extra_saude"]) == (0.2, 15, 5)


def test_mandar_so_a_margem_nao_mexe_nas_taxas(c):
    taxas(c, {"itens": [{"item_id": item(c, "Água"), "taxa": 18}]})
    d = taxas(c, {"margem": 0.3}).json()
    assert (d["margem"], d["itens"][0]["taxa"], d["itens"][0]["extra_saude"]) == (0.3, 18, 5)
    d = taxas(c, {"itens": []}).json()
    assert d["margem"] == 0.3


@pytest.mark.parametrize("corpo", [{"margem": -0.1}, {"margem": 0}, {"margem": 0.09}, {"margem": 1.01}])
def test_margem_invalida(c, corpo):
    assert taxas(c, corpo).status_code == 422


@pytest.mark.parametrize("nome, linha", [
    ("Alimentos", {"taxa": 1}), ("Roupas", {"taxa": 1}), ("Colchões", {"taxa": 2}), ("Bombeiros", {"taxa": 1}),
    ("Água", {"taxa": 0}), ("Água", {"taxa": -5}), ("Diesel", {"taxa": 1e-320}), ("Diesel", {"taxa": 10, "extra_saude": 5})])
def test_taxa_que_nao_se_muda_ou_invalida_nao_grava_nada(c, nome, linha):
    assert taxas(c, {"itens": [{"item_id": item(c, nome), **linha}], "margem": 0.5}).status_code == 422
    assert sql(c, "SELECT (SELECT COUNT(*) FROM abrigo_taxas), (SELECT COUNT(*) FROM abrigo_margem)") == [(0, 0)]


# ── item criado por gestor ──
def novo_item(c, uid):
    return c.cli.post("/brasil/itens", json={"nome": "Fralda Fictícia", "grupo": "sustento", "unidade": "pacotes"},
                      headers=como(uid)).json()["item"]["id"]


def test_item_novo_nasce_pendente_e_so_pedido(c):
    novo = novo_item(c, c.g)
    assert sql(c, "SELECT tipo, situacao FROM itens_tipo WHERE item_id=?", novo) == [("so_pedido", "pendente")]
    assert por(c, "Fralda Fictícia", "status", {"status": "precisa"}).json()["pendente"] is True


def test_estoque_de_item_pendente_fica_guardado_mas_fora_da_tela(c):
    novo = novo_item(c, c.g)
    sql(c, "INSERT INTO abrigo_estoque (abrigo_id, item_id, estoque, estoque_em, contado_em) VALUES (?,?,30,?,?)",
        c.aid, novo, AGORA.isoformat(), AGORA.isoformat())
    assert por(c, "Fralda Fictícia", "status", {"status": "precisa"}).json()["estoque"] is None
    assert sql(c, "SELECT estoque FROM abrigo_estoque WHERE item_id=?", novo) == [(30,)]


def test_no_centro_o_item_pendente_e_de_quem_o_criou_e_nao_de_quem_criou_o_centro(c):
    regional, admin = (c.cli.post(f"/brasil/dev/usuario/{p}").json()["id"] for p in ("regional", "admin"))
    c.cli.put("/brasil/regional/municipios", json={"municipios": [4314902]}, headers=como(regional))
    r = c.cli.post("/brasil/centros", json={"nome": "Centro Fictício", **POA}, headers=como(regional))
    assert r.status_code == 200, r.text
    centro = r.json()["id"]
    novo_item(c, admin)
    assert por(c, "Fralda Fictícia", "status", {"status": "precisa"}, uid=regional, aid=centro).status_code == 404
    assert por(c, "Fralda Fictícia", "status", {"status": "precisa"}, uid=admin, aid=centro).status_code == 200
    # agora o centro o usa: quem gere o centro também o vê
    assert por(c, "Fralda Fictícia", "status", {"status": "urgente"}, uid=regional, aid=centro).status_code == 200


def test_item_pendente_de_outro_gestor_nao_existe_aqui(c):
    novo_item(c, c.outro)
    assert por(c, "Fralda Fictícia", "status", {"status": "precisa"}).status_code == 404


# ── escopo ──
@pytest.mark.parametrize("acao, corpo", [("contagem", {"quantidade": 1}), ("status", {"status": "urgente"}), ("uso", {"usa": False})])
def test_so_o_gestor_do_abrigo_mexe_no_estoque(c, acao, corpo):
    assert por(c, "Água", acao, corpo, uid=c.outro).status_code == 404
    assert por(c, "Água", acao, corpo, aid=999).status_code == 404
    ong = c.cli.post("/brasil/dev/usuario/ong").json()["id"]
    assert por(c, "Água", acao, corpo, uid=ong).status_code == 403
    regional = c.cli.post("/brasil/dev/usuario/regional").json()["id"]
    assert por(c, "Água", acao, corpo, uid=regional).status_code == 404  # o Regional só gere centros
    assert c.cli.put(f"/brasil/abrigos/{c.aid}/estoque/999999/{acao}", json=corpo, headers=como(c.g)).status_code == 404
    assert sql(c, "SELECT COUNT(*) FROM abrigo_estoque") == [(0,)]


def test_so_o_gestor_do_abrigo_ve_e_muda_as_taxas(c):
    for papel, codigo in (("gestor2", 404), ("ong", 403), ("regional", 403), ("admin", 403)):
        uid = c.cli.post(f"/brasil/dev/usuario/{papel}").json()["id"]
        assert c.cli.get(f"/brasil/abrigos/{c.aid}/taxas", headers=como(uid)).status_code == codigo, papel
        assert taxas(c, {"margem": 0.5}, uid=uid).status_code == codigo, papel
