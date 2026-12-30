// Dash Brasil — pedidos (ADR 0012): só funções puras, sem DOM. A tela do Regional (regional.js) e a do abrigo
// (estoque.js) desenham com elas.
import { comUnidade, data, porNome } from "./cliente.js";

export const ESTADO = { aberto: "Aberto", escalado: "Escalado para a Área", aguardando_saida: "Aguardando saída", a_caminho: "A caminho", recebido: "Recebido",
  fechado: "Fechado" };
export const PRIORIDADE = ["urgente", "precisa"];
const quantoDe = (p) => `${comUnidade(p.quantidade, p.unidade)} de ${p.item_nome}`;

// "200 litros de Água · Doador: X"; sem fonte (aberto ou escalado), só a quantidade e o item.
export const textoPedido = (p) => [quantoDe(p), p.fonte].filter(Boolean).join(" · ");

// Por abrigo (nome), Urgente antes de Precisa (sem prioridade por último), depois o nome do item. Não mexe na lista.
export function ordenarPedidos(lista) {
  const peso = (p) => (PRIORIDADE.includes(p.prioridade) ? PRIORIDADE.indexOf(p.prioridade) : PRIORIDADE.length);
  return [...lista].sort((a, b) => porNome(a, b, "abrigo_nome") || peso(a) - peso(b) || porNome(a, b, "item_nome"));
}

// De onde o Regional pode mandar: outro abrigo ou centro do painel com Sobrando do item, com quantidade. O limite é o menor entre
// a sobra e o aberto (Q17: menos sobra que o aberto vira envio parcial). Profissional ou veículo: só doador ou órgão.
// No centro, `nome` diz que é um centro e `centro` é só o nome dele; centro inativo não manda.
export function origensPossiveis(p, abrigos, centros = []) {
  if (p.so_necessidade) return [];
  const dosCentros = centros.filter((c) => c.ativo !== false).map((c) => ({ ...c, nome: `Centro: ${c.nome}`, centro: c.nome }));
  return [...abrigos, ...dosCentros].filter((a) => a.id !== p.abrigo_id)
    .flatMap((a) => a.sobras.filter((x) => x.id === p.item_id && x.quantidade > 0)
      .map((x) => ({ id: a.id, nome: a.nome, sobra: x.quantidade, limite: Math.min(x.quantidade, p.quantidade),
        ...(a.centro && { centro: a.centro }) })))
    .sort(porNome);
}

// A fonte que o envio manda para a API, a partir de uma origem de origensPossiveis.
export const fonteDe = (o) => (o.centro ? { tipo: "centro", centro_id: o.id } : { tipo: "abrigo", abrigo_id: o.id });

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

// A faixa do gestor da origem.
export const textoAConfirmar = (s, agora) => `Confirme a saída de ${quantoDe(s)} até ${ate(s.prazo, agora)}`;
export function textosDosAvisos({ contar, pedir }) {
  return [contar && `${contar} ${contar === 1 ? "item" : "itens"} para contar`,
    pedir && `${pedir} ${pedir === 1 ? "pedido sugerido" : "pedidos sugeridos"}`].filter(Boolean);
}

// Confirmação do "Mandar": repete o envio inteiro.
export const textoConfirmarEnvio = (p, quantidade, origemNome) =>
  `Mandar ${quantoDe({ ...p, quantidade })} de ${origemNome} para ${p.abrigo_nome}?`;

// Por que "Mandar" está desligado: falta a quantidade (vazia, zero ou negativa), ela passa do limite ou, do doador ou
// órgão, falta o nome. campo diz qual entrada marcar como inválida; null quando nada falta.
export function faltaParaMandar({ quantidade, limite, unidade, doador, nome }) {
  if (String(quantidade).trim() === "" || !(Number(quantidade) > 0)) return { campo: "quantidade", texto: "Informe a quantidade." };
  if (Number(quantidade) > limite) return { campo: "quantidade", texto: `O máximo é ${comUnidade(limite, unidade)}.` };
  if (doador && !nome.trim()) return { campo: "nome", texto: "Informe o nome do doador ou órgão." };
  return null;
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
