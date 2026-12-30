// E2E do envio com saída confirmada (ADR 0020), no molde de estoque.spec.mjs: API + frontend com CRISIS_MODO_DEV=1 e
// BRASIL_DEV_LOGIN=1, e o banco recém-criado por `python -m middleware.brasil.semear_teste` (a semente deixa 3 colchões da
// Escola aguardando saída). Os passos seguem o mesmo envio, em ordem.
// Rodar: BASE_URL=http://127.0.0.1:5000 node --test --test-concurrency=1 frontend/brasil/tests/e2e/envio.spec.mjs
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
async function abrirEstoque(page, nome) {
  const id = await page.evaluate((n) => [...document.querySelectorAll("#escolher-abrigo option")]
    .find((o) => o.textContent.includes(n))?.value, nome);
  assert.ok(id, `sem o abrigo ${nome} na lista`);
  await page.goto(`${BASE}/brasil/abrigo/${id}/estoque`);
  await page.waitForSelector(".grupo-cartao");
}
const foto = (page, nome) => (process.env.FOTOS ? page.screenshot({ path: `${process.env.FOTOS}/${nome}.png` }) : null);
const toast = (page, texto) => page.locator(".toast", { hasText: texto }).last().waitFor();
async function conferirTela(page, seletor) {
  const r = await page.evaluate((s) => ({ sobra: document.body.scrollWidth - innerWidth,
    baixos: [...document.querySelectorAll(`${s} :is(a, button, input)`)]
      .filter((e) => e.offsetParent && e.getBoundingClientRect().height < 43.5).map((e) => e.textContent.slice(0, 30)) }), seletor);
  assert.ok(r.sobra <= 0, `rolagem lateral de ${r.sobra}px`);
  assert.deepEqual(r.baixos, []);
  assert.deepEqual(page.erros, []);
}

test("a origem vê a saída a confirmar no início e no estoque, nos dois temas", async () => {
  for (const [viewport, tema, nome] of [[CELULAR, "light", "celular"], [CELULAR, "dark", "celular-escuro"], [COMPUTADOR, "light", "computador"]]) {
    const page = await entrar("gestor", "/brasil/abrigo", viewport, tema);
    await page.getByText(/^Confirme a saída de 3 .*Colchões até/).waitFor();
    await foto(page, `inicio-${nome}`);
    await conferirTela(page, ".avisos-gestor");
    await abrirEstoque(page, "Escola");
    await page.getByText(/^Confirme a saída de 3 .*Colchões até/).waitFor();
    await foto(page, `estoque-origem-${nome}`);
    await conferirTela(page, ".avisos-gestor");
    await page.context().close();
  }
});

test("com outro abrigo aberto, a faixa diz de qual abrigo sai", async () => {
  const page = await entrar("gestor", "/brasil/abrigo");
  const outro = await page.locator("#escolher-abrigo option:not([selected])").first().getAttribute("value");
  await page.goto(`${BASE}/brasil/abrigo?abrigo=${outro}`);
  await page.getByText(/^Sai de .*Escola.* para outro abrigo da região/).waitFor();
  await foto(page, "inicio-outro-abrigo");
  await conferirTela(page, ".avisos-gestor");
  await page.context().close();
});

test("o destino e o Regional leem que o envio aguarda a saída", async () => {
  const destino = await entrar("gestor2", "/brasil/abrigo");
  await abrirEstoque(destino, "Eldorado");
  await destino.getByText("Aguardando a origem confirmar a saída").waitFor();
  await foto(destino, "destino-aguardando");
  await destino.context().close();
  const regional = await entrar("regional", "/brasil/regional");
  const selo = regional.getByRole("img", { name: "Aguardando saída" }).first();
  await selo.scrollIntoViewIfNeeded();
  await foto(regional, "regional-aguardando");
  assert.deepEqual(regional.erros, []);
  await regional.context().close();
});

test("a origem confirma \"Saiu\": a faixa some e o envio entra em \"O que saiu\"", async () => {
  const page = await entrar("gestor", "/brasil/abrigo");
  await abrirEstoque(page, "Escola");
  await page.goto(`${page.url()}#sustento`);
  await page.locator("[id^=item-]", { hasText: "Água" }).first().click();
  await page.getByLabel("Quanto há agora?").fill("320");
  await page.getByRole("button", { name: "Saiu: Colchões" }).click();
  await toast(page, "Saída confirmada");
  assert.equal(await page.getByText(/^Confirme a saída/).count(), 0);
  assert.equal(await page.getByLabel("Quanto há agora?").inputValue(), "320", "o que se digitava continua lá");
  await page.getByRole("link", { name: "Todos os grupos" }).click();
  await page.locator("[aria-labelledby=saiu-t] li", { hasText: /^3 .*Colchões/ }).first().waitFor();
  await foto(page, "origem-depois-do-saiu");
  await conferirTela(page, "#estoque");
  await page.context().close();
});

