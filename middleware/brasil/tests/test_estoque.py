"""Lista compartilhada de itens e agente de duplicados (ADR 0007)."""
import pytest

from middleware.brasil import db, orquestracao
from middleware.brasil.estoque import duplicados
from middleware.brasil.texto import normalizar
from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)

from . import marcacao

POA = {"lat": -30.0346, "lon": -51.2177}


def como(uid) -> dict:
    return identidade(uid)


@pytest.fixture
def abrigo(api):
    cli, rotas = api
    g1 = cli.post("/brasil/dev/usuario/gestor").json()["id"]
    g2 = cli.post("/brasil/dev/usuario/gestor2").json()["id"]
    a = cli.post("/brasil/abrigos", json={"nome": "Ginásio Fictício", **POA, "capacidade": 80, "tipo": "temporario"},
                 headers=como(g1)).json()
    return cli, rotas, g1, g2, a["id"]


def test_lista_base_tem_os_quatro_grupos_e_profissionais_e_veiculos_so_pedido(abrigo):
    cli, rotas, g1, *_ = abrigo
    grupos = cli.get("/brasil/itens/grupos", headers=como(g1)).json()
    assert [g["nome"] for g in grupos] == ["Sustento", "Profissionais", "Energia e Mobilidade", "Estrutura e Ativos"]
    conn = db.conectar(rotas.CFG)
    try:
        base = {r["nome"]: dict(r) for r in conn.execute("SELECT nome, nome_busca, grupo, unidade, so_necessidade FROM itens")}
    finally:
        conn.close()
    assert {b["grupo"] for b in base.values()} == {"sustento", "profissionais", "energia_mobilidade", "estrutura_ativos"}
    assert all(normalizar(n) == b["nome_busca"] for n, b in base.items())  # a semente usa a mesma normalização
    assert base["Água"]["so_necessidade"] == 0 and base["Gasolina"]["unidade"] == "litros"
    for n in ("Equipe de saúde", "Bombeiros", "Polícia", "Carro", "Caminhão", "Ambulância"):
        assert base[n]["so_necessidade"] == 1, n
    for n in ("Gasolina", "Etanol", "Diesel", "AVGAS", "Colchões", "Cobertores", "Roupas", "Ferramentas", "Cesta básica"):
        assert base[n]["so_necessidade"] == 0, n
    # semente idempotente: reconectar não duplica
    db._prontos.clear()
    conn = db.conectar(rotas.CFG)
    assert conn.execute("SELECT COUNT(*) FROM itens").fetchone()[0] == len(base)
    conn.close()


def test_grupo_profissionais_forca_so_necessidade_e_veiculo_escolhe(abrigo):
    cli, _, g1, *_ = abrigo
    p = cli.post("/brasil/itens", json={"nome": "Psicólogos", "grupo": "profissionais", "unidade": "pessoas", "so_necessidade": False},
                 headers=como(g1)).json()["item"]
    assert p["so_necessidade"] is True
    v = cli.post("/brasil/itens", json={"nome": "Barco", "grupo": "energia_mobilidade", "unidade": "veículos", "so_necessidade": True},
                 headers=como(g1)).json()["item"]
    c = cli.post("/brasil/itens", json={"nome": "Querosene", "grupo": "energia_mobilidade", "unidade": "litros"}, headers=como(g1)).json()["item"]
    s = cli.post("/brasil/itens", json={"nome": "Lonas", "grupo": "estrutura_ativos", "unidade": "unidades", "so_necessidade": True},
                 headers=como(g1)).json()["item"]
    assert (v["so_necessidade"], c["so_necessidade"], s["so_necessidade"]) == (True, False, False)


@pytest.mark.parametrize("corpo", [
    {"nome": "X", "grupo": "sustento", "unidade": "kg"},
    {"nome": "Sabão", "grupo": "limpeza", "unidade": "kg"},
    {"nome": "Sabão", "grupo": "sustento", "unidade": ""},
    {"nome": "!!", "grupo": "sustento", "unidade": "kg"},
])
def test_item_novo_invalido_422(abrigo, corpo):
    cli, _, g1, *_ = abrigo
    assert cli.post("/brasil/itens", json=corpo, headers=como(g1)).status_code == 422


