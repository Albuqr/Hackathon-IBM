// Seam: regra do passo "Abrigos de proteção" da rotina do admin, sem navegador
// (node --test frontend/brasil/tests/sensiveis.test.mjs).
import { test } from "node:test";
import assert from "node:assert/strict";
import { pedeAtencao, semRegionalPedeOlhar } from "../static/sensiveis.js";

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

const SEM = (...status) => ({ abrigo: { id: 9, nome: "Casa Fictícia", municipio: "Eldorado do Sul", uf: "RS", ativo: true },
  necessidades: status.map((s) => ({ nome: "Roupas", status: s, quantidade: 30, unidade: "peças" })) });

test("abrigo sem Regional com Urgente ou Precisa pede olhar do admin", () => {
  assert.equal(semRegionalPedeOlhar({ pendentes: [], aprovados: [], sem_regional: [SEM("urgente")] }), true);
  assert.equal(semRegionalPedeOlhar({ pendentes: [], aprovados: [], sem_regional: [SEM("precisa")] }), true);
});

test("sem o campo, com lista vazia ou só Sobrando e OK, não pede olhar", () => {
  assert.equal(semRegionalPedeOlhar({ pendentes: [], aprovados: [] }), false);
  assert.equal(semRegionalPedeOlhar({ pendentes: [], aprovados: [], sem_regional: [] }), false);
  assert.equal(semRegionalPedeOlhar({ pendentes: [], aprovados: [], sem_regional: [SEM("sobrando", "ok"), SEM()] }), false);
});

test("abrigo sem Regional não trava a rotina (pedeAtencao continua falso)", () => {
  assert.equal(pedeAtencao({ pendentes: [], aprovados: [], sem_regional: [SEM("urgente")] }), false);
});
