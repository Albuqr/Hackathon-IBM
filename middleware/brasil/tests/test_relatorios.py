"""Relatório do Gestor Regional (sprint regional-lote-1, contrato B): contagens por lugar e totais, em JSON e em CSV.

Tudo pela API (TestClient), na mesma `cena` dos pedidos: `regional` cobre Porto Alegre, `regional2` está confirmado e não
cobre nada, e os abrigos `a` (origem) e `b` (destino) são de `gestor` e `gestor2`. O banco só é tocado para pôr a hora
em que um pedido foi recebido e o nome que a API não deixa gravar (começando com tab ou quebra de linha)."""
import csv
import io
import re
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from middleware.brasil import relatorios

from . import test_pedidos
from .test_centros import admin, assumir, executar, novo_centro
from .test_cobertura import aprovar_sensivel
from .test_pedidos import (
    CANOAS,
    CPF,
    DOADOR,
    NOMES,
    POA,
    PONTOS,
    cobrir,
    como,
    enviar,
    enviar_e_receber,
    escalar,
    historico,
    marcar,
    novo_abrigo,
    pedido,
)

cena = test_pedidos.cena  # a mesma cena dos pedidos

BRASILIA = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019
ROTA, ROTA_CSV = "/brasil/regional/relatorio", "/brasil/regional/relatorio.csv"
CAMPOS_LUGAR = {"id", "tipo", "nome", "municipio", "uf", "ativo", "pessoas", "capacidade", "grupos", "pedidos"}
CAMPOS_TOTAIS = {"pessoas", "capacidade", "grupos", "pedidos"}
GRUPOS = ("sustento", "profissionais", "energia_mobilidade", "estrutura_ativos")
NADA = {g: {"urgente": 0, "precisa": 0} for g in GRUPOS}
SEM_PEDIDOS = {"abertos": 0, "a_caminho": 0, "recebidos": 0}
# O contrato não fixa as colunas do CSV: estas seguem os campos do JSON, com o nome do grupo como a tela mostra.
CABECALHO = ["Tipo", "Nome", "Município", "UF", "Ativo", "Pessoas", "Capacidade",
             "Sustento urgente", "Sustento precisa", "Profissionais urgente", "Profissionais precisa",
             "Energia e Mobilidade urgente", "Energia e Mobilidade precisa",
             "Estrutura e Ativos urgente", "Estrutura e Ativos precisa",
             "Pedidos abertos agora", "Pedidos a caminho agora", "Pedidos recebidos no período"]
COLUNAS_DOS_GRUPOS = {"sustento": "Sustento", "profissionais": "Profissionais",
                      "energia_mobilidade": "Energia e Mobilidade", "estrutura_ativos": "Estrutura e Ativos"}
NOME_SIGILOSO = "Casa Abrigo Sigilosa Fictícia"
# A última linha do CSV: o que a tela diz na nota, com a hora em que o arquivo foi gerado (R5-4).
NOTA = re.compile(r"Gerado em (\d\d/\d\d/\d{4} \d\d:\d\d) \(horário de Brasília\)\. O período de (\d\d/\d\d/\d{4}) a "
                  r"(\d\d/\d\d/\d{4}) vale só para os pedidos recebidos; o resto é de agora\.")


# ── ajudantes ──────────────────────────────────────────────────────────
def pedir(c, rota, quem=None, **params):
    """GET como `quem`: um id de usuário, o nome de um perfil da cena ou None (sem login)."""
    uid = c.ids[quem] if isinstance(quem, str) else quem
    return c.cli.get(rota, params=params, headers=como(uid) if uid else {})


def relatorio(c, quem, **params) -> dict:
    r = pedir(c, ROTA, quem, **params)
    assert r.status_code == 200, r.text
    return r.json()


def baixar(c, quem, **params):
    r = pedir(c, ROTA_CSV, quem, **params)
    assert r.status_code == 200, r.text
    return r


def linhas_cruas(r) -> list[list[str]]:
    """As linhas do CSV, lidas como uma planilha leria (BOM, ";" e aspas), todas com o mesmo número de colunas."""
    linhas = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"), newline=""), delimiter=";"))
    assert {len(x) for x in linhas} == {len(linhas[0])}
    return linhas


