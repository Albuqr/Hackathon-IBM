"""Relatório do Gestor Regional (sprint regional-lote-1, contrato B): o pior item de cada grupo por lugar, os totais e a
linha da região, em JSON e em CSV.

Tudo pela API (TestClient), na mesma `cena` dos pedidos: `regional` cobre Porto Alegre, `regional2` está confirmado e não
cobre nada, e os abrigos `a` (origem) e `b` (destino) são de `gestor` e `gestor2`. O banco só é tocado para pôr a hora
em que um pedido foi recebido e o nome que a API não deixa gravar (começando com tab ou quebra de linha)."""
import csv
import io
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from . import test_pedidos
from .test_centros import admin, assumir, executar, novo_centro
from .test_cobertura import aprovar_sensivel
from .test_necessidades import pessoas
from .test_pedidos import (
    CPF,
    DOADOR,
    NOMES,
    POA,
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
CAMPOS_TOTAIS = {"pessoas", "capacidade", "pedidos"}
GRUPOS = ("sustento", "profissionais", "energia_mobilidade", "estrutura_ativos")
ESTADOS = ("abertos", "escalados", "aguardando_saida", "a_caminho", "recebidos")
SEM_PEDIDOS = dict.fromkeys(ESTADOS, 0)
# O contrato não fixa as colunas do CSV: estas seguem os campos do JSON, com o nome do grupo como a tela mostra.
CABECALHO = ["Tipo", "Nome", "Município", "UF", "Ativo", "Pessoas", "Capacidade",
             "Sustento status", "Sustento pior item", "Profissionais status", "Profissionais pior item",
             "Energia e Mobilidade status", "Energia e Mobilidade pior item",
             "Estrutura e Ativos status", "Estrutura e Ativos pior item",
             "Pedidos abertos", "Pedidos escalados", "Pedidos aguardando saída", "Pedidos a caminho", "Pedidos recebidos"]
STATUS = {None: "", "urgente": "Urgente", "precisa": "Precisa", "ok": "OK", "sobrando": "Sobrando"}
NOME_SIGILOSO = "Casa Abrigo Sigilosa Fictícia"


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


def tabela(r) -> tuple[list[str], list[dict]]:
    """Cabeçalho e linhas do CSV, lidos como uma planilha leria (BOM, ";" e aspas)."""
    linhas = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"), newline=""), delimiter=";"))
    cabecalho, *resto = linhas
    assert {len(x) for x in resto} == {len(cabecalho)}
    return cabecalho, [dict(zip(cabecalho, x)) for x in resto]


def pedidos(**quantos) -> dict:
    return {**SEM_PEDIDOS, **quantos}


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
    enviar_e_receber(c, 10, DOADOR, "colchoes")  # recebido agora
    test_pedidos.desfazer(c, c.gb, c.b, "colchoes")  # atendido: o gestor desfaz a própria marca
    marcar(c, c.gb, c.b, "cesta basica", "precisa")  # sem quantidade: sem pedido
    marcar(c, c.gb, c.b, "equipe de saude", "urgente", 2)  # aberto
    marcar(c, c.gb, c.b, "gasolina", "precisa")
    marcar(c, c.reg, c.centro, "ferramentas", "urgente", 5)  # o centro também pede
    return c


# ── 1. o que o JSON devolve ────────────────────────────────────────────
def test_resposta_tem_so_periodo_lugares_totais_e_regiao_com_a_lista_fechada_de_campos(mundo):
    r = relatorio(mundo, mundo.reg)
    assert set(r) == {"periodo", "lugares", "totais", "regiao"}
    assert set(r["periodo"]) == {"de", "ate"}
    assert [set(x) for x in r["lugares"]] == [CAMPOS_LUGAR] * 3
    assert {tuple(x["grupos"]) for x in r["lugares"]} == {GRUPOS}
    assert {tuple(g) for x in r["lugares"] for g in x["grupos"].values() if g} == {("status", "texto")}
    assert {tuple(x["pedidos"]) for x in r["lugares"]} == {ESTADOS}
    assert set(r["regiao"]) == {"abrigos", "urgentes", "pior"} and set(r["regiao"]["pior"]) == {"status", "texto", "abrigo"}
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


def test_cada_grupo_mostra_o_pior_item_por_escrito(mundo):
    c = mundo
    lugares = por_nome(relatorio(c, c.reg))
    assert lugares["Abrigo Destino Fictício"]["grupos"] == {
        "sustento": {"status": "urgente", "texto": "Água: pedido aberto"},
        "profissionais": {"status": "urgente", "texto": "Equipe de saúde: pedido aberto"},
        "energia_mobilidade": {"status": "precisa", "texto": "Gasolina: sem referência"},
        "estrutura_ativos": {"status": "precisa", "texto": "Cobertores: pedido aberto"}}
    origem = lugares["Abrigo Origem Fictício"]["grupos"]
    assert (origem["profissionais"], origem["energia_mobilidade"]) == (None, None)


def contar(c, uid, aid, nome_busca, quantidade):
    r = c.cli.put(f"/brasil/abrigos/{aid}/estoque/{test_pedidos.item(c, nome_busca)}/contagem", json={"quantidade": quantidade},
                  headers=como(uid))
    assert r.status_code == 200, r.text


def test_o_pior_do_grupo_e_o_de_pior_status_e_depois_o_que_cobre_menos(cena):
    c = cena
    pessoas(c, c.b, 10)
    contar(c, c.gb, c.b, "alimentos", 5)
    do_grupo = lambda: por_nome(relatorio(c, c.reg))["Abrigo Destino Fictício"]["grupos"]  # noqa: E731 -- lido várias vezes
    assert do_grupo()["sustento"] == {"status": None, "texto": "Alimentos: sem referência"}
    contar(c, c.gb, c.b, "agua", 300)
    assert do_grupo()["sustento"] == {"status": "precisa", "texto": "Água: 1 dia"}
    contar(c, c.gb, c.b, "cobertores", 9)
    contar(c, c.gb, c.b, "colchoes", 8)
    assert do_grupo()["estrutura_ativos"] == {"status": "precisa", "texto": "Colchões: 80%"}


def test_a_agua_do_relatorio_nao_muda_com_a_saude_das_pessoas(cena):
    """Só dias inteiros (ADR 0021): com o decimal daria para calcular quantas têm problema de saúde."""
    c = cena
    pessoas(c, c.b, 10)
    contar(c, c.gb, c.b, "agua", 300)
    antes = relatorio(c, c.reg)
    pessoas(c, c.b, 1, '["saude"]')
    depois = relatorio(c, c.reg)
    assert por_nome(depois)["Abrigo Destino Fictício"]["grupos"] == por_nome(antes)["Abrigo Destino Fictício"]["grupos"]
    assert depois["regiao"] == antes["regiao"]


def test_a_linha_da_regiao_tem_o_pior_item_e_quantos_abrigos_estao_urgentes(mundo):
    """Só os abrigos ativos: o centro não consome, e o inativo não tem ninguém para atender (P8)."""
    c = mundo
    assert relatorio(c, c.reg)["regiao"] == {
        "abrigos": 2, "urgentes": 1, "pior": {"status": "urgente", "texto": "Água: pedido aberto", "abrigo": "Abrigo Destino Fictício"}}
    executar(c, "UPDATE abrigos SET ativo=0 WHERE id=?", c.b)
    assert relatorio(c, c.reg)["regiao"] == {"abrigos": 1, "urgentes": 0, "pior": None}


def test_conta_os_pedidos_por_estado(mundo):
    c = mundo
    lugares = por_nome(relatorio(c, c.reg))
    assert lugares["Abrigo Origem Fictício"]["pedidos"] == SEM_PEDIDOS
    assert lugares["Abrigo Destino Fictício"]["pedidos"] == pedidos(abertos=2, escalados=1, a_caminho=1, recebidos=1)
    assert lugares["Centro Fictício Norte"]["pedidos"] == pedidos(abertos=1)


def test_o_envio_que_aguarda_a_saida_nao_conta_como_a_caminho(cena):
    c = cena
    marcar(c, c.ga, c.a, "agua", "sobrando", 500)
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    pid = pedido(c, c.gb, c.b, "agua", "aberto")["id"]
    assert enviar(c, c.reg, pid, 300, {"tipo": "abrigo", "abrigo_id": c.a}, sai=False).status_code == 200
    assert relatorio(c, c.reg)["totais"]["pedidos"] == pedidos(aguardando_saida=1)


def test_centro_tem_pessoas_e_capacidade_nulas_e_so_mostra_o_que_falta(mundo):
    centro = por_nome(relatorio(mundo, mundo.reg))["Centro Fictício Norte"]
    assert (centro["pessoas"], centro["capacidade"]) == (None, None)
    assert centro["grupos"] == {**dict.fromkeys(GRUPOS), "estrutura_ativos": {"status": "urgente", "texto": "Ferramentas: pedido aberto"}}


def test_totais_somam_pessoas_e_capacidade_so_dos_abrigos_e_pedidos_de_todos_os_lugares(mundo):
    assert relatorio(mundo, mundo.reg)["totais"] == {
        "pessoas": 3, "capacidade": 100,  # sem a capacidade 1 que o centro guarda
        "pedidos": pedidos(abertos=3, escalados=1, a_caminho=1, recebidos=1)}


def test_sem_municipio_coberto_a_lista_vem_vazia_e_os_totais_zerados(cena):
    r = relatorio(cena, cena.reg2)
    assert r["lugares"] == []
    assert r["totais"] == {"pessoas": 0, "capacidade": 0, "pedidos": SEM_PEDIDOS}
    assert r["regiao"] == {"abrigos": 0, "urgentes": 0, "pior": None}


# ── 2. quem aparece ────────────────────────────────────────────────────
def test_abrigo_assumido_por_outro_regional_sai_da_lista_e_dos_totais_so_para_o_outro(mundo):
    c = mundo
    cobrir(c.cli, c.reg2, POA)  # o município passa a ser dividido
    assert assumir(c, c.reg2, c.b).status_code == 200
    do_primeiro = relatorio(c, c.reg)
    assert [x["nome"] for x in do_primeiro["lugares"]] == ["Abrigo Origem Fictício", "Centro Fictício Norte"]
    assert do_primeiro["totais"] == {"pessoas": 2, "capacidade": 50, "pedidos": pedidos(abertos=1)}
    assert do_primeiro["regiao"] == {"abrigos": 1, "urgentes": 0, "pior": None}
    do_segundo = relatorio(c, c.reg2)
    assert [x["nome"] for x in do_segundo["lugares"]] == ["Abrigo Destino Fictício", "Abrigo Origem Fictício"]
    assert do_segundo["totais"]["pessoas"] == 3 and do_segundo["totais"]["pedidos"] == pedidos(abertos=2, escalados=1, a_caminho=1, recebidos=1)


def test_abrigo_sensivel_so_entra_com_aprovacao_valida_e_sem_ela_nao_entra_nem_nos_totais(cena):
    c = cena
    s = novo_abrigo(c.cli, c.ga, "poa", NOME_SIGILOSO, sensivel=True)
    chegar(c, c.ga, s, ("Elisa Fictícia Teste", "Mãe Fictícia Cinco", None))
    marcar(c, c.ga, s, "agua", "urgente", 100)
    sem_aprovacao = pedir(c, ROTA, c.reg)
    assert NOME_SIGILOSO not in sem_aprovacao.text
    assert sem_aprovacao.json()["totais"] == {"pessoas": 0, "capacidade": 100, "pedidos": SEM_PEDIDOS}

    aprovar_sensivel(c.cli, c.ids, c.reg, s)
    aprovado = relatorio(c, c.reg)
    assert por_nome(aprovado)[NOME_SIGILOSO]["pessoas"] == 1
    assert aprovado["totais"] == {"pessoas": 1, "capacidade": 150, "pedidos": pedidos(abertos=1)}
    assert aprovado["regiao"]["urgentes"] == 1 and sem_aprovacao.json()["regiao"]["urgentes"] == 0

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
    assert antigo == pedidos(abertos=2, escalados=1, a_caminho=1)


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


def test_csv_tem_o_cabecalho_uma_linha_por_lugar_a_de_total_e_a_da_regiao(mundo):
    cabecalho, linhas = tabela(baixar(mundo, mundo.reg))
    assert cabecalho == CABECALHO
    assert [x["Nome"] for x in linhas] == ["Abrigo Destino Fictício", "Abrigo Origem Fictício", "Centro Fictício Norte", "Total",
                                           "Região: 1 de 2 abrigos com item Urgente. Pior item: Água: pedido aberto (Abrigo Destino Fictício)"]
    assert (linhas[-2]["Pessoas"], linhas[-2]["Capacidade"]) == ("3", "100")


def test_csv_traz_o_mesmo_que_o_json_e_deixa_vazio_o_que_o_centro_nao_tem(mundo):
    c = mundo
    json = relatorio(c, c.reg)
    _, linhas = tabela(baixar(c, c.reg))

    def esperado(x: dict) -> list[str]:
        numeros = ["" if x[k] is None else str(x[k]) for k in ("pessoas", "capacidade")]
        piores = [x.get("grupos", {}).get(g) or {"status": None, "texto": ""} for g in GRUPOS]
        return numeros + [v for p in piores for v in (STATUS[p["status"]], p["texto"])] + [str(x["pedidos"][e]) for e in ESTADOS]

    assert [[x[k] for k in CABECALHO[5:]] for x in linhas[:-1]] == [esperado(x) for x in json["lugares"]] + [esperado(json["totais"])]
    centro = linhas[2]
    assert (centro["Pessoas"], centro["Capacidade"]) == ("", "")


def test_csv_tem_as_mesmas_regras_de_quem_aparece_e_de_periodo_invalido_do_json(mundo):
    c = mundo
    novo_abrigo(c.cli, c.ga, "poa", NOME_SIGILOSO, sensivel=True)  # sem aprovação
    cobrir(c.cli, c.reg2, POA)
    assert assumir(c, c.reg2, c.b).status_code == 200  # do outro Regional agora
    _, linhas = tabela(baixar(c, c.reg))
    assert [x["Nome"] for x in linhas] == ["Abrigo Origem Fictício", "Centro Fictício Norte", "Total",
                                           "Região: 0 de 1 abrigos com item Urgente. Pior item: nenhum em falta"]
    assert pedir(c, ROTA_CSV, c.reg, de="2026-12-10", ate="2026-12-09").status_code == 422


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
