"""App instalável do Dash Brasil (PWA, ADR 0017): manifesto, ícones, service worker, página sem conexão e a cabeça
comum das páginas. O service worker nunca guarda uma tela nem uma resposta do encaminhador (ADR 0006)."""
import glob
import json
import os
import re
import shutil
import struct

import pytest

PASTA = os.path.join(os.path.dirname(__file__), "..")
MOLDES = os.path.join(PASTA, "templates", "brasil")
ESTATICOS = os.path.join(PASTA, "static")


def _ler(*caminho):
    with open(os.path.join(*caminho), encoding="utf-8") as f:
        return f.read()


def _lados_do_png(dados: bytes):
    assert dados[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", dados[16:24])  # largura e altura, do bloco IHDR


def _sw(cli):
    r = cli.get("/brasil/sw.js")
    assert r.status_code == 200
    js = r.get_data(as_text=True)
    return r, js, re.search(r'const VERSAO = "([0-9a-f]{16})";', js).group(1)


def test_manifesto_abre_no_inicio_do_brasil_em_tela_cheia(front):
    cli, api = front
    r = cli.get("/brasil/manifest.webmanifest")
    assert r.status_code == 200 and r.mimetype == "application/manifest+json"
    m = json.loads(r.get_data(as_text=True))
    assert m["name"] == "Crisis Monitor Brasil" and m["short_name"] == "Crisis Brasil"
    assert len(m["short_name"]) <= 15  # cabe embaixo do ícone na tela inicial
    assert m["id"] == m["start_url"] == m["scope"] == "/brasil/"
    assert m["display"] == "standalone" and m["lang"] == "pt-BR"
    assert api.chamadas == []  # nem API nem sessão: o navegador baixa o manifesto sozinho


def test_icones_do_manifesto_existem_no_tamanho_declarado(front):
    cli, _ = front
    icones = json.loads(cli.get("/brasil/manifest.webmanifest").get_data(as_text=True))["icons"]
    assert {(i["sizes"], i["purpose"]) for i in icones} >= {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")}
    for i in icones:
        r = cli.get(i["src"])
        assert r.status_code == 200 and r.mimetype == "image/png", i["src"]
        lado = int(i["sizes"].split("x")[0])
        assert _lados_do_png(r.data) == (lado, lado), i["src"]
        r.close()
    r = cli.get("/brasil/static/icones/apple-touch-icon.png")
    assert r.status_code == 200 and _lados_do_png(r.data) == (180, 180)
    r.close()


def test_cor_da_barra_e_a_mesma_no_css_na_cabeca_no_cliente_e_no_manifesto(front):
    """A barra do sistema tem a cor do topo (--papel-claro) nos dois temas, antes da pintura e depois de trocar o tema."""
    import brasil
    cli, _ = front
    css = _ler(ESTATICOS, "brasil.css")
    claro = re.search(r":root \{.*?--papel-claro: (#[0-9a-f]{6})", css, re.S).group(1)
    escuro = re.search(r':root\[data-theme="dark"\] \{.*?--papel-claro: (#[0-9a-f]{6})', css, re.S).group(1)
    assert brasil.COR_DA_BARRA == {"light": claro, "dark": escuro}
    cabeca = _ler(MOLDES, "_cabeca.html")
    assert f'<meta name="theme-color" content="{claro}">' in cabeca
    assert f't === "dark" ? "{escuro}" : "{claro}"' in cabeca
    assert f'COR_DA_BARRA = {{ light: "{claro}", dark: "{escuro}" }}' in _ler(ESTATICOS, "cliente.js")
    m = json.loads(cli.get("/brasil/manifest.webmanifest").get_data(as_text=True))
    assert m["theme_color"] == claro
    assert m["background_color"] == re.search(r":root \{.*?--papel: (#[0-9a-f]{6})", css, re.S).group(1)


def test_service_worker_vem_com_versao_e_o_navegador_confere_a_cada_vez(front):
    cli, api = front
    r, js, versao = _sw(cli)
    assert r.mimetype == "text/javascript" and r.headers["Cache-Control"] == "no-cache"
    assert not re.search(r"__(VERSAO|OFFLINE|ARQUIVOS)__", js)
    assert 'const OFFLINE = "/brasil/offline";' in js
    assert json.loads(re.search(r"const ARQUIVOS = (\[.*?\]);", js).group(1)) == ["/brasil/static/brasil.css"]
    assert _sw(cli)[2] == versao  # estável enquanto nada muda
    assert cli.get("/brasil/sw.js", headers={"If-None-Match": r.headers["ETag"]}).status_code == 304
    assert api.chamadas == []


def test_versao_do_service_worker_muda_quando_muda_o_que_ele_guarda(front, monkeypatch, tmp_path):
    import brasil
    cli, _ = front
    for arquivo in ("sw.js", "brasil.css"):
        shutil.copy(os.path.join(ESTATICOS, arquivo), tmp_path / arquivo)
    monkeypatch.setattr(brasil.bp, "static_folder", str(tmp_path))
    antes = _sw(cli)[2]
    with open(tmp_path / "brasil.css", "a", encoding="utf-8") as f:
        f.write("\n.novo { color: red; }\n")
    depois = _sw(cli)[2]
    assert depois != antes
    with open(tmp_path / "sw.js", "a", encoding="utf-8") as f:
        f.write("\n// mudou\n")
    assert _sw(cli)[2] not in (antes, depois)


def test_service_worker_nunca_guarda_tela_nem_resposta_do_encaminhador():
    """ADR 0006 e 0017: só GET da mesma origem; guarda só a página sem conexão e os arquivos dela, na instalação.
    Quem quiser guardar mais (cache.put, outra lista) precisa rever o ADR 0017 antes."""
    js = _ler(ESTATICOS, "sw.js")
    codigo = js.split("*/", 1)[1]  # sem o comentário do topo
    assert 'if (pedido.method !== "GET") return;' in codigo
    assert "url.origin !== self.location.origin) return;" in codigo
    assert codigo.count("cache.addAll([OFFLINE, ...ARQUIVOS])") == 1
    assert ".put(" not in codigo and "/acao" not in codigo
    assert re.findall(r"caches\.match\(([^)]*)\)", codigo) == ["OFFLINE", "url.pathname"]


def test_pagina_sem_conexao_abre_sem_login_e_e_igual_para_todos(front, logar):
    cli, api = front
    r = cli.get("/brasil/offline")
    sem_login = r.get_data(as_text=True)
    assert r.status_code == 200 and "Sem conexão." in sem_login and 'id="tentar-de-novo"' in sem_login
    assert 'href="/brasil/static/brasil.css"' in sem_login
    logar(cli, "gestor_regional", uid=42)
    with cli.session_transaction() as s:
        s["br_nome"] = "Fulana Sigilosa"
    logado = cli.get("/brasil/offline").get_data(as_text=True)
    assert logado == sem_login  # fica guardada no aparelho: nada da sessão
    assert "Fulana" not in logado and "/brasil/sair" not in logado and 'class="abas"' not in logado
    assert api.chamadas == []


def _cabeca_do_app(html: str, url: str):
    assert html.count('<meta charset="utf-8">') == 1 and html.index('<meta charset="utf-8">') < 1024, url
    assert '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">' in html, url
    assert html.count('<meta name="theme-color"') == 1, url
    assert '<link rel="manifest" href="/brasil/manifest.webmanifest">' in html, url
    assert 'rel="apple-touch-icon" href="/brasil/static/icones/apple-touch-icon.png"' in html, url
    assert 'navigator.serviceWorker.register("/brasil/sw.js", { scope: "/brasil/" })' in html, url
    assert html.count('localStorage.getItem("br-tema")') == 1, url


@pytest.mark.parametrize("url,status", [("/brasil/entrar", 200), ("/brasil/cadastro", 200), ("/brasil/cadastro/regional", 200),
                                        ("/brasil/offline", 200), ("/brasil/nao-existe", 404)])
def test_paginas_soltas_tem_a_cabeca_do_app_instalavel(front, url, status):
    cli, _ = front
    r = cli.get(url)
    assert r.status_code == status
    _cabeca_do_app(r.get_data(as_text=True), url)


def test_paginas_do_shell_tem_a_cabeca_do_app_instalavel(front, logar):
    cli, _ = front
    logar(cli, "admin", uid=1)
    r = cli.get("/brasil/admin")
    assert r.status_code == 200
    _cabeca_do_app(r.get_data(as_text=True), "/brasil/admin")


def test_todo_molde_solto_do_brasil_usa_a_cabeca_comum():
    """Página nova que não herda de base.html inclui _cabeca.html em vez de repetir viewport, tema e PWA."""
    textos = {os.path.basename(m): _ler(m) for m in glob.glob(os.path.join(MOLDES, "*.html"))}
    soltos = {n for n, t in textos.items() if "<head" in t and "{% extends" not in t}
    assert soltos >= {"base.html", "entrar.html", "cadastro.html", "cadastro_regional.html", "erro.html", "offline.html"}
    for n in soltos:
        assert '{% include "brasil/_cabeca.html" %}' in textos[n], n
        assert 'name="viewport"' not in textos[n] and "br-tema" not in textos[n], n
