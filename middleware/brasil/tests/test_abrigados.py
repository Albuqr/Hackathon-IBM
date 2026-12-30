"""Pessoas abrigadas (ADR 0006): regras de chegada/saída, lotação, busca e privacidade. Só pessoas fictícias."""
from datetime import datetime, timedelta, timezone

import pytest

from middleware.brasil import db
from middleware.brasil.abrigados import AVISO_NOME_COMPLETO, MUITAS_BUSCAS, nome_busca
from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)

POA = {"lat": -30.0346, "lon": -51.2177}      # Porto Alegre
CANOAS = {"lat": -29.9177, "lon": -51.1836}   # Canoas

FAMILIA = [
    {"nome": "João Fictício da Silva", "nome_mae": "Maria Fictícia da Silva", "cpf": "123.456.789-01"},
    {"nome": "Ana Fictícia da Silva", "nome_mae": "Rosa Fictícia Souza", "cpf": "98765432100", "necessidades": ["gestante"]},
    {"nome": "Pedrinho Fictício da Silva", "nome_mae": "Ana Fictícia da Silva", "necessidades": ["saude", "saude"]},
]
DADOS_PESSOAIS = ("nome_mae", "cpf", "Maria Fictícia", "12345678901", "Pedrinho")


def como(uid) -> dict:
    return identidade(uid)


def abrigo(cli, uid, capacidade=120, **kw) -> int:
    corpo = {"nome": "Abrigo Ginásio Fictício", "endereco": "", **POA, "capacidade": capacidade, "tipo": "temporario", **kw}
    r = cli.post("/brasil/abrigos", json=corpo, headers=como(uid))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def chegar(cli, uid, aid, pessoas, **kw):
    return cli.post(f"/brasil/abrigos/{aid}/chegadas", json={"pessoas": pessoas, **kw}, headers=como(uid))


@pytest.fixture
def cena(api):
    """gestor (g1) com um abrigo e a família de três; gestor2 (g2) com outro abrigo e uma pessoa."""
    cli, rotas = api
    g1 = cli.post("/brasil/dev/usuario/gestor").json()["id"]
    g2 = cli.post("/brasil/dev/usuario/gestor2").json()["id"]
    a1 = abrigo(cli, g1)
    a2 = abrigo(cli, g2, nome="Escola Fictícia de Canoas", **CANOAS)
    r = chegar(cli, g1, a1, FAMILIA)
    assert r.status_code == 200, r.text
    r2 = chegar(cli, g2, a2, [{"nome": "Joana Fictícia Pereira", "nome_mae": "Clara Fictícia Pereira", "cpf": "11122233344"}])
    assert r2.status_code == 200, r2.text
    return {"cli": cli, "rotas": rotas, "g1": g1, "g2": g2, "a1": a1, "a2": a2, "chegada": r.json(),
            "pessoa_g2": r2.json()["pessoas"][0]["id"]}


# ── regras ───────────────────────────────────────────────────────────
def test_familia_de_tres_vira_uma_familia_e_lotacao_3(cena):
    c = cena["chegada"]
    assert c["familia_id"] is not None and len(c["pessoas"]) == 3
    assert {p["familia_id"] for p in c["pessoas"]} == {c["familia_id"]}
    assert [p["cpf"] for p in c["pessoas"]] == ["12345678901", "98765432100", None]
    assert c["pessoas"][2]["necessidades"] == ["saude"] and all(p["presente"] for p in c["pessoas"])
    assert c["lotacao"] == {"capacidade": 120, "presentes": 3, "livres": 117, "lotado": False, "acima": 0}
    assert c["avisos"] == []
    cli = cena["cli"]
    assert cli.get(f"/brasil/abrigos/{cena['a1']}/lotacao", headers=como(cena["g1"])).json()["presentes"] == 3
    assert cli.get(f"/brasil/abrigos/{cena['a1']}", headers=como(cena["g1"])).json()["presentes"] == 3
    assert [a["presentes"] for a in cli.get("/brasil/abrigos", headers=como(cena["g1"])).json()] == [3]
    conn = db.conectar(cena["rotas"].CFG)
    assert conn.execute("SELECT COUNT(*) FROM familias WHERE abrigo_id=?", (cena["a1"],)).fetchone()[0] == 1
    conn.close()


def test_pessoa_sozinha_nao_cria_familia(cena):
    cli = cena["cli"]
    r = chegar(cli, cena["g1"], cena["a1"], [{"nome": "Sozinho Fictício", "nome_mae": "Mãe Fictícia"}], entrada_em="2026-11-18T08:30")
    assert r.status_code == 200
    p = r.json()["pessoas"][0]
    assert r.json()["familia_id"] is None and p["familia_id"] is None and p["entrada_em"] == "2026-11-18T11:30:00+00:00"


