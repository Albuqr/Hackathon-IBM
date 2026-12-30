"""Banco da demo publicada (contas_demo.py): contas de teste com senha própria, dados fictícios da semente, crises
de verdade das fontes e duas campanhas. Recusa rodar em banco com gente de verdade. Nenhum teste usa a rede:
as fontes são fictícias, como em `ingestao.executar`."""
import importlib
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from middleware.brasil import db
from middleware.brasil.config import carregar
from middleware.brasil.semear_teste import ABRIGOS_TESTE, ONG_ABRIGOS_TESTE
from token_api import identidade  # o mesmo assinador do frontend

PESSOAS = sum(len(c) for a in ABRIGOS_TESTE + ONG_ABRIGOS_TESTE for c in a["chegadas"])  # as da semente, com quem já saiu
SENHA = "Zq7-demo-Kx9"  # 12 caracteres: o mínimo aceito
CONTAS = {  # e-mail -> papel
    "voluntario@teste.brasil": "volunteer", "ong@teste.brasil": "org", "ong2@teste.brasil": "org",
    "admin@teste.brasil": "admin",
    "gestor@teste.brasil": "gestor_abrigo", "gestor2@teste.brasil": "gestor_abrigo",
    "regional@teste.brasil": "gestor_regional", "regional2@teste.brasil": "gestor_regional",
    "regional.pendente@teste.brasil": "gestor_regional",
}
CONTAGENS = {  # um SELECT literal por tabela: nenhum SQL montado com texto
    "contas": "SELECT COUNT(*) FROM users",
    "abrigos": "SELECT COUNT(*) FROM abrigos",
    "pessoas": "SELECT COUNT(*) FROM abrigados",
    "estoque": "SELECT COUNT(*) FROM abrigo_estoque",
    "centros": "SELECT COUNT(*) FROM centros",
    "pedidos": "SELECT COUNT(*) FROM pedidos",
    "crises": "SELECT COUNT(*) FROM crises",
    "campanhas": "SELECT COUNT(*) FROM campaigns",
    "convites": "SELECT COUNT(*) FROM campaign_volunteers",
}

POA, PELOTAS, CAXIAS = (-30.03, -51.22, 4314902), (-31.77, -52.34, 4314407), (-29.17, -51.18, 4305108)
SAO_PAULO, ALTAMIRA = (-23.55, -46.63, 3550308), (-3.2, -52.2, 1500602)


def evento(id, severidade, local, **extra):
    lat, lon, municipio = local
    visto = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    return {"id": id, "title": f"Evento simulado {id}", "lat": lat, "lon": lon, "severity": severidade,
            "crisis_type": "hydrological", "municipio_ibge": municipio, "visto_em": visto, **extra}


def fontes_ficticias():
    """Cinco crises ativas e uma que já expirou. As do RS: poa (4), pelotas (3), caxias (2); a expirada é a mais grave."""
    antes = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    cemaden = [evento("demo-poa", 4, POA), evento("demo-pelotas", 3, PELOTAS), evento("demo-caxias", 2, CAXIAS),
               evento("demo-sp", 5, SAO_PAULO), evento("demo-antiga", 5, POA, expira_em=antes)]
    inpe = [evento("demo-altamira", 5, ALTAMIRA, crisis_type="wildfire")]
    return {"cemaden": lambda: cemaden, "inpe": lambda: inpe}


def digitar(mp, *respostas):
    fila = iter(respostas)
    mp.setattr("getpass.getpass", lambda pergunta: next(fila))


