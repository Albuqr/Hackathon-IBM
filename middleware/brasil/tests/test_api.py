"""FR-002, FR-003, FR-005, FR-009, FR-010, FR-015, FR-020–FR-023 pela API /brasil."""
import hashlib
from datetime import datetime, timedelta, timezone

import pytest


from middleware.brasil import ingestao
from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)


def como(uid) -> dict:
    """Cabeçalho de identidade que o encaminhador do frontend manda (ADR 0004)."""
    return identidade(uid)

AGORA = datetime(2026, 10, 16, 12, tzinfo=timezone.utc)


def ev(id_, lat, lon, sev=3, fonte="cemaden", **kw):
    return {"id": id_, "title": id_, "lat": lat, "lon": lon, "severity": sev, "crisis_type": "meteorological",
            "source": fonte, **kw}


# AC-002.1
def test_ac_002_1_saude(api):
    cli, _ = api
    r = cli.get("/brasil/saude")
    assert r.status_code == 200 and r.json()["orquestrador"] == "local"


# AC-005.1
def test_ac_005_1_dev_login_cria_os_3_perfis(api):
    cli, _ = api
    papeis = {p: cli.post(f"/brasil/dev/usuario/{p}").json()["role"] for p in ("voluntario", "ong", "admin")}
    assert papeis == {"voluntario": "volunteer", "ong": "org", "admin": "admin"}
    # idempotente
    assert cli.post("/brasil/dev/usuario/ong").json()["id"] == cli.post("/brasil/dev/usuario/ong").json()["id"]


def test_dev_login_cria_dois_gestores_de_abrigo_distintos(api):
    cli, _ = api
    g1, g2 = (cli.post(f"/brasil/dev/usuario/{p}").json() for p in ("gestor", "gestor2"))
    assert g1["role"] == g2["role"] == "gestor_abrigo" and g1["id"] != g2["id"]
    assert g1["link_code"] is None  # código do Telegram é só de voluntário


# AC-005.2
def test_ac_005_2_dev_login_desligado_responde_404(api, monkeypatch):
    import importlib
    monkeypatch.delenv("BRASIL_DEV_LOGIN")
    cli, rotas = api
    importlib.reload(rotas)
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(rotas.router)
    assert TestClient(app).post("/brasil/dev/usuario/admin").status_code == 404


def test_rotas_de_teste_nao_existem_fora_do_modo_dev_mesmo_com_dev_login(api, monkeypatch):
    import importlib
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    monkeypatch.setenv("BRASIL_DEV_LOGIN", "1")
    monkeypatch.delenv("CRISIS_MODO_DEV")
    monkeypatch.setenv("BRASIL_IDENTIDADE_KEY", "i" * 40)  # fora do modo dev, a identidade só se assina com a chave
    cli, rotas = api
    def montar():
        importlib.reload(rotas)  # a API sobe normalmente
        app = FastAPI()
        app.include_router(rotas.router)
        return app

    app = montar()
    assert not [p for p in app.openapi()["paths"] if "/dev/" in p]  # nem registradas
    prod = TestClient(app)
    assert prod.post("/brasil/dev/usuario/admin").status_code == 404
    assert prod.post("/brasil/dev/abrigos/1/verificar", headers=como(1)).status_code == 404
    assert prod.get("/brasil/saude").status_code == 200
    monkeypatch.setenv("CRISIS_MODO_DEV", "1")
    dev = {"/brasil/dev/usuario/{perfil}", "/brasil/dev/abrigos/{abrigo_id}/verificar"}
    assert dev <= set(montar().openapi()["paths"])


# AC-003.1
def test_ac_003_1_banco_do_crisis_nao_muda(api, ambiente):
    cli, rotas = api
    crisis = ambiente / "crisis.db"
    antes = hashlib.sha256(crisis.read_bytes()).hexdigest()
    uid = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    ingestao.executar(rotas.CFG, fontes={"cemaden": lambda: [ev("cemaden-1", -30.03, -51.22)]}, agora=AGORA)
    cli.post("/brasil/crises/cemaden-1/inscrever", headers=como(uid))
    cli.put(f"/brasil/usuarios/{uid}", json={"radius_km": 100}, headers=como(uid))
    assert hashlib.sha256(crisis.read_bytes()).hexdigest() == antes
    assert (ambiente / "brasil.db").exists()


