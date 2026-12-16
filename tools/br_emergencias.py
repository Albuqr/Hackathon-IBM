import html as entidades
import re
from datetime import datetime, timedelta, timezone

import requests
from br_noticias import sem_acento
from ibm_watsonx_orchestrate.agent_builder.tools import tool

NOTICIAS = "https://www.gov.br/mdr/pt-br/noticias"
BRASILIA = timezone(timedelta(hours=-3))
VALIDADE = timedelta(days=30)
POR_PAGINA, PAGINAS = 30, 5  # 5 páginas da lista cobrem mais de 30 dias de notícias

UFS = {"Acre": "AC", "Alagoas": "AL", "Amapá": "AP", "Amazonas": "AM", "Bahia": "BA", "Ceará": "CE",
       "Distrito Federal": "DF", "Espírito Santo": "ES", "Goiás": "GO", "Maranhão": "MA", "Mato Grosso": "MT",
       "Mato Grosso do Sul": "MS", "Minas Gerais": "MG", "Pará": "PA", "Paraíba": "PB", "Paraná": "PR",
       "Pernambuco": "PE", "Piauí": "PI", "Rio de Janeiro": "RJ", "Rio Grande do Norte": "RN",
       "Rio Grande do Sul": "RS", "Rondônia": "RO", "Roraima": "RR", "Santa Catarina": "SC", "São Paulo": "SP",
       "Sergipe": "SE", "Tocantins": "TO"}

# Desastre escrito na notícia → tipo no mapa. O que não está aqui (infestação, produto químico) não entra.
DESASTRES = {"estiagem": "drought", "seca": "drought", "inundação": "hydrological", "alagamento": "hydrological",
             "enxurrada": "hydrological", "chuvas": "meteorological", "vendaval": "meteorological",
             "granizo": "meteorological", "tornado": "meteorological", "ciclone": "meteorological",
             "tempestade": "meteorological", "deslizamento": "geological", "incêndio": "wildfire"}

EM_UF = re.compile(r",? (?:n[oa]|em|capital d[eoa]) (?:estado d[eoa] )?(%s)\b"
                   % "|".join(sorted(UFS, key=len, reverse=True)))
DESASTRE = re.compile(r"\b(%s)\b" % "|".join(DESASTRES), re.I)
ANTES_DO_NOME = re.compile(r"^(?:.*\b(?:municípios?|cidades?) de |já |e )", re.I)
CONSOLIDADO = re.compile(
    r'href="(%s/reconhecida-emergencia-em-\d+-cidades-afetadas-por-desastres(?:-\d+)?)"' % re.escape(NOTICIAS))


def links_consolidados(html: str) -> list[str]:
    """Artigos com as cidades de todos os estados; os de um estado só repetem as mesmas cidades."""
    return list(dict.fromkeys(CONSOLIDADO.findall(html)))


def _cidades(trecho: str, uf: str, municipios: dict) -> list[tuple[str, dict]]:
    """(nome como está no texto, município) de cada nome do trecho que existe na UF."""
    achadas = []
    for parte in re.split(r"[,;]", trecho):
        nome = ANTES_DO_NOME.sub("", parte.strip())
        for n in [nome] if (sem_acento(nome), uf) in municipios else nome.split(" e "):
            m = municipios.get((sem_acento(n.strip()), uf))
            if m:
                achadas.append((n.strip(), m))
    return achadas


def converter_reconhecimentos(html: str, municipios: dict[tuple[str, str], dict]) -> list[dict]:
    """Converte um artigo do MIDR em crises, uma por município e desastre.

    municipios: (nome sem acento e minúsculo, UF) → ibge, lat, lon. Nome que não casa dentro da UF fica de fora."""
    dia, mes, ano = re.search(r"documentPublished.*?(\d\d)/(\d\d)/(\d{4})", html, re.S).groups()
    publicado = datetime(int(ano), int(mes), int(dia), tzinfo=BRASILIA)
    paragrafos = [" ".join(entidades.unescape(re.sub(r"<[^>]+>", "", p)).split())
                  for p in re.findall(r"<p\b[^>]*>(.*?)</p>", html, re.S)]
    abertura = next((p for p in paragrafos if " reconheceu " in p), "").split(". ")[0]
    calamidade = "calamidade pública" in abertura and "situação de emergência" not in abertura
    eventos = {}
    # "Cidade A foi atingida por enxurrada, enquanto Cidade B, por vendaval": cada parte tem o seu desastre
    for frase in re.split(r"(?<=\.) |, enquanto ", " ".join(paragrafos)):
        desastre = DESASTRE.search(frase)
        if not desastre:
            continue
        palavra, inicio = desastre[1].lower(), 0
        for em_uf in EM_UF.finditer(frase):
            uf = UFS[em_uf[1]]
            for nome, m in _cidades(frase[inicio:em_uf.start()], uf, municipios):
                ev_id = f"emergencias-{m['ibge']}-{sem_acento(palavra)}"
                eventos[ev_id] = {
                    "id": ev_id,
                    "title": f"{'Calamidade pública' if calamidade else 'Emergência'} reconhecida em {dia}/{mes} — "
                             f"{palavra}, {nome}/{uf}",
                    "country": "Brasil",
                    "country_iso3": "BRA",
                    "lat": m["lat"],
                    "lon": m["lon"],
                    "severity": 5 if calamidade else 3,
                    "urgency": "monitoring",
                    "crisis_type": DESASTRES[palavra],
                    "source": "emergencias",
                    "people_affected": 0,
                    "municipios_afetados": [m["ibge"]],
                    "link_fonte": NOTICIAS,
                    "visto_em": publicado.isoformat(),
                    "expira_em": (publicado + VALIDADE).isoformat(),
                }
            inicio = em_uf.end()
    return list(eventos.values())


@tool
def br_emergencias() -> list[dict]:
    """Busca os municípios com situação de emergência ou calamidade reconhecida pelo governo federal em 30 dias.

    Returns:
        Lista de crises, uma por município e desastre, com severidade (emergência 3, calamidade pública 5). O título
        traz a data do reconhecimento: o desastre em si pode já ter passado.
    """
    from middleware.brasil import malha
    try:
        m = malha.carregar()
        municipios = {}
        for cod, p in m.municipios.items():
            lat, lon = m.centro(cod)
            municipios[sem_acento(p["nome"]), p["uf"]] = {"ibge": cod, "lat": round(lat, 5), "lon": round(lon, 5)}
        sessao = requests.Session()
        sessao.headers["User-Agent"] = "Mozilla/5.0 (crisis-monitor-brasil)"

        def ler(url: str) -> str:
            r = sessao.get(url, timeout=20)
            r.raise_for_status()
            return r.text

        links = dict.fromkeys(link for n in range(PAGINAS)
                              for link in links_consolidados(ler(f"{NOTICIAS}?b_start:int={n * POR_PAGINA}")))
        agora, eventos = datetime.now(timezone.utc), {}
        for link in reversed(links):  # do mais antigo ao mais novo: o último reconhecimento fica
            for ev in converter_reconhecimentos(ler(link), municipios):
                if datetime.fromisoformat(ev["expira_em"]) > agora:
                    eventos[ev["id"]] = {**ev, "link_fonte": link}
        return list(eventos.values())
    except Exception as e:
        return [{"error": str(e), "source": "emergencias"}]
