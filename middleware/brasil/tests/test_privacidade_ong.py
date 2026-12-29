"""O1-1: a ONG recebe da busca e da equipe só o que a tela mostra (sem contato nem o ponto de casa da voluntária)."""
import sqlite3

from token_api import identidade

from .test_campanhas import campanha, preparar

PESSOAIS = {"email", "phone", "telegram_id", "radius_km", "password_hash", "link_code"}


def _com_contato(rotas, ids):
    conn = sqlite3.connect(rotas.CFG.db_path)
    for i in ids:
        conn.execute("UPDATE users SET phone='+55 51 99999-0000', telegram_id=123456789, lat=-29.12345, lon=-51.98765 WHERE id=?", (i,))
    conn.commit(); conn.close()


def test_busca_de_voluntarios_nao_traz_contato_nem_coordenadas(api):
    cli, rotas = api
    ong, vol, extras = preparar(cli, rotas, n_vol=2)
    _com_contato(rotas, [vol, *extras])
    for params in ({"crisis_id": "cemaden-sb", "raio_km": 5000, "incluir_indisponiveis": True}, {}):
        disp = cli.get("/brasil/voluntarios/disponiveis", params=params, headers=identidade(ong)).json()
        assert disp and all(set(d) == {"id", "name", "skills", "available", "distancia_km"} for d in disp)
    com_crise = cli.get("/brasil/voluntarios/disponiveis", params={"crisis_id": "cemaden-sb"}, headers=identidade(ong)).json()
    assert all(d["distancia_km"] is not None for d in com_crise)


def test_equipe_da_campanha_sem_contato_e_com_ponto_aproximado(api):
    cli, rotas = api
    ong, vol, extras = preparar(cli, rotas, n_vol=2)
    _com_contato(rotas, [vol, *extras])
    cid = campanha(cli, ong, convidados=[vol, *extras]).json()["id"]
    equipe = cli.get(f"/brasil/campanhas/{cid}/voluntarios", headers=identidade(ong)).json()
    assert len(equipe) == 3
    for v in equipe:
        assert not PESSOAIS & set(v), v
        # ponto da equipe no minimapa numa grade de 1 casa decimal (≈ 11 km), não o endereço
        assert round(v["lat"], 1) == v["lat"] and round(v["lon"], 1) == v["lon"]
    assert {(v["lat"], v["lon"]) for v in equipe if v["volunteer_id"] == vol} == {(-29.1, -52.0)}
