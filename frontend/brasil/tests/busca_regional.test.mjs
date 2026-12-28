// Busca de pessoas do Regional (frontend/brasil/static/busca_regional.js). Rodar: node --test frontend/brasil/tests/busca_regional.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { MSG, textoMeta, mensagemDe, listaCheia } from "../static/busca_regional.js";

const achou = (n) => ({ ok: true, status: 200, dados: { resultados: Array.from({ length: n }, () => ({})), limite: 10 } });

test("a linha de meta é abrigo, município e UF", () => {
  assert.equal(textoMeta({ nome: "Ginásio Municipal de Teste", municipio: "Canoas", uf: "RS" }), "Ginásio Municipal de Teste · Canoas · RS");
});

test("as mensagens têm o texto exato", () => {
  assert.equal(mensagemDe(achou(0)), "Ninguém com esse nome nos abrigos que você vê.");
  assert.equal(mensagemDe(achou(2)), null);
  assert.equal(mensagemDe({ ok: false, status: 429, dados: { detail: "x" } }), "Você fez muitas buscas. Tente de novo em até uma hora.");
  assert.equal(mensagemDe({ ok: false, status: 422, dados: { detail: "Digite nome e sobrenome." } }), "Digite nome e sobrenome.");
  assert.equal(mensagemDe({ ok: false, status: 500, dados: null }), "Não foi possível buscar agora. Tente de novo.");
  assert.equal(mensagemDe({ ok: false, status: 0, dados: null }), MSG.falha);
});

test("o aviso de lista cheia só quando vêm 10", () => {
  assert.equal(listaCheia(achou(10).dados), true);
  assert.equal(listaCheia(achou(9).dados), false);
  assert.equal(MSG.cheia, "Mostrando até 10 resultados. Digite o nome completo para afinar.");
});
