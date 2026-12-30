"""Fontes de dados na tela do admin (ADR 0028): monitorar, testar, pausar, acrescentar e remover. Sem rede: `baixar` é trocado,
e os testes dele trocam o DNS e a conexão."""
import gzip
import ipaddress
import json
import socket
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from middleware.brasil import db, fontes, ingestao, noticias
from token_api import identidade

URL = "https://jornal.exemplo.com.br/rss.xml"
RSS = """<rss><channel>
<item><title>Enchente deixa desabrigados em Porto Alegre, RS</title><link>https://jornal.exemplo.com.br/a</link></item>
<item><title>Enchente deixa desabrigados em Caxias do Sul, RS</title><link>https://outro-site.exemplo.org/b</link></item>
<item><title>Time vence em Pelotas</title><link>https://jornal.exemplo.com.br/c</link></item></channel></rss>""".encode()


def ponto(titulo, lon, lat, **props):
    return {"type": "Feature", "properties": {"title": titulo, **props}, "geometry": {"type": "Point", "coordinates": [lon, lat]}}


GEO = {"type": "FeatureCollection", "features": [ponto("Alagamento fictício", -51.22, -30.03, severity=5, url="javascript:alert(1)"),
                                                 ponto("Fora do Brasil", 2.35, 48.85), ponto("", -51.2, -30.0)]}


@pytest.fixture
def cena(api, monkeypatch):
    cli, rotas = api
    conteudo = {"corpo": RSS}
    monkeypatch.setattr(fontes, "baixar", lambda url: conteudo["corpo"])
    adm = identidade(cli.post("/brasil/dev/usuario/admin").json()["id"])
    return cli, rotas.CFG, adm, conteudo


def adicionar(cli, adm, tipo="rss", url=URL, **kw):
    r = cli.post("/brasil/admin/fontes", json={"nome": "Jornal Fictício", "tipo": tipo, "url": url, **kw}, headers=adm)
    assert r.status_code == 200, r.text
    return r.json()[-1]


def no_mapa(cli, adm, fonte):
    return cli.get("/brasil/crises", params={"fonte": fonte}, headers=adm).json()


def test_so_o_admin_e_as_do_sistema_aparecem_ativas(cena):
    cli, _, adm, _ = cena
    lista = cli.get("/brasil/admin/fontes", headers=adm).json()
    assert [f["fonte"] for f in lista] == list(ingestao.FONTES_BR + ingestao.FONTES_GLOBAIS)
    assert all(f["estado"] == "ativa" and f["ok"] is None for f in lista)
    ong = identidade(cli.post("/brasil/dev/usuario/ong").json()["id"])
    corpo = {"nome": "Jornal", "tipo": "rss", "url": URL}
    for metodo, rota, j in [("GET", "", None), ("POST", "", corpo), ("POST", "/previa", corpo), ("POST", "/inpe/testar", None),
                            ("PUT", "/inpe", {"estado": "pausada"}), ("DELETE", "/rss-1", None)]:
        assert cli.request(metodo, f"/brasil/admin/fontes{rota}", json=j, headers=ong).status_code == 403, (metodo, rota)


