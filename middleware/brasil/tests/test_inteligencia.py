"""FR-024–FR-035: notícias, verificação, orquestração trocável, chat, matching, otimização, previsões, fila."""
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import yaml

from middleware.brasil import assistentes, ingestao, noticias, orquestracao
from middleware.brasil.orquestracao.claude import ClaudeProvedor
from middleware.brasil.orquestracao.local import LocalProvedor
from token_api import identidade  # o mesmo assinador do frontend (ADR 0004)


def como(uid) -> dict:
    """Cabeçalho de identidade que o encaminhador do frontend manda (ADR 0004)."""
    return identidade(uid)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
AGORA = datetime.now(timezone.utc).replace(microsecond=0)  # relativo a hoje: a rota de não verificadas usa o relógio real
DOMINIOS = noticias.carregar_fontes()["dominios"]


def item(titulo, link="https://agenciabrasil.ebc.com.br/geral/noticia/2026-10/x", resumo="", quando=(AGORA - timedelta(hours=3)).isoformat()):
    return {"titulo": titulo, "resumo": resumo, "link": link, "publicado_em": quando, "fonte": "teste"}


def ev(id_, lat, lon, sev=3, fonte="cemaden", tipo="meteorological", **kw):
    return {"id": id_, "title": id_, "lat": lat, "lon": lon, "severity": sev, "crisis_type": tipo, "source": fonte, **kw}


# AC-024.1
def test_ac_024_1_noticia_de_petropolis_vira_crise_nao_verificada_e_site_fora_da_lista_e_ignorado():
    itens = [item("Deslizamento deixa desalojados em Petrópolis (RJ)"),
             item("Deslizamento deixa desalojados em Teresópolis (RJ)", link="https://blog-qualquer.com.br/x")]
    [e] = noticias.extrair(itens, DOMINIOS, AGORA)
    assert e["municipio_ibge"] == 3303906 and e["crisis_type"] == "geological"
    assert e["verificacao"] == "nao_verificada" and e["severity"] <= 3 and e["link_fonte"].startswith("https://agenciabrasil")
    assert e["expira_em"] == (AGORA - timedelta(hours=3) + timedelta(days=7)).isoformat()


def test_fr024_regras_de_municipio_e_tipo():
    assert noticias.municipio_no_texto("Enchente deixa desabrigados no Rio Grande do Sul") is None
    assert noticias.municipio_no_texto("Chuva forte alaga ruas e deixa desabrigados em Bonito (MS)") == 5002209
    assert noticias.extrair([item("Prefeitura anuncia obras em Curitiba")], DOMINIOS, AGORA) == []  # sem desastre
    assert noticias.extrair([item("Temporal em Curitiba", resumo="sem relato de estragos")], DOMINIOS, AGORA) == []  # sem impacto


def test_fr024_feed_real_da_agencia_brasil_e_lista_de_fontes():
    import br_noticias
    itens = br_noticias.ler_feed(open(os.path.join(FIXTURES, "agenciabrasil.xml"), "rb").read(), "ab")
    assert all(i["link"].startswith("http") for i in itens)
    evs = noticias.extrair(itens, DOMINIOS, AGORA)
    assert all(e["severity"] <= 3 and e["verificacao"] == "nao_verificada" for e in evs)
    fontes = noticias.carregar_fontes()
    assert len(fontes["feeds"]) >= 3 and noticias.dominio_permitido("https://defesacivil.rs.gov.br/x", fontes["dominios"])
    assert not noticias.dominio_permitido("https://gov.br.golpe.com/x", fontes["dominios"])


def test_cfg008_lista_invalida_impede_subida(tmp_path):
    from middleware.brasil.config import ConfigInvalida
    p = tmp_path / "f.yaml"
    p.write_text(yaml.safe_dump({"feeds": [{"nome": "x", "url": "ftp://x"}], "dominios": ["a.br"]}))
    with pytest.raises(ConfigInvalida, match="feed 1 tem URL inválida"):
        noticias.carregar_fontes(str(p))


def test_fr024_noticia_coberta_por_api_e_descartada(api):
    _, rotas = api
    ingestao.executar(rotas.CFG, fontes={"cemaden": lambda: [ev("cemaden-p", -22.5, -43.18, tipo="geological", municipio_ibge=3303906)]}, agora=AGORA)
    evs = noticias.coletar(rotas.CFG, buscar=lambda feeds: [item("Deslizamento deixa desalojados em Petrópolis (RJ)")], agora=AGORA)
    assert evs == []


