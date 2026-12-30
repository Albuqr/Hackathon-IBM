// Painel do Gestor Regional (frontend/brasil/static/regional.js). Rodar: node --test frontend/brasil/tests/regional.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { textoVisao, podeAssumir, ordenarAbrigos, marcasAbrigos, incluirMunicipio, tirarMunicipio } from "../static/regional.js";
import * as regional from "../static/regional.js";
import { textoItem } from "../static/cliente.js";

const abrigo = (id, nome, extra = {}) => ({ id, nome, lat: -30, lon: -51, verificado: false, necessidades: [], sobras: [],
  visao: { motivo: "cobertura" }, ...extra });
const URGENTE = { nome: "Água", status: "urgente", quantidade: 200, unidade: "litros" };

test("o mapa do painel não sai da malha que a API mandou (fundo); sem fundo, da própria vista", () => {
  const limites = [[-30.4, -51.7], [-29.7, -50.7]], fundo = [[-30.8, -52.2], [-29.3, -50.2]];
  assert.deepEqual(regional.opcoesMapaRegional({ limites, fundo }),
    { zoomSnap: 0.5, maxZoom: regional.ZOOM_MAXIMO_REGIONAL, maxBounds: fundo, maxBoundsViscosity: 1 });
  assert.deepEqual(regional.opcoesMapaRegional({ limites }).maxBounds, limites);
});

test("no zoom máximo, dois abrigos a 100 m (latitude -30) ficam separados por mais que um marcador (22 px)", () => {
  const metrosPorPixel = 156543.03 * Math.cos((30 * Math.PI) / 180) / 2 ** regional.ZOOM_MAXIMO_REGIONAL;
  assert.ok(100 / metrosPorPixel >= 22, `${(100 / metrosPorPixel).toFixed(1)} px`);
});

test("abrigo que chegou fora do fundo: a caixa nova contém o fundo e todos os pontos, com margem", () => {
  const fundo = [[-30.14, -51.42], [-29.66, -50.93]];
  const pontos = [{ lat: -29.65, lon: -50.78 }, { lat: -30, lon: -51.2 }];
  const caixa = regional.caixaComPontos(fundo, pontos);
  const [[sul, oeste], [norte, leste]] = caixa;
  assert.ok(sul <= fundo[0][0] && oeste <= fundo[0][1] && norte >= fundo[1][0] && leste >= fundo[1][1]);
  for (const p of pontos) assert.ok(sul < p.lat && p.lat < norte && oeste < p.lon && p.lon < leste);
  assert.ok(norte >= -29.65 + 0.05 - 1e-9 && leste >= -50.78 + 0.05 - 1e-9, "o ponto novo não fica na borda");
  assert.deepEqual(regional.caixaComPontos(fundo, [{ lat: -30, lon: -51.2 }]), fundo);  // dentro: nada muda
});

test("o motivo do abrigo no painel, com a distância em pt-BR", () => {
  assert.equal(textoVisao({ motivo: "cobertura" }), "Na sua cobertura");
  assert.equal(textoVisao({ motivo: "mais_proximo", km: 20.8, referencia: "Porto Alegre" }), "Mais próximo · 20,8 km de Porto Alegre");
  assert.equal(textoVisao({ motivo: "cobertura", dividido: true, dono: "ninguem" }), "Na sua cobertura · Dividido, ninguém assumiu");
  assert.equal(textoVisao({ motivo: "mais_proximo", km: 11.9, referencia: "Canoas", dividido: true, dono: "voce" }),
    "Mais próximo · 11,9 km de Canoas · Você assumiu");
});

test("assumir só aparece no abrigo dividido que ninguém assumiu", () => {
  assert.equal(podeAssumir(abrigo(1, "A", { visao: { motivo: "cobertura", dividido: true, dono: "ninguem" } })), true);
  assert.equal(podeAssumir(abrigo(1, "A", { visao: { motivo: "cobertura", dividido: true, dono: "voce" } })), false);
  assert.equal(podeAssumir(abrigo(1, "A")), false);
});

test("primeiro quem tem Urgente, depois os não verificados, depois por nome", () => {
  const PRECISA = { ...URGENTE, status: "precisa" };
  const lista = [abrigo(1, "Escola", { verificado: true }), abrigo(2, "Ábaco"), abrigo(3, "Zona", { necessidades: [URGENTE], verificado: true }),
    abrigo(4, "Casa"), abrigo(5, "Barco", { necessidades: [PRECISA], verificado: true })];
  assert.deepEqual(ordenarAbrigos(lista).map((a) => a.nome), ["Zona", "Ábaco", "Casa", "Barco", "Escola"]);  // Precisa não sobe
  assert.deepEqual(lista.map((a) => a.nome), ["Escola", "Ábaco", "Zona", "Casa", "Barco"]);  // não mexe na lista recebida
});

