"""Ingestão do Dash Brasil (FR-015, FR-017–FR-023).

Coleta as fontes brasileiras (tools/br_*.py) e as 5 fontes globais atuais (importadas
sem alteração), mantém só eventos dentro do Brasil, atribui o município IBGE e grava
no brasil.db. Uma fonte com falha não interrompe as outras (FR-023).
"""
import json
import logging
import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

from . import db, malha, noticias
from .config import Config

_TOOLS = os.path.join(os.path.dirname(__file__), "..", "..", "tools")

FONTES_BR = ("inpe", "cemaden", "inmet", "noticias", "defesacivil", "emergencias", "secas", "rios", "infodengue", "sismos")
FONTES_GLOBAIS = ("usgs", "gdacs", "eonet", "reliefweb", "gdelt")

# Saem do mapa pela data do evento; as outras, quando somem da coleta seguinte (_expirar_ausentes).
EXPIRAM_POR_DATA = ("inpe", "inmet", "noticias", "defesacivil", "emergencias", "secas", "infodengue", "sismos")

RSS, EXTRAS = "rss-", ("rss-", "geo-")  # começo do nome das fontes acrescentadas pelo admin (fontes.py, ADR 0028)

QUEIMADA_SEM_FOCO = timedelta(hours=48)

log = logging.getLogger("crisis.brasil.ingestao")


def _tools():
    if _TOOLS not in sys.path:
        sys.path.insert(0, _TOOLS)


def fontes_padrao() -> dict:
    """Nome da fonte → função sem argumentos que devolve a lista de eventos da ferramenta."""
    _tools()

    def chamar(modulo, funcao, **kw):
        def f():
            return executar_ferramenta(getattr(__import__(modulo), funcao), **kw)
        return f

    return {
        "inpe": chamar("br_inpe_queimadas", "br_inpe_queimadas"),
        "cemaden": chamar("br_cemaden", "br_cemaden"),
        "inmet": chamar("br_inmet", "br_inmet"),
        "defesacivil": chamar("br_defesa_civil", "br_defesa_civil"),
        "emergencias": chamar("br_emergencias", "br_emergencias"),
        "secas": chamar("br_secas", "br_secas"),
        "rios": chamar("br_rios", "br_rios"),
        "infodengue": chamar("br_dengue", "br_dengue"),
        "sismos": chamar("br_sismos", "br_sismos"),
        "usgs": chamar("fetch_usgs", "fetch_usgs", days=7),
        "gdacs": chamar("fetch_gdacs", "fetch_gdacs", alert_level="green;orange;red"),
        "eonet": chamar("fetch_eonet", "fetch_eonet", days=30, status="open"),
        "reliefweb": chamar("fetch_reliefweb", "fetch_reliefweb"),
        "gdelt": chamar("fetch_conflict_data", "fetch_conflict_data"),
    }


def executar_ferramenta(ferramenta, **kw):
    """Chama uma ferramenta decorada com @tool do watsonx e devolve o resultado puro.

    No ibm-watsonx-orchestrate 2.8.0, chamar o objeto PythonTool devolve um ToolResponse
    (resultado em `.content`); a função original fica em `.fn`.
    """
    resultado = getattr(ferramenta, "fn", ferramenta)(**kw)
    return getattr(resultado, "content", resultado)


def utc(valor, padrao: datetime) -> datetime:
    """Converte os vários formatos de data das fontes para datetime UTC; sem fuso = UTC."""
    if not valor:
        return padrao
    s = str(valor).strip().replace(" ", "T").replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return padrao
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


def _municipio(ev: dict, m: malha.Malha):
    cod = ev.get("municipio_ibge")
    if cod and m.info(int(cod)):
        return int(cod)
    try:
        return m.municipio_em(float(ev["lat"]), float(ev["lon"]))
    except (KeyError, TypeError, ValueError):
        return None


