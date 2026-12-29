"""Dash Brasil — páginas /brasil/... do frontend do Crisis Monitor (ADR 0001, ADR 0004).

Fala só com a API /brasil/... (nunca abre banco). A sessão usa chaves próprias
(br_user_id, br_role, br_nome, br_regional_confirmado) porque os IDs vêm do brasil.db, não do banco do Crisis.
O navegador só alcança a API pelo encaminhador (/brasil/acao/<nome>), que aplica a POLITICA.
"""
import hashlib
import json
import os
import re
from functools import wraps

from flask import (Blueprint, Response, abort, current_app, jsonify, redirect, render_template, request,
                   session, url_for)

from token_api import modo_dev

from .api_cliente import ApiHttp
from .encaminhador import Recusa, encaminhar

PERFIS = {"voluntario": "volunteer", "ong": "org", "admin": "admin", "gestor": "gestor_abrigo", "gestor2": "gestor_abrigo",
          "regional": "gestor_regional", "regional2": "gestor_regional", "regional_pendente": "gestor_regional"}
NOME_PAPEL = {"volunteer": "Voluntário", "org": "ONG", "admin": "Admin", "gestor_abrigo": "Gestor de Abrigo",
              "gestor_regional": "Gestor Regional"}

bp = Blueprint("brasil", __name__, url_prefix="/brasil",
               template_folder="templates", static_folder="static", static_url_path="/static")

_malha_cache: dict = {}


def api():
    """Adapter da API: o configurado no app (testes) ou o HTTP padrão."""
    if "BRASIL_API" not in current_app.config:
        current_app.config["BRASIL_API"] = ApiHttp(os.environ.get("API_URL", "http://localhost:8000"))
    return current_app.config["BRASIL_API"]


def como_eu(metodo: str, caminho: str, **kw):
    """Chamada à API com a identidade da sessão (páginas renderizadas no servidor)."""
    return api()(metodo, caminho, usuario=session.get("br_user_id"), **kw)


def dev_login_ligado() -> bool:
    """Login de teste: só com BRASIL_DEV_LOGIN=1 e no modo de desenvolvimento (CRISIS_MODO_DEV=1)."""
    return os.environ.get("BRASIL_DEV_LOGIN", "") == "1" and modo_dev()


def exige_login(*papeis):
    def deco(f):
        @wraps(f)
        def w(*a, **kw):
            if "br_user_id" not in session:
                return redirect(url_for("brasil.entrar"))
            if papeis and session.get("br_role") not in papeis:
                abort(403)
            return f(*a, **kw)
        return w
    return deco


PAPEIS_DAS_PREVISOES = ("volunteer", "org", "admin", "gestor_abrigo")  # sem o Gestor Regional (ADR 0010)
INICIO_POR_PAPEL = {"gestor_abrigo": "brasil.abrigo", "gestor_regional": "brasil.regional"}


def _destino():
    """Primeira tela depois de entrar: cada gestor vai para a própria tela; os outros, para o mapa."""
    return url_for(INICIO_POR_PAPEL.get(session.get("br_role"), "brasil.mapa"))


def _entrar(usuario: dict):
    session["br_user_id"] = usuario["id"]
    session["br_role"] = usuario["role"]
    session["br_nome"] = usuario.get("org_name") or usuario.get("name") or usuario["email"]
    session.pop("br_regional_confirmado", None)  # de outra conta na mesma sessão


