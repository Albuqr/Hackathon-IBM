"""Contrato G: rios (SACE), infodengue, sismos (USP) e o conserto do GDACS, com respostas gravadas (sem rede).

Os trechos em fixtures/ são recortes de respostas reais de 16/12/2026: sace_mapa.html (a página do mapa do SACE),
infodengue_*.json (a API alertcity), usp_sismos.txt (FDSN em texto) e gdacs_rss.xml (o RSS, com marca de ordem de bytes).
"""
import importlib
import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from middleware.brasil import malha

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
UTC = timezone.utc
AGORA = datetime(2026, 12, 16, 19, 0, tzinfo=UTC)

CHAVES_BR = {"id", "title", "country", "country_iso3", "lat", "lon", "severity", "urgency", "crisis_type", "source",
             "people_affected", "municipios_afetados", "link_fonte", "visto_em", "expira_em"}
CHAVES_GDACS = {"id", "title", "lat", "lon", "severity", "type", "source", "country", "country_iso3",
                "people_affected", "url"}


def modulo(nome):
    """Importa dentro do teste: cada fonte que falta reprova só os seus testes."""
    return importlib.import_module(nome)


def ler(nome, modo="r"):
    with open(os.path.join(FIXTURES, nome), modo, **({} if "b" in modo else {"encoding": "utf-8"})) as f:
        return f.read()


def instante(texto):
    d = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=UTC)


# ═══ SACE: nível dos rios ═══════════════════════════════════════════════════════════════════════════════════════════
LINK_SAO_BORJA = "https://sace.sgb.gov.br/niveis/relatorio.php?apenas_grafico=sim&bacia=uruguai&pm=33&s=202&sr=203"


def marcador(bacia, pm, s, *, lat, lon, cor, nome):
    """Um marcador no formato da página do SACE: iframe do relatório, círculo colorido e nome no tooltip."""
    chave = f"{bacia}_pm{pm}_s{s}_sr"
    return f"""
			const popupContent{chave} = `
				<iframe id="popup-iframe-{chave}"
					src="relatorio.php?apenas_grafico=sim&bacia={bacia}&pm={pm}&s={s}&sr="
					style="width: 100%; height: 100%; border: none; display: block;">
				</iframe>
			`;

			const estacao{chave} = L.circleMarker([{lat}, {lon}], {{
				radius: 7,
				color: "#333333",
				weight: 1,
				opacity: 0.7,
				fillColor: "{cor}",
				fillOpacity: 0.9
			}})
				.addTo(grupoEstacao)
				.bindTooltip("{nome}", {{permanent: false, direction: "top"}}); bounds.push([{lat}, {lon}]);
"""


def estacao(nome, nivel, link):
    return {"nome": nome, "lat": -29.0, "lon": -56.0, "nivel": nivel, "link": link}


def nivel_de(estacoes, trecho):
    [e] = [e for e in estacoes if trecho.lower() in e["nome"].lower()]
    return e["nivel"]


def test_pagina_do_sace_lista_so_as_nove_estacoes_acima_do_normal():
    """A página real tem a legenda e um ponto de ajuste com as mesmas cores; só as estações contam."""
    estacoes = modulo("br_rios").estacoes_acima_do_normal(ler("sace_mapa.html"))
    assert len(estacoes) == 9
    assert nivel_de(estacoes, "Passo São Borja") == "inundacao"
    assert nivel_de(estacoes, "Itaqui") == "alerta"
    assert nivel_de(estacoes, "Miranda") == "alerta"
    assert nivel_de(estacoes, "Uruguaiana") == "atencao"
    assert nivel_de(estacoes, "Taquari") == "atencao"
    assert nivel_de(estacoes, "Muçum") == "atencao"


def test_estacao_do_sace_traz_a_coordenada_e_o_link_do_relatorio():
    estacoes = modulo("br_rios").estacoes_acima_do_normal(ler("sace_mapa.html"))
    [sao_borja] = [e for e in estacoes if "são borja" in e["nome"].lower()]
    assert (sao_borja["lat"], sao_borja["lon"]) == (-28.63, -56.03944)
    assert sao_borja["link"] == LINK_SAO_BORJA


