"""Semente de teste (semear_teste.py): abrigos, pessoas e estoque fictícios de gestor e gestor2."""
import importlib
import json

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
            # a ONG de teste (ADR 0018): abrigos criados por `ong` e `ong2` e o que cada tabela nova guarda
            "abrigos_ong": n("SELECT COUNT(*) FROM abrigos WHERE gestor_id=?", rotas.dev_usuario("ong")["id"]),
            "abrigos_ong2": n("SELECT COUNT(*) FROM abrigos WHERE gestor_id=?", rotas.dev_usuario("ong2")["id"]),
            "ong_abrigos": n("SELECT COUNT(*) FROM ong_abrigos"),
            "ong_convites": n("SELECT COUNT(*) FROM ong_convites"),
            "ong_pedidos": n("SELECT COUNT(*) FROM ong_pedidos"),
            # a API recusa chegada em abrigo inativo; a semente grava direto, então confere aqui
            "pessoas_em_inativo": n("SELECT COUNT(*) FROM abrigados p JOIN abrigos a ON a.id=p.abrigo_id WHERE a.ativo=0"),
        }
    finally:
        conn.close()


def test_semente_cria_abrigos_pessoas_e_estoque_ficticios_e_e_idempotente(ambiente, capsys):
    rotas = semear()
    primeira = contagens(rotas)
    # estáveis: a semente grande (gerador de pessoas e abrigos extras) mexe nos totais, não nestes
    assert {k: primeira[k] for k in ("verificados", "sensiveis", "com_cpf", "pessoas_em_inativo", "abrigos_ong", "abrigos_ong2",
                                     "ong_abrigos", "ong_convites", "ong_pedidos")} == {
        "verificados": 0, "sensiveis": 1, "com_cpf": 0, "pessoas_em_inativo": 0, "abrigos_ong": 1, "abrigos_ong2": 1,
        "ong_abrigos": 3, "ong_convites": 1, "ong_pedidos": 0}
    assert primeira["abrigos_gestor"] >= 4 and primeira["abrigos_gestor2"] >= 4 and primeira["familia_de_3"] >= 1
    assert primeira["vinculo_poa4"] >= 1 and primeira["estoque"] >= 12 and primeira["com_necessidade"] >= 7
    saida = capsys.readouterr().out
    assert f"abrigos: {primeira['abrigos_gestor'] + primeira['abrigos_gestor2']}," in saida  # o resumo dos gestores não conta a ONG
    assert "ONG: 2 contas, 3 abrigos, 1 convite pendente" in saida
    conn = db.conectar(rotas.CFG)
    nomes = [r[0] for r in conn.execute("SELECT nome FROM abrigados")] + [r[0] for r in conn.execute("SELECT nome_mae FROM abrigados")]
    conn.close()
    assert not any(nome in saida for nome in nomes)  # o resumo nunca tem nome de pessoa

    semear()
    assert contagens(rotas) == primeira  # segunda rodada recria, não duplica


def test_semente_roda_de_novo_depois_de_cancelar_um_envio_e_nao_deixa_registro_de_cancelamento(ambiente):
    """ADR 0014: o cancelamento aponta para o pedido; a limpeza da semente apaga o registro antes do pedido."""
    rotas = semear()
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(rotas.router)
    cli = TestClient(app)
    regional = identidade(rotas.dev_usuario("regional")["id"])
    conn = db.conectar(rotas.CFG)
    try:
        a_caminho = [r[0] for r in conn.execute("SELECT id FROM pedidos WHERE estado='a_caminho' ORDER BY id")]
        antes = contagens(rotas)
        assert a_caminho  # a semente deixa envios a caminho: sem eles o teste não prova nada
        for pid in a_caminho:
            r = cli.post(f"/brasil/regional/pedidos/{pid}/cancelar", json={"motivo": "Cancelado no teste"}, headers=regional)
            assert r.status_code == 200, r.text
        assert conn.execute("SELECT COUNT(*) FROM pedido_cancelamentos").fetchone()[0] == len(a_caminho)
    finally:
        conn.close()

    semear()  # não pode falhar com FOREIGN KEY constraint failed
    assert contagens(rotas) == antes
    conn = db.conectar(rotas.CFG)
    try:
        assert conn.execute("SELECT COUNT(*) FROM pedido_cancelamentos").fetchone()[0] == 0
    finally:
        conn.close()


