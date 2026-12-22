// Dash Brasil — Gestor Regional (ADR 0011): o painel (mapa da cobertura, os pedidos e os abrigos que ele vê) e a
// escolha dos municípios. A API decide quem vê o quê; aqui só se desenha. Pessoas só em contagem, nunca nomes.
import { el, acao, avisar, textoSeguro, toast, textoItem, seloEstado, comConfirmacao, comUnidade, porNome } from "./cliente.js";
import { ESTADO, textoPedido, ordenarPedidos, origensPossiveis, fonteDe, avisoMudou, faltaParaMandar, textoConfirmarEnvio,
  textoConfirmarCancelamento, faltaParaCancelar } from "./pedidos.js";
import { criarAtualizador } from "./atualizacao.js";
import { css, lerCores, estiloMun, camadaMunicipios, camadaUfs, opcoesDeToque, avisarDoisDedos } from "./camadas.js";

const umaCasa = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const num = new Intl.NumberFormat("pt-BR");

// Por que o abrigo está no painel: "Na sua cobertura" ou "Mais próximo · 20,8 km de Porto Alegre", e, se dividido,
// quem ficou com ele.
export function textoVisao(v) {
  const partes = [v.motivo === "mais_proximo" ? `Mais próximo · ${umaCasa.format(v.km)} km de ${v.referencia}` : "Na sua cobertura"];
  if (v.dividido) partes.push(v.dono === "voce" ? "Você assumiu" : "Dividido, ninguém assumiu");
  return partes.join(" · ");
}

// Assumir só serve para dividir: com mais de um Regional vendo e ninguém dono (a API responde 409 no resto).
export const podeAssumir = (a) => Boolean(a.visao.dividido) && a.visao.dono === "ninguem";

// Primeiro quem tem item Urgente, depois os não verificados, depois por nome.
export function ordenarAbrigos(abrigos) {
  const peso = (a) => [a.necessidades.some((x) => x.status === "urgente") ? 0 : 1, a.verificado ? 1 : 0];
  return [...abrigos].sort((a, b) => {
    const [pa, pb] = [peso(a), peso(b)];
    return pa[0] - pb[0] || pa[1] - pb[1] || porNome(a, b);
  });
}

// A lista da tela com os dados que acabaram de chegar: quem continua fica no lugar que tinha, quem saiu some, e quem chegou
// entra no fim, na ordem de `ordenar`.
export function juntarLugares(atuais, novos, ordenar = (lista) => [...lista].sort((a, b) => porNome(a, b))) {
  const porId = new Map(novos.map((x) => [x.id, x]));
  const tinha = new Set(atuais.map((x) => x.id));
  return [...atuais.filter((x) => porId.has(x.id)).map((x) => porId.get(x.id)), ...ordenar(novos.filter((x) => !tinha.has(x.id)))];
}

// Pontos para o mapa, só dos abrigos com local.
export const marcasAbrigos = (abrigos) =>
  abrigos.filter((a) => a.lat != null && a.lon != null).map((a) => ({ id: a.id, lat: a.lat, lon: a.lon, rotulo: a.nome, verificado: a.verificado }));

// Lista de municípios cobertos: incluir sem repetir (em ordem de nome), tirar pelo id.
export const incluirMunicipio = (lista, m) => (lista.some((x) => x.id === m.id) ? lista : [...lista, m].sort(porNome));
export const tirarMunicipio = (lista, id) => lista.filter((x) => x.id !== id);
export const MAXIMO_MUNICIPIOS = 200;  // o mesmo limite da API (cobertura.MUNICIPIOS_POR_REGIONAL)

// ---------- painel ----------

function itens(titulo, lista) {
  return lista.length > 0 && el("div", { class: "regional-itens" }, [
    el("h4", { texto: titulo }),
    el("ul", {}, lista.map((x) => el("li", {}, [seloEstado(x.status), ` ${textoItem(x)}`]))),
  ]);
}

