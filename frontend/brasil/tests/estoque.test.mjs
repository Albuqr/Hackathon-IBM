// Estoque (frontend/brasil/static/estoque.js): o aviso de possível duplicado, o campo de quantidade, a confirmação do
// "Tirar da lista" e, num DOM de mentira com fetch de mentira, o editor do item (Salvar que confere o que a tela viu,
// erro junto dos botões, Enter e Esc). Rodar: node --test frontend/brasil/tests/estoque.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { sinalDuplicado, quanto, lerQuantidade, paraCampo, pedidoQueFecha, textoConfirmarTirar, iniciarEstoque, DICA_NUMERO,
  DICA_FAIXA, DICA_INTEIRO } from "../static/estoque.js";

const agua = { id: 1, nome: "Água" };
const mineral = { id: 2, nome: "Água mineral" };
const garrafa = { id: 3, nome: "Garrafa de água" };

test("'agua' com 'Água' na lista: sinaliza Água e não oferece criar (a API reaproveita o item)", () => {
  const r = sinalDuplicado("agua", { itens: [agua, garrafa], exato: 1, possiveis_duplicados: [agua, mineral] });
  assert.deepEqual(r, { duplicados: [agua], criar: false });
});

test("diferença só de maiúscula ou espaço também sinaliza", () => {
  for (const q of ["ÁGUA", "água", "  Água  mineral "]) {
    const ex = q.includes("mineral") ? mineral : agua;
    const r = sinalDuplicado(q, { itens: [ex], exato: ex.id, possiveis_duplicados: [ex] });
    assert.deepEqual(r.duplicados, [ex], q);
    assert.equal(r.criar, false);
  }
});

test("digitou exatamente o nome mostrado: sem aviso e sem criar", () => {
  assert.deepEqual(sinalDuplicado(" Água ", { itens: [agua], exato: 1, possiveis_duplicados: [agua, mineral] }),
    { duplicados: [], criar: false });
});

test("item igual fora das sugestões ainda é achado nos duplicados", () => {
  assert.deepEqual(sinalDuplicado("agua", { itens: [], exato: 1, possiveis_duplicados: [agua] }).duplicados, [agua]);
});

test("sem item igual: só os parecidos fora da lista de sugestões, e criar a partir de 2 letras", () => {
  assert.deepEqual(sinalDuplicado("aguas", { itens: [mineral], exato: null, possiveis_duplicados: [agua, mineral] }),
    { duplicados: [agua], criar: true });
  assert.deepEqual(sinalDuplicado("a", { itens: [], exato: null, possiveis_duplicados: [] }), { duplicados: [], criar: false });
});

test("quantidade do item com a unidade no singular só para 1", () => {
  assert.equal(quanto({ quantidade: 1, unidade: "veículos", status: "precisa" }), "precisa de 1 veículo");
  assert.equal(quanto({ quantidade: 3, unidade: "veículos", status: "urgente" }), "precisa de 3 veículos");
  assert.equal(quanto({ quantidade: 1, unidade: "litros", status: "sobrando" }), "1 litro");
  assert.equal(quanto({ quantidade: null, unidade: "litros", status: "ok" }), "");
});

// ---------- campo de quantidade ----------
test("quantidade lida em português, de 0 a 1 bilhão; fora disso, a dica certa", () => {
  assert.deepEqual(lerQuantidade(""), { quantidade: null, dica: null });
  assert.deepEqual(lerQuantidade("1.000"), { quantidade: 1000, dica: null });
  assert.deepEqual(lerQuantidade("2,5"), { quantidade: 2.5, dica: null });
  assert.deepEqual(lerQuantidade("0"), { quantidade: 0, dica: null });
  assert.deepEqual(lerQuantidade("1.000.000.000"), { quantidade: 1e9, dica: null });
  assert.equal(lerQuantidade("-5").dica, DICA_FAIXA);
  assert.equal(lerQuantidade("1.000.000.001").dica, DICA_FAIXA);
  assert.equal(lerQuantidade("abc").dica, DICA_NUMERO);
  assert.equal(lerQuantidade("1e12").dica, DICA_NUMERO);
  assert.equal(DICA_FAIXA, "A quantidade precisa ficar entre 0 e 1 bilhão.");
  assert.equal(DICA_NUMERO, "Use só números; vírgula para decimais.");
});

test("profissionais e veículos só em números inteiros", () => {
  assert.equal(lerQuantidade("0,5", true).dica, DICA_INTEIRO);
  assert.equal(DICA_INTEIRO, "Profissionais e veículos se contam em números inteiros.");
  assert.deepEqual(lerQuantidade("2", true), { quantidade: 2, dica: null });
  assert.equal(lerQuantidade("0,5", false).dica, null);
});

test("o valor gravado volta ao campo com vírgula e é lido igual", () => {
  for (const n of [null, 0, 12, 2.5, 1500.25, 1e9]) assert.equal(lerQuantidade(paraCampo(n)).quantidade, n);
});

