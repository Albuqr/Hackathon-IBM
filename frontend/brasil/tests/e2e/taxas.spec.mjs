// E2E da tela de taxas (ADR 0019), no mesmo molde de estoque.spec.mjs: API + frontend em modo dev e banco semeado antes.
// Rodar: BASE_URL=http://127.0.0.1:5000 node --test --test-concurrency=1 frontend/brasil/tests/e2e/taxas.spec.mjs
// FOTOS=pasta guarda uma captura de cada tela.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_PATH || "playwright");
const BASE = process.env.BASE_URL || "http://localhost:5000";
let browser;
before(async () => { browser = await chromium.launch(); });
after(async () => { await browser?.close(); });

// Entra pelo link da tela de estoque, como o gestor faz.
async function abrirTaxas(largura = 390, tema = "light") {
  const page = await (await browser.newContext({ viewport: { width: largura, height: 844 }, colorScheme: tema })).newPage();
  page.erros = [];
  page.on("pageerror", (e) => page.erros.push(String(e)));
  await page.goto(`${BASE}/brasil/dev-login/gestor`);
  await page.goto(`${BASE}/brasil/abrigo`);
  await page.goto(BASE + await page.locator('a[href$="/estoque"]').first().getAttribute("href"));
  await page.getByRole("link", { name: "Taxas e margem" }).click();
  await page.getByRole("heading", { name: "Taxas", exact: true }).waitFor();
  return page;
}
const salvar = async (page) => {
  await page.getByRole("button", { name: "Salvar" }).click();
  await page.getByText("Taxas salvas. O estoque já usa os valores novos.").waitFor();
};

test("cada valor tem o padrão e a fonte ao lado, no celular e no computador, claro e escuro", async () => {
  for (const largura of [390, 1280]) {
    for (const tema of ["light", "dark"]) {
      const page = await abrirTaxas(largura, tema);
      const texto = await page.textContent("#taxas");
      for (const parte of ["Padrão: 15 litros. Fonte: Padrão Sphere", "Padrão: 5 litros. Fonte: Padrão Sphere", "Padrão: 20%. Fonte: decisão do projeto"]) assert.ok(texto.includes(parte), parte);
      const r = await page.evaluate(() => {
        const caixa = document.querySelector(".rolagem");
        return { sobra: caixa.scrollWidth - caixa.clientWidth, baixos: [...document.querySelectorAll("#taxas input, #taxas button")].filter((e) => e.getBoundingClientRect().height < 43.5).length };
      });
      assert.deepEqual(r, { sobra: 0, baixos: 0 });
      if (process.env.FOTOS) {
        const altura = await page.evaluate(() => { const c = document.querySelector(".rolagem"); return innerHeight - c.clientHeight + c.scrollHeight; });
        await page.setViewportSize({ width: largura, height: altura });
        await page.screenshot({ path: `${process.env.FOTOS}/taxas-${largura}-${tema}.png` });
      }
      assert.deepEqual(page.erros, []);
      await page.context().close();
    }
  }
});

test("margem fora de 10% a 100% não salva e o foco vai para o campo", async () => {
  const page = await abrirTaxas();
  for (const valor of ["9", "101", ""]) {
    await page.getByLabel("Quanto somar ao consumo").fill(valor);
    await page.getByRole("button", { name: "Salvar" }).click();
    await page.getByText("A margem vai de 10% a 100%.").waitFor();
    assert.equal(await page.evaluate(() => document.activeElement.id), "margem");
  }
});

test("informar o gasto do diesel dá conta ao diesel no estoque; apagar tira", async () => {
  const page = await abrirTaxas();
  await page.getByLabel("Diesel").fill("100");
  await page.getByLabel("Quanto somar ao consumo").fill("30");
  await salvar(page);
  await page.getByRole("link", { name: "Estoque" }).click();
  await page.click('.grupo-cartao[href="#energia_mobilidade"]');
  const diesel = page.locator(".item-cartao").filter({ has: page.locator(".item-titulo", { hasText: /^Diesel$/ }) });
  await diesel.locator(".item-topo-botao").click();
  await diesel.getByLabel("Quanto há agora?").fill("260");
  await diesel.getByRole("button", { name: "Salvar" }).click();
  await diesel.getByText("Dá para 2 dias").waitFor();
  const gasolina = page.locator(".item-cartao").filter({ has: page.locator(".item-titulo", { hasText: /^Gasolina$/ }) });
  await gasolina.getByRole("link", { name: "Informar o gasto por dia: Gasolina" }).click();
  await page.getByLabel("Diesel").fill("");
  await page.getByLabel("Quanto somar ao consumo").fill("20");
  await salvar(page);
  assert.equal(await page.getByLabel("Diesel").inputValue(), "");
  assert.deepEqual(page.erros, []);
});
