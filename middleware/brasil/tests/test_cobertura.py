"""Cobertura do Gestor Regional (ADR 0011): municípios, abrigos que ele vê, assumir, mais próximo e verificação."""
import math

import pytest

from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)

POA, CANOAS, ESTEIO = 4314902, 4304606, 4307708
PONTOS = {  # um ponto dentro de cada município (IBGE)
    "poa": {"lat": -30.0346, "lon": -51.2177},
    "canoas": {"lat": -29.9177, "lon": -51.1836},
    "eldorado": {"lat": -30.08, "lon": -51.38},  # Eldorado do Sul, sem Regional
    "nova_santa_rita": {"lat": -29.85, "lon": -51.28},  # sem Regional
}


def como(uid) -> dict:
    return identidade(uid)


@pytest.fixture
def cena(api):
    """`regional` e `regional2` confirmados, `regional_pendente` esperando, dois gestores de abrigo e o admin."""
    cli, rotas = api
    ids = {p: cli.post(f"/brasil/dev/usuario/{p}").json()["id"]
           for p in ("regional", "regional2", "regional_pendente", "gestor", "gestor2", "admin")}
    return cli, rotas, ids


def cobrir(cli, uid, *municipios):
    r = cli.put("/brasil/regional/municipios", json={"municipios": list(municipios)}, headers=como(uid))
    assert r.status_code == 200, r.text
    return r.json()


def aprovar_sensivel(cli, ids, regional, abrigo_id):
    """O admin aprova o par Regional + abrigo sensível: sem isso o abrigo sensível não entra na visão do Regional."""
    r = cli.post(f"/brasil/admin/sensiveis/{regional}/{abrigo_id}/aprovar", headers=como(ids["admin"]))
    assert r.status_code == 200, r.text


def abrigo(cli, gestor, onde, **kw) -> int:
    corpo = {"nome": f"Abrigo Fictício {onde}", "endereco": "Rua de Teste, 1", **PONTOS[onde], "capacidade": 50,
             "tipo": "temporario", "ativo": True, "sensivel": False, **kw}
    r = cli.post("/brasil/abrigos", json=corpo, headers=como(gestor))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_regional_escolhe_os_municipios_que_cobre(cena):
    cli, _, ids = cena
    r = cobrir(cli, ids["regional"], POA, CANOAS, POA)  # repetido conta uma vez
    assert [(m["id"], m["nome"], m["uf"]) for m in r] == [(CANOAS, "Canoas", "RS"), (POA, "Porto Alegre", "RS")]
    assert cli.get("/brasil/regional/municipios", headers=como(ids["regional"])).json() == r
    assert cobrir(cli, ids["regional"], CANOAS) == [{"id": CANOAS, "nome": "Canoas", "uf": "RS"}]  # troca a lista toda
    r = cli.put("/brasil/regional/municipios", json={"municipios": [9999999]}, headers=como(ids["regional"]))
    assert r.status_code == 422


def test_busca_de_municipio_por_nome_sem_acento(cena):
    cli, _, ids = cena
    r = cli.get("/brasil/municipios", params={"q": "eldorado do s"}, headers=como(ids["regional"])).json()
    assert {"id": 4306767, "nome": "Eldorado do Sul", "uf": "RS"} in r
    assert any(m["nome"] == "São Paulo" for m in
               cli.get("/brasil/municipios", params={"q": "sao paulo"}, headers=como(ids["regional"])).json())
    assert len(cli.get("/brasil/municipios", params={"q": "sa"}, headers=como(ids["regional"])).json()) <= 20
    assert cli.get("/brasil/municipios", params={"q": "s"}, headers=como(ids["regional"])).json() == []


NOMES = ("Ana Fictícia Teste", "Mãe Fictícia Teste", "Bruno Fictício Teste", "Mãe Fictícia Dois")


def item(cli, gestor, nome_busca) -> int:
    """Id do item da lista base cujo nome, sem acento, é `nome_busca`."""
    return cli.get("/brasil/itens/sugestoes", params={"q": nome_busca}, headers=como(gestor)).json()["exato"]


def marcar(cli, gestor, aid, nome_busca, status, quantidade=None):
    r = cli.put(f"/brasil/abrigos/{aid}/estoque/{item(cli, gestor, nome_busca)}",
                json={"status": status, "quantidade": quantidade}, headers=como(gestor))
    assert r.status_code == 200, r.text