@pytest.fixture
def demo(ambiente, monkeypatch):
    """Servidor publicado: sem o login de teste, com a coleta automática no ambiente, banco novo e a senha digitada."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    monkeypatch.delenv("CRISIS_MODO_DEV")
    monkeypatch.delenv("BRASIL_DEV_LOGIN")
    digitar(monkeypatch, SENHA, SENHA)
    monkeypatch.setenv("BRASIL_IDENTIDADE_KEY", "i" * 40)  # fora do modo de desenvolvimento a identidade só se assina com a chave
    import middleware.brasil.rotas as rotas
    importlib.reload(rotas)
    app = FastAPI()
    app.include_router(rotas.router)
    return SimpleNamespace(rotas=rotas, cli=TestClient(app), cfg=carregar(), banco=ambiente / "brasil.db")


def modulo():
    import middleware.brasil.contas_demo as m
    return importlib.reload(m)


def preparar(d, senha=SENHA, fontes=None):
    return modulo().preparar(d.cfg, senha, fontes_ficticias() if fontes is None else fontes)


def consultar(d, sql, *args):
    conn = db.conectar(d.cfg)
    try:
        return [tuple(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


def id_de(d, email) -> int:
    return consultar(d, "SELECT id FROM users WHERE email=?", email)[0][0]


def contagens(d) -> dict:
    return {nome: consultar(d, sql)[0][0] for nome, sql in CONTAGENS.items()}


def entrar(d, email, senha=SENHA):
    return d.cli.post("/brasil/login", json={"email": email, "senha": senha})


def como(d, email):
    return identidade(entrar(d, email).json()["id"])


def foto(caminho):
    """Todo o conteúdo do banco, em texto; None se o arquivo nem existe."""
    if not caminho.exists():
        return None
    conn = sqlite3.connect(caminho)
    try:
        return "\n".join(conn.iterdump())
    finally:
        conn.close()


# ── recusas: sem gravar nada e dizendo o motivo ───────────────────────
def conta_de_verdade(d):
    conn = db.conectar(d.cfg)
    conn.execute("INSERT INTO users (email, password_hash, role, name, lat, lon) VALUES (?,?,?,?,?,?)",
                 ("maria@exemplo.org", "-", "gestor_abrigo", "Maria Fictícia", 0, 0))
    conn.commit()
    conn.close()


RECUSAS = [
    ("sem_banco", lambda mp, d: mp.delenv("BRASIL_DB_PATH"), "BRASIL_DB_PATH"),
    ("senha_com_11_caracteres", lambda mp, d: digitar(mp, SENHA[:-1]), "12 caracteres"),
    ("senhas_diferentes", lambda mp, d: digitar(mp, SENHA, SENHA + "x"), "não são iguais"),
    ("banco_com_conta_de_verdade", lambda mp, d: conta_de_verdade(d), None),
]


@pytest.mark.parametrize("estraga,motivo", [(r[1], r[2]) for r in RECUSAS], ids=[r[0] for r in RECUSAS])
def test_demo_recusa_sem_gravar_nada_e_diz_o_motivo(demo, monkeypatch, estraga, motivo):
    estraga(monkeypatch, demo)
    antes = foto(demo.banco)

    with pytest.raises(SystemExit) as saida:
        modulo().main()

    assert isinstance(saida.value.code, str) and saida.value.code.strip()  # o motivo, não só um código de saída
    assert motivo is None or motivo in saida.value.code
    assert SENHA[:-1] not in saida.value.code  # nem a recusa mostra a senha
    assert foto(demo.banco) == antes


# ── o que a demo entrega ──────────────────────────────────────────────
def test_cada_conta_de_teste_entra_com_a_senha_da_demo_e_tem_o_seu_papel(demo):
    preparar(demo)

    assert {u["email"] for u in demo.rotas.USUARIOS_TESTE.values()} == set(CONTAS)  # conta nova na lista pede o papel aqui
    respostas = {e: entrar(demo, e) for e in CONTAS}
    assert {e: (r.status_code, r.json().get("role")) for e, r in respostas.items()} == {e: (200, p) for e, p in CONTAS.items()}


def test_login_de_teste_continua_404_e_a_demo_nao_o_liga(demo):
    preparar(demo)

    assert demo.cli.post("/brasil/dev/usuario/gestor").status_code == 404
    assert carregar().dev_login is False


def test_gestor_ve_o_abrigo_com_pessoas_estoque_e_sem_verificacao(demo):
    preparar(demo)
    g = como(demo, "gestor@teste.brasil")

    abrigo = next(a for a in demo.cli.get("/brasil/abrigos", headers=g).json() if a["nome"] == "Ginásio da Escola Estadual Fictícia")
    estoque = {x["nome"]: x["status"] for x in demo.cli.get(f"/brasil/abrigos/{abrigo['id']}/estoque", headers=g).json()}

    assert abrigo["presentes"] == 30 and abrigo["capacidade"] == 80 and abrigo["verificado"] is False
    assert estoque["Água"] == "urgente" and estoque["Colchões"] == "sobrando"
    assert consultar(demo, "SELECT COUNT(*) FROM abrigados") == [(PESSOAS,)]


def test_regional_ve_os_abrigos_o_centro_e_os_pedidos(demo):
    preparar(demo)
    r = como(demo, "regional@teste.brasil")

    painel = {a["nome"] for a in demo.cli.get("/brasil/regional/painel", headers=r).json()["abrigos"]}
    centros = demo.cli.get("/brasil/centros", headers=r).json()
    pedidos = demo.cli.get("/brasil/regional/pedidos", headers=r).json()

    assert painel >= {"Ginásio da Escola Estadual Fictícia", "Escola Fictícia de Eldorado do Sul",
                      "Ginásio Municipal de Teste", "Casa de Acolhimento de Teste"}
    assert len(centros) == 1
    assert len(pedidos) >= 1


def test_nenhuma_crise_ficticia_entra_no_mapa_so_as_das_fontes(demo):
    preparar(demo)

    ids = {i for (i,) in consultar(demo, "SELECT id FROM crises")}

    assert ids == {"demo-poa", "demo-pelotas", "demo-caxias", "demo-sp", "demo-antiga", "demo-altamira"}
    assert consultar(demo, "SELECT COUNT(*) FROM crises WHERE id LIKE 'teste-%'") == [(0,)]


def campanhas_da_ong(d):
    return consultar(d, "SELECT c.crisis_id, c.status FROM campaigns c JOIN users u ON u.id=c.org_id "
                        "WHERE u.email='ong@teste.brasil' ORDER BY c.id")


def test_duas_campanhas_da_ong_apontam_as_crises_ativas_mais_graves_comecando_pelo_rs(demo):
    preparar(demo)

    campanhas = campanhas_da_ong(demo)
    convidados = consultar(demo, "SELECT u.email, cv.status FROM campaign_volunteers cv "
                                 "JOIN users u ON u.id=cv.volunteer_id")

    # RS primeiro (poa 4 e pelotas 3), apesar do SP e de Altamira com 5; a expirada (5) não conta
    assert {c for c, _ in campanhas} == {"demo-poa", "demo-pelotas"} and len(campanhas) == 2
    assert {s for _, s in campanhas} == {"active"}
    assert convidados == [("voluntario@teste.brasil", "selected")] * 2  # a voluntária de teste, convidada nas duas


def test_rodar_de_novo_mantem_as_contagens_e_a_senha_nova_vale_no_lugar_da_antiga(demo):
    preparar(demo)
    primeira = contagens(demo)

    preparar(demo, senha="Outra-senha-77")

    assert contagens(demo) == primeira
    assert entrar(demo, "gestor@teste.brasil", SENHA).status_code == 401
    assert entrar(demo, "gestor@teste.brasil", "Outra-senha-77").status_code == 200


def test_rodar_de_novo_nunca_apaga_campanha_de_outro_dono(demo):
    preparar(demo)
    admin, gestor = id_de(demo, "admin@teste.brasil"), id_de(demo, "gestor@teste.brasil")
    conn = db.conectar(demo.cfg)
    cid = conn.execute("INSERT INTO campaigns (org_id, title, crisis_id, status) VALUES (?,?,?,?)",
                       (admin, "Campanha do admin de teste", "demo-poa", "active")).lastrowid
    conn.execute("INSERT INTO campaign_volunteers (campaign_id, volunteer_id, status) VALUES (?,?,?)", (cid, gestor, "selected"))
    conn.commit()
    conn.close()

    preparar(demo)

    assert consultar(demo, "SELECT title FROM campaigns WHERE id=?", cid) == [("Campanha do admin de teste",)]
    assert consultar(demo, "SELECT volunteer_id FROM campaign_volunteers WHERE campaign_id=?", cid) == [(gestor,)]
    assert len(campanhas_da_ong(demo)) == 2  # as da ONG foram refeitas, não somadas


def test_fonte_que_falha_e_dita_e_o_resto_e_criado(demo):
    def fora_do_ar():
        raise RuntimeError("fonte fora do ar")
    fontes = {**fontes_ficticias(), "inpe": fora_do_ar}

    resultado = preparar(demo, fontes=fontes)

    assert "inpe" in str(resultado)
    assert {i for (i,) in consultar(demo, "SELECT id FROM crises")} >= {"demo-poa", "demo-sp"}  # as do CEMADEN entraram
    assert contagens(demo)["contas"] >= len(CONTAS) and contagens(demo)["pessoas"] == PESSOAS and contagens(demo)["centros"] == 1
    assert {c for c, _ in campanhas_da_ong(demo)} == {"demo-poa", "demo-pelotas"}


def test_sem_nenhuma_crise_ativa_nao_ha_campanha_e_o_resto_e_criado(demo):
    resultado = preparar(demo, fontes={"cemaden": lambda: []})

    assert resultado is not None
    assert contagens(demo)["campanhas"] == 0 and contagens(demo)["convites"] == 0
    assert contagens(demo)["pessoas"] == PESSOAS and entrar(demo, "gestor@teste.brasil").status_code == 200


def test_senha_nunca_aparece_na_saida_nem_nos_logs_e_a_saida_lista_emails_e_so_contagens(demo, monkeypatch, capsys, caplog):
    def fora_do_ar():
        raise RuntimeError("fonte fora do ar")
    m = modulo()
    original = m.preparar
    monkeypatch.setattr(m, "preparar", lambda cfg, senha, fontes=None: original(cfg, senha, {**fontes_ficticias(), "inpe": fora_do_ar}))
    caplog.set_level(logging.DEBUG)

    m.main()

    saida = capsys.readouterr()
    texto = saida.out + saida.err + caplog.text
    nomes = [n for (n,) in consultar(demo, "SELECT nome FROM abrigados") + consultar(demo, "SELECT nome_mae FROM abrigados")]
    assert SENHA not in texto
    assert all(email in saida.out for email in CONTAS)
    assert "inpe" in saida.out  # diz qual fonte falhou
    assert not any(nome in texto for nome in nomes)


def test_o_comando_nao_liga_outra_coleta_automatica(demo, monkeypatch):
    monkeypatch.setenv("BRASIL_INGESTAO_AUTO_MIN", "30")  # como no docker-compose.yml
    m = modulo()
    vistos = []
    monkeypatch.setattr(m, "preparar", lambda cfg, senha: vistos.append(cfg.ingestao_auto_min) or
                        {"contas": 0, "abrigos": 0, "pessoas": 0, "crises": 0, "campanhas": 0, "fontes_com_falha": []})

    m.main()

    assert vistos == [0] and importlib.reload(demo.rotas)._PARAR_AUTO is None
