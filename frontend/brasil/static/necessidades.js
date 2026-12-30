// Dash Brasil — Necessidades do Regional (ADR 0021): o que falta, do pior para o menos grave, com a origem sugerida; os
// envios em curso; e os abrigos sem contagem. A ordem e a sugestão vêm da API. Tocar numa linha abre a gaveta, com um envio
// por origem e um só "Mandar"; com ela aberta, a atualização de cada minuto espera.
import { el, acao, avisar, toast, data, icone, iconeEstado, comConfirmacao, comUnidade, instante } from "./cliente.js";
import { ESTADO, ate, textoPedido, avisoMudou, textoConfirmarCancelamento, faltaParaCancelar } from "./pedidos.js";
import { nivel, soPedido } from "./itens.js";
import { pictogramaDoItem, corDoItem } from "./pictogramas.js";
import { telaViva } from "./regional.js";

const MAX_ENVIOS = 10;  // o mesmo limite da API (pedidos.Envios)
const km = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });
const faltam = (n, unidade) => `${n === 1 ? "falta" : "faltam"} ${comUnidade(n, unidade)}`;

// ---------- textos e conta, sem DOM ----------

// "Abrigo B 500 litros (4 km) + Centro C 400 litros (9 km), faltam 300 litros"
export function textoOrigens(n) {
  if (soPedido(n)) return "Só doador ou órgão";
  if (!n.origens.length) return "Nenhuma origem com sobra";
  const lista = n.origens.map((o) => `${o.nome} ${comUnidade(o.quantidade, n.unidade)} (${km.format(o.km)}\u00a0km)`).join(" + ");
  return n.em_aberto ? `${lista}, ${faltam(n.em_aberto, n.unidade)}` : lista;
}

export function textoEspera(criadoEm, agora = Date.now()) {
  const min = Math.max(0, Math.floor((agora - instante(criadoEm).getTime()) / 60_000));
  if (min < 60) return `${min} min`;
  if (min < 48 * 60) return `${Math.floor(min / 60)} h`;
  return `${Math.floor(min / 1440)} dias`;
}

// Cada linha da gaveta é { fonte, nome, quantidade, limite }. A linha com zero não vai.
const vao = (linhas) => linhas.filter((l) => l.quantidade !== 0);
export const quantoResta = (n, linhas) => Number((n.quantidade - vao(linhas).reduce((t, l) => t + l.quantidade, 0)).toFixed(6));

// Por que "Mandar" está desligado: { linha, campo, texto }; linha null quando o problema é do conjunto; null: pode mandar.
export function problemaDosEnvios(n, linhas) {
  for (const l of vao(linhas)) {
    if (!(l.quantidade > 0)) return { linha: l, campo: "quantidade", texto: "A quantidade não pode ser negativa." };
    if (l.quantidade > l.limite) return { linha: l, campo: "quantidade", texto: `O máximo é ${comUnidade(l.limite, n.unidade)}.` };
    if (!l.nome.trim()) return { linha: l, campo: "nome", texto: "Informe o nome do doador ou órgão." };
  }
  if (!vao(linhas).length) return { linha: null, texto: "Informe a quantidade de pelo menos um envio." };
  const resta = quantoResta(n, linhas);
  return resta < 0 ? { linha: null, texto: `A soma passa do pedido em ${comUnidade(-resta, n.unidade)}.` } : null;
}

export const corpoDosEnvios = (linhas) => ({ envios: vao(linhas).map((l) => ({ quantidade: l.quantidade,
  fonte: l.fonte.tipo === "doador" ? { tipo: "doador", nome: l.nome.trim() } : l.fonte })) });

export function textoConfirmarEnvios(n, linhas) {
  const resta = quantoResta(n, linhas);
  const partes = vao(linhas).map((l) => `${comUnidade(l.quantidade, n.unidade)} de ${l.nome.trim()}`).join(" + ");
  return `Mandar ${n.item_nome} para ${n.abrigo_nome}: ${partes}?${resta ? ` Continua aberto: ${comUnidade(resta, n.unidade)}.` : ""}`;
}