def painel(cli, uid) -> dict:
    r = cli.get("/brasil/regional/painel", headers=como(uid))
    assert r.status_code == 200, r.text
    return r.json()


def test_painel_mostra_os_abrigos_da_cobertura_com_contagens_necessidades_e_sobras(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA, CANOAS)
    a = abrigo(cli, ids["gestor"], "poa", capacidade=40)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar_sensivel(cli, ids, ids["regional"], s)
    cli.post(f"/brasil/abrigos/{a}/chegadas", json={"pessoas": [{"nome": NOMES[0], "nome_mae": NOMES[1]},
                                                                {"nome": NOMES[2], "nome_mae": NOMES[3]}]},
             headers=como(ids["gestor"]))
    marcar(cli, ids["gestor"], a, "agua", "urgente", 300)
    marcar(cli, ids["gestor"], a, "colchoes", "sobrando", 20)
    marcar(cli, ids["gestor"], a, "cesta basica", "ok", 5)
    r = cli.get("/brasil/regional/painel", headers=como(ids["regional"]))
    assert r.status_code == 200
    for nome in NOMES:
        assert nome not in r.text  # nenhum nome de abrigado chega ao Regional
    abrigos = {x["id"]: x for x in r.json()["abrigos"]}
    assert set(abrigos) >= {a, s}
    x = abrigos[a]
    assert (x["presentes"], x["capacidade"], x["verificado"], x["sensivel"], x["municipio"]) == (2, 40, False, False, "Porto Alegre")
    assert [(n["nome_busca"], n["status"], n["quantidade"]) for n in x["necessidades"]] == [("agua", "urgente", 300)]
    assert [(n["nome_busca"], n["quantidade"]) for n in x["sobras"]] == [("colchoes", 20)]
    assert abrigos[s]["sensivel"] is True  # aprovado pelo admin: entra na visão do Regional
    assert x["visao"] == {"motivo": "cobertura"}


def ids_no_painel(cli, uid) -> set[int]:
    return {x["id"] for x in painel(cli, uid)["abrigos"]}


def test_municipio_dividido_os_dois_veem_ate_um_assumir(cena):
    cli, _, ids = cena
    r1, r2 = ids["regional"], ids["regional2"]
    cobrir(cli, r1, POA, CANOAS)
    cobrir(cli, r2, CANOAS, ESTEIO)
    a = abrigo(cli, ids["gestor2"], "canoas")
    assert a in ids_no_painel(cli, r1) and a in ids_no_painel(cli, r2)
    v = next(x for x in painel(cli, r1)["abrigos"] if x["id"] == a)["visao"]
    assert v == {"motivo": "cobertura", "dividido": True, "dono": "ninguem"}
    r = cli.post(f"/brasil/regional/abrigos/{a}/assumir", headers=como(r2))
    assert r.status_code == 200 and r.json()["visao"] == {"motivo": "cobertura", "dividido": True, "dono": "voce"}
    assert a not in ids_no_painel(cli, r1) and a in ids_no_painel(cli, r2)
    assert cli.post(f"/brasil/regional/abrigos/{a}/assumir", headers=como(r1)).status_code == 404  # já não vê
    assert cli.post(f"/brasil/regional/abrigos/{a}/assumir", headers=como(r2)).status_code == 200  # repetir não muda
    novo = abrigo(cli, ids["gestor"], "canoas")  # abrigo novo no município dividido: os dois veem de novo
    assert novo in ids_no_painel(cli, r1) and novo in ids_no_painel(cli, r2)
    cobrir(cli, r2, ESTEIO)  # o dono deixa de cobrir Canoas: o abrigo volta para quem cobre
    assert a in ids_no_painel(cli, r1) and a not in ids_no_painel(cli, r2)


def test_assumir_so_quando_mais_de_um_regional_ve(cena):
    """Assumir é para dividir (ADR 0011). Sozinho, não assume: senão um Regional que passasse a cobrir o município
    depois nunca veria o abrigo."""
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    a = abrigo(cli, ids["gestor"], "poa")
    r = cli.post(f"/brasil/regional/abrigos/{a}/assumir", headers=como(ids["regional"]))
    assert r.status_code == 409
    cobrir(cli, ids["regional2"], POA)  # o segundo Regional chega e vê o abrigo que já existia
    assert a in ids_no_painel(cli, ids["regional2"])


NOVA_SANTA_RITA = 4313375


