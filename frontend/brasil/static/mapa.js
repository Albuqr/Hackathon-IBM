// Dash Brasil — mapa. Só adapters: cada um desenha a saída da Visão do mapa (visao.js) a cada mudança.
// Crises são marcadores separados (nada é agregado por município). Dois modos de fundo:
//   Municípios: malha IBGE neutra, nome no hover.   Pixels: cada crise acende os pixels em volta, pela severidade.
import { PADRAO, lerFiltros, gravarFiltros, filtrosAtivos, filtrar, numeros, opcoes, ordemDeDesenho,
  raioMarcador, nivel, grupoDe } from "./visao.js";
import { el, acao, avisar, data, rotulo, textoSeguro, linkSeguro, TIPOS, FONTES, SEVERIDADE, VERIFICACAO, atualizarStatusColeta } from "./cliente.js";
import { lerCores, estiloMun, camadaMunicipios, camadaUfs, motorPixels } from "./camadas.js";

const CFG = JSON.parse(document.getElementById("br-config").textContent);
const PAPEL = CFG.papel;
const $ = (id) => document.getElementById(id);
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
// ONG escolhendo a crise da nova campanha: o popup troca a ação por "Usar esta crise"
const ESCOLHER = PAPEL === "org" && new URLSearchParams(location.search).get("escolher") === "1";

let CORES = {};
const corSev = (s) => CORES.sev[nivel(s) - 1];
const corTipo = (tipo) => CORES.tipo[grupoDe(tipo)];

let estado = lerFiltros(location.search);
// o modo também fica lembrado fora da URL (FR-002): o link "Mapa" do cabeçalho não leva a query
try { if (!new URLSearchParams(location.search).has("modo") && localStorage.getItem("br-modo") === "pixels") estado.modo = "pixels"; } catch { /* sem armazenamento */ }
let CRISES = [], VISIVEIS = [], INSCRITO = new Set();
let LACUNAS = null;            // ids das crises onde falta gente (só a ONG usa)
const MINHAS = new Map();      // crise → campanha ativa da ONG
let M = null, UF_DE = () => null, NOME_DE = () => "";
let mapa, camadaMun, camadaUf, marcadores, motor, area = null;
const POR_ID = new Map();

// ---------- carregamento (FR-013) ----------
const CONTROLES = ["f-sev", "f-uf", "f-tipo", "f-fonte", "f-verif", "f-q"];
function travar(sim) {
  for (const id of CONTROLES) $(id).disabled = sim;
  for (const b of document.querySelectorAll("[data-falta]")) b.disabled = sim;
}

async function carregarLacunas() {
  if (LACUNAS || PAPEL !== "org") return;
  const r = await acao("distribuicao");
  LACUNAS = new Set(r.ok ? r.dados.lacunas.map((l) => l.crisis_id) : []);
  $("m-falta") && ($("m-falta").textContent = LACUNAS.size.toLocaleString("pt-BR"));
}

function carregarMalha() {
  if (window.MALHA) return Promise.resolve(window.MALHA);
  return new Promise((ok, erro) => {
    const s = document.createElement("script");
    s.src = CFG.malha + (CFG.malha.includes("?") ? "&" : "?") + "t=" + Date.now();
    s.onload = () => (window.MALHA ? ok(window.MALHA) : erro(new Error("malha")));
    s.onerror = () => erro(new Error("malha"));
    document.head.append(s);
  });
}

async function carregar() {
  travar(true);
  $("falha").hidden = true;
  $("carregando").hidden = false;
  try {
    M = await carregarMalha();
  } catch {
    return falhar("Não foi possível carregar o mapa dos municípios.");
  }
  const [r, insc, minhas] = await Promise.all([
    acao("crises"),
    PAPEL === "volunteer" || PAPEL === "org" ? acao("minhas_inscricoes") : Promise.resolve({ ok: true, dados: [] }),
    PAPEL === "org" ? acao("campanhas_ong") : Promise.resolve({ ok: true, dados: [] }),
    carregarLacunas(),
  ]);
  MINHAS.clear();
  for (const cam of minhas.ok && Array.isArray(minhas.dados) ? minhas.dados : []) if (cam.status === "active") MINHAS.set(cam.crisis_id, cam);
  if (!r.ok || !Array.isArray(r.dados)) return falhar("Não foi possível carregar as crises.");
  CRISES = r.dados;
  INSCRITO = new Set((insc.ok && Array.isArray(insc.dados) ? insc.dados : []).map((i) => i.id));
  POR_ID.clear();
  for (const c of CRISES) POR_ID.set(c.id, c);
  if (!mapa) montarMapa();
  preencherControles();
  travar(false);
  $("carregando").hidden = true;
  desenhar({ voar: Boolean(estado.uf) });
  // ganchos para o E2E: o que está desenhado, sem olhar dentro do Leaflet
  window.__brasil = { mapa, estado: () => ({ ...estado }), visiveis: () => VISIVEIS.map((c) => c.id), abrir: abrirCrise,
    marcadores: () => marcadores.getLayers().map((l) => l.options.criseId),
    area: () => (area ? area.getLayers().length : 0),
    pixelsAcesos: () => motor.acesos() };
  document.body.dataset.pronto = "1";
}

