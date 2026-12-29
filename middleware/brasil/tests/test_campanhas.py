"""FR-011–FR-014 e FR-016 pela API /brasil."""
import threading

import pytest

from middleware.brasil import ingestao
from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)


def como(uid) -> dict:
    """Cabeçalho de identidade que o encaminhador do frontend manda (ADR 0004)."""
    return identidade(uid)


def ev(id_, lat, lon, sev=3):
    return {"id": id_, "title": id_, "lat": lat, "lon": lon, "severity": sev, "crisis_type": "meteorological", "source": "cemaden"}


def preparar(cli, rotas, n_vol=0):
    ingestao.executar(rotas.CFG, fontes={"cemaden": lambda: [ev("cemaden-sb", -28.75, -55.8, 4), ev("cemaden-poa", -30.03, -51.22)]})
    ong = cli.post("/brasil/dev/usuario/ong").json()["id"]
    vol = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    extras = []
    import sqlite3
    conn = sqlite3.connect(rotas.CFG.db_path)
    for i in range(n_vol):
        cur = conn.execute("INSERT INTO users (email, password_hash, role, name, skills, lat, lon) VALUES (?,?,?,?,?,?,?)",
                           (f"v{i}@t.br", "x", "volunteer", f"V{i}", '["resgate"]', -29.0 - i / 10, -51.0))
        extras.append(cur.lastrowid)
    conn.commit(); conn.close()
    return ong, vol, extras


def campanha(cli, ong, **kw):
    corpo = {"title": "Apoio em São Borja", "crisis_id": "cemaden-sb", "target_volunteers": 10,
             "skills_needed": ["logística"], "urgency": "alta"} | kw
    return cli.post("/brasil/campanhas", json=corpo, headers=como(ong))


# AC-012.1
def test_ac_012_1_ong_cria_campanha_para_crise_br(api):
    cli, rotas = api
    ong, _, _ = preparar(cli, rotas)
    r = campanha(cli, ong)
    assert r.status_code == 200
    c = r.json()
    assert c["status"] == "active" and c["crisis_title"] == "cemaden-sb" and c["target_volunteers"] == 10
    assert [x["id"] for x in cli.get(f"/brasil/campanhas?org_id={ong}", headers=como(ong)).json()] == [c["id"]]


def test_fr012_crise_inexistente_e_voluntario_nao_cria_e_ong_so_edita_a_sua(api):
    cli, rotas = api
    ong, vol, _ = preparar(cli, rotas)
    assert campanha(cli, ong, crisis_id="nao-existe").status_code == 422
    assert campanha(cli, vol).status_code == 403
    cid = campanha(cli, ong).json()["id"]
    assert cli.put(f"/brasil/campanhas/{cid}", json={"title": "X invadido"}, headers=como(vol)).status_code == 403
    r = cli.put(f"/brasil/campanhas/{cid}", json={"status": "closed", "target_volunteers": 5}, headers=como(ong))
    assert r.json()["status"] == "closed" and r.json()["target_volunteers"] == 5


# AC-013.1
def test_ac_013_1_adicionar_voluntario_gera_convite_pendente(api):
    cli, rotas = api
    ong, vol, _ = preparar(cli, rotas)
    cid = campanha(cli, ong).json()["id"]
    disp = cli.get("/brasil/voluntarios/disponiveis", params={"crisis_id": "cemaden-sb"}, headers=como(ong)).json()
    assert vol in [d["id"] for d in disp] and disp[0]["distancia_km"] is not None
    assert cli.post(f"/brasil/campanhas/{cid}/voluntarios", json={"volunteer_id": vol}, headers=como(ong)).json()["ok"]
    [na_campanha] = cli.get(f"/brasil/campanhas/{cid}/voluntarios", headers=como(ong)).json()
    assert na_campanha["volunteer_id"] == vol and na_campanha["status"] == "selected"
    [convite] = cli.get(f"/brasil/voluntario/{vol}/campanhas", headers=como(vol)).json()
    assert convite["status"] == "selected" and convite["org_name"] == "ONG Brasil Solidário"
    assert cli.delete(f"/brasil/campanhas/{cid}/voluntarios/{vol}", headers=como(ong)).json()["ok"]
    assert cli.get(f"/brasil/campanhas/{cid}/voluntarios", headers=como(ong)).json() == []


