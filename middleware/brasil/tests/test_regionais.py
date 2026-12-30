"""Gestor Regional: cadastro pendente e confirmação (ADR 0010), pela API /brasil."""
import pytest
from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)

from middleware.brasil import db


def regional(**kw) -> dict:
    return {"name": "Regional Fictícia", "email": "regional.nova@teste.brasil", "orgao": "Defesa Civil Fictícia de Canoas", **kw}


def test_admin_cadastra_regional_ja_confirmado_e_a_senha_gerada_entra(api):
    cli, rotas = api
    adm = cli.post("/brasil/dev/usuario/admin").json()["id"]
    r = cli.post("/brasil/admin/regionais", json=regional(role="admin", status="pendente", senha="escolhida-1"), headers=identidade(adm))
    assert r.status_code == 200
    u = r.json()
    assert u["role"] == "gestor_regional" and u["senha"] != "escolhida-1"  # papel e senha não vêm do corpo
    assert cli.get("/brasil/regional/eu", headers=identidade(u["id"])).json() == {
        "status": "confirmado", "orgao": "Defesa Civil Fictícia de Canoas"}
    assert cli.post("/brasil/login", json={"email": u["email"], "senha": u["senha"]}).json()["id"] == u["id"]
    conn = db.conectar(rotas.CFG)
    try:
        linha = conn.execute("SELECT confirmado_por, confirmado_em FROM regionais WHERE user_id=?", (u["id"],)).fetchone()
        assert linha["confirmado_por"] == adm and linha["confirmado_em"]
        assert u["senha"] not in str(dict(conn.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()))
    finally:
        conn.close()


@pytest.mark.parametrize("rota", ["regionais", "gestores-abrigo"])
@pytest.mark.parametrize("perfil", ["voluntario", "ong", "gestor", "regional", None])
def test_so_o_admin_cadastra_gestores(api, rota, perfil):
    cli, _ = api
    cab = identidade(cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]) if perfil else {}
    assert cli.post(f"/brasil/admin/{rota}", json=regional(), headers=cab).status_code == (403 if perfil else 401)


@pytest.mark.parametrize("rota", ["/brasil/cadastro", "/brasil/cadastro/regional"])
def test_o_cadastro_aberto_nao_existe_mais(api, rota):
    cli, _ = api
    assert cli.post(rota, json=regional(senha="senha-de-teste")).status_code == 404


def test_admin_lista_pendentes_e_confirma(api):
    cli, _ = api
    u = cli.post("/brasil/dev/usuario/regional_pendente").json()
    adm = cli.post("/brasil/dev/usuario/admin").json()["id"]
    pendentes = cli.get("/brasil/admin/regionais", headers=identidade(adm)).json()
    assert [(p["id"], p["name"], p["email"], p["orgao"]) for p in pendentes] == [
        (u["id"], "Regional Pendente de Teste", "regional.pendente@teste.brasil", "Defesa Civil Fictícia, Serra")]
    r = cli.post(f"/brasil/admin/regionais/{u['id']}/confirmar", headers=identidade(adm))
    assert r.status_code == 200 and r.json()["status"] == "confirmado"
    assert cli.get("/brasil/regional/eu", headers=identidade(u["id"])).json()["status"] == "confirmado"
    assert cli.get("/brasil/admin/regionais", headers=identidade(adm)).json() == []


@pytest.mark.parametrize("perfil", ["voluntario", "ong", "gestor"])
def test_so_quem_confirma_regional_ve_a_fila_e_confirma(api, perfil):
    cli, _ = api
    u = cli.post("/brasil/dev/usuario/regional_pendente").json()
    outro = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
    assert cli.get("/brasil/admin/regionais", headers=identidade(outro)).status_code == 403
    assert cli.post(f"/brasil/admin/regionais/{u['id']}/confirmar", headers=identidade(outro)).status_code == 403
    # o próprio Regional pendente também não se confirma
    assert cli.post(f"/brasil/admin/regionais/{u['id']}/confirmar", headers=identidade(u["id"])).status_code == 403
    assert cli.get("/brasil/regional/eu", headers=identidade(u["id"])).json()["status"] == "pendente"


def test_confirmar_quem_nao_e_regional_da_404(api):
    cli, _ = api
    adm = cli.post("/brasil/dev/usuario/admin").json()["id"]
    g = cli.post("/brasil/dev/usuario/gestor").json()["id"]
    assert cli.post(f"/brasil/admin/regionais/{g}/confirmar", headers=identidade(adm)).status_code == 404
    assert cli.post("/brasil/admin/regionais/99999/confirmar", headers=identidade(adm)).status_code == 404