# Navegação de cada papel, numa lista só: o menu do topo (desktop) e as abas de baixo (celular) saem dela.
# (endpoint, rótulo, ícone, endpoints que marcam o item como atual; terminado em "*" vale como prefixo)
ITEM_MAPA = ("brasil.mapa", "Mapa", "mapa", ("brasil.mapa",))
NAVEGACAO = {
    "volunteer": [("brasil.perfil", "Começar", "comecar", ("brasil.perfil",)),
                  ("brasil.minhas_campanhas", "Minhas campanhas", "campanhas", ("brasil.minhas_campanhas",))],
    "org": [("brasil.ong", "Painel", "painel", ("brasil.ong", "brasil.ong_campanha")),
            ("brasil.ong_nova", "Nova campanha", "nova", ("brasil.ong_nova",))],
    "gestor_abrigo": [("brasil.abrigo", "Meu abrigo", "abrigo", ("brasil.abrigo*",))],
    # as telas de centro abrem a partir do painel do Regional e da Rotina do admin: o item de origem fica marcado
    "gestor_regional": [("brasil.regional", "Minha região", "regiao", ("brasil.regional*", "brasil.centro_*"))],
    "admin": [("brasil.admin", "Rotina", "rotina", ("brasil.admin", "brasil.centro_*")),
              ("brasil.previsoes", "Previsões", "previsoes", ("brasil.previsoes",))],
}
BADGE_DO_ITEM = {"brasil.minhas_campanhas": "convites"}  # convites pendentes (FR-016)


def _navegacao(ve_mapa: bool) -> list[dict]:
    if "br_user_id" not in session:
        return []
    atual = request.endpoint or ""

    def e_atual(marcas):
        return any(atual.startswith(m[:-1]) if m.endswith("*") else atual == m for m in marcas)

    itens = ([ITEM_MAPA] if ve_mapa else []) + NAVEGACAO.get(session.get("br_role"), [])
    return [{"href": url_for(e), "rotulo": r, "icone": i, "atual": e_atual(ms), "badge": BADGE_DO_ITEM.get(e)}
            for e, r, i, ms in itens]


PARTICULAS = {"de", "da", "do", "das", "dos", "e"}


def iniciais(nome: str) -> str:
    """Iniciais do topo: a primeira letra da primeira e da última palavra, sem as partículas ("Maria da Silva" → MS)."""
    partes = [p for p in (nome or "").split() if p.lower() not in PARTICULAS and p[0].isalpha()]
    if not partes:
        return "?"
    return (partes[0][0] + (partes[-1][0] if len(partes) > 1 else "")).upper()


@bp.context_processor
def contexto():
    nome = session.get("br_nome") or ""
    ve_mapa = session.get("br_role") != "gestor_regional" or bool(session.get("br_regional_confirmado"))
    return {"br_nome": nome, "br_role": session.get("br_role"), "br_ve_mapa": ve_mapa, "br_nav": _navegacao(ve_mapa),
            "br_papel": NOME_PAPEL.get(session.get("br_role"), ""), "br_iniciais": iniciais(nome)}


@bp.app_template_filter("milhar")
def milhar(valor) -> str:
    """Número inteiro com o ponto de milhar do português (12000 → "12.000"); None vira vazio."""
    if valor is None:
        return ""
    if isinstance(valor, int) and not isinstance(valor, bool):
        return f"{valor:,}".replace(",", ".")
    return str(valor)


# ── entrada ───────────────────────────────────────────────────────────
@bp.route("/")
def inicio():
    return redirect(_destino() if "br_user_id" in session else url_for("brasil.entrar"))


@bp.route("/entrar", methods=["GET", "POST"])
def entrar():
    erro = None
    if request.method == "POST":
        st, d = api()("POST", "/login", json={"email": request.form.get("email", ""), "senha": request.form.get("senha", "")})
        if st == 200:
            _entrar(d)
            return redirect(_destino())
        detalhe = d.get("detail") if isinstance(d, dict) else None
        erro = detalhe if isinstance(detalhe, str) else "Não foi possível entrar."
    return render_template("brasil/entrar.html", erro=erro, f=request.form, dev_login=dev_login_ligado())