def test_pausar_tira_do_mapa_na_hora_e_da_coleta_e_reativar_traz_de_volta(cena):
    cli, cfg, adm, _ = cena
    evento = {"id": "x1", "source": "usgs", "title": "Sismo fictício", "lat": -30.03, "lon": -51.2, "severity": 3}
    ingestao.executar(cfg, {"usgs": lambda: [dict(evento)]})
    assert len(no_mapa(cli, adm, "usgs")) == 1
    r = cli.put("/brasil/admin/fontes/usgs", json={"estado": "pausada"}, headers=adm).json()
    assert next(f for f in r if f["fonte"] == "usgs")["estado"] == "pausada"
    assert no_mapa(cli, adm, "usgs") == [] and ingestao.status(cfg) == []
    assert "usgs" not in fontes.ligadas(cfg, {"usgs": None, "inpe": None})
    conn = db.conectar(cfg)
    assert conn.execute("SELECT COUNT(*) FROM crises WHERE source='usgs'").fetchone()[0] == 1  # nada é apagado
    conn.close()
    cli.put("/brasil/admin/fontes/usgs", json={"estado": "ativa"}, headers=adm)
    assert len(no_mapa(cli, adm, "usgs")) == 1
    assert cli.delete("/brasil/admin/fontes/usgs", headers=adm).status_code == 409
    # pausada por muito tempo: a crise velha não volta sozinha, só se a coleta a trouxer de novo
    conn = db.conectar(cfg)
    conn.execute("UPDATE crises SET visto_em='2026-01-01T00:00:00+00:00'")
    conn.commit()
    conn.close()
    for estado in ("pausada", "ativa"):
        cli.put("/brasil/admin/fontes/usgs", json={"estado": estado}, headers=adm)
    assert no_mapa(cli, adm, "usgs") == []
    ingestao.executar(cfg, {"usgs": lambda: [dict(evento)]})
    assert len(no_mapa(cli, adm, "usgs")) == 1
    assert cli.put("/brasil/admin/fontes/nao-existe", json={"estado": "pausada"}, headers=adm).status_code == 404


def test_todas_pausadas_nao_coleta_nada(cena, monkeypatch):
    cli, cfg, adm, _ = cena
    monkeypatch.setattr(ingestao, "fontes_padrao", lambda: {"usgs": lambda: pytest.fail("fonte pausada foi lida")})
    cli.put("/brasil/admin/fontes/usgs", json={"estado": "pausada"}, headers=adm)
    assert ingestao.executar(cfg)["fontes"] == {}


def test_rss_previa_nao_grava_e_adicionar_poe_no_mapa_como_nao_verificada(cena):
    cli, cfg, adm, _ = cena
    p = cli.post("/brasil/admin/fontes/previa", json={"tipo": "rss", "url": URL}, headers=adm).json()
    # a de outro site e a que não é desastre ficam de fora
    assert p == {"crises": 1, "exemplos": [{"titulo": "Enchente deixa desabrigados em Porto Alegre, RS", "municipio": "Porto Alegre", "uf": "RS"}]}
    assert len(cli.get("/brasil/admin/fontes", headers=adm).json()) == 15 and cli.get("/brasil/crises", headers=adm).json() == []
    f = adicionar(cli, adm)
    assert (f["nome"], f["tipo"], f["ok"], f["no_mapa"]) == ("Jornal Fictício", "rss", True, 1)
    [c] = no_mapa(cli, adm, f["fonte"])
    assert c["verificacao"] == "nao_verificada" and c["severity"] == 3 and c["fonte_nome"] == "Jornal Fictício"
    assert [x["id"] for x in cli.get("/brasil/crises/nao-verificadas", headers=adm).json()] == [c["id"]]
    assert cli.post("/brasil/admin/fontes", json={"nome": "Outra", "tipo": "rss", "url": URL}, headers=adm).status_code == 409


def test_fonte_acrescentada_nao_esconde_a_noticia_do_sistema(cena):
    cli, cfg, adm, _ = cena
    [c] = no_mapa(cli, adm, adicionar(cli, adm)["fonte"])
    agora = datetime.now(timezone.utc)
    noticia = [{"municipio_ibge": c["municipio_ibge"], "crisis_type": c["crisis_type"]}]
    assert noticias.ja_coberto_por_api(cfg, noticia, agora) == noticia  # ainda não verificada
    cli.put(f"/brasil/crises/{c['id']}/verificacao", json={"acao": "descartar"}, headers=adm)
    assert noticias.ja_coberto_por_api(cfg, noticia, agora) == noticia
    cli.put(f"/brasil/crises/{c['id']}/verificacao", json={"acao": "confirmar"}, headers=adm)
    assert noticias.ja_coberto_por_api(cfg, noticia, agora) == []


def test_noticia_de_fonte_acrescentada_sai_em_sete_dias(cena):
    cli, cfg, adm, _ = cena
    f = adicionar(cli, adm)["fonte"]
    em = lambda dias: [c["source"] for c in ingestao.crises_ativas(cfg, datetime.now(timezone.utc) + timedelta(days=dias))]
    assert em(6) == [f] and em(8) == []