def test_cor_desconhecida_do_sace_e_ignorada_e_nao_adivinhada():
    html = marcador("uruguai", 1, 1, lat=-29.1, lon=-56.5, cor="#123456", nome="9990001 - Estação de cor nova") \
        + marcador("uruguai", 2, 2, lat=-29.2, lon=-56.6, cor="#ffff00", nome="9990002 - Estação em atenção") \
        + marcador("uruguai", 3, 3, lat=-29.3, lon=-56.7, cor="#00FF33", nome="9990003 - Estação normal")
    [so_esta] = modulo("br_rios").estacoes_acima_do_normal(html)
    assert "9990002" in so_esta["nome"] and so_esta["nivel"] == "atencao"


def test_nivel_do_rio_vira_severidade_2_4_e_5_do_tipo_hidrologico():
    estacoes = [estacao("Rio A", "atencao", "https://sace/a"), estacao("Rio B", "alerta", "https://sace/b"),
                estacao("Rio C", "inundacao", "https://sace/c")]
    leituras = {e["link"]: AGORA - timedelta(hours=1) for e in estacoes}
    eventos = modulo("br_rios").converter_rios(estacoes, leituras, AGORA)
    assert [e["severity"] for e in eventos] == [2, 4, 5]
    assert {e["crisis_type"] for e in eventos} == {"hydrological"}


def test_leitura_do_rio_com_mais_de_24_horas_fica_de_fora():
    recente = estacao("Rio Recente", "alerta", "https://sace/recente")
    velha = estacao("Rio Velho", "alerta", "https://sace/velha")
    leituras = {recente["link"]: AGORA - timedelta(hours=16), velha["link"]: AGORA - timedelta(hours=25)}
    [evento] = modulo("br_rios").converter_rios([recente, velha], leituras, AGORA)
    assert "Rio Recente" in evento["title"]


def test_evento_de_rio_segue_o_formato_das_fontes_brasileiras():
    a, b = estacao("Rio A", "alerta", "https://sace/a"), estacao("Rio B", "alerta", "https://sace/b")
    leituras = {a["link"]: AGORA, b["link"]: AGORA}
    primeiro = modulo("br_rios").converter_rios([a, b], leituras, AGORA)
    de_novo = modulo("br_rios").converter_rios([a, b], leituras, AGORA)
    ev_a, ev_b = primeiro
    assert set(ev_a) == CHAVES_BR
    assert ev_a["source"] == "rios" and ev_a["id"].startswith("rios-") and ev_a["id"] != ev_b["id"]
    assert ev_a["id"] == de_novo[0]["id"]
    assert "SACE" in ev_a["title"] and "Rio A" in ev_a["title"]
    assert ev_a["link_fonte"] == "https://sace/a"
    assert ev_a["expira_em"] is None  # sai do mapa quando some da coleta


# ═══ InfoDengue: dengue e chikungunya nas capitais ══════════════════════════════════════════════════════════════════
GOIANIA = {"ibge": 5208707, "nome": "Goiânia", "uf": "GO", "lat": -16.6864, "lon": -49.2643}
BELO_HORIZONTE = {"ibge": 3106200, "nome": "Belo Horizonte", "uf": "MG", "lat": -19.9167, "lon": -43.9345}
SAO_PAULO = {"ibge": 3550308, "nome": "São Paulo", "uf": "SP", "lat": -23.5505, "lon": -46.6333}
VITORIA = {"ibge": 3205309, "nome": "Vitória", "uf": "ES", "lat": -20.3155, "lon": -40.3128}
RIO = {"ibge": 3304557, "nome": "Rio de Janeiro", "uf": "RJ", "lat": -22.9068, "lon": -43.1729}
PORTO_VELHO = {"ibge": 1100205, "nome": "Porto Velho", "uf": "RO", "lat": -8.7612, "lon": -63.9004}
FORTALEZA = {"ibge": 2304400, "nome": "Fortaleza", "uf": "CE", "lat": -3.7319, "lon": -38.5267}


def semana_mais_recente(chave):
    """O registro real da SE 202648 (começa em 29/11/2026) de uma capital e doença, como a API devolve numa lista."""
    return json.loads(ler("infodengue_capitais.json"))[chave]


def com_semana(registro, se, nivel):
    return {**registro, "SE": se, "nivel": nivel}


def evento_de(eventos, trecho):
    [e] = [e for e in eventos if trecho in e["title"]]
    return e


