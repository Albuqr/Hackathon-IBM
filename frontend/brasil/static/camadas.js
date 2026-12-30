// Dash Brasil — camadas de fundo do Leaflet, iguais no Mapa e no mapa do Meu abrigo: cores do tema, malha dos
// municípios (nome no hover), bordas das UFs e a grade animada do modo Pixels.
import { GRUPOS, grupoDe, nivel, raioKm, acender } from "./visao.js";
import { textoSeguro } from "./cliente.js";

export const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

// Cores do tema atual (brasil.css); ler de novo a cada "br:tema".
export function lerCores() {
  return {
    sev: [1, 2, 3, 4, 5].map((n) => css(`--sev${n}`)),
    mun: css("--mun"), munTraco: css("--mun-traco"), munFoco: css("--mun-foco"), uf: css("--uf"),
    area: css("--area"), pixel: css("--pixel"), contorno: css("--contorno-pixels"), anel: css("--anel"),
    tipo: Object.fromEntries(GRUPOS.map((g) => [g, css(`--tipo-${g}`)])),
  };
}

export const estiloMun = (cores) => ({ fillColor: cores.mun, fillOpacity: 1, color: cores.munTraco, weight: 0.4, opacity: 1 });

// cores: função que devolve as cores atuais (o tema pode mudar depois de montar).
// O tooltip do Leaflet 1.9 põe ouvintes de foco no path SVG, e o navegador passa a parar em cada município no Tab
// (dezenas de paradas sem nome antes das listas). O município sai da ordem do Tab; o tooltip continua no mouse, e o mapa,
// os marcadores e os botões de zoom continuam no teclado. No canvas (o Mapa) não há elemento, e nada muda.
export function camadaMunicipios(geojson, cores, opcoes = {}) {
  const camada = L.geoJSON(geojson, {
    ...opcoes,
    style: () => estiloMun(cores()),
    onEachFeature(f, layer) {
      layer.bindTooltip(textoSeguro(`${f.properties.nome} · ${f.properties.uf}`), { sticky: true, direction: "top", offset: [0, -6] });
      layer.on({
        add: () => layer.getElement?.()?.setAttribute("tabindex", "-1"),
        mouseover: () => layer.setStyle({ color: cores().munFoco, weight: 1.5 }),
        mouseout: () => camada.resetStyle(layer),
      });
    },
  });
  return camada;
}

export const camadaUfs = (geojson, cores, opcoes = {}) =>
  L.geoJSON(geojson, { ...opcoes, interactive: false, style: () => ({ fill: false, color: cores().uf, weight: 0.9, opacity: 0.9 }) });

// ---------- mapa dentro de uma página que rola (painel do Regional, Meu abrigo, campanha da ONG) ----------
// No toque, um dedo rola a página e dois dedos movem e aproximam o mapa (a pinça do Leaflet também arrasta). Antes, quem
// rolava a página com o dedo em cima do mapa o arrastava para longe, até uma área sem nada desenhado. A pinça não passa
// do zoom mínimo durante o gesto (bounceAtZoomLimits: false): sem isso, afastar além dele mostrava área vazia até soltar.
export const TOQUE = "(hover: none) and (pointer: coarse)";
export const ehToque = () => typeof matchMedia === "function" && matchMedia(TOQUE).matches;
export const opcoesDeToque = (toque = ehToque()) => (toque ? { dragging: false, bounceAtZoomLimits: false } : {});
export const AVISO_DOIS_DEDOS = "Use dois dedos para mover o mapa";

// O aviso por cima do mapa enquanto um dedo só passa por ele (como nos mapas de celular); some com dois dedos ou parado.
export function avisarDoisDedos(mapa, toque = ehToque()) {
  if (!toque) return null;
  const caixa = mapa.getContainer();
  const aviso = L.DomUtil.create("div", "mapa-dois-dedos", caixa);
  aviso.textContent = AVISO_DOIS_DEDOS;
  aviso.setAttribute("aria-hidden", "true");
  let espera = 0;
  const esconder = () => { clearTimeout(espera); aviso.classList.remove("visivel"); };
  caixa.addEventListener("touchstart", (e) => { if (e.touches.length > 1) esconder(); }, { passive: true });
  caixa.addEventListener("touchmove", (e) => {
    if (e.touches.length !== 1) return esconder();
    aviso.classList.add("visivel");
    clearTimeout(espera);
    espera = setTimeout(esconder, 1200);
  }, { passive: true });
  return aviso;
}