# AC-011.1
def test_ac_011_1_voluntario_aceita_convite_e_ong_ve(api):
    cli, rotas = api
    ong, vol, extras = preparar(cli, rotas, n_vol=1)
    cid = campanha(cli, ong).json()["id"]
    cli.post(f"/brasil/campanhas/{cid}/voluntarios", json={"volunteer_id": vol}, headers=como(ong))
    [convite] = cli.get(f"/brasil/voluntario/{vol}/campanhas", headers=como(vol)).json()
    assert cli.put(f"/brasil/convites/{convite['cv_id']}", json={"status": "confirmed"}, headers=como(extras[0])).status_code == 403
    assert cli.put(f"/brasil/convites/{convite['cv_id']}", json={"status": "confirmed"}, headers=como(vol)).json()["status"] == "confirmed"
    assert cli.get(f"/brasil/campanhas/{cid}/voluntarios", headers=como(ong)).json()[0]["status"] == "confirmed"
    assert cli.get(f"/brasil/campanhas/{cid}", headers=como(ong)).json()["confirmados"] == 1


# AC-014.1
def test_ac_014_1_painel_da_ong_soma_voluntarios_e_habilidades(api):
    cli, rotas = api
    ong, vol, extras = preparar(cli, rotas, n_vol=7)
    c1 = campanha(cli, ong).json()["id"]
    c2 = campanha(cli, ong, title="Apoio POA", crisis_id="cemaden-poa").json()["id"]
    for v in [vol] + extras[:2]:
        cli.post(f"/brasil/campanhas/{c1}/voluntarios", json={"volunteer_id": v}, headers=como(ong))
    for v in extras[2:7]:
        cli.post(f"/brasil/campanhas/{c2}/voluntarios", json={"volunteer_id": v}, headers=como(ong))
    p = cli.get(f"/brasil/ong/{ong}/painel", headers=como(ong)).json()
    assert p["voluntarios_selecionados"] == 8 and p["campanhas_ativas"] == 2 and p["crises_apoiadas"] == 2
    assert p["habilidades"]["resgate"] == 7 and p["habilidades"]["primeiros socorros"] == 1
    assert sum(d["n"] for d in p["crescimento"][str(c2)]) == 5


# AC-016.1
def test_ac_016_1_ingestao_automatica_roda_uma_vez_em_61_min(api, monkeypatch):
    from middleware.brasil.config import carregar
    monkeypatch.setenv("BRASIL_INGESTAO_AUTO_MIN", "60")
    cfg = carregar()
    relogio = {"t": 0}
    chamadas = []

    def esperar(segundos):  # relógio simulado: o serviço fica de pé por 61 min
        relogio["t"] += segundos
        return relogio["t"] > 61 * 60

    ingestao.laco_automatico(cfg, threading.Event(), executar_fn=lambda c: chamadas.append(relogio["t"]) or {}, esperar=esperar)
    assert chamadas == [3600]


def test_fr016_desligada_nao_cria_thread(api):
    _, rotas = api
    assert rotas.CFG.ingestao_auto_min == 0 and ingestao.iniciar_automatico(rotas.CFG) is None


