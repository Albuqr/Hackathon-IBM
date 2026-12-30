"""Nenhuma chave ou token chega ao navegador, nunca (ADR 0004, atualização 2026-12-09).

Abre todas as páginas GET do Crisis e do Brasil, em todos os perfis, todos os arquivos estáticos e todas as
ações do encaminhador, e confere que nenhuma resposta (corpo e cabeçalhos) traz o valor de uma chave ou de um token.
"""
import base64
import re
from pathlib import Path
from urllib.parse import quote

import pytest

RAIZ = Path(__file__).resolve().parents[3]
SEGREDOS = {
    "SECRET_KEY": "segredo-de-teste-" + "s" * 40,
    "ANTHROPIC_API_KEY": "sk-ant-teste-" + "a" * 40,
    "BRASIL_IDENTIDADE_KEY": "identidade-de-teste-" + "i" * 40,
    "BRASIL_INGESTAO_TOKEN": "ingestao-de-teste-" + "g" * 40,
}
IDENTIDADE_ASSINADA = re.compile(r"\b\d+\.\d{10}\.[0-9a-f]{64}\b")  # formato do X-Brasil-Usuario assinado
PAPEIS_CRISIS = ("admin", "volunteer", "org")
PAPEIS_BRASIL = ("volunteer", "org", "admin", "gestor_abrigo", "gestor_regional")
CAMPANHA = {"id": 1, "org_id": 1, "title": "Apoio", "status": "active", "crisis_id": "c1", "skills_needed": "[]",
            "target_volunteers": 10, "description": "", "urgency": "media"}

PAINEL_REGIONAL = {"municipios": [{"id": 4314902, "nome": "Porto Alegre", "uf": "RS"}],
                   "abrigos": [{"id": 5, "nome": "Ginásio Fictício", "lat": -30.03, "lon": -51.21, "municipio": "Porto Alegre",
                                "uf": "RS", "capacidade": 60, "presentes": 5, "verificado": False, "sensivel": False,
                                "ativo": True, "necessidades": [], "sobras": [], "visao": {"motivo": "cobertura"}}]}

# Pedidos pelas telas (ADR 0012): o que a API entrega ao Regional e ao gestor do destino, com a fonte em texto
PEDIDO_A_CAMINHO = {"id": 11, "abrigo_id": 1, "abrigo_nome": "Ginásio Fictício", "item_id": 3, "item_nome": "Água", "unidade": "litros",
                    "so_necessidade": False, "prioridade": "urgente", "quantidade": 200, "estado": "a_caminho",
                    "criado_em": "2026-11-18T10:00:00+00:00", "enviado_em": "2026-11-18T11:00:00+00:00", "escalado_em": None,
                    "recebido_em": None, "fechado_em": None}
PEDIDO_DO_REGIONAL = {**PEDIDO_A_CAMINHO, "fonte_tipo": "doador", "fonte_abrigo_id": None, "fonte_nome": "Doador Ficticio",
                      "fonte": "Doador: Doador Ficticio"}
PEDIDO_DO_GESTOR = {**PEDIDO_A_CAMINHO, "fonte": "Doador: Doador Ficticio"}
# Centros de distribuição (ADR 0013): o resumo do centro e as saídas (em ASCII: o tojson escapa o resto)
CENTRO = {"id": 1, "nome": "Centro Ficticio Norte", "endereco": "Rua do Centro, 10", "lat": -30.03, "lon": -51.22,
          "municipio_ibge": 4314902, "municipio": "Porto Alegre", "uf": "RS", "ativo": True, "necessidades": [], "sobras": [],
          "visao": None}
SAIDA = {"item_nome": "Agua Ficticia", "unidade": "litros", "quantidade": 200, "enviado_em": "2026-12-15T10:00:00+00:00",
         "destino": "Outro abrigo da região"}
RECEBIDO = {"pedido": {**PEDIDO_DO_GESTOR, "estado": "recebido"}, "item_agora": {"status": "ok", "quantidade": None}}


def _banco_do_crisis(caminho: Path):
    """Cria o banco do Crisis com o esquema de init_db.py (o script grava em data/, então só o SQL é reaproveitado)."""
    import sqlite3
    sql = re.search(r"executescript\('''(.*?)'''\)", (RAIZ / "init_db.py").read_text(encoding="utf-8"), re.S).group(1)
    conn = sqlite3.connect(caminho)
    conn.executescript(sql)
    conn.execute("INSERT INTO users (id, email, password_hash, role, name) VALUES (1, 'a@teste', 'x', 'admin', 'Ana')")
    conn.commit()
    conn.close()


