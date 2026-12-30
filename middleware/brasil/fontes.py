"""Fontes de dados na tela do admin (ADR 0028): ver a situação, testar, pausar, e acrescentar ou tirar endereços.

As fontes que já vêm no sistema só pausam. As acrescentadas são de dois tipos: `rss-…`, um feed de notícias lido pelas
regras de noticias.py, e `geo-…`, um GeoJSON em que cada ponto vira uma crise do tipo que o admin escolheu. As crises delas
entram sempre "não verificadas". Pausar ou tirar uma fonte esconde as crises dela na hora (`vista_crises`), sem apagar nada.

O endereço vem de uma pessoa e quem o abre é o servidor: `baixar` só aceita https na porta 443, recusa endereço da rede
interna e liga no mesmo IP que conferiu, inclusive a cada redirecionamento.
"""
import hashlib
import http.client
import ipaddress
import json
import re
import secrets
import socket
import ssl
import threading
import time
import zlib
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from urllib.parse import quote, urljoin, urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from . import db, ingestao, malha, noticias
from .acesso import Acesso
from .config import Config

MAXIMO_BYTES = 5_000_000
MAXIMO_SEGUNDOS = 20
MAXIMO_FONTES = 20
MAXIMO_PONTOS = 1000
TITULOS = ("title", "titulo", "título", "name", "nome", "headline", "event", "evento")
LINKS = ("url", "link")
TIPOS_CRISE = Literal["wildfire", "meteorological", "hydrological", "geological", "seismic", "drought", "humanitarian", "conflict", "sanitary"]


class FonteInvalida(ValueError):
    """O texto é o que a tela mostra."""


class Endereco(BaseModel):
    tipo: Literal["rss", "geojson"]
    url: str = Field(min_length=9, max_length=500)
    crisis_type: TIPOS_CRISE | None = None  # só o GeoJSON: na notícia, o texto diz o tipo


class FonteNova(Endereco):
    nome: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]


class Estado(BaseModel):
    estado: Literal["ativa", "pausada"]


# ---------- baixar com segurança ----------
def _ip_publico(host: str) -> str:
    try:
        ips = [i[4][0] for i in socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)]
    except (OSError, UnicodeError):
        raise FonteInvalida("Este endereço não existe ou não responde.")
    for ip in map(ipaddress.ip_address, ips):
        if not ip.is_global or ip.is_multicast:
            raise FonteInvalida("Este endereço é de uma rede interna e não pode ser usado.")
    return ips[0]