// ---------- gaveta ----------

const CLASSES = { abrir: "botao botao-primario", confirmar: "botao botao-primario", cancelar: "botao botao-neutro" };

function cabecaDaGaveta(titulo, meta, fechar, item) {
  return el("div", { class: `gaveta-cabeca ${item ? corDoItem(item) : ""}` }, [
    item && pictogramaDoItem(item, nivel(item)),
    el("div", {}, [el("h2", { id: "gaveta-titulo", tabindex: "-1", texto: titulo }), el("p", { class: "dica", texto: meta })]),
    el("button", { type: "button", class: "gaveta-fechar", "aria-label": "Fechar", texto: "×", onclick: fechar })]);
}

// Um envio por linha, começando pela sugestão. feito(aviso) depois que a API aceitou; mudou(erro) depois de um 409.
function painelMandar(n, { aviso, fechar, feito, mudou }) {
  const linhas = [];
  const lista = el("ul", { class: "envios" });
  const resta = el("p", { class: "envios-resta", "aria-live": "polite" });
  const erro = el("p", { class: "erro-campo", id: "envios-erro", "aria-live": "polite" });
  let travado = false;

  const somarLinha = ({ fonte, nome, quantidade, limite, meta }) => {
    const l = { fonte, nome, quantidade, limite };
    const qtd = el("input", { type: "number", min: "0", step: "any", inputmode: "decimal", value: String(quantidade) });
    qtd.addEventListener("input", () => { l.quantidade = Number(qtd.value); revalidar(); });
    l.campos = { quantidade: qtd };
    if (fonte.tipo === "doador") {
      l.campos.nome = el("input", { maxlength: "200", autocomplete: "off", placeholder: "ex.: Defesa Civil de Canoas" });
      l.campos.nome.addEventListener("input", () => { l.nome = l.campos.nome.value; revalidar(); });
    }
    linhas.push(l);
    lista.append(el("li", {}, [
      l.campos.nome ? el("label", { class: "rotulo" }, ["Nome do doador ou órgão", l.campos.nome])
        : el("div", {}, [el("p", { class: "item-titulo", texto: nome }), el("p", { class: "dica", texto: meta })]),
      el("label", { class: "rotulo" }, [el("span", {}, ["Quantidade", el("span", { class: "so-leitor", texto: ` de ${nome || "doador"}` })]),
        el("div", { class: "com-unidade" }, [qtd, el("span", { texto: n.unidade })])])]));
    return l;
  };

  const doador = el("button", { type: "button", class: "botao botao-secundario", texto: "Doador", onclick: () => {
    const l = somarLinha({ fonte: { tipo: "doador" }, nome: "", quantidade: quantoResta(n, linhas), limite: n.quantidade });
    revalidar();
    l.campos.nome.focus();
  } });
  const { botao: mandar, caixa } = comConfirmacao({ rotulo: "Mandar", confirmar: "Confirmar envio", fazendo: "Mandando…",
    aoAbrir: () => travar(true), aoFechar: () => travar(false),
    aviso: () => textoConfirmarEnvios(n, linhas),
    fazer: async () => {
      const r = await acao("pedido_enviar", { p: { pedido_id: n.pedido_id }, corpo: corpoDosEnvios(linhas) });
      if (r.status === 409) { await mudou(r.erro); return null; }
      if (!r.ok) return r.erro;
      await feito(`Enviado para ${n.abrigo_nome}: ${n.item_nome}`);
      return null;
    }, classes: CLASSES });
  const escalar = n.estado === "aberto" && comConfirmacao({ rotulo: "Escalar", confirmar: "Confirmar escalada", fazendo: "Escalando…",
    aoAbrir: () => travar(true), aoFechar: () => travar(false),
    aviso: "O pedido inteiro vai para a Área. Não dá para desfazer; você ainda pode mandar depois.",
    fazer: async () => {
      const r = await acao("pedido_escalar", { p: { pedido_id: n.pedido_id } });
      if (r.status === 409) { await mudou(r.erro); return null; }
      if (!r.ok) return r.erro;
      await feito(`${n.item_nome} de ${n.abrigo_nome}: escalado para a Área`);
      return null;
    }, classes: { ...CLASSES, abrir: "botao botao-secundario" } });

  // Com uma confirmação aberta, vai o que ela mostra: campos e os outros botões ficam travados.
  function travar(sim) {
    travado = sim;
    for (const l of linhas) for (const c of Object.values(l.campos)) c.disabled = sim;
    revalidar();
  }
  function revalidar() {
    const falta = problemaDosEnvios(n, linhas), sobra = quantoResta(n, linhas);
    for (const l of linhas) for (const [campo, c] of Object.entries(l.campos)) {
      const errado = falta?.linha === l && falta.campo === campo;
      if (errado) { c.setAttribute("aria-invalid", "true"); c.setAttribute("aria-describedby", erro.id); }
      else { c.removeAttribute("aria-invalid"); c.removeAttribute("aria-describedby"); }
    }
    const textoErro = linhas.length ? falta?.texto ?? "" : "";
    if (erro.textContent !== textoErro) erro.textContent = textoErro;
    const textoResta = sobra > 0 ? `Ainda ${faltam(sobra, n.unidade)}.` : sobra !== 0 ? ""  // passou, ou o campo está vazio
      : `O pedido fica completo.${linhas.some((l) => l.fonte.tipo !== "doador") ? " Para usar um doador, diminua a quantidade." : ""}`;
    doador.hidden = !(sobra > 0);  // sem o que falta mandar, não há o que pedir ao doador
    if (resta.textContent !== textoResta) resta.textContent = textoResta;
    mandar.disabled = travado || Boolean(falta);
    doador.disabled = travado || linhas.length >= MAX_ENVIOS;
    if (escalar) escalar.botao.disabled = travado;
  }

  for (const o of n.origens) {
    somarLinha({ fonte: o.tipo === "centro" ? { tipo: "centro", centro_id: o.id } : { tipo: "abrigo", abrigo_id: o.id },
      nome: o.nome, quantidade: o.quantidade, limite: Math.min(o.cede, n.quantidade),
      meta: `${km.format(o.km)} km · pode ceder ${comUnidade(o.cede, n.unidade)}` });
  }
  revalidar();
  return [
    cabecaDaGaveta(textoPedido(n), `${n.abrigo_nome} · ${comUnidade(n.pessoas, "pessoas")}`, fechar, { ...n, nome: n.item_nome }),
    aviso && el("p", { class: "aviso info", role: "alert", texto: aviso }),
    n.nao_saiu.length > 0 && el("p", { class: "dica", texto: `Não saiu de: ${n.nao_saiu.join(", ")}` }),
    !linhas.length && el("p", { class: "dica", texto: soPedido(n) ? "Profissionais e veículos vêm de um doador ou órgão."
      : "Nenhum abrigo ou centro que você vê tem sobra. Use um doador ou escale." }),
    lista, doador,
    el("div", { class: "gaveta-pe" }, [resta, erro, el("div", { class: "acoes" }, [mandar, escalar && escalar.botao]), escalar && escalar.caixa, caixa])];
}

