"""Telas da ONG e Minhas campanhas da voluntária (G5): localização da ONG, campanha encerrada só leitura, buscas que
falham sem virar "ninguém" e convites com segundo toque."""
import re

import pytest

CAMPANHA = {"id": 5, "org_id": 3, "title": "Apoio", "status": "active", "crisis_id": "c1", "skills_needed": ["resgate"],
            "target_volunteers": 10, "selecionados": 0, "confirmados": 0, "urgency": "media", "crisis_type": "geological",
            "crisis_severity": 4, "crisis_lat": -30.0, "crisis_lon": -51.2, "crisis_title": "Deslizamento"}


def _html(front, logar, papel, url, **respostas):
    cli, api = front
    logar(cli, papel, uid=3)
    api.respostas[("GET", "/usuarios/3")] = (200, {"id": 3, "name": "Ana", "lat": -23.5, "lon": -46.6})
    for (m, caminho), r in respostas.get("api", {}).items():
        api.respostas[(m, caminho)] = r
    r = cli.get(url)
    assert r.status_code == 200
    return r.get_data(as_text=True)


def _script(html):
    return html[html.rindex('<script type="module">'):]  # o script da página (o do shell vem antes)


@pytest.mark.parametrize("tem_local,aviso", [(False, True), (True, False)])
def test_o1_10_painel_leva_a_localizacao_da_ong(front, logar, tem_local, aviso):
    painel = {"campanhas": [], "habilidades": {}, "lacunas_perto": [], "tem_local": tem_local}
    html = _html(front, logar, "org", "/brasil/ong", api={("GET", "/ong/3/painel"): (200, painel)})
    sua = html[html.index('id="t-ong"'):html.index('id="t-todas"')]
    assert re.search(r'<a class="texto-link seta pequeno" href="/brasil/perfil">Localização da ONG</a>', sua)
    assert ("Sua ONG ainda não tem localização: as crises perto de você dependem dela." in sua) == aviso


def test_o1_17_campanha_encerrada_sem_o_formulario_do_plano(front, logar):
    html = _html(front, logar, "org", "/brasil/ong/campanhas/5", api={("GET", "/campanhas/5"): (200, CAMPANHA | {"status": "closed"})})
    assert 'id="form-editar"' not in html and "Campanha encerrada: o plano não muda mais." in html
    assert 'id="encerrar"' not in html and 'id="busca"' not in html
    assert '$("form-editar")?.addEventListener' in html  # o script não quebra sem o formulário


def test_o1_8_plano_da_campanha_ativa_confere_a_meta_e_o_nome(front, logar):
    html = _html(front, logar, "org", "/brasil/ong/campanhas/5", api={("GET", "/campanhas/5"): (200, CAMPANHA)})
    assert 'id="form-editar"' in html and "Campanha encerrada: o plano não muda mais." not in html
    assert '<input name="target_volunteers" type="number" required min="1" max="10000"' in html
    assert '<input name="title" value="Apoio" required minlength="3"' in html
    assert "O nome precisa ter pelo menos 3 letras." in _script(html)


def test_pagina_da_campanha_religa_botoes_confirma_e_pinta_pelo_tipo(front, logar):
    js = _script(_html(front, logar, "org", "/brasil/ong/campanhas/5", api={("GET", "/campanhas/5"): (200, CAMPANHA)}))
    # PWA-3 e O1-4: nenhum onclick lê e.currentTarget depois do await; o botão volta ligado na falha
    assert "e.currentTarget.disabled = true; convidar(" not in js
    assert js.count("onclick: aoConvidar(") == 5  # Convidar as N, Reenviar, Convidar (recomendado), Convidar todos, Convidar (busca)
    assert "if (!(await convidar(ids, reenviar))) b.disabled = false;" in js
    # O1-9: o sucesso tira o aviso de erro antigo
    assert js.count('avisar(msg, "");') >= 3
    # O1-16 e O1-6 (parte segura): Encerrar e Remover pedem o segundo toque; o foco volta à Equipe
    assert 'rotulo: "Encerrar campanha"' in js and 'rotulo: "Remover"' in js and js.count("comConfirmacao({") == 2
    assert "O convite deixa de valer." in js and "A pessoa já confirmou e deixa de ver a campanha." in js
    assert 'focarEquipe = () => $("t-eq").focus()' in js
    # O1-13: a crise do minimapa na cor do tipo, como no Mapa
    assert "css(`--tipo-${grupoDe(C.crisis_type)}`)" in js and "--sev" not in js
    # O1-3 e PWA-4: a busca que falha não vira "ninguém"
    assert "Não deu para buscar voluntários agora. Confira a conexão." in js and '"Tentar de novo"' in js
    assert 'window.addEventListener("online", denovo, { once: true })' in js
    assert "todos = r.ok ? r.dados : []" not in js
    # revisão R2: várias falhas seguidas deixam um ouvinte de "online" só por lista
    assert 'window.removeEventListener("online", refazerOnline.get(alvo));' in js and "refazerOnline.set(alvo, denovo);" in js
    # revisão R3: com lat de 1 casa, perto do Equador a lat é 0; só sai do minimapa quem não tem local (0, 0)
    assert "if ((v.lat || v.lon) && v.status" in js and "if (v.lat && v.status" not in js
    # revisão R5: a Equipe que não veio não vira "Ninguém convidado ainda."
    assert "equipe = v.ok ? v.dados : []" not in js and "else avisar(msg, v.erro);" in js
    assert 'naoCarregou($("equipe"), "Não deu para carregar a equipe agora.",' in js


