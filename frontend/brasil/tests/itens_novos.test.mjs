// "Itens novos" do Regional (frontend/brasil/static/itens_novos.js). Rodar: node --test frontend/brasil/tests/itens_novos.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { corpoDaAprovacao, corpoDaJuncao, mesmaUnidade } from "../static/itens_novos.js";

const digitado = { nome: " Mantas ", grupo: "estrutura_ativos", tipo: "por_pessoa", taxa: "2" };
const mantas = { id: 9, nome: "Mantas", unidade: "pacotes" }, cobertores = { id: 3, nome: "Cobertores", unidade: "unidades" };

test("aprovar: a taxa é opcional, e o só pedido nunca a manda", () => {
  assert.deepEqual(corpoDaAprovacao(digitado), { corpo: { nome: "Mantas", grupo: "estrutura_ativos", tipo: "por_pessoa", taxa: 2 } });
  assert.equal(corpoDaAprovacao({ ...digitado, taxa: "" }).corpo.taxa, null);
  assert.equal(corpoDaAprovacao({ ...digitado, tipo: "so_pedido" }).corpo.taxa, null);
});

test("aprovar: aponta o campo com problema", () => {
  assert.equal(corpoDaAprovacao({ ...digitado, nome: " " }).campo, "nome");
  assert.equal(corpoDaAprovacao({ ...digitado, tipo: "" }).campo, "tipo");
  assert.equal(corpoDaAprovacao({ ...digitado, taxa: "0" }).campo, "taxa");
  assert.equal(corpoDaAprovacao({ ...digitado, taxa: "ilegível" }).campo, "taxa");  // o que o navegador não leu não é vazio
});

test("juntar: pede a conversão só quando as unidades diferem", () => {
  assert.equal(corpoDaJuncao(mantas, undefined, "").campo, "fica");
  assert.equal(corpoDaJuncao(mantas, cobertores, "").campo, "fator");
  assert.deepEqual(corpoDaJuncao(mantas, cobertores, "10"), { corpo: { item_id: 3, fator: 10 } });
  assert.deepEqual(corpoDaJuncao({ ...mantas, unidade: "Unidades " }, cobertores, ""), { corpo: { item_id: 3, fator: null } });
  assert.equal(mesmaUnidade(mantas, cobertores), false);
});