def test_semente_pela_api_estoque_lotacao_e_busca_sem_verificar(ambiente):
    rotas = semear()
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(rotas.router)
    cli = TestClient(app)
    g1 = identidade(rotas.dev_usuario("gestor")["id"])
    (abrigo,) = [a for a in cli.get("/brasil/abrigos", headers=g1).json() if a["nome"] == "Ginásio da Escola Estadual Fictícia"]
    assert abrigo["verificado"] is False and abrigo["capacidade"] == 80 and 5 <= abrigo["presentes"] <= abrigo["capacidade"]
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
    (abrigo,) = [a for a in cli.get("/brasil/abrigos", headers=g1).json() if a["nome"] == "Ginásio da Escola Estadual Fictícia"]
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
    da_ong = {"Abrigo da ONG Sem Gestor de Teste", "Abrigo da Segunda ONG de Teste"}  # Porto Alegre: cobertura de `regional`
    assert {"Ginásio da Escola Estadual Fictícia", "Escola Fictícia de Eldorado do Sul"} | canoas | da_ong <= set(p1)
    # a Casa de Acolhimento (sensível) só está aprovada para `regional`; os abrigos extras da semente grande também aparecem
    assert "Ginásio Municipal de Teste" in p2 and "Casa de Acolhimento de Teste" not in p2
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
    assert "Ginásio Municipal de Teste" in p2 and "Casa de Acolhimento de Teste" not in p2
    assert not any(a["verificado"] for a in p1.values())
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


# ── a ONG da semente (ADR 0018): abrigos criados, um trazido, um convite e o isolamento entre ONGs ──
def ong_no_banco(rotas):
    """Linhas de ong_abrigos e ong_convites, como o banco as guarda (ids de conta trocados pelo perfil)."""
    perfil = {rotas.dev_usuario(p)["id"]: p for p in ("ong", "ong2", "gestor", "gestor2")}
    conn = db.conectar(rotas.CFG)
    try:
        vinculos = [(perfil[r["ong_id"]], r["relacao"], r["nome"], perfil[r["gestor_id"]], r["encerrado_em"])
                    for r in conn.execute("""SELECT o.ong_id, o.relacao, a.nome, a.gestor_id, o.encerrado_em FROM ong_abrigos o
                                             JOIN abrigos a ON a.id=o.abrigo_id ORDER BY a.nome""")]
        convites = [dict(r) for r in conn.execute("SELECT * FROM ong_convites")]
    finally:
        conn.close()
    return vinculos, convites


def test_semente_da_ong_cria_abrigo_sem_gestor_abrigo_trazido_e_abrigo_da_outra_ong(ambiente):
    vinculos, _ = ong_no_banco(semear())
    assert vinculos == [
        ("ong", "criado", "Abrigo da ONG Sem Gestor de Teste", "ong", None),   # sem gestor: gestor_id é a própria ONG
        ("ong2", "criado", "Abrigo da Segunda ONG de Teste", "ong2", None),
        ("ong", "trazido", "Ginásio Municipal de Teste", "gestor2", None),     # o gestor continua o gestor
    ]


def test_semente_da_ong_guarda_o_convite_pendente_so_em_hash(ambiente):
    import hashlib
    from middleware.brasil.semear_teste import CODIGO_CONVITE_TESTE
    rotas = semear()
    _, (convite,) = ong_no_banco(rotas)
    assert (convite["tipo"], convite["estado"], convite["email"], convite["tentativas"]) == ("gestao", "pendente", "gestor@teste.brasil", 0)
    assert convite["codigo_hash"] == hashlib.sha256(CODIGO_CONVITE_TESTE.replace("-", "").encode()).hexdigest()
    assert convite["expira_em"] > convite["criado_em"]
    assert not any(CODIGO_CONVITE_TESTE.replace("-", "") in str(v) for v in convite.values())  # o código nunca é guardado
    conn = db.conectar(rotas.CFG)
    try:
        sem_gestor = conn.execute("SELECT gestor_id FROM abrigos WHERE id=?", (convite["abrigo_id"],)).fetchone()[0]
    finally:
        conn.close()
    assert sem_gestor == convite["ong_id"]