test("item com e sem quantidade", () => {
  assert.equal(textoItem({ ...URGENTE, quantidade: 1200 }), "Água (1.200 litros)");
  assert.equal(textoItem({ nome: "Equipe de saúde", quantidade: null, unidade: "pessoas" }), "Equipe de saúde");
  assert.equal(textoItem({ nome: "Ambulância", quantidade: 1, unidade: "veículos" }), "Ambulância (1 veículo)");
  assert.equal(textoItem({ nome: "Ambulância", quantidade: 2, unidade: "veículos" }), "Ambulância (2 veículos)");
});

test("o mapa só marca abrigo com local", () => {
  assert.deepEqual(marcasAbrigos([abrigo(3, "Com", { verificado: true }), abrigo(4, "Sem", { lat: null, lon: null })]),
    [{ id: 3, lat: -30, lon: -51, rotulo: "Com", verificado: true }]);
});

test("o endereço aparece no cartão e no marcador, sem o município repetido no fim", () => {
  const casa = { endereco: "Rua de Teste, 100 – Porto Alegre", municipio: "Porto Alegre", uf: "RS" };
  assert.equal(regional.textoLocal(casa), "Rua de Teste, 100 · Porto Alegre · RS");
  assert.equal(regional.textoLocal({ ...casa, endereco: "Avenida Fictícia, 200, porto alegre - RS" }), "Avenida Fictícia, 200 · Porto Alegre · RS");
  assert.equal(regional.textoLocal({ ...casa, endereco: "Endereço reservado (teste)" }), "Endereço reservado (teste) · Porto Alegre · RS");
  assert.equal(regional.textoLocal({ ...casa, endereco: null }), "Porto Alegre · RS");  // sensível sem aprovação: sem endereço
  assert.equal(regional.textoLocal({ ...casa, endereco: "  " }), "Porto Alegre · RS");
  assert.equal(regional.textoLocal({}), "");
  assert.deepEqual(marcasAbrigos([abrigo(5, "Ginásio", casa)]).map((m) => m.rotulo), ["Ginásio · Rua de Teste, 100 · Porto Alegre · RS"]);
});

test("'Você cobre': até 8 municípios, os nomes com a UF; mais que isso, a conta (a lista vai à parte)", () => {
  const m = (nome, uf = "RS") => ({ id: nome.length, nome, uf });
  assert.equal(regional.textoCobre([]), "Você ainda não escolheu municípios.");
  assert.equal(regional.textoCobre([m("Canoas")]), "Você cobre Canoas · RS.");
  assert.equal(regional.textoCobre([m("Canoas"), m("Porto Alegre")]), "Você cobre Canoas · RS e Porto Alegre · RS.");
  assert.equal(regional.textoCobre([m("Bom Jesus", "PB"), m("Bom Jesus"), m("Canoas")]), "Você cobre Bom Jesus · PB, Bom Jesus · RS e Canoas · RS.");
  const oito = Array.from({ length: 8 }, (_, i) => m(`M${i}`));
  assert.match(regional.textoCobre(oito), /^Você cobre M0 · RS, .* e M7 · RS\.$/);
  assert.equal(regional.textoCobre([...oito, m("Nove")]), "Você cobre 9 municípios:");
});

test("Abrigos vazio: com municípios, não diz que não há abrigo neles; sem municípios, pede para escolher", () => {
  assert.equal(regional.textoSemAbrigos([{ id: 1 }]), "Nenhum abrigo na sua visão agora. Abrigos novos aparecem aqui sozinhos.");
  assert.equal(regional.textoSemAbrigos([]), "Escolha os municípios que você cobre para ver os abrigos deles.");
});

test("quantidade do Mandar em português: '1.200' é mil e duzentos; o que não é número pede só números", () => {
  const regra = { limite: 800, unidade: "litros", doador: false, nome: "" };
  assert.deepEqual(regional.faltaNoEnvio("1.200", regra), { campo: "quantidade", texto: "O máximo é 800 litros." });
  assert.equal(regional.faltaNoEnvio("1.000", { ...regra, limite: 1500 }), null);
  assert.equal(regional.faltaNoEnvio("12,5", regra), null);
  for (const t of ["abc", "1.5", "1e3", "1,"]) assert.deepEqual(regional.faltaNoEnvio(t, regra), { campo: "quantidade", texto: regional.DICA_NUMERO }, t);
  assert.equal(regional.DICA_NUMERO, "Use só números; vírgula para decimais.");
  assert.deepEqual(regional.faltaNoEnvio("", regra), { campo: "quantidade", texto: "Informe a quantidade." });
  assert.deepEqual(regional.faltaNoEnvio("0", regra), { campo: "quantidade", texto: "Informe a quantidade." });
  assert.deepEqual(regional.faltaNoEnvio("10", { ...regra, doador: true, nome: " " }), { campo: "nome", texto: "Informe o nome do doador ou órgão." });
});

