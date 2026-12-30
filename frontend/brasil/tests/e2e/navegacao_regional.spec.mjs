// E2E do menu do Regional, das listas, da página do abrigo e do mapa, no molde de necessidades.spec.mjs.
// Rodar: BASE_URL=http://127.0.0.1:5000 node --test --test-concurrency=1 frontend/brasil/tests/e2e/navegacao_regional.spec.mjs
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
const semRolagemLateral = (page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth
  && [...document.querySelectorAll(".rolagem")].every((n) => n.scrollWidth <= n.clientWidth));
const baixos = (page) => page.locator(":is(.menu-lateral, .menu, .abas, .regional-pagina) :is(a, button):visible").evaluateAll((ns) =>
  ns.filter((n) => n.getBoundingClientRect().height < 44).map((n) => n.textContent));

for (const [nome, viewport] of [["computador", COMPUTADOR], ["celular", CELULAR]]) {
  for (const tema of ["light", "dark"]) {
    test(`do menu ao abrigo: ${nome}, ${tema}`, async () => {
      const page = await entrar("regional", "/brasil/regional", viewport, tema);
      await page.waitForURL("**/regional/necessidades");
      const menu = nome === "celular" ? page.locator("#menu") : page.locator(".menu-lateral");
      const ir = async (texto) => { if (nome === "celular") await page.click("#menu-botao"); await menu.getByRole("link", { name: texto, exact: true }).click(); };
      await ir("Abrigos");
      await page.waitForSelector("a.regional-abrigo");
      if (nome === "celular") assert.equal(await menu.isVisible(), false);  // o menu fecha
      assert.ok(await semRolagemLateral(page), "a lista rola de lado");
      await foto(page, `v-abrigos-${nome}-${tema}`);
      await page.locator("a.regional-abrigo", { hasText: "Ginásio da Escola Estadual Fictícia" }).click();
      await page.waitForSelector(".itens-leitura .item-cartao");
      assert.ok(await semRolagemLateral(page), "a página do abrigo rola de lado");
      assert.deepEqual(await baixos(page), []);
      await foto(page, `v-abrigo-${nome}-${tema}`);
      await ir("Mapa");
      await page.waitForSelector(".leaflet-container .marca-abrigo");
      assert.ok(await page.locator(".leaflet-container .marca-status.urgente").count() > 0, "sem abrigo Urgente no mapa");
      assert.ok(await page.locator(".leaflet-container .linha-envio.aguardando").count() > 0, "sem a linha do envio");
      assert.ok(await semRolagemLateral(page), "o mapa rola de lado");
      await foto(page, `v-mapa-${nome}-${tema}`);
      await page.locator(".leaflet-container .marca-abrigo").first().focus();
      await page.keyboard.press("Enter");  // pelo teclado: no celular um marcador pode ficar embaixo de outro
      await page.waitForURL("**/regional/abrigos/*");
      await ir("Relatório");
      await page.getByRole("heading", { name: "Na região" }).waitFor();
      assert.match(await page.locator(".relatorio-regiao").textContent(), /\d+ de \d+ abrigos com item Urgente/);
      assert.ok(await semRolagemLateral(page), "o relatório rola de lado");
      assert.equal(await page.locator(".tabela-caixa").evaluate((n) => n.scrollWidth > n.clientWidth), false, "a tabela rola de lado");
      await foto(page, `v-relatorio-${nome}-${tema}`);
      assert.deepEqual(page.erros, []);
    });
  }
}

test("a página do abrigo manda pela mesma gaveta e volta com o envio na lista", async () => {
  const page = await entrar("regional", "/brasil/regional/abrigos", COMPUTADOR);
  await page.locator("a.regional-abrigo", { hasText: "Ginásio da Escola Estadual Fictícia" }).click();
  await page.getByRole("button", { name: "Mandar Água" }).click();
  await page.locator(".gaveta").getByRole("button", { name: "Mandar", exact: true }).click();
  await page.getByRole("button", { name: "Confirmar envio" }).click();
  await toast(page, "Enviado para");
  await page.getByRole("button", { name: "Mandar Água" }).waitFor({ state: "detached" });
  assert.ok(await page.locator("[id^=envio-]", { hasText: "Água" }).count() > 0);
  assert.deepEqual(page.erros, []);
});

test("verificar pede dois toques e o botão some", async () => {
  const page = await entrar("regional", "/brasil/regional/abrigos", COMPUTADOR);
  await page.locator("a.regional-abrigo", { has: page.getByRole("img", { name: "Não verificado" }) }).first().click();
  await page.getByRole("button", { name: "Verificar", exact: true }).click();
  await page.getByRole("button", { name: "Confirmar verificação" }).click();
  await toast(page, "verificado");
  await page.waitForFunction(() => !document.querySelector("#abrigo [aria-label='Não verificado']"));
  assert.equal(await page.getByRole("button", { name: "Verificar", exact: true }).count(), 0);
});

test("do mapa de crises, 'Minha região' volta às telas do Regional", async () => {
  const page = await entrar("regional", "/brasil/mapa", COMPUTADOR);
  await foto(page, "voltar-regional");
  await page.getByRole("link", { name: "Minha região" }).click();
  await page.waitForURL(/\/brasil\/regional/);
  await page.locator(".menu-lateral").waitFor();
});

test("os centros têm a própria aba, e o estoque volta para ela", async () => {
  const page = await entrar("regional", "/brasil/regional/abrigos", COMPUTADOR);
  await page.locator(".abas").getByRole("link", { name: "Centros de distribuição" }).click();
  await page.getByRole("link", { name: /^Abrir estoque/ }).first().click();
  await page.waitForSelector(".grupo-cartao");
  await foto(page, "v-centro");
  await page.locator(".voltar").first().click();
  await page.waitForURL("**/regional/centros");
  assert.deepEqual(page.erros, []);
});
