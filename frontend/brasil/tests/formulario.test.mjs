// Trava de envio dos formulários de Entrar e cadastros (frontend/brasil/static/formulario.js), com form falso.
// Rodar: node --test frontend/brasil/tests/
import { test } from "node:test";
import assert from "node:assert/strict";
import { protegerEnvio } from "../static/formulario.js";

class Alvo {
  constructor() { this.ouvintes = {}; }
  addEventListener(tipo, f) { (this.ouvintes[tipo] ||= []).push(f); }
  disparar(tipo, extra = {}) {
    const e = { type: tipo, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...extra };
    for (const f of this.ouvintes[tipo] || []) f(e);
    return e;
  }
}

class No extends Alvo {
  constructor(tag) { super(); this.tag = tag; this.atributos = {}; this.filhos = []; this.textContent = ""; this.hidden = false; }
  setAttribute(k, v) { this.atributos[k] = String(v); }
  getAttribute(k) { return k in this.atributos ? this.atributos[k] : null; }
}

function montar({ online = true, aviso = false } = {}) {
  const botao = new No("button");
  botao.textContent = "Criar conta";
  botao.disabled = false;
  const form = new No("form");
  form.dataset = {};
  if (aviso) { const p = new No("p"); p.className = "aviso"; p.textContent = "Informe seu nome."; form.filhos.push(p); }
  form.querySelector = (sel) => {
    if (sel === 'button[type="submit"]') return botao;
    if (sel === ".aviso") return form.filhos.find((f) => f.className === "aviso") ?? null;
    return null;
  };
  form.prepend = (n) => { form.filhos.unshift(n); };
  const janela = new Alvo();
  janela.navigator = { onLine: online };
  janela.document = { createElement: (tag) => new No(tag) };
  protegerEnvio(form, {
    enviando: "Criando conta…",
    semRede: "Sem conexão. Seus dados continuam aqui; toque em Criar conta quando a internet voltar.",
    voltou: "A internet voltou. Toque em Criar conta.",
  }, janela);
  const aviso_ = () => form.filhos.find((f) => f.className === "aviso");
  return { form, botao, janela, aviso: aviso_ };
}

test("o primeiro envio sai, com o botão desligado e 'Criando conta…'; o segundo é cancelado", () => {
  const { form, botao } = montar();
  const e1 = form.disparar("submit");
  assert.equal(e1.defaultPrevented, false);
  assert.equal(botao.disabled, true);
  assert.equal(botao.textContent, "Criando conta…");
  assert.equal(form.dataset.enviando, "1");
  const e2 = form.disparar("submit");
  assert.equal(e2.defaultPrevented, true);
});

test("sem rede o envio é cancelado, o aviso aparece no topo e nada é desligado", () => {
  const { form, botao, aviso } = montar({ online: false });
  const e = form.disparar("submit");
  assert.equal(e.defaultPrevented, true);
  assert.equal(botao.disabled, false);
  assert.equal(botao.textContent, "Criar conta");
  assert.equal(form.dataset.enviando, undefined);
  assert.equal(form.filhos[0], aviso());
  assert.equal(aviso().getAttribute("role"), "alert");
  assert.equal(aviso().textContent, "Sem conexão. Seus dados continuam aqui; toque em Criar conta quando a internet voltar.");
});

test("sem rede, o aviso do servidor que já está no topo é reaproveitado (um aviso só)", () => {
  const { form, aviso } = montar({ online: false, aviso: true });
  form.disparar("submit");
  assert.equal(form.filhos.filter((f) => f.className === "aviso").length, 1);
  assert.match(aviso().textContent, /^Sem conexão\./);
});

test("quando a internet volta, o aviso diz para tocar de novo; e o envio seguinte sai", () => {
  const { form, janela, aviso, botao } = montar({ online: false });
  form.disparar("submit");
  janela.navigator.onLine = true;
  janela.disparar("online");
  assert.equal(aviso().textContent, "A internet voltou. Toque em Criar conta.");
  const e = form.disparar("submit");
  assert.equal(e.defaultPrevented, false);
  assert.equal(botao.textContent, "Criando conta…");
});

test("online sem um envio barrado antes não mostra aviso", () => {
  const { janela, aviso } = montar();
  janela.disparar("online");
  assert.equal(aviso(), undefined);
});

test("voltar para a página (pageshow com persisted) destrava o formulário", () => {
  const { form, botao, janela } = montar();
  form.disparar("submit");
  janela.disparar("pageshow", { persisted: false });
  assert.equal(form.dataset.enviando, "1");
  janela.disparar("pageshow", { persisted: true });
  assert.equal(form.dataset.enviando, undefined);
  assert.equal(botao.disabled, false);
  assert.equal(botao.textContent, "Criar conta");
  assert.equal(form.disparar("submit").defaultPrevented, false);
});
