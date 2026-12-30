"""O código de static/pessoas.js, lido como texto: o que a tela de pessoas nunca pode fazer (ADR 0006 e 0008).
Vieram de test_frontend.py (commit 153d3a7)."""
import os
import re

BASE = os.path.join(os.path.dirname(__file__), "..", "static")


def _ler(nome: str) -> str:
    with open(os.path.join(BASE, nome), encoding="utf-8") as f:
        return f.read()


def test_busca_de_abrigados_vai_no_corpo_e_nunca_na_url(front, logar):
    """O nome buscado não pode cair no log de acesso: o encaminhador manda no corpo do POST, e a tela usa `corpo`."""
    cli, api = front
    logar(cli, "gestor_abrigo", uid=9)
    api.respostas[("POST", "/abrigos/4/busca")] = (200, {"escopo": "este_abrigo", "resultados": [], "limite": 50})
    r = cli.post("/brasil/acao/buscar_abrigados", json={"p": {"abrigo_id": 4}, "corpo": {"nome": "Joana Fictícia"}})
    assert r.status_code == 200
    assert api.chamadas[-1] == ("POST", "/abrigos/4/busca", 9, {"nome": "Joana Fictícia"}, None)
    js = _ler("pessoas.js")
    assert 'acao("buscar_abrigados", { p: { abrigo_id: abrigo.id }, corpo: { nome: termo } })' in js
    assert 'este_abrigo: "Buscando só neste abrigo até ele ser verificado."' in js and "meus_abrigos:" not in js
    # dica de nome e sobrenome; o aviso do limite da busca olha o escopo e o limite de outros abrigos
    assert "r.dados.aviso" in js and "avisoDoLimite(r.dados, achados)" in js
    assert "dados.limite_outros" in js and 'escopo === "este_abrigo"' in js


def test_tela_de_pessoas_nao_usa_dialogos_do_navegador_nem_console():
    js = _ler("pessoas.js")
    for proibido in ("alert(", "confirm(", "prompt(", "console."):
        assert proibido not in js


def test_busca_de_outro_abrigo_mostra_so_nome_e_contato():
    """ADR 0008: resultado de outro abrigo só tem nome, meu_abrigo e contato; a tela não lê abrigo/datas dele."""
    js = _ler("pessoas.js")
    bloco = js[js.index("resultados.replaceChildren(...achados.map"):]
    bloco = bloco[:bloco.index("}));")]
    outro, meu = re.match(r".*?const meta = !x\.meu_abrigo \? (.*?) : (.*)", bloco, re.S).groups()
    assert set(re.findall(r"x\.(\w+)", outro)) == {"contato"}
    assert {"nome_mae", "cpf", "abrigo", "entrada_em", "presente", "saida_em"} <= set(re.findall(r"x\.(\w+)", meu))


def test_cpf_aparece_sempre_no_span_cpf_que_nao_quebra():
    """Em 390px o CPF não pode quebrar no meio: todo CPF exibido passa por cpfParte (span.cpf, nowrap no CSS)."""
    js = _ler("pessoas.js")
    css = _ler("brasil.css")
    assert re.search(r"\.cpf\s*\{[^}]*white-space:\s*nowrap", css)
    assert 'class: "cpf"' in js and js.count("cpfFormatado(") == 1  # só o helper formata
    assert "`CPF ${" not in js  # nenhum "CPF 000..." montado como texto puro
    assert js.count("cpfParte(") == 3  # lista, confirmação e busca
