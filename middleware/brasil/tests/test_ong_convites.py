"""ONG e seus abrigos, parte A (ADR 0018): convites, aceite, saída do gestor e da ONG, pela API /brasil."""
import re
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from middleware.brasil import db, ong
from middleware.brasil.merge_brasil import _sql
from token_api import identidade

POA = {"lat": -30.0346, "lon": -51.2177}
FORMATO_CODIGO = re.compile(r"^[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}$")
EMAIL_GESTOR = "gestor@teste.brasil"
PASTA = Path(__file__).resolve().parents[1]


def como(uid) -> dict:
    return identidade(uid)


def novo(**kw) -> dict:
    return {"nome": "Abrigo da ONG Fictício", "endereco": "Rua de Teste, 100", **POA, "capacidade": 80,
            "tipo": "temporario", "ativo": True, "sensivel": False, **kw}


class Mundo:
    def __init__(self, cli, rotas):
        self.cli, self.rotas = cli, rotas
        self.ids = {p: cli.post(f"/brasil/dev/usuario/{p}").json()["id"]
                    for p in ("ong", "gestor", "gestor2", "voluntario", "admin", "regional")}
        self.ids["ong2"] = self.criar_ong2()

    def criar_ong2(self):
        conn = self.sql()
        cur = conn.execute("INSERT INTO users (email, password_hash, role, name, org_name) VALUES (?,?,?,?,?)",
                           ("ong2@teste.brasil", "x", "org", "ONG 2 de Teste", "ONG Dois Solidária"))
        conn.commit()
        conn.close()
        return cur.lastrowid

    def sql(self):
        return db.conectar(self.rotas.CFG)

    def h(self, perfil):
        return como(self.ids[perfil])

    def req(self, metodo, caminho, perfil, **kw):
        return self.cli.request(metodo, f"/brasil{caminho}", headers=self.h(perfil), **kw)

    def abrigo_da_ong(self, perfil="ong", **kw) -> int:
        r = self.req("POST", "/ong/abrigos", perfil, json=novo(**kw))
        assert r.status_code == 200, r.text
        return r.json()["id"]

    def convidar(self, abrigo_id, email=EMAIL_GESTOR, perfil="ong", tipo="gestao"):
        corpo = {"tipo": tipo, "email": email}
        if tipo == "gestao":
            corpo["abrigo_id"] = abrigo_id
        return self.req("POST", "/ong/convites", perfil, json=corpo)

    def com_gestor(self, perfil="gestor") -> tuple[int, str]:
        """Abrigo criado pela ONG e já aceito pelo gestor `perfil`."""
        a = self.abrigo_da_ong()
        c = self.convidar(a, email=f"{perfil}@teste.brasil").json()
        r = self.req("POST", "/convites-gestao/aceitar", perfil, json={"codigo": c["codigo"]})
        assert r.status_code == 200, r.text
        return a, c["codigo"]

    def linha(self, sql, *args):
        conn = self.sql()
        try:
            r = conn.execute(sql, args).fetchone()
            return dict(r) if r else None
        finally:
            conn.close()

    def presentes(self, abrigo_id, n):
        conn = self.sql()
        for i in range(n):
            conn.execute("INSERT INTO abrigados (abrigo_id, nome, nome_mae, nome_busca, entrada_em) VALUES (?,?,?,?,?)",
                         (abrigo_id, f"Pessoa Fictícia {i}", "Mãe Fictícia", f"pessoa ficticia {i}", "2026-12-01"))
        conn.commit()
        conn.close()

    def verificar(self, abrigo_id):
        conn = self.sql()
        conn.execute("UPDATE abrigos SET verificado=1, verificado_em='2026-12-10' WHERE id=?", (abrigo_id,))
        conn.execute("INSERT INTO abrigo_verificacoes (abrigo_id, regional_id, verificado_em) VALUES (?,?,'2026-12-10')",
                     (abrigo_id, self.ids["regional"]))
        conn.commit()
        conn.close()

    def abrigo(self, abrigo_id):
        return self.linha("SELECT * FROM abrigos WHERE id=?", abrigo_id)

    def convite(self, cid):
        return self.linha("SELECT * FROM ong_convites WHERE id=?", cid)