def tabela(r) -> tuple[list[str], list[dict]]:
    """Cabeçalho e linhas de dados do CSV, sem a nota do fim (ver `nota`)."""
    cabecalho, *resto, ultima = linhas_cruas(r)
    assert NOTA.fullmatch(ultima[0]) and set(ultima[1:]) == {""}
    return cabecalho, [dict(zip(cabecalho, x)) for x in resto]


def nota(r) -> str:
    """O texto da última linha do CSV, a que explica o período e diz quando o arquivo foi gerado."""
    ultima = linhas_cruas(r)[-1]
    assert set(ultima[1:]) == {""}
    return ultima[0]


def por_nome(r: dict) -> dict:
    return {x["nome"]: x for x in r["lugares"]}


def chegar(c, gestor, aid, *pessoas) -> list[int]:
    """Registra a chegada de `pessoas` ((nome, mãe, cpf) cada uma) e devolve os ids."""
    corpo = {"pessoas": [{"nome": n, "nome_mae": m, **({"cpf": f} if f else {})} for n, m, f in pessoas]}
    r = c.cli.post(f"/brasil/abrigos/{aid}/chegadas", json=corpo, headers=como(gestor))
    assert r.status_code == 200, r.text
    return [p["id"] for p in r.json()["pessoas"]]


def sair(c, gestor, pessoa_id):
    assert c.cli.post(f"/brasil/abrigados/{pessoa_id}/saida", headers=como(gestor)).status_code == 200


def receber_em(c, pid, quando: str):
    """Põe a hora (UTC, como a API grava) em que o pedido foi recebido: a API só grava a hora de agora."""
    executar(c, "UPDATE pedidos SET recebido_em=? WHERE id=?", quando, pid)


def recebidos_de_agua(c) -> list[int]:
    return sorted(p["id"] for p in historico(c, c.gb, c.b, "agua") if p["estado"] == "recebido")


@pytest.fixture
def mundo(cena):
    """`a`: 3 chegaram e 1 saiu, só estoque que não é pedido. `b`: 1 pessoa e um pedido em cada estado. Um centro com 1
    pedido aberto. Nomes e CPF de abrigados ficam no banco para os testes de privacidade."""
    c = cena
    c.centro = novo_centro(c, c.reg)
    ids = chegar(c, c.ga, c.a, (NOMES[0], NOMES[1], CPF), (NOMES[2], NOMES[3], None), ("Carla Fictícia Teste", "Mãe Fictícia Três", None))
    sair(c, c.ga, ids[0])
    chegar(c, c.gb, c.b, ("Davi Fictício Teste", "Mãe Fictícia Quatro", None))
    marcar(c, c.ga, c.a, "agua", "sobrando", 500)
    marcar(c, c.ga, c.a, "cobertores", "ok", 5)
    marcar(c, c.gb, c.b, "agua", "urgente", 300)  # aberto
    marcar(c, c.gb, c.b, "cobertores", "precisa", 50)
    assert escalar(c, c.reg, pedido(c, c.gb, c.b, "cobertores", "aberto")["id"]).status_code == 200  # escalado
    marcar(c, c.gb, c.b, "alimentos", "urgente", 100)
    assert enviar(c, c.reg, pedido(c, c.gb, c.b, "alimentos", "aberto")["id"], 100, DOADOR).status_code == 200  # a caminho
    marcar(c, c.gb, c.b, "colchoes", "urgente", 10)
    enviar_e_receber(c, 10, DOADOR, "colchoes")  # recebido agora; o item volta a OK
    marcar(c, c.gb, c.b, "cesta basica", "precisa")  # sem quantidade: sem pedido
    marcar(c, c.gb, c.b, "equipe de saude", "urgente", 2)  # aberto
    marcar(c, c.gb, c.b, "gasolina", "precisa")
    marcar(c, c.reg, c.centro, "ferramentas", "urgente", 5)  # o centro também pede
    return c


# ── 1. o que o JSON devolve ────────────────────────────────────────────
def test_resposta_tem_so_periodo_lugares_totais_e_se_ha_municipios_com_a_lista_fechada_de_campos(mundo):
    r = relatorio(mundo, mundo.reg)
    assert set(r) == {"periodo", "lugares", "totais", "tem_municipios"}
    assert set(r["periodo"]) == {"de", "ate"}
    assert [set(x) for x in r["lugares"]] == [CAMPOS_LUGAR] * 3
    assert {tuple(x["grupos"]) for x in r["lugares"]} == {GRUPOS}
    assert {tuple(g) for x in r["lugares"] for g in x["grupos"].values()} == {("urgente", "precisa")}
    assert {tuple(x["pedidos"]) for x in r["lugares"]} == {("abertos", "a_caminho", "recebidos")}
    assert set(r["totais"]) == CAMPOS_TOTAIS


