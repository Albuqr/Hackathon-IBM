// E2E do mapa do gestor de abrigo (ADR 0027), no mesmo molde de estoque.spec.mjs (servidores locais e banco semeado).
// Rodar: BASE_URL=http://127.0.0.1:5000 node --test --test-concurrency=1 frontend/brasil/tests/e2e/mapa_gestor.spec.mjs
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const BASE = process.env.BASE_URL || "http://localhost:5000";
let browser;
before(async () => { browser = await chromium.launch(); });
after(async () => { await browser?.close(); });

async function entrar(viewport, tema = "light") {
  const page = await (await browser.newContext({ viewport, colorScheme: tema })).newPage();
  page.erros = [];
  page.on("pageerror", (e) => page.erros.push(String(e)));
  await page.goto(`${BASE}/brasil/dev-login/gestor2`);
  await page.goto(`${BASE}/brasil/abrigo`);
  await page.waitForSelector("#mapa-abrigo .marca-lugar");
  return page;
}
const foto = (page, nome) => (process.env.FOTOS ? page.screenshot({ path: `${process.env.FOTOS}/${nome}.png` }) : null);

test("editar: escolher o ícone e a cor muda a prévia e o mapa", async () => {
  const page = await entrar({ width: 390, height: 844 });
  await page.getByRole("link", { name: "Editar" }).click();
  await page.locator(".etapa", { hasText: "Nome e tipo" }).getByRole("button").first().click();
  await page.getByRole("button", { name: "Escola", exact: true }).click();
  await page.getByRole("button", { name: "Roxo", exact: true }).click();
  await page.getByText("No mapa: Escola, roxo").waitFor();
  assert.deepEqual(await page.locator('.escolha-icone [aria-pressed="true"]').evaluateAll((b) => b.map((x) => x.title)), ["Escola", "Roxo"]);
  assert.ok(await page.evaluate(() => document.querySelector(".rolagem").scrollWidth <= innerWidth));
  await foto(page, "escolha-390");
  await page.getByRole("button", { name: "Continuar" }).click();
  await page.getByRole("button", { name: "Salvar alterações" }).click();
  await page.waitForURL(/salvo=1/);
  await page.waitForSelector("#mapa-abrigo .marca-lugar.tom-roxo");
  assert.deepEqual(page.erros, []);
  await page.context().close();
});

test("o mapa mostra todos os abrigos do gestor, e tocar em outro abre o painel dele", async () => {
  for (const [tela, tema, nome] of [[{ width: 390, height: 844 }, "dark", "390-escuro"], [{ width: 1280, height: 900 }, "light", "1280-claro"]]) {
    const page = await entrar(tela, tema);
    const total = await page.locator("#escolher-abrigo option").count();
    assert.ok(total > 1);
    assert.equal(await page.locator("#mapa-abrigo .marca-lugar").count(), total);
    await foto(page, `mapa-gestor-${nome}`);
    const cortados = await page.evaluate(() => {
      const m = document.getElementById("mapa-abrigo").getBoundingClientRect();
      return [...document.querySelectorAll("#mapa-abrigo .marca-lugar")].map((x) => x.getBoundingClientRect())
        .filter((x) => x.left < m.left || x.right > m.right || x.top < m.top || x.bottom > m.bottom).length;
    });
    assert.equal(cortados, 0, "todo abrigo aparece inteiro ao abrir");
    await page.click('[data-modo="pixels"]');
    await page.waitForTimeout(700);
    await foto(page, `mapa-gestor-pixels-${nome}`);
    assert.equal(await page.locator("#mapa-abrigo .marca-lugar").count(), total);
    const antes = await page.locator("#t-abrigo").textContent();
    await page.locator("#mapa-abrigo .marca-lugar[tabindex]").first().focus();
    await page.keyboard.press("Enter");
    await page.waitForURL(/abrigo=\d+$/);
    assert.notEqual(await page.locator("#t-abrigo").textContent(), antes);
    assert.deepEqual(page.erros, []);
    await page.context().close();
  }
});