@pytest.fixture
def m(api):
    cli, rotas = api
    return Mundo(cli, rotas)


@pytest.fixture
def relogio(monkeypatch):
    estado = {"t": datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)}
    monkeypatch.setattr(ong, "agora", lambda: estado["t"])
    return estado


# ---------- acesso (critérios 3 e 5) ----------

def papeis_da_rota(route) -> list[tuple]:
    achados = []

    def desce(dep):
        for d in dep.dependencies:
            p = getattr(d.call, "papeis", None)
            if p is not None:
                achados.append(tuple(p))
            desce(d)
    desce(route.dependant)
    return achados


def achatar(router, prefixo=""):
    """Todas as APIRoute do router, também as dos routers incluídos, com o caminho final (o FastAPI novo guarda as
    inclusões como `_IncludedRouter`, com o prefixo no contexto)."""
    from fastapi.routing import APIRoute
    for x in router.routes:
        if isinstance(x, APIRoute):
            yield prefixo, x
        elif hasattr(x, "original_router"):
            yield from achatar(x.original_router, prefixo + (x.include_context.prefix or ""))


def rotas_da_api(rotas):
    for prefixo, route in achatar(rotas.router):
        for metodo in sorted(route.methods - {"HEAD", "OPTIONS"}):
            yield metodo, prefixo, route


def preencher(caminho: str, valor) -> str:
    return re.sub(r"\{[^}]+\}", str(valor), caminho)


def test_toda_rota_da_ong_pede_o_papel_org(m):
    """3: lista gerada do router; 401 sem identidade, 403 para os outros papéis, org passa."""
    rotas_org = [(mt, pre + r.path) for mt, pre, r in rotas_da_api(m.rotas) if ("org",) in papeis_da_rota(r) and (pre + r.path).startswith("/brasil/ong/")]
    caminhos = set(rotas_org)
    esperadas = {("POST", "/brasil/ong/abrigos"), ("POST", "/brasil/ong/convites"), ("GET", "/brasil/ong/convites"),
                 ("POST", "/brasil/ong/convites/{convite_id}/cancelar"), ("GET", "/brasil/ong/abrigos/municipio"),
                 ("POST", "/brasil/ong/abrigos/{abrigo_id}/gestor/remover")}
    assert esperadas <= caminhos
    for mt, caminho in rotas_org:
        url = preencher(caminho, 99999)
        assert m.cli.request(mt, url, json={} if mt != "GET" else None).status_code == 401, (mt, caminho)
        for perfil in ("voluntario", "gestor", "regional", "admin"):
            assert m.cli.request(mt, url, headers=m.h(perfil), json={} if mt != "GET" else None).status_code == 403, (mt, caminho, perfil)
        assert m.cli.request(mt, url, headers=m.h("ong"), json={} if mt != "GET" else None).status_code not in (401, 403), (mt, caminho)


# rotas sem a marca de papel, com o motivo (qualquer outra rota sem marca falha o teste)
ABERTAS = {
    ("GET", "/brasil/saude"): "saúde da API",
    ("GET", "/brasil/malha"): "malha IBGE pública",
    ("POST", "/brasil/login"): "login",
    ("POST", "/brasil/cadastro"): "cadastro aberto",
    ("POST", "/brasil/cadastro/regional"): "cadastro aberto",
    ("POST", "/brasil/dev/usuario/{perfil}"): "login de teste",
    ("GET", "/brasil/voluntario/{uid}/campanhas"): "identidade própria: só o próprio usuário ou o admin (Acesso.proprio)",
    ("POST", "/brasil/eventos"): "ingestão pelo segredo da API, sem usuário",
    ("POST", "/brasil/dev/abrigos/{abrigo_id}/verificar"): "confere o papel dentro da função e responde 404 (ADR 0005)",
}