// Um item sem contagem: contar e, onde o Regional pode, pedir. O pedido é digitado: a API não sugere a quantidade (ADR 0021).
function linhaContar(abrigo, x) {
  const li = el("li", { class: "sem-contagem-item" });
  const p = { abrigo_id: abrigo.abrigo_id, item_id: x.id };
  const formulario = (rotulo, botao, nome, minimo, aviso) => {
    const qtd = el("input", { type: "number", min: "0", step: "any", inputmode: "decimal", required: true });
    const erro = el("p", { class: "erro-campo", role: "alert" });
    const enviar = el("button", { class: "botao botao-secundario", texto: botao, "aria-label": `${botao}: ${x.nome}` });
    const form = el("form", { novalidate: true }, [
      el("label", { class: "rotulo" }, [rotulo, el("div", { class: "com-unidade" }, [qtd, el("span", { texto: x.unidade })])]), enviar, erro]);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const quantidade = Number(qtd.value);
      if (qtd.value === "" || quantidade < 0 || (minimo && !quantidade)) { erro.textContent = "Informe a quantidade."; qtd.focus(); return; }
      erro.textContent = ""; enviar.disabled = true;
      const r = await acao(nome, { p, corpo: { quantidade } });
      enviar.disabled = false;
      if (!r.ok) { erro.textContent = r.erro; return; }
      toast(aviso);
      desenhar(r.dados, true);
      li.focus();
    });
    return form;
  };
  function desenhar(c, contou) {
    li.replaceChildren(...[
      el("div", { class: "sem-contagem-nome" }, [el("span", { class: "item-titulo", texto: c.nome }),
        (c.status || !soPedido(c)) && iconeEstado(c.status, { tabindex: "0" })]),
      !soPedido(c) && el("p", { class: "dica", texto: c.contado_em ? `Última contagem: ${data(c.contado_em)}` : "Nunca contado" }),
      c.pedida > 0 && el("p", { class: "dica", texto: `Pedido: ${comUnidade(c.pedida, c.unidade)}` }),
      !soPedido(c) && formulario("Quanto tem no abrigo", "Salvar contagem", "regional_contar", false, `${c.nome}: contagem salva`),
      (abrigo.sem_gestor || contou) && formulario("Quanto pedir", "Pedir", "regional_pedir", true, `${c.nome}: pedido feito`),
    ].filter(Boolean));
  }
  li.tabIndex = -1;
  desenhar(x, false);
  return li;
}

