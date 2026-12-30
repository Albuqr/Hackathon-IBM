// Dash Brasil — a faixa do gestor do abrigo (ADR 0020): as saídas que ele precisa confirmar em todos os abrigos dele e,
// no início, o que há para contar e pedir no abrigo aberto. Também diz o que ele contestou e a resposta (ADR 0026). Some quando não há nada. Atualiza a cada minuto com a aba visível, sem fechar uma caixa aberta.
import { el, acao, toast, comConfirmacao } from "./cliente.js";
import { criarAtualizador } from "./atualizacao.js";
import { textoAConfirmar, textosDosAvisos, textoContestacao } from "./pedidos.js";

// estoque: o endereço da tela do estoque, para o que há para contar e pedir; sem ele (a própria tela), só as saídas.
// aoResponder(saida, saiu): depois de "Saiu" (true) ou "Não vai sair" (false).
export function iniciarAvisos(raiz, { abrigo_id, estoque = null, aoResponder = () => {} }) {
  let dados = null, enviando = false, avisouFalha = false;
  const ocupado = () => enviando || Boolean(raiz.querySelector(".regional-confirmar:not([hidden])"));

  const daqui = (s) => s.abrigo_id === abrigo_id;

  async function responder(nome, s) {
    enviando = true;
    const r = await acao(nome, { p: { abrigo_id: s.abrigo_id, pedido_id: s.id } });
    enviando = false;
    if (r.status === 409) {
      const novo = await buscar();
      if (!novo.ok) return novo.erro;
      toast("Este envio já foi resolvido ou passou do prazo.");
      return null;
    }
    if (!r.ok) return r.erro;
    dados = daqui(s) ? r.dados : { ...dados, saidas: r.dados.saidas };  // as contagens são as do abrigo aberto
    desenhar();
    aoResponder(s, nome === "saida_confirmar");
    toast(nome === "saida_confirmar" ? `Saída confirmada: ${s.item_nome}` : `Envio cancelado: ${s.item_nome}`);
    return null;
  }

  function linha(s) {
    const erro = el("p", { class: "erro-campo", role: "alert" });
    const texto = textoAConfirmar(s), nome = daqui(s) ? s.item_nome : `${s.item_nome} de ${s.abrigo_nome}`;
    const saiu = el("button", { type: "button", class: "botao botao-primario", texto: "Saiu", "aria-label": `Saiu: ${nome}` });
    saiu.addEventListener("click", async () => {
      saiu.disabled = true; erro.textContent = "";
      const falha = await responder("saida_confirmar", s);
      if (falha) { erro.textContent = falha; saiu.disabled = false; saiu.focus(); }
    });
    const { botao, caixa } = comConfirmacao({ rotulo: "Não vai sair", desistir: "Voltar", confirmar: "Confirmar que não vai sair",
      aviso: "O envio é cancelado e o Regional procura outra origem. O seu estoque não muda.", fazendo: "Cancelando…",
      fazer: () => responder("saida_recusar", s),
      classes: { abrir: "botao botao-secundario", confirmar: "botao botao-primario", cancelar: "botao botao-neutro" },
      nomes: { abrir: `Não vai sair: ${nome}` } });
    return el("li", {}, [el("p", { texto }), el("p", { class: "dica", texto: `${daqui(s) ? "Para" : `Sai de ${s.abrigo_nome} para`} ${s.destino.toLowerCase()}. Combine o transporte com o Regional.` }),
      el("div", { class: "acoes" }, [saiu, botao]), caixa, erro]);
  }

  function desenhar(falha = "") {
    avisouFalha = Boolean(falha);
    const contagens = estoque && dados ? textosDosAvisos(dados) : [];
    const saidas = dados?.saidas ?? [], contestacoes = dados?.contestacoes ?? [];
    if (!saidas.length && !contestacoes.length && !contagens.length && !falha) { raiz.replaceChildren(); return; }
    raiz.replaceChildren(el("section", { class: "avisos-gestor", "aria-label": "Avisos" }, [
      saidas.length ? el("ul", {}, saidas.map(linha)) : null,
      ...contestacoes.map((c) => el("p", { texto: textoContestacao(c) })),
      contagens.length ? el("a", { href: estoque, texto: contagens.join(" · ") }) : null,
      falha ? el("p", { class: "dica", texto: falha }) : null]));
  }

  async function buscar() {
    const r = await acao("avisos_abrigo", { p: { abrigo_id } });
    if (r.ok) { dados = r.dados; desenhar(); }
    return r;
  }

  const atualizador = criarAtualizador({ ocupado, visivel: () => document.visibilityState === "visible", agora: () => Date.now(),
    recarregar: async () => {
      const antes = JSON.stringify(dados);
      const r = await acao("avisos_abrigo", { p: { abrigo_id } });
      if (r.status === 401 || r.status === 403) return "sair";
      if (ocupado()) return "adiado";
      if (!r.ok) return "falhou";
      dados = r.dados;
      if (avisouFalha || JSON.stringify(dados) !== antes) desenhar();
      return "ok";
    },
    mudou: (e) => { if (!e.carregando && (e.falhou || e.parado) && !ocupado()) desenhar(e.texto); } });
  document.addEventListener("visibilitychange", atualizador.voltou);
  setInterval(atualizador.passou, 5000);
  return buscar();
}
