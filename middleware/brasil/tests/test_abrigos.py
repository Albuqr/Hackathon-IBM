"""Gestor de abrigo e abrigos (ADR 0005), pela API /brasil."""
import importlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from middleware.brasil import db
from middleware.brasil.abrigos import CAMPOS_CRISE_MAPA, abrigo_do_gestor
from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)

POA = {"lat": -30.0346, "lon": -51.2177}  # Porto Alegre, 4314902


def como(uid) -> dict:
    return identidade(uid)


def novo(**kw) -> dict:
    return {"nome": "Abrigo Ginásio Fictício", "endereco": "Rua de Teste, 100", **POA, "capacidade": 120,
            "tipo": "temporario", "ativo": True, "sensivel": False, **kw}


@pytest.fixture
def gestores(api):
    cli, rotas = api
    g1 = cli.post("/brasil/dev/usuario/gestor").json()["id"]
    g2 = cli.post("/brasil/dev/usuario/gestor2").json()["id"]
    return cli, rotas, g1, g2


def crise(rotas, id_="cemaden-poa"):
    conn = db.conectar(rotas.CFG)
    conn.execute("INSERT INTO crises (id, title, country, lat, lon, severity, uf) VALUES (?,?,?,?,?,?,?)",
                 (id_, "Chuva fictícia POA", "Brasil", -30.03, -51.22, 3, "RS"))
    conn.commit()
    conn.close()


def test_admin_cadastra_so_gestor_de_abrigo_e_email_repetido_409(api):
    cli, rotas = api
    adm = como(cli.post("/brasil/dev/usuario/admin").json()["id"])
    r = cli.post("/brasil/admin/gestores-abrigo", json={"name": "Maria Fictícia", "email": " Maria@Teste.Brasil ", "phone": "51 99999-0000",
                                                        "role": "admin"}, headers=adm)
    assert r.status_code == 200
    u = r.json()
    assert set(u) == {"id", "name", "email", "role", "senha"}
    assert u["role"] == "gestor_abrigo" and u["email"] == "maria@teste.brasil" and len(u["senha"]) == 19
    conn = db.conectar(rotas.CFG)
    linha = conn.execute("SELECT password_hash, phone FROM users WHERE id=?", (u["id"],)).fetchone()
    assert linha["password_hash"] == rotas._hash(u["senha"]) and linha["phone"] == "51 99999-0000"
    conn.close()
    assert cli.post("/brasil/login", json={"email": "maria@teste.brasil", "senha": u["senha"]}).json()["id"] == u["id"]
    vazio = {"name": "   ", "email": "vazio@teste.brasil"}
    assert cli.post("/brasil/admin/gestores-abrigo", json=vazio, headers=adm).status_code == 422  # só espaços não é nome
    dup = cli.post("/brasil/admin/gestores-abrigo", json={"name": "Outra", "email": "MARIA@teste.brasil"}, headers=adm)
    assert dup.status_code == 409
    outra = cli.post("/brasil/admin/gestores-abrigo", json={"name": "Outra", "email": "outra@teste.brasil"}, headers=adm).json()
    assert outra["senha"] != u["senha"]
    # já pode criar abrigo
    assert cli.post("/brasil/abrigos", json=novo(), headers=como(u["id"])).status_code == 200


@pytest.mark.parametrize("corpo", [{"name": "Maria", "email": "sem-arroba"}, {"name": "", "email": "m@teste.brasil"}])
def test_cadastro_invalido_422(api, corpo):
    cli, _ = api
    adm = como(cli.post("/brasil/dev/usuario/admin").json()["id"])
    assert cli.post("/brasil/admin/gestores-abrigo", json=corpo, headers=adm).status_code == 422


def test_cria_abrigo_nao_verificado_com_municipio_e_uf(gestores):
    cli, _, g1, _ = gestores
    r = cli.post("/brasil/abrigos", json=novo(), headers=como(g1))
    assert r.status_code == 200
    a = r.json()
    assert (a["municipio_ibge"], a["uf"], a["municipio"]) == (4314902, "RS", "Porto Alegre")
    assert a["verificado"] is False and a["ativo"] is True and a["sensivel"] is False
    assert a["gestor_id"] == g1 and a["capacidade"] == 120 and a["crises"] == []
    assert [x["id"] for x in cli.get("/brasil/abrigos", headers=como(g1)).json()] == [a["id"]]


