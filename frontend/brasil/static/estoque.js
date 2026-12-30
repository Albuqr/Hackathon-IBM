// Dash Brasil — estoque do abrigo e do centro (ADR 0019).
// Na entrada, um cartão por grupo com o status do pior item, as saídas a confirmar, "A caminho" (com
// "Chegou" e a quantidade) e "O que saiu" (ADR 0012, 0013 e 0020).
// Dentro do grupo (#sustento na URL, para o Voltar do celular funcionar), um cartão por item, com o pictograma que
// enche conforme o estoque: pedir (a sugestão já vem escrita) e, ao abrir,
// contar, mudar o pedido e dizer que está mais urgente. "Outro item" cria um item, que vale aqui na hora.
// A conta e os textos vêm da API e de itens.js; aqui só se desenha e grava.
import { el, acao, avisar, toast, data, comUnidade, porNome, icone, iconeEstado, NOME_STATUS } from "./cliente.js";
import { PRIORIDADE, textoPedido, situacaoDoEnvio, rotuloChegou, avisoPedidosIndisponiveis, avisoJaRecebido, textoSaida,
  avisoSaidasIndisponiveis, textoChegouMais, faltaParaCancelar } from "./pedidos.js";
import { ordenarItens, resumoDoGrupo, soPedido, textoEstoque, textoCobertura, textoContar, pedidoSugerido, textoSugestao, nivel, opcoesDeStatus,
  textoPedidoDoItem, textoPedidoTotal, pedeQuantidade, contaPorExtenso, avisoChegada } from "./itens.js";
import { corDoItem, desenho, pictogramaDoItem, fileiraDoItem } from "./pictogramas.js";
import { iniciarAvisos } from "./avisos.js";

const NOTA_PEDIDO = "Profissionais e veículos são só pedidos, sem estoque.";
const UNIDADES = ["litros", "kg", "unidades", "peças", "cestas", "pessoas", "veículos"];
const UNIDADE = { sustento: "unidades", profissionais: "pessoas", energia_mobilidade: "litros", estrutura_ativos: "unidades" };
// dois desenhos por grupo, os do deck, em traços de 24 × 24
const DESENHOS = {
  sustento: ["M12 3c3.5 4.4 6 7.6 6 11a6 6 0 0 1-12 0c0-3.4 2.5-6.6 6-11z",
    "M12 8c-2-1.6-6.5-1.3-6.5 4 0 4.6 3 8.5 5 8.5.7 0 1-.4 1.5-.4s.8.4 1.5.4c2 0 5-3.9 5-8.5 0-5.3-4.5-5.6-6.5-4zM12 8c0-2 .8-3.6 2.6-4.5"],
  profissionais: ["M9.5 4h5v5.5h5.5v5h-5.5v5.5h-5v-5.5h-5.5v-5h5.5z",
    "M12 3l7.5 2.7v5.3c0 4.7-3 8.2-7.5 10-4.5-1.8-7.5-5.3-7.5-10v-5.3zM12 8.5l1.1 2.2 2.4.3-1.8 1.7.5 2.4-2.2-1.2-2.2 1.2.5-2.4-1.8-1.7 2.4-.3z"],
  energia_mobilidade: ["M5 20.5v-15a2 2 0 0 1 2-2h5a2 2 0 0 1 2 2v15M3.5 20.5h12M7.5 7h4v3.5h-4zM14 12h1.5a1.5 1.5 0 0 1 1.5 1.5v3a1.5 1.5 0 0 0 3 0v-7.5l-3-3",
    "M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM12 9.2a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6zM12 3.5v5.7M12 14.8v5.7M3.5 12h5.7M14.8 12h5.7"],
  estrutura_ativos: ["M14.5 6.5a4 4 0 0 1 5-3.8l-2.3 2.3.3 1.5 1.5.3 2.3-2.3a4 4 0 0 1-5.3 4.8l-8.7 8.7a1.9 1.9 0 0 1-2.7-2.7l8.7-8.7a4 4 0 0 1 1.2-.1zM4 4l5.5 5.5M14.5 14.5l5.5 5.5",
    "M3 6v13M3 16h18M21 19v-5a3 3 0 0 0-3-3h-8v5M6.5 9.5a1.8 1.8 0 1 0 0 3.6 1.8 1.8 0 0 0 0-3.6z"],
};
const acoes = (...f) => el("div", { class: "acoes" }, f);
const botao = (texto, tipo = "botao-primario", attrs = {}) => el("button", { type: "button", class: `botao ${tipo}`, texto, ...attrs });
const link = (texto, attrs = {}) => el("button", { type: "button", class: "texto-link pequeno", texto, ...attrs });
const campoNumero = (valor, unidade, min = "0") => {
  const campo = el("input", { type: "number", min, step: "any", inputmode: "decimal", value: valor == null ? "" : String(valor) });
  return { campo, caixa: el("div", { class: "com-unidade" }, [campo, el("span", { texto: unidade })]) };
};
const recolhido = (titulo, corpo) => el("details", { class: "recolhe" }, [el("summary", { texto: titulo }), el("div", { class: "recolhe-corpo" }, corpo)]);
// "" → null; o resto como número (o navegador já recusa letras)
const lido = (campo) => (campo.value.trim() === "" ? null : Number(campo.value));