function falhar(texto) {
  $("carregando").hidden = true;
  $("falha-texto").textContent = texto;
  $("falha").hidden = false;
  travar(true);
}
$("tentar").addEventListener("click", carregar);

// ---------- mapa base ----------
function montarMapa() {
  CORES = lerCores();
  const props = M.geojson.features.map((f) => f.properties);
  const porMun = new Map(props.map((p) => [p.id, p]));
  UF_DE = (cod) => porMun.get(cod)?.uf || null;
  NOME_DE = (cod) => porMun.get(cod)?.nome || "";

  mapa = L.map("mapa", { zoomSnap: 0.25, minZoom: 3.5, maxZoom: 12, preferCanvas: true, zoomControl: true });
  mapa.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>').addAttribution("IBGE · INPE · CEMADEN · INMET");
  const render = L.canvas({ padding: 0.5, tolerance: 3 });
  mapa.createPane("marcas").style.zIndex = 620;
  mapa.createPane("destaque").style.zIndex = 610;
  const painelPixels = mapa.createPane("pixels");
  painelPixels.style.zIndex = 450;
  painelPixels.style.pointerEvents = "none";

  camadaMun = camadaMunicipios(M.geojson, () => CORES, { renderer: render }).addTo(mapa);
  camadaUf = camadaUfs(M.estados, () => CORES, { renderer: render }).addTo(mapa);
  const limites = camadaMun.getBounds();
  mapa.fitBounds(limites, { padding: [16, 16] });
  mapa.setMaxBounds(limites.pad(0.35));
  // dentro do mapa: popups ficam por cima dos pixels. Depois do fitBounds: o moveend dele pediria um redesenho
  // "nada" logo em seguida e cortaria a entrada "tudo" da abertura.
  motor = motorPixels(mapa, painelPixels, $("pixels"), { feicoes: M.estados.features, passo: 0.04,  // graus (~4 km)
    crises: () => VISIVEIS, cores: () => CORES, ativo: () => estado.modo === "pixels" });
  marcadores = L.layerGroup().addTo(mapa);

  mapa.on("popupopen", (e) => mostrarArea(e.popup._criseId));
  mapa.on("popupclose", () => mostrarArea(null));
  mapa.on("mousemove", pairarPixel);
  mapa.on("click", clicarPixel);
  window.addEventListener("resize", () => { mapa.invalidateSize(); motor.pedir(); });
  document.addEventListener("br:tema", () => {
    CORES = lerCores();
    camadaMun.setStyle(() => estiloMun(CORES));
    camadaUf.setStyle({ color: CORES.uf });
    desenhar({});
  });
}

// ---------- controles e URL (FR-008, FR-011) ----------
function opcao(valor, texto) { return el("option", { value: valor, texto }); }
function preencherControles() {
  const ufs = M.estados.features.map((f) => f.properties.sigla).sort();
  $("f-uf").replaceChildren(opcao("", "Todas as UFs"), ...ufs.map((u) => opcao(u, u)));
  $("f-tipo").replaceChildren(opcao("", "Todos os tipos"), ...opcoes(CRISES, "crisis_type").map(([v, n]) => opcao(v, `${rotulo(TIPOS, v)} (${n})`)));
  $("f-fonte").replaceChildren(opcao("", "Todas as fontes"), ...opcoes(CRISES, "source").map(([v, n]) => opcao(v, `${rotulo(FONTES, v)} (${n})`)));
  // valores que vieram da URL mas não existem nos dados continuam aplicados e visíveis
  for (const [id, k] of [["f-tipo", "tipo"], ["f-fonte", "fonte"]]) {
    if (estado[k] && ![...$(id).options].some((o) => o.value === estado[k])) $(id).append(opcao(estado[k], estado[k]));
  }
  sincronizarControles();
}
function sincronizarControles() {
  $("f-sev").value = estado.sev; $("f-sev-valor").textContent = estado.sev;
  $("f-uf").value = estado.uf; $("f-tipo").value = estado.tipo; $("f-fonte").value = estado.fonte;
  $("f-verif").value = estado.verif;
  if (document.activeElement !== $("f-q")) $("f-q").value = estado.q;
  for (const b of document.querySelectorAll("[data-modo]")) b.setAttribute("aria-pressed", String(b.dataset.modo === estado.modo));
  for (const b of document.querySelectorAll("[data-falta]")) b.setAttribute("aria-pressed", String(b.dataset.falta === estado.falta));
  $("limpar").hidden = filtrosAtivos(estado) === 0;
}
function mudar(parcial, opcoes = {}) {
  estado = { ...estado, ...parcial };
  try { localStorage.setItem("br-modo", estado.modo); } catch { /* sem armazenamento */ }
  const busca = gravarFiltros(estado);
  history.replaceState(null, "", location.pathname + busca + (ESCOLHER ? (busca ? "&" : "?") + "escolher=1" : ""));
  desenhar(opcoes);
}
const ligar = (id, chave, conv = (v) => v, ev = "change") =>
  $(id).addEventListener(ev, (e) => mudar({ [chave]: conv(e.target.value) }, { voar: chave === "uf" }));