// Cartão de um abrigo. trocar(abrigo): redesenha com o abrigo que a API devolveu depois de assumir ou verificar.
function cartao(a, { msg, trocar }) {
  const acoes = el("div", { class: "acoes" });
  const art = el("article", { class: "cartao regional-abrigo", id: `abrigo-${a.id}`, tabindex: "-1" }, [
    el("div", { class: "abrigo-topo" }, [
      el("h3", { texto: a.nome }),
      el("div", { class: "selos" }, [
        a.verificado ? el("span", { class: "selo verificada", texto: "Verificado" }) : el("span", { class: "selo selo-nv", texto: "Não verificado" }),
        a.sensivel && el("span", { class: "selo", texto: "Sensível" }),
        !a.ativo && el("span", { class: "selo", texto: "Inativo" })])]),
    el("p", { class: "item-meta", texto: [a.municipio, a.uf].filter(Boolean).join(" · ") }),
    el("p", { class: "regional-motivo", texto: textoVisao(a.visao) }),
    el("p", { class: "regional-lotacao" }, [el("b", { texto: `${num.format(a.presentes)} / ${num.format(a.capacidade)}` }), " pessoas presentes"]),
    itens("Falta", a.necessidades),
    itens("Sobra", a.sobras),
    acoes,
  ]);
  const chamar = (nome, aviso) => async (e) => {
    e.target.disabled = true;
    const r = await acao(nome, { p: { abrigo_id: a.id } });
    if (!r.ok) { avisar(msg, r.erro); e.target.disabled = false; return; }
    avisar(msg, ""); trocar(r.dados); toast(aviso);
  };
  if (podeAssumir(a)) {
    acoes.append(el("button", { type: "button", class: "botao botao-secundario", texto: "Assumir este abrigo",
      onclick: chamar("assumir_abrigo", "Abrigo assumido. Só você o vê agora.") }));
  }
  if (!a.verificado) {
    // Verificar não se desfaz: pede um segundo toque, com o que muda escrito.
    const { botao, caixa } = comConfirmacao({ rotulo: "Verificar",
      aviso: "Verificado, o abrigo passa a buscar pessoas em todos os abrigos. Não dá para desfazer.",
      confirmar: "Confirmar verificação", fazer: chamar("verificar_abrigo", `${a.nome}: verificado`),
      classes: { abrir: "botao botao-primario", confirmar: "botao botao-primario", cancelar: "botao botao-neutro" } });
    acoes.append(botao);
    art.append(caixa);
  }
  return art;
}

// ---------- centros de distribuição (ADR 0013) ----------

// Cartão de um centro, no painel do Regional e na página do admin (que o vê sem `visao` e não assume).
function cartaoCentro(c, { msg, trocar }) {
  const url = `/brasil/centros/${c.id}`;
  const acoes = el("div", { class: "acoes" }, [
    el("a", { class: "botao botao-primario", href: `${url}/estoque`, texto: "Abrir estoque", "aria-label": `Abrir estoque: ${c.nome}` }),
    el("a", { class: "botao botao-neutro", href: `${url}/editar`, texto: "Editar", "aria-label": `Editar ${c.nome}` })]);
  if (c.visao && podeAssumir(c)) {
    acoes.append(el("button", { type: "button", class: "botao botao-secundario", texto: "Assumir este centro",
      "aria-label": `Assumir este centro: ${c.nome}`, onclick: async (e) => {
      e.target.disabled = true;
      const r = await acao("assumir_abrigo", { p: { abrigo_id: c.id } });
      if (!r.ok) { avisar(msg, r.erro); e.target.disabled = false; return; }
      avisar(msg, ""); trocar(r.dados); toast("Centro assumido. Os outros Regionais não o veem mais.");
    } }));
  }
  return el("article", { class: "cartao regional-abrigo", id: `centro-${c.id}`, tabindex: "-1" }, [
    el("div", { class: "abrigo-topo" }, [el("h3", { texto: c.nome }),
      !c.ativo && el("div", { class: "selos" }, [el("span", { class: "selo", texto: "Inativo" })])]),
    el("p", { class: "item-meta", texto: [c.municipio, c.uf].filter(Boolean).join(" · ") }),
    c.visao && el("p", { class: "regional-motivo", texto: textoVisao(c.visao) }),
    itens("Falta", c.necessidades),
    itens("Sobra", c.sobras),
    acoes,
  ]);
}

export function desenharCentros(caixa, centros, ctx = {}) {
  caixa.replaceChildren(...(centros.length ? centros.map((c) => cartaoCentro(c, ctx))
    : [el("p", { class: "dica", texto: "Nenhum centro ainda. Crie um para guardar e mandar o que sobra." })]));
}

// ---------- pedidos (ADR 0012) ----------

const DOADOR = "doador";

