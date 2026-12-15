"""Semente de teste (semear_teste.py): abrigos, pessoas e estoque fictícios de gestor e gestor2."""
import importlib

from middleware.brasil import db
from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)


def semear():
    import middleware.brasil.rotas as rotas
    importlib.reload(rotas)  # CFG do banco temporário do `ambiente`
    import middleware.brasil.semear_teste as semente
    semente.main()
    return rotas


def contagens(rotas) -> dict:
    conn = db.conectar(rotas.CFG)
    try:
        g = {p: rotas.dev_usuario(p)["id"] for p in ("gestor", "gestor2")}
        n = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
        return {
            "abrigos_gestor": n("SELECT COUNT(*) FROM abrigos WHERE gestor_id=?", g["gestor"]),
            "abrigos_gestor2": n("SELECT COUNT(*) FROM abrigos WHERE gestor_id=?", g["gestor2"]),
            "verificados": n("SELECT COUNT(*) FROM abrigos WHERE verificado=1"),
            "sensiveis": n("SELECT COUNT(*) FROM abrigos WHERE sensivel=1"),
            "pessoas": n("SELECT COUNT(*) FROM abrigados"),
            "presentes": n("SELECT COUNT(*) FROM abrigados WHERE saida_em IS NULL"),
            "familias": n("SELECT COUNT(*) FROM familias"),
            "familia_de_3": n("SELECT COUNT(*) FROM (SELECT familia_id FROM abrigados WHERE familia_id IS NOT NULL "
                              "GROUP BY familia_id HAVING COUNT(*)=3)"),
            "com_cpf": n("SELECT COUNT(*) FROM abrigados WHERE cpf IS NOT NULL"),
            "com_necessidade": n("SELECT COUNT(*) FROM abrigados WHERE necessidades != '[]'"),
            "estoque": n("SELECT COUNT(*) FROM abrigo_itens"),
            "vinculo_poa4": n("SELECT COUNT(*) FROM abrigo_crises WHERE crisis_id='teste-poa-4'"),
            "itens": n("SELECT COUNT(*) FROM itens"),
            # a API recusa chegada em abrigo inativo; a semente grava direto, então confere aqui
            "pessoas_em_inativo": n("SELECT COUNT(*) FROM abrigados p JOIN abrigos a ON a.id=p.abrigo_id WHERE a.ativo=0"),
        }
    finally:
        conn.close()


def test_semente_cria_abrigos_pessoas_e_estoque_ficticios_e_e_idempotente(ambiente, capsys):
    rotas = semear()
    primeira = contagens(rotas)
    assert primeira == {"abrigos_gestor": 1, "abrigos_gestor2": 3, "verificados": 0, "sensiveis": 1,
                        "pessoas": 10, "presentes": 9, "familias": 2, "familia_de_3": 1, "com_cpf": 0,
                        "com_necessidade": 5, "estoque": 9, "vinculo_poa4": 1, "itens": primeira["itens"],
                        "pessoas_em_inativo": 0}
    saida = capsys.readouterr().out
    assert "abrigos: 4" in saida and "pessoas: 10 (9 presentes)" in saida
    conn = db.conectar(rotas.CFG)
    nomes = [r[0] for r in conn.execute("SELECT nome FROM abrigados")] + [r[0] for r in conn.execute("SELECT nome_mae FROM abrigados")]
    conn.close()
    assert not any(nome in saida for nome in nomes)  # o resumo nunca tem nome de pessoa

    semear()
    assert contagens(rotas) == primeira  # segunda rodada recria, não duplica


def test_semente_pela_api_estoque_lotacao_e_busca_sem_verificar(ambiente):
    rotas = semear()
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(rotas.router)
    cli = TestClient(app)
    g1 = identidade(rotas.dev_usuario("gestor")["id"])
    (abrigo,) = cli.get("/brasil/abrigos", headers=g1).json()
    assert abrigo["verificado"] is False and abrigo["capacidade"] == 60 and abrigo["presentes"] == 5
    assert abrigo["municipio"] == "Porto Alegre" and [c["id"] for c in abrigo["crises"]] == ["teste-poa-4"]
    estoque = {x["nome"]: x["status"] for x in cli.get(f"/brasil/abrigos/{abrigo['id']}/estoque", headers=g1).json()}
    assert estoque["Água"] == "urgente" and estoque["Colchões"] == "sobrando" and estoque["Equipe de saúde"] == "precisa"
    # não verificado: a busca só acha gente deste abrigo
    busca = cli.post(f"/brasil/abrigos/{abrigo['id']}/busca", json={"nome": "exemplo"}, headers=g1).json()
    assert busca["escopo"] == "este_abrigo" and busca["resultados"]
    assert all(r["meu_abrigo"] for r in busca["resultados"])