test("pedido que saiu da visão (404): o aviso diz qual e por quê", () => {
  assert.equal(regional.avisoSaiu({ item_nome: "Cobertores", abrigo_nome: "Ginásio Municipal" }),
    "Cobertores de Ginásio Municipal: o pedido saiu da sua lista. Outro Regional assumiu o abrigo, ou ele deixou a sua cobertura.");
});

// ---------- globais de mentira (fetch, document, location...) ----------
function trocarGlobal(nome, valor) {
  const antes = Object.getOwnPropertyDescriptor(globalThis, nome);
  Object.defineProperty(globalThis, nome, { value: valor, configurable: true, writable: true });
  return () => { if (antes) Object.defineProperty(globalThis, nome, antes); else delete globalThis[nome]; };
}
async function comGlobais(trocas, corpo) {
  const desfazer = Object.entries(trocas).map(([k, v]) => trocarGlobal(k, v));
  try { return await corpo(); } finally { for (const d of desfazer.reverse()) d(); }
}
const resposta = (status, corpo) => ({ ok: status >= 200 && status < 300, status,
  json: async () => { if (corpo === undefined) throw new SyntaxError("sem JSON"); return corpo; } });

test("Mandar que falhou sem resposta ou com erro do servidor: confere a lista em vez de reabrir o Confirmar", async () => {
  const { acao } = await import("../static/cliente.js");
  const depoisDe = (fetch) => comGlobais({ fetch, navigator: { onLine: true } }, async () => regional.aposFalhaDoMandar(await acao("pedido_enviar")));
  const conferir = { conferir: true, texto: "Não deu para saber se o envio saiu. Confira a lista antes de mandar de novo." };
  assert.deepEqual(await depoisDe(async () => { throw new TypeError("Failed to fetch"); }), conferir);  // status 0
  for (const status of [500, 502, 503, 504]) assert.deepEqual(await depoisDe(async () => resposta(status, { detail: "fora" })), conferir, status);
  assert.deepEqual(await depoisDe(async () => resposta(502)), conferir, "502 do proxy, sem JSON");
  assert.deepEqual(await depoisDe(async () => resposta(409, { detail: "Este pedido não está aberto" })),
    { conferir: false, texto: "Este pedido não está aberto" });
  const r422 = await depoisDe(async () => resposta(422, { detail: [{ type: "greater_than", loc: ["body", "quantidade"], ctx: { gt: 0 } }] }));
  assert.equal(r422.conferir, false);
  assert.equal(r422.texto, "Quantidade: precisa ser maior que 0.");
});

test("municípios: tirados, lista mudada, confirmação e motivo da sugestão desligada", () => {
  const canoas = { id: 1, nome: "Canoas", uf: "RS" }, poa = { id: 2, nome: "Porto Alegre", uf: "RS" }, esteio = { id: 3, nome: "Esteio", uf: "RS" };
  assert.deepEqual(regional.removidos([canoas, poa], [poa, esteio]), [canoas]);
  assert.deepEqual(regional.removidos([canoas], [canoas, esteio]), []);
  assert.equal(regional.mudou([canoas, poa], [poa, canoas]), false);  // a ordem não conta
  assert.equal(regional.mudou([canoas, poa], [poa]), true);
  assert.equal(regional.mudou([canoas], [canoas, esteio]), true);
  assert.equal(regional.textoConfirmarCobertura([canoas]), "Você vai tirar: Canoas · RS. Os abrigos de proteção aprovados para você ali "
    + "deixam de aparecer, e pôr o município de volta não devolve a aprovação: só o admin aprova de novo.");
  assert.match(regional.textoConfirmarCobertura([canoas, { id: 9, nome: "Bom Jesus", uf: "PB" }]), /^Você vai tirar: Canoas · RS, Bom Jesus · PB\./);
  assert.equal(regional.motivoSugestao([canoas], canoas), "ja_na_lista");
  assert.equal(regional.motivoSugestao([canoas], poa), null);
  const cheia = Array.from({ length: regional.MAXIMO_MUNICIPIOS }, (_, i) => ({ id: 100 + i, nome: `M${i}`, uf: "RS" }));
  assert.equal(regional.motivoSugestao(cheia, poa), "limite");
  assert.equal(regional.motivoSugestao(cheia, cheia[3]), "ja_na_lista");
});

