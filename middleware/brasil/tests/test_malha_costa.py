"""A malha mínima do IBGE corta o litoral (G1-V1, parte segura): ponto de pessoa até 5 km fora dela fica no município
mais perto (malha.KM_COSTA); evento de fonte continua estrito (FR-020), para cidade estrangeira de fronteira não virar
crise brasileira."""
import importlib
import sys
import types
from datetime import datetime, timezone

import pytest

from middleware.brasil import malha
from token_api import identidade

RIO_GRANDE = (-32.0350, -52.0986)       # centro da cidade, fora do polígono da malha mínima
CIUDAD_DEL_ESTE = (-25.5097, -54.6111)  # Paraguai, a 1 km do contorno de Foz do Iguaçu
MAR_50_KM = (-30.3, -49.6)
BUENOS_AIRES = (-34.6037, -58.3816)
AGORA = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def m():
    return malha.carregar()


def test_centro_de_rio_grande_fica_fora_da_malha_estrita_e_dentro_com_a_tolerancia(m):
    assert m.municipio_em(*RIO_GRANDE) is None
    assert m.municipio_em(*RIO_GRANDE, malha.KM_COSTA) == 4315602
    assert m.no_brasil(*RIO_GRANDE)


@pytest.mark.parametrize("ponto,cod", [((-23.006, -44.318), 3300100),     # Angra dos Reis
                                        ((-23.778, -45.358), 3520400),     # Ilhabela
                                        ((-22.9068, -43.1729), 3304557)])  # centro do Rio
def test_cidades_do_litoral_achadas_com_a_tolerancia(m, ponto, cod):
    assert m.municipio_em(*ponto, malha.KM_COSTA) == cod


@pytest.mark.parametrize("ponto", [MAR_50_KM, BUENOS_AIRES])
def test_longe_da_malha_continua_fora_mesmo_com_a_tolerancia(m, ponto):
    assert m.municipio_em(*ponto, malha.KM_COSTA) is None
    assert not m.no_brasil(*ponto)


def test_sem_tolerancia_continua_estrito_na_fronteira(m):
    assert m.municipio_em(*CIUDAD_DEL_ESTE) is None
    assert m.municipio_em(-30.0346, -51.2177) == 4314902  # dentro do polígono, como antes


def como(uid) -> dict:
    return identidade(uid)


@pytest.mark.parametrize("perfil", ["voluntario", "ong"])
def test_perfil_da_voluntaria_e_da_ong_aceita_o_centro_de_rio_grande(api, perfil):
    cli, _ = api
    uid = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
    r = cli.put(f"/brasil/usuarios/{uid}", json={"lat": RIO_GRANDE[0], "lon": RIO_GRANDE[1]}, headers=como(uid))
    assert r.status_code == 200, r.text
    assert r.json()["lat"] == pytest.approx(RIO_GRANDE[0])


def test_coleta_global_continua_descartando_a_cidade_estrangeira_de_fronteira(api):
    """FR-020: só a malha estrita separa o evento de fora; com a tolerância, Ciudad del Este viraria Foz do Iguaçu."""
    from middleware.brasil import db, ingestao
    cli, rotas = api
    evento = {"id": "gdelt-cde", "title": "Enchente em Ciudad del Este", "lat": CIUDAD_DEL_ESTE[0],
              "lon": CIUDAD_DEL_ESTE[1], "severity": 3, "crisis_type": "hydrological", "source": "gdelt"}
    ingestao.executar(rotas.CFG, fontes={"gdelt": lambda: [evento]}, agora=AGORA)
    conn = db.conectar(rotas.CFG)
    try:
        assert conn.execute("SELECT COUNT(*) FROM crises WHERE id LIKE '%gdelt-cde'").fetchone()[0] == 0
    finally:
        conn.close()


def test_sismo_no_mar_continua_fora(monkeypatch, m):
    """tools/br_sismos.py passa municipio_em como função de 2 argumentos: estrita, como antes."""
    try:
        importlib.import_module("ibm_watsonx_orchestrate.agent_builder.tools")
    except ImportError:  # pacote opcional ausente: só o decorador @tool importa aqui
        falso = types.ModuleType("ibm_watsonx_orchestrate.agent_builder.tools")
        falso.tool = lambda f=None, **kw: f if f else (lambda g: g)
        for nome in ("ibm_watsonx_orchestrate", "ibm_watsonx_orchestrate.agent_builder"):
            monkeypatch.setitem(sys.modules, nome, types.ModuleType(nome))
        monkeypatch.setitem(sys.modules, "ibm_watsonx_orchestrate.agent_builder.tools", falso)
    monkeypatch.delitem(sys.modules, "br_sismos", raising=False)
    br_sismos = importlib.import_module("br_sismos")

    def tremor(id_, lat, lon):
        return f"{id_}|2026-12-13T09:57:25|{lat}|{lon}|10.0|x||USP|{id_}|mR|3.4|x|Local/UF|earthquake"
    texto = "\n".join(["#cabeçalho", tremor("mar", *MAR_50_KM), tremor("costa", *RIO_GRANDE), tremor("poa", -30.0346, -51.2177)])
    eventos = br_sismos.converter_sismos(texto, m.municipio_em)
    assert [e["id"] for e in eventos] == ["sismos-poa"]


def test_matching_inclui_a_voluntaria_no_centro_de_rio_grande(api):
    """assistentes.py:145 pula quem não passa no no_brasil: a voluntária no centro de Rio Grande agora entra."""
    from middleware.brasil import assistentes, db, ingestao
    cli, rotas = api
    evento = {"id": "cemaden-rg", "title": "Chuva em Rio Grande", "lat": RIO_GRANDE[0], "lon": RIO_GRANDE[1],
              "severity": 3, "crisis_type": "meteorological", "source": "cemaden", "municipio_ibge": 4315602}
    ingestao.executar(rotas.CFG, fontes={"cemaden": lambda: [evento]}, agora=AGORA)
    vol = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    conn = db.conectar(rotas.CFG)
    try:
        conn.execute("UPDATE users SET lat=?, lon=?, available=1 WHERE id=?", (*RIO_GRANDE, vol))
        conn.commit()
    finally:
        conn.close()
    assert vol in [x["volunteer_id"] for x in assistentes.matching(rotas.CFG, "cemaden-rg", agora=AGORA)]
