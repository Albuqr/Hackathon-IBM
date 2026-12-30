// Dash Brasil — criar e editar um centro de distribuição (ADR 0013), em etapas curtas: nome, local e situação.
import { el, acao, protegerSaida } from "./cliente.js";
import { checklist, continuar } from "./etapas.js";
import { criarEtapaLocal, lugarTexto } from "./local.js";

const linhaAcoes = (...f) => el("div", { class: "acoes" }, f);

// raiz: onde montar as etapas · editar: centro vindo da API (ou null para criar) · volta: URL da tela de quem abriu
export function iniciarCentro(raiz, { editar = null, volta }) {
  const C = editar
    ? { nome: editar.nome, endereco: editar.endereco || "", lat: editar.lat, lon: editar.lon,
        lugar: { municipio: editar.municipio, uf: editar.uf }, ativo: editar.ativo }
    : { nome: "", endereco: "", lat: null, lon: null, lugar: null, ativo: true };
  const corpoDe = () => ({ nome: C.nome, endereco: C.endereco, lat: C.lat, lon: C.lon, ativo: C.ativo });
  // Sair da tela com o rascunho mudado pergunta antes (o voltar do celular sairia sem aviso)
  const inicial = JSON.stringify(corpoDe());
  const soltarSaida = protegerSaida(() => JSON.stringify(corpoDe()) !== inicial);

  const etapaNome = {
    nome: "Nome", pergunta: "Como o centro se chama?", ajuda: "O nome aparece para os abrigos que recebem daqui.",
    resumo: () => C.nome,
    valida: () => C.nome.trim().length >= 2,
    corpo(c, ok) {
      const pode = () => C.nome.trim().length >= 2;
      const b = continuar("Continuar", pode);
      const nome = el("input", { value: C.nome, maxlength: "200", autocomplete: "off", placeholder: "ex.: Galpão da Defesa Civil",
        oninput: (e) => { C.nome = e.target.value; b.disabled = !pode(); } });
      c.append(el("label", { class: "rotulo" }, ["Nome do centro", nome]), linhaAcoes(b));
      b.addEventListener("click", () => { C.nome = C.nome.trim(); ok(); });
    },
  };
  const etapaLocal = criarEtapaLocal(C, { acaoMunicipio: "municipio_centro",
    ajuda: "Use a sua localização estando no centro, ou digite latitude e longitude." });
  const etapaSituacao = {
    nome: "Situação", pergunta: "O centro está funcionando?", ajuda: "Dá para mudar depois, a qualquer momento.",
    resumo: () => (C.ativo ? "Ativo" : "Inativo: não manda e não pede"),
    corpo(c, ok) {
      const ativo = el("input", { type: "checkbox", checked: C.ativo, onchange: (e) => { C.ativo = e.target.checked; } });
      const b = continuar();
      c.append(el("label", { class: "interruptor" }, [el("span", { texto: "Ativo" }), ativo]),
        el("p", { class: "dica", texto: "Inativo, o centro não manda e não pede; os pedidos abertos dele fecham. O que já está a caminho chega." }), linhaAcoes(b));
      b.addEventListener("click", ok);
    },
  };
  const etapaSalvar = {
    nome: editar ? "Salvar" : "Criar", pergunta: editar ? "Salvar as mudanças?" : "Tudo certo?",
    ajuda: editar ? "As mudanças valem na hora." : "Depois de criar, marque no estoque o que sobra e o que falta.",
    resumo: () => "",
    corpo(c) {
      const dl = el("dl", { class: "revisao" });
      for (const [k, v] of [["Centro", C.nome], ["Local", [lugarTexto(C), C.endereco].filter(Boolean).join(" · ")],
        ["Situação", etapaSituacao.resumo()]]) dl.append(el("dt", { texto: k }), el("dd", { texto: v }));
      const rotulo = editar ? "Salvar alterações" : "Criar centro";
      const b = continuar(rotulo);
      const erro = el("p", { class: "erro-campo", role: "alert" });  // junto do botão: no celular, o topo da página fica fora da vista
      c.append(dl, erro, linhaAcoes(b, el("a", { class: "texto-link pequeno", href: volta, texto: "Cancelar" })));
      b.addEventListener("click", async () => {
        b.disabled = true; b.textContent = editar ? "Salvando…" : "Criando…"; erro.textContent = "";
        const corpo = corpoDe();
        const r = editar ? await acao("editar_centro", { p: { centro_id: editar.id }, corpo }) : await acao("criar_centro", { corpo });
        if (!r.ok) { erro.textContent = r.erro; b.disabled = false; b.textContent = rotulo; b.focus(); return; }
        soltarSaida();
        location.href = `${volta}?centro=${editar ? "salvo" : "criado"}`;
      });
    },
  };

  checklist(raiz, {
    titulo: editar ? "Editar centro" : "Novo centro",
    sub: editar ? "Abra a etapa que quer mudar e salve no fim." : "Quatro etapas curtas. Nada é salvo até a última.",
    etapas: [etapaNome, etapaLocal, etapaSituacao, etapaSalvar],
    inicio: editar ? { feitas: [0, 1, 2], atual: 3 } : { atual: 0 },
  });
}