def _gravar(conn, ev: dict, cod, uf, agora: datetime) -> str:
    """Grava ou atualiza a crise. Devolve "gravada", "congelada" ou "fonte_divergente" (item 15, ADR 0004).

    - Uma crise gravada nunca é sobrescrita por evento de outra fonte: o evento é recusado e só contado.
    - Notícia com decisão do admin (confirmada ou descartada) fica congelada: a coleta só registra que a viu de novo
      (visto_em). A confirmada renova a validade, VALIDADE das notícias a partir dessa visita.
    """
    visto = utc(ev.get("visto_em"), agora)
    atual = conn.execute("SELECT source, verificacao, severity, crisis_type FROM crises WHERE id=?",
                         (ev["id"],)).fetchone()
    if atual and atual["source"] != ev["source"]:
        return "fonte_divergente"
    if atual and (atual["source"] == "noticias" or atual["source"].startswith(EXTRAS)) and atual["verificacao"] != "nao_verificada":
        expira = iso(visto + noticias.VALIDADE) if atual["verificacao"] == "verificada" else None
        conn.execute("UPDATE crises SET visto_em=?, expira_em=COALESCE(?, expira_em) WHERE id=?",
                     (iso(visto), expira, ev["id"]))
        _historico(conn, ev["id"], atual["severity"], atual["crisis_type"], agora)
        return "congelada"
    if ev["source"] == "inpe":
        expira = visto + QUEIMADA_SEM_FOCO
    elif ev.get("expira_em"):
        expira = utc(ev["expira_em"], agora + timedelta(days=1))
    else:
        expira = None  # sai quando some da fonte (ver _expirar_ausentes)
    noticia = ev.get("verificacao") == "nao_verificada"
    sev = float(ev.get("severity") or 1)
    if noticia:
        sev = min(sev, 3)  # FR-024: crise de notícia não verificada tem teto 3
    conn.execute(
        """INSERT INTO crises (id, title, country, country_iso3, lat, lon, severity, urgency, crisis_type,
               source, people_affected, created_at, updated_at, municipio_ibge, uf, link_fonte,
               municipios_afetados, visto_em, expira_em, verificacao)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET title=excluded.title, lat=excluded.lat, lon=excluded.lon,
               severity=excluded.severity, urgency=excluded.urgency, crisis_type=excluded.crisis_type,
               people_affected=excluded.people_affected, updated_at=excluded.updated_at,
               municipio_ibge=excluded.municipio_ibge, uf=excluded.uf, link_fonte=excluded.link_fonte,
               municipios_afetados=excluded.municipios_afetados, visto_em=excluded.visto_em,
               expira_em=excluded.expira_em
           WHERE crises.source = excluded.source""",  # 2ª trava: nunca sobrescreve outra fonte
        (ev["id"], ev.get("title", ""), "Brasil", "BRA", float(ev["lat"]), float(ev["lon"]),
         sev, ev.get("urgency") or "monitoring", ev.get("crisis_type") or "humanitarian",
         ev["source"], int(ev.get("people_affected") or 0), iso(agora), iso(agora), cod, uf,
         link_seguro(ev.get("link_fonte")), json.dumps(ev.get("municipios_afetados") or ([cod] if cod else [])),
         iso(visto), iso(expira) if expira else None, "nao_verificada" if noticia else "verificada"),
    )
    _historico(conn, ev["id"], sev, ev.get("crisis_type"), agora)
    return "gravada"


def _historico(conn, crisis_id: str, sev, tipo, agora: datetime):
    """Histórico diário por crise (FR-034: previsões por recorrência), uma linha por dia."""
    dia = iso(agora)[:10]
    if not conn.execute("SELECT 1 FROM classifications_log WHERE crisis_id=? AND substr(classified_at,1,10)=?",
                        (crisis_id, dia)).fetchone():
        conn.execute("INSERT INTO classifications_log (crisis_id, severity, crisis_type, classified_at) VALUES (?,?,?,?)",
                     (crisis_id, sev, tipo, iso(agora)))


def _expirar_ausentes(conn, fonte: str, ids: set, agora: datetime):
    """Fontes sem data de fim (CEMADEN, globais): crise que não veio na última coleta OK sai do mapa."""
    linhas = conn.execute(
        "SELECT id FROM crises WHERE source=? AND (expira_em IS NULL OR expira_em > ?)", (fonte, iso(agora))
    ).fetchall()
    for (cid,) in linhas:
        if cid not in ids:
            conn.execute("UPDATE crises SET expira_em=? WHERE id=?", (iso(agora), cid))


