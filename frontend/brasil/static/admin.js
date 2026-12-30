// Dash Brasil — rotina do admin (templates/brasil/admin.html): regras puras, sem DOM.
// Rodar: node --test frontend/brasil/tests/admin.test.mjs
import { instante } from "./cliente.js";

// Confirmar um Gestor Regional não se desfaz pela tela (ADR 0010): o segundo toque diz quem é e o que muda.
export const textoConfirmarRegional = (g) =>
  `Confirmar ${g.name} (${[g.orgao, g.email].filter(Boolean).join(", ")}) como Gestor Regional? `
  + "A pessoa passa a ver os abrigos dos municípios que escolher. Não dá para desfazer pela tela.";

// A lista sem o item `id`, e se ele ainda estava nela (a resposta repetida não conta duas vezes).
export function semEste(lista, id) {
  const nova = lista.filter((x) => x.id !== id);
  return { lista: nova, estava: nova.length < lista.length };
}

// A rotina só é montada quando as quatro listas que decidem as etapas carregaram. Sem uma delas, uma etapa sumiria
// calada (o Regional ou o abrigo de proteção esperando) ou um "vazio" tomaria o lugar do erro. Distribuição e fila
// ficam de fora: a falha delas aparece no próprio lugar.
export const rotinaCarregou = ({ status_coleta, nao_verificadas, regionais_pendentes, sensiveis_pendentes }) =>
  [status_coleta, nao_verificadas, regionais_pendentes, sensiveis_pendentes].every((r) => r?.ok === true);

const SEIS_HORAS = 6 * 36e5;
const maisRecente = (datas) => datas.filter(Boolean).sort((a, b) => instante(a) - instante(b)).pop();

// O último sucesso de alguma fonte (null se nenhuma coleta deu certo ainda): o que está no mapa agora.
export const ultimoSucesso = (coleta) => maisRecente(coleta.map((s) => s.ultimo_ok_em)) ?? null;

// Coleta que conta como feita: alguma fonte respondeu na última tentativa, e o sucesso mais recente tem menos de 6 h.
// `agora`: Date ou milissegundos.
export function coletaRecente(coleta, agora = Date.now()) {
  const ok = maisRecente(coleta.filter((s) => s.ok).map((s) => s.ultimo_ok_em));
  return Boolean(ok) && Number(agora) - instante(ok).getTime() < SEIS_HORAS;
}

// A dica da etapa "Atualizar dados" quando a última coleta teve falhas (null sem falha). `nome(s)`: o nome da fonte;
// `fmt(iso)`: a data como a tela mostra.
export function dicaColeta(coleta, nome, fmt) {
  const falhas = coleta.filter((s) => !s.ok);
  if (!falhas.length) return null;
  if (falhas.length < coleta.length) return `Falharam: ${falhas.map(nome).join(", ")}. As outras responderam.`;
  const ultima = maisRecente(coleta.map((s) => s.tentativa_em));
  const ultimoOk = ultimoSucesso(coleta);
  return `Nenhuma fonte respondeu na última coleta (${fmt(ultima)}). `
    + (ultimoOk ? `Último sucesso: ${fmt(ultimoOk)}.` : "Nenhuma coleta deu certo ainda.");
}

// "a, b e c"
const juntar = (partes) => (partes.length > 1 ? `${partes.slice(0, -1).join(", ")} e ${partes.at(-1)}` : partes[0] ?? "");
const contar = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

// Abrigos de proteção que esperam decisão do admin: par para aprovar ou endereço alterado ainda não conferido.
export function sensiveisEsperando(s) {
  const pares = [...s.pendentes, ...s.aprovados.filter((p) => p.endereco_alterado_em)];
  return new Set(pares.map((p) => p.abrigo.id)).size;
}

// O texto do fim da rotina, com o que ficou para depois (contagens de notícias, Regionais e abrigos de proteção).
// `dadosDeHoje`: coletaRecente; sem ela, o texto não diz que os dados do mapa são de hoje.
export function textoFinalRotina({ noticias = 0, regionais = 0, sensiveis = 0, dadosDeHoje = true } = {}) {
  const partes = [noticias && contar(noticias, "notícia", "notícias"), regionais && contar(regionais, "Regional", "Regionais"),
    sensiveis && contar(sensiveis, "abrigo de proteção", "abrigos de proteção")].filter(Boolean);
  if (!partes.length) {
    return `${dadosDeHoje ? "Dados de hoje no mapa, notícias" : "Notícias"} decididas e lacunas conferidas. `
      + "As previsões de risco estão prontas para consulta.";
  }
  return `Ficou para depois: ${juntar(partes)}. ${dadosDeHoje ? "Dados de hoje no mapa e lacunas" : "Lacunas"} conferidas.`;
}

// O resumo da etapa de notícias: o que foi decidido e o que ainda espera.
export function resumoNoticias({ confirmar, descartar }, esperando) {
  const partes = [confirmar || descartar ? `${confirmar} confirmada(s), ${descartar} descartada(s)` : "",
    esperando ? `${esperando} esperando` : ""].filter(Boolean);
  return partes.join(" · ") || "Nenhuma notícia esperando";
}