// ---------- Tirar da lista com pedido ----------
const cobertores = { id: 4, nome: "Cobertores", unidade: "unidades", status: "urgente", quantidade: 80 };

test("Tirar da lista fecha o pedido aberto: o que falta menos o que está a caminho", () => {
  assert.deepEqual(pedidoQueFecha(cobertores, [{ item_id: 4, quantidade: 30 }, { item_id: 9, quantidade: 5 }]), { quantidade: 50 });
  assert.equal(pedidoQueFecha(cobertores, [{ item_id: 4, quantidade: 80 }]), null, "tudo a caminho: nada aberto");
  assert.equal(pedidoQueFecha({ ...cobertores, status: "sobrando" }, []), null);
  assert.equal(pedidoQueFecha({ ...cobertores, quantidade: null }, []), null, "sem quantidade não há pedido");
  assert.deepEqual(pedidoQueFecha(cobertores, null), { quantidade: 80 }, "a caminho que não carregou conta como nenhum");
  assert.equal(textoConfirmarTirar(cobertores, { quantidade: 50 }), "Tirar Cobertores da lista? O pedido de 50 unidades ao Regional será fechado.");
});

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

// ---------- a tela do estoque ----------
const COLCHOES = { id: 1, nome: "Colchões", grupo: "estrutura_ativos", grupo_nome: "Estrutura e Ativos", unidade: "unidades",
  so_necessidade: false, status: "sobrando", quantidade: 10, atualizado_em: "2026-12-29T10:00:00+00:00" };
const GRUPOS = [{ id: "sustento", nome: "Sustento" }, { id: "estrutura_ativos", nome: "Estrutura e Ativos" }];

// fetch de mentira: `respostas[acao]` é uma lista de [status, dados] usada em ordem; cada chamada fica em `chamadas`.
function comFetch(respostas, corpo) {
  const antes = globalThis.fetch;
  const chamadas = [];
  globalThis.fetch = async (url, opcoes) => {
    const acao = decodeURIComponent(url.split("/").pop());
    chamadas.push({ acao, ...JSON.parse(opcoes.body) });
    const fila = respostas[acao] ?? [];
    if (!fila.length) throw new TypeError("sem resposta de mentira para " + acao);
    const [status, dados] = fila.shift();
    return { ok: status < 400, status, json: async () => dados };
  };
  return Promise.resolve(corpo(chamadas)).finally(() => { globalThis.fetch = antes; });
}

function tela(raiz, { estoque = [COLCHOES], pedidos = [] } = {}) {
  const msg = document.createElement("p");
  msg.hidden = true;  // o #msg da página começa escondido
  raiz.append(msg);
  const caixa = document.createElement("div");
  raiz.append(caixa);
  iniciarEstoque(caixa, { msg, abrigo: { id: 3, nome: "Escola" }, estoque, grupos: GRUPOS, pedidos, saidas: [] });
  const editor = caixa.querySelector(".editor");
  return { caixa, msg, editor, linha: (nome) => caixa.achar((n) => n.tag === "button" && n.getAttribute("class") === "item-linha" && n.textContent.startsWith(nome)) };
}
const campoQtd = (editor) => editor.querySelector("input");
const porId = (raiz, id) => raiz.achar((n) => n.getAttribute("id") === id);

test("o Salvar leva o atualizado_em do item na tela; 409 traz o estoque de novo e reabre o item com a nota", async () => {
  await comDom((raiz) => comFetch({
    atualizar_estoque: [[409, { detail: "Este item mudou em outra tela." }], [200, { ...COLCHOES, quantidade: 4, atualizado_em: "T3" }]],
    estoque_abrigo: [[200, [{ ...COLCHOES, quantidade: 5, atualizado_em: "T2" }]]],
  }, async (chamadas) => {
    const t = tela(raiz);
    await t.linha("Colchões").click().feito;
    assert.equal(campoQtd(t.editor).value, "10");
    await botaoDe(t.editor, "Salvar").click().feito;
    assert.deepEqual(chamadas[0].corpo, { status: "sobrando", quantidade: 10, antes: COLCHOES.atualizado_em });
    assert.equal(chamadas[1].acao, "estoque_abrigo");
    assert.equal(t.editor.hidden, false);
    assert.equal(porId(t.editor, "nota-item").textContent, "Colchões mudou em outra tela. Confira e salve de novo.");
    assert.equal(campoQtd(t.editor).value, "5", "o editor mostra o valor de agora");
    digitar(campoQtd(t.editor), "4");
    await botaoDe(t.editor, "Salvar").click().feito;
    assert.equal(chamadas[2].corpo.antes, "T2", "o segundo Salvar confere a versão nova");
    assert.equal(t.editor.hidden, true);
  }));
});