def test_cada_lugar_traz_id_tipo_nome_municipio_uf_e_ativo_na_ordem_do_painel(mundo):
    c = mundo
    r = relatorio(c, c.reg)
    assert [(x["id"], x["tipo"], x["nome"], x["municipio"], x["uf"], x["ativo"]) for x in r["lugares"]] == [
        (c.b, "abrigo", "Abrigo Destino Fictício", "Porto Alegre", "RS", True),
        (c.a, "abrigo", "Abrigo Origem Fictício", "Porto Alegre", "RS", True),
        (c.centro, "centro", "Centro Fictício Norte", "Porto Alegre", "RS", True)]
    painel = c.cli.get("/brasil/regional/painel", headers=como(c.reg)).json()
    assert [x["id"] for x in r["lugares"]] == [x["id"] for x in painel["abrigos"]] + [x["id"] for x in painel["centros"]]


def test_conta_pessoas_presentes_sem_quem_ja_saiu_e_a_capacidade_do_abrigo(mundo):
    c = mundo
    lugares = por_nome(relatorio(c, c.reg))
    assert (lugares["Abrigo Origem Fictício"]["pessoas"], lugares["Abrigo Origem Fictício"]["capacidade"]) == (2, 50)
    assert (lugares["Abrigo Destino Fictício"]["pessoas"], lugares["Abrigo Destino Fictício"]["capacidade"]) == (1, 50)


def test_conta_itens_urgentes_e_que_precisa_por_grupo_sem_somar_quantidades(mundo):
    c = mundo
    lugares = por_nome(relatorio(c, c.reg))
    assert lugares["Abrigo Origem Fictício"]["grupos"] == NADA  # OK e Sobrando não contam
    assert lugares["Abrigo Destino Fictício"]["grupos"] == {
        "sustento": {"urgente": 2, "precisa": 1},  # água (300 litros) e alimentos (100 kg) contam 1 cada; cesta básica
        "profissionais": {"urgente": 1, "precisa": 0},
        "energia_mobilidade": {"urgente": 0, "precisa": 1},
        "estrutura_ativos": {"urgente": 0, "precisa": 1}}  # os colchões chegaram e voltaram a OK


def test_conta_pedidos_abertos_com_escalados_a_caminho_e_recebidos(mundo):
    c = mundo
    lugares = por_nome(relatorio(c, c.reg))
    assert lugares["Abrigo Origem Fictício"]["pedidos"] == SEM_PEDIDOS
    assert lugares["Abrigo Destino Fictício"]["pedidos"] == {"abertos": 3, "a_caminho": 1, "recebidos": 1}  # água, cobertores escalado, equipe
    assert lugares["Centro Fictício Norte"]["pedidos"] == {"abertos": 1, "a_caminho": 0, "recebidos": 0}


def test_centro_tem_pessoas_e_capacidade_nulas_mas_conta_itens_e_pedidos(mundo):
    centro = por_nome(relatorio(mundo, mundo.reg))["Centro Fictício Norte"]
    assert (centro["pessoas"], centro["capacidade"]) == (None, None)
    assert centro["grupos"]["estrutura_ativos"] == {"urgente": 1, "precisa": 0}


def test_totais_somam_pessoas_e_capacidade_so_dos_abrigos_e_itens_e_pedidos_de_todos_os_lugares(mundo):
    assert relatorio(mundo, mundo.reg)["totais"] == {
        "pessoas": 3, "capacidade": 100,  # sem a capacidade 1 que o centro guarda
        "grupos": {"sustento": {"urgente": 2, "precisa": 1}, "profissionais": {"urgente": 1, "precisa": 0},
                   "energia_mobilidade": {"urgente": 0, "precisa": 1}, "estrutura_ativos": {"urgente": 1, "precisa": 1}},
        "pedidos": {"abertos": 4, "a_caminho": 1, "recebidos": 1}}


def test_sem_municipio_coberto_a_lista_vem_vazia_e_os_totais_zerados(cena):
    r = relatorio(cena, cena.reg2)
    assert r["lugares"] == [] and r["tem_municipios"] is False
    assert r["totais"] == {"pessoas": 0, "capacidade": 0, "grupos": NADA, "pedidos": SEM_PEDIDOS}