// "Mandar": de onde vem (outro abrigo ou centro com sobra, ou doador/órgão), quanto (começa no aberto; menos é envio parcial) e,
// do doador, o nome. Escolher um abrigo limita a quantidade à sobra dele (Q17). "Mandar" pede um segundo toque, como
// o Escalar (a sobra da origem cai na hora), com o envio inteiro escrito; vai o que a
// caixa mostrou. Os erros (422 e outros) aparecem na caixa; o 409 (o pedido mudou em outra tela) vai para
// mudou(erro). fechar() devolve o foco a quem abriu; enviado(pedido) é chamado depois que a API aceitou.
function formMandar(p, { abrigos, centros, rotulo, fechar, enviado, mudou }) {
  const origens = origensPossiveis(p, abrigos, centros);
  const origem = el("select", {}, [...origens.map((o) => el("option", { value: String(o.id),
    texto: `${o.nome} (sobram ${comUnidade(o.sobra, p.unidade)})` })), el("option", { value: DOADOR, texto: "Doador ou órgão" })]);
  const qtd = el("input", { type: "number", min: "0", step: "any", inputmode: "decimal", value: String(p.quantidade) });
  const nome = el("input", { maxlength: "200", autocomplete: "off", placeholder: "ex.: Defesa Civil de Canoas" });
  const campoNome = el("label", { class: "rotulo" }, ["Nome do doador ou órgão", nome]);
  const dica = el("p", { class: "dica", id: `mandar-dica-${p.id}` });
  const escolhida = () => origens.find((o) => String(o.id) === origem.value);
  const limite = () => escolhida()?.limite ?? p.quantidade;
  // Com a confirmação aberta, os campos e o "Cancelar" do formulário ficam travados: vai o que a caixa mostra.
  const cancelar = el("button", { type: "button", class: "botao botao-neutro", texto: "Cancelar", onclick: fechar });
  const travar = (sim) => { for (const c of [origem, qtd, nome]) c.disabled = sim; cancelar.hidden = sim; };
  let envio = null;
  const { botao: mandar, caixa: confirmacao } = comConfirmacao({ rotulo: "Mandar", tipo: "submit",
    aoAbrir: () => {
      const o = escolhida(), doador = nome.value.trim();
      envio = { quantidade: Number(qtd.value), origemNome: o ? o.centro || o.nome : doador,
        fonte: o ? fonteDe(o) : { tipo: DOADOR, nome: doador } };
      travar(true);
    },
    aoFechar: () => travar(false),
    aviso: () => textoConfirmarEnvio(p, envio.quantidade, envio.origemNome),
    confirmar: "Confirmar envio", fazendo: "Mandando…",
    fazer: async () => {
      const r = await acao("pedido_enviar", { p: { pedido_id: p.id }, corpo: { quantidade: envio.quantidade, fonte: envio.fonte } });
      if (r.status === 409) { await mudou(r.erro); return null; }
      if (!r.ok) return r.erro;
      await enviado(r.dados);
      return null;
    },
    classes: { abrir: "botao botao-primario", confirmar: "botao botao-primario", cancelar: "botao botao-neutro" },
    nomes: { confirmar: `Confirmar envio de ${p.item_nome} de ${p.abrigo_nome}` } });
  let dicaOrigem = "";
  const mudarOrigem = () => {
    const o = escolhida();
    campoNome.hidden = Boolean(o);
    qtd.max = String(limite());
    if (Number(qtd.value) > limite()) qtd.value = String(limite());
    dicaOrigem = o && o.limite < p.quantidade
      ? `${o.nome} tem ${comUnidade(o.sobra, p.unidade)} sobrando: dá para mandar até ${comUnidade(o.limite, p.unidade)}. O resto continua aberto.`
      : `Mandar menos que ${comUnidade(p.quantidade, p.unidade)} deixa o resto aberto.`;
  };
  // Com "Mandar" desligado, a dica diz o motivo e marca a entrada, mas só depois que a pessoa mexeu nela (digitou, ou
  // escolheu "Doador ou órgão" para o nome): o formulário não abre já acusando erro.
  const mexeu = { quantidade: false, nome: false };
  const marcarEntrada = (entrada, invalida) => {
    if (invalida) { entrada.setAttribute("aria-invalid", "true"); entrada.setAttribute("aria-describedby", dica.id); }
    else { entrada.removeAttribute("aria-invalid"); entrada.removeAttribute("aria-describedby"); }
  };
  const revalidar = () => {
    const falta = faltaParaMandar({ quantidade: qtd.value, limite: limite(), unidade: p.unidade, doador: !escolhida(),
      nome: nome.value });
    mandar.disabled = Boolean(falta);
    const mostrar = falta && mexeu[falta.campo] ? falta : null;
    dica.textContent = mostrar?.texto ?? dicaOrigem;
    marcarEntrada(qtd, mostrar?.campo === "quantidade");
    marcarEntrada(nome, mostrar?.campo === "nome");
  };
  origem.addEventListener("change", () => { if (!escolhida()) mexeu.nome = true; mudarOrigem(); revalidar(); });
  qtd.addEventListener("input", () => { mexeu.quantidade = true; revalidar(); });
  nome.addEventListener("input", () => { mexeu.nome = true; revalidar(); });
  const form = el("form", { class: "regional-mandar", "aria-label": rotulo }, [
    el("label", { class: "rotulo" }, ["De onde vem", origem]),
    el("label", { class: "rotulo" }, ["Quantidade", el("div", { class: "com-unidade" }, [qtd, el("span", { texto: p.unidade })])]),
    dica, campoNome,
    el("div", { class: "acoes" }, [mandar, cancelar]),
    confirmacao,
  ]);
  // Esc dentro da confirmação só fecha a confirmação (ela já marcou o evento).
  form.addEventListener("keydown", (e) => { if (e.key === "Escape" && !e.defaultPrevented) { e.preventDefault(); fechar(); } });
  form.addEventListener("submit", (e) => e.preventDefault());
  mudarOrigem();
  revalidar();
  return { form, primeiro: origem };
}

