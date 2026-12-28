// Dash Brasil — taxas de consumo e margem do abrigo (ADR 0019): água por pessoa, gasto diário de combustível e margem.
// Cada campo mostra o padrão e a fonte ao lado. Só vai para a API o que mudou; ela guarda o histórico.
import { el, acao, avisar, toast, comUnidade } from "./cliente.js";

const MARGEM_MINIMA = 10, MARGEM_MAXIMA = 100;  // em %, como em estoque_calculado.py
const FONTE_DO_EXTRA = "Padrão Sphere: até 20 L por pessoa por dia com muitas necessidades de saúde";
const emPorcento = (fracao) => Number((fracao * 100).toFixed(2));
const doAbrigo = (x) => x.base === "abrigo";

export const padraoDaTaxa = (x) => (doAbrigo(x) ? "Sem padrão: cada abrigo informa o seu. Vazio, o item fica sem cálculo."
  : `Padrão: ${comUnidade(x.taxa_padrao, x.unidade)}. Fonte: ${x.fonte}.`);
export const PADRAO_DA_MARGEM = (fracao) =>
  `Padrão: ${emPorcento(fracao)}%. Fonte: decisão do projeto. De ${MARGEM_MINIMA}% a ${MARGEM_MAXIMA}%, sempre para mais.`;

// `v`: { margem em %, itens: { id: { taxa, extra } } }; null é campo vazio. Devolve o primeiro campo a corrigir, ou null.
export function problema(dados, v) {
  for (const x of dados.itens) {
    const { taxa, extra } = v.itens[x.id];
    if (doAbrigo(x)) {
      if (taxa !== null && !(taxa > 0)) return { campo: `taxa-${x.id}`, texto: `O gasto de ${x.nome} precisa ser maior que zero, ou vazio.` };
      continue;
    }
    if (!(taxa > 0)) return { campo: `taxa-${x.id}`, texto: `Informe quantos ${x.unidade} de ${x.nome} por pessoa.` };
    if (extra === null || !(extra >= 0)) return { campo: `extra-${x.id}`, texto: `Informe o extra de ${x.nome}. Pode ser zero.` };
  }
  return v.margem >= MARGEM_MINIMA && v.margem <= MARGEM_MAXIMA ? null
    : { campo: "margem", texto: `A margem vai de ${MARGEM_MINIMA}% a ${MARGEM_MAXIMA}%.` };
}

// O corpo do PUT só com o que mudou; null se nada mudou. Igual ao padrão vai vazio: o abrigo deixa de ter taxa própria.
export function mudancas(dados, v) {
  const itens = [];
  for (const x of dados.itens) {
    const { taxa, extra } = v.itens[x.id];
    if (doAbrigo(x)) {
      if (taxa !== x.taxa) itens.push({ item_id: x.id, taxa });
    } else if (taxa !== x.taxa || extra !== x.extra_saude) {
      itens.push(taxa === x.taxa_padrao && extra === x.extra_padrao ? { item_id: x.id, taxa: null } : { item_id: x.id, taxa, extra_saude: extra });
    }
  }
  const corpo = itens.length ? { itens } : {};
  if (v.margem !== emPorcento(dados.margem)) corpo.margem = v.margem === emPorcento(dados.margem_padrao) ? null : v.margem / 100;
  return Object.keys(corpo).length ? corpo : null;
}

export function iniciarTaxas(raiz, { msg, abrigo_id, taxas }) {
  let dados = taxas;

  function desenhar() {
    const campos = {};
    const campo = (id, rotulo, valor, unidade, dica) => {
      campos[id] = el("input", { id, type: "number", min: "0", step: "any", inputmode: "decimal", value: valor == null ? "" : String(valor),
        "aria-describedby": `${id}-padrao` });
      return el("div", { class: "taxa" }, [el("label", { class: "rotulo", for: id, texto: rotulo }),
        el("div", { class: "com-unidade" }, [campos[id], el("span", { texto: unidade })]), el("p", { class: "dica", id: `${id}-padrao`, texto: dica })]);
    };
    const secao = (titulo, filhos) => el("section", { class: "secao" }, [el("h2", { texto: titulo }), ...filhos]);
    const pessoas = dados.itens.filter((x) => !doAbrigo(x)), gastos = dados.itens.filter(doAbrigo);
    const erro = el("p", { class: "erro-campo", role: "alert" });
    const salvar = el("button", { type: "submit", class: "botao botao-primario", texto: "Salvar" });
    // campo vazio → null; o que o navegador não leu como número → NaN, para não passar por vazio
    const lido = (id) => (campos[id].validity.badInput ? NaN : campos[id].value.trim() === "" ? null : Number(campos[id].value));

    async function enviar(e) {
      e.preventDefault();
      erro.textContent = "";
      for (const c of Object.values(campos)) c.removeAttribute("aria-invalid");
      const v = { margem: lido("margem"), itens: Object.fromEntries(dados.itens.map((x) =>
        [x.id, doAbrigo(x) ? { taxa: lido(`taxa-${x.id}`) } : { taxa: lido(`taxa-${x.id}`), extra: lido(`extra-${x.id}`) }])) };
      const errado = problema(dados, v);
      if (errado) {
        erro.textContent = errado.texto;
        campos[errado.campo].setAttribute("aria-invalid", "true");
        campos[errado.campo].focus();
        return;
      }
      const corpo = mudancas(dados, v);
      if (!corpo) { toast("Nada mudou"); return; }
      salvar.disabled = true; salvar.textContent = "Salvando…";
      const r = await acao("mudar_taxas", { p: { abrigo_id }, corpo });
      if (!r.ok) { erro.textContent = r.erro; salvar.disabled = false; salvar.textContent = "Salvar"; salvar.focus(); return; }
      dados = r.dados;
      desenhar();
      avisar(msg, "Taxas salvas. O estoque já usa os valores novos.", true);
      msg.focus();
    }

    raiz.replaceChildren(el("form", { class: "taxas", novalidate: true, onsubmit: enviar }, [
      ...pessoas.map((x) => secao(x.nome, [
        campo(`taxa-${x.id}`, "Por pessoa, por dia", x.taxa, x.unidade, padraoDaTaxa(x)),
        campo(`extra-${x.id}`, "A mais para quem tem problema de saúde ou é gestante, por dia", x.extra_saude, x.unidade,
          `Padrão: ${comUnidade(x.extra_padrao, x.unidade)}. Fonte: ${FONTE_DO_EXTRA}.`)])),
      gastos.length ? secao("Combustíveis", [el("p", { class: "dica", texto: "Quanto o abrigo gasta por dia, sem a margem." }),
        ...gastos.map((x) => campo(`taxa-${x.id}`, x.nome, x.taxa, `${x.unidade} por dia`, padraoDaTaxa(x)))]) : null,
      secao("Margem de segurança", [campo("margem", "Quanto somar ao consumo", emPorcento(dados.margem), "%", PADRAO_DA_MARGEM(dados.margem_padrao))]),
      erro, el("div", { class: "acoes" }, [salvar])]));
  }
  desenhar();
}
