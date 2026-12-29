"""Começar da voluntária e perfil da ONG (templates/brasil/perfil.html): o que a página manda ao navegador.
V1-2, V1-3, V1-4 (parte segura), V1-5, V1-6, V1-7, V1-9 e O1-2 (partes da etapa 5), V1-10, V1-11 (título), V1-15,
V1-17, V1-18 e V1-19."""
import re

import pytest

U = {"id": 3, "name": "Ana Souza", "phone": "", "skills": ["resgate"], "lat": -30.03, "lon": -51.22, "radius_km": 100,
     "available": 1, "link_code": "MIRM-2VOK", "municipio": "Porto Alegre", "uf": "RS"}


def _perfil(front, logar, monkeypatch, bot="", papel="volunteer", u=U):
    cli, api = front
    monkeypatch.setenv("TG_BOT_USUARIO", bot)
    logar(cli, papel, uid=3)
    api.respostas[("GET", "/usuarios/3")] = (200, u)
    r = cli.get("/brasil/perfil")
    assert r.status_code == 200
    return r.get_data(as_text=True)


def _script(html):
    return html[html.index('<script type="module">'):]


def test_carrega_perfil_js_e_passa_o_municipio(front, logar, monkeypatch):
    html = _perfil(front, logar, monkeypatch)
    assert re.search(r'from "/brasil/static/perfil\.js', html)
    dados = html[html.index('id="br-perfil"'):]
    dados = dados[:dados.index("</script>")]
    assert '"municipio": "Porto Alegre"' in dados and '"uf": "RS"' in dados


def test_nome_e_telefone_com_os_limites_da_api(front, logar, monkeypatch):
    js = _script(_perfil(front, logar, monkeypatch))
    assert 'el("input", { name: "name", value: U.name, autocomplete: "name", required: true, minlength: "2", maxlength: "200" })' in js
    assert 'name: "phone", type: "tel"' in js and 'maxlength: "40"' in js
    assert "!podeNome(nome.value)" in js


def test_latitude_e_longitude_com_rotulo_visivel_e_gps_com_prazo(front, logar, monkeypatch):
    js = _script(_perfil(front, logar, monkeypatch))
    assert '["Latitude", lat]' in js and '["Longitude", lon]' in js
    assert '"aria-label": "Latitude"' not in js and '"aria-label": "Longitude"' not in js
    assert 'inputmode: "decimal"' in js and '"ex.: -30.03"' in js and '"ex.: -51.22"' in js
    assert 'role: "group", "aria-label": "Localização"' in js
    assert "gps.disabled = true" in js and "{ enableHighAccuracy: false, timeout: 15000, maximumAge: 60000 }" in js
    assert "U.municipio ? `${U.municipio} · ${U.uf}`" in js  # o resumo da etapa 1 mostra o município


def test_erros_da_etapa_aparecem_perto_do_continuar_e_nao_no_topo(front, logar, monkeypatch):
    html = _perfil(front, logar, monkeypatch)
    assert 'id="msg"' not in html
    js = _script(html)
    assert "erroPerto(perto, r.ok ? \"\" : r.erro)" in js and "avisar(" not in js


@pytest.mark.parametrize("bot", ["CrisisMonitorBot", "@CrisisMonitorBot"])
def test_dica_do_telegram_com_o_bot(front, logar, monkeypatch, bot):
    html = _perfil(front, logar, monkeypatch, bot=bot)
    assert ('Mande /vincular MIRM-2VOK para <a class="texto-link" href="https://t.me/CrisisMonitorBot" target="_blank" '
            'rel="noopener">@CrisisMonitorBot</a> no Telegram.') in html
    assert "?start=" not in html


def test_dica_do_telegram_sem_o_bot_fica_como_era(front, logar, monkeypatch):
    html = _perfil(front, logar, monkeypatch)
    assert "Mande /vincular MIRM-2VOK para o bot do Crisis Monitor no Telegram." in html and "t.me/" not in html


def test_copiar_codigo_guarda_o_botao_e_avisa_quando_nao_copia(front, logar, monkeypatch):
    html = _perfil(front, logar, monkeypatch)
    assert '<b id="codigo-telegram"' in html
    js = _script(html)
    copiar = js[js.index('$("copiar")'):]
    assert copiar.index("const b = e.currentTarget") < copiar.index("await navigator.clipboard.writeText")
    assert 'b.textContent = "Copiado"' in copiar and "navigator.clipboard?.writeText" in copiar
    assert 'getSelection().selectAllChildren($("codigo-telegram"))' in copiar
    assert "toast(`Copie o código: ${U.link_code}`)" in copiar


