"""Defesa Civil (IDAP/CAP), reconhecimentos do MIDR e Monitor de Secas, com respostas gravadas (sem rede).

Fixtures em tests/fixtures:
- defesacivil_idap.xml: 11 alertas reais do feed de 16/12/2026; cada polígono foi reduzido à caixa que o envolve.
- emergencias_lista.html: itens reais da lista de notícias do MIDR (mais um item no mesmo molde, com "8 cidades gaúchas").
- emergencias_artigo_10.html: artigo real de 16/12/2026; emergencias_artigo_53.html: texto real de 08/12/2026, cortado.
- secas_linhas.json: linhas do extrato de novembro/2026 (as colunas ibge e srp); a linha S4 é a de Barreirinha, alterada.
- alertas_municipios.json: municípios da malha do repositório usados pelos artigos e pelas secas.
"""
import json
import os
from datetime import datetime, timezone

import pytest

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")

# 16/12/2026 16:00 em Brasília: o feed gravado foi baixado perto desta hora
AGORA = datetime(2026, 12, 16, 19, 0, tzinfo=timezone.utc)

# as mesmas chaves que os eventos de tools/br_inmet.py
CHAVES = {"id", "title", "country", "country_iso3", "lat", "lon", "severity", "urgency", "crisis_type", "source",
          "people_affected", "municipios_afetados", "link_fonte", "visto_em", "expira_em"}


def ler(nome):
    with open(os.path.join(FIXTURES, nome), "rb") as fh:
        return fh.read()


def instante(texto):
    return datetime.fromisoformat(texto)


def confere_forma(eventos, fonte):
    """Todo evento tem as chaves do INMET, está na caixa do Brasil e aponta para uma página https."""
    assert eventos
    for ev in eventos:
        assert set(ev) == CHAVES
        assert ev["source"] == fonte and ev["country_iso3"] == "BRA"
        assert 1 <= ev["severity"] <= 5
        assert -33.8 <= ev["lat"] <= 5.3 and -74 <= ev["lon"] <= -34, ev["title"]
        assert ev["link_fonte"].startswith("https://"), ev["title"]


# ---------------------------------------------------------------- Defesa Civil (IDAP, CAP 1.2)

@pytest.fixture
def cap():
    from br_defesa_civil import converter_alertas_cap
    return converter_alertas_cap


MAGE, DUQUE_DE_CAXIAS = 3302502, 3301702
CAIXA_SAO_BORJA = "-28.698,-56.12 -28.698,-55.948 -28.546,-55.948 -28.546,-56.12 -28.698,-56.12"  # CAP: lat,lon
CAIXA_MAGE = "-22.6,-43.2 -22.6,-43.0 -22.5,-43.0 -22.5,-43.2 -22.6,-43.2"
HEADLINE_ENGANOSA = "Defesa Civil: risco de alagamentos e enxurradas. Evite areas inundaveis."


def area_ibge(nome, ibge, poligono=CAIXA_MAGE):
    return (f"<area><areaDesc>{nome}</areaDesc><polygon>{poligono}</polygon>"
            f"<geocode><valueName>IBGE</valueName><value>{ibge}</value></geocode></area>")


def area_poligono(nome, poligono):
    return f"<area><areaDesc>{nome}</areaDesc><polygon>{poligono}</polygon></area>"


def alerta(ident, area, evento="CHUVAS INTENSAS", severidade="Moderate", expira="2026-12-17T08:00:00-03:00",
           status="Actual", tipo_msg="Alert", referencia=""):
    ref = f"<references>CENAD-SEDEC,{referencia},2026-12-16T08:00:00-03:00</references>" if referencia else ""
    return (f'<entry><title>{evento}</title><id>{ident}</id><updated>2026-12-16T11:50:55Z</updated>'
            f'<content type="text/xml"><alert xmlns="urn:oasis:names:tc:emergency:cap:1.2">'
            f"<identifier>{ident}</identifier><sender>CENAD-SEDEC</sender><sent>2026-12-16T08:50:55-03:00</sent>"
            f"<status>{status}</status><msgType>{tipo_msg}</msgType>{ref}<source>Defesa Civil</source><scope>Public</scope>"
            f"<info><language>pt-BR</language><category>Met</category><event>{evento}</event>"
            f"<urgency>Expected</urgency><severity>{severidade}</severity><certainty>Observed</certainty>"
            f"<onset>2026-12-16T08:49:00-03:00</onset><expires>{expira}</expires>"
            f"<headline>{HEADLINE_ENGANOSA}</headline><description>{HEADLINE_ENGANOSA}</description>"
            f"<web>https://www.gov.br/mdr/pt-br/assuntos/protecao-e-defesa-civil/saiba-como-agir</web>{area}"
            f"</info></alert></content></entry>")


