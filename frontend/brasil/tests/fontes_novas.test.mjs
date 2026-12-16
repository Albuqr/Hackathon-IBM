// Contrato G, tela: cada fonte nova do mapa tem nome em português em FONTES (cliente.js). Sem isso o filtro e o cartão mostram a chave crua, como "infodengue". Rodar: node --test frontend/brasil/tests/fontes_novas.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { FONTES, rotulo } from "../static/cliente.js";

for (const fonte of ["defesacivil", "emergencias", "secas", "rios", "infodengue", "sismos"])
  test(`a fonte ${fonte} aparece na tela com um nome próprio, não com a chave`, () => {
    assert.equal(typeof FONTES[fonte], "string");
    assert.notEqual(FONTES[fonte].trim(), "");
    assert.notEqual(rotulo(FONTES, fonte), fonte);
  });