ligar("f-sev", "sev", Number, "input");
ligar("f-uf", "uf");
ligar("f-tipo", "tipo");
ligar("f-fonte", "fonte");
ligar("f-verif", "verif");
let tBusca;
$("f-q").addEventListener("input", (e) => { clearTimeout(tBusca); tBusca = setTimeout(() => mudar({ q: e.target.value }), 150); });
$("limpar").addEventListener("click", () => mudar({ ...PADRAO, modo: estado.modo }, { voar: true }));
for (const b of document.querySelectorAll("[data-modo]")) b.addEventListener("click", () => mudar({ modo: b.dataset.modo }));
for (const b of document.querySelectorAll("[data-falta]")) b.addEventListener("click", async () => { await carregarLacunas(); mudar({ falta: b.dataset.falta }); });

// ---------- desenho: tudo sai da Visão do mapa ----------
function desenhar({ voar = false } = {}) {
  if (!mapa) return;
  VISIVEIS = filtrar(CRISES, estado, { ufDe: UF_DE, nomeDe: NOME_DE, lacunas: PAPEL === "org" ? LACUNAS : null });
  sincronizarControles();
  const n = numeros(VISIVEIS, UF_DE);
  $("m-crises").textContent = n.crises.toLocaleString("pt-BR");
  $("m-ufs").textContent = n.ufs;
  $("m-criticas").textContent = n.criticas.toLocaleString("pt-BR");
  $("m-nv").textContent = n.naoVerificadas.toLocaleString("pt-BR");
  const pixels = estado.modo === "pixels";
  if (pixels) { mapa.removeLayer(camadaMun); marcadores.clearLayers(); motor.desenhar(); }
  else { if (!mapa.hasLayer(camadaMun)) camadaMun.addTo(mapa); camadaUf.bringToFront(); motor.limpar(); desenharMarcadores(); }
  if (voar) voarParaUf(estado.uf);
}

function voarParaUf(uf) {
  const alvo = uf ? camadaUf.getLayers().find((l) => l.feature.properties.sigla === uf) : camadaMun;
  if (alvo) mapa.flyToBounds(alvo.getBounds(), { padding: [24, 24], duration: 0.6 });
}

// ---------- marcadores (FR-004) ----------
function desenharMarcadores() {
  mapa.closePopup();
  marcadores.clearLayers();
  for (const c of ordemDeDesenho(VISIVEIS)) {
    const nv = c.verificacao === "nao_verificada", minha = MINHAS.has(c.id);
    L.circleMarker([c.lat, c.lon], {
      pane: "marcas", radius: raioMarcador(c.severity), fillColor: corTipo(c.crisis_type), fillOpacity: 0.9,
      color: minha ? css("--verde") : nv ? css("--acento") : CORES.anel, weight: minha ? 3 : nv ? 1.5 : 1.2,
      dashArray: nv && !minha ? "3 2" : null, criseId: c.id,
    }).bindTooltip(textoSeguro(c.title), { direction: "top", offset: [0, -4] })
      .on("click", () => abrirCrise(c.id))
      .addTo(marcadores);
  }
}