def feed(*entradas):
    return ('<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Rss Idap</title>'
            + "".join(entradas) + "</feed>").encode("utf-8")


@pytest.mark.parametrize("evento, tipo", [
    ("INUNDAÇÕES", "hydrological"),
    ("ALAGAMENTOS", "hydrological"),
    ("ENXURRADAS", "hydrological"),
    ("DESLIZAMENTOS", "geological"),
    ("MOVIMENTO DE MASSA", "geological"),
    ("INCÊNDIO FLORESTAL - INCÊNDIOS EM ÁREAS NÃO PROTEGIDAS, COM REFLEXOS NA QUALIDADE DO AR", "wildfire"),
    ("FUMAÇA", "wildfire"),
    ("CHUVAS INTENSAS", "meteorological"),
    ("TEMPESTADE LOCAL/CONVECTIVA - CHUVAS INTENSAS", "meteorological"),
    ("GRANIZO", "meteorological"),
    ("ONDA DE CALOR", "meteorological"),
])
def test_defesacivil_tipo_vem_do_evento_e_nao_do_texto_do_alerta(cap, evento, tipo):
    [ev] = cap(feed(alerta("1/2026", area_ibge("Magé/RJ", MAGE), evento=evento)), AGORA)
    assert ev["crisis_type"] == tipo


@pytest.mark.parametrize("nivel, severidade", [("Extreme", 5), ("Severe", 4), ("Moderate", 3), ("Minor", 2)])
def test_defesacivil_severidade_do_cap_vira_escala_do_mapa(cap, nivel, severidade):
    [ev] = cap(feed(alerta("1/2026", area_ibge("Magé/RJ", MAGE), severidade=nivel)), AGORA)
    assert ev["severity"] == severidade


def test_defesacivil_nivel_desconhecido_nao_vira_evento(cap):
    xml = feed(alerta("1/2026", area_ibge("Magé/RJ", MAGE), severidade="Unknown"),
               alerta("2/2026", area_ibge("Duque de Caxias/RJ", DUQUE_DE_CAXIAS)))
    assert [e["municipios_afetados"] for e in cap(xml, AGORA)] == [[DUQUE_DE_CAXIAS]]


def test_defesacivil_alertas_repetidos_viram_um_evento_com_a_maior_severidade_e_o_ultimo_vencimento(cap):
    """Amostra real: Magé tem um alerta Severe até 17/12 08:00 e outro Extreme até 16/12 17:00."""
    eventos = cap(ler("defesacivil_idap.xml"), AGORA)
    [mage] = [e for e in eventos if e["municipios_afetados"] == [MAGE]]
    assert mage["severity"] == 5
    assert instante(mage["expira_em"]) == datetime(2026, 12, 17, 11, 0, tzinfo=timezone.utc)


def test_defesacivil_evento_diferente_no_mesmo_municipio_nao_se_junta(cap):
    xml = feed(alerta("1/2026", area_ibge("Magé/RJ", MAGE), evento="CHUVAS INTENSAS", severidade="Severe"),
               alerta("2/2026", area_ibge("Magé/RJ", MAGE), evento="ALAGAMENTOS", severidade="Moderate"))
    assert sorted(e["severity"] for e in cap(xml, AGORA)) == [3, 4]


def id_por_municipio(eventos):
    return {e["municipios_afetados"][0]: e["id"] for e in eventos}


