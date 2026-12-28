"""Busca de pessoas por nome do Gestor Regional (ADR 0017): palavras inteiras, escopo da visão, limites e registro."""
import json
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from middleware.brasil import busca_regional, db
from middleware.brasil.abrigados import pode_buscar_outros
from token_api import identidade

POA, CANOAS, ESTEIO = 4314902, 4304606, 4307708
PONTOS = {"poa": {"lat": -30.0346, "lon": -51.2177}, "canoas": {"lat": -29.9177, "lon": -51.1836}}
SEM_RESULTADO = {"resultados": [], "limite": 10}


def como(uid) -> dict:
    return identidade(uid)


@pytest.fixture
def cena(api):
    cli, rotas = api
    ids = {p: cli.post(f"/brasil/dev/usuario/{p}").json()["id"]
           for p in ("regional", "regional2", "regional_pendente", "gestor", "gestor2", "admin", "voluntario", "ong")}
    return cli, rotas, ids


def abrigo(cli, gestor, onde, **kw) -> int:
    corpo = {"nome": f"Abrigo Fictício {onde}", "endereco": "Rua de Teste, 1", **PONTOS[onde], "capacidade": 50,
             "tipo": "temporario", "ativo": True, "sensivel": False, **kw}
    r = cli.post("/brasil/abrigos", json=corpo, headers=como(gestor))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def cobrir(cli, uid, *municipios):
    r = cli.put("/brasil/regional/municipios", json={"municipios": list(municipios)}, headers=como(uid))
    assert r.status_code == 200, r.text


def chegar(cli, gestor, aid, *nomes):
    pessoas = [{"nome": n, "nome_mae": "Mãe Fictícia Teste", "cpf": "12345678901"} for n in nomes]
    r = cli.post(f"/brasil/abrigos/{aid}/chegadas", json={"pessoas": pessoas}, headers=como(gestor))
    assert r.status_code == 200, r.text
    return r.json()


def buscar(cli, uid, nome):
    return cli.post("/brasil/regional/busca", json={"nome": nome}, headers=como(uid))


def nomes(cli, uid, termo) -> list[str]:
    r = buscar(cli, uid, termo)
    assert r.status_code == 200, r.text
    return [x["nome"] for x in r.json()["resultados"]]


@pytest.fixture
def cobertura(cena):
    """`regional` cobre Canoas; abrigo comum lá com três pessoas fictícias."""
    cli, rotas, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    a = abrigo(cli, ids["gestor"], "canoas", nome="Casa Comum de Teste")
    chegar(cli, ids["gestor"], a, "Joana Fictícia Reis", "Maria da Silva", "Ana Silvana")
    return cli, rotas, ids, a


# ── acesso ───────────────────────────────────────────────────────────
def test_sem_identidade_ou_adulterada_401(cena):
    cli, _, ids = cena
    assert cli.post("/brasil/regional/busca", json={"nome": "ana silva"}).status_code == 401
    h = como(ids["regional"])
    h = {k: v[:-2] + ("aa" if not v.endswith("aa") else "bb") for k, v in h.items()}
    assert cli.post("/brasil/regional/busca", json={"nome": "ana silva"}, headers=h).status_code == 401


@pytest.mark.parametrize("papel", ["voluntario", "ong", "admin", "gestor"])
def test_outros_papeis_403_e_nada_gravado(cena, papel):
    cli, rotas, ids = cena
    assert buscar(cli, ids[papel], "ana silva").status_code == 403
    assert registros(rotas) == []


def test_regional_pendente_403_e_nada_gravado(cena):
    cli, rotas, ids = cena
    r = buscar(cli, ids["regional_pendente"], "ana silva")
    assert (r.status_code, r.json()["detail"]) == (403, "Cadastro de Regional em análise")
    assert registros(rotas) == []


def test_regional_confirmado_200_e_get_nao_existe(cena):
    cli, _, ids = cena
    r = buscar(cli, ids["regional"], "ana silva")
    assert (r.status_code, r.json()) == (200, SEM_RESULTADO)
    assert cli.get("/brasil/regional/busca", params={"nome": "ana silva"}, headers=como(ids["regional"])).status_code == 405