def test_semente_casa_de_acolhimento_e_sensivel_e_fica_fora_da_busca_de_outro_gestor(ambiente):
    """ADR 0008: a Casa de Acolhimento de Teste (sensível) não aparece para `gestor`, mesmo verificado."""
    rotas = semear()
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(rotas.router)
    cli = TestClient(app)
    g1 = identidade(rotas.dev_usuario("gestor")["id"])
    g2 = identidade(rotas.dev_usuario("gestor2")["id"])
    casa = [a for a in cli.get("/brasil/abrigos", headers=g2).json() if a["nome"] == "Casa de Acolhimento de Teste"]
    assert len(casa) == 1 and casa[0]["sensivel"] is True
    (abrigo,) = cli.get("/brasil/abrigos", headers=g1).json()
    cli.post(f"/brasil/dev/abrigos/{abrigo['id']}/verificar", headers=g1)
    r = cli.post(f"/brasil/abrigos/{abrigo['id']}/busca", json={"nome": "joana ficticia reis"}, headers=g1)
    assert r.json()["escopo"] == "todos" and r.json()["resultados"] == [] and "Joana" not in r.text
    assert len(cli.post(f"/brasil/abrigos/{casa[0]['id']}/busca", json={"nome": "joana ficticia reis"}, headers=g2).json()["resultados"]) == 1


def test_semente_traz_dois_regionais_confirmados_e_um_pendente_mesmo_repetida(ambiente):
    rotas = semear()
    uid = rotas.dev_usuario("regional_pendente")["id"]
    conn = db.conectar(rotas.CFG)
    conn.execute("UPDATE regionais SET status='confirmado' WHERE user_id=?", (uid,))  # o admin confirmou no teste anterior
    conn.commit()
    conn.close()
    rotas = semear()  # repetir a semente volta ao começo do roteiro
    conn = db.conectar(rotas.CFG)
    try:
        status = dict(conn.execute("SELECT u.email, r.status FROM regionais r JOIN users u ON u.id=r.user_id").fetchall())
    finally:
        conn.close()
    assert status == {"regional@teste.brasil": "confirmado", "regional2@teste.brasil": "confirmado",
                      "regional.pendente@teste.brasil": "pendente"}


def test_semente_com_regionais_dividindo_canoas_e_um_abrigo_sem_cobertura(ambiente):
    """ADR 0011: `regional` cobre Porto Alegre e Canoas, `regional2` cobre Canoas e Esteio; o abrigo de Eldorado do Sul
    fica sem Regional e aparece para o mais próximo. Repetir a semente depois de assumir e verificar volta ao começo."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    def cliente(rotas):
        app = FastAPI()
        app.include_router(rotas.router)
        return TestClient(app)

    def painel(cli, h):
        return {a["nome"]: a for a in cli.get("/brasil/regional/painel", headers=h).json()["abrigos"]}

    rotas = semear()
    cli = cliente(rotas)
    r1 = identidade(rotas.dev_usuario("regional")["id"])
    r2 = identidade(rotas.dev_usuario("regional2")["id"])
    p1, p2 = painel(cli, r1), painel(cli, r2)
    canoas = {"Ginásio Municipal de Teste", "Casa de Acolhimento de Teste"}
    assert set(p1) == {"Ginásio da Escola Estadual Fictícia", "Escola Fictícia de Eldorado do Sul"} | canoas
    assert set(p2) == {"Ginásio Municipal de Teste"}  # a Casa de Acolhimento (sensível) só está aprovada para `regional`
    assert p1["Escola Fictícia de Eldorado do Sul"]["visao"]["motivo"] == "mais_proximo"
    assert p1["Casa de Acolhimento de Teste"]["visao"] == {"motivo": "cobertura"}  # sem `regional2` vendo, não é dividido
    assert p1["Ginásio Municipal de Teste"]["visao"] == {"motivo": "cobertura", "dividido": True, "dono": "ninguem"}
    eldorado = p1["Escola Fictícia de Eldorado do Sul"]["id"]
    ginasio = p1["Ginásio Municipal de Teste"]["id"]
    assert cli.post(f"/brasil/regional/abrigos/{ginasio}/assumir", headers=r1).status_code == 200
    assert cli.post(f"/brasil/regional/abrigos/{eldorado}/verificar", headers=r1).status_code == 200

    rotas = semear()
    cli = cliente(rotas)
    p1, p2 = painel(cli, r1), painel(cli, r2)
    assert set(p2) == {"Ginásio Municipal de Teste"} and not any(a["verificado"] for a in p1.values())
    assert "Casa de Acolhimento de Teste" in p1  # a aprovação foi recriada junto com o abrigo


def test_semente_aprova_a_casa_de_acolhimento_para_regional_e_nao_para_regional2(ambiente):
    """Mostra os dois estados do abrigo sensível: `regional` o vê com o endereço, `regional2` não o vê."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    rotas = semear()
    app = FastAPI()
    app.include_router(rotas.router)
    cli = TestClient(app)

    def casa_de_acolhimento(perfil):
        h = identidade(rotas.dev_usuario(perfil)["id"])
        return [a for a in cli.get("/brasil/regional/painel", headers=h).json()["abrigos"]
                if a["nome"] == "Casa de Acolhimento de Teste"]

    (para_regional,) = casa_de_acolhimento("regional")
    assert (para_regional["endereco"], para_regional["lat"], para_regional["lon"]) == ("Endereço reservado (teste)", -29.92, -51.17)
    assert casa_de_acolhimento("regional2") == []