def test_so_laranja_e_vermelho_da_ultima_semana_viram_evento_nas_capitais():
    respostas = [
        (GOIANIA, "dengue", [semana_mais_recente("5208707-dengue")]),               # vermelho
        (BELO_HORIZONTE, "dengue", [semana_mais_recente("3106200-dengue")]),        # laranja
        (SAO_PAULO, "dengue", [semana_mais_recente("3550308-dengue")]),             # laranja
        (VITORIA, "dengue", [semana_mais_recente("3205309-dengue")]),               # laranja
        (RIO, "chikungunya", [semana_mais_recente("3304557-chikungunya")]),         # laranja
        (PORTO_VELHO, "dengue", [semana_mais_recente("1100205-dengue")]),           # amarelo
        (PORTO_VELHO, "chikungunya", [semana_mais_recente("1100205-chikungunya")]),  # amarelo
        (FORTALEZA, "dengue", [semana_mais_recente("2304400-dengue")]),             # verde
    ]
    eventos = modulo("br_dengue").converter_dengue(respostas)
    assert len(eventos) == 5
    assert evento_de(eventos, "Goiânia")["severity"] == 4
    assert evento_de(eventos, "Belo Horizonte")["severity"] == 3
    assert evento_de(eventos, "São Paulo")["severity"] == 3
    assert evento_de(eventos, "Vitória")["severity"] == 3
    rio = evento_de(eventos, "Rio de Janeiro")
    assert rio["severity"] == 3 and "chikungunya" in rio["title"].lower()


def test_semana_anterior_pior_nao_conta_quando_a_ultima_esta_amarela():
    """Resposta real do Rio, a mais nova primeiro: SE 48 amarela; as SE 46 e 45 foram laranja."""
    semanas = json.loads(ler("infodengue_rio_semanas.json"))
    assert modulo("br_dengue").converter_dengue([(RIO, "dengue", semanas)]) == []


def test_ultima_semana_vale_mesmo_com_a_lista_do_mais_antigo_para_o_mais_novo():
    vermelha = semana_mais_recente("5208707-dengue")
    semanas = [com_semana(vermelha, 202647, 2), vermelha]
    [evento] = modulo("br_dengue").converter_dengue([(GOIANIA, "dengue", semanas)])
    assert evento["severity"] == 4


def test_evento_de_dengue_expira_21_dias_depois_do_inicio_da_semana():
    """A SE 48 de 2026 começa em 29/11 (data_iniSE = 1795910400000 ms) e saiu em 09/12: com 14 dias, nasceria vencida."""
    [evento] = modulo("br_dengue").converter_dengue([(GOIANIA, "dengue", [semana_mais_recente("5208707-dengue")])])
    assert instante(evento["expira_em"]) == datetime(2026, 12, 20, tzinfo=UTC)


def test_evento_de_dengue_segue_o_formato_das_fontes_brasileiras():
    laranja = semana_mais_recente("3304557-chikungunya")
    dengue, chik = modulo("br_dengue").converter_dengue([(RIO, "dengue", [laranja]), (RIO, "chikungunya", [laranja])])
    assert set(dengue) == CHAVES_BR
    assert dengue["source"] == "infodengue" and dengue["crisis_type"] == "sanitary"
    assert dengue["id"].startswith("infodengue-") and dengue["id"] != chik["id"]
    assert "InfoDengue" in dengue["title"] and "Rio de Janeiro" in dengue["title"]
    assert (dengue["lat"], dengue["lon"]) == (RIO["lat"], RIO["lon"])
    assert dengue["link_fonte"].startswith("https://info.dengue.mat.br")


def test_registro_de_dengue_quebrado_e_pulado_e_o_resto_fica():
    respostas = [
        (GOIANIA, "dengue", []),
        (BELO_HORIZONTE, "dengue", [{"SE": 202648}]),
        (SAO_PAULO, "dengue", [{"SE": 202648, "nivel": None, "data_iniSE": 1795910400000}]),
        (RIO, "dengue", [{"nivel": 3, "data_iniSE": 1795910400000}]),
        (VITORIA, "dengue", [semana_mais_recente("3205309-dengue")]),
    ]
    [evento] = modulo("br_dengue").converter_dengue(respostas)
    assert "Vitória" in evento["title"]


# ═══ USP: sismos ════════════════════════════════════════════════════════════════════════════════════════════════════
CABECALHO_USP = ("#EventID|Time|Latitude|Longitude|Depth/km|Author|Catalog|Contributor|ContributorID|MagType|Magnitude"
                 "|MagAuthor|EventLocationName|EventType")
MG = {"lat": -20.05, "lon": -43.97}


def tremor(id_="usp2026aaaa", quando="2026-12-13T09:57:25.065957", mag="3.39", local="Peixe/TO", *, lat=-20.05, lon=-43.97):
    return f"{id_}|{quando}|{lat}|{lon}|10.0|mbianchi||USP|{id_}|mR|{mag}|mbianchi|{local}|earthquake"


