// Dash Brasil — Gestor Regional (ADR 0011): o painel (mapa da cobertura, os pedidos e os abrigos que ele vê) e a
// escolha dos municípios. A API decide quem vê o quê; aqui só se desenha. Pessoas só em contagem, nunca nomes.
import { el, acao, avisar, textoSeguro, toast, textoItem, seloEstado, comConfirmacao, comUnidade, porNome, erroPerto,
  executar, lerNumero, protegerSaida } from "./cliente.js";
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

// Onde fica o lugar: o endereço sem o município (e a UF) repetidos no fim, como o sem_municipio do Meu abrigo, e depois
// "Município · UF". Sem endereço (o abrigo sensível sem aprovação já vem sem), só "Município · UF".
const escaparRegex = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
export function textoLocal({ endereco, municipio, uf } = {}) {
  let e = String(endereco ?? "").trim();
  if (municipio) {
    const sufixo = uf ? `(\\s*[,/–—-]\\s*${escaparRegex(uf)})?` : "";
    e = e.replace(new RegExp(`(^|[\\s,/·–—-]+)${escaparRegex(municipio)}${sufixo}\\s*$`, "iu"), "").trim();
  }
  return [e, municipio, uf].filter(Boolean).join(" · ");
}

// Pontos para o mapa, só dos abrigos com local. O rótulo (tooltip e nome do marcador) traz o endereço.
export const marcasAbrigos = (abrigos) =>
  abrigos.filter((a) => a.lat != null && a.lon != null).map((a) => ({ id: a.id, lat: a.lat, lon: a.lon,
    rotulo: [a.nome, textoLocal(a)].filter(Boolean).join(" · "), verificado: a.verificado }));

// Lista de municípios cobertos: incluir sem repetir (em ordem de nome), tirar pelo id.
export const incluirMunicipio = (lista, m) => (lista.some((x) => x.id === m.id) ? lista : [...lista, m].sort(porNome));
export const tirarMunicipio = (lista, id) => lista.filter((x) => x.id !== id);
export const MAXIMO_MUNICIPIOS = 200;  // o mesmo limite da API (cobertura.MUNICIPIOS_POR_REGIONAL)

const nomeUf = (m) => `${m.nome} · ${m.uf}`;

// "Você cobre ..." no topo do painel, o mesmo texto do regional_painel.html. Até MUNICIPIOS_NA_FRASE nomes, a frase; mais
// que isso, só a conta (a lista vai num <details> logo depois).
export const MUNICIPIOS_NA_FRASE = 8;
export function textoCobre(municipios) {
  if (!municipios.length) return "Você ainda não escolheu municípios.";
  if (municipios.length > MUNICIPIOS_NA_FRASE) return `Você cobre ${num.format(municipios.length)} municípios:`;
  const nomes = municipios.map(nomeUf);
  return `Você cobre ${nomes.length > 1 ? `${nomes.slice(0, -1).join(", ")} e ${nomes.at(-1)}` : nomes[0]}.`;
}

// A seção Abrigos vazia: com municípios, não afirma que não há abrigo neles (pode haver um que outro Regional assumiu).
export const textoSemAbrigos = (municipios) => (municipios.length
  ? "Nenhum abrigo na sua visão agora. Abrigos novos aparecem aqui sozinhos."
  : "Escolha os municípios que você cobre para ver os abrigos deles.");

function desenharCobre(caixa, municipios) {
  if (municipios.length <= MUNICIPIOS_NA_FRASE) { caixa.textContent = textoCobre(municipios); return; }
  caixa.replaceChildren(`${textoCobre(municipios)} `, el("details", {}, [el("summary", { texto: "Ver a lista" }),
    el("p", { texto: municipios.map(nomeUf).join(", ") })]));
}

const idsDe = (municipios) => municipios.map((m) => m.id).sort((a, b) => a - b).join(",");

// ---------- painel ----------

function itens(titulo, lista) {
  return lista.length > 0 && el("div", { class: "regional-itens" }, [
    el("h4", { texto: titulo }),
    el("ul", {}, lista.map((x) => el("li", {}, [seloEstado(x.status), ` ${textoItem(x)}`]))),
  ]);
}