// "Cancelar envio" (ADR 0014): a caixa pede o motivo, e só o segundo toque cancela.
function cancelarEnvio(p, { depois, mudou, limparMudou }) {
  const motivo = el("textarea", { rows: "2", maxlength: "500" });
  const doAbrigo = `${p.item_nome} para ${p.abrigo_nome}`;
  const { botao, caixa } = comConfirmacao({ rotulo: "Cancelar envio", desistir: "Voltar",
    aviso: `${textoConfirmarCancelamento(p)} ${p.fonte_tipo === DOADOR ? "" : "A quantidade volta para a origem. "}O que ainda falta volta a ser pedido.`,
    confirmar: "Confirmar cancelamento", fazendo: "Cancelando…",
    fazer: async () => {
      const falta = faltaParaCancelar(motivo.value);
      if (falta) return falta;
      const r = await acao("pedido_cancelar", { p: { pedido_id: p.id }, corpo: { motivo: motivo.value } });
      if (r.status === 409) { await mudou(p, r.erro); return null; }
      if (!r.ok) return r.erro;
      await depois(p.id, `Envio cancelado: ${doAbrigo}`);
      return null;
    },
    classes: { abrir: "botao botao-secundario", confirmar: "botao botao-primario", cancelar: "botao botao-neutro" },
    nomes: { abrir: `Cancelar envio de ${doAbrigo}`, confirmar: `Confirmar cancelamento de ${doAbrigo}` } });
  caixa.querySelector(".acoes").before(el("label", { class: "rotulo" }, ["Motivo (fica no registro)", motivo]));
  botao.addEventListener("click", () => { limparMudou(); motivo.focus(); });
  motivo.addEventListener("input", () => caixa.querySelector("[role=alert]")?.remove());
  return [el("div", { class: "acoes" }, [botao]), caixa];
}

// Um pedido: prioridade, estado e o texto. Aberto e escalado ganham "Mandar"; o a caminho, "Cancelar envio"; só o aberto
// ganha "Escalar" (toque duplo, como o Verificar). depois(id, aviso) recarrega os pedidos e o painel e devolve o foco ao pedido;
// mudou(p, erro) faz o mesmo depois de um 409 e mostra o aviso acima dos pedidos do abrigo; abrir "Mandar" ou
// "Escalar" o tira (limparMudou).
function linhaPedido(p, { abrigos, centros, depois, mudou, limparMudou }) {
  const paraMandar = `Mandar ${p.item_nome} para ${p.abrigo_nome}`;
  const doAbrigo = `${p.item_nome} de ${p.abrigo_nome}`;
  const li = el("li", { class: "regional-pedido", id: `pedido-${p.id}`, tabindex: "-1" }, [
    el("div", { class: "selos" }, [
      p.prioridade && seloEstado(p.prioridade),
      el("span", { class: `selo pedido-${p.estado}`, texto: ESTADO[p.estado] })]),
    el("p", { texto: textoPedido(p) }),
  ]);
  if (p.estado === "a_caminho") { li.append(...cancelarEnvio(p, { depois, mudou, limparMudou })); return li; }
  const acoes = el("div", { class: "acoes" });
  const abrirMandar = el("button", { type: "button", class: "botao botao-primario", texto: "Mandar",
    "aria-label": paraMandar });
  let aberto = null;
  const fechar = () => { aberto?.remove(); aberto = null; acoes.hidden = false; abrirMandar.focus(); };
  abrirMandar.addEventListener("click", () => {
    const { form, primeiro } = formMandar(p, { abrigos, centros, rotulo: paraMandar, fechar,
      enviado: (novo) => depois(p.id, `A caminho: ${textoPedido(novo)}`), mudou: (erro) => mudou(p, erro) });
    limparMudou();
    aberto = form; acoes.hidden = true; li.append(form); primeiro.focus();
  });
  acoes.append(abrirMandar);
  li.append(acoes);
  if (p.estado === "aberto") {
    const { botao, caixa } = comConfirmacao({ rotulo: "Escalar",
      aviso: "O pedido vai para a Área. Não dá para desfazer; você ainda pode mandar depois.",
      confirmar: "Confirmar escalada", fazendo: "Escalando…",
      fazer: async () => {
        const r = await acao("pedido_escalar", { p: { pedido_id: p.id } });
        if (r.status === 409) { await mudou(p, r.erro); return null; }
        if (!r.ok) return r.erro;
        await depois(p.id, `${doAbrigo}: escalado para a Área`);
        return null;
      },
      classes: { abrir: "botao botao-secundario", confirmar: "botao botao-primario", cancelar: "botao botao-neutro" },
      nomes: { abrir: `Escalar ${doAbrigo}`, confirmar: `Confirmar escalada de ${doAbrigo}` } });
    botao.addEventListener("click", limparMudou);
    acoes.append(botao);
    li.append(caixa);
  }
  return li;
}