def gravar_noticia(cfg, sev=3):
    e = noticias.extrair([item("Deslizamento deixa mortos em Petrópolis (RJ)")], DOMINIOS, AGORA)[0]
    e["severity"] = 5  # mesmo que venha mais alto, o teto é 3
    ingestao.executar(cfg, fontes={"noticias": lambda: [e]}, agora=AGORA)
    return e["id"]


# AC-025.1
def test_ac_025_1_admin_confirma_noticia_e_ela_perde_selo_e_teto(api):
    cli, rotas = api
    cid = gravar_noticia(rotas.CFG)
    [c] = [x for x in ingestao.crises_ativas(rotas.CFG, AGORA) if x["id"] == cid]
    assert c["verificacao"] == "nao_verificada" and c["severity"] == 3
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    vol = cli.post("/brasil/dev/usuario/voluntario").json()["id"]
    assert cli.put(f"/brasil/crises/{cid}/verificacao", json={"acao": "confirmar"}, headers=como(vol)).status_code == 403
    r = cli.put(f"/brasil/crises/{cid}/verificacao", json={"acao": "confirmar", "severity": 5}, headers=como(admin)).json()
    assert r["verificacao"] == "verificada" and r["severity"] == 5 and r["expira_em"] is not None
    gravar_noticia(rotas.CFG)  # nova coleta não desfaz a decisão do admin
    # Item 15 (2026-12-09): a confirmada sai do mapa 7 dias depois da última visita da fonte, não "nunca expira"
    [c] = [x for x in ingestao.crises_ativas(rotas.CFG, AGORA + timedelta(days=5)) if x["id"] == cid]
    assert c["verificacao"] == "verificada" and c["severity"] == 5
    assert cid not in [x["id"] for x in ingestao.crises_ativas(rotas.CFG, ingestao.utc(c["expira_em"], AGORA) + timedelta(seconds=1))]


def test_fr025_descartada_sai_do_mapa_e_nao_verificada_expira_em_7_dias(api):
    cli, rotas = api
    cid = gravar_noticia(rotas.CFG)
    assert [c["id"] for c in cli.get("/brasil/crises/nao-verificadas", headers=como(cli.post("/brasil/dev/usuario/admin").json()["id"])).json()] == [cid]
    assert cid not in [c["id"] for c in ingestao.crises_ativas(rotas.CFG, AGORA + timedelta(days=8))]
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    cli.put(f"/brasil/crises/{cid}/verificacao", json={"acao": "descartar"}, headers=como(admin))
    assert cid not in [c["id"] for c in ingestao.crises_ativas(rotas.CFG, AGORA)]


# AC-027.1
def test_ac_027_1_brasil_orchestrator_lista_os_3_colaboradores():
    raiz = os.path.join(os.path.dirname(__file__), "..", "..", "..", "agents")
    d = yaml.safe_load(open(os.path.join(raiz, "brasil_orchestrator.yaml"), encoding="utf-8"))
    assert d["collaborators"] == ["monitoring_agent", "classification_agent", "brasil_news_agent"]
    n = yaml.safe_load(open(os.path.join(raiz, "brasil_news_agent.yaml"), encoding="utf-8"))
    assert n["tools"] == ["br_noticias", "br_salvar_eventos"]


class ClienteFalso:
    """Imita client.beta.messages.create: 1º turno pede a ferramenta, 2º termina."""
    def __init__(self, recusar=False):
        self.chamadas = []
        self.recusar = recusar
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.chamadas.append(kw)
        if self.recusar:
            return SimpleNamespace(stop_reason="refusal", content=[])
        if "tools" in kw and len(self.chamadas) == 1:
            uso = SimpleNamespace(type="tool_use", id="t1", name="executar_ingestao", input={"fontes": ["cemaden"]})
            return SimpleNamespace(stop_reason="tool_use", content=[uso])
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Feito.")])


