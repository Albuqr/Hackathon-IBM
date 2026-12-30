// Dash Brasil — a ONG e os abrigos dela (ADR 0018): "Meus abrigos", pedido para todos e a gestão do abrigo que está numa ONG.
// A parte de cima são funções puras (testadas em tests/ong.test.mjs); a de baixo desenha e fala só pelo encaminhador.
import { el, icone, iconeEstado, acao, avisar, comConfirmacao, comUnidade, data, porNome, NOME_STATUS } from "./cliente.js";

export const CONVITE_ESTADO = { pendente: "Pendente", aceito: "Aceito", recusado: "Recusado", expirado: "Vencido", cancelado: "Cancelado",
  encerrado: "Encerrado" };
export const FASE = { aberto: "Aberto", a_caminho: "A caminho", recebido: "Recebido" };
export const EFEITO = { criado: "Criado", ja_pedido: "O abrigo já pedia: vale a maior quantidade", nao_usa: "Não usa este item" };
export const textoDoEfeito = (p, unidade) => [p.quantidade == null ? "" : comUnidade(p.quantidade, unidade), EFEITO[p.efeito] || p.efeito]
  .filter(Boolean).join(" · ");
export const tituloDoResultado = (r) => `${r.id ? "Pedido enviado" : "Nada foi pedido"}: ${r.item.nome}`;
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

// A contagem vem pronta do servidor ("0", "menos de 5", "12"): a tela nunca tenta adivinhar o número escondido.
export const textoContagem = (c) => (c && typeof c.rotulo === "string" ? c.rotulo : "—");

// Os quatro grupos do estoque, só com o status do pior item (ADR 0023).
const GRUPOS = { sustento: "Sustento", profissionais: "Profissionais", energia_mobilidade: "Energia e Mobilidade", estrutura_ativos: "Estrutura e Ativos" };
export const gruposDoAbrigo = (a) => Object.entries(GRUPOS).map(([id, nome]) =>
  ({ nome, status: a.grupos[id] }));

export function selosDoAbrigo(a) {
  const selos = [];
  if (a.sem_gestor) selos.push({ texto: "Sem gestor", tipo: "urgente" });
  selos.push(a.verificado ? { texto: "Verificado", tipo: "ok" } : { texto: "Não verificado", tipo: "espera" });
  if (a.sensivel) selos.push({ texto: "Proteção", tipo: "protegido" });
  if (!a.ativo) selos.push({ texto: "Inativo", tipo: "encerrado" });
  return selos;
}

export const avisoSemGestor = (abrigos) => {
  const n = abrigos.filter((a) => a.sem_gestor).length;
  return n ? plural(n, "abrigo sem gestor", "abrigos sem gestor") : "";
};

// Sem gestor primeiro, depois por nome. Não mexe na lista recebida.
export const ordenarAbrigos = (lista) => [...lista].sort((a, b) => Number(b.sem_gestor) - Number(a.sem_gestor) || porNome(a, b));

// A parte de um pedido antigo: o abrigo que saiu da ONG não mostra nome nem estado (a API já não os manda).
export const textoDaParte = (p) => (p.saiu ? "Abrigo que saiu da ONG" : p.abrigo_nome);
export function estadoDaParte(p) {
  if (p.saiu) return "";
  if (!p.item_status) return "Item fora da lista";
  return [NOME_STATUS[p.item_status] || p.item_status, FASE[p.fase]].filter(Boolean).join(" · ");
}

// O texto da confirmação diz o modo, sem calcular a divisão (quem divide é o servidor).
export function textoDoPedido({ modo, total, n, item, unidade }) {
  if (modo === "igual") return `Dividir ${comUnidade(total, unidade)} de ${item} entre ${plural(n, "abrigo", "abrigos")}.`;
  return `Pedir ${item} (${unidade}) em ${plural(n, "abrigo", "abrigos")}, com a quantidade de cada um.`;
}

// O 409 de item já atendido ou sobrando traz os abrigos afetados; qualquer outro erro, lista vazia.
export const abrigosDoConflito = (status, dados) => (status === 409 && Array.isArray(dados?.abrigos) ? dados.abrigos : []);
export const tirarDoPedido = (marcados, afetados) => new Set([...marcados].filter((id) => !afetados.some((x) => x.abrigo_id === id)));

// ---------- desenho ----------
const linhaAcoes = (...f) => el("div", { class: "acoes" }, f);
const BTN = { abrir: "botao botao-secundario botao-pequeno", confirmar: "botao botao-primario botao-pequeno", cancelar: "botao botao-neutro botao-pequeno" };