test("incluir não repete e mantém ordem de nome; tirar pelo id", () => {
  const poa = { id: 1, nome: "Porto Alegre", uf: "RS" }, canoas = { id: 2, nome: "Canoas", uf: "RS" };
  const lista = incluirMunicipio(incluirMunicipio([], poa), canoas);
  assert.deepEqual(lista, [canoas, poa]);
  assert.equal(incluirMunicipio(lista, poa), lista);
  assert.deepEqual(tirarMunicipio(lista, 1), [canoas]);
});

// juntarLugares(atuais, novos, ordenar): quem continua fica no lugar que tinha na tela, com os dados novos; quem saiu
// some; quem chegou entra no fim, na ordem de `ordenar` (lista → lista). Sem o terceiro argumento, por nome.
// Abrigos: juntarLugares(atuais, novos, ordenarAbrigos). Centros: juntarLugares(atuais, novos).
test("abrigos: quem continua fica no lugar com dados novos, quem saiu some, quem chegou entra no fim em ordem de abrigos", () => {
  const atuais = [abrigo(3, "Zona"), abrigo(1, "Escola"), abrigo(7, "Sumiu"), abrigo(4, "Casa")];
  const novos = [abrigo(4, "Casa", { verificado: true }), abrigo(5, "Barco", { verificado: true }), abrigo(1, "Escola", { necessidades: [URGENTE] }),
    abrigo(2, "Ábaco"), abrigo(3, "Zona"), abrigo(6, "Dique", { necessidades: [URGENTE], verificado: true })];
  const juntos = regional.juntarLugares(atuais, novos, ordenarAbrigos);
  assert.deepEqual(juntos.map((a) => a.id), [3, 1, 4, 6, 2, 5]);  // 3, 1, 4 como estavam; depois Dique (urgente), Ábaco (sem verificar), Barco
  assert.deepEqual(juntos[1].necessidades, [URGENTE]);
  assert.equal(juntos[2].verificado, true);
});

test("centros: quem chegou entra no fim, por nome, e quem saiu some", () => {
  const centro = (id, nome, extra = {}) => ({ id, nome, ...extra });
  const atuais = [centro(2, "Beta"), centro(1, "Zeta"), centro(9, "Sumiu")];
  const novos = [centro(8, "Omega"), centro(1, "Zeta", { dono: "voce" }), centro(3, "Ágape"), centro(2, "Beta")];
  const juntos = regional.juntarLugares(atuais, novos);
  assert.deepEqual(juntos.map((c) => c.id), [2, 1, 3, 8]);
  assert.equal(juntos[1].dono, "voce");
});

test("juntar lugares não mexe nas listas recebidas, e sem ninguém na tela usa a ordem pedida", () => {
  const novos = [abrigo(1, "Escola", { verificado: true }), abrigo(2, "Ábaco")];
  const copia = structuredClone(novos);
  assert.deepEqual(regional.juntarLugares([], novos, ordenarAbrigos).map((a) => a.id), [2, 1]);
  assert.deepEqual(novos, copia);
});