# AC-028.1
def test_ac_028_1_local_e_claude_devolvem_o_mesmo_formato_de_relatorio(api):
    _, rotas = api
    fontes = {"cemaden": lambda: [ev("cemaden-1", -30.03, -51.22)]}
    loc = orquestracao.executar(rotas.CFG, "brasil_orchestrator", provedor=LocalProvedor(rotas.CFG, fontes=fontes))
    cli = ClienteFalso()
    cla = orquestracao.executar(rotas.CFG, "brasil_orchestrator", provedor=ClaudeProvedor(rotas.CFG, cliente=cli, fontes=fontes))
    assert cla.provedor == "claude" and loc.provedor == "local"
    assert set(loc.dados) == set(cla.dados) and cla.dados["fontes"] == loc.dados["fontes"] == {"cemaden": {"ok": True, "eventos": 1}}
    primeira = cli.chamadas[0]
    assert primeira["model"] == "claude-sonnet-5-5" and primeira["tools"][0]["strict"] is True
    assert "tool_choice" not in primeira and primeira["fallbacks"] == "default"
    assert "Crisis Monitor" in primeira["system"] or "Dash Brasil" in primeira["system"]


# AC-029.1
def test_ac_029_1_claude_sem_chave_cai_para_local_e_avisa(api, monkeypatch, capsys):
    _, rotas = api
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    fontes = {"cemaden": lambda: [ev("cemaden-1", -30.03, -51.22)]}
    r = orquestracao.executar(rotas.CFG, "brasil_orchestrator", provedor=ClaudeProvedor(rotas.CFG, fontes=fontes),
                              local=LocalProvedor(rotas.CFG, fontes=fontes))
    assert r.provedor == "local" and r.dados["gravadas"] == 1
    assert "claude indisponível: sem ANTHROPIC_API_KEY; usando local" in capsys.readouterr().out
    assert r.avisos == ["claude indisponível: sem ANTHROPIC_API_KEY; usando local"]


def test_fr029_recusa_e_watsonx_sem_credencial_tambem_caem_para_local(api, monkeypatch):
    from middleware.brasil.orquestracao.watsonx import WatsonxProvedor
    _, rotas = api
    ctx = {"plano": {}}
    r = orquestracao.executar(rotas.CFG, "assistant_agent", "plano", ctx, provedor=ClaudeProvedor(rotas.CFG, cliente=ClienteFalso(recusar=True)))
    assert r.provedor == "local" and "recusou" in r.avisos[0]
    monkeypatch.delenv("WO_API_KEY", raising=False)
    r = orquestracao.executar(rotas.CFG, "assistant_agent", "plano", ctx, provedor=WatsonxProvedor(rotas.CFG))
    assert r.provedor == "local" and "sem WO_API_KEY" in r.avisos[0]


def test_fr028_provedores_registrados_batem_com_a_config():
    from middleware.brasil.config import ORQUESTRADORES
    assert set(orquestracao.PROVEDORES) == set(ORQUESTRADORES)


def preparar(cli, rotas):
    fontes = {"cemaden": lambda: [ev("cemaden-poa", -30.03, -51.22, 4), ev("cemaden-sb", -28.75, -55.8, 3)],
              "inpe": lambda: [ev("inpe-am", -3.2, -52.2, 5, fonte="inpe", tipo="wildfire", municipio_ibge=1500602,
                                 visto_em=AGORA.isoformat())]}
    ingestao.executar(rotas.CFG, fontes=fontes, agora=AGORA)
    vol = cli.post("/brasil/dev/usuario/voluntario").json()["id"]  # Porto Alegre, primeiros socorros + logística
    ong = cli.post("/brasil/dev/usuario/ong").json()["id"]
    return vol, ong


# AC-030.1
def test_ac_030_1_chat_do_voluntario_recomenda_crises_proximas_compativeis(api):
    cli, rotas = api
    vol, _ = preparar(cli, rotas)
    r = cli.post("/brasil/chat", json={"mensagem": "onde posso ajudar?"}, headers=como(vol)).json()
    ids = [c["id"] for c in r["dados"]["crises"]]
    assert r["provedor"] == "local" and ids[0] == "cemaden-poa" and len(ids) <= 10
    dist = [c["distancia_km"] for c in r["dados"]["crises"]]
    assert dist == sorted(dist)
    # V1-16: o botão que existe é Inscrever-se (popup do mapa e etapa do Começar); "Quero ajudar" não existe
    assert "Inscrever-se" in r["texto"] and "Quero ajudar" not in r["texto"]