def test_municipio_do_ponto_e_fora_do_brasil_422(gestores):
    cli, _, g1, _ = gestores
    assert cli.get("/brasil/abrigos/municipio", params=POA, headers=como(g1)).json()["uf"] == "RS"
    fora = {"lat": -34.9, "lon": -56.16}  # Montevidéu
    assert cli.get("/brasil/abrigos/municipio", params=fora, headers=como(g1)).status_code == 422
    assert cli.post("/brasil/abrigos", json=novo(**fora), headers=como(g1)).status_code == 422
    assert cli.get("/brasil/abrigos", headers=como(g1)).json() == []


@pytest.mark.parametrize("campo,valor", [("capacidade", 0), ("capacidade", -3), ("tipo", "hotel"), ("nome", "")])
def test_campos_invalidos_422(gestores, campo, valor):
    cli, _, g1, _ = gestores
    assert cli.post("/brasil/abrigos", json=novo(**{campo: valor}), headers=como(g1)).status_code == 422


def test_vinculo_com_crise_existente_e_crise_inexistente_422(gestores):
    cli, rotas, g1, _ = gestores
    crise(rotas)
    assert cli.post("/brasil/abrigos", json=novo(crises=["nao-existe"]), headers=como(g1)).status_code == 422
    a = cli.post("/brasil/abrigos", json=novo(crises=["cemaden-poa", "cemaden-poa"]), headers=como(g1)).json()
    assert [c["id"] for c in a["crises"]] == ["cemaden-poa"]
    # editar sem "crises" mantém; com lista vazia remove
    e = cli.put(f"/brasil/abrigos/{a['id']}", json=novo(nome="Outro nome"), headers=como(g1)).json()
    assert e["nome"] == "Outro nome" and [c["id"] for c in e["crises"]] == ["cemaden-poa"]
    assert cli.put(f"/brasil/abrigos/{a['id']}", json=novo(crises=[]), headers=como(g1)).json()["crises"] == []


def test_um_gestor_nao_ve_nem_edita_o_abrigo_do_outro(gestores):
    cli, _, g1, g2 = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    assert cli.get(f"/brasil/abrigos/{a['id']}", headers=como(g2)).status_code == 404
    assert cli.put(f"/brasil/abrigos/{a['id']}", json=novo(nome="Tomado"), headers=como(g2)).status_code == 404
    assert cli.post(f"/brasil/dev/abrigos/{a['id']}/verificar", headers=como(g2)).status_code == 404
    assert cli.get("/brasil/abrigos", headers=como(g2)).json() == []
    assert cli.get(f"/brasil/abrigos/{a['id']}", headers=como(g1)).json()["nome"] == "Abrigo Ginásio Fictício"


@pytest.mark.parametrize("perfil", ["voluntario", "ong", "admin"])
def test_outros_perfis_recebem_403_nas_rotas_de_abrigo(gestores, perfil):
    cli, _, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    uid = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
    h = como(uid)
    assert cli.get("/brasil/abrigos", headers=h).status_code == 403
    assert cli.post("/brasil/abrigos", json=novo(), headers=h).status_code == 403
    assert cli.get(f"/brasil/abrigos/{a['id']}", headers=h).status_code == 403
    assert cli.put(f"/brasil/abrigos/{a['id']}", json=novo(), headers=h).status_code == 403
    assert cli.get("/brasil/abrigos/municipio", params=POA, headers=h).status_code == 403
    assert cli.post(f"/brasil/dev/abrigos/{a['id']}/verificar", headers=h).status_code == 404
    assert cli.get("/brasil/abrigos").status_code == 401


def test_verificacao_de_teste_alterna_e_edicao_nao_muda_verificado(gestores):
    cli, rotas, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    v = cli.post(f"/brasil/dev/abrigos/{a['id']}/verificar", headers=como(g1)).json()
    assert v["verificado"] is True and v["verificado_em"]
    assert cli.put(f"/brasil/abrigos/{a['id']}", json={**novo(), "verificado": False}, headers=como(g1)).json()["verificado"] is True
    conn = db.conectar(rotas.CFG)
    assert abrigo_do_gestor(conn, a["id"], {"id": g1, "role": "gestor_abrigo"})["verificado"] == 1
    conn.close()
    v = cli.post(f"/brasil/dev/abrigos/{a['id']}/verificar", headers=como(g1)).json()
    assert v["verificado"] is False and v["verificado_em"] is None


def test_verificacao_de_teste_responde_404_sem_login_de_teste(gestores, monkeypatch):
    cli, rotas, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    monkeypatch.delenv("BRASIL_DEV_LOGIN")
    importlib.reload(rotas)
    app = FastAPI()
    app.include_router(rotas.router)
    prod = TestClient(app)
    assert prod.post(f"/brasil/dev/abrigos/{a['id']}/verificar", headers=como(g1)).status_code == 404
    assert prod.post(f"/brasil/dev/abrigos/{a['id']}/verificar").status_code == 404  # nem pede login
    assert prod.get(f"/brasil/abrigos/{a['id']}", headers=como(g1)).json()["verificado"] is False


