// Dash Brasil — quando o painel do Regional se recarrega sozinho (ADR 0015). Sem DOM nem timer: a tela diz se está
// visível ou ocupada, dá o relógio e faz a recarga; aqui só se decide a hora.

const MINUTO = 60_000;
const NAO_DEU = "Não deu para atualizar; tentamos de novo em 1 min";
const PAROU = "O painel parou de atualizar. É preciso entrar de novo.";

export function textoAtualizado(ms) {
  const min = Math.floor(ms / MINUTO);
  if (min < 1) return "Atualizado agora";
  return min < 60 ? `Atualizado há ${min} min` : `Atualizado há ${Math.floor(min / 60)} h`;
}

// recarregar(pedida) → "ok", "falhou", "sair" (401 ou 403) ou "adiado" (a resposta não foi usada: não conta como sucesso
// nem como falha); `pedida` é true quando foi o botão. mudou(estado): há o que redesenhar.
// Devolve passou() (o relógio da tela andou), voltou() (a aba ficou visível), jaAgora() (o botão: false quando não recarrega,
// e com a tela ocupada isso não adia a próxima), carregou() (a tela já trouxe os dados por uma ação) e estado().
export function criarAtualizador({ recarregar, ocupado, visivel, agora, mudou, intervalo = MINUTO }) {
  let tentativa = agora(), sucesso = tentativa, falhou = false, parado = false, carregando = false;
  const estado = () => ({ texto: parado ? PAROU : textoAtualizado(agora() - sucesso) + (falhou ? `. ${NAO_DEU}` : ""),
    falhou, parado, carregando });
  const tentar = async (pedida) => {
    if (carregando || parado) return;
    carregando = true;
    tentativa = agora();
    mudou(estado());
    const resultado = await recarregar(pedida);
    carregando = false;
    if (resultado === "ok") { sucesso = agora(); falhou = false; }
    if (resultado === "falhou") falhou = true;
    if (resultado === "sair") parado = true;
    mudou(estado());
  };
  const sozinho = () => { if (visivel() && !ocupado() && agora() - tentativa >= intervalo) tentar(false); };
  const jaAgora = () => {
    if (carregando || parado || ocupado()) return false;
    tentar(true);
    return true;
  };
  const carregou = () => {
    if (parado) return;
    tentativa = sucesso = agora();
    falhou = false;
    mudou(estado());
  };
  return { passou: sozinho, voltou: sozinho, jaAgora, carregou, estado };
}
