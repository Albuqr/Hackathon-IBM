// Funções puras de frontend/brasil/static/cliente.js. Rodar: node --test frontend/brasil/tests/cliente.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { comUnidade } from "../static/cliente.js";

test("quantidade 1 leva a unidade no singular; mais de 1, no plural", () => {
  assert.equal(comUnidade(1, "veículos"), "1 veículo");
  assert.equal(comUnidade(2, "veículos"), "2 veículos");
  assert.equal(comUnidade(1200, "litros"), "1.200 litros");
  for (const [plural, singular] of [["litros", "litro"], ["unidades", "unidade"], ["pessoas", "pessoa"], ["peças", "peça"]])
    assert.equal(comUnidade(1, plural), `1 ${singular}`);
});

test("unidade digitada pelo gestor: plurais comuns e o que não é plural", () => {
  assert.equal(comUnidade(1, "botijões"), "1 botijão");
  assert.equal(comUnidade(1, "colheres"), "1 colher");
  assert.equal(comUnidade(1, "caixas de leite"), "1 caixa de leite");  // só a primeira palavra muda
  assert.equal(comUnidade(1, "kg"), "1 kg");
  assert.equal(comUnidade(1, "Litros"), "1 Litro");
  assert.equal(comUnidade(1.5, "litros"), "1,5 litros");
});

for (const palavra of ["ônibus", "gás", "lápis", "mês"])
  test(`palavra acentuada terminada em s não é plural: 1 ${palavra} fica como está`, () => {
    assert.equal(comUnidade(1, palavra), `1 ${palavra}`);
  });

test("plurais comuns sem acento continuam no singular com quantidade 1", () => {
  assert.equal(comUnidade(1, "sacos"), "1 saco");
  assert.equal(comUnidade(1, "cestas"), "1 cesta");
  assert.equal(comUnidade(1, "caixas"), "1 caixa");
});