def test_item_ruim_do_feed_nao_derruba_os_outros(cena):
    cli, _, adm, conteudo = cena
    conteudo["corpo"] = RSS.replace(b"https://outro-site.exemplo.org/b", b"https://[x")
    assert cli.post("/brasil/admin/fontes/previa", json={"tipo": "rss", "url": URL}, headers=adm).json()["crises"] == 1
    assert cli.post("/brasil/admin/fontes", json={"nome": "   ", "tipo": "rss", "url": URL}, headers=adm).status_code == 422


def test_dominio_do_feed():
    casos = {"https://feeds.folha.uol.com.br/x": "folha.uol.com.br", "https://www.exemplo.com/x": "exemplo.com",
             "https://rss.com.br/x": "rss.com.br", "https://rss.com/x": "rss.com"}
    assert {u: fontes._dominio(u) for u in casos} == casos


def test_geojson_mundial_le_os_do_brasil_ate_o_limite():
    longe = [ponto("Longe", 100, 50)] * 5000
    corpo = lambda feicoes: json.dumps({"features": feicoes}).encode()
    assert len(fontes.ler_geojson("geo-1", "drought", corpo([*longe, ponto("Aqui", -51.2, -30, severity=float("nan"))]))) == 1
    assert fontes.ler_geojson("geo-1", "drought", corpo(longe)) == []
    with pytest.raises(fontes.FonteInvalida, match="mais de 1000"):
        fontes.ler_geojson("geo-1", "drought", corpo([ponto(f"P{i}", -51.2, -30) for i in range(1001)]))
    with pytest.raises(fontes.FonteInvalida, match="lugar e título"):
        fontes.ler_geojson("geo-1", "drought", b'{"features": [{"properties": {"title": "x"}, "geometry": {"type": "Point", "coordinates": [1' + b"0" * 400 + b', 1]}}]}')


def test_feicao_estranha_nao_derruba_o_arquivo():
    grande = ponto("Grande", -51.2, -30, severity=10 ** 400)
    corpo = json.dumps({"features": [grande, ponto("Torto \ud800", -51.2, -30.1)]}).encode()
    a, b = fontes.ler_geojson("geo-1", "drought", corpo)
    assert a["severity"] == 3 and b["title"] == "Torto ?"


def test_meio_do_poligono_nao_conta_o_primeiro_ponto_duas_vezes():
    anel = [[0, 0], [0, 4], [4, 4], [4, 0], [0, 0]]
    assert fontes._ponto({"type": "Polygon", "coordinates": [anel]}) == (2, 2)
    assert fontes._ponto({"type": "MultiPolygon", "coordinates": [[anel]]}) == (2, 2)


def test_reativar_fonte_que_ja_estava_ativa_nao_tira_crises_do_mapa(cena):
    cli, cfg, adm, _ = cena
    ingestao.executar(cfg, {"usgs": lambda: [{"id": "x1", "source": "usgs", "title": "Sismo fictício", "lat": -30.03, "lon": -51.2, "severity": 3}]})
    conn = db.conectar(cfg)
    conn.execute("UPDATE crises SET visto_em='2026-01-01T00:00:00+00:00'")
    conn.commit()
    conn.close()
    cli.put("/brasil/admin/fontes/usgs", json={"estado": "ativa"}, headers=adm)
    assert len(no_mapa(cli, adm, "usgs")) == 1


def test_prazo_que_acaba_durante_a_conexao_tambem_corta(monkeypatch):
    conexao = fontes._Conexao("lento.exemplo.com", "93.184.215.14", 1)
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: conexao.cortar())
    monkeypatch.setattr(conexao._context, "wrap_socket", lambda sock, **k: None, raising=False)
    with pytest.raises(TimeoutError):
        conexao.connect()