// ---------- tela de municípios num DOM de mentira (só o que regional.js e cliente.js usam) ----------
// Seletor simples: *, ou tag, .classe e um [atributo] ou [atributo=valor].
function casa(no, seletor) {
  if (seletor === "*") return true;
  const m = seletor.match(/^([a-z0-9]*)((?:\.[\w-]+)*)(?:\[([\w-]+)(?:=([^\]]*))?\])?$/);
  if (!m) throw new Error(`seletor que o DOM de mentira não entende: ${seletor}`);
  const [, tag, classes, attr, valor] = m;
  if (tag && no.tag !== tag) return false;
  const tem = (no.getAttribute("class") ?? "").split(/\s+/);
  if (classes && !classes.split(".").slice(1).every((c) => tem.includes(c))) return false;
  if (attr && (no.getAttribute(attr) === null || (valor !== undefined && no.getAttribute(attr) !== valor))) return false;
  return true;
}
class No {
  constructor(tag) { this.tag = tag; this.attrs = new Map(); this.filhos = []; this.pai = null; this.ouvintes = {}; this.texto = ""; }
  setAttribute(k, v) { this.attrs.set(k, String(v)); }
  getAttribute(k) { return this.attrs.has(k) ? this.attrs.get(k) : null; }
  removeAttribute(k) { this.attrs.delete(k); }
  get id() { return this.getAttribute("id") ?? ""; }
  get className() { return this.getAttribute("class") ?? ""; }
  set className(v) { this.setAttribute("class", v); }
  get hidden() { return this.attrs.has("hidden"); }
  set hidden(v) { if (v) this.attrs.set("hidden", ""); else this.attrs.delete("hidden"); }
  get disabled() { return this.attrs.has("disabled"); }
  set disabled(v) { if (v) this.attrs.set("disabled", ""); else this.attrs.delete("disabled"); }
  get textContent() { return this.texto + this.filhos.map((f) => f.textContent).join(""); }
  set textContent(v) { this.filhos = []; this.texto = String(v); }
  append(...novos) { for (const n of novos) { const no = typeof n === "string" ? textoNo(n) : n; no.remove?.(); no.pai = this; this.filhos.push(no); } }
  replaceChildren(...novos) { for (const f of this.filhos) f.pai = null; this.filhos = []; this.texto = ""; this.append(...novos); }
  after(n) { if (!this.pai) return; n.remove?.(); n.pai = this.pai; this.pai.filhos.splice(this.pai.filhos.indexOf(this) + 1, 0, n); }
  get nextElementSibling() { return this.pai ? this.pai.filhos[this.pai.filhos.indexOf(this) + 1] ?? null : null; }
  remove() { if (this.pai) this.pai.filhos = this.pai.filhos.filter((f) => f !== this); this.pai = null; }
  addEventListener(tipo, f) { (this.ouvintes[tipo] ??= []).push(f); }
  get escondido() { for (let n = this; n; n = n.pai) if (n.hidden) return true; return false; }
  focus(opcoes) { if (!this.disabled && !this.escondido) { document.activeElement = this; this.focoCom = opcoes; } }
  scrollIntoView() {}
  closest(seletor) { for (let n = this; n; n = n.pai) if (n.tag !== "#texto" && casa(n, seletor)) return n; return null; }
  querySelectorAll(seletor) {
    const achados = [];
    const andar = (n) => { for (const f of n.filhos) { if (f.tag !== "#texto" && casa(f, seletor)) achados.push(f); andar(f); } };
    andar(this);
    return achados;
  }
  querySelector(seletor) { return this.querySelectorAll(seletor)[0] ?? null; }
}
const textoNo = (t) => { const n = new No("#texto"); n.texto = t; return n; };
function disparar(alvo, tipo, extra = {}) {
  const e = { type: tipo, target: alvo, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...extra };
  if (tipo === "click" && alvo.disabled) return e;
  for (let n = alvo; n; n = n.pai) for (const f of n.ouvintes[tipo] ?? []) f(e);
  return e;
}
const esperar = (ms = 0) => new Promise((r) => setTimeout(r, ms));

// O encaminhador de mentira: cada ação fica esperando até o teste responder (responder(nome, status, corpo)).
function encaminhador() {
  const fila = [];
  const fetch = (url, opcoes) => new Promise((resolver) => {
    fila.push({ nome: decodeURIComponent(url.split("/").pop()), corpo: JSON.parse(opcoes.body), resolver });
  });
  const responder = async (nome, status, corpo) => {
    const i = fila.findIndex((x) => x.nome === nome);
    assert.ok(i >= 0, `nenhuma chamada de ${nome} esperando`);
    fila.splice(i, 1)[0].resolver(resposta(status, corpo));
    await esperar();
  };
  return { fila, fetch, responder };
}

const CANOAS = { id: 4304606, nome: "Canoas", uf: "RS" }, ESTEIO = { id: 4307708, nome: "Esteio", uf: "RS" };
const POA = { id: 4314902, nome: "Porto Alegre", uf: "RS" };

async function telaDeMunicipios(cobertos, corpo) {
  const api = encaminhador(), saida = [], local = { href: "" };
  const doc = { createElement: (tag) => new No(tag), activeElement: null };
  await comGlobais({ document: doc, fetch: api.fetch, navigator: { onLine: true }, location: local,
    addEventListener: (tipo, f) => { if (tipo === "beforeunload") saida.push(f); }, removeEventListener: () => { saida.length = 0; } }, async () => {
    const raiz = new No("div"), msg = new No("p");
    regional.iniciarMunicipios(raiz, { msg, cobertos, painelUrl: "/brasil/regional" });
    const achar = (pred) => raiz.querySelectorAll("*").find(pred);
    const botao = (texto) => achar((n) => n.tag === "button" && n.textContent === texto && !n.escondido);
    const tela = { raiz, api, local, doc, achar, botao,
      busca: achar((n) => n.tag === "input"), sugestoes: achar((n) => n.getAttribute("id") === "sugestoes"),
      titulo: achar((n) => n.getAttribute("id") === "t-cobertos"),
      status: () => raiz.querySelectorAll("[role=status]").map((n) => n.textContent).filter(Boolean),
      tirar: (m) => achar((n) => n.getAttribute("aria-label") === `Tirar ${m.nome} · ${m.uf}`),
      perguntaAoSair: () => saida.some((f) => { const e = { pediu: false, preventDefault() { this.pediu = true; } }; f(e); return e.pediu; }),
      digitar: async (texto) => { tela.busca.value = texto; disparar(tela.busca, "input"); await esperar(300); } };
    await corpo(tela);
  });
}