def test_semente_da_ong_isola_ong2_e_o_abrigo_sem_gestor_nao_aparece_para_gestor(ambiente):
    rotas = semear()
    cli = api(rotas)
    ids = {p: rotas.dev_usuario(p)["id"] for p in ("ong", "ong2")}
    conn = db.conectar(rotas.CFG)
    try:
        de = {p: {r[0] for r in conn.execute("SELECT abrigo_id FROM ong_abrigos WHERE ong_id=?", (i,))} for p, i in ids.items()}
    finally:
        conn.close()
    assert len(de["ong"]) == 2 and len(de["ong2"]) == 1 and not de["ong"] & de["ong2"]
    for perfil in ("gestor", "gestor2"):  # nenhuma conta de gestor chega ao abrigo sem gestor (gestor_id é a ONG)
        nomes = {a["nome"] for a in ler(cli, rotas, perfil, "abrigos")}
        assert not nomes & {"Abrigo da ONG Sem Gestor de Teste", "Abrigo da Segunda ONG de Teste"}


def test_semente_da_ong_repetida_depois_de_mexer_nas_tabelas_novas_nao_trava_nem_duplica(ambiente):
    """A limpeza tem de apagar as quatro tabelas da ONG antes dos abrigos (chave estrangeira)."""
    rotas = semear()
    primeiro = contagens(rotas)
    conn = db.conectar(rotas.CFG)
    try:
        item = conn.execute("SELECT id FROM itens LIMIT 1").fetchone()[0]
        abrigo = conn.execute("SELECT abrigo_id FROM ong_abrigos WHERE relacao='criado' LIMIT 1").fetchone()[0]
        ong = rotas.dev_usuario("ong")["id"]
        pedido = conn.execute("INSERT INTO ong_pedidos (ong_id, item_id, modo, criado_em) VALUES (?,?,'por_abrigo','2026-12-16')",
                              (ong, item)).lastrowid
        conn.execute("INSERT INTO ong_pedido_partes (ong_pedido_id, abrigo_id, quantidade, efeito) VALUES (?,?,5,'criado')",
                     (pedido, abrigo))
        conn.execute("UPDATE ong_abrigos SET encerrado_em='2026-12-16' WHERE relacao='trazido'")
        conn.commit()
    finally:
        conn.close()
    semear()  # não pode falhar com FOREIGN KEY constraint failed
    assert contagens(rotas) == primeiro
    assert ong_no_banco(rotas)[0][-1][-1] is None  # o vínculo trazido voltou a ser atual


# ── pedidos da semente: um em cada estado, gravados pelas funções do módulo, sem INSERT direto (ADR 0012) ──
ESTADOS = {"aberto", "escalado", "a_caminho", "recebido", "fechado"}


