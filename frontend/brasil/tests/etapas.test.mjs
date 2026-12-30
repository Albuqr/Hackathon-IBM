// Motor de etapas (frontend/brasil/static/etapas.js), num DOM de mentira: etapa reaberta e deixada inválida, Enter que
// segue, a etapa aberta no lugar dela na tela estreita e o nome do "Editar". Rodar: node --test frontend/brasil/tests/etapas.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { checklist, continuar } from "../static/etapas.js";

// ---------- DOM de mentira (só o que a tela usa) ----------
// Seletor simples: tag, .classes e um [atributo] ou [atributo=valor]; vírgula separa alternativas.
function casa(no, seletor) {
  return seletor.split(",").some((s) => {
    const m = s.trim().match(/^([a-z0-9]*)((?:\.[\w-]+)*)(?:\[([\w-]+)(?:="?([^"\]]*)"?)?\])?$/);
    if (!m) throw new Error(`seletor que o DOM de mentira não entende: ${s}`);
    const [, tag, classes, attr, valor] = m;
    if (tag && no.tag !== tag) return false;
    const tem = (no.getAttribute("class") ?? "").split(/\s+/);
    if (classes && !classes.split(".").slice(1).every((c) => tem.includes(c))) return false;
    if (attr && (no.getAttribute(attr) === null || (valor !== undefined && no.getAttribute(attr) !== valor))) return false;
    return true;
  });
}
class No {
  constructor(tag) { this.tag = tag; this.attrs = new Map(); this.filhos = []; this.pai = null; this.ouvintes = {}; this.texto = ""; this.style = {}; }
  get tagName() { return this.tag.toUpperCase(); }
  setAttribute(k, v) { this.attrs.set(k, String(v)); }
  getAttribute(k) { return this.attrs.has(k) ? this.attrs.get(k) : null; }
  removeAttribute(k) { this.attrs.delete(k); }
  get classList() {
    const de = () => (this.getAttribute("class") ?? "").split(/\s+/).filter(Boolean);
    const por = (l) => this.setAttribute("class", l.join(" "));
    return { add: (c) => por([...de().filter((x) => x !== c), c]), contains: (c) => de().includes(c),
      toggle: (c, sim = !de().includes(c)) => { por(sim ? [...de().filter((x) => x !== c), c] : de().filter((x) => x !== c)); return sim; } };
  }
  get className() { return this.getAttribute("class") ?? ""; }
  set className(v) { this.setAttribute("class", v); }
  get hidden() { return this.attrs.has("hidden"); }
  set hidden(v) { if (v) this.attrs.set("hidden", ""); else this.attrs.delete("hidden"); }
  get disabled() { return this.attrs.has("disabled"); }
  set disabled(v) { if (v) this.attrs.set("disabled", ""); else this.attrs.delete("disabled"); }
  get value() { return this.valor ?? this.getAttribute("value") ?? ""; }
  set value(v) { this.valor = String(v); }
  set innerHTML(v) { this.filhos = []; this.texto = ""; this.html = v; }
  get textContent() { return this.texto + this.filhos.map((f) => f.textContent).join(""); }
  set textContent(v) { this.filhos = []; this.texto = String(v); }
  get children() { return this.filhos.filter((f) => f.tag !== "#texto"); }
  get firstChild() { return this.filhos[0] ?? null; }
  get parentNode() { return this.pai; }
  get isConnected() { for (let n = this; n; n = n.pai) if (n.conectado) return true; return false; }
  contains(n) { for (; n; n = n.pai) if (n === this) return true; return false; }
  append(...novos) { for (const n of novos) { const no = typeof n === "string" ? texto(n) : n; no.remove?.(); no.pai = this; this.filhos.push(no); } }
  prepend(...novos) { for (const n of novos.reverse()) { const no = typeof n === "string" ? texto(n) : n; no.remove?.(); no.pai = this; this.filhos.unshift(no); } }
  replaceChildren(...novos) { for (const f of this.filhos) f.pai = null; this.filhos = []; this.texto = ""; this.append(...novos); }
  insertBefore(n, ref) {
    if (!ref) { this.append(n); return n; }
    n.remove(); n.pai = this; this.filhos.splice(this.filhos.indexOf(ref), 0, n); return n;
  }
  after(n) { if (!this.pai) return; n.remove?.(); n.pai = this.pai; this.pai.filhos.splice(this.pai.filhos.indexOf(this) + 1, 0, n); }
  get nextElementSibling() { return this.pai ? this.pai.filhos[this.pai.filhos.indexOf(this) + 1] ?? null : null; }
  remove() { if (this.pai) this.pai.filhos = this.pai.filhos.filter((f) => f !== this); this.pai = null; }
  addEventListener(tipo, f) { (this.ouvintes[tipo] ??= []).push(f); }
  get escondido() { for (let n = this; n; n = n.pai) if (n.hidden) return true; return false; }
  focus() { if (!this.disabled && !this.escondido) document.activeElement = this; }
  scrollIntoView() {}
  click() { return disparar(this, "click"); }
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
// Como o navegador: o evento sobe até a raiz, currentTarget é o nó de cada ouvinte (e null depois), e um botão desligado
// não recebe clique. Devolve o evento, com as promessas dos ouvintes em `feito`.
function disparar(alvo, tipo, extra = {}) {
  const e = { type: tipo, target: alvo, currentTarget: null, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...extra };
  const promessas = [];
  if (!(tipo === "click" && alvo.disabled)) {
    for (let n = alvo; n; n = n.pai) for (const f of n.ouvintes[tipo] ?? []) { e.currentTarget = n; promessas.push(f(e)); }
  }
  e.currentTarget = null;
  e.feito = Promise.all(promessas);
  return e;
}
const tecla = (alvo, key) => disparar(alvo, "keydown", { key });
const digitar = (input, valor) => { input.value = valor; return disparar(input, "input"); };
const botaoDe = (raiz, rotulo) => raiz.achar((n) => n.tag === "button" && n.textContent === rotulo);
const esperar = (ms = 0) => new Promise((r) => setTimeout(r, ms));

// Um documento só para o teste: a raiz está "na página" (isConnected), e o rAF não roda (focar() não importa aqui).
async function comDom(corpo) {
  const antes = { document: globalThis.document, raf: globalThis.requestAnimationFrame };
  const raiz = new No("main");
  raiz.conectado = true;
  const body = new No("body");
  body.conectado = true;
  globalThis.document = { createElement: (tag) => new No(tag), activeElement: null, body, getElementById: (id) => raiz.achar((n) => n.getAttribute?.("id") === id) };
  globalThis.requestAnimationFrame = () => 0;
  try { await corpo(raiz); } finally { globalThis.document = antes.document; globalThis.requestAnimationFrame = antes.raf; }
}

// Etapas de teste: cada uma com um campo e o botão de continuar(); `ok` diz se a etapa é válida (com valida()).
function etapas(n, { comValida = true, ok = {}, montagens = {} } = {}) {
  return Array.from({ length: n }, (_, i) => ({
    nome: `Etapa ${i}`, pergunta: `Pergunta ${i}?`, ajuda: "", resumo: () => `resumo ${i}`,
    ...(comValida && { valida: () => ok[i] !== false }),
    corpo(c, concluir) {
      montagens[i] = (montagens[i] ?? 0) + 1;
      const b = continuar("Continuar", () => ok[i] !== false);
      b.addEventListener("click", concluir);
      c.append(el("input", { "aria-label": `campo ${i}` }), b);
    },
  }));
}
const el = (tag, attrs = {}) => { const n = document.createElement(tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); return n; };
const atual = (raiz) => raiz.querySelector(".etapa.atual");
const numeroDa = (li) => Number(li.getAttribute("data-etapa"));
const listas = (raiz) => raiz.querySelectorAll("ol");

test("etapa reaberta e deixada inválida sai de feitas, e o concluir volta a ela antes da revisão", async () => {
  await comDom(async (raiz) => {
    const ok = {};
    const c = checklist(raiz, { titulo: "T", etapas: etapas(4, { ok }), inicio: { feitas: [0, 1, 2], atual: 3 } });
    c.abrir(1);
    ok[1] = false;           // a pessoa apaga o valor
    c.abrir(0);              // e sai pelo "Editar" de outra etapa
    assert.equal(c.feitas.has(1), false);
    assert.equal(raiz.querySelector(".progresso").textContent, "2 de 4 concluídas");
    c.concluir(0);
    assert.equal(numeroDa(atual(raiz)), 1, "volta à etapa inválida, não à revisão");
    ok[1] = true;
    c.concluir(1);
    assert.equal(numeroDa(atual(raiz)), 3);
    assert.deepEqual([...c.feitas].sort(), [0, 1, 2]);
  });
});

test("sem valida(), como antes: a etapa reaberta continua feita e o concluir segue para a próxima", async () => {
  await comDom(async (raiz) => {
    const ok = {};
    const c = checklist(raiz, { titulo: "T", etapas: etapas(4, { ok, comValida: false }), inicio: { feitas: [0, 1, 2], atual: 3 } });
    c.abrir(1);
    ok[1] = false;
    c.abrir(0);
    assert.equal(c.feitas.has(1), true);
    c.concluir(0);
    assert.equal(numeroDa(atual(raiz)), 3);
  });
});

test("etapa nunca concluída e deixada pelo Editar de outra continua sem contar e o fluxo segue igual", async () => {
  await comDom(async (raiz) => {
    const ok = {};
    const c = checklist(raiz, { titulo: "T", etapas: etapas(4, { ok }), inicio: { atual: 0 } });
    c.concluir(0);
    ok[1] = false;
    c.abrir(0);
    c.concluir(0);
    assert.equal(numeroDa(atual(raiz)), 1);
  });
});

test("Enter num campo aciona o botão principal da etapa; desligado, em busca ou já tratado, não", async () => {
  await comDom(async (raiz) => {
    const ok = {};
    const c = checklist(raiz, { titulo: "T", etapas: etapas(3, { ok }), inicio: { atual: 0 } });
    const campo = atual(raiz).querySelector("input");
    assert.equal(campo.getAttribute("enterkeyhint"), "next");
    const e = tecla(campo, "Enter");
    assert.equal(e.defaultPrevented, true);
    assert.equal(numeroDa(atual(raiz)), 1, "Enter seguiu para a etapa 2");
    ok[1] = false;
    c.render();
    tecla(atual(raiz).querySelector("input"), "Enter");
    assert.equal(numeroDa(atual(raiz)), 1, "botão desligado: fica");
    ok[1] = true;
    c.render();
    const busca = atual(raiz).querySelector("input");
    busca.setAttribute("type", "search");
    tecla(busca, "Enter");
    assert.equal(numeroDa(atual(raiz)), 1, "Enter na busca não segue");
    const tratado = disparar(atual(raiz).querySelector("input"), "keydown", { key: "Enter", defaultPrevented: true });
    assert.equal(tratado.defaultPrevented, true);
    assert.equal(numeroDa(atual(raiz)), 1, "o campo já tratou o Enter");
    tecla(atual(raiz).querySelector("button"), "Enter");
    assert.equal(numeroDa(atual(raiz)), 1, "Enter num botão é do botão");
  });
});

test("Enter na última etapa (a que grava) não aciona nada", async () => {
  await comDom(async (raiz) => {
    let gravou = 0;
    const ultima = { nome: "Criar", pergunta: "Tudo certo?", ajuda: "", resumo: () => "",
      corpo(c) { const b = continuar("Criar"); b.addEventListener("click", () => { gravou++; }); c.append(el("input"), b); } };
    checklist(raiz, { titulo: "T", etapas: [...etapas(1), ultima], inicio: { feitas: [0], atual: 1 } });
    const e = tecla(atual(raiz).querySelector("input"), "Enter");
    assert.equal(e.defaultPrevented, false);
    assert.equal(gravou, 0);
  });
});

function comLargura(estreita, corpo) {
  const antes = globalThis.matchMedia;
  const ouvintes = [];
  const mq = { matches: estreita, addEventListener: (tipo, f) => ouvintes.push(f),
    removeEventListener: (tipo, f) => { const i = ouvintes.indexOf(f); if (i >= 0) ouvintes.splice(i, 1); } };
  globalThis.matchMedia = (q) => { assert.equal(q, "(max-width: 1099px)"); return mq; };
  // como o navegador, a troca chama as escutas que havia quando ela começou
  return comDom((raiz) => corpo(raiz, (v) => { mq.matches = v; for (const f of [...ouvintes]) f({ matches: v }); }, ouvintes))
    .finally(() => { globalThis.matchMedia = antes; });
}

test("tela estreita: a etapa aberta fica na lista das outras, no lugar dela (ordem de leitura = ordem da tela)", async () => {
  await comLargura(true, async (raiz) => {
    checklist(raiz, { titulo: "T", etapas: etapas(5), inicio: { feitas: [0, 1, 2], atual: 3 } });
    const [ol, olFoco] = listas(raiz);
    assert.deepEqual(ol.children.map(numeroDa), [0, 1, 2, 3, 4]);
    assert.equal(olFoco.children.length, 0);
  });
});

test("tela larga: a etapa aberta fica na coluna dela, como antes", async () => {
  await comLargura(false, async (raiz) => {
    checklist(raiz, { titulo: "T", etapas: etapas(5), inicio: { feitas: [0, 1, 2], atual: 3 } });
    const [ol, olFoco] = listas(raiz);
    assert.deepEqual(ol.children.map(numeroDa), [0, 1, 2, 4]);
    assert.deepEqual(olFoco.children.map(numeroDa), [3]);
  });
});

test("mudar a largura move a etapa aberta sem montar o corpo de novo (o que foi digitado fica)", async () => {
  await comLargura(false, async (raiz, mudar, ouvintes) => {
    const montagens = {};
    const c = checklist(raiz, { titulo: "T", etapas: etapas(5, { montagens }), inicio: { feitas: [0, 1, 2], atual: 3 } });
    c.render();
    assert.equal(ouvintes.length, 1, "uma escuta só, por checklist");
    const campo = atual(raiz).querySelector("input");
    campo.value = "digitado";
    const [ol, olFoco] = listas(raiz);
    const vezes = montagens[3];
    mudar(true);
    assert.deepEqual(ol.children.map(numeroDa), [0, 1, 2, 3, 4]);
    mudar(false);
    assert.deepEqual(olFoco.children.map(numeroDa), [3]);
    assert.equal(montagens[3], vezes);
    assert.equal(atual(raiz).querySelector("input"), campo);
    assert.equal(campo.value, "digitado");
  });
});

test("checklist novo na mesma raiz: mudar a largura não leva embora a etapa aberta dele, e a escuta do velho sai", async () => {
  await comLargura(false, async (raiz, mudar, ouvintes) => {
    checklist(raiz, { titulo: "Registrar chegada", etapas: etapas(3), inicio: { atual: 0 } });  // a 1ª chegada
    checklist(raiz, { titulo: "Registrar chegada", etapas: etapas(3), inicio: { atual: 0 } });  // a 2ª, na mesma caixa
    const campo = atual(raiz).querySelector("input");
    campo.value = "Maria";
    mudar(true);
    assert.ok(atual(raiz), "a etapa aberta continua na página");
    assert.equal(atual(raiz).querySelector("input"), campo);
    assert.deepEqual(listas(raiz)[0].children.map(numeroDa), [0, 1, 2]);
    assert.equal(ouvintes.length, 1, "só a escuta do checklist de agora");
    mudar(false);
    assert.deepEqual(listas(raiz)[1].children.map(numeroDa), [0]);
    assert.equal(atual(raiz).querySelector("input").value, "Maria");
    assert.ok(botaoDe(atual(raiz), "Continuar"), "o botão da etapa continua lá");
  });
});

test("sem matchMedia (testes antigos e navegadores sem ele), a etapa aberta fica na coluna dela", async () => {
  const antes = globalThis.matchMedia;
  globalThis.matchMedia = undefined;
  try {
    await comDom(async (raiz) => {
      checklist(raiz, { titulo: "T", etapas: etapas(3), inicio: { feitas: [0], atual: 1 } });
      assert.deepEqual(listas(raiz)[1].children.map(numeroDa), [1]);
    });
  } finally { globalThis.matchMedia = antes; }
});

test("o Editar de cada etapa feita diz de qual etapa é", async () => {
  await comDom(async (raiz) => {
    const lista = etapas(3);
    lista[0].nome = "Onde você está";
    lista[1].editar = "Trocar";
    checklist(raiz, { titulo: "T", etapas: lista, inicio: { feitas: [0, 1], atual: 2 } });
    const rotulos = raiz.querySelectorAll("button.editar").map((b) => [b.textContent, b.getAttribute("aria-label")]);
    assert.deepEqual(rotulos, [["Editar", "Editar: Onde você está"], ["Trocar", "Trocar: Etapa 1"]]);
  });
});