// ---------- pixels (FR-005) ----------
// Desempenho: a forma do Brasil vira uma máscara lat/lon calculada uma vez; cada redesenho só lê a máscara
// (lon por coluna e lat por linha, porque na projeção do mapa elas são independentes) e acende as células
// perto das crises visíveis na tela.
// Fluidez: a grade fica presa ao mundo (múltiplos de LADO em pixels do mapa), então arrastar não faz as células pularem.
// A grade, a entrada animada, o zoom fluido e o hover animado são o motorPixels (camadas.js), o mesmo do Meu abrigo.
function pairarPixel(e) {
  const a = motor.noPonto(e.containerPoint);
  mapa.getContainer().style.cursor = a ? "pointer" : "";
  if (a) mapa.getContainer().title = POR_ID.get(a.id)?.title || "";
  else mapa.getContainer().removeAttribute("title");
  motor.pairar(a ? a.indice : -1);
}
function clicarPixel(e) {
  const a = motor.noPonto(e.containerPoint);
  if (a) abrirCrise(a.id);
}

// ---------- popup da ONG: quem já está lá, o plano do assistente e a campanha ----------
const URG = { baixa: "baixa", "média": "média", alta: "alta", "crítica": "crítica" };
function acoesOng(c, box) {
  const ir = (href, texto) => el("a", { class: "botao botao-primario", href, texto });
  const minha = MINHAS.get(c.id);
  if (ESCOLHER) box.append(ir(`${CFG.nova_campanha}?crise=${encodeURIComponent(c.id)}`, "Usar esta crise"));
  else if (minha) box.append(ir(`${CFG.campanha}${minha.id}`, "Abrir minha campanha"));
  else box.append(ir(`${CFG.nova_campanha}?crise=${encodeURIComponent(c.id)}`, "Criar campanha aqui"));
  acao("plano", { p: { crisis_id: c.id } }).then((r) => {
    const pop = box.closest(".pop");
    if (!pop) return;
    const n = pop.querySelector('[data-n="campanhas"]'), linha = pop.querySelector("[data-plano]");
    if (!r.ok) { if (linha) linha.hidden = true; return; }
    if (n) n.textContent = String(r.dados.campanhas_ativas);
    if (!linha) return;
    if (r.dados.minha_campanha) {
      linha.replaceChildren("Você já tem a campanha ", el("b", { texto: r.dados.minha_campanha.title }), " aqui.");
      if (!minha) {
        MINHAS.set(c.id, r.dados.minha_campanha);
        box.firstChild.replaceWith(ir(`${CFG.campanha}${r.dados.minha_campanha.id}`, "Abrir minha campanha"));
      }
      return;
    }
    linha.replaceChildren(el("span", { class: "sugestao", style: "margin:0", texto: "recomendação do assistente" }), el("br"),
      `${r.dados.voluntarios} voluntários · ${r.dados.habilidades.join(", ")} · urgência ${URG[r.dados.urgencia] || r.dados.urgencia}`);
  });
}

// ---------- popup (FR-006) e área (FR-007) ----------
function mostrarArea(id) {
  if (area) { mapa.removeLayer(area); area = null; }
  const c = id && POR_ID.get(id);
  const cods = new Set((c?.municipios_afetados || []).map(Number));
  if (!c || cods.size < 2) return;
  const feats = M.geojson.features.filter((f) => cods.has(f.properties.id));
  area = L.geoJSON({ type: "FeatureCollection", features: feats }, {
    pane: "destaque", interactive: false,
    style: { color: CORES.area, weight: 1.6, fillColor: CORES.area, fillOpacity: 0.18 },
  }).addTo(mapa);
}

function abrirCrise(id) {
  const c = POR_ID.get(id);
  if (!c) return;
  const pop = L.popup({ maxWidth: 320, autoPanPaddingTopLeft: [24, 70], autoPanPaddingBottomRight: [24, 24] }).setLatLng([c.lat, c.lon]).setContent(conteudo(c));
  pop._criseId = id;
  pop.openOn(mapa);
}