def _cadastrar(caminho: str, template: str, extra: dict | None = None):
    """Cadastro aberto: confere o básico, cria a conta na API, entra e vai para a tela do papel.
    O papel é decidido pela rota da API, nunca pelo formulário."""
    erro, f = None, request.form
    if request.method == "POST":
        corpo = {"name": f.get("nome", "").strip(), "email": f.get("email", "").strip(),
                 "phone": f.get("telefone", "").strip() or None, **{k: f.get(k, "").strip() for k in (extra or {})},
                 "senha": f.get("senha", "")}
        faltando = [msg for k, msg in (extra or {}).items() if len(corpo[k]) < 2]
        if len(corpo["name"]) < 2:
            erro = "Informe seu nome."
        elif faltando:
            erro = faltando[0]
        elif len(corpo["senha"]) < 8:
            erro = "A senha precisa ter pelo menos 8 caracteres."
        else:
            st, d = api()("POST", caminho, json=corpo)
            if st == 200:
                _entrar(d)
                return redirect(_destino())
            detalhe = d.get("detail") if isinstance(d, dict) else None
            erro = detalhe if isinstance(detalhe, str) else "Não foi possível cadastrar. Confira os dados."
    return render_template(template, erro=erro, f=f)


@bp.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    """Cadastro aberto de gestor de abrigo (ADR 0005); entra e vai direto para o abrigo."""
    return _cadastrar("/cadastro", "brasil/cadastro.html")


@bp.route("/cadastro/regional", methods=["GET", "POST"])
def cadastro_regional():
    """Cadastro aberto de Gestor Regional (ADR 0010); a conta espera como pendente até ser confirmada."""
    return _cadastrar("/cadastro/regional", "brasil/cadastro_regional.html", {"orgao": "Informe o órgão em que você trabalha."})


@bp.route("/dev-login/<perfil>")
def dev_login(perfil):
    """Login de teste sem senha, só com o login de teste ligado (dev_login_ligado)."""
    if not dev_login_ligado() or perfil not in PERFIS:
        abort(404)
    st, d = api()("POST", f"/dev/usuario/{perfil}")
    if st != 200:
        abort(st if st in (404, 503) else 502)
    _entrar(d)
    return redirect(_destino())


def _limpar_sessao():
    """Tira da sessão só as chaves do Dash Brasil (a sessão do Crisis, se houver, fica)."""
    for k in ("br_user_id", "br_role", "br_nome", "br_regional_confirmado"):
        session.pop(k, None)


@bp.route("/sair")
def sair():
    """Sai da conta e pede ao navegador que apague o que guardou do site (cache HTTP; o armazenamento fica, D3)."""
    _limpar_sessao()
    r = redirect(url_for("brasil.entrar"))
    r.headers["Clear-Site-Data"] = '"cache"'
    return r


@bp.after_app_request
def sem_guardar_telas(r):
    """Telas e respostas do encaminhador não ficam no aparelho (ADR 0006 e 0017): nem no cache HTTP nem na memória do
    Voltar. Quem já diz como guardar (sw.js e manifesto no-cache, malha.js, CSV no-store, arquivos estáticos) fica como
    está, e a página sem conexão também, porque o service worker a guarda."""
    caminho = request.path
    if (caminho.startswith("/brasil/") and "Cache-Control" not in r.headers and request.endpoint != "brasil.offline"
            and (r.mimetype == "text/html" or caminho.startswith("/brasil/acao/"))):
        r.headers["Cache-Control"] = "no-store"
    return r


# ── páginas de erro ───────────────────────────────────────────────────
ERROS = {
    403: ("Esta tela não é do seu perfil.", "Você entrou com um perfil que não tem acesso a ela."),
    404: ("Página não encontrada.", "O endereço pode ter mudado, ou o item não existe mais."),
}
ERRO_GERAL = ("Algo deu errado.", "Não foi possível abrir esta tela agora. Tente de novo em instantes.")


