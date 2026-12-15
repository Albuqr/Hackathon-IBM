// Painel do Gestor Regional (frontend/brasil/static/regional.js). Rodar: node --test frontend/brasil/tests/regional.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { textoVisao, podeAssumir, ordenarAbrigos, marcasAbrigos, incluirMunicipio, tirarMunicipio } from "../static/regional.js";
import { textoItem } from "../static/cliente.js";

const abrigo = (id, nome, extra = {}) => ({ id, nome, lat: -30, lon: -51, verificado: false, necessidades: [], sobras: [],
  visao: { motivo: "cobertura" }, ...extra });
const URGENTE = { nome: "Água", status: "urgente", quantidade: 200, unidade: "litros" };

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