def test_lista_agrupa_por_familia_e_saida_baixa_a_lotacao(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    chegar(cli, g1, a1, [{"nome": "Sozinho Fictício", "nome_mae": "Mãe Fictícia"}])
    lista = cli.get(f"/brasil/abrigos/{a1}/pessoas", headers=como(g1)).json()
    assert sorted(len(g["pessoas"]) for g in lista["grupos"]) == [1, 3] and lista["lotacao"]["presentes"] == 4
    pid = cena["chegada"]["pessoas"][0]["id"]
    r = cli.post(f"/brasil/abrigados/{pid}/saida", json={}, headers=como(g1))
    assert r.status_code == 200 and r.json()["pessoa"]["presente"] is False and r.json()["lotacao"]["presentes"] == 3
    assert cli.post(f"/brasil/abrigados/{pid}/saida", json={}, headers=como(g1)).status_code == 409
    presentes = cli.get(f"/brasil/abrigos/{a1}/pessoas", headers=como(g1)).json()
    assert pid not in [p["id"] for g in presentes["grupos"] for p in g["pessoas"]]
    todos = cli.get(f"/brasil/abrigos/{a1}/pessoas", params={"presentes": 0}, headers=como(g1)).json()
    assert pid in [p["id"] for g in todos["grupos"] for p in g["pessoas"]]


def test_uma_saida_da_familia_de_tres_deixa_2(cena):
    cli, g1 = cena["cli"], cena["g1"]
    pid = cena["chegada"]["pessoas"][2]["id"]
    assert cli.post(f"/brasil/abrigados/{pid}/saida", headers=como(g1)).json()["lotacao"]["presentes"] == 2


def test_saida_antes_da_entrada_422(cena):
    cli, g1 = cena["cli"], cena["g1"]
    pid = cena["chegada"]["pessoas"][0]["id"]
    r = cli.post(f"/brasil/abrigados/{pid}/saida", json={"saida_em": "2020-01-01T00:00"}, headers=como(g1))
    assert r.status_code == 422 and r.json()["detail"] == "A saída não pode ser antes da entrada"
    assert cli.get(f"/brasil/abrigos/{cena['a1']}/lotacao", headers=como(g1)).json()["presentes"] == 3  # continua presente


def _ativar(cli, uid, aid, ativo: bool):
    corpo = {"nome": "Abrigo Ginásio Fictício", "endereco": "", **POA, "capacidade": 120, "tipo": "temporario", "ativo": ativo}
    r = cli.put(f"/brasil/abrigos/{aid}", json=corpo, headers=como(uid))
    assert r.status_code == 200 and r.json()["ativo"] is ativo, r.text


def test_chegada_em_abrigo_inativo_409_e_nada_e_gravado(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    _ativar(cli, g1, a1, False)
    r = chegar(cli, g1, a1, [{"nome": "Inativo Fictício", "nome_mae": "Mãe Fictícia"}, {"nome": "Outro Fictício", "nome_mae": "Mãe Fictícia"}])
    assert r.status_code == 409
    assert r.json()["detail"] == "Este abrigo está inativo. Reative o abrigo antes de registrar chegadas."
    conn = db.conectar(cena["rotas"].CFG)
    assert conn.execute("SELECT COUNT(*) FROM abrigados WHERE abrigo_id=?", (a1,)).fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM familias WHERE abrigo_id=?", (a1,)).fetchone()[0] == 1
    conn.close()


def test_abrigo_criado_inativo_tambem_recusa_chegada(api):
    cli, _ = api
    g = cli.post("/brasil/dev/usuario/gestor").json()["id"]
    aid = abrigo(cli, g, ativo=False)
    assert chegar(cli, g, aid, [{"nome": "Inativo Fictício", "nome_mae": "Mãe Fictícia"}]).status_code == 409
    assert cli.get(f"/brasil/abrigos/{aid}/lotacao", headers=como(g)).json()["presentes"] == 0


def test_reativar_o_abrigo_volta_a_aceitar_chegada(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    pessoa = [{"nome": "Reativado Fictício", "nome_mae": "Mãe Fictícia"}]
    _ativar(cli, g1, a1, False)
    assert chegar(cli, g1, a1, pessoa).status_code == 409
    _ativar(cli, g1, a1, True)
    r = chegar(cli, g1, a1, pessoa)
    assert r.status_code == 200, r.text
    assert r.json()["lotacao"]["presentes"] == 4


def test_saida_de_abrigo_inativo_continua_valendo(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    _ativar(cli, g1, a1, False)
    pid = cena["chegada"]["pessoas"][0]["id"]
    r = cli.post(f"/brasil/abrigados/{pid}/saida", headers=como(g1))
    assert r.status_code == 200, r.text
    assert r.json()["pessoa"]["presente"] is False and r.json()["lotacao"]["presentes"] == 2


def test_abrigo_inativo_de_outro_gestor_continua_404(cena):
    cli = cena["cli"]
    _ativar(cli, cena["g2"], cena["a2"], False)
    assert chegar(cli, cena["g1"], cena["a2"], [{"nome": "Intruso Fictício", "nome_mae": "Mãe Fictícia"}]).status_code == 404


def test_entrada_no_futuro_422_com_folga_de_10_minutos(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    agora = datetime.now(timezone.utc)
    pessoa = [{"nome": "Futuro Fictício", "nome_mae": "Mãe Fictícia"}]
    r = chegar(cli, g1, a1, pessoa, entrada_em=(agora + timedelta(hours=1)).isoformat())
    assert r.status_code == 422 and "futuro" in r.json()["detail"]
    assert cli.get(f"/brasil/abrigos/{a1}/lotacao", headers=como(g1)).json()["presentes"] == 3
    assert chegar(cli, g1, a1, pessoa, entrada_em=(agora + timedelta(minutes=5)).isoformat()).status_code == 200


def _utc(d: datetime) -> str:
    """Como a API guarda: UTC, até os segundos."""
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


def _iso_navegador(d: datetime) -> str:
    """Como a tela manda: `Date.toISOString()`, em UTC com milissegundos e `Z`."""
    return d.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def test_chegada_com_hora_passada_guarda_essa_hora(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    antes = (datetime.now(timezone.utc) - timedelta(hours=3, minutes=20)).replace(second=0, microsecond=0)
    r = chegar(cli, g1, a1, [{"nome": "Passado Fictício", "nome_mae": "Mãe Fictícia"}], entrada_em=_iso_navegador(antes))
    assert r.status_code == 200, r.text
    pid = r.json()["pessoas"][0]["id"]
    assert r.json()["pessoas"][0]["entrada_em"] == _utc(antes)
    lista = cli.get(f"/brasil/abrigos/{a1}/pessoas", headers=como(g1)).json()["grupos"]
    assert [p["entrada_em"] for g in lista for p in g["pessoas"] if p["id"] == pid] == [_utc(antes)]


def test_saida_com_hora_passada_depois_da_entrada_guarda_essa_hora(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    agora = datetime.now(timezone.utc).replace(microsecond=0)
    entrada, saida = agora - timedelta(days=2), agora - timedelta(hours=5)
    r = chegar(cli, g1, a1, [{"nome": "Saída Passada Fictícia", "nome_mae": "Mãe Fictícia"}], entrada_em=_iso_navegador(entrada))
    pid = r.json()["pessoas"][0]["id"]
    s = cli.post(f"/brasil/abrigados/{pid}/saida", json={"saida_em": _iso_navegador(saida)}, headers=como(g1))
    assert s.status_code == 200, s.text
    assert s.json()["pessoa"]["saida_em"] == _utc(saida) and s.json()["pessoa"]["presente"] is False


def test_saida_no_futuro_alem_da_folga_422_e_nada_e_gravado(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    pid = cena["chegada"]["pessoas"][0]["id"]
    depois = datetime.now(timezone.utc) + timedelta(minutes=11)
    s = cli.post(f"/brasil/abrigados/{pid}/saida", json={"saida_em": _iso_navegador(depois)}, headers=como(g1))
    assert s.status_code == 422 and s.json()["detail"] == "A data de saída não pode estar no futuro"
    assert cli.get(f"/brasil/abrigos/{a1}/lotacao", headers=como(g1)).json()["presentes"] == 3  # continua presente
    r = chegar(cli, g1, a1, [{"nome": "Futuro Fictício", "nome_mae": "Mãe Fictícia"}], entrada_em=_iso_navegador(depois))
    assert r.status_code == 422 and r.json()["detail"] == "A data de entrada não pode estar no futuro"
    assert cli.get(f"/brasil/abrigos/{a1}/lotacao", headers=como(g1)).json()["presentes"] == 3


def test_hora_futura_dentro_da_folga_vale_na_chegada_e_na_saida(cena):
    """Celular com o relógio um pouco adiantado: até 10 minutos no futuro ainda vale."""
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    logo = datetime.now(timezone.utc) + timedelta(minutes=9)
    r = chegar(cli, g1, a1, [{"nome": "Relógio Adiantado Fictício", "nome_mae": "Mãe Fictícia"}], entrada_em=_iso_navegador(logo))
    assert r.status_code == 200, r.text
    pid = cena["chegada"]["pessoas"][0]["id"]
    s = cli.post(f"/brasil/abrigados/{pid}/saida", json={"saida_em": _iso_navegador(logo)}, headers=como(g1))
    assert s.status_code == 200, s.text


def test_sem_data_a_chegada_e_a_saida_continuam_sendo_agora(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    antes = datetime.now(timezone.utc).replace(microsecond=0)
    r = chegar(cli, g1, a1, [{"nome": "Agora Fictício", "nome_mae": "Mãe Fictícia"}])
    p = r.json()["pessoas"][0]
    s = cli.post(f"/brasil/abrigados/{p['id']}/saida", headers=como(g1))
    depois = datetime.now(timezone.utc)
    assert r.status_code == 200 and s.status_code == 200, (r.text, s.text)
    for quando in (p["entrada_em"], s.json()["pessoa"]["saida_em"]):
        assert quando.endswith("+00:00") and antes <= datetime.fromisoformat(quando) <= depois


def test_datas_sem_fuso_sao_horario_de_brasilia_e_ficam_em_utc(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    r = chegar(cli, g1, a1, [{"nome": "Fuso Fictício", "nome_mae": "Mãe Fictícia"}], entrada_em="2026-11-18T10:00-03:00")
    assert r.status_code == 200, r.text
    p = r.json()["pessoas"][0]
    assert p["entrada_em"] == "2026-11-18T13:00:00+00:00"
    s = cli.post(f"/brasil/abrigados/{p['id']}/saida", json={"saida_em": "2026-11-18T11:00"}, headers=como(g1))
    assert s.status_code == 200, s.text
    assert s.json()["pessoa"]["saida_em"] == "2026-11-18T14:00:00+00:00"
    # entrada 13:00 UTC (10:00 em Brasília); saída "12:30" sem fuso é 15:30 UTC, depois da entrada
    r2 = chegar(cli, g1, a1, [{"nome": "Fuso Dois Fictício", "nome_mae": "Mãe Fictícia"}], entrada_em="2026-11-18T13:00:00Z")
    pid = r2.json()["pessoas"][0]["id"]
    s2 = cli.post(f"/brasil/abrigados/{pid}/saida", json={"saida_em": "2026-11-18T12:30"}, headers=como(g1))
    assert s2.status_code == 200 and s2.json()["pessoa"]["saida_em"] == "2026-11-18T15:30:00+00:00"


@pytest.mark.parametrize("pessoa", [
    {"nome": "Fulano Fictício", "nome_mae": "Mãe Fictícia", "cpf": "1234567890"},     # 10 dígitos
    {"nome": "Fulano Fictício", "nome_mae": "Mãe Fictícia", "cpf": "123456789012"},   # 12 dígitos
    {"nome": "   ", "nome_mae": "Mãe Fictícia"},
    {"nome": "Fulano Fictício", "nome_mae": ""},
    {"nome": "Fulano Fictício"},
    {"nome": "Fulano Fictício", "nome_mae": "Mãe Fictícia", "necessidades": ["voo"]},
])
def test_pessoa_invalida_422_e_nada_e_gravado(cena, pessoa):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    r = chegar(cli, g1, a1, [{"nome": "Ok Fictício", "nome_mae": "Mãe Ok"}, pessoa])
    assert r.status_code == 422
    assert cli.get(f"/brasil/abrigos/{a1}/lotacao", headers=como(g1)).json()["presentes"] == 3


def test_chegada_sem_pessoas_e_data_invalida_422(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    assert chegar(cli, g1, a1, []).status_code == 422
    assert chegar(cli, g1, a1, [{"nome": "Ok Fictício", "nome_mae": "Mãe Ok"}], entrada_em="ontem").status_code == 422


FORA_DO_CALENDARIO = ["9999-12-31T23:59:59-12:00", "0001-01-01T00:00:00+14:00"]  # em UTC passariam do ano 9999 ou de antes do 1


@pytest.mark.parametrize("valor", FORA_DO_CALENDARIO)
def test_data_fora_do_calendario_em_utc_422_e_nada_e_gravado(cena, valor):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    r = chegar(cli, g1, a1, [{"nome": "Calendário Fictício", "nome_mae": "Mãe Fictícia"}], entrada_em=valor)
    assert r.status_code == 422 and r.json()["detail"].startswith("Data de entrada inválida")
    pid = cena["chegada"]["pessoas"][0]["id"]
    s = cli.post(f"/brasil/abrigados/{pid}/saida", json={"saida_em": valor}, headers=como(g1))
    assert s.status_code == 422 and s.json()["detail"].startswith("Data de saída inválida")
    assert cli.get(f"/brasil/abrigos/{a1}/lotacao", headers=como(g1)).json()["presentes"] == 3  # nada entrou, ninguém saiu


@pytest.mark.parametrize("valor, guardado", [
    ("2026-11-18T13:05:07.123Z", "2026-11-18T13:05:07+00:00"),
    ("2026-11-18T09:05:07-04:00", "2026-11-18T13:05:07+00:00"),
    ("2026-11-18T10:05:07.999999-03:00", "2026-11-18T13:05:07+00:00"),
])
def test_entrada_com_z_outro_fuso_ou_fracao_fica_em_utc_com_segundos_inteiros(cena, valor, guardado):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    r = chegar(cli, g1, a1, [{"nome": "Formato Fictício", "nome_mae": "Mãe Fictícia"}], entrada_em=valor)
    assert r.status_code == 200, r.text
    assert r.json()["pessoas"][0]["entrada_em"] == guardado


def test_cpf_em_branco_ou_so_pontuacao_vira_nulo(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    r = chegar(cli, g1, a1, [{"nome": "Sem Cpf Fictício", "nome_mae": "Mãe Fictícia", "cpf": " .- "}])
    assert r.status_code == 200 and r.json()["pessoas"][0]["cpf"] is None


@pytest.mark.parametrize("cpf", ["123.456.789-0a", "abc12345678901", "123/456/789-01", "１２３４５６７８９０１"])
def test_cpf_com_letra_ou_outro_caractere_422(cena, cpf):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    r = chegar(cli, g1, a1, [{"nome": "Letra Fictícia", "nome_mae": "Mãe Fictícia", "cpf": cpf}])
    assert r.status_code == 422 and "só números" in r.json()["detail"]
    assert cli.get(f"/brasil/abrigos/{a1}/lotacao", headers=como(g1)).json()["presentes"] == 3


def test_cpf_com_pontos_hifen_e_espacos_vale(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    r = chegar(cli, g1, a1, [{"nome": "Pontuado Fictício", "nome_mae": "Mãe Fictícia", "cpf": " 123.456.789 - 01 "}])
    assert r.status_code == 200 and r.json()["pessoas"][0]["cpf"] == "12345678901"


def test_passar_da_capacidade_avisa_mas_registra(api):
    cli, _ = api
    g1 = cli.post("/brasil/dev/usuario/gestor").json()["id"]
    aid = abrigo(cli, g1, capacidade=2)
    r = chegar(cli, g1, aid, FAMILIA)
    assert r.status_code == 200
    assert r.json()["lotacao"] == {"capacidade": 2, "presentes": 3, "livres": 0, "lotado": True, "acima": 1}
    assert any("capacidade" in a for a in r.json()["avisos"])
    assert "O abrigo passou da capacidade: 3 pessoas para 2 vagas." in r.json()["avisos"]


def test_aviso_de_capacidade_com_1_vaga_fala_no_singular(api):
    cli, _ = api
    g1 = cli.post("/brasil/dev/usuario/gestor").json()["id"]
    aid = abrigo(cli, g1, capacidade=1)
    r = chegar(cli, g1, aid, FAMILIA[:2])
    assert r.status_code == 200
    assert "O abrigo passou da capacidade: 2 pessoas para 1 vaga." in r.json()["avisos"]


def test_cpf_repetido_no_mesmo_abrigo_avisa_sem_bloquear(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    r = chegar(cli, g1, a1, [{"nome": "Outro Fictício", "nome_mae": "Outra Mãe", "cpf": "12345678901"}])
    assert r.status_code == 200 and any("CPF" in a for a in r.json()["avisos"])
    # CPF igual em outro abrigo não é aviso (o gestor não vê os outros)
    r2 = chegar(cli, cena["g2"], cena["a2"], [{"nome": "Outro Fictício", "nome_mae": "Outra Mãe", "cpf": "12345678901"}])
    assert r2.json()["avisos"] == []


def test_nome_busca_sem_acento_e_minusculo():
    assert nome_busca("  JOÃO  Fictício ") == "joao ficticio"


# ── busca ────────────────────────────────────────────────────────────
def busca(cli, uid, aid, nome):
    """Busca a partir do abrigo `aid` (ADR 0009: a liberação é do abrigo de onde se busca)."""
    return cli.post(f"/brasil/abrigos/{aid}/busca", json={"nome": nome}, headers=como(uid))


def test_busca_e_post_com_nome_no_corpo_e_get_nao_existe(cena):
    """O nome vai no corpo, não na URL: a URL entra no log de acesso do servidor (dados de abrigado nunca em log)."""
    cli, g1, g2, a1 = cena["cli"], cena["g1"], cena["g2"], cena["a1"]
    assert cli.get(f"/brasil/abrigos/{a1}/busca", params={"nome": "joao"}, headers=como(g1)).status_code == 405
    assert cli.post(f"/brasil/abrigos/{a1}/busca", params={"nome": "joao"}, json={}, headers=como(g1)).status_code == 422
    assert cli.post("/brasil/abrigados/busca", json={"nome": "joao"}, headers=como(g1)).status_code == 404  # rota antiga
    cli.post(f"/brasil/dev/abrigos/{cena['a1']}/verificar", headers=como(g1))
    r = busca(cli, g1, cena["a1"], "joana fic").json()  # mesmas regras de escopo pelo POST (outros abrigos pedem nome e sobrenome)
    assert r["escopo"] == "todos" and {x["meu_abrigo"] for x in r["resultados"]} == {False}
    assert {x["meu_abrigo"] for x in busca(cli, g1, cena["a1"], "joao fic").json()["resultados"]} == {True}
    assert busca(cli, g2, cena["a2"], "joao").json() == {"escopo": "este_abrigo", "resultados": [], "limite": 50}


def test_busca_de_gestor_nao_verificado_so_nos_proprios_abrigos(cena):
    cli, g1 = cena["cli"], cena["g1"]
    r = busca(cli, g1, cena["a1"], "fictici").json()
    assert r["escopo"] == "este_abrigo"
    nomes = [x["nome"] for x in r["resultados"]]
    assert "João Fictício da Silva" in nomes and "Joana Fictícia Pereira" not in nomes


def test_busca_sem_acento_acha_com_acento(cena):
    r = busca(cena["cli"], cena["g1"], cena["a1"], "joao").json()
    assert [x["nome"] for x in r["resultados"]] == ["João Fictício da Silva"]
    assert busca(cena["cli"], cena["g1"], cena["a1"], "JOÃO fic").json()["resultados"][0]["nome"] == "João Fictício da Silva"


def test_busca_depois_de_verificar_acha_nos_dois_e_cpf_so_dos_proprios(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    assert cli.post(f"/brasil/dev/abrigos/{a1}/verificar", headers=como(g1)).json()["verificado"] is True
    r = busca(cli, g1, cena["a1"], "joana fic").json()
    assert r["escopo"] == "todos"
    r["resultados"] += busca(cli, g1, cena["a1"], "joao fic").json()["resultados"]  # os próprios e os de outro abrigo, em duas buscas
    por_nome = {x["nome"]: x for x in r["resultados"]}
    assert set(por_nome) == {"João Fictício da Silva", "Joana Fictícia Pereira"}
    meu, outro = por_nome["João Fictício da Silva"], por_nome["Joana Fictícia Pereira"]
    assert meu["cpf"] == "12345678901" and meu["meu_abrigo"] is True
    assert "cpf" not in outro and outro["meu_abrigo"] is False and "11122233344" not in str(r)
    # ADR 0008: de outro abrigo, só o nome e o caminho de contato
    assert outro == {"nome": "Joana Fictícia Pereira", "meu_abrigo": False,
                     "contato": "Entre em contato com a coordenação regional."}
    for vazado in ("Clara Fictícia Pereira", "Escola Fictícia de Canoas", "Canoas"):
        assert vazado not in r_texto(cli, g1, cena["a1"], "joana fic")
    # gestor2 (não verificado) continua só nos dele
    r2 = busca(cli, cena["g2"], cena["a2"], "jo").json()
    assert r2["escopo"] == "este_abrigo" and [x["nome"] for x in r2["resultados"]] == ["Joana Fictícia Pereira"]


def test_abrigo_sensivel_de_outro_gestor_nunca_aparece_na_busca(cena):
    """ADR 0008: abrigo de proteção (sensível) fica fora da busca entre abrigos; o próprio gestor ainda acha."""
    cli, g1, g2 = cena["cli"], cena["g1"], cena["g2"]
    casa = abrigo(cli, g2, nome="Casa de Acolhimento Fictícia", sensivel=True, **CANOAS)
    assert chegar(cli, g2, casa, [{"nome": "Joaquina Fictícia Protegida", "nome_mae": "Mãe Fictícia"}]).status_code == 200
    cli.post(f"/brasil/dev/abrigos/{cena['a1']}/verificar", headers=como(g1))
    r = busca(cli, g1, cena["a1"], "joaquina fic")
    assert r.json()["escopo"] == "todos" and r.json()["resultados"] == [] and "Protegida" not in r.text
    assert [x["nome"] for x in busca(cli, g1, cena["a1"], "joana fic").json()["resultados"]] == ["Joana Fictícia Pereira"]
    # o gestor da casa acha a própria gente, verificado ou não
    for _ in range(2):
        [x] = busca(cli, g2, casa, "joaquina").json()["resultados"]
        assert x["nome"] == "Joaquina Fictícia Protegida" and x["meu_abrigo"] is True and x["abrigo"]["id"] == casa
        cli.post(f"/brasil/dev/abrigos/{casa}/verificar", headers=como(g2))


CHAVES_MEU_ABRIGO = {"nome", "nome_mae", "cpf", "abrigo", "entrada_em", "saida_em", "presente", "meu_abrigo"}
CHAVES_OUTRO_ABRIGO = {"nome", "meu_abrigo", "contato"}


def r_texto(cli, uid, aid, nome) -> str:
    return busca(cli, uid, aid, nome).text


def test_resultado_de_outro_abrigo_tem_so_nome_e_contato(cena):
    cli, g1, g2 = cena["cli"], cena["g1"], cena["g2"]
    cli.post(f"/brasil/dev/abrigos/{cena['a2']}/verificar", headers=como(g2))
    r = busca(cli, g2, cena["a2"], "da silva").json()  # a família de g1, em outro abrigo
    assert r["escopo"] == "todos" and r["resultados"]
    assert set(busca(cli, g2, cena["a2"], "joana fic").json()["resultados"][0]) == CHAVES_MEU_ABRIGO
    for x in r["resultados"]:
        assert set(x) == (CHAVES_MEU_ABRIGO if x["meu_abrigo"] else CHAVES_OUTRO_ABRIGO), x
    outros = [x for x in r["resultados"] if not x["meu_abrigo"]]
    assert sorted(x["nome"] for x in outros) == ["Ana Fictícia da Silva", "João Fictício da Silva", "Pedrinho Fictício da Silva"]
    assert {x["contato"] for x in outros} == {"Entre em contato com a coordenação regional."}
    texto = r_texto(cli, g2, cena["a2"], "silva")  # só gente do abrigo de g1
    for vazado in ("Maria Fictícia da Silva", "Rosa Fictícia Souza", "Abrigo Ginásio Fictício", "Porto Alegre",
                   "12345678901", "98765432100", "nome_mae", "entrada_em", "saida_em", "presente", '"abrigo"'):
        assert vazado not in texto, vazado


def test_quem_saiu_some_da_busca_de_outros_abrigos_e_continua_para_o_dono(cena):
    cli, g1, g2 = cena["cli"], cena["g1"], cena["g2"]
    cli.post(f"/brasil/dev/abrigos/{cena['a2']}/verificar", headers=como(g2))
    assert [x["nome"] for x in busca(cli, g2, cena["a2"], "joao fic").json()["resultados"]] == ["João Fictício da Silva"]
    cli.post(f"/brasil/abrigados/{cena['chegada']['pessoas'][0]['id']}/saida", headers=como(g1))
    assert busca(cli, g2, cena["a2"], "joao fic").json()["resultados"] == []
    [x] = busca(cli, g1, cena["a1"], "joao").json()["resultados"]
    assert x["meu_abrigo"] is True and x["presente"] is False and x["saida_em"]


def test_visao_do_proprio_gestor_continua_completa(cena):
    """O que o dono vê dos próprios abrigos não muda com a ADR 0008: CPF, datas, abrigo e município."""
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    entrada = cena["chegada"]["pessoas"][0]["entrada_em"]
    for verificar in (False, True):
        if verificar:
            cli.post(f"/brasil/dev/abrigos/{a1}/verificar", headers=como(g1))
        [x] = busca(cli, g1, cena["a1"], "joao").json()["resultados"]
        assert x == {"nome": "João Fictício da Silva", "nome_mae": "Maria Fictícia da Silva", "cpf": "12345678901",
                     "abrigo": {"id": a1, "nome": "Abrigo Ginásio Fictício", "municipio": "Porto Alegre"},
                     "entrada_em": entrada, "saida_em": None, "presente": True, "meu_abrigo": True}
    pessoas = cli.get(f"/brasil/abrigos/{a1}/pessoas", headers=como(g1)).json()["grupos"][0]["pessoas"]
    assert [p["cpf"] for p in pessoas] == ["12345678901", "98765432100", None]


def test_busca_mostra_quem_ja_saiu_como_nao_presente(cena):
    cli, g1 = cena["cli"], cena["g1"]
    cli.post(f"/brasil/abrigados/{cena['chegada']['pessoas'][0]['id']}/saida", headers=como(g1))
    [x] = busca(cli, g1, cena["a1"], "joao").json()["resultados"]
    assert x["presente"] is False and x["saida_em"]


def test_muitos_de_outros_abrigos_nao_empurram_a_propria_gente_para_fora(cena):
    """Limite separado: até 50 dos próprios abrigos (com quem saiu) e até 10 de outros; os próprios primeiro."""
    cli, g1, g2, a2 = cena["cli"], cena["g1"], cena["g2"], cena["a2"]
    for i in range(0, 60, 30):
        r = chegar(cli, g2, a2, [{"nome": f"Da Silva Fic {i + j:03d}", "nome_mae": "M Fic"} for j in range(30)])
        assert r.status_code == 200, r.text
    pid = chegar(cli, g1, cena["a1"], [{"nome": "Zeca da Silva", "nome_mae": "M Fic"}]).json()["pessoas"][0]["id"]
    assert cli.post(f"/brasil/abrigados/{pid}/saida", headers=como(g1)).status_code == 200
    cli.post(f"/brasil/dev/abrigos/{cena['a1']}/verificar", headers=como(g1))
    r = busca(cli, g1, cena["a1"], "da silva").json()
    meus = [x for x in r["resultados"] if x["meu_abrigo"]]
    assert sorted(x["nome"] for x in meus) == ["Ana Fictícia da Silva", "João Fictício da Silva",
                                               "Pedrinho Fictício da Silva", "Zeca da Silva"]
    assert [x["presente"] for x in meus if x["nome"] == "Zeca da Silva"] == [False]
    assert r["resultados"][:len(meus)] == meus  # os próprios primeiro
    assert len(r["resultados"]) - len(meus) == r["limite_outros"] == 10 and r["limite"] == 50


@pytest.mark.parametrize("nome", ["", "a", "  b  ", "%"])
def test_busca_curta_422(cena, nome):
    assert busca(cena["cli"], cena["g1"], cena["a1"], nome).status_code == 422


def test_busca_trata_curinga_como_texto(cena):
    # % e _ são pontuação: viram espaço, nunca curinga do LIKE
    assert busca(cena["cli"], cena["g1"], cena["a1"], "%%").status_code == 422
    assert busca(cena["cli"], cena["g1"], cena["a1"], "__").status_code == 422
    assert busca(cena["cli"], cena["g1"], cena["a1"], "jo%o").json()["resultados"] == []
    assert busca(cena["cli"], cena["g1"], cena["a1"], "jo_o").json()["resultados"] == []


def test_nome_busca_tira_pontuacao():
    assert nome_busca("Ana D'Ávila") == nome_busca("Ana D’Ávila") == "ana davila"
    assert nome_busca("Maria-Clara  S. Lima") == "maria clara s lima"


def test_busca_ignora_pontuacao(cena):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    r = chegar(cli, g1, a1, [{"nome": "Ana D'Ávila Fictícia", "nome_mae": "Mãe Fictícia"},
                             {"nome": "Maria-Clara Fictícia", "nome_mae": "Mãe Fictícia"}])
    assert r.status_code == 200, r.text
    for termo, nome in (("davila", "Ana D'Ávila Fictícia"), ("d’avila", "Ana D'Ávila Fictícia"),
                        ("maria clara", "Maria-Clara Fictícia"), ("maria-clara", "Maria-Clara Fictícia")):
        assert [x["nome"] for x in busca(cli, g1, cena["a1"], termo).json()["resultados"]] == [nome], termo


# ── auditoria da busca entre abrigos (ADR 0008) ──────────────────────
def log_de_buscas(rotas) -> list:
    conn = db.conectar(rotas.CFG)
    try:
        return [dict(r) for r in conn.execute("SELECT user_id, consulta, buscado_em, resultados FROM buscas_abrigados_log ORDER BY id")]
    finally:
        conn.close()


def test_toda_busca_entre_abrigos_fica_registrada_mesmo_sem_resultado(cena):
    cli, g1 = cena["cli"], cena["g1"]
    cli.post(f"/brasil/dev/abrigos/{cena['a1']}/verificar", headers=como(g1))
    antes = datetime.now(timezone.utc).replace(microsecond=0)
    assert len(busca(cli, g1, cena["a1"], "  Jo Fic ").json()["resultados"]) == 0
    assert busca(cli, g1, cena["a1"], "ninguem ficticio").json()["resultados"] == []
    assert busca(cli, g1, cena["a1"], "a").status_code == 422  # busca recusada não roda, não registra
    log = log_de_buscas(cena["rotas"])
    assert [(x["user_id"], x["consulta"], x["resultados"]) for x in log] == [(g1, "jo fic", 0), (g1, "ninguem ficticio", 0)]
    for x in log:
        quando = datetime.fromisoformat(x["buscado_em"])
        assert quando.utcoffset() == timedelta(0) and antes <= quando <= datetime.now(timezone.utc)


@pytest.mark.parametrize("consulta,termo", [
    ("." * 150 + " Joana Fictícia Pereira", "joana ficticia pereira"),
    ("j" + "'" * 150 + "oana ficticia", "joana ficticia"),
    ("j" + "́" * 150 + "oana ficticia", "joana ficticia"),
    ("-" * 190 + "joana fic", "joana fic"),
])
def test_registro_guarda_o_termo_usado_mesmo_com_enchimento(cena, consulta, termo):
    """Enchimento que a normalização apaga não esconde do registro o nome de fato buscado."""
    cli, g1 = cena["cli"], cena["g1"]
    cli.post(f"/brasil/dev/abrigos/{cena['a1']}/verificar", headers=como(g1))
    assert len(consulta) <= 200
    assert [x["nome"] for x in busca(cli, g1, cena["a1"], consulta).json()["resultados"]] == ["Joana Fictícia Pereira"]
    assert [(x["consulta"], x["resultados"]) for x in log_de_buscas(cena["rotas"])] == [(termo, 1)]


@pytest.mark.parametrize("consulta", ["." * 250 + " joana ficticia pereira", "-" * 199 + "joana", "a" * 5000])
def test_busca_com_mais_de_200_caracteres_422_e_nao_registra(cena, consulta):
    cli, g1 = cena["cli"], cena["g1"]
    cli.post(f"/brasil/dev/abrigos/{cena['a1']}/verificar", headers=como(g1))
    r = busca(cli, g1, cena["a1"], consulta)
    assert r.status_code == 422 and r.json()["detail"] == "Digite no máximo 200 caracteres do nome"
    assert log_de_buscas(cena["rotas"]) == []


def test_busca_fica_registrada_mesmo_se_montar_a_resposta_falhar(cena, monkeypatch):
    """O registro é gravado logo depois da consulta: um erro ao montar os resultados não apaga o rastro."""
    from middleware.brasil import malha
    cli, g1 = cena["cli"], cena["g1"]
    cli.post(f"/brasil/dev/abrigos/{cena['a1']}/verificar", headers=como(g1))

    class Quebrada:
        def info(self, *_):
            raise RuntimeError("malha quebrada")
    monkeypatch.setattr(malha, "carregar", lambda: Quebrada())
    with pytest.raises(RuntimeError):
        busca(cli, g1, cena["a1"], "joao fic")
    assert [(x["user_id"], x["consulta"], x["resultados"]) for x in log_de_buscas(cena["rotas"])] == [(g1, "joao fic", 1)]


def test_busca_so_nos_proprios_abrigos_nao_e_registrada(cena):
    cli = cena["cli"]
    assert busca(cli, cena["g1"], cena["a1"], "joao").json()["escopo"] == "este_abrigo"
    assert busca(cli, cena["g2"], cena["a2"], "nada").json()["escopo"] == "este_abrigo"
    assert log_de_buscas(cena["rotas"]) == []


def suspeito(caminho: str) -> bool:
    """Caminho que poderia expor o registro de buscas (`/brasil/login` não conta)."""
    partes = caminho.lower().replace("_", "/").replace("-", "/").strip("/").split("/")
    return any(p in ("log", "logs", "auditoria", "buscas", "historico") for p in partes)


def test_registro_de_buscas_nao_sai_por_nenhuma_rota(cena):
    """Só gravado: nenhuma rota da API nem ação da POLITICA lê a tabela, e nenhum perfil vê o que foi buscado."""
    import os
    from fastapi import FastAPI
    cli, rotas, g1 = cena["cli"], cena["rotas"], cena["g1"]
    cli.post(f"/brasil/dev/abrigos/{cena['a1']}/verificar", headers=como(g1))
    busca(cli, g1, cena["a1"], "Rastro Fictício Auditado")
    assert log_de_buscas(rotas)[0]["consulta"] == "rastro ficticio auditado"
    app = FastAPI()
    app.include_router(rotas.router)
    caminhos = list(app.openapi()["paths"])
    assert "/brasil/abrigos/{abrigo_id}/busca" in caminhos and not [c for c in caminhos if suspeito(c)]
    raiz = os.path.join(os.path.dirname(__file__), "..", "..", "..")
    # (POLITICA e rotas do Flask: test_frontend.py::test_registro_de_buscas_nao_tem_acao_nem_pagina)
    # só db.py (esquema), merge_brasil.py e o INSERT em abrigados.py citam a tabela
    pasta = os.path.join(raiz, "middleware", "brasil")
    citam = {f for f in os.listdir(pasta) if f.endswith(".py")
             and "buscas_abrigados_log" in open(os.path.join(pasta, f), encoding="utf-8").read()}
    assert citam == {"db.py", "merge_brasil.py", "abrigados.py"}
    fonte = open(os.path.join(pasta, "abrigados.py"), encoding="utf-8").read()
    assert fonte.count("buscas_abrigados_log") == 3 and "INSERT INTO buscas_abrigados_log" in fonte  # docstring + COUNT do limite + INSERT
    for base, _, arquivos in os.walk(os.path.join(raiz, "frontend", "brasil")):
        for f in arquivos:
            if f.endswith((".py", ".js", ".html")) and "tests" not in base:
                assert "buscas_abrigados_log" not in open(os.path.join(base, f), encoding="utf-8").read(), f
    for perfil in ("voluntario", "ong", "admin", "gestor", "gestor2"):
        uid = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
        h = como(uid)
        for r in (cli.get("/brasil/abrigos", headers=h), cli.get(f"/brasil/usuarios/{uid}", headers=h),
                  cli.get("/brasil/crises", headers=h), busca(cli, uid, cena["a2" if perfil == "gestor2" else "a1"], "rastro")):
            assert "Rastro" not in r.text and "buscado_em" not in r.text, (perfil, r.url)


# ── privacidade (Done-when #4) ───────────────────────────────────────
def _rotas_de_pessoas(c):
    pid = c["chegada"]["pessoas"][0]["id"]
    return [
        ("POST", f"/brasil/abrigos/{c['a1']}/chegadas", {"pessoas": [{"nome": "Intruso Fictício", "nome_mae": "Mãe"}]}),
        ("GET", f"/brasil/abrigos/{c['a1']}/pessoas", None),
        ("POST", f"/brasil/abrigados/{pid}/saida", {}),
        ("GET", f"/brasil/abrigos/{c['a1']}/lotacao", None),
        ("POST", f"/brasil/abrigos/{c['a1']}/busca", {"nome": "joao"}),
    ]


@pytest.mark.parametrize("perfil", ["voluntario", "ong", "admin"])
@pytest.mark.parametrize("i", range(5))
def test_outros_perfis_recebem_403_em_toda_rota_de_pessoas(cena, perfil, i):
    cli = cena["cli"]
    uid = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
    metodo, caminho, corpo = _rotas_de_pessoas(cena)[i]
    r = cli.request(metodo, caminho, json=corpo, headers=como(uid))
    assert r.status_code == 403 and "Fictíci" not in r.text
    assert cli.request(metodo, caminho, json=corpo).status_code == 401  # sem identidade


@pytest.mark.parametrize("i", range(5))
def test_outro_gestor_recebe_404_nas_pessoas_do_abrigo_alheio(cena, i):
    cli = cena["cli"]
    metodo, caminho, corpo = _rotas_de_pessoas(cena)[i]
    r = cli.request(metodo, caminho, json=corpo, headers=como(cena["g2"]))
    assert r.status_code == 404 and "Fictíci" not in r.text
    assert cli.get(f"/brasil/abrigos/{cena['a1']}/lotacao", headers=como(cena["g1"])).json()["presentes"] == 3
    assert cli.get(f"/brasil/abrigos/{cena['a1']}/pessoas", headers=como(cena["g1"])).json()["grupos"][0]["pessoas"][0]["presente"]


def test_saida_de_pessoa_inexistente_404(cena):
    assert cena["cli"].post("/brasil/abrigados/99999/saida", headers=como(cena["g1"])).status_code == 404


def test_saida_de_pessoa_de_outro_gestor_responde_igual_a_inexistente(cena):
    """Não dá para descobrir pelo 404 se o id existe, nem pelo 409/422 se a pessoa saiu ou quando entrou."""
    cli, g1, g2, pid = cena["cli"], cena["g1"], cena["g2"], cena["pessoa_g2"]

    def resposta(i, **kw):
        r = cli.post(f"/brasil/abrigados/{i}/saida", headers=como(g1), **kw)
        return r.status_code, r.json()
    inexistente = resposta(999999)
    assert inexistente == (404, {"detail": "Pessoa não encontrada"})
    assert resposta(pid) == inexistente
    assert resposta(pid, json={"saida_em": "2020-01-01T00:00"}) == inexistente  # antes da entrada: seria 422
    assert resposta(pid, json={"saida_em": "lixo"}) == inexistente
    assert cli.post(f"/brasil/abrigados/{pid}/saida", headers=como(g2)).status_code == 200
    assert resposta(pid) == inexistente  # já saiu: seria 409


@pytest.mark.parametrize("perfil", ["voluntario", "ong", "admin"])
def test_dados_de_abrigados_nao_aparecem_para_outros_perfis(cena, perfil):
    cli, rotas = cena["cli"], cena["rotas"]
    conn = db.conectar(rotas.CFG)
    conn.execute("INSERT INTO crises (id, title, country, lat, lon, severity, uf) VALUES ('cemaden-x','Chuva fictícia','Brasil',-30.03,-51.22,3,'RS')")
    conn.execute("INSERT INTO abrigo_crises (abrigo_id, crisis_id) VALUES (?, 'cemaden-x')", (cena["a1"],))
    conn.commit()
    conn.close()
    uid = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
    h = como(uid)
    respostas = [cli.get("/brasil/crises", headers=h), cli.get("/brasil/crises"), cli.get("/brasil/abrigos", headers=h),
                 cli.get(f"/brasil/usuarios/{uid}", headers=h)]
    if perfil != "admin":
        respostas.append(cli.get(f"/brasil/usuarios/{uid}/inscricoes", headers=h))
    for r in respostas:
        for dado in DADOS_PESSOAIS:
            assert dado not in r.text, (r.url, dado)


def test_listagem_de_abrigos_do_gestor_so_tem_a_contagem(cena):
    r = cena["cli"].get("/brasil/abrigos", headers=como(cena["g1"]))
    for dado in DADOS_PESSOAIS:
        assert dado not in r.text
    assert r.json()[0]["presentes"] == 3


def test_rotas_de_pessoas_nao_imprimem_dados(cena, capsys, caplog):
    cli, g1, a1 = cena["cli"], cena["g1"], cena["a1"]
    caplog.set_level("DEBUG")
    chegar(cli, g1, a1, [{"nome": "Silencioso Fictício", "nome_mae": "Mãe Silenciosa", "cpf": "55566677788"}])
    cli.get(f"/brasil/abrigos/{a1}/pessoas", headers=como(g1))
    busca(cli, g1, cena["a1"], "silencioso")
    saida = capsys.readouterr()
    texto = saida.out + saida.err + caplog.text
    for dado in ("Silencioso", "Mãe Silenciosa", "55566677788"):
        assert dado not in texto


# ── limites da busca em outros abrigos (ADR 0008, emenda) ────────────
def verificar(cena, uid=None, abrigo_id=None):
    uid = uid or cena["g1"]
    r = cena["cli"].post(f"/brasil/dev/abrigos/{abrigo_id or cena['a1']}/verificar", headers=como(uid))
    assert r.status_code == 200, r.text


def log_direto(rotas, uid, buscado_em, consulta="antigo ficticio"):
    conn = db.conectar(rotas.CFG)
    try:
        conn.execute("INSERT INTO buscas_abrigados_log (user_id, consulta, buscado_em, resultados) VALUES (?,?,?,0)",
                     (uid, consulta, buscado_em))
        conn.commit()
    finally:
        conn.close()


def ha(segundos) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=segundos)).isoformat(timespec="seconds")


@pytest.mark.parametrize("termo", ["joana", "joana a", "j p", "a b"])
def test_outros_abrigos_exigem_duas_palavras_de_duas_letras(cena, termo):
    """Verificado, mas sem nome e sobrenome: só os próprios abrigos, com aviso; não consulta outros, não registra."""
    cli, g1 = cena["cli"], cena["g1"]
    verificar(cena)
    chegar(cli, g1, cena["a1"], [{"nome": "Joana Ficticia Propria", "nome_mae": "Mae Ficticia"}])
    r = busca(cli, g1, cena["a1"], termo).json()
    assert r["escopo"] == "todos" and r["aviso"] == AVISO_NOME_COMPLETO
    assert all(x["meu_abrigo"] for x in r["resultados"]) and "Joana Fictícia Pereira" not in str(r)
    assert log_de_buscas(cena["rotas"]) == []


def test_busca_com_duas_palavras_valida_consulta_outros_registra_e_nao_traz_aviso(cena):
    cli, g1 = cena["cli"], cena["g1"]
    verificar(cena)
    r = busca(cli, g1, cena["a1"], "joana ficticia").json()
    assert "aviso" not in r and r["limite_outros"] == 10
    assert [x["nome"] for x in r["resultados"]] == ["Joana Fictícia Pereira"]
    assert [(x["consulta"], x["resultados"]) for x in log_de_buscas(cena["rotas"])] == [("joana ficticia", 1)]
    # palavra de 1 letra no meio não conta, mas duas de 2+ bastam
    assert "aviso" not in busca(cli, g1, cena["a1"], "joana d ficticia").json()


def test_busca_nos_proprios_abrigos_nao_muda_com_uma_palavra(cena):
    """Mesmo mínimo (2 letras), mesmos resultados, sem aviso para quem não é verificado; verificado ganha só o aviso."""
    cli, g1, g2 = cena["cli"], cena["g1"], cena["g2"]
    antes = busca(cli, g1, cena["a1"], "jo").json()
    assert antes == {"escopo": "este_abrigo", "limite": 50,
                     "resultados": [x for x in antes["resultados"] if x["meu_abrigo"]]}
    assert [x["nome"] for x in antes["resultados"]] == ["João Fictício da Silva"]
    assert busca(cli, g1, cena["a1"], "a").status_code == 422
    verificar(cena)
    depois = busca(cli, g1, cena["a1"], "jo").json()
    assert depois["resultados"] == antes["resultados"] and depois["aviso"] == AVISO_NOME_COMPLETO
    assert busca(cli, g2, cena["a2"], "jo").json()["resultados"][0]["nome"] == "Joana Fictícia Pereira"


def test_outros_abrigos_devolvem_no_maximo_10_e_o_limite_vem_na_resposta(cena):
    cli, g1, g2 = cena["cli"], cena["g1"], cena["g2"]
    chegar(cli, g2, cena["a2"], [{"nome": f"Maria Ficticia {i:02d}", "nome_mae": "Mae Ficticia"} for i in range(12)])
    verificar(cena)
    r = busca(cli, g1, cena["a1"], "maria ficticia").json()
    assert len(r["resultados"]) == 10 and r["limite_outros"] == 10 and r["limite"] == 50
    assert not any(x["meu_abrigo"] for x in r["resultados"])
    assert [x["nome"] for x in r["resultados"]] == [f"Maria Ficticia {i:02d}" for i in range(10)]
    assert log_de_buscas(cena["rotas"])[-1]["resultados"] == 10
    # os próprios continuam com o limite de 50: 12 pessoas próprias aparecem todas
    chegar(cli, g1, cena["a1"], [{"nome": f"Paulo Ficticio {i:02d}", "nome_mae": "Mae Ficticia"} for i in range(12)])
    assert len(busca(cli, g1, cena["a1"], "paulo ficticio").json()["resultados"]) == 12


def test_31a_busca_em_outros_abrigos_da_429_e_nao_e_registrada(cena):
    cli, g1 = cena["cli"], cena["g1"]
    verificar(cena)
    for _ in range(30):
        assert busca(cli, g1, cena["a1"], "joana ficticia").status_code == 200
    r = busca(cli, g1, cena["a1"], "joana ficticia")
    assert r.status_code == 429 and r.json()["detail"] == MUITAS_BUSCAS
    assert len(log_de_buscas(cena["rotas"])) == 30
    # com termo que não vai a outros abrigos, a busca nos próprios continua liberada e não conta
    assert busca(cli, g1, cena["a1"], "joao").status_code == 200
    assert len(log_de_buscas(cena["rotas"])) == 30


def test_limite_de_buscas_e_por_gestor(cena):
    cli, g1, g2 = cena["cli"], cena["g1"], cena["g2"]
    verificar(cena)
    verificar(cena, g2, cena["a2"])
    for _ in range(30):
        busca(cli, g1, cena["a1"], "joana ficticia")
    assert busca(cli, g1, cena["a1"], "joana ficticia").status_code == 429
    assert busca(cli, g2, cena["a2"], "joao fictício").status_code == 200


def test_buscas_com_mais_de_uma_hora_nao_contam_para_o_limite(cena):
    cli, g1, rotas = cena["cli"], cena["g1"], cena["rotas"]
    verificar(cena)
    for _ in range(40):
        log_direto(rotas, g1, ha(3601))
    for _ in range(29):
        log_direto(rotas, g1, ha(3500))
    assert busca(cli, g1, cena["a1"], "joana ficticia").status_code == 200  # 29 recentes + esta = 30
    assert busca(cli, g1, cena["a1"], "joana ficticia").status_code == 429


def test_busca_recusada_por_limite_nao_consulta_nem_registra(cena):
    cli, g1, rotas = cena["cli"], cena["g1"], cena["rotas"]
    verificar(cena)
    for _ in range(30):
        log_direto(rotas, g1, ha(10))
    r = busca(cli, g1, cena["a1"], "joana ficticia")
    assert r.status_code == 429 and "Joana" not in r.text and len(log_de_buscas(rotas)) == 30


# ── liberação por abrigo verificado (ADR 0009) ───────────────────────
@pytest.fixture
def tres_abrigos(cena):
    """g1 com A (a1, verificado) e B (não verificado); g2 com C (a2, verificado, não sensível). Uma Lia em cada."""
    cli, g1, g2 = cena["cli"], cena["g1"], cena["g2"]
    b = abrigo(cli, g1, nome="Escola Fictícia Beta")
    for uid, aid, sufixo, cpf in ((g1, cena["a1"], "Alfa", "20000000001"), (g1, b, "Beta", "20000000002"),
                                  (g2, cena["a2"], "Gama", "20000000003")):
        r = chegar(cli, uid, aid, [{"nome": f"Lia Fictícia {sufixo}", "nome_mae": f"Mãe Fictícia {sufixo}", "cpf": cpf}])
        assert r.status_code == 200, r.text
    verificar(cena)
    verificar(cena, g2, cena["a2"])
    return {**cena, "b": b}


def test_busca_de_abrigo_nao_verificado_fica_nele_mesmo_com_outro_abrigo_do_gestor_verificado(tres_abrigos):
    c = tres_abrigos
    for termo in ("lia ficticia", "lia"):
        r = busca(c["cli"], c["g1"], c["b"], termo).json()
        assert set(r) == {"escopo", "resultados", "limite"} and r["escopo"] == "este_abrigo"
        [x] = r["resultados"]
        assert x["nome"] == "Lia Fictícia Beta" and x["cpf"] == "20000000002" and x["abrigo"]["id"] == c["b"]
        assert set(x) == CHAVES_MEU_ABRIGO and x["meu_abrigo"] is True
        assert "Alfa" not in str(r) and "Gama" not in str(r)
    assert log_de_buscas(c["rotas"]) == []  # não consulta outros abrigos, não conta no limite, não registra


def test_busca_de_abrigo_verificado_traz_todos_os_abrigos_do_gestor_e_de_outros_so_o_nome(tres_abrigos):
    c = tres_abrigos
    r = busca(c["cli"], c["g1"], c["a1"], "lia ficticia")
    dados = r.json()
    assert dados["escopo"] == "todos" and "aviso" not in dados
    meus = {x["nome"]: x for x in dados["resultados"] if x["meu_abrigo"]}
    assert set(meus) == {"Lia Fictícia Alfa", "Lia Fictícia Beta"}  # o B não verificado entra completo
    for nome, aid, cpf in (("Lia Fictícia Alfa", c["a1"], "20000000001"), ("Lia Fictícia Beta", c["b"], "20000000002")):
        assert set(meus[nome]) == CHAVES_MEU_ABRIGO and meus[nome]["cpf"] == cpf and meus[nome]["abrigo"]["id"] == aid
    outros = [x for x in dados["resultados"] if not x["meu_abrigo"]]
    assert outros == [{"nome": "Lia Fictícia Gama", "meu_abrigo": False, "contato": "Entre em contato com a coordenação regional."}]
    for vazado in ("Mãe Fictícia Gama", "20000000003", "Escola Fictícia de Canoas"):
        assert vazado not in r.text
    assert [(x["user_id"], x["consulta"], x["resultados"]) for x in log_de_buscas(c["rotas"])] == [(c["g1"], "lia ficticia", 3)]


def test_busca_a_partir_de_abrigo_de_outro_gestor_e_recusada_sem_consultar_nem_registrar(tres_abrigos, monkeypatch):
    c = tres_abrigos
    comandos = []
    original = db.conectar

    def conectar_com_rastro(cfg):
        conn = original(cfg)
        conn.set_trace_callback(comandos.append)
        return conn
    monkeypatch.setattr(db, "conectar", conectar_com_rastro)
    r = busca(c["cli"], c["g1"], c["a2"], "lia ficticia")  # o C é verificado, mas é de outro gestor
    inexistente = busca(c["cli"], c["g1"], 999999, "lia ficticia")
    monkeypatch.setattr(db, "conectar", original)
    assert r.status_code == 404 and r.json() == inexistente.json() == {"detail": "Abrigo não encontrado"}
    assert comandos and not [s for s in comandos if "abrigados" in s]  # só leu o abrigo: nem pessoas, nem registro
    assert log_de_buscas(c["rotas"]) == []