class _Conexao(http.client.HTTPSConnection):
    """Liga no IP já conferido, com o certificado conferido pelo nome: o DNS não pode mudar no meio."""

    def __init__(self, host: str, ip: str, timeout: float):
        super().__init__(host, 443, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip
        self._cortada = False

    def connect(self):
        self.sock = socket.create_connection((self._ip, 443), self.timeout)
        self.sock = self._context.wrap_socket(self.sock, server_hostname=self.host)
        if self._cortada:  # o prazo acabou enquanto ligava, quando ainda não havia o que cortar
            raise TimeoutError

    def cortar(self):
        """Chamado de outra thread quando o prazo total acaba: quem está lendo recebe um erro."""
        self._cortada = True
        if self.sock:
            try:
                socket.socket.shutdown(self.sock, socket.SHUT_RDWR)
            except OSError:  # já fechado
                pass


def baixar(url: str) -> bytes:
    fim = time.monotonic() + MAXIMO_SEGUNDOS
    demorou = "O site demorou demais para responder."
    for _ in range(4):  # o endereço e até 3 redirecionamentos
        try:
            u = urlsplit(url)
            porta = u.port
        except ValueError:
            raise FonteInvalida("Endereço inválido.")
        if u.scheme != "https" or not u.hostname or u.username or porta not in (None, 443):
            raise FonteInvalida("Use um endereço que comece com https://.")
        conexao = _Conexao(u.hostname, _ip_publico(u.hostname), timeout=10)
        prazo = threading.Timer(max(fim - time.monotonic(), 0), conexao.cortar)  # o timeout do socket é por leitura, não do todo
        prazo.daemon = True
        prazo.start()
        try:
            conexao.request("GET", quote((u.path or "/") + (f"?{u.query}" if u.query else ""), safe="/?%:@!$&'()*+,;=~"),
                            headers={"User-Agent": "Mozilla/5.0 (crisis-monitor-brasil)", "Accept-Encoding": "identity"})
            r = conexao.getresponse()
            if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                url = urljoin(url, r.getheader("Location"))
                continue
            if r.status != 200:
                raise FonteInvalida(explicar(f"{r.status} Error"))
            corpo = b""
            grande = FonteInvalida("O arquivo é grande demais (mais de 5 MB).")
            while bloco := r.read1(65536):
                corpo += bloco
                if len(corpo) > MAXIMO_BYTES:
                    raise grande
            if time.monotonic() > fim:  # cortado no meio: o que chegou não serve
                raise FonteInvalida(demorou)
            if corpo.startswith(b"\x1f\x8b"):  # gzip mesmo sem ter sido pedido (o G1 às vezes manda); o limite vale depois de abrir
                corpo = zlib.decompressobj(31).decompress(corpo, MAXIMO_BYTES + 1)
                if len(corpo) > MAXIMO_BYTES:
                    raise grande
            return corpo
        except (TimeoutError, OSError, http.client.HTTPException, ValueError, zlib.error) as e:
            if isinstance(e, FonteInvalida):
                raise
            raise FonteInvalida(demorou if time.monotonic() > fim else explicar(str(e)))
        finally:
            prazo.cancel()
            conexao.close()
    raise FonteInvalida("O endereço redireciona vezes demais.")


# erro técnico de uma fonte → o que o admin lê
EXPLICACOES = [
    (r"\b40[13]\b", "O site recusou o acesso."),
    (r"\b(404|410)\b", "O endereço não existe mais."),
    (r"\b429\b", "O site pediu para esperar: muitos pedidos seguidos."),
    (r"\b5\d\d\b.*error", "O site está fora do ar."),
    (r"time[d ]*out", "O site demorou demais para responder."),
    (r"certificate|ssl", "O certificado de segurança do site é inválido."),
    (r"connection|resolve|name or service|unreachable|max retries", "Não deu para conectar ao site."),
]


def explicar(erro: str) -> str:
    return next((texto for rx, texto in EXPLICACOES if re.search(rx, erro, re.IGNORECASE)), "A fonte respondeu, mas a leitura falhou.")


# ---------- ler ----------
def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _dominio(url: str) -> str:
    """O site do feed sem "www." ou "feeds.": links dele e dos subdomínios são aceitos. "rss.com.br" fica inteiro."""
    host = _host(url)
    resto = re.sub(r"^(www|feeds|rss)\.", "", host)
    return resto if "." in resto and not re.fullmatch(r"(com?|org|net|gov|edu|ac)\.\w\w", resto) else host


def ler_rss(cfg: Config, fonte: str, url: str, corpo: bytes, agora: datetime) -> list[dict]:
    ingestao._tools()
    import defusedxml.ElementTree as ET
    from br_noticias import ler_feed
    try:
        if not any(e.tag.rsplit("}", 1)[-1] == "item" for e in ET.fromstring(corpo.removeprefix(b"\xef\xbb\xbf")).iter()):
            raise FonteInvalida("O endereço respondeu, mas não é um feed RSS com notícias.")
        itens = ler_feed(corpo, url)
    except FonteInvalida:
        raise
    except Exception:  # XML quebrado ou com construção proibida pelo defusedxml
        raise FonteInvalida("O endereço respondeu, mas não é um feed RSS.")
    site = _dominio(url)
    itens = [i for i in itens if (h := _host(i["link"])) == site or h.endswith("." + site)]
    eventos = noticias.extrair(itens, None, agora)
    for e in eventos:
        e["id"], e["source"] = f"{fonte}-{e['id']}", fonte
    return noticias.ja_coberto_por_api(cfg, eventos, agora, fonte)


def _ponto(geometria) -> tuple[float, float] | None:
    """(lat, lon) do ponto, ou o meio do contorno de um polígono."""
    try:
        c = geometria["coordinates"]
        pontos = {"Point": lambda: [c], "Polygon": lambda: c[0][1:], "MultiPolygon": lambda: c[0][0][1:]}[geometria["type"]]()
        # [1:]: o contorno repete o primeiro ponto no fim
        lat, lon = sum(float(p[1]) for p in pontos) / len(pontos), sum(float(p[0]) for p in pontos) / len(pontos)
    except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError, OverflowError):
        return None
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def _texto(props: dict, nomes: tuple) -> str:
    por_nome = {str(k).lower(): v for k, v in props.items()}
    return next((por_nome[n].strip() for n in nomes if isinstance(por_nome.get(n), str) and por_nome[n].strip()), "")


