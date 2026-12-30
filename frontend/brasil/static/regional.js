// Dash Brasil — Gestor Regional (ADR 0011): as listas de abrigos e centros que ele vê, o mapa da cobertura e a escolha dos
// municípios; e `telaViva`, a atualização a cada minuto que as telas dele dividem. A API decide quem vê o quê; aqui só se
// desenha. Pessoas só em contagem, nunca nomes.
import { el, acao, avisar, textoSeguro, toast, textoItem, seloEstado, porNome, comUnidade, NOME_STATUS } from "./cliente.js";
import { ESTADO } from "./pedidos.js";
import { criarAtualizador } from "./atualizacao.js";
import { css, lerCores, estiloMun, camadaMunicipios, camadaUfs } from "./camadas.js";

const umaCasa = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const num = new Intl.NumberFormat("pt-BR");

// Por que o abrigo está no painel: "Na sua cobertura" ou "Mais próximo · 20,8 km de Porto Alegre", e, se dividido,
// quem ficou com ele.
export function textoVisao(v) {
  const partes = [v.motivo === "mais_proximo" ? `Mais próximo · ${umaCasa.format(v.km)} km de ${v.referencia}` : "Na sua cobertura"];
  if (v.dividido) partes.push(v.dono === "voce" ? "Você assumiu" : "Dividido, ninguém assumiu");
  return partes.join(" · ");
}

// Assumir só serve para dividir: com mais de um Regional vendo e ninguém dono (a API responde 409 no resto).
export const podeAssumir = (a) => Boolean(a.visao.dividido) && a.visao.dono === "ninguem";

// Primeiro quem tem item Urgente, depois os não verificados, depois por nome.
export function ordenarAbrigos(abrigos) {
  const peso = (a) => [a.necessidades.some((x) => x.status === "urgente") ? 0 : 1, a.verificado ? 1 : 0];
  return [...abrigos].sort((a, b) => {
    const [pa, pb] = [peso(a), peso(b)];
    return pa[0] - pb[0] || pa[1] - pb[1] || porNome(a, b);
  });
}

// A lista da tela com os dados que acabaram de chegar: quem continua fica no lugar que tinha, quem saiu some, e quem chegou
// entra no fim, na ordem de `ordenar`.
export function juntarLugares(atuais, novos, ordenar = (lista) => [...lista].sort((a, b) => porNome(a, b))) {
  const porId = new Map(novos.map((x) => [x.id, x]));
  const tinha = new Set(atuais.map((x) => x.id));
  return [...atuais.filter((x) => porId.has(x.id)).map((x) => porId.get(x.id)), ...ordenar(novos.filter((x) => !tinha.has(x.id)))];
}

const temLocal = (a) => a.lat != null && a.lon != null;
const LETRA = { urgente: "U", precisa: "P", ok: "O", sobrando: "S" };

// Pontos para o mapa, só dos abrigos com local: a cor e a letra são do pior item, e o rótulo diz os dois por escrito.
export const marcasAbrigos = (abrigos) => abrigos.filter(temLocal).map((a) => ({ id: a.id, lat: a.lat, lon: a.lon, status: a.status,
  letra: LETRA[a.status] ?? "?", verificado: a.verificado,
  rotulo: [a.nome, NOME_STATUS[a.status] ?? "Sem status", !a.verificado && "não verificado"].filter(Boolean).join(" · ") }));

// Uma linha por par de lugares que o Regional vê, com os envios dele; tracejada enquanto nenhum saiu. Sem uma das pontas, o
// envio fica só na lista (a API não diz de onde ele vem).
export function linhasDosEnvios(envios, lugares) {
  const porId = new Map(lugares.filter(temLocal).map((x) => [x.id, x])), linhas = new Map();
  for (const p of envios) {
    const [de, para] = [porId.get(p.fonte_abrigo_id), porId.get(p.abrigo_id)];
    if (!de || !para) continue;
    const chave = `${de.id}-${para.id}`;
    if (!linhas.has(chave)) linhas.set(chave, { pontos: [[de.lat, de.lon], [para.lat, para.lon]], titulo: `${de.nome} → ${para.nome}`, saiu: false, envios: [] });
    const linha = linhas.get(chave);
    linha.saiu ||= p.estado === "a_caminho";
    linha.envios.push(`${comUnidade(p.quantidade, p.unidade)} de ${p.item_nome}: ${ESTADO[p.estado].toLowerCase()}`);
  }
  return [...linhas.values()];
}