# AC-020.1, AC-021.1
def test_ac_020_1_e_ac_021_1_filtra_fora_do_brasil_e_atribui_municipio(api):
    _, rotas = api
    fontes = {"usgs": lambda: [
        {"id": "chile", "title": "Sismo Chile", "lat": -33.45, "lon": -70.66, "severity": 3, "source": "usgs"},
        {"id": "acre", "title": "Sismo Acre", "lat": -8.5, "lon": -71.5, "severity": 2, "source": "usgs"},
    ], "eonet": lambda: [{"id": "df", "title": "Fogo DF", "lat": -15.79, "lon": -47.88, "severity": 2, "source": "eonet"}]}
    rel = ingestao.executar(rotas.CFG, fontes=fontes, agora=AGORA)
    ativas = {c["id"]: c for c in ingestao.crises_ativas(rotas.CFG, AGORA)}
    assert set(ativas) == {"br-acre", "br-df"} and rel["fontes"]["usgs"]["eventos"] == 1
    assert ativas["br-df"]["municipio_ibge"] == 5300108 and ativas["br-df"]["uf"] == "DF"


# AC-022.1
def test_ac_022_1_queimada_sem_foco_ha_49h_sai_do_mapa(api):
    _, rotas = api
    velho = (AGORA - timedelta(hours=49)).isoformat()
    novo = (AGORA - timedelta(hours=2)).isoformat()
    fontes = {"inpe": lambda: [ev("inpe-1500602", -3.2, -52.2, fonte="inpe", municipio_ibge=1500602, visto_em=velho),
                               ev("inpe-5300108", -15.79, -47.88, fonte="inpe", municipio_ibge=5300108, visto_em=novo)]}
    ingestao.executar(rotas.CFG, fontes=fontes, agora=AGORA)
    assert [c["id"] for c in ingestao.crises_ativas(rotas.CFG, AGORA)] == ["inpe-5300108"]


def test_fr022_cemaden_sai_quando_some_da_fonte_e_inmet_no_fim_da_validade(api):
    _, rotas = api
    ingestao.executar(rotas.CFG, fontes={"cemaden": lambda: [ev("cemaden-1", -30.03, -51.22), ev("cemaden-2", -29.7, -53.8)]}, agora=AGORA)
    ingestao.executar(rotas.CFG, fontes={"cemaden": lambda: [ev("cemaden-2", -29.7, -53.8)]}, agora=AGORA + timedelta(minutes=5))
    ids = [c["id"] for c in ingestao.crises_ativas(rotas.CFG, AGORA + timedelta(minutes=6))]
    assert ids == ["cemaden-2"]
    ingestao.executar(rotas.CFG, fontes={"inmet": lambda: [ev("inmet-9", -21, -49, fonte="inmet", expira_em="2026-10-16T10:00:00-03:00")]}, agora=AGORA)
    ativas = lambda t: [c["id"] for c in ingestao.crises_ativas(rotas.CFG, t) if c["source"] == "inmet"]
    assert ativas(AGORA) == ["inmet-9"] and ativas(AGORA + timedelta(hours=2)) == []


# AC-023.1
def test_ac_023_1_fonte_com_falha_nao_derruba_as_outras(api):
    _, rotas = api
    ingestao.executar(rotas.CFG, fontes={"cemaden": lambda: [ev("cemaden-1", -30.03, -51.22)]}, agora=AGORA)

    def quebra():
        raise ConnectionError("CEMADEN fora do ar")

    rel = ingestao.executar(rotas.CFG, fontes={
        "cemaden": quebra,
        "inpe": lambda: [ev("inpe-5300108", -15.79, -47.88, fonte="inpe", municipio_ibge=5300108, visto_em=AGORA.isoformat())],
    }, agora=AGORA + timedelta(minutes=10))
    assert rel["fontes"]["cemaden"]["ok"] is False and rel["fontes"]["inpe"]["ok"] is True
    ids = {c["id"] for c in ingestao.crises_ativas(rotas.CFG, AGORA + timedelta(minutes=11))}
    assert ids == {"cemaden-1", "inpe-5300108"}  # CEMADEN mantém a última coleta boa
    st = {s["fonte"]: s for s in ingestao.status(rotas.CFG)}
    assert st["cemaden"]["ok"] == 0 and "fora do ar" in st["cemaden"]["erro"] and st["cemaden"]["ultimo_ok_em"]


