from datetime import datetime, timezone

import defusedxml.ElementTree as ET
import requests
from br_inmet import centroide
from ibm_watsonx_orchestrate.agent_builder.tools import tool

URL = "https://idapfile.mdr.gov.br/idap/api/rss/cap"
PAGINA = "https://www.gov.br/mdr/pt-br/assuntos/protecao-e-defesa-civil/saiba-como-agir"
CAP = "{urn:oasis:names:tc:emergency:cap:1.2}"

SEVERIDADE = {"Extreme": 5, "Severe": 4, "Moderate": 3, "Minor": 2}

TIPO = {"INUNDA": "hydrological", "ALAGAMENTO": "hydrological", "ENXURRADA": "hydrological",
        "DESLIZAMENTO": "geological", "MASSA": "geological", "INCÊNDIO": "wildfire", "FUMAÇA": "wildfire"}


def _centro(area) -> tuple[float, float]:
    """(lat, lon) do centro do maior polígono da área; no CAP os pontos vêm como "lat,lon lat,lon"."""
    aneis = [[[float(v) for v in reversed(ponto.split(","))] for ponto in p.text.split()]
             for p in area.findall(f"{CAP}polygon")]

    def caixa(anel):
        xs, ys = zip(*anel)
        return (max(xs) - min(xs)) * (max(ys) - min(ys))
    return centroide({"type": "Polygon", "coordinates": [max(aneis, key=caixa)]})


def _lugar(nome: str) -> str:
    """Alerta estadual vem com o nome do estado em maiúsculas ("SÃO PAULO/SP"): não é a capital."""
    return f"área em {nome.rsplit('/', 1)[-1]}" if nome.isupper() else nome


def _da_mensagem(alerta) -> list[dict]:
    """Um evento por área do alerta. ValueError, TypeError ou AttributeError se faltar um campo."""
    info = alerta.find(f"{CAP}info")
    evento = info.findtext(f"{CAP}event").strip()
    sev = SEVERIDADE.get(info.findtext(f"{CAP}severity"))
    if sev is None:
        raise ValueError("severidade desconhecida")
    expira = datetime.fromisoformat(info.findtext(f"{CAP}expires"))
    eventos = []
    for area in info.findall(f"{CAP}area"):
        lat, lon = _centro(area)
        nome = area.findtext(f"{CAP}areaDesc").strip()
        codigos = [int(g.findtext(f"{CAP}value")) for g in area.findall(f"{CAP}geocode")
                   if g.findtext(f"{CAP}valueName") == "IBGE"]
        # um alerta estadual se repete com o mesmo nome em polígonos diferentes: o centro os separa
        local = codigos[0] if len(codigos) == 1 else f"{nome.lower()}-{lat:.1f}-{lon:.1f}"
        eventos.append({
            "id": f"defesacivil-{local}-{evento.lower()}",
            "title": f"{evento.split(' - ')[0].capitalize()} — {_lugar(nome)} (Defesa Civil)",
            "country": "Brasil",
            "country_iso3": "BRA",
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "severity": sev,
            "urgency": "immediate" if sev >= 4 else "24h",
            "crisis_type": next((t for chave, t in TIPO.items() if chave in evento.upper()), "meteorological"),
            "source": "defesacivil",
            "people_affected": 0,
            "municipios_afetados": codigos,
            "link_fonte": PAGINA,
            "visto_em": alerta.findtext(f"{CAP}sent"),
            "expira_em": expira.isoformat(),
        })
    return eventos


def converter_alertas_cap(xml: bytes, agora: datetime) -> list[dict]:
    """Converte o feed CAP 1.2 das Defesas Civis em crises: uma por lugar e evento, com a maior severidade e o
    último vencimento. Alerta de teste, vencido, cancelado ou substituído não entra; o ilegível é pulado."""
    alertas = [a for a in ET.fromstring(xml).iter(f"{CAP}alert") if a.findtext(f"{CAP}status") == "Actual"]
    substituidos = {ref.split(",")[1] for a in alertas if a.findtext(f"{CAP}msgType") in ("Cancel", "Update")
                    for ref in a.findtext(f"{CAP}references", "").split() if ref.count(",") >= 2}
    crises: dict[str, dict] = {}
    for a in alertas:
        if a.findtext(f"{CAP}msgType") not in ("Alert", "Update") or a.findtext(f"{CAP}identifier") in substituidos:
            continue
        try:
            eventos = [e for e in _da_mensagem(a) if datetime.fromisoformat(e["expira_em"]) > agora]
        except (ValueError, TypeError, AttributeError):
            continue
        for ev in eventos:
            outro = crises.get(ev["id"], ev)
            fim = max(ev["expira_em"], outro["expira_em"], key=datetime.fromisoformat)
            crises[ev["id"]] = {**max(ev, outro, key=lambda e: e["severity"]), "expira_em": fim}
    return list(crises.values())


@tool
def br_defesa_civil() -> list[dict]:
    """Busca os alertas em vigor das Defesas Civis do Brasil (IDAP, do Ministério da Integração).

    Returns:
        Lista de crises, uma por lugar e evento, com severidade (Minor 2, Moderate 3, Severe 4, Extreme 5), a
        coordenada no centro da área e os códigos IBGE dos municípios.
    """
    try:
        r = requests.get(URL, headers={"User-Agent": "Mozilla/5.0 (crisis-monitor-brasil)"}, timeout=60)  # ~22 MB
        r.raise_for_status()
        return converter_alertas_cap(r.content, datetime.now(timezone.utc))
    except Exception as e:
        return [{"error": str(e), "source": "defesacivil"}]
