"""Gestor Regional no frontend (ADR 0010): cadastro, espera como pendente e confirmação pelo admin."""
import pytest

URL_MAPA = 'href="/brasil/mapa"'
REGIONAL = {"id": 21, "role": "gestor_regional", "name": "Regional Fictícia", "email": "r@teste.brasil"}


def test_cadastro_de_regional_envia_o_orgao_entra_e_vai_para_a_tela_do_regional(front):
    cli, api = front
    html = cli.get("/brasil/entrar").get_data(as_text=True)
    assert "Sou da Defesa Civil" in html and "/brasil/cadastro/regional" in html
    assert 'name="orgao"' in cli.get("/brasil/cadastro/regional").get_data(as_text=True)
    api.respostas[("POST", "/cadastro/regional")] = (200, REGIONAL)
    r = cli.post("/brasil/cadastro/regional", data={"nome": "Regional Fictícia", "email": "r@teste.brasil", "telefone": "",
                                                    "orgao": "Defesa Civil Fictícia", "senha": "senha-forte-1"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/regional")
    assert api.chamadas[-1][:2] == ("POST", "/cadastro/regional")
    assert api.chamadas[-1][3] == {"name": "Regional Fictícia", "email": "r@teste.brasil", "phone": None,
                                   "orgao": "Defesa Civil Fictícia", "senha": "senha-forte-1"}
    with cli.session_transaction() as s:
        assert s["br_user_id"] == 21 and s["br_role"] == "gestor_regional"


def test_cadastro_de_regional_sem_orgao_nao_chega_a_api(front):
    cli, api = front
    html = cli.post("/brasil/cadastro/regional", data={"nome": "Regional", "email": "r@teste.brasil", "orgao": "",
                                                       "senha": "senha-forte-1"}).get_data(as_text=True)
    assert "Informe o órgão" in html and api.chamadas == []


def test_regional_pendente_ve_so_o_proprio_status(front, logar):
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "pendente", "orgao": "Defesa Civil Fictícia"})
    html = cli.get("/brasil/regional").get_data(as_text=True)
    assert "Cadastro em análise" in html and "Defesa Civil Fictícia" in html
    assert [c[1] for c in api.chamadas] == ["/regional/eu"]  # nada além do próprio status
    assert 'id="mapa' not in html and URL_MAPA not in html


def test_regional_nao_alcanca_o_mapa_de_crises_nem_as_previsoes(front, logar):
    """Nesta fatia o Regional (pendente ou não) só tem a própria tela: nada do mapa de crises (ADR 0010)."""
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    assert cli.get("/brasil/mapa").status_code == 403
    assert cli.get("/brasil/previsoes").status_code == 403
    assert cli.post("/brasil/acao/crises", json={}).status_code == 403
    assert api.chamadas == []
    assert cli.get("/brasil/").headers["Location"].endswith("/brasil/regional")


def test_regional_confirmado_ve_a_confirmacao(front, logar):
    cli, api = front
    logar(cli, "gestor_regional", uid=21)
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "confirmado", "orgao": "Defesa Civil Fictícia"})
    html = cli.get("/brasil/regional").get_data(as_text=True)
    assert "Cadastro confirmado" in html and "Cadastro em análise" not in html


@pytest.mark.parametrize("papel", ["volunteer", "org", "admin", "gestor_abrigo"])
def test_tela_do_regional_so_para_o_regional(front, logar, papel):
    cli, _ = front
    assert cli.get("/brasil/regional").headers["Location"].endswith("/brasil/entrar")
    logar(cli, papel)
    assert cli.get("/brasil/regional").status_code == 403


def test_login_de_teste_do_regional_vai_para_a_tela_do_regional(front, monkeypatch):
    monkeypatch.setenv("BRASIL_DEV_LOGIN", "1")
    cli, api = front
    html = cli.get("/brasil/entrar").get_data(as_text=True)
    for perfil in ("regional", "regional2", "regional_pendente"):
        assert f"/brasil/dev-login/{perfil}\"" in html, perfil
    api.respostas[("POST", "/dev/usuario/regional_pendente")] = (200, REGIONAL)
    r = cli.get("/brasil/dev-login/regional_pendente")
    assert r.status_code == 302 and r.headers["Location"].endswith("/brasil/regional")


def test_quem_confirma_regional_e_o_mesmo_na_politica_e_na_api():
    """A regra mora em acesso.QUEM_CONFIRMA_REGIONAL; a POLITICA não pode divergir dela (ADR 0010)."""
    from brasil.encaminhador import POLITICA
    from middleware.brasil.acesso import QUEM_CONFIRMA_REGIONAL
    for nome in ("regionais_pendentes", "confirmar_regional"):
        assert POLITICA[nome].papeis == QUEM_CONFIRMA_REGIONAL, nome
    assert (POLITICA["confirmar_regional"].metodo, POLITICA["confirmar_regional"].caminho) == (
        "POST", "/admin/regionais/{uid}/confirmar")
    assert POLITICA["meu_status_regional"] == ("GET", "/regional/eu", ("gestor_regional",), 30)


def test_admin_carrega_a_fila_de_regionais_pela_politica(front, logar):
    cli, api = front
    logar(cli, "admin", uid=1)
    html = cli.get("/brasil/admin").get_data(as_text=True)
    assert 'acao("regionais_pendentes")' in html and 'acao("confirmar_regional"' in html
    api.respostas[("POST", "/admin/regionais/21/confirmar")] = (200, {"id": 21, "status": "confirmado"})
    r = cli.post("/brasil/acao/confirmar_regional", json={"p": {"uid": 21}})
    assert r.status_code == 200 and api.chamadas[-1][:3] == ("POST", "/admin/regionais/21/confirmar", 1)
