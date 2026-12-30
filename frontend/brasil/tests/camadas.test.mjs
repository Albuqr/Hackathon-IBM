// Modo Pixels animado, o mesmo no Mapa e no Meu abrigo (frontend/brasil/static/camadas.js).
// Rodar: node --test frontend/brasil/tests/camadas.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { atrasoEntrada, entradaAposMover, focoNoPonto, alfaFundo, LADO, opcoesDeToque, avisarDoisDedos,
  camadaMunicipios } from "../static/camadas.js";

test("mapa dentro de página que rola: no toque o arrasto de um dedo fica com a página e a pinça para no zoom mínimo; no mouse nada muda", () => {
  assert.deepEqual(opcoesDeToque(true), { dragging: false, bounceAtZoomLimits: false });
  assert.deepEqual(opcoesDeToque(false), {});
  assert.equal(avisarDoisDedos({}, false), null);  // sem toque, nenhum aviso (nem mexe no mapa)
});

test("cada município do mapa sai da ordem do Tab ao entrar no mapa; o tooltip continua", () => {
  // L.geoJSON de mentira: chama onEachFeature com uma camada que guarda os ouvintes e tem um elemento (o path SVG)
  const elemento = { attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } };
  const camada = { ouvintes: {}, tooltip: null, bindTooltip(t) { this.tooltip = t; return this; },
    on(mapa) { Object.assign(this.ouvintes, mapa); return this; }, getElement: () => elemento };
  const semElemento = { ouvintes: {}, bindTooltip() { return this; }, on(mapa) { Object.assign(this.ouvintes, mapa); return this; },
    getElement: () => undefined };  // canvas (o Mapa): sem elemento, nada muda
  const [original, documento] = [globalThis.L, globalThis.document];
  globalThis.document = { createElement: (tag) => ({ tag, append() {}, setAttribute() {} }) };  // o texto do tooltip
  globalThis.L = { geoJSON: (geojson, opcoes) => {
    opcoes.onEachFeature({ properties: { nome: "Canoas", uf: "RS" } }, camada);
    opcoes.onEachFeature({ properties: { nome: "Esteio", uf: "RS" } }, semElemento);
    return {};
  } };
  try {
    camadaMunicipios({ type: "FeatureCollection", features: [] }, () => ({}));
  } finally { globalThis.L = original; globalThis.document = documento; }
  assert.ok(camada.tooltip, "o tooltip com o nome continua");
  assert.equal(elemento.attrs.tabindex, undefined, "antes de entrar no mapa, nada");
  camada.ouvintes.add();
  assert.equal(elemento.attrs.tabindex, "-1");
  assert.doesNotThrow(() => semElemento.ouvintes.add());
});

const BASE = { dist: 100, diag: 1000, k: 0.5, acaso: 0.5, reduzir: false };

test("ao abrir o modo, as células entram do meio da tela para fora e as mais fracas por último", () => {
  const perto = atrasoEntrada("tudo", { ...BASE, dist: 0 }), longe = atrasoEntrada("tudo", { ...BASE, dist: 900 });
  assert.ok(perto < longe);
  assert.ok(atrasoEntrada("tudo", { ...BASE, k: 1 }) < atrasoEntrada("tudo", { ...BASE, k: 0.2 }));
  assert.ok(perto >= 0);
});

test("no zoom, cada crise cresce do próprio centro (a mais forte primeiro), sem depender do meio da tela", () => {
  assert.equal(atrasoEntrada("rapida", { ...BASE, dist: 0 }), atrasoEntrada("rapida", { ...BASE, dist: 900 }));
  assert.equal(atrasoEntrada("rapida", { ...BASE, k: 1 }), 0);
  assert.ok(atrasoEntrada("rapida", { ...BASE, k: 0.2 }) > 0);
});

test("só arrastar, ou movimento reduzido, não anima: tudo já aparece pronto", () => {
  assert.ok(atrasoEntrada("nada", BASE) < -1e6);
  for (const e of ["tudo", "rapida"]) assert.ok(atrasoEntrada(e, { ...BASE, reduzir: true }) < -1e6);
});

test("fim do movimento: mesmo zoom é arrastar; zoom novo é entrada rápida", () => {
  assert.equal(entradaAposMover(11, 11), "nada");
  assert.equal(entradaAposMover(11, 12), "rapida");
  assert.equal(entradaAposMover(4.25, 4.5), "rapida");
});

test("o ponto do mouse acha o foco da célula sob ele; fora da grade ou sem desenho, -1", () => {
  const vista = { grade: { cols: 2, lins: 2 }, gx0: -3, gy0: 1, foco: Int32Array.from([-1, 2, 0, -1]) };
  assert.equal(focoNoPonto(vista, { x: LADO - 3, y: 1 }), 2);              // canto da célula (1, 0)
  assert.equal(focoNoPonto(vista, { x: -3, y: 1 + LADO }), 0);             // célula (0, 1)
  assert.equal(focoNoPonto(vista, { x: 0, y: 2 }), -1);                    // célula apagada
  assert.equal(focoNoPonto(vista, { x: -4, y: 2 }), -1);                   // à esquerda da grade
  assert.equal(focoNoPonto(vista, { x: 0, y: 1 + 2 * LADO }), -1);         // abaixo da grade
  assert.equal(focoNoPonto(null, { x: 0, y: 2 }), -1);
});

test("abertura: o fundo de células apagadas aparece de 0 a 1 em 600 ms, sem piscar cheio no primeiro quadro", () => {
  // o primeiro quadro do requestAnimationFrame pode ter horário anterior ao do desenho (t < 0)
  assert.equal(alfaFundo(-5), 0);
  assert.equal(alfaFundo(0), 0);
  assert.equal(alfaFundo(300), 0.5);
  assert.equal(alfaFundo(600), 1);
  assert.equal(alfaFundo(900), 1);
});