// ---------- grade do modo Pixels ----------
export const LADO = 7;  // passo da grade de pixels, em px de tela
// célula apagada; acesa em repouso, maior e mais opaca conforme a intensidade k (0–1)
const CELULA = Object.freeze({ apagada: LADO * 0.3, acesa: (k) => LADO * (0.56 + 0.26 * k), alfa: (k) => 0.55 + 0.35 * k });

// Máscara lat/lon dos polígonos (1 = dentro), calculada uma vez; cada redesenho só lê a máscara.
// passo em graus: 0.04 (~4 km) para o Brasil inteiro, menor para um mapa local.
// Cada feição é preenchida à parte (par-ímpar só dentro dela, para os buracos): numa malha de municípios vizinhos,
// um só caminho par-ímpar apagava as faixas onde dois contornos se sobrepõem um pouco.
function mascara(features, passo) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const porFeicao = [];
  for (const f of features) {
    const g = f.geometry, aneis = [];
    for (const pl of g.type === "Polygon" ? [g.coordinates] : g.coordinates) for (const anel of pl) {
      aneis.push(anel);
      for (const [lon, lat] of anel) { x0 = Math.min(x0, lon); x1 = Math.max(x1, lon); y0 = Math.min(y0, lat); y1 = Math.max(y1, lat); }
    }
    porFeicao.push(aneis);
  }
  const w = Math.ceil((x1 - x0) / passo) + 1, h = Math.ceil((y1 - y0) / passo) + 1;
  const off = document.createElement("canvas");
  off.width = w; off.height = h;
  const o = off.getContext("2d");
  for (const aneis of porFeicao) {
    o.beginPath();
    for (const anel of aneis) anel.forEach(([lon, lat], i) => {
      const x = (lon - x0) / passo, y = (y1 - lat) / passo;
      i ? o.lineTo(x, y) : o.moveTo(x, y);
    });
    o.fill("evenodd");
  }
  const img = o.getImageData(0, 0, w, h).data;
  const dados = new Uint8Array(w * h);
  for (let p = 0; p < w * h; p++) dados[p] = img[p * 4 + 3] > 0 ? 1 : 0;
  return { w, h, lon0: x0, lat1: y1, passo, dados };
}

// Grade alinhada ao mundo: a primeira coluna começa no múltiplo de LADO logo à esquerda da tela.
// Na projeção do mapa a lon só depende da coluna e a lat só da linha.
function gradeNaTela(mapa, m, t) {
  const min = mapa.getPixelBounds().min;
  const gx0 = -(((min.x % LADO) + LADO) % LADO), gy0 = -(((min.y % LADO) + LADO) % LADO);
  const cols = Math.ceil((t.x - gx0) / LADO), lins = Math.ceil((t.y - gy0) / LADO);
  const colX = new Int32Array(cols), linY = new Int32Array(lins);
  for (let i = 0; i < cols; i++) colX[i] = Math.floor((mapa.containerPointToLatLng([gx0 + i * LADO + LADO / 2, 0]).lng - m.lon0) / m.passo);
  for (let j = 0; j < lins; j++) linY[j] = Math.floor((m.lat1 - mapa.containerPointToLatLng([0, gy0 + j * LADO + LADO / 2]).lat) / m.passo);
  const dentro = new Uint8Array(cols * lins);
  for (let j = 0; j < lins; j++) {
    const y = linY[j];
    if (y < 0 || y >= m.h) continue;
    for (let i = 0; i < cols; i++) {
      const x = colX[i];
      if (x >= 0 && x < m.w) dentro[j * cols + i] = m.dados[y * m.w + x];
    }
  }
  return { grade: { cols, lins, lado: LADO, dentro }, gx0, gy0 };
}

function kmPorPx(mapa) {
  const c = mapa.getSize().divideBy(2);
  const a = mapa.containerPointToLatLng(c), b = mapa.containerPointToLatLng(c.add([100, 0]));
  return a.distanceTo(b) / 1000 / 100;
}

