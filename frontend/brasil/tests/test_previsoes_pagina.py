"""Tela de Previsões (V1-14, AD1-7, AD1-8 e AD1-V1): tipo em português, uma frase só no topo, uma mensagem só no vazio,
cartões no celular e aviso de falha quando a API não responde."""
import re

FRASE = "nos próximos 7–30 dias"
VAZIO = "Ainda não há histórico suficiente"
TEXTO_LOCAL = "1 município com risco de nova crise nos próximos 7–30 dias, pela recorrência dos últimos 30 dias."
LINHA = {"municipio_ibge": 4314902, "municipio": "Porto Alegre", "uf": "RS", "tipo": "hydrological",
         "tipo_nome": "Hidrológico", "dias_com_crise": 4, "severidade_max": 4.0, "probabilidade": "baixa",
         "horizonte": "7–30 dias", "acao": "Preparar resposta ao evento hidrológico: pré-cadastrar voluntários e insumos na região."}


def _pagina(front, logar, resposta, papel="admin"):
    cli, api = front
    logar(cli, papel, uid=3)
    api.respostas[("GET", "/previsoes")] = resposta
    r = cli.get("/brasil/previsoes")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    return html[html.index("<h1>Previsões de risco</h1>"):]


def test_tipo_em_portugues_e_uma_frase_so_no_topo(front, logar):
    html = _pagina(front, logar, (200, {"dados": [LINHA], "texto": TEXTO_LOCAL, "avisos": [], "provedor": "local"}))
    assert "Hidrológico" in html and "hydrological" not in html
    assert html.count(FRASE) == 1 and TEXTO_LOCAL in html
    assert VAZIO not in html and "gerado por: local" in html


def test_tipo_desconhecido_mostra_o_codigo(front, logar):
    html = _pagina(front, logar, (200, {"dados": [LINHA | {"tipo": "outro", "tipo_nome": None}], "texto": TEXTO_LOCAL,
                                        "avisos": [], "provedor": "local"}))
    assert "<td data-rotulo=\"Tipo\">outro</td>" in html


def test_tabela_vira_cartoes_no_celular_com_o_rotulo_de_cada_celula(front, logar):
    html = _pagina(front, logar, (200, {"dados": [LINHA, LINHA | {"municipio": "Pelotas"}], "texto": TEXTO_LOCAL,
                                        "avisos": [], "provedor": "local"}))
    assert 'class="tabela tabela-cartoes"' in html
    tds = re.findall(r"<td[^>]*>", html)
    assert len(tds) == 12
    rotulos = ["Município", "Tipo", "Dias com crise", "Sev. máx.", "Probabilidade", "Ação preventiva"]
    assert [re.search(r'data-rotulo="([^"]+)"', td).group(1) for td in tds] == rotulos * 2
    assert re.findall(r"<th>([^<]+)</th>", html) == rotulos


def test_sem_dados_uma_mensagem_so(front, logar):
    html = _pagina(front, logar, (200, {"dados": [], "texto": "Sem recorrência suficiente nos últimos 30 dias para prever riscos.",
                                        "avisos": [], "provedor": "local"}))
    assert html.count(FRASE) == 1 and "Municípios com risco de nova crise nos próximos 7–30 dias." in html
    assert "Sem recorrência suficiente" not in html  # o texto do agente diria o mesmo que o vazio
    assert html.count(VAZIO) == 1 and "<table" not in html


def test_com_a_api_fora_avisa_a_falha_e_nao_diz_que_falta_historico(front, logar):
    """AD1-V1: a rota (F0) passa `erro`; o cartão mostra só o aviso."""
    html = _pagina(front, logar, (503, {"detail": "API indisponível: x"}), papel="volunteer")
    assert re.search(r'<p class="aviso" role="status">Não deu para carregar as previsões agora\. Tente de novo\.</p>', html)
    assert VAZIO not in html and "gerado por" not in html and "API indisponível" not in html and "<table" not in html
    assert html.count(FRASE) == 1


def test_api_no_ar_e_lista_vazia_continua_dizendo_que_falta_historico(front, logar):
    html = _pagina(front, logar, (200, {"dados": [], "texto": "", "avisos": [], "provedor": "local"}), papel="org")
    assert VAZIO in html and "Não deu para carregar" not in html and "gerado por: local" in html