# AC-031.1
def test_ac_031_1_chat_da_ong_monta_o_plano_estruturado(api):
    cli, rotas = api
    _, ong = preparar(cli, rotas)
    r = cli.post("/brasil/chat", json={"mensagem": "plano", "crisis_id": "cemaden-sb"}, headers=como(ong)).json()
    for parte in ("Resumo da necessidade", "Habilidades necessárias", "Número de voluntários recomendado", "Urgência", "Descrição da campanha"):
        assert parte in r["texto"]


# AC-032.1
def test_ac_032_1_matching_so_com_voluntarios_no_brasil(api):
    cli, rotas = api
    _, ong = preparar(cli, rotas)
    conn = sqlite3.connect(rotas.CFG.db_path)
    for i, (lat, lon) in enumerate([(-30.05, -51.2), (-29.7, -51.1), (-31.7, -52.3), (-34.6, -58.38)]):  # 3 RS, 1 Buenos Aires
        conn.execute("INSERT INTO users (email, password_hash, role, name, skills, lat, lon, radius_km) VALUES (?,?,?,?,?,?,?,?)",
                     (f"m{i}@t.br", "x", "volunteer", f"M{i}", '["resgate"]', lat, lon, 1500))
    conn.commit(); conn.close()
    res = cli.get("/brasil/crises/cemaden-poa/matching", headers=como(ong)).json()
    nomes = [m["name"] for m in res]
    assert "M3" not in nomes and {"M0", "M1", "M2"} <= set(nomes)
    assert [m["score"] for m in res] == sorted([m["score"] for m in res], reverse=True)


# AC-035.1
def test_ac_035_1_notificacoes_vao_para_a_fila(api):
    cli, rotas = api
    _, ong = preparar(cli, rotas)
    conn = sqlite3.connect(rotas.CFG.db_path)
    for i in range(3):
        conn.execute("INSERT INTO users (email, password_hash, role, name, skills, lat, lon, radius_km) VALUES (?,?,?,?,?,?,?,?)",
                     (f"n{i}@t.br", "x", "volunteer", f"N{i}", '["resgate"]', -30.0, -51.2, 1000))
    conn.execute("UPDATE users SET available=0 WHERE email='voluntario@teste.brasil'")
    conn.commit(); conn.close()
    r = cli.post("/brasil/crises/cemaden-sb/notificar", json={"limite": 3}, headers=como(ong)).json()
    assert r["modo"] == "fila" and r["matches"] == 3 and r["enfileiradas"] == 3 and r["enviadas"] == 0  # sev 3: só Telegram
    assert len(cli.get("/brasil/notificacoes", headers=como(cli.post("/brasil/dev/usuario/admin").json()["id"])).json()) == 3


# AC-033.1
def test_ac_033_1_distribuicao_aponta_lacuna_redundancia_e_sugestao(api):
    cli, rotas = api
    vol, ong = preparar(cli, rotas)
    conn = sqlite3.connect(rotas.CFG.db_path)
    ids = []
    for i in range(10):
        ids.append(conn.execute("INSERT INTO users (email, password_hash, role, name, lat, lon) VALUES (?,?,?,?,?,?)",
                                (f"d{i}@t.br", "x", "volunteer", f"D{i}", -28.7, -55.8)).lastrowid)
    conn.commit(); conn.close()
    cid = cli.post("/brasil/campanhas", json={"title": "Apoio SB", "crisis_id": "cemaden-sb", "target_volunteers": 4}, headers=como(ong)).json()["id"]
    for v in ids:
        cli.post(f"/brasil/campanhas/{cid}/voluntarios", json={"volunteer_id": v}, headers=como(ong))
    d = cli.get("/brasil/distribuicao", headers=como(cli.post("/brasil/dev/usuario/admin").json()["id"])).json()
    assert [x["crisis_id"] for x in d["redundancias"]] == ["cemaden-sb"]
    assert "cemaden-poa" in [x["crisis_id"] for x in d["lacunas"]]  # sev 4 sem ninguém
    assert any(s["de"] == "cemaden-sb" and s["para"] == "cemaden-poa" for s in d["sugestoes"])