def ler_geojson(fonte: str, tipo: str, corpo: bytes) -> list[dict]:
    """Cada feição com lugar e título vira uma crise não verificada; o teto de severidade é o da ingestão."""
    try:
        feicoes = json.loads(corpo)["features"]
        if not isinstance(feicoes, list):
            raise TypeError("features não é lista")
    except (ValueError, KeyError, TypeError, RecursionError):
        raise FonteInvalida("O endereço respondeu, mas não é um GeoJSON com pontos.")
    eventos = {}
    lidos = 0
    for f in feicoes:
        if not isinstance(f, dict):
            continue
        props = f.get("properties") if isinstance(f.get("properties"), dict) else {}
        ponto, titulo = _ponto(f.get("geometry")), _texto(props, TITULOS)
        if not ponto or not titulo:
            continue
        lidos += 1
        if not (-34 <= ponto[0] <= 6 and -74 <= ponto[1] <= -28):  # longe do Brasil; o município decide o resto
            continue
        if len(eventos) >= MAXIMO_PONTOS:
            raise FonteInvalida(f"O arquivo tem mais de {MAXIMO_PONTOS} pontos na região do Brasil.")
        chave = hashlib.sha256(str(f.get("id") or f"{titulo}|{ponto}").encode(errors="replace")).hexdigest()[:16]
        sev = props.get("severity")
        eventos[chave] = {"id": f"{fonte}-{chave}", "source": fonte, "title": titulo[:200].encode(errors="replace").decode(), "lat": ponto[0], "lon": ponto[1],
                          "severity": min(max(sev, 1), 3) if isinstance(sev, (int, float)) and sev == sev else 2,
                          "crisis_type": tipo, "link_fonte": _texto(props, LINKS) or None, "verificacao": "nao_verificada"}
    if feicoes and not lidos:
        raise FonteInvalida("O arquivo tem pontos, mas nenhum com lugar e título.")
    return list(eventos.values())


def coletar(cfg: Config, fonte: str, tipo: str, url: str, crisis_type: str | None) -> list[dict]:
    corpo = baixar(url)
    return ler_rss(cfg, fonte, url, corpo, datetime.now(timezone.utc)) if tipo == "rss" else ler_geojson(fonte, crisis_type, corpo)


def ligadas(cfg: Config, fontes: dict) -> dict:
    """As fontes de uma coleta: sem as pausadas e com as acrescentadas."""
    conn = db.conectar(cfg)
    try:
        config = [dict(r) for r in conn.execute("SELECT * FROM fontes_config")]
    finally:
        conn.close()
    fora = {c["fonte"] for c in config if c["estado"] != "ativa"}
    extras = {c["fonte"]: (lambda c=c: coletar(cfg, c["fonte"], c["tipo"], c["url"], c["crisis_type"]))
              for c in config if c["tipo"] != "padrao" and c["estado"] == "ativa"}
    return {f: b for f, b in fontes.items() if f not in fora} | extras


