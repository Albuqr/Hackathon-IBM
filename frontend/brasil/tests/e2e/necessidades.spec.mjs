// E2E das Necessidades do Regional (ADR 0021), no molde de envio.spec.mjs: mesmos servidores, e o banco recém-criado por
// `python -m middleware.brasil.semear_teste`. Os passos seguem em ordem.
// Rodar: BASE_URL=http://127.0.0.1:5000 node --test --test-concurrency=1 frontend/brasil/tests/e2e/necessidades.spec.mjs
// FOTOS=pasta guarda uma captura de cada tela.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const BASE = process.env.BASE_URL || "http://localhost:5000";
const CELULAR = { width: 390, height: 844 }, COMPUTADOR = { width: 1280, height: 900 };
// JANELA="x,y" abre o navegador visível nesse ponto da área de trabalho
const JANELA = process.env.JANELA;
let browser;
before(async () => { browser = await chromium.launch(JANELA ? { headless: false, args: [`--window-position=${JANELA}`] } : {}); });
after(async () => { await browser?.close(); });

async function entrar(perfil, caminho, viewport = CELULAR, tema = "light") {
  const page = await (await browser.newContext({ viewport, colorScheme: tema })).newPage();
  page.setDefaultTimeout(10000);
  page.erros = [];
  page.on("pageerror", (e) => page.erros.push(String(e)));
  await page.goto(`${BASE}/brasil/dev-login/${perfil}`);
  await page.evaluate((t) => localStorage.setItem("br-tema", t), tema);
  await page.goto(BASE + caminho);
  return page;
}
const foto = (page, nome) => (process.env.FOTOS ? page.screenshot({ path: `${process.env.FOTOS}/${nome}.png` }) : null);
const toast = (page, texto) => page.locator(".toast", { hasText: texto }).last().waitFor();
const TELA = "/brasil/regional/necessidades";
async function abrir(viewport, tema) {
  const page = await entrar("regional", TELA, viewport, tema);
  await page.waitForSelector(".necessidades tbody tr");
  return page;
}
const semRolagemLateral = (page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth
  && [...document.querySelectorAll(".rolagem, .gaveta[open]")].every((n) => n.scrollWidth <= n.clientWidth));

for (const [nome, viewport] of [["computador", COMPUTADOR], ["celular", CELULAR]]) {
  for (const tema of ["light", "dark"]) {
    test(`a lista e a gaveta cabem na tela: ${nome}, ${tema}`, async () => {
      const page = await abrir(viewport, tema);
      assert.ok(await semRolagemLateral(page), "a lista rola de lado");
      await foto(page, `n-lista-${nome}-${tema}`);
      const linha = page.locator(".necessidades tbody tr", { hasText: "km)" }).first();
      await linha.locator("button").click();
      await page.waitForSelector(".gaveta[open]");
      assert.ok(await semRolagemLateral(page), "a gaveta rola de lado");
      const baixos = await page.locator(":is(.gaveta, #necessidades) :is(button, input):visible").evaluateAll((ns) =>
        ns.filter((n) => n.getBoundingClientRect().height < 44).map((n) => n.textContent || n.type));
      assert.deepEqual(baixos, []);
      await foto(page, `n-gaveta-${nome}-${tema}`);
      await page.keyboard.press("Escape");
      assert.equal(await page.locator(".gaveta[open]").count(), 0);
      assert.match(await page.evaluate(() => document.activeElement.id), /^pedido-/);  // o foco volta à linha
      assert.deepEqual(page.erros, []);
    });
  }
}

