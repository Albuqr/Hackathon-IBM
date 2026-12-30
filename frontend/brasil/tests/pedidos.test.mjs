// Funções puras dos pedidos (frontend/brasil/static/pedidos.js). Rodar: node --test frontend/brasil/tests/pedidos.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { ESTADO, textoPedido, ordenarPedidos, origensPossiveis, avisoChegada, avisoPedidosIndisponiveis, avisoMudou,
  avisoJaRecebido, faltaParaMandar, textoConfirmarEnvio, fonteDe, textoSaida, avisoSaidasIndisponiveis, textoConfirmarCancelamento,
  faltaParaCancelar } from "../static/pedidos.js";

const pedido = (extra = {}) => ({ id: 1, abrigo_id: 10, abrigo_nome: "Ginásio Fictício", item_id: 3, item_nome: "Água", unidade: "litros",
  so_necessidade: false, prioridade: "urgente", quantidade: 200, estado: "aberto", fonte: null, ...extra });
const sobra = (id, quantidade) => ({ id, nome: "Água", status: "sobrando", quantidade, unidade: "litros" });
const abrigo = (id, nome, sobras = []) => ({ id, nome, necessidades: [], sobras });

test("o nome de cada estado do pedido na tela", () => {
  assert.deepEqual(ESTADO, { aberto: "Aberto", escalado: "Escalado para a Área", a_caminho: "A caminho", recebido: "Recebido",
    fechado: "Fechado" });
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

test("pedidos por abrigo (nome), Urgente antes de Precisa, depois o nome do item", () => {
  const lista = [
    pedido({ id: 1, abrigo_nome: "Zona Norte", prioridade: "urgente", item_nome: "Água" }),
    pedido({ id: 2, abrigo_nome: "Ábaco", prioridade: "precisa", item_nome: "Cobertores" }),
    pedido({ id: 3, abrigo_nome: "Ábaco", prioridade: "urgente", item_nome: "Roupas" }),
    pedido({ id: 4, abrigo_nome: "Ábaco", prioridade: "precisa", item_nome: "Água" }),
    pedido({ id: 5, abrigo_nome: "Ábaco", prioridade: null, item_nome: "Colchões" }),
  ];
  assert.deepEqual(ordenarPedidos(lista).map((p) => p.id), [3, 4, 2, 5, 1]);
});

test("ordenar pedidos não mexe na lista recebida", () => {
  const lista = [pedido({ id: 1, abrigo_nome: "Zona" }), pedido({ id: 2, abrigo_nome: "Ábaco" })];
  const ordenada = ordenarPedidos(lista);
  assert.deepEqual(lista.map((p) => p.id), [1, 2]);
  assert.notEqual(ordenada, lista);
});

test("origens possíveis: abrigos da visão com Sobrando do item, e o limite é o menor entre a sobra e o aberto", () => {
  const painel = [abrigo(20, "Origem Grande", [sobra(3, 500)]), abrigo(21, "Origem Pequena", [sobra(3, 80)])];
  assert.deepEqual(origensPossiveis(pedido({ quantidade: 200 }), painel), [
    { id: 20, nome: "Origem Grande", sobra: 500, limite: 200 },
    { id: 21, nome: "Origem Pequena", sobra: 80, limite: 80 },
  ]);
});

test("origem com sobra igual ao aberto tem o limite igual aos dois", () => {
  assert.deepEqual(origensPossiveis(pedido({ quantidade: 200 }), [abrigo(20, "Origem", [sobra(3, 200)])]),
    [{ id: 20, nome: "Origem", sobra: 200, limite: 200 }]);
});

test("origens possíveis: só quem tem Sobrando deste item, com quantidade, e nunca o próprio destino", () => {
  const painel = [
    abrigo(10, "Ginásio Fictício", [sobra(3, 900)]),  // o próprio destino
    abrigo(20, "Sobra de outro item", [sobra(4, 900)]),
    abrigo(21, "Sobra sem quantidade", [sobra(3, null)]),
    abrigo(22, "Nada sobrando"),
    abrigo(23, "Origem", [sobra(4, 10), sobra(3, 50)]),
  ];
  assert.deepEqual(origensPossiveis(pedido({ quantidade: 200 }), painel), [{ id: 23, nome: "Origem", sobra: 50, limite: 50 }]);
});

test("origens possíveis em ordem de nome do abrigo", () => {
  const painel = [abrigo(22, "Zona", [sobra(3, 10)]), abrigo(21, "Ábaco", [sobra(3, 10)]), abrigo(23, "Casa", [sobra(3, 10)])];
  assert.deepEqual(origensPossiveis(pedido(), painel).map((o) => o.nome), ["Ábaco", "Casa", "Zona"]);
});

test("profissional ou veículo não tem origem de abrigo (só doador ou órgão)", () => {
  const painel = [abrigo(20, "Origem", [sobra(3, 500)])];
  assert.deepEqual(origensPossiveis(pedido({ so_necessidade: true, quantidade: 1 }), painel), []);
});

test("sem nenhum abrigo com sobra, nenhuma origem", () => {
  assert.deepEqual(origensPossiveis(pedido(), []), []);
  assert.deepEqual(origensPossiveis(pedido(), [abrigo(20, "Origem")]), []);
});

test("aviso da chegada quando o item continua Urgente ou Precisa sem quantidade", () => {
  for (const status of ["urgente", "precisa"]) {
    assert.equal(avisoChegada(pedido({ quantidade: 200 }), { status, quantidade: null }), "Chegaram 200 litros de Água. Ainda precisa?", status);
  }
  assert.equal(avisoChegada(pedido({ quantidade: 2.5, unidade: "litros" }), { status: "precisa", quantidade: null }),
    "Chegaram 2,5 litros de Água. Ainda precisa?");
});

test("sem aviso quando o item ficou com quantidade, OK, Sobrando ou saiu da lista", () => {
  const p = pedido();
  assert.equal(avisoChegada(p, { status: "urgente", quantidade: 100 }), null);
  assert.equal(avisoChegada(p, { status: "precisa", quantidade: 100 }), null);
  assert.equal(avisoChegada(p, { status: "ok", quantidade: null }), null);
  assert.equal(avisoChegada(p, { status: "ok", quantidade: 150 }), null);
  assert.equal(avisoChegada(p, { status: "sobrando", quantidade: null }), null);
  assert.equal(avisoChegada(p, null), null);
});

test("aviso da chegada de 1 unidade usa o verbo no singular e a unidade no singular", () => {
  assert.equal(avisoChegada(pedido({ quantidade: 1, unidade: "veículos", item_nome: "Ambulância" }), { status: "precisa", quantidade: null }),
    "Chegou 1 veículo de Ambulância. Ainda precisa?");
  assert.equal(avisoChegada(pedido({ quantidade: 1, unidade: "litros" }), { status: "urgente", quantidade: null }),
    "Chegou 1 litro de Água. Ainda precisa?");
});

test("aviso da chegada de outra quantidade segue no plural, inclusive 0,5 e 2", () => {
  const sem = { status: "urgente", quantidade: null };
  assert.equal(avisoChegada(pedido({ quantidade: 2, unidade: "veículos", item_nome: "Ambulância" }), sem), "Chegaram 2 veículos de Ambulância. Ainda precisa?");
  assert.equal(avisoChegada(pedido({ quantidade: 0.5, unidade: "litros" }), sem), "Chegaram 0,5 litros de Água. Ainda precisa?");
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
  assert.equal(avisoJaRecebido(pedido({ item_nome: "Cobertores" })), "Cobertores: esse pedido já foi recebido em outra tela.");
  assert.equal(avisoJaRecebido(pedido({ item_nome: "Cobertores" }), ""), "Cobertores: esse pedido já foi recebido em outra tela.");
});

test("409 no Chegou: o aviso usa a frase da API (recebido ou cancelado pela região)", () => {
  assert.equal(avisoJaRecebido(pedido({ item_nome: "Colchões" }), "Este envio foi cancelado pela região; o que falta voltou a ser pedido."),
    "Colchões: Este envio foi cancelado pela região; o que falta voltou a ser pedido.");
  assert.equal(avisoJaRecebido(pedido({ item_nome: "Colchões" }), "Este pedido já foi recebido."), "Colchões: Este pedido já foi recebido.");
});

test("Mandar acima do limite diz o máximo, com a unidade, e aponta a quantidade", () => {
  assert.deepEqual(faltaParaMandar({ quantidade: "250", limite: 200, unidade: "litros", doador: false, nome: "" }),
    { campo: "quantidade", texto: "O máximo é 200 litros." });
  assert.deepEqual(faltaParaMandar({ quantidade: "2", limite: 1, unidade: "veículos", doador: true, nome: "Defesa Civil" }),
    { campo: "quantidade", texto: "O máximo é 1 veículo." });
});

test("Mandar do doador sem nome pede o nome e aponta o campo do nome", () => {
  for (const nome of ["", "   "]) {
    assert.deepEqual(faltaParaMandar({ quantidade: "100", limite: 200, unidade: "litros", doador: true, nome }),
      { campo: "nome", texto: "Informe o nome do doador ou órgão." }, JSON.stringify(nome));
  }
});

test("Mandar válido não tem o que apontar: no limite, de outro abrigo sem nome, ou do doador com nome", () => {
  assert.equal(faltaParaMandar({ quantidade: "200", limite: 200, unidade: "litros", doador: false, nome: "" }), null);
  assert.equal(faltaParaMandar({ quantidade: "50", limite: 200, unidade: "litros", doador: true, nome: "Defesa Civil" }), null);
});

test("Mandar sem quantidade, com zero ou negativa pede a quantidade e aponta o campo, antes do nome", () => {
  for (const quantidade of ["", "  ", "0", "-5"]) {
    assert.deepEqual(faltaParaMandar({ quantidade, limite: 200, unidade: "litros", doador: true, nome: "" }),
      { campo: "quantidade", texto: "Informe a quantidade." }, JSON.stringify(quantidade));
  }
});

const colchoes = (extra = {}) => pedido({ abrigo_nome: "Abrigo Eldorado Fictício", item_nome: "Colchões de Ginásio", unidade: "unidades", ...extra });

test("confirmar o Mandar de outro abrigo repete a quantidade com unidade, o item, a origem e o destino", () => {
  assert.equal(textoConfirmarEnvio(colchoes(), 2, "Escola Estadual Fictícia"),
    "Mandar 2 unidades de Colchões de Ginásio de Escola Estadual Fictícia para Abrigo Eldorado Fictício?");
});

test("confirmar o Mandar do doador usa o nome do doador como origem", () => {
  assert.equal(textoConfirmarEnvio(colchoes(), 10, "Defesa Civil Fictícia"),
    "Mandar 10 unidades de Colchões de Ginásio de Defesa Civil Fictícia para Abrigo Eldorado Fictício?");
});

test("confirmar o Mandar de 1 usa a unidade no singular", () => {
  assert.equal(textoConfirmarEnvio(colchoes(), 1, "Escola Estadual Fictícia"),
    "Mandar 1 unidade de Colchões de Ginásio de Escola Estadual Fictícia para Abrigo Eldorado Fictício?");
});

test("confirmar o Mandar de quantidade decimal usa o formato do Brasil e o plural", () => {
  assert.equal(textoConfirmarEnvio(pedido({ abrigo_nome: "Abrigo Eldorado Fictício" }), 0.5, "Escola Estadual Fictícia"),
    "Mandar 0,5 litros de Água de Escola Estadual Fictícia para Abrigo Eldorado Fictício?");
});

// ── centros de distribuição (ADR 0013): origem do Mandar e "O que saiu" ──
const centro = (id, nome, sobras = []) => ({ id, nome, necessidades: [], sobras, visao: null });
const origem = (o) => ({ nome: o.nome, sobra: o.sobra, limite: o.limite, fonte: fonteDe(o) });

test("origem de centro: o nome com o prefixo, o limite e a fonte pronta para o envio", () => {
  const origens = origensPossiveis(pedido({ quantidade: 200 }), [], [centro(30, "Norte", [sobra(3, 500)])]);
  assert.deepEqual(origens.map(origem), [
    { nome: "Centro: Norte", sobra: 500, limite: 200, fonte: { tipo: "centro", centro_id: 30 } },
  ]);
});

test("origem de abrigo traz a fonte pronta para o envio", () => {
  const origens = origensPossiveis(pedido({ quantidade: 200 }), [abrigo(20, "Origem", [sobra(3, 80)])], []);
  assert.deepEqual(origens.map(origem), [{ nome: "Origem", sobra: 80, limite: 80, fonte: { tipo: "abrigo", abrigo_id: 20 } }]);
});

test("origens possíveis juntam abrigos e centros, cada um com a sua fonte, em ordem de nome", () => {
  const abrigos = [abrigo(22, "Zona", [sobra(3, 10)]), abrigo(21, "Ábaco", [sobra(3, 10)])];
  const origens = origensPossiveis(pedido(), abrigos, [centro(30, "Norte", [sobra(3, 10)])]);
  assert.deepEqual(origens.map((o) => [o.nome, fonteDe(o)]), [
    ["Ábaco", { tipo: "abrigo", abrigo_id: 21 }],
    ["Centro: Norte", { tipo: "centro", centro_id: 30 }],
    ["Zona", { tipo: "abrigo", abrigo_id: 22 }],
  ]);
});

test("origem de centro: só com Sobrando deste item e com quantidade", () => {
  const centros = [
    centro(30, "Sobra de outro item", [sobra(4, 900)]),
    centro(31, "Sobra sem quantidade", [sobra(3, null)]),
    centro(32, "Nada sobrando"),
    centro(33, "Origem", [sobra(4, 10), sobra(3, 50)]),
  ];
  assert.deepEqual(origensPossiveis(pedido({ quantidade: 200 }), [], centros).map(origem), [
    { nome: "Centro: Origem", sobra: 50, limite: 50, fonte: { tipo: "centro", centro_id: 33 } },
  ]);
});

test("um centro que pede nunca é origem do próprio pedido", () => {
  const doCentro = pedido({ abrigo_id: 30, quantidade: 200 });
  const centros = [centro(30, "Próprio", [sobra(3, 900)]), centro(31, "Outro", [sobra(3, 900)])];
  assert.deepEqual(origensPossiveis(doCentro, [], centros).map((o) => o.nome), ["Centro: Outro"]);
});

test("centro inativo não é origem, e o ativo com a mesma sobra continua sendo", () => {
  const centros = [{ ...centro(30, "Ativo", [sobra(3, 500)]), ativo: true }, { ...centro(31, "Inativo", [sobra(3, 500)]), ativo: false }];
  assert.deepEqual(origensPossiveis(pedido({ quantidade: 200 }), [], centros).map(origem), [
    { nome: "Centro: Ativo", sobra: 500, limite: 200, fonte: { tipo: "centro", centro_id: 30 } },
  ]);
});

test("profissional ou veículo não tem origem de centro (só doador ou órgão)", () => {
  assert.deepEqual(origensPossiveis(pedido({ so_necessidade: true, quantidade: 1 }), [], [centro(30, "Norte", [sobra(3, 500)])]), []);
});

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
    abrigo_nome: "Abrigo Eldorado Fictício" })), "Cancelar o envio de 10 peças de Roupas para Abrigo Eldorado Fictício?");
});

test("confirmar o cancelamento de 1 usa a unidade no singular, e de quantidade decimal o formato do Brasil", () => {
  assert.equal(textoConfirmarCancelamento(pedido({ quantidade: 1, unidade: "peças", item_nome: "Roupas", abrigo_nome: "Abrigo Eldorado Fictício" })),
    "Cancelar o envio de 1 peça de Roupas para Abrigo Eldorado Fictício?");
  assert.equal(textoConfirmarCancelamento(pedido({ quantidade: 2.5, abrigo_nome: "Abrigo Eldorado Fictício" })),
    "Cancelar o envio de 2,5 litros de Água para Abrigo Eldorado Fictício?");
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