def test_nova_campanha_nao_guarda_falha_e_avisa_campanha_ativa(front, logar):
    js = _script(_html(front, logar, "org", "/brasil/ong/nova"))
    assert "Não deu para buscar voluntários agora. Confira a conexão." in js
    assert "Não deu para buscar as crises agora. Confira a conexão." in js
    assert 'window.addEventListener("online", denovo, { once: true })' in js
    for guardava in ("todos = r.ok ? r.dados : []", "(r.ok ? r.dados.lacunas : [])", "O.ranking = r.ok ? r.dados"):
        assert guardava not in js
    # O1-11: a busca não oferece quem já está no ranking; a pessoa adicionada traz as habilidades do plano
    assert "jaNaLista(O.ranking, O.conv)" in js and "extraDaBusca(v, O.hab)" in js and "habilidades_comuns: []" not in js
    # O1-12 (parte segura): campanha ativa da ONG na mesma crise
    assert "Sua ONG já tem uma campanha ativa nesta crise. " in js and '"Abrir a campanha"' in js
    # O1-7 e O1-8: nome e meta conferidos antes do Continuar
    assert "O nome precisa ter pelo menos 3 letras." in js and "Quantas pessoas: de 1 a 10000." in js
    assert "Math.max(1, Number(e.target.value) || 1)" not in js
    # revisão R1: O.meta só guarda valor válido (as outras etapas usam O.meta); o Publicar confere de novo
    assert 'O.meta = e.target.value === ""' not in js and "metaOk = metaValida(n); if (metaOk) O.meta = n;" in js
    assert "if (!metaValida(O.meta) || O.titulo.trim().length < 3) { avisar(msg, \"Confira o plano: nome e quantas pessoas.\"); return; }" in js
    # revisão R2: um ouvinte de "online" por lista
    assert 'window.removeEventListener("online", refazerOnline.get(alvo));' in js and "refazerOnline.set(alvo, denovo);" in js
    # O1-14: singular
    assert 'const nPessoas = (n) => `${n} ${n === 1 ? "pessoa" : "pessoas"}`;' in js
    assert re.findall(r"(?<![\w.])pessoas\(", js) == ["pessoas("]  # só a lista de convidados da etapa usa esse nome
    assert "`${O.meta} pessoas" not in js


def test_minhas_campanhas_tenta_de_novo_e_pede_segundo_toque(front, logar):
    js = _script(_html(front, logar, "volunteer", "/brasil/campanhas"))
    # P1-V1: a lista diz que não carregou e tenta de novo (botão ou rede de volta)
    assert "Não deu para carregar seus convites agora. " in js and '"Tentar de novo"' in js
    assert 'window.addEventListener("online", carregar, { once: true })' in js
    # V1-9: Recusar e "Não posso mais ir" com a caixa de confirmação
    assert "A ONG vê na hora que você recusou." in js and 'rotulo: "Não posso mais ir"' in js
    assert "A ONG vê na hora que você desistiu." in js and '"Você saiu da campanha."' in js
    assert js.count("comConfirmacao({") == 2
    # O1-2: convite de campanha encerrada sem botões e fora do badge
    assert "convitePendente }" in js.split("\n", 2)[1] and "r.dados.filter(convitePendente).length" in js
    assert "Campanha encerrada" in js
    assert "O convite que você recebeu não vale mais" not in js
    # revisão R6: depois de responder, o foco vai para o mesmo convite (ou para o título da página)
    assert '<h1 id="t-camp" tabindex="-1">Minhas campanhas</h1>' in _html(front, logar, "volunteer", "/brasil/campanhas")
    assert 'el("li", { "data-cv": String(c.cv_id) }, f)' in js and 'class: "item-titulo", tabindex: "-1"' in js
    assert '(lista.querySelector(`[data-cv="${cv_id}"] .item-titulo`) || document.getElementById("t-camp")).focus();' in js
    assert js.count("await depois(r, ") == 2 and js.count(", c.cv_id);") == 1 and "await depois(r, ok, cv_id);" in js
