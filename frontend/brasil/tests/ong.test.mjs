// Telas da ONG (frontend/brasil/static/ong.js). Rodar: node --test frontend/brasil/tests/ong.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { textoContagem, selosDoAbrigo, gruposDoAbrigo, avisoSemGestor, ordenarAbrigos, textoDaParte, estadoDaParte, textoDoPedido,
  abrigosDoConflito, tirarDoPedido, CONVITE_ESTADO, EFEITO, saidasDoGestor, textoDoEfeito, tituloDoResultado } from "../static/ong.js";

const abrigo = (id, nome, extra = {}) => ({ id, nome, sem_gestor: false, verificado: false, sensivel: false, ativo: true, relacao: "criado", ...extra });

test("contagem: o rótulo do servidor, sem tentar adivinhar o número", () => {
  assert.equal(textoContagem({ n: null, rotulo: "menos de 5" }), "menos de 5");
  assert.equal(textoContagem({ n: 0, rotulo: "0" }), "0");
  assert.equal(textoContagem({ n: 12, rotulo: "12" }), "12");
  assert.equal(textoContagem(undefined), "—");
  assert.equal(textoContagem({ n: 3, rotulo: "menos de 5" }), "menos de 5");  // mesmo que o n venha, o rótulo manda
});

test("sem gestor é o primeiro selo e o forte", () => {
  const selos = selosDoAbrigo(abrigo(1, "A", { sem_gestor: true, sensivel: true, ativo: false }));
  assert.deepEqual(selos[0], { texto: "Sem gestor", classe: "selo selo-alerta" });
  assert.deepEqual(selos.map((s) => s.texto), ["Sem gestor", "Não verificado", "Proteção", "Inativo", "Criado pela ONG"]);
  const ok = selosDoAbrigo(abrigo(2, "B", { verificado: true, relacao: "trazido" }));
  assert.deepEqual(ok.map((s) => s.texto), ["Verificado", "Entrou na ONG"]);
  assert.ok(!ok.some((s) => s.classe.includes("alerta")));
});

test("os quatro grupos trazem o nome do status por escrito", () => {
  const grupos = { sustento: "urgente", profissionais: null, energia_mobilidade: "ok", estrutura_ativos: "sobrando" };
  assert.deepEqual(gruposDoAbrigo(abrigo(1, "A", { grupos })).map((g) => g.texto),
    ["Sustento: Urgente", "Profissionais: sem status", "Energia e Mobilidade: OK", "Estrutura e Ativos: Sobrando"]);
});

test("o aviso do topo conta os abrigos sem gestor", () => {
  assert.equal(avisoSemGestor([abrigo(1, "A"), abrigo(2, "B")]), "");
  assert.equal(avisoSemGestor([abrigo(1, "A", { sem_gestor: true }), abrigo(2, "B")]), "1 abrigo sem gestor");
  assert.equal(avisoSemGestor([abrigo(1, "A", { sem_gestor: true }), abrigo(2, "B", { sem_gestor: true })]), "2 abrigos sem gestor");
});

test("sem gestor primeiro, depois por nome, sem mexer na lista recebida", () => {
  const lista = [abrigo(1, "Zona"), abrigo(2, "Ábaco", { sem_gestor: true }), abrigo(3, "Casa"), abrigo(4, "Barco", { sem_gestor: true })];
  assert.deepEqual(ordenarAbrigos(lista).map((a) => a.nome), ["Ábaco", "Barco", "Casa", "Zona"]);
  assert.deepEqual(lista.map((a) => a.nome), ["Zona", "Ábaco", "Casa", "Barco"]);
});

test("parte de pedido de abrigo que saiu da ONG: só o texto, nenhum estado", () => {
  const saiu = { abrigo_id: null, abrigo_nome: null, quantidade: 50, efeito: "criado", item_status: null, fase: null, saiu: true };
  assert.equal(textoDaParte(saiu), "Abrigo que saiu da ONG");
  assert.equal(estadoDaParte(saiu), "");
  const viva = { abrigo_id: 3, abrigo_nome: "Ginásio", quantidade: 50, efeito: "criado", item_status: "precisa", fase: "a_caminho", saiu: false };
  assert.equal(textoDaParte(viva), "Ginásio");
  assert.equal(estadoDaParte(viva), "Precisa · A caminho");
  assert.equal(estadoDaParte({ ...viva, item_status: null, fase: null }), "Item fora da lista");
  assert.equal(estadoDaParte({ ...viva, fase: null }), "Precisa");
});

test("a confirmação do pedido diz o modo", () => {
  assert.equal(textoDoPedido({ modo: "igual", total: 10, n: 3, item: "Água", unidade: "litros" }), "Dividir 10 litros de Água entre 3 abrigos.");
  assert.equal(textoDoPedido({ modo: "igual", total: 10, n: 1, item: "Água", unidade: "litros" }), "Dividir 10 litros de Água entre 1 abrigo.");
  assert.equal(textoDoPedido({ modo: "por_abrigo", n: 2, item: "Colchão", unidade: "unidades" }), "Pedir Colchão (unidades) em 2 abrigos, com a quantidade de cada um.");
});

test("o 409 do item atendido lista os abrigos e dá para tirá-los do pedido", () => {
  const dados = { detail: "O item já está atendido ou sobrando nestes abrigos; tire-os do pedido e repita.", abrigos: [{ abrigo_id: 2, abrigo_nome: "B" }] };
  assert.deepEqual(abrigosDoConflito(409, dados), [{ abrigo_id: 2, abrigo_nome: "B" }]);
  assert.deepEqual(abrigosDoConflito(404, dados), []);
  assert.deepEqual(abrigosDoConflito(409, { detail: "outro" }), []);
  assert.deepEqual([...tirarDoPedido(new Set([1, 2, 3]), dados.abrigos)], [1, 3]);
});

test("o gestor só sai da gestão do abrigo criado pela ONG; o trazido só sai da ONG", () => {
  assert.deepEqual(saidasDoGestor("criado"), ["gestao"]);
  assert.deepEqual(saidasDoGestor("trazido"), ["ong"]);
});

test("o efeito do pedido não diz se o abrigo já pedia mais ou menos que a ONG", () => {
  assert.deepEqual(Object.keys(EFEITO), ["criado", "ja_pedido", "nao_usa"]);
});

test("o abrigo que não usa o item aparece no resultado sem quantidade", () => {
  assert.equal(textoDoEfeito({ quantidade: null, efeito: "nao_usa" }, "litros"), "Não usa este item");
  assert.equal(textoDoEfeito({ quantidade: 50, efeito: "criado" }, "litros"), "50 litros · Criado");
  assert.equal(tituloDoResultado({ id: 7, item: { nome: "Água" } }), "Pedido enviado: Água");
  assert.equal(tituloDoResultado({ id: null, item: { nome: "Água" } }), "Nada foi pedido: Água");
});

test("estados do convite em português", () => {
  assert.equal(CONVITE_ESTADO.pendente, "Pendente");
  assert.equal(CONVITE_ESTADO.expirado, "Vencido");
});