test("item que não estava na lista vai com antes null", async () => {
  await comDom((raiz) => comFetch({
    sugerir_itens: [[200, { itens: [{ id: 2, nome: "Água", grupo: "sustento", grupo_nome: "Sustento", unidade: "litros", so_necessidade: false }],
      exato: 2, possiveis_duplicados: [] }]],
    atualizar_estoque: [[200, { id: 2, nome: "Água", grupo: "sustento", unidade: "litros", status: "ok", quantidade: null, atualizado_em: "T1" }]],
  }, async (chamadas) => {
    const t = tela(raiz);
    digitar(porId(t.caixa, "busca"), "agua");
    await esperar(300);
    await esperar(0);
    await t.caixa.achar((n) => n.tag === "button" && n.textContent.startsWith("Água")).click().feito;
    await botaoDe(t.editor, "OK").click().feito;
    await botaoDe(t.editor, "Salvar").click().feito;
    const salvo = chamadas.find((c) => c.acao === "atualizar_estoque");
    assert.deepEqual(salvo.corpo, { status: "ok", quantidade: null, antes: null });
  }));
});

test("erro do Salvar aparece junto dos botões, e o campo inválido desliga o Salvar com a dica", async () => {
  await comDom((raiz) => comFetch({ atualizar_estoque: [[0, null]] }, async () => {
    const t = tela(raiz);
    await t.linha("Colchões").click().feito;
    const qtd = campoQtd(t.editor), salvar = botaoDe(t.editor, "Salvar");
    digitar(qtd, "-3");
    assert.equal(salvar.disabled, true);
    assert.equal(porId(t.editor, "dica-quantidade").textContent, "A quantidade precisa ficar entre 0 e 1 bilhão.");
    digitar(qtd, "1.000");
    assert.equal(salvar.disabled, false);
    globalThis.fetch = async () => { throw new TypeError("rede"); };
    await salvar.click().feito;
    const acoes = salvar.pai;
    assert.equal(acoes.nextElementSibling.getAttribute("class"), "erro-campo");
    assert.match(acoes.nextElementSibling.textContent, /resposta|conexão/);
    assert.equal(t.msg.hidden, true, "o aviso do topo fica para a página");
    assert.equal(salvar.disabled, false);
  }));
});

test("Tirar da lista que falha volta a funcionar e mostra o erro junto dos botões", async () => {
  await comDom((raiz) => comFetch({ remover_estoque: [[503, { detail: "Serviço indisponível no momento. Tente de novo." }], [200, { ok: true }]] }, async () => {
    const t = tela(raiz);
    await t.linha("Colchões").click().feito;
    const tirar = botaoDe(t.editor, "Tirar da lista");
    await tirar.click().feito;
    assert.equal(tirar.disabled, false, "o botão volta (e.currentTarget já era null depois do await)");
    assert.equal(tirar.pai.nextElementSibling.textContent, "Serviço indisponível no momento. Tente de novo.");
    await tirar.click().feito;
    assert.equal(t.editor.hidden, true);
    assert.equal(t.caixa.achar((n) => n.tag === "button" && n.textContent.startsWith("Colchões")), null);
  }));
});

test("Tirar da lista com pedido aberto pede confirmação com o pedido que fecha", async () => {
  await comDom((raiz) => comFetch({ remover_estoque: [[200, { ok: true }]] }, async (chamadas) => {
    const t = tela(raiz, { estoque: [{ ...COLCHOES, status: "urgente", quantidade: 50 }], pedidos: [] });
    await t.linha("Colchões").click().feito;
    await botaoDe(t.editor, "Tirar da lista").click().feito;
    assert.equal(chamadas.length, 0, "o primeiro toque só abre a confirmação");
    const caixa = t.editor.querySelector(".regional-confirmar");
    assert.equal(caixa.hidden, false);
    assert.equal(caixa.querySelector("p").textContent, "Tirar Colchões da lista? O pedido de 50 unidades ao Regional será fechado.");
    await botaoDe(caixa, "Tirar e fechar o pedido").click().feito;
    assert.equal(chamadas[0].acao, "remover_estoque");
    assert.equal(t.editor.hidden, true);
  }));
});

test("Enter no campo salva; Esc fecha o editor e devolve o foco ao item", async () => {
  await comDom((raiz) => comFetch({ atualizar_estoque: [[200, { ...COLCHOES, quantidade: 12, atualizado_em: "T2" }]] }, async (chamadas) => {
    const t = tela(raiz);
    const linha = t.linha("Colchões");
    linha.focus();
    await linha.click().feito;
    assert.equal(campoQtd(t.editor).getAttribute("enterkeyhint"), "done");
    const esc = tecla(campoQtd(t.editor), "Escape");
    assert.equal(esc.defaultPrevented, true);
    assert.equal(t.editor.hidden, true);
    assert.equal(document.activeElement, linha);
    await linha.click().feito;
    digitar(campoQtd(t.editor), "12");
    const e = tecla(campoQtd(t.editor), "Enter");
    await e.feito;
    await esperar(0);
    assert.equal(chamadas[0].corpo.quantidade, 12);
  }));
});
