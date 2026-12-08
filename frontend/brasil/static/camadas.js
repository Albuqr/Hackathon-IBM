// Dash Brasil — camadas de fundo do Leaflet, iguais no Mapa e no mapa do Meu abrigo: cores do tema, malha dos
// municípios (nome no hover), bordas das UFs e a grade do modo Pixels.
import { GRUPOS, grupoDe, nivel, raioKm } from "./visao.js";
import { textoSeguro } from "./cliente.js";

const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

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
export function camadaMunicipios(geojson, cores, opcoes = {}) {
  const camada = L.geoJSON(geojson, {
    ...opcoes,
    style: () => estiloMun(cores()),
    onEachFeature(f, layer) {
      layer.bindTooltip(textoSeguro(`${f.properties.nome} · ${f.properties.uf}`), { sticky: true, direction: "top", offset: [0, -6] });
      layer.on({
        mouseover: () => layer.setStyle({ color: cores().munFoco, weight: 1.5 }),
        mouseout: () => camada.resetStyle(layer),
      });
    },
  });
  return camada;
}

export const camadaUfs = (geojson, cores, opcoes = {}) =>
  L.geoJSON(geojson, { ...opcoes, interactive: false, style: () => ({ fill: false, color: cores().uf, weight: 0.9, opacity: 0.9 }) });

// ---------- grade do modo Pixels ----------
export const LADO = 7;  // passo da grade de pixels, em px de tela
// célula apagada; acesa em repouso, maior e mais opaca conforme a intensidade k (0–1)
export const CELULA = Object.freeze({ apagada: LADO * 0.3, acesa: (k) => LADO * (0.56 + 0.26 * k), alfa: (k) => 0.55 + 0.35 * k });

// Máscara lat/lon dos polígonos (1 = dentro), calculada uma vez; cada redesenho só lê a máscara.
// passo em graus: 0.04 (~4 km) para o Brasil inteiro, menor para um mapa local.
export function mascara(features, passo) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const aneis = [];
  for (const f of features) {
    const g = f.geometry;
    for (const pl of g.type === "Polygon" ? [g.coordinates] : g.coordinates) for (const anel of pl) {
      aneis.push(anel);
      for (const [lon, lat] of anel) { x0 = Math.min(x0, lon); x1 = Math.max(x1, lon); y0 = Math.min(y0, lat); y1 = Math.max(y1, lat); }
    }
  }
  const w = Math.ceil((x1 - x0) / passo) + 1, h = Math.ceil((y1 - y0) / passo) + 1;
  const off = document.createElement("canvas");
  off.width = w; off.height = h;
  const o = off.getContext("2d");
  o.beginPath();
  for (const anel of aneis) anel.forEach(([lon, lat], i) => {
    const x = (lon - x0) / passo, y = (y1 - lat) / passo;
    i ? o.lineTo(x, y) : o.moveTo(x, y);
  });
  o.fill("evenodd");
  const img = o.getImageData(0, 0, w, h).data;
  const dados = new Uint8Array(w * h);
  for (let p = 0; p < w * h; p++) dados[p] = img[p * 4 + 3] > 0 ? 1 : 0;
  return { w, h, lon0: x0, lat1: y1, passo, dados };
}

// Grade alinhada ao mundo: a primeira coluna começa no múltiplo de LADO logo à esquerda da tela.
// Na projeção do mapa a lon só depende da coluna e a lat só da linha.
export function gradeNaTela(mapa, m, t) {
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
export function focosNaTela(mapa, crises, t, gx0, gy0) {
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