def test_ajuda_da_etapa_3_nao_promete_so_dentro_do_raio(front, logar, monkeypatch):
    js = _script(_perfil(front, logar, monkeypatch))
    assert "só de crises dentro desse raio" not in js
    assert "Em crises graves o alcance pode ser maior, e ONGs podem convidar você de mais longe." in js


def test_onde_ajudar_ordem_fixa_botao_que_diz_o_que_faz_e_erro_dentro_do_item(front, logar, monkeypatch):
    js = _script(_perfil(front, logar, monkeypatch))
    onde = js[js.index("const etapaOnde"):js.index("// ---------- etapa 5")]
    assert "resumoOnde(inscritas.length, noRaio().length)" in onde
    assert "ordemOnde(pertoDeMim(), inscritas.map(comDistancia))" in onde
    assert '"Suas inscrições fora do raio"' in onde
    assert '"Cancelar inscrição" : "Inscrever-se"' in onde and '"aria-label", `${oQueFaz} em ${k.title}`' in onde
    assert '"aria-pressed", String(k.inscrito)' in onde
    # o erro fica dentro do li (no .item-texto), e a lista não é redesenhada depois do toque
    # a âncora é fixada ao montar a linha: recalculada a cada toque, ela seria o próprio p de erro depois do 1º erro
    assert "const ancora = texto.lastElementChild;" in onde and "{ perto: ancora }" in onde
    assert "{ perto: texto.lastElementChild }" not in onde and 'el("div", { class: "item-texto" }' in onde
    assert "carregarInscricoes" not in onde and "replaceChildren" not in onde
    assert "botao.focus()" in onde
    assert "toast(k.inscrito ? `Inscrição feita em ${k.title}.` : `Inscrição cancelada em ${k.title}.`)" in onde


def test_habilidade_nova_passa_por_juntar_habilidade(front, logar, monkeypatch):
    js = _script(_perfil(front, logar, monkeypatch))
    assert "skills = juntarHabilidade(skills, nova.value, HABILIDADES)" in js and "skills.push(" not in js


def test_convites_recusar_e_desistir_pedem_confirmacao(front, logar, monkeypatch):
    js = _script(_perfil(front, logar, monkeypatch))
    convites = js[js.index("// ---------- etapa 5"):]
    assert "const pendentes = () => convites.filter(convitePendente);" in convites
    assert '"Campanha encerrada"' in convites
    assert 'aviso: "A ONG vê na hora que você recusou.", confirmar: "Recusar convite"' in convites
    assert 'fazendo: "Recusando…"' in convites
    assert 'rotulo: "Não posso mais ir", aviso: "A ONG vê na hora que você desistiu.", confirmar: "Desistir"' in convites
    assert 'toast(desistiu ? "Você saiu da campanha."' in convites
    assert "if (!r.ok) return r.erro;" in convites
    assert "texto: metaConvite(k)" in convites and "urgência ${k.urgency}" not in convites


def test_titulo_do_comecar_acompanha_as_etapas(front, logar, monkeypatch):
    js = _script(_perfil(front, logar, monkeypatch))
    assert "get titulo() { return tituloComecar(ck ? ck.feitas.size : feitas.length, 5, primeiroNome()); }" in js
    assert "ck = checklist(" in js


def test_perfil_da_ong_usa_a_mesma_etapa_de_local(front, logar, monkeypatch):
    html = _perfil(front, logar, monkeypatch, papel="org", u={**U, "org_name": "ONG Brasil Solidário"})
    assert "Receber convites pelo Telegram" not in html
    assert 'titulo: "Perfil da ONG."' in html and "etapas: [etapaLocal]" in html


def test_convites_foco_vai_para_o_concluir_depois_de_responder(front, logar, monkeypatch):
    # a lista é redesenhada depois de Aceitar, Recusar ou Desistir: sem isso o foco cairia no body
    js = _script(_perfil(front, logar, monkeypatch))
    convites = js[js.index("// ---------- etapa 5"):]
    responder = convites[convites.index("async function responder"):]
    responder = responder[:responder.index("\n    }\n")]
    assert responder.index("desenhar();") < responder.index('(b.disabled ? c.closest(".etapa")?.querySelector("h2") : b)?.focus();')
