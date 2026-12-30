// A página do abrigo para o Regional (frontend/brasil/static/abrigo_regional.js). Rodar: node --test frontend/brasil/tests/abrigo_regional.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { textosDoItem } from "../static/abrigo_regional.js";

const item = (extra = {}) => ({ unidade: "litros", tipo_item: "consumo_dia", cobertura: null, estoque: null, pedida: null, contado_em: null, precisa_contar: true, ...extra });

test("a água mostra os dias e o pedido, sem o estoque", () => {
  const textos = textosDoItem(item({ cobertura: "1 dia", pedida: 6320, contado_em: "2026-12-30T10:00:00Z", precisa_contar: false }));
  assert.deepEqual(textos.slice(0, 2), ["1 dia", "Pedido: 6.320 litros"]);
  assert.match(textos[2], /^Contado em /);
  assert.equal(textos.length, 3);
});

test("estoque zero aparece, contagem velha avisa, e o só pedido não fala de contagem", () => {
  assert.equal(textosDoItem(item({ cobertura: "0%", estoque: 0 }))[1], "Tem 0 litros");
  assert.match(textosDoItem(item({ contado_em: "2026-12-20T10:00:00Z" }))[0], /há mais de 2 dias$/);
  assert.deepEqual(textosDoItem(item()), ["Nunca contado"]);
  assert.deepEqual(textosDoItem(item({ tipo_item: "so_pedido", unidade: "pessoas", pedida: 2 })), ["Pedido: 2 pessoas"]);
});