# ── palavras inteiras, em qualquer ordem ─────────────────────────────
def test_palavras_em_qualquer_ordem(cobertura):
    cli, _, ids, _ = cobertura
    assert nomes(cli, ids["regional"], "Joana Reis") == ["Joana Fictícia Reis"]
    assert nomes(cli, ids["regional"], "reis joana") == ["Joana Fictícia Reis"]


def test_particulas_do_nome_e_do_termo_nao_atrapalham(cobertura):
    cli, _, ids, _ = cobertura
    assert nomes(cli, ids["regional"], "maria silva") == ["Maria da Silva"]
    assert nomes(cli, ids["regional"], "maria da silva") == ["Maria da Silva"]


def test_prefixo_nao_vale_e_a_busca_conta_e_grava(cobertura):
    cli, rotas, ids, _ = cobertura
    chegar(cli, ids["gestor"], cobertura[3], "Maria Silva")
    r = buscar(cli, ids["regional"], "ma si")
    assert (r.status_code, r.json()) == (200, SEM_RESULTADO)
    assert [x["consulta"] for x in registros(rotas)] == ["ma si"]


def test_palavra_inteira_ana_nao_acha_joana_nem_silvana(cobertura):
    cli, _, ids, _ = cobertura
    chegar(cli, ids["gestor"], cobertura[3], "Joana Silva")
    assert nomes(cli, ids["regional"], "ana silva") == []


def test_todas_as_palavras_sao_precisas(cobertura):
    cli, _, ids, _ = cobertura
    chegar(cli, ids["gestor"], cobertura[3], "Joana Fictícia Lima")
    assert nomes(cli, ids["regional"], "joana reis") == ["Joana Fictícia Reis"]


@pytest.mark.parametrize("termo", ["ana silva", "Ana da Silva", "ANA   SILVA", "Ana-Silva", "Joao Silva"])
def test_variacoes_do_termo_achar_a_mesma_pessoa(cobertura, termo):
    cli, _, ids, a = cobertura
    chegar(cli, ids["gestor"], a, "Ana Silva", "João Silva")
    achados = nomes(cli, ids["regional"], termo)
    esperado = {"Joao Silva": "João Silva"}.get(termo, "Ana Silva")
    assert esperado in achados


def test_apostrofo_junta(cobertura):
    cli, _, ids, a = cobertura
    chegar(cli, ids["gestor"], a, "João D'Ávila")
    assert nomes(cli, ids["regional"], "joao davila") == nomes(cli, ids["regional"], "João D'Ávila") == ["João D'Ávila"]


def test_mais_de_seis_palavras_usa_as_seis_primeiras(cobertura):
    cli, _, ids, a = cobertura
    chegar(cli, ids["gestor"], a, "Aa Bb Cc Dd Ee Ff")
    assert nomes(cli, ids["regional"], "aa bb cc dd ee ff gg hh") == ["Aa Bb Cc Dd Ee Ff"]


def test_curingas_nao_funcionam(cobertura):
    cli, _, ids, a = cobertura
    chegar(cli, ids["gestor"], a, "Ana Silva")
    assert nomes(cli, ids["regional"], "an_ silva") == []
    assert nomes(cli, ids["regional"], "an% silva") == []
    assert busca_regional.padrao("a_b") == "% a\\_b %"
    assert busca_regional.padrao("a%b\\") == "% a\\%b\\\\ %"


def test_funcoes_de_palavras():
    assert busca_regional.palavras_busca("Ana da Silva e J") == ["ana", "silva"]
    assert busca_regional.palavras_busca("ana ana") == ["ana"]
    assert len(busca_regional.palavras_busca("aa bb cc dd ee ff gg")) == busca_regional.MAX_PALAVRAS == 6
    assert (busca_regional.LIMITE_RESULTADOS, busca_regional.BUSCAS_POR_HORA) == (10, 30)
    assert pode_buscar_outros("da silva")  # a busca do gestor não mudou


@pytest.mark.parametrize("termo", ["", "   ", "joao", "da silva", "ana de", "de da dos", "ana e", "ana ana", "j s", "%%",
                                   "a" * 201])
def test_termo_invalido_422_nao_conta_nem_grava(cobertura, termo):
    cli, rotas, ids, _ = cobertura
    assert buscar(cli, ids["regional"], termo).status_code == 422
    assert registros(rotas) == []


