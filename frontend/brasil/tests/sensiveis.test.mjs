// Seam: regra do passo "Abrigos de proteção" da rotina do admin, sem navegador
// (node --test frontend/brasil/tests/sensiveis.test.mjs).
import { test } from "node:test";
import assert from "node:assert/strict";
import { pedeAtencao } from "../static/sensiveis.js";

const PAR = { regional: { id: 21 }, abrigo: { id: 7 } };

test("lista vazia não pede atenção", () => {
  assert.equal(pedeAtencao({ pendentes: [], aprovados: [] }), false);
});

test("um par pendente pede atenção", () => {
  assert.equal(pedeAtencao({ pendentes: [PAR], aprovados: [] }), true);
});

test("par aprovado sem mudança de endereço não pede atenção", () => {
  assert.equal(pedeAtencao({ pendentes: [], aprovados: [{ ...PAR, endereco_alterado_em: null }] }), false);
});

test("par aprovado com mudança de endereço ainda não conferida pede atenção", () => {
  const em = "2026-12-15T10:00:00+00:00";
  assert.equal(pedeAtencao({ pendentes: [], aprovados: [{ ...PAR, endereco_alterado_em: em }] }), true);
});