def catalogo(*linhas):
    return "\n".join([CABECALHO_USP, *linhas]) + "\n"


def no_brasil_por_caixa(lat, lon):
    """Dublê da malha: dentro da caixa do Sudeste vale um código IBGE; fora dela, None."""
    return 3106200 if -34 < lat < 6 and -50 < lon < -34 else None


def test_catalogo_real_da_usp_deixa_so_os_dez_sismos_dentro_do_brasil():
    """O recorte tem 11 sismos com nome de município e 5 da Bolívia, Argentina, Chile e México; o de São João da Barra
    (RJ) tem o epicentro no mar, fora da malha."""
    no_brasil = malha.carregar().municipio_em
    eventos = modulo("br_sismos").converter_sismos(ler("usp_sismos.txt"), no_brasil)
    assert sorted(e["id"] for e in eventos) == sorted(f"sismos-{i}" for i in (
        "usp2026yixt", "usp2026xqio", "usp2026xqic", "usp2026wwxr", "usp2026wtzr",
        "usp2026wtsq", "usp2026wtpj", "usp2026wslt", "usp2026wsbx", "usp2026wrne"))


def test_sismo_traz_data_e_magnitude_no_titulo_e_diz_a_fonte():
    texto = catalogo(tremor("usp2026wwxr", "2026-11-22T14:44:26.989999", "3.3911946883826904", "Peixe/TO"))
    [evento] = modulo("br_sismos").converter_sismos(texto, no_brasil_por_caixa)
    assert "22/11" in evento["title"] and ("3,4" in evento["title"] or "3.4" in evento["title"])
    assert "Peixe" in evento["title"] and "USP" in evento["title"]


@pytest.mark.parametrize("magnitude, severidade", [
    ("0.73", 1), ("2.99", 1), ("3.0", 2), ("3.99", 2), ("4.0", 3), ("4.99", 3), ("5.0", 4), ("5.99", 4),
    ("6.0", 5), ("7.8", 5),
])
def test_magnitude_do_sismo_vira_severidade(magnitude, severidade):
    [evento] = modulo("br_sismos").converter_sismos(catalogo(tremor(mag=magnitude)), no_brasil_por_caixa)
    assert evento["severity"] == severidade


def test_sismo_fora_do_brasil_fica_de_fora():
    texto = catalogo(tremor("usp2026bbbb", local="Southern Bolivia", lat=-20.7, lon=-62.9),
                     tremor("usp2026cccc", local="Ibirite/MG"))
    [evento] = modulo("br_sismos").converter_sismos(texto, no_brasil_por_caixa)
    assert "Ibirite" in evento["title"]


def test_sismo_sai_do_mapa_30_dias_depois_do_tremor():
    [evento] = modulo("br_sismos").converter_sismos(catalogo(tremor(quando="2026-12-13T09:57:25.065957")),
                                                    no_brasil_por_caixa)
    esperado = datetime(2026, 12, 13, 9, 57, 25, tzinfo=UTC) + timedelta(days=30)
    assert abs(instante(evento["expira_em"]) - esperado) < timedelta(seconds=1)


def test_evento_de_sismo_segue_o_formato_das_fontes_brasileiras():
    [evento] = modulo("br_sismos").converter_sismos(catalogo(tremor("usp2026yixt")), no_brasil_por_caixa)
    assert set(evento) == CHAVES_BR
    assert evento["id"] == "sismos-usp2026yixt" and evento["source"] == "sismos"
    assert evento["crisis_type"] == "seismic"
    assert (evento["lat"], evento["lon"]) == (-20.05, -43.97)
    assert "iag.usp.br" in evento["link_fonte"]


def test_linha_quebrada_do_catalogo_e_pulada_e_o_resto_fica():
    texto = catalogo(
        "isto não é um registro",
        tremor("usp2026dddd", lat="abc"),
        tremor("usp2026eeee", mag=""),
        tremor("usp2026ffff", quando="ontem"),
        tremor("usp2026gggg", local="Ibirite/MG"),
    )
    [evento] = modulo("br_sismos").converter_sismos(texto, no_brasil_por_caixa)
    assert evento["id"] == "sismos-usp2026gggg"


