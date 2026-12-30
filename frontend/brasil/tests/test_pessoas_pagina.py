"""Página de pessoas do abrigo (/brasil/abrigo/<id>/pessoas) com a API simulada: o Voltar e a lotação."""
import re

ABRIGO = {"id": 4, "gestor_id": 9, "nome": "Ginásio Fictício", "endereco": "Rua de Teste, 1", "lat": -30.03, "lon": -51.22,
          "municipio_ibge": 4314902, "municipio": "Porto Alegre", "uf": "RS", "capacidade": 120, "tipo": "temporario",
          "ativo": True, "sensivel": False, "verificado": False, "verificado_em": None, "crises": []}


def test_voltar_leva_ao_painel_do_mesmo_abrigo(front, logar):
    """O gestor com mais de um abrigo volta ao abrigo de onde veio, não ao primeiro da lista."""
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [{**ABRIGO, "id": 5, "nome": "Escola Fictícia"}, ABRIGO])
    html = cli.get("/brasil/abrigo/4/pessoas").get_data(as_text=True)
    volta = re.search(r'<a class="voltar" href="([^"]+)">‹ Meus abrigos</a>', html)
    assert volta and volta.group(1) == "/brasil/abrigo?abrigo=4"


def test_lotacao_com_separador_de_milhar(front, logar):
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [{**ABRIGO, "capacidade": 12000, "presentes": 1500}])
    html = cli.get("/brasil/abrigo/4/pessoas").get_data(as_text=True)
    assert '<b id="lot-num">1.500 de 12.000</b>' in html
    api.respostas[("GET", "/abrigos")] = (200, [{**ABRIGO, "capacidade": 1000, "presentes": 2500}])
    html = cli.get("/brasil/abrigo/4/pessoas").get_data(as_text=True)
    assert "2.500 de 1.000" in html and "Acima da capacidade: 1.500 pessoas a mais." in html


def test_titulo_da_lista_recebe_o_foco_depois_da_saida(front, logar):
    """Depois de uma saída a linha some; o foco vai para o título da lista, que precisa aceitar foco por script."""
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("GET", "/abrigos")] = (200, [ABRIGO])
    html = cli.get("/brasil/abrigo/4/pessoas").get_data(as_text=True)
    assert '<h2 id="t-presentes" tabindex="-1">Quem está no abrigo</h2>' in html
