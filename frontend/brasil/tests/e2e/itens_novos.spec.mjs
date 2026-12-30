// E2E dos itens novos (ADR 0022) e das bolinhas da ONG (ADR 0023), no molde de necessidades.spec.mjs. Os testes seguem em ordem.
// Rodar: BASE_URL=http://127.0.0.1:5000 node --test --test-concurrency=1 frontend/brasil/tests/e2e/itens_novos.spec.mjs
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
const FILA = "/brasil/regional/itens-novos";
const semRolagemLateral = (page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth
  && [...document.querySelectorAll(".rolagem")].every((n) => n.scrollWidth <= n.clientWidth));
const baixos = (page) => page.locator("#itens-novos :is(button, input, select):visible").evaluateAll((ns) =>
  ns.filter((n) => n.getBoundingClientRect().height < 44).map((n) => n.textContent || n.type));

// O gestor cria e pede pelas mesmas ações da tela "Outro item".
async function criarEPedir(nome, unidade, quantidade) {
  const page = await entrar("gestor", "/brasil/abrigo");
  const r = await page.evaluate(async ([nome, unidade, quantidade]) => {
    const { acao } = await import("/brasil/static/cliente.js");
    const abrigo_id = Number(document.querySelector("#escolher-abrigo").value);
    const novo = await acao("criar_item", { corpo: { nome, unidade, grupo: "estrutura_ativos", so_necessidade: null, abrigo_id, mesmo_assim: true } });
    const pedido = await acao("pedir_item", { p: { abrigo_id, item_id: novo.dados.item.id }, corpo: { quantidade } });
    return [novo.ok, pedido.ok];
  }, [nome, unidade, quantidade]);
  assert.deepEqual(r, [true, true]);
  await page.context().close();
}

test("o menu conta os itens novos, e a fila não diz de onde vieram", async () => {
  await criarEPedir("Mantaz", "pacotes", 3);
  await criarEPedir("Barraca fictícia", "unidades", 2);
  const page = await entrar("regional", "/brasil/regional/necessidades", COMPUTADOR);
  const link = page.locator(".menu-lateral").getByRole("link", { name: "Configurações 2 itens novos" });
  await link.click();
  await page.locator(".abas").getByRole("link", { name: /Itens novos/ }).click();
  await page.getByRole("heading", { name: "Esperando a sua decisão (2)" }).waitFor();
  assert.doesNotMatch(await page.locator("#itens-novos").textContent(), /Escola|Ginásio|Centro|Abrigo de Teste/);
  assert.deepEqual(page.erros, []);
});

for (const [nome, viewport] of [["computador", COMPUTADOR], ["celular", CELULAR]]) {
  for (const tema of ["light", "dark"]) {
    test(`os dois formulários cabem na tela: ${nome}, ${tema}`, async () => {
      const page = await entrar("regional", FILA, viewport, tema);
      await page.getByRole("button", { name: "Juntar a outro: Mantaz" }).click();
      await page.getByLabel("Item que fica").selectOption({ label: "Cobertores (unidades)" });
      await page.getByText("Quanto há em 1 pacote?").waitFor();
      assert.ok(await semRolagemLateral(page), "juntar rola de lado");
      await foto(page, `i-juntar-${nome}-${tema}`);
      await page.getByRole("button", { name: "Cancelar" }).click();
      await page.getByRole("button", { name: "Aprovar: Mantaz" }).click();
      await page.getByLabel("Como é usado").selectOption("por_pessoa");
      assert.ok(await semRolagemLateral(page), "aprovar rola de lado");
      assert.deepEqual(await baixos(page), []);
      await foto(page, `i-aprovar-${nome}-${tema}`);
      assert.deepEqual(page.erros, []);
      const ong = await entrar("ong", "/brasil/ong/abrigos", viewport, tema);
      await ong.locator(".ong-grupos").first().waitFor();
      assert.match(await ong.locator(".ong-grupos li [role=img]").first().getAttribute("aria-label"), /^(Urgente|Precisa|OK|Sobrando|Sem status)$/);
      assert.ok(await semRolagemLateral(ong), "a lista da ONG rola de lado");
      await foto(ong, `i-ong-${nome}-${tema}`);
      assert.deepEqual(ong.erros, []);
    });
  }
}

test("aprova com o nome corrigido, e o item passa a ter conta no abrigo", async () => {
  const page = await entrar("regional", FILA, COMPUTADOR);
  await page.getByRole("button", { name: "Aprovar: Barraca fictícia" }).click();
  await page.getByRole("button", { name: "Aprovar para todos" }).click();
  await page.getByText("Escolha como o item é usado.").waitFor();
  await page.getByLabel("Nome, como todos vão ver").fill("Barraca de teste");
  await page.getByLabel("Como é usado").selectOption("por_pessoa");
  await page.getByLabel("Quanto cada pessoa precisa ter").fill("1");
  await page.getByRole("button", { name: "Aprovar para todos" }).click();
  await toast(page, "Barraca de teste: aprovado para todos");
  await page.getByRole("heading", { name: "Esperando a sua decisão (1)" }).waitFor();
  const gestor = await entrar("gestor2", "/brasil/abrigo");
  const id = await gestor.locator("#escolher-abrigo").inputValue();
  await gestor.goto(`${BASE}/brasil/abrigo/${id}/estoque#estrutura_ativos`);
  await gestor.locator("[id^=item-]", { hasText: "Barraca de teste" }).first().waitFor();  // agora aparece no outro abrigo
});

test("junta com a conversão: o pedido passa para o item que fica, e a contagem some do menu", async () => {
  const page = await entrar("regional", FILA, CELULAR);
  await page.getByRole("button", { name: "Juntar a outro: Mantaz" }).click();
  await page.getByLabel("Item que fica").selectOption({ label: "Cobertores (unidades)" });
  await page.getByRole("button", { name: "Juntar", exact: true }).click();
  await page.getByText("Informe quanto de Cobertores há em cada unidade de Mantaz.").waitFor();
  await page.getByLabel(/Quanto há em 1 pacote/).fill("10");
  await page.getByRole("button", { name: "Juntar", exact: true }).click();
  await page.getByText(/Não dá para desfazer/).waitFor();
  await page.getByLabel(/Quanto há em 1 pacote/).fill("12");  // mudar um campo desfaz o primeiro toque
  assert.equal(await page.getByText(/Não dá para desfazer/).count(), 0);
  await page.getByLabel(/Quanto há em 1 pacote/).fill("10");
  await page.getByRole("button", { name: "Juntar", exact: true }).click();
  await foto(page, "i-confirmar");
  await page.getByRole("button", { name: "Confirmar: juntar" }).click();
  await toast(page, "Mantaz: juntado a Cobertores");
  await page.getByText("Nenhum item esperando.").waitFor();
  assert.equal(await page.locator(".contagem-novos:not([hidden])").count(), 0);
  await page.goto(`${BASE}/brasil/regional/necessidades`);
  await page.waitForSelector(".necessidades tbody tr");
  const texto = await page.locator(".necessidades").textContent();
  assert.match(texto, /Cobertores/);
  assert.doesNotMatch(texto, /Mantaz/);
  assert.deepEqual(page.erros, []);
});