def test_site_que_pinga_o_cabecalho_e_cortado_no_prazo_total(monkeypatch):
    servidor = socket.create_server(("127.0.0.1", 0))

    def pingar():
        c, _ = servidor.accept()
        try:
            while True:
                c.sendall(b"x")
                time.sleep(0.05)
        except OSError:
            c.close()

    threading.Thread(target=pingar, daemon=True).start()

    class SemTls(fontes._Conexao):
        def connect(self):
            self.sock = socket.create_connection(servidor.getsockname(), self.timeout)

    monkeypatch.setattr(fontes, "_ip_publico", lambda host: "93.184.215.14")
    monkeypatch.setattr(fontes, "_Conexao", SemTls)
    monkeypatch.setattr(fontes, "MAXIMO_SEGUNDOS", 0.5)
    inicio = time.monotonic()
    with pytest.raises(fontes.FonteInvalida, match="demorou demais"):
        fontes.baixar("https://lento.exemplo.com/")
    assert time.monotonic() - inicio < 5
    servidor.close()


def test_remover_tira_do_mapa_e_da_coleta_e_nao_volta(cena):
    cli, cfg, adm, _ = cena
    f = adicionar(cli, adm)["fonte"]
    assert f in fontes.ligadas(cfg, {})
    assert f not in [x["fonte"] for x in cli.delete(f"/brasil/admin/fontes/{f}", headers=adm).json()]
    assert no_mapa(cli, adm, f) == [] and fontes.ligadas(cfg, {}) == {}
    assert cli.put(f"/brasil/admin/fontes/{f}", json={"estado": "ativa"}, headers=adm).status_code == 404
    assert adicionar(cli, adm)["fonte"] != f  # o mesmo endereço pode voltar, como fonte nova


def test_geojson_so_no_brasil_com_teto_de_severidade_e_link_seguro(cena):
    cli, cfg, adm, conteudo = cena
    conteudo["corpo"] = json.dumps(GEO).encode()
    sem_tipo = {"tipo": "geojson", "url": URL}
    assert cli.post("/brasil/admin/fontes/previa", json=sem_tipo, headers=adm).status_code == 422
    f = adicionar(cli, adm, "geojson", crisis_type="hydrological")["fonte"]
    [c] = no_mapa(cli, adm, f)
    assert (c["title"], c["severity"], c["crisis_type"], c["verificacao"], c["link_fonte"]) == (
        "Alagamento fictício", 3, "hydrological", "nao_verificada", None)
    # descartada pelo admin não volta na coleta seguinte; o ponto que some da fonte sai do mapa
    cli.put(f"/brasil/crises/{c['id']}/verificacao", json={"acao": "descartar"}, headers=adm)
    ingestao.executar(cfg, fontes.ligadas(cfg, {}))
    assert no_mapa(cli, adm, f) == []
    conteudo["corpo"] = json.dumps({"features": [ponto("Outro ponto", -51.2, -30.02)]}).encode()
    ingestao.executar(cfg, fontes.ligadas(cfg, {}))
    assert [x["title"] for x in no_mapa(cli, adm, f)] == ["Outro ponto"]
    conteudo["corpo"] = b'{"features": []}'
    ingestao.executar(cfg, fontes.ligadas(cfg, {}))
    assert no_mapa(cli, adm, f) == []


@pytest.mark.parametrize("tipo,corpo", [("rss", b"<html><p>oi</html>"), ("rss", b"<rss><channel/></rss>"),
                                        ("rss", b'<!DOCTYPE x [<!ENTITY a "b">]><rss><item><title>&a;</title></item></rss>'),
                                        ("geojson", b"nada"), ("geojson", b"[]"), ("geojson", b'{"features": 3}'), ("geojson", b'{"features": [1, {}]}')])
def test_conteudo_que_nao_serve_da_422_e_nao_guarda_a_fonte(cena, tipo, corpo):
    cli, _, adm, conteudo = cena
    conteudo["corpo"] = corpo
    r = cli.post("/brasil/admin/fontes", json={"nome": "Ruim", "tipo": tipo, "url": URL, "crisis_type": "drought"}, headers=adm)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    assert len(cli.get("/brasil/admin/fontes", headers=adm).json()) == 15


