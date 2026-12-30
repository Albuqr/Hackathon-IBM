// E2E rápido das telas do lote 2 (ADR 0017 e 0018), no mesmo molde de app.spec.mjs.
// Pré-requisito: API + frontend com CRISIS_MODO_DEV=1 e BRASIL_DEV_LOGIN=1 e o banco semeado por
// `BRASIL_DB_PATH=… python -m middleware.brasil.semear_teste` (semear antes de cada rodada).
// Rodar: BASE_URL=http://127.0.0.1:5000 node --test --test-concurrency=1 frontend/brasil/tests/e2e/lote2.spec.mjs
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const BASE = process.env.BASE_URL || "http://localhost:5000";
let browser;
before(async () => { browser = await chromium.launch(); });
after(async () => { await browser?.close(); });

async function entrar(perfil, url) {
  const page = await (await browser.newContext()).newPage();
  await page.goto(`${BASE}/brasil/dev-login/${perfil}`);
  await page.goto(BASE + url);
  return page;
}

test("ONG vê o abrigo sem gestor em destaque, com contagens sem número pequeno", async () => {
  const page = await entrar("ong", "/brasil/ong/abrigos");
  await page.waitForSelector("#abrigos .icone-status.urgente");
  assert.match(await page.textContent("#aviso-sem-gestor"), /1 abrigo sem gestor/);
  const lista = await page.textContent("#abrigos");
  assert.match(lista, /Abrigo da ONG Sem Gestor de Teste/);
  assert.match(lista, /menos de 5/);
  assert.doesNotMatch(lista, /Joana|Fictícia Reis/);  // nunca nomes de pessoas
});

test("ONG 2 não vê os abrigos da ONG", async () => {
  const page = await entrar("ong2", "/brasil/ong/abrigos");
  await page.waitForSelector("#abrigos .icone-status.urgente");
  const lista = await page.textContent("#abrigos");
  assert.match(lista, /Abrigo da Segunda ONG de Teste/);
  assert.doesNotMatch(lista, /Abrigo da ONG Sem Gestor de Teste|Ginásio Municipal de Teste/);
});

test("Regional busca por palavras inteiras e vê o aviso do abrigo de proteção", async () => {
  const page = await entrar("regional", "/brasil/regional/busca");
  await page.fill("#busca-nome", "reis joana");
  await page.click("#busca-botao");
  await page.waitForSelector("#busca-resultado .pessoas-achadas");
  const r = await page.textContent("#busca-resultado");
  assert.match(r, /Joana Fictícia Reis/);
  assert.match(r, /não informe o local a quem procura/);
  assert.equal(new URL(page.url()).search, "");  // o nome nunca vai para a URL
});

test("Regional 2, sem aprovação do abrigo de proteção, não acha a pessoa", async () => {
  const page = await entrar("regional2", "/brasil/regional/busca");
  await page.fill("#busca-nome", "reis joana");
  await page.click("#busca-botao");
  await page.waitForFunction(() => document.querySelector("#busca-resultado")?.textContent.trim());
  assert.doesNotMatch(await page.textContent("#busca-resultado"), /Joana Fictícia Reis/);
});

test("gestor abre o convite da ONG pelo código", async () => {
  const page = await entrar("gestor", "/brasil/convite");
  await page.fill("#convite input", "7KQM-2WXP-4DNF");
  await page.click("#convite button");
  await page.waitForFunction(() => /Abrigo da ONG Sem Gestor de Teste/.test(document.querySelector("#convite").textContent));
  assert.match(await page.textContent("#convite"), /ONG Brasil Solidário/);
});