def test_org_recebe_403_em_toda_rota_de_gestor_gerada_do_router(m):
    """5: a lista vem do router; rota nova de gestor, ou sem papel, não escapa."""
    a = m.abrigo_da_ong()  # sem gestor: gestor_id é a própria ONG
    assert m.abrigo(a)["gestor_id"] == m.ids["ong"]
    de_gestor, sem_marca = [], []
    for mt, pre, route in rotas_da_api(m.rotas):
        marcas = papeis_da_rota(route)
        if any("gestor_abrigo" in p and "org" not in p for p in marcas):  # rota aberta também à ONG é de outro assunto
            de_gestor.append((mt, pre + route.path))
        elif not marcas:
            sem_marca.append((mt, pre + route.path))
    assert len(de_gestor) > 15
    novas = {("POST", "/brasil/convites-gestao/consultar"), ("POST", "/brasil/convites-gestao/aceitar"),
             ("POST", "/brasil/convites-gestao/recusar"), ("POST", "/brasil/abrigos/{abrigo_id}/gestor/sair"),
             ("POST", "/brasil/abrigos/{abrigo_id}/ong/sair"), ("PUT", "/brasil/abrigos/{abrigo_id}")}
    assert novas <= set(de_gestor)
    for mt, caminho in de_gestor:
        r = m.cli.request(mt, preencher(caminho, a), headers=m.h("ong"), json={} if mt != "GET" else None)
        assert r.status_code == 403, (mt, caminho, r.status_code)
    # rota sem papel só se estiver na lista curta e justificada de abertas ou com identidade própria
    inesperadas = [x for x in sem_marca if x not in ABERTAS and not x[1].startswith(("/brasil/usuarios", "/brasil/crises", "/brasil/noticias"))]
    assert not inesperadas, f"rota sem papel e fora da lista de abertas: {inesperadas}"
    # a única de gestor sem marca confere o papel por dentro e esconde com 404
    gestor_dev = m.cli.post(preencher("/brasil/dev/abrigos/{id}/verificar", a), headers=m.h("ong"))
    assert gestor_dev.status_code == 404


# ---------- criar abrigo (6) ----------

def test_ong_cria_abrigo_sem_gestor_e_funcional(m):
    conn = m.sql()
    conn.execute("INSERT INTO crises (id, title, country, lat, lon, severity, uf) VALUES ('c1','Chuva fictícia','Brasil',-30.03,-51.22,3,'RS')")
    conn.commit()
    conn.close()
    r = m.req("POST", "/ong/abrigos", "ong", json=novo(crises=["c1"]))
    assert r.status_code == 200
    a = r.json()
    assert a["sem_gestor"] is True and a["verificado"] is False and a["relacao"] == "criado"
    assert (a["municipio"], a["uf"]) == ("Porto Alegre", "RS")
    assert m.abrigo(a["id"])["gestor_id"] == m.ids["ong"]
    assert m.linha("SELECT relacao, ong_id, encerrado_em FROM ong_abrigos WHERE abrigo_id=?", a["id"]) == {
        "relacao": "criado", "ong_id": m.ids["ong"], "encerrado_em": None}
    assert m.linha("SELECT crisis_id FROM abrigo_crises WHERE abrigo_id=?", a["id"]) == {"crisis_id": "c1"}
    assert m.req("GET", "/ong/abrigos/municipio?lat=-30.03&lon=-51.21", "ong").json()["municipio_ibge"] == 4314902


def test_criar_abrigo_fora_do_brasil_422_e_nada_gravado(m):
    r = m.req("POST", "/ong/abrigos", "ong", json=novo(lat=48.85, lon=2.35))
    assert r.status_code == 422
    assert m.linha("SELECT COUNT(*) n FROM ong_abrigos")["n"] == 0


def test_centro_nunca_vira_linha_de_ong_abrigos(m):
    conn = m.sql()
    conn.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (?,?,?,?,?,?)",
                 (m.ids["regional"], "Centro Fictício", -30.0, -51.2, 10, "permanente"))
    conn.execute("INSERT INTO centros (abrigo_id) VALUES (last_insert_rowid())")
    cid = conn.execute("SELECT MAX(id) FROM abrigos").fetchone()[0]
    conn.commit()
    conn.close()
    assert m.convidar(cid).status_code == 404
    assert m.req("POST", f"/ong/abrigos/{cid}/gestor/remover", "ong").status_code == 404
    assert m.linha("SELECT COUNT(*) n FROM ong_abrigos")["n"] == 0