test("o destino confirma que chegaram 2 dos 3", async () => {
  const page = await entrar("gestor2", "/brasil/abrigo");
  await abrirEstoque(page, "Eldorado");
  await page.getByRole("button", { name: /^Chegou: 3 .*Colchões/ }).click();
  const campo = page.getByLabel("Quanto chegou?");
  assert.equal(await campo.inputValue(), "3");
  await foto(page, "destino-quanto-chegou");
  await conferirTela(page, "#estoque");
  await campo.fill("2");
  await page.getByRole("button", { name: /^Confirmar a chegada/ }).click();
  await toast(page, /Recebido: 2 .*Colchões/);
  await page.context().close();
});

test("a origem avisa que não vai sair: o envio some da faixa", async () => {
  const regional = await entrar("regional", "/brasil/regional");
  await regional.locator(".necessidades tbody tr", { hasText: "Colchões" }).filter({ hasText: "Escola" }).first().locator("button").click();
  const gaveta = regional.locator(".gaveta");
  for (const linha of await gaveta.locator("li", { has: regional.locator("input[type=number]") }).all()) {
    await linha.locator("input[type=number]").fill((await linha.textContent()).includes("Escola") ? "1" : "0");
  }
  await gaveta.getByRole("button", { name: "Mandar", exact: true }).click();
  await gaveta.getByRole("button", { name: "Confirmar envio" }).click();
  await toast(regional, "Enviado para");
  await foto(regional, "regional-mandou");
  await regional.context().close();
  const page = await entrar("gestor", "/brasil/abrigo");
  await page.getByRole("button", { name: "Não vai sair: Colchões" }).click();
  await foto(page, "origem-nao-vai-sair");
  await conferirTela(page, ".avisos-gestor");
  await page.getByRole("button", { name: "Confirmar que não vai sair" }).click();
  await toast(page, "Envio cancelado");
  assert.equal(await page.getByText(/^Confirme a saída/).count(), 0);
  await page.context().close();
});

test("chegou mais do que o enviado: pede o motivo, e o Regional aceita", async () => {
  const regional = await entrar("regional", "/brasil/regional");
  const linha = regional.locator(".necessidades tbody tr", { hasText: "Colchões" }).filter({ hasText: "Eldorado" }).first();
  await linha.locator("button").click();
  const gaveta = regional.locator(".gaveta");
  for (const campo of await gaveta.locator("input[type=number]").all()) await campo.fill("0");
  await gaveta.getByRole("button", { name: "Doador", exact: true }).click();
  await gaveta.locator("input[type=number]").last().fill("1");
  await gaveta.getByLabel("Nome do doador ou órgão").fill("Doador Fictício do Teste");
  await gaveta.getByRole("button", { name: "Mandar", exact: true }).click();
  await gaveta.getByRole("button", { name: "Confirmar envio" }).click();
  await toast(regional, "Enviado para");
  const page = await entrar("gestor2", "/brasil/abrigo");
  await abrirEstoque(page, "Eldorado");
  await page.getByRole("button", { name: /^Chegou: 1 .*Doador Fictício do Teste/ }).click();
  await page.getByLabel("Quanto chegou?").fill("3");
  await page.getByText(/^O envio é de 1 .* A diferença, 2 /).waitFor();
  await page.getByRole("button", { name: /^Confirmar a chegada/ }).click();
  await page.getByText("Escreva o motivo, com pelo menos 3 caracteres.").waitFor();
  await page.getByLabel("O que aconteceu?").fill("Vieram dois a mais");
  await foto(page, "destino-chegou-mais");
  await conferirTela(page, "#estoque");
  await page.getByRole("button", { name: /^Confirmar a chegada/ }).click();
  await toast(page, /Em análise: 2/);
  await regional.reload();
  await regional.getByRole("button", { name: /^Aceitar 2 .*Colchões/ }).scrollIntoViewIfNeeded();
  await foto(regional, "regional-contestacao");
  await regional.getByRole("button", { name: /^Aceitar 2 .*Colchões/ }).click();
  assert.equal(await regional.getByRole("button", { name: /^Recusar 2 / }).isVisible(), false);
  await foto(regional, "regional-contestacao-confirmar");
  await regional.getByRole("button", { name: "Confirmar: aceitar" }).click();
  await toast(regional, "Aceito: 2");
  await regional.locator("#t-contestacoes").waitFor({ state: "detached" });
  assert.deepEqual(regional.erros, []);
  await regional.context().close();
  await page.goto(`${BASE}/brasil/abrigo`);
  await abrirEstoque(page, "Eldorado");
  await page.getByText(/^O Regional aceitou 2 .*Colchões/).waitFor();
  await foto(page, "destino-resposta");
  await conferirTela(page, ".avisos-gestor");
  await page.context().close();
});
