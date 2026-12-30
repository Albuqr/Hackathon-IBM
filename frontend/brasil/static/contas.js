// Dash Brasil — o admin cadastra Gestor de Abrigo e Gestor Regional (ADR 0025). A senha vem pronta da API e só aparece aqui.
import { el, acao } from "./cliente.js";

const DICA = {
  cadastrar_gestor: "Depois de entrar, a pessoa cadastra o abrigo dela.",
  cadastrar_regional: "A conta já nasce confirmada. Depois de entrar, a pessoa escolhe os municípios que cobre.",
};

export function iniciarContas({ form, criada }) {
  const papeis = [...form.querySelectorAll("[data-acao]")];
  const erro = form.querySelector("#conta-erro"), enviar = form.querySelector("[type=submit]"), orgao = form.elements.orgao;
  let nome;
  const escolher = (b) => {
    nome = b.dataset.acao;
    for (const x of papeis) x.setAttribute("aria-pressed", String(x === b));
    form.querySelector("#conta-dica").textContent = DICA[nome];
    orgao.disabled = nome !== "cadastrar_regional";  // desligado, não é exigido nem enviado
    form.querySelector("#conta-orgao").hidden = orgao.disabled;
    erro.textContent = "";
  };
  for (const b of papeis) b.addEventListener("click", () => escolher(b));
  escolher(papeis[0]);
  enviar.disabled = false;  // nasce desligado: sem este script, o navegador mandaria os dados no endereço da página

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const falta = [...form.elements].find((c) => c.willValidate && !c.checkValidity());
    if (falta) { erro.textContent = falta.name === "email" ? "Informe um e-mail válido." : `Preencha o campo ${falta.name === "orgao" ? "Órgão" : "Nome"}.`; falta.focus(); return; }
    erro.textContent = ""; enviar.disabled = true;
    const corpo = Object.fromEntries(new FormData(form));
    const r = await acao(nome, { corpo: { ...corpo, phone: corpo.phone || null } });
    enviar.disabled = false;
    if (!r.ok) { erro.textContent = r.erro; return; }
    mostrar(r.dados);
    form.reset();
  });

  function mostrar(c) {
    const copiar = el("button", { type: "button", class: "botao botao-secundario", texto: "Copiar a senha", onclick: async () => {
      try { await navigator.clipboard.writeText(c.senha); copiar.textContent = "Copiada"; } catch { copiar.textContent = "Selecione e copie"; }
    } });
    criada.replaceChildren(el("h2", { texto: `Conta de ${c.name} criada` }), el("p", { class: "item-meta", texto: c.email }),
      el("p", {}, ["Senha: ", el("strong", { class: "codigo-convite", texto: c.senha })]),
      el("p", { class: "dica", texto: "Anote agora: ela não é enviada por e-mail e não aparece de novo." }),
      el("div", { class: "acoes" }, [copiar]));
    criada.hidden = false;
    criada.focus();
  }
}