// Cartão de um abrigo. trocar(abrigo): redesenha com o abrigo que a API devolveu depois de assumir ou verificar.
// saiu(): o abrigo saiu da visão no meio da ação (404: outro Regional assumiu, ou ele deixou a cobertura), e o painel
// vem de novo. O erro de Assumir fica no cartão; o de Verificar, na caixa da confirmação.
export function cartao(a, { msg, trocar, saiu }) {
  const acoes = el("div", { class: "acoes" });
  const art = el("article", { class: "cartao regional-abrigo", id: `abrigo-${a.id}`, tabindex: "-1" }, [
    el("div", { class: "abrigo-topo" }, [
      el("h3", { texto: a.nome }),
      el("div", { class: "selos" }, [
        a.verificado ? el("span", { class: "selo verificada", texto: "Verificado" }) : el("span", { class: "selo selo-nv", texto: "Não verificado" }),
        a.sensivel && el("span", { class: "selo", texto: "Sensível" }),
        !a.ativo && el("span", { class: "selo", texto: "Inativo" })])]),
    el("p", { class: "item-meta", texto: textoLocal(a) }),
    el("p", { class: "regional-motivo", texto: textoVisao(a.visao) }),
    el("p", { class: "regional-lotacao" }, [el("b", { texto: `${num.format(a.presentes)} / ${num.format(a.capacidade)}` }), " pessoas presentes"]),
    itens("Falta", a.necessidades),
    itens("Sobra", a.sobras),
    acoes,
  ]);
  if (podeAssumir(a)) {
    const assumir = el("button", { type: "button", class: "botao botao-secundario", texto: "Assumir este abrigo" });
    assumir.addEventListener("click", async () => {
      const r = await executar(assumir, "assumir_abrigo", { p: { abrigo_id: a.id } }, { perto: acoes, msg });
      if (r.ok) { trocar(r.dados); toast("Abrigo assumido. Só você o vê agora."); } else if (r.status === 404) await saiu?.();
    });
    acoes.append(assumir);
  }
  if (!a.verificado) {
    // Verificar não se desfaz: pede um segundo toque, com o que muda escrito.
    const { botao, caixa } = comConfirmacao({ rotulo: "Verificar",
      aviso: "Verificado, o abrigo passa a buscar pessoas em todos os abrigos. Não dá para desfazer.",
      confirmar: "Confirmar verificação",
      fazer: async () => {
        const r = await acao("verificar_abrigo", { p: { abrigo_id: a.id } });
        if (r.ok) { avisar(msg, ""); trocar(r.dados); toast(`${a.nome}: verificado`); return null; }
        if (r.status === 404) { await saiu?.(); return null; }
        return r.erro;
      },
      classes: { abrir: "botao botao-primario", confirmar: "botao botao-primario", cancelar: "botao botao-neutro" } });
    acoes.append(botao);
    art.append(caixa);
  }
  return art;
}

// ---------- centros de distribuição (ADR 0013) ----------

// Cartão de um centro, no painel do Regional e na página do admin (que o vê sem `visao` e não assume).
function cartaoCentro(c, { msg, trocar, saiu }) {
  const url = `/brasil/centros/${c.id}`;
  const acoes = el("div", { class: "acoes" }, [
    el("a", { class: "botao botao-primario", href: `${url}/estoque`, texto: "Abrir estoque", "aria-label": `Abrir estoque: ${c.nome}` }),
    el("a", { class: "botao botao-neutro", href: `${url}/editar`, texto: "Editar", "aria-label": `Editar ${c.nome}` })]);
  if (c.visao && podeAssumir(c)) {
    const assumir = el("button", { type: "button", class: "botao botao-secundario", texto: "Assumir este centro",
      "aria-label": `Assumir este centro: ${c.nome}` });
    assumir.addEventListener("click", async () => {
      const r = await executar(assumir, "assumir_abrigo", { p: { abrigo_id: c.id } }, { perto: acoes, msg });
      if (r.ok) { trocar(r.dados); toast("Centro assumido. Os outros Regionais não o veem mais."); } else if (r.status === 404) await saiu?.();
    });
    acoes.append(assumir);
  }
  return el("article", { class: "cartao regional-abrigo", id: `centro-${c.id}`, tabindex: "-1" }, [
    el("div", { class: "abrigo-topo" }, [el("h3", { texto: c.nome }),
      !c.ativo && el("div", { class: "selos" }, [el("span", { class: "selo", texto: "Inativo" })])]),
    el("p", { class: "item-meta", texto: textoLocal(c) }),
    c.visao && el("p", { class: "regional-motivo", texto: textoVisao(c.visao) }),
    itens("Falta", c.necessidades),
    itens("Sobra", c.sobras),
    acoes,
  ]);
}

// Os erros de ação (erroPerto) que ficaram nos cartões, como o de um Assumir que falhou.
export const errosNosCartoes = (...caixas) => caixas.flatMap((c) => [...(c?.querySelectorAll("[data-erro-perto]") ?? [])]);

export function desenharCentros(caixa, centros, ctx = {}) {
  caixa.replaceChildren(...(centros.length ? centros.map((c) => cartaoCentro(c, ctx))
    : [el("p", { class: "dica", texto: "Nenhum centro ainda. Crie um para guardar e mandar o que sobra." })]));
}

// ---------- pedidos (ADR 0012) ----------

const DOADOR = "doador";
export const DICA_NUMERO = "Use só números; vírgula para decimais.";
export const ENVIO_INCERTO = "Não deu para saber se o envio saiu. Confira a lista antes de mandar de novo.";

// 404 numa ação do pedido: ele saiu da visão (outro Regional assumiu o abrigo, ou ele deixou a cobertura).
export const avisoSaiu = (p) =>
  `${p.item_nome} de ${p.abrigo_nome}: o pedido saiu da sua lista. Outro Regional assumiu o abrigo, ou ele deixou a sua cobertura.`;