function conteudo(c) {
  const nv = c.verificacao === "nao_verificada";
  const mun = NOME_DE(Number(c.municipio_ibge));
  const msg = el("p", { class: "aviso", role: "status", hidden: true });
  const caixa = el("div", { class: "pop", "data-crise": c.id }, [
    el("div", { class: "pop-topo" }, [
      el("span", { class: `sev s${nivel(c.severity)}`, style: `background:${corSev(c.severity)}`, texto: String(nivel(c.severity)) }),
      el("span", { class: "pop-titulo", texto: c.title }),
    ]),
    el("div", { class: "pop-meta" }, [
      el("span", {}, [el("i", { class: "ponto-tipo", style: `background:${corTipo(c.crisis_type)}` }), rotulo(TIPOS, c.crisis_type)]),
      el("span", { texto: rotulo(FONTES, c.source) }),
      el("span", { texto: `${SEVERIDADE[nivel(c.severity)]}` }),
      mun ? el("span", { texto: `${mun} · ${c.uf || ""}` }) : null,
      (c.municipios_afetados || []).length > 1 ? el("span", { texto: `${c.municipios_afetados.length} municípios` }) : null,
      el("span", { texto: data(c.visto_em || c.updated_at || c.created_at) }),
    ]),
    el("div", {}, [
      el("span", { class: nv ? "selo selo-nv" : "selo verificada", texto: rotulo(VERIFICACAO, c.verificacao || "verificada") }),
      linkSeguro(c.link_fonte) ? el("a", { class: "item-meta", href: linkSeguro(c.link_fonte), target: "_blank", rel: "noopener", texto: " fonte ↗" }) : null,
    ]),
    el("div", { class: "pop-assoc" }, [
      el("span", {}, [el("b", { "data-n": "voluntarios", texto: String(c.voluntarios ?? 0) }), "voluntários"]),
      el("span", {}, [el("b", { "data-n": "ongs", texto: String(c.ongs ?? 0) }), "ONGs"]),
      PAPEL === "org" ? el("span", {}, [el("b", { "data-n": "campanhas", texto: "–" }), "campanhas"]) : null,
    ]),
    PAPEL === "org" && !ESCOLHER ? el("p", { class: "pop-rec", "data-plano": "", texto: "Carregando a recomendação do assistente…" }) : null,
    acoes(c, msg),
    msg,
  ]);
  return caixa;
}

function acoes(c, msg) {
  const box = el("div", { class: "acoes" });
  if (PAPEL === "org") acoesOng(c, box);
  if ((PAPEL === "volunteer" || PAPEL === "org") && !ESCOLHER) {
    const botao = el("button", { type: "button" });
    const pintar = () => {
      const dentro = INSCRITO.has(c.id);
      // para a ONG, apoiar é secundário: a ação principal do popup é a campanha
      botao.className = PAPEL === "org" ? "texto-link pequeno" : `botao botao-pequeno ${dentro ? "botao-neutro" : "botao-primario"}`;
      botao.textContent = dentro ? (PAPEL === "org" ? "Deixar de apoiar" : "Cancelar inscrição") : (PAPEL === "org" ? "Apoiar crise" : "Inscrever-se");
    };
    botao.addEventListener("click", async () => {
      botao.disabled = true;
      const r = await acao(INSCRITO.has(c.id) ? "cancelar" : "inscrever", { p: { crisis_id: c.id } });
      botao.disabled = false;
      if (!r.ok) return avisar(msg, r.erro);
      INSCRITO.has(c.id) ? INSCRITO.delete(c.id) : INSCRITO.add(c.id);
      c.voluntarios = r.dados.voluntarios; c.ongs = r.dados.ongs;
      const pop = botao.closest(".pop");
      pop.querySelector('[data-n="voluntarios"]').textContent = c.voluntarios;
      pop.querySelector('[data-n="ongs"]').textContent = c.ongs;
      avisar(msg, "");
      pintar();
    });
    pintar();
    box.append(botao);
  }
  if (PAPEL === "admin" && c.verificacao === "nao_verificada") {
    for (const [acaoNome, texto, cls] of [["confirmar", "Confirmar", "botao-primario"], ["descartar", "Descartar", "botao-neutro"]]) {
      box.append(el("button", { type: "button", class: `botao botao-pequeno ${cls}`, texto, onclick: async () => {
        const r = await acao("verificar", { p: { crisis_id: c.id }, corpo: { acao: acaoNome } });
        if (!r.ok) return avisar(msg, r.erro);
        if (acaoNome === "descartar") { CRISES = CRISES.filter((x) => x.id !== c.id); POR_ID.delete(c.id); }
        else c.verificacao = "verificada";
        mapa.closePopup();
        desenhar();
      } }));
    }
  }
  return box;
}

// ---------- admin: atualizar dados pela barra lateral ----------
$("atualizar")?.addEventListener("click", async (e) => {
  const b = e.currentTarget, msg = $("atualizar-msg");
  b.disabled = true;
  avisar(msg, "Coletando… pode levar até 2 minutos.", true);
  const r = await acao("atualizar_dados");
  b.disabled = false;
  avisar(msg, r.ok ? `Pronto: ${r.dados.gravadas} crises gravadas em ${r.dados.segundos}s.` : r.erro, r.ok);
  if (r.ok) { atualizarStatusColeta(); carregar(); }
});

carregar();