# ---------- escopo (4) ----------

def test_escopo_mesmo_404_para_qualquer_abrigo_fora(m):
    propria = m.abrigo_da_ong()
    sem_ong = m.cli.post("/brasil/abrigos", json=novo(), headers=m.h("gestor")).json()["id"]
    de_outra = m.abrigo_da_ong("ong2")
    saiu, _ = m.com_gestor("gestor2")
    m.linha("SELECT 1")
    conn = m.sql()
    conn.execute("UPDATE abrigos SET gestor_id=? WHERE id=?", (m.ids["gestor2"], propria))
    conn.close()
    respostas = set()
    for alvo in (sem_ong, de_outra, 99999):
        for r in (m.convidar(alvo), m.req("POST", f"/ong/abrigos/{alvo}/gestor/remover", "ong")):
            assert r.status_code == 404
            respostas.add(r.text)
    assert len(respostas) == 1
    assert saiu  # o abrigo trazido e o que saiu da ONG são cobertos em test_sair_da_ong


# ---------- convite (7 a 14) ----------

def test_convite_de_gestao_devolve_o_codigo_uma_vez_e_guarda_so_o_hash(m, caplog):
    a = m.abrigo_da_ong()
    with caplog.at_level("DEBUG"):
        r = m.convidar(a)
    assert r.status_code == 200
    c = r.json()
    assert FORMATO_CODIGO.match(c["codigo"]) and c["estado"] == "pendente" and c["tipo"] == "gestao" and c["abrigo_id"] == a
    bruto = c["codigo"].replace("-", "")
    conn = m.sql()
    todas = [str(v) for t in ("ong_convites", "ong_abrigos", "abrigos", "users") for row in conn.execute(_sql("SELECT * FROM {t}", t=t)) for v in tuple(row)]
    conn.close()
    assert not any(c["codigo"] in v or bruto in v for v in todas)
    assert m.convite(c["id"])["codigo_hash"] == ong.hash_codigo(c["codigo"]) == ong.hash_codigo(bruto.lower())
    assert c["codigo"] not in caplog.text and bruto not in caplog.text
    lista = m.req("GET", "/ong/convites", "ong")
    assert c["codigo"] not in lista.text and bruto not in lista.text and "codigo_hash" not in lista.text
    assert lista.json()[0].keys() == {"id", "tipo", "abrigo_id", "abrigo_nome", "email", "estado", "criado_em", "expira_em"}
    assert datetime.fromisoformat(c["expira_em"]) - datetime.fromisoformat(m.convite(c["id"])["criado_em"]) == timedelta(days=7)


def test_aceitar_com_email_e_codigo_certos_e_uso_unico(m):
    a = m.abrigo_da_ong()
    m.verificar(a)
    c = m.convidar(a).json()
    r = m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"].lower()})
    assert r.status_code == 200 and r.json()["id"] == a and r.json()["gestor_id"] == m.ids["gestor"]
    assert m.abrigo(a)["gestor_id"] == m.ids["gestor"]
    cv = m.convite(c["id"])
    assert cv["estado"] == "aceito" and cv["gestor_id"] == m.ids["gestor"] and cv["resolvido_em"]
    assert m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"]}).status_code == 404
    assert m.req("GET", f"/abrigos/{a}", "gestor").status_code == 200