const painelContar = (a, { fechar }) => [
  cabecaDaGaveta(a.abrigo_nome, a.sem_gestor ? "Abrigo sem gestor: você conta e pede por ele." : "Conte o que o gestor não conta há mais de 2 dias.", fechar),
  el("ul", { class: "sem-contagem-itens" }, a.itens.map((x) => linhaContar(a, x)))];

// A gaveta de uma tela do Regional. `tela` é a telaViva em volta; `titulo`, o id de quem recebe o foco quando a linha some;
// `necessidades()`, as que a tela mostra agora.
export function criarGaveta({ msg, titulo, tela, necessidades }) {
  let aoFechar = null;
  const gaveta = el("dialog", { class: "gaveta", "aria-labelledby": "gaveta-titulo" });
  document.body.append(gaveta);
  // Com uma confirmação aberta o Esc não fecha: durante o envio, fechar pareceria cancelar.
  gaveta.addEventListener("cancel", (e) => { if (gaveta.querySelector(".regional-confirmar:not([hidden])")) e.preventDefault(); });
  gaveta.addEventListener("close", () => { aoFechar?.(); aoFechar = null; });
  const fechar = () => gaveta.close();
  const mostrar = (conteudo) => {
    gaveta.replaceChildren(...conteudo.filter(Boolean));
    if (!gaveta.open) gaveta.showModal();
    gaveta.scrollTop = 0;
    gaveta.querySelector("#gaveta-titulo").focus();
  };
  const focar = (id) => (document.getElementById(id) ?? document.getElementById(titulo))?.focus();
  const mandar = (n, aviso) => mostrar(painelMandar(n, { aviso, fechar,
    feito: async (texto) => { fechar(); toast(texto); await tela().recarregar(); focar(`pedido-${n.pedido_id}`); },
    // 409: o pedido ou a sobra mudou. Se ainda falta, a gaveta traz a sugestão nova; senão, fecha e avisa.
    mudou: async (erro) => {
      const veio = await tela().recarregar(), nova = veio && necessidades().find((x) => x.pedido_id === n.pedido_id);
      if (nova) { mandar(nova, `${erro}. Confira a sugestão nova.`); return; }
      fechar();
      if (veio) avisar(msg, avisoMudou(n, erro));
      focar(titulo);
    } }));
  const contar = (a) => {
    aoFechar = async () => { await tela().recarregar(); focar(`contar-${a.abrigo_id}`); };
    mostrar(painelContar(a, { fechar }));
  };
  return { mandar, contar, aberta: () => gaveta.open };
}