def visao_de(cli, uid, aid) -> dict:
    return next(x for x in painel(cli, uid)["abrigos"] if x["id"] == aid)["visao"]


def test_abrigo_sem_regional_aparece_para_o_mais_proximo(cena):
    """Distância do abrigo ao centro de área do município coberto mais perto (ADR 0011)."""
    cli, _, ids = cena
    r1, r2 = ids["regional"], ids["regional2"]
    cobrir(cli, r1, POA, CANOAS)
    cobrir(cli, r2, CANOAS, ESTEIO)
    eldorado = abrigo(cli, ids["gestor"], "eldorado")  # Porto Alegre a 20,8 km; Canoas a 27,1 km
    nsr = abrigo(cli, ids["gestor2"], "nova_santa_rita")  # Esteio a 10,4 km; Canoas a 11,9 km
    assert eldorado in ids_no_painel(cli, r1) and eldorado not in ids_no_painel(cli, r2)
    assert nsr in ids_no_painel(cli, r2) and nsr not in ids_no_painel(cli, r1)
    assert visao_de(cli, r1, eldorado) == {"motivo": "mais_proximo", "km": 20.8, "referencia": "Porto Alegre"}
    assert visao_de(cli, r2, nsr) == {"motivo": "mais_proximo", "km": 10.4, "referencia": "Esteio"}
    cobrir(cli, r1, POA, CANOAS, NOVA_SANTA_RITA)  # alguém passa a cobrir o município: deixa de ser "mais próximo"
    assert nsr in ids_no_painel(cli, r1) and nsr not in ids_no_painel(cli, r2)
    assert visao_de(cli, r1, nsr) == {"motivo": "cobertura"}


def test_empate_no_mais_proximo_os_dois_veem_ate_um_assumir(cena):
    cli, _, ids = cena
    r1, r2 = ids["regional"], ids["regional2"]
    cobrir(cli, r1, CANOAS)
    cobrir(cli, r2, CANOAS)
    nsr = abrigo(cli, ids["gestor2"], "nova_santa_rita")
    esperado = {"motivo": "mais_proximo", "km": 11.9, "referencia": "Canoas", "dividido": True, "dono": "ninguem"}
    assert visao_de(cli, r1, nsr) == esperado and visao_de(cli, r2, nsr) == esperado
    assert cli.post(f"/brasil/regional/abrigos/{nsr}/assumir", headers=como(r1)).status_code == 200
    assert nsr in ids_no_painel(cli, r1) and nsr not in ids_no_painel(cli, r2)


def test_cobertura_de_quem_nao_e_regional_confirmado_nao_conta(cena):
    """Linhas de cobertura de um Regional pendente (ou de quem deixou de ser Regional) não dão visão a ninguém."""
    cli, rotas, ids = cena
    from middleware.brasil import db
    cobrir(cli, ids["regional2"], ESTEIO)
    a = abrigo(cli, ids["gestor"], "poa")
    conn = db.conectar(rotas.CFG)
    conn.executemany("INSERT INTO regional_municipios (regional_id, municipio_ibge) VALUES (?,?)",
                     [(ids["regional_pendente"], POA), (ids["gestor"], POA)])
    conn.commit()
    conn.close()
    assert visao_de(cli, ids["regional2"], a)["motivo"] == "mais_proximo"  # POA continua sem Regional confirmado


def test_sem_nenhum_regional_com_cobertura_ninguem_ve_e_pendente_nao_conta(cena):
    cli, _, ids = cena
    a = abrigo(cli, ids["gestor"], "eldorado")
    assert painel(cli, ids["regional"])["abrigos"] == []  # confirmado, mas sem município: não entra na disputa
    assert cli.put("/brasil/regional/municipios", json={"municipios": [POA]},
                   headers=como(ids["regional_pendente"])).status_code == 403
    cobrir(cli, ids["regional2"], ESTEIO)
    assert ids_no_painel(cli, ids["regional2"]) == {a}