def test_falhas_do_codigo_sao_todas_o_mesmo_404(m):
    a = m.abrigo_da_ong()
    c = m.convidar(a).json()
    c2 = m.convidar(m.abrigo_da_ong(), email=EMAIL_GESTOR).json()
    m.req("POST", f"/ong/convites/{c2['id']}/cancelar", "ong")
    de_outra_ong = m.convidar(m.abrigo_da_ong("ong2"), email="outro@teste.brasil", perfil="ong2").json()
    msgs = set()
    for perfil, codigo in (("gestor2", c["codigo"]), ("gestor", "ZZZZ-ZZZZ-ZZZZ"), ("gestor", c2["codigo"]),
                           ("gestor", de_outra_ong["codigo"]), ("gestor", "curto")):
        r = m.req("POST", "/convites-gestao/aceitar", perfil, json={"codigo": codigo})
        assert r.status_code == 404, (perfil, codigo)
        msgs.add(r.text)
    assert len(msgs) == 1
    assert m.abrigo(a)["gestor_id"] == m.ids["ong"]


def test_cinco_erros_cancelam_o_convite_pendente(m):
    c = m.convidar(m.abrigo_da_ong()).json()
    for _ in range(5):
        assert m.req("POST", "/convites-gestao/consultar", "gestor", json={"codigo": "ZZZZ-ZZZZ-ZZZZ"}).status_code == 404
    assert m.convite(c["id"])["estado"] == "cancelado"
    assert m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"]}).status_code == 404


def test_convite_vencido_404_expirado_na_lista_e_a_ong_convida_de_novo(m, relogio):
    a = m.abrigo_da_ong()
    c = m.convidar(a).json()
    relogio["t"] += timedelta(days=7, seconds=1)
    estados = m.req("GET", "/ong/convites", "ong").json()
    assert [x["estado"] for x in estados] == ["expirado"]
    assert m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"]}).status_code == 404
    assert m.convite(c["id"])["estado"] == "expirado"
    assert m.convidar(a).status_code == 200
    assert m.req("POST", f"/ong/convites/{c['id']}/cancelar", "ong").status_code == 409


def test_recusar_deixa_o_abrigo_sem_gestor_e_a_ong_convida_de_novo(m):
    a = m.abrigo_da_ong()
    c = m.convidar(a).json()
    assert m.req("POST", "/convites-gestao/recusar", "gestor", json={"codigo": c["codigo"]}).json() == {"ok": True}
    assert m.convite(c["id"])["estado"] == "recusado"
    assert m.abrigo(a)["gestor_id"] == m.ids["ong"]
    assert m.req("POST", "/convites-gestao/recusar", "gestor", json={"codigo": c["codigo"]}).status_code == 404
    assert m.convidar(a).status_code == 200


def test_convidar_validacoes(m):
    a = m.abrigo_da_ong()
    assert m.convidar(a).status_code == 200
    assert m.convidar(a, email="outro@teste.brasil").status_code == 409  # segundo pendente para o mesmo abrigo
    assert m.convidar(m.abrigo_da_ong(), email="ONG@teste.brasil").status_code == 422  # e-mail da própria ONG
    assert m.convidar(m.abrigo_da_ong(), email="sem-arroba").status_code == 422
    com_gestor, _ = m.com_gestor()
    assert m.convidar(com_gestor, email="outro@teste.brasil").status_code == 409  # já tem gestor
    assert m.req("POST", "/ong/convites", "ong", json={"tipo": "gestao", "email": "x@y.brasil"}).status_code == 422


def test_cancelar_so_da_propria_ong_e_so_pendente(m):
    a = m.abrigo_da_ong()
    c = m.convidar(a).json()
    assert m.req("POST", f"/ong/convites/{c['id']}/cancelar", "ong2").status_code == 404
    assert m.req("POST", f"/ong/convites/{c['id']}/cancelar", "ong").status_code == 200
    assert m.convite(c["id"])["estado"] == "cancelado"
    assert m.req("POST", f"/ong/convites/{c['id']}/cancelar", "ong").status_code == 409
    assert m.req("POST", "/ong/convites/99999/cancelar", "ong").status_code == 404


