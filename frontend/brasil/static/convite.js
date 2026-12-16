// Dash Brasil — o gestor de abrigo usa o código de convite de uma ONG (ADR 0018): consultar, aceitar ou recusar.
// O código vai só no corpo do pedido, nunca na URL, e nada fica guardado no navegador.
import { el, acao, avisar, data } from "./cliente.js";

const linhaAcoes = (...f) => el("div", { class: "acoes" }, f);

export const textoDoConvite = (c) => (c.tipo === "entrada"
  ? `${c.ong} quer trazer um abrigo seu para a ONG. Ela passará a ver nome, município e contagens do abrigo, nunca nomes de pessoas. Você continua como gestor.`
  : `${c.ong} convida você para gerir ${c.abrigo ? `o abrigo ${c.abrigo.nome} (${[c.abrigo.municipio, c.abrigo.uf].filter(Boolean).join(" · ")})` : "um abrigo"}. Ao aceitar, você passa a ver e registrar as pessoas do abrigo.`);

export function iniciarConvite(raiz, { msg, painel }) {
  const codigo = el("input", { autocomplete: "off", spellcheck: "false", maxlength: "20", placeholder: "XXXX-XXXX-XXXX", "aria-label": "Código do convite" });
  const consultar = el("button", { type: "submit", class: "botao botao-primario", texto: "Consultar" });
  const detalhe = el("div", { "aria-live": "polite" });
  const form = el("form", { class: "acoes" }, [codigo, consultar]);
  raiz.append(form, detalhe);

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    avisar(msg, ""); detalhe.replaceChildren();
    consultar.disabled = true;
    const r = await acao("convite_consultar", { corpo: { codigo: codigo.value.trim() } });
    consultar.disabled = false;
    if (!r.ok) { avisar(msg, r.status === 404 ? "Convite não encontrado ou vencido. Confira o código com a ONG." : r.erro); return; }
    mostrar(r.dados);
  });

  async function mostrar(c) {
    const filhos = [el("p", { texto: textoDoConvite(c) }), el("p", { class: "dica", texto: `Vale até ${data(c.expira_em)}.` })];
    let abrigo = null;
    if (c.tipo === "entrada") {
      const r = await acao("meus_abrigos");
      const lista = r.ok ? r.dados : [];
      abrigo = el("select", { "aria-label": "Qual abrigo seu entra na ONG" }, [el("option", { value: "", texto: "Escolha o abrigo" }),
        ...lista.map((a) => el("option", { value: String(a.id), texto: a.nome }))]);
      filhos.push(el("label", { class: "rotulo" }, ["Qual abrigo seu entra na ONG?", abrigo]));
    }
    const aceitar = el("button", { type: "button", class: "botao botao-primario", texto: "Aceitar" });
    const recusar = el("button", { type: "button", class: "botao botao-secundario", texto: "Recusar" });
    const botoes = [aceitar, recusar];
    const travar = (v) => botoes.forEach((b) => { b.disabled = v; });
    aceitar.addEventListener("click", async () => {
      avisar(msg, "");
      const corpo = { codigo: codigo.value.trim() };
      if (c.tipo === "entrada") {
        if (!abrigo.value) { avisar(msg, "Escolha qual abrigo seu entra na ONG."); return; }
        corpo.abrigo_id = Number(abrigo.value);
      }
      travar(true);
      const r = await acao("convite_aceitar", { corpo });
      if (!r.ok) { avisar(msg, r.erro); travar(false); return; }
      location.href = `${painel}?abrigo=${r.dados.id}&convite=aceito`;
    });
    recusar.addEventListener("click", async () => {
      avisar(msg, ""); travar(true);
      const r = await acao("convite_recusar", { corpo: { codigo: codigo.value.trim() } });
      if (!r.ok) { avisar(msg, r.erro); travar(false); return; }
      detalhe.replaceChildren(el("p", { class: "aviso ok", role: "status", texto: "Convite recusado." }));
      codigo.value = "";
    });
    detalhe.replaceChildren(...filhos, linhaAcoes(...botoes));
  }
}
