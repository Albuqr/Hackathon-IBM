// Regras dos cartões de estoque (frontend/brasil/static/itens.js, ADR 0019). Rodar: node --test frontend/brasil/tests/itens.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { cheiosDaFileira } from "../static/pictogramas.js";
import { ordenarItens, resumoDoGrupo, textoEstoque, textoCobertura, textoContar, pedidoSugerido, textoSugestao, nivel, opcoesDeStatus, textoPedidoDoItem,
  textoPedidoTotal, pedeQuantidade, contaPorExtenso, avisoChegada } from "../static/itens.js";

// Um cartão como a API devolve; o padrão é a água do exemplo do desenho.
const item = (extra = {}) => ({ id: 1, nome: "Água", grupo: "sustento", unidade: "litros", tipo_item: "consumo_dia", usa: true, estoque: 1500,
  estimado: true, contado_em: "2026-12-28T10:00:00+00:00", precisa_contar: false, falta_para_calcular: null, status: "precisa",
  status_calculado: "precisa", status_manual: null, status_manual_em: null, dias: 1.3, parte: null, consumo_dia: 1116, alvo: 7812,
  sugestao: 6320, pedida: null, aberto: 0, vindo: 0, taxa: 15, extra_saude: 5, margem: 0.2, fonte: "Sphere", base: "pessoa", taxa_propria: false, pessoas: 60, pessoas_extra: 6, ...extra });
const nunca = (nome) => item({ nome, estoque: null, contado_em: null, precisa_contar: true, falta_para_calcular: "nunca_contado", status: null,
  status_calculado: null, dias: null, consumo_dia: null, alvo: null, sugestao: null });
const semTaxa = (extra) => ({ ...nunca("Cesta básica"), unidade: "cestas", estimado: false, falta_para_calcular: "sem_taxa", taxa: null, extra_saude: 0, ...extra });
const soPedido = (extra) => item({ nome: "Ambulância", unidade: "veículos", tipo_item: "so_pedido", estoque: null, contado_em: null, estimado: false,
  status: null, status_calculado: null, dias: null, consumo_dia: null, alvo: null, sugestao: null, taxa: null, ...extra });

test("ordem no grupo: Urgente, sem status, Precisa, OK, Sobrando; o só pedido sem pedido fica no fim", () => {
  const lista = [item({ nome: "S", status: "sobrando" }), soPedido({ nome: "A" }), item({ nome: "O", status: "ok" }), item({ nome: "P" }),
    nunca("N2"), nunca("N1"), item({ nome: "U", status: "urgente" })];
  assert.deepEqual(ordenarItens(lista).map((x) => x.nome), ["U", "N1", "N2", "P", "O", "S", "A"]);
  assert.equal(lista[0].nome, "S");  // não mexe na lista recebida
});

test("o cartão do grupo mostra o pior item, quantos faltam e quantos contar; 'Não usamos' não entra", () => {
  const r = resumoDoGrupo([item({ status: "ok" }), item({ status: "urgente" }), item(), nunca("N"), item({ status: "urgente", usa: false })]);
  assert.deepEqual(r, { status: "urgente", texto: "2 em falta", contar: 1 });
  assert.deepEqual(resumoDoGrupo([item({ status: "ok" })]), { status: "ok", texto: "Nada em falta", contar: 0 });
});

test("grupo sem nada contado fica neutro; o que é só pedido diz que nada foi pedido", () => {
  assert.deepEqual(resumoDoGrupo([nunca("A"), nunca("B")]), { status: null, texto: "Conte para começar", contar: 2 });
  assert.deepEqual(resumoDoGrupo([soPedido()]), { status: null, texto: "Nada pedido", contar: 0 });
});

test("estoque estimado leva o til; o contado agora, não", () => {
  assert.equal(textoEstoque(item()), "~1.500 litros, estimado");
  assert.equal(textoEstoque(item({ estimado: false })), "1.500 litros");
  assert.equal(textoEstoque(nunca("X")), "Conte para começar");
  assert.equal(textoEstoque(semTaxa({ estoque: null })), "");
  assert.equal(textoEstoque(semTaxa({ estoque: 30 })), "30 cestas");
});