# AC-034.1
def test_ac_034_1_altamira_com_4_dias_de_queimada_aparece_nas_previsoes(api):
    cli, rotas = api
    for dia in range(4):
        t = AGORA - timedelta(days=dia * 3)
        ingestao.executar(rotas.CFG, fontes={"inpe": lambda t=t: [ev("inpe-1500602", -3.2, -52.2, 4, fonte="inpe", tipo="wildfire",
                                                                     municipio_ibge=1500602, visto_em=t.isoformat())]}, agora=t)
    prev = assistentes.previsoes(rotas.CFG, agora=AGORA)
    assert [(p["municipio"], p["tipo"], p["dias_com_crise"]) for p in prev] == [("Altamira", "wildfire", 4)]
    r = cli.get("/brasil/previsoes", headers=como(cli.post("/brasil/dev/usuario/admin").json()["id"])).json()
    assert r["provedor"] == "local"


# ── correções de 29/12 (G8): assistente da voluntária, matching da ONG, previsões e decisão de notícia ──
def _sql(cfg, comando, *args):
    conn = sqlite3.connect(cfg.db_path)
    conn.execute(comando, args)
    conn.commit()
    conn.close()


def _crise(cfg, cid):
    conn = sqlite3.connect(cfg.db_path)
    conn.row_factory = sqlite3.Row
    r = dict(conn.execute("SELECT verificacao, severity, expira_em FROM crises WHERE id=?", (cid,)).fetchone())
    conn.close()
    return r


def test_v1_1_chat_so_recomenda_crises_no_raio_da_voluntaria(api):
    """V1-1: a voluntária de teste está em Porto Alegre com raio 300. São Borja (~465 km) e Altamira (~3000 km) ficam
    de fora, e o texto diz o raio em vez de 'perto de você'."""
    cli, rotas = api
    vol, _ = preparar(cli, rotas)
    r = cli.post("/brasil/chat", json={"mensagem": "onde posso ajudar?"}, headers=como(vol)).json()
    crises = r["dados"]["crises"]
    assert [c["id"] for c in crises] == ["cemaden-poa"]
    assert all(c["distancia_km"] <= 300 for c in crises)
    assert r["texto"].startswith("Encontrei 1 crise ativa no seu raio (até 300 km) onde suas habilidades ajudam:")
    assert "perto de você" not in r["texto"]


def test_v1_1_raio_vazio_usa_500_como_o_comecar(api):
    cli, rotas = api
    vol, _ = preparar(cli, rotas)
    _sql(rotas.CFG, "UPDATE users SET radius_km=NULL WHERE id=?", vol)
    r = cli.post("/brasil/chat", json={"mensagem": "oi"}, headers=como(vol)).json()
    assert [c["id"] for c in r["dados"]["crises"]] == ["cemaden-poa", "cemaden-sb"]
    assert "Encontrei 2 crises ativas no seu raio (até 500 km)" in r["texto"]


def test_v1_1_sem_local_pede_onde_voce_esta_sem_calcular_distancia(api):
    cli, rotas = api
    vol, _ = preparar(cli, rotas)
    _sql(rotas.CFG, "UPDATE users SET lat=0, lon=0 WHERE id=?", vol)
    r = cli.post("/brasil/chat", json={"mensagem": "oi"}, headers=como(vol)).json()
    assert r["dados"]["crises"] == [] and r["dados"]["sem_local"] is True
    assert r["texto"] == "Preencha “Onde você está?” no Começar para eu indicar crises perto de você."


def test_v1_1_sem_habilidades_nao_fala_em_habilidades(api):
    cli, rotas = api
    vol, _ = preparar(cli, rotas)
    _sql(rotas.CFG, "UPDATE users SET skills='[]' WHERE id=?", vol)
    r = cli.post("/brasil/chat", json={"mensagem": "oi"}, headers=como(vol)).json()
    assert [c["id"] for c in r["dados"]["crises"]] == ["cemaden-poa"]
    assert r["texto"].startswith("Encontrei 1 crise ativa no seu raio (até 300 km):")
    assert "habilidades" not in r["texto"]


