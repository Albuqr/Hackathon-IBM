// Testes de frontend/brasil/static/cliente.js: funções puras (comUnidade), a caixa de confirmação (comConfirmacao, num DOM de mentira) e a troca de tema (aplicarTema). Rodar: node --test frontend/brasil/tests/cliente.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { comUnidade, comConfirmacao, aplicarTema, COR_DA_BARRA } from "../static/cliente.js";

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

// ---------- comConfirmacao, com um DOM de mentira (só o que `el` e `comConfirmacao` usam) ----------
class No {
  constructor(tag) { this.tag = tag; this.attrs = new Map(); this.filhos = []; this.pai = null; this.ouvintes = {}; this.texto = ""; }
  setAttribute(k, v) { this.attrs.set(k, String(v)); }
  getAttribute(k) { return this.attrs.has(k) ? this.attrs.get(k) : null; }
  removeAttribute(k) { this.attrs.delete(k); }
  get hidden() { return this.attrs.has("hidden"); }
  set hidden(v) { if (v) this.attrs.set("hidden", ""); else this.attrs.delete("hidden"); }
  get disabled() { return this.attrs.has("disabled"); }
  set disabled(v) { if (v) this.attrs.set("disabled", ""); else this.attrs.delete("disabled"); }
  get textContent() { return this.texto + this.filhos.map((f) => f.textContent).join(""); }
  set textContent(v) { this.filhos = []; this.texto = String(v); }
  append(...novos) { for (const n of novos) { n.pai = this; this.filhos.push(n); } }
  remove() { if (this.pai) this.pai.filhos = this.pai.filhos.filter((f) => f !== this); this.pai = null; }
  addEventListener(tipo, f) { (this.ouvintes[tipo] ??= []).push(f); }
  get escondido() { for (let n = this; n; n = n.pai) if (n.hidden) return true; return false; }
  // Como o navegador: não foca o que está desligado nem o que está escondido (ele ou algum pai).
  focus() { if (!this.disabled && !this.escondido) document.activeElement = this; }
  querySelector(seletor) {
    const [, k, v] = seletor.match(/^\[(\w+)=(\w+)\]$/);
    for (const f of this.filhos) { if (f.getAttribute(k) === v) return f; const d = f.querySelector(seletor); if (d) return d; }
    return null;
  }
  achar(pred) { for (const f of this.filhos) { if (pred(f)) return f; const d = f.achar(pred); if (d) return d; } return null; }
}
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