# AC-015.1
def test_ac_015_1_status_por_fonte_pela_api(api):
    cli, rotas = api
    ingestao.executar(rotas.CFG, fontes={"cemaden": lambda: [ev("cemaden-1", -30.03, -51.22)]}, agora=AGORA)
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    [s] = cli.get("/brasil/ingestao/status", headers=como(admin)).json()
    assert s["fonte"] == "cemaden" and s["ok"] == 1 and s["eventos"] == 1 and s["tentativa_em"]


def test_status_da_coleta_so_para_o_admin(api):
    cli, _ = api
    assert cli.get("/brasil/ingestao/status").status_code == 401
    for perfil in ("voluntario", "ong", "gestor"):
        uid = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
        assert cli.get("/brasil/ingestao/status", headers=como(uid)).status_code == 403, perfil
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    assert cli.get("/brasil/ingestao/status", headers=como(admin)).status_code == 200


# AC-009.1
def test_ac_009_1_inscrever_e_cancelar(api):
    cli, rotas = api
    uid = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    ingestao.executar(rotas.CFG, fontes={"cemaden": lambda: [ev("cemaden-1", -30.03, -51.22)]})
    assert cli.post("/brasil/crises/cemaden-1/inscrever", headers=como(uid)).json()["inscritos"] == 1
    assert [i["id"] for i in cli.get(f"/brasil/usuarios/{uid}/inscricoes", headers=como(uid)).json()] == ["cemaden-1"]
    assert cli.post("/brasil/crises/cemaden-1/cancelar", headers=como(uid)).json()["inscritos"] == 0
    assert cli.get(f"/brasil/usuarios/{uid}/inscricoes", headers=como(uid)).json() == []


def _admin_descarta(cli, crise_id):
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    r = cli.put(f"/brasil/crises/{crise_id}/verificacao", json={"acao": "descartar"}, headers=como(admin))
    assert r.status_code == 200 and r.json()["verificacao"] == "descartada"