// Cada crise projetada na grade (os focos de acender, visao.js); só as que alcançam a tela.
function focosNaTela(mapa, crises, t, gx0, gy0) {
  const escala = kmPorPx(mapa);
  const focos = [];
  for (const c of crises) {
    // alcance em km, mas limitado em px: com zoom alto as crises continuam separadas em vez de inundar a tela
    const p = mapa.latLngToContainerPoint([c.lat, c.lon]);
    const r = Math.min(raioKm(c.severity) / escala, LADO * (2.5 + 1.5 * nivel(c.severity)));
    if (p.x + r < 0 || p.y + r < 0 || p.x - r > t.x || p.y - r > t.y) continue;  // fora da tela
    focos.push({ id: c.id, sev: c.severity, grupo: grupoDe(c.crisis_type), x: p.x - gx0, y: p.y - gy0, r });
  }
  return focos;
}

// ---------- modo Pixels animado (o mesmo no Mapa e no Meu abrigo) ----------
// Durante o zoom o canvas acompanha o mapa por transformação CSS, como as camadas do Leaflet; no fim, o quadro novo
// cresce por baixo do antigo, que esmaece. Animação: as células crescem ao entrar (como na referência) e,
// no hover, a crise enche e solta um anel; parado, nada se move.

// Atraso (ms) de uma célula acesa ao entrar. entrada: "tudo" (abriu o modo: da área central para fora, as mais
// fracas por último), "rapida" (zoom ou filtros: cresce do centro de cada crise) ou "nada" (só arrastou: já pronta).
// dist/diag: distância da célula ao meio da tela e diagonal da tela; k: intensidade 0–1; acaso: 0–1.
export function atrasoEntrada(entrada, { dist, diag, k, acaso, reduzir }) {
  if (entrada === "nada" || reduzir) return -1e9;
  if (entrada === "tudo") return (dist / diag) * 900 + (1 - k) * 350 + acaso * 220;
  return (1 - k) * 260;
}

// No fim de um movimento: mesmo zoom é só arrastar (a grade é a mesma); zoom novo cresce do centro das crises.
export const entradaAposMover = (zoomAntes, zoomAgora) => (zoomAntes === zoomAgora ? "nada" : "rapida");

// Índice do foco (crise) da célula acesa sob o ponto {x, y} do mapa, ou -1. vista: { grade, gx0, gy0, foco } ou null.
export function focoNoPonto(vista, { x, y }) {
  if (!vista) return -1;
  const { grade: { cols, lins }, gx0, gy0, foco } = vista;
  const i = Math.floor((x - gx0) / LADO), j = Math.floor((y - gy0) / LADO);
  if (i < 0 || j < 0 || i >= cols || j >= lins) return -1;
  return foco[j * cols + i];
}

// Opacidade do fundo de células apagadas t ms depois da abertura ("tudo"). O primeiro quadro do requestAnimationFrame
// pode ter horário anterior ao desenho (t < 0); sem o piso em 0, o canvas ignorava o valor e o fundo piscava cheio.
export const alfaFundo = (t) => Math.min(1, Math.max(0, t / 600));

const ENTRAR_MS = 280, ANEL_MS = 650, SAIR_MS = 220;
const suave = (x) => 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3);