def test_tem_municipios_diz_se_o_regional_cobre_algum_municipio_mesmo_sem_lugar_na_visao(cena):
    """A tela só manda escolher municípios a quem não tem nenhum (R1-9): com municípios e sem lugares, a lista vem vazia."""
    c = cena
    assert relatorio(c, c.reg)["tem_municipios"] is True
    cobrir(c.cli, c.reg2, CANOAS)  # nenhum abrigo lá
    r = relatorio(c, c.reg2)
    assert (r["lugares"], r["tem_municipios"]) == ([], True)


def desativar(c, gestor, aid, nome):
    """O gestor desliga o abrigo pela edição ("Ativo, recebendo pessoas"), com os mesmos dados de `novo_abrigo`."""
    corpo = {"nome": nome, "endereco": "Rua de Teste, 1", **PONTOS["poa"], "capacidade": 50, "tipo": "temporario",
             "ativo": False, "sensivel": False}
    r = c.cli.put(f"/brasil/abrigos/{aid}", json=corpo, headers=como(gestor))
    assert r.status_code == 200 and r.json()["ativo"] is False, r.text


def test_total_de_vagas_nao_soma_abrigo_inativo(mundo):
    """Abrigo inativo recusa chegadas: as vagas dele não entram no total. As pessoas continuam lá e continuam contando."""
    c = mundo
    desativar(c, c.ga, c.a, "Abrigo Origem Fictício")
    r = relatorio(c, c.reg)
    origem = por_nome(r)["Abrigo Origem Fictício"]
    assert (origem["ativo"], origem["pessoas"], origem["capacidade"]) == (False, 2, 50)  # a linha do lugar não muda
    assert (r["totais"]["pessoas"], r["totais"]["capacidade"]) == (3, 50)  # só as vagas do `b`
    total = tabela(baixar(c, c.reg))[1][-1]
    assert (total["Nome"], total["Pessoas"], total["Capacidade"]) == ("Total", "3", "50")


# ── 2. quem aparece ────────────────────────────────────────────────────
def test_abrigo_assumido_por_outro_regional_sai_da_lista_e_dos_totais_so_para_o_outro(mundo):
    c = mundo
    cobrir(c.cli, c.reg2, POA)  # o município passa a ser dividido
    assert assumir(c, c.reg2, c.b).status_code == 200
    do_primeiro = relatorio(c, c.reg)
    assert [x["nome"] for x in do_primeiro["lugares"]] == ["Abrigo Origem Fictício", "Centro Fictício Norte"]
    assert do_primeiro["totais"] == {"pessoas": 2, "capacidade": 50, "grupos": {**NADA, "estrutura_ativos": {"urgente": 1, "precisa": 0}},
                                     "pedidos": {"abertos": 1, "a_caminho": 0, "recebidos": 0}}
    do_segundo = relatorio(c, c.reg2)
    assert [x["nome"] for x in do_segundo["lugares"]] == ["Abrigo Destino Fictício", "Abrigo Origem Fictício"]
    assert do_segundo["totais"]["pessoas"] == 3 and do_segundo["totais"]["pedidos"] == {"abertos": 3, "a_caminho": 1, "recebidos": 1}


def test_abrigo_sensivel_so_entra_com_aprovacao_valida_e_sem_ela_nao_entra_nem_nos_totais(cena):
    c = cena
    s = novo_abrigo(c.cli, c.ga, "poa", NOME_SIGILOSO, sensivel=True)
    chegar(c, c.ga, s, ("Elisa Fictícia Teste", "Mãe Fictícia Cinco", None))
    marcar(c, c.ga, s, "agua", "urgente", 100)
    sem_aprovacao = pedir(c, ROTA, c.reg)
    assert NOME_SIGILOSO not in sem_aprovacao.text
    assert sem_aprovacao.json()["totais"] == {"pessoas": 0, "capacidade": 100, "grupos": NADA, "pedidos": SEM_PEDIDOS}

    aprovar_sensivel(c.cli, c.ids, c.reg, s)
    aprovado = relatorio(c, c.reg)
    assert por_nome(aprovado)[NOME_SIGILOSO]["pessoas"] == 1
    assert aprovado["totais"] == {"pessoas": 1, "capacidade": 150, "grupos": {**NADA, "sustento": {"urgente": 1, "precisa": 0}},
                                  "pedidos": {"abertos": 1, "a_caminho": 0, "recebidos": 0}}

    assert c.cli.post(f"/brasil/admin/sensiveis/{c.reg}/{s}/revogar", headers=como(admin(c))).status_code == 200
    assert NOME_SIGILOSO not in pedir(c, ROTA, c.reg).text