def test_m1_7_inscricao_em_crise_que_saiu_do_mapa_e_recusada(api):
    """M1-7: o popup aberto há tempo não inscreve numa notícia descartada nem numa crise vencida (409); a ativa e o
    id que não existe continuam como antes. A inscrição feita antes do descarte some do perfil, e o cancelamento vale."""
    from middleware.brasil import db
    cli, rotas = api
    uid = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    ong = cli.post("/brasil/dev/usuario/ong").json()["id"]
    ingestao.executar(rotas.CFG, fontes={"noticias": lambda: [
        ev("not-1", -30.03, -51.22, fonte="noticias", verificacao="nao_verificada"),
        ev("not-2", -30.03, -51.22, fonte="noticias", verificacao="nao_verificada"),
    ], "cemaden": lambda: [ev("cemaden-1", -30.03, -51.22), ev("cemaden-velha", -29.7, -53.8)]})
    conn = db.conectar(rotas.CFG)
    conn.execute("UPDATE crises SET expira_em=? WHERE id='cemaden-velha'",
                 ((datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds"),))
    conn.commit()
    conn.close()

    assert cli.post("/brasil/crises/not-2/inscrever", headers=como(uid)).status_code == 200  # antes do descarte
    _admin_descarta(cli, "not-1")
    _admin_descarta(cli, "not-2")
    for crise in ("not-1", "cemaden-velha"):
        for quem in (uid, ong):  # Inscrever-se da voluntária e Apoiar crise da ONG
            r = cli.post(f"/brasil/crises/{crise}/inscrever", headers=como(quem))
            assert r.status_code == 409 and r.json()["detail"] == "Esta crise não está mais ativa.", (crise, quem)
    assert cli.post("/brasil/crises/cemaden-1/inscrever", headers=como(uid)).status_code == 200
    assert cli.post("/brasil/crises/nao-existe/inscrever", headers=como(uid)).status_code == 404
    assert [i["id"] for i in cli.get(f"/brasil/usuarios/{uid}/inscricoes", headers=como(uid)).json()] == ["cemaden-1"]
    assert cli.post("/brasil/crises/not-2/cancelar", headers=como(uid)).status_code == 200


def test_v1_3_inscricoes_trazem_a_verificacao(api):
    """V1-3: a notícia não verificada mantém o selo depois da inscrição (o Começar usa o objeto das inscrições)."""
    cli, rotas = api
    uid = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    ingestao.executar(rotas.CFG, fontes={"noticias": lambda: [
        ev("not-1", -30.03, -51.22, fonte="noticias", verificacao="nao_verificada")]})
    assert cli.post("/brasil/crises/not-1/inscrever", headers=como(uid)).status_code == 200
    [i] = cli.get(f"/brasil/usuarios/{uid}/inscricoes", headers=como(uid)).json()
    assert i["verificacao"] == "nao_verificada" and i["source"] == "noticias"


def test_fr009_admin_nao_se_inscreve(api):
    cli, rotas = api
    uid = cli.post("/brasil/dev/usuario/admin").json()["id"]
    ingestao.executar(rotas.CFG, fontes={"cemaden": lambda: [ev("cemaden-1", -30.03, -51.22)]})
    assert cli.post("/brasil/crises/cemaden-1/inscrever", headers=como(uid)).status_code == 403


# AC-010.1
def test_ac_010_1_localizacao_fora_do_brasil_e_recusada(api):
    cli, _ = api
    uid = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    r = cli.put(f"/brasil/usuarios/{uid}", json={"lat": -34.6, "lon": -58.38}, headers=como(uid))
    assert r.status_code == 422 and r.json()["detail"] == "Não achamos o município deste ponto. Confira o local."
    assert cli.get(f"/brasil/usuarios/{uid}", headers=como(uid)).json()["lat"] == pytest.approx(-30.0346)


def test_fr010_perfil_salva_habilidades_e_local_no_brasil(api):
    cli, _ = api
    uid = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    u = cli.put(f"/brasil/usuarios/{uid}", json={"lat": -3.73, "lon": -38.52, "skills": ["resgate", " "], "radius_km": 50}, headers=como(uid)).json()
    assert u["skills"] == ["resgate"] and u["radius_km"] == 50 and u["link_code"]


def test_v1_6_perfil_confere_nome_e_telefone(api):
    """V1-6: nome de 2 a 200 letras (espaços a mais saem) e telefone até 40 caracteres, só números, espaços e + ( ) - ."""
    cli, _ = api
    uid = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    put = lambda corpo: cli.put(f"/brasil/usuarios/{uid}", json=corpo, headers=como(uid))
    for nome in ("", "   ", "a", "x" * 201):
        r = put({"name": nome})
        assert r.status_code == 422 and r.json()["detail"] == "Informe seu nome (2 a 200 letras).", nome
    for tel in ("abc", "9" * 41):
        r = put({"phone": tel})
        assert r.status_code == 422 and r.json()["detail"].startswith("Telefone: use até 40 caracteres"), tel
    assert cli.get(f"/brasil/usuarios/{uid}", headers=como(uid)).json()["name"] == "Voluntária de Teste"
    assert put({"name": "  Maria   da  Silva ", "phone": "+55 51 99999-0000"}).json()["name"] == "Maria da Silva"
    u = put({"phone": ""}).json()
    assert u["phone"] == "" and u["name"] == "Maria da Silva"


def test_v1_19_habilidades_sem_repetir_pela_mesma_chave(api):
    """V1-19: 'logística', 'Logística' e ' logistica ' são a mesma habilidade; fica a primeira grafia."""
    cli, _ = api
    uid = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    u = cli.put(f"/brasil/usuarios/{uid}", json={"skills": ["logística", "Logística", " logistica ", "resgate"]},
                headers=como(uid)).json()
    assert u["skills"] == ["logística", "resgate"]


def test_v1_7_perfil_traz_o_municipio_do_ponto(api):
    """V1-7: GET e PUT do perfil trazem o município e a UF do ponto salvo, para a tela mostrar."""
    cli, _ = api
    uid = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    u = cli.get(f"/brasil/usuarios/{uid}", headers=como(uid)).json()
    assert (u["municipio"], u["uf"]) == ("Porto Alegre", "RS")
    u = cli.put(f"/brasil/usuarios/{uid}", json={"lat": -30.03, "lon": -51.22}, headers=como(uid)).json()
    assert (u["municipio"], u["uf"]) == ("Porto Alegre", "RS")
    u = cli.put(f"/brasil/usuarios/{uid}", json={"lat": -3.73, "lon": -38.52}, headers=como(uid)).json()
    assert (u["municipio"], u["uf"]) == ("Fortaleza", "CE")