def executar(cfg: Config, fontes: dict | None = None, agora: datetime | None = None,
             expirar_ausentes: bool = True) -> dict:
    """Coleta e grava. expirar_ausentes=False (ingestão externa): só grava e atualiza, sem tirar do mapa as crises
    que não vieram; um envio parcial não apaga as outras crises da fonte."""
    agora = agora or datetime.now(timezone.utc)
    if fontes is None:
        from .fontes import ligadas  # import tardio: fontes.py usa este módulo
        fontes = ligadas(cfg, fontes_padrao())
    m = malha.carregar()
    inicio = time.monotonic()
    relatorio = {"fontes": {}, "gravadas": 0, "sem_municipio": 0, "fonte_divergente": 0}
    conn = db.conectar(cfg)
    try:
        for nome, buscar in fontes.items():
            try:
                eventos = buscar()
                erros = [e for e in eventos if e.get("error")]
                if erros and len(erros) == len(eventos):
                    raise RuntimeError(erros[0]["error"])
            except Exception as e:  # FR-023: uma fonte falha, as outras seguem
                conn.execute(
                    """INSERT INTO fontes_status (fonte, ok, eventos, erro, tentativa_em) VALUES (?,0,0,?,?)
                       ON CONFLICT(fonte) DO UPDATE SET ok=0, eventos=0, erro=excluded.erro,
                       tentativa_em=excluded.tentativa_em""",
                    (nome, str(e)[:300], iso(agora)),
                )
                conn.commit()
                relatorio["fontes"][nome] = {"ok": False, "erro": str(e)[:300]}
                continue

            ids = set()
            divergentes = 0
            for ev in eventos:
                if ev.get("error") or ev.get("lat") is None or ev.get("lon") is None:
                    continue
                ev.setdefault("source", nome)
                cod = _municipio(ev, m)
                if cod is None:
                    if nome in FONTES_GLOBAIS or nome.startswith(EXTRAS):
                        continue  # FR-020: fora do Brasil
                    relatorio["sem_municipio"] += 1
                info = m.info(cod) if cod else None
                ev["id"] = ev["id"] if nome in FONTES_BR else f"br-{ev['id']}"
                if _gravar(conn, ev, cod, info["uf"] if info else None, agora) == "fonte_divergente":
                    divergentes += 1
                    continue
                ids.add(ev["id"])
            if expirar_ausentes and nome not in EXPIRAM_POR_DATA and not nome.startswith(RSS):
                _expirar_ausentes(conn, ev_fonte(nome, eventos), ids, agora)
            conn.execute(
                """INSERT INTO fontes_status (fonte, ok, eventos, erro, tentativa_em, ultimo_ok_em) VALUES (?,1,?,NULL,?,?)
                   ON CONFLICT(fonte) DO UPDATE SET ok=1, eventos=excluded.eventos, erro=NULL,
                   tentativa_em=excluded.tentativa_em, ultimo_ok_em=excluded.ultimo_ok_em""",
                (nome, len(ids), iso(agora), iso(agora)),
            )
            conn.commit()
            relatorio["fontes"][nome] = {"ok": True, "eventos": len(ids)} | (
                {"fonte_divergente": divergentes} if divergentes else {})
            relatorio["gravadas"] += len(ids)
            relatorio["fonte_divergente"] += divergentes
            if divergentes:
                log.warning("ingestão: %s teve %d eventos recusados por fonte divergente", nome, divergentes)
    finally:
        conn.close()
    relatorio["segundos"] = round(time.monotonic() - inicio, 1)
    return relatorio


def link_seguro(link):
    """Só guarda links http(s); o resto (javascript:, data:) vira None."""
    return link if isinstance(link, str) and link.lower().startswith(("http://", "https://")) else None


def ev_fonte(nome: str, eventos: list) -> str:
    """Valor da coluna `source` que a fonte grava (as ferramentas globais já trazem o seu)."""
    return next((e["source"] for e in eventos if e.get("source") and not e.get("error")), nome)


def status(cfg: Config) -> list[dict]:
    """A última coleta das fontes ativas."""
    conn = db.conectar(cfg)
    try:
        return [dict(r) for r in conn.execute("""SELECT * FROM fontes_status WHERE fonte NOT IN
                                                   (SELECT fonte FROM fontes_config WHERE estado != 'ativa') ORDER BY fonte""")]
    finally:
        conn.close()


def crises_ativas(cfg: Config, agora: datetime | None = None) -> list[dict]:
    agora = agora or datetime.now(timezone.utc)
    conn = db.conectar(cfg)
    try:
        linhas = conn.execute(
            """SELECT c.*, COUNT(a.id) AS inscritos,
                      COALESCE(SUM(a.role='volunteer'), 0) AS voluntarios,
                      (SELECT COUNT(DISTINCT org_id) FROM campaigns WHERE crisis_id=c.id AND status='active') AS ongs,
                      (SELECT nome FROM fontes_config WHERE fonte=c.source) AS fonte_nome  -- só a fonte acrescentada tem
               FROM vista_crises c LEFT JOIN crisis_associations a ON a.crisis_id=c.id
               WHERE (c.expira_em IS NULL OR c.expira_em > ?) AND c.verificacao != 'descartada'
               GROUP BY c.id ORDER BY c.severity DESC""",
            (iso(agora),),
        ).fetchall()
        out = []
        for r in linhas:
            d = dict(r)
            d["municipios_afetados"] = json.loads(d.get("municipios_afetados") or "[]")
            out.append(d)
        return out
    finally:
        conn.close()