def test_corpo_sem_nome_422(cobertura):
    cli, _, ids, _ = cobertura
    assert cli.post("/brasil/regional/busca", json={}, headers=como(ids["regional"])).status_code == 422


# ── escopo ───────────────────────────────────────────────────────────
def test_campos_da_resposta_sao_so_os_da_lista_fechada(cobertura):
    cli, _, ids, _ = cobertura
    r = buscar(cli, ids["regional"], "joana reis")
    assert r.json() == {"resultados": [{"nome": "Joana Fictícia Reis", "sensivel": False,
                                        "abrigo": {"nome": "Casa Comum de Teste", "municipio": "Canoas", "uf": "RS"}}],
                        "limite": 10}
    for proibido in ("Mãe Fictícia", "12345678901", "Rua de Teste", "lat", "lon", "total", "truncado", "cpf", "nome_mae"):
        assert proibido not in r.text


def test_fora_da_visao_e_igual_a_ninguem(cobertura):
    cli, _, ids, _ = cobertura
    fora = buscar(cli, ids["regional2"], "joana reis")
    inexistente = buscar(cli, ids["regional"], "zzz yyy")
    assert (fora.status_code, fora.json()) == (inexistente.status_code, inexistente.json()) == (200, SEM_RESULTADO)


def test_municipio_dividido_depois_de_assumir_so_o_dono_acha(cobertura):
    cli, _, ids, a = cobertura
    cobrir(cli, ids["regional2"], CANOAS)
    assert nomes(cli, ids["regional"], "joana reis") and nomes(cli, ids["regional2"], "joana reis")
    assert cli.post(f"/brasil/regional/abrigos/{a}/assumir", headers=como(ids["regional2"])).status_code == 200
    assert nomes(cli, ids["regional"], "joana reis") == []
    assert nomes(cli, ids["regional2"], "joana reis") == ["Joana Fictícia Reis"]


def test_municipio_que_ninguem_cobre_so_o_mais_proximo(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    a = abrigo(cli, ids["gestor"], "poa")  # Porto Alegre: ninguém cobre; o mais próximo é o único Regional com cobertura
    chegar(cli, ids["gestor"], a, "Joana Fictícia Reis")
    assert nomes(cli, ids["regional"], "joana reis") == ["Joana Fictícia Reis"]
    assert nomes(cli, ids["regional2"], "joana reis") == []


def test_sensivel_so_com_aprovacao_aviso_e_revogar(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], CANOAS)
    cobrir(cli, ids["regional2"], CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True, nome="Casa de Acolhimento de Teste")
    chegar(cli, ids["gestor2"], s, "Joana Fictícia Reis")
    assert nomes(cli, ids["regional"], "joana reis") == []  # sem aprovação
    r = cli.post(f"/brasil/admin/sensiveis/{ids['regional']}/{s}/aprovar", headers=como(ids["admin"]))
    assert r.status_code == 200, r.text
    assert buscar(cli, ids["regional"], "joana reis").json()["resultados"] == [{
        "nome": "Joana Fictícia Reis", "sensivel": True, "aviso": busca_regional.AVISO_SENSIVEL,
        "abrigo": {"nome": "Casa de Acolhimento de Teste", "municipio": "Canoas", "uf": "RS"}}]
    assert busca_regional.AVISO_SENSIVEL == "Abrigo de proteção: não informe o local a quem procura."
    assert nomes(cli, ids["regional2"], "joana reis") == []  # aprovação é do par
    r = cli.post(f"/brasil/admin/sensiveis/{ids['regional']}/{s}/revogar", headers=como(ids["admin"]))
    assert r.status_code == 200, r.text
    assert nomes(cli, ids["regional"], "joana reis") == []


def test_centro_de_distribuicao_nunca_aparece(cobertura):
    cli, rotas, ids, a = cobertura
    r = cli.post("/brasil/centros", json={"nome": "Centro Fictício", "endereco": "Rua 2", **PONTOS["canoas"]},
                 headers=como(ids["regional"]))
    assert r.status_code == 200, r.text
    conn = db.conectar(rotas.CFG)
    conn.execute("INSERT INTO abrigados (abrigo_id, nome, nome_mae, nome_busca, entrada_em) VALUES (?,?,?,?,?)",
                 (r.json()["id"], "Pedro Centro", "Mae", "pedro centro", "2026-12-01T10:00:00+00:00"))
    conn.commit()
    conn.close()
    assert nomes(cli, ids["regional"], "pedro centro") == []


