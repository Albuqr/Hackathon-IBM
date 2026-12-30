// E2E das fontes de dados na Rotina do admin (ADR 0028), no mesmo molde de estoque.spec.mjs (servidores locais e banco semeado).
// Sem rede: a prévia e a criação são respondidas pelo teste; o resto vai à API de verdade.
// Rodar: BASE_URL=http://127.0.0.1:5000 node --test --test-concurrency=1 frontend/brasil/tests/e2e/fontes.spec.mjs
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const BASE = process.env.BASE_URL || "http://localhost:5000";
let browser;
before(async () => { browser = await chromium.launch(); });
after(async () => { await browser?.close(); });

async function abrir(viewport, tema = "light") {
  const page = await (await browser.newContext({ viewport, colorScheme: tema })).newPage();
  page.erros = [];
  page.on("pageerror", (e) => page.erros.push(String(e)));
  await page.goto(`${BASE}/brasil/dev-login/admin`);
  await page.goto(`${BASE}/brasil/admin`);
  await page.click("#fontes > summary");
  await page.waitForSelector("#fontes .lista > li");
  await page.locator("#fontes").scrollIntoViewIfNeeded();
  return page;
}
const foto = (page, nome) => (process.env.FOTOS ? page.locator("#fontes").screenshot({ path: `${process.env.FOTOS}/${nome}.png` }) : null);
const semRolagem = (page) => page.evaluate(() => document.querySelector(".rolagem").scrollWidth <= innerWidth);
const linha = (page, nome) => page.locator("#fontes .lista > li").filter({ has: page.locator(".item-titulo", { hasText: new RegExp(`^${nome}$`) }) });

test("monitorar lista as fontes do sistema; pausar e reativar mudam a situação", async () => {
  for (const [tela, tema, nome] of [[{ width: 390, height: 844 }, "dark", "390"], [{ width: 1280, height: 900 }, "light", "1280"]]) {
    const page = await abrir(tela, tema);
    assert.equal(await page.locator("#fontes .lista > li").count(), 15);
    assert.ok(await semRolagem(page));
    await foto(page, `fontes-monitorar-${nome}`);
    await page.getByRole("button", { name: "Gerenciar" }).click();
    await page.getByRole("button", { name: "Pausar: GDELT" }).click();
    await page.getByRole("button", { name: "Confirmar: Pausar GDELT" }).click();
    await linha(page, "GDELT").getByLabel("Pausada").waitFor();
    assert.ok(await semRolagem(page));
    await foto(page, `fontes-gerenciar-${nome}`);
    await page.getByRole("button", { name: "Reativar: GDELT" }).click();
    await page.getByRole("button", { name: "Pausar: GDELT" }).waitFor();
    assert.equal(await page.getByRole("button", { name: /^Remover/ }).count(), 0, "a do sistema não se remove");
    assert.deepEqual(page.erros, []);
    await page.context().close();
  }
});

test("adicionar: recusa http e rede interna, mostra a prévia e só então adiciona", async () => {
  const page = await abrir({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Gerenciar" }).click();
  await page.locator("#fontes details summary", { hasText: "Adicionar fonte" }).click();
  const url = page.getByLabel("Endereço"), erro = page.locator("#fontes .erro-campo");
  await url.fill("http://exemplo.com/rss");
  await page.getByRole("button", { name: "Testar endereço" }).click();
  assert.match(await erro.textContent(), /https:\/\//);
  await url.fill("https://127.0.0.1/rss");
  await page.getByRole("button", { name: "Testar endereço" }).click();
  await page.getByText("rede interna").waitFor();
  assert.equal(await page.getByRole("button", { name: "Adicionar fonte" }).count(), 0);

  await page.route("**/acao/previa_fonte", (r) => r.fulfill({ json: { crises: 1, exemplos: [{ titulo: "Enchente fictícia em Porto Alegre", municipio: "Porto Alegre", uf: "RS" }] } }));
  let enviado;
  await page.route("**/acao/criar_fonte", (r) => {
    enviado = r.request().postDataJSON().corpo;
    return r.fulfill({ json: [{ fonte: "rss-1", tipo: "rss", nome: enviado.nome, url: enviado.url, estado: "ativa", ok: true, eventos: 1, no_mapa: 1 }] });
  });
  await url.fill("https://jornal.exemplo.com.br/rss");
  await page.getByRole("button", { name: "Testar endereço" }).click();
  await page.getByText("Funciona: 1 crise entraria no mapa agora.").waitFor();
  await foto(page, "fontes-adicionar-390");
  await page.getByRole("button", { name: "Adicionar fonte" }).click();
  assert.match(await erro.textContent(), /nome/);
  await page.getByLabel("Nome").fill("Jornal Fictício");
  await page.getByRole("button", { name: "Adicionar fonte" }).click();
  await linha(page, "Jornal Fictício").getByRole("button", { name: "Remover: Jornal Fictício" }).waitFor();
  assert.deepEqual(enviado, { tipo: "rss", url: "https://jornal.exemplo.com.br/rss", crisis_type: null, nome: "Jornal Fictício" });
  assert.deepEqual(page.erros, []);
  await page.context().close();
});