def test_corrida_duas_requisicoes_da_mesma_conta_so_uma_vale(m):
    a = m.abrigo_da_ong()
    c = m.convidar(a).json()
    saidas, barreira = [], threading.Barrier(2)

    def aceitar():
        barreira.wait()
        saidas.append(m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"]}).status_code)

    ts = [threading.Thread(target=aceitar) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(saidas) == [200, 404]
    assert m.convite(c["id"])["estado"] == "aceito" and m.abrigo(a)["gestor_id"] == m.ids["gestor"]
    assert m.linha("SELECT COUNT(*) n FROM ong_convites WHERE estado='aceito'")["n"] == 1


# ---------- abrigo que já existe: entrada (15, 16) ----------

def trazido(m, perfil="gestor", verificado=False):
    ab = m.cli.post("/brasil/abrigos", json=novo(nome="Abrigo Antigo Fictício"), headers=m.h(perfil)).json()["id"]
    if verificado:
        m.verificar(ab)
    c = m.convidar(None, email=f"{perfil}@teste.brasil", tipo="entrada").json()
    return ab, c


def test_entrada_traz_o_abrigo_sem_mudar_gestor_nem_verificacao(m):
    ab, c = trazido(m, verificado=True)
    assert m.req("GET", "/ong/convites", "ong").json()[0]["abrigo_id"] is None
    antes = m.abrigo(ab)
    r = m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"], "abrigo_id": ab})
    assert r.status_code == 200
    assert m.linha("SELECT relacao, ong_id, encerrado_em FROM ong_abrigos WHERE abrigo_id=?", ab) == {
        "relacao": "trazido", "ong_id": m.ids["ong"], "encerrado_em": None}
    depois = m.abrigo(ab)
    assert (depois["gestor_id"], depois["verificado"], depois["verificado_em"]) == (antes["gestor_id"], 1, antes["verificado_em"])
    assert m.convite(c["id"])["abrigo_id"] == ab


def test_entrada_erros_e_abrigo_que_saiu_pode_voltar(m):
    ab, c = trazido(m)
    outro_gestor = m.cli.post("/brasil/abrigos", json=novo(), headers=m.h("gestor2")).json()["id"]
    assert m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"]}).status_code == 422
    assert m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"], "abrigo_id": outro_gestor}).status_code == 404
    assert m.convite(c["id"])["estado"] == "pendente"  # nada se consumiu
    assert m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"], "abrigo_id": ab}).status_code == 200
    c2 = m.convidar(None, email=EMAIL_GESTOR, tipo="entrada", perfil="ong2").json()
    assert m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c2["codigo"], "abrigo_id": ab}).status_code == 409
    assert m.req("POST", f"/abrigos/{ab}/ong/sair", "gestor").status_code == 200
    r = m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c2["codigo"], "abrigo_id": ab})
    assert r.status_code == 200
    assert m.linha("SELECT ong_id, encerrado_em FROM ong_abrigos WHERE abrigo_id=?", ab) == {"ong_id": m.ids["ong2"], "encerrado_em": None}


# ---------- Q40, Q41, Q46 (17 a 19) ----------

def test_q40_toda_troca_de_gestor_zera_a_verificacao(m):
    a = m.abrigo_da_ong()
    m.verificar(a)
    c = m.convidar(a).json()
    m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"]})
    assert (m.abrigo(a)["verificado"], m.abrigo(a)["verificado_em"]) == (0, None)
    for saida in ("remover", "sair"):
        if saida == "remover":
            m.verificar(a)
            assert m.req("POST", f"/ong/abrigos/{a}/gestor/remover", "ong").status_code == 200
            c = m.convidar(a).json()
            assert m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"]}).status_code == 200
        else:
            m.verificar(a)
            assert m.req("POST", f"/abrigos/{a}/gestor/sair", "gestor", json={}).status_code == 200
        assert (m.abrigo(a)["verificado"], m.abrigo(a)["verificado_em"]) == (0, None)
    assert m.linha("SELECT COUNT(*) n FROM abrigo_verificacoes")["n"] == 3  # o histórico fica


