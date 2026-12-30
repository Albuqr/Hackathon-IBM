// Funções puras dos pedidos (frontend/brasil/static/pedidos.js). Rodar: node --test frontend/brasil/tests/pedidos.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { ESTADO, textoPedido, avisoPedidosIndisponiveis, avisoMudou,
  avisoJaRecebido, textoSaida, avisoSaidasIndisponiveis, textoConfirmarCancelamento,
  faltaParaCancelar, situacaoDoEnvio, rotuloChegou, textoAConfirmar, textosDosAvisos,
  textoChegouMais, textoContestacao } from "../static/pedidos.js";

const pedido = (extra = {}) => ({ id: 1, abrigo_id: 10, abrigo_nome: "Ginásio Fictício", item_id: 3, item_nome: "Água", unidade: "litros",
  so_necessidade: false, prioridade: "urgente", quantidade: 200, estado: "aberto", fonte: null, ...extra });

test("o nome de cada estado do pedido na tela", () => {
  assert.deepEqual(ESTADO, { aberto: "Aberto", escalado: "Escalado para a Área", aguardando_saida: "Aguardando saída",
    a_caminho: "A caminho", recebido: "Recebido", fechado: "Fechado" });
});

test("texto do pedido a caminho: quantidade com unidade, item e a fonte", () => {
  assert.equal(textoPedido(pedido({ estado: "a_caminho", fonte: "Doador: Doador Fictício" })), "200 litros de Água · Doador: Doador Fictício");
  assert.equal(textoPedido(pedido({ estado: "a_caminho", fonte: "Outro abrigo da região" })), "200 litros de Água · Outro abrigo da região");
});

test("texto do pedido sem fonte (aberto ou escalado) não deixa o separador solto", () => {
  assert.equal(textoPedido(pedido({ fonte: null })), "200 litros de Água");
  assert.equal(textoPedido(pedido({ estado: "escalado" })), "200 litros de Água");
});

test("texto do pedido usa o singular só para 1 e o formato de número do Brasil", () => {
  assert.equal(textoPedido(pedido({ quantidade: 1, unidade: "veículos", item_nome: "Ambulância", fonte: "Doador: Defesa Civil Fictícia" })),
    "1 veículo de Ambulância · Doador: Defesa Civil Fictícia");
  assert.equal(textoPedido(pedido({ quantidade: 2.5, unidade: "litros" })), "2,5 litros de Água");
});

test("aviso de que os pedidos a caminho não carregaram só quando a lista é null, não quando está vazia", () => {
  assert.equal(avisoPedidosIndisponiveis(null), "Não deu para carregar os pedidos a caminho. Recarregue a página.");
  assert.equal(avisoPedidosIndisponiveis([]), null);
  assert.equal(avisoPedidosIndisponiveis([pedido({ estado: "a_caminho" })]), null);
});

test("aviso do 409 do Regional diz o item e o abrigo, que o pedido mudou, e mantém a frase da API", () => {
  assert.equal(avisoMudou(pedido(), "O pedido já foi escalado."),
    "Água de Ginásio Fictício: o pedido mudou em outra tela. O pedido já foi escalado.");
});

test("aviso do 409 do Regional sem frase da API não deixa espaço sobrando", () => {
  assert.equal(avisoMudou(pedido(), ""), "Água de Ginásio Fictício: o pedido mudou em outra tela.");
});

test("aviso do abrigo quando outra tela já recebeu o pedido diz o item", () => {
  assert.equal(avisoJaRecebido(pedido({ item_nome: "Cobertores" }), "Passou o prazo para confirmar."), "Cobertores: Passou o prazo para confirmar.");
});

// ── "O que saiu" (ADR 0013) ──
const saida = (extra = {}) => ({ item_nome: "Água", unidade: "litros", quantidade: 200, enviado_em: "2026-12-15T10:00:00+00:00",
  destino: "Outro abrigo da região", ...extra });

test("texto da saída: quantidade com unidade, item e o destino sem nome", () => {
  assert.equal(textoSaida(saida()), "200 litros de Água · Outro abrigo da região");
});

test("texto da saída usa o singular só para 1 e o formato de número do Brasil", () => {
  assert.equal(textoSaida(saida({ quantidade: 1, unidade: "veículos", item_nome: "Ambulância" })),
    "1 veículo de Ambulância · Outro abrigo da região");
  assert.equal(textoSaida(saida({ quantidade: 2.5 })), "2,5 litros de Água · Outro abrigo da região");
});

test("aviso de que o que saiu não carregou só quando a lista é null, não quando está vazia", () => {
  assert.equal(avisoSaidasIndisponiveis(null), "Não deu para carregar o que saiu. Recarregue a página.");
  assert.equal(avisoSaidasIndisponiveis([]), null);
  assert.equal(avisoSaidasIndisponiveis([saida()]), null);
});