# AC-017.1 (brasil-app): números do painel são da própria ONG
def test_ac_017_1_painel_conta_voluntarios_da_ong(api):
    cli, rotas = api
    ong, vol, extras = preparar(cli, rotas, n_vol=4)
    c1 = campanha(cli, ong).json()["id"]
    c2 = campanha(cli, ong, title="Apoio POA", crisis_id="cemaden-poa").json()["id"]
    for v in (vol, extras[0]):
        cli.post(f"/brasil/campanhas/{c1}/voluntarios", json={"volunteer_id": v}, headers=como(ong))
    cli.post(f"/brasil/campanhas/{c2}/voluntarios", json={"volunteer_id": extras[1]}, headers=como(ong))
    import sqlite3
    conn = sqlite3.connect(rotas.CFG.db_path)
    conn.execute("UPDATE users SET available=0 WHERE id IN (?, ?)", (vol, extras[0]))
    conn.commit(); conn.close()
    p = cli.get(f"/brasil/ong/{ong}/painel", headers=como(ong)).json()
    # 3 voluntários nas campanhas (extras[2] e [3] existem, disponíveis, mas não são da ONG)
    assert (p["campanhas_ativas"], p["voluntarios"], p["voluntarios_disponiveis"]) == (2, 3, 1)


# ── campanha encerrada, duplo toque e nome só com espaços (O1-2, O1-5, O1-7, O1-10, O1-17, V1-9) ──
def _fila(rotas, uid) -> list[str]:
    import sqlite3
    conn = sqlite3.connect(rotas.CFG.db_path)
    try:
        return [m for (m,) in conn.execute("SELECT mensagem FROM notificacoes_pendentes WHERE user_id=? AND canal='telegram'", (uid,))]
    finally:
        conn.close()


def _convite(cli, vol, cid) -> dict:
    return next(c for c in cli.get(f"/brasil/voluntario/{vol}/campanhas", headers=como(vol)).json() if c["campaign_id"] == cid)


def test_o1_2_convite_de_campanha_encerrada_nao_aceita_e_vem_marcado(api):
    cli, rotas = api
    ong, vol, extras = preparar(cli, rotas, n_vol=1)
    cid = campanha(cli, ong, convidados=[vol, extras[0]]).json()["id"]
    cv_conf = _convite(cli, extras[0], cid)["cv_id"]
    assert cli.put(f"/brasil/convites/{cv_conf}", json={"status": "confirmed"}, headers=como(extras[0])).status_code == 200
    assert _convite(cli, vol, cid)["campanha_status"] == "active"
    antes = len(_fila(rotas, vol))
    assert cli.put(f"/brasil/campanhas/{cid}", json={"status": "closed"}, headers=como(ong)).status_code == 200
    convite = _convite(cli, vol, cid)
    assert convite["status"] == "selected" and convite["campanha_status"] == "closed"
    r = cli.put(f"/brasil/convites/{convite['cv_id']}", json={"status": "confirmed"}, headers=como(vol))
    assert r.status_code == 409 and r.json()["detail"] == "A campanha foi encerrada."
    assert _convite(cli, vol, cid)["status"] == "selected"
    assert cli.get(f"/brasil/campanhas/{cid}", headers=como(ong)).json()["confirmados"] == 1
    # quem estava só convidado não ganha mensagem nova; o confirmado recebe o aviso de encerramento, como antes
    assert len(_fila(rotas, vol)) == antes
    assert sum("encerrou" in m for m in _fila(rotas, extras[0])) == 1


def test_v1_9_quem_aceitou_pode_desistir_enquanto_a_campanha_esta_ativa(api):
    cli, rotas = api
    ong, vol, _ = preparar(cli, rotas)
    cid = campanha(cli, ong, convidados=[vol]).json()["id"]
    cv_id = _convite(cli, vol, cid)["cv_id"]
    cli.put(f"/brasil/convites/{cv_id}", json={"status": "confirmed"}, headers=como(vol))
    assert cli.get(f"/brasil/campanhas/{cid}", headers=como(ong)).json()["confirmados"] == 1
    r = cli.put(f"/brasil/convites/{cv_id}", json={"status": "declined"}, headers=como(vol))
    assert r.status_code == 200 and r.json()["status"] == "declined"
    assert cli.get(f"/brasil/campanhas/{cid}", headers=como(ong)).json()["confirmados"] == 0
    assert cli.get(f"/brasil/campanhas/{cid}/voluntarios", headers=como(ong)).json()[0]["status"] == "declined"
    cli.put(f"/brasil/campanhas/{cid}", json={"status": "closed"}, headers=como(ong))
    assert cli.put(f"/brasil/convites/{cv_id}", json={"status": "confirmed"}, headers=como(vol)).status_code == 409


