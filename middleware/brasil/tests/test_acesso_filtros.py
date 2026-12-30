"""brasil-app: filtros de /brasil/crises (FR-022, FR-009) e identidade encaminhada (FR-024)."""
from middleware.brasil import ingestao
from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)

FLORIANOPOLIS, TORRES, PORTO_ALEGRE = 4205407, 4321501, 4314902


def como(uid) -> dict:
    """Cabeçalho de identidade que o encaminhador do frontend manda (ADR 0004)."""
    return identidade(uid)


def semear(rotas):
    ingestao.executar(rotas.CFG, fontes={
        "inmet": lambda: [{"id": "inmet-aviso", "title": "Chuvas intensas", "lat": -27.59, "lon": -48.55, "severity": 3,
                           "crisis_type": "meteorological", "source": "inmet",
                           "municipios_afetados": [FLORIANOPOLIS, TORRES]}],
        "inpe": lambda: [{"id": "inpe-poa", "title": "Focos em Porto Alegre", "lat": -30.03, "lon": -51.22,
                          "severity": 2, "crisis_type": "wildfire", "source": "inpe"}],
    })


# AC-022.1 (brasil-app) e AC-009.1: UF pela área, não pelo centro
def test_ac_022_1_filtros_da_api_com_uf_pela_area(api):
    cli, rotas = api
    semear(rotas)
    assert [c["id"] for c in cli.get("/brasil/crises", params={"uf": "RS", "sev_min": 3}).json()] == ["inmet-aviso"]
    assert {c["id"] for c in cli.get("/brasil/crises", params={"uf": "RS"}).json()} == {"inmet-aviso", "inpe-poa"}
    assert [c["id"] for c in cli.get("/brasil/crises", params={"uf": "SC"}).json()] == ["inmet-aviso"]
    assert [c["id"] for c in cli.get("/brasil/crises", params={"tipo": "wildfire"}).json()] == ["inpe-poa"]
    assert [c["id"] for c in cli.get("/brasil/crises", params={"q": "porto alegre"}).json()] == ["inpe-poa"]
    assert len(cli.get("/brasil/crises", params={"limite": 1}).json()) == 1


def test_associados_separados_em_voluntarios_e_ongs(api):
    cli, rotas = api
    semear(rotas)
    vol = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    ong = cli.post("/brasil/dev/usuario/ong").json()["id"]
    cli.post("/brasil/crises/inpe-poa/inscrever", headers=como(vol))
    r = cli.post("/brasil/crises/inpe-poa/inscrever", headers=como(ong)).json()
    assert (r["inscritos"], r["voluntarios"], r["ongs"]) == (2, 1, 0)  # conta como ONG quem tem campanha ativa aqui

    def ongs():
        [c] = [x for x in cli.get("/brasil/crises").json() if x["id"] == "inpe-poa"]
        assert c["voluntarios"] == 1
        return c["ongs"]
    campanhas = [cli.post("/brasil/campanhas", json={"title": t, "crisis_id": "inpe-poa", "target_volunteers": 2},
                          headers=como(ong)).json()["id"] for t in ("Apoio A", "Apoio B")]
    assert ongs() == 1  # duas campanhas, uma ONG
    assert cli.post("/brasil/crises/inpe-poa/inscrever", headers=como(vol)).json()["ongs"] == 1
    for cid in campanhas:
        assert cli.put(f"/brasil/campanhas/{cid}", json={"status": "closed"}, headers=como(ong)).status_code == 200
    assert ongs() == 0  # encerrada não conta


def test_crise_com_barra_no_id_aceita_todas_as_acoes(api):
    """A Defesa Civil junta município e UF ("canoas/rs"): 18 das 30 crises de 30/12/2026 davam 404 em tudo."""
    cli, rotas = api
    ingestao.executar(rotas.CFG, fontes={"defesacivil": lambda: [
        {"id": "defesacivil-canoas/rs-inundação", "title": "Inundação em Canoas", "lat": -29.92, "lon": -51.18, "severity": 4,
         "crisis_type": "hydrological", "source": "defesacivil"}]})
    quem = {p: como(cli.post(f"/brasil/dev/usuario/{p}").json()["id"]) for p in ("voluntario", "ong", "admin")}
    url = "/brasil/crises/defesacivil-canoas%2Frs-inunda%C3%A7%C3%A3o"
    assert cli.post(f"{url}/inscrever", headers=quem["voluntario"]).json()["voluntarios"] == 1
    assert cli.post(f"{url}/cancelar", headers=quem["voluntario"]).json()["voluntarios"] == 0
    assert cli.get(f"{url}/plano", headers=quem["ong"]).status_code == 200
    assert cli.get(f"{url}/matching", headers=quem["ong"]).status_code == 200
    assert cli.put(f"{url}/verificacao", json={"acao": "confirmar"}, headers=quem["admin"]).status_code == 200


# AC-024.1
def test_ac_024_1_papel_vem_do_banco_nao_do_corpo(api):
    cli, rotas = api
    semear(rotas)
    vol = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    url = "/brasil/crises/inpe-poa/verificacao"
    assert cli.put(url, json={"acao": "confirmar", "user_id": admin}, headers=como(vol)).status_code == 403
    assert cli.put(url, json={"acao": "confirmar"}).status_code == 401
    assert cli.put(url, json={"acao": "confirmar"}, headers=como(99999)).status_code == 401
    assert cli.get(f"/brasil/usuarios/{admin}", headers=como(vol)).status_code == 403
    assert cli.get("/brasil/distribuicao", headers=como(vol)).status_code == 403
    assert cli.post("/brasil/ingestao", headers=como(vol)).status_code == 403


def test_link_da_fonte_so_http(api):
    _, rotas = api
    from middleware.brasil import noticias
    assert not noticias.dominio_permitido("javascript://g1.globo.com/%0aalert(1)", ["g1.globo.com"])
    assert noticias.dominio_permitido("https://g1.globo.com/rs/noticia", ["g1.globo.com"])
    ingestao.executar(rotas.CFG, fontes={"inmet": lambda: [{"id": "x1", "title": "t", "lat": -30.03, "lon": -51.22,
        "severity": 2, "source": "inmet", "link_fonte": "javascript:alert(1)"}]})
    [c] = [c for c in ingestao.crises_ativas(rotas.CFG) if c["id"] == "x1"]
    assert c["link_fonte"] is None
