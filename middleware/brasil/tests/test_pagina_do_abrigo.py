"""A página do abrigo para o Regional (ADR 0021): só leitura, no escopo dele, sem dado que diga a saúde das pessoas. Na `cena`
do test_pedidos, com o relógio injetado."""
import pytest

from middleware.brasil.cartoes import cobertura

from . import test_envio_com_saida, test_pedidos
from .test_centros import novo_centro
from .test_necessidades import pessoas
from .test_pedidos import CANOAS, cobrir, como, item, marcar

cena, c = test_pedidos.cena, test_envio_com_saida.c


def pagina(c, aid, uid=None):
    return c.cli.get(f"/brasil/regional/abrigos/{aid}", headers=como(uid or c.reg))


def contar(c, uid, aid, nome_busca, quantidade):
    r = c.cli.put(f"/brasil/abrigos/{aid}/estoque/{item(c, nome_busca)}/contagem", json={"quantidade": quantidade}, headers=como(uid))
    assert r.status_code == 200, r.text


def do_item(c, aid, nome) -> dict:
    [x] = [x for x in pagina(c, aid).json()["itens"] if x["nome"] == nome]
    return x


def conta(**extra):
    return {"parte": None, "dias": None, "extra_saude": 0, "status_calculado": None, **extra}


@pytest.mark.parametrize("dias,status,texto", [(0.9, "urgente", "menos de 1 dia"), (1.3, "precisa", "1 dia"), (2.9, "precisa", "2 dias"),
                                               (7.0, "ok", "7 dias"), (7.0, "sobrando", "mais de 7 dias"), (13.4, "sobrando", "mais de 7 dias")])
def test_onde_a_saude_muda_o_consumo_so_vao_dias_inteiros(dias, status, texto):
    assert cobertura(conta(dias=dias, extra_saude=5, status_calculado=status)) == texto


def test_onde_a_saude_nao_entra_na_conta_vai_o_numero_da_tela_do_gestor():
    assert cobertura(conta(dias=1.3)) == "1,3 dia"
    assert cobertura(conta(dias=12.0)) == "12 dias"
    assert cobertura(conta(parte=0.809)) == "80%"  # para baixo
    assert cobertura(conta(parte=1.0)) == "100%"
    assert cobertura(conta()) is None


def test_a_agua_vem_sem_estoque_e_os_colchoes_com(c):
    pessoas(c, c.b, 10)
    contar(c, c.gb, c.b, "agua", 300)
    contar(c, c.gb, c.b, "colchoes", 8)
    agua, colchoes = do_item(c, c.b, "Água"), do_item(c, c.b, "Colchões")
    assert (agua["cobertura"], agua["estoque"], agua["status"]) == ("1 dia", None, "precisa")
    assert (colchoes["cobertura"], colchoes["estoque"], colchoes["status"]) == ("80%", 8, "precisa")


def test_a_pagina_e_uma_lista_fechada_e_nao_muda_com_a_saude_das_pessoas(c):
    pessoas(c, c.b, 10)
    contar(c, c.gb, c.b, "agua", 300)
    antes = pagina(c, c.b).json()
    assert set(antes["itens"][0]) == {"id", "nome", "grupo", "unidade", "tipo_item", "status", "contado_em", "precisa_contar",
                                      "pedida", "cobertura", "estoque"}
    assert set(antes) == {"id", "nome", "endereco", "lat", "lon", "municipio_ibge", "municipio", "uf", "ativo", "necessidades", "sobras",
                          "visao", "capacidade", "presentes", "tipo", "sensivel", "verificado", "verificado_em", "status", "itens"}
    pessoas(c, c.b, 1, '["saude"]')
    com_saude = pagina(c, c.b).json()
    assert com_saude["itens"] == antes["itens"] and com_saude["presentes"] == 11


def test_o_status_do_abrigo_no_mapa_e_o_do_pior_item(c):
    assert pagina(c, c.b).json()["status"] is None
    pessoas(c, c.b, 10)
    contar(c, c.gb, c.b, "agua", 5000)
    assert pagina(c, c.b).json()["status"] == "sobrando"
    contar(c, c.gb, c.b, "colchoes", 8)
    assert pagina(c, c.b).json()["status"] == "precisa"


def test_fora_da_visao_centro_e_inexistente_dao_o_mesmo_404(c):
    cobrir(c.cli, c.reg2, CANOAS)
    marcar(c, c.gb, c.b, "agua", "urgente", 300)
    respostas = [pagina(c, x) for x in (novo_centro(c, c.reg), 9999)] + [pagina(c, c.b, c.reg2)]
    assert [(r.status_code, r.json()) for r in respostas] == [(404, {"detail": "Abrigo não encontrado"})] * 3


@pytest.mark.parametrize("quem", ["ga", "gb"])
def test_so_o_regional_abre(c, quem):
    assert pagina(c, c.b, getattr(c, quem)).status_code == 403