// Os pedidos por abrigo, na ordem de ordenarPedidos.
function desenharPedidos(caixa, pedidos, ctx) {
  if (!pedidos.length) {
    caixa.replaceChildren(el("p", { class: "dica", texto: "Nenhum pedido aberto ou a caminho nos seus abrigos." }));
    return;
  }
  const porAbrigo = new Map();
  for (const p of ordenarPedidos(pedidos)) {
    if (!porAbrigo.has(p.abrigo_id)) porAbrigo.set(p.abrigo_id, []);
    porAbrigo.get(p.abrigo_id).push(p);
  }
  caixa.replaceChildren(...[...porAbrigo.values()].map((lista) => el("article", { class: "cartao regional-abrigo" }, [
    el("h3", { texto: lista[0].abrigo_nome }),
    el("ul", { class: "regional-pedidos", id: `pedidos-abrigo-${lista[0].abrigo_id}` },
      lista.map((p) => linhaPedido(p, ctx)))])));
}

// Troca o conteúdo sem tirar a pessoa de onde está: o primeiro cartão à vista continua na mesma altura, e o foco volta ao
// mesmo botão do mesmo cartão (ou ao cartão; se ele sumiu, ao título da seção).
function semPular(desenhar) {
  const rolagem = document.querySelector(".rolagem"), topo = rolagem.getBoundingClientRect().top;
  const aVista = [...document.querySelectorAll(".regional-coluna :is(article, li)[id]")]
    .map((n) => ({ id: n.id, caixa: n.getBoundingClientRect() })).filter((x) => x.caixa.bottom > topo);
  const foco = document.activeElement, dono = foco.closest(".regional-coluna [id]"), secao = dono?.closest("section");
  const nome = (n) => n.getAttribute("aria-label") ?? n.textContent;
  const focado = nome(foco);
  desenhar();
  const ancora = aVista.find((x) => document.getElementById(x.id));
  if (ancora && rolagem.scrollTop > 0) {
    rolagem.scrollTop += document.getElementById(ancora.id).getBoundingClientRect().top - ancora.caixa.top;
  }
  if (!dono || foco.isConnected) return;
  const agora = document.getElementById(dono.id), titulo = secao.querySelector("h2");
  titulo.tabIndex = -1;
  const mesmo = agora && [...agora.querySelectorAll("a, button")].find((n) => nome(n) === focado);
  (mesmo ?? (agora?.hasAttribute("tabindex") ? agora : titulo)).focus({ preventScroll: true });
}

