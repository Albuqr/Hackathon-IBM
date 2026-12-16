"""ONG acima dos abrigos (desenho ong-abrigos, Contrato F): a ONG cria e vê os abrigos, convida o gestor, traz e tira
abrigo, e nunca chega às pessoas. Os testes de pedir para todos os abrigos estão em test_ong_pedir.py.

Tudo pela API (TestClient), na `cena` do test_pedidos: `regional` cobre Porto Alegre, e `gestor` e `gestor2` têm um
abrigo cada (`a` e `b`), fora de qualquer ONG. A conta de ONG é a do login de teste (`ong`, org_name "ONG Brasil
Solidário"). O banco é lido só onde nenhuma rota mostra o que se quer provar: o hash do código, o e-mail apagado e o
registro (`ong_abrigos_log`).

Formas que o desenho deixou abertas e que estes testes fixam (rotas sob /brasil):
- Relógio: `middleware.brasil.ong._agora()` devolve o instante em UTC como texto ISO, como o `_agora` de pedidos.py, e é
  a única fonte de hora da ONG. O convite vale 7 dias a partir dele.
- GET /ong/abrigos -> {"abrigos": [...], "totais": {...}, "convites": [...]}. Cada abrigo: id, nome, municipio,
  presentes, capacidade, necessidades_especiais {idoso, deficiencia, saude, gestante}, ativo, verificado, sensivel,
  gestor (nome ou null) e sem_gestor. Nunca endereço nem ponto. Cada contagem é número ou "menos de 5"; o total de uma
  contagem com parcela escondida é "pelo menos N". Totais: abrigos, presentes, capacidade, necessidades_especiais,
  só dos ativos. Convites da ONG: id, tipo, abrigo_id, email, estado, criado_em, expira_em.
- POST /ong/abrigos (corpo do abrigo do gestor) devolve a linha do abrigo; GET /ong/municipio?lat&lon, como o do gestor.
- POST /ong/convites {"tipo": "gestor"|"abrigo", "email", "abrigo_id" (só no tipo gestor)} -> {"id", "mensagem":
  "Convite criado", "expira_em"} e, no tipo gestor, "codigo". POST /ong/convites/{id}/cancelar,
  POST /ong/abrigos/{id}/retirar e .../desativar -> {"ok": true}.
- GET /gestor/ong -> {"convites": [{id, tipo, ong_nome, expira_em}], "abrigos": [{abrigo_id, nome, ong_nome, pedidos:
  [{item_nome, unidade, status, quantidade, em}]}]}. POST /gestor/convites/{id}/conferir {"codigo"} -> {"abrigo":
  {nome, municipio}} (a rota que mostra o abrigo depois do código), .../aceitar ({"codigo"} no tipo gestor, {"abrigos":
  [ids]} no tipo abrigo) e .../recusar (sem corpo) -> {"ok": true}. POST /abrigos/{id}/deixar-gestao e
  /abrigos/{id}/sair-da-ong -> {"ok": true}.
- Erros: outra ONG, outro e-mail ou inexistente -> 404 igual; código errado -> 403; convite que não está pendente
  (cancelado, expirado, respondido) -> 409; gestor que não trouxe o abrigo e tenta sair da ONG -> 403; abrigo sem ONG em
  deixar-gestao e sair-da-ong, abrigo sem gestor em retirar e desativar, abrigo com gestor em desativar, convite de
  gestor numa troca que a ONG não pode fazer sem o aceite -> 409."""
import threading
from datetime import datetime, timedelta, timezone

import pytest

from . import test_pedidos
from .test_centros import consultar, executar, novo_centro
from .test_pedidos import PONTOS, como, estoque, fila, marcar, novo_abrigo

cena = test_pedidos.cena  # a mesma cena dos pedidos

ENDERECO = "Rua Reservada Fictícia, 77"
EMAIL_GESTOR, EMAIL_GESTOR2 = "gestor@teste.brasil", "gestor2@teste.brasil"  # os dois gestores do login de teste
EMAIL_NOVO = "pessoa.nova@teste.brasil"  # sem conta até alguém se cadastrar
ONG_NOME = "ONG Brasil Solidário"
MENOS_DE_5 = "menos de 5"
FORA_DO_BRASIL = {"lat": -34.9, "lon": -56.16}  # Montevidéu
NECESSIDADES = ("idoso", "deficiencia", "saude", "gestante")
ZERADAS = dict.fromkeys(NECESSIDADES, 0)
CAMPOS_ABRIGO = {"id", "nome", "municipio", "presentes", "capacidade", "necessidades_especiais", "ativo", "verificado",
                 "sensivel", "gestor", "sem_gestor"}
CAMPOS_CONVITE_DA_ONG = {"id", "tipo", "abrigo_id", "email", "estado", "criado_em", "expira_em"}
CAMPOS_CONVITE_DO_GESTOR = {"id", "tipo", "ong_nome", "expira_em"}
CAMPOS_PEDIDO_DA_ONG = {"item_nome", "unidade", "status", "quantidade", "em"}


# ── relógio ────────────────────────────────────────────────────────────
class Relogio:
    """O relógio da ONG: a hora de verdade mais o que o teste avançou. Só `ong._agora` é trocado, e só quando o teste
    avança; o resto da API usa a hora de verdade."""

    def __init__(self, monkeypatch):
        self.monkeypatch = monkeypatch
        self.salto = timedelta(0)

    def avancar(self, **delta):
        from middleware.brasil import ong
        self.salto += timedelta(**delta)
        self.monkeypatch.setattr(ong, "_agora", lambda: (datetime.now(timezone.utc) + self.salto).isoformat())


@pytest.fixture
def relogio(monkeypatch):
    return Relogio(monkeypatch)


# ── ajudantes ──────────────────────────────────────────────────────────
def get(c, quem, caminho, **params):
    return c.cli.get(f"/brasil{caminho}", params=params, headers=como(quem))


def post(c, quem, caminho, corpo=None):
    return c.cli.post(f"/brasil{caminho}", json=corpo, headers=como(quem))


def ong_de(c) -> int:
    return c.ids["ong"]


def corpo_abrigo(nome="Abrigo da ONG Fictício", onde="poa", **extra) -> dict:
    return {"nome": nome, "endereco": ENDERECO, **PONTOS[onde], "capacidade": 40, "tipo": "temporario", "ativo": True,
            "sensivel": False, **extra}


def novo_da_ong(c, quem=None, **kw) -> int:
    r = post(c, quem or ong_de(c), "/ong/abrigos", corpo_abrigo(**kw))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def painel(c, quem=None) -> dict:
    r = get(c, quem or ong_de(c), "/ong/abrigos")
    assert r.status_code == 200, r.text
    return r.json()


def abrigos_da_ong(c, quem=None) -> dict[int, dict]:
    return {a["id"]: a for a in painel(c, quem)["abrigos"]}


def convites_da_ong(c, quem=None) -> dict[int, dict]:
    return {x["id"]: x for x in painel(c, quem)["convites"]}