// Lista de municípios cobertos: incluir sem repetir (em ordem de nome), tirar pelo id.
export const incluirMunicipio = (lista, m) => (lista.some((x) => x.id === m.id) ? lista : [...lista, m].sort(porNome));
export const tirarMunicipio = (lista, id) => lista.filter((x) => x.id !== id);
export const MAXIMO_MUNICIPIOS = 200;  // o mesmo limite da API (cobertura.MUNICIPIOS_POR_REGIONAL)

// ---------- abrigos ----------

export const lotacao = (a) => el("p", { class: "regional-lotacao" }, [
  el("b", { texto: `${num.format(a.presentes)} / ${num.format(a.capacidade)}` }), " pessoas presentes"]);
export const selosDoAbrigo = (a) => el("div", { class: "selos" }, [
  a.verificado ? el("span", { class: "selo verificada", texto: "Verificado" }) : el("span", { class: "selo selo-nv", texto: "Não verificado" }),
  a.sensivel && el("span", { class: "selo", texto: "Sensível" }),
  !a.ativo && el("span", { class: "selo", texto: "Inativo" })]);

// "2 itens urgentes · 1 item que precisa · sobra de 3 itens"
export function textoFaltas({ necessidades, sobras }) {
  const itens = (n, um, varios) => n && `${n} ${n === 1 ? `item ${um}` : `itens ${varios}`}`;
  const quantos = (s) => necessidades.filter((x) => x.status === s).length;
  return [itens(quantos("urgente"), "urgente", "urgentes"), itens(quantos("precisa"), "que precisa", "que precisam"),
    sobras.length && `sobra de ${itens(sobras.length, "", "").trim()}`].filter(Boolean).join(" · ") || "Nada em falta";
}

// O cartão inteiro leva à página do abrigo; Mandar, Assumir e Verificar ficam lá.
function cartaoAbrigo(a) {
  const [pior] = a.necessidades;  // a API manda os Urgentes primeiro
  return el("a", { class: "cartao regional-abrigo", id: `abrigo-${a.id}`, href: `/brasil/regional/abrigos/${a.id}` }, [
    el("div", { class: "abrigo-topo" }, [el("h2", { texto: a.nome }), selosDoAbrigo(a)]),
    el("p", { class: "item-meta", texto: [a.municipio, a.uf].filter(Boolean).join(" · ") }),
    el("p", { class: "regional-motivo", texto: textoVisao(a.visao) }),
    lotacao(a),
    el("p", { class: "regional-faltas" }, [pior && seloEstado(pior.status), textoFaltas(a)]),
  ]);
}

// ---------- centros de distribuição (ADR 0013) ----------

function itens(titulo, lista) {
  return lista.length > 0 && el("div", { class: "regional-itens" }, [
    el("h4", { texto: titulo }),
    el("ul", {}, lista.map((x) => el("li", {}, [seloEstado(x.status), ` ${textoItem(x)}`]))),
  ]);
}

// Cartão de um centro, no painel do Regional e na página do admin (que o vê sem `visao` e não assume).
function cartaoCentro(c, { msg, trocar }) {
  const url = `/brasil/centros/${c.id}`;
  const acoes = el("div", { class: "acoes" }, [
    el("a", { class: "botao botao-primario", href: `${url}/estoque`, texto: "Abrir estoque", "aria-label": `Abrir estoque: ${c.nome}` }),
    el("a", { class: "botao botao-neutro", href: `${url}/editar`, texto: "Editar", "aria-label": `Editar ${c.nome}` })]);
  if (c.visao && podeAssumir(c)) {
    acoes.append(el("button", { type: "button", class: "botao botao-secundario", texto: "Assumir este centro",
      "aria-label": `Assumir este centro: ${c.nome}`, onclick: async (e) => {
      e.target.disabled = true;
      const r = await acao("assumir_abrigo", { p: { abrigo_id: c.id } });
      if (!r.ok) { avisar(msg, r.erro); e.target.disabled = false; return; }
      avisar(msg, ""); trocar(r.dados); toast("Centro assumido. Os outros Regionais não o veem mais.");
    } }));
  }
  return el("article", { class: "cartao regional-abrigo", id: `centro-${c.id}`, tabindex: "-1" }, [
    el("div", { class: "abrigo-topo" }, [el("h3", { texto: c.nome }),
      !c.ativo && el("div", { class: "selos" }, [el("span", { class: "selo", texto: "Inativo" })])]),
    el("p", { class: "item-meta", texto: [c.municipio, c.uf].filter(Boolean).join(" · ") }),
    c.visao && el("p", { class: "regional-motivo", texto: textoVisao(c.visao) }),
    itens("Falta", c.necessidades),
    itens("Sobra", c.sobras),
    acoes,
  ]);
}