def test_cadastro_de_regional_exige_orgao_e_recusa_email_repetido(api):
    cli, _ = api
    adm = identidade(cli.post("/brasil/dev/usuario/admin").json()["id"])

    def criar(corpo):
        return cli.post("/brasil/admin/regionais", json=corpo, headers=adm).status_code
    assert criar(regional()) == 200
    assert criar(regional()) == 409
    assert criar({k: v for k, v in regional(email="outra@teste.brasil").items() if k != "orgao"}) == 422
    assert criar(regional(email="sem-arroba")) == 422


@pytest.mark.parametrize("perfil,status", [("regional", "confirmado"), ("regional2", "confirmado"),
                                           ("regional_pendente", "pendente")])
def test_perfis_de_teste_do_regional(api, perfil, status):
    cli, _ = api
    u = cli.post(f"/brasil/dev/usuario/{perfil}").json()
    assert u["role"] == "gestor_regional"
    assert cli.get("/brasil/regional/eu", headers=identidade(u["id"])).json()["status"] == status
    assert cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"] == u["id"]  # repetir não duplica


@pytest.mark.parametrize("perfil", ["voluntario", "ong", "admin", "gestor"])
def test_so_o_regional_ve_o_proprio_status(api, perfil):
    cli, _ = api
    outro = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
    assert cli.get("/brasil/regional/eu", headers=identidade(outro)).status_code == 403
    assert cli.get("/brasil/regional/eu").status_code == 401


def test_mapa_de_crises_so_para_o_regional_confirmado(api):
    cli, _ = api
    pendente = cli.post("/brasil/dev/usuario/regional_pendente").json()["id"]
    confirmado = cli.post("/brasil/dev/usuario/regional").json()["id"]
    assert cli.get("/brasil/crises", headers=identidade(pendente)).status_code == 403
    assert cli.get("/brasil/crises", headers=identidade(confirmado)).status_code == 200
    assert cli.get("/brasil/crises").status_code == 200  # sem identidade, como antes (só o segredo da API)


@pytest.mark.parametrize("perfil", ["regional_pendente", "regional"])
def test_previsoes_ficam_fechadas_para_o_regional_pendente_e_para_o_confirmado(api, perfil):
    cli, _ = api
    uid = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
    assert cli.get("/brasil/previsoes", headers=identidade(uid)).status_code == 403


@pytest.mark.parametrize("perfil", ["voluntario", "ong", "admin", "gestor"])
def test_previsoes_continuam_abertas_para_os_outros_papeis(api, perfil):
    cli, _ = api
    uid = cli.post(f"/brasil/dev/usuario/{perfil}").json()["id"]
    assert cli.get("/brasil/previsoes", headers=identidade(uid)).status_code == 200


def gestor_com_linha_em_regionais(cli, rotas) -> int:
    """O que um merge repetido com --forcar pode deixar: linha em `regionais` de um usuário de outro papel (ADR 0010)."""
    gestor = cli.post("/brasil/dev/usuario/gestor").json()["id"]
    conn = db.conectar(rotas.CFG)
    try:
        conn.execute("INSERT INTO regionais (user_id, orgao, status) VALUES (?, 'Órgão Fictício', 'pendente')", (gestor,))
        conn.commit()
    finally:
        conn.close()
    return gestor


def test_linha_em_regionais_de_quem_nao_e_regional_nao_aparece_na_fila(api):
    cli, rotas = api
    adm = cli.post("/brasil/dev/usuario/admin").json()["id"]
    gestor_com_linha_em_regionais(cli, rotas)
    assert cli.get("/brasil/admin/regionais", headers=identidade(adm)).json() == []


def test_linha_em_regionais_de_quem_nao_e_regional_nao_se_confirma_e_continua_pendente(api):
    cli, rotas = api
    adm = cli.post("/brasil/dev/usuario/admin").json()["id"]
    gestor = gestor_com_linha_em_regionais(cli, rotas)
    assert cli.post(f"/brasil/admin/regionais/{gestor}/confirmar", headers=identidade(adm)).status_code == 404
    conn = db.conectar(rotas.CFG)
    try:
        assert conn.execute("SELECT status FROM regionais WHERE user_id=?", (gestor,)).fetchone()["status"] == "pendente"
    finally:
        conn.close()
