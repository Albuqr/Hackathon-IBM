import json
import os
from collections import defaultdict

from ibm_watsonx_orchestrate.agent_builder.tools import tool

EXTRATO = os.path.join(os.path.dirname(__file__), "..", "middleware", "brasil", "dados", "secas_municipios.json")
PAGINA = "https://monitordesecas.ana.gov.br/"
NIVEIS = {"s2": ("grave", 3), "s3": ("extrema", 4), "s4": ("excepcional", 5)}


def converter_secas(linhas: list[dict], referencia: str, municipios: dict[int, dict]) -> list[dict]:
    """Converte o mapa do mês (referencia "AAAAMM") em crises: seca extrema e excepcional, uma por município; seca
    grave, uma por estado, no município mais central dos afetados. Linha sem município conhecido é pulada."""
    ano, mes = int(referencia[:4]), int(referencia[4:])
    vence = f"{ano + (mes + 1) // 12}-{(mes + 1) % 12 + 1:02d}-20T00:00:00-03:00"  # dia 20 do segundo mês seguinte
    grupos = defaultdict(list)
    for linha in linhas:
        nivel, cod = linha.get("srp"), str(linha.get("ibge") or "")
        m = municipios.get(int(cod)) if cod.isdigit() else None
        if m and nivel in NIVEIS:
            grupos[nivel, m["uf"] if nivel == "s2" else m["ibge"]].append(m)
    eventos = []
    for (nivel, chave), afetados in grupos.items():
        nome, sev = NIVEIS[nivel]
        lat, lon = (sum(m[k] for m in afetados) / len(afetados) for k in ("lat", "lon"))
        centro = min(afetados, key=lambda m: (m["lat"] - lat) ** 2 + (m["lon"] - lon) ** 2)
        onde = f"{centro['nome']}/{centro['uf']}" if len(afetados) == 1 else f"{len(afetados)} municípios de {chave}"
        eventos.append({
            "id": f"secas-{nivel}-{chave}",
            "title": f"Seca {nome} — {onde}, {mes:02d}/{ano} (Monitor de Secas)",
            "country": "Brasil",
            "country_iso3": "BRA",
            "lat": centro["lat"],
            "lon": centro["lon"],
            "severity": sev,
            "urgency": "monitoring",
            "crisis_type": "drought",
            "source": "secas",
            "people_affected": 0,
            "municipios_afetados": [m["ibge"] for m in afetados],
            "link_fonte": PAGINA,
            "visto_em": None,
            "expira_em": vence,
        })
    return eventos


@tool
def br_secas() -> list[dict]:
    """Lê as áreas de seca grave, extrema e excepcional do último mês do Monitor de Secas (ANA) guardado no projeto.

    Returns:
        Lista de crises, com severidade (seca grave 3, extrema 4, excepcional 5) e os códigos IBGE dos municípios.
    """
    from middleware.brasil import malha
    try:
        with open(EXTRATO, encoding="utf-8") as fh:
            dados = json.load(fh)
        m = malha.carregar()
        municipios = {}
        for cod, p in m.municipios.items():
            lat, lon = m.centro(cod)
            municipios[cod] = {"ibge": cod, "nome": p["nome"], "uf": p["uf"], "lat": round(lat, 5), "lon": round(lon, 5)}
        linhas = [{"srp": nivel, "ibge": cod} for nivel, codigos in dados["municipios"].items() for cod in codigos]
        return converter_secas(linhas, dados["referencia"], municipios)
    except Exception as e:
        return [{"error": str(e), "source": "secas"}]