def test_helpers_para_abrigados_e_estoque(gestores):
    cli, rotas, g1, g2 = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    conn = db.conectar(rotas.CFG)
    try:
        assert abrigo_do_gestor(conn, a["id"], {"id": g1, "role": "gestor_abrigo"})["nome"] == a["nome"]
        assert abrigo_do_gestor(conn, a["id"], {"id": g1, "role": "gestor_abrigo"})["verificado"] == 0  # a busca lê daqui (ADR 0009)
        with pytest.raises(Exception) as e:
            abrigo_do_gestor(conn, a["id"], {"id": g2, "role": "gestor_abrigo"})
        assert e.value.status_code == 404
    finally:
        conn.close()


# ── mapa da tela "Meu abrigo": só o próprio abrigo e as crises ativas perto ──
def _crise_em(rotas, id_, lat, lon, verificacao="verificada", expira_em=None, link_fonte=None, people_affected=0):
    conn = db.conectar(rotas.CFG)
    conn.execute(
        "INSERT INTO crises (id, title, country, lat, lon, severity, uf, verificacao, expira_em, link_fonte, people_affected)"
        " VALUES (?, ?, 'Brasil', ?, ?, 3, 'RS', ?, ?, ?, ?)",
        (id_, f"Crise fictícia {id_}", lat, lon, verificacao, expira_em, link_fonte, people_affected))
    conn.commit()
    conn.close()


def test_mapa_do_abrigo_traz_os_abrigos_do_gestor_nunca_os_de_outro(gestores):
    cli, rotas, g1, g2 = gestores
    meu = cli.post("/brasil/abrigos", json=novo(nome="Abrigo Atual Fictício"), headers=como(g1)).json()
    # outro abrigo do mesmo gestor, verificado e sensível, a poucos metros
    outro_meu = cli.post("/brasil/abrigos", json=novo(nome="Outro Abrigo Meu Fictício", lat=-30.036, lon=-51.215, sensivel=True),
                         headers=como(g1)).json()
    cli.post(f"/brasil/dev/abrigos/{outro_meu['id']}/verificar", headers=como(g1))
    # abrigo sensível de outro gestor, também a poucos metros
    alheio = cli.post("/brasil/abrigos", json=novo(nome="Casa Protegida Fictícia", lat=-30.035, lon=-51.218, sensivel=True),
                      headers=como(g2)).json()
    _crise_em(rotas, "perto", -30.03, -51.22)
    r = cli.get(f"/brasil/abrigos/{meu['id']}/mapa", headers=como(g1))
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {"abrigo", "abrigos", "limites", "crises", "municipios", "estados"}
    assert d["abrigo"] == {"id": meu["id"], "nome": "Abrigo Atual Fictício", "lat": POA["lat"], "lon": POA["lon"]}
    assert [c["id"] for c in d["crises"]] == ["perto"]
    for c in d["crises"]:
        assert set(c) == {"id", "title", "lat", "lon", "severity", "crisis_type", "source", "verificacao"}
    assert d["abrigos"] == [{**d["abrigo"], "icone": "casa", "cor": "verde"},
                            {"id": outro_meu["id"], "nome": "Outro Abrigo Meu Fictício", "lat": -30.036, "lon": -51.215, "icone": "casa", "cor": "verde"}]
    assert alheio["nome"] not in r.text
    assert 4314902 in [f["properties"]["id"] for f in d["municipios"]["features"]]  # Porto Alegre, para dar contexto
    # o mapa de cada abrigo é só do dono, sensível ou não
    assert cli.get(f"/brasil/abrigos/{meu['id']}/mapa", headers=como(g2)).status_code == 404
    assert cli.get(f"/brasil/abrigos/{alheio['id']}/mapa", headers=como(g1)).status_code == 404
    vol = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    assert cli.get(f"/brasil/abrigos/{meu['id']}/mapa", headers=como(vol)).status_code == 403