def associados(conn, crisis_id: str) -> dict:
    r = conn.execute("""SELECT COUNT(*), COALESCE(SUM(role='volunteer'), 0),
                               (SELECT COUNT(DISTINCT org_id) FROM campaigns WHERE crisis_id=? AND status='active')
                        FROM crisis_associations WHERE crisis_id=?""", (crisis_id, crisis_id)).fetchone()
    return {"inscritos": r[0], "voluntarios": r[1], "ongs": r[2]}


def _sem_acento(s: str) -> str:
    import unicodedata
    return "".join(ch for ch in unicodedata.normalize("NFD", s or "") if unicodedata.category(ch) != "Mn").lower()


def ufs_da_crise(c: dict, m=None) -> set[str]:
    """UFs que a crise alcança: a do município principal e a de cada município afetado (FR-009)."""
    m = m or malha.carregar()
    ufs = {c["uf"]} if c.get("uf") else set()
    for cod in [c.get("municipio_ibge"), *c.get("municipios_afetados", [])]:
        info = m.info(int(cod)) if cod else None
        if info:
            ufs.add(info["uf"])
    return ufs


def filtrar(crises: list[dict], sev_min: float = 0, uf: str = "", tipo: str = "", fonte: str = "",
            verificacao: str = "", q: str = "", limite: int = 0) -> list[dict]:
    """FR-022: os mesmos filtros do mapa (frontend/brasil/static/visao.js)."""
    m = malha.carregar()
    termo = _sem_acento(q.strip())
    out = []
    for c in crises:
        if (c.get("severity") or 0) < sev_min or (tipo and c.get("crisis_type") != tipo) \
                or (fonte and c.get("source") != fonte) or (verificacao and c.get("verificacao") != verificacao):
            continue
        if uf and uf.upper() not in ufs_da_crise(c, m):
            continue
        if termo:
            mun = m.info(int(c["municipio_ibge"])) if c.get("municipio_ibge") else None
            if termo not in _sem_acento(c.get("title", "")) and termo not in _sem_acento(mun["nome"] if mun else ""):
                continue
        out.append(c)
        if limite and len(out) >= limite:
            break
    return out


def segundos_ate_a_proxima(cfg: Config, agora: datetime | None = None) -> float:
    """Quanto falta para a próxima coleta, contando da última tentativa gravada. Sem coleta ou já vencida: 0."""
    agora = agora or datetime.now(timezone.utc)
    ultima = max((f["tentativa_em"] for f in status(cfg)), default=None)
    if not ultima:
        return 0
    intervalo = cfg.ingestao_auto_min * 60
    return min(max(intervalo - (agora - utc(ultima, agora)).total_seconds(), 0), intervalo)


def laco_automatico(cfg: Config, parar: threading.Event, executar_fn=None, esperar=None, primeira_espera=None):
    """FR-016: a cada BRASIL_INGESTAO_AUTO_MIN minutos. A primeira espera `primeira_espera` segundos (padrão: um
    intervalo inteiro)."""
    executar_fn = executar_fn or executar
    esperar = esperar or parar.wait
    espera = cfg.ingestao_auto_min * 60 if primeira_espera is None else primeira_espera
    while not esperar(espera):
        espera = cfg.ingestao_auto_min * 60
        try:
            rel = executar_fn(cfg)
            print(f"[brasil] ingestão automática: {rel.get('gravadas')} crises em {rel.get('segundos')}s")
        except Exception as e:  # o laço não morre por uma ingestão com erro
            print(f"[brasil] ingestão automática falhou: {e}")


def iniciar_automatico(cfg: Config) -> threading.Event | None:
    if cfg.ingestao_auto_min <= 0:
        return None
    parar = threading.Event()
    primeira = segundos_ate_a_proxima(cfg)  # antes da thread: esta conexão já prepara o banco, sem disputa
    threading.Thread(target=laco_automatico, args=(cfg, parar), kwargs={"primeira_espera": primeira}, daemon=True,
                     name="brasil-ingestao").start()
    return parar