def _pagina_de_erro(e):
    """Erro das telas /brasil/... no visual do app, em português e no tamanho do celular. O encaminhador
    (/brasil/acao/, que responde JSON), os arquivos (.js, .csv, static) e o resto do Crisis ficam com a resposta padrão."""
    caminho = request.path
    if (not caminho.startswith("/brasil/") or caminho.startswith(("/brasil/acao/", "/brasil/static/"))
            or caminho.endswith((".js", ".csv"))):
        return e
    titulo, texto = ERROS.get(e.code, ERRO_GERAL)
    return render_template("brasil/erro.html", titulo=titulo, texto=texto, codigo=e.code,
                           logado="br_user_id" in session), e.code


for _codigo in (403, 404, 500, 502, 503):
    bp.app_errorhandler(_codigo)(_pagina_de_erro)


# ── encaminhador (FR-023) ─────────────────────────────────────────────
@bp.route("/acao/<nome>", methods=["POST"])
def acao(nome):
    if nome.startswith("dev_") and not dev_login_ligado():
        abort(404)
    if "br_user_id" not in session:
        return jsonify({"detail": "Sua sessão terminou. Entre de novo."}), 401
    if not request.is_json:  # formulário de outro site não chega aqui (CSRF)
        return jsonify({"detail": "Envie JSON"}), 415
    try:
        st, d = encaminhar(api(), nome, session.get("br_role"), session["br_user_id"], request.get_json(silent=True) or {})
    except Recusa as r:
        return jsonify({"detail": r.detalhe}), r.status
    if nome == "salvar_perfil" and st == 200 and isinstance(d, dict):  # o topo mostra o nome novo na próxima tela
        session["br_nome"] = d.get("org_name") or d.get("name") or session.get("br_nome")
    return jsonify(d), st


def _falha_da_api(st: int, item: bool = False):
    """Tela montada no servidor cuja chamada à API não deu 200. 401 (identidade vencida ou usuário que não existe mais)
    limpa a sessão e leva a Entrar: o 401 não tem página do app. 403 e 404 são da própria tela; a tela de um item
    (item=True) dá 404 também no 403, para não revelar que o item de outra pessoa existe (ADR 0005). O resto (API fora
    do ar, erro dela) é "Algo deu errado", e não "Página não encontrada"."""
    if st == 401:
        _limpar_sessao()
        abort(redirect(url_for("brasil.entrar")))
    if st in (403, 404):
        abort(404 if item else st)
    abort(502)


# ── páginas ───────────────────────────────────────────────────────────
@bp.route("/mapa")
@exige_login()
def mapa():
    """Mapa de crises, só leitura para o Gestor Regional confirmado; o pendente volta para o próprio status."""
    if session.get("br_role") == "gestor_regional" and not _regional_confirmado():
        return redirect(url_for("brasil.regional"))
    return render_template("brasil/mapa.html")


def _bot_do_telegram() -> str:
    """Nome do bot no Telegram (TG_BOT_USUARIO, sem o @) para a dica do Começar; vazio se não for um nome válido."""
    nome = os.environ.get("TG_BOT_USUARIO", "").strip().lstrip("@")
    return nome if re.fullmatch(r"[A-Za-z0-9_]{5,32}", nome) else ""


@bp.route("/perfil")
@exige_login("volunteer", "org")
def perfil():
    st, u = como_eu("GET", f"/usuarios/{session['br_user_id']}")
    return render_template("brasil/perfil.html", u=u if st == 200 else {}, tg_bot=_bot_do_telegram())


@bp.route("/chat")
@exige_login("volunteer", "org")
def chat():
    """O chat agora mora no perfil (voluntário) e na página da campanha (ONG)."""
    return redirect(url_for("brasil.perfil") if session.get("br_role") == "volunteer" else url_for("brasil.ong"))


@bp.route("/campanhas")
@exige_login("volunteer")
def minhas_campanhas():
    return render_template("brasil/campanhas.html")


@bp.route("/ong")
@exige_login("org")
def ong():
    st, painel = como_eu("GET", f"/ong/{session['br_user_id']}/painel")
    if st != 200:  # com a API fora, o painel vazio diria "Tudo em dia"
        _falha_da_api(st)
    return render_template("brasil/ong.html", p=painel)


