import re
from datetime import datetime, timedelta, timezone

import requests
from ibm_watsonx_orchestrate.agent_builder.tools import tool

BASE = "https://sace.sgb.gov.br/niveis/"
BRASILIA = timezone(timedelta(hours=-3))
LEITURA_VALE = timedelta(hours=24)

# cores da legenda da página; cor que não está aqui (verde, cinza ou nova) não vira evento
NIVEL_DA_COR = {"#ffff33": "atencao", "#ffff00": "atencao", "#ff9933": "alerta", "#ff6600": "alerta",
                "#cc0000": "inundacao"}
NIVEIS = {"atencao": ("atenção", 2), "alerta": ("alerta", 4), "inundacao": ("inundação", 5)}

ESTACAO = re.compile(r'src="(relatorio\.php\?[^"]+)"(?:(?!src=").)*?L\.circleMarker\(\[([-\d.]+), ([-\d.]+)\]'
                     r'(?:(?!src=").)*?fillColor: "(#\w{6})"(?:(?!src=").)*?bindTooltip\("([^"]+)"', re.S)
ULTIMA = re.compile(r"Última medição:\s*<b>(\d\d/\d\d/\d{4} \d\d:\d\d)</b>")


def estacoes_acima_do_normal(html: str) -> list[dict]:
    """Estações do mapa do SACE em atenção, alerta ou inundação: nome, lat, lon, nivel e link do relatório."""
    return [{"nome": " ".join(nome.split()), "lat": float(lat), "lon": float(lon),
             "nivel": NIVEL_DA_COR[cor.lower()], "link": BASE + link}
            for link, lat, lon, cor, nome in ESTACAO.findall(html) if cor.lower() in NIVEL_DA_COR]


def converter_rios(estacoes: list[dict], leituras: dict[str, datetime], agora: datetime) -> list[dict]:
    """Uma crise por estação acima do normal com leitura de até 24 h. leituras: link da estação → última medição."""
    eventos = []
    for e in estacoes:
        lido = leituras.get(e["link"])
        if not lido or agora - lido > LEITURA_VALE:
            continue
        codigo, _, nome = e["nome"].partition(" - ")
        nivel, sev = NIVEIS[e["nivel"]]
        eventos.append({
            "id": f"rios-{codigo.lower()}",
            "title": f"Rio em nível de {nivel} — {nome or codigo} (SACE/SGB)",
            "country": "Brasil",
            "country_iso3": "BRA",
            "lat": e["lat"],
            "lon": e["lon"],
            "severity": sev,
            "urgency": "immediate" if sev >= 4 else "24h",
            "crisis_type": "hydrological",
            "source": "rios",
            "people_affected": 0,
            "municipios_afetados": [],
            "link_fonte": e["link"],
            "visto_em": lido.isoformat(),
            "expira_em": None,
        })
    return eventos


@tool
def br_rios() -> list[dict]:
    """Busca as estações de rio acima do nível normal no SACE, do Serviço Geológico do Brasil.

    Returns:
        Lista de crises, uma por estação, com severidade (atenção 2, alerta 4, inundação 5).
    """
    try:
        sessao = requests.Session()
        sessao.headers["User-Agent"] = "Mozilla/5.0 (crisis-monitor-brasil)"
        r = sessao.get(f"{BASE}estacoes_mapa.php?bacia=brasil", timeout=30)
        r.raise_for_status()
        estacoes, leituras = estacoes_acima_do_normal(r.text), {}
        for e in estacoes:
            r = sessao.get(e["link"], timeout=15)
            r.raise_for_status()
            ultima = ULTIMA.search(r.text)
            if ultima:
                leituras[e["link"]] = datetime.strptime(ultima[1], "%d/%m/%Y %H:%M").replace(tzinfo=BRASILIA)
        return converter_rios(estacoes, leituras, datetime.now(timezone.utc))
    except Exception as e:
        return [{"error": str(e), "source": "rios"}]