def convidar(c, quem, tipo, email, abrigo_id=None):
    return post(c, quem, "/ong/convites", {"tipo": tipo, "email": email, **({"abrigo_id": abrigo_id} if abrigo_id else {})})


def convite_de_gestor(c, quem, email, abrigo_id) -> tuple[int, str]:
    r = convidar(c, quem, "gestor", email, abrigo_id)
    assert r.status_code == 200, r.text
    return r.json()["id"], r.json()["codigo"]


def convite_de_abrigo(c, quem, email) -> int:
    r = convidar(c, quem, "abrigo", email)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def conferir(c, uid, cid, codigo):
    return post(c, uid, f"/gestor/convites/{cid}/conferir", {"codigo": codigo})


def aceitar(c, uid, cid, **corpo):
    return post(c, uid, f"/gestor/convites/{cid}/aceitar", corpo)


def recusar(c, uid, cid):
    return post(c, uid, f"/gestor/convites/{cid}/recusar")


def cancelar(c, quem, cid):
    return post(c, quem, f"/ong/convites/{cid}/cancelar")


def retirar(c, quem, aid):
    return post(c, quem, f"/ong/abrigos/{aid}/retirar")


def desativar(c, quem, aid):
    return post(c, quem, f"/ong/abrigos/{aid}/desativar")


def deixar_gestao(c, uid, aid):
    return post(c, uid, f"/abrigos/{aid}/deixar-gestao")


def sair_da_ong(c, uid, aid):
    return post(c, uid, f"/abrigos/{aid}/sair-da-ong")


def convites_do_gestor(c, uid) -> list[dict]:
    r = get(c, uid, "/gestor/ong")
    assert r.status_code == 200, r.text
    return r.json()["convites"]


def abrigo_com_gestor(c, gestor, email, **kw) -> int:
    """A ONG cria o abrigo e o gestor aceita o convite: o abrigo nasce na ONG e já com quem o gere."""
    aid = novo_da_ong(c, **kw)
    cid, codigo = convite_de_gestor(c, ong_de(c), email, aid)
    assert aceitar(c, gestor, cid, codigo=codigo).status_code == 200
    return aid


def passar_a(c, aid, gestor, email):
    """A ONG convida outra pessoa para gerir o abrigo e ela aceita."""
    cid, codigo = convite_de_gestor(c, ong_de(c), email, aid)
    r = aceitar(c, gestor, cid, codigo=codigo)
    assert r.status_code == 200, r.text


def conta_nova(c, email, nome="Gestor Novo Fictício") -> int:
    r = c.cli.post("/brasil/cadastro", json={"name": nome, "email": email, "senha": "senha-ficticia-1"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def outra_ong(c) -> int:
    """Uma segunda conta de ONG: o login de teste só tem uma."""
    return executar(c, "INSERT INTO users (email, password_hash, role, name, org_name) VALUES (?,?,?,?,?)",
                    "outra.ong@teste.brasil", "x", "org", "Outra ONG de Teste", "Outra ONG Fictícia")


def verificado_pelo_regional(c, aid):
    r = c.cli.post(f"/brasil/regional/abrigos/{aid}/verificar", headers=como(c.reg))
    assert r.status_code == 200, r.text


def gente(n, *necessidades, marca="") -> list[dict]:
    return [{"nome": f"Pessoa Fictícia {marca} {i}", "nome_mae": "Mãe Fictícia", "necessidades": list(necessidades)}
            for i in range(n)]


def chegar(c, gestor, aid, pessoas):
    r = c.cli.post(f"/brasil/abrigos/{aid}/chegadas", json={"pessoas": pessoas}, headers=como(gestor))
    assert r.status_code == 200, r.text
    return r.json()


def chegar_se_houver(c, gestor, aid, pessoas):
    if pessoas:
        chegar(c, gestor, aid, pessoas)


def sair(c, gestor, pessoa_id):
    r = c.cli.post(f"/brasil/abrigados/{pessoa_id}/saida", headers=como(gestor))
    assert r.status_code == 200, r.text


def desativar_pelo_gestor(c, gestor, aid):
    atual = c.cli.get(f"/brasil/abrigos/{aid}", headers=como(gestor)).json()
    corpo = {k: atual[k] for k in ("nome", "endereco", "lat", "lon", "capacidade", "tipo", "sensivel")}
    r = c.cli.put(f"/brasil/abrigos/{aid}", json={**corpo, "ativo": False}, headers=como(gestor))
    assert r.status_code == 200, r.text


def ids_do_gestor(c, gestor) -> list[int]:
    return [a["id"] for a in c.cli.get("/brasil/abrigos", headers=como(gestor)).json()]


def registro(c) -> list[tuple]:
    """(ação, quem) de cada linha do registro da ONG, na ordem em que foram gravadas."""
    return consultar(c, "SELECT acao, por FROM ong_abrigos_log WHERE ong_id=? ORDER BY id", ong_de(c))


# ── 1. criar e ver ─────────────────────────────────────────────────────
def test_ong_cria_abrigo_que_nasce_sem_gestor_e_ve_so_os_campos_combinados(cena):
    c = cena
    r = post(c, ong_de(c), "/ong/abrigos", corpo_abrigo(nome="Abrigo Alfa Fictício"))
    assert r.status_code == 200, r.text
    novo = r.json()
    assert set(novo) == CAMPOS_ABRIGO
    assert (novo["nome"], novo["municipio"], novo["presentes"], novo["capacidade"], novo["ativo"], novo["verificado"],
            novo["sensivel"], novo["gestor"], novo["sem_gestor"]) == (
        "Abrigo Alfa Fictício", "Porto Alegre", 0, 40, True, False, False, None, True)
    assert novo["necessidades_especiais"] == ZERADAS
    visto = painel(c)
    assert visto["abrigos"] == [novo]
    assert visto["totais"] == {"abrigos": 1, "presentes": 0, "capacidade": 40, "necessidades_especiais": ZERADAS}


def test_abrigo_da_ong_fora_do_brasil_da_422_e_nada_e_criado(cena):
    c = cena
    assert post(c, ong_de(c), "/ong/abrigos", corpo_abrigo(**FORA_DO_BRASIL)).status_code == 422
    assert painel(c)["abrigos"] == []


def test_ong_pergunta_o_municipio_do_ponto_e_o_ponto_fora_do_brasil_da_422(cena):
    c = cena
    r = get(c, ong_de(c), "/ong/municipio", **PONTOS["poa"])
    assert (r.status_code, r.json()) == (200, {"municipio_ibge": test_pedidos.POA, "municipio": "Porto Alegre", "uf": "RS"})
    assert get(c, ong_de(c), "/ong/municipio", **FORA_DO_BRASIL).status_code == 422


@pytest.mark.parametrize("sensivel", [False, True])
def test_ong_nao_recebe_endereco_nem_ponto_do_abrigo_que_criou(cena, sensivel):
    c = cena
    criado = post(c, ong_de(c), "/ong/abrigos", corpo_abrigo(nome="Abrigo Reservado Fictício", sensivel=sensivel))
    lista = get(c, ong_de(c), "/ong/abrigos")
    assert (criado.status_code, lista.status_code) == (200, 200)
    for r in (criado, lista):
        assert ENDERECO not in r.text and "-30.0346" not in r.text and "-51.2177" not in r.text
        assert '"endereco"' not in r.text and '"lat"' not in r.text and '"lon"' not in r.text
    assert criado.json()["sensivel"] is sensivel and criado.json()["nome"] == "Abrigo Reservado Fictício"


def test_ong_ve_so_os_abrigos_que_tem_vinculo_com_ela(cena):
    c = cena
    sensivel_do_gestor = novo_abrigo(c.cli, c.ga, "poa", "Abrigo Sensível Fictício", sensivel=True)
    outra = outra_ong(c)
    minha = novo_da_ong(c, nome="Abrigo da Minha ONG")
    alheia = novo_da_ong(c, outra, nome="Abrigo da Outra ONG")
    assert list(abrigos_da_ong(c)) == [minha]
    assert list(abrigos_da_ong(c, outra)) == [alheia]
    assert sensivel_do_gestor not in abrigos_da_ong(c) and c.a not in abrigos_da_ong(c)


def alvo_de(c, nome) -> int:
    return {"da_outra_ong": lambda: novo_da_ong(c, outra_ong(c)), "de_gestor_sem_ong": lambda: c.b,
            "sensivel_de_gestor": lambda: novo_abrigo(c.cli, c.ga, "poa", "Abrigo Sensível Fictício", sensivel=True),
            "inexistente": lambda: 999999}[nome]()


def agir(c, quem, acao, aid):
    if acao == "convidar":
        return convidar(c, quem, "gestor", EMAIL_GESTOR, aid)
    return post(c, quem, f"/ong/abrigos/{aid}/{acao}")


@pytest.mark.parametrize("acao", ["retirar", "desativar", "convidar"])
@pytest.mark.parametrize("alvo", ["da_outra_ong", "de_gestor_sem_ong", "sensivel_de_gestor"])
def test_abrigo_que_nao_e_da_ong_responde_404_igual_ao_que_nao_existe(cena, acao, alvo):
    c = cena
    r = agir(c, ong_de(c), acao, alvo_de(c, alvo))
    inexistente = agir(c, ong_de(c), acao, alvo_de(c, "inexistente"))
    assert (r.status_code, r.json()) == (404, inexistente.json()) and inexistente.status_code == 404
    assert painel(c)["convites"] == []


# ── 2. headcounts e contagens pequenas ─────────────────────────────────
def cena_de_contagens(c) -> tuple[int, int, int]:
    """Dois abrigos ativos e um inativo, cada pessoa com uma necessidade só."""
    a = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR, nome="Abrigo A Fictício")
    b = abrigo_com_gestor(c, c.gb, EMAIL_GESTOR2, nome="Abrigo B Fictício")
    inativo = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR, nome="Abrigo C Fictício")
    chegar(c, c.ga, a, [*gente(7, "idoso", marca="A1"), *gente(2, "gestante", marca="A2"), *gente(5, "saude", marca="A3")])
    chegar(c, c.gb, b, [*gente(1, "idoso", marca="B1"), *gente(6, "saude", marca="B2"), *gente(3, "deficiencia", marca="B3")])
    chegar(c, c.ga, inativo, gente(9, "idoso", marca="C1"))
    desativar_pelo_gestor(c, c.ga, inativo)
    return a, b, inativo