test("municípios: o campo é um combobox, e uma linha viva diz quantas sugestões vieram ou que nada veio", () => telaDeMunicipios([CANOAS], async (t) => {
  assert.equal(t.busca.getAttribute("role"), "combobox");
  assert.equal(t.busca.getAttribute("aria-autocomplete"), "list");
  assert.equal(t.busca.getAttribute("aria-expanded"), "false");
  assert.equal(t.sugestoes.getAttribute("role"), "listbox");
  await t.digitar("es");
  await t.api.responder("buscar_municipios", 200, [ESTEIO, { id: 1, nome: "Estrela", uf: "RS" }]);
  assert.equal(t.busca.getAttribute("aria-expanded"), "true");
  assert.ok(t.status().includes("2 municípios encontrados. Use Tab para escolher."));
  assert.deepEqual(t.sugestoes.querySelectorAll("button").map((b) => b.getAttribute("role")), ["option", "option"]);
  await t.digitar("zzzz");
  await t.api.responder("buscar_municipios", 200, []);
  assert.equal(t.busca.getAttribute("aria-expanded"), "false");
  assert.ok(t.status().includes("Nenhum município com esse nome."));
}));

test("municípios: a sugestão desligada diz o motivo (já na lista, ou o limite perto do campo)", async () => {
  await telaDeMunicipios([CANOAS], async (t) => {
    await t.digitar("ca");
    await t.api.responder("buscar_municipios", 200, [CANOAS]);
    const b = t.sugestoes.querySelector("button");
    assert.equal(b.disabled, true);
    assert.equal(b.textContent, "Canoas · RS (já na lista)");
  });
  const cheia = Array.from({ length: regional.MAXIMO_MUNICIPIOS }, (_, i) => ({ id: 100 + i, nome: `Município ${i}`, uf: "RS" }));
  await telaDeMunicipios(cheia, async (t) => {
    await t.digitar("po");
    await t.api.responder("buscar_municipios", 200, [POA]);
    const b = t.sugestoes.querySelector("button");
    const aviso = t.achar((n) => n.getAttribute("id") === b.getAttribute("aria-describedby"));
    assert.equal(b.disabled, true);
    assert.equal(aviso.textContent, "Limite de 200 municípios: tire um para incluir outro.");
    assert.equal(aviso.hidden, false);
  });
});

test("municípios: escolher a sugestão invalida a busca a caminho (a resposta atrasada não redesenha)", () => telaDeMunicipios([], async (t) => {
  await t.digitar("es");
  await t.api.responder("buscar_municipios", 200, [ESTEIO]);
  await t.digitar("est");  // a busca nova sai e fica a caminho
  disparar(t.sugestoes.querySelector("button"), "click");
  await t.api.responder("buscar_municipios", 200, [ESTEIO]);
  assert.equal(t.sugestoes.querySelectorAll("button").length, 0);
  assert.equal(t.busca.value, "");
  assert.ok(t.tirar(ESTEIO), "Esteio entrou na lista");
}));

test("municípios: tirar um chip põe o foco no × seguinte (ou no anterior), sem rolar; a lista vazia, no título", () => telaDeMunicipios([CANOAS, ESTEIO, POA], async (t) => {
  disparar(t.tirar(ESTEIO), "click");
  assert.equal(t.doc.activeElement, t.tirar(POA));
  assert.deepEqual(t.doc.activeElement.focoCom, { preventScroll: true });
  disparar(t.tirar(POA), "click");
  assert.equal(t.doc.activeElement, t.tirar(CANOAS));
  disparar(t.tirar(CANOAS), "click");
  assert.equal(t.doc.activeElement, t.titulo);
  assert.equal(t.titulo.getAttribute("tabindex"), "-1");
  assert.notEqual(t.doc.activeElement, t.busca, "não abre o teclado do celular");
}));

test("municípios: lista mudada e não salva fica marcada, e sair da tela pergunta antes", () => telaDeMunicipios([CANOAS], async (t) => {
  assert.equal(t.titulo.textContent, "Você cobre");
  assert.equal(t.perguntaAoSair(), false);
  await t.digitar("es");
  await t.api.responder("buscar_municipios", 200, [ESTEIO]);
  disparar(t.sugestoes.querySelector("button"), "click");
  assert.equal(t.titulo.textContent, "Sua lista");
  assert.ok(t.status().includes("Mudanças não salvas."));
  assert.equal(t.perguntaAoSair(), true);
  disparar(t.tirar(ESTEIO), "click");  // de volta à lista salva
  assert.equal(t.titulo.textContent, "Você cobre");
  assert.ok(!t.status().includes("Mudanças não salvas."));
  assert.equal(t.perguntaAoSair(), false);
}));

