// Testes de frontend/brasil/static/cliente.js: funções puras (comUnidade, mensagens de erro, datas, números), a caixa de
// confirmação, o erro perto do botão, o shell (Sair que limpa, sessão que terminou) e o chat, num DOM de mentira, e a
// troca de tema (aplicarTema). Rodar: node --test frontend/brasil/tests/cliente.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  comUnidade, comConfirmacao, aplicarTema, COR_DA_BARRA, mensagemDeErro, traduzirValidacao, acao, instante, data, lerNumero,
  erroPerto, executar, avisar, protegerSaida, iniciarShell, marcarConvites, convitePendente, montarChat, el,
} from "../static/cliente.js";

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

// ---------- DOM de mentira (só o que cliente.js usa) ----------
// Seletor simples: tag, .classe e um [atributo], [atributo=valor] ou [atributo$=valor] (aspas opcionais).
function casa(no, seletor) {
  const m = seletor.match(/^([a-z]*)((?:\.[\w-]+)*)(?:\[([\w-]+)(?:(\$?=)"?([^"\]]*)"?)?\])?$/);
  if (!m) throw new Error(`seletor que o DOM de mentira não entende: ${seletor}`);
  const [, tag, classes, attr, op, valor] = m;
  if (tag && no.tag !== tag) return false;
  const tem = (no.getAttribute("class") ?? "").split(/\s+/);
  if (classes && !classes.split(".").slice(1).every((c) => tem.includes(c))) return false;
  if (attr) {
    const v = no.getAttribute(attr);
    if (v === null) return false;
    if (op === "=" && v !== valor) return false;
    if (op === "$=" && !v.endsWith(valor)) return false;
  }
  return true;
}
class No {
  constructor(tag) { this.tag = tag; this.attrs = new Map(); this.filhos = []; this.pai = null; this.ouvintes = {}; this.texto = ""; }
  setAttribute(k, v) { this.attrs.set(k, String(v)); }
  getAttribute(k) { return this.attrs.has(k) ? this.attrs.get(k) : null; }
  removeAttribute(k) { this.attrs.delete(k); }
  get className() { return this.getAttribute("class") ?? ""; }
  set className(v) { this.setAttribute("class", v); }
  get hidden() { return this.attrs.has("hidden"); }
  set hidden(v) { if (v) this.attrs.set("hidden", ""); else this.attrs.delete("hidden"); }
  get disabled() { return this.attrs.has("disabled"); }
  set disabled(v) { if (v) this.attrs.set("disabled", ""); else this.attrs.delete("disabled"); }
  get textContent() { return this.texto + this.filhos.map((f) => f.textContent).join(""); }
  set textContent(v) { this.filhos = []; this.texto = String(v); }
  append(...novos) { for (const n of novos) { const no = typeof n === "string" ? texto(n) : n; no.remove?.(); no.pai = this; this.filhos.push(no); } }
  prepend(...novos) { for (const n of novos.reverse()) { const no = typeof n === "string" ? texto(n) : n; no.remove?.(); no.pai = this; this.filhos.unshift(no); } }
  replaceChildren(...novos) { for (const f of this.filhos) f.pai = null; this.filhos = []; this.texto = ""; this.append(...novos); }
  after(n) {
    if (!this.pai) return;  // como o navegador: sem pai, nada acontece
    n.remove?.();
    n.pai = this.pai;
    this.pai.filhos.splice(this.pai.filhos.indexOf(this) + 1, 0, n);
  }
  get nextElementSibling() { return this.pai ? this.pai.filhos[this.pai.filhos.indexOf(this) + 1] ?? null : null; }
  remove() { if (this.pai) this.pai.filhos = this.pai.filhos.filter((f) => f !== this); this.pai = null; }
  addEventListener(tipo, f) { (this.ouvintes[tipo] ??= []).push(f); }
  get escondido() { for (let n = this; n; n = n.pai) if (n.hidden) return true; return false; }
  // Como o navegador: não foca o que está desligado nem o que está escondido (ele ou algum pai).
  focus() { if (!this.disabled && !this.escondido) document.activeElement = this; }
  scrollIntoView(opcoes) { this.rolagens = [...(this.rolagens ?? []), opcoes]; }
  closest(seletor) { for (let n = this; n; n = n.pai) if (n.tag !== "#texto" && casa(n, seletor)) return n; return null; }
  querySelectorAll(seletor) {
    const achados = [];
    const andar = (n) => { for (const f of n.filhos) { if (f.tag !== "#texto" && casa(f, seletor)) achados.push(f); andar(f); } };
    andar(this);
    return achados;
  }
  querySelector(seletor) { return this.querySelectorAll(seletor)[0] ?? null; }
  achar(pred) { for (const f of this.filhos) { if (pred(f)) return f; const d = f.achar(pred); if (d) return d; } return null; }
}
const texto = (t) => { const n = new No("#texto"); n.texto = t; return n; };
// Como o navegador: o evento sobe até a raiz, e um botão desligado não recebe clique.
function disparar(alvo, tipo, extra = {}) {
  const e = { type: tipo, target: alvo, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...extra };
  if (tipo === "click" && alvo.disabled) return e;
  for (let n = alvo; n; n = n.pai) for (const f of n.ouvintes[tipo] ?? []) f(e);
  return e;
}
const esc = (alvo) => disparar(alvo, "keydown", { key: "Escape" });
const botaoDe = (caixa, rotulo) => caixa.achar((n) => n.tag === "button" && n.textContent === rotulo);
const aberta = (caixa) => !caixa.hidden;

async function comDomFalso(corpo) {
  const original = globalThis.document;
  globalThis.document = { createElement: (tag) => new No(tag), activeElement: null };
  try { await corpo(); } finally { globalThis.document = original; }
}
const classes = { abrir: "abrir", confirmar: "sim", cancelar: "nao" };
const montar = (extra = {}) => {
  const chamadas = { fechou: 0, abriu: 0 };
  const c = comConfirmacao({ rotulo: "Mandar", aviso: "Mandar 2 unidades?", confirmar: "Confirmar envio", classes,
    aoAbrir: () => { chamadas.abriu++; }, aoFechar: () => { chamadas.fechou++; }, fazer: async () => null, ...extra });
  return { ...c, chamadas, sim: botaoDe(c.caixa, "Confirmar envio"), nao: botaoDe(c.caixa, "Cancelar") };
};
const pendente = () => { let liberar; const promessa = new Promise((r) => { liberar = r; }); return { fazer: () => promessa, liberar }; };
const aguardar = () => new Promise((r) => setImmediate(r));

test("com o envio em andamento, o Cancelar da caixa fica desligado e o clique nele não fecha a caixa", () => comDomFalso(async () => {
  const p = pendente();
  const { botao, caixa, sim, nao, chamadas } = montar({ fazer: p.fazer });
  disparar(botao, "click");
  disparar(sim, "click");
  try {
    assert.equal(nao.disabled, true, "Cancelar desligado enquanto fazer não responde");
    disparar(nao, "click");
    assert.equal(aberta(caixa), true, "a caixa continua aberta");
    assert.equal(chamadas.fechou, 0, "aoFechar não roda");
  } finally { p.liberar(null); await aguardar(); }
}));

test("com o envio em andamento, Esc na caixa não a fecha e o evento é cancelado para o formulário em volta não fechar", () => comDomFalso(async () => {
  const p = pendente();
  const { botao, caixa, sim, chamadas } = montar({ fazer: p.fazer });
  disparar(botao, "click");
  disparar(sim, "click");
  try {
    const e = esc(caixa);
    assert.equal(aberta(caixa), true, "a caixa continua aberta");
    assert.equal(chamadas.fechou, 0, "aoFechar não roda");
    assert.equal(e.defaultPrevented, true, "preventDefault, para o Esc do formulário não fechar o formulário");
  } finally { p.liberar(null); await aguardar(); }
}));

test("com o envio em andamento, o Confirmar fica desligado com o texto de andamento e um segundo clique não manda de novo", () => comDomFalso(async () => {
  const p = pendente();
  let envios = 0;
  const { botao, sim } = montar({ fazer: () => { envios++; return p.fazer(); }, fazendo: "Mandando…",
    nomes: { confirmar: "Confirmar envio de 2 unidades" } });
  assert.equal(sim.getAttribute("aria-label"), "Confirmar envio de 2 unidades");
  disparar(botao, "click");
  disparar(sim, "click");
  try {
    assert.equal(sim.disabled, true, "Confirmar desligado enquanto fazer não responde");
    assert.equal(sim.textContent, "Mandando…");
    assert.equal(sim.getAttribute("aria-label"), null, "sem o nome antigo, para o leitor de tela ler o texto de andamento");
    disparar(sim, "click");
    assert.equal(envios, 1, "o segundo clique não chama fazer");
  } finally { p.liberar(null); await aguardar(); }
  assert.equal(sim.disabled, false);
  assert.equal(sim.textContent, "Confirmar envio");
  assert.equal(sim.getAttribute("aria-label"), "Confirmar envio de 2 unidades");
}));

test("depois do erro do envio, a mensagem fica na caixa aberta, o Confirmar volta como era e com o foco, o Cancelar volta e fecha a caixa", () => comDomFalso(async () => {
  const { botao, caixa, sim, nao, chamadas } = montar({ fazer: async () => "A quantidade passa do que falta.",
    fazendo: "Mandando…", nomes: { confirmar: "Confirmar envio de 2 unidades" } });
  disparar(botao, "click");
  disparar(sim, "click"); await aguardar();
  assert.equal(caixa.querySelector("[role=alert]").textContent, "A quantidade passa do que falta.");
  assert.equal(aberta(caixa), true);
  assert.equal(sim.disabled, false, "Confirmar ligado de novo, para tentar outra vez");
  assert.equal(sim.textContent, "Confirmar envio", "o texto de antes do andamento");
  assert.equal(sim.getAttribute("aria-label"), "Confirmar envio de 2 unidades", "o nome de antes do andamento");
  assert.equal(document.activeElement, sim, "o foco vai ao Confirmar, ao lado da mensagem");
  assert.equal(nao.disabled, false, "Cancelar ligado de novo");
  disparar(nao, "click");
  assert.equal(aberta(caixa), false);
  assert.equal(chamadas.fechou, 1);
  assert.equal(botao.hidden, false);
  assert.equal(document.activeElement, botao, "o foco volta ao botão que abriu");
}));

test("tentar de novo depois do erro chama fazer outra vez e apaga a mensagem antiga enquanto espera", () => comDomFalso(async () => {
  const p = pendente();
  const respostas = [async () => "A quantidade passa do que falta.", p.fazer];
  let envios = 0;
  const { botao, caixa, sim } = montar({ fazer: () => respostas[envios++]() });
  disparar(botao, "click");
  disparar(sim, "click"); await aguardar();
  assert.equal(caixa.querySelector("[role=alert]").textContent, "A quantidade passa do que falta.");
  disparar(sim, "click");
  try {
    assert.equal(envios, 2, "o segundo clique chama fazer de novo");
    assert.equal(caixa.querySelector("[role=alert]"), null, "a mensagem antiga some ao tentar de novo");
  } finally { p.liberar("Serviço indisponível no momento. Tente de novo."); await aguardar(); }
  assert.equal(caixa.querySelector("[role=alert]").textContent, "Serviço indisponível no momento. Tente de novo.");
}));

test("reabrir a caixa depois de um erro a mostra sem a mensagem antiga", () => comDomFalso(async () => {
  const { botao, caixa, sim, nao } = montar({ fazer: async () => "A quantidade passa do que falta." });
  disparar(botao, "click");
  disparar(sim, "click"); await aguardar();
  disparar(nao, "click");
  disparar(botao, "click");
  assert.equal(aberta(caixa), true);
  assert.equal(caixa.querySelector("[role=alert]"), null);
}));

test("depois do erro do envio, Esc na caixa a fecha e chama aoFechar", () => comDomFalso(async () => {
  const { botao, caixa, sim, chamadas } = montar({ fazer: async () => "Serviço indisponível no momento. Tente de novo." });
  disparar(botao, "click");
  disparar(sim, "click"); await aguardar();
  const e = esc(caixa);
  assert.equal(aberta(caixa), false);
  assert.equal(chamadas.fechou, 1);
  assert.equal(e.defaultPrevented, true);
  assert.equal(document.activeElement, botao);
}));

test("abrir a caixa escreve o aviso (texto), põe o foco no Cancelar e o Cancelar fecha e devolve o foco ao botão", () => comDomFalso(async () => {
  const { botao, caixa, sim, nao, chamadas } = montar();
  assert.equal(aberta(caixa), false);
  disparar(botao, "click");
  const aviso = caixa.achar((n) => n.tag === "p");
  assert.equal(aviso.textContent, "Mandar 2 unidades?");
  assert.notEqual(aviso.getAttribute("id"), null, "o aviso tem id");
  assert.notEqual(aviso.getAttribute("id"), "", "o id do aviso não é vazio");
  assert.equal(sim.getAttribute("aria-describedby"), aviso.getAttribute("id"), "Confirmar é descrito pelo aviso");
  assert.equal(nao.getAttribute("aria-describedby"), aviso.getAttribute("id"), "o foco cai no Cancelar: ele também é descrito pelo aviso");
  assert.equal(aberta(caixa), true);
  assert.equal(botao.hidden, true);
  assert.equal(document.activeElement, nao);
  disparar(nao, "click");
  assert.equal(aberta(caixa), false);
  assert.equal(chamadas.fechou, 1);
  assert.equal(botao.hidden, false);
  assert.equal(document.activeElement, botao);
}));

test("aviso dado como função é escrito ao abrir, depois de aoAbrir", () => comDomFalso(async () => {
  let quantidade = "?";
  const ordem = [];
  const { botao, caixa } = montar({
    aoAbrir: () => { ordem.push("aoAbrir"); quantidade = "3"; },
    aviso: () => { ordem.push("aviso"); return `Mandar ${quantidade} unidades?`; } });
  assert.deepEqual(ordem, [], "nada roda antes de abrir");
  disparar(botao, "click");
  assert.deepEqual(ordem, ["aoAbrir", "aviso"]);
  assert.equal(caixa.achar((n) => n.tag === "p").textContent, "Mandar 3 unidades?");
}));

test("o botão que abre a caixa é do tipo button, ou submit quando pedido; Confirmar e Cancelar são sempre button", () => comDomFalso(async () => {
  const padrao = montar();
  assert.equal(padrao.botao.getAttribute("type"), "button");
  const doFormulario = montar({ tipo: "submit" });
  assert.equal(doFormulario.botao.getAttribute("type"), "submit");
  assert.equal(doFormulario.sim.getAttribute("type"), "button");
  assert.equal(doFormulario.nao.getAttribute("type"), "button");
}));

// Troca de tema num documento de mentira: o atributo do <html>, a cor da barra do sistema (theme-color do app
// instalável) e o aviso br:tema para quem redesenha (mapas).
function documentoDoTema(comMeta = true) {
  const meta = { content: COR_DA_BARRA.light };
  const avisos = [];
  const doc = {
    documentElement: { dataset: { theme: "light" } },
    querySelector: (seletor) => (comMeta && seletor === 'meta[name="theme-color"]' ? meta : null),
    dispatchEvent: (evento) => avisos.push(evento.detail),
  };
  return { doc, meta, avisos };
}

test("trocar o tema troca a cor da barra do sistema e avisa quem redesenha", () => {
  const original = globalThis.document;
  const { doc, meta, avisos } = documentoDoTema();
  globalThis.document = doc;
  try {
    aplicarTema("dark");
    assert.equal(doc.documentElement.dataset.theme, "dark");
    assert.equal(meta.content, COR_DA_BARRA.dark);
    aplicarTema("light");
    assert.equal(meta.content, COR_DA_BARRA.light);
    assert.deepEqual(avisos, ["dark", "light"]);
  } finally {
    globalThis.document = original;
  }
});

test("página sem a meta theme-color troca o tema do mesmo jeito", () => {
  const original = globalThis.document;
  const { doc, avisos } = documentoDoTema(false);
  globalThis.document = doc;
  try {
    aplicarTema("dark");
    assert.equal(doc.documentElement.dataset.theme, "dark");
    assert.deepEqual(avisos, ["dark"]);
  } finally {
    globalThis.document = original;
  }
});

// ---------- mensagens de erro (PWA-10, R7-10, R4-15, P1-8, R7-5, P1-10) ----------
test("status 0: sem rede diz para conferir a internet; com rede, que a resposta se perdeu e é preciso conferir", () => {
  assert.equal(mensagemDeErro(0, null, { online: false }), "Sem conexão. Confira a internet do aparelho e tente de novo.");
  assert.equal(mensagemDeErro(0, null, { online: true }), "Não recebemos resposta. Confira antes de repetir.");
});

test("401 diz que a sessão terminou, mesmo com o detail antigo; 5xx sem corpo é o serviço; detail em texto vem como está", () => {
  assert.equal(mensagemDeErro(401, { detail: "Entre para continuar" }), "Sua sessão terminou. Entre de novo.");
  assert.equal(mensagemDeErro(502, null), "Serviço indisponível no momento. Tente de novo.");
  assert.equal(mensagemDeErro(503, { detail: "Serviço indisponível no momento. Tente de novo." }), "Serviço indisponível no momento. Tente de novo.");
  assert.equal(mensagemDeErro(409, { detail: "O pedido mudou." }), "O pedido mudou.");
  assert.equal(mensagemDeErro(403, null), "Seu perfil não pode fazer isto.");
});

test("422 do pydantic vira português, campo por campo, sem o texto em inglês", () => {
  const casos = [
    [[{ type: "less_than_equal", loc: ["body", "quantidade"], msg: "Input should be less than or equal to 1000000000", ctx: { le: 1000000000 } }],
      "Quantidade: o máximo é 1.000.000.000."],
    [[{ type: "greater_than_equal", loc: ["body", "capacidade"], msg: "Input should be greater than or equal to 1", ctx: { ge: 1 } }],
      "Capacidade: o mínimo é 1."],
    [[{ type: "string_too_short", loc: ["body", "title"], msg: "String should have at least 3 characters", ctx: { min_length: 3 } }],
      "Nome da campanha: use pelo menos 3 caracteres."],
    [[{ type: "too_long", loc: ["body", "pessoas"], msg: "List should have at most 50 items after validation", ctx: { max_length: 50 } }],
      "Registre até 50 pessoas por chegada."],
    [[{ type: "too_long", loc: ["body", "municipios"], msg: "List should have at most 200 items", ctx: { max_length: 200 } }],
      "Municípios: no máximo 200 itens."],
    [[{ type: "missing", loc: ["body", "nome_mae"], msg: "Field required" }], "Preencha o campo Nome da mãe."],
    [[{ type: "int_from_float", loc: ["body", "target_volunteers"], msg: "Input should be a valid integer" }],
      "Quantas pessoas: use um número inteiro."],
    [[{ type: "string_too_long", loc: ["body", "pessoas", 0, "nome"], msg: "String should have at most 200 characters", ctx: { max_length: 200 } }],
      "Pessoa 1: Nome: use até 200 caracteres."],
    [[{ type: "string_too_long", loc: ["body", "mensagem"], msg: "String should have at most 2000 characters", ctx: { max_length: 2000 } }],
      "Mensagem: use até 2.000 caracteres."],
    [[{ type: "value_error", loc: ["body", "lat"], msg: "Value error, whatever" }], "Confira os dados e tente de novo."],
    [[{ type: "missing", loc: ["body", "campo_novo"], msg: "Field required" }], "Preencha o campo Um campo."],
  ];
  for (const [lista, esperado] of casos) {
    assert.equal(traduzirValidacao(lista), esperado);
    assert.equal(mensagemDeErro(422, { detail: lista }), esperado);
    assert.ok(!/Input should|String should|Field required|List should/.test(mensagemDeErro(422, { detail: lista })));
  }
});

test("várias falhas de validação saem juntas, e a repetida sai uma vez só", () => {
  const lista = [
    { type: "missing", loc: ["body", "nome"] }, { type: "missing", loc: ["body", "nome"] },
    { type: "float_parsing", loc: ["body", "quantidade"] },
  ];
  assert.equal(traduzirValidacao(lista), "Preencha o campo Nome. Quantidade: use só números.");
  assert.equal(traduzirValidacao([]), "Confira os dados e tente de novo.");
});

// ---------- datas sem fuso (R7-8, AD1-6) e números digitados ----------
// Compara instantes, não texto formatado: o CI roda o node em UTC e o jsrunner em America/Sao_Paulo.
test("data sem fuso do SQLite (CURRENT_TIMESTAMP) e do utcnow() é lida como UTC", () => {
  for (const texto of ["2026-12-23 14:25:49", "2026-12-23T14:25:49", "2026-12-23 14:25:49.000000", "2026-12-23T14:25:49+00:00",
    "2026-12-23T14:25:49Z"])
    assert.equal(instante(texto).toISOString(), "2026-12-23T14:25:49.000Z", texto);
  assert.equal(instante("2026-12-29 12:21:30").toISOString(), "2026-12-29T12:21:30.000Z");  // a fila de notificações (AD1-6)
  assert.equal(instante("2026-12-23T11:25:49-03:00").toISOString(), "2026-12-23T14:25:49.000Z");
  assert.equal(instante("2026-12-23").toISOString(), "2026-12-23T00:00:00.000Z");  // só a data, como o navegador lê
  assert.equal(data("2026-12-23 14:25:49"), data("2026-12-23T14:25:49Z"));
  assert.equal(data(null), "—");
  assert.equal(data("não é data"), "—");
});

test("número digitado em português: milhar com ponto, decimal com vírgula; o ambíguo dá null", () => {
  const casos = { "1.000": 1000, "1.200": 1200, "1.000.000": 1000000, "1,5": 1.5, "1.500,5": 1500.5, " 12 ": 12, "-3": -3, "0": 0 };
  for (const [texto, n] of Object.entries(casos)) assert.equal(lerNumero(texto), n, texto);
  for (const texto of ["1.5", "1.00", "1,", "abc", "1e3", "", "1.0000", "1 000"]) assert.equal(lerNumero(texto), null, texto);
  assert.equal(lerNumero(null), null);
});

test("convite pendente: escolhida numa campanha ativa (sem campanha_status, conta como ativa)", () => {
  assert.equal(convitePendente({ status: "selected", campanha_status: "active" }), true);
  assert.equal(convitePendente({ status: "selected" }), true);
  assert.equal(convitePendente({ status: "selected", campanha_status: "closed" }), false);
  assert.equal(convitePendente({ status: "confirmed", campanha_status: "active" }), false);
});

// ---------- acao() com fetch de mentira ----------
// Troca uma propriedade global (fetch, navigator, location, document…) e devolve a função que desfaz.
function trocarGlobal(nome, valor) {
  const antes = Object.getOwnPropertyDescriptor(globalThis, nome);
  Object.defineProperty(globalThis, nome, { value: valor, configurable: true, writable: true });
  return () => { if (antes) Object.defineProperty(globalThis, nome, antes); else delete globalThis[nome]; };
}
async function comGlobais(trocas, corpo) {
  const desfazer = Object.entries(trocas).map(([k, v]) => trocarGlobal(k, v));
  try { return await corpo(); } finally { for (const d of desfazer.reverse()) d(); }
}
if (typeof globalThis.CustomEvent !== "function")  // node antes do 19
  globalThis.CustomEvent = class extends Event { constructor(tipo, o = {}) { super(tipo); this.detail = o.detail ?? null; } };
const resposta = (status, corpo) => async () => ({ ok: status >= 200 && status < 300, status,
  json: async () => { if (corpo === undefined) throw new SyntaxError("sem JSON"); return corpo; } });

test("fetch que lança: status 0, talvez gravado, e sem rede só quando o aparelho diz que está sem rede", async () => {
  const lanca = async () => { throw new TypeError("Failed to fetch"); };
  await comGlobais({ fetch: lanca, navigator: { onLine: false } }, async () => {
    const r = await acao("x");
    assert.deepEqual([r.ok, r.status, r.semRede, r.talvezGravado], [false, 0, true, true]);
    assert.equal(r.erro, "Sem conexão. Confira a internet do aparelho e tente de novo.");
  });
  await comGlobais({ fetch: lanca, navigator: { onLine: true } }, async () => {
    const r = await acao("x");
    assert.deepEqual([r.semRede, r.talvezGravado], [false, true]);
    assert.equal(r.erro, "Não recebemos resposta. Confira antes de repetir.");
  });
});

test("talvezGravado com 500, 502, 503 e 504 (a resposta pode ter se perdido depois de gravar); não com 409 e 422", async () => {
  for (const status of [500, 502, 503, 504])
    await comGlobais({ fetch: resposta(status) }, async () => { assert.equal((await acao("x")).talvezGravado, true, String(status)); });
  for (const status of [409, 422])
    await comGlobais({ fetch: resposta(status, { detail: "mudou" }) }, async () => {
      const r = await acao("x");
      assert.deepEqual([r.talvezGravado, r.semRede], [false, false], String(status));
    });
  await comGlobais({ fetch: resposta(200, { a: 1 }) }, async () => {
    assert.deepEqual(await acao("x"), { ok: true, status: 200, dados: { a: 1 }, erro: null, semRede: false, talvezGravado: false });
  });
});

test("401 devolve o erro de sessão e avisa a tela (br:sessao)", async () => {
  const avisos = [];
  const doc = { dispatchEvent: (e) => { avisos.push(e.type); return true; } };
  await comGlobais({ fetch: resposta(401, { detail: "Entre para continuar" }), document: doc }, async () => {
    const r = await acao("x");
    assert.equal(r.erro, "Sua sessão terminou. Entre de novo.");
    assert.deepEqual(avisos, ["br:sessao"]);
  });
});

// ---------- erro perto do botão (PWA-2) ----------
function documentoFalso() {
  const corpo = new No("body");
  const ouvintes = {};
  const doc = {
    createElement: (tag) => new No(tag), activeElement: null, body: corpo, documentElement: { dataset: {} },
    getElementById: (id) => corpo.achar((n) => n.getAttribute("id") === id),
    querySelector: (s) => corpo.querySelector(s), querySelectorAll: (s) => corpo.querySelectorAll(s),
    addEventListener: (tipo, f) => (ouvintes[tipo] ??= []).push(f),
    dispatchEvent: (e) => { for (const f of ouvintes[e.type] ?? []) f(e); return true; },
  };
  return doc;
}
const comDocumento = (corpo) => comGlobais({ document: documentoFalso() }, corpo);

test("erroPerto cria o p de erro logo depois, reaproveita o mesmo e o tira com texto vazio", () => comDocumento(async () => {
  const caixa = el("div"), campo = el("input"), outro = el("p", { texto: "depois" });
  caixa.append(campo, outro);
  const p = erroPerto(campo, "A quantidade passa do que falta.");
  assert.equal(campo.nextElementSibling, p);
  assert.deepEqual([p.getAttribute("class"), p.getAttribute("role"), p.textContent], ["erro-campo", "alert", "A quantidade passa do que falta."]);
  assert.deepEqual(p.rolagens, [{ block: "nearest" }]);
  assert.equal(erroPerto(campo, "Outro erro."), p, "reaproveita o mesmo p");
  assert.equal(caixa.filhos.length, 3);
  erroPerto(campo, "");
  assert.deepEqual(caixa.filhos, [campo, outro]);
  erroPerto(campo, "");  // sem erro na tela: nada a tirar
  assert.equal(caixa.filhos.length, 2);
}));

test("avisar leva o aviso de erro até a vista; o de sucesso não", () => comDocumento(async () => {
  const msg = el("p", { class: "aviso", hidden: true });
  avisar(msg, "Alterações salvas.", true);
  assert.equal(msg.rolagens, undefined);
  avisar(msg, "Serviço indisponível no momento. Tente de novo.");
  assert.deepEqual(msg.rolagens, [{ block: "nearest" }]);
  assert.equal(msg.hidden, false);
}));

test("executar desliga o botão durante o pedido e, na falha, religa, devolve o rótulo e mostra o erro perto", () => comDocumento(async () => {
  const p = pendente();
  const acoes = el("div", { class: "acoes" }), botao = el("button", { texto: "Salvar" });
  acoes.append(botao);
  const pagina = el("div");
  pagina.append(acoes);
  await comGlobais({ fetch: () => p.fazer() }, async () => {
    const promessa = executar(botao, "atualizar_estoque", {}, { fazendo: "Salvando…" });
    assert.deepEqual([botao.disabled, botao.textContent], [true, "Salvando…"]);
    p.liberar({ ok: false, status: 422, json: async () => ({ detail: [{ type: "missing", loc: ["body", "quantidade"] }] }) });
    const r = await promessa;
    assert.equal(r.ok, false);
    assert.deepEqual([botao.disabled, botao.textContent], [false, "Salvar"]);
    assert.equal(acoes.nextElementSibling.textContent, "Preencha o campo Quantidade.", "o erro vem depois das .acoes");
  });
  const msg = el("p", { class: "aviso" });
  msg.textContent = "erro antigo";
  await comGlobais({ fetch: resposta(200, {}) }, async () => {
    await executar(botao, "atualizar_estoque", {}, { msg });
    assert.equal(acoes.nextElementSibling, null, "no sucesso o erro sai");
    assert.equal(msg.hidden, true, "e o aviso do topo some");
  });
}));

test("executar não quebra se o botão sair da tela durante o pedido", () => comDocumento(async () => {
  const p = pendente();
  const lista = el("div"), botao = el("button", { texto: "Chegou" });
  lista.append(botao);
  await comGlobais({ fetch: () => p.fazer() }, async () => {
    const promessa = executar(botao, "pedido_receber", {});
    lista.replaceChildren();  // a tela redesenhou
    p.liberar({ ok: false, status: 409, json: async () => ({ detail: "O pedido mudou." }) });
    const r = await promessa;
    assert.equal(r.erro, "O pedido mudou.");
    assert.equal(botao.disabled, false);
  });
}));

// ---------- protegerSaida e Sair que limpa (PWA-1, R7-1, P1-1, proposta 1.3 e 1.6) ----------
function alvoFalso() {
  const ouvintes = {};
  return {
    ouvintes,
    addEventListener: (t, f) => (ouvintes[t] ??= []).push(f),
    removeEventListener: (t, f) => { ouvintes[t] = (ouvintes[t] ?? []).filter((x) => x !== f); },
    sair() { const e = { defaultPrevented: false, returnValue: undefined, preventDefault() { this.defaultPrevented = true; } };
      for (const f of ouvintes.beforeunload ?? []) f(e); return e; },
  };
}

test("protegerSaida pergunta antes de sair só com rascunho, e a função devolvida tira a proteção", () => {
  const alvo = alvoFalso();
  let rascunho = false;
  const tirar = protegerSaida(() => rascunho, alvo);
  assert.equal(alvo.sair().defaultPrevented, false);
  rascunho = true;
  const e = alvo.sair();
  assert.equal(e.defaultPrevented, true);
  assert.equal(e.returnValue, "");
  tirar();
  assert.equal(alvo.sair().defaultPrevented, false);
});

function telaComShell(doc) {
  const corpo = doc.body;
  const quem = el("div", { class: "quem" }, [el("span", { class: "quem-nome" }, "Gestora Fictícia"),
    el("span", { class: "avatar" }, "GF"), el("a", { href: "/brasil/sair" }, "Sair")]);
  const principal = el("main", { class: "principal" }, [el("p", {}, "Joana Fictícia · mãe: Maria Fictícia")]);
  const abas = el("nav", { class: "abas" }, [el("a", { href: "/brasil/abrigo" }, "Meu abrigo")]);
  corpo.append(quem, principal, abas);
  return { quem, principal, abas, sair: quem.querySelector('a[href$="/brasil/sair"]') };
}

test("o toque no Sair esvazia a tela antes de sair, sem segurar a navegação, e o protegerSaida deixa de perguntar", () => comDocumento(async () => {
  const recargas = [];
  await comGlobais({ addEventListener: () => {}, location: { reload: () => recargas.push(1) } }, async () => {
    const { principal, abas, sair } = telaComShell(document);
    const alvo = alvoFalso();
    protegerSaida(() => true, alvo);
    assert.equal(alvo.sair().defaultPrevented, true, "com rascunho, pergunta");
    iniciarShell();
    const e = disparar(sair, "click");
    assert.equal(e.defaultPrevented, false, "a navegação para /brasil/sair segue");
    assert.equal(principal.filhos.length, 0);
    assert.equal(abas.filhos.length, 0);
    assert.equal(document.querySelector(".quem-nome").textContent, "");
    assert.equal(document.querySelector(".avatar").textContent, "");
    assert.ok(!JSON.stringify(document.body.textContent).includes("Joana"));
    assert.equal(alvo.sair().defaultPrevented, false, "depois do Sair, não pergunta");
  });
}));

test("a tela que volta da memória do Voltar recarrega", () => comDocumento(async () => {
  const ouvintes = {}, recargas = [];
  await comGlobais({ addEventListener: (t, f) => (ouvintes[t] ??= []).push(f), location: { reload: () => recargas.push(1) } }, async () => {
    iniciarShell();
    for (const f of ouvintes.pageshow) f({ persisted: false });
    assert.equal(recargas.length, 0);
    for (const f of ouvintes.pageshow) f({ persisted: true });
    assert.equal(recargas.length, 1);
  });
}));

test("sessão que terminou numa ação mostra uma faixa só, com o link Entrar, no começo da tela", () => comDocumento(async () => {
  await comGlobais({ addEventListener: () => {} }, async () => {
    const { principal } = telaComShell(document);
    iniciarShell();
    document.dispatchEvent(new CustomEvent("br:sessao"));
    document.dispatchEvent(new CustomEvent("br:sessao"));
    const faixas = document.querySelectorAll(".aviso-sessao");
    assert.equal(faixas.length, 1);
    assert.equal(principal.filhos[0], faixas[0]);
    assert.equal(faixas[0].getAttribute("role"), "alert");
    assert.equal(faixas[0].textContent, "Sua sessão terminou. Entre de novo. Entrar");
    assert.equal(faixas[0].querySelector("a").getAttribute("href"), "/brasil/entrar");
  });
}));

test("tela que já trata o 401 sozinha (data-trata-sessao) não ganha a faixa de sessão", () => comDocumento(async () => {
  await comGlobais({ addEventListener: () => {} }, async () => {
    const { principal } = telaComShell(document);
    principal.append(el("div", { class: "regional-atualizacao", "data-trata-sessao": "1" }));
    iniciarShell();
    document.dispatchEvent(new CustomEvent("br:sessao"));
    assert.equal(document.querySelectorAll(".aviso-sessao").length, 0);
  });
}));

test("o badge de convites tem o texto para o leitor de tela, e some com zero", () => comDocumento(async () => {
  const badge = el("span", { class: "badge", "data-badge": "convites", hidden: true });
  const leitor = el("span", { class: "so-leitor", "data-badge-leitor": "convites", hidden: true });
  document.body.append(el("a", { href: "/brasil/campanhas" }, ["Minhas campanhas", badge, leitor]));
  marcarConvites(2);
  assert.deepEqual([badge.textContent, badge.hidden, leitor.textContent, leitor.hidden], ["2", false, ", 2 convites esperando resposta", false]);
  marcarConvites(1);
  assert.equal(leitor.textContent, ", 1 convite esperando resposta");
  marcarConvites(0);
  assert.deepEqual([badge.hidden, leitor.hidden, leitor.textContent], [true, true, ""]);
}));

// ---------- chat do assistente (V1-13) ----------
function chatFalso() {
  const msgs = el("div", { class: "chat-msgs" });
  const campo = el("textarea");
  const enviar = el("button", { type: "submit", texto: "Enviar" });
  const form = el("form", {}, [campo, enviar]);
  const raiz = el("section", {}, [msgs, form]);
  return { raiz, msgs, campo, enviar, form };
}

test("chat: o campo ganha o limite da API, e o aviso aparece ao chegar nele", () => comDocumento(async () => {
  const { raiz, campo, form } = chatFalso();
  montarChat(raiz);
  assert.equal(campo.maxLength, 2000);
  campo.value = "a".repeat(2000);
  disparar(campo, "input");
  assert.equal(form.nextElementSibling.textContent, "A mensagem chegou ao limite de 2.000 caracteres.");
  campo.value = "a".repeat(10);
  disparar(campo, "input");
  assert.equal(form.nextElementSibling, null);
}));

test("chat: na falha o texto volta ao campo e a bolha traz o erro em português; não sai outro envio durante a espera", () => comDocumento(async () => {
  const p = pendente();
  let envios = 0;
  const { raiz, msgs, campo, enviar, form } = chatFalso();
  await comGlobais({ fetch: () => { envios++; return p.fazer(); } }, async () => {
    montarChat(raiz);
    campo.value = "Onde estão as crises perto de mim?";
    disparar(form, "submit");
    assert.equal(envios, 1);
    assert.equal(enviar.disabled, true, "o Enviar fica desligado enquanto espera");
    campo.value = "outra pergunta";
    disparar(form, "submit");
    assert.equal(envios, 1, "o segundo envio não sai");
    campo.value = "";
    p.liberar({ ok: false, status: 422, json: async () => ({ detail: [{ type: "string_too_long", loc: ["body", "mensagem"],
      msg: "String should have at most 2000 characters", ctx: { max_length: 2000 } }] }) });
    await aguardar();
    assert.equal(campo.value, "Onde estão as crises perto de mim?");
    assert.equal(enviar.disabled, false);
    assert.equal(msgs.filhos.at(-1).textContent, "Mensagem: use até 2.000 caracteres.");
  });
}));