// O que falta para "Mandar", a partir do texto do campo (em português: "1.200" é mil e duzentos). Texto que não é
// número dá a dica; vazio, "Informe a quantidade."; o resto é a regra de faltaParaMandar.
export function faltaNoEnvio(texto, { limite, unidade, doador, nome }) {
  const t = String(texto ?? "").trim();
  const quantidade = lerNumero(t);
  if (t && quantidade === null) return { campo: "quantidade", texto: DICA_NUMERO };
  return faltaParaMandar({ quantidade, limite, unidade, doador, nome });
}

// O "Mandar" que falhou: sem resposta ou com erro do servidor (r.talvezGravado, de acao()), o envio pode ter saído, e
// mandar de novo duplicaria. Aí a tela não reabre o "Confirmar envio": recarrega a lista e pede para conferir.
export const aposFalhaDoMandar = (r) => (r.talvezGravado ? { conferir: true, texto: ENVIO_INCERTO } : { conferir: false, texto: r.erro });

// Número no campo de quantidade, como a pessoa digitaria (vírgula decimal, sem ponto de milhar).
const paraCampo = (n) => String(n).replace(".", ",");

// "Mandar": de onde vem (outro abrigo ou centro com sobra, ou doador/órgão), quanto (começa no aberto; menos é envio parcial) e,
// do doador, o nome. Escolher um abrigo limita a quantidade à sobra dele (Q17). "Mandar" pede um segundo toque, como
// o Escalar (a sobra da origem cai na hora), com o envio inteiro escrito; vai o que a
// caixa mostrou. Os erros (422 e outros) aparecem na caixa; o 409 (o pedido mudou em outra tela), o 404 (o pedido saiu
// da visão) e a falha sem resposta (o envio pode ter saído) vão para mudou(texto), que recarrega a lista.
// fechar() devolve o foco a quem abriu; enviado(pedido) é chamado depois que a API aceitou.
function formMandar(p, { abrigos, centros, rotulo, fechar, enviado, mudou }) {
  const origens = origensPossiveis(p, abrigos, centros);
  const origem = el("select", {}, [...origens.map((o) => el("option", { value: String(o.id),
    texto: `${o.nome} (sobram ${comUnidade(o.sobra, p.unidade)})` })), el("option", { value: DOADOR, texto: "Doador ou órgão" })]);
  // texto, não number: no number o navegador lê "1.200" como 1,2
  const qtd = el("input", { type: "text", inputmode: "decimal", autocomplete: "off", value: paraCampo(p.quantidade) });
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
      envio = { quantidade: lerNumero(qtd.value), origemNome: o ? o.centro || o.nome : doador,
        fonte: o ? fonteDe(o) : { tipo: DOADOR, nome: doador } };
      travar(true);
    },
    aoFechar: () => travar(false),
    aviso: () => textoConfirmarEnvio(p, envio.quantidade, envio.origemNome),
    confirmar: "Confirmar envio", fazendo: "Mandando…",
    fazer: async () => {
      const r = await acao("pedido_enviar", { p: { pedido_id: p.id }, corpo: { quantidade: envio.quantidade, fonte: envio.fonte } });
      if (r.ok) { await enviado(r.dados); return null; }
      if (r.status === 409) { await mudou(avisoMudou(p, r.erro)); return null; }
      if (r.status === 404) { await mudou(avisoSaiu(p)); return null; }
      const falha = aposFalhaDoMandar(r);
      if (falha.conferir) { await mudou(falha.texto); return null; }
      return falha.texto;
    },
    classes: { abrir: "botao botao-primario", confirmar: "botao botao-primario", cancelar: "botao botao-neutro" },
    nomes: { confirmar: `Confirmar envio de ${p.item_nome} de ${p.abrigo_nome}` } });
  let dicaOrigem = "";
  const mudarOrigem = () => {
    const o = escolhida();
    campoNome.hidden = Boolean(o);
    const n = lerNumero(qtd.value);
    if (n !== null && n > limite()) qtd.value = paraCampo(limite());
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
    const falta = faltaNoEnvio(qtd.value, { limite: limite(), unidade: p.unidade, doador: !escolhida(), nome: nome.value });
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
      if (r.status === 409) { await mudou(p, avisoMudou(p, r.erro)); return null; }
      if (r.status === 404) { await mudou(p, avisoSaiu(p)); return null; }
      if (!r.ok) return r.erro;
      await depois(p.id, `Envio cancelado: ${doAbrigo}`, p.abrigo_id);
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
// ganha "Escalar" (toque duplo, como o Verificar). depois(id, aviso, abrigoId) recarrega os pedidos e o painel e devolve o
// foco ao pedido (ou à lista do abrigo); mudou(p, texto) faz o mesmo depois de um 409, de um 404 ou de um envio incerto e
// mostra o texto acima dos pedidos do abrigo; abrir "Mandar" ou "Escalar" o tira (limparMudou).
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
      enviado: (novo) => depois(p.id, `A caminho: ${textoPedido(novo)}`, p.abrigo_id), mudou: (texto) => mudou(p, texto) });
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
        if (r.status === 409) { await mudou(p, avisoMudou(p, r.erro)); return null; }
        if (r.status === 404) { await mudou(p, avisoSaiu(p)); return null; }
        if (!r.ok) return r.erro;
        await depois(p.id, `${doAbrigo}: escalado para a Área`, p.abrigo_id);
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