def test_presentes_e_capacidade_sao_exatos_e_os_totais_somam_so_os_abrigos_ativos(cena):
    c = cena
    a, b, inativo = cena_de_contagens(c)
    visto = painel(c)
    linhas = abrigos_da_ong(c)
    assert [(linhas[x]["presentes"], linhas[x]["capacidade"], linhas[x]["ativo"]) for x in (a, b, inativo)] == [
        (14, 40, True), (10, 40, True), (9, 40, False)]
    assert (visto["totais"]["abrigos"], visto["totais"]["presentes"], visto["totais"]["capacidade"]) == (2, 24, 80)


def test_contagem_de_necessidades_de_1_a_4_aparece_como_menos_de_5_e_o_resto_fica_exato(cena):
    c = cena
    a, b, _ = cena_de_contagens(c)
    linhas = abrigos_da_ong(c)
    assert linhas[a]["necessidades_especiais"] == {"idoso": 7, "gestante": MENOS_DE_5, "deficiencia": 0, "saude": 5}
    assert linhas[b]["necessidades_especiais"] == {"idoso": MENOS_DE_5, "gestante": 0, "deficiencia": MENOS_DE_5, "saude": 6}


@pytest.mark.parametrize("pessoas,aparece", [(0, 0), (1, MENOS_DE_5), (4, MENOS_DE_5), (5, 5), (12, 12)])
def test_a_contagem_esconde_so_de_1_a_4(cena, pessoas, aparece):
    c = cena
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR)
    chegar_se_houver(c, c.ga, aid, gente(pessoas, "idoso"))
    assert abrigos_da_ong(c)[aid]["necessidades_especiais"]["idoso"] == aparece


def test_so_conta_necessidade_de_quem_esta_presente(cena):
    c = cena
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR)
    chegada = chegar(c, c.ga, aid, gente(6, "idoso"))
    for p in chegada["pessoas"][:2]:
        sair(c, c.ga, p["id"])
    assert abrigos_da_ong(c)[aid]["necessidades_especiais"]["idoso"] == MENOS_DE_5  # 4 presentes; com os 6 seria 6


def test_total_com_parcela_escondida_vai_como_pelo_menos_e_nao_entrega_a_parcela(cena):
    c = cena
    cena_de_contagens(c)  # o inativo (9 idosos) fica de fora do total
    totais = painel(c)["totais"]["necessidades_especiais"]
    assert totais == {"idoso": "pelo menos 8", "gestante": "pelo menos 1", "deficiencia": "pelo menos 1", "saude": 11}


# ── 3. a ONG dona da linha continua barrada onde sempre foi ────────────
CORPO_PESSOA = {"pessoas": [{"nome": "Chegada Fictícia", "nome_mae": "Mãe Fictícia"}]}
LINHAS_DO_DONO = [
    ("GET", "/abrigos", None), ("GET", "/abrigos/{a}", None), ("PUT", "/abrigos/{a}", corpo_abrigo()),
    ("GET", "/abrigos/{a}/pessoas", None), ("POST", "/abrigos/{a}/chegadas", CORPO_PESSOA),
    ("POST", "/abrigos/{a}/busca", {"nome": "Pessoa Fictícia"}), ("GET", "/abrigos/{a}/lotacao", None),
    ("GET", "/abrigos/{a}/estoque", None), ("PUT", "/abrigos/{a}/estoque/1", {"status": "urgente", "quantidade": 10}),
    ("DELETE", "/abrigos/{a}/estoque/1", None), ("GET", "/abrigos/{a}/pedidos", None), ("GET", "/abrigos/{a}/saidas", None),
    ("POST", "/abrigos/{a}/pedidos/1/receber", None), ("GET", "/itens/grupos", None),
    ("GET", "/itens/sugestoes?q=agua", None),
    ("POST", "/itens", {"nome": "Item Fictício", "grupo": "sustento", "unidade": "kg"}), ("GET", "/centros", None),
    ("POST", "/centros", {"nome": "Centro Fictício", **PONTOS["poa"]}), ("GET", "/regional/painel", None),
    ("GET", "/regional/pedidos", None),
]