// O código aparece uma vez: caixa com Copiar e o aviso de que não volta.
function caixaDoCodigo(codigo, email) {
  const copiar = el("button", { type: "button", class: "botao botao-secundario botao-pequeno", texto: "Copiar" });
  copiar.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(codigo); copiar.textContent = "Copiado"; } catch { copiar.textContent = "Selecione e copie"; }
  });
  return el("div", { class: "aviso ok", role: "status" }, [
    el("p", { texto: `Código para ${email}:` }), el("p", {}, [el("strong", { class: "codigo-convite", texto: codigo })]),
    el("p", { class: "dica", texto: "Entregue ao gestor. Não é enviado por e-mail e não aparece de novo. Se a pessoa ainda não tem conta, peça ao admin." }), linhaAcoes(copiar)]);
}

function formConvite({ rotulo, abrigoId, aoCriar, aoErro }) {
  const email = el("input", { type: "email", autocomplete: "off", placeholder: "e-mail do gestor", "aria-label": "E-mail do gestor", required: true });
  const b = el("button", { type: "submit", class: "botao botao-primario botao-pequeno", texto: rotulo });
  const f = el("form", { class: "acoes" }, [email, b]);
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    b.disabled = true;
    const corpo = abrigoId != null ? { tipo: "gestao", abrigo_id: abrigoId, email: email.value.trim() } : { tipo: "entrada", email: email.value.trim() };
    const r = await acao("ong_convidar", { corpo });
    b.disabled = false;
    if (!r.ok) { aoErro(r.erro); return; }
    aoCriar(r.dados);
  });
  return f;
}

function cartaoDoAbrigo(a, { recarregar, mostrarCodigo, esconderCodigo, aoErro }) {
  const meta = [a.municipio, a.uf].filter(Boolean).join(" · ");
  const especiais = a.necessidades_especiais || {};
  const partes = [["idoso", "Idosos"], ["deficiencia", "Deficiência"], ["saude", "Saúde"], ["gestante", "Gestantes"]]
    .map(([k, nome]) => `${nome}: ${textoContagem(especiais[k])}`);
  const topo = el("div", { class: "abrigo-topo" }, [el("h3", { class: "item-titulo", texto: a.nome }),
    el("div", { class: "icones" }, selosDoAbrigo(a).map((s) => icone(s.tipo, s.texto, { tabindex: "0" })))]);
  const corpo = [topo,
    el("p", { class: "item-meta", texto: [a.relacao === "trazido" ? "Entrou na ONG" : "Criado pela ONG", meta, a.endereco].filter(Boolean).join(" · ") }),  // sensível chega sem endereço
    el("p", { class: "item-meta", texto: `Capacidade: ${a.capacidade} · Pessoas: ${textoContagem(a.presentes)}` }),
    el("p", { class: "item-meta", texto: partes.join(" · ") }),
    el("ul", { class: "ong-grupos", "aria-label": "O que falta, por grupo" }, gruposDoAbrigo(a).map((g) =>
      el("li", {}, [iconeEstado(g.status, { tabindex: "0" }), g.nome])))];
  const acoes = [];
  if (a.sem_gestor && a.convite_pendente) {
    const cancelar = el("button", { type: "button", class: BTN.abrir, texto: "Cancelar convite" });
    cancelar.addEventListener("click", async () => {
      cancelar.disabled = true;
      const r = await acao("ong_cancelar_convite", { p: { convite_id: a.convite_pendente.id } });
      if (!r.ok) { aoErro(r.erro); cancelar.disabled = false; return; }
      esconderCodigo(a.convite_pendente.id);
      recarregar();
    });
    corpo.push(el("p", { class: "dica", texto: `Convite pendente para ${a.convite_pendente.email}, vence em ${data(a.convite_pendente.expira_em)}.` }));
    acoes.push(cancelar);
  } else if (a.sem_gestor) {
    acoes.push(formConvite({ rotulo: "Convidar gestor", abrigoId: a.id, aoErro, aoCriar: (c) => { mostrarCodigo(c); recarregar(); } }));
  }
  if (!a.sem_gestor && a.relacao === "criado") {
    const { botao, caixa } = comConfirmacao({ rotulo: "Trocar gestor", classes: BTN, confirmar: "Trocar", fazendo: "Trocando…",
      aviso: "O gestor atual perde o acesso ao abrigo e o abrigo volta a ficar não verificado. Depois você convida o novo gestor.",
      fazer: async () => {
        const r = await acao("ong_remover_gestor", { p: { abrigo_id: a.id } });
        if (!r.ok) return r.erro;
        recarregar();
      } });
    acoes.push(botao, caixa);
  }
  if (a.gestor_email && !a.sem_gestor) corpo.push(el("p", { class: "dica", texto: `Gestor convidado: ${a.gestor_email}` }));
  return el("li", { id: `abrigo-${a.id}`, tabindex: "-1" }, [el("div", { class: "item-texto" }, [...corpo, ...(acoes.length ? [el("div", { class: "acoes" }, acoes)] : [])])]);
}

