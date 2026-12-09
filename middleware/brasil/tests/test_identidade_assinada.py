"""Item 13 do BACKLOG: a identidade X-Brasil-Usuario é assinada pelo frontend e conferida pela API (ADR 0004).

Só o token da API não basta para agir como outro usuário: é preciso a BRASIL_IDENTIDADE_KEY, que só a API e o
frontend têm. Uma identidade capturada vale por até 60 s.
"""
import logging
import time

import pytest

from token_api import identidade  # o mesmo assinador do frontend

CHAVE = "identidade-de-teste-" + "fedcba9876543210" * 2
CABECALHO = "X-Brasil-Usuario"


@pytest.fixture
def cli(api, monkeypatch):
    monkeypatch.setenv("BRASIL_IDENTIDADE_KEY", CHAVE)
    cli, _ = api
    return cli


def usuario(cli, perfil="voluntario"):
    return cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]


def perfil(cli, uid, valor):
    return cli.get(f"/brasil/usuarios/{uid}", headers={} if valor is None else {CABECALHO: valor})


def test_fluxo_normal_a_identidade_assinada_entra(cli):
    uid = usuario(cli)
    r = perfil(cli, uid, identidade(uid)[CABECALHO])
    assert r.status_code == 200 and r.json()["id"] == uid


def test_id_trocado_da_401(cli):
    vol, admin = usuario(cli), usuario(cli, "admin")
    _, expira, assinatura = identidade(vol)[CABECALHO].split(".")
    assert perfil(cli, vol, f"{admin}.{expira}.{assinatura}").status_code == 401  # virar o admin não funciona


def test_id_puro_como_antes_da_401(cli):
    uid = usuario(cli)
    assert perfil(cli, uid, str(uid)).status_code == 401


@pytest.mark.parametrize("adulterar", [
    lambda v: v[:-1] + ("0" if v[-1] != "0" else "1"),  # um caractere da assinatura
    lambda v: v.rsplit(".", 1)[0] + "." + "0" * 64,        # assinatura zerada
    lambda v: v.rsplit(".", 1)[0] + ".",                    # assinatura vazia
    lambda v: v.rsplit(".", 1)[0],                          # sem a assinatura
    lambda v: v + ".extra",                                 # parte a mais
    lambda v: "é".encode("latin-1") + v.encode(),           # byte fora do ASCII
    lambda v: "²".encode("latin-1") + b"." + v.split(".", 1)[1].encode(),  # id com dígito não ASCII
    lambda v: "9" * 5000 + "." + v.split(".", 1)[1],                    # id enorme (int() do Python estoura)
    lambda v: "0" + v,                                                  # zero à esquerda: "07" não é "7"
], ids=["um-caractere", "zerada", "vazia", "sem-assinatura", "parte-a-mais", "nao-ascii", "digito-nao-ascii",
        "id-enorme", "zero-a-esquerda"])
def test_assinatura_adulterada_da_401(cli, adulterar):
    uid = usuario(cli)
    assert perfil(cli, uid, adulterar(identidade(uid)[CABECALHO])).status_code == 401


def test_validade_trocada_sem_reassinar_da_401(cli):
    uid = usuario(cli)
    id_, expira, assinatura = identidade(uid)[CABECALHO].split(".")
    assert perfil(cli, uid, f"{id_}.{int(expira) + 3600}.{assinatura}").status_code == 401


def test_expirada_da_401(cli):
    uid = usuario(cli)
    assert perfil(cli, uid, identidade(uid, agora=time.time() - 61)[CABECALHO]).status_code == 401


def test_validade_longe_demais_no_futuro_da_401(cli):
    """Uma assinatura com validade de horas seria uma identidade reaproveitável por horas."""
    uid = usuario(cli)
    assert perfil(cli, uid, identidade(uid, agora=time.time() + 600)[CABECALHO]).status_code == 401


def test_ausente_da_401(cli):
    assert perfil(cli, usuario(cli), None).status_code == 401


def test_assinada_com_outra_chave_da_401(cli, monkeypatch):
    uid = usuario(cli)
    monkeypatch.setenv("BRASIL_IDENTIDADE_KEY", "outra-chave-" + "z" * 40)
    valor = identidade(uid)[CABECALHO]
    monkeypatch.setenv("BRASIL_IDENTIDADE_KEY", CHAVE)
    assert perfil(cli, uid, valor).status_code == 401


def test_chave_invalida_com_a_api_no_ar_da_503(cli, monkeypatch):
    uid = usuario(cli)
    valor = identidade(uid)[CABECALHO]
    monkeypatch.delenv("CRISIS_MODO_DEV")
    monkeypatch.setenv("BRASIL_IDENTIDADE_KEY", "curta")
    assert perfil(cli, uid, valor).status_code == 503


def test_o_valor_do_cabecalho_nunca_vai_para_o_log(cli, caplog):
    uid = usuario(cli)
    boa = identidade(uid)[CABECALHO]
    ruins = [str(uid), boa[:-1] + "0", identidade(uid, agora=time.time() - 61)[CABECALHO]]
    with caplog.at_level(logging.DEBUG):
        for valor in [boa, *ruins]:
            perfil(cli, uid, valor)
    for valor in [boa, *ruins[1:]]:
        assert valor not in caplog.text
        assert valor.rsplit(".", 1)[1] not in caplog.text  # nem a assinatura sozinha
