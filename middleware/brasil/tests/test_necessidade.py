"""A conta da cobertura (ADR 0019): módulo puro, sem banco e sem relógio próprio. Os números esperados vêm do handoff."""
from datetime import datetime, timedelta, timezone

import pytest

from middleware.brasil.necessidade import Estadia, Regra, calcular, consumo_dia, estimar, pior, um_decimal

AGORA = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
AGUA = Regra("consumo_dia", "pessoa", taxa=15, extra_saude=5, margem=0.2)
COLCHAO = Regra("por_pessoa", "pessoa", taxa=1)
DIESEL = Regra("consumo_dia", "abrigo", taxa=100, margem=0.2)


def dias(n):
    return timedelta(days=n)


# ── o critério de aceite do handoff ──
def test_agua_de_60_pessoas_com_6_de_saude():
    c = calcular(AGUA, 1500, presentes=60, com_extra=6)
    assert consumo_dia(AGUA, 60, 6) == pytest.approx(1116)
    assert um_decimal(c.dias) == 1.3
    assert c.status == "precisa"
    assert c.alvo == pytest.approx(7812)
    assert c.sugestao == 6320


@pytest.mark.parametrize("quantos_dias, status", [
    (0, "urgente"), (0.99, "urgente"), (1, "precisa"), (2.99, "precisa"), (3, "ok"), (7, "ok"), (7.01, "sobrando")])
def test_limites_em_dias(quantos_dias, status):
    assert calcular(AGUA, quantos_dias * 1116, 60, 6).status == status


@pytest.mark.parametrize("unidades, status", [
    (0, "urgente"), (79, "urgente"), (80, "precisa"), (99, "precisa"), (100, "ok"), (120, "ok"), (121, "sobrando")])
def test_limites_por_pessoa(unidades, status):
    c = calcular(COLCHAO, unidades, presentes=100, com_extra=0)
    assert c.status == status
    assert c.dias is None and c.parte == pytest.approx(unidades / 100)


def test_a_margem_nao_vale_para_item_por_pessoa():
    com_margem = Regra("por_pessoa", "pessoa", taxa=1, margem=0.2)
    assert calcular(com_margem, 100, 100, 0).status == "ok"


@pytest.mark.parametrize("presentes, com_extra", [(1, 0), (7, 3), (33, 1), (61, 7), (199, 23)])
@pytest.mark.parametrize("quantos_dias, status", [(1, "precisa"), (3, "ok"), (7, "ok")])
def test_o_limite_exato_nao_escorrega_no_arredondamento(presentes, com_extra, quantos_dias, status):
    estoque = consumo_dia(AGUA, presentes, com_extra) * quantos_dias
    assert calcular(AGUA, estoque, presentes, com_extra).status == status


def test_o_numero_na_tela_e_arredondado_para_baixo():
    assert um_decimal(0.97) == 0.9  # nunca "1 dia" num item Urgente
    assert um_decimal(3.0) == 3.0
    assert um_decimal(2.3) == 2.3


def test_combustivel_usa_o_consumo_do_abrigo_e_nao_as_pessoas():
    assert consumo_dia(DIESEL, presentes=0, com_extra=0) == pytest.approx(120)
    assert calcular(DIESEL, 240, presentes=0, com_extra=0).status == "precisa"


@pytest.mark.parametrize("regra, estoque, presentes", [
    pytest.param(Regra("consumo_dia", "pessoa", taxa=None), 100, 10, id="alimentos-sem-taxa"),
    pytest.param(Regra("consumo_dia", "abrigo", taxa=None), 100, 10, id="combustivel-sem-consumo"),
    pytest.param(Regra("por_pessoa", "pessoa", taxa=None), 100, 10, id="roupas-sem-taxa"),
    pytest.param(AGUA, None, 10, id="nunca-contado"),
    pytest.param(AGUA, 100, 0, id="ninguem-registrado"),
    pytest.param(COLCHAO, 100, 0, id="colchao-sem-ninguem"),
    pytest.param(Regra("so_pedido", None, taxa=None), 100, 10, id="so-pedido"),
])
def test_sem_conta_possivel_nao_ha_status_calculado(regra, estoque, presentes):
    assert calcular(regra, estoque, presentes, 0) is None