export function iniciarPainel(raiz, { msg, painel, mapa, pedidos, tituloPedidos, centros: caixaCentros, atualizacao }) {
  let abrigos = ordenarAbrigos(painel.abrigos);
  let centros = painel.centros ?? [];
  // Cada ação da pessoa muda a versão: uma recarga automática que saiu antes dela chega velha e é descartada.
  let versao = 0;
  const trocarCentro = (novo) => {
    versao += 1;
    centros = centros.map((c) => (c.id === novo.id ? novo : c));
    mostrarCentros();
    document.getElementById(`centro-${novo.id}`)?.focus();
  };
  const mostrarCentros = () => desenharCentros(caixaCentros, centros, { msg, trocar: trocarCentro });
  const desenhar = () => {
    if (!abrigos.length) {
      raiz.replaceChildren(el("p", { class: "dica", texto: painel.municipios.length
        ? "Nenhum abrigo nos seus municípios ainda. Abrigos novos aparecem aqui sozinhos."
        : "Escolha os municípios que você cobre para ver os abrigos deles." }));
      return;
    }
    raiz.replaceChildren(...abrigos.map((a) => cartao(a, { msg, trocar })));
  };
  // Depois de assumir ou verificar, a API devolve o abrigo como ele ficou. O cartão fica no mesmo lugar (a lista não
  // pula embaixo do dedo); a ordem nova vale na próxima visita. O marcador do mapa acompanha o selo.
  let marcar = () => {};
  const trocar = (novo) => {
    versao += 1;
    abrigos = abrigos.map((a) => (a.id === novo.id ? novo : a));
    desenhar();
    marcar(abrigos, centros);
    document.getElementById(`abrigo-${novo.id}`)?.focus();
  };
  desenhar();
  mostrarCentros();
  if (mapa) montarMapa(mapa).then((f) => { if (f) { marcar = f; marcar(abrigos, centros); } });
  if (!pedidos) return;
  // Os pedidos vêm pela ação, não embutidos. Depois de mandar ou escalar, os pedidos e o painel vêm de novo juntos:
  // um envio muda a sobra da origem (Q19). Os cartões dos abrigos ficam no mesmo lugar. Se os pedidos não vêm, o aviso
  // e "Tentar de novo" ficam no lugar da lista e o foco vai para o título da seção (também depois de tentar de novo).
  const tentarDeNovo = async (e) => {
    e.target.disabled = true;
    if (await recarregar()) tituloPedidos.focus();
  };
  const mostrarPedidos = (rp) => {
    if (!rp.ok) {
      pedidos.replaceChildren(el("p", { class: "aviso", role: "alert", texto: "Não deu para carregar os pedidos. Recarregue a página." }),
        el("div", { class: "acoes" }, [el("button", { type: "button", class: "botao botao-secundario", texto: "Tentar de novo",
          onclick: tentarDeNovo })]));
      return false;
    }
    desenharPedidos(pedidos, rp.dados, { abrigos, centros, depois, mudou, limparMudou });
    return true;
  };
  const buscar = () => Promise.all([acao("pedidos_regional"), acao("painel_regional")]);
  const mostrarPainel = (dados) => {
    abrigos = juntarLugares(abrigos, dados.abrigos, ordenarAbrigos);
    centros = juntarLugares(centros, dados.centros);
    desenhar();
    mostrarCentros();
    marcar(abrigos, centros);
    for (const [secao, lista] of [[raiz, abrigos], [caixaCentros, centros]]) {
      const titulo = secao.closest("section").querySelector("h2");
      titulo.textContent = titulo.textContent.replace(/\(\d+\)/, `(${lista.length})`);
    }
  };
  const recarregar = async () => {
    versao += 1;
    const [rp, rpa] = await buscar();
    if (rpa.ok) mostrarPainel(rpa.dados);
    if (rp.ok && rpa.ok) atualizador?.carregou();
    if (mostrarPedidos(rp)) return true;
    tituloPedidos.focus();
    return false;
  };
  const depois = async (id, aviso) => {
    toast(aviso);
    avisar(msg, "");
    if (await recarregar()) (document.getElementById(`pedido-${id}`) ?? tituloPedidos).focus();  // o cancelado sai da lista
  };
  // 409: a linha estava velha (outra tela mandou ou escalou). Com a lista nova, o aviso (qual pedido e a frase da API)
  // fica logo acima dos pedidos do abrigo (ou no topo da seção, se o abrigo ficou sem pedidos), com o foco nele; o
  // próximo desenho ou abrir "Mandar" ou "Escalar" o tira.
  const limparMudou = () => pedidos.querySelector(".pedido-mudou")?.remove();
  const mudou = async (p, erro) => {
    avisar(msg, "");
    if (!(await recarregar())) return;
    const aviso = el("p", { class: "aviso info pedido-mudou", tabindex: "-1", texto: avisoMudou(p, erro) });
    const lista = document.getElementById(`pedidos-abrigo-${p.abrigo_id}`);
    if (lista) lista.before(aviso); else pedidos.prepend(aviso);
    aviso.focus();
  };
  acao("pedidos_regional").then(mostrarPedidos);
  const atualizador = atualizacao ? atualizarSozinho() : null;

  // A cada minuto com a aba visível, e no botão "Atualizar". Sem novidade, nada é redesenhado. Com um formulário aberto
  // nada recarrega, para não apagar o que a pessoa digitou (o botão diz isso); aberto enquanto a resposta vinha, ou com
  // uma ação feita nesse meio-tempo, a resposta é descartada.
  function atualizarSozinho() {
    const { linha, texto, aviso, botao, entrar } = atualizacao;
    let pediu = false;  // a última recarga foi pelo botão: só nela o leitor de tela ouve que deu certo
    const coluna = raiz.closest(".regional-coluna");
    const ocupado = () => Boolean(coluna.querySelector("form, .regional-confirmar:not([hidden]), .pedido-mudou:focus"));
    let visto = "";
    const atualizador = criarAtualizador({ ocupado, visivel: () => document.visibilityState === "visible", agora: () => Date.now(),
      recarregar: async (pedida) => {
        pediu = pedida;
        const antes = versao;
        const [rp, rpa] = await buscar();
        if ([rp, rpa].some((r) => r.status === 401 || r.status === 403)) return "sair";
        if (versao !== antes || ocupado()) { pediu = false; return "adiado"; }
        if (!rp.ok || !rpa.ok) return "falhou";
        const chegou = JSON.stringify([versao, rp.dados, rpa.dados]);
        if (chegou !== visto) semPular(() => { mostrarPainel(rpa.dados); mostrarPedidos(rp); });
        visto = chegou;
        return "ok";
      },
      mudou: () => pintar() });
    function pintar() {
      const e = atualizador.estado();
      texto.textContent = e.texto;
      const anuncio = e.parado || e.falhou ? e.texto.replace(/^Atualizado[^.]*\. /, "")
        : pediu && !e.carregando ? "Painel atualizado" : "";
      if (aviso.textContent !== anuncio) aviso.textContent = anuncio;
      botao.textContent = pediu && e.carregando ? "Atualizando…" : "Atualizar";
      linha.classList.toggle("presa", e.parado || e.falhou);
      entrar.hidden = !e.parado;
      if (e.parado && document.activeElement === botao) entrar.focus();
      botao.hidden = e.parado;
    }
    botao.addEventListener("click", () => {
      if (ocupado()) { toast("Termine ou cancele o que está aberto para atualizar."); return; }
      pediu = true;
      atualizador.jaAgora();
    });
    document.addEventListener("visibilitychange", () => { atualizador.voltou(); pintar(); });
    setInterval(() => { atualizador.passou(); pintar(); }, 5000);
    return atualizador;
  }
}