@bp.route("/ong/nova")
@exige_login("org")
def ong_nova():
    crise = None
    if request.args.get("crise"):
        _, lista = como_eu("GET", "/crises")
        crise = next((c for c in lista if c["id"] == request.args["crise"]), None) if isinstance(lista, list) else None
    st, eu = como_eu("GET", f"/usuarios/{session['br_user_id']}")
    local = {"lat": eu.get("lat") or None, "lon": eu.get("lon") or None} if st == 200 else {"lat": None, "lon": None}
    return render_template("brasil/ong_nova.html", crise=crise, local=local)


@bp.route("/ong/campanhas/<int:cid>")
@exige_login("org")
def ong_campanha(cid):
    st, c = como_eu("GET", f"/campanhas/{cid}")
    if st != 200:
        _falha_da_api(st, item=True)
    return render_template("brasil/ong_campanha.html", c=c)


def sem_municipio(endereco: str | None, municipio: str | None, uf: str | None) -> str:
    """Endereço sem o município (e a UF) repetidos no fim: a tela já mostra "Município · UF" ao lado."""
    e = (endereco or "").strip()
    if not municipio:
        return e
    sufixo = rf"(\s*[,/–—-]\s*{re.escape(uf)})?" if uf else ""
    return re.sub(rf"(^|[\s,/·–—-]+){re.escape(municipio)}{sufixo}\s*$", "", e, flags=re.IGNORECASE).strip()


@bp.route("/abrigo")
@exige_login("gestor_abrigo")
def abrigo():
    """Sem abrigo: cadastro em etapas. Com abrigos: o painel de um abrigo por vez, com seletor (?abrigo=<id>) e
    mapa (ADR 0005)."""
    st, lista = como_eu("GET", "/abrigos")
    abrigos = lista if st == 200 and isinstance(lista, list) else []
    erro = None if st == 200 else "Não foi possível carregar seus abrigos agora. Tente de novo."
    criar = not erro and (not abrigos or request.args.get("novo") == "1")
    atual = None
    if abrigos and not criar:
        escolhido = request.args.get("abrigo", type=int)
        atual = abrigos[0] if escolhido is None else next((x for x in abrigos if x.get("id") == escolhido), None)
        if atual is None:
            abort(404)
    return render_template("brasil/abrigo.html", abrigos=abrigos, a=atual, criar=criar, editar=None, erro=erro,
                           endereco=sem_municipio(atual.get("endereco"), atual.get("municipio"), atual.get("uf")) if atual else "",
                           com_mapa=bool(atual) and atual.get("lat") is not None and atual.get("lon") is not None,
                           dev_login=dev_login_ligado())


@bp.route("/abrigo/<int:aid>/editar")
@exige_login("gestor_abrigo")
def abrigo_editar(aid):
    st, a = como_eu("GET", f"/abrigos/{aid}")
    if st != 200:
        _falha_da_api(st, item=True)
    return render_template("brasil/abrigo.html", abrigos=[a], criar=True, editar=a, erro=None, dev_login=dev_login_ligado())


VOLTAR = {"gestor_abrigo": ("brasil.abrigo", "Meus abrigos"), "gestor_regional": ("brasil.regional", "Minha região"),
          "admin": ("brasil.admin", "Rotina")}


def _volta(aid: int | None = None) -> dict:
    """O link de volta das páginas que mais de um papel abre. O gestor volta ao painel do mesmo abrigo (aid)."""
    rota, nome = VOLTAR[session["br_role"]]
    if session["br_role"] == "gestor_abrigo" and aid is not None:
        return {"url": url_for(rota, abrigo=aid), "nome": nome}
    return {"url": url_for(rota), "nome": nome}


