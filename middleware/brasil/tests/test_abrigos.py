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


def test_cadastro_cria_so_gestor_de_abrigo_e_email_repetido_409(api):
    cli, rotas = api
    r = cli.post("/brasil/cadastro", json={"name": "Maria Fictícia", "email": " Maria@Teste.Brasil ", "phone": "51 99999-0000",
                                           "senha": "senha-forte-1", "role": "admin"})
    assert r.status_code == 200
    u = r.json()
    assert u["role"] == "gestor_abrigo" and u["email"] == "maria@teste.brasil" and u["phone"] == "51 99999-0000"
    assert "password_hash" not in u and u["link_code"] is None
    conn = db.conectar(rotas.CFG)
    assert conn.execute("SELECT password_hash FROM users WHERE id=?", (u["id"],)).fetchone()[0] == rotas._hash("senha-forte-1")
    conn.close()
    assert cli.post("/brasil/login", json={"email": "maria@teste.brasil", "senha": "senha-forte-1"}).json()["id"] == u["id"]
    dup = cli.post("/brasil/cadastro", json={"name": "Outra", "email": "MARIA@teste.brasil", "senha": "outra-senha-2"})
    assert dup.status_code == 409
    # já pode criar abrigo
    assert cli.post("/brasil/abrigos", json=novo(), headers=como(u["id"])).status_code == 200


@pytest.mark.parametrize("corpo", [
    {"name": "Maria", "email": "m@teste.brasil", "senha": "curta"},
    {"name": "Maria", "email": "sem-arroba", "senha": "senha-forte-1"},
    {"name": "", "email": "m@teste.brasil", "senha": "senha-forte-1"},
])
def test_cadastro_invalido_422(api, corpo):
    cli, _ = api
    assert cli.post("/brasil/cadastro", json=corpo).status_code == 422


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


def test_mapa_do_abrigo_traz_so_o_proprio_abrigo_nunca_outro(gestores):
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
    assert set(d) == {"abrigo", "limites", "crises", "municipios", "estados"}
    assert d["abrigo"] == {"id": meu["id"], "nome": "Abrigo Atual Fictício", "lat": POA["lat"], "lon": POA["lon"]}
    assert [c["id"] for c in d["crises"]] == ["perto"]
    for c in d["crises"]:
        assert set(c) == {"id", "title", "lat", "lon", "severity", "crisis_type", "source", "verificacao"}
    for outro in (outro_meu, alheio):
        assert outro["nome"] not in r.text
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


def test_mapa_do_abrigo_nao_vaza_campos_alem_dos_listados(gestores):
    cli, rotas, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    _crise_em(rotas, "perto", -30.03, -51.22, link_fonte="https://exemplo.invalid", people_affected=10)
    d = cli.get(f"/brasil/abrigos/{a['id']}/mapa", headers=como(g1)).json()
    assert set(d["abrigo"]) == {"id", "nome", "lat", "lon"}
    assert d["crises"]
    for c in d["crises"]:
        assert set(c) == set(CAMPOS_CRISE_MAPA)


# ── cidades do litoral cortadas pela malha mínima (G1-1) ───────────────
COSTA = [
    pytest.param(-32.035, -52.099, 4315602, id="Rio Grande"),
    pytest.param(-23.006, -44.318, 3300100, id="Angra dos Reis"),
    pytest.param(-23.778, -45.358, 3520400, id="Ilhabela"),
]
SEM_MUNICIPIO = {"detail": "Não achamos o município deste ponto. Confira o local."}


@pytest.mark.parametrize("lat,lon,ibge", COSTA)
def test_centro_de_cidade_costeira_acha_o_municipio_e_cria_o_abrigo(gestores, lat, lon, ibge):
    cli, _, g1, _ = gestores
    r = cli.get("/brasil/abrigos/municipio", params={"lat": lat, "lon": lon}, headers=como(g1))
    assert r.status_code == 200, r.text
    assert r.json()["municipio_ibge"] == ibge
    a = cli.post("/brasil/abrigos", json=novo(lat=lat, lon=lon), headers=como(g1))
    assert a.status_code == 200, a.text
    assert a.json()["municipio_ibge"] == ibge


def test_ponto_no_mar_longe_da_costa_422_com_a_mensagem_do_local(gestores):
    cli, _, g1, _ = gestores
    mar = {"lat": -32.4, "lon": -51.6}  # ~50 km da costa de Rio Grande
    r = cli.get("/brasil/abrigos/municipio", params=mar, headers=como(g1))
    assert (r.status_code, r.json()) == (422, SEM_MUNICIPIO)
    r = cli.post("/brasil/abrigos", json=novo(**mar), headers=como(g1))
    assert (r.status_code, r.json()) == (422, SEM_MUNICIPIO)


# ── nome só de espaços (R6-4) ──────────────────────────────────────────
NOME_CURTO = {"detail": "Informe o nome do abrigo (2 letras ou mais)."}