// "Cancelar envio" (ADR 0014): a caixa pede o motivo, e só o segundo toque cancela.
function cancelarEnvio(p, { depois, mudou }) {
  const motivo = el("textarea", { rows: "2", maxlength: "500" });
  const doAbrigo = `${p.item_nome} para ${p.abrigo_nome}`;
  const { botao, caixa } = comConfirmacao({ rotulo: "Cancelar envio", desistir: "Voltar",
    aviso: textoConfirmarCancelamento(p),
    confirmar: "Confirmar cancelamento", fazendo: "Cancelando…",
    fazer: async () => {
      const falta = faltaParaCancelar(motivo.value);
      if (falta) return falta;
      const r = await acao("pedido_cancelar", { p: { pedido_id: p.id }, corpo: { motivo: motivo.value } });
      if (r.status === 409) { await mudou(r.erro); return null; }
      if (!r.ok) return r.erro;
      await depois(`Envio cancelado: ${doAbrigo}`);
      return null;
    },
    classes: { abrir: "botao botao-secundario", confirmar: "botao botao-primario", cancelar: "botao botao-neutro" },
    nomes: { abrir: `Cancelar envio de ${doAbrigo}`, confirmar: `Confirmar cancelamento de ${doAbrigo}` } });
  caixa.querySelector(".acoes").before(el("label", { class: "rotulo" }, ["Motivo (fica no registro)", motivo]));
  botao.addEventListener("click", () => motivo.focus());
  motivo.addEventListener("input", () => caixa.querySelector("[role=alert]")?.remove());
  return [el("div", { class: "acoes" }, [botao]), caixa];
}

// Um envio em curso. `titulo`: o id de quem recebe o foco depois de cancelar, porque a linha some.
export function linhaEnvio(p, { msg, tela, titulo }) {
  const focar = () => document.getElementById(titulo)?.focus();
  return el("li", { class: "regional-pedido", id: `envio-${p.id}`, tabindex: "-1" }, [
    el("p", { class: "com-icone" }, [icone(p.estado === "a_caminho" ? "caminho" : "espera", ESTADO[p.estado], { tabindex: "0" }),
      `${textoPedido(p)} · para ${p.abrigo_nome}`]),
    p.prazo && el("p", { class: "dica", texto: `A origem confirma a saída até ${ate(p.prazo)}.` }),
    ...cancelarEnvio(p, { depois: async (texto) => { toast(texto); await tela().recarregar(); focar(); },
      mudou: async (erro) => { if (await tela().recarregar()) avisar(msg, avisoMudou(p, erro)); focar(); } })]);
}