def _a_caminho(aid: int) -> list | None:
    """Os pedidos a caminho do abrigo, embutidos na página como o estoque (ADR 0012). None diz "não deu para
    carregar", e a tela avisa; [] diz que não há nenhum."""
    st, lista = como_eu("GET", f"/abrigos/{aid}/pedidos")
    if st != 200 or not isinstance(lista, list):
        return None
    return [p for p in lista if p.get("estado") == "a_caminho"]


def _saidas(aid: int) -> list | None:
    """O que saiu do abrigo ou centro (ADR 0013); None diz "não deu para carregar", como em _a_caminho."""
    st, lista = como_eu("GET", f"/abrigos/{aid}/saidas")
    return lista if st == 200 and isinstance(lista, list) else None


def _pagina_do_estoque(lugar: dict, **extra):
    """A mesma tela para o abrigo e para o centro."""
    aid = lugar["id"]
    st_e, estoque = como_eu("GET", f"/abrigos/{aid}/estoque")
    st_g, grupos = como_eu("GET", "/itens/grupos")
    erro = None if st_e == 200 and st_g == 200 else "Não foi possível carregar o estoque agora. Tente de novo."
    dados = {"abrigo": {"id": aid, "nome": lugar["nome"]}, "estoque": estoque if st_e == 200 else [],
             "grupos": grupos if st_g == 200 else [], "pedidos": _a_caminho(aid), "saidas": _saidas(aid), **extra}
    return render_template("brasil/estoque.html", a=lugar, dados=dados, erro=erro, volta=_volta(aid))


@bp.route("/abrigo/<int:aid>/estoque")
@exige_login("gestor_abrigo")
def abrigo_estoque(aid):
    """Estoque e necessidades do abrigo (ADR 0007). Abrigo de outro gestor: a API responde 404."""
    st, a = como_eu("GET", f"/abrigos/{aid}")
    if st != 200:
        _falha_da_api(st, item=True)
    return _pagina_do_estoque(a)


@bp.route("/abrigo/<int:aid>/pessoas")
@exige_login("gestor_abrigo")
def abrigo_pessoas(aid):
    """Pessoas do abrigo (ADR 0006): lotação, registrar chegada em etapas, saída e busca por nome.
    A busca vale para todos os abrigos só se este abrigo estiver verificado (ADR 0009)."""
    st, lista = como_eu("GET", "/abrigos")
    if st != 200 or not isinstance(lista, list):
        _falha_da_api(st)
    abrigos = lista
    a = next((x for x in abrigos if x.get("id") == aid), None)
    if a is None:
        abort(404)
    return render_template("brasil/pessoas.html", a=a, busca_todos=bool(a.get("verificado")))


def _status_regional() -> dict:
    """O status do Regional na API; guarda na sessão só para o menu mostrar ou não o Mapa (quem decide é a API)."""
    st, eu = como_eu("GET", "/regional/eu")
    if st != 200 or not isinstance(eu, dict):
        _falha_da_api(st)
    session["br_regional_confirmado"] = eu.get("status") == "confirmado"
    return eu


def _regional_confirmado() -> bool:
    return _status_regional().get("status") == "confirmado"


@bp.route("/regional")
@exige_login("gestor_regional")
def regional():
    """Tela do Gestor Regional. Pendente: só o próprio status (ADR 0010). Confirmado: o painel com o mapa e os
    abrigos que ele vê (ADR 0011)."""
    eu = _status_regional()
    if eu.get("status") != "confirmado":
        return render_template("brasil/regional.html", eu=eu)
    st, painel = como_eu("GET", "/regional/painel")
    erro = None if st == 200 else "Não foi possível carregar seus abrigos agora. Tente de novo."
    return render_template("brasil/regional_painel.html", eu=eu, painel=painel if st == 200 else None, erro=erro)


def _periodo_pedido() -> dict:
    return {k: v for k in ("de", "ate") if (v := request.args.get(k, "")[:10])}


