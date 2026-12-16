from datetime import datetime, timedelta, timezone

import requests
from ibm_watsonx_orchestrate.agent_builder.tools import tool

URL = "https://info.dengue.mat.br/api/alertcity"
PAGINA = "https://info.dengue.mat.br/"
DOENCAS = ("dengue", "chikungunya")
NIVEIS = {3: ("laranja", 3), 4: ("vermelho", 4)}  # nível do InfoDengue → cor do alerta e severidade
VALIDADE = timedelta(days=21)  # a semana sai cerca de 10 dias depois de começar, e a seguinte 7 dias depois

CAPITAIS = (1100205, 1200401, 1302603, 1400100, 1501402, 1600303, 1721000, 2111300, 2211001, 2304400, 2408102, 2507507,
            2611606, 2704302, 2800308, 2927408, 3106200, 3205309, 3304557, 3550308, 4106902, 4205407, 4314902, 5002704,
            5103403, 5208707, 5300108)


def converter_dengue(respostas: list[tuple[dict, str, list[dict]]]) -> list[dict]:
    """Uma crise por capital e doença com alerta laranja ou vermelho na última semana publicada.

    respostas: (capital com ibge, nome, uf, lat e lon; doença; semanas devolvidas pela API)."""
    eventos = []
    for capital, doenca, semanas in respostas:
        try:
            ultima = max(semanas, key=lambda s: s["SE"])
            cor, sev = NIVEIS[ultima["nivel"]]
            inicio = datetime.fromtimestamp(ultima["data_iniSE"] / 1000, timezone.utc)
        except (KeyError, TypeError, ValueError):  # nível verde ou amarelo, ou registro incompleto
            continue
        eventos.append({
            "id": f"infodengue-{capital['ibge']}-{doenca}",
            "title": f"{doenca.capitalize()} em alerta {cor} — {capital['nome']}/{capital['uf']}, "
                     f"semana de {inicio:%d/%m} (InfoDengue)",
            "country": "Brasil",
            "country_iso3": "BRA",
            "lat": capital["lat"],
            "lon": capital["lon"],
            "severity": sev,
            "urgency": "24h" if sev >= 4 else "monitoring",
            "crisis_type": "sanitary",
            "source": "infodengue",
            "people_affected": 0,
            "municipios_afetados": [capital["ibge"]],
            "link_fonte": PAGINA,
            "visto_em": None,
            "expira_em": (inicio + VALIDADE).isoformat(),
        })
    return eventos


@tool
def br_dengue() -> list[dict]:
    """Busca o alerta de dengue e chikungunya das 27 capitais no InfoDengue (Fiocruz e FGV).

    Returns:
        Lista de crises, uma por capital e doença, com severidade (laranja 3, vermelho 4).
    """
    from middleware.brasil import malha
    try:
        m, agora = malha.carregar(), datetime.now(timezone.utc)
        (ano_de, semana_de, _), (ano_ate, semana_ate, _) = (agora - timedelta(weeks=5)).isocalendar(), agora.isocalendar()
        periodo = {"format": "json", "ew_start": semana_de, "ey_start": ano_de, "ew_end": semana_ate, "ey_end": ano_ate}
        respostas, falhas = [], []
        for cod in CAPITAIS:
            lat, lon = m.centro(cod)
            capital = {"ibge": cod, "nome": m.info(cod)["nome"], "uf": m.info(cod)["uf"],
                       "lat": round(lat, 5), "lon": round(lon, 5)}
            for doenca in DOENCAS:
                try:
                    r = requests.get(URL, params={"geocode": cod, "disease": doenca, **periodo}, timeout=15)
                    r.raise_for_status()
                    respostas.append((capital, doenca, r.json()))
                except (requests.RequestException, ValueError) as e:  # uma capital fora não derruba as outras
                    falhas.append(e)
                    if len(falhas) > 5:
                        raise
        return converter_dengue(respostas)
    except Exception as e:
        return [{"error": str(e), "source": "infodengue"}]