# ── "Outro item": criado de dentro de um lugar ──
FRALDA = {"nome": "Fraldas infantis", "grupo": "sustento", "unidade": "pacotes"}


def criar(cli, uid, **corpo):
    return cli.post("/brasil/itens", json=corpo, headers=como(uid))


def no_estoque(cli, uid, aid) -> set:
    return {i["nome"] for i in cli.get(f"/brasil/abrigos/{aid}/estoque", headers=como(uid)).json()}


@pytest.fixture
def outro_abrigo(abrigo):
    cli, _, _, g2, _ = abrigo
    return cli.post("/brasil/abrigos", json={"nome": "Escola Fictícia", **POA, "capacidade": 20, "tipo": "temporario"},
                    headers=como(g2)).json()["id"]


def test_o_item_novo_funciona_na_hora_so_no_abrigo_que_criou(abrigo, outro_abrigo):
    cli, _, g1, g2, aid = abrigo
    r = criar(cli, g1, **FRALDA, abrigo_id=aid).json()
    assert (r["existente"], r["item"]["nome"], r["possiveis_duplicados"]) == (False, "Fraldas infantis", [])
    assert "Fraldas infantis" in no_estoque(cli, g1, aid) and "Fraldas infantis" not in no_estoque(cli, g2, outro_abrigo)
    url = f"/brasil/abrigos/{aid}/estoque/{r['item']['id']}/pedido"
    assert cli.put(url, json={"quantidade": 4}, headers=como(g1)).json()["status"] == "precisa"


def test_o_mesmo_nome_reaproveita_o_item_que_espera_aprovacao_e_ele_passa_a_valer_aqui(abrigo, outro_abrigo):
    cli, _, g1, g2, aid = abrigo
    primeiro = criar(cli, g1, **FRALDA, abrigo_id=aid).json()["item"]["id"]
    r = criar(cli, g2, nome=" fraldas  INFANTÍS ", grupo="estrutura_ativos", unidade="un", abrigo_id=outro_abrigo).json()
    assert (r["existente"], r["item"]["id"], r["item"]["grupo"]) == (True, primeiro, "sustento")
    url = f"/brasil/abrigos/{outro_abrigo}/estoque/{primeiro}/pedido"
    assert cli.put(url, json={"quantidade": 4}, headers=como(g2)).status_code == 200


def test_nome_parecido_so_cria_depois_de_confirmar(abrigo):
    cli, _, g1, _, aid = abrigo
    potavel = {"nome": "Agua potavel", "grupo": "sustento", "unidade": "litros", "abrigo_id": aid}
    r = criar(cli, g1, **potavel).json()
    assert r["item"] is None and [d["nome"] for d in r["possiveis_duplicados"]] == ["Água"]
    assert "Agua potavel" not in no_estoque(cli, g1, aid)
    r = criar(cli, g1, **potavel, mesmo_assim=True).json()
    assert r["item"]["nome"] == "Agua potavel" and "Agua potavel" in no_estoque(cli, g1, aid)


def test_o_parecido_que_espera_aprovacao_em_outro_abrigo_nao_e_mostrado(abrigo, outro_abrigo):
    cli, _, g1, g2, aid = abrigo
    criar(cli, g1, **FRALDA, abrigo_id=aid)
    r = criar(cli, g2, nome="Fraldas", grupo="sustento", unidade="pacotes", abrigo_id=outro_abrigo).json()
    assert r["item"]["nome"] == "Fraldas" and r["possiveis_duplicados"] == []


def test_nao_se_cria_item_no_abrigo_de_outro_gestor(abrigo, outro_abrigo):
    cli, rotas, g1, *_ = abrigo
    assert criar(cli, g1, **FRALDA, abrigo_id=outro_abrigo).status_code == 404
    conn = db.conectar(rotas.CFG)
    assert conn.execute("SELECT COUNT(*) FROM itens WHERE nome_busca='fraldas infantis'").fetchone()[0] == 0
    conn.close()


