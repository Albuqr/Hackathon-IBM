// Dash Brasil — camadas de fundo do Leaflet, iguais no Mapa e no mapa do Meu abrigo: cores do tema, malha dos
// municípios (nome no hover) e bordas das UFs.
import { GRUPOS } from "./visao.js";
import { textoSeguro } from "./cliente.js";

const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

// Cores do tema atual (brasil.css); ler de novo a cada "br:tema".
export function lerCores() {
  return {
    sev: [1, 2, 3, 4, 5].map((n) => css(`--sev${n}`)),
    mun: css("--mun"), munTraco: css("--mun-traco"), munFoco: css("--mun-foco"), uf: css("--uf"),
    area: css("--area"), pixel: css("--pixel"), anel: css("--anel"),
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
