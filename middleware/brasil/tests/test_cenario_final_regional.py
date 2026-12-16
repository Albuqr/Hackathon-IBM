"""Cenário final do Gestor Regional, de ponta a ponta pela API, sobre a semente de teste (semear_teste.py).

Um só banco, uma só sequência: cadastro e confirmação, cobertura, município dividido, mais próximo, verificação,
abrigo sensível, pedido com envio parcial, centro como origem, cancelar envio, escalar, pedido da ONG para todos os
abrigos, relatório, painel e busca por nome. Cada etapa afirma só o essencial; os detalhes ficam nos testes de cada módulo.
Dados fictícios."""
from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)

ELDORADO = 4306767
DOADOR = {"tipo": "doador", "nome": "Doador Fictício"}
CASA, GINASIO, ESCOLA, ELDORADO_ESCOLA = ("Casa de Acolhimento de Teste", "Ginásio Municipal de Teste",
                                          "Ginásio da Escola Estadual Fictícia", "Escola Fictícia de Eldorado do Sul")
CENTRO = "Centro de Distribuição de Teste"


def test_cenario_final_do_regional_pela_api(api):
    cli, rotas = api
    import middleware.brasil.semear_teste as semente
    semente.main()  # a semente roda no banco temporário da fixture, como em test_semente.py

    ids = {p: rotas.dev_usuario(p)["id"] for p in ("regional", "regional2", "gestor", "gestor2", "admin", "ong")}

    def chamar(metodo, rota, quem, corpo=None, **params):
        return cli.request(metodo, f"/brasil/{rota}", json=corpo, params=params, headers=identidade(quem))

    def ok(metodo, rota, quem, corpo=None, **params):
        r = chamar(metodo, rota, quem, corpo, **params)
        assert r.status_code == 200, (metodo, rota, r.status_code, r.text)
        return r

    def painel(quem) -> dict:
        return {a["nome"]: a for a in ok("GET", "regional/painel", quem).json()["abrigos"]}

    def fila(aid, item, gestor) -> list[tuple]:
        """[(estado, quantidade)] do item neste lugar, como o gestor o vê."""
        return sorted((p["estado"], p["quantidade"]) for p in ok("GET", f"abrigos/{aid}/pedidos", gestor).json()
                      if p["item_nome"] == item)

    def pedido_do_regional(aid, item, estado) -> dict:
        (p,) = [p for p in ok("GET", "regional/pedidos", ids["regional"]).json()
                if p["abrigo_id"] == aid and p["item_nome"] == item and p["estado"] == estado]
        return p

    def estoque(aid, quem) -> dict:
        return {x["nome"]: (x["status"], x["quantidade"]) for x in ok("GET", f"abrigos/{aid}/estoque", quem).json()}

    def busca(quem, nome) -> list[dict]:
        return ok("POST", "regional/busca", quem, {"nome": nome}).json()["resultados"]

    p1, p2 = painel(ids["regional"]), painel(ids["regional2"])
    ginasio, eldorado, escola, casa = (p1[GINASIO]["id"], p1[ELDORADO_ESCOLA]["id"], p1[ESCOLA]["id"], p1[CASA]["id"])

    # 1. cadastro do Regional pendente e confirmação pelo admin
    nova = cli.post("/brasil/cadastro/regional", json={"name": "Regional Nova Fictícia", "email": "nova@teste.brasil",
                                                       "senha": "senha-de-teste", "orgao": "Defesa Civil Fictícia"}).json()["id"]
    assert ok("GET", "regional/eu", nova).json()["status"] == "pendente"
    assert chamar("GET", "regional/painel", nova).status_code == 403  # pendente não vê nada
    assert nova in {x["id"] for x in ok("GET", "admin/regionais", ids["admin"]).json()}
    assert chamar("POST", f"admin/regionais/{nova}/confirmar", ids["gestor"]).status_code == 403
    assert ok("POST", f"admin/regionais/{nova}/confirmar", ids["admin"]).json()["status"] == "confirmado"
    assert ok("GET", "regional/eu", nova).json()["status"] == "confirmado"

    # 2. regional mais próximo: Eldorado do Sul não tem Regional e aparece para o mais perto
    assert p1[ELDORADO_ESCOLA]["visao"]["motivo"] == "mais_proximo" and ELDORADO_ESCOLA not in p2

    # 3. cobertura: a nova Regional inclui o município e o abrigo passa a ser dela, por cobertura
    cobertos = ok("PUT", "regional/municipios", nova, {"municipios": [ELDORADO]}).json()
    assert [m["id"] for m in cobertos] == [ELDORADO]
    assert painel(nova)[ELDORADO_ESCOLA]["visao"] == {"motivo": "cobertura"}
    assert ELDORADO_ESCOLA not in painel(ids["regional"])

    # 4. município compartilhado (Canoas): os dois veem até um assumir
    assert p1[GINASIO]["visao"] == {"motivo": "cobertura", "dividido": True, "dono": "ninguem"} and GINASIO in p2
    assert ok("POST", f"regional/abrigos/{ginasio}/assumir", ids["regional"]).json()["visao"]["dono"] == "voce"
    assert GINASIO not in painel(ids["regional2"])
    assert chamar("POST", f"regional/abrigos/{ginasio}/assumir", ids["regional2"]).status_code == 404

    # 5. verificação de abrigo: a busca do gestor deixa de ser só do abrigo dele
    def escopo():
        return ok("POST", f"abrigos/{escola}/busca", ids["gestor"], {"nome": "carlos exemplo"}).json()["escopo"]
    assert escopo() == "este_abrigo"
    assert ok("POST", f"regional/abrigos/{escola}/verificar", ids["regional"]).json()["verificado"] is True
    assert escopo() == "todos"

    # 6. abrigo sensível: aprovado só para `regional`; revogar tira o abrigo e a pessoa; aprovar de novo devolve
    assert p1[CASA]["endereco"] == "Endereço reservado (teste)" and CASA not in p2
    assert [r["nome"] for r in busca(ids["regional"], "reis joana")] == ["Joana Fictícia Reis"]
    assert busca(ids["regional2"], "reis joana") == []
    ok("POST", f"admin/sensiveis/{ids['regional']}/{casa}/revogar", ids["admin"])
    assert CASA not in painel(ids["regional"]) and busca(ids["regional"], "reis joana") == []
    ok("POST", f"admin/sensiveis/{ids['regional']}/{casa}/aprovar", ids["admin"])
    achada = busca(ids["regional"], "reis joana")
    assert [(r["nome"], r["sensivel"], r["abrigo"]["nome"]) for r in achada] == [("Joana Fictícia Reis", True, CASA)]
    assert busca(ids["regional2"], "reis joana") == []  # a aprovação é do par Regional + abrigo

    # 7. pedido com envio parcial: o gestor pede 300 de água, o Regional manda 100 de um doador
    cenario = ok("POST", "abrigos", ids["gestor"], {"nome": "Abrigo do Cenário Fictício", "endereco": "Rua de Teste, 1",
                                                      "lat": -30.0346, "lon": -51.2177, "capacidade": 50, "tipo": "temporario",
                                                      "ativo": True, "sensivel": False}).json()["id"]
    agua = ok("GET", "itens/sugestoes", ids["gestor"], q="agua").json()["exato"]
    ok("PUT", f"abrigos/{cenario}/estoque/{agua}", ids["gestor"], {"status": "urgente", "quantidade": 300})
    assert fila(cenario, "Água", ids["gestor"]) == [("aberto", 300)]
    aberto = pedido_do_regional(cenario, "Água", "aberto")
    ok("POST", f"regional/pedidos/{aberto['id']}/enviar", ids["regional"], {"quantidade": 100, "fonte": DOADOR})
    assert fila(cenario, "Água", ids["gestor"]) == [("a_caminho", 100), ("aberto", 200)]

    # 8. centro como origem: sai do estoque do centro; 9. cancelar o envio devolve ao centro e ao pedido aberto
    centro = ok("GET", "regional/painel", ids["regional"]).json()["centros"][0]
    assert centro["nome"] == CENTRO and estoque(centro["id"], ids["regional"])["Água"] == ("sobrando", 800)
    aberto = pedido_do_regional(cenario, "Água", "aberto")
    ok("POST", f"regional/pedidos/{aberto['id']}/enviar", ids["regional"],
       {"quantidade": 150, "fonte": {"tipo": "centro", "centro_id": centro["id"]}})
    assert estoque(centro["id"], ids["regional"])["Água"] == ("sobrando", 650)
    assert fila(cenario, "Água", ids["gestor"]) == [("a_caminho", 100), ("a_caminho", 150), ("aberto", 50)]
    do_centro = next(p for p in ok("GET", f"abrigos/{cenario}/pedidos", ids["gestor"]).json()
                     if p["estado"] == "a_caminho" and p["quantidade"] == 150)
    assert chamar("POST", f"regional/pedidos/{do_centro['id']}/cancelar", ids["gestor"], {"motivo": "x"}).status_code == 403
    cancelado = ok("POST", f"regional/pedidos/{do_centro['id']}/cancelar", ids["regional"], {"motivo": "Carga errada, volta ao estoque"})
    assert cancelado.json()["estado"] == "cancelado"
    assert estoque(centro["id"], ids["regional"])["Água"] == ("sobrando", 800)
    assert fila(cenario, "Água", ids["gestor"]) == [("a_caminho", 100), ("aberto", 200), ("cancelado", 150)]

    # 10. escalar o que ficou aberto: o pedido passa a escalado e escalar de novo é 409
    aberto = pedido_do_regional(cenario, "Água", "aberto")
    ok("POST", f"regional/pedidos/{aberto['id']}/escalar", ids["regional"])
    assert pedido_do_regional(cenario, "Água", "escalado")["quantidade"] == 200
    assert chamar("POST", f"regional/pedidos/{aberto['id']}/escalar", ids["regional"]).status_code == 409
    assert fila(cenario, "Água", ids["gestor"]) == [("a_caminho", 100), ("cancelado", 150), ("escalado", 200)]

    # 11. pedido da ONG para todos os abrigos dela: vira pedido normal, que o Regional vê e pode enviar
    seus = ok("GET", "ong/abrigos", ids["ong"]).json()
    assert {a["nome"] for a in seus} == {"Abrigo da ONG Sem Gestor de Teste", GINASIO}
    roupas = ok("GET", "itens/sugestoes", ids["gestor"], q="roupas").json()["exato"]
    r = ok("POST", "ong/pedidos", ids["ong"], {"item_id": roupas, "abrigos": [a["id"] for a in seus], "total": 10})
    assert sorted(p["quantidade"] for p in r.json()["partes"]) == [5, 5]
    da_ong = {p["abrigo_id"]: p for p in ok("GET", "regional/pedidos", ids["regional"]).json()
              if p["item_nome"] == "Roupas" and p["estado"] == "aberto"}
    assert {a["id"] for a in seus} <= set(da_ong) and all(da_ong[a["id"]]["quantidade"] == 5 for a in seus)
    ok("POST", f"regional/pedidos/{da_ong[seus[0]['id']]['id']}/enviar", ids["regional"], {"quantidade": 5, "fonte": DOADOR})

    # 12. relatório CSV (e o mesmo recorte no JSON), sem nome de pessoa
    csv = ok("GET", "regional/relatorio.csv", ids["regional"])
    assert csv.headers["content-type"].startswith("text/csv") and csv.content.startswith(b"\xef\xbb\xbf")
    linhas = csv.content[3:].decode("utf-8").splitlines()
    assert linhas[0].startswith("Tipo;Nome;") and ";Total;" in linhas[-1]
    assert any("Abrigo do Cenário Fictício" in x for x in linhas) and any(CENTRO in x for x in linhas)
    assert "Joana" not in csv.text and "Carlos" not in csv.text
    assert ok("GET", "regional/relatorio", ids["regional"]).json()["totais"]["pedidos"]["a_caminho"] >= 2

    # 13. atualização do painel: a rota que a tela recarrega já traz tudo o que mudou
    atual = painel(ids["regional"])
    assert atual["Abrigo do Cenário Fictício"]["necessidades"][0]["nome_busca"] == "agua"
    assert atual[ESCOLA]["verificado"] is True and atual[CASA]["sensivel"] is True and atual[GINASIO]["visao"]["dono"] == "voce"
    assert ELDORADO_ESCOLA not in atual
    assert [c["nome"] for c in ok("GET", "regional/painel", ids["regional"]).json()["centros"]] == [CENTRO]