// centro: true quando o lugar é um centro de distribuição.
export function iniciarEstoque(raiz, { msg, abrigo, estoque, grupos, pedidos, saidas, centro = false }) {
  const S = { estoque: [...estoque], pedidos, saidas, aberto: null, nota: null };
  const p = (item) => ({ abrigo_id: abrigo.id, item_id: item.id });
  const daLista = (id) => S.estoque.find((x) => x.id === id);
  const doGrupo = (g) => S.estoque.filter((x) => x.grupo === g);
  const trocar = (x) => { S.estoque = S.estoque.map((y) => (y.id === x.id ? x : y)); };
  const linkTaxas = (texto, attrs = {}) => el("a", { class: "texto-link pequeno seta", href: `/brasil/abrigo/${abrigo.id}/taxas`, texto, ...attrs });
  const grupoAtual = () => grupos.find((g) => `#${g.id}` === location.hash);

  const volta = document.querySelector(".voltar"), fora = { texto: volta.textContent, href: volta.getAttribute("href") };
  let mexeu = false;  // há algo digitado que um novo desenho apagaria
  raiz.addEventListener("input", () => { mexeu = true; });
  function desenhar() {
    mexeu = false;
    const g = grupoAtual();
    // dentro do grupo, o Voltar do topo leva ao estoque, não para fora dele
    volta.textContent = g ? "‹ Estoque" : fora.texto;
    volta.setAttribute("href", g ? "#" : fora.href);
    raiz.replaceChildren(...(g ? telaDoGrupo(g) : [cartoesDosGrupos(), centro ? null : acoes(linkTaxas("Taxas e margem")), aCaminho(), oQueSaiu()].filter(Boolean)));
  }
  // O foco vai para o título da tela nova: o leitor de tela diz onde a pessoa está, e a página volta ao topo.
  window.addEventListener("hashchange", () => {
    if (S.aberto && daLista(S.aberto)?.grupo !== grupoAtual()?.id) { S.aberto = null; S.nota = null; }
    avisar(msg, "");
    desenhar();
    if (S.aberto) focarItem(S.aberto); else raiz.querySelector("h2")?.focus();
  });
  function focarItem(id) {
    const topo = document.getElementById(`item-${id}`);
    topo?.focus();
    topo?.scrollIntoView({ block: "nearest" });
  }
  function abrir(item, nota = null) {
    S.aberto = item.id; S.nota = nota;
    if (location.hash === `#${item.grupo}`) { desenhar(); focarItem(item.id); } else location.hash = item.grupo;
  }

  // ---------- entrada: os grupos ----------
  function cartoesDosGrupos() {
    return el("section", { "aria-labelledby": "grupos-t" }, [
      el("h2", { id: "grupos-t", class: "so-leitor", tabindex: "-1", texto: "Grupos" }),
      el("ul", { class: "estoque-grupos" }, grupos.map((g) => {
        const r = resumoDoGrupo(doGrupo(g.id));
        return el("li", {}, [el("a", { class: `grupo-cartao cor-${g.id}`, href: `#${g.id}` }, [
          el("span", { class: "pictogramas" }, (DESENHOS[g.id] || []).map(desenho)),
          el("span", { class: "grupo-nome", texto: g.nome }),
          iconeEstado(r.status),
          el("span", { class: "item-meta", texto: r.texto }),
          r.contar ? el("span", { class: "grupo-contar", texto: `${r.contar} para contar` }) : null])]);
      }))]);
  }

  // ---------- o que saiu (ADR 0013) ----------
  // Sem nenhuma saída, a seção some; se a página não conseguiu carregar, avisa.
  function oQueSaiu() {
    const falhou = avisoSaidasIndisponiveis(S.saidas);
    return el("section", { class: "secao", "aria-labelledby": "saiu-t", hidden: !falhou && !S.saidas.length }, [
      el("h2", { id: "saiu-t", texto: "O que saiu" }),
      falhou ? el("p", { class: "aviso", texto: falhou }) : el("ul", { class: "lista" }, S.saidas.map((s) => el("li", {}, [
        el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: textoSaida(s) }),
          el("span", { class: "item-meta", texto: `enviado ${data(s.enviado_em)}` })])])))]);
  }

  // ---------- a caminho (ADR 0012) ----------
  function aCaminho() {
    const falhou = avisoPedidosIndisponiveis(S.pedidos);
    return el("section", { class: "secao", "aria-labelledby": "caminho-t", hidden: !falhou && !S.pedidos.length }, [
      el("h2", { id: "caminho-t", tabindex: "-1", texto: "A caminho" }),
      falhou ? el("p", { class: "aviso", texto: falhou }) : el("ul", { class: "lista" }, S.pedidos.map(linhaACaminho))]);
  }
  function linhaACaminho(x) {
    const erro = el("p", { class: "erro-campo", role: "alert" });
    const chegou = botao(rotuloChegou(x), "botao-primario", { "aria-label": `${rotuloChegou(x)}: ${textoPedido(x)}` });
    // o que foi enviado já vem preenchido: chegou tudo, é só confirmar
    const { campo, caixa } = campoNumero(x.quantidade, x.unidade);
    const confirmar = botao("Confirmar", "botao-primario", { type: "submit", "aria-label": `Confirmar a chegada: ${textoPedido(x)}` });
    // mais do que o enviado: o que passa vai para o Regional, com o motivo (ADR 0026)
    const motivo = el("textarea", { rows: "2", maxlength: "500" });
    motivo.addEventListener("input", () => { erro.textContent = ""; motivo.removeAttribute("aria-invalid"); });
    const textoMais = el("p", { class: "dica" });
    const chegouMais = el("div", { class: "item-form", hidden: true, "aria-live": "polite" }, [textoMais, el("label", { class: "rotulo" }, ["O que aconteceu?", motivo])]);
    const aMais = () => Math.max(0, Math.round(((lido(campo) ?? 0) - x.quantidade) * 1e6) / 1e6);
    campo.addEventListener("input", () => {
      chegouMais.hidden = !aMais();
      textoMais.textContent = aMais() ? textoChegouMais(x, aMais()) : "";
    });
    const form = el("form", { class: "item-form", novalidate: true, hidden: true }, [
      el("label", { class: "rotulo" }, ["Quanto chegou?", caixa]), chegouMais, erro,
      acoes(confirmar, link("Voltar", { onclick: () => { form.hidden = true; chegou.hidden = false; chegou.focus(); } }))]);
    chegou.addEventListener("click", () => { chegou.hidden = true; form.hidden = false; campo.focus(); campo.select(); });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const n = lido(campo);
      campo.removeAttribute("aria-invalid");
      if (n == null || !(n >= 0)) { erro.textContent = "Informe quanto chegou. Pode ser zero."; campo.setAttribute("aria-invalid", "true"); campo.focus(); return; }
      const extra = aMais(), falta = extra ? faltaParaCancelar(motivo.value) : null;
      if (falta) { erro.textContent = falta; motivo.setAttribute("aria-invalid", "true"); motivo.focus(); return; }
      confirmar.disabled = true; confirmar.textContent = "Registrando…"; erro.textContent = "";
      const r = await acao("pedido_receber", { p: { abrigo_id: abrigo.id, pedido_id: x.id }, corpo: { quantidade: n, ...(extra ? { motivo: motivo.value } : {}) } });
      if (r.status === 409) { await jaRecebido(x, r.erro); return; }
      if (!r.ok) {
        erro.textContent = r.erro; confirmar.disabled = false; confirmar.textContent = "Confirmar";
        confirmar.focus(); erro.scrollIntoView({ block: "nearest" });
        return;
      }
      chegada({ ...x, quantidade: Math.min(n, x.quantidade) }, r.dados.item_agora, extra);
    });
    return el("li", { class: "a-caminho" }, [
      el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: textoPedido(x) }),
        el("span", { class: "item-meta", texto: situacaoDoEnvio(x) })]),
      chegou, form]);
  }
  async function recarregar() {
    const r = await acao("estoque_abrigo", { p: { abrigo_id: abrigo.id } });
    if (r.ok) S.estoque = r.dados; else avisar(msg, r.erro);
    return r.ok;
  }
  // 409: outra tela já resolveu o envio (e mudou o estoque), ou passou o prazo; a frase é a da API. Tira a linha, traz o estoque de novo e avisa, com o foco no aviso.
  async function jaRecebido(x, erro) {
    S.pedidos = S.pedidos.filter((y) => y.id !== x.id);
    await recarregar();
    desenhar();
    const aviso = el("p", { class: "aviso info", tabindex: "-1", texto: avisoJaRecebido(x, erro) });
    raiz.prepend(aviso);
    aviso.focus();
  }
  function chegada(x, item, extra) {
    S.pedidos = S.pedidos.filter((y) => y.id !== x.id);
    trocar(item);
    toast(x.quantidade ? `Recebido: ${textoPedido(x)}${extra ? `. Em análise: ${comUnidade(extra, x.unidade)}` : ""}` : `Registrado: não chegou nada de ${x.item_nome}`);
    const nota = x.quantidade ? avisoChegada(x, item) : null;
    if (nota) { abrir(item, nota); return; }
    desenhar();
    raiz.querySelector(S.pedidos.length ? "#caminho-t" : "#grupos-t")?.focus();
  }

  // ---------- dentro do grupo ----------
  function telaDoGrupo(g) {
    const itens = doGrupo(g.id);
    const fora = itens.filter((x) => !x.usa).sort(porNome);
    const novo = el("section", { class: "secao", hidden: true });
    const outro = botao("Outro item", "botao-secundario", { onclick: () => { outro.hidden = true; abrirNovo(novo, g, outro); } });
    return [
      el("h2", { tabindex: "-1", class: "grupo-titulo", texto: g.nome }),
      el("ul", { class: "itens" }, ordenarItens(itens.filter((x) => x.usa)).map(cartao)),
      acoes(outro), novo,
      fora.length ? el("details", { class: "recolhe" }, [el("summary", { texto: `Não usamos aqui (${fora.length})` }),
        el("ul", { class: "lista recolhe-corpo" }, fora.map((x) => el("li", {}, [
          el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: x.nome })]), voltarAUsar(x)])))]) : null,
    ].filter(Boolean);
  }
  function voltarAUsar(x) {
    const b = link("Voltar a usar", { "aria-label": `Voltar a usar: ${x.nome}` });
    b.addEventListener("click", async () => {
      b.disabled = true;
      const r = await acao("usar_item", { p: p(x), corpo: { usa: true } });
      if (!r.ok) { avisar(msg, r.erro); b.disabled = false; return; }
      trocar(r.dados); abrir(r.dados);
    });
    return b;
  }

  function cartao(x) {
    const aberto = S.aberto === x.id;
    const erro = el("p", { class: "erro-campo", role: "alert" });
    // Grava, troca o cartão e o redesenha com o foco nele. `passos`: [ação, corpo]; o que já gravou fica, mesmo se o seguinte falhar.
    async function gravar(quem, dito, ...passos) {
      const rotulo = quem.textContent;
      quem.disabled = true; quem.textContent = "Salvando…"; erro.textContent = "";
      for (const [nome, corpo] of passos) {
        const r = await acao(nome, { p: p(x), corpo });
        if (!r.ok) {
          erro.textContent = r.erro; quem.disabled = false; quem.textContent = rotulo;
          quem.focus(); erro.scrollIntoView({ block: "nearest" });
          return;
        }
        trocar(r.dados);
      }
      S.nota = null;
      desenhar(); focarItem(x.id); toast(`${x.nome}: ${dito}`);
    }
    const falha = (campo, texto) => { erro.textContent = texto; campo.setAttribute("aria-invalid", "true"); campo.focus(); };

    const topo = el("button", { type: "button", class: "item-topo-botao", id: `item-${x.id}`, "aria-expanded": String(aberto),
      onclick: () => { S.aberto = aberto ? null : x.id; S.nota = null; desenhar(); focarItem(x.id); } }, [
      pictogramaDoItem(x, nivel(x)),
      el("span", { class: "item-topo" }, [el("span", { class: "item-titulo", texto: x.nome }), el("span", { class: "icones" }, [
        x.pendente && icone("espera", "Espera a aprovação de um Regional"),
        (x.status || !soPedido(x)) && iconeEstado(x.status)])]),
      ...[textoEstoque(x), textoCobertura(x), textoContar(x), x.pendente ? "Item novo: espera a aprovação de um Regional" : ""]
        .filter(Boolean).map((t) => el("span", { class: "item-meta", texto: t })),
      quantidade(x)]);
    const partes = [];
    const pedido = textoPedidoDoItem(x) || (soPedido(x) && !x.status ? "Não precisa" : "");
    if (pedido) partes.push(el("p", { class: "item-meta", texto: pedido }));
    if (x.falta_para_calcular === "sem_consumo") {
      partes.push(acoes(linkTaxas("Informar o gasto por dia", { "aria-label": `Informar o gasto por dia: ${x.nome}` })));
    }
    // o item só pedido, aberto, já tem o próprio formulário
    if (pedidoSugerido(x) || (pedeQuantidade(x) && !(aberto && soPedido(x)))) partes.push(pedirAgora(x, gravar, falha));
    if (x.status_manual_em && !centro) { // no centro o status é sempre à mão: quem muda é o seletor "Como está?"
      const desfazer = link("Desfazer", { "aria-label": `Desfazer a marca de ${x.nome}` });
      desfazer.addEventListener("click", () => gravar(desfazer, "marca desfeita", ["marcar_item", { status: null }]));
      partes.push(el("p", { class: "item-marca" }, [`Você marcou ${NOME_STATUS[x.status_manual]} em ${data(x.status_manual_em)}. `, desfazer]));
    }
    if (aberto) partes.push(corpo(x, gravar, falha));
    partes.push(erro);
    return el("li", { class: `item-cartao ${x.status || "neutro"} ${corDoItem(x)}` }, [topo, el("div", { class: "item-abaixo" }, partes)]);
  }

  function quantidade(x) {
    if (!x.alvo) return null;
    return el("span", { class: "item-fila" }, [...fileiraDoItem(x),
      el("span", { class: "item-meta", texto: `de ${comUnidade(x.alvo, x.unidade)}` })]);
  }

  function corpo(x, gravar, falha) {
    const nota = S.nota ? el("p", { class: "aviso info", role: "status", texto: S.nota }) : null;
    const naoUsa = link(x.pedida == null ? "Não usamos aqui" : "Não usamos aqui (cancela o pedido)", { class: "texto-link pequeno perigo" });
    naoUsa.addEventListener("click", async () => {
      naoUsa.disabled = true;
      const r = await acao("usar_item", { p: p(x), corpo: { usa: false } });
      if (!r.ok) { avisar(msg, r.erro); naoUsa.disabled = false; return; }
      trocar(r.dados); S.aberto = null; S.nota = null;
      desenhar(); raiz.querySelector("h2")?.focus(); toast(`${x.nome}: fora da lista`);
    });
    const conta = contaPorExtenso(x);
    return el("div", { class: "item-corpo" }, [
      nota,
      ...(soPedido(x) ? [precisa(x, gravar, falha)] : [contagem(x, gravar, falha), x.pedida == null && (pedeQuantidade(x) || pedidoSugerido(x)) ? null : pedir(x, gravar, falha), urgencia(x, gravar)]),
      conta.length ? recolhido("Como calculamos", conta.map((t) => el("p", { class: "dica", texto: t }))) : null,
      acoes(naoUsa)]);
  }

  function contagem(x, gravar, falha) {
    const { campo, caixa } = campoNumero(null, x.unidade);
    const salvar = botao("Salvar", "botao-primario", { type: "submit" });
    return el("form", { class: "item-form", novalidate: true, onsubmit: (e) => {
      e.preventDefault();
      const n = lido(campo);
      if (n == null || !(n >= 0)) { falha(campo, "Informe quanto há agora. Pode ser zero."); return; }
      gravar(salvar, "contagem salva", ["contar_item", { quantidade: n }]);
    } }, [el("label", { class: "rotulo" }, ["Quanto há agora?", caixa]), salvar]);
  }

  function formPedido(x, { valor, rotulo, texto, tipo, dica = "", jaPedido = 0, cancelar = null }, gravar, falha) {
    const { campo, caixa } = campoNumero(valor, x.unidade);
    const enviar = botao(texto, tipo, { type: "submit", "aria-label": `${texto}: ${x.nome}` });
    return el("form", { class: "item-form", novalidate: true, onsubmit: (e) => {
      e.preventDefault();
      const n = lido(campo);
      if (!(n > 0)) { falha(campo, "Informe quanto pedir."); return; }
      gravar(enviar, "pedido feito", ["pedir_item", { quantidade: n + jaPedido }]);
    } }, [el("label", { class: "rotulo" }, [rotulo, caixa]), dica ? el("p", { class: "dica", texto: dica }) : null, enviar, cancelar]);
  }
  // No cartão fechado, com a sugestão já escrita, para pedir tudo ou só uma parte. O que já foi pedido ou já vem não entra
  // no número digitado, então soma aqui.
  const pedirAgora = (x, gravar, falha) => formPedido(x, { valor: pedidoSugerido(x) || null, dica: textoSugestao(x),
    rotulo: x.pedida == null ? "Quanto pedir?" : "Quanto pedir a mais?", texto: x.pedida == null ? "Pedir" : "Pedir mais",
    tipo: "botao-primario", jaPedido: x.aberto + x.vindo }, gravar, falha);

  function pedir(x, gravar, falha) {
    const cancelar = x.aberto > 0 ? link("Cancelar pedido") : null;
    cancelar?.addEventListener("click", () => gravar(cancelar, "pedido cancelado", ["cancelar_pedido_item"]));
    return recolhido(x.pedida != null ? "Mudar pedido" : "Fazer um pedido", [formPedido(x, {
      valor: x.pedida, rotulo: textoPedidoTotal(x) || "Quanto pedir?",
      texto: x.pedida == null ? "Pedir" : "Salvar pedido", tipo: "botao-secundario", cancelar }, gravar, falha)]);
  }

  function urgencia(x, gravar) {
    const opcoes = opcoesDeStatus(x);
    if (!opcoes.length) return null;
    if (opcoes.length === 1) {
      const [s] = opcoes;
      if (x.status_manual === s) return null; // já marcado: o "Desfazer" está no cartão
      const unico = botao(`Marcar ${NOME_STATUS[s]}`, "botao-secundario");
      unico.addEventListener("click", () => gravar(unico, NOME_STATUS[s], ["marcar_item", { status: s }]));
      return el("div", { class: "rotulo" }, ["Está mais urgente do que parece?", el("div", {}, [unico])]);
    }
    return el("div", { class: "rotulo" }, [x.status_calculado ? "Está mais urgente do que parece?" : "Como está?",
      el("div", { class: "segmentado", role: "group", "aria-label": "Status" }, opcoes.map((s) => {
        const b = el("button", { type: "button", "aria-pressed": String(x.status_manual === s), texto: NOME_STATUS[s] });
        b.addEventListener("click", () => gravar(b, NOME_STATUS[s], ["marcar_item", { status: s }]));
        return b;
      }))]);
  }

  // Só pedido: precisa ou não, quanto, e se é urgente.
  function precisa(x, gravar, falha) {
    const E = { precisa: x.pedida != null || PRIORIDADE.includes(x.status) };
    const { campo, caixa } = campoNumero(x.pedida, x.unidade);
    const urgente = el("input", { type: "checkbox", checked: x.status === "urgente" });
    const quanto = el("div", { class: "item-form", hidden: !E.precisa }, [el("label", { class: "rotulo" }, ["Quantos?", caixa]),
      el("label", { class: "interruptor" }, [el("span", { texto: "É urgente?" }), urgente])]);
    const escolha = el("div", { class: "segmentado", role: "group", "aria-label": `Precisa de ${x.nome}?` },
      [["Precisa", true], ["Não precisa", false]].map(([texto, v]) => el("button", { type: "button", "aria-pressed": String(E.precisa === v), texto,
        onclick: (e) => {
          E.precisa = v; quanto.hidden = !v;
          for (const b of escolha.children) b.setAttribute("aria-pressed", String(b === e.currentTarget));
        } })));
    const salvar = botao("Salvar", "botao-primario", { type: "submit" });
    return el("form", { class: "item-form", novalidate: true, onsubmit: (e) => {
      e.preventDefault();
      if (!E.precisa) { gravar(salvar, "não precisa", ["cancelar_pedido_item"]); return; }
      const n = lido(campo);
      if (!(n > 0)) { falha(campo, "Informe quantos."); return; }
      const mudou = urgente.checked !== (x.status === "urgente");
      gravar(salvar, "pedido feito", ["pedir_item", { quantidade: n }],
        ...(mudou ? [["marcar_item", { status: urgente.checked ? "urgente" : "precisa" }]] : []));
    } }, [escolha, quanto, salvar]);
  }

  // ---------- "Outro item": vale aqui na hora e, para os outros abrigos, depois que um Regional aprova ----------
  function abrirNovo(caixa, g, quemAbriu) {
    const fechar = () => { caixa.hidden = true; quemAbriu.hidden = false; quemAbriu.focus(); };
    const nome = el("input", { maxlength: "80", autocomplete: "off", required: true });
    const grupo = el("select", {}, grupos.map((x) => el("option", { value: x.id, texto: x.nome, selected: x.id === g.id })));
    const unidade = el("select", {}, [...UNIDADES.map((u) => el("option", { value: u, texto: u })), el("option", { value: "", texto: "outra" })]);
    const outraUnidade = el("input", { maxlength: "30", autocomplete: "off" });
    const caixaOutra = el("label", { class: "rotulo", hidden: true }, ["Qual unidade?", outraUnidade]);
    const qualUnidade = () => unidade.value || outraUnidade.value.trim();
    const veiculo = el("input", { type: "checkbox" });
    const caixaVeiculo = el("label", { class: "interruptor" }, [el("span", { texto: "É veículo?" }), veiculo]);
    const notaPedido = el("p", { class: "dica", texto: NOTA_PEDIDO });
    const erro = el("p", { class: "erro-campo", role: "alert" });
    const parecidos = el("div", { class: "duplicado", role: "status", hidden: true });
    const criar = botao("Criar item", "botao-primario", { type: "submit" });
    let unidadeMexida = false;
    function ajustar() {
      const energia = grupo.value === "energia_mobilidade";
      caixaVeiculo.hidden = !energia;
      notaPedido.hidden = !(grupo.value === "profissionais" || (energia && veiculo.checked));
      if (!unidadeMexida) unidade.value = energia && veiculo.checked ? "veículos" : UNIDADE[grupo.value] || "unidades";
      caixaOutra.hidden = unidade.value !== "";
    }
    unidade.addEventListener("change", () => { unidadeMexida = true; ajustar(); });
    grupo.addEventListener("change", ajustar);
    veiculo.addEventListener("change", ajustar);
    // O nome mudou: os parecidos eram do nome anterior.
    nome.addEventListener("input", () => { parecidos.hidden = true; criar.hidden = false; });

    async function enviar(quem, mesmoAssim) {
      const semNome = nome.value.trim().length < 2;
      if (semNome || !qualUnidade()) { erro.textContent = "Informe o nome e a unidade."; (semNome ? nome : outraUnidade).focus(); return; }
      const rotulo = quem.textContent;
      quem.disabled = true; quem.textContent = "Criando…"; erro.textContent = "";
      const r = await acao("criar_item", { corpo: { nome: nome.value.trim(), grupo: grupo.value, unidade: qualUnidade(),
        so_necessidade: grupo.value === "energia_mobilidade" ? veiculo.checked : null, abrigo_id: abrigo.id, mesmo_assim: mesmoAssim } });
      quem.disabled = false; quem.textContent = rotulo;
      if (!r.ok) { erro.textContent = r.erro; quem.focus(); return; }
      if (!r.dados.item) { mostrarParecidos(r.dados.possiveis_duplicados); return; }
      await usar(r.dados.item, r.dados.existente ? `“${r.dados.item.nome}” já existia: use este.`
        : "Item criado. Já vale aqui; para os outros abrigos, depois que um Regional aprovar.");
    }
    function mostrarParecidos(lista) {
      const assim = botao("Criar mesmo assim", "botao-secundario");
      assim.addEventListener("click", () => enviar(assim, true));
      parecidos.replaceChildren(el("p", { tabindex: "-1", texto: "Já existe um item parecido. É o mesmo?" }),
        acoes(...lista.map((d) => botao(`Usar ${d.nome}`, "botao-primario", { onclick: () => usar(d) })), assim));
      parecidos.hidden = false; criar.hidden = true;
      parecidos.firstChild.focus();
    }
    // O item que existe pode estar em outro grupo, ou em "Não usamos aqui".
    async function usar(item, nota = null) {
      if (!await recarregar()) return;
      let x = daLista(item.id);
      if (!x) { erro.textContent = "Não deu para abrir este item. Recarregue a página."; return; }
      if (!x.usa) {
        const r = await acao("usar_item", { p: p(x), corpo: { usa: true } });
        if (!r.ok) { erro.textContent = r.erro; return; }
        x = r.dados; trocar(x);
      }
      abrir(x, nota);
    }
    caixa.replaceChildren(el("h3", { texto: "Outro item" }), el("form", { class: "item-form", novalidate: true,
      onsubmit: (e) => { e.preventDefault(); if (!criar.hidden) enviar(criar, false); } }, [
      el("label", { class: "rotulo" }, ["Nome do item", nome]), el("label", { class: "rotulo" }, ["Grupo", grupo]), caixaVeiculo, notaPedido,
      el("label", { class: "rotulo" }, ["Unidade", unidade]), caixaOutra, parecidos, erro,
      acoes(criar, link("Cancelar", { onclick: fechar }))]));
    ajustar();
    caixa.hidden = false;
    nome.focus();
  }

  desenhar();
  // as saídas a confirmar ficam acima da lista, em qualquer grupo; o centro pula o "Saiu"
  if (!centro) {
    const faixa = el("div");
    raiz.before(faixa);
    iniciarAvisos(faixa, { abrigo_id: abrigo.id, aoResponder: async (s, saiu) => {
      if (saiu && s.abrigo_id === abrigo.id && S.saidas) S.saidas = [{ ...s, enviado_em: new Date().toISOString() }, ...S.saidas];
      if (await recarregar() && !mexeu) desenhar();
    } });
  }
}
