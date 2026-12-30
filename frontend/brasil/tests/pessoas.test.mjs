// Data e hora da chegada e da saída, limite da busca, limite de pessoas, falha da chegada e da saída e a etapa Necessidades (frontend/brasil/static/pessoas.js). Rodar: node --test frontend/brasil/tests/pessoas.test.mjs
// Fuso fixo de Brasília (UTC-03:00, sem horário de verão) antes de qualquer data: o teste não depende da máquina.
process.env.TZ = "America/Sao_Paulo";
const { test } = await import("node:test");
const { default: assert } = await import("node:assert/strict");
const {
  FOLGA_FUTURO_MS, valorLocal, atributosDataHora, dataParaEnviar, erroDataHora, LIMITE_PESSOAS, dicaDoLimite, avisoDoLimite,
  aposFalhaDaChegada, SEM_RESPOSTA_DA_CHEGADA, COMO_TENTAR_DE_NOVO, aposFalhaDaSaida, ETAPA_NECESSIDADES, reabrirNecessidades,
  ligarDataHora,
} = await import("../static/pessoas.js");
const { acao, traduzirValidacao } = await import("../static/cliente.js");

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

// ---------- saída no mesmo minuto da entrada (G2-4) ----------
const ENTRADA = "2026-11-18T17:30:45Z"; // 14:30:45 em Brasília
const DEPOIS = new Date("2026-11-18T17:35:00Z"); // 14:35

test("o campo não tem segundos: saída às 14:30 de quem entrou às 14:30:45 vale", () => {
  assert.equal(erroDataHora("2026-11-18T14:30", { agora: DEPOIS, desde: ENTRADA, campo: "saída" }), "");
  assert.equal(erroDataHora("2026-11-18T14:29", { agora: DEPOIS, desde: ENTRADA, campo: "saída" }), "A saída não pode ser antes da entrada.");
});

test("campo da saída sem mexer não acusa antes da entrada: ele não vai para a API", () => {
  // aberto às 14:30 para quem entrou às 14:30:45, e conferido depois de o minuto virar
  const inicial = atributosDataHora(new Date("2026-11-18T17:30:50Z"), ENTRADA).value;
  assert.equal(inicial, "2026-11-18T14:30");
  assert.equal(erroDataHora(inicial, { agora: DEPOIS, desde: ENTRADA, campo: "saída", intocado: true }), "");
  assert.equal(dataParaEnviar(inicial, inicial), null);
  // relógio do aparelho atrasado: o campo intocado mostra 14:28, e a API usa a hora dela
  assert.equal(erroDataHora("2026-11-18T14:28", { agora: DEPOIS, desde: ENTRADA, campo: "saída", intocado: true }), "");
  assert.equal(erroDataHora("2026-11-18T14:28", { agora: DEPOIS, desde: ENTRADA, campo: "saída" }), "A saída não pode ser antes da entrada.");
});

// ---------- aviso do limite da busca (G2-7) ----------
const pessoas = (n, meu) => Array.from({ length: n }, () => ({ meu_abrigo: meu }));

test("busca neste abrigo: o aviso fala só deste abrigo", () => {
  const dados = { escopo: "este_abrigo", limite: 50 };
  assert.equal(avisoDoLimite(dados, pessoas(50, true)), "Mostrando as 50 primeiras pessoas deste abrigo. Digite mais do nome.");
  assert.equal(avisoDoLimite(dados, pessoas(49, true)), "");
});

test("busca em todos os abrigos: o aviso cita o limite dos seus e o dos outros", () => {
  const dados = { escopo: "todos", limite: 50, limite_outros: 10 };
  const texto = "Mostrando até 50 dos seus abrigos e 10 de outros. Digite mais do nome.";
  assert.equal(avisoDoLimite(dados, pessoas(50, true)), texto);
  assert.equal(avisoDoLimite(dados, [...pessoas(3, true), ...pessoas(10, false)]), texto);
  assert.equal(avisoDoLimite(dados, [...pessoas(3, true), ...pessoas(9, false)]), "");
});

// ---------- limite de 50 pessoas por chegada (G2-8) ----------
test("até 50 pessoas por chegada; na 50ª, a dica é a mesma do 422 da API", () => {
  assert.equal(LIMITE_PESSOAS, 50);
  assert.equal(dicaDoLimite(49), "");
  assert.equal(dicaDoLimite(50), "Registre até 50 pessoas por chegada.");
  const daApi = traduzirValidacao([{ type: "too_long", loc: ["body", "pessoas"], ctx: { max_length: 50 } }]);
  assert.equal(dicaDoLimite(50), daApi);
});

// ---------- chegada que falhou (parte segura do G2-3) ----------
// r vem do acao() de verdade (cliente.js), com fetch falso.
async function chegadaCom(fetchFalso) {
  const original = globalThis.fetch;
  globalThis.fetch = fetchFalso;
  try { return await acao("registrar_chegada", { p: { abrigo_id: 4 }, corpo: { pessoas: [] } }); } finally { globalThis.fetch = original; }
}
const resposta = (status, corpo) => async () => new Response(typeof corpo === "string" ? corpo : JSON.stringify(corpo),
  { status, headers: { "Content-Type": typeof corpo === "string" ? "text/html" : "application/json" } });