@pytest.mark.parametrize("metodo,caminho,corpo", LINHAS_DO_DONO, ids=[f"{m} {p}" for m, p, _ in LINHAS_DO_DONO])
def test_conta_da_ong_dona_da_linha_do_abrigo_continua_com_403(cena, metodo, caminho, corpo):
    c = cena
    aid = novo_da_ong(c)  # o gestor_id da linha é a própria conta da ONG até alguém aceitar o convite
    r = c.cli.request(metodo, "/brasil" + caminho.format(a=aid), json=corpo, headers=como(ong_de(c)))
    assert r.status_code == 403


ROTAS_DA_ONG = [
    ("GET", "/ong/abrigos", None), ("POST", "/ong/abrigos", corpo_abrigo()), ("GET", "/ong/municipio?lat=-30.03&lon=-51.2", None),
    ("POST", "/ong/convites", {"tipo": "abrigo", "email": EMAIL_GESTOR}), ("POST", "/ong/convites/1/cancelar", None),
    ("POST", "/ong/abrigos/1/retirar", None), ("POST", "/ong/abrigos/1/desativar", None),
    ("GET", "/ong/itens?q=agua", None), ("GET", "/ong/situacao?item_id=1", None),
    ("POST", "/ong/pedir", {"item_id": 1, "abrigos": [{"abrigo_id": 1, "quantidade": 1,
                                                       "visto": {"status": None, "quantidade": None, "a_caminho": 0}}]}),
]
ROTAS_DO_GESTOR = [
    ("GET", "/gestor/ong", None), ("POST", "/gestor/convites/1/conferir", {"codigo": "X"}),
    ("POST", "/gestor/convites/1/aceitar", {"codigo": "X"}), ("POST", "/gestor/convites/1/recusar", None),
    ("POST", "/abrigos/1/deixar-gestao", None), ("POST", "/abrigos/1/sair-da-ong", None),
]


def status_por_perfil(c, metodo, caminho, corpo, perfis) -> list[int]:
    return [c.cli.request(metodo, "/brasil" + caminho, json=corpo, headers=como(c.ids[quem])).status_code for quem in perfis]


@pytest.mark.parametrize("metodo,caminho,corpo", ROTAS_DA_ONG, ids=[f"{m} {p}" for m, p, _ in ROTAS_DA_ONG])
def test_rota_da_ong_so_serve_conta_de_ong(cena, metodo, caminho, corpo):
    outros = ("voluntario", "gestor", "regional", "admin")
    assert status_por_perfil(cena, metodo, caminho, corpo, outros) == [403] * len(outros)
    assert cena.cli.request(metodo, "/brasil" + caminho, json=corpo).status_code == 401


@pytest.mark.parametrize("metodo,caminho,corpo", ROTAS_DO_GESTOR, ids=[f"{m} {p}" for m, p, _ in ROTAS_DO_GESTOR])
def test_rota_do_gestor_sobre_a_ong_so_serve_gestor_de_abrigo(cena, metodo, caminho, corpo):
    outros = ("voluntario", "ong", "regional", "admin")
    assert status_por_perfil(cena, metodo, caminho, corpo, outros) == [403] * len(outros)
    assert cena.cli.request(metodo, "/brasil" + caminho, json=corpo).status_code == 401


# ── 4. convites: código, e-mail e a mesma resposta para quem tem ou não conta ──
def test_codigo_do_convite_aparece_uma_vez_e_o_banco_guarda_so_o_hash(cena):
    c = cena
    r = convidar(c, ong_de(c), "gestor", EMAIL_GESTOR, novo_da_ong(c))
    codigo = r.json()["codigo"]
    assert r.status_code == 200 and codigo
    assert codigo not in get(c, ong_de(c), "/ong/abrigos").text and codigo not in get(c, c.ga, "/gestor/ong").text
    [linha] = consultar(c, "SELECT * FROM ong_convites")
    [(hash_,)] = consultar(c, "SELECT codigo_hash FROM ong_convites")
    assert hash_ and hash_ != codigo and codigo not in str(linha)


def sem_o_que_varia(resposta) -> dict:
    return {k: v for k, v in resposta.json().items() if k not in ("id", "codigo", "expira_em")}


@pytest.mark.parametrize("tipo", ["gestor", "abrigo"])
def test_convite_devolve_a_mesma_resposta_para_e_mail_com_e_sem_conta(cena, tipo):
    c = cena
    com_conta = convidar(c, ong_de(c), tipo, EMAIL_GESTOR, novo_da_ong(c) if tipo == "gestor" else None)
    sem_conta = convidar(c, ong_de(c), tipo, EMAIL_NOVO, novo_da_ong(c) if tipo == "gestor" else None)
    assert (com_conta.status_code, sem_conta.status_code) == (200, 200)
    assert sem_o_que_varia(com_conta) == sem_o_que_varia(sem_conta) and set(com_conta.json()) == set(sem_conta.json())
    assert com_conta.json()["mensagem"] == "Convite criado"


def test_convite_de_abrigo_nao_gera_codigo(cena):
    c = cena
    r = convidar(c, ong_de(c), "abrigo", EMAIL_GESTOR)
    assert r.status_code == 200 and "codigo" not in r.json()


@pytest.mark.parametrize("corpo", [
    pytest.param(lambda a: {"tipo": "gestor", "email": "isto-nao-e-email", "abrigo_id": a}, id="email_invalido"),
    pytest.param(lambda a: {"tipo": "gestor", "email": EMAIL_GESTOR}, id="gestor_sem_abrigo"),
    pytest.param(lambda a: {"tipo": "diretor", "email": EMAIL_GESTOR, "abrigo_id": a}, id="tipo_desconhecido"),
    pytest.param(lambda a: {"tipo": "abrigo", "email": ""}, id="email_vazio"),
])
def test_convite_mal_formado_da_422_e_nada_e_criado(cena, corpo):
    c = cena
    aid = novo_da_ong(c)
    assert post(c, ong_de(c), "/ong/convites", corpo(aid)).status_code == 422
    assert painel(c)["convites"] == []


def test_so_um_convite_pendente_por_abrigo_e_cancelar_libera_outro(cena):
    c = cena
    aid = novo_da_ong(c)
    primeiro, _ = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, aid)
    assert convidar(c, ong_de(c), "gestor", EMAIL_GESTOR2, aid).status_code == 409
    assert list(convites_da_ong(c)) == [primeiro]
    assert cancelar(c, ong_de(c), primeiro).status_code == 200
    assert convidar(c, ong_de(c), "gestor", EMAIL_GESTOR2, aid).status_code == 200