def test_defesacivil_id_continua_o_mesmo_na_coleta_seguinte(cap):
    primeira = cap(feed(alerta("100/2026", area_ibge("Magé/RJ", MAGE), severidade="Moderate"),
                        alerta("200/2026", area_ibge("Duque de Caxias/RJ", DUQUE_DE_CAXIAS))), AGORA)
    # uma hora depois: chegou um alerta novo (outro identificador) para o mesmo município e evento, mais grave
    segunda = cap(feed(alerta("100/2026", area_ibge("Magé/RJ", MAGE), severidade="Moderate"),
                       alerta("150/2026", area_ibge("Magé/RJ", MAGE), severidade="Extreme"),
                       alerta("200/2026", area_ibge("Duque de Caxias/RJ", DUQUE_DE_CAXIAS))),
                  datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc))
    assert id_por_municipio(primeira) == id_por_municipio(segunda)
    assert len(set(id_por_municipio(primeira).values())) == 2


def test_defesacivil_alerta_cancelado_sai_junto_com_a_mensagem_de_cancelamento(cap):
    xml = feed(alerta("100/2026", area_ibge("Magé/RJ", MAGE)),
               alerta("101/2026", area_ibge("Magé/RJ", MAGE), tipo_msg="Cancel", referencia="100/2026"))
    assert cap(xml, AGORA) == []


@pytest.mark.parametrize("mudanca", [
    {"status": "Test"},
    {"status": "Exercise"},
    {"expira": "2026-12-16T15:59:00-03:00"},
], ids=["de-teste", "de-exercicio", "vencido"])
def test_defesacivil_alerta_nao_entra_quando_e(cap, mudanca):
    xml = feed(alerta("1/2026", area_ibge("Magé/RJ", MAGE), **mudanca),
               alerta("2/2026", area_ibge("Duque de Caxias/RJ", DUQUE_DE_CAXIAS)))
    assert [e["municipios_afetados"] for e in cap(xml, AGORA)] == [[DUQUE_DE_CAXIAS]]


def test_defesacivil_area_sem_codigo_ibge_usa_o_centro_do_poligono(cap):
    """A caixa de São Borja vai de -28.698 a -28.546 de latitude e de -56.12 a -55.948 de longitude (lat,lon no CAP)."""
    [ev] = cap(feed(alerta("1/2026", area_poligono("São Borja/RS", CAIXA_SAO_BORJA), evento="INUNDAÇÕES",
                           severidade="Extreme")), AGORA)
    assert ev["lat"] == pytest.approx(-28.622, abs=0.01) and ev["lon"] == pytest.approx(-56.034, abs=0.01)


def test_defesacivil_registro_quebrado_e_pulado_e_o_resto_sobrevive(cap):
    sem_info = ('<entry><title>X</title><id>9/2026</id><content type="text/xml">'
                '<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2"><identifier>9/2026</identifier>'
                "<status>Actual</status><msgType>Alert</msgType></alert></content></entry>")
    sem_alerta = "<entry><title>Y</title><id>8/2026</id><content type=\"text/xml\"></content></entry>"
    xml = feed(sem_info, alerta("1/2026", area_poligono("Lugar nenhum/RS", "isto nao e coordenada")), sem_alerta,
               alerta("2/2026", area_ibge("Duque de Caxias/RJ", DUQUE_DE_CAXIAS)))
    assert [e["municipios_afetados"] for e in cap(xml, AGORA)] == [[DUQUE_DE_CAXIAS]]


def test_defesacivil_amostra_real_da_forma_ao_mapa(cap):
    eventos = cap(ler("defesacivil_idap.xml"), AGORA)
    assert len(eventos) == 10  # 11 alertas, dois deles de Magé e do mesmo evento
    confere_forma(eventos, "defesacivil")
    [sao_borja] = [e for e in eventos if "São Borja" in e["title"]]  # a área não traz código IBGE
    assert sao_borja["crisis_type"] == "hydrological" and sao_borja["severity"] == 5
    assert instante(sao_borja["expira_em"]) == datetime(2026, 12, 17, 11, 45, tzinfo=timezone.utc)


