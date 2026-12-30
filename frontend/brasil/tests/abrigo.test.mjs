// Mapa da tela "Meu abrigo" (frontend/brasil/static/abrigo.js). Rodar: node --test frontend/brasil/tests/abrigo.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { ZOOM, opcoesDoMapa, marcas, rotuloCrise, distanciaKm, crisesPerto, opcoesContorno, criseNoPonto,
  municipioNoPonto, alvoDoPonteiro } from "../static/abrigo.js";
import { estiloMun } from "../static/camadas.js";

const ABRIGO = { id: 4, nome: "Ginásio Fictício", lat: -30.0346, lon: -51.2177 };
const MARCA = { ...ABRIGO, icone: "tenda", cor: "roxo" }, OUTRO = { id: 9, nome: "Escola Fictícia", lat: -30.05, lon: -51.2, icone: "escola", cor: "azul" };
const LIMITES = [[-30.1244, -51.3216], [-29.9448, -51.1138]];
const CHUVA = { id: "c1", title: "Chuva fictícia", lat: -30.03, lon: -51.22, severity: 4, crisis_type: "meteorological", verificacao: "verificada" };
const NOTICIA = { id: "c2", title: "Notícia fictícia", lat: -30.05, lon: -51.18, severity: 2, crisis_type: "hydrological", verificacao: "nao_verificada" };

test("mapa centrado no abrigo, zoom 11 (mínimo 10, máximo 14) e preso aos limites que a API mandou", () => {
  assert.deepEqual(ZOOM, { inicial: 11, minimo: 10, maximo: 14 });
  const o = opcoesDoMapa({ abrigo: ABRIGO, limites: LIMITES });
  assert.deepEqual(o.center, [ABRIGO.lat, ABRIGO.lon]);
  assert.equal(o.zoom, 11);
  assert.equal(o.minZoom, 10);
  assert.equal(o.maxZoom, 14);
  assert.deepEqual(o.maxBounds, LIMITES);
  assert.equal(o.maxBoundsViscosity, 1);
  assert.notEqual(o.scrollWheelZoom, false, "a roda do mouse aproxima e afasta");
});

test("o abrigo aberto por cima de tudo, os outros do gestor logo abaixo; as crises embaixo, a menos grave primeiro", () => {
  const m = marcas({ abrigo: ABRIGO, abrigos: [MARCA, OUTRO], crises: [CHUVA, NOTICIA] });
  assert.deepEqual(m.slice(2), [{ lat: OUTRO.lat, lon: OUTRO.lon, abrigo: OUTRO, aberto: false, rotulo: "Escola Fictícia" },
    { lat: ABRIGO.lat, lon: ABRIGO.lon, abrigo: MARCA, aberto: true, rotulo: "Ginásio Fictício" }]);
  assert.deepEqual(m.slice(0, 2).map((x) => x.rotulo), ["Crise: Notícia fictícia (sev 2)", "Crise: Chuva fictícia (sev 4)"]);
  assert.deepEqual(m.slice(0, 2).map((x) => [x.grupo, x.tracejada]), [["hidrologico", true], ["meteorologico", false]]);
});

test("sem crises perto: só o abrigo", () => {
  assert.equal(marcas({ abrigo: ABRIGO, abrigos: [MARCA], crises: [] }).length, 1);
});

test("modo Pixels: as crises viram pixels, então o único marcador é o abrigo", () => {
  assert.deepEqual(marcas({ abrigo: ABRIGO, abrigos: [MARCA], crises: [CHUVA, NOTICIA] }, { pixels: true }),
    [{ lat: ABRIGO.lat, lon: ABRIGO.lon, abrigo: MARCA, aberto: true, rotulo: "Ginásio Fictício" }]);
});

test("rótulo da crise: 'Crise: <nome> (sev N)', com a severidade arredondada entre 1 e 5", () => {
  assert.equal(rotuloCrise({ title: "Chuva", severity: 3.6 }), "Crise: Chuva (sev 4)");
  assert.equal(rotuloCrise({ title: "Chuva", severity: 9 }), "Crise: Chuva (sev 5)");
  assert.equal(rotuloCrise({ title: "Chuva", severity: null }), "Crise: Chuva (sev 1)");
});

test("distância em km entre dois pontos (haversine)", () => {
  assert.equal(distanciaKm({ lat: 0, lon: 0 }, { lat: 0, lon: 0 }), 0);
  assert.ok(Math.abs(distanciaKm({ lat: 0, lon: 0 }, { lat: 1, lon: 0 }) - 111.19) < 0.05);
  // Porto Alegre → Canoas, ~13 km
  assert.ok(Math.abs(distanciaKm({ lat: -30.0346, lon: -51.2177 }, { lat: -29.9177, lon: -51.1836 }) - 13.4) < 0.2);
});

test("crises perto: só até 10 km, da mais perto para a mais longe, com a distância em uma casa", () => {
  const quina = { ...CHUVA, id: "c3", title: "Na quina da caixa", lat: -29.9448, lon: -51.1138 };  // ~14 km
  const lista = crisesPerto({ abrigo: ABRIGO, crises: [NOTICIA, quina, CHUVA] });
  assert.deepEqual(lista.map((c) => c.texto), ["Chuva fictícia · sev 4 · 0,6 km", "Notícia fictícia · sev 2 · 4,0 km"]);
  assert.deepEqual(crisesPerto({ abrigo: ABRIGO, crises: [quina] }), []);
});

