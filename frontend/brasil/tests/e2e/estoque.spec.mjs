// E2E das telas de estoque (ADR 0019), no mesmo molde de app.spec.mjs: API + frontend com CRISIS_MODO_DEV=1 e
// BRASIL_DEV_LOGIN=1, e o banco semeado antes de cada rodada por `python -m middleware.brasil.semear_teste`.
// Rodar: BASE_URL=http://127.0.0.1:5000 node --test --test-concurrency=1 frontend/brasil/tests/e2e/estoque.spec.mjs
// FOTOS=pasta guarda uma captura de cada tela.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const BASE = process.env.BASE_URL || "http://localhost:5000";
const CELULAR = { width: 390, height: 844 }, COMPUTADOR = { width: 1280, height: 900 };
let browser;
before(async () => { browser = await chromium.launch(); });
after(async () => { await browser?.close(); });

async function entrar(perfil, viewport = CELULAR, tema = "light") {
  const page = await (await browser.newContext({ viewport, colorScheme: tema })).newPage();
  page.erros = [];
  page.on("pageerror", (e) => page.erros.push(String(e)));
  await page.goto(`${BASE}/brasil/dev-login/${perfil}`);
  await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, tema);
  return page;
}
async function abrirEstoque(page, nome, tema) {
  await page.goto(`${BASE}/brasil/abrigo`);
  const id = await page.evaluate((n) => [...document.querySelectorAll('a[href$="/estoque"]')]
    .find((a) => a.closest(".abrigo, article, li, section")?.textContent.includes(n))?.getAttribute("href"), nome);
  assert.ok(id, `sem link de estoque para ${nome}`);
  await page.goto(BASE + id);
  if (tema) await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, tema);
  await page.waitForSelector(".grupo-cartao");
}
const foto = (page, nome) => (process.env.FOTOS ? page.screenshot({ path: `${process.env.FOTOS}/${nome}.png`, fullPage: false }) : null);
const cartao = (page, nome) => page.locator(".item-cartao").filter({ has: page.locator(".item-titulo", { hasText: new RegExp(`^${nome}$`) }) });
// O aviso de "gravado" só aparece depois da resposta da API e do cartão redesenhado.
const gravou = (page, texto) => page.locator(".toast", { hasText: texto }).last().waitFor();
// Sem rolagem lateral, e todo alvo de toque do estoque com 44 px de altura.
async function conferirTela(page) {
  const r = await page.evaluate(() => {
    const rolagem = document.querySelector(".rolagem");
    const baixos = [...document.querySelectorAll("#estoque a, #estoque button, #estoque input:not([type=checkbox]), #estoque select, #estoque summary")]
      .filter((e) => e.offsetParent && e.getBoundingClientRect().height < 43.5).map((e) => `${e.tagName} ${e.textContent.slice(0, 30)}`);
    return { sobra: Math.max(rolagem.scrollWidth - rolagem.clientWidth, document.body.scrollWidth - innerWidth), baixos };
  });
  assert.ok(r.sobra <= 0, `rolagem lateral de ${r.sobra}px`);
  assert.deepEqual(r.baixos, []);
  assert.deepEqual(page.erros, []);
}

test("quatro cartões na entrada, sem busca, no celular e no computador, claro e escuro", async () => {
  for (const [tela, nome] of [[CELULAR, "390"], [COMPUTADOR, "1280"]]) {
    for (const tema of ["light", "dark"]) {
      const page = await entrar("gestor", tela, tema);
      await abrirEstoque(page, "Ginásio da Escola Estadual Fictícia", tema);
      assert.equal(await page.locator(".grupo-cartao").count(), 4);
      assert.equal(await page.locator("input[type=search]").count(), 0);
      await foto(page, `entrada-${nome}-${tema}`);
      await conferirTela(page);
      await page.click('.grupo-cartao[href="#sustento"]');
      await cartao(page, "Água").locator(".item-topo-botao").click();
      await foto(page, `grupo-${nome}-${tema}`);
      await conferirTela(page);
      await page.context().close();
    }
  }
});