test("manda de uma origem e de um doador de uma vez, e o resto continua aberto", async () => {
  const page = await abrir(COMPUTADOR);
  const linha = page.locator(".necessidades tbody tr", { hasText: "km)" }).first();
  const id = await linha.locator("button").getAttribute("id");
  const envios = await page.locator("[id^=envio-]").count();
  await linha.locator("button").click();
  const gaveta = page.locator(".gaveta");
  const quantidades = gaveta.locator("input[type=number]");
  for (const q of await quantidades.all()) await q.fill("0");
  assert.equal(await gaveta.getByRole("button", { name: "Mandar", exact: true }).isDisabled(), true);
  await quantidades.first().fill("1");
  await gaveta.getByRole("button", { name: "Doador", exact: true }).click();
  await quantidades.last().fill("0.5");
  assert.equal(await gaveta.getByRole("button", { name: "Mandar", exact: true }).isDisabled(), true);  // falta o nome
  await gaveta.getByLabel("Nome do doador ou órgão").fill("Defesa Civil Fictícia");
  await gaveta.getByRole("button", { name: "Mandar", exact: true }).click();
  assert.match(await gaveta.locator(".regional-confirmar:visible").textContent(), /Defesa Civil Fictícia\? Continua aberto/);
  await foto(page, "n-confirmar");
  await gaveta.getByRole("button", { name: "Confirmar envio" }).click();
  await toast(page, "Enviado para");
  await page.waitForSelector(".gaveta:not([open])", { state: "attached" });
  await page.waitForFunction((n) => document.querySelectorAll("[id^=envio-]").length === n, envios + 2);
  assert.equal(await page.evaluate(() => document.activeElement.id), id);
  assert.deepEqual(page.erros, []);
});

test("um pedido que mudou em outra tela avisa e não deixa a gaveta velha", async () => {
  const page = await abrir(COMPUTADOR), outra = await abrir(COMPUTADOR);
  const botao = page.locator(".necessidades tbody tr", { hasText: "km)" }).first().locator("button");
  const id = await botao.getAttribute("id");
  await botao.click();
  await outra.locator(`#${id}`).click();
  // na outra tela o pedido inteiro sai por um doador
  for (const q of await outra.locator(".gaveta input[type=number]").all()) await q.fill("0");
  await outra.locator(".gaveta").getByRole("button", { name: "Doador", exact: true }).click();
  await outra.getByLabel("Nome do doador ou órgão").fill("Doador Fictício");
  await outra.locator(".gaveta").getByRole("button", { name: "Mandar", exact: true }).click();
  await outra.getByRole("button", { name: "Confirmar envio" }).click();
  await toast(outra, "Enviado para");
  await page.locator(".gaveta").getByRole("button", { name: "Mandar", exact: true }).click();
  await page.getByRole("button", { name: "Confirmar envio" }).click();
  await page.locator("#msg", { hasText: "mudou em outra tela" }).waitFor();
  assert.equal(await page.locator(".gaveta[open]").count(), 0);
  assert.equal(await page.locator(`#${id}`).count(), 0);
});

test("cancela um envio em curso com motivo", async () => {
  const page = await abrir(CELULAR);
  const envio = page.locator("[id^=envio-]").first(), id = await envio.getAttribute("id");
  await envio.getByRole("button", { name: /^Cancelar envio/ }).click();
  await envio.getByLabel("Motivo").fill("Teste fictício");
  await envio.getByRole("button", { name: /^Confirmar cancelamento/ }).click();
  await toast(page, "Envio cancelado");
  await page.waitForFunction((x) => !document.getElementById(x), id);
});

test("o que falta sem pedido aparece à parte e leva ao lugar", async () => {
  const page = await abrir(CELULAR);
  const secao = page.locator("section", { has: page.locator("#t-sem-pedido") });
  await secao.scrollIntoViewIfNeeded();
  await foto(page, "n-sem-pedido");
  assert.ok(await secao.locator(".sem-pedido-itens li").count() > 0);
  await secao.getByRole("link").first().click();
  await page.waitForURL(/\/brasil\/(regional\/abrigos|centros)\/\d+/);
  assert.deepEqual(page.erros, []);
});

test("conta e pede no abrigo sem gestor", async () => {
  const page = await abrir(CELULAR);
  await page.getByRole("button", { name: /^Contar e pedir/ }).first().click();
  const item = page.locator(".sem-contagem-item", { has: page.getByLabel("Quanto tem no abrigo") }).first();
  await item.getByLabel("Quanto tem no abrigo").fill("0");
  await item.getByRole("button", { name: /^Salvar contagem/ }).click();
  await toast(page, "contagem salva");
  await item.getByLabel("Quanto pedir").fill("7");
  await item.getByRole("button", { name: /^Pedir/ }).click();
  await toast(page, "pedido feito");
  assert.match(await item.textContent(), /Pedido: 7/);
  assert.ok(await semRolagemLateral(page), "a gaveta rola de lado");
  await foto(page, "n-contar");
  await page.locator(".gaveta").getByRole("button", { name: "Fechar" }).click();
  await page.locator(".necessidades tbody tr", { hasText: /^.*7 / }).first().waitFor();
  assert.deepEqual(page.erros, []);
});