def test_nenhum_nome_de_abrigado_nem_da_mae_nem_cpf_sai_no_json_nem_no_csv(mundo):
    c = mundo
    tudo = pedir(c, ROTA, c.reg).text + baixar(c, c.reg).content.decode("utf-8-sig")
    assert [d for d in (*NOMES, "Carla Fictícia Teste", "Davi Fictício Teste", "Mãe Fictícia Três", "Mãe Fictícia Quatro",
                        CPF, "123.456.789-09") if d in tudo] == []


@pytest.mark.parametrize("rota", [ROTA, ROTA_CSV])
@pytest.mark.parametrize("perfil,status", [("regional_pendente", 403), ("admin", 403), ("gestor", 403), ("ong", 403),
                                           ("voluntario", 403), (None, 401)])
def test_so_regional_confirmado_le_o_relatorio(cena, rota, perfil, status):
    assert pedir(cena, rota, perfil).status_code == status


# ── 3. o período ───────────────────────────────────────────────────────
def hoje() -> date:
    return datetime.now(BRASILIA).date()


def em_utc(quando: datetime) -> str:
    return quando.astimezone(UTC).isoformat()


def test_sem_datas_o_periodo_sao_os_ultimos_7_dias_com_hoje_e_os_dois_extremos_contam(cena):
    c = cena
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    for _ in range(3):
        enviar_e_receber(c, 100, DOADOR)
    meio_dia = datetime.now(BRASILIA).replace(hour=12, minute=0, second=0, microsecond=0)
    primeiro, segundo, _agora = recebidos_de_agua(c)
    receber_em(c, primeiro, em_utc(meio_dia - timedelta(days=7)))
    receber_em(c, segundo, em_utc(meio_dia - timedelta(days=6)))  # o terceiro ficou com a hora de agora
    antes = hoje()
    r = relatorio(c, c.reg)
    depois = hoje()
    assert r["periodo"]["ate"] in {antes.isoformat(), depois.isoformat()}
    assert r["periodo"]["de"] == (date.fromisoformat(r["periodo"]["ate"]) - timedelta(days=6)).isoformat()
    assert por_nome(r)["Abrigo Destino Fictício"]["pedidos"]["recebidos"] == 2  # hoje e o primeiro dia; o de 7 dias atrás não


@pytest.fixture
def recebidos_nas_viradas(cena):
    """Quatro recebimentos em volta da meia-noite de Brasília (UTC-3), que não é a do UTC."""
    c = cena
    marcar(c, c.gb, c.b, "agua", "urgente", 500)
    for _ in range(4):
        enviar_e_receber(c, 100, DOADOR)
    for pid, quando in zip(recebidos_de_agua(c), (
            "2026-12-05T02:59:00+00:00",  # 04/12 23:59 em Brasília
            "2026-12-05T03:00:00+00:00",  # 05/12 00:00
            "2026-12-06T02:30:00+00:00",  # 05/12 23:30, já 06/12 no UTC
            "2026-12-06T03:30:00+00:00")):  # 06/12 00:30: no mesmo dia do UTC que o anterior, em outro dia de Brasília
        receber_em(c, pid, quando)
    return c


@pytest.mark.parametrize("de,ate,recebidos", [
    ("2026-12-05", "2026-12-05", 2),  # 00:00 e 23:30 de Brasília; fora o 23:59 do dia 4 e o 00:30 do dia 6
    ("2026-12-04", "2026-12-04", 1),
    ("2026-12-06", "2026-12-06", 1),
    ("2026-12-04", "2026-12-06", 4),  # os dois extremos entram
    ("2026-12-07", "2026-12-09", 0)])
def test_recebido_cai_no_dia_do_horario_de_brasilia_e_os_dois_extremos_entram(recebidos_nas_viradas, de, ate, recebidos):
    c = recebidos_nas_viradas
    r = relatorio(c, c.reg, de=de, ate=ate)
    assert r["periodo"] == {"de": de, "ate": ate}
    assert por_nome(r)["Abrigo Destino Fictício"]["pedidos"]["recebidos"] == recebidos
    assert r["totais"]["pedidos"]["recebidos"] == recebidos