def test_regional_verifica_e_a_busca_do_abrigo_passa_a_todos(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    a = abrigo(cli, ids["gestor"], "poa")
    buscar = lambda: cli.post(f"/brasil/abrigos/{a}/busca", json={"nome": "Fulana Fictícia"},  # noqa: E731 -- lambda curta, chamada duas vezes no teste
                              headers=como(ids["gestor"])).json()["escopo"]
    assert buscar() == "este_abrigo"
    r = cli.post(f"/brasil/regional/abrigos/{a}/verificar", headers=como(ids["regional"]))
    assert r.status_code == 200 and r.json()["verificado"] is True and r.json()["verificado_em"]
    assert buscar() == "todos"  # ADR 0009, sem mudança: a liberação é por abrigo verificado
    em = r.json()["verificado_em"]
    assert cli.post(f"/brasil/regional/abrigos/{a}/verificar", headers=como(ids["regional"])).json()["verificado_em"] == em
    assert cli.get(f"/brasil/abrigos/{a}", headers=como(ids["gestor"])).json()["verificado"] is True


ROTAS_DO_ABRIGO = ("assumir", "verificar")


def test_abrigo_fora_da_cobertura_responde_404_igual_ao_inexistente(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    cobrir(cli, ids["regional2"], CANOAS)
    de_outro = abrigo(cli, ids["gestor2"], "canoas")
    for rota in ROTAS_DO_ABRIGO:
        fora = cli.post(f"/brasil/regional/abrigos/{de_outro}/{rota}", headers=como(ids["regional"]))
        nada = cli.post(f"/brasil/regional/abrigos/999999/{rota}", headers=como(ids["regional"]))
        assert (fora.status_code, fora.json()) == (nada.status_code, nada.json()) == (404, {"detail": "Abrigo não encontrado"}), rota
    assert cli.get(f"/brasil/abrigos/{de_outro}", headers=como(ids["gestor2"])).json()["verificado"] is False
    assert de_outro not in ids_no_painel(cli, ids["regional"])


ROTAS_DO_REGIONAL = [("GET", "/brasil/regional/painel", None), ("GET", "/brasil/regional/municipios", None),
                     ("GET", "/brasil/regional/mapa", None),
                     ("PUT", "/brasil/regional/municipios", {"municipios": [POA]}),
                     ("GET", "/brasil/municipios?q=porto", None),
                     ("POST", "/brasil/regional/abrigos/{a}/assumir", None),
                     ("POST", "/brasil/regional/abrigos/{a}/verificar", None)]


@pytest.mark.parametrize("perfil,status", [("regional_pendente", 403), ("gestor", 403), ("voluntario", 403),
                                           ("ong", 403), ("admin", 403), (None, 401)])
def test_rotas_do_regional_so_para_o_regional_confirmado(cena, perfil, status):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    a = abrigo(cli, ids["gestor"], "poa")
    if perfil and perfil not in ids:
        ids[perfil] = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
    h = como(ids[perfil]) if perfil else {}
    for metodo, rota, corpo in ROTAS_DO_REGIONAL:
        r = cli.request(metodo, rota.format(a=a), json=corpo, headers=h)
        assert r.status_code == status, (metodo, rota, r.status_code)
    assert cli.get(f"/brasil/abrigos/{a}", headers=como(ids["gestor"])).json()["verificado"] is False


def test_nenhuma_resposta_ao_regional_tem_nome_de_abrigado(cena):
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    cobrir(cli, ids["regional2"], POA)  # dividido: todas as rotas respondem 200, inclusive assumir
    a = abrigo(cli, ids["gestor"], "poa")
    chegada = cli.post(f"/brasil/abrigos/{a}/chegadas",
                       json={"pessoas": [{"nome": NOMES[0], "nome_mae": NOMES[1], "cpf": "12345678909"}]}, headers=como(ids["gestor"]))
    assert chegada.status_code == 200 and NOMES[0] in chegada.text  # o dado existe; só não chega ao Regional
    h = como(ids["regional"])
    respostas = [cli.request(m, rota.format(a=a), json=corpo, headers=h) for m, rota, corpo in ROTAS_DO_REGIONAL]
    assert {r.status_code for r in respostas} == {200}
    for r in respostas:
        for dado in (*NOMES[:2], "12345678909", "123.456.789-09"):
            assert dado not in r.text, r.url


def test_cada_inclusao_e_remocao_de_municipio_fica_registrada(cena):
    """ADR 0011: a cobertura não pede aprovação, mas fica registrado quem incluiu ou tirou cada município e quando.
    Não há rota de leitura do registro: o teste lê a tabela."""
    cli, rotas, ids = cena
    from middleware.brasil import db
    r = ids["regional"]
    cobrir(cli, r, POA, CANOAS)
    cobrir(cli, r, CANOAS, ESTEIO)
    cobrir(cli, r, CANOAS, ESTEIO)  # mesma lista: nada a registrar
    cli.put("/brasil/regional/municipios", json={"municipios": [9999999]}, headers=como(r))  # 422: nada muda
    conn = db.conectar(rotas.CFG)
    linhas = conn.execute("SELECT regional_id, municipio_ibge, acao, em FROM regional_municipios_log ORDER BY id").fetchall()
    conn.close()
    assert [tuple(x)[:3] for x in linhas] == [(r, CANOAS, "incluiu"), (r, POA, "incluiu"),
                                              (r, ESTEIO, "incluiu"), (r, POA, "removeu")]
    assert all(x["em"] for x in linhas)


def test_mapa_do_regional_traz_so_os_municipios_cobertos_e_cabe_os_abrigos(cena):
    cli, _, ids = cena
    r = ids["regional"]
    vazio = cli.get("/brasil/regional/mapa", headers=como(r)).json()
    nada = {"type": "FeatureCollection", "features": []}
    assert vazio == {"municipios": nada, "vizinhos": nada, "estados": nada, "limites": None, "fundo": None}
    cobrir(cli, r, POA, CANOAS)
    abrigo(cli, ids["gestor"], "eldorado")  # sem Regional: aparece para este, fora da cobertura
    m = cli.get("/brasil/regional/mapa", headers=como(r)).json()
    assert {f["properties"]["id"] for f in m["municipios"]["features"]} == {POA, CANOAS}
    assert "RS" in {f["properties"]["sigla"] for f in m["estados"]["features"]}
    (sul, oeste), (norte, leste) = m["limites"]
    for p in (PONTOS["eldorado"], PONTOS["poa"], PONTOS["canoas"]):
        assert sul < p["lat"] < norte and oeste < p["lon"] < leste
    assert norte - sul < 2 and leste - oeste < 2  # a região, não o estado inteiro


def test_mapa_do_regional_traz_a_malha_em_volta_ate_o_fundo(cena):
    """Fora da cobertura o mapa ficava sem limite nenhum: arrastar ou afastar no celular levava a uma área vazia.
    Agora vêm os vizinhos até o `fundo`, a caixa de onde o mapa não sai, com folga de 0,1° a 1° para cada lado."""
    cli, _, ids = cena
    r = ids["regional"]
    cobrir(cli, r, POA, CANOAS)
    abrigo(cli, ids["gestor"], "eldorado")
    m = cli.get("/brasil/regional/mapa", headers=como(r)).json()
    vizinhos = {f["properties"]["nome"]: f["properties"]["id"] for f in m["vizinhos"]["features"]}
    assert "Eldorado do Sul" in vizinhos and "Nova Santa Rita" in vizinhos  # onde está o abrigo e o vizinho de Canoas
    assert not {POA, CANOAS} & set(vizinhos.values())  # os cobertos vêm só em "municipios", uma vez
    (sul, oeste), (norte, leste) = m["limites"]
    (fsul, foeste), (fnorte, fleste) = m["fundo"]
    for folga in (sul - fsul, fnorte - norte):
        assert 0.1 - 1e-9 <= folga <= 1.0 + 1e-9
    for folga in (oeste - foeste, fleste - leste):  # a largura cresce até caber a vista do mapa largo
        assert folga >= 0.1 - 1e-9


def _y(lat: float) -> float:
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def vista_do_fit_bounds(limites, largura: int, altura: int, snap: float = 0.5, zoom_maximo: float = 16):
    """(sul, oeste, norte, leste), em Web Mercator, da vista que o fitBounds(limites) do Leaflet 1.9 mostra num mapa de
    largura x altura px: getBoundsZoom arredonda a 1% do passo e depois para baixo, no passo do zoomSnap."""
    (sul, oeste), (norte, leste) = limites
    x0, x1, y0, y1 = math.radians(oeste), math.radians(leste), _y(sul), _y(norte)
    def px(z):  # pixels por unidade de Mercator no zoom z
        return 256 * 2 ** z / (2 * math.pi)
    z = math.log2(min(largura / (x1 - x0), altura / (y1 - y0)) / px(0))
    z = math.floor(round(z / (snap / 100)) * (snap / 100) / snap) * snap
    z = min(z, zoom_maximo)
    cx, cy, mx, my = (x0 + x1) / 2, (y0 + y1) / 2, largura / 2 / px(z), altura / 2 / px(z)
    return cy - my, cx - mx, cy + my, cx + mx


def municipio(cli, uid, nome, uf) -> int:
    (achado,) = [x["id"] for x in cli.get("/brasil/municipios", params={"q": nome}, headers=como(uid)).json()
                 if x["nome"] == nome and x["uf"] == uf]
    return achado


@pytest.mark.parametrize("regiao", ["pequena", "poa_canoas", "grande"])
def test_fundo_cabe_a_vista_inicial_em_mapa_largo(cena, regiao):
    """R2-1: no mapa largo (celular deitado, tablet, 728x260) a vista inicial passava do fundo e mostrava terra sem o
    limite dos municípios. Em todos os tamanhos do painel, a vista do fitBounds(limites) fica dentro do fundo."""
    cli, _, ids = cena
    r = ids["regional"]
    if regiao == "pequena":
        cobrir(cli, r, ESTEIO)
    elif regiao == "poa_canoas":
        cobrir(cli, r, POA, CANOAS)
        abrigo(cli, ids["gestor"], "eldorado")
    else:
        cobrir(cli, r, *(municipio(cli, r, n, "RS") for n in ("Torres", "Uruguaiana", "Santa Vitória do Palmar")))
    m = cli.get("/brasil/regional/mapa", headers=como(r)).json()
    (fsul, foeste), (fnorte, fleste) = m["fundo"]
    fundo = (_y(fsul), math.radians(foeste), _y(fnorte), math.radians(fleste))
    for largura, altura in ((358, 260), (728, 260), (616, 560), (696, 560)):
        vs, vo, vn, vl = vista_do_fit_bounds(m["limites"], largura, altura)
        assert fundo[0] <= vs and fundo[1] <= vo and vn <= fundo[2] and vl <= fundo[3], (largura, altura)


def test_abrigo_distante_nao_estica_os_vizinhos(cena):
    """R2-2 e R4-5: um abrigo em Manaus visto por quem cobre Canoas e Esteio trazia a malha de todos os municípios entre
    eles (1,26 MB). Agora a malha vem só em volta de cada grupo de pontos, e o fundo ainda alcança o abrigo."""
    cli, _, ids = cena
    r = ids["regional"]
    cobrir(cli, r, CANOAS, ESTEIO)
    PONTOS["manaus"] = {"lat": -3.10, "lon": -60.02}
    try:
        manaus = abrigo(cli, ids["gestor"], "manaus")
    finally:
        del PONTOS["manaus"]
    assert manaus in ids_no_painel(cli, r)  # o mais próximo, sem limite de distância (ADR 0011)
    resposta = cli.get("/brasil/regional/mapa", headers=como(r))
    m = resposta.json()
    (fsul, foeste), (fnorte, fleste) = m["fundo"]
    assert fsul < -3.10 < fnorte and foeste < -60.02 < fleste
    assert len(m["vizinhos"]["features"]) < 80
    assert len(resposta.content) < 150_000
    assert {"RS", "AM"} <= {f["properties"]["sigla"] for f in m["estados"]["features"]}


def test_municipio_distante_nao_traz_milhares_de_vizinhos(cena):
    """R4-5: Porto Alegre e um município da Paraíba (o homônimo errado, por exemplo) traziam uns 3.900 vizinhos."""
    cli, _, ids = cena
    r = ids["regional"]
    cobrir(cli, r, POA, municipio(cli, r, "Bom Jesus", "PB"))
    m = cli.get("/brasil/regional/mapa", headers=como(r)).json()
    vizinhos = m["vizinhos"]["features"]
    assert len(vizinhos) < 150
    assert {f["properties"]["uf"] for f in vizinhos} <= {"RS", "PB", "RN", "CE", "PE"}
    assert len({f["properties"]["id"] for f in vizinhos}) == len(vizinhos)  # sem repetir


def test_painel_em_ordem_de_nome_em_portugues(cena):
    """R5-6: a ordem era a binária do SQLite (maiúsculas antes, acentos no fim). Agora é a do painel e do relatório."""
    from middleware.brasil.texto import normalizar
    cli, _, ids = cena
    cobrir(cli, ids["regional"], POA)
    nomes = ["Ginásio Municipal", "Ginásio da Escola", "Área Coberta", "abrigo da paróquia"]
    for nome in nomes:
        abrigo(cli, ids["gestor"], "poa", nome=nome)
    assert [x["nome"] for x in painel(cli, ids["regional"])["abrigos"]] == sorted(nomes, key=normalizar)
    assert sorted(nomes, key=normalizar) == ["abrigo da paróquia", "Área Coberta", "Ginásio da Escola", "Ginásio Municipal"]


def tabelas_da_cobertura(rotas) -> dict:
    from middleware.brasil import db
    conn = db.conectar(rotas.CFG)
    try:
        return {t: [tuple(x) for x in conn.execute(f"SELECT * FROM {t} ORDER BY rowid")]
                for t in ("regional_municipios", "regional_municipios_log", "abrigo_aprovacoes", "abrigo_aprovacoes_log")}
    finally:
        conn.close()


def test_lista_velha_da_409_e_nao_revoga_aprovacao(cena):
    """R4-1: a aba com a lista velha sobrescrevia a cobertura salva noutra aba e podia revogar a aprovação de um abrigo
    de proteção. Com `antes` (a lista que a tela carregou) diferente da gravada, 409, sem gravar, registrar nem revogar."""
    cli, rotas, ids = cena
    r = ids["regional"]
    cobrir(cli, r, POA, CANOAS)
    s = abrigo(cli, ids["gestor2"], "canoas", sensivel=True)
    aprovar_sensivel(cli, ids, r, s)
    antes = tabelas_da_cobertura(rotas)
    velha = cli.put("/brasil/regional/municipios", json={"municipios": [POA, ESTEIO], "antes": [POA]}, headers=como(r))
    assert velha.status_code == 409
    assert velha.json() == {"detail": "Sua lista mudou em outra tela. Recarregue para ver a atual."}
    assert tabelas_da_cobertura(rotas) == antes
    assert s in ids_no_painel(cli, r)
    certa = cli.put("/brasil/regional/municipios", json={"municipios": [POA, ESTEIO], "antes": [CANOAS, POA]},
                    headers=como(r))
    assert certa.status_code == 200, certa.text
    assert [x["id"] for x in certa.json()] == [ESTEIO, POA]


def test_antes_ignora_codigo_que_a_malha_nao_conhece(cena):
    """A tela recebe só os códigos que a malha conhece; um código velho gravado não pode prender a lista num 409."""
    cli, rotas, ids = cena
    from middleware.brasil import db
    r = ids["regional"]
    cobrir(cli, r, POA)
    conn = db.conectar(rotas.CFG)
    conn.execute("INSERT INTO regional_municipios (regional_id, municipio_ibge) VALUES (?, 9999999)", (r,))
    conn.commit()
    conn.close()
    x = cli.put("/brasil/regional/municipios", json={"municipios": [POA, CANOAS], "antes": [POA]}, headers=como(r))
    assert x.status_code == 200, x.text
    assert [m["id"] for m in x.json()] == [CANOAS, POA]


def test_municipio_que_a_malha_nao_conhece_nao_derruba_as_telas_do_regional(cena):
    """Um código gravado que a malha não tem (malha trocada depois da escolha) fica de fora, em vez de dar 500 no painel,
    na lista de municípios e no mapa; salvar a lista de novo o tira da cobertura."""
    cli, rotas, ids = cena
    from middleware.brasil import db
    r = ids["regional"]
    cobrir(cli, r, POA)
    conn = db.conectar(rotas.CFG)
    conn.execute("INSERT INTO regional_municipios (regional_id, municipio_ibge) VALUES (?, 9999999)", (r,))
    conn.commit()
    conn.close()
    respostas = {rota: cli.get(rota, headers=como(r)) for rota in
                 ("/brasil/regional/municipios", "/brasil/regional/painel", "/brasil/regional/mapa")}
    assert {rota: x.status_code for rota, x in respostas.items()} == dict.fromkeys(respostas, 200)
    assert [x["id"] for x in respostas["/brasil/regional/municipios"].json()] == [POA]
    assert [x["id"] for x in respostas["/brasil/regional/painel"].json()["municipios"]] == [POA]
    mapa = respostas["/brasil/regional/mapa"].json()
    assert [f["properties"]["id"] for f in mapa["municipios"]["features"]] == [POA]
    assert 9999999 not in {f["properties"]["id"] for f in mapa["vizinhos"]["features"]}
    assert cobrir(cli, r, POA) == [{"id": POA, "nome": "Porto Alegre", "uf": "RS"}]  # a lista da tela, salva de novo
