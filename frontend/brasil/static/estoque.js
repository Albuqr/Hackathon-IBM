// Dash Brasil — estoque e necessidades do abrigo (ADR 0007).
// Em cima, o que precisa agora (Urgente primeiro). No meio, "Que item?": sugestões enquanto digita (lista compartilhada
// por todos os abrigos), status e quantidade; se nada servir, cria um item novo com grupo e unidade. Nome parecido com
// um item que existe aparece como "Possível duplicado de: …", com o botão para usar o existente (nunca une sozinho).
// Embaixo, a lista do abrigo por grupo. Leve para sinal fraco: uma chamada pequena por pausa na digitação.
// "A caminho" (ADR 0012): o que o Regional mandou, com "Chegou"; a chegada muda a linha do item na hora.
// O centro de distribuição usa esta mesma tela, e os dois mostram "O que saiu" (ADR 0013).
import { el, acao, avisar, toast, data, comUnidade, seloEstado, NOME_STATUS, lerNumero, erroPerto, comConfirmacao } from "./cliente.js";
import { PRIORIDADE, textoPedido, avisoChegada, avisoPedidosIndisponiveis, avisoJaRecebido, textoSaida,
  avisoSaidasIndisponiveis } from "./pedidos.js";

const ORDEM = ["urgente", "precisa", "ok", "sobrando"];
const NOTA_PEDIDO = "Profissionais e veículos são só pedidos, sem estoque.";
const UNIDADE = { sustento: "unidades", profissionais: "pessoas", energia_mobilidade: "litros", estrutura_ativos: "unidades" };
const linhaAcoes = (...f) => el("div", { class: "acoes" }, f);

// "precisa de 200 litros" / "1 unidade" / "" (sem quantidade)
export function quanto(x) {
  if (x.quantidade == null) return "";
  const q = comUnidade(x.quantidade, x.unidade);
  return PRIORIDADE.includes(x.status) ? `precisa de ${q}` : q;
}

// O que mostrar depois das sugestões (regra simples, nunca une; ADR 0007):
// - mesmo nome normalizado de um item que existe ("agua" e "Água"): a API reaproveita esse item, então não há "Criar item
//   novo"; se o texto digitado não é igual ao nome mostrado (acento, maiúscula, espaço), sinaliza o item para usar;
// - sem item igual: sinaliza os parecidos que não estão na lista de sugestões e oferece criar (a partir de 2 letras).
export function sinalDuplicado(q, { itens = [], exato = null, possiveis_duplicados: dup = [] } = {}) {
  const texto = String(q || "").trim();
  if (exato != null) {
    const igual = itens.find((i) => i.id === exato) || dup.find((d) => d.id === exato);
    return { duplicados: igual && igual.nome !== texto ? [igual] : [], criar: false };
  }
  return { duplicados: dup.filter((d) => !itens.some((i) => i.id === d.id)), criar: texto.length >= 2 };
}

// O campo de quantidade, lido em português ("1.000" é mil, "2,5" dois e meio): { quantidade, dica }. Vazio é null, sem
// dica; a dica diz por que o Salvar não liga. Profissionais e veículos (so_necessidade) só em números inteiros.
export const QUANTIDADE_MAXIMA = 1_000_000_000;
export const DICA_NUMERO = "Use só números; vírgula para decimais.";
export const DICA_FAIXA = "A quantidade precisa ficar entre 0 e 1 bilhão.";
export const DICA_INTEIRO = "Profissionais e veículos se contam em números inteiros.";
export function lerQuantidade(texto, soNecessidade = false) {
  if (String(texto ?? "").trim() === "") return { quantidade: null, dica: null };
  const n = lerNumero(texto);
  if (n == null) return { quantidade: null, dica: DICA_NUMERO };
  if (n < 0 || n > QUANTIDADE_MAXIMA) return { quantidade: n, dica: DICA_FAIXA };
  if (soNecessidade && !Number.isInteger(n)) return { quantidade: n, dica: DICA_INTEIRO };
  return { quantidade: n, dica: null };
}
// O número no campo, com vírgula: lerQuantidade lê de volta o mesmo valor.
export const paraCampo = (n) => (n == null ? "" : String(n).replace(".", ","));