// cobre: o elemento do "Você cobre ..." (o painel o reescreve quando a cobertura muda em outra tela).
export function iniciarPainel(raiz, { msg, painel, mapa, pedidos, tituloPedidos, centros: caixaCentros, atualizacao, cobre }) {
  let abrigos = ordenarAbrigos(painel.abrigos);
  let centros = painel.centros ?? [];
  let municipios = painel.municipios ?? [];
  // Cada ação da pessoa muda a versão: uma recarga automática que saiu antes dela chega velha e é descartada.
  let versao = 0;
  // O retrato da última resposta desenhada: a recarga sem novidade não redesenha. O da carga é o do painel embutido (o
  // mesmo JSON, de chaves ordenadas, que painel_regional devolve) com os pedidos que vierem.
  let visto = "";
  const retratoDaCarga = JSON.stringify(painel);
  const trocarCentro = (novo) => {
    versao += 1;
    centros = centros.map((c) => (c.id === novo.id ? novo : c));
    mostrarCentros();
    document.getElementById(`centro-${novo.id}`)?.focus();
  };
  const mostrarCentros = () => desenharCentros(caixaCentros, centros, { msg, trocar: trocarCentro,
    saiu: () => saiu(caixaCentros, "Este centro saiu da sua lista: outro Regional assumiu ou ele deixou a sua cobertura.") });
  const desenhar = () => {
    if (!abrigos.length) {
      raiz.replaceChildren(el("p", { class: "dica", texto: textoSemAbrigos(municipios) }));
      return;
    }
    raiz.replaceChildren(...abrigos.map((a) => cartao(a, { msg, trocar,
      saiu: () => saiu(raiz, "Este abrigo saiu da sua lista: outro Regional assumiu ou ele deixou a sua cobertura.") })));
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

  // O mapa: montado na carga; de novo quando a cobertura muda (a malha é outra) e, se falhou, no "Tentar de novo" da
  // caixa ou na próxima recarga do painel. `geracao` descarta uma montagem que ficou velha no meio do caminho.
  let mapaAtual = null, geracao = 0, montando = false, mapaFalhou = false;
  const montar = async (foco = false) => {
    if (!mapa) return;
    const minha = ++geracao;
    montando = true;
    const m = await montarMapa(mapa, { vale: () => minha === geracao, tentarDeNovo: () => montar(true), foco });
    if (minha !== geracao) { if (m && m !== "falhou") m.remover(); return; }
    montando = false;
    mapaFalhou = m === "falhou";
    if (m && m !== "falhou") { mapaAtual = m; marcar = m.marcar; marcar(abrigos, centros); }
  };
  const remontar = () => {
    mapaAtual?.remover();
    mapaAtual = null;
    marcar = () => {};
    mapa?.replaceChildren(el("p", { class: "dica", texto: "Carregando o mapa…" }));
    montar();
  };

  // Painel que chegou: os lugares, o "Você cobre ..." e, se a cobertura mudou, o mapa (a malha nova).
  const mostrarPainel = (dados) => {
    abrigos = juntarLugares(abrigos, dados.abrigos, ordenarAbrigos);
    centros = juntarLugares(centros, dados.centros);
    const novos = dados.municipios ?? municipios;
    const coberturaMudou = idsDe(novos) !== idsDe(municipios);
    municipios = novos;
    if (cobre && coberturaMudou) desenharCobre(cobre, municipios);
    desenhar();
    mostrarCentros();
    marcar(abrigos, centros);
    for (const [secao, lista] of [[raiz, abrigos], [caixaCentros, centros]]) {
      const titulo = secao.closest("section").querySelector("h2");
      titulo.textContent = titulo.textContent.replace(/\(\d+\)/, `(${lista.length})`);
    }
    if (coberturaMudou && mapa) remontar();
    else if (mapaFalhou && !montando) montar();
  };

  // Os pedidos vêm pela ação, não embutidos. Depois de mandar ou escalar, os pedidos e o painel vêm de novo juntos:
  // um envio muda a sobra da origem (Q19). Os cartões dos abrigos ficam no mesmo lugar. Se os pedidos não vêm, o aviso
  // e "Tentar de novo" ficam no lugar da lista e o foco vai para o título da seção (também depois de tentar de novo).
  const tentarDeNovo = async (e) => {
    e.target.disabled = true;
    if (await recarregar()) tituloPedidos.focus();
  };
  const mostrarPedidos = (rp) => {
    if (!pedidos) return rp === null;
    if (!rp.ok) {
      pedidos.replaceChildren(el("p", { class: "aviso", role: "alert", texto: "Não deu para carregar os pedidos. Recarregue a página." }),
        el("div", { class: "acoes" }, [el("button", { type: "button", class: "botao botao-secundario", texto: "Tentar de novo",
          onclick: tentarDeNovo })]));
      return false;
    }
    desenharPedidos(pedidos, rp.dados, { abrigos, centros, depois, mudou, limparMudou });
    return true;
  };
  const buscar = () => Promise.all([pedidos ? acao("pedidos_regional") : null, acao("painel_regional")]);
  const recarregar = async () => {
    versao += 1;
    const [rp, rpa] = await buscar();
    if (rpa.ok) mostrarPainel(rpa.dados);
    if (!pedidos) return rpa.ok;
    if (rp.ok && rpa.ok) atualizador?.carregou();
    if (mostrarPedidos(rp)) return true;
    tituloPedidos.focus();
    return false;
  };
  // O lugar saiu da visão no meio de uma ação (404): o painel vem de novo, o aviso diz por quê e o foco vai para o título
  // da seção (o cartão sumiu).
  const saiu = async (secao, aviso) => {
    if (!(await recarregar())) return;
    toast(aviso);
    const titulo = secao.closest("section").querySelector("h2");
    titulo.tabIndex = -1;
    titulo.focus();
  };
  const depois = async (id, aviso, abrigoId) => {
    toast(aviso);
    avisar(msg, "");
    // o cancelado sai da lista: o foco fica na lista do abrigo (o pedido reaberto), não no título da seção
    if (await recarregar()) (document.getElementById(`pedido-${id}`) ?? document.querySelector(`#pedidos-abrigo-${abrigoId} > li`)
      ?? tituloPedidos).focus();
  };
  // A linha estava velha (409: outra tela mandou ou escalou; 404: o pedido saiu da visão) ou o envio pode ter saído sem
  // resposta. Com a lista nova, o texto fica logo acima dos pedidos do abrigo (ou no topo da seção, se o abrigo ficou
  // sem pedidos), com o foco nele; o próximo desenho ou abrir "Mandar" ou "Escalar" o tira. Sem a lista nova, só o aviso.
  const limparMudou = () => pedidos?.querySelector(".pedido-mudou")?.remove();
  const mudou = async (p, texto) => {
    avisar(msg, "");
    if (!(await recarregar())) { toast(texto); return; }
    const aviso = el("p", { class: "aviso info pedido-mudou", tabindex: "-1", texto });
    const lista = document.getElementById(`pedidos-abrigo-${p.abrigo_id}`);
    if (lista) lista.before(aviso); else pedidos.prepend(aviso);
    aviso.focus();
  };

  desenhar();
  mostrarCentros();
  montar();
  if (!pedidos) return;
  acao("pedidos_regional").then((rp) => {
    if (mostrarPedidos(rp)) visto = `[${versao},${JSON.stringify(rp.dados)},${retratoDaCarga}]`;
  });
  const atualizador = atualizacao ? atualizarSozinho() : null;

  // A cada minuto com a aba visível, e no botão "Atualizar". Sem novidade, nada é redesenhado. Com um formulário aberto
  // nada recarrega, para não apagar o que a pessoa digitou (o botão diz isso); aberto enquanto a resposta vinha, ou com
  // uma ação feita nesse meio-tempo, a resposta é descartada.
  function atualizarSozinho() {
    const { linha, texto, aviso, botao, entrar } = atualizacao;
    let pediu = false;  // a última recarga foi pelo botão: só nela o leitor de tela ouve que deu certo
    const coluna = raiz.closest(".regional-coluna");
    const ocupado = () => Boolean(coluna.querySelector("form, .regional-confirmar:not([hidden]), .pedido-mudou:focus"));
    const atualizador = criarAtualizador({ ocupado, visivel: () => document.visibilityState === "visible", agora: () => Date.now(),
      recarregar: async (pedida) => {
        pediu = pedida;
        const antes = versao;
        const [rp, rpa] = await buscar();
        if ([rp, rpa].some((r) => r.status === 401 || r.status === 403)) return "sair";
        if (versao !== antes || ocupado()) { pediu = false; return "adiado"; }
        if (!rp.ok || !rpa.ok) return "falhou";
        avisar(msg, "");  // um erro antigo do topo já não vale
        const chegou = JSON.stringify([versao, rp.dados, rpa.dados]);
        if (chegou !== visto) semPular(() => { mostrarPainel(rpa.dados); mostrarPedidos(rp); });
        else {
          // Sem novidade nada é redesenhado: o erro de um Assumir que falhou também já não vale e sai do cartão.
          const velhos = errosNosCartoes(raiz, caixaCentros);
          if (velhos.length) semPular(() => { for (const p of velhos) p.remove(); });
        }
        visto = chegou;
        return "ok";
      },
      mudou: () => pintar() });
    // A linha presa no topo empurra o mapa do desktop (sticky, brasil.css) para logo abaixo dela.
    const alturaPresa = () => document.documentElement.style.setProperty("--altura-presa",
      linha.classList.contains("presa") ? `${linha.offsetHeight}px` : "0px");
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
      alturaPresa();
    }
    window.addEventListener("resize", alturaPresa);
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
// O zoom máximo separa marcadores de abrigos a umas dezenas de metros um do outro (a malha é vetorial).
export const ZOOM_MAXIMO_REGIONAL = 16;
export const opcoesMapaRegional = ({ limites, fundo }) =>
  ({ zoomSnap: 0.5, maxZoom: ZOOM_MAXIMO_REGIONAL, maxBounds: fundo ?? limites, maxBoundsViscosity: 1 });

// A caixa [[sul, oeste], [norte, leste]] que contém o fundo e todos os pontos ({lat, lon}), com a margem da API em volta
// de cada ponto: um abrigo que chegou depois da carga, fora do fundo, continua alcançável no mapa.
const MARGEM_PONTO = 0.05;
export function caixaComPontos(fundo, pontos) {
  let [[sul, oeste], [norte, leste]] = fundo;
  for (const { lat, lon } of pontos) {
    sul = Math.min(sul, lat - MARGEM_PONTO); norte = Math.max(norte, lat + MARGEM_PONTO);
    oeste = Math.min(oeste, lon - MARGEM_PONTO); leste = Math.max(leste, lon + MARGEM_PONTO);
  }
  return [[sul, oeste], [norte, leste]];
}
const dentro = ([[sul, oeste], [norte, leste]], { lat, lon }) => lat >= sul && lat <= norte && lon >= oeste && lon <= leste;

const iconeAbrigo = (verificado) => L.divIcon({ className: verificado ? "marca-abrigo" : "marca-abrigo nv", iconSize: [22, 22] });

const iconeCentro = () => L.divIcon({ className: "marca-centro", iconSize: [22, 22] });

// Monta o mapa na caixa e devolve { marcar(abrigos, centros), remover() }: marcar cria, muda e tira marcadores. Sem
// municípios ou sem Leaflet, null; sem resposta da API, "falhou", com o erro e "Tentar de novo" na caixa. vale(): a
// montagem ainda é a que vale (uma mais nova não começou); se não, nada muda na caixa.
async function montarMapa(caixa, { vale = () => true, tentarDeNovo, foco = false } = {}) {
  const r = await acao("mapa_regional");
  if (!vale()) return null;
  if (!r.ok) {
    const botao = el("button", { type: "button", class: "botao botao-secundario", texto: "Tentar de novo" });
    botao.addEventListener("click", () => { botao.disabled = true; tentarDeNovo?.(); });
    caixa.replaceChildren(el("div", {}, [el("p", { class: "dica", texto: r.erro }), el("div", { class: "acoes" }, [botao])]));
    if (foco) botao.focus();
    return "falhou";
  }
  if (!window.L || !r.dados.limites) {
    caixa.replaceChildren(el("p", { class: "dica", texto: r.dados.limites ? "Não foi possível carregar o mapa." : "Sem municípios ainda." }));
    return null;
  }
  caixa.replaceChildren();
  // a cobertura no verde do tema (o laranja é das crises); os vizinhos, na malha neutra do Mapa
  const ler = () => ({ ...lerCores(), mun: css("--verde-suave"), munTraco: css("--verde") });
  let cores = ler(), coresVizinhos = lerCores();
  const limites = r.dados.limites;
  let fundo = r.dados.fundo ?? limites;
  const mapa = L.map(caixa, { ...opcoesMapaRegional(r.dados), ...opcoesDeToque() }).fitBounds(limites);
  // Afastar só até a malha encher a tela (além disso sobraria borda vazia), ou até caber a região, se ela não couber
  // nessa vista. De novo quando o mapa muda de tamanho (girar o celular) e quando o fundo cresce.
  const zoomMinimo = () => {
    mapa.options.minZoom = 0;  // getBoundsZoom não fica preso ao mínimo de antes
    mapa.setMinZoom(Math.min(mapa.getBoundsZoom(fundo, true), mapa.getBoundsZoom(limites)));
  };
  zoomMinimo();
  mapa.on("resize", zoomMinimo);
  avisarDoisDedos(mapa);
  mapa.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>').addAttribution("IBGE");
  const vizinhos = r.dados.vizinhos ? camadaMunicipios(r.dados.vizinhos, () => coresVizinhos).addTo(mapa) : null;
  const mun = camadaMunicipios(r.dados.municipios, () => cores).addTo(mapa);
  const ufs = camadaUfs(r.dados.estados, () => cores).addTo(mapa);
  const marcadores = new Map();  // id do cartão → marcador
  const marcarUm = (m, icon, cartao) => {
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
  const aoTema = () => {
    cores = ler();
    coresVizinhos = lerCores();
    vizinhos?.setStyle(() => estiloMun(coresVizinhos));
    mun.setStyle(() => estiloMun(cores));
    ufs.setStyle({ color: cores.uf });
  };
  document.addEventListener("br:tema", aoTema);
  if (foco) caixa.focus();
  return {
    marcar: (abrigos, centros) => {
      const pontos = [...marcasAbrigos(abrigos).map((m) => [m, iconeAbrigo(m.verificado), `abrigo-${m.id}`]),
        ...centros.filter((c) => c.lat != null && c.lon != null)
          .map((c) => [{ ...c, rotulo: `Centro de distribuição: ${c.nome}` }, iconeCentro(), `centro-${c.id}`])];
      const ficam = new Set(pontos.map(([, , cartao]) => cartao));
      for (const [cartao, marcador] of marcadores) if (!ficam.has(cartao)) { marcador.remove(); marcadores.delete(cartao); }
      for (const ponto of pontos) marcarUm(...ponto);
      // um lugar que chegou depois da carga, fora do fundo: a borda do mapa passa a alcançá-lo
      if (pontos.some(([m]) => !dentro(fundo, m))) {
        fundo = caixaComPontos(fundo, pontos.map(([m]) => m));
        mapa.setMaxBounds(fundo);
        zoomMinimo();
      }
    },
    remover: () => { document.removeEventListener("br:tema", aoTema); mapa.remove(); },
  };
}

// ---------- municípios ----------

// Os municípios que saem da cobertura ao salvar (estavam salvos e não estão na lista).
export const removidos = (cobertos, lista) => cobertos.filter((m) => !lista.some((x) => x.id === m.id));
// A lista na tela é outra que a salva (a ordem não conta).
export const mudou = (cobertos, lista) => idsDe(cobertos) !== idsDe(lista);
// Tirar um município revoga as aprovações dali (ADR 0011): a confirmação diz isso antes de salvar.
export const textoConfirmarCobertura = (tirados) => `Você vai tirar: ${tirados.map(nomeUf).join(", ")}. Os abrigos de proteção `
  + "aprovados para você ali deixam de aparecer, e pôr o município de volta não devolve a aprovação: só o admin aprova de novo.";
// Por que a sugestão está desligada: já está na lista, ou a lista chegou ao limite; null quando dá para incluir.
export function motivoSugestao(lista, m) {
  if (lista.some((x) => x.id === m.id)) return "ja_na_lista";
  return lista.length >= MAXIMO_MUNICIPIOS ? "limite" : null;
}
const SEM_NENHUM = "Sem municípios, seu painel fica vazio. Toque de novo para confirmar.";
const AVISO_LIMITE = `Limite de ${MAXIMO_MUNICIPIOS} municípios: tire um para incluir outro.`;

// Escreve numa região viva (role=status) que fica sempre na página: vazia, sai do fluxo (so-leitor).
const dizer = (p, texto) => {
  if (p.textContent !== texto) p.textContent = texto;
  p.className = texto ? "dica" : "so-leitor";
};

export function iniciarMunicipios(raiz, { msg, cobertos, painelUrl }) {
  const salvos = [...cobertos].sort(porNome);
  let lista = salvos;
  const titulo = el("h2", { id: "t-cobertos", tabindex: "-1", texto: "Você cobre" });
  const chips = el("ul", { class: "chips regional-cobertos", "aria-label": "Municípios que você cobre" });
  const vazio = el("p", { class: "dica", texto: "Nenhum município ainda." });
  const contagem = el("p", { class: "dica", "aria-live": "polite" });
  // Padrão combobox: o campo diz se há sugestões; elas são opções que o Tab alcança, e uma linha viva diz quantas vieram.
  const busca = el("input", { type: "search", maxlength: "80", autocomplete: "off", placeholder: "ex.: Canoas",
    role: "combobox", "aria-expanded": "false", "aria-autocomplete": "list", "aria-controls": "sugestoes" });
  const sugestoes = el("ul", { class: "regional-sugestoes", id: "sugestoes", role: "listbox", "aria-label": "Municípios encontrados" });
  const encontrados = el("p", { class: "so-leitor", role: "status" });
  const nenhum = el("p", { class: "dica", hidden: true, texto: "Nenhum município com esse nome." });
  const avisoLimite = el("p", { class: "dica", id: "limite-municipios", hidden: true, texto: AVISO_LIMITE });
  const salvar = el("button", { type: "button", class: "botao botao-primario", texto: "Salvar municípios" });
  // Ficar sem município esvazia o painel: pede um segundo toque, como verificar.
  const semNenhum = el("p", { class: "so-leitor", role: "status" });
  const pendente = el("p", { class: "so-leitor", role: "status" });
  const secaoBusca = el("section", { class: "cartao", "aria-labelledby": "t-busca" }, [
    el("h2", { id: "t-busca", texto: "Incluir município" }),
    el("label", { class: "rotulo" }, ["Nome do município", busca]), encontrados, nenhum, avisoLimite, sugestoes]);
  let achados = [], confirmarVazio = false;

  // Durante o salvar e com a confirmação aberta, a busca e os chips ficam travados: vai a lista que a tela mostra.
  let secaoLista, caixaConfirma;
  const travar = (sim) => { secaoBusca.inert = sim; chips.inert = sim; };
  const gravar = async () => {
    erroPerto(acoesSalvar, "");
    travar(true);
    secaoLista.setAttribute("aria-busy", "true");
    const r = await acao("salvar_municipios", { corpo: { municipios: lista.map((m) => m.id), antes: salvos.map((m) => m.id) } });
    if (r.ok) { liberarSaida(); location.href = `${painelUrl}?salvo=1`; return null; }
    secaoLista.removeAttribute("aria-busy");
    travar(!caixaConfirma.hidden);
    return r.erro;
  };
  // Tirar município revoga aprovações (ADR 0011): com algum tirado, o Salvar pede um segundo toque com isso escrito.
  const { botao: salvarTirando, caixa } = comConfirmacao({ rotulo: "Salvar municípios",
    aviso: () => `${textoConfirmarCobertura(removidos(salvos, lista))}${lista.length ? "" : " Sem municípios, seu painel fica vazio."}`,
    confirmar: "Confirmar e salvar", fazendo: "Salvando…", desistir: "Voltar", fazer: gravar,
    aoAbrir: () => { erroPerto(acoesSalvar, ""); travar(true); }, aoFechar: () => travar(false),
    classes: { abrir: "botao botao-primario", confirmar: "botao botao-primario", cancelar: "botao botao-neutro" } });
  caixaConfirma = caixa;
  const acoesSalvar = el("div", { class: "acoes" }, [salvar, salvarTirando]);

  const escolher = (m) => {
    clearTimeout(espera);
    pedido += 1;  // uma busca a caminho já não vale
    mudar(incluirMunicipio(lista, m)); busca.value = ""; achados = []; desenharSugestoes(); busca.focus();
  };
  const desenharSugestoes = () => {
    sugestoes.replaceChildren(...(achados ?? []).map((m) => {
      const motivo = motivoSugestao(lista, m);
      return el("li", { role: "none" }, [el("button", { type: "button", role: "option", class: "botao botao-neutro",
        disabled: Boolean(motivo), "aria-describedby": motivo === "limite" ? avisoLimite.id : null,
        texto: `${nomeUf(m)}${motivo === "ja_na_lista" ? " (já na lista)" : ""}`, onclick: () => escolher(m) })]);
    }));
    nenhum.hidden = achados !== null;
    avisoLimite.hidden = !(achados?.length && lista.length >= MAXIMO_MUNICIPIOS);
    busca.setAttribute("aria-expanded", String(Boolean(achados?.length)));
    const n = achados?.length ?? 0;
    const texto = achados === null ? "Nenhum município com esse nome."
      : n ? `${n === 1 ? "1 município encontrado" : `${n} municípios encontrados`}. Use Tab para escolher.` : "";
    if (encontrados.textContent !== texto) encontrados.textContent = texto;
  };
  const tirar = (m) => {
    const i = lista.findIndex((x) => x.id === m.id);
    mudar(tirarMunicipio(lista, m.id));
    // o foco vai para o × que ficou no lugar (ou o anterior), sem rolar a tela nem abrir o teclado
    const botoes = chips.querySelectorAll("button");
    (botoes[Math.min(i, botoes.length - 1)] ?? titulo).focus({ preventScroll: true });
  };
  const desenharLista = () => {
    chips.replaceChildren(...lista.map((m) => el("li", { class: "chip" }, [nomeUf(m),
      el("button", { type: "button", "aria-label": `Tirar ${nomeUf(m)}`, texto: "×", onclick: () => tirar(m) })])));
    vazio.hidden = lista.length > 0;
    contagem.textContent = lista.length >= MAXIMO_MUNICIPIOS ? `Limite de ${MAXIMO_MUNICIPIOS} municípios.` : `${lista.length} de até ${MAXIMO_MUNICIPIOS}.`;
    const naoSalva = mudou(salvos, lista);
    titulo.textContent = naoSalva ? "Sua lista" : "Você cobre";
    dizer(pendente, naoSalva ? "Mudanças não salvas." : "");
    const tirando = removidos(salvos, lista).length > 0;
    salvar.hidden = tirando;
    salvarTirando.hidden = !tirando;
  };
  const mudar = (nova) => {
    lista = nova; confirmarVazio = false; dizer(semNenhum, "");
    desenharLista(); desenharSugestoes();
  };
  let pedido = 0, espera;
  const procurar = async () => {
    const meu = ++pedido, q = busca.value.trim();
    if (q.length < 2) { achados = []; desenharSugestoes(); return; }
    const r = await acao("buscar_municipios", { q: { q } });
    if (meu !== pedido) return;  // chegou depois de outra busca, ou de escolher uma sugestão
    if (!r.ok) { avisar(msg, r.erro); return; }
    avisar(msg, "");
    achados = r.dados.length ? r.dados : null;
    desenharSugestoes();
  };
  busca.addEventListener("input", () => { clearTimeout(espera); espera = setTimeout(procurar, 250); });
  // Sair da tela com a lista mudada e não salva: o navegador pergunta antes.
  const liberarSaida = protegerSaida(() => mudou(salvos, lista));
  salvar.addEventListener("click", async () => {
    if (!lista.length && !confirmarVazio) { confirmarVazio = true; dizer(semNenhum, SEM_NENHUM); return; }
    salvar.disabled = true;
    salvar.textContent = "Salvando…";
    const erro = await gravar();
    if (erro === null) return;
    salvar.disabled = false;
    salvar.textContent = "Salvar municípios";
    erroPerto(acoesSalvar, erro);  // a lista digitada fica
    salvar.focus();
  });
  secaoLista = el("section", { class: "cartao", "aria-labelledby": "t-cobertos" }, [
    titulo, vazio, chips, contagem,
    el("p", { class: "dica", texto: "Todo abrigo desses municípios aparece no seu painel, inclusive os novos. Se outro Regional cobrir o mesmo município, os dois veem os abrigos até um assumir. Tirar um município faz os abrigos de proteção aprovados ali sumirem do painel, e pôr de volta não devolve a aprovação: só o admin aprova de novo." }),
    semNenhum, pendente, acoesSalvar, caixa]);
  raiz.replaceChildren(secaoBusca, secaoLista);
  desenharLista();
}
