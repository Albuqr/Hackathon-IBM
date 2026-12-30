"""Rotina do admin (/brasil/admin): o que a página carrega e os textos de que as correções dependem.

As regras puras ficam em static/admin.js e static/sensiveis.js, testadas em admin.test.mjs e sensiveis.test.mjs; aqui
fica a conferência de que a página as usa."""
import re


def _pagina(front, logar):
    cli, _ = front
    logar(cli, "admin", uid=1)
    r = cli.get("/brasil/admin")
    assert r.status_code == 200
    return cli, r.get_data(as_text=True)


def _script(html: str) -> str:
    """O script da rotina (o de base.html também é de módulo)."""
    return next(s for s in re.findall(r'<script type="module">(.*?)</script>', html, re.S) if "etapas.js" in s)


def test_admin_carrega_admin_js_e_o_arquivo_e_servido(front, logar):
    cli, html = _pagina(front, logar)
    assert "/brasil/static/admin.js" in html
    js = cli.get("/brasil/static/admin.js")
    assert js.status_code == 200 and "export const textoConfirmarRegional" in js.get_data(as_text=True)


def test_confirmar_regional_pede_segundo_toque(front, logar):
    """R7-6: o Confirmar de cada Regional é comConfirmacao, com o texto de textoConfirmarRegional e o erro na caixa."""
    _, html = _pagina(front, logar)
    js = _script(html)
    assert "comConfirmacao({ rotulo: \"Confirmar\", aviso: textoConfirmarRegional(g)" in js
    assert '"Confirmar Regional"' in js and '"Confirmando…"' in js
    confirmar = js[js.index("async function confirmar(g, li)"):]
    confirmar = confirmar[:confirmar.index("\n    }\n")]
    assert "return r.erro;" in confirmar and "avisar(msg, r.erro)" not in confirmar  # R7-4: erro dentro da caixa
    assert 'avisar(msg, "")' in confirmar  # PWA-8: o erro velho some no sucesso
    assert "if (estava) confirmados++" in confirmar
    # revisão R1: a caixa aberta vai para uma linha só dela; sem wrap, no desktop ela espreme o nome até 0 px
    linha = js[js.index("const linha = (g) =>"):js.index("async function confirmar(g, li)")]
    assert 'li.style.flexWrap = "wrap"' in linha and 'caixa.style.flex = "1 1 100%"' in linha


def test_decidir_noticia_manda_o_estado_visto_e_trata_o_conflito(front, logar):
    """AD1-1 (tela), R7-4 e PWA-8: de nao_verificada, aviso do 409, erro na linha e #msg limpo no sucesso."""
    _, html = _pagina(front, logar)
    js = _script(html)
    decidir = js[js.index("async function decidir(n, a, e)"):]
    decidir = decidir[:decidir.index("\n    }\n")]
    assert 'de: "nao_verificada"' in decidir
    assert "Essa notícia já foi decidida em outra tela. A lista foi atualizada." in decidir
    assert "erroPerto(" in decidir and "avisar(msg, r.erro)" not in decidir
    assert 'avisar(msg, "")' in decidir
    assert "x.disabled = true" in decidir  # botões travados durante o pedido
    erro = decidir[decidir.index("if (!r.ok)"):]
    erro = erro[:erro.index("return;")]
    assert 'erroPerto(li.querySelector(".acoes")' in erro  # revisão R3: o erro embaixo dos botões, não entre texto e botões
    assert 'li.style.flexWrap = "wrap"' in erro
    assert 'e.target.closest("button")?.focus()' in erro  # revisão R2: o botão desligado perdeu o foco; ele volta


def test_rotina_avisa_quando_nao_carrega(front, logar):
    """AD1-3: rotinaCarregou decide se o checklist é montado; a fila diz que não carregou em vez de 'Fila vazia.'."""
    _, html = _pagina(front, logar)
    js = _script(html)
    assert "rotinaCarregou({ status_coleta: sc, nao_verificadas: rn, regionais_pendentes: rg, sensiveis_pendentes: se })" in js
    assert "Não deu para carregar a rotina agora. Tente de novo." in js and '"Tentar de novo"' in js
    assert "Não deu para carregar a fila." in js


def test_rotina_usa_as_regras_de_admin_js(front, logar):
    """AD1-4, AD1-5 e X2-1: a coleta recente, o texto do fim e o abrigo sem Regional vêm das funções puras."""
    _, html = _pagina(front, logar)
    js = _script(html)
    assert "coletaRecente(coleta)" in js and "dicaColeta(coleta" in js
    # revisão R4: o pular usa o último sucesso e o fim só diz "Dados de hoje" com coleta recente
    assert '"Usar a coleta de " + fmt(ultimoOk)' in js and "tentativa_em).sort().pop()), onclick: ok" not in js
    assert "dadosDeHoje: coletaRecente(coleta)" in js
    assert "textoFinalRotina({" in js and '"Decidir agora"' in js and "ck.abrir(i)" in js
    assert "pedeAtencao(sensiveis) || semRegionalPedeOlhar(sensiveis)" in js
    assert "Sem Regional no município: só você vê as necessidades" in js
    assert "Abrigo de proteção em município sem Regional fica só com você até um Regional cobrir o município." in js