def test_dois_convites_ao_mesmo_tempo_para_o_mesmo_abrigo_so_um_vale(cena):
    from fastapi.testclient import TestClient
    c = cena
    aid = novo_da_ong(c)
    barreira = threading.Barrier(2)
    respostas, erros = [], []

    def convidar_por(email):
        try:
            cliente = TestClient(c.cli.app)  # um cliente (e uma conexão com o banco) para cada thread
            barreira.wait(timeout=10)
            r = cliente.post("/brasil/ong/convites", json={"tipo": "gestor", "email": email, "abrigo_id": aid},
                             headers=como(ong_de(c)))
            respostas.append(r.status_code)
        except Exception as e:  # a thread não pode morrer calada: a causa vai para `erros`, conferido abaixo
            erros.append(repr(e))

    threads = [threading.Thread(target=convidar_por, args=(e,)) for e in (EMAIL_GESTOR, EMAIL_GESTOR2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert erros == [] and sorted(respostas) == [200, 409]
    assert [x["estado"] for x in convites_da_ong(c).values()] == ["pendente"]


def convite_pendente(c, relogio) -> int:
    return convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, novo_da_ong(c))[0]


def convite_aceito(c, relogio) -> int:
    aid = novo_da_ong(c)
    cid, codigo = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, aid)
    assert aceitar(c, c.ga, cid, codigo=codigo).status_code == 200
    return cid


def convite_recusado(c, relogio) -> int:
    cid = convite_pendente(c, relogio)
    assert recusar(c, c.ga, cid).status_code == 200
    return cid


def convite_cancelado(c, relogio) -> int:
    cid = convite_pendente(c, relogio)
    assert cancelar(c, ong_de(c), cid).status_code == 200
    return cid


def convite_expirado(c, relogio) -> int:
    cid = convite_pendente(c, relogio)
    relogio.avancar(days=7, minutes=1)
    return cid


ESTADOS = {"pendente": convite_pendente, "aceito": convite_aceito, "recusado": convite_recusado,
           "cancelado": convite_cancelado, "expirado": convite_expirado}


@pytest.mark.parametrize("estado", list(ESTADOS))
def test_a_ong_ve_o_estado_de_cada_convite(cena, relogio, estado):
    c = cena
    cid = ESTADOS[estado](c, relogio)
    convite = convites_da_ong(c)[cid]
    assert (convite["estado"], set(convite)) == (estado, CAMPOS_CONVITE_DA_ONG)


def test_a_ong_ve_o_e_mail_do_convite_pendente(cena):
    c = cena
    cid, _ = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, novo_da_ong(c))
    assert convites_da_ong(c)[cid]["email"] == EMAIL_GESTOR


# ── 5. responder o convite ─────────────────────────────────────────────
def tentativa_de_aceite(c, relogio, caso) -> tuple[int, str, int, int]:
    """Um abrigo sem gestor e um convite para `gestor`; deixa o convite no estado do caso. Devolve (convite, código,
    quem tenta, o que se espera)."""
    aid = novo_da_ong(c)
    cid, codigo = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, aid)
    if caso == "cancelado":
        cancelar(c, ong_de(c), cid)
    elif caso == "expirado":
        relogio.avancar(days=7, minutes=1)
    elif caso == "ja_aceito":
        aceitar(c, c.ga, cid, codigo=codigo)
    elif caso == "ja_recusado":
        recusar(c, c.ga, cid)
    quem = c.gb if caso == "email_errado" else c.ga
    usado = codigo + "x" if caso == "codigo_errado" else codigo
    return cid, usado, quem, {"email_errado": 404, "codigo_errado": 403}.get(caso, 409)


@pytest.mark.parametrize("caso", ["email_errado", "codigo_errado", "cancelado", "expirado", "ja_aceito", "ja_recusado"])
def test_aceitar_com_e_mail_ou_codigo_errado_ou_convite_que_nao_esta_pendente_nao_muda_nada(cena, relogio, caso):
    c = cena
    cid, codigo, quem, esperado = tentativa_de_aceite(c, relogio, caso)
    antes = (painel(c)["abrigos"], ids_do_gestor(c, c.ga), ids_do_gestor(c, c.gb))
    assert aceitar(c, quem, cid, codigo=codigo).status_code == esperado
    assert (painel(c)["abrigos"], ids_do_gestor(c, c.ga), ids_do_gestor(c, c.gb)) == antes


@pytest.mark.parametrize("acao", ["conferir", "aceitar", "recusar"])
def test_convite_de_outro_e_mail_responde_igual_ao_convite_que_nao_existe(cena, acao):
    c = cena
    cid, codigo = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, novo_da_ong(c))
    corpo = {"codigo": codigo} if acao != "recusar" else None
    alheio = post(c, c.gb, f"/gestor/convites/{cid}/{acao}", corpo)
    inexistente = post(c, c.gb, f"/gestor/convites/999999/{acao}", corpo)
    assert (alheio.status_code, alheio.json()) == (404, inexistente.json()) and inexistente.status_code == 404
    assert recusar(c, c.ga, cid).status_code == 200  # o convite continuava pendente para o dono do e-mail


def test_convite_ainda_vale_um_minuto_antes_de_7_dias(cena, relogio):
    c = cena
    aid = novo_da_ong(c)
    cid, codigo = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, aid)
    relogio.avancar(days=6, hours=23, minutes=59)
    assert aceitar(c, c.ga, cid, codigo=codigo).status_code == 200


def test_dois_aceites_ao_mesmo_tempo_so_um_vale(cena):
    from fastapi.testclient import TestClient
    c = cena
    aid = novo_da_ong(c)
    cid, codigo = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, aid)
    barreira = threading.Barrier(2)
    respostas, erros = [], []

    def aceitar_agora():
        try:
            cliente = TestClient(c.cli.app)  # um cliente (e uma conexão com o banco) para cada thread
            barreira.wait(timeout=10)
            r = cliente.post(f"/brasil/gestor/convites/{cid}/aceitar", json={"codigo": codigo}, headers=como(c.ga))
            respostas.append(r.status_code)
        except Exception as e:  # a thread não pode morrer calada: a causa vai para `erros`, conferido abaixo
            erros.append(repr(e))

    threads = [threading.Thread(target=aceitar_agora) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert erros == [] and sorted(respostas) == [200, 409]
    assert [acao for acao, _ in registro(c)].count("gestor_entrou") == 1


def test_sem_o_codigo_o_convidado_so_ve_o_nome_da_ong_e_o_codigo_errado_nao_mostra_o_abrigo(cena):
    c = cena
    aid = novo_da_ong(c, nome="Abrigo Reservado Fictício")
    cid, codigo = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, aid)
    r = get(c, c.ga, "/gestor/ong")
    assert [(set(x), x["id"], x["tipo"], x["ong_nome"]) for x in r.json()["convites"]] == [
        (CAMPOS_CONVITE_DO_GESTOR, cid, "gestor", ONG_NOME)]
    errado = conferir(c, c.ga, cid, codigo + "x")
    assert errado.status_code == 403
    for resposta in (r, errado):
        assert "Reservado" not in resposta.text and "Porto Alegre" not in resposta.text
    assert convites_do_gestor(c, c.gb) == [] and conferir(c, c.gb, cid, codigo).status_code == 404


