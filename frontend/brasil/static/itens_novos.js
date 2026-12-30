// Dash Brasil — "Itens novos" do Regional (ADR 0022): aprovar o que um gestor criou, ou juntar a um item que já existe. A API não
// diz de qual abrigo ele veio.
import { el, acao, avisar, toast, porNome, comUnidade, mostrarItensNovos } from "./cliente.js";

export const TIPOS = {
  consumo_dia: { nome: "Gasta todo dia, por pessoa (água, comida)", taxa: "Quanto cada pessoa gasta por dia" },
  por_pessoa: { nome: "Um tanto por pessoa, sem gastar (colchão)", taxa: "Quanto cada pessoa precisa ter" },
  so_pedido: { nome: "Só pedido, sem estoque (equipe, veículo, ferramenta)" },
};

// { corpo } para mandar, ou { erro, campo } do primeiro problema. A taxa é opcional: sem ela, o gestor marca o status.
export function corpoDaAprovacao({ nome, grupo, tipo, taxa }) {
  if (nome.trim().length < 2) return { erro: "Informe o nome do item.", campo: "nome" };
  if (!tipo) return { erro: "Escolha como o item é usado.", campo: "tipo" };
  if (tipo !== "so_pedido" && taxa !== "" && !(Number(taxa) > 0)) return { erro: "Use um número maior que zero, ou deixe vazio.", campo: "taxa" };
  return { corpo: { nome: nome.trim(), grupo, tipo, taxa: tipo === "so_pedido" || taxa === "" ? null : Number(taxa) } };
}

export const mesmaUnidade = (a, b) => a.unidade.trim().localeCompare(b.unidade.trim(), "pt-BR", { sensitivity: "base" }) === 0;

export function corpoDaJuncao(sai, fica, fator) {
  if (!fica) return { erro: "Escolha o item que fica.", campo: "fica" };
  if (mesmaUnidade(sai, fica)) return { corpo: { item_id: fica.id, fator: null } };
  if (!(Number(fator) > 0)) return { erro: `Informe quanto de ${fica.nome} há em cada unidade de ${sai.nome}.`, campo: "fator" };
  return { corpo: { item_id: fica.id, fator: Number(fator) } };
}

const opcao = (value, texto) => el("option", { value, texto });
const rotulo = (texto, campo) => el("label", { class: "rotulo" }, [texto, campo]);

// Um formulário do cartão. `montar()` → { corpo } ou { erro, campo }; `feito(dados)` recebe a fila como ficou. `confirmar`: o
// que não tem volta pede um segundo toque, com este aviso; mudar um campo volta ao primeiro.
function formulario({ campos, linhas, enviar, nomeAcao, item, montar, feito, fechar, confirmar }) {
  const aviso = el("p", { class: "dica", role: "status" });
  let avisado = false;
  const erro = el("p", { class: "erro-campo", role: "alert" });
  const botao = el("button", { class: "botao botao-primario", texto: enviar });
  const cancelar = el("button", { type: "button", class: "botao botao-neutro", texto: "Cancelar", onclick: fechar });
  const form = el("form", { class: "item-novo-form", novalidate: true }, [...linhas, aviso, erro, el("div", { class: "acoes" }, [botao, cancelar])]);
  form.addEventListener("input", () => { avisado = false; aviso.textContent = ""; botao.textContent = enviar; });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const r = montar();
    erro.textContent = r.erro ?? "";
    for (const [nome, c] of Object.entries(campos)) { if (nome === r.campo) c.setAttribute("aria-invalid", "true"); else c.removeAttribute("aria-invalid"); }
    if (r.erro) { campos[r.campo].focus(); return; }
    if (confirmar && !avisado) {
      avisado = true; aviso.textContent = confirmar(); botao.textContent = `Confirmar: ${enviar.toLowerCase()}`; cancelar.focus();
      return;
    }
    const travar = (sim) => { for (const x of form.elements) x.disabled = sim; };  // nada muda, nem fecha, até a resposta
    travar(true);
    const resposta = await acao(nomeAcao, { p: { item_id: item.id }, corpo: r.corpo });
    travar(false);
    if (!resposta.ok) { erro.textContent = resposta.erro; botao.focus(); return; }
    feito(resposta.dados);
  });
  return form;
}