@bp.route("/regional/relatorio")
@exige_login("gestor_regional")
def regional_relatorio():
    """Resumo por abrigo e centro da cobertura, só com contagens. Pendente volta para o próprio status."""
    if not _regional_confirmado():
        return redirect(url_for("brasil.regional"))
    pedido = _periodo_pedido()
    st, dados = como_eu("GET", "/regional/relatorio", params=pedido)
    if st == 200:
        return render_template("brasil/regional_relatorio.html", relatorio=dados, periodo=dados["periodo"], erro=None)
    erro = "Não foi possível carregar o relatório agora. Tente de novo."
    if st == 422:  # a regra do período vem em texto; data que não é data, numa lista
        erro = dados["detail"] if isinstance(dados.get("detail"), str) else "Escolha datas válidas."
    return render_template("brasil/regional_relatorio.html", relatorio=None, periodo=pedido, erro=erro)


@bp.route("/regional/relatorio.csv")
@exige_login("gestor_regional")
def regional_relatorio_csv():
    """O CSV que a API monta, com a identidade da sessão. Recusado, a página do relatório mostra o motivo."""
    if not _regional_confirmado():
        return redirect(url_for("brasil.regional"))
    pedido = _periodo_pedido()
    st, corpo, cabecalhos = api().arquivo("/regional/relatorio.csv", usuario=session["br_user_id"], params=pedido)
    if st != 200:  # o período recusado a página explica sozinha; o resto ela só sabe por aqui
        return redirect(url_for("brasil.regional_relatorio", **pedido, csv=None if st == 422 else "falhou"))
    return Response(corpo, headers={k: cabecalhos[k] for k in ("Content-Type", "Content-Disposition")} | {"Cache-Control": "no-store"})


@bp.route("/regional/municipios")
@exige_login("gestor_regional")
def regional_municipios():
    """Escolher os municípios que o Regional cobre (ADR 0011). Pendente volta para o próprio status."""
    if not _regional_confirmado():
        return redirect(url_for("brasil.regional"))
    st, cobertos = como_eu("GET", "/regional/municipios")
    erro = None if st == 200 else "Não foi possível carregar seus municípios agora. Tente de novo."
    return render_template("brasil/regional_municipios.html", cobertos=cobertos if st == 200 else [], erro=erro)


# ── centros de distribuição (ADR 0013) ────────────────────────────────
def gere_centros(f):
    """Páginas de centro: admin e Regional confirmado. O pendente volta para o próprio status."""
    @wraps(f)
    @exige_login("gestor_regional", "admin")
    def w(*a, **kw):
        if session["br_role"] == "gestor_regional" and not _regional_confirmado():
            return redirect(url_for("brasil.regional"))
        return f(*a, **kw)
    return w


def _centro(cid: int) -> dict:
    st, c = como_eu("GET", f"/centros/{cid}")
    if st != 200:
        _falha_da_api(st, item=True)
    return c


@bp.route("/centros/novo")
@gere_centros
def centro_novo():
    return render_template("brasil/centro.html", editar=None, volta=_volta())


@bp.route("/centros/<int:cid>/editar")
@gere_centros
def centro_editar(cid):
    return render_template("brasil/centro.html", editar=_centro(cid), volta=_volta())


@bp.route("/centros/<int:cid>/estoque")
@gere_centros
def centro_estoque(cid):
    return _pagina_do_estoque(_centro(cid), centro=True)


@bp.route("/admin")
@exige_login("admin")
def admin():
    return render_template("brasil/admin.html")


@bp.route("/previsoes")
@exige_login(*PAPEIS_DAS_PREVISOES)
def previsoes():
    st, r = como_eu("GET", "/previsoes", timeout=120)
    if st != 200:  # a página fica de pé, com o aviso e sem o detalhe técnico da falha
        return render_template("brasil/previsoes.html", r={"dados": []},
                               erro="Não deu para carregar as previsões agora. Tente de novo.")
    return render_template("brasil/previsoes.html", r=r, erro=None)


