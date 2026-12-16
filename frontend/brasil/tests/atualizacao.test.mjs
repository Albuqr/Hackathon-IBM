// Quando o painel do Regional se recarrega (frontend/brasil/static/atualizacao.js). Sem DOM e sem timers: o relógio, a
// recarga e o estado da tela entram como argumentos. Rodar: node --test frontend/brasil/tests/atualizacao.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { criarAtualizador, textoAtualizado } from "../static/atualizacao.js";

const MIN = 60_000;
const soltar = () => new Promise((fim) => setImmediate(fim));  // deixa as promessas pendentes andarem

// Tela de mentira. `t.ms` é o relógio; cada recarga fica pendente até o teste responder com `responder(...)`.
function montar(extra = {}) {
  const t = { ms: 0, visivel: true, ocupado: false, pendentes: [], chamadas: 0, quando: [], avisos: [] };
  const atualizador = criarAtualizador({
    recarregar: () => { t.chamadas += 1; t.quando.push(t.ms); return new Promise((resolver) => t.pendentes.push(resolver)); },
    ocupado: () => t.ocupado, visivel: () => t.visivel, agora: () => t.ms, mudou: (estado) => t.avisos.push(estado), ...extra });
  t.responder = async (resultado) => { t.pendentes.shift()(resultado); await soltar(); };
  return { t, atualizador };
}

test("o texto do tempo: agora no primeiro minuto, depois minutos, depois horas", () => {
  assert.equal(textoAtualizado(0), "Atualizado agora");
  assert.equal(textoAtualizado(59_999), "Atualizado agora");
  assert.equal(textoAtualizado(MIN), "Atualizado há 1 min");
  assert.equal(textoAtualizado(59 * MIN), "Atualizado há 59 min");
  assert.equal(textoAtualizado(60 * MIN), "Atualizado há 1 h");
  assert.equal(textoAtualizado(150 * MIN), "Atualizado há 2 h");
});

test("a tela recém-aberta diz que está atualizada agora", () => {
  const { atualizador } = montar();
  assert.deepEqual(atualizador.estado(), { texto: "Atualizado agora", falhou: false, parado: false, carregando: false });
});

test("só recarrega quando passou um minuto desde a última tentativa", async () => {
  const { t, atualizador } = montar();
  t.ms = MIN - 1;
  atualizador.passou();
  assert.equal(t.chamadas, 0);
  t.ms = MIN;
  atualizador.passou();
  assert.equal(t.chamadas, 1);
});

test("o intervalo pode ser outro", () => {
  const { t, atualizador } = montar({ intervalo: 5_000 });
  t.ms = 5_000;
  atualizador.passou();
  assert.equal(t.chamadas, 1);
});

test("depois de recarregar, o próximo minuto conta da tentativa", async () => {
  const { t, atualizador } = montar();
  t.ms = MIN;
  atualizador.passou();
  await t.responder("ok");
  t.ms = 2 * MIN - 1;
  atualizador.passou();
  assert.equal(t.chamadas, 1);
  t.ms = 2 * MIN;
  atualizador.passou();
  assert.equal(t.chamadas, 2);
});

test("com a aba escondida não recarrega, nem ao ser chamado de novo", () => {
  const { t, atualizador } = montar();
  t.visivel = false;
  t.ms = 10 * MIN;
  atualizador.passou();
  atualizador.voltou();
  assert.equal(t.chamadas, 0);
});

test("ao voltar à aba recarrega na hora se já passou um minuto", () => {
  const { t, atualizador } = montar();
  t.ms = 10 * MIN;
  atualizador.voltou();
  assert.equal(t.chamadas, 1);
});

test("ao voltar à aba antes de um minuto, não recarrega", () => {
  const { t, atualizador } = montar();
  t.ms = MIN - 1;
  atualizador.voltou();
  assert.equal(t.chamadas, 0);
});

test("com formulário ou confirmação aberta não recarrega sozinho, nem ao voltar à aba", () => {
  const { t, atualizador } = montar();
  t.ocupado = true;
  t.ms = 5 * MIN;
  atualizador.passou();
  atualizador.voltou();
  assert.equal(t.chamadas, 0);
});

test("a tela ocupada que fica livre recarrega no próximo passou, sem esperar outro minuto", () => {
  const { t, atualizador } = montar();
  t.ocupado = true;
  t.ms = 5 * MIN;
  atualizador.passou();
  t.ocupado = false;
  t.ms = 5 * MIN + 1_000;
  atualizador.passou();
  assert.equal(t.chamadas, 1);
});

test("com uma recarga em curso, nem o relógio nem o botão pedem outra", async () => {
  const { t, atualizador } = montar();
  t.ms = MIN;
  atualizador.passou();
  assert.equal(atualizador.estado().carregando, true);
  t.ms = 3 * MIN;
  atualizador.passou();
  atualizador.voltou();
  atualizador.jaAgora();
  assert.equal(t.chamadas, 1);
  await t.responder("ok");
  assert.equal(atualizador.estado().carregando, false);
});

test("o botão Atualizar com a tela livre recarrega na hora, mesmo antes de um minuto, e diz que recarregou", () => {
  const { t, atualizador } = montar();
  t.ms = 5_000;
  assert.equal(atualizador.jaAgora(), true);
  assert.equal(t.chamadas, 1);
});

test("o botão Atualizar com formulário ou confirmação aberta não recarrega e diz que não recarregou", () => {
  const { t, atualizador } = montar();
  t.ocupado = true;
  t.ms = 5_000;
  assert.equal(atualizador.jaAgora(), false);
  assert.equal(t.chamadas, 0);
});