def test_q41_remover_gestor_so_no_abrigo_criado(m):
    a, _ = m.com_gestor()
    assert m.req("POST", f"/ong/abrigos/{a}/gestor/remover", "ong").status_code == 200
    assert m.abrigo(a)["gestor_id"] == m.ids["ong"]
    cv = m.linha("SELECT estado, encerrado_motivo, encerrado_em FROM ong_convites WHERE abrigo_id=?", a)
    assert cv["estado"] == "encerrado" and cv["encerrado_motivo"] == "trocado_pela_ong" and cv["encerrado_em"]
    assert m.req("GET", f"/abrigos/{a}", "gestor").status_code == 404
    assert m.req("POST", f"/ong/abrigos/{a}/gestor/remover", "ong").status_code == 409  # já sem gestor
    c = m.convidar(a, email="gestor2@teste.brasil").json()  # o novo entra pelo fluxo normal
    assert m.req("POST", "/convites-gestao/aceitar", "gestor2", json={"codigo": c["codigo"]}).status_code == 200
    ab, ce = trazido(m)
    m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": ce["codigo"], "abrigo_id": ab})
    r = m.req("POST", f"/ong/abrigos/{ab}/gestor/remover", "ong")
    assert r.status_code == 409 and "não troca o gestor" in r.json()["detail"]
    assert m.abrigo(ab)["gestor_id"] == m.ids["gestor"]


def test_a_gestao_do_abrigo_trazido_nunca_passa_a_ong(m):
    """Senão a ONG convidaria uma segunda conta dela, que leria nome, mãe e CPF das pessoas registradas antes do vínculo."""
    ab, c = trazido(m, verificado=True)
    m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"], "abrigo_id": ab})
    m.presentes(ab, 2)
    antes = m.abrigo(ab)
    for corpo in ({}, {"confirmar": True}):
        r = m.req("POST", f"/abrigos/{ab}/gestor/sair", "gestor", json=corpo)
        assert r.status_code == 409 and "Sair da ONG" in r.json()["detail"] and "precisa_confirmar" not in r.json()
    assert m.abrigo(ab) == antes  # gestor e verificação ficam
    assert m.convidar(ab, email="gestor2@teste.brasil").status_code == 409  # e a ONG não consegue nomear outro
    assert m.req("POST", f"/abrigos/{ab}/ong/sair", "gestor").status_code == 200


def test_q46_sair_com_pessoas_exige_confirmar(m):
    a, _ = m.com_gestor()
    m.presentes(a, 3)
    r = m.req("POST", f"/abrigos/{a}/gestor/sair", "gestor", json={})
    assert r.status_code == 409 and r.json()["presentes"] == 3 and r.json()["precisa_confirmar"] is True
    assert m.abrigo(a)["gestor_id"] == m.ids["gestor"]
    assert m.req("POST", f"/abrigos/{a}/gestor/sair", "gestor", json={"confirmar": True}).json() == {"ok": True}
    assert m.req("GET", f"/abrigos/{a}", "gestor").status_code == 404
    assert m.req("GET", f"/abrigos/{a}/abrigados", "gestor").status_code == 404
    assert m.linha("SELECT COUNT(*) n FROM abrigados WHERE abrigo_id=? AND saida_em IS NULL", a)["n"] == 3
    assert m.abrigo(a)["gestor_id"] == m.ids["ong"]
    assert m.linha("SELECT estado, encerrado_motivo FROM ong_convites WHERE abrigo_id=?", a) == {"estado": "encerrado", "encerrado_motivo": "saiu"}
    # sem ninguém presente, sai direto; abrigo sem ONG: 409
    b, _ = m.com_gestor("gestor2")
    assert m.req("POST", f"/abrigos/{b}/gestor/sair", "gestor2").status_code == 200
    solto = m.cli.post("/brasil/abrigos", json=novo(), headers=m.h("gestor")).json()["id"]
    assert m.req("POST", f"/abrigos/{solto}/gestor/sair", "gestor", json={"confirmar": True}).status_code == 409


# ---------- sair da ONG (36, 37) ----------