def test_abertos_e_a_caminho_sao_de_agora_e_nao_mudam_com_o_periodo(mundo):
    c = mundo
    antigo = por_nome(relatorio(c, c.reg, de="2020-01-01", ate="2020-01-31"))["Abrigo Destino Fictício"]["pedidos"]
    assert antigo == {"abertos": 3, "a_caminho": 1, "recebidos": 0}


@pytest.mark.parametrize("params", [
    {"de": "2026-12-10", "ate": "2026-12-09"},
    {"de": "2026-02-30", "ate": "2026-03-01"},
    {"de": "2026-12-01", "ate": "2026-13-01"},
    {"de": "05/12/2026", "ate": "06/12/2026"},
    {"de": "ontem", "ate": "hoje"},
    {"de": "2026-01-01", "ate": "2027-03-01"}])  # mais de 366 dias
def test_periodo_invertido_data_invalida_ou_acima_de_366_dias_da_422(cena, params):
    assert pedir(cena, ROTA, cena.reg, **params).status_code == 422


def test_periodo_de_366_dias_ainda_vale(cena):
    r = relatorio(cena, cena.reg, de="2026-01-01", ate="2026-12-31")
    assert r["periodo"] == {"de": "2026-01-01", "ate": "2026-12-31"}


# ── 4. o CSV ───────────────────────────────────────────────────────────
def test_csv_vem_como_anexo_em_utf8_com_o_periodo_no_nome_do_arquivo(mundo):
    r = baixar(mundo, mundo.reg, de="2026-12-01", ate="2026-12-07")
    assert r.headers["content-type"].lower().replace(" ", "") == "text/csv;charset=utf-8"
    assert r.headers["content-disposition"].replace('"', "") == "attachment; filename=relatorio-regional-2026-12-01-2026-12-07.csv"


def test_csv_sem_datas_usa_o_periodo_padrao_no_nome_do_arquivo(mundo):
    r = baixar(mundo, mundo.reg)
    periodo = relatorio(mundo, mundo.reg)["periodo"]
    assert r.headers["content-disposition"].replace('"', "") == f"attachment; filename=relatorio-regional-{periodo['de']}-{periodo['ate']}.csv"


def test_csv_comeca_com_bom_utf8_e_separa_as_colunas_por_ponto_e_virgula(mundo):
    conteudo = baixar(mundo, mundo.reg).content
    assert conteudo.startswith(b"\xef\xbb\xbf")
    assert conteudo[3:].decode("utf-8").splitlines()[0] == ";".join(CABECALHO)


def test_csv_tem_o_cabecalho_uma_linha_por_lugar_e_a_linha_de_total_no_fim(mundo):
    cabecalho, linhas = tabela(baixar(mundo, mundo.reg))
    assert cabecalho == CABECALHO
    assert [x["Nome"] for x in linhas] == ["Abrigo Destino Fictício", "Abrigo Origem Fictício", "Centro Fictício Norte", "Total"]
    assert (linhas[-1]["Pessoas"], linhas[-1]["Capacidade"]) == ("3", "100")


def test_csv_traz_os_mesmos_numeros_do_json_e_deixa_vazio_o_que_o_centro_nao_tem(mundo):
    c = mundo
    json = relatorio(c, c.reg)
    _, linhas = tabela(baixar(c, c.reg))

    def numeros(x: dict) -> list[str]:
        return [x["Pessoas"], x["Capacidade"]] + [x[f"{nome} {s}"] for g, nome in COLUNAS_DOS_GRUPOS.items()
                                                  for s in ("urgente", "precisa")] + [x["Pedidos abertos agora"], x["Pedidos a caminho agora"],
                                                                                    x["Pedidos recebidos no período"]]

    def vazio(v) -> str:
        return "" if v is None else str(v)

    def esperado(x: dict) -> list[str]:
        return [vazio(x["pessoas"]), vazio(x["capacidade"])] + [str(x["grupos"][g][s]) for g in GRUPOS for s in ("urgente", "precisa")] + [
            str(x["pedidos"]["abertos"]), str(x["pedidos"]["a_caminho"]), str(x["pedidos"]["recebidos"])]

    assert [numeros(x) for x in linhas] == [esperado(x) for x in json["lugares"]] + [esperado(json["totais"])]
    centro = linhas[2]
    assert (centro["Pessoas"], centro["Capacidade"]) == ("", "")


