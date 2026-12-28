// Regras dos cartões de estoque (frontend/brasil/static/itens.js, ADR 0019). Rodar: node --test frontend/brasil/tests/itens.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { ordenarItens, resumoDoGrupo, textoEstoque, textoCobertura, textoContar, pedidoSugerido, opcoesDeStatus, textoPedidoDoItem,
  contaPorExtenso, avisoChegada } from "../static/itens.js";

// Um cartão como a API devolve; o padrão é a água do exemplo do desenho.
const item = (extra = {}) => ({ id: 1, nome: "Água", grupo: "sustento", unidade: "litros", tipo_item: "consumo_dia", usa: true, estoque: 1500,
  estimado: true, contado_em: "2026-12-28T10:00:00+00:00", precisa_contar: false, falta_para_calcular: null, status: "precisa",
  status_calculado: "precisa", status_manual: null, status_manual_em: null, dias: 1.3, parte: null, consumo_dia: 1116, alvo: 7812,
  sugestao: 6320, pedida: null, aberto: 0, vindo: 0, taxa: 15, extra_saude: 5, margem: 0.2, fonte: "Sphere", base: "pessoa", taxa_propria: false, ...extra });
const nunca = (nome) => item({ nome, estoque: null, contado_em: null, precisa_contar: true, falta_para_calcular: "nunca_contado", status: null,
  status_calculado: null, dias: null, consumo_dia: null, alvo: null, sugestao: null });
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
});

test("cobertura em dias ou em parte das pessoas, sempre para baixo; sem conta, diz o que falta", () => {
  assert.equal(textoCobertura(item()), "Dá para 1,3 dia");
  assert.equal(textoCobertura(item({ dias: 0.9 })), "Dá para 0,9 dia");
  assert.equal(textoCobertura(item({ dias: 2 })), "Dá para 2 dias");
  assert.equal(textoCobertura(item({ dias: null, parte: 0.829 })), "Para 82% das pessoas");
  const sem = (falta) => textoCobertura(item({ dias: null, falta_para_calcular: falta }));
  assert.equal(sem("sem_pessoas"), "Registre as pessoas do abrigo para calcular");
  assert.equal(sem("sem_consumo"), "Falta informar quanto o abrigo gasta por dia");
  assert.equal(sem("sem_taxa"), "Sem valor de referência: marque como está");
  assert.equal(sem("nunca_contado"), "");  // o estoque já diz "Conte para começar"
  assert.equal(sem(null), "");
});

test("contagem velha pede outra; a que nunca houve já está dita no estoque", () => {
  assert.match(textoContar(item({ precisa_contar: true })), /^Conte de novo: a última contagem foi em 28\/12/);
  assert.equal(textoContar(item()), "");
  assert.equal(textoContar(nunca("X")), "");
});

test("pedir em um toque: a sugestão da API mais o que já vem; pedido menor que o preciso oferece o resto", () => {
  assert.deepEqual(pedidoSugerido(item()), { texto: "Pedir 6.320 litros", quantidade: 6320 });
  assert.deepEqual(pedidoSugerido(item({ sugestao: 6120, vindo: 200, pedida: 200 })), { texto: "Pedir mais 6.120 litros", quantidade: 6320 });
  assert.deepEqual(pedidoSugerido(item({ pedida: 5520, aberto: 5520 })), { texto: "Pedir mais 800 litros", quantidade: 6320 });
  assert.equal(pedidoSugerido(item({ pedida: 6320, aberto: 6320 })), null);
  assert.equal(pedidoSugerido(item({ sugestao: 0 })), null);
  assert.equal(pedidoSugerido(nunca("X")), null);
});

test("com conta só dá para aumentar a urgência; sem conta valem os quatro; só pedido não passa por aqui", () => {
  assert.deepEqual(opcoesDeStatus(item({ status_calculado: "ok" })), ["urgente", "precisa"]);
  assert.deepEqual(opcoesDeStatus(item({ status_calculado: "urgente" })), []);
  assert.deepEqual(opcoesDeStatus(nunca("X")), ["urgente", "precisa", "ok", "sobrando"]);
  assert.deepEqual(opcoesDeStatus(soPedido()), []);
});

test("o que foi pedido: em aberto e a caminho", () => {
  assert.equal(textoPedidoDoItem(item()), "");
  assert.equal(textoPedidoDoItem(item({ pedida: 1000, aberto: 800, vindo: 200 })), "Pedido: 800 litros em aberto, 200 litros a caminho");
  assert.equal(textoPedidoDoItem(item({ vindo: 200 })), "200 litros a caminho");
});

test("a conta por extenso diz taxa, margem, consumo, alvo e fonte", () => {
  assert.deepEqual(contaPorExtenso(item()), ["Cada pessoa usa 15 litros por dia, e quem é gestante ou tem problema de saúde, mais 5 litros.",
    "Com 20% de margem, o abrigo usa 1.116 litros por dia.", "Para 7 dias, são 7.812 litros.", "Fonte: Sphere."]);
  assert.deepEqual(contaPorExtenso(item({ nome: "Colchões", unidade: "unidades", tipo_item: "por_pessoa", taxa: 1, consumo_dia: null, alvo: 60 })),
    ["Cada pessoa precisa de 1 unidade.", "Para todas as pessoas do abrigo: 60 unidades.", "Fonte: Sphere."]);
  assert.deepEqual(contaPorExtenso(item({ nome: "Diesel", taxa: 100, extra_saude: 0, consumo_dia: 120, alvo: 840, fonte: null, base: "abrigo", taxa_propria: true })),
    ["O abrigo informou o gasto por dia. Com 20% de margem, são 120 litros por dia.", "Para 7 dias, são 840 litros."]);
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