# ---------------------------------------------------------------- MIDR: reconhecimentos de emergência

URL_NOTICIAS = "https://www.gov.br/mdr/pt-br/noticias/"


@pytest.fixture
def midr():
    import br_emergencias
    return br_emergencias


def municipios_do_midr(sem=()):
    """O dicionário (nome sem acento em minúsculas, UF) -> ibge, lat, lon, com os municípios da malha usados nos artigos."""
    lista = json.loads(ler("alertas_municipios.json"))["midr"]
    return {(m["chave"], m["uf"]): {"ibge": m["ibge"], "lat": m["lat"], "lon": m["lon"]}
            for m in lista if (m["chave"], m["uf"]) not in sem}


def por_cidade(eventos):
    return {e["title"].rsplit(", ", 1)[1]: e for e in eventos}


def test_emergencias_lista_so_traz_os_artigos_consolidados(midr):
    """Ficam de fora os artigos de um estado só (com número por extenso ou em algarismos) e as outras notícias."""
    links = midr.links_consolidados(ler("emergencias_lista.html").decode("utf-8"))
    assert links == [URL_NOTICIAS + slug for slug in (
        "reconhecida-emergencia-em-10-cidades-afetadas-por-desastres-1",
        "reconhecida-emergencia-em-31-cidades-afetadas-por-desastres-1",
        "reconhecida-emergencia-em-22-cidades-afetadas-por-desastres-1",
        "reconhecida-emergencia-em-21-cidades-afetadas-por-desastres-5",
        "reconhecida-emergencia-em-43-cidades-afetadas-por-desastres")]


def test_emergencias_artigo_vira_um_evento_por_cidade_com_tipo_e_data_da_pagina(midr):
    html = ler("emergencias_artigo_10.html").decode("utf-8")
    eventos = midr.converter_reconhecimentos(html, municipios_do_midr())
    cidades = por_cidade(eventos)
    assert set(cidades) == {"Borba/AM", "Mombaça/CE", "Breves/PA", "Serra Branca/PB", "Itamarandiba/MG",
                            "Capitão Gervásio Oliveira/PI", "São João do Sabugi/RN", "São Miguel/RN",
                            "Limoeiro do Ajuru/PA", "Taciba/SP"}
    tipos = {c: e["crisis_type"] for c, e in cidades.items()}
    assert tipos["Borba/AM"] == tipos["Serra Branca/PB"] == "drought"  # "passam por estiagem"
    assert tipos["Itamarandiba/MG"] == tipos["São Miguel/RN"] == "drought"  # "enfrentam seca"
    assert tipos["Limoeiro do Ajuru/PA"] == "wildfire" and tipos["Taciba/SP"] == "meteorological"
    taciba = cidades["Taciba/SP"]
    assert taciba["title"] == "Emergência reconhecida em 16/12 — vendaval, Taciba/SP"
    assert taciba["severity"] == 3 and taciba["source"] == "emergencias"  # o rodapé fala em "calamidade pública": não conta
    assert taciba["municipios_afetados"] == [municipios_do_midr()[("taciba", "SP")]["ibge"]]
    assert taciba["expira_em"].startswith("2027-01-15")  # 30 dias depois do reconhecimento


def test_emergencias_estado_de_calamidade_publica_vale_severidade_5(midr):
    html = ler("emergencias_artigo_10.html").decode("utf-8").replace(
        "reconheceu a situação de emergência em mais 10 cidades", "reconheceu o estado de calamidade pública em mais 10 cidades")
    eventos = midr.converter_reconhecimentos(html, municipios_do_midr())
    assert eventos and {e["severity"] for e in eventos} == {5}