# ---------- rotas ----------
def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    admin = acesso.exige("admin")
    padrao = ingestao.FONTES_BR + ingestao.FONTES_GLOBAIS

    def listar(conn) -> list[dict]:
        config = {c["fonte"]: dict(c) for c in conn.execute("SELECT fonte, tipo, nome, url, crisis_type, estado FROM fontes_config WHERE estado != 'removida'")}
        status = {s["fonte"]: dict(s) for s in conn.execute("SELECT * FROM fontes_status")}
        no_mapa = dict(conn.execute("""SELECT source, COUNT(*) FROM vista_crises WHERE (expira_em IS NULL OR expira_em > ?)
                                       AND verificacao != 'descartada' GROUP BY source""", (ingestao.iso(datetime.now(timezone.utc)),)).fetchall())
        saida = []
        for f in [*padrao, *(c for c in config if c not in padrao)]:
            c, s = config.get(f, {}), status.get(f, {})
            saida.append({"fonte": f, "tipo": c.get("tipo", "padrao"), "nome": c.get("nome"), "url": c.get("url"),
                          "crisis_type": c.get("crisis_type"), "estado": c.get("estado", "ativa"), "no_mapa": no_mapa.get(f, 0),
                          "ok": None if s.get("ok") is None else bool(s["ok"]), "eventos": s.get("eventos") or 0,
                          "motivo": _motivo(f, s["erro"]) if s.get("erro") else None,
                          "tentativa_em": s.get("tentativa_em"), "ultimo_ok_em": s.get("ultimo_ok_em")})
        return saida

    def _motivo(fonte: str, erro: str) -> str:
        return explicar(erro) if fonte in padrao else erro  # o das acrescentadas já é texto de tela

    def _lista():
        conn = db.conectar(cfg)
        try:
            return listar(conn)
        finally:
            conn.close()

    def _ler(d: Endereco, fonte: str) -> list[dict]:
        if d.tipo == "geojson" and not d.crisis_type:
            raise HTTPException(422, "Escolha o tipo de crise")
        try:
            return coletar(cfg, fonte, d.tipo, d.url.strip(), d.crisis_type)
        except FonteInvalida as e:
            raise HTTPException(422, str(e))

    @r.get("/admin/fontes")
    def fontes(u: dict = Depends(admin)):
        return _lista()

    @r.post("/admin/fontes/previa")
    def previa(d: Endereco, u: dict = Depends(admin)):
        """Lê o endereço e mostra o que entraria no mapa, sem gravar nada."""
        m = malha.carregar()
        no_brasil = [(e, cod) for e in _ler(d, "previa") if (cod := ingestao._municipio(e, m))]
        return {"crises": len(no_brasil), "exemplos": [{"titulo": e["title"], "municipio": m.info(cod)["nome"], "uf": m.info(cod)["uf"]}
                                                       for e, cod in no_brasil[:5]]}

    @r.post("/admin/fontes")
    def criar(d: FonteNova, u: dict = Depends(admin)):
        """Lê o endereço de novo (a prévia do navegador não vale como prova), guarda a fonte e já põe as crises no mapa."""
        fonte = f"{'rss' if d.tipo == 'rss' else 'geo'}-{secrets.token_hex(4)}"
        eventos = _ler(d, fonte)
        conn = db.conectar(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            urls = [x["url"] for x in conn.execute("SELECT url FROM fontes_config WHERE tipo != 'padrao' AND estado != 'removida'")]
            if d.url.strip() in urls:
                raise HTTPException(409, "Este endereço já está na lista")
            if len(urls) >= MAXIMO_FONTES:
                raise HTTPException(409, f"O limite é de {MAXIMO_FONTES} fontes acrescentadas. Remova uma antes.")
            conn.execute("INSERT INTO fontes_config (fonte, tipo, nome, url, crisis_type, estado, por, em) VALUES (?,?,?,?,?,'ativa',?,?)",
                         (fonte, d.tipo, d.nome, d.url.strip(), d.crisis_type if d.tipo == "geojson" else None, u["id"],
                          ingestao.iso(datetime.now(timezone.utc))))
            conn.commit()
        finally:
            conn.close()
        ingestao.executar(cfg, {fonte: lambda: eventos})
        return _lista()

    @r.post("/admin/fontes/{fonte}/testar")
    def testar(fonte: str, u: dict = Depends(admin)):
        """Lê a fonte agora, sem gravar nada."""
        buscar = _buscar(fonte)
        inicio = time.monotonic()
        try:
            eventos = buscar()
            erro = next((str(e["error"]) for e in eventos if e.get("error")), None)
            eventos = [e for e in eventos if not e.get("error")]
            falhou = bool(erro) and not eventos
        except Exception as e:  # qualquer falha da fonte é o resultado do teste, não um erro da tela
            eventos, erro, falhou = [], str(e), True
        return {"ok": not falhou, "eventos": len(eventos), "motivo": _motivo(fonte, erro[:300]) if falhou else None,
                "segundos": round(time.monotonic() - inicio, 1)}

    def _buscar(fonte: str):
        if fonte == "noticias":
            return lambda: noticias.coletar(cfg)
        if fonte in padrao:
            return ingestao.fontes_padrao()[fonte]
        c = next((x for x in _lista() if x["fonte"] == fonte), None)
        if not c:
            raise HTTPException(404, "Fonte não encontrada")
        return lambda: coletar(cfg, fonte, c["tipo"], c["url"], c["crisis_type"])

    def _mudar(fonte: str, estado: str, u: dict) -> list[dict]:
        em = ingestao.iso(datetime.now(timezone.utc))
        conn = db.conectar(cfg)
        try:
            pausada = conn.execute("SELECT 1 FROM fontes_config WHERE fonte=? AND estado='pausada'", (fonte,)).fetchone()
            if fonte in padrao:
                conn.execute("INSERT INTO fontes_config (fonte, tipo, estado, por, em) VALUES (?,'padrao',?,?,?) "
                             "ON CONFLICT(fonte) DO UPDATE SET estado=excluded.estado, por=excluded.por, em=excluded.em", (fonte, estado, u["id"], em))
            elif not conn.execute("UPDATE fontes_config SET estado=?, por=?, em=? WHERE fonte=? AND estado != 'removida'",
                                  (estado, u["id"], em, fonte)).rowcount:
                raise HTTPException(404, "Fonte não encontrada")
            if pausada and estado == "ativa":  # sem data de fim e sem ser vista há um dia: só volta se a próxima coleta a trouxer
                conn.execute("UPDATE crises SET expira_em=? WHERE source=? AND expira_em IS NULL AND visto_em < ?",
                             (em, fonte, ingestao.iso(datetime.now(timezone.utc) - timedelta(days=1))))
            conn.commit()
            return listar(conn)
        finally:
            conn.close()

    @r.put("/admin/fontes/{fonte}")
    def mudar_estado(fonte: str, d: Estado, u: dict = Depends(admin)):
        return _mudar(fonte, d.estado, u)

    @r.delete("/admin/fontes/{fonte}")
    def remover(fonte: str, u: dict = Depends(admin)):
        """Só as acrescentadas. A linha fica como `removida`: é ela que mantém as crises antigas fora do mapa."""
        if fonte in padrao:
            raise HTTPException(409, "Esta fonte faz parte do sistema: pause em vez de remover")
        return _mudar(fonte, "removida", u)

    return r