// O pedido ao Regional que "Tirar da lista" fecha (ADR 0012): Urgente/Precisa com quantidade, menos o que já está a
// caminho. A página só traz os a caminho; o aberto é a diferença. null quando não há pedido aberto.
export function pedidoQueFecha(x, aCaminho) {
  if (!x || !PRIORIDADE.includes(x.status) || x.quantidade == null) return null;
  const vindo = (aCaminho || []).filter((p) => p.item_id === x.id).reduce((soma, p) => soma + Number(p.quantidade), 0);
  return x.quantidade - vindo > 0 ? { quantidade: x.quantidade - vindo } : null;
}
export const textoConfirmarTirar = (item, pedido) =>
  `Tirar ${item.nome} da lista? O pedido de ${comUnidade(pedido.quantidade, item.unidade)} ao Regional será fechado.`;
export const mudouEmOutraTela = (item) => `${item.nome} mudou em outra tela. Confira e salve de novo.`;

// centro: true quando o lugar é um centro de distribuição.
export function iniciarEstoque(raiz, { msg, abrigo, estoque, grupos, pedidos, saidas, centro = false }) {
  const S = { estoque: [...estoque], pedidos };
  const nomeGrupo = (g) => grupos.find((x) => x.id === g)?.nome || g;
  const daLista = (id) => S.estoque.find((x) => x.id === id);

  const agora = el("section", { class: "secao", "aria-labelledby": "agora-t" });
  const aCaminho = el("section", { class: "secao", "aria-labelledby": "caminho-t" });
  const busca = el("input", { type: "search", id: "busca", autocomplete: "off", maxlength: "80", placeholder: "ex.: água, colchões, diesel",
    enterkeyhint: "search" });
  const sugestoes = el("div", { class: "sugestoes", "aria-live": "polite" });
  const editor = el("div", { class: "editor", hidden: true });
  const atualizar = el("section", { class: "secao", "aria-labelledby": "atualizar-t" }, [
    el("h2", { id: "atualizar-t", texto: "Atualizar um item" }),
    el("label", { class: "rotulo" }, ["Que item?", busca]), sugestoes, editor,
  ]);
  const lista = el("section", { class: "secao", "aria-labelledby": "lista-t" });
  raiz.replaceChildren(agora, aCaminho, atualizar, lista, oQueSaiu());

  // ---------- o que saiu (ADR 0013) ----------
  // Sem nenhuma saída, a seção some; se a página não conseguiu carregar, avisa. Não muda enquanto a página está aberta.
  function oQueSaiu() {
    const falhou = avisoSaidasIndisponiveis(saidas);
    return el("section", { class: "secao", "aria-labelledby": "saiu-t", hidden: !falhou && !saidas.length }, [
      el("h2", { id: "saiu-t", texto: "O que saiu" }),
      falhou ? el("p", { class: "aviso", texto: falhou }) : el("ul", { class: "lista" }, saidas.map((s) => el("li", {}, [
        el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: textoSaida(s) }),
          el("span", { class: "item-meta", texto: `enviado ${data(s.enviado_em)}` })])])))]);
  }

  // ---------- o que precisa agora ----------
  function linha(x) {
    return el("li", {}, [el("button", { type: "button", class: "item-linha", onclick: () => abrirItem(x) }, [
      el("div", { class: "item-texto" }, [
        el("span", { class: "item-titulo", texto: x.nome }),
        el("span", { class: "item-meta", texto: [quanto(x), x.atualizado_em ? `atualizado ${data(x.atualizado_em)}` : ""].filter(Boolean).join(" · ") }),
      ]),
      seloEstado(x.status),
    ])]);
  }
  function renderAgora() {
    const falta = S.estoque.filter((x) => PRIORIDADE.includes(x.status)).sort((a, b) => PRIORIDADE.indexOf(a.status) - PRIORIDADE.indexOf(b.status));
    agora.replaceChildren(el("h2", { id: "agora-t", tabindex: "-1", texto: "Precisa agora" }),
      falta.length ? el("ul", { class: "lista" }, falta.map(linha))
        : el("p", { class: "dica", texto: S.estoque.length ? "Nada urgente agora. Atualize quando algo começar a faltar." : "Nenhum item marcado ainda. Comece pelo que mais falta." }));
  }

  // ---------- lista do abrigo, por grupo ----------
  function renderLista() {
    const partes = [el("h2", { id: "lista-t", texto: centro ? "Lista do centro" : "Lista do abrigo" })];
    for (const g of grupos) {
      const doGrupo = S.estoque.filter((x) => x.grupo === g.id)
        .sort((a, b) => ORDEM.indexOf(a.status) - ORDEM.indexOf(b.status) || a.nome.localeCompare(b.nome, "pt-BR"));
      if (doGrupo.length) partes.push(el("h3", { class: "grupo-t", texto: g.nome }), el("ul", { class: "lista" }, doGrupo.map(linha)));
    }
    if (partes.length === 1) partes.push(el("p", { class: "dica", texto: "A lista aparece aqui conforme você marca os itens." }));
    lista.replaceChildren(...partes);
  }
  const renderTudo = () => { renderAgora(); renderACaminho(); renderLista(); };

  // ---------- a caminho (ADR 0012) ----------
  // Sem nenhum a caminho, a seção some; se a página não conseguiu carregar os pedidos, avisa.
  function renderACaminho() {
    const falhou = avisoPedidosIndisponiveis(S.pedidos);
    aCaminho.hidden = !falhou && !S.pedidos.length;
    aCaminho.replaceChildren(el("h2", { id: "caminho-t", tabindex: "-1", texto: "A caminho" }),
      falhou ? el("p", { class: "aviso", texto: falhou }) : el("ul", { class: "lista" }, S.pedidos.map(linhaACaminho)));
  }
  function linhaACaminho(p) {
    const erro = el("p", { class: "erro-campo", role: "alert" });
    const chegou = el("button", { type: "button", class: "botao botao-primario", texto: "Chegou", "aria-label": `Chegou: ${textoPedido(p)}` });
    chegou.addEventListener("click", async () => {
      chegou.disabled = true; chegou.textContent = "Registrando…"; erro.textContent = "";
      const r = await acao("pedido_receber", { p: { abrigo_id: abrigo.id, pedido_id: p.id } });
      if (r.status === 409) { await jaRecebido(p, r.erro); return; }
      if (!r.ok) {
        erro.textContent = r.erro; chegou.disabled = false; chegou.textContent = "Chegou";
        chegou.focus(); erro.scrollIntoView({ block: "nearest" });
        return;
      }
      S.pedidos = S.pedidos.filter((x) => x.id !== p.id);
      await chegada(p, r.dados.item_agora);
    });
    return el("li", { class: "a-caminho" }, [
      el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: textoPedido(p) }),
        el("span", { class: "item-meta", texto: p.enviado_em ? `enviado ${data(p.enviado_em)}` : "" })]),
      chegou, erro]);
  }
  const recarregarEstoque = async () => {
    const r = await acao("estoque_abrigo", { p: { abrigo_id: abrigo.id } });
    if (r.ok) S.estoque = r.dados; else avisar(msg, r.erro);
  };
  // 409: outra tela já recebeu o pedido (e mudou o estoque). Tira a linha, traz o estoque de novo e põe o aviso no
  // topo de "A caminho" (ou acima de "Precisa agora", se não sobrou nenhum), com o foco nele; o próximo desenho o tira.
  // A frase da API diz se o pedido foi recebido ou se o envio foi cancelado pela região.
  async function jaRecebido(p, erro) {
    S.pedidos = S.pedidos.filter((x) => x.id !== p.id);
    await recarregarEstoque();
    renderTudo();
    const aviso = el("p", { class: "aviso info", tabindex: "-1", texto: avisoJaRecebido(p, erro) });
    if (aCaminho.hidden) agora.prepend(aviso); else aCaminho.firstChild.after(aviso);
    aviso.focus();
  }
  // A linha do item muda pelo item_agora. Item que tinha saído da lista volta sem o grupo: o estoque vem de novo.
  // Se o item continua Urgente/Precisa sem quantidade, abre o item para o gestor dizer se ainda precisa (Q8).
  async function chegada(p, item) {
    if (item && !daLista(p.item_id)) {
      await recarregarEstoque();
    } else if (item) {
      S.estoque = S.estoque.map((x) => (x.id === p.item_id ? { ...x, ...item } : x));
    } else {
      S.estoque = S.estoque.filter((x) => x.id !== p.item_id);
    }
    renderTudo();
    toast(`Recebido: ${textoPedido(p)}`);
    const nota = avisoChegada(p, item);
    if (nota) { abrirItem(daLista(p.item_id), nota); return; }
    document.getElementById(aCaminho.hidden ? "agora-t" : "caminho-t")?.focus();
  }

  // ---------- sugestões enquanto digita ----------
  let t, pedido = 0;
  async function sugerir() {
    const q = busca.value.trim();
    const meu = ++pedido;
    if (q.length < 1) { sugestoes.replaceChildren(); return; }
    const r = await acao("sugerir_itens", { q: { q } });
    if (meu !== pedido) return;  // chegou depois de outra digitação
    if (!r.ok) { sugestoes.replaceChildren(el("p", { class: "dica", texto: r.erro })); return; }
    const { itens, possiveis_duplicados: dup } = r.dados;
    const partes = [];
    if (itens.length) {
      partes.push(el("ul", { class: "lista" }, itens.map((i) => {
        const noAbrigo = daLista(i.id);
        return el("li", {}, [el("button", { type: "button", class: "item-linha", onclick: () => abrirItem(noAbrigo || i) }, [
          el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: i.nome }),
            el("span", { class: "item-meta", texto: `${i.grupo_nome} · ${i.unidade}` })]),
          noAbrigo ? seloEstado(noAbrigo.status) : null,
        ])]);
      })));
    }
    const sinal = sinalDuplicado(q, r.dados);
    if (sinal.duplicados.length) partes.push(avisoDuplicado(sinal.duplicados));
    if (sinal.criar) {
      partes.push(linhaAcoes(el("button", { type: "button", class: "botao botao-secundario", texto: `Criar item novo “${q}”`,
        onclick: () => abrirNovo(q, dup) })));
    } else if (!itens.length) partes.push(el("p", { class: "dica", texto: "Nenhum item com esse nome." }));
    sugestoes.replaceChildren(...partes);
  }
  busca.addEventListener("input", () => { clearTimeout(t); t = setTimeout(sugerir, 250); });

  function avisoDuplicado(dup) {
    return el("div", { class: "duplicado", role: "status" }, [
      el("p", {}, [el("b", { texto: "Possível duplicado de: " }), dup.map((d) => d.nome).join(", ")]),
      linhaAcoes(...dup.map((d) => el("button", { type: "button", class: "botao botao-secundario botao-pequeno", texto: `Usar ${d.nome}`,
        onclick: () => abrirItem(daLista(d.id) || d) }))),
    ]);
  }

  function fechar() {
    editor.hidden = true; editor.replaceChildren();
    busca.value = ""; sugestoes.replaceChildren();
    busca.focus();
  }
  // No editor: Enter num campo salva (ou cria), se o botão deixa; Esc fecha e devolve o foco a quem abriu o item.
  let abriuOEditor = null;
  editor.addEventListener("keydown", (e) => {
    if (e.defaultPrevented || e.isComposing) return;  // o Esc da confirmação já fechou a caixa dela
    if (e.key === "Escape") {
      e.preventDefault();
      const volta = abriuOEditor;
      fechar();
      if (volta?.isConnected && !editor.contains?.(volta)) volta.focus();
      return;
    }
    if (e.key !== "Enter" || e.target?.tagName !== "INPUT") return;
    const b = editor.querySelector("button[data-principal]");
    if (b && !b.disabled) { e.preventDefault(); b.click(); }
  });
  // 409 no Salvar: o item mudou (um envio, um cancelamento, uma chegada ou outra tela). Traz o estoque de novo e reabre
  // o item com o valor de agora.
  async function mudou(item) {
    await recarregarEstoque();
    renderTudo();
    abrirItem(daLista(item.id) || item, mudouEmOutraTela(item));
  }

  // ---------- status e quantidade de um item ----------
  function abrirItem(item, nota = null) {
    const atual = daLista(item.id);
    const pedidoSo = Boolean(item.so_necessidade);
    const opcoes = pedidoSo ? PRIORIDADE : ORDEM;
    const E = { status: atual && opcoes.includes(atual.status) ? atual.status : null,
      ...lerQuantidade(paraCampo(atual?.quantidade ?? null), pedidoSo) };
    if (!editor.contains?.(document.activeElement)) abriuOEditor = document.activeElement;
    sugestoes.replaceChildren();
    const salvar = el("button", { type: "button", class: "botao botao-primario", texto: "Salvar", "data-principal": true });
    const pode = () => Boolean(E.status) && !E.dica && (!pedidoSo || (E.quantidade != null && E.quantidade > 0));
    const chips = el("div", { class: "segmentado", role: "group", "aria-label": "Status" },
      opcoes.map((s) => el("button", { type: "button", "aria-pressed": String(E.status === s), "data-status": s, texto: NOME_STATUS[s],
        onclick: () => { E.status = s; for (const b of chips.children) b.setAttribute("aria-pressed", String(b.getAttribute("data-status") === s)); salvar.disabled = !pode(); } })));
    const dica = el("p", { class: "erro-campo", id: "dica-quantidade", "aria-live": "polite", texto: E.dica || "" });
    // texto, e não number: "1.000" é mil; o que não dá para ler, ou passa dos limites da API, diz por quê
    const qtd = el("input", { type: "text", inputmode: pedidoSo ? "numeric" : "decimal", enterkeyhint: "done", autocomplete: "off",
      value: paraCampo(E.quantidade),
      oninput: (e) => { Object.assign(E, lerQuantidade(e.target.value, pedidoSo)); dica.textContent = E.dica || ""; salvar.disabled = !pode(); } });
    salvar.disabled = !pode();
    let acoes = null;  // a linha dos botões: o erro de Salvar e de Tirar aparece logo abaixo dela
    salvar.addEventListener("click", async () => {
      salvar.disabled = true; salvar.textContent = "Salvando…"; erroPerto(acoes, "");
      // antes: o atualizado_em que a tela viu (null = fora da lista); se o item mudou desde então, a API dá 409
      const r = await acao("atualizar_estoque", { p: { abrigo_id: abrigo.id, item_id: item.id },
        corpo: { status: E.status, quantidade: E.quantidade, antes: atual?.atualizado_em ?? null } });
      if (r.status === 409) { await mudou(item); return; }
      if (!r.ok) { erroPerto(acoes, r.erro); salvar.disabled = false; salvar.textContent = "Salvar"; salvar.focus(); return; }
      avisar(msg, "");
      S.estoque = [...S.estoque.filter((x) => x.id !== item.id), r.dados];
      renderTudo(); fechar(); toast(`${item.nome}: ${NOME_STATUS[r.dados.status]}`);
    });
    // Tirar da lista: devolve o erro, ou nada quando tirou.
    const tirarDaLista = async () => {
      const r = await acao("remover_estoque", { p: { abrigo_id: abrigo.id, item_id: item.id } });
      if (!r.ok) return r.erro;
      S.estoque = S.estoque.filter((x) => x.id !== item.id);
      renderTudo(); fechar(); toast(`${item.nome} saiu da lista`);
      return null;
    };
    const fecha = pedidoQueFecha(atual, S.pedidos);
    let tirar = null, caixaTirar = null;
    if (atual && fecha) {  // com pedido ao Regional, um segundo toque: o pedido fecha junto
      ({ botao: tirar, caixa: caixaTirar } = comConfirmacao({ rotulo: "Tirar da lista", aviso: textoConfirmarTirar(item, fecha),
        confirmar: "Tirar e fechar o pedido", desistir: "Voltar", fazendo: "Tirando…", fazer: tirarDaLista,
        classes: { abrir: "texto-link perigo pequeno", confirmar: "botao botao-primario", cancelar: "botao botao-neutro" } }));
    } else if (atual) {
      tirar = el("button", { type: "button", class: "texto-link perigo pequeno", texto: "Tirar da lista", onclick: async (e) => {
        const b = e.currentTarget;  // depois do await, e.currentTarget é null
        b.disabled = true; erroPerto(acoes, "");
        const erro = await tirarDaLista();
        if (erro) { erroPerto(acoes, erro); b.disabled = false; b.focus(); }
      } });
    }
    acoes = linhaAcoes(salvar, el("button", { type: "button", class: "texto-link pequeno", texto: "Cancelar", onclick: fechar }), tirar);
    editor.replaceChildren(...[
      el("div", { class: "editor-topo" }, [el("h3", { texto: item.nome }), el("span", { class: "item-meta", texto: item.grupo_nome || nomeGrupo(item.grupo) })]),
      nota ? el("p", { class: "dica", id: "nota-item", texto: nota }) : null,
      el("div", { class: "rotulo" }, ["Status", chips]),
      pedidoSo ? el("p", { class: "dica", texto: NOTA_PEDIDO }) : null,
      el("label", { class: "rotulo" }, [pedidoSo ? "Quantos precisa" : "Quantidade aproximada",
        el("div", { class: "com-unidade" }, [qtd, el("span", { texto: item.unidade })])]),
      dica, acoes, caixaTirar,
    ].filter(Boolean));
    editor.hidden = false;
    qtd.setAttribute("aria-describedby", nota ? "nota-item dica-quantidade" : "dica-quantidade");
    const foco = E.status ? qtd : chips.firstChild;
    if (nota && foco !== qtd) foco.setAttribute("aria-describedby", "nota-item");  // o leitor de tela lê a nota junto com o campo
    foco.focus();
  }

  // ---------- item novo (vale para todos os abrigos) ----------
  function abrirNovo(nome, dup) {
    const N = { nome, grupo: null, unidade: "", veiculo: false };
    let unidadeMexida = false;
    if (!editor.contains?.(document.activeElement)) abriuOEditor = document.activeElement;
    sugestoes.replaceChildren();
    const criar = el("button", { type: "button", class: "botao botao-primario", texto: "Criar item", "data-principal": true });
    const pode = () => N.nome.trim().length >= 2 && Boolean(N.grupo) && N.unidade.trim().length >= 1;
    const campoNome = el("input", { value: nome, maxlength: "80", autocomplete: "off", enterkeyhint: "done", oninput: (e) => { N.nome = e.target.value; criar.disabled = !pode(); } });
    const unidade = el("input", { maxlength: "30", autocomplete: "off", enterkeyhint: "done", placeholder: "ex.: litros, unidades, pessoas",
      oninput: (e) => { N.unidade = e.target.value; unidadeMexida = true; criar.disabled = !pode(); } });
    const veiculo = el("input", { type: "checkbox", onchange: (e) => { N.veiculo = e.target.checked; padraoUnidade(); } });
    const caixaVeiculo = el("label", { class: "interruptor", hidden: true }, [el("span", { texto: "É veículo?" }), veiculo]);
    const notaPedido = el("p", { class: "dica", hidden: true, texto: NOTA_PEDIDO });
    function padraoUnidade() {
      if (!unidadeMexida) { N.unidade = N.grupo === "energia_mobilidade" && N.veiculo ? "veículos" : UNIDADE[N.grupo] || ""; unidade.value = N.unidade; }
      caixaVeiculo.hidden = N.grupo !== "energia_mobilidade";
      notaPedido.hidden = !(N.grupo === "profissionais" || (N.grupo === "energia_mobilidade" && N.veiculo));
      criar.disabled = !pode();
    }
    const grupo = el("div", { class: "segmentado", role: "group", "aria-label": "Grupo" },
      grupos.map((g) => el("button", { type: "button", "aria-pressed": "false", "data-grupo": g.id, texto: g.nome,
        onclick: () => { N.grupo = g.id; for (const b of grupo.children) b.setAttribute("aria-pressed", String(b.getAttribute("data-grupo") === g.id)); padraoUnidade(); } })));
    criar.disabled = true;
    const acoes = linhaAcoes(criar, el("button", { type: "button", class: "texto-link pequeno", texto: "Cancelar", onclick: fechar }));
    criar.addEventListener("click", async () => {
      criar.disabled = true; criar.textContent = "Criando…"; erroPerto(acoes, "");
      const r = await acao("criar_item", { corpo: { nome: N.nome.trim(), grupo: N.grupo, unidade: N.unidade.trim(),
        so_necessidade: N.grupo === "energia_mobilidade" ? N.veiculo : null } });
      if (!r.ok) { erroPerto(acoes, r.erro); criar.disabled = false; criar.textContent = "Criar item"; criar.focus(); return; }
      avisar(msg, "");
      const { item, existente, possiveis_duplicados: parecidos } = r.dados;
      const nota = existente ? `“${item.nome}” já existia na lista; usando esse.`
        : parecidos.length ? `Item criado. Parece com: ${parecidos.map((d) => d.nome).join(", ")}. Se for o mesmo, use o que já existia.`
        : "Item criado. Já aparece para os outros abrigos.";
      abrirItem(daLista(item.id) || item, nota);
    });
    editor.replaceChildren(...[
      el("div", { class: "editor-topo" }, [el("h3", { texto: "Item novo" }), el("span", { class: "item-meta", texto: "Fica disponível para todos os abrigos" })]),
      dup.length ? avisoDuplicado(dup) : null,
      el("label", { class: "rotulo" }, ["Nome do item", campoNome]),
      el("div", { class: "rotulo" }, ["Grupo", grupo]),
      caixaVeiculo, notaPedido,
      el("label", { class: "rotulo" }, ["Unidade", unidade]),
      acoes,
    ].filter(Boolean));
    editor.hidden = false;
    grupo.firstChild?.focus();
  }

  renderTudo();
}