// lista: os cartões · msg: .aviso · aviso: o aviso do topo · entrada: convites de entrada pendentes · codigo: onde aparece o código
export function iniciarAbrigos({ lista, msg, aviso, entrada, codigo }) {
  const aoErro = (t) => avisar(msg, t);
  const mostrarCodigo = (c) => {
    codigo.replaceChildren(caixaDoCodigo(c.codigo, c.email));
    codigo.dataset.convite = String(c.id);
    codigo.hidden = false;
    codigo.scrollIntoView?.({ block: "nearest" });
  };
  // convite cancelado: o código dele sai da tela na hora, sem esperar recarregar a página
  const esconderCodigo = (id) => {
    if (codigo.dataset.convite !== String(id)) return;
    codigo.replaceChildren(); codigo.hidden = true; delete codigo.dataset.convite;
  };
  // Fechado, o aviso só volta quando os abrigos sem gestor mudam ou o navegador é aberto de novo.
  function mostrarSemGestor(sem) {
    const ids = sem.map((a) => a.id).join(","), chave = "br-aviso-sem-gestor";
    let fechado = null;
    try { fechado = sessionStorage.getItem(chave); } catch { /* sem armazenamento */ }
    aviso.hidden = !ids || fechado === ids;
    aviso.replaceChildren(
      el("span", {}, [`${avisoSemGestor(sem)}: `, ...sem.flatMap((a, i) => [i ? ", " : "", el("a", { href: `#abrigo-${a.id}`, texto: a.nome })])]),
      el("button", { type: "button", class: "aviso-fechar", "aria-label": "Fechar o aviso", texto: "×", onclick: () => {
        aviso.hidden = true;
        try { sessionStorage.setItem(chave, ids); } catch { /* sem armazenamento */ }
      } }));
  }
  async function carregar() {
    const [r, rc] = await Promise.all([acao("ong_abrigos"), acao("ong_convites")]);
    if (!r.ok) { lista.replaceChildren(el("li", { class: "vazio", texto: r.erro })); return; }
    const abrigos = ordenarAbrigos(r.dados);
    mostrarSemGestor(abrigos.filter((a) => a.sem_gestor));
    lista.replaceChildren(...(abrigos.length ? abrigos.map((a) => cartaoDoAbrigo(a, { recarregar: carregar, mostrarCodigo, esconderCodigo, aoErro }))
      : [el("li", { class: "vazio", texto: "Você ainda não tem abrigos. Crie um ou traga um que já existe." })]));
    const pendentes = rc.ok ? rc.dados.filter((c) => c.tipo === "entrada" && c.estado === "pendente") : [];
    entrada.replaceChildren(...pendentes.map((c) => {
      const cancelar = el("button", { type: "button", class: BTN.abrir, texto: "Cancelar" });
      cancelar.addEventListener("click", async () => {
        cancelar.disabled = true;
        const x = await acao("ong_cancelar_convite", { p: { convite_id: c.id } });
        if (!x.ok) { aoErro(x.erro); cancelar.disabled = false; return; }
        esconderCodigo(c.id);
        carregar();
      });
      return el("li", {}, [el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: `Convite para trazer um abrigo: ${c.email}` }),
        el("span", { class: "item-meta", texto: `Vence em ${data(c.expira_em)}` })]), cancelar]);
    }));
  }
  document.getElementById("trazer")?.append(formConvite({ rotulo: "Gerar código", abrigoId: null, aoErro,
    aoCriar: (c) => { mostrarCodigo(c); carregar(); } }));
  return carregar();
}

