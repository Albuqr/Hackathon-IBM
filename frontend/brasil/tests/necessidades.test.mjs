// Necessidades do Regional (frontend/brasil/static/necessidades.js). Rodar: node --test frontend/brasil/tests/necessidades.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { textoOrigens, textoEspera, quantoResta, problemaDosEnvios, corpoDosEnvios, textoConfirmarEnvios } from "../static/necessidades.js";

const agua = (extra = {}) => ({ item_nome: "Água", abrigo_nome: "Escola A", unidade: "litros", quantidade: 1200, tipo_item: "estoque",
  em_aberto: 300, origens: [{ tipo: "abrigo", id: 2, nome: "Abrigo B", quantidade: 500, cede: 500, km: 4 },
    { tipo: "centro", id: 3, nome: "Centro C", quantidade: 400, cede: 400, km: 9.2 }], ...extra });
const linha = (quantidade, extra = {}) => ({ fonte: { tipo: "abrigo", abrigo_id: 2 }, nome: "Abrigo B", limite: 500, quantidade, ...extra });
const doador = (quantidade, nome) => linha(quantidade, { fonte: { tipo: "doador" }, nome, limite: 1200 });

test("origens com quantidade, distância e o que falta", () => {
  assert.equal(textoOrigens(agua()), "Abrigo B 500 litros (4\u00a0km) + Centro C 400 litros (9,2\u00a0km), faltam 300 litros");
  assert.equal(textoOrigens(agua({ em_aberto: 0 })), "Abrigo B 500 litros (4\u00a0km) + Centro C 400 litros (9,2\u00a0km)");
  assert.match(textoOrigens(agua({ em_aberto: 1 })), /, falta 1 litro$/);
  assert.equal(textoOrigens(agua({ origens: [], em_aberto: 1200 })), "Nenhuma origem com sobra");
  assert.equal(textoOrigens(agua({ origens: [], tipo_item: "so_pedido" })), "Só doador ou órgão");
});

test("espera em minutos, horas e dias", () => {
  const agora = Date.parse("2026-12-30T12:00:00Z");
  assert.equal(textoEspera("2026-12-30T11:35:00Z", agora), "25 min");
  assert.equal(textoEspera("2026-12-30T09:00:00Z", agora), "3 h");
  assert.equal(textoEspera("2026-12-28T11:00:00Z", agora), "2 dias");
  assert.equal(textoEspera("2026-12-30 09:00:00", agora), "3 h");  // o banco grava em UTC, sem dizer o fuso
  assert.equal(textoEspera("2026-12-30T12:01:00Z", agora), "0 min");  // relógio do navegador atrasado
});

test("o que resta não sofre com a conta de ponto flutuante", () => {
  assert.ok(quantoResta(agua({ quantidade: 0.3 }), [linha(0.1), linha(0.2)]) === 0);
  assert.equal(quantoResta(agua(), [linha(500), doador(0, "")]), 700);
});

test("manda o que tem quantidade; a linha com zero não vai nem é cobrada", () => {
  const linhas = [linha(500), linha(0), doador(100, " Defesa Civil "), doador(0, "")];
  assert.equal(problemaDosEnvios(agua(), linhas), null);
  assert.deepEqual(corpoDosEnvios(linhas), { envios: [{ quantidade: 500, fonte: { tipo: "abrigo", abrigo_id: 2 } },
    { quantidade: 100, fonte: { tipo: "doador", nome: "Defesa Civil" } }] });
  assert.equal(textoConfirmarEnvios(agua(), linhas),
    "Mandar Água para Escola A: 500 litros de Abrigo B + 100 litros de Defesa Civil? Continua aberto: 600 litros.");
});

test("o que impede o envio, e em qual linha", () => {
  const demais = linha(501), semNome = doador(10, "  "), negativa = linha(-1);
  assert.deepEqual(problemaDosEnvios(agua(), [demais]), { linha: demais, campo: "quantidade", texto: "O máximo é 500 litros." });
  assert.equal(problemaDosEnvios(agua(), [semNome]).campo, "nome");
  assert.equal(problemaDosEnvios(agua(), [negativa]).linha, negativa);
  assert.equal(problemaDosEnvios(agua(), []).linha, null);
  assert.equal(problemaDosEnvios(agua(), [linha(500), doador(800, "X")]).texto, "A soma passa do pedido em 100 litros.");
});
