// Dash Brasil — os cartões do estoque (ADR 0019): só funções puras, sem DOM. A conta vem pronta da API; aqui se decide a
// ordem, os textos e o que a tela oferece. Quem desenha é estoque.js.
import { comUnidade, data, porNome, NOME_STATUS } from "./cliente.js";
import { PRIORIDADE } from "./pedidos.js";

export const ORDEM = ["urgente", "precisa", "ok", "sobrando"];  // do pior para o melhor
const numero = (n) => new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 }).format(n);
export const soPedido = (x) => x.tipo_item === "so_pedido";
const falta = (x) => PRIORIDADE.includes(x.status);

// Urgente, sem status (nunca contado), Precisa, OK, Sobrando; no fim, o só pedido que ninguém pediu. Não mexe na lista.
export function ordenarItens(lista) {
  const peso = (x) => (x.status ? [0, 2, 3, 4][ORDEM.indexOf(x.status)] : soPedido(x) ? 5 : 1);
  return [...lista].sort((a, b) => peso(a) - peso(b) || porNome(a, b));
}

export function resumoDoGrupo(itens) {
  const usados = itens.filter((x) => x.usa);
  const status = ORDEM.find((s) => usados.some((x) => x.status === s)) || null;
  const emFalta = usados.filter(falta).length;
  const neutro = usados.every(soPedido) ? "Nada pedido" : "Conte para começar";
  return { status, texto: emFalta ? `${emFalta} em falta` : status ? "Nada em falta" : neutro,
    contar: usados.filter((x) => x.precisa_contar).length };
}

export function textoEstoque(x) {
  if (soPedido(x)) return "";
  if (x.estoque == null) return "Conte para começar";
  const q = comUnidade(x.estoque, x.unidade);
  return x.estimado ? `~${q}, estimado` : q;
}

const FALTA_PARA_CALCULAR = {
  sem_pessoas: "Registre as pessoas do abrigo para calcular",
  sem_consumo: "Falta informar quanto o abrigo gasta por dia",
  sem_taxa: "Sem valor de referência: marque como está",
};
export function textoCobertura(x) {
  if (x.dias != null) return `Dá para ${numero(x.dias)} ${x.dias < 2 ? "dia" : "dias"}`;
  if (x.parte != null) return `Para ${Math.floor(x.parte * 100 + 1e-6)}% das pessoas`;
  return FALTA_PARA_CALCULAR[x.falta_para_calcular] || "";
}

export const textoContar = (x) =>
  (x.precisa_contar && x.contado_em ? `Conte de novo: a última contagem foi em ${data(x.contado_em)}` : "");

// O pedido em um toque. `quantidade` é tudo o que falta chegar, com o que já vem, como a API espera.
export function pedidoSugerido(x) {
  const resto = (x.sugestao || 0) - x.aberto;
  if (resto <= 0) return null;
  return { texto: `${x.pedida == null ? "Pedir" : "Pedir mais"} ${comUnidade(resto, x.unidade)}`, quantidade: x.sugestao + x.vindo };
}

export function textoPedidoDoItem(x) {
  const vindo = x.vindo > 0 ? `${comUnidade(x.vindo, x.unidade)} a caminho` : "";
  return x.aberto > 0 ? [`Pedido: ${comUnidade(x.aberto, x.unidade)} em aberto`, vindo].filter(Boolean).join(", ") : vindo;
}

// Com conta, só o que é pior que o calculado (a API recusa o resto).
export function opcoesDeStatus(x) {
  if (soPedido(x)) return [];
  return x.status_calculado ? ORDEM.slice(0, ORDEM.indexOf(x.status_calculado)) : ORDEM;
}

export function contaPorExtenso(x) {
  if (x.alvo == null) return [];
  const de = (n) => comUnidade(n, x.unidade);
  const fonte = x.taxa_propria ? (x.base === "abrigo" ? [] : ["Este abrigo mudou o valor de referência."]) : x.fonte ? [`Fonte: ${x.fonte}.`] : [];
  if (x.tipo_item === "por_pessoa") return [`Cada pessoa precisa de ${de(x.taxa)}.`, `Para todas as pessoas do abrigo: ${de(x.alvo)}.`, ...fonte];
  const margem = `${numero(x.margem * 100)}% de margem`;
  const gasto = x.base === "abrigo" ? [`O abrigo informou o gasto por dia. Com ${margem}, são ${de(x.consumo_dia)} por dia.`]
    : [`Cada pessoa usa ${de(x.taxa)} por dia${x.extra_saude ? `, e quem é gestante ou tem problema de saúde, mais ${de(x.extra_saude)}` : ""}.`,
      `Com ${margem}, o abrigo usa ${de(x.consumo_dia)} por dia.`];
  return [...gasto, `Para 7 dias, são ${de(x.alvo)}.`, ...fonte];
}

// Chegou tudo o que faltava, mas a marca do gestor só sai quando ele desfaz (P7): a tela pergunta se ainda vale.
export function avisoChegada(p, x) {
  if (!x.status_manual_em || !PRIORIDADE.includes(x.status_manual) || x.pedida != null) return null;
  return `${Number(p.quantidade) === 1 ? "Chegou" : "Chegaram"} ${comUnidade(p.quantidade, p.unidade)} de ${p.item_nome}. `
    + `O item continua ${NOME_STATUS[x.status_manual]} porque você marcou. Ainda está assim?`;
}