// ---------- pedido para todos os abrigos ----------
export async function iniciarPedido({ msg, itemSel, lista, modos, total, enviar, resultado, enviados, conflito }) {
  const aoErro = (t) => avisar(msg, t);
  const S = { itens: [], abrigos: [], marcados: new Set(), modo: "por_abrigo", quantidades: new Map(), envio: null, travado: false };
  const [ri, ra] = await Promise.all([acao("ong_itens"), acao("ong_abrigos")]);
  if (!ri.ok || !ra.ok) { aoErro(ri.erro || ra.erro); return; }
  S.itens = ri.dados; S.abrigos = ordenarAbrigos(ra.dados);
  S.marcados = new Set(S.abrigos.map((a) => a.id));
  itemSel.replaceChildren(...S.itens.sort(porNome).map((i) => el("option", { value: String(i.id), texto: `${i.nome} (${i.unidade})` })));
  const itemAtual = () => S.itens.find((i) => String(i.id) === itemSel.value);

  const mesma = document.getElementById("mesma-quantidade");
  function desenhar() {
    modos.querySelectorAll("button").forEach((b) => { b.setAttribute("aria-pressed", String(b.dataset.modo === S.modo)); b.disabled = S.travado; });
    total.hidden = S.modo !== "igual";
    if (mesma) { mesma.closest("label").hidden = S.modo !== "por_abrigo"; mesma.disabled = S.travado; }
    itemSel.disabled = S.travado;
    total.querySelector("input").disabled = S.travado;
    lista.replaceChildren(...(S.abrigos.length ? S.abrigos.map((a) => {
      const marca = el("input", { type: "checkbox", checked: S.marcados.has(a.id), disabled: S.travado, "aria-label": `Incluir ${a.nome}`,
        onchange: (e) => { e.target.checked ? S.marcados.add(a.id) : S.marcados.delete(a.id); desenhar(); } });
      const q = el("input", { type: "number", min: "0", step: "any", inputmode: "decimal", class: "quantidade", "aria-label": `Quantidade para ${a.nome}`,
        value: S.quantidades.get(a.id) ?? "", hidden: S.modo !== "por_abrigo" || !S.marcados.has(a.id), disabled: S.travado,
        oninput: (e) => S.quantidades.set(a.id, e.target.value) });
      return el("li", {}, [el("label", { class: "item" }, [marca, el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: a.nome }),
        el("span", { class: "item-meta", texto: [a.municipio, a.uf].filter(Boolean).join(" · ") })])]), q]);
    }) : [el("li", { class: "vazio", texto: "Você não tem abrigos para pedir." })]));
  }
  modos.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => { S.modo = b.dataset.modo; desenhar(); }));
  mesma?.addEventListener("input", (e) => {  // só copia o valor para as linhas; quem calcula é o servidor
    for (const a of S.abrigos) S.quantidades.set(a.id, e.target.value);
    desenhar();
  });

  function montarCorpo() {
    const item = itemAtual();
    const ids = S.abrigos.filter((a) => S.marcados.has(a.id)).map((a) => a.id);
    if (!item || !ids.length) return { erro: "Escolha o item e pelo menos um abrigo." };
    if (S.modo === "igual") {
      const t = Number(total.querySelector("input").value);
      return t > 0 ? { corpo: { item_id: item.id, abrigos: ids, total: t }, n: ids.length, total: t, item }
        : { erro: "Informe o total a dividir." };
    }
    const partes = ids.map((id) => ({ abrigo_id: id, quantidade: Number(S.quantidades.get(id)) }));
    return partes.every((p) => p.quantidade > 0) ? { corpo: { item_id: item.id, partes }, n: ids.length, item }
      : { erro: "Informe a quantidade de cada abrigo marcado." };
  }

  function mostrarConflito(abrigos, detalhe) {
    conflito.replaceChildren(el("p", { texto: detalhe }), el("ul", { class: "lista" }, abrigos.map((x) => el("li", {}, [
      el("span", { class: "item-titulo", texto: x.abrigo_nome }),
      el("button", { type: "button", class: BTN.abrir, texto: "Tirar do pedido", onclick: () => {
        S.marcados = tirarDoPedido(S.marcados, [x]); fecharCaixa(); conflito.hidden = true; } })]))));
    conflito.hidden = false;
  }

  const { botao, caixa } = comConfirmacao({ rotulo: "Pedir para os abrigos", classes: BTN, confirmar: "Confirmar pedido", fazendo: "Enviando…",
    // o pedido é congelado ao abrir e os campos travam: o que a caixa diz é o que vai (como no Mandar)
    aoAbrir: () => { avisar(msg, ""); conflito.hidden = true; S.envio = { ...montarCorpo(), modo: S.modo }; travar(true); },
    aviso: () => { const m = S.envio; return m.erro || textoDoPedido({ modo: m.modo, total: m.total, n: m.n, item: m.item.nome, unidade: m.item.unidade }); },
    aoFechar: () => travar(false),
    fazer: async () => {
      const m = S.envio;
      if (m.erro) return m.erro;
      const r = await acao("ong_pedir", { corpo: m.corpo });
      const afetados = abrigosDoConflito(r.status, r.dados);
      if (afetados.length) { mostrarConflito(afetados, r.erro); return "Nada foi pedido. Tire esses abrigos e confirme de novo."; }
      if (!r.ok) return r.erro;
      resultado.replaceChildren(el("h3", { texto: tituloDoResultado(r.dados) }), el("ul", { class: "lista" }, r.dados.partes.map((p) =>
        el("li", {}, [el("span", { class: "item-titulo", texto: p.abrigo_nome }),
          el("span", { class: "item-meta", texto: textoDoEfeito(p, r.dados.item.unidade) })]))));
      resultado.hidden = false;
      fecharCaixa();
      carregarEnviados();
    } });
  function travar(sim) { S.travado = sim; desenhar(); }
  function fecharCaixa() { caixa.hidden = true; botao.hidden = false; travar(false); }
  enviar.append(botao, caixa);

  async function carregarEnviados() {
    const r = await acao("ong_pedidos");
    if (!r.ok) { enviados.replaceChildren(el("li", { class: "vazio", texto: r.erro })); return; }
    enviados.replaceChildren(...(r.dados.length ? r.dados.map((p) => el("li", { class: "pedido-ong" }, [el("div", { class: "item-texto" }, [
      el("span", { class: "item-titulo", texto: `${p.item?.nome ?? "Item"} · ${data(p.criado_em)}` }),
      ...p.partes.map((x) => el("span", { class: "item-meta", texto: [textoDaParte(x), comUnidade(x.quantidade, p.item?.unidade ?? ""), estadoDaParte(x)].filter(Boolean).join(" · ") }))])]))
      : [el("li", { class: "vazio", texto: "Nenhum pedido enviado ainda." })]));
  }
  desenhar();
  carregarEnviados();
}

