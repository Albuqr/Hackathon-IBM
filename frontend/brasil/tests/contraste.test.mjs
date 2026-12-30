// Contraste dos selos nos dois temas (WCAG AA: 4,5 para texto pequeno). Rodar: node --test frontend/brasil/tests/contraste.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ITENS, corDoItem } from "../static/pictogramas.js";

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

for (const [nome, tema] of [["claro", claro], ["escuro", escuro]]) {
  test(`selo "Sem gestor" legível no tema ${nome}`, () => {
    const regra = css.match(/\.selo\.selo-alerta \{([^}]*)\}/)[1];
    const fundo = cor(regra.match(/background: ([^;]+);/)[1], tema), letra = cor(regra.match(/[^-]color: ([^;]+);/)[1], tema);
    assert.ok(contraste(fundo, letra) >= 4.5, `contraste ${contraste(fundo, letra).toFixed(1)}`);
  });
}

// As cores sólidas são as mesmas nos dois temas; o selo sobre o cartão inverte o par, então vale para os dois.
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
