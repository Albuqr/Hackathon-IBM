// Regras da tela de taxas (frontend/brasil/static/taxas.js, ADR 0019). Rodar: node --test frontend/brasil/tests/taxas.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { padraoDaTaxa, PADRAO_DA_MARGEM, problema, mudancas } from "../static/taxas.js";

const AGUA = { id: 1, nome: "Água", unidade: "litros", base: "pessoa", taxa: 15, extra_saude: 5, taxa_padrao: 15, extra_padrao: 5, fonte: "Padrão Sphere: mínimo" };
const DIESEL = { id: 2, nome: "Diesel", unidade: "litros", base: "abrigo", taxa: null, extra_saude: 0, taxa_padrao: null, extra_padrao: 0, fonte: null };
const dados = (extra = {}) => ({ margem: 0.2, margem_padrao: 0.2, itens: [AGUA, DIESEL], ...extra });
const valores = (extra = {}) => ({ margem: 20, itens: { 1: { taxa: 15, extra: 5 }, 2: { taxa: null } }, ...extra });

test("cada taxa diz o padrão e a fonte; o combustível diz que não tem padrão", () => {
  assert.equal(padraoDaTaxa(AGUA), "Padrão: 15 litros. Fonte: Padrão Sphere: mínimo.");
  assert.equal(padraoDaTaxa(DIESEL), "Sem padrão: cada abrigo informa o seu. Vazio, o item fica sem cálculo.");
  assert.equal(PADRAO_DA_MARGEM(0.2), "Padrão: 20%. Fonte: decisão do projeto. De 10% a 100%, sempre para mais.");
});

test("sem mudança não há o que salvar", () => {
  assert.equal(mudancas(dados(), valores()), null);
});

test("só vai o que mudou, e a margem vai como fração", () => {
  assert.deepEqual(mudancas(dados(), valores({ margem: 30 })), { margem: 0.3 });
  assert.deepEqual(mudancas(dados(), valores({ itens: { 1: { taxa: 15, extra: 5 }, 2: { taxa: 100 } } })), { itens: [{ item_id: 2, taxa: 100 }] });
  assert.deepEqual(mudancas(dados(), valores({ itens: { 1: { taxa: 18, extra: 5 }, 2: { taxa: null } } })), { itens: [{ item_id: 1, taxa: 18, extra_saude: 5 }] });
});

test("voltar ao valor padrão manda vazio, para o abrigo deixar de ter taxa própria", () => {
  const mudado = dados({ margem: 0.5, itens: [{ ...AGUA, taxa: 18 }, { ...DIESEL, taxa: 100 }] });
  assert.deepEqual(mudancas(mudado, valores()), { itens: [{ item_id: 1, taxa: null }, { item_id: 2, taxa: null }], margem: null });
});

test("valor inválido diz qual campo corrigir", () => {
  assert.equal(problema(dados(), valores()), null);
  for (const margem of [null, 9.9, 0, 101]) assert.deepEqual(problema(dados(), valores({ margem })), { campo: "margem", texto: "A margem vai de 10% a 100%." });
  for (const margem of [10, 100]) assert.equal(problema(dados(), valores({ margem })), null);
  const com = (agua, diesel) => problema(dados(), valores({ itens: { 1: agua, 2: diesel } }));
  assert.deepEqual(com({ taxa: null, extra: 5 }, { taxa: null }), { campo: "taxa-1", texto: "Informe quantos litros de Água por pessoa." });
  assert.equal(com({ taxa: 0, extra: 5 }, { taxa: null }).campo, "taxa-1");
  assert.deepEqual(com({ taxa: 15, extra: -1 }, { taxa: null }), { campo: "extra-1", texto: "Informe o extra de Água. Pode ser zero." });
  assert.equal(com({ taxa: 15, extra: null }, { taxa: null }).campo, "extra-1");
  assert.deepEqual(com({ taxa: 15, extra: 0 }, { taxa: 0 }), { campo: "taxa-2", texto: "O gasto de Diesel precisa ser maior que zero, ou vazio." });
});