def test_emergencias_nomes_em_frases_longas_casam_dentro_da_uf_e_o_que_nao_casa_fica_de_fora(midr):
    """Artigo de 08/12. "São Luiz, em Roraima" não casa: a malha tem "São Luiz do Anauá"."""
    html = ler("emergencias_artigo_53.html").decode("utf-8")
    cidades = por_cidade(midr.converter_reconhecimentos(html, municipios_do_midr()))
    assert set(cidades) == {"Estrela de Alagoas/AL", "Inhapi/AL", "Maravilha/AL", "Palestina/AL", "Catarina/CE",
                            "Concórdia do Pará/PA", "Curralinho/PA", "Jaguaretama/CE", "Alexandria/RN",
                            "São Paulo do Potengi/RN", "Gararu/SE"}
    assert cidades["Gararu/SE"]["title"].startswith("Emergência reconhecida em 08/12 — seca")
    assert cidades["Gararu/SE"]["expira_em"].startswith("2027-01-07")


def test_emergencias_nome_que_so_existe_em_outra_uf_fica_de_fora(midr):
    """"Maravilha, em Alagoas" não pode casar com a Maravilha de Santa Catarina."""
    html = ler("emergencias_artigo_53.html").decode("utf-8")
    municipios = municipios_do_midr(sem={("maravilha", "AL")})
    assert ("maravilha", "SC") in municipios
    cidades = por_cidade(midr.converter_reconhecimentos(html, municipios))
    assert "Maravilha/AL" not in cidades and "Maravilha/SC" not in cidades and len(cidades) == 10


def test_emergencias_amostra_real_da_forma_ao_mapa(midr):
    html = ler("emergencias_artigo_10.html").decode("utf-8")
    confere_forma(midr.converter_reconhecimentos(html, municipios_do_midr()), "emergencias")


# ---------------------------------------------------------------- Monitor de Secas (ANA)

@pytest.fixture
def secas():
    """Eventos de novembro/2026 a partir das linhas gravadas (ibge e srp como texto, como o csv.DictReader entrega)."""
    from br_secas import converter_secas
    linhas = json.loads(ler("secas_linhas.json"))
    municipios = {m["ibge"]: m for m in json.loads(ler("alertas_municipios.json"))["secas"]}
    return converter_secas(linhas, "202611", municipios)


def evento_de(eventos, *ibges):
    [ev] = [e for e in eventos if sorted(e["municipios_afetados"]) == sorted(ibges)]
    return ev


ACAUA, BETANIA, ALTO_LONGA, AROAZES, AVELINO_LOPES = 2200053, 2201739, 2200301, 2200905, 2201101
ANAMA, BARREIRINHA, ARARIPINA = 1300086, 1300508, 2601102


def test_secas_s3_e_s4_geram_um_evento_por_municipio(secas):
    assert evento_de(secas, ACAUA)["severity"] == 4
    assert evento_de(secas, BETANIA)["severity"] == 4
    assert evento_de(secas, ANAMA)["severity"] == 4
    assert evento_de(secas, BARREIRINHA)["severity"] == 5  # linha S4


def test_secas_s2_gera_um_evento_por_uf_no_municipio_mais_central_da_lista(secas):
    """Piauí tem três municípios em S2 (e dois em S3, que têm evento próprio); Aroazes fica no meio deles."""
    piaui = evento_de(secas, ALTO_LONGA, AROAZES, AVELINO_LOPES)
    assert piaui["severity"] == 3 and piaui["crisis_type"] == "drought"
    assert piaui["lat"] == pytest.approx(-6.12, abs=0.1) and piaui["lon"] == pytest.approx(-41.85, abs=0.1)
    assert evento_de(secas, ARARIPINA)["severity"] == 3  # Pernambuco: um município só, um evento


def test_secas_so_entram_s2_a_s4_e_linha_ilegivel_nao_derruba_as_outras(secas):
    """O extrato traz ainda uma linha S1, uma sem ibge e uma com ibge fora da malha: 6 eventos, nenhum a mais."""
    assert len(secas) == 6


def test_secas_vence_no_dia_20_do_segundo_mes_depois_da_referencia(secas):
    """Referência 202611 (novembro): dezembro é o mês seguinte, janeiro de 2027 o segundo."""
    assert {e["expira_em"][:10] for e in secas} == {"2027-01-20"}


def test_secas_amostra_real_da_forma_ao_mapa(secas):
    confere_forma(secas, "secas")