test("o Voltar do topo sai do grupo para o estoque, e só do estoque para os abrigos", async () => {
  const page = await entrar("gestor");
  await abrirEstoque(page, "Ginásio da Escola Estadual Fictícia");
  await page.click('.grupo-cartao[href="#sustento"]');
  await page.locator(".voltar", { hasText: "‹ Estoque" }).click();
  await page.waitForSelector(".grupo-cartao");
  assert.match(page.url(), /\/estoque#?$/);
  await page.locator(".voltar", { hasText: "‹ Meus abrigos" }).click();
  await page.waitForURL(/\/brasil\/abrigo$/);
  assert.deepEqual(page.erros, []);
  await page.context().close();
});

test("contar a água calcula os dias, e o pedido sai em um toque", async () => {
  const page = await entrar("gestor");
  await abrirEstoque(page, "Ginásio da Escola Estadual Fictícia");
  await page.click('.grupo-cartao[href="#sustento"]');
  const agua = cartao(page, "Água");
  await agua.locator(".item-topo-botao").click();
  assert.equal(await agua.getByRole("button", { name: "Cancelar pedido" }).isVisible(), false); // recolhido em "Mudar pedido"
  if (await agua.getByText("Mudar pedido", { exact: true }).count()) {
    await agua.getByText("Mudar pedido", { exact: true }).click();
    await agua.getByLabel("Pedido total: 300 em aberto + 200 a caminho").waitFor();
    await conferirTela(page);
    await agua.getByRole("button", { name: "Cancelar pedido" }).click();
    await gravou(page, "Água: pedido cancelado");
  }
  await agua.getByLabel("Quanto há agora?").fill("10");
  await agua.getByRole("button", { name: "Salvar" }).click();
  await agua.getByText(/^Dá para 0(,\d)? dia$/).waitFor();
  await agua.getByRole("img", { name: "Urgente" }).waitFor();
  const quanto = agua.getByLabel("Quanto pedir?");
  assert.ok(Number(await quanto.inputValue()) > 50, "a sugestão já vem escrita");
  await quanto.fill("50"); // só uma parte
  await agua.getByRole("button", { name: "Pedir: Água" }).click();
  await agua.getByText(/^Pedido: 50 litros em aberto/).waitFor();
  await agua.getByLabel("Quanto pedir a mais?").fill("30");
  await agua.getByRole("button", { name: "Pedir mais: Água" }).click();
  await agua.getByText(/^Pedido: 80 litros em aberto/).waitFor();
  assert.equal(await page.evaluate(() => document.activeElement.id.startsWith("item-")), true);
  await agua.getByText("Como calculamos").click();
  await agua.getByText(/^\d+ pessoas? com saúde ou gestante × 5 litros = /).waitFor();
  await agua.getByText(/^Resultado: [\d.,]+ litros por dia$/).waitFor();
  assert.deepEqual(page.erros, []);
  await foto(page, "agua-contada");
});

test("a ordem no grupo vai de Urgente a Sobrando, com os nunca contados logo depois de Urgente", async () => {
  const page = await entrar("gestor");
  await abrirEstoque(page, "Ginásio da Escola Estadual Fictícia");
  await page.click('.grupo-cartao[href="#estrutura_ativos"]');
  await page.locator(".item-cartao").first().waitFor();
  const ordem = await page.locator(".item-cartao").evaluateAll((l) => l.filter((x) => !x.textContent.includes("Não precisa")).map((x) => x.classList[1]));
  const peso = { urgente: 0, neutro: 1, precisa: 2, ok: 3, sobrando: 4 };
  assert.deepEqual(ordem, [...ordem].sort((a, b) => peso[a] - peso[b]));
  assert.ok(ordem.includes("neutro"));
});

test("quando só cabe Urgente, é um botão, que some depois de marcado", async () => {
  const page = await entrar("gestor");
  await abrirEstoque(page, "Ginásio da Escola Estadual Fictícia", "light");
  await page.click('.grupo-cartao[href="#sustento"]');
  const agua = cartao(page, "Água");
  const marcar = agua.getByRole("button", { name: "Marcar Urgente" });
  if (!(await agua.getByLabel("Quanto há agora?").count())) await agua.locator(".item-topo-botao").click();
  await agua.getByLabel("Quanto há agora?").fill("1500");
  await agua.getByRole("button", { name: "Salvar" }).click();
  await gravou(page, "Água: contagem salva");
  assert.equal(await marcar.count(), 0); // o exemplo já vem marcado Urgente
  await agua.getByRole("button", { name: /Desfazer/ }).click();
  await marcar.click();
  await agua.getByText(/^Você marcou Urgente em/).waitFor();
  assert.equal(await marcar.count(), 0);
  await agua.getByRole("button", { name: /Desfazer/ }).click();
  await marcar.waitFor();
  await page.context().close();
});

test("marcar mais urgente e desfazer", async () => {
  const page = await entrar("gestor");
  await abrirEstoque(page, "Ginásio da Escola Estadual Fictícia");
  await page.click('.grupo-cartao[href="#sustento"]');
  const cesta = cartao(page, "Cesta básica");
  await cesta.locator(".item-topo-botao").click();
  await cesta.getByRole("button", { name: "Urgente", exact: true }).click();
  await cesta.getByText(/^Você marcou Urgente em/).waitFor();
  await cesta.locator(".item-topo-botao").click(); // fechado, o cartão continua com o "Pedir"
  assert.equal(await cesta.getByLabel("Quanto há agora?").count(), 0);
  await cesta.getByLabel("Quanto pedir?").fill("25");
  await cesta.getByRole("button", { name: "Pedir: Cesta básica" }).click();
  await cesta.getByText("Pedido: 25 cestas em aberto").waitFor();
  assert.equal(await cesta.getByLabel("Quanto pedir?").count(), 0);
  await cesta.getByRole("button", { name: "Desfazer a marca de Cesta básica" }).click();
  await cesta.getByText(/^Você marcou/).waitFor({ state: "detached" });
  assert.deepEqual(page.erros, []);
});

test("só pedido: precisa, quantos, urgente; e 'Não precisa' limpa", async () => {
  const page = await entrar("gestor");
  await abrirEstoque(page, "Ginásio da Escola Estadual Fictícia");
  await page.click('.grupo-cartao[href="#profissionais"]');
  const b = cartao(page, "Bombeiros");
  await b.locator(".item-topo-botao").click();
  await b.getByRole("button", { name: "Precisa", exact: true }).click();
  await b.getByLabel("Quantos?").fill("3");
  await b.getByLabel("É urgente?").check();
  await foto(page, "so-pedido-390");
  await conferirTela(page);
  await b.getByRole("button", { name: "Salvar" }).click();
  await b.getByText("Pedido: 3 pessoas em aberto").waitFor();
  await b.getByRole("img", { name: "Urgente" }).waitFor();
  await b.getByRole("button", { name: "Não precisa" }).click();
  await b.getByRole("button", { name: "Salvar" }).click();
  await gravou(page, "Bombeiros: não precisa");
  assert.equal(await b.locator(".icone-status").count(), 0);
});

test("'Não usamos aqui' tira o item da frente e 'Voltar a usar' o traz", async () => {
  const page = await entrar("gestor");
  await abrirEstoque(page, "Ginásio da Escola Estadual Fictícia");
  await page.click('.grupo-cartao[href="#energia_mobilidade"]');
  await cartao(page, "AVGAS").locator(".item-topo-botao").click();
  await cartao(page, "AVGAS").getByRole("button", { name: "Não usamos aqui" }).click();
  await cartao(page, "AVGAS").waitFor({ state: "detached" });
  await page.getByText("Não usamos aqui (1)").click();
  await page.getByRole("button", { name: "Voltar a usar: AVGAS" }).click();
  await cartao(page, "AVGAS").waitFor();
});

test("'Outro item' parecido oferece o existente; criado, vale aqui na hora; o Voltar do navegador sai do grupo", async () => {
  const page = await entrar("gestor");
  await abrirEstoque(page, "Ginásio da Escola Estadual Fictícia");
  await page.click('.grupo-cartao[href="#sustento"]');
  await page.getByRole("button", { name: "Outro item" }).click();
  await page.getByLabel("Nome do item").fill("Agua potavel");
  await page.getByRole("button", { name: "Criar item" }).click();
  await page.getByRole("button", { name: "Usar Água" }).waitFor();
  await foto(page, "parecido-390");
  await conferirTela(page);
  await page.getByLabel("Nome do item").fill("Fralda Fictícia");
  await page.getByLabel(/^Unidade/).selectOption({ label: "outra" });
  await page.getByRole("button", { name: "Criar item" }).click();
  await page.getByText("Informe o nome e a unidade.").waitFor();
  await page.getByLabel("Qual unidade?").fill("pacotes");
  await conferirTela(page);
  await page.getByRole("button", { name: "Criar item" }).click();
  await cartao(page, "Fralda Fictícia").getByText("Item novo: espera a aprovação de um Regional").waitFor();
  await page.goBack();
  await page.waitForSelector(".grupo-cartao");
});

test("o centro usa a mesma tela, sem dias nem conta", async () => {
  const page = await entrar("regional", COMPUTADOR);
  await page.goto(`${BASE}/brasil/regional`);
  const url = await page.waitForSelector('a[href*="/centros/"][href$="/estoque"]', { state: "attached" }).then((a) => a.getAttribute("href"));
  await page.goto(BASE + url);
  await page.click('.grupo-cartao[href="#sustento"]');
  await cartao(page, "Água").locator(".item-topo-botao").click();
  await page.getByText("Como está?").waitFor();
  assert.doesNotMatch(await page.textContent("#estoque"), /Dá para|das pessoas|Registre as pessoas|Você marcou|Desfazer/);
  await foto(page, "centro-1280");
  await conferirTela(page);
});