test("no modo Pixels os municípios viram só contorno, um pouco mais forte que no modo Municípios; a UF mais forte ainda", () => {
  const cores = { mun: "#f6f3ec", munTraco: "#d3cdbf", contorno: "#a39b8b", uf: "#8b938e" };
  const o = opcoesContorno(() => cores);
  const mun = o.mun.style(), uf = o.uf.style(), antes = estiloMun(cores);
  for (const c of [o.mun, o.uf]) {
    assert.equal(c.interactive, false, "sem hover: não esconde o nome da crise nas células acesas");
    assert.equal(c.pane, "contornos");
    assert.equal(c.style().fill, false);
  }
  assert.equal(mun.color, cores.contorno);
  assert.notEqual(mun.color, antes.color);
  assert.ok(mun.weight > antes.weight);
  assert.ok(mun.opacity >= antes.opacity);
  assert.equal(uf.color, cores.uf);
  assert.ok(uf.weight > mun.weight);
});

test("modo Pixels: o ponto do mouse acha a crise da célula acesa embaixo dele, em qualquer canto da célula", () => {
  // grade 3×2 de 7 px, deslocada 2 px para a esquerda; só a célula (1,1) está acesa, pela crise c1
  const vista = { grade: { cols: 3, lins: 2 }, gx0: -2, gy0: 0, foco: Int32Array.from([-1, -1, -1, -1, 0, -1]), focos: [{ id: "c1" }] };
  const crises = [NOTICIA, CHUVA];
  assert.equal(criseNoPonto(vista, crises, { x: 5, y: 7 }), CHUVA);    // canto de cima à esquerda da célula
  assert.equal(criseNoPonto(vista, crises, { x: 11.9, y: 13.9 }), CHUVA);
  assert.equal(criseNoPonto(vista, crises, { x: 4.9, y: 10 }), null);  // célula vizinha, apagada
  assert.equal(criseNoPonto(vista, crises, { x: -3, y: 3 }), null);    // fora da grade
  assert.equal(criseNoPonto(vista, crises, { x: 30, y: 3 }), null);
  assert.equal(criseNoPonto(null, crises, { x: 5, y: 7 }), null);      // modo desligado
});

// dois municípios vizinhos fictícios: um quadrado com um buraco (outro município dentro) e um multipolígono
const QUADRADO = { type: "Feature", properties: { nome: "Quadrado Fictício", uf: "RS" },
  geometry: { type: "Polygon", coordinates: [[[-51.3, -30.1], [-51.1, -30.1], [-51.1, -29.9], [-51.3, -29.9], [-51.3, -30.1]],
    [[-51.22, -30.02], [-51.18, -30.02], [-51.18, -29.98], [-51.22, -29.98], [-51.22, -30.02]]] } };
const MIOLO = { type: "Feature", properties: { nome: "Miolo Fictício", uf: "RS" },
  geometry: { type: "MultiPolygon", coordinates: [[[[-51.22, -30.02], [-51.18, -30.02], [-51.18, -29.98], [-51.22, -29.98], [-51.22, -30.02]]],
    [[[-51.0, -30.1], [-50.9, -30.1], [-50.9, -30.0], [-51.0, -30.1]]]] } };

test("modo Pixels: o município sob o mouse, com buraco e multipolígono; fora da malha, nenhum", () => {
  const feicoes = [QUADRADO, MIOLO];
  assert.equal(municipioNoPonto(feicoes, { lat: -30.05, lon: -51.25 }), QUADRADO);
  assert.equal(municipioNoPonto(feicoes, { lat: -30.0, lon: -51.2 }), MIOLO);       // no buraco do quadrado
  assert.equal(municipioNoPonto(feicoes, { lat: -30.08, lon: -50.95 }), MIOLO);     // segunda parte do multipolígono
  assert.equal(municipioNoPonto(feicoes, { lat: -30.05, lon: -51.05 }), null);      // entre os dois
  assert.equal(municipioNoPonto(feicoes, { lat: -29.5, lon: -51.25 }), null);
});

test("modo Pixels: a dica é do abrigo em cima dele, da crise na célula acesa e, no resto, do município", () => {
  // com o mouse, a dica do abrigo é a do próprio marcador; no toque ela fecha sozinha, então vale a nossa
  assert.deepEqual(alvoDoPonteiro({ sobreAbrigo: true, abrigo: ABRIGO, crise: CHUVA, municipio: QUADRADO }), { tipo: "abrigo" });
  assert.deepEqual(alvoDoPonteiro({ sobreAbrigo: true, abrigo: ABRIGO, toque: true, crise: CHUVA, municipio: QUADRADO }),
    { tipo: "abrigo", texto: "Ginásio Fictício" });
  assert.deepEqual(alvoDoPonteiro({ sobreAbrigo: false, crise: CHUVA, municipio: QUADRADO }),
    { tipo: "crise", texto: rotuloCrise(CHUVA) });
  assert.deepEqual(alvoDoPonteiro({ sobreAbrigo: false, crise: null, municipio: QUADRADO }),
    { tipo: "municipio", texto: "Quadrado Fictício · RS", municipio: QUADRADO });
  assert.deepEqual(alvoDoPonteiro({ sobreAbrigo: false, crise: null, municipio: null }), { tipo: null });
});