def test_sair_da_ong_so_encerra_o_vinculo(m):
    ab, c = trazido(m, verificado=True)
    m.req("POST", "/convites-gestao/aceitar", "gestor", json={"codigo": c["codigo"], "abrigo_id": ab})
    m.presentes(ab, 2)
    antes = m.abrigo(ab)
    verif = m.linha("SELECT COUNT(*) n FROM abrigo_verificacoes")
    r = m.req("POST", f"/abrigos/{ab}/ong/sair", "gestor")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert m.linha("SELECT encerrado_em FROM ong_abrigos WHERE abrigo_id=?", ab)["encerrado_em"]
    assert m.abrigo(ab) == antes and m.linha("SELECT COUNT(*) n FROM abrigo_verificacoes") == verif
    assert m.linha("SELECT COUNT(*) n FROM abrigados WHERE abrigo_id=?", ab)["n"] == 2
    assert m.linha("SELECT estado FROM ong_convites WHERE id=?", c["id"])["estado"] == "aceito"
    assert m.req("GET", f"/abrigos/{ab}", "gestor").status_code == 200  # o gestor mantém o acesso
    for chamada in (m.convidar(ab), m.req("POST", f"/ong/abrigos/{ab}/gestor/remover", "ong")):
        assert chamada.status_code == 404
    assert [x["abrigo_id"] for x in m.req("GET", "/ong/convites", "ong").json()] == [None]
    assert m.req("POST", f"/abrigos/{ab}/ong/sair", "gestor").status_code == 409  # repetir


def test_sair_da_ong_erros(m):
    criado, _ = m.com_gestor()
    assert m.req("POST", f"/abrigos/{criado}/ong/sair", "gestor").status_code == 409
    assert "criado pela ONG" in m.req("POST", f"/abrigos/{criado}/ong/sair", "gestor").json()["detail"]
    sem_ong = m.cli.post("/brasil/abrigos", json=novo(), headers=m.h("gestor")).json()["id"]
    assert m.req("POST", f"/abrigos/{sem_ong}/ong/sair", "gestor").status_code == 409
    assert m.linha("SELECT encerrado_em FROM ong_abrigos WHERE abrigo_id=?", criado)["encerrado_em"] is None
    conn = m.sql()
    conn.execute("INSERT INTO abrigos (gestor_id, nome, lat, lon, capacidade, tipo) VALUES (?,?,?,?,?,?)",
                 (m.ids["gestor"], "Centro Fictício", -30.0, -51.2, 10, "permanente"))
    conn.execute("INSERT INTO centros (abrigo_id) VALUES (last_insert_rowid())")
    cid = conn.execute("SELECT MAX(id) FROM abrigos").fetchone()[0]
    conn.commit()
    conn.close()
    iguais = {m.req("POST", f"/abrigos/{x}/ong/sair", "gestor").text for x in (cid, 99999)}
    outro = m.req("POST", f"/abrigos/{sem_ong}/ong/sair", "gestor2")
    assert outro.status_code == 404 and {outro.text} == iguais
    for perfil in ("ong", "regional", "voluntario", "admin"):
        assert m.req("POST", f"/abrigos/{sem_ong}/ong/sair", perfil).status_code == 403


# ---------- guardas do código (33) ----------

def test_so_as_duas_funcoes_leem_ong_abrigos_para_a_ong_e_ninguem_le_abrigos_direto():
    for nome in ("ong_visao.py", "ong_pedidos.py", "pedidos.py", "busca_regional.py", "regionais.py"):
        assert "ong_abrigos" not in (PASTA / nome).read_text(encoding="utf-8"), nome
    for nome in ("ong.py", "ong_visao.py", "ong_pedidos.py"):
        fonte = (PASTA / nome).read_text(encoding="utf-8")
        assert not re.search(r"\b(FROM|JOIN)\s+abrigos\b", fonte, re.I), f"{nome} lê abrigos direto"
    ong_fonte = (PASTA / "ong.py").read_text(encoding="utf-8")
    # ong_abrigos é lido para a ONG só nas duas funções (as outras leituras são do gestor, por `abrigo_id`)
    leituras = re.findall(r"FROM ong_abrigos[^\"]*", ong_fonte)
    assert all("ong_id" not in l or "encerrado_em IS NULL" in l for l in leituras)