// Uma chegada maior que o envio (ADR 0026): aceitar muda o estoque dos dois lados; recusar não muda nada.
export function linhaContestacao(x, { msg, tela }) {
  const oque = `${comUnidade(x.extra, x.unidade)} a mais de ${x.item_nome}`;
  const responder = (aceita, rotulo, aviso, classe, outro) => comConfirmacao({ rotulo, aviso, confirmar: `Confirmar: ${rotulo.toLowerCase()}`, fazendo: "Registrando…", desistir: "Voltar",
    fazer: async () => {
      const r = await acao("contestacao_decidir", { p: { pedido_id: x.id }, corpo: { aceita } });
      if (!r.ok && r.status !== 409) return r.erro;
      if (r.ok) toast(`${aceita ? "Aceito" : "Recusado"}: ${oque}`);
      await tela().recarregar();
      if (!r.ok) avisar(msg, r.erro);
      (document.getElementById("t-contestacoes") ?? document.getElementById("t-necessidades"))?.focus();
      return null;
    },
    aoAbrir: () => { outro().botao.hidden = true; }, aoFechar: () => { outro().botao.hidden = false; },
    classes: { abrir: `botao ${classe}`, confirmar: "botao botao-primario", cancelar: "botao botao-neutro" },
    nomes: { abrir: `${rotulo} ${oque}, ${x.abrigo_nome}` } });
  const sim = responder(true, "Aceitar", `${x.abrigo_nome} ganha ${comUnidade(x.extra, x.unidade)}${x.fonte_tipo === "doador" ? "." : ", e a origem perde o mesmo, sem passar de zero. Quem já contou de novo fica como está."}`, "botao-primario", () => nao);
  const nao = responder(false, "Recusar", "Nenhum estoque muda. O gestor vê a resposta.", "botao-secundario", () => sim);
  return el("li", { class: "regional-pedido" }, [
    el("p", { class: "item-titulo", texto: `${oque} · ${x.abrigo_nome}` }),
    el("p", { class: "dica", texto: `Enviado: ${comUnidade(x.quantidade, x.unidade)} · ${x.fonte}. Chegou, segundo o gestor: ${comUnidade(x.quantidade + x.extra, x.unidade)}.` }),
    el("p", { texto: `Motivo: ${x.motivo}` }),
    x.propria && el("p", { class: "dica", texto: "Foi você quem registrou esta chegada, então não pode aceitar. Ela espera outro Regional ou o Gestor de Área." }),
    el("div", { class: "acoes" }, [!x.propria && sim.botao, nao.botao]), sim.caixa, nao.caixa]);
}

// Várias ações de leitura como uma só: a primeira que falhar é a resposta. montar(...dados) → os dados da tela.
export async function buscarJuntas(acoes, montar) {
  const rs = await Promise.all(acoes);
  return rs.find((r) => !r.ok) ?? { ok: true, dados: montar(...rs.map((r) => r.dados)) };
}

// ---------- tela ----------

const enderecoDo = (x) => (x.centro ? `/brasil/centros/${x.abrigo_id}/estoque` : `/brasil/regional/abrigos/${x.abrigo_id}`);

// Um lugar com falta que ninguém pediu: só o status de cada item, porque a API não diz a quantidade (ADR 0021).
const linhaSemPedido = (s) => el("li", {}, [
  el("div", {}, [el("p", { class: "item-titulo", texto: s.abrigo_nome }), el("p", { class: "dica", texto: comUnidade(s.pessoas, "pessoas") }),
    el("ul", { class: "sem-pedido-itens" }, s.itens.map((x) => el("li", { class: "com-icone" }, [iconeEstado(x.status, { tabindex: "0" }), x.nome])))]),
  el("a", { class: "botao botao-secundario", id: `sem-pedido-${s.abrigo_id}`, texto: s.centro ? "Ver centro" : "Ver abrigo",
    "aria-label": `${s.centro ? "Ver centro" : "Ver abrigo"}: ${s.abrigo_nome}`, href: enderecoDo(s) })]);

function linhaNecessidade(n, abrir) {
  const x = { ...n, id: `necessidade-${n.pedido_id}`, nome: n.item_nome };
  const celula = (rotulo, filhos, classe) => el("td", { "data-rotulo": rotulo, class: classe }, filhos);
  return el("tr", { onclick: abrir }, [
    celula("Status", [iconeEstado(n.status, { tabindex: "0" }),
      n.estado === "escalado" && icone("escalado", ESTADO.escalado, { tabindex: "0" })], "necessidade-status"),
    el("td", { class: `necessidade-item ${corDoItem(x)}` }, [el("div", {}, [pictogramaDoItem(x, nivel(x)),
      el("button", { type: "button", id: `pedido-${n.pedido_id}`, "aria-haspopup": "dialog", texto: textoPedido(n) })])]),
    celula("Onde", el("a", { id: `onde-${n.pedido_id}`, onclick: (e) => e.stopPropagation(), texto: n.abrigo_nome,
      href: enderecoDo(n) })),
    celula("Pessoas", String(n.pessoas), "num"),
    celula("Espera", textoEspera(n.criado_em)),
    celula("Origem sugerida", [textoOrigens(n),
      n.nao_saiu.length > 0 && el("span", { class: "dica necessidade-nao-saiu", texto: `Não saiu de: ${n.nao_saiu.join(", ")}` })]),
  ]);
}

