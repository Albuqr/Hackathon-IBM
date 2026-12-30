// Mapa da tela "Meu abrigo" (frontend/brasil/static/abrigo.js). Rodar: node --test frontend/brasil/tests/abrigo.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { ZOOM, opcoesDoMapa, marcas, rotuloCrise, distanciaKm, crisesPerto, opcoesContorno, criseNoPonto,
  municipioNoPonto, alvoDoPonteiro, capacidadeValida, DICA_CAPACIDADE, precisaConfirmarAoSalvar, vistoAoAbrir,
  iniciarCadastro } from "../static/abrigo.js";
import { lerNumero } from "../static/cliente.js";
import { estiloMun } from "../static/camadas.js";

const ABRIGO = { id: 4, nome: "Ginásio Fictício", lat: -30.0346, lon: -51.2177 };
const LIMITES = [[-30.1244, -51.3216], [-29.9448, -51.1138]];
const CHUVA = { id: "c1", title: "Chuva fictícia", lat: -30.03, lon: -51.22, severity: 4, crisis_type: "meteorological", verificacao: "verificada" };
const NOTICIA = { id: "c2", title: "Notícia fictícia", lat: -30.05, lon: -51.18, severity: 2, crisis_type: "hydrological", verificacao: "nao_verificada" };

test("mapa centrado no abrigo, zoom 11 (mínimo 10, máximo 12 como o Mapa) e preso aos limites que a API mandou", () => {
  assert.deepEqual(ZOOM, { inicial: 11, minimo: 10, maximo: 12 });
  const o = opcoesDoMapa({ abrigo: ABRIGO, limites: LIMITES });
  assert.deepEqual(o.center, [ABRIGO.lat, ABRIGO.lon]);
  assert.equal(o.zoom, 11);
  assert.equal(o.minZoom, 10);
  assert.equal(o.maxZoom, 12);
  assert.deepEqual(o.maxBounds, LIMITES);
  assert.equal(o.maxBoundsViscosity, 1);
  assert.notEqual(o.scrollWheelZoom, false, "a roda do mouse aproxima e afasta");
});

test("um só abrigo, por cima de tudo; as crises embaixo, a menos grave primeiro", () => {
  const m = marcas({ abrigo: ABRIGO, crises: [CHUVA, NOTICIA] });
  assert.equal(m.filter((x) => x.abrigo).length, 1);
  assert.deepEqual(m.at(-1), { lat: ABRIGO.lat, lon: ABRIGO.lon, abrigo: true, rotulo: "Ginásio Fictício" });
  assert.deepEqual(m.slice(0, 2).map((x) => x.rotulo), ["Crise: Notícia fictícia (sev 2)", "Crise: Chuva fictícia (sev 4)"]);
  assert.deepEqual(m.slice(0, 2).map((x) => [x.grupo, x.tracejada]), [["hidrologico", true], ["meteorologico", false]]);
});

test("sem crises perto: só o abrigo", () => {
  assert.equal(marcas({ abrigo: ABRIGO, crises: [] }).length, 1);
});

test("modo Pixels: as crises viram pixels, então o único marcador é o abrigo", () => {
  assert.deepEqual(marcas({ abrigo: ABRIGO, crises: [CHUVA, NOTICIA] }, { pixels: true }),
    [{ lat: ABRIGO.lat, lon: ABRIGO.lon, abrigo: true, rotulo: "Ginásio Fictício" }]);
});

test("rótulo da crise: 'Crise: <nome> (sev N)', com a severidade arredondada entre 1 e 5", () => {
  assert.equal(rotuloCrise({ title: "Chuva", severity: 3.6 }), "Crise: Chuva (sev 4)");
  assert.equal(rotuloCrise({ title: "Chuva", severity: 9 }), "Crise: Chuva (sev 5)");
  assert.equal(rotuloCrise({ title: "Chuva", severity: null }), "Crise: Chuva (sev 1)");
});

test("distância em km entre dois pontos (haversine)", () => {
  assert.equal(distanciaKm({ lat: 0, lon: 0 }, { lat: 0, lon: 0 }), 0);
  assert.ok(Math.abs(distanciaKm({ lat: 0, lon: 0 }, { lat: 1, lon: 0 }) - 111.19) < 0.05);
  // Porto Alegre → Canoas, ~13 km
  assert.ok(Math.abs(distanciaKm({ lat: -30.0346, lon: -51.2177 }, { lat: -29.9177, lon: -51.1836 }) - 13.4) < 0.2);
});

