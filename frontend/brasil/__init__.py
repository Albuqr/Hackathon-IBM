"""Dash Brasil — páginas /brasil/... do frontend do Crisis Monitor (ADR 0001, ADR 0004).

Fala só com a API /brasil/... (nunca abre banco). A sessão usa chaves próprias
(br_user_id, br_role, br_nome, br_regional_confirmado) porque os IDs vêm do brasil.db, não do banco do Crisis.
O navegador só alcança a API pelo encaminhador (/brasil/acao/<nome>), que aplica a POLITICA.
"""
import os
import re
from functools import wraps

from flask import (Blueprint, Response, abort, current_app, jsonify, redirect, render_template, request,
                   session, url_for)

from token_api import modo_dev

from .api_cliente import ApiHttp
from .encaminhador import Recusa, encaminhar

PERFIS = {"voluntario": "volunteer", "ong": "org", "ong2": "org", "admin": "admin", "gestor": "gestor_abrigo", "gestor2": "gestor_abrigo",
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


@bp.context_processor
def contexto():
    nome = session.get("br_nome") or ""
    return {"br_nome": nome, "br_role": session.get("br_role"), "br_ve_mapa": session.get("br_role") not in (None, "gestor_regional")
            or bool(session.get("br_regional_confirmado")), "br_papel": NOME_PAPEL.get(session.get("br_role"), ""),
            "br_iniciais": "".join(p[0] for p in nome.split()[:2]).upper() or "?"}


# ── páginas de erro ───────────────────────────────────────────────────
FORA_DO_AR = ("Serviço indisponível no momento", "Não conseguimos falar com o sistema agora. Tente de novo em alguns minutos.")
ERROS = {
    401: ("Sua sessão expirou", "Entre de novo para continuar."),
    403: ("Seu perfil não abre esta página", "Ela é para outro tipo de conta."),
    404: ("Página não encontrada", "O endereço não existe, ou é de algo que a sua conta não gere."),
    500: ("Algo deu errado", "O erro é nosso, não seu. Volte ao início e tente de novo."),
    502: FORA_DO_AR,
    503: FORA_DO_AR,
}


def nao_veio(st: int):
    """A API não entregou o que a página pediu pelo id. O 403 vira 404, para não dizer que a coisa existe."""
    abort({401: 401, 403: 404, 404: 404}.get(st, 502))


def pagina_de_erro(e):
    """O erro com o visual do app. Registrada no app inteiro porque um endereço inventado em /brasil/ não chega a rota
    nenhuma; fora de /brasil/, e no encaminhador e nos arquivos, a resposta é a de antes."""
    if not request.path.startswith(f"{bp.url_prefix}/") or request.endpoint in ("brasil.acao", "brasil.static"):
        return e
    titulo, texto = ERROS[e.code]
    return render_template("brasil/erro.html", titulo=titulo, texto=texto, entrar=e.code == 401, **contexto()), e.code


for _codigo in ERROS:
    bp.app_errorhandler(_codigo)(pagina_de_erro)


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
        erro = d.get("detail", "Não foi possível entrar") if isinstance(d, dict) else "Não foi possível entrar"
    return render_template("brasil/entrar.html", erro=erro, dev_login=dev_login_ligado())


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


@bp.route("/sair")
def sair():
    for k in ("br_user_id", "br_role", "br_nome", "br_regional_confirmado"):
        session.pop(k, None)
    return redirect(url_for("brasil.entrar"))


# ── encaminhador (FR-023) ─────────────────────────────────────────────
@bp.route("/acao/<nome>", methods=["POST"])
def acao(nome):
    if nome.startswith("dev_") and not dev_login_ligado():
        abort(404)
    if "br_user_id" not in session:
        return jsonify({"detail": "Entre para continuar"}), 401
    if not request.is_json:  # formulário de outro site não chega aqui (CSRF)
        return jsonify({"detail": "Envie JSON"}), 415
    try:
        st, d = encaminhar(api(), nome, session.get("br_role"), session["br_user_id"], request.get_json(silent=True) or {})
    except Recusa as r:
        return jsonify({"detail": r.detalhe}), r.status
    return jsonify(d), st


# ── páginas ───────────────────────────────────────────────────────────
@bp.route("/mapa")
@exige_login()
def mapa():
    """Mapa de crises, só leitura para o Gestor Regional confirmado; o pendente volta para o próprio status."""
    if session.get("br_role") == "gestor_regional" and not _regional_confirmado():
        return redirect(url_for("brasil.regional"))
    return render_template("brasil/mapa.html")


@bp.route("/perfil")
@exige_login("volunteer", "org")
def perfil():
    st, u = como_eu("GET", f"/usuarios/{session['br_user_id']}")
    return render_template("brasil/perfil.html", u=u if st == 200 else {})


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
    return render_template("brasil/ong.html", p=painel if st == 200 else {})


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
        nao_veio(st)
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
        nao_veio(st)
    return render_template("brasil/abrigo.html", abrigos=[a], criar=True, editar=a, erro=None, dev_login=dev_login_ligado())


VOLTAR = {"gestor_abrigo": ("brasil.abrigo", "Meus abrigos"), "gestor_regional": ("brasil.regional_centros", "Centros de distribuição"),
          "admin": ("brasil.admin", "Rotina")}


def _volta() -> dict:
    """O link de volta das páginas que mais de um papel abre."""
    rota, nome = VOLTAR[session["br_role"]]
    return {"url": url_for(rota), "nome": nome}


def _a_caminho(aid: int) -> list | None:
    """O que vem para o abrigo, embutido na página como o estoque (ADR 0012): a caminho, aguardando a saída da origem, ou
    vencido há menos de 24 horas, que ainda aceita "Chegou mesmo assim" (ADR 0020). None diz "não deu para
    carregar", e a tela avisa; [] diz que não há nenhum."""
    st, lista = como_eu("GET", f"/abrigos/{aid}/pedidos")
    if st != 200 or not isinstance(lista, list):
        return None
    return [p for p in lista if p.get("estado") in ("a_caminho", "aguardando_saida") or p.get("chegou_ate")]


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
    return render_template("brasil/estoque.html", a=lugar, dados=dados, erro=erro, volta=_volta())


@bp.route("/abrigo/<int:aid>/estoque")
@exige_login("gestor_abrigo")
def abrigo_estoque(aid):
    """Estoque e necessidades do abrigo (ADR 0007). Abrigo de outro gestor: a API responde 404."""
    st, a = como_eu("GET", f"/abrigos/{aid}")
    if st != 200:
        nao_veio(st)
    return _pagina_do_estoque(a)


@bp.route("/abrigo/<int:aid>/taxas")
@exige_login("gestor_abrigo")
def abrigo_taxas(aid):
    """Taxas de consumo e margem do abrigo (ADR 0019). Abrigo de outro gestor: a API responde 404."""
    st, a = como_eu("GET", f"/abrigos/{aid}")
    if st != 200:
        nao_veio(st)
    st_t, taxas = como_eu("GET", f"/abrigos/{aid}/taxas")
    return render_template("brasil/taxas.html", a=a, taxas=taxas if st_t == 200 else None)


@bp.route("/abrigo/<int:aid>/pessoas")
@exige_login("gestor_abrigo")
def abrigo_pessoas(aid):
    """Pessoas do abrigo (ADR 0006): lotação, registrar chegada em etapas, saída e busca por nome.
    A busca vale para todos os abrigos só se este abrigo estiver verificado (ADR 0009)."""
    st, lista = como_eu("GET", "/abrigos")
    if st != 200 or not isinstance(lista, list):
        abort(st if st in (401, 403, 404) else 502)
    abrigos = lista
    a = next((x for x in abrigos if x.get("id") == aid), None)
    if a is None:
        abort(404)
    return render_template("brasil/pessoas.html", a=a, busca_todos=bool(a.get("verificado")))


def _status_regional() -> dict:
    """O status do Regional na API; guarda na sessão só para o menu mostrar ou não o Mapa (quem decide é a API)."""
    st, eu = como_eu("GET", "/regional/eu")
    if st != 200 or not isinstance(eu, dict):
        abort(st if st in (401, 403, 404) else 502)
    session["br_regional_confirmado"] = eu.get("status") == "confirmado"
    return eu


def _regional_confirmado() -> bool:
    return _status_regional().get("status") == "confirmado"


@bp.route("/regional")
@exige_login("gestor_regional")
def regional():
    """A entrada do Gestor Regional. Pendente: só o próprio status (ADR 0010). Confirmado: as Necessidades."""
    eu = _status_regional()
    if eu.get("status") != "confirmado":
        return render_template("brasil/regional.html", eu=eu)
    return redirect(url_for("brasil.regional_necessidades"))


def pagina_do_regional(f):
    """Páginas que só o Regional confirmado abre. O pendente volta para o próprio status."""
    @wraps(f)
    @exige_login("gestor_regional")
    def w(*a, **kw):
        if not _regional_confirmado():
            return redirect(url_for("brasil.regional"))
        return f(*a, **kw)
    return w


@bp.route("/regional/abrigos")
@pagina_do_regional
def regional_abrigos():
    return render_template("brasil/regional_lista.html", centros=False)


@bp.route("/regional/centros")
@pagina_do_regional
def regional_centros():
    return render_template("brasil/regional_lista.html", centros=True)


@bp.route("/regional/abrigos/<int:aid>")
@pagina_do_regional
def regional_abrigo(aid: int):
    """O abrigo só para ler, com "Mandar" (ADR 0021). O resto da página vem pelas ações, e se atualiza a cada minuto."""
    st, a = como_eu("GET", f"/regional/abrigos/{aid}")
    if st != 200:
        nao_veio(st)
    st_g, grupos = como_eu("GET", "/itens/grupos")
    return render_template("brasil/regional_abrigo.html", abrigo={"id": a["id"], "nome": a["nome"]}, grupos=grupos if st_g == 200 else [])


@bp.route("/regional/mapa")
@pagina_do_regional
def regional_mapa():
    return render_template("brasil/regional_mapa.html")


@bp.route("/regional/necessidades")
@pagina_do_regional
def regional_necessidades():
    """O que falta nos lugares que o Regional vê, com as origens sugeridas (ADR 0021). Pendente volta para o próprio status."""
    return render_template("brasil/regional_necessidades.html")


@bp.route("/regional/itens-novos")
@pagina_do_regional
def regional_itens_novos():
    """Os itens que os gestores criaram, para aprovar ou juntar (ADR 0022)."""
    st, grupos = como_eu("GET", "/itens/grupos")
    if st != 200:
        nao_veio(st)
    return render_template("brasil/regional_itens_novos.html", grupos=grupos)


def _periodo_pedido() -> dict:
    return {k: v for k in ("de", "ate") if (v := request.args.get(k, "")[:10])}


@bp.route("/regional/busca")
@pagina_do_regional
def regional_busca():
    """Busca de pessoas por nome nos abrigos que o Regional vê (ADR 0017). Pendente volta para o próprio status."""
    return render_template("brasil/regional_busca.html")


@bp.route("/regional/relatorio")
@pagina_do_regional
def regional_relatorio():
    """Resumo por abrigo e centro da cobertura, só com contagens. Pendente volta para o próprio status."""
    pedido = _periodo_pedido()
    st, dados = como_eu("GET", "/regional/relatorio", params=pedido)
    if st == 200:
        return render_template("brasil/regional_relatorio.html", relatorio=dados, periodo=dados["periodo"], erro=None)
    erro = "Não foi possível carregar o relatório agora. Tente de novo."
    if st == 422:  # a regra do período vem em texto; data que não é data, numa lista
        erro = dados["detail"] if isinstance(dados.get("detail"), str) else "Escolha datas válidas."
    return render_template("brasil/regional_relatorio.html", relatorio=None, periodo=pedido, erro=erro)


@bp.route("/regional/relatorio.csv")
@pagina_do_regional
def regional_relatorio_csv():
    """O CSV que a API monta, com a identidade da sessão. Recusado, a página do relatório mostra o motivo."""
    pedido = _periodo_pedido()
    st, corpo, cabecalhos = api().arquivo("/regional/relatorio.csv", usuario=session["br_user_id"], params=pedido)
    if st != 200:  # o período recusado a página explica sozinha; o resto ela só sabe por aqui
        return redirect(url_for("brasil.regional_relatorio", **pedido, csv=None if st == 422 else "falhou"))
    return Response(corpo, headers={k: cabecalhos[k] for k in ("Content-Type", "Content-Disposition")} | {"Cache-Control": "no-store"})


@bp.route("/regional/municipios")
@pagina_do_regional
def regional_municipios():
    """Escolher os municípios que o Regional cobre (ADR 0011). Pendente volta para o próprio status."""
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
        nao_veio(st)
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


# ── a ONG e seus abrigos (ADR 0018): as telas buscam os dados pelo encaminhador ──
@bp.route("/ong/abrigos")
@exige_login("org")
def ong_abrigos():
    return render_template("brasil/ong_abrigos.html")


@bp.route("/ong/abrigos/novo")
@exige_login("org")
def ong_abrigo_novo():
    return render_template("brasil/ong_abrigo_novo.html")


@bp.route("/ong/pedido")
@exige_login("org")
def ong_pedido():
    return render_template("brasil/ong_pedido.html")


@bp.route("/convite")
@exige_login("gestor_abrigo")
def convite():
    """O gestor de abrigo usa o código de convite de uma ONG."""
    return render_template("brasil/convite.html")


@bp.route("/admin")
@exige_login("admin")
def admin():
    return render_template("brasil/admin.html")


@bp.route("/previsoes")
@exige_login(*PAPEIS_DAS_PREVISOES)
def previsoes():
    st, r = como_eu("GET", "/previsoes", timeout=120)
    if st != 200:
        r = {"dados": [], "texto": r.get("detail", "") if isinstance(r, dict) else "", "avisos": []}
    return render_template("brasil/previsoes.html", r=r)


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