// O mapa do painel não sai do `fundo`, a caixa até onde a API mandou a malha (vizinhos em volta da cobertura): arrastar e
// afastar param na borda, sem chegar a uma área sem os limites dos municípios. Sem `fundo` (API antiga), a própria vista.
// Mais perto que ZOOM_MAXIMO_REGIONAL os limites simplificados da malha já não ajudam.
export const ZOOM_MAXIMO_REGIONAL = 13;
export const opcoesMapaRegional = ({ limites, fundo }) =>
  ({ zoomSnap: 0.5, maxZoom: ZOOM_MAXIMO_REGIONAL, maxBounds: fundo ?? limites, maxBoundsViscosity: 1 });

const iconeAbrigo = (verificado) => L.divIcon({ className: verificado ? "marca-abrigo" : "marca-abrigo nv", iconSize: [22, 22] });

const iconeCentro = () => L.divIcon({ className: "marca-centro", iconSize: [22, 22] });

// Devolve a função que põe no mapa os abrigos e centros da vez: cria, muda e tira marcadores. Sem mapa, nada.
async function montarMapa(caixa) {
  const r = await acao("mapa_regional");
  if (!r.ok || !window.L || !r.dados.limites) {
    caixa.replaceChildren(el("p", { class: "dica", texto: r.ok ? (r.dados.limites ? "Não foi possível carregar o mapa." : "Sem municípios ainda.") : r.erro }));
    return;
  }
  caixa.replaceChildren();
  // a cobertura no verde do tema (o laranja é das crises); os vizinhos, na malha neutra do Mapa
  const ler = () => ({ ...lerCores(), mun: css("--verde-suave"), munTraco: css("--verde") });
  let cores = ler(), coresVizinhos = lerCores();
  const fundo = r.dados.fundo ?? r.dados.limites;
  const mapa = L.map(caixa, { ...opcoesMapaRegional(r.dados), ...opcoesDeToque() }).fitBounds(r.dados.limites);
  // afastar só até a malha encher a tela: além disso sobraria borda vazia
  mapa.setMinZoom(Math.min(mapa.getBoundsZoom(fundo, true), mapa.getZoom()));
  avisarDoisDedos(mapa);
  mapa.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>').addAttribution("IBGE");
  const vizinhos = r.dados.vizinhos ? camadaMunicipios(r.dados.vizinhos, () => coresVizinhos).addTo(mapa) : null;
  const mun = camadaMunicipios(r.dados.municipios, () => cores).addTo(mapa);
  const ufs = camadaUfs(r.dados.estados, () => cores).addTo(mapa);
  const marcadores = new Map();  // id do cartão → marcador
  const marcar = (m, icon, cartao) => {
    const atual = marcadores.get(cartao);
    if (atual) {
      Object.assign(atual.options, { title: m.rotulo, alt: m.rotulo });
      atual.setLatLng([m.lat, m.lon]).setIcon(icon).setTooltipContent(textoSeguro(m.rotulo));
      return;
    }
    marcadores.set(cartao, L.marker([m.lat, m.lon], { icon, title: m.rotulo, alt: m.rotulo })
      .bindTooltip(textoSeguro(m.rotulo), { direction: "top", offset: [0, -8] })
      .on("click", () => { const c = document.getElementById(cartao); c?.scrollIntoView({ block: "center" }); c?.focus({ preventScroll: true }); })
      .addTo(mapa));
  };
  document.addEventListener("br:tema", () => {
    cores = ler();
    coresVizinhos = lerCores();
    vizinhos?.setStyle(() => estiloMun(coresVizinhos));
    mun.setStyle(() => estiloMun(cores));
    ufs.setStyle({ color: cores.uf });
  });
  return (abrigos, centros) => {
    const pontos = [...marcasAbrigos(abrigos).map((m) => [m, iconeAbrigo(m.verificado), `abrigo-${m.id}`]),
      ...centros.map((c) => [{ ...c, rotulo: `Centro de distribuição: ${c.nome}` }, iconeCentro(), `centro-${c.id}`])];
    const ficam = new Set(pontos.map(([, , cartao]) => cartao));
    for (const [cartao, marcador] of marcadores) if (!ficam.has(cartao)) { marcador.remove(); marcadores.delete(cartao); }
    for (const ponto of pontos) marcar(...ponto);
  };
}

