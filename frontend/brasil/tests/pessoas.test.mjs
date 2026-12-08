// Data e hora da chegada e da saída (frontend/brasil/static/pessoas.js). Rodar: node --test frontend/brasil/tests/pessoas.test.mjs
// Fuso fixo de Brasília (UTC-03:00, sem horário de verão) antes de qualquer data: o teste não depende da máquina.
process.env.TZ = "America/Sao_Paulo";
const { test } = await import("node:test");
const { default: assert } = await import("node:assert/strict");
const { FOLGA_FUTURO_MS, valorLocal, atributosDataHora, dataParaEnviar, erroDataHora } = await import("../static/pessoas.js");

const AGORA = new Date("2026-11-18T13:07:42Z"); // 10:07 em Brasília

test("o campo começa em agora, na hora local, e não passa de agora (max)", () => {
  assert.equal(valorLocal(AGORA), "2026-11-18T10:07");
  assert.deepEqual(atributosDataHora(AGORA),
    { type: "datetime-local", value: "2026-11-18T10:07", max: "2026-11-18T10:07", min: null, required: true });
});

test("na saída, o campo não começa antes da entrada (min)", () => {
  assert.equal(atributosDataHora(AGORA, "2026-11-17T21:30:00+00:00").min, "2026-11-17T18:30");
});

test("campo intocado não manda data: a API grava a hora do registro, como antes", () => {
  assert.equal(dataParaEnviar("2026-11-18T10:07", "2026-11-18T10:07"), null);
});

test("hora mudada vai em UTC: o servidor não adivinha o fuso de quem digitou", () => {
  assert.equal(dataParaEnviar("2026-11-18T08:30", "2026-11-18T10:07"), "2026-11-18T11:30:00.000Z");
  assert.equal(dataParaEnviar("2026-11-17T23:15", "2026-11-18T10:07"), "2026-11-18T02:15:00.000Z"); // vira o dia em UTC
});

test("hora passada vale; futura só até a folga de 10 minutos", () => {
  assert.equal(FOLGA_FUTURO_MS, 10 * 60 * 1000);
  assert.equal(erroDataHora("2026-11-18T08:30", { agora: AGORA, campo: "chegada" }), "");
  assert.equal(erroDataHora("2026-11-18T10:17", { agora: AGORA, campo: "chegada" }), "");
  assert.equal(erroDataHora("2026-11-18T10:18", { agora: AGORA, campo: "chegada" }), "A chegada não pode estar no futuro.");
  assert.equal(erroDataHora("2026-11-19T10:00", { agora: AGORA, campo: "saída" }), "A saída não pode estar no futuro.");
});

test("campo vazio pede a data; saída antes da entrada é recusada", () => {
  assert.equal(erroDataHora("", { agora: AGORA, campo: "chegada" }), "Informe a data e a hora.");
  const desde = "2026-11-18T12:00:00+00:00"; // 09:00 em Brasília
  assert.equal(erroDataHora("2026-11-18T08:59", { agora: AGORA, desde, campo: "saída" }), "A saída não pode ser antes da entrada.");
  assert.equal(erroDataHora("2026-11-18T09:00", { agora: AGORA, desde, campo: "saída" }), "");
});