test("cobertura em dias ou em parte das pessoas, sempre para baixo; sem conta, diz o que falta", () => {
  assert.equal(textoCobertura(item()), "Dá para 1,3 dia");
  assert.equal(textoCobertura(item({ dias: 0.9 })), "Dá para 0,9 dia");
  assert.equal(textoCobertura(item({ dias: 2 })), "Dá para 2 dias");
  assert.equal(textoCobertura(item({ dias: null, parte: 0.829 })), "Para 82% das pessoas");
  const sem = (falta) => textoCobertura(item({ dias: null, falta_para_calcular: falta }));
  assert.equal(sem("sem_pessoas"), "Registre as pessoas do abrigo para calcular");
  assert.equal(sem("sem_consumo"), "Falta informar quanto o abrigo gasta por dia");
  assert.equal(textoCobertura(semTaxa()), "Sem cálculo automático. Marque se falta ou sobra.");
  assert.equal(textoCobertura(semTaxa({ falta_para_calcular: null })), "Sem cálculo automático. Marque se falta ou sobra.");  // no centro
  assert.equal(sem("nunca_contado"), "");  // o estoque já diz "Conte para começar"
  assert.equal(sem(null), "");
});

test("contagem velha pede outra; a que nunca houve já está dita no estoque", () => {
  assert.match(textoContar(item({ precisa_contar: true })), /^Conte de novo: a última contagem foi em 28\/12/);
  assert.equal(textoContar(item()), "");
  assert.equal(textoContar(nunca("X")), "");
});

test("pedir em um toque: a sugestão da API mais o que já vem; pedido menor que o preciso oferece o resto", () => {
  assert.deepEqual(pedidoSugerido(item()), 6320);
  assert.deepEqual(pedidoSugerido(item({ sugestao: 6120, vindo: 200, pedida: 200 })), 6120);
  assert.deepEqual(pedidoSugerido(item({ pedida: 5520, aberto: 5520 })), 800);
  assert.equal(pedidoSugerido(item({ pedida: 6320, aberto: 6320 })), 0);
  assert.equal(pedidoSugerido(item({ sugestao: 0 })), 0);
  assert.equal(pedidoSugerido(nunca("X")), 0);
  assert.equal(textoSugestao(item()), "Sugestão: 6.320 litros, para 7 dias. Você pode pedir menos.");
  assert.match(textoSugestao(item({ tipo_item: "por_pessoa" })), /para todas as pessoas/);
  assert.equal(textoSugestao(item({ sugestao: 0 })), "");
});

test("o pictograma enche com o estoque diante do alvo; sem conta, um degrau por status; nunca passa de cheio", () => {
  assert.equal(nivel(item({ estoque: 3906 })), 0.5);
  assert.equal(nivel(item({ estoque: 0 })), 0);
  assert.equal(nivel(item({ estoque: 9000 })), 1);
  const degraus = ["urgente", "precisa", "ok", "sobrando"].map((status) => nivel(item({ alvo: null, status })));
  assert.deepEqual(degraus, [...degraus].sort((a, b) => a - b));
  assert.equal(nivel(nunca("X")), 0);
});

test("a fileira tem um desenho por unidade até 10, e enche até onde o estoque chega", () => {
  assert.deepEqual(cheiosDaFileira({ estoque: 1, alvo: 3 }), [1, 0, 0]);
  assert.deepEqual(cheiosDaFileira({ estoque: 105, alvo: 300 }), [1, 1, 1, 0.5, 0, 0, 0, 0, 0, 0]);
  assert.deepEqual(cheiosDaFileira({ estoque: 50, alvo: 30 }), Array(10).fill(1));
  assert.deepEqual(cheiosDaFileira({ estoque: 0, alvo: 30 }), Array(10).fill(0));
});

test("com conta só dá para aumentar a urgência; sem conta valem os quatro; só pedido não passa por aqui", () => {
  assert.deepEqual(opcoesDeStatus(item({ status_calculado: "ok" })), ["urgente", "precisa"]);
  assert.deepEqual(opcoesDeStatus(item({ status_calculado: "urgente" })), []);
  assert.deepEqual(opcoesDeStatus(nunca("X")), ["urgente", "precisa", "ok", "sobrando"]);
  assert.deepEqual(opcoesDeStatus(soPedido()), []);
});