def test_quem_saiu_nao_aparece_e_o_homonimo_presente_sim(cobertura):
    cli, _, ids, a = cobertura
    p = chegar(cli, ids["gestor"], a, "Carlos Homônimo")["pessoas"][0]["id"]
    assert cli.post(f"/brasil/abrigados/{p}/saida", headers=como(ids["gestor"])).status_code == 200
    assert nomes(cli, ids["regional"], "carlos homonimo") == []
    chegar(cli, ids["gestor"], a, "Carlos Homônimo")
    assert nomes(cli, ids["regional"], "carlos homonimo") == ["Carlos Homônimo"]


def test_abrigo_inativo_com_pessoa_presente_aparece(cobertura):
    cli, _, ids, a = cobertura
    r = cli.put(f"/brasil/abrigos/{a}", json={"nome": "Casa Comum de Teste", "endereco": "Rua de Teste, 1",
                                              **PONTOS["canoas"], "capacidade": 50, "tipo": "temporario", "ativo": False,
                                              "sensivel": False}, headers=como(ids["gestor"]))
    assert r.status_code == 200, r.text
    assert nomes(cli, ids["regional"], "joana reis") == ["Joana Fictícia Reis"]


# ── resultados e limite ──────────────────────────────────────────────
def test_dez_resultados_em_ordem_sem_total(cobertura):
    cli, _, ids, a = cobertura
    chegar(cli, ids["gestor"], a, *[f"Pessoa {chr(97 + i)}b Teste" for i in range(12)])
    r = buscar(cli, ids["regional"], "pessoa teste").json()
    assert [x["nome"] for x in r["resultados"]] == [f"Pessoa {chr(97 + i)}b Teste" for i in range(10)]
    assert set(r) == {"resultados", "limite"}


def test_limit_roda_depois_do_casamento(cobertura):
    cli, _, ids, a = cobertura
    chegar(cli, ids["gestor"], a, *[f"Aaa Outro{chr(97 + i)}" for i in range(15)], "Zzz Alvo")
    assert nomes(cli, ids["regional"], "zzz alvo") == ["Zzz Alvo"]


def registros(rotas):
    conn = db.conectar(rotas.CFG)
    try:
        return [dict(r) for r in conn.execute("SELECT id, user_id, consulta, buscado_em, resultados FROM buscas_abrigados_log")]
    finally:
        conn.close()


def log_direto(rotas, uid, quando, n=1):
    conn = db.conectar(rotas.CFG)
    try:
        conn.executemany("INSERT INTO buscas_abrigados_log (user_id, consulta, buscado_em, resultados) VALUES (?,?,?,0)",
                         [(uid, "antigo ficticio", quando)] * n)
        conn.commit()
    finally:
        conn.close()


def ha(minutos) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutos)).isoformat(timespec="seconds")


def test_trinta_por_hora_a_31a_da_429_e_nao_grava_e_a_janela_e_movel(cobertura):
    cli, rotas, ids, _ = cobertura
    log_direto(rotas, ids["regional"], ha(30), 30)
    r = buscar(cli, ids["regional"], "joana reis")
    assert (r.status_code, r.json()["detail"]) == (429, "Você fez muitas buscas. Tente de novo em até uma hora.")
    assert len(registros(rotas)) == 30
    assert nomes(cli, ids["regional2"], "joana reis") == []  # o limite é por usuário
    conn = db.conectar(rotas.CFG)
    conn.execute("UPDATE buscas_abrigados_log SET buscado_em=?", (ha(61),))
    conn.commit()
    conn.close()
    assert buscar(cli, ids["regional"], "joana reis").status_code == 200


def test_busca_do_gestor_nao_entra_na_conta_do_regional(cobertura):
    cli, rotas, ids, _ = cobertura
    log_direto(rotas, ids["gestor"], ha(5), 30)
    assert buscar(cli, ids["regional"], "joana reis").status_code == 200