def test_com_o_codigo_certo_o_convidado_ve_nome_e_municipio_do_abrigo(cena):
    c = cena
    aid = novo_da_ong(c, nome="Abrigo Reservado Fictício")
    cid, codigo = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, aid)
    r = conferir(c, c.ga, cid, codigo)
    assert (r.status_code, r.json()) == (200, {"abrigo": {"nome": "Abrigo Reservado Fictício", "municipio": "Porto Alegre"}})
    assert ids_do_gestor(c, c.ga) == [c.a]  # conferir não aceita


def test_convite_para_e_mail_sem_conta_vale_depois_do_cadastro_com_aquele_e_mail(cena):
    c = cena
    aid = novo_da_ong(c)
    cid, codigo = convite_de_gestor(c, ong_de(c), EMAIL_NOVO, aid)
    novo = conta_nova(c, EMAIL_NOVO, nome="Gestora Recém-Chegada Fictícia")
    assert [x["id"] for x in convites_do_gestor(c, novo)] == [cid]
    assert aceitar(c, novo, cid, codigo=codigo).status_code == 200
    assert abrigos_da_ong(c)[aid]["gestor"] == "Gestora Recém-Chegada Fictícia"
    assert ids_do_gestor(c, novo) == [aid]


def test_aceitar_faz_da_pessoa_o_gestor_e_a_ong_passa_a_ver_o_nome_dela(cena):
    c = cena
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR)
    linha = abrigos_da_ong(c)[aid]
    assert (linha["gestor"], linha["sem_gestor"]) == ("Gestora de Abrigo de Teste", False)
    assert aid in ids_do_gestor(c, c.ga)
    assert [(a["abrigo_id"], a["ong_nome"]) for a in get(c, c.ga, "/gestor/ong").json()["abrigos"]] == [(aid, ONG_NOME)]


@pytest.mark.parametrize("resposta", ["aceitar", "recusar", "cancelar"])
def test_e_mail_do_convite_e_apagado_quando_ele_e_respondido(cena, resposta):
    c = cena
    cid, codigo = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, novo_da_ong(c))
    assert consultar(c, "SELECT email FROM ong_convites WHERE id=?", cid) == [(EMAIL_GESTOR,)]
    {"aceitar": lambda: aceitar(c, c.ga, cid, codigo=codigo), "recusar": lambda: recusar(c, c.ga, cid),
     "cancelar": lambda: cancelar(c, ong_de(c), cid)}[resposta]()
    [(email,)] = consultar(c, "SELECT email FROM ong_convites WHERE id=?", cid)
    assert not email


def test_e_mail_do_convite_expirado_e_apagado_na_proxima_gravacao_da_ong(cena, relogio):
    c = cena
    cid = convite_pendente(c, relogio)
    relogio.avancar(days=8)
    assert consultar(c, "SELECT email FROM ong_convites WHERE id=?", cid) == [(EMAIL_GESTOR,)]  # ler não limpa
    convite_de_abrigo(c, ong_de(c), EMAIL_GESTOR2)  # uma gravação da mesma ONG
    [(email,)] = consultar(c, "SELECT email FROM ong_convites WHERE id=?", cid)
    assert not email


def test_convite_expirado_a_ong_convida_de_novo_com_codigo_novo_e_o_antigo_nao_vale(cena, relogio):
    c = cena
    aid = novo_da_ong(c)
    velho, codigo_velho = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, aid)
    relogio.avancar(days=8)
    novo, codigo_novo = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, aid)
    assert codigo_novo != codigo_velho
    assert aceitar(c, c.ga, velho, codigo=codigo_velho).status_code == 409
    assert aceitar(c, c.ga, novo, codigo=codigo_novo).status_code == 200


def test_ong_cancela_o_convite_e_ele_some_para_o_convidado(cena):
    c = cena
    cid, _ = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, novo_da_ong(c))
    assert [x["id"] for x in convites_do_gestor(c, c.ga)] == [cid]
    assert cancelar(c, ong_de(c), cid).status_code == 200
    assert convites_do_gestor(c, c.ga) == [] and convites_da_ong(c)[cid]["estado"] == "cancelado"


def test_so_a_ong_dona_cancela_o_convite_e_so_enquanto_pendente(cena):
    c = cena
    cid, codigo = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, novo_da_ong(c))
    outra = outra_ong(c)
    alheio, inexistente = cancelar(c, outra, cid), cancelar(c, outra, 999999)
    assert (alheio.status_code, alheio.json()) == (404, inexistente.json()) and inexistente.status_code == 404
    assert aceitar(c, c.ga, cid, codigo=codigo).status_code == 200
    assert cancelar(c, ong_de(c), cid).status_code == 409


def test_convidado_recusa_sem_codigo_e_a_ong_ve_recusado_sem_o_abrigo_mudar(cena):
    c = cena
    aid = novo_da_ong(c)
    cid, _ = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR, aid)
    antes = abrigos_da_ong(c)[aid]
    assert recusar(c, c.ga, cid).status_code == 200
    assert convites_da_ong(c)[cid]["estado"] == "recusado" and abrigos_da_ong(c)[aid] == antes
    assert convites_do_gestor(c, c.ga) == []


# ── 6. trazer um abrigo que já existe ──────────────────────────────────
def test_gestor_traz_so_os_abrigos_que_escolhe_sem_mexer_em_gestor_verificacao_estoque_e_pessoas(cena):
    c = cena
    novo_abrigo(c.cli, c.ga, "poa", "Segundo Abrigo Fictício")  # do mesmo gestor, e fica de fora
    verificado_pelo_regional(c, c.a)
    verificado_em = c.cli.get(f"/brasil/abrigos/{c.a}", headers=como(c.ga)).json()["verificado_em"]
    marcar(c, c.ga, c.a, "agua", "urgente", 300)
    chegar(c, c.ga, c.a, gente(2))
    cid = convite_de_abrigo(c, ong_de(c), EMAIL_GESTOR)
    assert painel(c)["abrigos"] == [] and "Abrigo Origem" not in get(c, ong_de(c), "/ong/abrigos").text
    assert [(set(x), x["id"], x["tipo"], x["ong_nome"]) for x in convites_do_gestor(c, c.ga)] == [
        (CAMPOS_CONVITE_DO_GESTOR, cid, "abrigo", ONG_NOME)]
    assert aceitar(c, c.ga, cid, abrigos=[c.a]).status_code == 200  # sem código
    linhas = abrigos_da_ong(c)
    assert list(linhas) == [c.a]
    assert (linhas[c.a]["gestor"], linhas[c.a]["verificado"], linhas[c.a]["presentes"]) == (
        "Gestora de Abrigo de Teste", True, 2)
    meu = c.cli.get(f"/brasil/abrigos/{c.a}", headers=como(c.ga)).json()
    assert meu["verificado_em"] == verificado_em
    assert consultar(c, "SELECT COUNT(*) FROM abrigo_verificacoes WHERE abrigo_id=?", c.a) == [(1,)]
    assert estoque(c, c.ga, c.a)["Água"] == ("urgente", 300)


