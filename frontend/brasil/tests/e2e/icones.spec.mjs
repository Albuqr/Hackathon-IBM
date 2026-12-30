// E2E dos ícones de status: o texto aparece ao passar o mouse, ao tocar e no foco, e não sobra nenhuma pill. Só lê.
// Rodar: BASE_URL=http://127.0.0.1:5000 node --test --test-concurrency=1 frontend/brasil/tests/e2e/icones.spec.mjs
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

async function entrar(perfil, caminho, viewport = CELULAR, tema = "light", toque = false) {
  const page = await (await browser.newContext({ viewport, colorScheme: tema, hasTouch: toque })).newPage();
  page.setDefaultTimeout(10000);
  page.erros = [];
  page.on("pageerror", (e) => page.erros.push(String(e)));
  await page.goto(`${BASE}/brasil/dev-login/${perfil}`);
  await page.evaluate((t) => localStorage.setItem("br-tema", t), tema);
  await page.goto(BASE + caminho);
  return page;
}
const foto = (page, nome) => (process.env.FOTOS ? page.screenshot({ path: `${process.env.FOTOS}/${nome}.png` }) : null);

const TELAS = [["gestor", "/brasil/abrigo"], ["regional", "/brasil/regional/necessidades"], ["regional", "/brasil/regional/abrigos"],
  ["regional", "/brasil/regional/mapa"], ["regional", "/brasil/regional/relatorio"], ["regional", "/brasil/regional/centros"], ["ong", "/brasil/ong/abrigos"],
  ["ong", "/brasil/ong"]];  // no painel da ONG o ícone depende de haver crise não verificada por perto
const dica = (page) => page.locator(".dica-icone:not([hidden])");
const ESTOQUE = async (page) => {
  const id = await page.evaluate(() => [...document.querySelectorAll("#escolher-abrigo option")].find((o) => o.textContent.includes("Escola Estadual")).value);
  await page.goto(`${BASE}/brasil/abrigo/${id}/estoque`);
  await page.locator(".grupo-cartao").first().waitFor();
};

for (const [nome, viewport] of [["computador", COMPUTADOR], ["celular", CELULAR]]) {
  for (const tema of ["light", "dark"]) {
    test(`só ícones, sem rolagem lateral: ${nome}, ${tema}`, async () => {
      for (const [perfil, url] of TELAS) {
        const page = await entrar(perfil, url, viewport, tema);
        if (url !== "/brasil/ong") await page.locator(".icone-status, .marca-status").first().waitFor({ state: "attached" });
        assert.equal(await page.locator(".selo, .estado").count(), 0);
        assert.ok(await page.locator(".icone-status").evaluateAll((ns) => ns.every((n) => n.getAttribute("aria-label") && getComputedStyle(n, "::before").maskImage.includes("icones/"))), url);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth && [...document.querySelectorAll(".rolagem")].every((n) => n.scrollWidth <= n.clientWidth)), url);
        await foto(page, `c-${url.split("/").slice(2).join("-")}-${nome}-${tema}`);
        assert.deepEqual(page.erros, []);
        await page.context().close();
      }
      const page = await entrar("gestor", "/brasil/abrigo", viewport, tema);
      await ESTOQUE(page);
      await foto(page, `c-estoque-${nome}-${tema}`);
      await page.click('.grupo-cartao[href="#sustento"]');
      await page.locator(".item-cartao").first().waitFor();
      await foto(page, `c-sustento-${nome}-${tema}`);
      await page.context().close();
    });
  }
}

test("mouse: a etiqueta aparece ao passar e some ao sair", async () => {
  const page = await entrar("gestor", "/brasil/abrigo", COMPUTADOR);
  await ESTOQUE(page);
  await page.click('.grupo-cartao[href="#sustento"]');
  await page.locator(".item-cartao .icone-status").first().hover();
  assert.equal(await dica(page).textContent(), "Urgente");
  await foto(page, "c-dica");
  await page.mouse.move(5, 400);
  assert.equal(await dica(page).count(), 0);
});

test("toque: o ícone mostra o texto sem abrir o cartão em volta", async () => {
  const page = await entrar("regional", "/brasil/regional/abrigos", CELULAR, "light", true);
  const cartao = page.locator("a.regional-abrigo").first();
  await cartao.locator(".icones .icone-status").first().tap();
  assert.equal(await dica(page).textContent(), "Não verificado");
  assert.match(page.url(), /regional\/abrigos$/);
  await foto(page, "c-dica-toque");
  await cartao.locator("h2").tap();
  await page.waitForURL("**/regional/abrigos/*");
});

test("teclado: o foco mostra o texto, e Escape esconde", async () => {
  const page = await entrar("ong", "/brasil/ong/abrigos", COMPUTADOR);
  await page.locator("#abrigos .icone-status").first().waitFor();
  await page.keyboard.press("Tab");
  await page.locator("#abrigos .icone-status").first().focus();
  assert.equal(await dica(page).textContent(), "Sem gestor");
  await page.keyboard.press("Escape");
  assert.equal(await dica(page).count(), 0);
});