def test_o1_17_campanha_encerrada_nao_muda_nem_reabre(api):
    cli, rotas = api
    ong, _, _ = preparar(cli, rotas)
    cid = campanha(cli, ong).json()["id"]
    cli.put(f"/brasil/campanhas/{cid}", json={"status": "closed"}, headers=como(ong))
    for corpo in ({"title": "Nome novo"}, {"target_volunteers": 3}, {"status": "active"}):
        r = cli.put(f"/brasil/campanhas/{cid}", json=corpo, headers=como(ong))
        assert r.status_code == 409 and r.json()["detail"] == "A campanha foi encerrada e não pode mais ser editada."
    c = cli.get(f"/brasil/campanhas/{cid}", headers=como(ong)).json()
    assert (c["status"], c["title"], c["target_volunteers"]) == ("closed", "Apoio em São Borja", 10)


def test_o1_5_dois_encerrar_ao_mesmo_tempo_mandam_um_aviso_so(api, monkeypatch):
    from middleware.brasil import notificacoes
    cli, rotas = api
    ong, vol, _ = preparar(cli, rotas)
    cid = campanha(cli, ong, convidados=[vol]).json()["id"]
    cli.put(f"/brasil/convites/{_convite(cli, vol, cid)['cv_id']}", json={"status": "confirmed"}, headers=como(vol))
    dentro, solta = threading.Event(), threading.Event()
    original = notificacoes.avisar_encerramento

    def devagar(*a, **kw):  # o primeiro pedido espera aqui, antes do commit, enquanto o segundo chega
        dentro.set(); solta.wait(5)
        return original(*a, **kw)
    monkeypatch.setattr(notificacoes, "avisar_encerramento", devagar)
    res = []
    t1 = threading.Thread(target=lambda: res.append(cli.put(f"/brasil/campanhas/{cid}", json={"status": "closed"}, headers=como(ong))))
    t1.start(); assert dentro.wait(5)
    t2 = threading.Thread(target=lambda: res.append(cli.put(f"/brasil/campanhas/{cid}", json={"status": "closed"}, headers=como(ong))))
    t2.start(); t2.join(0.5); solta.set(); t1.join(5); t2.join(5)
    assert sorted(r.status_code for r in res) == [200, 409]
    assert sum("encerrou" in m for m in _fila(rotas, vol)) == 1


def test_o1_5_dois_convidar_ao_mesmo_tempo_mandam_um_convite_so(api, monkeypatch):
    from middleware.brasil import notificacoes
    cli, rotas = api
    ong, vol, _ = preparar(cli, rotas)
    cid = campanha(cli, ong).json()["id"]
    dentro, solta = threading.Event(), threading.Event()
    original = notificacoes.convidar

    def devagar(*a, **kw):
        if not dentro.is_set():
            dentro.set(); solta.wait(5)
        return original(*a, **kw)
    monkeypatch.setattr(notificacoes, "convidar", devagar)
    res = []
    corpo = {"volunteer_ids": [vol]}
    t1 = threading.Thread(target=lambda: res.append(cli.post(f"/brasil/campanhas/{cid}/convites", json=corpo, headers=como(ong))))
    t1.start(); assert dentro.wait(5)
    t2 = threading.Thread(target=lambda: res.append(cli.post(f"/brasil/campanhas/{cid}/convites", json=corpo, headers=como(ong))))
    t2.start(); t2.join(0.5); solta.set(); t1.join(5); t2.join(5)
    assert sorted(r.json()["convidados"] for r in res) == [0, 1]
    assert sum("convidou você" in m for m in _fila(rotas, vol)) == 1
    # em sequência também: o segundo pedido não repete o convite
    assert cli.post(f"/brasil/campanhas/{cid}/convites", json=corpo, headers=como(ong)).json()["convidados"] == 0
    assert sum("convidou você" in m for m in _fila(rotas, vol)) == 1


