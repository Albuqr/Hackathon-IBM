"""O que a ONG vê dos seus abrigos (ADR 0018, critérios 20 a 23 e a parte 3 e 4 do escopo): contagens com o número de 1 a 4
escondido, nunca nomes, sensível sem endereço, sem totais. Os vínculos são gravados direto em `ong_abrigos` (a parte dos
convites é outra)."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from token_api import identidade

POA = 4314902
AGORA = "2026-12-16T10:00:00+00:00"
CHAVES = {"id", "nome", "municipio", "uf", "tipo", "ativo", "verificado", "sensivel", "relacao", "sem_gestor",
          "gestor_email", "convite_pendente", "capacidade", "presentes", "necessidades_especiais", "endereco", "grupos"}
NECESSIDADES = ("idoso", "deficiencia", "saude", "gestante")
NOMES = ("Ana Fictícia Teste", "Mãe Fictícia Teste", "Bruno Fictício Teste")
CPF = "12345678909"


def como(uid) -> dict:
    return identidade(uid)


def sql(rotas, comando, params=()):
    from middleware.brasil import db
    conn = db.conectar(rotas.CFG)
    try:
        cur = conn.execute(comando, params)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def consulta(rotas, comando, params=()):
    from middleware.brasil import db
    conn = db.conectar(rotas.CFG)
    try:
        return [dict(r) for r in conn.execute(comando, params)]
    finally:
        conn.close()


@pytest.fixture
def cena(api):
    cli, rotas = api
    ids = {p: cli.post(f"/brasil/dev/usuario/{p}").json()["id"]
           for p in ("ong", "gestor", "gestor2", "regional", "admin", "voluntario")}
    ids["ong2"] = sql(rotas, "INSERT INTO users (email, password_hash, role, name) VALUES ('ong2@teste.brasil', 'h', 'org', 'ONG Dois')")
    c = SimpleNamespace(cli=cli, rotas=rotas, ids=ids, ong=ids["ong"])

    def abrigo(nome, gestor, ong=None, relacao="criado", encerrado=None, sensivel=0, capacidade=50):
        aid = sql(rotas, "INSERT INTO abrigos (gestor_id, nome, endereco, lat, lon, municipio_ibge, uf, capacidade, tipo, sensivel) "
                         "VALUES (?, ?, 'Rua Fictícia, 1', -30.03, -51.21, ?, 'RS', ?, 'temporario', ?)",
                  (gestor, nome, POA, capacidade, sensivel))
        if ong:
            sql(rotas, "INSERT INTO ong_abrigos (abrigo_id, ong_id, relacao, desde, encerrado_em) VALUES (?,?,?,?,?)",
                (aid, ong, relacao, AGORA, encerrado))
        return aid

    def pessoas(aid, total, com=(), saidas=0):
        """`total` pessoas presentes; as primeiras `len(com)` têm uma necessidade cada; `saidas` já saíram."""
        for i in range(total + saidas):
            nec = [com[i]] if i < len(com) else []
            sql(rotas, "INSERT INTO abrigados (abrigo_id, nome, nome_mae, cpf, nome_busca, entrada_em, saida_em, necessidades) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (aid, NOMES[0], NOMES[1], CPF, "ana ficticia teste", AGORA, AGORA if i >= total else None, json.dumps(nec)))

    c.abrigo, c.pessoas = abrigo, pessoas
    return c


def ver(c, uid=None, caminho="/brasil/ong/abrigos"):
    return c.cli.get(caminho, headers=como(uid or c.ong))


# ── acesso (3 e 4) ─────────────────────────────────────────────────────
@pytest.mark.parametrize("caminho", ["/brasil/ong/abrigos", "/brasil/ong/itens"])
def test_sem_identidade_401_e_so_org_entra(cena, caminho):
    assert cena.cli.get(caminho).status_code == 401
    for perfil in ("voluntario", "gestor", "regional", "admin"):
        assert ver(cena, cena.ids[perfil], caminho).status_code == 403, perfil
    assert ver(cena, cena.ids["ong"], caminho).status_code == 200


def test_so_o_vinculo_atual_da_propria_ong_sem_centro(cena):
    g = cena.ids["gestor"]
    meu = cena.abrigo("Meu Abrigo", cena.ong, cena.ong)
    trazido = cena.abrigo("Trazido", g, cena.ong, "trazido")
    cena.abrigo("Saiu", g, cena.ong, "trazido", encerrado=AGORA)
    cena.abrigo("De Outra ONG", cena.ids["ong2"], cena.ids["ong2"])
    cena.abrigo("Sem ONG", g)
    centro = cena.abrigo("Centro Fictício", cena.ong, cena.ong)
    sql(cena.rotas, "INSERT INTO centros (abrigo_id) VALUES (?)", (centro,))
    assert {a["id"] for a in ver(cena).json()} == {meu, trazido}
    assert ver(cena, cena.ids["ong2"]).json()[0]["nome"] == "De Outra ONG"
    assert len(ver(cena, cena.ids["ong2"]).json()) == 1


def test_sem_gestor_primeiro_depois_por_nome(cena):
    g = cena.ids["gestor"]
    cena.abrigo("Beta com gestor", g, cena.ong, "trazido")
    cena.abrigo("Alfa com gestor", g, cena.ong, "trazido")
    cena.abrigo("Zeta sem gestor", cena.ong, cena.ong)
    cena.abrigo("Gama sem gestor", cena.ong, cena.ong)
    lista = ver(cena).json()
    assert [a["nome"] for a in lista] == ["Gama sem gestor", "Zeta sem gestor", "Alfa com gestor", "Beta com gestor"]
    assert [a["sem_gestor"] for a in lista] == [True, True, False, False]


# ── contagens (20) ─────────────────────────────────────────────────────
@pytest.mark.parametrize("n, rotulo", [(0, "0"), (1, "menos de 5"), (2, "menos de 5"), (3, "menos de 5"), (4, "menos de 5"),
                                       (5, "5"), (12, "12")])
def test_contagem_de_presentes_esconde_de_1_a_4(cena, n, rotulo):
    aid = cena.abrigo("Contado", cena.ong, cena.ong)
    cena.pessoas(aid, n, saidas=3)  # quem já saiu não conta
    r = ver(cena)
    esperado = {"n": None, "rotulo": rotulo} if 1 <= n <= 4 else {"n": n, "rotulo": rotulo}
    assert r.json()[0]["presentes"] == esperado
    if 1 <= n <= 4:
        assert not re.search(rf"\b{n}\b", json.dumps(r.json()[0]["presentes"]))


@pytest.mark.parametrize("n, rotulo", [(0, "0"), (3, "menos de 5"), (5, "5")])
@pytest.mark.parametrize("necessidade", NECESSIDADES)
def test_mesma_regra_nas_quatro_necessidades(cena, necessidade, n, rotulo):
    aid = cena.abrigo("Contado", cena.ong, cena.ong)
    cena.pessoas(aid, 8, com=[necessidade] * n)
    nec = ver(cena).json()[0]["necessidades_especiais"]
    assert set(nec) == set(NECESSIDADES)
    assert nec[necessidade]["rotulo"] == rotulo
    assert nec[necessidade]["n"] == (None if rotulo == "menos de 5" else n)
    assert all(nec[o]["rotulo"] == "0" for o in NECESSIDADES if o != necessidade)


def test_capacidade_sai_exata_e_nao_ha_total_nem_vagas(cena):
    cena.abrigo("A", cena.ong, cena.ong, capacidade=7)
    cena.abrigo("B", cena.ong, cena.ong, capacidade=9)
    r = ver(cena)
    assert [a["capacidade"] for a in r.json()] == [7, 9]
    assert not re.search(r"total|vaga|livre|lotad", r.text.lower())
    assert isinstance(r.json(), list)  # nada fora da lista: nenhum total no envelope


# ── nunca nomes (21) e sensível (22) ───────────────────────────────────
def test_nenhum_dado_de_pessoa_e_so_as_chaves_da_lista_fechada(cena):
    aid = cena.abrigo("Com Gente", cena.ong, cena.ong)
    cena.pessoas(aid, 6, com=["idoso"] * 5)
    r = ver(cena)
    for proibido in (*NOMES, CPF, "nome_mae", "familia", "entrada_em", "saida_em", "lat", "lon", "estoque", "pedido", "crise"):
        assert proibido not in r.text, proibido
    assert set(r.json()[0]) == CHAVES


def test_sensivel_proprio_aparece_sem_endereco_lat_lon_e_o_alheio_nao(cena):
    cena.abrigo("Aberto", cena.ong, cena.ong)
    cena.abrigo("Protegido Meu", cena.ong, cena.ong, sensivel=1)
    cena.abrigo("Protegido Alheio", cena.ids["ong2"], cena.ids["ong2"], sensivel=1)
    cena.abrigo("Protegido Sem ONG", cena.ids["gestor"], sensivel=1)
    por_nome = {a["nome"]: a for a in ver(cena).json()}
    assert set(por_nome) == {"Aberto", "Protegido Meu"}
    protegido = por_nome["Protegido Meu"]
    assert protegido["sensivel"] is True and protegido["municipio"] and protegido["uf"] == "RS"
    assert set(protegido) == CHAVES - {"endereco"}
    assert por_nome["Aberto"]["endereco"] == "Rua Fictícia, 1"
    assert "lat" not in por_nome["Aberto"] and "lon" not in por_nome["Aberto"]


def test_gestor_email_e_convite_pendente_so_do_que_a_propria_ong_registrou(cena):
    g = cena.ids["gestor"]
    por_convite = cena.abrigo("Por Convite", g, cena.ong)
    esperando = cena.abrigo("Esperando", cena.ong, cena.ong)
    cena.abrigo("Sem Convite", g, cena.ong, "trazido")

    def convite(aid, email, estado, expira):
        sql(cena.rotas, "INSERT INTO ong_convites (ong_id, tipo, abrigo_id, email, codigo_hash, estado, criado_em, expira_em) "
                        "VALUES (?, 'gestao', ?, ?, ?, ?, ?, ?)", (cena.ong, aid, email, email + estado, estado, AGORA, expira))

    convite(por_convite, "gestora@teste.brasil", "aceito", "2099-01-01T00:00:00+00:00")
    convite(esperando, "vencido@teste.brasil", "pendente", "2020-01-01T00:00:00+00:00")
    convite(esperando, "novo@teste.brasil", "pendente", "2099-01-01T00:00:00+00:00")
    por_nome = {a["nome"]: a for a in ver(cena).json()}
    assert por_nome["Por Convite"]["gestor_email"] == "gestora@teste.brasil"
    assert por_nome["Por Convite"]["convite_pendente"] is None
    assert por_nome["Sem Convite"]["gestor_email"] is None
    pendente = por_nome["Esperando"]["convite_pendente"]
    assert (pendente["email"], set(pendente)) == ("novo@teste.brasil", {"id", "email", "expira_em"})
    assert "codigo" not in ver(cena).text


# ── 23: nada de estoque nem de edição para a ONG ───────────────────────
def test_ong_nao_ve_estoque_nem_edita_o_proprio_abrigo(cena):
    aid = cena.abrigo("Meu", cena.ong, cena.ong)
    assert cena.cli.get(f"/brasil/abrigos/{aid}/estoque", headers=como(cena.ong)).status_code == 403
    corpo = {"nome": "X", "endereco": "Y", "lat": -30.03, "lon": -51.21, "capacidade": 10, "tipo": "temporario"}
    assert cena.cli.put(f"/brasil/abrigos/{aid}", json=corpo, headers=como(cena.ong)).status_code == 403


# ── a cor por grupo (ADR 0023) ─────────────────────────────────────────
def test_cada_grupo_leva_so_o_status_do_pior_item(cena):
    aid = cena.abrigo("Meu", cena.ids["gestor"], cena.ong)
    vazio = ver(cena).json()[0]["grupos"]
    assert vazio == dict.fromkeys(("sustento", "profissionais", "energia_mobilidade", "estrutura_ativos"))
    marcar_no_banco = "INSERT INTO abrigo_estoque (abrigo_id, item_id, status_manual, nao_usa) SELECT ?, id, ?, ? FROM itens WHERE nome_busca=?"
    for nome, status, nao_usa in (("agua", "ok", 0), ("alimentos", "precisa", 0), ("cesta basica", "urgente", 1), ("cobertores", "sobrando", 0)):
        sql(cena.rotas, marcar_no_banco, (aid, status, nao_usa, nome))
    assert ver(cena).json()[0]["grupos"] == {**vazio, "sustento": "precisa", "estrutura_ativos": "sobrando"}


# "partes" são as do pedido da ONG, com o que ela mesma digitou
PROIBIDAS = ("dias", "parte", "cobertura", "sugest", "sugerid", "alvo", "consumo", "taxa", "estoque", "cede", "margem", "contad", "vindo")


def chaves(x) -> set[str]:
    if isinstance(x, dict):
        return set(x) | {k for v in x.values() for k in chaves(v)}
    return {k for v in x for k in chaves(v)} if isinstance(x, list) else set()


def test_nenhuma_rota_da_ong_devolve_dias_sugestao_nem_estoque(cena):
    """Toda rota de leitura `/ong/...` do router, com um abrigo que tem conta de verdade; rota nova entra sozinha."""
    gestor = cena.ids["gestor"]
    aid = cena.abrigo("Meu", gestor, cena.ong)
    cena.pessoas(aid, 6)
    agua = consulta(cena.rotas, "SELECT id FROM itens WHERE nome_busca='agua'")[0]["id"]
    assert cena.cli.put(f"/brasil/abrigos/{aid}/estoque/{agua}/contagem", json={"quantidade": 123}, headers=como(gestor)).status_code == 200
    feito = cena.cli.post("/brasil/ong/pedidos", headers=como(cena.ong),
                          json={"item_id": agua, "partes": [{"abrigo_id": aid, "quantidade": 7}]})
    assert feito.status_code == 200, feito.text
    rotas = [p for p, metodos in cena.cli.app.openapi()["paths"].items() if p.startswith("/brasil/ong/") and "get" in metodos]
    assert len(rotas) >= 4
    respostas = [feito] + [ver(cena, caminho=p.replace("{org_id}", str(cena.ong)) + "?lat=-30.03&lon=-51.21") for p in rotas]
    assert [r.status_code for r in respostas] == [200] * len(respostas)
    for r in respostas:
        assert [k for k in chaves(r.json()) - {"partes"} if any(p in k for p in PROIBIDAS)] == [], r.request.url
        assert "123" not in r.text


# ── itens ──────────────────────────────────────────────────────────────
def test_itens_lista_os_existentes_com_a_lista_fechada(cena):
    r = ver(cena, caminho="/brasil/ong/itens")
    assert r.status_code == 200 and len(r.json()) > 10
    assert all(set(i) == {"id", "nome", "grupo", "unidade", "so_necessidade"} for i in r.json())
    assert all(isinstance(i["so_necessidade"], bool) for i in r.json())


# ── guarda do código (33) ──────────────────────────────────────────────
@pytest.mark.parametrize("modulo", ["ong_visao.py", "ong_pedidos.py"])
def test_modulos_da_ong_so_leem_abrigos_pelas_vistas_e_ong_abrigos_so_pelo_helper(modulo):
    fonte = (Path(__file__).parent.parent / modulo).read_text(encoding="utf-8")
    assert not re.search(r"\b(FROM|JOIN)\s+abrigos\b", fonte, re.I), "ler `abrigos` direto"
    assert "ong_abrigos" not in fonte, "ler `ong_abrigos` fora de ong.abrigos_da_ong / ong.abrigo_da_ong"