@pytest.mark.parametrize("nome", ["   ", "\t\t", " a"])
def test_nome_so_de_espacos_ou_de_uma_letra_422_ao_criar_e_ao_editar(gestores, nome):
    cli, _, g1, _ = gestores
    r = cli.post("/brasil/abrigos", json=novo(nome=nome), headers=como(g1))
    assert (r.status_code, r.json()) == (422, NOME_CURTO)
    assert cli.get("/brasil/abrigos", headers=como(g1)).json() == []
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    r = cli.put(f"/brasil/abrigos/{a['id']}", json=novo(nome=nome), headers=como(g1))
    assert (r.status_code, r.json()) == (422, NOME_CURTO)
    assert cli.get(f"/brasil/abrigos/{a['id']}", headers=como(g1)).json()["nome"] == "Abrigo Ginásio Fictício"


def test_nome_grava_com_os_espacos_juntos(gestores):
    cli, _, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(nome="  Ginásio   Fictício\t"), headers=como(g1)).json()
    assert a["nome"] == "Ginásio Fictício"
    e = cli.put(f"/brasil/abrigos/{a['id']}", json=novo(nome=" Escola  Fictícia "), headers=como(g1)).json()
    assert e["nome"] == "Escola Fictícia"


# ── edição com dados velhos (G1-2) ─────────────────────────────────────
MUDOU = {"detail": "Este abrigo mudou em outra tela. Recarregue para ver o que mudou."}


def visto(a: dict) -> dict:
    """O `antes` que a tela de edição manda: o abrigo como ela o carregou (abrigo.js)."""
    return {**{k: a[k] for k in ("nome", "endereco", "lat", "lon", "capacidade", "tipo", "ativo", "sensivel")},
            "crises": sorted(c["id"] for c in a["crises"])}


def test_edicao_com_dados_velhos_da_409_e_nao_desmarca_sensivel(gestores):
    cli, _, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    tela_a = visto(a)
    # a tela B marca Sensível
    b = cli.put(f"/brasil/abrigos/{a['id']}", json=novo(sensivel=True, antes=visto(a)), headers=como(g1))
    assert b.status_code == 200, b.text
    # a tela A, aberta antes, só muda a capacidade
    r = cli.put(f"/brasil/abrigos/{a['id']}", json=novo(capacidade=65, antes=tela_a), headers=como(g1))
    assert (r.status_code, r.json()) == (409, MUDOU)
    agora = cli.get(f"/brasil/abrigos/{a['id']}", headers=como(g1)).json()
    assert (agora["sensivel"], agora["capacidade"]) == (True, 120)
    # com o antes atual, grava
    r = cli.put(f"/brasil/abrigos/{a['id']}", json=novo(capacidade=65, sensivel=True, antes=visto(agora)), headers=como(g1))
    assert r.status_code == 200, r.text
    assert (r.json()["sensivel"], r.json()["capacidade"]) == (True, 65)
    # sem antes (tela antiga), como hoje
    assert cli.put(f"/brasil/abrigos/{a['id']}", json=novo(capacidade=70, sensivel=True), headers=como(g1)).status_code == 200


def test_edicao_com_dados_velhos_nao_religa_o_ativo(gestores):
    cli, _, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    tela_a = visto(a)
    assert cli.put(f"/brasil/abrigos/{a['id']}", json=novo(ativo=False), headers=como(g1)).status_code == 200
    r = cli.put(f"/brasil/abrigos/{a['id']}", json=novo(capacidade=65, antes=tela_a), headers=como(g1))
    assert r.status_code == 409
    assert cli.get(f"/brasil/abrigos/{a['id']}", headers=como(g1)).json()["ativo"] is False


def test_edicao_com_dados_velhos_nao_desfaz_a_crise_ligada_em_outra_tela(gestores):
    cli, rotas, g1, _ = gestores
    crise(rotas)
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    tela_a = visto(a)
    b = cli.put(f"/brasil/abrigos/{a['id']}", json=novo(crises=["cemaden-poa"], antes=visto(a)), headers=como(g1))
    assert b.status_code == 200, b.text
    r = cli.put(f"/brasil/abrigos/{a['id']}", json=novo(capacidade=65, crises=[], antes=tela_a), headers=como(g1))
    assert (r.status_code, r.json()) == (409, MUDOU)
    agora = cli.get(f"/brasil/abrigos/{a['id']}", headers=como(g1)).json()
    assert [c["id"] for c in agora["crises"]] == ["cemaden-poa"] and agora["capacidade"] == 120


def test_antes_com_ativo_e_sensivel_em_numero_bate_com_os_booleanos_do_banco(gestores):
    cli, _, g1, _ = gestores
    a = cli.post("/brasil/abrigos", json=novo(), headers=como(g1)).json()
    antes = {**visto(a), "ativo": 1, "sensivel": 0, "lat": a["lat"] + 1e-12, "nome": f" {a['nome']} "}
    r = cli.put(f"/brasil/abrigos/{a['id']}", json=novo(capacidade=65, antes=antes), headers=como(g1))
    assert r.status_code == 200, r.text
    assert r.json()["capacidade"] == 65