test("crises perto: só até 10 km, da mais perto para a mais longe, com a distância em uma casa", () => {
  const quina = { ...CHUVA, id: "c3", title: "Na quina da caixa", lat: -29.9448, lon: -51.1138 };  // ~14 km
  const lista = crisesPerto({ abrigo: ABRIGO, crises: [NOTICIA, quina, CHUVA] });
  assert.deepEqual(lista.map((c) => c.texto), ["Chuva fictícia · sev 4 · 0,6 km", "Notícia fictícia · sev 2 · 4,0 km"]);
  assert.deepEqual(crisesPerto({ abrigo: ABRIGO, crises: [quina] }), []);
});

test("no modo Pixels os municípios viram só contorno, um pouco mais forte que no modo Municípios; a UF mais forte ainda", () => {
  const cores = { mun: "#f6f3ec", munTraco: "#d3cdbf", contorno: "#a39b8b", uf: "#8b938e" };
  const o = opcoesContorno(() => cores);
  const mun = o.mun.style(), uf = o.uf.style(), antes = estiloMun(cores);
  for (const c of [o.mun, o.uf]) {
    assert.equal(c.interactive, false, "sem hover: não esconde o nome da crise nas células acesas");
    assert.equal(c.pane, "contornos");
    assert.equal(c.style().fill, false);
  }
  assert.equal(mun.color, cores.contorno);
  assert.notEqual(mun.color, antes.color);
  assert.ok(mun.weight > antes.weight);
  assert.ok(mun.opacity >= antes.opacity);
  assert.equal(uf.color, cores.uf);
  assert.ok(uf.weight > mun.weight);
});

test("modo Pixels: o ponto do mouse acha a crise da célula acesa embaixo dele, em qualquer canto da célula", () => {
  // grade 3×2 de 7 px, deslocada 2 px para a esquerda; só a célula (1,1) está acesa, pela crise c1
  const vista = { grade: { cols: 3, lins: 2 }, gx0: -2, gy0: 0, foco: Int32Array.from([-1, -1, -1, -1, 0, -1]), focos: [{ id: "c1" }] };
  const crises = [NOTICIA, CHUVA];
  assert.equal(criseNoPonto(vista, crises, { x: 5, y: 7 }), CHUVA);    // canto de cima à esquerda da célula
  assert.equal(criseNoPonto(vista, crises, { x: 11.9, y: 13.9 }), CHUVA);
  assert.equal(criseNoPonto(vista, crises, { x: 4.9, y: 10 }), null);  // célula vizinha, apagada
  assert.equal(criseNoPonto(vista, crises, { x: -3, y: 3 }), null);    // fora da grade
  assert.equal(criseNoPonto(vista, crises, { x: 30, y: 3 }), null);
  assert.equal(criseNoPonto(null, crises, { x: 5, y: 7 }), null);      // modo desligado
});

// dois municípios vizinhos fictícios: um quadrado com um buraco (outro município dentro) e um multipolígono
const QUADRADO = { type: "Feature", properties: { nome: "Quadrado Fictício", uf: "RS" },
  geometry: { type: "Polygon", coordinates: [[[-51.3, -30.1], [-51.1, -30.1], [-51.1, -29.9], [-51.3, -29.9], [-51.3, -30.1]],
    [[-51.22, -30.02], [-51.18, -30.02], [-51.18, -29.98], [-51.22, -29.98], [-51.22, -30.02]]] } };
const MIOLO = { type: "Feature", properties: { nome: "Miolo Fictício", uf: "RS" },
  geometry: { type: "MultiPolygon", coordinates: [[[[-51.22, -30.02], [-51.18, -30.02], [-51.18, -29.98], [-51.22, -29.98], [-51.22, -30.02]]],
    [[[-51.0, -30.1], [-50.9, -30.1], [-50.9, -30.0], [-51.0, -30.1]]]] } };

