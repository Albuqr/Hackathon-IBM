// Painel do Gestor Regional (frontend/brasil/static/regional.js). Rodar: node --test frontend/brasil/tests/regional.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { textoVisao, podeAssumir, ordenarAbrigos, marcasAbrigos, incluirMunicipio, tirarMunicipio } from "../static/regional.js";
import * as regional from "../static/regional.js";
import { textoItem } from "../static/cliente.js";

const abrigo = (id, nome, extra = {}) => ({ id, nome, lat: -30, lon: -51, verificado: false, necessidades: [], sobras: [],
  visao: { motivo: "cobertura" }, ...extra });
const URGENTE = { nome: "Água", status: "urgente", quantidade: 200, unidade: "litros" };

test("o mapa do painel não sai da malha que a API mandou (fundo); sem fundo, da própria vista", () => {
  const limites = [[-30.4, -51.7], [-29.7, -50.7]], fundo = [[-30.8, -52.2], [-29.3, -50.2]];
  assert.deepEqual(regional.opcoesMapaRegional({ limites, fundo }),
    { zoomSnap: 0.5, maxZoom: regional.ZOOM_MAXIMO_REGIONAL, maxBounds: fundo, maxBoundsViscosity: 1 });
  assert.deepEqual(regional.opcoesMapaRegional({ limites }).maxBounds, limites);
  assert.ok(regional.ZOOM_MAXIMO_REGIONAL >= 12);
});

test("o motivo do abrigo no painel, com a distância em pt-BR", () => {
  assert.equal(textoVisao({ motivo: "cobertura" }), "Na sua cobertura");
  assert.equal(textoVisao({ motivo: "mais_proximo", km: 20.8, referencia: "Porto Alegre" }), "Mais próximo · 20,8 km de Porto Alegre");
  assert.equal(textoVisao({ motivo: "cobertura", dividido: true, dono: "ninguem" }), "Na sua cobertura · Dividido, ninguém assumiu");
  assert.equal(textoVisao({ motivo: "mais_proximo", km: 11.9, referencia: "Canoas", dividido: true, dono: "voce" }),
    "Mais próximo · 11,9 km de Canoas · Você assumiu");
});

test("assumir só aparece no abrigo dividido que ninguém assumiu", () => {
  assert.equal(podeAssumir(abrigo(1, "A", { visao: { motivo: "cobertura", dividido: true, dono: "ninguem" } })), true);
  assert.equal(podeAssumir(abrigo(1, "A", { visao: { motivo: "cobertura", dividido: true, dono: "voce" } })), false);
  assert.equal(podeAssumir(abrigo(1, "A")), false);
});

test("primeiro quem tem Urgente, depois os não verificados, depois por nome", () => {
  const PRECISA = { ...URGENTE, status: "precisa" };
  const lista = [abrigo(1, "Escola", { verificado: true }), abrigo(2, "Ábaco"), abrigo(3, "Zona", { necessidades: [URGENTE], verificado: true }),
    abrigo(4, "Casa"), abrigo(5, "Barco", { necessidades: [PRECISA], verificado: true })];
  assert.deepEqual(ordenarAbrigos(lista).map((a) => a.nome), ["Zona", "Ábaco", "Casa", "Barco", "Escola"]);  // Precisa não sobe
  assert.deepEqual(lista.map((a) => a.nome), ["Escola", "Ábaco", "Zona", "Casa", "Barco"]);  // não mexe na lista recebida
});

test("item com e sem quantidade", () => {
  assert.equal(textoItem({ ...URGENTE, quantidade: 1200 }), "Água (1.200 litros)");
  assert.equal(textoItem({ nome: "Equipe de saúde", quantidade: null, unidade: "pessoas" }), "Equipe de saúde");
  assert.equal(textoItem({ nome: "Ambulância", quantidade: 1, unidade: "veículos" }), "Ambulância (1 veículo)");
  assert.equal(textoItem({ nome: "Ambulância", quantidade: 2, unidade: "veículos" }), "Ambulância (2 veículos)");
});

test("o mapa só marca abrigo com local", () => {
  assert.deepEqual(marcasAbrigos([abrigo(3, "Com", { verificado: true }), abrigo(4, "Sem", { lat: null, lon: null })]),
    [{ id: 3, lat: -30, lon: -51, rotulo: "Com", verificado: true }]);
});

test("incluir não repete e mantém ordem de nome; tirar pelo id", () => {
  const poa = { id: 1, nome: "Porto Alegre", uf: "RS" }, canoas = { id: 2, nome: "Canoas", uf: "RS" };
  const lista = incluirMunicipio(incluirMunicipio([], poa), canoas);
  assert.deepEqual(lista, [canoas, poa]);
  assert.equal(incluirMunicipio(lista, poa), lista);
  assert.deepEqual(tirarMunicipio(lista, 1), [canoas]);
});

// juntarLugares(atuais, novos, ordenar): quem continua fica no lugar que tinha na tela, com os dados novos; quem saiu
// some; quem chegou entra no fim, na ordem de `ordenar` (lista → lista). Sem o terceiro argumento, por nome.
// Abrigos: juntarLugares(atuais, novos, ordenarAbrigos). Centros: juntarLugares(atuais, novos).
test("abrigos: quem continua fica no lugar com dados novos, quem saiu some, quem chegou entra no fim em ordem de abrigos", () => {
  const atuais = [abrigo(3, "Zona"), abrigo(1, "Escola"), abrigo(7, "Sumiu"), abrigo(4, "Casa")];
  const novos = [abrigo(4, "Casa", { verificado: true }), abrigo(5, "Barco", { verificado: true }), abrigo(1, "Escola", { necessidades: [URGENTE] }),
    abrigo(2, "Ábaco"), abrigo(3, "Zona"), abrigo(6, "Dique", { necessidades: [URGENTE], verificado: true })];
  const juntos = regional.juntarLugares(atuais, novos, ordenarAbrigos);
  assert.deepEqual(juntos.map((a) => a.id), [3, 1, 4, 6, 2, 5]);  // 3, 1, 4 como estavam; depois Dique (urgente), Ábaco (sem verificar), Barco
  assert.deepEqual(juntos[1].necessidades, [URGENTE]);
  assert.equal(juntos[2].verificado, true);
});

test("centros: quem chegou entra no fim, por nome, e quem saiu some", () => {
  const centro = (id, nome, extra = {}) => ({ id, nome, ...extra });
  const atuais = [centro(2, "Beta"), centro(1, "Zeta"), centro(9, "Sumiu")];
  const novos = [centro(8, "Omega"), centro(1, "Zeta", { dono: "voce" }), centro(3, "Ágape"), centro(2, "Beta")];
  const juntos = regional.juntarLugares(atuais, novos);
  assert.deepEqual(juntos.map((c) => c.id), [2, 1, 3, 8]);
  assert.equal(juntos[1].dono, "voce");
});

test("juntar lugares não mexe nas listas recebidas, e sem ninguém na tela usa a ordem pedida", () => {
  const novos = [abrigo(1, "Escola", { verificado: true }), abrigo(2, "Ábaco")];
  const copia = structuredClone(novos);
  assert.deepEqual(regional.juntarLugares([], novos, ordenarAbrigos).map((a) => a.id), [2, 1]);
  assert.deepEqual(novos, copia);
});