def test_testar_diz_o_motivo_em_portugues_e_nao_grava(cena, monkeypatch):
    cli, cfg, adm, _ = cena
    monkeypatch.setattr(ingestao, "fontes_padrao", lambda: {"reliefweb": lambda: [{"error": "403 Client Error: Forbidden for url", "source": "reliefweb"}],
                                                            "usgs": lambda: [{"id": "a"}, {"id": "b"}]})
    r = cli.post("/brasil/admin/fontes/reliefweb/testar", headers=adm).json()
    assert r["ok"] is False and r["motivo"] == "O site recusou o acesso."
    r = cli.post("/brasil/admin/fontes/usgs/testar", headers=adm).json()
    assert r["ok"] is True and r["eventos"] == 2
    assert ingestao.status(cfg) == []
    assert cli.post("/brasil/admin/fontes/nao-existe/testar", headers=adm).status_code == 404


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "172.17.0.2", "192.168.1.1", "169.254.169.254", "100.64.0.1", str(ipaddress.IPv4Address(0)), "224.0.0.1"])
def test_endereco_da_rede_interna_e_recusado(monkeypatch, ip):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.215.14", 443)), (2, 1, 6, "", (ip, 443))])
    monkeypatch.setattr(fontes, "_Conexao", lambda *a, **k: pytest.fail("ligou num endereço interno"))
    with pytest.raises(fontes.FonteInvalida, match="rede interna"):
        fontes.baixar("https://parece-publico.exemplo.com/feed")


@pytest.mark.parametrize("url", ["http://exemplo.com/a", "file:///etc/passwd", "https://exemplo.com:8000/a", "https://u:s@exemplo.com/a", "https://[::1", "https://"])
def test_so_https_na_porta_padrao_e_sem_senha_no_endereco(url):
    with pytest.raises(fontes.FonteInvalida):
        fontes.baixar(url)


class Resposta:
    def __init__(self, status=200, corpo=b"", local=None):
        self.status, self._corpo, self._local = status, corpo, local

    def getheader(self, nome):
        return self._local

    def read1(self, n):
        parte, self._corpo = self._corpo[:n], self._corpo[n:]
        return parte


def test_redirecionamento_confere_o_destino_e_o_tamanho_tem_limite(monkeypatch):
    ips = {"fora.exemplo.com": "93.184.215.14", "dentro.exemplo.com": "10.0.0.9"}
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(2, 1, 6, "", (ips[host], 443))])
    respostas = []

    class Conexao:
        def __init__(self, host, ip, timeout):
            assert ip == ips[host]  # liga no IP conferido

        def request(self, *a, **k):
            pass

        def getresponse(self):
            return respostas.pop(0)

        def close(self):
            pass

        def cortar(self):
            pass

    monkeypatch.setattr(fontes, "_Conexao", Conexao)
    respostas[:] = [Resposta(302, local="/novo"), Resposta(200, b"ola")]
    assert fontes.baixar("https://fora.exemplo.com/a") == b"ola"
    respostas[:] = [Resposta(302, local="https://dentro.exemplo.com/segredo")]
    with pytest.raises(fontes.FonteInvalida, match="rede interna"):
        fontes.baixar("https://fora.exemplo.com/a")
    respostas[:] = [Resposta(302, local="/a") for _ in range(4)]
    with pytest.raises(fontes.FonteInvalida, match="redireciona"):
        fontes.baixar("https://fora.exemplo.com/a")
    respostas[:] = [Resposta(200, gzip.compress(b"<rss/>"))]
    assert fontes.baixar("https://fora.exemplo.com/a") == b"<rss/>"
    respostas[:] = [Resposta(200, b"\x1f\x8bquebrado")]
    with pytest.raises(fontes.FonteInvalida, match="leitura falhou"):
        fontes.baixar("https://fora.exemplo.com/a")
    respostas[:] = [Resposta(200, gzip.compress(b"x" * (fontes.MAXIMO_BYTES + 1)))]
    with pytest.raises(fontes.FonteInvalida, match="grande demais"):
        fontes.baixar("https://fora.exemplo.com/a")
    respostas[:] = [Resposta(200, b"x" * (fontes.MAXIMO_BYTES + 1))]
    with pytest.raises(fontes.FonteInvalida, match="grande demais"):
        fontes.baixar("https://fora.exemplo.com/a")