test("sem conta e em falta, o cartão pede a quantidade; com conta, já pedido ou sem falta, não", () => {
  for (const status of ["urgente", "precisa"]) {
    assert.equal(pedeQuantidade(semTaxa({ status })), true);
    assert.equal(pedeQuantidade(soPedido({ status })), true);
  }
  assert.equal(pedeQuantidade(semTaxa({ status: "urgente", pedida: 40, aberto: 40 })), false);
  for (const x of [semTaxa(), semTaxa({ status: "ok" }), semTaxa({ status: "sobrando" }), item({ status: "urgente" })]) assert.equal(pedeQuantidade(x), false);
});

test("o pedido total soma o que está em aberto e o que está a caminho", () => {
  assert.equal(textoPedidoTotal(item({ pedida: 500, aberto: 300, vindo: 200 })), "Pedido total: 300 em aberto + 200 a caminho");
  assert.equal(textoPedidoTotal(item({ pedida: 1300, aberto: 1300 })), "Pedido total: 1.300 em aberto");
  assert.equal(textoPedidoTotal(item({ vindo: 200 })), "Pedido total: 200 a caminho");
  assert.equal(textoPedidoTotal(item()), "");
});

test("o que foi pedido: em aberto e a caminho", () => {
  assert.equal(textoPedidoDoItem(item()), "");
  assert.equal(textoPedidoDoItem(item({ pedida: 1000, aberto: 800, vindo: 200 })), "Pedido: 800 litros em aberto, 200 litros a caminho");
  assert.equal(textoPedidoDoItem(item({ vindo: 200 })), "200 litros a caminho");
});

test("a conta mostra os números: pessoas, saúde ou gestante, soma, margem e resultado", () => {
  assert.deepEqual(contaPorExtenso(item()), ["60 pessoas × 15 litros = 900 litros", "6 pessoas com saúde ou gestante × 5 litros = 30 litros",
    "Soma: 930 litros por dia", "Margem de 20%: + 186 litros", "Resultado: 1.116 litros por dia", "Para 7 dias: 7.812 litros", "Fonte: Sphere."]);
  assert.equal(contaPorExtenso(item({ pessoas: 1, pessoas_extra: 1 }))[1], "1 pessoa com saúde ou gestante × 5 litros = 5 litros");
  assert.deepEqual(contaPorExtenso(item({ extra_saude: 0, taxa: 20, consumo_dia: 1440, alvo: 10080, taxa_propria: true })),
    ["60 pessoas × 20 litros = 1.200 litros", "Margem de 20%: + 240 litros", "Resultado: 1.440 litros por dia", "Para 7 dias: 10.080 litros",
      "Este abrigo mudou o valor de referência."]);
  assert.deepEqual(contaPorExtenso(item({ nome: "Colchões", unidade: "unidades", tipo_item: "por_pessoa", taxa: 1, extra_saude: 0, consumo_dia: null, alvo: 60 })),
    ["60 pessoas × 1 unidade = 60 unidades", "Fonte: Sphere."]);
  assert.deepEqual(contaPorExtenso(item({ nome: "Diesel", taxa: 100, extra_saude: 0, consumo_dia: 120, alvo: 840, fonte: null, base: "abrigo", taxa_propria: true })),
    ["Gasto informado pelo abrigo: 100 litros por dia", "Margem de 20%: + 20 litros", "Resultado: 120 litros por dia", "Para 7 dias: 840 litros"]);
  assert.deepEqual(contaPorExtenso(nunca("X")), []);
});

test("chegou tudo e a marca é do gestor: pergunta se ainda vale; marca do sistema ou pedido em aberto, não", () => {
  const p = { quantidade: 200, unidade: "litros", item_nome: "Água" };
  const marcado = { status: "urgente", status_manual: "urgente", status_manual_em: "2026-12-28T10:00:00+00:00" };
  assert.equal(avisoChegada(p, item(marcado)), "Chegaram 200 litros de Água. O item continua Urgente porque você marcou. Ainda está assim?");
  assert.equal(avisoChegada({ ...p, quantidade: 1 }, item(marcado)).slice(0, 22), "Chegou 1 litro de Água");
  assert.equal(avisoChegada({ ...p, quantidade: 0.5 }, item(marcado)).slice(0, 28), "Chegaram 0,5 litros de Água.");
  assert.equal(avisoChegada(p, item({ ...marcado, pedida: 100 })), null);
  assert.equal(avisoChegada(p, item()), null);
});