test("municípios: tirar um município pede confirmação com a regra da aprovação; o salvar manda a lista que a tela carregou e trava a tela", () => telaDeMunicipios([CANOAS, POA], async (t) => {
  disparar(t.tirar(CANOAS), "click");
  disparar(t.botao("Salvar municípios"), "click");
  assert.equal(t.api.fila.length, 0, "nada sai antes de confirmar");
  const caixa = t.achar((n) => n.getAttribute("class") === "regional-confirmar");
  assert.equal(caixa.hidden, false);
  assert.match(caixa.textContent, /^Você vai tirar: Canoas · RS\. Os abrigos de proteção aprovados para você ali deixam de aparecer/);
  disparar(t.botao("Confirmar e salvar"), "click");
  const [pedido] = t.api.fila;
  assert.deepEqual(pedido.corpo.corpo, { municipios: [POA.id], antes: [CANOAS.id, POA.id] });
  const lista = t.achar((n) => n.getAttribute("aria-labelledby") === "t-cobertos");
  const secaoBusca = t.achar((n) => n.getAttribute("aria-labelledby") === "t-busca");
  assert.equal(lista.getAttribute("aria-busy"), "true");
  assert.equal(secaoBusca.inert, true);
  assert.ok(t.botao("Salvando…"));
  await t.api.responder("salvar_municipios", 409, { detail: "Sua lista mudou em outra tela. Recarregue para ver a atual." });
  assert.equal(caixa.querySelector("[role=alert]").textContent, "Sua lista mudou em outra tela. Recarregue para ver a atual.");
  assert.equal(lista.getAttribute("aria-busy"), null);
  assert.equal(t.local.href, "", "não saiu da tela");
  disparar(t.botao("Voltar"), "click");
  assert.equal(secaoBusca.inert, false);
  assert.ok(!t.tirar(CANOAS), "a lista digitada fica");
}));

test("municípios: o erro do salvar aparece junto do botão, com o foco nele, e a lista fica; deu certo, vai ao painel", () => telaDeMunicipios([CANOAS], async (t) => {
  await t.digitar("es");
  await t.api.responder("buscar_municipios", 200, [ESTEIO]);
  disparar(t.sugestoes.querySelector("button"), "click");
  const salvar = t.botao("Salvar municípios");
  disparar(salvar, "click");
  assert.equal(salvar.textContent, "Salvando…");
  assert.equal(salvar.disabled, true);
  assert.deepEqual(t.api.fila[0].corpo.corpo, { municipios: [CANOAS.id, ESTEIO.id], antes: [CANOAS.id] });
  await t.api.responder("salvar_municipios", 503);  // sem JSON (proxy)
  const erro = t.achar((n) => n.getAttribute("role") === "alert");
  assert.equal(erro.textContent, "Serviço indisponível no momento. Tente de novo.");
  assert.equal(erro.pai, salvar.pai.pai, "no cartão, logo depois dos botões");
  assert.equal(t.doc.activeElement, salvar);
  assert.equal(salvar.textContent, "Salvar municípios");
  assert.ok(t.tirar(ESTEIO), "a lista digitada fica");
  disparar(salvar, "click");
  await t.api.responder("salvar_municipios", 200, [CANOAS, ESTEIO]);
  assert.equal(t.local.href, "/brasil/regional?salvo=1");
  assert.equal(t.perguntaAoSair(), false, "saindo depois de salvar, não pergunta");
}));

// ---------- cartões do painel: Assumir e Verificar (o erro fica onde a pessoa está) ----------
async function cartoes(corpo) {
  const api = encaminhador(), doc = { createElement: (tag) => new No(tag), activeElement: null, body: new No("body") };
  await comGlobais({ document: doc, fetch: api.fetch, navigator: { onLine: true } }, async () => {
    const msg = new No("p"), saidas = [], trocados = [];
    msg.hidden = true;
    const ctx = { msg, trocar: (x) => trocados.push(x), saiu: async () => { saidas.push(true); } };
    const botao = (raiz, texto) => raiz.querySelectorAll("button").find((b) => b.textContent === texto && !b.escondido);
    await corpo({ api, doc, msg, saidas, trocados, ctx, botao });
  });
}
const DIVIDIDO = { motivo: "cobertura", dividido: true, dono: "ninguem" };
const FORA = "Serviço indisponível no momento. Tente de novo.";

