// Contraste dos ícones e das cores sólidas nos dois temas (WCAG AA: 4,5 para texto pequeno). Rodar: node --test frontend/brasil/tests/contraste.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ITENS, corDoItem, ICONES_ABRIGO, CORES_ABRIGO } from "../static/pictogramas.js";

const css = readFileSync(new URL("../static/brasil.css", import.meta.url), "utf8");
const claro = css.slice(0, css.indexOf('[data-theme="dark"]'));
const escuro = css.slice(css.indexOf('[data-theme="dark"]'));
const variavel = (tema, nome) => tema.match(new RegExp(`${nome}:\\s*(#[0-9a-f]{3,6})\\s*;`))?.[1];
// o que o tema escuro não redefine vale como no claro
const cor = (valor, tema) => (valor.startsWith("var(") ? variavel(tema, valor.slice(4, -1)) ?? variavel(claro, valor.slice(4, -1)) : valor);

function luminancia(hex) {
  const h = hex.length === 4 ? [...hex.slice(1)].map((c) => c + c).join("") : hex.slice(1);
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function contraste(a, b) {
  const [x, y] = [luminancia(a), luminancia(b)].sort((m, n) => n - m);
  return (x + 0.05) / (y + 0.05);
}

// Os ícones de status: cada classe do CSS tem o seu desenho, e o traço se destaca do cartão nos dois temas (3:1, WCAG 1.4.11).
test("todo ícone de status tem desenho e se destaca do cartão, claro e escuro", () => {
  const icones = [...css.matchAll(/--cor-icone: var\((--icone-\w+)\); --icone: url\("icones\/(\w+)\.svg"\)/g)].map((m) => [m[2], m[1]]);
  assert.deepEqual(icones.map(([nome]) => nome).sort(), ["caminho", "encerrado", "escalado", "espera", "ok", "precisa", "protegido", "sobrando", "urgente"]);
  for (const [nome, traco] of icones) {
    assert.match(readFileSync(new URL(`../static/icones/${nome}.svg`, import.meta.url), "utf8"), /^<svg /);
    for (const tema of [claro, escuro]) {
      const c = contraste(variavel(tema, traco), variavel(tema, "--cartao"));
      assert.ok(c >= 3, `${nome}: ${c.toFixed(1)}`);
    }
  }
});

// As cores sólidas são as mesmas nos dois temas.
for (const s of ["urgente", "precisa", "tranquilo", "sobrando"]) {
  test(`letra legível sobre a cor sólida "${s}", sem outro valor no tema escuro`, () => {
    assert.ok(contraste(variavel(claro, `--${s}`), variavel(claro, `--sobre-${s}`)) >= 4.5);
    assert.equal(variavel(escuro, `--${s}`), undefined);
  });
}

// O cartão do grupo e o pictograma do item têm a cor do tipo, com letra branca.
test("letra branca legível em toda cor de tipo, e todo item e grupo tem a sua", () => {
  const tipos = Object.fromEntries([...css.matchAll(/^((?:\.cor-\w+(?:, )?)+) \{ --fundo: (#[0-9a-f]{6}); \}/gm)]
    .flatMap(([, nomes, hex]) => nomes.split(", ").map((n) => [n.slice(1), hex])));
  for (const [nome, hex] of Object.entries(tipos)) assert.ok(contraste(hex, "#ffffff") >= 4.5, `${nome} ${contraste(hex, "#ffffff").toFixed(1)}`);
  const usadas = ["sustento", "profissionais", "energia_mobilidade", "estrutura_ativos"]
    .flatMap((grupo) => [...Object.keys(ITENS), "Item novo"].map((n) => corDoItem({ nome: n, grupo })));
  assert.deepEqual([...new Set(usadas)].sort(), Object.keys(tipos).sort());
});

test("ícone branco legível em toda cor de abrigo, e as opções da tela são as que a API aceita", () => {
  const tons = Object.fromEntries([...css.matchAll(/^\.tom-(\w+) \{ --fundo: (#[0-9a-f]{6}); \}/gm)].map((m) => [m[1], m[2]]));
  assert.deepEqual(Object.keys(tons), Object.keys(CORES_ABRIGO));
  for (const [nome, hex] of Object.entries(tons)) assert.ok(contraste(hex, "#ffffff") >= 4.5, nome);
  const api = readFileSync(new URL("../../../middleware/brasil/abrigos.py", import.meta.url), "utf8");
  const aceitas = (campo) => [...api.match(new RegExp(`    ${campo}: Literal\\[(.*?)\\]`))[1].matchAll(/"(\w+)"/g)].map((m) => m[1]);
  assert.deepEqual(aceitas("icone"), Object.keys(ICONES_ABRIGO));
  assert.deepEqual(aceitas("cor"), Object.keys(CORES_ABRIGO));
});