export const secao = (id, titulo, filhos) => el("section", { class: "necessidades-secao", "aria-labelledby": id }, [
  el("h2", { id, tabindex: "-1", texto: titulo }), ...filhos]);

export function iniciarNecessidades(raiz, { msg }) {
  const gaveta = criarGaveta({ msg, titulo: "t-necessidades", tela: () => tela, necessidades: () => tela.dados().necessidades });
  const tela = telaViva(raiz, { msg, desenhar,
    ocupado: () => gaveta.aberta() || Boolean(raiz.querySelector(".regional-confirmar:not([hidden])")),
    buscar: () => buscarJuntas([acao("necessidades_regional"), acao("envios_regional"), acao("contestacoes_regional")],
      (n, envios, contestacoes) => ({ ...n, envios, contestacoes })) });

  function desenhar({ necessidades, envios, contestacoes, sem_pedido: semPedido, sem_contagem: semContagem }) {
    const colunas = ["Status", "O que falta", "Onde", "Pessoas", "Espera", "Origem sugerida"];
    raiz.replaceChildren(
      secao("t-necessidades", `O que falta (${necessidades.length})`, [necessidades.length
        ? el("table", { class: "tabela necessidades" }, [el("thead", {}, [el("tr", {}, colunas.map((c) => el("th", { scope: "col", texto: c })))]),
          el("tbody", {}, necessidades.map((n) => linhaNecessidade(n, () => gaveta.mandar(n))))])
        : el("p", { class: "dica", texto: "Nenhum pedido aberto nos abrigos que você vê." })]),
      ...(contestacoes.length ? [secao("t-contestacoes", `Chegou mais do que o enviado (${contestacoes.length})`, [
        el("ul", { class: "regional-pedidos" }, contestacoes.map((x) => linhaContestacao(x, { msg, tela: () => tela })))])] : []),
      ...(semPedido.length ? [secao("t-sem-pedido", `Falta, mas ninguém pediu (${semPedido.length})`, [
        el("p", { class: "dica", texto: "Fale com o gestor para ele pedir. Se o abrigo está sem gestor, peça por ele em \"Sem contagem\"." }),
        el("ul", { class: "sem-contagem" }, semPedido.map(linhaSemPedido))])] : []),
      secao("t-envios", `Aguardando saída e a caminho (${envios.length})`, [envios.length
        ? el("ul", { class: "regional-pedidos" }, envios.map((p) => linhaEnvio(p, { msg, tela: () => tela, titulo: "t-envios" }))) : el("p", { class: "dica", texto: "Nenhum envio em curso." })]),
      secao("t-sem-contagem", `Sem contagem (${semContagem.length})`, [
        el("p", { class: "dica", texto: "Abrigos sem gestor ou sem contagem há mais de 2 dias. O que falta neles pode não aparecer acima." }),
        semContagem.length > 0 && el("ul", { class: "sem-contagem" }, semContagem.map((a) => el("li", {}, [
          el("div", {}, [el("p", { class: "item-titulo", texto: a.abrigo_nome }), el("p", { class: "dica",
            texto: [a.sem_gestor && "Sem gestor", `${a.itens.length} ${a.itens.length === 1 ? "item" : "itens"}`].filter(Boolean).join(" · ") })]),
          el("button", { type: "button", class: "botao botao-secundario", id: `contar-${a.abrigo_id}`, "aria-haspopup": "dialog",
            texto: a.sem_gestor ? "Contar e pedir" : "Contar", "aria-label": `${a.sem_gestor ? "Contar e pedir" : "Contar"}: ${a.abrigo_nome}`,
            onclick: () => gaveta.contar(a) })])))].filter(Boolean)));
  }
}