@pytest.fixture
def navegador(front, logar, monkeypatch, tmp_path):
    """Devolve (respostas, segredos): todo texto que o navegador recebe, com uma descrição de onde veio."""
    for nome, valor in SEGREDOS.items():
        monkeypatch.setenv(nome, valor)
    monkeypatch.setenv("BRASIL_DEV_LOGIN", "1")  # as rotas de teste também entram na varredura
    cli, api = front
    import app as crisis_app
    from brasil.encaminhador import POLITICA
    from token_api import cabecalhos, chave_sessao, identidade

    banco = tmp_path / "crisis-navegador.db"
    _banco_do_crisis(banco)
    monkeypatch.setattr(crisis_app, "DB", str(banco))
    api_get = crisis_app.api_get
    monkeypatch.setattr(crisis_app, "api_get", lambda path, *a, **kw: CAMPANHA if path == "/campaigns/1" else api_get(path, *a, **kw))
    api.respostas[("GET", "/usuarios/1")] = (200, {"id": 1, "name": "Ana", "skills": [], "lat": -30, "lon": -51,
                                                  "radius_km": 100, "available": 1, "link_code": "AB12-CD34"})
    # Regional confirmado: sem estas respostas a API falsa dá 404 e a varredura só veria a página de erro.
    api.respostas[("GET", "/regional/eu")] = (200, {"status": "confirmado", "orgao": "Defesa Civil Fictícia"})
    api.respostas[("GET", "/regional/painel")] = (200, PAINEL_REGIONAL)
    api.respostas[("GET", "/regional/municipios")] = (200, PAINEL_REGIONAL["municipios"])
    api.respostas[("GET", "/regional/envios")] = (200, [PEDIDO_DO_REGIONAL])
    api.respostas[("GET", "/regional/necessidades")] = (200, {"necessidades": [], "sem_contagem": []})
    api.respostas[("GET", "/regional/abrigos/1")] = (200, {**PAINEL_REGIONAL["abrigos"][0], "id": 1, "itens": []})
    # a ApiFalsa casa por prefixo: o mais específico primeiro; "/abrigos/1" é o que a varredura abre (<int:aid> vira 1)
    api.respostas[("POST", "/abrigos/x1/pedidos/x1/receber")] = (200, RECEBIDO)
    api.respostas[("GET", "/abrigos/1/saidas")] = (200, [SAIDA])
    api.respostas[("GET", "/centros/1")] = (200, CENTRO)
    api.respostas[("GET", "/abrigos/1/pedidos")] = (200, [PEDIDO_DO_GESTOR])
    api.respostas[("GET", "/abrigos/1/estoque")] = (200, [])
    api.respostas[("GET", "/abrigos/1")] = (200, {"id": 1, "nome": "Ginásio Fictício"})
    api.respostas[("GET", "/itens/grupos")] = (200, [])

    respostas = []

    def guardar(descr, r):
        cab = "\n".join(f"{k}: {v}" for k, v in r.headers.items())
        respostas.append((descr, r.get_data().decode("utf-8", "replace") + "\n" + cab))

    regras = [r for r in cli.application.url_map.iter_rules() if "GET" in r.methods and not r.endpoint.endswith("static")]

    def url(regra):
        return re.sub(r"<(?:(\w+):)?(\w+)>", lambda m: "1" if m.group(1) == "int" else "x1", regra.rule)

    def sessao(crisis=None, brasil=None):
        with cli.session_transaction() as s:
            s.clear()
            if crisis:
                s["user_id"], s["role"], s["name"], s["initials"] = 1, crisis, "Ana", "AN"
        if brasil:
            logar(cli, brasil, uid=1)

    for crisis, brasil in [(None, None)] + [(p, None) for p in PAPEIS_CRISIS] + [(None, p) for p in PAPEIS_BRASIL]:
        for regra in regras:
            sessao(crisis, brasil)
            guardar(f"GET {regra.rule} como {crisis or brasil or 'anônimo'}", cli.get(url(regra)))

    for pasta, prefixo in ((RAIZ / "frontend" / "static", "/static"), (RAIZ / "frontend" / "brasil" / "static", "/brasil" + cli.application.blueprints["brasil"].static_url_path)):
        for arq in pasta.rglob("*"):
            if arq.is_file():  # todo arquivo, inclusive .map, .svg e .txt
                guardar(f"estático {arq.relative_to(RAIZ)}", cli.get(f"{prefixo}/{arq.relative_to(pasta).as_posix()}"))

    for nome, regra in POLITICA.items():
        sessao(brasil=regra.papeis[0])
        params = {n: "x1" for n in re.findall(r"\{(\w+)\}", regra.caminho) if n != "eu"}
        guardar(f"POST /brasil/acao/{nome}", cli.post(f"/brasil/acao/{nome}", json={"p": params, "corpo": {}}))

    segredos = dict(SEGREDOS) | {"X-Crisis-Token": cabecalhos()["X-Crisis-Token"], "chave da sessão": chave_sessao(),
                                 "X-Brasil-Usuario": identidade(1)["X-Brasil-Usuario"]}
    return respostas, segredos