def test_v1_1_nenhuma_crise_no_raio_diz_o_raio(api):
    cli, rotas = api
    vol, _ = preparar(cli, rotas)
    _sql(rotas.CFG, "UPDATE users SET radius_km=50, lat=-15.79, lon=-47.88 WHERE id=?", vol)  # Brasília, longe de tudo
    texto = cli.post("/brasil/chat", json={"mensagem": "oi"}, headers=como(vol)).json()["texto"]
    assert texto == ("Nenhuma crise ativa a até 50 km compatível com suas habilidades agora. "
                     "Aumente o raio no Começar ou volte mais tarde.")
    _sql(rotas.CFG, "UPDATE users SET skills='[]' WHERE id=?", vol)
    texto = cli.post("/brasil/chat", json={"mensagem": "oi"}, headers=como(vol)).json()["texto"]
    assert texto == "Nenhuma crise ativa a até 50 km agora. Aumente o raio no Começar ou volte mais tarde."


def test_v1_3_noticia_nao_verificada_no_raio_vem_marcada_no_assistente(api):
    """V1-3 (parte do assistente) e princípio 3 do PRODUCT.md: crise de notícia não verificada nunca parece oficial."""
    cli, rotas = api
    vol, _ = preparar(cli, rotas)
    ingestao.executar(rotas.CFG, fontes={"noticias": lambda: [ev("noticia-poa", -30.0, -51.15, 3, fonte="noticias",
                                                                  tipo="hydrological", verificacao="nao_verificada")]},
                      agora=AGORA)
    r = cli.post("/brasil/chat", json={"mensagem": "oi"}, headers=como(vol)).json()
    [nv] = [c for c in r["dados"]["crises"] if c["id"] == "noticia-poa"]
    assert nv["verificacao"] == "nao_verificada"
    [linha] = [x for x in r["texto"].splitlines() if x.startswith("• noticia-poa")]
    assert "— notícia não verificada" in linha
    [oficial] = [x for x in r["texto"].splitlines() if x.startswith("• cemaden-poa")]
    assert "não verificada" not in oficial


def test_o1_1_matching_da_ong_nao_leva_contato_nem_local_do_voluntario(api):
    cli, rotas = api
    _, ong = preparar(cli, rotas)
    _sql(rotas.CFG, "UPDATE users SET phone='+55 51 99999-0000', telegram_id=123456789 WHERE email='voluntario@teste.brasil'")
    res = cli.get("/brasil/crises/cemaden-poa/matching", headers=como(ong)).json()
    assert res, "a voluntária de POA entra no matching"
    for m in res:
        assert set(m) == {"volunteer_id", "name", "distancia_km", "score", "skills", "habilidades_comuns", "historico",
                          "avisado_24h"}
    # o notificador continua recebendo o contato pela função, dentro da API
    [interno] = [m for m in assistentes.matching(rotas.CFG, "cemaden-poa") if m["name"] == "Voluntária de Teste"]
    assert interno["telegram_id"] == 123456789 and interno["phone"] == "+55 51 99999-0000"


def test_o1_15_descricao_da_campanha_com_o_artigo_certo(api):
    _, rotas = api
    ingestao.executar(rotas.CFG, fontes={"cemaden": lambda: [ev("cemaden-poa", -30.03, -51.22, 4)],
                                         "inpe": lambda: [ev("inpe-am", -3.2, -52.2, 5, fonte="inpe", tipo="wildfire",
                                                             municipio_ibge=1500602, visto_em=AGORA.isoformat())]},
                      agora=AGORA)
    assert "Campanha de apoio ao evento meteorológico em " in assistentes.plano_campanha(rotas.CFG, "cemaden-poa")["descricao"]
    assert "Campanha de apoio à queimada em Altamira (PA)." in assistentes.plano_campanha(rotas.CFG, "inpe-am")["descricao"]
    assert set(assistentes.APOIO) == set(assistentes.HABILIDADES_POR_TIPO)
    assert all(v.startswith(("ao ", "à ")) for v in assistentes.APOIO.values())
    assert assistentes.APOIO["seismic"] == "ao sismo" and assistentes.APOIO["drought"] == "à seca"


def test_o1_14_falta_1_pessoa_no_singular():
    base = {"crise_ativa": True, "sev_atual": 3, "sev_inicio": 3, "meta": 10, "confirmados": 0, "aguardando": 9,
            "sem_resposta": [], "descobertas": []}
    assert assistentes.proximo_passo(base | {"recomendados": [{"volunteer_id": 7}]})["titulo"] == "Falta 1 pessoa."
    assert assistentes.proximo_passo(base | {"recomendados": []})["titulo"] == "Falta 1 pessoa."
    assert assistentes.proximo_passo(base | {"aguardando": 7, "recomendados": []})["titulo"] == "Faltam 3 pessoas."


