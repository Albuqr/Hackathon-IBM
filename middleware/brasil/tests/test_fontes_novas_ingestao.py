"""Contrato G, ligação em ingestao.py: as seis fontes novas, com fontes de mentira passadas a `executar`.

defesacivil, emergencias, secas, infodengue e sismos saem do mapa na data do próprio evento; rios sai quando some da
coleta. Uma fonte com falha não derruba as outras nem apaga o que ela já tinha gravado.
"""
from datetime import datetime, timedelta, timezone

import pytest

from middleware.brasil import config, ingestao

AGORA = datetime(2026, 12, 16, 19, 0, tzinfo=timezone.utc)
POA = {"lat": -30.03, "lon": -51.2}  # Porto Alegre

NOVAS = ("defesacivil", "emergencias", "secas", "rios", "infodengue", "sismos")
EXPIRAM_POR_DATA = ("defesacivil", "emergencias", "secas", "infodengue", "sismos")


@pytest.fixture
def cfg(ambiente):
    return config.carregar()


def evento(fonte, id_, titulo, expira_em=None):
    return {"id": id_, "source": fonte, "title": titulo, "severity": 3, **POA,
            "expira_em": expira_em.isoformat() if expira_em else None}


def coletar(cfg, agora, **fontes):
    """Uma coleta: cada fonte é uma lista de eventos ou uma função que levanta ou devolve o que quiser."""
    return ingestao.executar(
        cfg, agora=agora,
        fontes={nome: (f if callable(f) else (lambda eventos=f: list(eventos))) for nome, f in fontes.items()})


def titulos_no_mapa(cfg, agora):
    return {c["title"] for c in ingestao.crises_ativas(cfg, agora)}


def ids_no_mapa(cfg, agora):
    return {c["id"] for c in ingestao.crises_ativas(cfg, agora)}


@pytest.mark.parametrize("fonte", NOVAS)
def test_fontes_padrao_tem_a_fonte_nova(fonte):
    assert callable(ingestao.fontes_padrao().get(fonte))


@pytest.mark.parametrize("fonte", NOVAS)
def test_id_da_fonte_nova_nao_ganha_o_prefixo_br(cfg, fonte):
    coletar(cfg, AGORA, **{fonte: [evento(fonte, f"{fonte}-1", "Evento", AGORA + timedelta(days=5))]})
    assert ids_no_mapa(cfg, AGORA) == {f"{fonte}-1"}


@pytest.mark.parametrize("fonte", EXPIRAM_POR_DATA)
def test_fonte_que_expira_por_data_mantem_o_evento_ausente_ate_a_data(cfg, fonte):
    fim = AGORA + timedelta(days=10)
    coletar(cfg, AGORA, **{fonte: [evento(fonte, f"{fonte}-A", "Ainda vale", fim),
                                    evento(fonte, f"{fonte}-B", "Veio só na primeira coleta", fim)]})
    depois = AGORA + timedelta(days=1)
    coletar(cfg, depois, **{fonte: [evento(fonte, f"{fonte}-A", "Ainda vale", fim)]})
    assert "Veio só na primeira coleta" in titulos_no_mapa(cfg, depois)
    assert "Veio só na primeira coleta" not in titulos_no_mapa(cfg, fim + timedelta(minutes=1))


def test_rios_sai_do_mapa_quando_a_estacao_nao_vem_na_coleta_seguinte(cfg):
    coletar(cfg, AGORA, rios=[evento("rios", "rios-A", "Estação A"), evento("rios", "rios-B", "Estação B")])
    depois = AGORA + timedelta(hours=1)
    coletar(cfg, depois, rios=[evento("rios", "rios-A", "Estação A")])
    assert titulos_no_mapa(cfg, depois) == {"Estação A"}


def levanta():
    raise TimeoutError("SACE fora do ar")


def devolve_erro():
    return [{"error": "HTTP 503", "source": "rios"}]


@pytest.mark.parametrize("falha, mensagem", [(levanta, "SACE fora do ar"), (devolve_erro, "HTTP 503")])
def test_fonte_com_falha_deixa_as_outras_e_o_que_ela_ja_tinha_e_o_status_diz_qual_falhou(cfg, falha, mensagem):
    fim = AGORA + timedelta(days=10)
    coletar(cfg, AGORA, rios=[evento("rios", "rios-A", "Estação A")],
            infodengue=[evento("infodengue", "infodengue-A", "Dengue A", fim)])
    depois = AGORA + timedelta(hours=1)
    coletar(cfg, depois, rios=falha,
            infodengue=[evento("infodengue", "infodengue-A", "Dengue A", fim),
                        evento("infodengue", "infodengue-B", "Dengue B", fim)])
    assert titulos_no_mapa(cfg, depois) == {"Estação A", "Dengue A", "Dengue B"}
    status = {s["fonte"]: s for s in ingestao.status(cfg)}
    assert status["rios"]["ok"] == 0 and mensagem in status["rios"]["erro"]
    assert status["infodengue"]["ok"] == 1