def pedidos_e_estoque_da_semente(rotas):
    """Por abrigo dos dois gestores de teste, como cada gestor os vê pela API: (pedidos, estoque)."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(rotas.router)
    cli = TestClient(app)
    achados = []
    for perfil in ("gestor", "gestor2"):
        h = identidade(rotas.dev_usuario(perfil)["id"])
        for a in cli.get("/brasil/abrigos", headers=h).json():
            pedidos = cli.get(f"/brasil/abrigos/{a['id']}/pedidos", headers=h)
            estoque = cli.get(f"/brasil/abrigos/{a['id']}/estoque", headers=h)
            assert (pedidos.status_code, estoque.status_code) == (200, 200), (pedidos.text, estoque.text)
            achados.append((pedidos.json(), estoque.json()))
    return cli, achados


def test_semente_tem_pedidos_em_cada_estado(ambiente):
    rotas = semear()
    _, achados = pedidos_e_estoque_da_semente(rotas)
    assert {p["estado"] for pedidos, _ in achados for p in pedidos} >= ESTADOS


def test_semente_pedido_aberto_e_o_que_precisa_menos_o_que_esta_a_caminho(ambiente):
    """A conta do ADR 0012, escrita aqui à mão: para cada item de cada abrigo, o que está aberto ou escalado é
    "precisa de" menos a soma do que está a caminho (e nada aberto quando o item não é Urgente/Precisa com quantidade)."""
    rotas = semear()
    _, achados = pedidos_e_estoque_da_semente(rotas)
    parciais = 0
    for pedidos, estoque in achados:
        for item in estoque:
            do_item = [p for p in pedidos if p["item_id"] == item["id"]]
            a_caminho = sum(p["quantidade"] for p in do_item if p["estado"] == "a_caminho")
            abertos = [p["quantidade"] for p in do_item if p["estado"] in ("aberto", "escalado")]
            precisa = item["quantidade"] if item["status"] in ("urgente", "precisa") and item["quantidade"] else 0
            esperado = max(precisa - a_caminho, 0)
            assert sum(abertos) == esperado and len(abertos) == (1 if esperado else 0), (item["nome"], abertos, esperado)
            parciais += bool(abertos) and a_caminho > 0
    assert parciais >= 1  # sem um envio parcial a conta acima não provaria o "menos o que está a caminho"


def test_semente_deixa_os_registros_que_so_as_funcoes_do_modulo_gravam(ambiente):
    """Sem INSERT direto: quem enviou e escalou, e as datas de cada passo, ficam gravados como a API os grava."""
    from middleware.brasil import db
    rotas = semear()
    regionais = {rotas.dev_usuario(p)["id"] for p in ("regional", "regional2")}
    conn = db.conectar(rotas.CFG)
    try:
        linhas = [dict(r) for r in conn.execute("SELECT * FROM pedidos")]
    finally:
        conn.close()
    por_estado = {e: [p for p in linhas if p["estado"] == e] for e in ESTADOS}
    assert all(por_estado[e] for e in ESTADOS), {e: len(v) for e, v in por_estado.items()}
    for p in por_estado["a_caminho"] + por_estado["recebido"]:
        assert p["enviado_por"] in regionais and p["enviado_em"] and p["fonte_tipo"], p
    for p in por_estado["escalado"]:
        assert p["escalado_por"] in regionais and p["escalado_em"], p
    assert all(p["recebido_em"] for p in por_estado["recebido"])
    assert all(p["fechado_em"] for p in por_estado["fechado"])


def test_regional_de_teste_ve_na_semente_pedido_aberto_escalado_e_a_caminho(ambiente):
    rotas = semear()
    cli, _ = pedidos_e_estoque_da_semente(rotas)
    h = identidade(rotas.dev_usuario("regional")["id"])
    r = cli.get("/brasil/regional/pedidos", headers=h)
    assert r.status_code == 200, r.text
    assert {p["estado"] for p in r.json()} >= {"aberto", "escalado", "a_caminho"}


def test_semente_repetida_nao_duplica_pedidos(ambiente):
    def por_estado(rotas):
        _, achados = pedidos_e_estoque_da_semente(rotas)
        contagem = {}
        for pedidos, _ in achados:
            for p in pedidos:
                contagem[p["estado"]] = contagem.get(p["estado"], 0) + 1
        return contagem

    primeira = por_estado(semear())
    assert set(primeira) >= ESTADOS
    assert por_estado(semear()) == primeira



# ── centro de distribuição da semente (ADR 0013) ──
CENTRO = "Centro de Distribuição de Teste"
OUTRO_ABRIGO = "Outro abrigo da região"


def api(rotas):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(rotas.router)
    return TestClient(app)


def ler(cli, rotas, perfil, caminho):
    r = cli.get(f"/brasil/{caminho}", headers=identidade(rotas.dev_usuario(perfil)["id"]))
    assert r.status_code == 200, r.text
    return r.json()


def centro_do_regional(cli, rotas) -> dict:
    centros = ler(cli, rotas, "regional", "centros")
    assert [c["nome"] for c in centros] == [CENTRO]
    return centros[0]


def test_semente_traz_o_centro_de_canoas_criado_e_assumido_pelo_regional(ambiente):
    rotas = semear()
    cli = api(rotas)
    centro = centro_do_regional(cli, rotas)
    assert (centro["municipio"], centro["visao"]["dono"]) == ("Canoas", "voce")
    assert [c["id"] for c in ler(cli, rotas, "regional", "regional/painel")["centros"]] == [centro["id"]]
    conn = db.conectar(rotas.CFG)
    try:
        criador = conn.execute("SELECT gestor_id FROM abrigos WHERE id=?", (centro["id"],)).fetchone()
    finally:
        conn.close()
    assert criador["gestor_id"] == rotas.dev_usuario("regional")["id"]


def test_semente_centro_assumido_nao_aparece_para_regional2_que_tambem_cobre_canoas(ambiente):
    rotas = semear()
    cli = api(rotas)
    centro_do_regional(cli, rotas)  # existe, e só `regional` o vê
    assert ler(cli, rotas, "regional2", "regional/painel")["centros"] == []


def test_semente_deixa_o_estoque_do_centro_com_agua_roupas_e_cesta_basica(ambiente):
    rotas = semear()
    cli = api(rotas)
    estoque = ler(cli, rotas, "regional", f"abrigos/{centro_do_regional(cli, rotas)['id']}/estoque")
    assert {x["nome"]: (x["status"], x["quantidade"]) for x in estoque} == {
        "Água": ("sobrando", 800), "Roupas": ("sobrando", 50), "Cesta básica": ("precisa", 40)}


def test_semente_centro_pede_cesta_basica_e_o_pedido_aberto_aparece_para_o_regional(ambiente):
    rotas = semear()
    cli = api(rotas)
    cid = centro_do_regional(cli, rotas)["id"]
    do_centro = ler(cli, rotas, "regional", f"abrigos/{cid}/pedidos")
    assert [(p["item_nome"], p["estado"], p["quantidade"]) for p in do_centro] == [("Cesta básica", "aberto", 40)]
    abertos = [(p["item_nome"], p["quantidade"]) for p in ler(cli, rotas, "regional", "regional/pedidos")
               if p["abrigo_id"] == cid and p["estado"] == "aberto"]
    assert abertos == [("Cesta básica", 40)]


def test_semente_tem_envio_a_caminho_de_10_roupas_do_centro_para_a_casa_de_acolhimento(ambiente):
    rotas = semear()
    cli = api(rotas)
    casa = next(a for a in ler(cli, rotas, "gestor2", "abrigos") if a["nome"] == "Casa de Acolhimento de Teste")
    roupas = [p for p in ler(cli, rotas, "gestor2", f"abrigos/{casa['id']}/pedidos") if p["item_nome"] == "Roupas"]
    assert sorted((p["estado"], p["quantidade"]) for p in roupas) == [("a_caminho", 10), ("aberto", 20)]
    assert [p["fonte"] for p in roupas if p["estado"] == "a_caminho"] == [f"Centro de distribuição: {CENTRO}"]


def test_semente_mostra_a_saida_de_10_roupas_do_centro_sem_dizer_para_onde(ambiente):
    rotas = semear()
    cli = api(rotas)
    saidas = ler(cli, rotas, "regional", f"abrigos/{centro_do_regional(cli, rotas)['id']}/saidas")
    assert [(s["item_nome"], s["quantidade"], s["destino"]) for s in saidas] == [("Roupas", 10, OUTRO_ABRIGO)]


def test_semente_grava_o_envio_do_centro_como_as_rotas_gravam(ambiente):
    rotas = semear()
    cli = api(rotas)
    cid = centro_do_regional(cli, rotas)["id"]
    conn = db.conectar(rotas.CFG)
    try:
        envios = [dict(r) for r in conn.execute("SELECT * FROM pedidos WHERE fonte_tipo='centro'")]
    finally:
        conn.close()
    assert [(e["estado"], e["fonte_abrigo_id"], e["fonte_nome"], e["enviado_por"]) for e in envios] == [
        ("a_caminho", cid, CENTRO, rotas.dev_usuario("regional")["id"])]
    assert envios[0]["enviado_em"]


def test_semente_repetida_nao_duplica_o_centro_nem_o_que_sai_dele(ambiente):
    def retrato(rotas):
        cli = api(rotas)
        cid = centro_do_regional(cli, rotas)["id"]  # um só, com este nome
        return {"estoque": [(x["nome"], x["status"], x["quantidade"])
                            for x in ler(cli, rotas, "regional", f"abrigos/{cid}/estoque")],
                "pedidos": [(p["item_nome"], p["estado"], p["quantidade"])
                            for p in ler(cli, rotas, "regional", "regional/pedidos") if p["abrigo_id"] == cid],
                "saidas": len(ler(cli, rotas, "regional", f"abrigos/{cid}/saidas"))}

    primeira = retrato(semear())
    assert primeira["saidas"] == 1
    assert retrato(semear()) == primeira


def test_semente_repetida_deixa_intacto_o_centro_de_outra_pessoa_que_vem_antes_pelo_nome_e_refaz_o_dela(ambiente):
    rotas = semear()
    cli = api(rotas)
    admin = identidade(rotas.dev_usuario("admin")["id"])
    corpo = {"nome": "Armazém Fictício", "endereco": "Rua Fictícia, 1", "lat": -29.93, "lon": -51.18, "ativo": True}
    criado = cli.post("/brasil/centros", json=corpo, headers=admin)
    assert criado.status_code == 200, criado.text

    rotas = semear()
    cli = api(rotas)
    centros = ler(cli, rotas, "admin", "centros")
    assert [(c["nome"], c["id"]) for c in centros if c["nome"] == "Armazém Fictício"] == [("Armazém Fictício", criado.json()["id"])]
    [do_regional] = [c for c in centros if c["nome"] == CENTRO]
    estoque = ler(cli, rotas, "admin", f"abrigos/{do_regional['id']}/estoque")
    assert {x["nome"]: (x["status"], x["quantidade"]) for x in estoque} == {
        "Água": ("sobrando", 800), "Roupas": ("sobrando", 50), "Cesta básica": ("precisa", 40)}
    assert len(ler(cli, rotas, "admin", f"abrigos/{do_regional['id']}/saidas")) == 1


def test_semente_grande_tem_muitos_abrigos_e_pessoas_ficticias_dentro_da_capacidade(ambiente):
    """Demo cheia: 12+ abrigos de gestores e 150+ pessoas, todas com marca de fictício, sem CPF, espalhados pelo RS,
    com famílias, gente que já saiu, necessidades válidas e nenhum abrigo acima da capacidade."""
    import re
    from middleware.brasil.abrigados import NECESSIDADES
    rotas = semear()
    conn = db.conectar(rotas.CFG)
    try:
        abrigos = conn.execute("SELECT id, nome, capacidade, uf FROM abrigos").fetchall()
        pessoas = conn.execute("SELECT nome, nome_mae, cpf, necessidades, entrada_em, saida_em FROM abrigados").fetchall()
        familias = conn.execute("SELECT COUNT(*) FROM familias").fetchone()[0]
        lotacao = conn.execute("SELECT a.nome, a.capacidade, COUNT(p.id) AS n FROM abrigos a JOIN abrigados p ON p.abrigo_id=a.id "
                               "WHERE p.saida_em IS NULL GROUP BY a.id").fetchall()
        municipios = conn.execute("SELECT COUNT(DISTINCT municipio_ibge) FROM abrigos").fetchone()[0]
    finally:
        conn.close()
    assert len(abrigos) >= 12 and all(a["uf"] == "RS" for a in abrigos) and municipios >= 8
    assert len(pessoas) >= 150 and familias >= 30
    marca = re.compile(r"Fictíci[oa]|Exemplo|Teste")
    assert all(marca.search(p["nome"]) and marca.search(p["nome_mae"]) for p in pessoas)
    assert all(p["cpf"] is None for p in pessoas)
    assert all(set(json.loads(p["necessidades"])) <= set(NECESSIDADES) for p in pessoas)
    assert any(p["saida_em"] for p in pessoas) and any(p["necessidades"] != "[]" for p in pessoas)
    assert all(p["saida_em"] is None or p["saida_em"] >= p["entrada_em"] for p in pessoas)
    assert all(a["n"] <= a["capacidade"] for a in lotacao)
    assert len({p["nome"] for p in pessoas}) >= len(pessoas) * 0.9  # nomes variados, não repetidos


def test_semente_grande_e_deterministica(ambiente):
    primeira = semear()
    conn = db.conectar(primeira.CFG)
    nomes = [r[0] for r in conn.execute("SELECT nome FROM abrigados ORDER BY id")]
    conn.close()
    segunda = semear()
    conn = db.conectar(segunda.CFG)
    assert [r[0] for r in conn.execute("SELECT nome FROM abrigados ORDER BY id")] == nomes
    conn.close()


def test_semente_repetida_depois_de_uma_busca_do_regional_nao_trava(ambiente):
    """A busca guarda os abrigos achados (ADR 0017); a limpeza da semente tem de apagá-los antes dos abrigos."""
    rotas = semear()
    conn = db.conectar(rotas.CFG)
    try:
        regional = rotas.dev_usuario("regional")["id"]
        abrigo = conn.execute("SELECT id FROM abrigos LIMIT 1").fetchone()[0]
        busca = conn.execute("INSERT INTO buscas_abrigados_log (user_id, consulta, buscado_em, resultados) "
                             "VALUES (?, 'reis joana', '2026-12-16', 1)", (regional,)).lastrowid
        conn.execute("INSERT INTO buscas_abrigados_resultados (busca_id, abrigo_id) VALUES (?,?)", (busca, abrigo))
        conn.commit()
    finally:
        conn.close()
    semear()  # não pode falhar com FOREIGN KEY constraint failed
    conn = db.conectar(rotas.CFG)
    try:
        assert conn.execute("SELECT COUNT(*) FROM buscas_abrigados_log").fetchone()[0] == 1  # o registro da busca fica
    finally:
        conn.close()