export function desenharCentros(caixa, centros, ctx = {}) {
  caixa.replaceChildren(...(centros.length ? centros.map((c) => cartaoCentro(c, ctx))
    : [el("p", { class: "dica", texto: "Nenhum centro ainda. Crie um para guardar e mandar o que sobra." })]));
}

// ---------- a tela que se atualiza ----------

// Carrega, desenha e recarrega a cada minuto com a aba visível. buscar() → { ok, status, erro, dados }; desenhar(dados).
// Devolve recarregar(), para depois de uma ação da pessoa (true quando veio), e dados(). Cada uma delas muda a versão: a
// recarga automática que saiu antes chega velha e é descartada, como a que chega com a tela ocupada.
export function telaViva(raiz, { msg, buscar, desenhar, ocupado = () => false }) {
  let versao = 0, dados = null;
  const recarregar = async () => {
    versao += 1;
    const r = await buscar();
    if (!r.ok) { avisar(msg, `${r.erro} O que está na tela pode estar velho: toque em "Atualizar".`); return false; }
    avisar(msg, "");
    dados = r.dados;
    desenhar(dados);
    atualizador.carregou();
    return true;
  };
  const atualizador = ligarAtualizacao({ ocupado, recarregar: async () => {
    const antes = versao;
    const r = await buscar();
    if (r.status === 401 || r.status === 403) return "sair";
    if (versao !== antes || ocupado()) return "adiado";
    if (!r.ok) return "falhou";
    if (!dados) avisar(msg, "");  // a primeira carga tinha falhado
    const foco = raiz.contains(document.activeElement) && document.activeElement.closest("[id]")?.id;
    dados = r.dados;
    desenhar(dados);  // também sem novidade: a espera anda com o relógio
    if (foco) document.getElementById(foco)?.focus({ preventScroll: true });
    return "ok";
  } });
  recarregar().then((ok) => { if (!ok) raiz.replaceChildren(); });
  return { recarregar, dados: () => dados };
}

// A linha "Atualizado há…": recarrega a cada minuto com a aba visível, e no botão "Atualizar". Com a tela ocupada nada
// recarrega (o botão diz isso). recarregar() → "ok", "falhou", "sair" ou "adiado", como em criarAtualizador.
function ligarAtualizacao({ ocupado, recarregar }) {
  const [linha, texto, aviso, botao, entrar] = ["atualizacao", "atualizado", "atualizacao-aviso", "atualizar", "entrar-de-novo"]
    .map((id) => document.getElementById(id));
  let pediu = false;  // a última recarga foi pelo botão: só nela o leitor de tela ouve que deu certo
  const atualizador = criarAtualizador({ ocupado, visivel: () => document.visibilityState === "visible", agora: () => Date.now(),
    recarregar: async (pedida) => {
      pediu = pedida;
      const resultado = await recarregar();
      if (resultado === "adiado") pediu = false;
      return resultado;
    },
    mudou: () => pintar() });
  function pintar() {
    const e = atualizador.estado();
    texto.textContent = e.texto;
    const anuncio = e.parado || e.falhou ? e.texto.replace(/^Atualizado[^.]*\. /, "")
      : pediu && !e.carregando ? "Painel atualizado" : "";
    if (aviso.textContent !== anuncio) aviso.textContent = anuncio;
    botao.textContent = pediu && e.carregando ? "Atualizando…" : "Atualizar";
    linha.classList.toggle("presa", e.parado || e.falhou);
    entrar.hidden = !e.parado;
    if (e.parado && document.activeElement === botao) entrar.focus();
    botao.hidden = e.parado;
  }
  botao.addEventListener("click", () => {
    if (ocupado()) { toast("Termine ou cancele o que está aberto para atualizar."); return; }
    pediu = true;
    atualizador.jaAgora();
  });
  document.addEventListener("visibilitychange", () => { atualizador.voltou(); pintar(); });
  setInterval(() => { atualizador.passou(); pintar(); }, 5000);
  return atualizador;
}