// ---------- tela do gestor: o abrigo que está numa ONG ----------
// O abrigo trazido só sai da ONG: a gestão dele nunca passa para ela (ADR 0018).
export const saidasDoGestor = (relacao) => (relacao === "trazido" ? ["ong"] : ["gestao"]);

export function iniciarGestaoNaOng(raiz, { msg, abrigoId, ong, relacao, presentes, painel }) {
  const nome = ong?.nome || "a ONG";
  let confirmar = presentes > 0;  // quem leu o aviso com o número já confirmou; sem gente, o servidor ainda pode pedir
  const gestao = comConfirmacao({ rotulo: "Sair da gestão deste abrigo", classes: BTN, confirmar: "Sair da gestão", fazendo: "Saindo…",
    aviso: () => (presentes > 0
      ? `Há ${plural(presentes, "pessoa", "pessoas")} neste abrigo. Ao sair você deixa de ver e de registrar as pessoas, e o abrigo fica sem gestor até a ONG indicar outro.`
      : "Ao sair você deixa de ver e de gerir este abrigo, e ele fica sem gestor até a ONG indicar outro."),
    fazer: async () => {
      const r = await acao("gestor_sair", { p: { abrigo_id: abrigoId }, corpo: { confirmar } });
      if (r.status === 409 && r.dados?.precisa_confirmar) {
        confirmar = true;
        return `Há ${plural(r.dados.presentes ?? 0, "pessoa", "pessoas")} neste abrigo. Toque em "Sair da gestão" de novo para confirmar.`;
      }
      if (!r.ok) return r.erro;
      location.href = `${painel}?saiu=1`;
    } });
  const saidas = saidasDoGestor(relacao);
  if (saidas.includes("gestao")) raiz.append(gestao.botao, gestao.caixa);
  if (saidas.includes("ong")) {
    const ongSair = comConfirmacao({ rotulo: "Sair da ONG", classes: BTN, confirmar: "Sair da ONG", fazendo: "Saindo…",
      aviso: `${nome} deixa de ver este abrigo, inclusive nos pedidos antigos dela. Você continua como gestor e nada mais muda. Sair da ONG?`,
      fazer: async () => {
        const r = await acao("gestor_sair_ong", { p: { abrigo_id: abrigoId } });
        if (!r.ok) return r.erro;
        location.href = `${painel}?abrigo=${abrigoId}&saiuong=1`;
      } });
    raiz.append(ongSair.botao, ongSair.caixa);
  }
}