# AD1-1: a decisão de uma notícia vale uma vez; quem decide a partir de um estado velho recebe 409
DECIDIDA = "Essa notícia já foi decidida em outra tela."


def test_ad1_1_descartada_em_outra_tela_nao_volta_como_confirmada(api):
    cli, rotas = api
    cid = gravar_noticia(rotas.CFG)
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    url = f"/brasil/crises/{cid}/verificacao"
    assert cli.put(url, json={"acao": "descartar", "de": "nao_verificada"}, headers=como(admin)).status_code == 200
    r = cli.put(url, json={"acao": "confirmar", "de": "nao_verificada"}, headers=como(admin))
    assert r.status_code == 409 and r.json()["detail"] == DECIDIDA
    r = cli.put(url, json={"acao": "confirmar"}, headers=como(admin))  # cliente antigo, sem "de": a mesma recusa
    assert r.status_code == 409 and r.json()["detail"] == DECIDIDA
    assert _crise(rotas.CFG, cid)["verificacao"] == "descartada"
    assert cid not in [c["id"] for c in ingestao.crises_ativas(rotas.CFG, AGORA)]


def test_ad1_1_confirmar_duas_vezes_conta_uma(api):
    cli, rotas = api
    cid = gravar_noticia(rotas.CFG)
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    url = f"/brasil/crises/{cid}/verificacao"
    assert cli.put(url, json={"acao": "confirmar", "severity": 5, "de": "nao_verificada"}, headers=como(admin)).status_code == 200
    antes = _crise(rotas.CFG, cid)
    r = cli.put(url, json={"acao": "confirmar", "severity": 2, "de": "nao_verificada"}, headers=como(admin))
    assert r.status_code == 409 and r.json()["detail"] == DECIDIDA
    r = cli.put(url, json={"acao": "confirmar", "severity": 2, "de": "verificada"}, headers=como(admin))
    assert r.status_code == 409 and r.json()["detail"] == DECIDIDA  # confirmar exige notícia ainda não verificada
    assert _crise(rotas.CFG, cid) == antes and antes["severity"] == 5


def test_ad1_1_descartar_a_confirmada_com_de_explicito_continua_possivel(api):
    """ADR 0004: o admin continua podendo descartar antes. Pede o estado atual ('de': 'verificada')."""
    cli, rotas = api
    cid = gravar_noticia(rotas.CFG)
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    url = f"/brasil/crises/{cid}/verificacao"
    assert cli.put(url, json={"acao": "confirmar"}, headers=como(admin)).status_code == 200  # sem "de", como hoje
    r = cli.put(url, json={"acao": "descartar"}, headers=como(admin))  # sem "de" vale nao_verificada: a aba velha
    assert r.status_code == 409 and _crise(rotas.CFG, cid)["verificacao"] == "verificada"
    r = cli.put(url, json={"acao": "descartar", "de": "verificada"}, headers=como(admin))
    assert r.status_code == 200 and r.json()["verificacao"] == "descartada"
    assert cli.put(url, json={"acao": "descartar", "de": "descartada"}, headers=como(admin)).status_code == 422


def test_ad1_1_crise_oficial_nao_passa_por_confirmacao(api):
    cli, rotas = api
    preparar(cli, rotas)
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    for cid in ("inpe-am", "cemaden-poa"):
        antes = _crise(rotas.CFG, cid)
        for acao in ("confirmar", "descartar"):
            r = cli.put(f"/brasil/crises/{cid}/verificacao", json={"acao": acao}, headers=como(admin))
            assert r.status_code == 409 and r.json()["detail"] == "Só crise de notícia passa por confirmação."
        assert _crise(rotas.CFG, cid) == antes
    assert cli.put("/brasil/crises/nao-existe/verificacao", json={"acao": "confirmar"}, headers=como(admin)).status_code == 404


