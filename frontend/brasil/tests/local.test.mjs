// A etapa Local dos cadastros de abrigo e centro (frontend/brasil/static/local.js), num DOM de mentira com fetch de
// mentira: mexer no ponto desliga o Continuar na hora, e uma resposta velha não liga o botão nem muda o rascunho.
// Rodar: node --test frontend/brasil/tests/local.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { criarEtapaLocal } from "../static/local.js";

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

const CANOAS = { municipio_ibge: 4304606, municipio: "Canoas", uf: "RS" };
const POA = { municipio_ibge: 4314902, municipio: "Porto Alegre", uf: "RS" };

// fetch de mentira: cada chamada fica pendente até o teste responder (responder(i, dados)).
function comFetch(corpo) {
  const antes = globalThis.fetch;
  const chamadas = [];
  globalThis.fetch = (url, opcoes) => new Promise((resolve) => {
    chamadas.push({ url, corpo: JSON.parse(opcoes.body), responder: (dados, status = 200) =>
      resolve({ ok: status < 400, status, json: async () => dados }) });
  });
  return Promise.resolve(corpo(chamadas)).finally(() => { globalThis.fetch = antes; });
}

function montar(raiz, A = { endereco: "Rua de Teste, 1", lat: -29.9177, lon: -51.1836, lugar: { municipio: "Canoas", uf: "RS" } }) {
  const etapa = criarEtapaLocal(A, { acaoMunicipio: "municipio_centro", ajuda: "" });
  const c = document.createElement("div");
  raiz.append(c);
  let seguiu = 0;
  etapa.corpo(c, () => { seguiu++; });
  const [, lat, lon] = c.querySelectorAll("input");
  return { A, etapa, c, lat, lon, b: botaoDe(c, "Continuar"), achado: c.querySelector(".municipio-achado"), seguiu: () => seguiu };
}

test("mexer na latitude desliga o Continuar na hora e esquece o município até a conferência", async () => {
  await comDom((raiz) => comFetch(async (chamadas) => {
    const t = montar(raiz);
    assert.equal(t.b.disabled, false);
    assert.equal(t.etapa.valida(), true);
    digitar(t.lat, "-30.03");
    assert.equal(t.b.disabled, true, "desligado antes da resposta");
    assert.equal(t.A.lugar, null);
    assert.equal(t.etapa.valida(), false);
    assert.equal(t.achado.textContent, "Procurando o município…");
    t.b.click();
    assert.equal(t.seguiu(), 0, "o Continuar não segue com o município do ponto anterior");
    assert.equal(chamadas.length, 0, "a conferência ainda espera a pausa");
    await esperar(450);
    assert.equal(chamadas.length, 1);
    assert.deepEqual(chamadas[0].corpo.q, { lat: -30.03, lon: -51.1836 });
    chamadas[0].responder(POA);
    await esperar(0);
    assert.equal(t.b.disabled, false);
    assert.deepEqual(t.A.lugar, POA);
    assert.equal(t.achado.textContent, "Município: Porto Alegre · RS");
  }));
});

test("a resposta de um ponto anterior não liga o botão nem muda o rascunho", async () => {
  await comDom((raiz) => comFetch(async (chamadas) => {
    const t = montar(raiz);
    digitar(t.lat, "-30.03");
    await esperar(450);
    assert.equal(chamadas.length, 1);
    digitar(t.lon, "-51.22");          // mexeu de novo enquanto a primeira conferência não voltou
    chamadas[0].responder(CANOAS);     // a resposta velha chega
    await esperar(0);
    assert.equal(t.b.disabled, true);
    assert.equal(t.A.lugar, null);
    await esperar(450);
    chamadas[1].responder(POA);
    await esperar(0);
    assert.deepEqual(t.A.lugar, POA);
    assert.equal(t.b.disabled, false);
  }));
});

test("conferência que chega depois de a etapa fechar não mexe no rascunho", async () => {
  await comDom((raiz) => comFetch(async (chamadas) => {
    const t = montar(raiz);
    digitar(t.lat, "-30.03");
    t.c.remove();                      // a pessoa saiu da etapa (o desenho trocou)
    await esperar(450);
    assert.equal(chamadas.length, 0, "a etapa fechada nem pergunta");
    assert.equal(t.A.lat, -30.03, "o ponto digitado fica no rascunho");
    assert.equal(t.A.lugar, null, "o município do ponto anterior não volta: a etapa deixa de valer");
  }));
  await comDom((raiz) => comFetch(async (chamadas) => {
    const t = montar(raiz);
    digitar(t.lat, "-30.03");
    await esperar(450);
    t.c.remove();
    chamadas[0].responder(POA);
    await esperar(0);
    assert.equal(t.A.lugar, null);
  }));
});

test("quem sai da etapa antes da conferência volta com o ponto digitado, e a etapa confere sozinha", async () => {
  await comDom((raiz) => comFetch(async (chamadas) => {
    const t = montar(raiz);
    digitar(t.lat, "-29.95");
    t.c.remove();                      // saiu por outro "Editar" antes da pausa
    await esperar(450);
    assert.equal(chamadas.length, 0);
    const volta = montar(raiz, t.A);   // e voltou à etapa Local
    assert.equal(volta.lat.value, "-29.95", "o campo mostra o que a pessoa digitou");
    assert.equal(volta.b.disabled, true);
    assert.equal(volta.achado.textContent, "Informe o local para ver o município.");
    await esperar(0);
    assert.equal(chamadas.length, 1, "confere sem a pessoa mexer no campo");
    assert.deepEqual(chamadas[0].corpo.q, { lat: -29.95, lon: -51.1836 });
    assert.equal(volta.achado.textContent, "Procurando o município…");
    chamadas[0].responder(CANOAS);
    await esperar(0);
    assert.deepEqual(volta.A.lugar, CANOAS);
    assert.equal(volta.b.disabled, false);
  }));
});

test("etapa nova, sem ponto, não confere nada ao abrir", async () => {
  await comDom((raiz) => comFetch(async (chamadas) => {
    const t = montar(raiz, { endereco: "", lat: null, lon: null, lugar: null });
    await esperar(10);
    assert.equal(chamadas.length, 0);
    assert.equal(t.b.disabled, true);
    assert.equal(t.achado.textContent, "Informe o local para ver o município.");
  }));
});