function formAprovar(item, { grupos, feito, fechar }) {
  const nome = el("input", { type: "text", maxlength: "80", value: item.nome, autocomplete: "off" });
  const grupo = el("select", {}, grupos.map((g) => opcao(g.id, g.nome)));
  grupo.value = item.grupo;
  const tipo = el("select", {}, [opcao("", "Escolha…"), ...Object.entries(TIPOS).map(([id, t]) => opcao(id, t.nome))]);
  const taxa = el("input", { type: "number", min: "0", step: "any", inputmode: "decimal" });
  const textoTaxa = el("span");
  const linhaTaxa = el("div", { hidden: true }, [rotulo(textoTaxa, el("div", { class: "com-unidade" }, [taxa, el("span", { texto: item.unidade })])),
    el("p", { class: "dica", texto: "Vazio: o item fica sem referência, e o gestor marca o status à mão." })]);
  tipo.addEventListener("change", () => { const t = TIPOS[tipo.value]?.taxa; linhaTaxa.hidden = !t; textoTaxa.textContent = t ?? ""; });
  return formulario({ item, nomeAcao: "item_aprovar", enviar: "Aprovar para todos", fechar, campos: { nome, tipo, taxa },
    linhas: [rotulo("Nome, como todos vão ver", nome), rotulo("Grupo", grupo), rotulo("Como é usado", tipo), linhaTaxa],
    montar: () => corpoDaAprovacao({ nome: nome.value, grupo: grupo.value, tipo: tipo.value,
      taxa: taxa.validity.badInput ? "ilegível" : taxa.value }),
    feito: (dados) => feito(dados, `${nome.value.trim()}: aprovado para todos`) });
}

function formJuntar(item, { aprovados, feito, fechar }) {
  const parecidos = item.parecidos.map((id) => aprovados.find((a) => a.id === id));
  const outros = aprovados.filter((a) => !item.parecidos.includes(a.id)).sort((a, b) => porNome(a, b));
  const lista = (nome, itens) => itens.length > 0 && el("optgroup", { label: nome }, itens.map((a) => opcao(a.id, `${a.nome} (${a.unidade})`)));
  const fica = el("select", {}, [opcao("", "Escolha…"), lista("Parecidos", parecidos), lista("Todos os outros", outros)]);
  const fator = el("input", { type: "number", min: "0", step: "any", inputmode: "decimal" });
  const unidade = el("span"), conversao = el("div", { hidden: true }, [
    rotulo(`Quanto há em ${comUnidade(1, item.unidade)}?`, el("div", { class: "com-unidade" }, [fator, unidade]))]);
  const escolhido = () => aprovados.find((a) => String(a.id) === fica.value);
  fica.addEventListener("change", () => {
    const x = escolhido();
    conversao.hidden = !x || mesmaUnidade(item, x);
    unidade.textContent = x?.unidade ?? "";
  });
  return formulario({ item, nomeAcao: "item_juntar", enviar: "Juntar", fechar, campos: { fica, fator },
    linhas: [rotulo("Item que fica", fica), conversao], montar: () => corpoDaJuncao(item, escolhido(), fator.value),
    confirmar: () => `O estoque e os pedidos de ${item.nome} passam para ${escolhido().nome}, somados, em todos os abrigos. Não dá para desfazer.`,
    feito: (dados) => feito(dados, `${item.nome}: juntado a ${escolhido().nome}`) });
}

export async function iniciarItensNovos(raiz, { msg, grupos }) {
  const titulo = el("h2", { tabindex: "-1" }), caixa = el("ul", { class: "sem-contagem" });
  const vazio = el("p", { class: "dica", texto: "Nenhum item esperando. Quando um gestor criar um, ele aparece aqui." });

  function cartao(item, aprovados) {
    const li = el("li", { class: "item-novo" }), espaco = el("div", { class: "item-novo-espaco" });
    const botoes = [["Aprovar", formAprovar], ["Juntar a outro", formJuntar]].map(([texto, montar], i) => {
      const b = el("button", { type: "button", class: `botao ${i ? "botao-secundario" : "botao-primario"}`, texto, "aria-expanded": "false",
        "aria-label": `${texto}: ${item.nome}`, onclick: () => {
          const fechar = () => { espaco.replaceChildren(); botoes.forEach((x) => { x.disabled = false; x.setAttribute("aria-expanded", "false"); }); b.focus(); };
          botoes.forEach((x) => { x.disabled = true; });
          b.setAttribute("aria-expanded", "true");
          espaco.replaceChildren(montar(item, { grupos, aprovados, fechar,
            feito: (dados, texto) => { toast(texto); desenhar(dados); titulo.focus(); } }));
          espaco.querySelector("input, select").focus();
        } });
      return b;
    });
    li.append(el("div", {}, [el("p", { class: "item-titulo", texto: item.nome }), el("p", { class: "dica", texto: `${item.grupo_nome} · em ${item.unidade}` })]),
      el("div", { class: "acoes" }, botoes), espaco);
    return li;
  }

  function desenhar({ itens, aprovados }) {
    mostrarItensNovos(itens.length);
    titulo.textContent = `Esperando a sua decisão (${itens.length})`;
    caixa.replaceChildren(...itens.map((x) => cartao(x, aprovados)));
    raiz.replaceChildren(titulo, itens.length ? caixa : vazio);
  }

  const r = await acao("itens_novos");
  if (!r.ok) { avisar(msg, r.erro); raiz.replaceChildren(); return; }
  desenhar(r.dados);
}