test("o clique recusado por a tela estar ocupada não reinicia o minuto", () => {
  const { t, atualizador } = montar();
  t.ocupado = true;
  t.ms = 180_000;
  atualizador.jaAgora();
  t.ocupado = false;
  t.ms = 185_000;
  atualizador.passou();
  assert.deepEqual(t.quando, [185_000]);  // só o passou recarregou: a última tentativa foi há mais de um minuto
});

test("depois de atualizar pelo botão, o relógio recomeça a contar", async () => {
  const { t, atualizador } = montar();
  t.ms = 40_000;
  atualizador.jaAgora();
  await t.responder("ok");
  t.ms = 40_000 + MIN - 1;
  atualizador.passou();
  assert.equal(t.chamadas, 1);
});

test("avisa a tela quando a recarga termina, já com o texto novo", async () => {
  const { t, atualizador } = montar();
  t.ms = 2 * MIN;
  atualizador.passou();
  t.ms = 2 * MIN + 5_000;
  await t.responder("ok");
  assert.deepEqual(t.avisos.at(-1), { texto: "Atualizado agora", falhou: false, parado: false, carregando: false });
});

test("falhou: guarda a hora do último sucesso e diz que não deu para atualizar", async () => {
  const { t, atualizador } = montar();
  t.ms = 3 * MIN;
  atualizador.passou();
  await t.responder("falhou");
  const estado = atualizador.estado();
  assert.equal(estado.falhou, true);
  assert.equal(estado.parado, false);
  assert.match(estado.texto, /^Atualizado há 3 min/);
  assert.match(estado.texto, /não deu para atualizar/i);
  assert.deepEqual(t.avisos.at(-1), estado);
});

test("depois de falhar, a próxima tentativa espera o intervalo normal", async () => {
  const { t, atualizador } = montar();
  t.ms = MIN;
  atualizador.passou();
  await t.responder("falhou");
  t.ms = 2 * MIN - 1;
  atualizador.passou();
  assert.equal(t.chamadas, 1);
  t.ms = 2 * MIN;
  atualizador.passou();
  assert.equal(t.chamadas, 2);
});

test("um sucesso depois da falha tira o aviso de falha", async () => {
  const { t, atualizador } = montar();
  t.ms = MIN;
  atualizador.passou();
  await t.responder("falhou");
  atualizador.jaAgora();
  await t.responder("ok");
  assert.deepEqual(atualizador.estado(), { texto: "Atualizado agora", falhou: false, parado: false, carregando: false });
});

test("sair (401 ou 403): para de vez e pede para entrar de novo", async () => {
  const { t, atualizador } = montar();
  t.ms = MIN;
  atualizador.passou();
  await t.responder("sair");
  const estado = atualizador.estado();
  assert.equal(estado.parado, true);
  assert.match(estado.texto, /entrar de novo/i);
  t.ms = 10 * MIN;
  atualizador.passou();
  atualizador.voltou();
  atualizador.jaAgora();
  assert.equal(t.chamadas, 1);
});

test("carregou: dados novos por outro caminho contam como atualização agora e limpam a falha anterior", async () => {
  const { t, atualizador } = montar();
  t.ms = MIN;
  atualizador.passou();
  await t.responder("falhou");
  t.ms = 4 * MIN;
  const antes = t.avisos.length;
  atualizador.carregou();
  const esperado = { texto: "Atualizado agora", falhou: false, parado: false, carregando: false };
  assert.deepEqual(atualizador.estado(), esperado);
  assert.equal(t.avisos.length, antes + 1);
  assert.deepEqual(t.avisos.at(-1), esperado);
});

test("carregou: o tempo do texto conta dali e o minuto recomeça", () => {
  const { t, atualizador } = montar();
  t.ms = 100_000;
  atualizador.carregou();
  t.ms = 100_000 + 2 * MIN;
  assert.equal(atualizador.estado().texto, "Atualizado há 2 min");
  t.ms = 100_000 + MIN - 1;
  atualizador.passou();
  assert.equal(t.chamadas, 0);
  t.ms = 100_000 + MIN;
  atualizador.passou();
  assert.equal(t.chamadas, 1);
});

test("carregou depois de sair não muda nada: o painel continua parado", async () => {
  const { t, atualizador } = montar();
  t.ms = MIN;
  atualizador.passou();
  await t.responder("sair");
  const parado = atualizador.estado();
  const avisos = t.avisos.length;
  t.ms = 3 * MIN;
  atualizador.carregou();
  assert.deepEqual(atualizador.estado(), parado);
  assert.equal(t.avisos.length, avisos);
});

test("adiado: nem sucesso nem falha, o texto e a falha ficam como estavam", async () => {
  const { t, atualizador } = montar();
  t.ms = 3 * MIN;
  atualizador.passou();
  t.ms = 3 * MIN + 30_000;
  await t.responder("adiado");
  assert.deepEqual(atualizador.estado(), { texto: "Atualizado há 3 min", falhou: false, parado: false, carregando: false });
});

test("adiado depois de uma falha não tira o aviso de falha", async () => {
  const { t, atualizador } = montar();
  t.ms = MIN;
  atualizador.passou();
  await t.responder("falhou");
  atualizador.jaAgora();
  await t.responder("adiado");
  assert.equal(atualizador.estado().falhou, true);
});

test("depois de adiar, a próxima tentativa espera o intervalo normal", async () => {
  const { t, atualizador } = montar();
  t.ms = MIN;
  atualizador.passou();
  await t.responder("adiado");
  t.ms = 2 * MIN - 1;
  atualizador.passou();
  assert.equal(t.chamadas, 1);
  t.ms = 2 * MIN;
  atualizador.passou();
  assert.equal(t.chamadas, 2);
});