// ---------- municípios ----------

export function iniciarMunicipios(raiz, { msg, cobertos, painelUrl }) {
  let lista = [...cobertos].sort(porNome);
  const chips = el("ul", { class: "chips regional-cobertos", "aria-label": "Municípios que você cobre" });
  const vazio = el("p", { class: "dica", texto: "Nenhum município ainda." });
  const contagem = el("p", { class: "dica", "aria-live": "polite" });
  const busca = el("input", { type: "search", maxlength: "80", autocomplete: "off", placeholder: "ex.: Canoas", "aria-controls": "sugestoes" });
  const sugestoes = el("ul", { class: "regional-sugestoes", id: "sugestoes", "aria-label": "Municípios encontrados" });
  const salvar = el("button", { type: "button", class: "botao botao-primario", texto: "Salvar municípios" });
  // Ficar sem município esvazia o painel: pede um segundo toque, como verificar.
  const semNenhum = el("p", { class: "dica", hidden: true, texto: "Sem municípios, seu painel fica vazio. Toque de novo para confirmar." });
  let achados = [], confirmarVazio = false;

  const desenharSugestoes = () => {
    sugestoes.replaceChildren(...(achados === null ? [el("li", { class: "dica", texto: "Nenhum município com esse nome." })]
      : achados.map((m) => el("li", {}, [el("button", { type: "button", class: "botao botao-neutro",
        disabled: lista.some((x) => x.id === m.id) || lista.length >= MAXIMO_MUNICIPIOS, texto: `${m.nome} · ${m.uf}`,
        onclick: () => { mudar(incluirMunicipio(lista, m)); busca.value = ""; achados = []; desenharSugestoes(); busca.focus(); } })]))));
  };
  const desenharLista = () => {
    chips.replaceChildren(...lista.map((m) => el("li", { class: "chip" }, [`${m.nome} · ${m.uf}`,
      el("button", { type: "button", "aria-label": `Tirar ${m.nome}`, texto: "×", onclick: () => { mudar(tirarMunicipio(lista, m.id)); busca.focus(); } })])));
    vazio.hidden = lista.length > 0;
    contagem.textContent = lista.length >= MAXIMO_MUNICIPIOS ? `Limite de ${MAXIMO_MUNICIPIOS} municípios.` : `${lista.length} de até ${MAXIMO_MUNICIPIOS}.`;
  };
  const mudar = (nova) => {
    lista = nova; confirmarVazio = false; semNenhum.hidden = true;
    desenharLista(); desenharSugestoes();
  };
  let pedido = 0, espera;
  const procurar = async () => {
    const meu = ++pedido, q = busca.value.trim();
    if (q.length < 2) { achados = []; desenharSugestoes(); return; }
    const r = await acao("buscar_municipios", { q: { q } });
    if (meu !== pedido) return;  // chegou depois de outra busca
    if (!r.ok) { avisar(msg, r.erro); return; }
    avisar(msg, "");
    achados = r.dados.length ? r.dados : null;
    desenharSugestoes();
  };
  busca.addEventListener("input", () => { clearTimeout(espera); espera = setTimeout(procurar, 250); });
  salvar.addEventListener("click", async () => {
    if (!lista.length && !confirmarVazio) { confirmarVazio = true; semNenhum.hidden = false; return; }
    salvar.disabled = true;
    const r = await acao("salvar_municipios", { corpo: { municipios: lista.map((m) => m.id) } });
    if (!r.ok) { avisar(msg, r.erro); salvar.disabled = false; return; }
    location.href = `${painelUrl}?salvo=1`;
  });
  raiz.replaceChildren(
    el("section", { class: "cartao", "aria-labelledby": "t-busca" }, [
      el("h2", { id: "t-busca", texto: "Incluir município" }),
      el("label", { class: "rotulo" }, ["Nome do município", busca]), sugestoes]),
    el("section", { class: "cartao", "aria-labelledby": "t-cobertos" }, [
      el("h2", { id: "t-cobertos", texto: "Você cobre" }), vazio, chips, contagem,
      el("p", { class: "dica", texto: "Todo abrigo desses municípios aparece no seu painel, inclusive os novos. Se outro Regional cobrir o mesmo município, os dois veem os abrigos até um assumir." }),
      semNenhum, el("div", { class: "acoes" }, [salvar])]));
  desenharLista();
}