test("Assumir este centro: o erro fica no cartão, o 404 recarrega o painel e o que deu certo troca o centro", () => cartoes(async (t) => {
  const centro = { id: 7, nome: "Centro X", municipio: "Canoas", uf: "RS", ativo: true, necessidades: [], sobras: [], visao: DIVIDIDO };
  const caixa = new No("div");
  regional.desenharCentros(caixa, [centro], t.ctx);
  const art = caixa.querySelector("article");
  assert.equal(art.id, "centro-7");
  const assumir = t.botao(art, "Assumir este centro");
  disparar(assumir, "click");
  assert.equal(assumir.disabled, true);
  assert.deepEqual(t.api.fila[0].corpo.p, { abrigo_id: 7 });
  await t.api.responder("assumir_abrigo", 503);  // sem JSON (proxy)
  const erro = art.querySelector(".acoes").nextElementSibling;
  assert.equal(erro.getAttribute("role"), "alert");
  assert.equal(erro.textContent, FORA);
  assert.equal(erro.pai, art, "no cartão, logo depois dos botões");
  assert.equal(t.msg.hidden, true, "nada no topo da página");
  assert.equal(assumir.disabled, false);
  assert.deepEqual(regional.errosNosCartoes(caixa, null), [erro]);
  disparar(assumir, "click");
  await t.api.responder("assumir_abrigo", 404, { detail: "Abrigo não encontrado" });
  assert.equal(t.saidas.length, 1, "o 404 recarrega o painel");
  assert.equal(t.trocados.length, 0);
  disparar(assumir, "click");
  await t.api.responder("assumir_abrigo", 200, { ...centro, visao: { ...DIVIDIDO, dono: "voce" } });
  assert.deepEqual(regional.errosNosCartoes(caixa), [], "deu certo: o erro sai");
  assert.equal(t.trocados.length, 1);
  assert.equal(t.trocados[0].visao.dono, "voce");
  assert.equal(t.saidas.length, 1);
}));

test("cartão do abrigo: o erro do Assumir fica no cartão; o do Verificar, na caixa, com o foco no Confirmar; o 404 recarrega", () => cartoes(async (t) => {
  const abrigo = { id: 3, nome: "Ginásio", endereco: null, municipio: "Canoas", uf: "RS", verificado: false, sensivel: false,
    ativo: true, presentes: 10, capacidade: 50, necessidades: [], sobras: [], visao: DIVIDIDO };
  const art = regional.cartao(abrigo, t.ctx);
  assert.equal(art.id, "abrigo-3");
  disparar(t.botao(art, "Assumir este abrigo"), "click");
  await t.api.responder("assumir_abrigo", 503);
  const erroAssumir = art.querySelector(".acoes").nextElementSibling;
  assert.equal(erroAssumir.getAttribute("role"), "alert");
  assert.equal(erroAssumir.textContent, FORA);
  assert.equal(t.msg.hidden, true);

  disparar(t.botao(art, "Verificar"), "click");
  const caixa = art.querySelector(".regional-confirmar");
  assert.equal(caixa.hidden, false);
  const confirmar = t.botao(art, "Confirmar verificação");
  disparar(confirmar, "click");
  assert.deepEqual(t.api.fila[0].corpo.p, { abrigo_id: 3 });
  await t.api.responder("verificar_abrigo", 503);
  assert.equal(caixa.querySelector("[role=alert]").textContent, FORA);
  assert.equal(caixa.hidden, false, "a caixa fica aberta");
  assert.equal(t.doc.activeElement, confirmar);
  assert.equal(t.msg.hidden, true, "nada no topo da página");

  disparar(confirmar, "click");
  assert.equal(caixa.querySelector("[role=alert]"), null, "o erro velho sai ao tentar de novo");
  await t.api.responder("verificar_abrigo", 404, { detail: "Abrigo não encontrado" });
  assert.equal(t.saidas.length, 1, "o 404 recarrega o painel");
  assert.equal(caixa.querySelector("[role=alert]"), null);

  disparar(confirmar, "click");
  await t.api.responder("verificar_abrigo", 200, { ...abrigo, verificado: true });
  assert.equal(t.trocados.length, 1);
  assert.equal(t.trocados[0].verificado, true);
}));

test("os erros de ação que ficaram nos cartões (e só eles) são achados para sair na recarga sem novidade", () => cartoes(async () => {
  const abrigos = new No("div"), centros = new No("div");
  const art = new No("article"), confirmar = new No("div");
  confirmar.setAttribute("class", "regional-confirmar");
  const erroCaixa = new No("p");
  erroCaixa.setAttribute("role", "alert");
  confirmar.append(erroCaixa);
  const erroAssumir = new No("p");
  erroAssumir.setAttribute("data-erro-perto", "");
  art.append(erroAssumir, confirmar);
  abrigos.append(art);
  assert.deepEqual(regional.errosNosCartoes(abrigos, centros, null), [erroAssumir]);
}));
