// Dash Brasil — pedidos (ADR 0012): só funções puras, sem DOM. A tela do Regional (regional.js) e a do abrigo
// (estoque.js) desenham com elas.
import { comUnidade, data } from "./cliente.js";

export const ESTADO = { aberto: "Aberto", escalado: "Escalado para a Área", aguardando_saida: "Aguardando saída", a_caminho: "A caminho", recebido: "Recebido",
  fechado: "Fechado" };
export const PRIORIDADE = ["urgente", "precisa"];
const quantoDe = (p) => `${comUnidade(p.quantidade, p.unidade)} de ${p.item_nome}`;

// "200 litros de Água · Doador: X"; sem fonte (aberto ou escalado), só a quantidade e o item.
export const textoPedido = (p) => [quantoDe(p), p.fonte].filter(Boolean).join(" · ");

// "200 litros de Água · Outro abrigo da região": o que saiu daqui (o destino vem sempre sem nome).
export const textoSaida = (s) => `${quantoDe(s)} · ${s.destino}`;
export const avisoSaidasIndisponiveis = (lista) =>
  (lista === null ? "Não deu para carregar o que saiu. Recarregue a página." : null);

// null: a página não conseguiu carregar os a caminho; [] é só "nenhum a caminho".
export const avisoPedidosIndisponiveis = (lista) =>
  (lista === null ? "Não deu para carregar os pedidos a caminho. Recarregue a página." : null);

// 409 no Regional: qual pedido mudou em outra tela, seguido da frase da API.
export const avisoMudou = (p, erro) => [`${p.item_nome} de ${p.abrigo_nome}: o pedido mudou em outra tela.`, erro].filter(Boolean).join(" ");

// 409 no abrigo: a frase da API diz se outra tela já resolveu o envio ou se passou o prazo de confirmar.
export const avisoJaRecebido = (p, erro) => `${p.item_nome}: ${erro}`;

// Até quando: só a hora, se é hoje; senão, com o dia.
export function ate(iso, agora = new Date()) {
  const d = new Date(iso);
  return d.toDateString() === agora.toDateString()
    ? new Intl.DateTimeFormat("pt-BR", { hour: "2-digit", minute: "2-digit" }).format(d) : data(iso);
}

// O que vem para o abrigo, sob o texto do pedido (ADR 0020).
export function situacaoDoEnvio(p, agora) {
  if (p.chegou_ate) return `Não confirmaram a saída. Se chegou mesmo assim, confirme até ${ate(p.chegou_ate, agora)}.`;
  if (p.estado === "aguardando_saida") return "Aguardando a origem confirmar a saída";
  return p.enviado_em ? `enviado ${data(p.enviado_em)}` : "";
}
export const rotuloChegou = (p) => (p.chegou_ate ? "Chegou mesmo assim" : "Chegou");

// Chegou mais do que o enviado (ADR 0026): o que o gestor lê ao digitar, e a resposta na faixa dele.
export const textoChegouMais = (p, extra) =>
  `O envio é de ${comUnidade(p.quantidade, p.unidade)}, e só isso entra agora. A diferença, ${comUnidade(extra, p.unidade)}, vai para o Regional decidir.`;
export function textoContestacao(c) {
  const oque = `${comUnidade(c.extra, c.unidade)} a mais de ${c.item_nome}`;
  if (c.aceita === null) return `Em análise com o Regional: ${oque}`;
  return c.aceita ? `O Regional aceitou ${oque}. Já está no estoque, a não ser que você tenha contado de novo.` : `O Regional não aceitou ${oque}. O estoque ficou como estava.`;
}

// A faixa do gestor da origem.
export const textoAConfirmar = (s, agora) => `Confirme a saída de ${quantoDe(s)} até ${ate(s.prazo, agora)}`;
export function textosDosAvisos({ contar, pedir }) {
  return [contar && `${contar} ${contar === 1 ? "item" : "itens"} para contar`,
    pedir && `${pedir} ${pedir === 1 ? "pedido sugerido" : "pedidos sugeridos"}`].filter(Boolean);
}

// Confirmação do "Cancelar envio" (ADR 0014), e o que falta no motivo (null quando nada falta).
export function textoConfirmarCancelamento(p) {
  const origem = p.estado === "aguardando_saida" ? "Ele ainda não saiu: o estoque da origem não muda. "
    : p.fonte_tipo === "doador" ? "" : "A quantidade volta para a origem. ";
  return `Cancelar o envio de ${quantoDe(p)} para ${p.abrigo_nome}? ${origem}O que ainda falta volta a ser pedido.`;
}
export function faltaParaCancelar(motivo) {
  const n = motivo.trim().length;
  if (n < 3) return "Escreva o motivo, com pelo menos 3 caracteres.";
  return n > 500 ? "O motivo pode ter até 500 caracteres." : null;
}