test("modo Pixels: o município sob o mouse, com buraco e multipolígono; fora da malha, nenhum", () => {
  const feicoes = [QUADRADO, MIOLO];
  assert.equal(municipioNoPonto(feicoes, { lat: -30.05, lon: -51.25 }), QUADRADO);
  assert.equal(municipioNoPonto(feicoes, { lat: -30.0, lon: -51.2 }), MIOLO);       // no buraco do quadrado
  assert.equal(municipioNoPonto(feicoes, { lat: -30.08, lon: -50.95 }), MIOLO);     // segunda parte do multipolígono
  assert.equal(municipioNoPonto(feicoes, { lat: -30.05, lon: -51.05 }), null);      // entre os dois
  assert.equal(municipioNoPonto(feicoes, { lat: -29.5, lon: -51.25 }), null);
});

test("modo Pixels: a dica é do abrigo em cima dele, da crise na célula acesa e, no resto, do município", () => {
  // com o mouse, a dica do abrigo é a do próprio marcador; no toque ela fecha sozinha, então vale a nossa
  assert.deepEqual(alvoDoPonteiro({ sobreAbrigo: true, abrigo: ABRIGO, crise: CHUVA, municipio: QUADRADO }), { tipo: "abrigo" });
  assert.deepEqual(alvoDoPonteiro({ sobreAbrigo: true, abrigo: ABRIGO, toque: true, crise: CHUVA, municipio: QUADRADO }),
    { tipo: "abrigo", texto: "Ginásio Fictício" });
  assert.deepEqual(alvoDoPonteiro({ sobreAbrigo: false, crise: CHUVA, municipio: QUADRADO }),
    { tipo: "crise", texto: rotuloCrise(CHUVA) });
  assert.deepEqual(alvoDoPonteiro({ sobreAbrigo: false, crise: null, municipio: QUADRADO }),
    { tipo: "municipio", texto: "Quadrado Fictício · RS", municipio: QUADRADO });
  assert.deepEqual(alvoDoPonteiro({ sobreAbrigo: false, crise: null, municipio: null }), { tipo: null });
});

// ---------- cadastro: capacidade, confirmação do Salvar e o "antes" ----------
test("capacidade: inteiro de 1 a 100.000, lido em português; o resto mostra a dica", () => {
  const casos = { "0": false, "1": true, "100000": true, "100.000": true, "100001": false, "1,5": false, "-5": false, abc: false, "": false };
  for (const [texto, ok] of Object.entries(casos)) assert.equal(capacidadeValida(lerNumero(texto)), ok, texto);
  assert.equal(DICA_CAPACIDADE, "A capacidade vai de 1 a 100.000 pessoas.");
});

const SENSIVEL = { id: 7, sensivel: true, municipio: "Porto Alegre", uf: "RS" };
const rascunho = (extra = {}) => ({ sensivel: true, lugar: { municipio: "Porto Alegre", uf: "RS" }, ...extra });

test("Salvar pede confirmação quando o abrigo deixa de ser sensível ou muda de município (a aprovação cai)", () => {
  assert.equal(precisaConfirmarAoSalvar(SENSIVEL, rascunho({ sensivel: false })), true);
  assert.equal(precisaConfirmarAoSalvar(SENSIVEL, rascunho({ lugar: { municipio: "Canoas", uf: "RS" } })), true);
  assert.equal(precisaConfirmarAoSalvar(SENSIVEL, rascunho({ lugar: { municipio: "Porto Alegre", uf: "SP" } })), true);
});

test("Salvar segue direto ao mudar só o endereço no mesmo município, e no abrigo comum", () => {
  assert.equal(precisaConfirmarAoSalvar(SENSIVEL, rascunho({ endereco: "Outra rua, 2" })), false);
  const comum = { ...SENSIVEL, sensivel: false };
  assert.equal(precisaConfirmarAoSalvar(comum, rascunho({ sensivel: false, lugar: { municipio: "Canoas", uf: "RS" } })), false);
  assert.equal(precisaConfirmarAoSalvar(comum, rascunho({ sensivel: true })), false, "marcar Sensível pede aprovação, mas não derruba nada");
  assert.equal(precisaConfirmarAoSalvar(null, rascunho({ sensivel: false })), false, "criar não confirma");
});