def test_a_varredura_cobre_crisis_brasil_estaticos_e_encaminhador(navegador):
    respostas, segredos = navegador
    descr = " ".join(d for d, _ in respostas)
    for esperado in ("GET /map ", "GET /org/campaigns/<int:campaign_id> ", "GET /brasil/mapa ", "estático ", "POST /brasil/acao/crises"):
        assert esperado in descr
    assert any('id="br-config"' in t for _, t in respostas)  # o br-config embutido na página está na varredura
    assert any("tiles.stadiamaps.com" in t for _, t in respostas)  # o mapa do Crisis também
    assert set(segredos) >= {"SECRET_KEY", "ANTHROPIC_API_KEY", "BRASIL_IDENTIDADE_KEY", "BRASIL_INGESTAO_TOKEN", "X-Crisis-Token",
                             "chave da sessão", "X-Brasil-Usuario"}


def test_a_varredura_viu_as_paginas_do_regional_confirmado(navegador):
    """Sem isto a varredura só via a página de erro (a API falsa respondia 404 a /regional/eu)."""
    respostas, _ = navegador
    textos = dict(respostas)
    for pagina, codigo in (("necessidades", "iniciarNecessidades"), ("abrigos", "iniciarLista"), ("centros", "iniciarLista"),
                           ("abrigos/<int:aid>", "iniciarAbrigo"), ("mapa", "iniciarMapa")):
        assert codigo in textos[f"GET /brasil/regional/{pagina} como gestor_regional"], pagina
    assert 'id="br-cobertura"' in textos["GET /brasil/regional/municipios como gestor_regional"]


def test_a_varredura_viu_os_pedidos_nas_duas_telas(navegador):
    """Regional: a ação que carrega os envios e a do painel; gestor do abrigo: o estoque com os a caminho
    embutidos e a resposta de receber. Sem isto a varredura não passaria pelos dados novos."""
    respostas, _ = navegador
    textos = dict(respostas)
    assert "Doador: Doador Ficticio" in textos.get("POST /brasil/acao/envios_regional", "")
    assert PAINEL_REGIONAL["abrigos"][0]["uf"] in textos["POST /brasil/acao/painel_regional"]
    assert "Doador: Doador Ficticio" in textos.get("GET /brasil/abrigo/<int:aid>/estoque como gestor_abrigo", "")
    assert "item_agora" in textos.get("POST /brasil/acao/pedido_receber", "")


@pytest.mark.parametrize("papel", ["gestor_regional", "admin"])
def test_a_varredura_viu_as_tres_paginas_do_centro_e_as_saidas(navegador, papel):
    """Sem isto a varredura passaria pelas páginas novas só como 404, e não pelo estoque e as saídas do centro."""
    respostas, _ = navegador

    def pagina(modelo: str) -> str:
        # há também um admin do Crisis, sem sessão do Brasil, que só recebe o redirecionamento para entrar
        achadas = [t for d, t in respostas if re.fullmatch(rf"GET /brasil/centros/{modelo} como {papel}", d)
                   and "Redirecting..." not in t]
        assert len(achadas) == 1, modelo
        return achadas[0]

    pagina("novo")  # a página do formulário entra na varredura
    assert "Centro Ficticio Norte" in pagina(r"<int:\w+>/editar")
    estoque = pagina(r"<int:\w+>/estoque")
    assert 'id="br-estoque"' in estoque and "Agua Ficticia" in estoque


def test_a_varredura_viu_as_saidas_no_estoque_do_gestor_do_abrigo(navegador):
    respostas, _ = navegador
    assert "Agua Ficticia" in dict(respostas).get("GET /brasil/abrigo/<int:aid>/estoque como gestor_abrigo", "")


def test_nenhuma_resposta_ao_navegador_tem_chave_ou_token(navegador):
    respostas, segredos = navegador
    formas = {(nome, forma) for nome, valor in segredos.items()  # o valor puro e as formas codificadas
              for forma in (valor, quote(valor, safe=""), base64.b64encode(valor.encode()).decode())}
    vazou = [(descr, nome) for descr, texto in respostas for nome, forma in formas if forma in texto]
    assert vazou == []


def test_nenhuma_resposta_ao_navegador_tem_api_key_na_url(navegador):
    """O mapa do Crisis usa autenticação por domínio da Stadia; nenhuma URL leva chave."""
    respostas, _ = navegador
    assert [descr for descr, texto in respostas if "api_key=" in texto] == []


def test_nenhuma_resposta_ao_navegador_tem_x_brasil_usuario_assinado(navegador):
    """Qualquer identidade assinada, de qualquer usuário e validade, e não só a do usuário da varredura."""
    respostas, _ = navegador
    assert [descr for descr, texto in respostas if IDENTIDADE_ASSINADA.search(texto)] == []


def test_o_padrao_reconhece_a_identidade_que_o_frontend_assina(monkeypatch):
    monkeypatch.setenv("BRASIL_IDENTIDADE_KEY", SEGREDOS["BRASIL_IDENTIDADE_KEY"])
    from token_api import identidade
    assert IDENTIDADE_ASSINADA.fullmatch(identidade(123)["X-Brasil-Usuario"])
