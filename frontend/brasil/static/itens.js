// Dash Brasil — os cartões do estoque (ADR 0019): só funções puras, sem DOM. A conta vem pronta da API; aqui se decide a
// ordem, os textos e o que a tela oferece. Quem desenha é estoque.js.
import { comUnidade, data, porNome, NOME_STATUS } from "./cliente.js";
import { PRIORIDADE } from "./pedidos.js";

export const ORDEM = ["urgente", "precisa", "ok", "sobrando"];  // do pior para o melhor
const numero = (n) => new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 }).format(n);
export const soPedido = (x) => x.tipo_item === "so_pedido";
// alimentos, cesta, roupas: ninguém deu um valor de referência, então nunca há conta
const semTaxa = (x) => !soPedido(x) && x.base !== "abrigo" && x.taxa == null;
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
  if (x.estoque == null) return semTaxa(x) ? "" : "Conte para começar";
  const q = comUnidade(x.estoque, x.unidade);
  return x.estimado ? `~${q}, estimado` : q;
}

const FALTA_PARA_CALCULAR = {
  sem_pessoas: "Registre as pessoas do abrigo para calcular",
  sem_consumo: "Falta informar quanto o abrigo gasta por dia",
};
export function textoCobertura(x) {
  if (x.dias != null) return `Dá para ${numero(x.dias)} ${x.dias < 2 ? "dia" : "dias"}`;
  if (x.parte != null) return `Para ${Math.floor(x.parte * 100 + 1e-6)}% das pessoas`;
  if (semTaxa(x)) return "Sem cálculo automático. Marque se falta ou sobra.";
  return FALTA_PARA_CALCULAR[x.falta_para_calcular] || "";
}

export const textoContar = (x) =>
  (x.precisa_contar && x.contado_em ? `Conte de novo: a última contagem foi em ${data(x.contado_em)}` : "");

// Quanto ainda vale pedir, fora o que já foi pedido; 0 quando não falta nada.
export const pedidoSugerido = (x) => Math.max(0, (x.sugestao || 0) - x.aberto);
export function textoSugestao(x) {
  const n = pedidoSugerido(x);
  return n ? `Sugestão: ${comUnidade(n, x.unidade)}, para ${x.tipo_item === "por_pessoa" ? "todas as pessoas" : "7 dias"}. Você pode pedir menos.` : "";
}

// Quanto do pictograma enche, de 0 a 1: o estoque diante do alvo; sem conta, um degrau por status.
export function nivel(x) {
  if (x.alvo) return Math.min(1, Math.max(0, x.estoque / x.alvo));
  return { urgente: 0.1, precisa: 0.4, ok: 0.75, sobrando: 1 }[x.status] ?? 0;
}

// Sem conta não há sugestão: o cartão fechado pede a quantidade, até haver um pedido.
export const pedeQuantidade = (x) => falta(x) && !x.status_calculado && x.pedida == null;

export function textoPedidoTotal(x) {
  const partes = [[x.aberto, "em aberto"], [x.vindo, "a caminho"]].filter(([n]) => n > 0).map(([n, onde]) => `${numero(n)} ${onde}`);
  return partes.length ? `Pedido total: ${partes.join(" + ")}` : "";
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

// Uma linha por passo, com os números. A margem é a diferença entre o resultado da API e a soma, para a conta sempre fechar.
export function contaPorExtenso(x) {
  if (x.alvo == null) return [];
  const de = (n) => comUnidade(n, x.unidade);
  const vezes = (n, quem, taxa) => `${numero(n)} ${n === 1 ? "pessoa" : "pessoas"}${quem} × ${de(taxa)} = ${de(n * taxa)}`;
  const fonte = x.taxa_propria ? (x.base === "abrigo" ? [] : ["Este abrigo mudou o valor de referência."]) : x.fonte ? [`Fonte: ${x.fonte}.`] : [];
  if (x.tipo_item === "por_pessoa") return [vezes(x.pessoas, "", x.taxa), ...fonte];
  const doAbrigo = x.base === "abrigo", extra = doAbrigo ? 0 : x.extra_saude;
  const soma = doAbrigo ? x.taxa : x.pessoas * x.taxa + x.pessoas_extra * extra;
  return [...(doAbrigo ? [`Gasto informado pelo abrigo: ${de(soma)} por dia`] : [vezes(x.pessoas, "", x.taxa)]),
    ...(extra ? [vezes(x.pessoas_extra, " com saúde ou gestante", extra), `Soma: ${de(soma)} por dia`] : []),
    `Margem de ${numero(x.margem * 100)}%: + ${de(x.consumo_dia - soma)}`, `Resultado: ${de(x.consumo_dia)} por dia`,
    `Para 7 dias: ${de(x.alvo)}`, ...fonte];
}

// Chegou tudo o que faltava, mas a marca do gestor só sai quando ele desfaz (P7): a tela pergunta se ainda vale.
export function avisoChegada(p, x) {
  if (!x.status_manual_em || !PRIORIDADE.includes(x.status_manual) || x.pedida != null) return null;
  return `${Number(p.quantidade) === 1 ? "Chegou" : "Chegaram"} ${comUnidade(p.quantidade, p.unidade)} de ${p.item_nome}. `
    + `O item continua ${NOME_STATUS[x.status_manual]} porque você marcou. Ainda está assim?`;
}