// painel: pane do Leaflet que recebe o canvas tela (e o fantasma, criado aqui).
// feicoes/passo: polígonos e passo da máscara (calculada só quando o modo abre); crises/cores/ativo: funções que
// devolvem as crises a acender, as cores atuais (lerCores) e se o modo Pixels está ligado.
export function motorPixels(mapa, painel, tela, { feicoes, passo, crises, cores, ativo }) {
  const fantasma = document.createElement("canvas");   // o quadro anterior, que esmaece depois do zoom
  fantasma.setAttribute("aria-hidden", "true");
  fantasma.style.cssText = "position:absolute;left:0;top:0;pointer-events:none;opacity:0";
  tela.classList.add("leaflet-zoom-animated"); fantasma.classList.add("leaflet-zoom-animated");
  painel.append(tela, fantasma);
  const ctx2d = tela.getContext("2d");
  const REDUZIR = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let PIX = null;          // { grade, foco, k, focos, gx0, gy0, fundo, acesas, inicio, entradaFundo, centro, zoom, pos }
  let MASCARA = null;      // { w, h, lon0, lat1, passo, dados }
  // Hover: a crise sob o mouse cresce até as células ficarem cheias e solta um anel do centro até a borda;
  // ao sair, volta ao tamanho de repouso. Fora do hover e da entrada nada se move, e o laço para.
  const HOVER = { f: -1, desde: 0, saindo: -1, saiu: 0 };

  function limpar() {
    pararLaco();
    ctx2d.clearRect(0, 0, tela.width, tela.height);
    fantasma.style.opacity = "0";
    PIX = null; HOVER.f = HOVER.saindo = -1;
  }

  // entrada: "tudo", "rapida" ou "nada" (atrasoEntrada); sem entrada, "tudo" se o modo acabou de abrir
  function desenhar(entrada = PIX ? "rapida" : "tudo") {
    const t = mapa.getSize();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (entrada === "rapida" && PIX && !REDUZIR) guardarFantasma();
    tela.width = Math.round(t.x * dpr); tela.height = Math.round(t.y * dpr);
    tela.style.width = t.x + "px"; tela.style.height = t.y + "px";
    const pos = mapa.containerPointToLayerPoint([0, 0]);
    L.DomUtil.setPosition(tela, pos);
    MASCARA ||= mascara(feicoes, passo);
    const { grade, gx0, gy0 } = gradeNaTela(mapa, MASCARA, t);
    const focos = focosNaTela(mapa, crises(), t, gx0, gy0);
    const { foco, k } = acender(grade, focos);
    HOVER.f = HOVER.saindo = -1;  // os índices dos focos mudam a cada desenho
    // células apagadas: desenhadas uma vez num canvas de fundo; as acesas são pintadas a cada quadro (animação)
    const fundo = document.createElement("canvas");
    fundo.width = tela.width; fundo.height = tela.height;
    const f = fundo.getContext("2d");
    f.setTransform(dpr, 0, 0, dpr, 0, 0);
    const apagadas = new Path2D(), base = CELULA.apagada, acesas = [];
    const { cols, lins } = grade, meio = { x: t.x / 2, y: t.y / 2 }, diag = Math.hypot(t.x, t.y);
    for (let j = 0; j < lins; j++) for (let i = 0; i < cols; i++) {
      const idx = j * cols + i;
      if (!grade.dentro[idx]) continue;
      const cx = gx0 + i * LADO + LADO / 2, cy = gy0 + j * LADO + LADO / 2;
      if (foco[idx] < 0) { apagadas.rect(cx - base / 2, cy - base / 2, base, base); continue; }
      const kk = k[idx];
      const atraso = atrasoEntrada(entrada, { dist: Math.hypot(cx - meio.x, cy - meio.y), diag, k: kk, acaso: Math.random(), reduzir: REDUZIR });
      acesas.push({ x: cx, y: cy, f: foco[idx], k: kk, atraso });
    }
    f.fillStyle = cores().pixel;
    f.fill(apagadas);
    acesas.sort((a, b) => (focos[a.f].grupo < focos[b.f].grupo ? -1 : focos[a.f].grupo > focos[b.f].grupo ? 1 : 0));  // menos trocas de cor
    PIX = { grade, foco, k, focos, gx0, gy0, fundo, acesas, dpr, inicio: performance.now(),
      entradaFundo: entrada === "tudo" && !REDUZIR, centro: mapa.getCenter(), zoom: mapa.getZoom(), pos };
    pintar(performance.now());
    if (!REDUZIR) iniciarLaco();
  }

  // Pinta um quadro; devolve true enquanto ainda há animação a fazer (entrada ou hover).
  function pintar(agora) {
    const { dpr, fundo, acesas, focos } = PIX;
    const CORES = cores();
    const t = agora - PIX.inicio;
    ctx2d.setTransform(1, 0, 0, 1, 0, 0);
    ctx2d.clearRect(0, 0, tela.width, tela.height);
    ctx2d.globalAlpha = PIX.entradaFundo ? alfaFundo(t) : 1;
    ctx2d.drawImage(fundo, 0, 0);
    ctx2d.setTransform(dpr, 0, 0, dpr, 0, 0);
    const dentro = REDUZIR ? (HOVER.f >= 0 ? 1 : 0) : suave((agora - HOVER.desde) / ENTRAR_MS);
    const fora = REDUZIR ? 0 : 1 - suave((agora - HOVER.saiu) / SAIR_MS);
    const anel = REDUZIR ? 2 : (agora - HOVER.desde) / ANEL_MS;     // 0 → 1: o anel vai do centro à borda
    let cor = "", pendente = !REDUZIR && (anel < 1.3 || fora > 0 || (PIX.entradaFundo && t < 600));
    for (const c of acesas) {
      let e = 1;
      if (!REDUZIR) {
        e = Math.min(1, Math.max(0, (t - c.atraso) / 420));
        if (e < 1) pendente = true;
        if (e === 0) continue;
        e = 1 - Math.pow(1 - e, 3);
      }
      const F = focos[c.f];
      const repouso = CELULA.acesa(c.k) * e;
      let tam = repouso, alfa = CELULA.alfa(c.k);
      const h = c.f === HOVER.f ? dentro : c.f === HOVER.saindo ? fora : 0;
      if (h > 0) {
        const onda = c.f === HOVER.f ? Math.exp(-((((1 - c.k) - anel) / 0.14) ** 2)) : 0;
        tam = repouso + (LADO - 1 - repouso) * h + LADO * 0.18 * onda;
        alfa = alfa + (1 - alfa) * h;
      }
      if (CORES.tipo[F.grupo] !== cor) { cor = CORES.tipo[F.grupo]; ctx2d.fillStyle = cor; }
      ctx2d.globalAlpha = Math.min(1, alfa);
      ctx2d.fillRect(c.x - tam / 2, c.y - tam / 2, tam, tam);
    }
    ctx2d.globalAlpha = 1;
    return pendente;
  }

  // laço de animação: roda só enquanto há entrada ou hover em andamento
  let laco = 0;
  function animar(agora) {
    laco = 0;
    if (!ativo() || !PIX) return;
    if (pintar(agora)) laco = requestAnimationFrame(animar);
  }
  function iniciarLaco() { if (!laco) laco = requestAnimationFrame(animar); }
  function pararLaco() { if (laco) cancelAnimationFrame(laco); laco = 0; }

  // O quadro atual vira o fantasma: fica onde está (com a escala do zoom) e esmaece enquanto o novo cresce.
  function guardarFantasma() {
    fantasma.width = tela.width; fantasma.height = tela.height;
    fantasma.style.width = tela.style.width; fantasma.style.height = tela.style.height;
    fantasma.getContext("2d").drawImage(tela, 0, 0);
    fantasma.style.transform = tela.style.transform;
    fantasma.style.transition = "none";
    fantasma.style.opacity = "1";
    void fantasma.offsetWidth;  // aplica a opacidade antes da transição
    fantasma.style.transition = "opacity .35s ease-out";
    fantasma.style.opacity = "0";
  }

  // Acompanha o zoom como o L.Renderer do Leaflet: escala e desloca o quadro já desenhado (sem redesenhar).
  function transformar(centro, zoom) {
    if (!PIX || !ativo()) return;
    const escala = mapa.getZoomScale(zoom, PIX.zoom);
    const meio = mapa.getSize().multiplyBy(0.5);
    const desloc = mapa.project(centro, zoom).subtract(mapa.project(PIX.centro, zoom));
    L.DomUtil.setTransform(tela, meio.multiplyBy(-escala).add(PIX.pos).add(meio).subtract(desloc), escala);
    fantasma.style.transition = "none";
    fantasma.style.opacity = "0";
  }

  // Redesenho no fim do movimento, em no máximo um quadro.
  let pedido = 0;
  function pedir() {
    if (!ativo() || pedido) return;
    pedido = requestAnimationFrame(() => {
      pedido = 0;
      desenhar(PIX ? entradaAposMover(PIX.zoom, mapa.getZoom()) : "rapida");
    });
  }

  // A crise sob o ponto do mapa ({ ...foco, indice }) ou null; pairar(indice ou -1) anima o hover.
  function noPonto(p) {
    if (!ativo() || !PIX) return null;
    const f = focoNoPonto(PIX, p);
    return f < 0 ? null : { ...PIX.focos[f], indice: f };
  }
  function pairar(novo) {
    if (!PIX || novo === HOVER.f) return;
    const agora = performance.now();
    if (HOVER.f >= 0) { HOVER.saindo = HOVER.f; HOVER.saiu = agora; }
    HOVER.f = novo; HOVER.desde = agora;
    if (REDUZIR) pintar(agora); else iniciarLaco();
  }

  // zoom fluido: o quadro acompanha a animação do mapa (zoomanim) e o pinça/scroll sem animação (zoom)
  mapa.on("zoomanim", (e) => transformar(e.center, e.zoom));
  mapa.on("zoom", () => transformar(mapa.getCenter(), mapa.getZoom()));
  mapa.on("moveend resize", pedir);
  return { desenhar, limpar, pedir, noPonto, pairar, vista: () => (ativo() ? PIX : null),
    acesos: () => (PIX ? PIX.foco.filter((f) => f >= 0).length : 0) };
}