test("sem resposta ou com erro do servidor, a chegada pode ter entrado: conferir na lista, sem repetir", async () => {
  const casos = [
    async () => { throw new TypeError("Failed to fetch"); },
    resposta(500, { detail: "Erro interno" }), resposta(502, "<html>Bad Gateway</html>"),
    resposta(503, { detail: "Serviço indisponível no momento. Tente de novo." }), resposta(504, "<html>Gateway Timeout</html>"),
  ];
  for (const f of casos) {
    const r = await chegadaCom(f);
    assert.equal(r.ok, false);
    assert.deepEqual(aposFalhaDaChegada(r), { conferir: true, texto: SEM_RESPOSTA_DA_CHEGADA });
  }
  assert.equal(SEM_RESPOSTA_DA_CHEGADA, "Não recebemos resposta. Confira na lista se a chegada já entrou antes de tentar de novo.");
});

test("recusa da API (409, 422): nada entrou; o erro dela aparece e o Confirmar volta", async () => {
  const inativo = await chegadaCom(resposta(409, { detail: "Este abrigo está inativo." }));
  assert.deepEqual(aposFalhaDaChegada(inativo), { conferir: false, texto: "Este abrigo está inativo." });
  const grande = await chegadaCom(resposta(422, { detail: [{ type: "too_long", loc: ["body", "pessoas"], ctx: { max_length: 50 } }] }));
  assert.deepEqual(aposFalhaDaChegada(grande), { conferir: false, texto: "Registre até 50 pessoas por chegada." });
});

test("a tela diz como tentar de novo depois do conferir, sem mudar o aviso", () => {
  assert.equal(COMO_TENTAR_DE_NOVO, "Se não entrou, toque em “Editar” numa etapa acima.");
});

// ---------- saída que falhou (G2-2) ----------
async function saidaCom(fetchFalso) {
  const original = globalThis.fetch;
  globalThis.fetch = fetchFalso;
  try { return await acao("registrar_saida", { p: { pessoa_id: 7 }, corpo: {} }); } finally { globalThis.fetch = original; }
}

test("saída já registrada (409): a lista recarrega e o aviso fica junto dela", async () => {
  const r = await saidaCom(resposta(409, { detail: "A saída desta pessoa já foi registrada." }));
  assert.deepEqual(aposFalhaDaSaida(r), { recarregar: true, texto: "A saída desta pessoa já foi registrada." });
});

test("outros erros da saída ficam na linha da pessoa, sem recarregar a lista", async () => {
  for (const f of [async () => { throw new TypeError("Failed to fetch"); }, resposta(502, "<html>Bad Gateway</html>"),
    resposta(422, { detail: [{ type: "missing", loc: ["body", "saida_em"] }] })]) {
    const r = await saidaCom(f);
    const depois = aposFalhaDaSaida(r);
    assert.equal(depois.recarregar, false);
    assert.equal(depois.texto, r.erro);
    assert.ok(depois.texto);
  }
});

// ---------- Necessidades volta a pendente quando a lista de quem chegou muda (G2-5) ----------
const checklistFalso = (feitas) => ({ feitas: new Set(feitas), desenhos: 0, render() { this.desenhos += 1; } });

test("com Necessidades feita, mudar a lista a reabre e redesenha o checklist", () => {
  const ck = checklistFalso([0, ETAPA_NECESSIDADES]);
  assert.equal(reabrirNecessidades(ck), true);
  assert.deepEqual([...ck.feitas], [0]);
  assert.equal(ck.desenhos, 1);
});

test("com Necessidades ainda pendente (ou sem checklist), nada muda: a tela redesenha só os campos", () => {
  const ck = checklistFalso([]);
  assert.equal(reabrirNecessidades(ck), false);
  assert.equal(ck.desenhos, 0);
  assert.equal(reabrirNecessidades(null), false);
});

// ---------- o campo de data e hora ligado ao input (G2-4) ----------
// input de mentira: o que ligarDataHora usa (value, max e o evento focus)
const inputFalso = (attrs) => ({ ...attrs, ouvintes: {}, addEventListener(tipo, f) { this.ouvintes[tipo] = f; } });
const relogio = (iso) => { const r = { d: new Date(iso) }; return { r, agora: () => r.d }; };

test("campo da saída sem mexer não acusa antes da entrada, nem com o relógio do aparelho atrasado", () => {
  const { agora } = relogio("2026-11-18T17:28:10Z");  // o aparelho marca 14:28; a entrada foi 14:30:45
  const input = inputFalso(atributosDataHora(agora(), ENTRADA));
  const campo = ligarDataHora(input, { campo: "saída", desde: ENTRADA, agora });
  assert.equal(campo.erro(), "");
  assert.equal(campo.valor(), null);  // a API usa a hora dela
  input.value = "2026-11-18T14:29";  // mexido: a regra vale
  assert.equal(campo.erro(), "A saída não pode ser antes da entrada.");
  input.value = "2026-11-18T14:30";
  assert.equal(campo.erro(), "");
  assert.equal(campo.valor(), "2026-11-18T17:30:00.000Z");
});

test("focar o campo depois de o minuto virar traz o agora de novo (value, se intocado, e max)", () => {
  const { r, agora } = relogio("2026-11-18T17:30:50Z");  // 14:30
  const input = inputFalso(atributosDataHora(agora(), ENTRADA));
  const campo = ligarDataHora(input, { campo: "saída", desde: ENTRADA, agora });
  r.d = new Date("2026-11-18T17:35:00Z");  // 14:35
  input.ouvintes.focus();
  assert.equal(input.value, "2026-11-18T14:35");
  assert.equal(input.max, "2026-11-18T14:35");
  assert.equal(campo.valor(), null);  // continua intocado
  // mexido, o value fica; só o max anda
  input.value = "2026-11-18T14:31";
  r.d = new Date("2026-11-18T17:40:00Z");  // 14:40
  input.ouvintes.focus();
  assert.equal(input.value, "2026-11-18T14:31");
  assert.equal(input.max, "2026-11-18T14:40");
  assert.equal(campo.valor(), "2026-11-18T17:31:00.000Z");
});