# ── app instalável (PWA, ADR 0017) ────────────────────────────────────
# Cor da barra do sistema em cada tema: o --papel-claro de brasil.css (o fundo do topo). Repetida em _cabeca.html
# (antes da pintura) e em cliente.js (COR_DA_BARRA, na troca de tema); test_pwa.py confere que as quatro batem.
COR_DA_BARRA = {"light": "#ffffff", "dark": "#1d1d1f"}
FUNDO_DA_ABERTURA = "#f5f5f7"  # --papel do tema claro: a tela de abertura do app instalado
ARQUIVOS_DO_OFFLINE = ("brasil.css",)  # o que a página "sem conexão" usa; o service worker guarda junto com ela


@bp.route("/manifest.webmanifest")
def manifesto():
    """Manifesto do app instalável: abre no início do Dash Brasil (que leva cada perfil à sua tela), sem a barra do navegador."""
    inicio = url_for("brasil.inicio")

    def icone(arquivo, lado, uso):
        return {"src": url_for("brasil.static", filename=f"icones/{arquivo}"), "sizes": f"{lado}x{lado}",
                "type": "image/png", "purpose": uso}

    corpo = {"id": inicio, "name": "Crisis Monitor Brasil", "short_name": "Crisis Brasil",
             "description": "Crises, abrigos, pedidos e campanhas de ajuda no Brasil.",
             "lang": "pt-BR", "dir": "ltr", "start_url": inicio, "scope": inicio, "display": "standalone",
             "background_color": FUNDO_DA_ABERTURA, "theme_color": COR_DA_BARRA["light"],
             "icons": [icone("icone-192.png", 192, "any"), icone("icone-512.png", 512, "any"),
                       icone("icone-maskable-512.png", 512, "maskable")]}
    return Response(json.dumps(corpo, ensure_ascii=False), mimetype="application/manifest+json",
                    headers={"Cache-Control": "no-cache"})


@bp.route("/offline")
def offline():
    """Página "sem conexão" que o service worker guarda e mostra quando a rede falha. Igual para todos: nada da sessão."""
    return render_template("brasil/offline.html")


@bp.route("/sw.js")
def service_worker():
    """O service worker (static/sw.js) com a versão, a página offline e os arquivos dela trocados nos marcadores. A versão
    é o hash de tudo o que ele guarda e dele mesmo: mudou um deles, o aparelho instala o novo SW e apaga o cache velho."""
    def ler(arquivo):
        with open(os.path.join(bp.static_folder, arquivo), "rb") as f:
            return f.read()

    fonte, pagina = ler("sw.js"), render_template("brasil/offline.html").encode()
    versao = hashlib.sha256(b"".join([fonte, pagina, *map(ler, ARQUIVOS_DO_OFFLINE)])).hexdigest()[:16]
    arquivos = [url_for("brasil.static", filename=a) for a in ARQUIVOS_DO_OFFLINE]
    corpo = (fonte.decode("utf-8").replace("__VERSAO__", versao).replace("__OFFLINE__", url_for("brasil.offline"))
             .replace("/*__ARQUIVOS__*/[]", json.dumps(arquivos)))
    r = Response(corpo, mimetype="text/javascript", headers={"Cache-Control": "no-cache"})
    r.set_etag(versao)  # o navegador confere o SW a cada navegação: sem mudança, responde 304 sem corpo
    return r.make_conditional(request)


@bp.route("/malha.js")
def malha_js():
    """Malha IBGE vinda da API, servida como script e guardada em memória (muda só com o deploy)."""
    if "js" not in _malha_cache:
        conteudo = api().bruto("/malha")
        if conteudo is None:
            return Response("window.MALHA=null;", mimetype="application/javascript", status=503)
        _malha_cache["js"] = b"window.MALHA=" + conteudo + b";"
    return Response(_malha_cache["js"], mimetype="application/javascript",
                    headers={"Cache-Control": "public, max-age=86400"})

