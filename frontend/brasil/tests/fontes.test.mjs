// Regras puras da tela de fontes (frontend/brasil/static/fontes.js). Rodar: node --test frontend/brasil/tests/fontes.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { situacao, resumo, ordenar, nomeDaFonte, textoTeste } from "../static/fontes.js";

const f = (fonte, ok, estado = "ativa", nome = null) => ({ fonte, ok, estado, nome });

test("situação: pausada vale mais que o erro antigo; sem coleta não é falha", () => {
  assert.equal(situacao(f("inpe", false, "pausada")).texto, "Pausada");
  assert.equal(situacao(f("inpe", null)).texto, "Ainda não coletada");
  assert.equal(situacao(f("inpe", false)).tipo, "urgente");
  assert.equal(situacao(f("inpe", true)).tipo, "ok");
});

test("resumo conta só as ativas, e a ordem põe a falha primeiro e a pausada no fim", () => {
  const fontes = [f("usgs", true), f("inpe", true), f("gdelt", false, "pausada"), f("reliefweb", false), f("rss-1", null, "ativa", "Jornal")];
  assert.equal(resumo(fontes), "2 de 4 fontes ativas funcionando · 1 falhou · 1 pausada");
  assert.deepEqual(ordenar(fontes).map(nomeDaFonte), ["ReliefWeb", "Jornal", "INPE", "USGS", "GDELT"]);
});

test("resultado do teste em português", () => {
  assert.equal(textoTeste({ ok: true, eventos: 1, segundos: 1.5 }), "Respondeu em 1,5 s, com 1 evento.");
  assert.equal(textoTeste({ ok: false, motivo: "O site recusou o acesso." }), "Falhou: O site recusou o acesso.");
});