# ── sugestão ──
@pytest.mark.parametrize("estoque, sugestao", [(0, 7820), (1500, 6320), (3000, 4820)])
def test_sugestao_leva_a_7_dias_de_10_em_10(estoque, sugestao):
    assert calcular(AGUA, estoque, 60, 6).sugestao == sugestao


def test_sugestao_desconta_o_que_ja_esta_vindo():
    assert calcular(AGUA, 1500, 60, 6, vindo=2000).sugestao == 4320
    assert calcular(AGUA, 1500, 60, 6, vindo=9000).sugestao == 0


def test_sugestao_pequena_arredonda_de_1_em_1():
    assert calcular(COLCHAO, 48, 60, 0).sugestao == 12
    assert calcular(Regra("por_pessoa", "pessoa", taxa=1.5), 0, 5, 0).sugestao == 8


def test_ok_e_sobrando_nao_sugerem_pedido():
    assert calcular(AGUA, 4 * 1116, 60, 6).sugestao == 0
    assert calcular(AGUA, 9 * 1116, 60, 6).sugestao == 0


# ── estimativa ──
def test_a_estimativa_desconta_o_consumo_desde_a_contagem():
    casa = [Estadia(AGORA - dias(30), None, extra=n < 6) for n in range(60)]
    assert estimar(AGUA, 1500, AGORA - dias(1), AGORA, casa) == pytest.approx(384)
    assert estimar(AGUA, 1500, AGORA - timedelta(hours=12), AGORA, casa) == pytest.approx(942)
    assert estimar(AGUA, 1500, AGORA, AGORA, casa) == 1500


def test_quem_chegou_ou_saiu_no_meio_so_consome_enquanto_esta():
    contagem = AGORA - dias(2)
    regra = Regra("consumo_dia", "pessoa", taxa=10)
    pessoas = [
        Estadia(AGORA - dias(9), None),               # 2 dias: 20
        Estadia(AGORA - dias(1), None),               # 1 dia: 10
        Estadia(AGORA - dias(9), AGORA - dias(1.5)),  # meio dia: 5
        Estadia(AGORA - dias(9), AGORA - dias(3)),    # saiu antes da contagem: 0
        Estadia(AGORA + dias(1), None),               # ainda não chegou: 0
    ]
    assert estimar(regra, 100, contagem, AGORA, pessoas) == pytest.approx(65)


def test_a_estimativa_nunca_fica_negativa():
    assert estimar(DIESEL, 100, AGORA - dias(5), AGORA, []) == 0


def test_relogio_atrasado_nao_cria_estoque():
    assert estimar(DIESEL, 100, AGORA + dias(1), AGORA, []) == 100
    assert estimar(AGUA, 100, AGORA + dias(1), AGORA, [Estadia(AGORA - dias(9), None)]) == 100


@pytest.mark.parametrize("regra", [COLCHAO, Regra("consumo_dia", "pessoa", taxa=None), Regra("so_pedido", None, None)])
def test_o_que_nao_se_consome_por_dia_fica_como_foi_contado(regra):
    assert estimar(regra, 80, AGORA - dias(5), AGORA, [Estadia(AGORA - dias(9), None)]) == 80


# ── aumentar a urgência ──
@pytest.mark.parametrize("calculado, marcado, vale", [
    ("ok", "urgente", "urgente"), ("urgente", "ok", "urgente"), ("sobrando", None, "sobrando"),
    (None, "precisa", "precisa"), (None, None, None)])
def test_vale_o_pior_entre_o_calculado_e_o_marcado(calculado, marcado, vale):
    assert pior(calculado, marcado) == vale
