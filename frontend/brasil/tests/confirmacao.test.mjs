// A caixa de confirmação (comConfirmacao, frontend/brasil/static/cliente.js), num DOM falso mínimo: só o que ela usa.
// Rodar: node --test frontend/brasil/tests/confirmacao.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

class Elemento {
  constructor(tag) { this.tag = tag; this.attrs = {}; this.filhos = []; this.pai = null; this.ouvintes = {}; this.hidden = false;
    this.disabled = false; this.textContent = ""; }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === "hidden") this.hidden = true; }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(tipo, fn) { (this.ouvintes[tipo] ||= []).push(fn); }
  append(...ns) { for (const n of ns) { n.pai = this; this.filhos.push(n); } }
  remove() { if (this.pai) this.pai.filhos = this.pai.filhos.filter((n) => n !== this); this.pai = null; }
  focus() { globalThis.document.activeElement = this; }
  // basta para "[role=alert]"
  querySelector(sel) {
    const [, k, v] = sel.match(/^\[(\w+)=(\w+)\]$/);
    for (const f of this.filhos) { if (f.getAttribute(k) === v) return f; const r = f.querySelector(sel); if (r) return r; }
    return null;
  }
  // devolve o que o último ouvinte devolveu, para o teste esperar o fazer assíncrono
  disparar(tipo, extra = {}) {
    const e = { type: tipo, currentTarget: this, padraoEvitado: false, preventDefault() { this.padraoEvitado = true; }, ...extra };
    let r; for (const fn of this.ouvintes[tipo] || []) r = fn(e); return r;
  }
}
globalThis.document = { activeElement: null, createElement: (tag) => new Elemento(tag) };

const { comConfirmacao } = await import("../static/cliente.js");

const classes = { abrir: "a", confirmar: "c", cancelar: "x" };
const partes = (caixa) => { const [aviso, acoes] = caixa.filhos; const [sim, nao] = acoes.filhos; return { aviso, sim, nao }; };

test("abrir troca o botão pela caixa, monta o aviso na hora e põe o foco em Cancelar", () => {
  let quantidade = 2;
  const ordem = [];
  const { botao, caixa } = comConfirmacao({ rotulo: "Mandar", confirmar: "Sim, mandar", classes, fazer: async () => {},
    aoAbrir: () => ordem.push("abrir"), aviso: () => { ordem.push("aviso"); return `Mandar ${quantidade} unidades?`; } });
  const { aviso, nao } = partes(caixa);
  assert.equal(caixa.hidden, true);
  quantidade = 5;  // o aviso usa o que estiver preenchido quando a caixa abre
  botao.disparar("click");
  assert.equal(botao.hidden, true);
  assert.equal(caixa.hidden, false);
  assert.equal(aviso.textContent, "Mandar 5 unidades?");
  assert.deepEqual(ordem, ["abrir", "aviso"]);
  assert.equal(document.activeElement, nao);
});

test("o botão de confirmar é descrito pelo aviso, com id único por caixa", () => {
  const um = partes(comConfirmacao({ rotulo: "A", aviso: "x", confirmar: "Sim", classes, fazer: async () => {} }).caixa);
  const dois = partes(comConfirmacao({ rotulo: "B", aviso: "y", confirmar: "Sim", classes, fazer: async () => {} }).caixa);
  assert.equal(um.sim.getAttribute("aria-describedby"), um.aviso.getAttribute("id"));
  assert.notEqual(um.aviso.getAttribute("id"), dois.aviso.getAttribute("id"));
});

for (const [como, fechar] of [["Cancelar", (c) => partes(c).nao.disparar("click")],
  ["Esc", (c) => c.disparar("keydown", { key: "Escape" })]])
  test(`${como} fecha a caixa sem fazer nada, chama aoFechar e devolve o foco ao botão`, () => {
    let feito = 0, fechou = 0;
    const { botao, caixa } = comConfirmacao({ rotulo: "Escalar", aviso: "x", confirmar: "Sim", classes,
      fazer: async () => { feito++; }, aoFechar: () => { fechou++; } });
    botao.disparar("click");
    fechar(caixa);
    assert.equal(caixa.hidden, true);
    assert.equal(botao.hidden, false);
    assert.equal(document.activeElement, botao);
    assert.equal(fechou, 1);
    assert.equal(feito, 0);
  });

test("outra tecla na caixa não fecha", () => {
  const { botao, caixa } = comConfirmacao({ rotulo: "A", aviso: "x", confirmar: "Sim", classes, fazer: async () => {} });
  botao.disparar("click");
  caixa.disparar("keydown", { key: "Enter" });
  assert.equal(caixa.hidden, false);
});

test("confirmar trava o botão com o texto de espera enquanto faz, e volta ao normal", async () => {
  let soltar;
  const { botao, caixa } = comConfirmacao({ rotulo: "Mandar", aviso: "x", confirmar: "Sim, mandar", fazendo: "Mandando…",
    nomes: { confirmar: "Sim, mandar colchões" }, classes, fazer: () => new Promise((r) => { soltar = r; }) });
  const { sim } = partes(caixa);
  botao.disparar("click");
  const pronto = sim.disparar("click");
  assert.equal(sim.disabled, true);
  assert.equal(sim.textContent, "Mandando…");
  assert.equal(sim.getAttribute("aria-label"), null);  // o leitor de tela lê "Mandando…", não o nome antigo
  soltar();
  await pronto;
  assert.equal(sim.disabled, false);
  assert.equal(sim.textContent, "Sim, mandar");
  assert.equal(sim.getAttribute("aria-label"), "Sim, mandar colchões");
  assert.equal(caixa.hidden, false);  // deu certo: quem chama redesenha
});

test("erro do fazer aparece dentro da caixa como alerta, uma vez só, e some ao reabrir", async () => {
  let vezes = 0;
  const { botao, caixa } = comConfirmacao({ rotulo: "Verificar", aviso: "x", confirmar: "Sim", classes,
    fazer: async (e) => { vezes++; assert.equal(e.type, "click"); return "Estoque mudou. Recarregue."; } });
  const { sim, nao } = partes(caixa);
  botao.disparar("click");
  await sim.disparar("click");
  await sim.disparar("click");
  const alertas = caixa.filhos.filter((n) => n.getAttribute("role") === "alert");
  assert.equal(vezes, 2);
  assert.equal(alertas.length, 1);
  assert.equal(alertas[0].textContent, "Estoque mudou. Recarregue.");
  assert.equal(document.activeElement, sim);
  nao.disparar("click");
  botao.disparar("click");
  assert.equal(caixa.querySelector("[role=alert]"), null);
});

test("tipo submit vale só para o botão de abrir", () => {
  const { botao, caixa } = comConfirmacao({ rotulo: "Mandar", tipo: "submit", aviso: "x", confirmar: "Sim", classes,
    fazer: async () => {} });
  assert.equal(botao.getAttribute("type"), "submit");
  assert.equal(partes(caixa).sim.getAttribute("type"), "button");
  assert.equal(partes(caixa).nao.getAttribute("type"), "button");
});