# AD1-2, AD1-7 e AD1-8: previsões
def _tres_dias(cfg, fonte, evento):
    for d in (2, 1, 0):
        t = AGORA - timedelta(days=d)
        ingestao.executar(cfg, fontes={fonte: lambda t=t: [dict(evento, visto_em=t.isoformat())]}, agora=t,
                          expirar_ausentes=False)


def test_ad1_2_previsao_nao_conta_noticia_descartada_nem_nao_verificada(api):
    cli, rotas = api
    admin = cli.post("/brasil/dev/usuario/admin").json()["id"]
    # notícia não verificada em Recife, vista em 3 dias
    _tres_dias(rotas.CFG, "noticias", ev("noticia-recife", -8.05, -34.9, 3, fonte="noticias", tipo="hydrological",
                                         verificacao="nao_verificada", municipio_ibge=2611606))
    # notícia em Porto Alegre descartada no 1º dia; a fonte segue listando e o histórico congelado continua (ADR 0004)
    noticia_poa = ev("noticia-poa", -30.03, -51.22, 3, fonte="noticias", tipo="hydrological", verificacao="nao_verificada",
                     municipio_ibge=4314902)
    t = AGORA - timedelta(days=2)
    ingestao.executar(rotas.CFG, fontes={"noticias": lambda: [dict(noticia_poa, visto_em=t.isoformat())]}, agora=t)
    assert cli.put("/brasil/crises/noticia-poa/verificacao", json={"acao": "descartar"}, headers=como(admin)).status_code == 200
    for d in (1, 0):
        t = AGORA - timedelta(days=d)
        ingestao.executar(rotas.CFG, fontes={"noticias": lambda t=t: [dict(noticia_poa, visto_em=t.isoformat())]}, agora=t)
    conn = sqlite3.connect(rotas.CFG.db_path)
    dias = dict(conn.execute("SELECT crisis_id, COUNT(*) FROM classifications_log GROUP BY crisis_id").fetchall())
    conn.close()
    assert dias == {"noticia-recife": 3, "noticia-poa": 3}  # o histórico continua sendo gravado
    # uma fonte oficial no mesmo período entra
    _tres_dias(rotas.CFG, "cemaden", ev("cemaden-poa", -30.03, -51.22, 4, municipio_ibge=4314902))
    prev = assistentes.previsoes(rotas.CFG, agora=AGORA)
    assert [(p["municipio"], p["tipo"]) for p in prev] == [("Porto Alegre", "meteorological")]


def test_ad1_7_previsao_traz_o_tipo_em_portugues():
    assert assistentes.ROTULO_TIPO == {
        "wildfire": "Queimada", "meteorological": "Meteorológico", "hydrological": "Hidrológico", "geological": "Geológico",
        "seismic": "Sísmico", "drought": "Seca", "humanitarian": "Humanitário", "conflict": "Conflito", "sanitary": "Sanitário"}


def test_ad1_7_linha_da_previsao_tem_tipo_nome(api):
    _, rotas = api
    for dia in range(4):
        t = AGORA - timedelta(days=dia * 3)
        ingestao.executar(rotas.CFG, fontes={"inpe": lambda t=t: [ev("inpe-1500602", -3.2, -52.2, 4, fonte="inpe", tipo="wildfire",
                                                                     municipio_ibge=1500602, visto_em=t.isoformat())]}, agora=t)
    [p] = assistentes.previsoes(rotas.CFG, agora=AGORA)
    assert p["tipo"] == "wildfire" and p["tipo_nome"] == "Queimada"
    assert p["acao"] == "Preparar resposta à queimada: pré-cadastrar voluntários e insumos na região."


def test_ad1_8_texto_local_conta_municipios_distintos():
    linha = {"municipio": "Pelotas", "uf": "RS", "tipo": "hydrological"}
    prev = [linha | {"municipio_ibge": 4314407}, linha | {"municipio_ibge": 4314407, "tipo": "meteorological"},
            linha | {"municipio_ibge": 4314902}]
    texto = LocalProvedor(None).executar("prediction_agent", "", {"previsoes": prev}).texto
    assert texto == "2 municípios com risco de nova crise nos próximos 7–30 dias, pela recorrência dos últimos 30 dias."
    texto = LocalProvedor(None).executar("prediction_agent", "", {"previsoes": prev[:2]}).texto
    assert texto == "1 município com risco de nova crise nos próximos 7–30 dias, pela recorrência dos últimos 30 dias."