// Abrigos ou centros, na ordem em que apareceram: quem continua não pula de lugar embaixo do dedo.
export function iniciarLista(raiz, { msg, centros, municipiosUrl }) {
  let lista = [];
  const cobre = el("p", { class: "regional-cobre" }), caixa = el("div", { class: "regional-abrigos regional-grade" });
  const tela = telaViva(raiz, { msg, buscar: () => acao("painel_regional"), desenhar: (painel) => {
    lista = centros ? juntarLugares(lista, painel.centros) : juntarLugares(lista, painel.abrigos, ordenarAbrigos);
    const nomes = painel.municipios.map((m) => m.nome).join(", ");
    cobre.replaceChildren(nomes ? `Você cobre: ${nomes}. ` : "Você ainda não escolheu municípios. ",
      el("a", { class: "texto-link", href: municipiosUrl, texto: nomes ? "Mudar" : "Escolher municípios" }));
    if (centros) desenharCentros(caixa, lista, { msg, trocar: async (novo) => { await tela.recarregar(); document.getElementById(`centro-${novo.id}`)?.focus(); } });
    else if (lista.length) caixa.replaceChildren(...lista.map(cartaoAbrigo));
    else caixa.replaceChildren(el("p", { class: "dica", texto: "Nenhum abrigo nos seus municípios ainda. Abrigos novos aparecem aqui sozinhos." }));
    raiz.replaceChildren(cobre, caixa);
  } });
}

// ---------- mapa ----------

export async function iniciarMapa(caixa, { msg }) {
  const [marcar, painel, envios] = await Promise.all([montarMapa(caixa), acao("painel_regional"), acao("envios_regional")]);
  const falhou = [painel, envios].find((r) => !r.ok);
  if (falhou) avisar(msg, falhou.erro);
  if (painel.ok) marcar?.(painel.dados.abrigos, painel.dados.centros, envios.ok ? envios.dados : []);
}

const iconeAbrigo = (m) => L.divIcon({ className: `marca-abrigo marca-status ${m.status ?? "sem-status"}${m.verificado ? "" : " nv"}`,
  html: m.letra, iconSize: [30, 30] });

const iconeCentro = () => L.divIcon({ className: "marca-centro", iconSize: [22, 22] });

// Devolve a função que põe no mapa os abrigos, os centros e os envios; tocar num lugar abre a página dele. Sem mapa, nada.
async function montarMapa(caixa) {
  const r = await acao("mapa_regional");
  if (!r.ok || !window.L || !r.dados.limites) {
    caixa.replaceChildren(el("p", { class: "dica", texto: r.ok ? (r.dados.limites ? "Não foi possível carregar o mapa." : "Sem municípios ainda.") : r.erro }));
    return;
  }
  caixa.replaceChildren();
  // a cobertura no verde do tema (o laranja é das crises)
  const ler = () => ({ ...lerCores(), mun: css("--verde-suave"), munTraco: css("--verde") });
  let cores = ler();
  const mapa = L.map(caixa, { zoomSnap: 0.5 }).fitBounds(r.dados.limites);
  mapa.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>').addAttribution("IBGE");
  const mun = camadaMunicipios(r.dados.municipios, () => cores).addTo(mapa);
  const ufs = camadaUfs(r.dados.estados, () => cores).addTo(mapa);
  document.addEventListener("br:tema", () => {
    cores = ler();
    mun.setStyle(() => estiloMun(cores));
    ufs.setStyle({ color: cores.uf });
  });
  return (abrigos, centros, envios) => {
    for (const x of linhasDosEnvios(envios, [...abrigos, ...centros])) {
      const dica = el("span", {}, [el("b", { texto: x.titulo }), ...x.envios.map((t) => el("span", { class: "linha-envio-texto", texto: t }))]);
      // a faixa larga e transparente é a que o dedo acerta
      L.polyline(x.pontos, { className: x.saiu ? "linha-envio" : "linha-envio aguardando", weight: 4, interactive: false }).addTo(mapa);
      L.polyline(x.pontos, { opacity: 0, weight: 24 }).bindTooltip(dica, { sticky: true }).addTo(mapa);
    }
    const pontos = [...marcasAbrigos(abrigos).map((m) => [m, iconeAbrigo(m), `/brasil/regional/abrigos/${m.id}`]),
      ...centros.map((c) => [{ ...c, rotulo: `Centro de distribuição: ${c.nome}` }, iconeCentro(), `/brasil/centros/${c.id}/estoque`])];
    for (const [m, icon, url] of pontos) {
      L.marker([m.lat, m.lon], { icon, title: m.rotulo, alt: m.rotulo }).bindTooltip(textoSeguro(m.rotulo), { direction: "top", offset: [0, -8] })
        .on("click", () => { location.href = url; })
        .on("keydown", (e) => { if (e.originalEvent.key === "Enter") location.href = url; }).addTo(mapa);  // o Leaflet só dá foco ao marcador
    }
  };
}