def test_mapa_do_abrigo_traz_so_crises_ativas_dentro_dos_limites(gestores):
    cli, rotas, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    _crise_em(rotas, "perto", -30.03, -51.22)
    _crise_em(rotas, "na-borda", -29.954, -51.2177)        # ~9 km ao norte
    _crise_em(rotas, "nao-verificada", -30.04, -51.20, verificacao="nao_verificada")
    _crise_em(rotas, "longe-norte", -29.92, -51.2177)      # ~13 km
    _crise_em(rotas, "longe-leste", -30.0346, -51.06)      # ~15 km
    _crise_em(rotas, "expirada", -30.03, -51.21, expira_em="2000-01-01T00:00:00+00:00")
    _crise_em(rotas, "descartada", -30.04, -51.21, verificacao="descartada")
    d = cli.get(f"/brasil/abrigos/{a['id']}/mapa", headers=como(g1)).json()
    assert sorted(c["id"] for c in d["crises"]) == ["na-borda", "nao-verificada", "perto"]
    (s, w), (n, e) = d["limites"]
    assert s < POA["lat"] < n and w < POA["lon"] < e
    assert 9.5 < (n - POA["lat"]) * 111.32 < 10.5  # ~10 km
    for c in d["crises"]:
        assert s <= c["lat"] <= n and w <= c["lon"] <= e


def test_mapa_do_abrigo_traz_municipios_e_ufs_de_uns_40_km_mas_crises_so_ate_10(gestores):
    cli, rotas, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    _crise_em(rotas, "longe-norte", -29.92, -51.2177)      # ~13 km: fora das crises, dentro da malha
    d = cli.get(f"/brasil/abrigos/{a['id']}/mapa", headers=como(g1)).json()
    ids = {f["properties"]["id"] for f in d["municipios"]["features"]}
    assert 4313409 in ids       # Novo Hamburgo, ~35 km: o mapa abre com zoom 11 e precisa de fundo até a borda
    assert 4309100 not in ids   # Gramado, ~70 km
    assert [f["properties"]["sigla"] for f in d["estados"]["features"]] == ["RS"]
    assert d["crises"] == []


def test_mapa_com_abrigos_distantes_junta_os_limites_e_so_traz_os_municipios_em_volta_de_cada_um(gestores):
    cli, rotas, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    cli.post("/brasil/abrigos", json=novo(nome="Abrigo em Manaus Fictício", lat=-3.10, lon=-60.02), headers=como(g1))
    _crise_em(rotas, "em-manaus", -3.09, -60.0)
    _crise_em(rotas, "no-meio", -15.78, -47.93)
    d = cli.get(f"/brasil/abrigos/{a['id']}/mapa", headers=como(g1)).json()
    (s, w), (n, e) = d["limites"]
    assert s < POA["lat"] and n > -3.10 and w < -60.02 and e > POA["lon"]
    assert [c["id"] for c in d["crises"]] == ["em-manaus"]
    ids = [f["properties"]["id"] for f in d["municipios"]["features"]]
    assert {4314902, 1302603} <= set(ids) and 5300108 not in ids and len(ids) == len(set(ids)) < 100


def test_icone_e_cor_do_abrigo_ficam_guardados_e_a_edicao_sem_eles_nao_mexe(gestores):
    cli, _, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(icone="tenda", cor="roxo"), headers=como(g1)).json()
    assert (a["icone"], a["cor"]) == ("tenda", "roxo")
    url = f"/brasil/abrigos/{a['id']}"
    assert cli.put(url, json=novo(), headers=como(g1)).json()["icone"] == "tenda"
    so_icone = cli.put(url, json=novo(icone="igreja"), headers=como(g1)).json()
    assert (so_icone["icone"], so_icone["cor"]) == ("igreja", "roxo")
    cli.put(url, json=novo(icone="escola", cor="azul"), headers=como(g1))
    assert (cli.get(url, headers=como(g1)).json()["icone"], cli.get(url, headers=como(g1)).json()["cor"]) == ("escola", "azul")
    assert cli.get(url + "/mapa", headers=como(g1)).json()["abrigos"][0]["cor"] == "azul"
    assert cli.post("/brasil/abrigos", json=novo(icone="castelo", cor="roxo"), headers=como(g1)).status_code == 422
    assert cli.post("/brasil/abrigos", json=novo(icone="casa", cor="url(x)"), headers=como(g1)).status_code == 422


def test_mapa_do_abrigo_nao_vaza_campos_alem_dos_listados(gestores):
    cli, rotas, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    _crise_em(rotas, "perto", -30.03, -51.22, link_fonte="https://exemplo.invalid", people_affected=10)
    d = cli.get(f"/brasil/abrigos/{a['id']}/mapa", headers=como(g1)).json()
    assert set(d["abrigo"]) == {"id", "nome", "lat", "lon"}
    assert d["crises"]
    for c in d["crises"]:
        assert set(c) == set(CAMPOS_CRISE_MAPA)