// ── cancelar o envio (Contrato A da sprint regional-lote-1) ──
test("confirmar o cancelamento repete a quantidade com unidade, o item e o destino", () => {
  assert.equal(textoConfirmarCancelamento(pedido({ estado: "a_caminho", quantidade: 10, unidade: "peças", item_nome: "Roupas",
    abrigo_nome: "Abrigo Eldorado Fictício" })), "Cancelar o envio de 10 peças de Roupas para Abrigo Eldorado Fictício? A quantidade volta para a origem. O que ainda falta volta a ser pedido.");
});

test("confirmar o cancelamento de 1 usa a unidade no singular, e de quantidade decimal o formato do Brasil", () => {
  assert.equal(textoConfirmarCancelamento(pedido({ quantidade: 1, unidade: "peças", item_nome: "Roupas", abrigo_nome: "Abrigo Eldorado Fictício" })),
    "Cancelar o envio de 1 peça de Roupas para Abrigo Eldorado Fictício? A quantidade volta para a origem. O que ainda falta volta a ser pedido.");
  assert.equal(textoConfirmarCancelamento(pedido({ quantidade: 2.5, abrigo_nome: "Abrigo Eldorado Fictício" })),
    "Cancelar o envio de 2,5 litros de Água para Abrigo Eldorado Fictício? A quantidade volta para a origem. O que ainda falta volta a ser pedido.");
});

test("motivo de 3 a 500 caracteres depois de tirar os espaços das pontas não falta nada", () => {
  for (const motivo of ["abc", "  abc  ", "Carga errada, volta para o estoque", "x".repeat(500), ` ${"x".repeat(500)} `]) {
    assert.equal(faltaParaCancelar(motivo), null, JSON.stringify(motivo));
  }
});

test("motivo vazio, só de espaços ou com menos de 3 caracteres diz que faltam 3 caracteres", () => {
  for (const motivo of ["", "   ", "ab", "  ab  "]) {
    assert.match(faltaParaCancelar(motivo), /3/, JSON.stringify(motivo));
  }
});

test("motivo com mais de 500 caracteres diz que o máximo é 500", () => {
  assert.match(faltaParaCancelar("x".repeat(501)), /500/);
});

// ---------- a saída que a origem confirma (ADR 0020) ----------
const AGORA = new Date(2026, 11, 30, 14, 40);

test("cancelar o que ainda não saiu não promete devolver nada à origem, e o de doador não fala dela", () => {
  assert.match(textoConfirmarCancelamento(pedido({ estado: "aguardando_saida", fonte_tipo: "abrigo" })), /ainda não saiu: o estoque da origem não muda/);
  assert.doesNotMatch(textoConfirmarCancelamento(pedido({ estado: "a_caminho", fonte_tipo: "doador" })), /origem/);
});

test("chegou mais do que o enviado: o que entra agora, o que fica em análise e a resposta", () => {
  assert.equal(textoChegouMais(pedido(), 50), "O envio é de 200 litros, e só isso entra agora. A diferença, 50 litros, vai para o Regional decidir.");
  const c = { item_nome: "Água", unidade: "litros", extra: 50, aceita: null };
  assert.equal(textoContestacao(c), "Em análise com o Regional: 50 litros a mais de Água");
  assert.match(textoContestacao({ ...c, aceita: true }), /^O Regional aceitou 50 litros a mais de Água/);
  assert.match(textoContestacao({ ...c, aceita: false }), /^O Regional não aceitou 50 litros a mais de Água/);
});

test("a faixa diz o que confirmar e até que horas; em outro dia, diz o dia", () => {
  const s = { item_nome: "Água", unidade: "litros", quantidade: 200, prazo: new Date(2026, 11, 30, 16, 40).toISOString() };
  assert.equal(textoAConfirmar(s, AGORA), "Confirme a saída de 200 litros de Água até 16:40");
  assert.match(textoAConfirmar({ ...s, prazo: new Date(2026, 11, 31, 2, 40).toISOString() }, AGORA), /até .*31.*02:40/);
});

test("a faixa conta o que há para contar e pedir, no singular e no plural, e cala o zero", () => {
  assert.deepEqual(textosDosAvisos({ contar: 3, pedir: 1 }), ["3 itens para contar", "1 pedido sugerido"]);
  assert.deepEqual(textosDosAvisos({ contar: 1, pedir: 0 }), ["1 item para contar"]);
  assert.deepEqual(textosDosAvisos({ contar: 0, pedir: 0 }), []);
});

test("o destino lê se o envio aguarda, está a caminho ou venceu, e o botão acompanha", () => {
  assert.equal(situacaoDoEnvio(pedido({ estado: "aguardando_saida" }), AGORA), "Aguardando a origem confirmar a saída");
  assert.equal(rotuloChegou(pedido({ estado: "a_caminho" })), "Chegou");
  const vencido = pedido({ estado: "cancelado", chegou_ate: new Date(2026, 11, 30, 18, 5).toISOString() });
  assert.equal(situacaoDoEnvio(vencido, AGORA), "Não confirmaram a saída. Se chegou mesmo assim, confirme até 18:05.");
  assert.equal(rotuloChegou(vencido), "Chegou mesmo assim");
});