def test_abrigo_que_ja_esta_em_outra_ong_nao_entra_e_o_aceite_inteiro_e_desfeito(cena):
    c = cena
    outra = outra_ong(c)
    primeiro = convite_de_abrigo(c, outra, EMAIL_GESTOR)
    assert aceitar(c, c.ga, primeiro, abrigos=[c.a]).status_code == 200
    livre = novo_abrigo(c.cli, c.ga, "poa", "Abrigo Livre Fictício")
    segundo = convite_de_abrigo(c, ong_de(c), EMAIL_GESTOR)
    assert aceitar(c, c.ga, segundo, abrigos=[livre, c.a]).status_code == 409
    assert painel(c)["abrigos"] == [] and list(abrigos_da_ong(c, outra)) == [c.a]
    assert convites_da_ong(c)[segundo]["estado"] == "pendente"
    assert aceitar(c, c.ga, segundo, abrigos=[livre]).status_code == 200


def test_gestor_nao_traz_abrigo_de_outro_gestor_e_a_resposta_e_a_de_abrigo_que_nao_existe(cena):
    c = cena
    cid = convite_de_abrigo(c, ong_de(c), EMAIL_GESTOR)
    alheio, inexistente = aceitar(c, c.ga, cid, abrigos=[c.b]), aceitar(c, c.ga, cid, abrigos=[999999])
    assert (alheio.status_code, alheio.json()) == (404, inexistente.json()) and inexistente.status_code == 404
    assert painel(c)["abrigos"] == [] and aceitar(c, c.ga, cid, abrigos=[]).status_code == 422


def test_centro_nunca_entra_numa_ong(cena):
    c = cena
    centro = novo_centro(c, c.reg)
    executar(c, "UPDATE abrigos SET gestor_id=? WHERE id=?", c.ga, centro)  # a pior linha possível: do gestor que aceita
    cid = convite_de_abrigo(c, ong_de(c), EMAIL_GESTOR)
    assert aceitar(c, c.ga, cid, abrigos=[centro]).status_code == 404
    assert painel(c)["abrigos"] == []


def test_convite_de_abrigo_so_vale_para_o_e_mail_convidado_e_so_uma_vez(cena):
    c = cena
    cid = convite_de_abrigo(c, ong_de(c), EMAIL_GESTOR)
    assert aceitar(c, c.gb, cid, abrigos=[c.b]).status_code == 404
    assert aceitar(c, c.ga, cid, abrigos=[c.a]).status_code == 200
    outro = novo_abrigo(c.cli, c.ga, "poa", "Outro Abrigo Fictício")
    assert aceitar(c, c.ga, cid, abrigos=[outro]).status_code == 409
    assert list(abrigos_da_ong(c)) == [c.a]


# ── 7. trocar o gestor ─────────────────────────────────────────────────
def test_ong_troca_o_gestor_do_abrigo_que_criou_sem_o_aceite_dele_e_a_verificacao_cai(cena):
    c = cena
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR)
    verificado_pelo_regional(c, aid)
    assert abrigos_da_ong(c)[aid]["verificado"] is True
    passar_a(c, aid, c.gb, EMAIL_GESTOR2)
    assert c.cli.get(f"/brasil/abrigos/{aid}", headers=como(c.ga)).status_code == 404
    assert aid not in ids_do_gestor(c, c.ga)
    novo = c.cli.get(f"/brasil/abrigos/{aid}", headers=como(c.gb)).json()
    assert (novo["verificado"], novo["verificado_em"]) == (False, None)
    assert abrigos_da_ong(c)[aid]["gestor"] == "Gestor de Abrigo de Teste 2"
    assert consultar(c, "SELECT COUNT(*) FROM abrigo_verificacoes WHERE abrigo_id=?", aid) == [(1,)]  # o histórico fica


def test_depois_da_troca_a_busca_em_outros_abrigos_fecha_para_o_novo_gestor_e_para_o_antigo(cena):
    c = cena
    chegar(c, c.gb, c.b, [{"nome": "Alvo Procurada Fictícia", "nome_mae": "Mãe Fictícia"}])
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR)
    verificado_pelo_regional(c, aid)

    def buscar(quem):
        return c.cli.post(f"/brasil/abrigos/{aid}/busca", json={"nome": "Alvo Procurada"}, headers=como(quem))
    antes = buscar(c.ga).json()
    assert antes["escopo"] == "todos" and [x["nome"] for x in antes["resultados"]] == ["Alvo Procurada Fictícia"]
    novo = conta_nova(c, EMAIL_NOVO)
    passar_a(c, aid, novo, EMAIL_NOVO)
    depois = buscar(novo)
    assert (depois.status_code, depois.json()["escopo"], depois.json()["resultados"]) == (200, "este_abrigo", [])
    assert buscar(c.ga).status_code == 404


def test_troca_de_gestor_mantem_estoque_pedidos_e_pessoas(cena):
    c = cena
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR)
    marcar(c, c.ga, aid, "agua", "urgente", 300)
    chegar(c, c.ga, aid, gente(2))
    passar_a(c, aid, c.gb, EMAIL_GESTOR2)
    assert estoque(c, c.gb, aid)["Água"] == ("urgente", 300)
    assert fila(c, c.gb, aid, "agua") == [("aberto", 300)]
    assert c.cli.get(f"/brasil/abrigos/{aid}/lotacao", headers=como(c.gb)).json()["presentes"] == 2


def test_troca_de_gestor_mantem_a_aprovacao_do_abrigo_sensivel(cena):
    c = cena
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR, sensivel=True)
    admin = c.ids["admin"]
    assert c.cli.post(f"/brasil/admin/sensiveis/{c.reg}/{aid}/aprovar", headers=como(admin)).status_code == 200
    passar_a(c, aid, c.gb, EMAIL_GESTOR2)
    aprovados = c.cli.get("/brasil/admin/sensiveis", headers=como(admin)).json()["aprovados"]
    assert [(p["regional"]["id"], p["abrigo"]["id"]) for p in aprovados] == [(c.reg, aid)]


def test_abrigo_sem_gestor_nao_pode_ser_verificado_pelo_regional_409(cena):
    c = cena
    aid = novo_da_ong(c)
    r = c.cli.post(f"/brasil/regional/abrigos/{aid}/verificar", headers=como(c.reg))
    assert r.status_code == 409
    assert abrigos_da_ong(c)[aid]["verificado"] is False
    assert consultar(c, "SELECT COUNT(*) FROM abrigo_verificacoes WHERE abrigo_id=?", aid) == [(0,)]
    passar_a(c, aid, c.ga, EMAIL_GESTOR)
    verificado_pelo_regional(c, aid)  # com gestor, verifica


def test_abrigo_que_entrou_na_ong_so_troca_de_gestor_depois_que_o_gestor_sai(cena):
    c = cena
    assert aceitar(c, c.ga, convite_de_abrigo(c, ong_de(c), EMAIL_GESTOR), abrigos=[c.a]).status_code == 200
    assert convidar(c, ong_de(c), "gestor", EMAIL_GESTOR2, c.a).status_code == 409
    assert [x for x in convites_da_ong(c).values() if x["abrigo_id"] == c.a] == []
    assert deixar_gestao(c, c.ga, c.a).status_code == 200
    passar_a(c, c.a, c.gb, EMAIL_GESTOR2)
    assert c.a in ids_do_gestor(c, c.gb)