@pytest.mark.parametrize("rota", ["convites", "voluntarios"])
def test_o1_5_convidar_enquanto_encerra_nao_convida_na_campanha_encerrada(api, monkeypatch, rota):
    from middleware.brasil import notificacoes
    cli, rotas = api
    ong, vol, _ = preparar(cli, rotas)
    cid = campanha(cli, ong).json()["id"]
    dentro, solta = threading.Event(), threading.Event()
    original = notificacoes.avisar_encerramento

    def devagar(*a, **kw):  # o Encerrar espera aqui, antes do commit, enquanto o convite chega
        dentro.set(); solta.wait(5)
        return original(*a, **kw)
    monkeypatch.setattr(notificacoes, "avisar_encerramento", devagar)
    corpo = {"volunteer_ids": [vol]} if rota == "convites" else {"volunteer_id": vol}
    res = {}
    t1 = threading.Thread(target=lambda: res.update(fim=cli.put(f"/brasil/campanhas/{cid}", json={"status": "closed"}, headers=como(ong))))
    t1.start(); assert dentro.wait(5)
    t2 = threading.Thread(target=lambda: res.update(conv=cli.post(f"/brasil/campanhas/{cid}/{rota}", json=corpo, headers=como(ong))))
    t2.start(); t2.join(0.5); solta.set(); t1.join(5); t2.join(5)
    assert res["fim"].status_code == 200 and res["conv"].status_code == 409
    assert cli.get(f"/brasil/campanhas/{cid}/voluntarios", headers=como(ong)).json() == []
    assert not any("convidou você" in m for m in _fila(rotas, vol))


@pytest.mark.parametrize("titulo", ["   ab ", "     ", "\t\t\t", "  a  "])
def test_o1_7_nome_so_com_espacos_ou_curto_e_recusado(api, titulo):
    cli, rotas = api
    ong, _, _ = preparar(cli, rotas)
    assert campanha(cli, ong, title=titulo).status_code == 422
    assert cli.get("/brasil/campanhas", headers=como(ong)).json() == []
    cid = campanha(cli, ong).json()["id"]
    assert cli.put(f"/brasil/campanhas/{cid}", json={"title": titulo}, headers=como(ong)).status_code == 422
    assert cli.get(f"/brasil/campanhas/{cid}", headers=como(ong)).json()["title"] == "Apoio em São Borja"


def test_o1_7_nome_perde_os_espacos_das_pontas_e_repetidos(api):
    cli, rotas = api
    ong, _, _ = preparar(cli, rotas)
    cid = campanha(cli, ong, title="  Apoio   em  POA ").json()["id"]
    assert cli.get(f"/brasil/campanhas/{cid}", headers=como(ong)).json()["title"] == "Apoio em POA"
    assert cli.put(f"/brasil/campanhas/{cid}", json={"title": " Novo  nome "}, headers=como(ong)).json()["title"] == "Novo nome"


def test_o1_10_painel_diz_se_a_ong_tem_local(api):
    import sqlite3
    cli, rotas = api
    ong, _, _ = preparar(cli, rotas)
    conn = sqlite3.connect(rotas.CFG.db_path)
    conn.execute("UPDATE users SET lat=0, lon=0 WHERE id=?", (ong,)); conn.commit()
    assert cli.get(f"/brasil/ong/{ong}/painel", headers=como(ong)).json()["tem_local"] is False
    conn.execute("UPDATE users SET lat=-23.55, lon=-46.63 WHERE id=?", (ong,)); conn.commit(); conn.close()
    assert cli.get(f"/brasil/ong/{ong}/painel", headers=como(ong)).json()["tem_local"] is True
