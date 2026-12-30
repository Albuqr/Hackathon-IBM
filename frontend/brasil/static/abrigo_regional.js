// Dash Brasil — a página de um abrigo para o Regional (ADR 0021): o que falta (com "Mandar"), os envios em curso e os itens,
// só leitura. O estoque e os dias da água não vêm da API por inteiro: com eles daria para calcular a saúde das pessoas.
import { el, acao, avisar, toast, data, iconeEstado, comConfirmacao, comUnidade } from "./cliente.js";
import { textoPedido } from "./pedidos.js";
import { ordenarItens, nivel } from "./itens.js";
import { pictogramaDoItem, corDoItem } from "./pictogramas.js";
import { telaViva, lotacao, selosDoAbrigo, textoVisao, podeAssumir } from "./regional.js";
import { criarGaveta, linhaEnvio, buscarJuntas, textoOrigens, secao } from "./necessidades.js";

// As linhas do cartão, na ordem: quanto cobre, quanto tem, o que foi pedido e a contagem.
export const textosDoItem = (x) => [x.cobertura, x.estoque != null && `Tem ${comUnidade(x.estoque, x.unidade)}`,
  x.pedida > 0 && `Pedido: ${comUnidade(x.pedida, x.unidade)}`,
  x.tipo_item !== "so_pedido" && (x.contado_em ? `Contado em ${data(x.contado_em)}${x.precisa_contar ? ", há mais de 2 dias" : ""}` : "Nunca contado"),
].filter(Boolean);

const cartaoItem = (x) => el("li", { class: `item-cartao ${corDoItem(x)}` }, [el("div", { class: "item-topo-botao so-leitura" }, [
  pictogramaDoItem(x, nivel(x)),
  el("span", { class: "item-topo" }, [el("span", { class: "item-titulo", texto: x.nome }), (x.status || x.tipo_item !== "so_pedido") && iconeEstado(x.status, { tabindex: "0" })]),
  ...textosDoItem(x).map((t) => el("span", { class: "item-meta", texto: t }))])]);

export function iniciarAbrigo(raiz, { id, grupos, msg }) {
  const gaveta = criarGaveta({ msg, titulo: "t-falta", tela: () => tela, necessidades: () => tela.dados().necessidades });
  const tela = telaViva(raiz, { msg, desenhar,
    ocupado: () => gaveta.aberta() || Boolean(raiz.querySelector(".regional-confirmar:not([hidden])")),
    buscar: () => buscarJuntas([acao("abrigo_regional", { p: { abrigo_id: id } }), acao("necessidades_regional"), acao("envios_regional")],
      (abrigo, n, envios) => ({ abrigo, necessidades: n.necessidades.filter((x) => x.abrigo_id === id), envios: envios.filter((x) => x.abrigo_id === id) })) });

  // Assumir e Verificar: depois de feito, a tela vem de novo e o foco vai para o topo, porque o botão some.
  const chamar = (nome, aviso) => async (e) => {
    e.target.disabled = true;
    const r = await acao(nome, { p: { abrigo_id: id } });
    if (!r.ok) { avisar(msg, r.erro); e.target.disabled = false; return; }
    toast(aviso);
    await tela.recarregar();
    document.getElementById("t-falta")?.focus();
  };

  function desenhar({ abrigo: a, necessidades, envios }) {
    const verificar = !a.verificado && comConfirmacao({ rotulo: "Verificar",
      aviso: "Verificado, o abrigo passa a buscar pessoas em todos os abrigos. Não dá para desfazer.",
      confirmar: "Confirmar verificação", fazer: chamar("verificar_abrigo", `${a.nome}: verificado`),
      classes: { abrir: "botao botao-secundario", confirmar: "botao botao-primario", cancelar: "botao botao-neutro" } });
    raiz.replaceChildren(
      el("div", { class: "cartao regional-abrigo" }, [selosDoAbrigo(a, { tabindex: "0" }),
        el("p", { class: "item-meta", texto: [a.endereco, [a.municipio, a.uf].filter(Boolean).join(" · ")].filter(Boolean).join(", ") }),
        el("p", { class: "regional-motivo", texto: textoVisao(a.visao) }), lotacao(a),
        (podeAssumir(a) || verificar) && el("div", { class: "acoes" }, [
          podeAssumir(a) && el("button", { type: "button", class: "botao botao-secundario", texto: "Assumir este abrigo",
            onclick: chamar("assumir_abrigo", "Abrigo assumido. Só você o vê agora.") }),
          verificar && verificar.botao]),
        verificar && verificar.caixa]),
      secao("t-falta", `O que falta (${necessidades.length})`, [necessidades.length
        ? el("ul", { class: "sem-contagem" }, necessidades.map((n) => el("li", {}, [
          el("div", {}, [el("p", { class: "item-titulo", texto: textoPedido(n) }), el("p", { class: "dica" }, [iconeEstado(n.status, { tabindex: "0" }), ` ${textoOrigens(n)}`])]),
          el("button", { type: "button", class: "botao botao-primario", id: `pedido-${n.pedido_id}`, "aria-haspopup": "dialog", texto: "Mandar",
            "aria-label": `Mandar ${n.item_nome}`, onclick: () => gaveta.mandar(n) })])))
        : el("p", { class: "dica", texto: "Nenhum pedido aberto." })]),
      ...(envios.length ? [secao("t-envios", `Aguardando saída e a caminho (${envios.length})`,
        [el("ul", { class: "regional-pedidos" }, envios.map((p) => linhaEnvio(p, { msg, tela: () => tela, titulo: "t-falta" })))])] : []),
      ...(a.itens.length ? grupos.map((g) => [g, a.itens.filter((x) => x.grupo === g.id)]).filter(([, itens]) => itens.length)
        .map(([g, itens]) => secao(`t-${g.id}`, g.nome, [el("ul", { class: "itens itens-leitura" }, ordenarItens(itens).map(cartaoItem))]))
        : [el("p", { class: "dica", texto: "O abrigo ainda não contou nem pediu nada." })]));
  }
}