# ── 8. deixar a gestão e ficar sem gestor ──────────────────────────────
def test_gestor_que_deixa_a_gestao_perde_o_acesso_e_o_abrigo_fica_sem_gestor_com_estoque_pedidos_e_pessoas(cena):
    c = cena
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR)
    marcar(c, c.ga, aid, "agua", "urgente", 300)
    chegar(c, c.ga, aid, gente(2))
    assert deixar_gestao(c, c.ga, aid).status_code == 200
    assert c.cli.get(f"/brasil/abrigos/{aid}", headers=como(c.ga)).status_code == 404 and aid not in ids_do_gestor(c, c.ga)
    linha = abrigos_da_ong(c)[aid]
    assert (linha["gestor"], linha["sem_gestor"], linha["presentes"]) == (None, True, 2)
    passar_a(c, aid, c.gb, EMAIL_GESTOR2)  # quem aceitar depois encontra tudo
    assert estoque(c, c.gb, aid)["Água"] == ("urgente", 300) and fila(c, c.gb, aid, "agua") == [("aberto", 300)]


def test_depois_de_deixar_a_gestao_quem_aceita_recebe_o_abrigo_nao_verificado(cena):
    c = cena
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR)
    verificado_pelo_regional(c, aid)
    deixar_gestao(c, c.ga, aid)
    passar_a(c, aid, c.gb, EMAIL_GESTOR2)
    assert c.cli.get(f"/brasil/abrigos/{aid}", headers=como(c.gb)).json()["verificado"] is False


@pytest.mark.parametrize("acao", ["deixar-gestao", "sair-da-ong"])
def test_gestor_de_abrigo_sem_ong_recebe_409_e_o_de_outro_gestor_404(cena, acao):
    c = cena
    assert post(c, c.ga, f"/abrigos/{c.a}/{acao}").status_code == 409
    assert post(c, c.ga, f"/abrigos/{c.b}/{acao}").status_code == 404
    assert c.cli.get(f"/brasil/abrigos/{c.a}", headers=como(c.ga)).status_code == 200


# ── 9. tirar da ONG e desativar ────────────────────────────────────────
def test_ong_retira_o_abrigo_e_o_gestor_estoque_pedidos_verificacao_e_pessoas_ficam(cena):
    c = cena
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR)
    verificado_pelo_regional(c, aid)
    verificado_em = c.cli.get(f"/brasil/abrigos/{aid}", headers=como(c.ga)).json()["verificado_em"]
    marcar(c, c.ga, aid, "agua", "urgente", 300)
    chegar(c, c.ga, aid, gente(2))
    assert retirar(c, ong_de(c), aid).status_code == 200
    assert painel(c)["abrigos"] == [] and retirar(c, ong_de(c), aid).status_code == 404
    meu = c.cli.get(f"/brasil/abrigos/{aid}", headers=como(c.ga)).json()
    assert (meu["verificado"], meu["verificado_em"], meu["presentes"]) == (True, verificado_em, 2)
    assert estoque(c, c.ga, aid)["Água"] == ("urgente", 300) and fila(c, c.ga, aid, "agua") == [("aberto", 300)]
    assert get(c, c.ga, "/gestor/ong").json()["abrigos"] == []


def test_retirar_o_abrigo_cancela_os_convites_pendentes_dele(cena):
    c = cena
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR)
    cid, codigo = convite_de_gestor(c, ong_de(c), EMAIL_GESTOR2, aid)  # uma troca ainda pendente
    assert retirar(c, ong_de(c), aid).status_code == 200
    assert convites_da_ong(c)[cid]["estado"] == "cancelado" and convites_do_gestor(c, c.gb) == []
    assert aceitar(c, c.gb, cid, codigo=codigo).status_code == 409


def test_abrigo_sem_gestor_nao_sai_da_ong_409(cena):
    c = cena
    criado = novo_da_ong(c)
    assert retirar(c, ong_de(c), criado).status_code == 409
    assert aceitar(c, c.ga, convite_de_abrigo(c, ong_de(c), EMAIL_GESTOR), abrigos=[c.a]).status_code == 200
    deixar_gestao(c, c.ga, c.a)
    assert retirar(c, ong_de(c), c.a).status_code == 409
    assert set(abrigos_da_ong(c)) == {criado, c.a}


def test_gestor_que_trouxe_o_abrigo_o_tira_da_ong_e_quem_so_o_gere_nao_pode(cena):
    c = cena
    assert aceitar(c, c.ga, convite_de_abrigo(c, ong_de(c), EMAIL_GESTOR), abrigos=[c.a]).status_code == 200
    assert sair_da_ong(c, c.ga, c.a).status_code == 200 and painel(c)["abrigos"] == []
    criado = abrigo_com_gestor(c, c.gb, EMAIL_GESTOR2)
    assert sair_da_ong(c, c.gb, criado).status_code == 403
    assert list(abrigos_da_ong(c)) == [criado]


def test_ong_desativa_abrigo_sem_gestor(cena):
    c = cena
    aid = novo_da_ong(c)
    assert desativar(c, ong_de(c), aid).status_code == 200
    assert abrigos_da_ong(c)[aid]["ativo"] is False


def test_ong_nao_desativa_abrigo_com_gestor_409_e_nada_muda(cena):
    c = cena
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR)
    assert desativar(c, ong_de(c), aid).status_code == 409
    assert abrigos_da_ong(c)[aid]["ativo"] is True


# ── 10. o registro ─────────────────────────────────────────────────────
def test_registro_guarda_criou_gestor_entrou_gestor_saiu_entrou_e_saiu_com_quem_fez(cena):
    c = cena
    ong = ong_de(c)
    aid = novo_da_ong(c)
    passar_a(c, aid, c.ga, EMAIL_GESTOR)
    deixar_gestao(c, c.ga, aid)
    passar_a(c, aid, c.gb, EMAIL_GESTOR2)
    retirar(c, ong, aid)
    aceitar(c, c.ga, convite_de_abrigo(c, ong, EMAIL_GESTOR), abrigos=[c.a])
    sair_da_ong(c, c.ga, c.a)
    assert registro(c) == [("criou", ong), ("gestor_entrou", c.ga), ("gestor_saiu", c.ga), ("gestor_entrou", c.gb),
                           ("saiu", ong), ("entrou", c.ga), ("saiu", c.ga)]


def test_troca_de_gestor_registra_a_saida_do_antigo_e_a_entrada_do_novo(cena):
    c = cena
    aid = abrigo_com_gestor(c, c.ga, EMAIL_GESTOR)
    passar_a(c, aid, c.gb, EMAIL_GESTOR2)
    depois = registro(c)[2:]
    assert sorted(acao for acao, _ in depois) == ["gestor_entrou", "gestor_saiu"]
    assert ("gestor_entrou", c.gb) in depois