def test_csv_tem_as_mesmas_regras_de_quem_aparece_e_de_periodo_invalido_do_json(mundo):
    c = mundo
    novo_abrigo(c.cli, c.ga, "poa", NOME_SIGILOSO, sensivel=True)  # sem aprovação
    cobrir(c.cli, c.reg2, POA)
    assert assumir(c, c.reg2, c.b).status_code == 200  # do outro Regional agora
    _, linhas = tabela(baixar(c, c.reg))
    assert [x["Nome"] for x in linhas] == ["Abrigo Origem Fictício", "Centro Fictício Norte", "Total"]
    assert pedir(c, ROTA_CSV, c.reg, de="2026-12-10", ate="2026-12-09").status_code == 422


def test_csv_termina_com_a_nota_do_periodo_e_a_hora_em_que_foi_gerado(mundo):
    """O arquivo circula fora do app: diz, como a tela, que o período vale só para os recebidos e quando foi gerado (R5-4)."""
    antes = datetime.now(BRASILIA).replace(second=0, microsecond=0)
    r = baixar(mundo, mundo.reg, de="2026-11-25", ate="2026-12-01")
    depois = datetime.now(BRASILIA)
    gerado, de, ate = NOTA.fullmatch(nota(r)).groups()
    assert (de, ate) == ("25/11/2026", "01/12/2026")
    assert antes <= datetime.strptime(gerado, "%d/%m/%Y %H:%M").replace(tzinfo=BRASILIA) <= depois
    assert linhas_cruas(r)[-2][1] == "Total"  # a nota vem depois do total, com as mesmas colunas


def test_em_csv_escreve_a_hora_de_geracao_em_brasilia_mesmo_se_vier_em_utc():
    r = {"periodo": {"de": "2026-12-01", "ate": "2026-12-07"}, "lugares": [],
         "totais": {"pessoas": 0, "capacidade": 0, "grupos": NADA, "pedidos": SEM_PEDIDOS}}
    texto = relatorios.em_csv(r, datetime(2026, 12, 8, 2, 5, tzinfo=UTC)).decode("utf-8-sig")
    *_, ultima = list(csv.reader(io.StringIO(texto, newline=""), delimiter=";"))
    esperado = ("Gerado em 07/12/2026 23:05 (horário de Brasília). O período de 01/12/2026 a 07/12/2026 vale só para "
                "os pedidos recebidos; o resto é de agora.")
    assert ultima == [esperado] + [""] * (len(CABECALHO) - 1)


@pytest.mark.parametrize("nome", ["=1+1", "+1+1", "-2+3", "@SOMA(A1)", '=HYPERLINK("http://exemplo.invalido";"a")',
                                  "\t=1+1", "\n=1+1"])
def test_csv_poe_apostrofo_na_frente_do_nome_que_a_planilha_leria_como_formula(cena, nome):
    c = cena
    executar(c, "UPDATE abrigos SET nome=? WHERE id=?", nome, c.a)  # tab e quebra de linha a API tira do começo do nome
    _, linhas = tabela(baixar(c, c.reg))
    assert f"'{nome}" in [x["Nome"] for x in linhas]


def test_csv_nao_mexe_no_nome_com_esses_sinais_no_meio_e_o_json_guarda_o_nome_como_esta(cena):
    c = cena
    executar(c, "UPDATE abrigos SET nome=? WHERE id=?", "=1+1", c.a)
    executar(c, "UPDATE abrigos SET nome=? WHERE id=?", "Norte-Sul + Anexo @ 2", c.b)
    nomes_do_csv = [x["Nome"] for x in tabela(baixar(c, c.reg))[1]]
    assert {"'=1+1", "Norte-Sul + Anexo @ 2"} <= set(nomes_do_csv)
    assert {"=1+1", "Norte-Sul + Anexo @ 2"} == {x["nome"] for x in relatorio(c, c.reg)["lugares"]}


def test_csv_guarda_entre_aspas_o_nome_com_ponto_e_virgula_e_aspas(cena):
    c = cena
    nome = 'Abrigo "Esperança"; Anexo'
    executar(c, "UPDATE abrigos SET nome=? WHERE id=?", nome, c.a)
    r = baixar(c, c.reg)
    assert '"Abrigo ""Esperança""; Anexo"' in r.content.decode("utf-8-sig")
    assert nome in [x["Nome"] for x in tabela(r)[1]]
