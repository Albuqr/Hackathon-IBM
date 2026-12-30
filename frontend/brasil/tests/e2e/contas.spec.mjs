// E2E de "Cadastrar gestor" (ADR 0025), no mesmo molde de app.spec.mjs.
// Rodar: BASE_URL=http://127.0.0.1:5000 node --test --test-concurrency=1 frontend/brasil/tests/e2e/contas.spec.mjs
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const BASE = process.env.BASE_URL || "http://localhost:5000", JANELA = process.env.JANELA;
let browser;
before(async () => { browser = await chromium.launch(JANELA ? { headless: false, args: [`--window-position=${JANELA}`] } : {}); });
after(async () => { await browser?.close(); });

const abrir = async (viewport = { width: 1280, height: 900 }, colorScheme = "light") =>
  (await browser.newContext({ viewport, colorScheme })).newPage();
const foto = (page, nome) => (process.env.FOTOS ? page.screenshot({ path: `${process.env.FOTOS}/${nome}.png` }) : null);

async function criar(page, papel, nome, email, orgao) {
  await page.getByRole("button", { name: papel }).click();
  await page.getByLabel("Nome").fill(nome);
  await page.getByLabel("E-mail").fill(email);
  if (orgao) await page.getByLabel("Órgão").fill(orgao);
  await page.getByRole("button", { name: "Criar conta" }).click();
  await page.getByRole("heading", { name: `Conta de ${nome} criada` }).waitFor();
  return page.locator("#conta-criada .codigo-convite").textContent();
}
async function entrar(email, senha) {
  const page = await abrir();
  await page.goto(`${BASE}/brasil/entrar`);
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Senha").fill(senha);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
  return page;
}

test("o admin cria um gestor e um Regional, e os dois entram com a senha gerada", async () => {
  const adm = await abrir(), sufixo = Date.now();
  await adm.goto(`${BASE}/brasil/dev-login/admin`);
  await adm.getByRole("link", { name: "Cadastrar gestor" }).click();
  assert.equal(await adm.getByLabel("Órgão").isVisible(), false);
  await adm.getByRole("button", { name: "Criar conta" }).click();
  await adm.getByText("Preencha o campo Nome.").waitFor();
  const deAbrigo = await criar(adm, "Gestor de Abrigo", "Gestora Fictícia", `g${sufixo}@teste.brasil`);
  await foto(adm, "contas-computador");
  const regional = await criar(adm, "Gestor Regional", "Regional Fictícia", `r${sufixo}@teste.brasil`, "Defesa Civil Fictícia");
  assert.match(deAbrigo, /^[a-z2-9]{4}(-[a-z2-9]{4}){3}$/);
  assert.notEqual(deAbrigo, regional);
  await (await entrar(`g${sufixo}@teste.brasil`, deAbrigo)).waitForURL(/\/brasil\/abrigo/);
  await (await entrar(`r${sufixo}@teste.brasil`, regional)).locator(".menu-lateral").waitFor();  // já confirmado
  // repetir o e-mail avisa e mantém o que foi digitado
  await adm.getByLabel("Nome").fill("Outra Pessoa");
  await adm.getByLabel("E-mail").fill(`r${sufixo}@teste.brasil`);
  await adm.getByLabel("Órgão").fill("Defesa Civil Fictícia");
  await adm.getByRole("button", { name: "Criar conta" }).click();
  await adm.getByText("Já existe uma conta com este e-mail.").waitFor();
  assert.equal(await adm.getByLabel("Nome").inputValue(), "Outra Pessoa");
});

test("antes de o script carregar, o botão não envia: nome e e-mail nunca vão para o endereço", async () => {
  const page = await abrir();
  await page.goto(`${BASE}/brasil/dev-login/admin`);
  await page.route("**/contas.js", async (r) => { await new Promise((ok) => setTimeout(ok, 700)); await r.continue(); });
  await page.goto(`${BASE}/brasil/admin/contas`, { waitUntil: "commit" });
  await page.getByLabel("Nome").fill("Gestora Fictícia");
  await page.getByRole("button", { name: "Criar conta" }).click();
  await page.getByText("Informe um e-mail válido.").waitFor({ timeout: 5000 });
  assert.equal(new URL(page.url()).search, "");
});

test("a tela cabe no celular, no escuro", async () => {
  const page = await abrir({ width: 390, height: 844 }, "dark");
  await page.goto(`${BASE}/brasil/dev-login/admin`);
  await page.goto(`${BASE}/brasil/admin/contas`);
  await page.getByRole("button", { name: "Gestor Regional" }).click();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth
    && document.querySelector(".rolagem").scrollWidth <= document.querySelector(".rolagem").clientWidth));
  await foto(page, "contas-celular");
});