def test_29_buscas_e_a_30a_passa(cobertura):
    cli, rotas, ids, _ = cobertura
    log_direto(rotas, ids["regional"], ha(5), 29)
    assert buscar(cli, ids["regional"], "joana reis").status_code == 200
    assert buscar(cli, ids["regional"], "joana reis").status_code == 429


def test_duas_buscas_simultaneas_no_ultimo_lugar_so_uma_passa(cobertura):
    cli, rotas, ids, _ = cobertura
    log_direto(rotas, ids["regional"], ha(5), 29)
    with ThreadPoolExecutor(2) as pool:
        codigos = sorted(f.result().status_code for f in [pool.submit(buscar, cli, ids["regional"], "joana reis"),
                                                         pool.submit(buscar, cli, ids["regional"], "maria silva")])
    assert codigos == [200, 429]


# ── registro ─────────────────────────────────────────────────────────
def test_registro_grava_termo_normalizado_inteiro_e_abrigos_distintos(cobertura):
    cli, rotas, ids, a = cobertura
    chegar(cli, ids["gestor"], a, "Maria Souza")
    assert nomes(cli, ids["regional"], "  Maria  DA Silva ") == ["Maria da Silva"]
    [linha] = registros(rotas)
    assert (linha["user_id"], linha["consulta"], linha["resultados"]) == (ids["regional"], "maria da silva", 1)
    assert datetime.fromisoformat(linha["buscado_em"]).utcoffset() == timedelta(0)
    conn = db.conectar(rotas.CFG)
    try:
        assert [tuple(x) for x in conn.execute("SELECT busca_id, abrigo_id FROM buscas_abrigados_resultados")] == [(linha["id"], a)]
    finally:
        conn.close()


def test_tres_pessoas_do_mesmo_abrigo_uma_linha_e_busca_vazia_nenhuma(cobertura):
    cli, rotas, ids, a = cobertura
    chegar(cli, ids["gestor"], a, "Rita Mesmo Teste", "Rosa Mesmo Teste", "Rute Mesmo Teste")
    assert len(nomes(cli, ids["regional"], "mesmo teste")) == 3
    assert nomes(cli, ids["regional"], "ninguem nenhum") == []
    conn = db.conectar(rotas.CFG)
    try:
        assert conn.execute("SELECT COUNT(*) FROM buscas_abrigados_resultados").fetchone()[0] == 1
        assert [x["resultados"] for x in registros(rotas)] == [3, 0]
    finally:
        conn.close()


def test_falha_na_gravacao_do_resultado_desfaz_o_log(cobertura, monkeypatch):
    cli, rotas, ids, _ = cobertura
    monkeypatch.setattr(busca_regional, "SQL_GRAVA_RESULTADO", "INSERT INTO tabela_que_nao_existe VALUES (?, ?)")
    with pytest.raises(sqlite3.OperationalError):
        buscar(cli, ids["regional"], "joana reis")
    assert registros(rotas) == []


def test_nada_e_impresso_nem_logado(cobertura, capsys, caplog):
    cli, _, ids, _ = cobertura
    caplog.set_level("DEBUG")
    buscar(cli, ids["regional"], "joana reis")
    saida = capsys.readouterr()
    assert "joana" not in (saida.out + saida.err + caplog.text).lower()


def test_sql_da_busca_e_constante_sem_texto_do_usuario(cobertura):
    cli, _, ids, _ = cobertura
    antes = busca_regional.SQL_BUSCA
    buscar(cli, ids["regional"], "joana reis'; DROP TABLE abrigados; --")
    assert busca_regional.SQL_BUSCA == antes
    assert "abrigados" in busca_regional.SQL_BUSCA and "joana" not in busca_regional.SQL_BUSCA
    assert len(re.findall(r"LIKE \? ESCAPE", busca_regional.SQL_BUSCA)) == busca_regional.MAX_PALAVRAS
    assert nomes(cli, ids["regional"], "joana reis") == ["Joana Fictícia Reis"]


def test_painel_e_relatorio_nao_trazem_nomes(cobertura):
    cli, _, ids, _ = cobertura
    h = como(ids["regional"])
    for url in ("/brasil/regional/painel", "/brasil/regional/relatorio"):
        r = cli.get(url, headers=h)
        assert "Fictícia Reis" not in r.text and json.dumps("Fictícia Reis") not in r.text