test("o antes da edição é o abrigo como a tela o carregou, com as crises em ordem", () => {
  const editar = { id: 7, nome: "Ginásio", endereco: null, lat: -30, lon: -51, capacidade: 80, tipo: "temporario", ativo: true,
    sensivel: false, municipio: "Porto Alegre", uf: "RS", crises: [{ id: "b" }, { id: "a" }] };
  assert.deepEqual(vistoAoAbrir(editar), { nome: "Ginásio", endereco: null, lat: -30, lon: -51, capacidade: 80, tipo: "temporario",
    ativo: true, sensivel: false, crises: ["a", "b"] });
});

// ---------- cadastro na tela: o Salvar da edição, num DOM de mentira com fetch de mentira ----------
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
const botaoDe = (raiz, rotulo) => raiz.achar((n) => n.tag === "button" && n.textContent === rotulo);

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

// protegerSaida() escuta o beforeunload da janela: aqui, uma janela de mentira (o Node não tem addEventListener global).
async function semJanela(corpo) {
  const antes = { add: globalThis.addEventListener, remove: globalThis.removeEventListener };
  globalThis.addEventListener = () => {};
  globalThis.removeEventListener = () => {};
  try { await corpo(); } finally { globalThis.addEventListener = antes.add; globalThis.removeEventListener = antes.remove; }
}

// fetch de mentira: `respostas` é uma lista de [status, dados] usada em ordem; cada chamada fica em `chamadas`.
function comFetch(respostas, corpo) {
  const antes = globalThis.fetch;
  const chamadas = [];
  globalThis.fetch = async (url, opcoes) => {
    chamadas.push({ acao: decodeURIComponent(url.split("/").pop()), ...JSON.parse(opcoes.body) });
    const [status, dados] = respostas.shift();
    return { ok: status < 400, status, json: async () => dados };
  };
  return Promise.resolve(corpo(chamadas)).finally(() => { globalThis.fetch = antes; });
}

const EDITAR = { id: 14, nome: "Ginásio Fictício", tipo: "temporario", endereco: "Rua de Teste, 1", lat: -29.9177, lon: -51.1836,
  municipio: "Canoas", uf: "RS", capacidade: 40, ativo: true, sensivel: false,
  crises: [{ id: "c2", title: "Chuva fictícia", uf: "RS" }, { id: "c1", title: "Cheia fictícia", uf: "RS" }] };

function telaEditar(raiz) {
  const msg = document.createElement("p");
  msg.hidden = true;  // o #msg da página começa escondido
  const caixa = document.createElement("div");
  raiz.append(msg, caixa);
  iniciarCadastro(caixa, { msg, editar: EDITAR, painel: "/p" });
  const salvar = botaoDe(caixa, "Salvar alterações");
  return { msg, salvar, acoes: salvar.parentNode, erro: () => {
    const p = salvar.parentNode.nextElementSibling;
    return p && p.getAttribute("data-erro-perto") !== null ? p : null;
  } };
}

test("Salvar da edição leva o abrigo como a tela o carregou (antes), e o erro fica junto do botão, que volta ligado", async () => {
  await semJanela(() => comDom((raiz) => comFetch([[503, null], [409, { detail: "Este abrigo mudou em outra tela. Recarregue para ver o que mudou." }]],
    async (chamadas) => {
      const t = telaEditar(raiz);
      await t.salvar.click().feito;
      assert.equal(chamadas[0].acao, "editar_abrigo");
      assert.deepEqual(chamadas[0].p, { abrigo_id: 14 });
      assert.deepEqual(chamadas[0].corpo.antes, vistoAoAbrir(EDITAR));
      assert.equal(t.erro()?.textContent, "Serviço indisponível no momento. Tente de novo.");
      assert.equal(t.erro().getAttribute("role"), "alert");
      assert.equal(t.msg.hidden, true, "o aviso do topo fica fora da vista no celular: o erro vai junto do botão");
      assert.equal(t.salvar.disabled, false);
      assert.equal(t.salvar.textContent, "Salvar alterações");
      const outra = t.salvar.click();
      assert.equal(t.erro(), null, "a nova tentativa tira o erro velho");
      assert.equal(t.salvar.disabled, true);
      await outra.feito;
      assert.equal(chamadas.length, 2);
      assert.deepEqual(chamadas[1].corpo.antes, vistoAoAbrir(EDITAR));
      assert.equal(t.erro()?.textContent, "Este abrigo mudou em outra tela. Recarregue para ver o que mudou.", "o 409 com a frase da API");
      assert.equal(t.salvar.disabled, false);
    })));
});