def test_regra_de_duplicados():
    itens = [{"id": 1, "nome": "Água"}, {"id": 2, "nome": "Água mineral"}, {"id": 3, "nome": "Gasolina"},
             {"id": 4, "nome": "Diesel"}, {"id": 5, "nome": "Colchões"}, {"id": 6, "nome": "Equipe de saúde"}]
    nomes = lambda n: [i["nome"] for i in duplicados(n, itens)]
    assert nomes("agua") == ["Água", "Água mineral"]       # igual primeiro, depois o que contém
    assert nomes("ÁGUAS!") == ["Água", "Água mineral"]
    assert nomes("Colchão") == ["Colchões"]                 # plural
    assert nomes("Gasolina comum") == ["Gasolina"]
    assert nomes("Gazolina") == ["Gasolina"]                # erro de digitação (difflib)
    assert nomes("saúde") == ["Equipe de saúde"]
    assert nomes("Diesel") == ["Diesel"] and "Gasolina" not in nomes("Diesel")
    assert nomes("Cobertores") == [] and nomes("") == [] and nomes("de") == []


def test_agente_roda_no_local_e_os_outros_provedores_caem_para_o_local(api, monkeypatch):
    from middleware.brasil.orquestracao.claude import ClaudeProvedor
    from middleware.brasil.orquestracao.watsonx import WatsonxProvedor
    _, rotas = api
    ctx = {"itens": [{"id": 1, "nome": "Água"}, {"id": 2, "nome": "Diesel"}]}
    r = orquestracao.executar(rotas.CFG, "itens_duplicados", "agua", ctx)
    assert r.provedor == "local" and [i["id"] for i in r.dados] == [1] and "Água" in r.texto
    monkeypatch.setenv("WO_API_KEY", "x")
    monkeypatch.setenv("WO_INSTANCE", "x")
    r = orquestracao.executar(rotas.CFG, "itens_duplicados", "agua", ctx, provedor=WatsonxProvedor(rotas.CFG, chamar=lambda *a, **k: 1 / 0))
    assert r.provedor == "local" and [i["id"] for i in r.dados] == [1] and "sem agente itens_duplicados" in r.avisos[0]

    class SemChamar:
        def __getattr__(self, nome):
            raise AssertionError("não devia chamar a Claude API")
    r = orquestracao.executar(rotas.CFG, "itens_duplicados", "agua", ctx, provedor=ClaudeProvedor(rotas.CFG, cliente=SemChamar()))
    assert r.provedor == "local" and [i["id"] for i in r.dados] == [1]


@pytest.mark.parametrize("perfil,catalogo,estoque", [("voluntario", 403, 403), ("ong", 403, 403), ("admin", 200, 404)])
def test_outros_perfis_nao_usam_o_estoque_do_abrigo(abrigo, perfil, catalogo, estoque):
    """O catálogo de itens é um só para todos e abre para o admin; o estoque de um abrigo continua só do gestor: para o
    admin é 404, e voluntário e ONG seguem com 403 em tudo."""
    cli, _, g1, _, aid = abrigo
    agua = {"id": marcacao.item_id("agua")}
    h = como(cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"])
    assert cli.get("/brasil/itens/grupos", headers=h).status_code == catalogo
    assert cli.post("/brasil/itens", json={"nome": "Sabão", "grupo": "sustento", "unidade": "kg"}, headers=h).status_code == catalogo
    assert cli.get(f"/brasil/abrigos/{aid}/estoque", headers=h).status_code == estoque
    url = f"/brasil/abrigos/{aid}/estoque/{agua['id']}"
    for acao, corpo in (("contagem", {"quantidade": 1}), ("status", {"status": "ok"}), ("uso", {"usa": True}), ("pedido", {"quantidade": 1})):
        assert cli.put(f"{url}/{acao}", json=corpo, headers=h).status_code == estoque, acao
    assert cli.delete(f"{url}/pedido", headers=h).status_code == estoque


def test_catalogo_exige_identidade(abrigo):
    cli, *_ = abrigo
    assert cli.get("/brasil/itens/grupos").status_code == 401
    assert cli.post("/brasil/itens", json=FRALDA).status_code == 401
