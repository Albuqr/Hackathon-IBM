// Dash Brasil — busca de pessoas pelo Gestor Regional (ADR 0017). A busca só roda ao enviar: cada uma gasta uma das 30
// do limite por hora e fica registrada. Nome buscado e resultados ficam só na memória da página (nada de URL ou storage).
// A API decide o escopo e o aviso do abrigo de proteção; aqui só se desenha.
import { el, icone, acao, avisar } from "./cliente.js";

export const MSG = {
  nada: "Ninguém com esse nome nos abrigos que você vê.",
  muitas: "Você fez muitas buscas. Tente de novo em até uma hora.",
  falha: "Não foi possível buscar agora. Tente de novo.",
  cheia: "Mostrando até 10 resultados. Digite o nome completo para afinar.",
};

// A linha de meta do cartão: "Abrigo · Município · UF".
export const textoMeta = (a) => [a.nome, a.municipio, a.uf].filter(Boolean).join(" · ");

export function cartao(r) {
  return el("li", { class: "pessoa-achada" }, [
    el("div", { class: "pessoa-linha" }, [el("strong", { texto: r.nome }), r.sensivel && icone("protegido", "Sensível", { tabindex: "0" })]),
    el("div", { class: "dica", texto: textoMeta(r.abrigo) }),
    r.sensivel && r.aviso && el("p", { class: "aviso", texto: r.aviso }),
  ]);
}

// Texto de erro ou de lista vazia; null quando há o que mostrar.
export function mensagemDe({ ok, status, dados }) {
  if (!ok) {
    if (status === 422 && typeof dados?.detail === "string") return dados.detail;
    return status === 429 ? MSG.muitas : MSG.falha;
  }
  return dados.resultados.length ? null : MSG.nada;
}

export const listaCheia = (dados) => dados.resultados.length >= (dados.limite || 10);

export function iniciarBusca({ form, campo, botao, resultado, msg }) {
  const titulo = el("h2", { tabindex: "-1", texto: "Resultados" });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    botao.disabled = true;
    avisar(msg, "");
    resultado.replaceChildren();
    const r = await acao("buscar_pessoas_regional", { corpo: { nome: campo.value } });
    botao.disabled = false;
    const texto = mensagemDe(r);
    if (!r.ok) avisar(msg, texto);  // erro: o aviso tem role="alert"
    else if (texto) resultado.append(titulo, el("p", { class: "dica", role: "status", texto }));
    else {
      // append escreve `false` como texto: o aviso de lista cheia só entra quando existe
      resultado.append(titulo, el("ul", { class: "pessoas-achadas" }, r.dados.resultados.map(cartao)));
      if (listaCheia(r.dados)) resultado.append(el("p", { class: "dica", texto: MSG.cheia }));
    }
    (r.ok ? titulo : msg).focus();
  });
}