// ---------- municípios ----------

export function iniciarMunicipios(raiz, { msg, cobertos, painelUrl }) {
  let lista = [...cobertos].sort(porNome);
  const chips = el("ul", { class: "chips regional-cobertos", "aria-label": "Municípios que você cobre" });
  const vazio = el("p", { class: "dica", texto: "Nenhum município ainda." });
  const contagem = el("p", { class: "dica", "aria-live": "polite" });
  const busca = el("input", { type: "search", maxlength: "80", autocomplete: "off", placeholder: "ex.: Canoas", "aria-controls": "sugestoes" });
  const sugestoes = el("ul", { class: "regional-sugestoes", id: "sugestoes", "aria-label": "Municípios encontrados" });
  const salvar = el("button", { type: "button", class: "botao botao-primario", texto: "Salvar municípios" });
  // Ficar sem município esvazia o painel: pede um segundo toque, como verificar.
  const semNenhum = el("p", { class: "dica", hidden: true, texto: "Sem municípios, seu painel fica vazio. Toque de novo para confirmar." });
  let achados = [], confirmarVazio = false;

  const desenharSugestoes = () => {
    sugestoes.replaceChildren(...(achados === null ? [el("li", { class: "dica", texto: "Nenhum município com esse nome." })]
      : achados.map((m) => el("li", {}, [el("button", { type: "button", class: "botao botao-neutro",
        disabled: lista.some((x) => x.id === m.id) || lista.length >= MAXIMO_MUNICIPIOS, texto: `${m.nome} · ${m.uf}`,
        onclick: () => { mudar(incluirMunicipio(lista, m)); busca.value = ""; achados = []; desenharSugestoes(); busca.focus(); } })]))));
  };
  const desenharLista = () => {
    chips.replaceChildren(...lista.map((m) => el("li", { class: "chip" }, [`${m.nome} · ${m.uf}`,
      el("button", { type: "button", "aria-label": `Tirar ${m.nome}`, texto: "×", onclick: () => { mudar(tirarMunicipio(lista, m.id)); busca.focus(); } })])));
    vazio.hidden = lista.length > 0;
    contagem.textContent = lista.length >= MAXIMO_MUNICIPIOS ? `Limite de ${MAXIMO_MUNICIPIOS} municípios.` : `${lista.length} de até ${MAXIMO_MUNICIPIOS}.`;
  };
  const mudar = (nova) => {
    lista = nova; confirmarVazio = false; semNenhum.hidden = true;
    desenharLista(); desenharSugestoes();
  };
  let pedido = 0, espera;
  const procurar = async () => {
    const meu = ++pedido, q = busca.value.trim();
    if (q.length < 2) { achados = []; desenharSugestoes(); return; }
    const r = await acao("buscar_municipios", { q: { q } });
    if (meu !== pedido) return;  // chegou depois de outra busca
    if (!r.ok) { avisar(msg, r.erro); return; }
    avisar(msg, "");
    achados = r.dados.length ? r.dados : null;
    desenharSugestoes();
  };
  busca.addEventListener("input", () => { clearTimeout(espera); espera = setTimeout(procurar, 250); });
  salvar.addEventListener("click", async () => {
    if (!lista.length && !confirmarVazio) { confirmarVazio = true; semNenhum.hidden = false; return; }
    salvar.disabled = true;
    const r = await acao("salvar_municipios", { corpo: { municipios: lista.map((m) => m.id) } });
    if (!r.ok) { avisar(msg, r.erro); salvar.disabled = false; return; }
    location.href = `${painelUrl}?salvo=1`;
  });
  raiz.replaceChildren(
    el("section", { class: "cartao", "aria-labelledby": "t-busca" }, [
      el("h2", { id: "t-busca", texto: "Incluir município" }),
      el("label", { class: "rotulo" }, ["Nome do município", busca]), sugestoes]),
    el("section", { class: "cartao", "aria-labelledby": "t-cobertos" }, [
      el("h2", { id: "t-cobertos", texto: "Você cobre" }), vazio, chips, contagem,
      el("p", { class: "dica", texto: "Todo abrigo desses municípios aparece no seu painel, inclusive os novos. Se outro Regional cobrir o mesmo município, os dois veem os abrigos até um assumir." }),
      semNenhum, el("div", { class: "acoes" }, [salvar])]));
  desenharLista();
}