def test_resposta_de_erro_em_texto_da_usp_vira_lista_vazia():
    """Sem sismos na janela o FDSN responde 404 com texto (amostra real)."""
    texto = "Error 404: Not Found\n\nThe requested resource does not exist on this server.\n\nService Version:\n1.2.4\n"
    assert modulo("br_sismos").converter_sismos(texto, no_brasil_por_caixa) == []


# ═══ GDACS: o RSS novo ══════════════════════════════════════════════════════════════════════════════════════════════
def item_gdacs(guid, tipo, cor, *, lat="-23.5", lon="-46.6", titulo="Evento de teste"):
    """Item no formato do RSS: a coordenada fica dentro de geo:Point."""
    return f"""
    <item>
      <title>{titulo}</title>
      <link>http://www.gdacs.org/report.aspx?eventtype={tipo}&amp;eventid={guid}</link>
      <guid isPermaLink="false">{tipo}{guid}</guid>
      <geo:Point>
        <geo:lat>{lat}</geo:lat>
        <geo:long>{lon}</geo:long>
      </geo:Point>
      <gdacs:eventtype>{tipo}</gdacs:eventtype>
      <gdacs:alertlevel>{cor}</gdacs:alertlevel>
      <gdacs:iso3>BRA</gdacs:iso3>
      <gdacs:country>Brazil</gdacs:country>
    </item>"""


def rss(*itens):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<rss version="2.0" xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#"'
            ' xmlns:gdacs="http://www.gdacs.org"><channel><title>GDACS RSS information</title>'
            + "".join(itens) + "</channel></rss>").encode("utf-8")


def test_rss_do_gdacs_com_marca_de_ordem_de_bytes_e_lido_e_a_cor_vira_severidade():
    xml = ler("gdacs_rss.xml", "rb")
    assert xml.startswith(b"\xef\xbb\xbf")
    eventos = modulo("fetch_gdacs").converter_rss(xml)
    assert {e["id"]: e["severity"] for e in eventos} == {
        "gdacs-EQ1582816": 1, "gdacs-TC1001356": 1, "gdacs-VO1000154": 1,
        "gdacs-WF1034457": 1, "gdacs-DR1015915": 1, "gdacs-DR1023877": 3,
    }


def test_coordenada_do_item_real_do_gdacs_vem_de_geo_point():
    eventos = modulo("fetch_gdacs").converter_rss(ler("gdacs_rss.xml", "rb"))
    [terremoto] = [e for e in eventos if e["id"] == "gdacs-EQ1582816"]
    assert (terremoto["lat"], terremoto["lon"]) == (27.4429, 138.9595)


def test_cheia_vira_hydrological_e_seca_vira_drought_e_os_outros_tipos_continuam():
    xml = ler("gdacs_rss.xml", "rb").replace(b"</channel>", item_gdacs("77", "FL", "Orange").encode() + b"</channel>")
    eventos = modulo("fetch_gdacs").converter_rss(xml)
    assert {e["id"]: e["type"] for e in eventos} == {
        "gdacs-EQ1582816": "seismic", "gdacs-TC1001356": "meteorological", "gdacs-VO1000154": "seismic",
        "gdacs-WF1034457": "wildfire", "gdacs-DR1015915": "drought", "gdacs-DR1023877": "drought",
        "gdacs-FL77": "hydrological",
    }


def test_item_do_gdacs_mantem_as_chaves_e_le_a_coordenada_de_geo_point():
    [evento] = modulo("fetch_gdacs").converter_rss(rss(item_gdacs("1", "FL", "Red", lat="-29.7", lon="-51.1",
                                                                  titulo="Flood &amp; rain in Brazil")))
    assert set(evento) == CHAVES_GDACS
    assert (evento["lat"], evento["lon"]) == (-29.7, -51.1)
    assert evento["title"] == "Flood & rain in Brazil"
    assert evento["source"] == "gdacs" and evento["severity"] == 5 and evento["country_iso3"] == "BRA"
    assert evento["url"] == "http://www.gdacs.org/report.aspx?eventtype=FL&eventid=1"


def test_item_do_gdacs_quebrado_e_pulado_e_o_resto_fica():
    sem_coordenada = item_gdacs("2", "FL", "Red").replace("<geo:lat>-23.5</geo:lat>", "").replace(
        "<geo:long>-46.6</geo:long>", "")
    xml = rss(item_gdacs("1", "FL", "Red", lat="abc"), sem_coordenada, item_gdacs("3", "DR", "Orange"))
    [evento] = modulo("fetch_gdacs").converter_rss(xml)
    assert evento["id"] == "gdacs-DR3"
