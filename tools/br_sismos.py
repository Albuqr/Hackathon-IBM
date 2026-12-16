from datetime import datetime, timedelta, timezone

import requests
from ibm_watsonx_orchestrate.agent_builder.tools import tool

URL = "https://moho.iag.usp.br/fdsnws/event/1/query"
PAGINA = "https://moho.iag.usp.br/eq/event/"
JANELA = timedelta(days=30)
BRASILIA = timezone(timedelta(hours=-3))


def converter_sismos(texto: str, no_brasil) -> list[dict]:
    """Converte o catálogo da USP (FDSN em texto) em crises, só com epicentro no Brasil.

    no_brasil(lat, lon) devolve o código IBGE do município ou None. Sismo no mar, fora da malha, não entra."""
    eventos = []
    for linha in texto.splitlines():
        campos = linha.split("|")
        try:
            lat, lon, magnitude = float(campos[2]), float(campos[3]), float(campos[10])
            quando = datetime.fromisoformat(campos[1]).replace(tzinfo=timezone.utc)
            sev = max(1, min(5, int(magnitude) - 1))  # menor que 3: 1; 3: 2; 4: 3; 5: 4; 6 ou mais: 5
            cod, valor = no_brasil(lat, lon), f"{magnitude:.1f}".replace(".", ",")
        except (IndexError, ValueError):
            continue
        if cod is None:
            continue
        eventos.append({
            "id": f"sismos-{campos[0]}",
            "title": f"Sismo de magnitude {valor} em {quando.astimezone(BRASILIA):%d/%m} — {campos[12]} (USP)",
            "country": "Brasil",
            "country_iso3": "BRA",
            "lat": lat,
            "lon": lon,
            "severity": sev,
            "urgency": "immediate" if sev >= 4 else "monitoring",
            "crisis_type": "seismic",
            "source": "sismos",
            "people_affected": 0,
            "municipios_afetados": [cod],
            "link_fonte": PAGINA + campos[0],
            "visto_em": quando.isoformat(),
            "expira_em": (quando + JANELA).isoformat(),
        })
    return eventos


@tool
def br_sismos() -> list[dict]:
    """Busca os sismos dos últimos 30 dias no Brasil no Centro de Sismologia da USP.

    Returns:
        Lista de crises, uma por sismo, com severidade pela magnitude (até 3: 1; 3: 2; 4: 3; 5: 4; 6 ou mais: 5).
    """
    from middleware.brasil import malha
    try:
        desde = (datetime.now(timezone.utc) - JANELA).strftime("%Y-%m-%dT%H:%M:%S")
        r = requests.get(URL, params={"starttime": desde, "minlatitude": -34, "maxlatitude": 5.5, "minlongitude": -74,
                                      "maxlongitude": -34, "format": "text", "nodata": 404}, timeout=30)
        if r.status_code == 404:  # nenhum sismo na janela
            return []
        r.raise_for_status()
        return converter_sismos(r.text, malha.carregar().municipio_em)
    except Exception as e:
        return [{"error": str(e), "source": "sismos"}]
