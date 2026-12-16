import requests
import defusedxml.ElementTree as ET
from ibm_watsonx_orchestrate.agent_builder.tools import tool

URL = "https://www.gdacs.org/xml/rss.xml"
NS = {"gdacs": "http://www.gdacs.org", "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#"}
SEVERIDADE = {"Green": 1, "Orange": 3, "Red": 5}
TIPO = {"EQ": "seismic", "TC": "meteorological", "FL": "hydrological", "VO": "seismic", "DR": "drought", "WF": "wildfire"}


def converter_rss(xml: bytes) -> list[dict]:
    """Converte o RSS do GDACS em eventos; item sem coordenada legível é pulado."""
    eventos = []
    for item in ET.fromstring(xml).iter("item"):
        try:
            lat, lon = (float(item.findtext(f"geo:Point/geo:{k}", None, NS)) for k in ("lat", "long"))
        except (TypeError, ValueError):
            continue
        eventos.append({
            "id": f"gdacs-{item.findtext('guid', '')}",
            "title": item.findtext("title", ""),
            "lat": lat,
            "lon": lon,
            "severity": SEVERIDADE.get(item.findtext("gdacs:alertlevel", "", NS), 2),
            "type": TIPO.get(item.findtext("gdacs:eventtype", "", NS), "unknown"),
            "source": "gdacs",
            "country": item.findtext("gdacs:country", "", NS),
            "country_iso3": item.findtext("gdacs:iso3", "", NS),
            "people_affected": 0,
            "url": item.findtext("link", ""),
        })
    return eventos


@tool
def fetch_gdacs(alert_level: str = "orange;red") -> list[dict]:
    """Busca alertas de desastres naturais no GDACS em tempo real.

    Args:
        alert_level: Niveis de alerta separados por ponto e virgula.
                     Opcoes: green, orange, red. Padrao: orange;red.
    Returns:
        Lista de dicts com id, title, lat, lon, severity, type, source.
    """
    niveis = {SEVERIDADE.get(n.strip().capitalize()) for n in alert_level.split(";")}
    try:
        r = requests.get(URL, timeout=30)
        r.raise_for_status()
        return [e for e in converter_rss(r.content) if e["severity"] in niveis]
    except Exception as e:
        return [{"error": str(e), "source": "gdacs"}]
