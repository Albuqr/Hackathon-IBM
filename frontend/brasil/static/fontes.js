// Dash Brasil — "Fontes de dados" na Rotina do admin (ADR 0028), em duas abas. Monitorar: como foi a última coleta de cada
// fonte, e testar. Gerenciar: pausar, reativar, acrescentar (só depois de testar o endereço) e remover.
import { el, acao, avisar, toast, data, icone, rotulo, FONTES, TIPOS, comConfirmacao } from "./cliente.js";

const plural = (n, um, varios) => `${n.toLocaleString("pt-BR")} ${n === 1 ? um : varios}`;
export const nomeDaFonte = (f) => f.nome || rotulo(FONTES, f.fonte);

// Pausada antes de tudo: o erro de antes da pausa já não pede atenção.
export function situacao(f) {
  if (f.estado === "pausada") return { tipo: "encerrado", texto: "Pausada" };
  if (f.ok == null) return { tipo: "espera", texto: "Ainda não coletada" };
  return f.ok ? { tipo: "ok", texto: "Funcionando" } : { tipo: "urgente", texto: "Falhou" };
}
export function resumo(fontes) {
  const ativas = fontes.filter((f) => f.estado === "ativa"), falhas = ativas.filter((f) => f.ok === false).length;
  const pausadas = fontes.length - ativas.length;
  return [`${ativas.filter((f) => f.ok).length} de ${plural(ativas.length, "fonte ativa funcionando", "fontes ativas funcionando")}`,
    falhas ? plural(falhas, "falhou", "falharam") : null, pausadas ? plural(pausadas, "pausada", "pausadas") : null].filter(Boolean).join(" · ");
}
// O que precisa de atenção primeiro; no empate, por nome.
const PESO = { urgente: 0, espera: 1, ok: 2, encerrado: 3 };
export const ordenar = (fontes) => [...fontes].sort((a, b) => PESO[situacao(a).tipo] - PESO[situacao(b).tipo] || nomeDaFonte(a).localeCompare(nomeDaFonte(b), "pt-BR"));
export const textoTeste = (r) => (r.ok ? `Respondeu em ${r.segundos.toLocaleString("pt-BR")} s, com ${plural(r.eventos, "evento", "eventos")}.` : `Falhou: ${r.motivo}`);

const link = (texto, attrs = {}) => el("button", { type: "button", class: "texto-link pequeno", texto, ...attrs });
const botao = (texto, tipo, attrs = {}) => el("button", { type: "button", class: `botao ${tipo}`, texto, ...attrs });

// raiz: onde montar · msg: elemento .aviso da página
// Devolve a função que busca a lista de novo (a etapa "Atualizar dados" a chama depois da coleta).
export function iniciarFontes(raiz, { msg }) {
  let fontes = null, aba = "monitorar", nova = formNova();  // o formulário é um só: trocar de aba não apaga o que se digitou
  const corpo = el("div", {}, [el("p", { class: "dica", texto: "Carregando…" })]);
  const abas = el("div", { class: "segmentado", role: "group", "aria-label": "Fontes de dados" },
    [["monitorar", "Monitorar"], ["gerenciar", "Gerenciar"]].map(([id, texto]) => el("button", { type: "button", "aria-pressed": String(id === aba), texto,
      onclick: (e) => {
        aba = id;
        for (const b of abas.children) b.setAttribute("aria-pressed", String(b === e.currentTarget));
        desenhar();
      } })));
  raiz.replaceChildren(abas, corpo);

  function receber(lista) {
    fontes = lista;
    for (const f of fontes) if (f.nome) FONTES[f.fonte] = f.nome;
    desenhar();
  }
  function desenhar() {
    if (!fontes) return;  // ainda carregando, ou falhou: o aviso continua
    corpo.replaceChildren(...(aba === "monitorar"
      ? [el("p", { class: "dica", texto: resumo(fontes) }), el("ul", { class: "lista" }, ordenar(fontes).map(linhaMonitorar))]
      : [nova, el("ul", { class: "lista" }, ordenar(fontes).map(linhaGerenciar))]));
  }
  const cabeca = (f, metas) => {
    const s = situacao(f);
    return el("div", { class: "item-texto" }, [
      el("span", { class: "com-icone" }, [icone(s.tipo, s.texto, { tabindex: "0" }), el("span", { class: "item-titulo", texto: nomeDaFonte(f) })]),
      ...metas.filter(Boolean).map((t) => el("span", { class: "item-meta", texto: t }))]);
  };

  function linhaMonitorar(f) {
    const pausada = f.estado === "pausada", resposta = el("p", { class: "item-meta", role: "status" });
    const testar = link("Testar agora", { "aria-label": `Testar agora: ${nomeDaFonte(f)}` });
    testar.addEventListener("click", async () => {
      testar.disabled = true; resposta.textContent = "Testando… algumas fontes levam mais de um minuto.";
      const r = await acao("testar_fonte", { p: { fonte: f.fonte } });
      testar.disabled = false;
      resposta.textContent = r.ok ? textoTeste(r.dados) : r.erro;
    });
    return el("li", {}, [cabeca(f, [
      f.ok === false && !pausada ? f.motivo : null,
      f.tentativa_em ? `Última coleta: ${data(f.tentativa_em)} · ${plural(f.eventos, "evento", "eventos")}` : null,
      f.ok === false && f.ultimo_ok_em ? `Último sucesso: ${data(f.ultimo_ok_em)}` : null,
      pausada ? "Fora do mapa enquanto estiver pausada" : `${plural(f.no_mapa, "crise", "crises")} no mapa agora`]),
    el("div", { class: "acoes" }, [testar]), resposta]);
  }

  // Grava e redesenha com o foco no título da seção; devolve o erro, se houver.
  async function mudar(nome, args, dito) {
    const r = await acao(nome, args);
    if (!r.ok) return r.erro;
    receber(r.dados); toast(dito);
    abas.querySelector('[aria-pressed="true"]').focus();
    return null;
  }
  function linhaGerenciar(f) {
    const nome = nomeDaFonte(f), p = { fonte: f.fonte }, pares = [], soltos = [];
    const confirmar = (rotuloBotao, aviso, fazendo, fazer) => pares.push(comConfirmacao({ rotulo: rotuloBotao, aviso, confirmar: rotuloBotao, fazendo, fazer,
      nomes: { abrir: `${rotuloBotao}: ${nome}`, confirmar: `Confirmar: ${rotuloBotao} ${nome}` },
      classes: { abrir: "texto-link pequeno", confirmar: "botao botao-primario botao-pequeno", cancelar: "texto-link pequeno" } }));
    if (f.estado === "ativa") confirmar("Pausar", `${plural(f.no_mapa, "crise sai", "crises saem")} do mapa agora. Dá para reativar quando quiser.`, "Pausando…",
      () => mudar("estado_fonte", { p, corpo: { estado: "pausada" } }, `${nome}: pausada`));
    else soltos.push(link("Reativar", { "aria-label": `Reativar: ${nome}`, onclick: async (e) => {
      e.currentTarget.disabled = true;
      const erro = await mudar("estado_fonte", { p, corpo: { estado: "ativa" } }, `${nome}: reativada`);
      if (erro) { avisar(msg, erro); desenhar(); }
    } }));
    if (f.tipo !== "padrao") confirmar("Remover", "A fonte sai da lista e as crises dela saem do mapa. Para voltar, é preciso acrescentar de novo.", "Removendo…",
      () => mudar("remover_fonte", { p }, `${nome}: removida`));
    return el("li", {}, [cabeca(f, [f.tipo === "padrao" ? "Faz parte do sistema" : `${f.tipo === "rss" ? "Notícias (RSS)" : "Mapa (GeoJSON)"} · ${f.url}`]),
      el("div", { class: "acoes" }, [...pares.map((x) => x.botao), ...soltos]), ...pares.map((x) => x.caixa)]);
  }

  function formNova() {
    let tipo = "rss";
    const nome = el("input", { maxlength: "60", autocomplete: "off", placeholder: "ex.: Jornal da Região" });
    const url = el("input", { type: "url", maxlength: "500", autocomplete: "off", inputmode: "url", placeholder: "https://" });
    const crise = el("select", {}, Object.entries(TIPOS).map(([v, t]) => el("option", { value: v, texto: t })));
    const caixaCrise = el("label", { class: "rotulo", hidden: true }, ["Que tipo de crise estes pontos são?", crise]);
    const ajuda = el("p", { class: "dica" }), erro = el("p", { class: "erro-campo", role: "alert" }), previa = el("div", { role: "status" });
    const testar = botao("Testar endereço", "botao-secundario", { type: "submit" });
    const adicionar = botao("Adicionar fonte", "botao-primario", { hidden: true });
    // mudou o endereço: o teste de antes não vale mais
    const esquecer = () => { previa.replaceChildren(); erro.textContent = ""; adicionar.hidden = true; testar.hidden = false; };
    const ajustar = () => {
      caixaCrise.hidden = tipo === "rss";
      ajuda.textContent = tipo === "rss" ? "Um feed RSS. Só vira crise a notícia de desastre que cita um município."
        : "Um arquivo GeoJSON. Cada ponto dentro do Brasil, com título, vira uma crise.";
      esquecer();
    };
    const tipos = el("div", { class: "segmentado", role: "group", "aria-label": "Tipo de fonte" },
      [["rss", "Notícias (RSS)"], ["geojson", "Mapa (GeoJSON)"]].map(([id, texto]) => el("button", { type: "button", "aria-pressed": String(id === tipo), texto,
        onclick: (e) => { tipo = id; for (const b of tipos.children) b.setAttribute("aria-pressed", String(b === e.currentTarget)); ajustar(); } })));
    url.addEventListener("input", esquecer); crise.addEventListener("change", esquecer);
    const dados = () => ({ tipo, url: url.value.trim(), crisis_type: tipo === "geojson" ? crise.value : null });
    const falha = (campo, texto) => { erro.textContent = texto; campo.focus(); };
    const semEndereco = () => !/^https:\/\/.+\..+/.test(url.value.trim());
    async function enviar(quem, fazendo, nomeAcao, corpoAcao) {
      const texto = quem.textContent;
      quem.disabled = true; quem.textContent = fazendo; erro.textContent = "";
      const r = await acao(nomeAcao, { corpo: corpoAcao });
      quem.disabled = false; quem.textContent = texto;
      if (!r.ok) { erro.textContent = r.erro; quem.focus(); }
      return r;
    }
    adicionar.addEventListener("click", async () => {
      if (nome.value.trim().length < 2) return falha(nome, "Dê um nome para a fonte.");
      const dito = nome.value.trim();
      const r = await enviar(adicionar, "Adicionando…", "criar_fonte", { ...dados(), nome: dito });
      if (r.ok) { nova = formNova(); receber(r.dados); toast(`${dito}: adicionada`); abas.querySelector('[aria-pressed="true"]').focus(); }
    });
    ajustar();
    return el("details", { class: "recolhe" }, [el("summary", { texto: "Adicionar fonte" }),
      el("form", { class: "item-form recolhe-corpo", novalidate: true, onsubmit: async (e) => {
        e.preventDefault();
        if (testar.hidden) return adicionar.click();
        if (semEndereco()) return falha(url, "Use um endereço que comece com https://.");
        const pedido = JSON.stringify(dados());
        const r = await enviar(testar, "Testando…", "previa_fonte", dados());
        if (!r.ok || pedido !== JSON.stringify(dados())) return;  // mudou enquanto testava
        previa.replaceChildren(el("p", { class: "aviso ok", texto: r.dados.crises ? `Funciona: ${plural(r.dados.crises, "crise entraria", "crises entrariam")} no mapa agora.`
          : "O endereço funciona, mas nada nele vira crise agora." }),
        el("ul", { class: "lista" }, r.dados.exemplos.map((x) => el("li", {}, [el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: x.titulo }),
          el("span", { class: "item-meta", texto: `${x.municipio} · ${x.uf}` })])]))));
        testar.hidden = true; adicionar.hidden = false; adicionar.focus();
      } }, [el("div", { class: "rotulo" }, ["Tipo", tipos]), ajuda, el("label", { class: "rotulo" }, ["Nome", nome]),
        el("label", { class: "rotulo" }, ["Endereço", url]), caixaCrise,
        el("p", { class: "dica", texto: "As crises entram como não verificadas, com severidade até 3, até você confirmar." }), previa, erro,
        el("div", { class: "acoes" }, [testar, adicionar])])]);
  }

  return async function recarregar() {
    const r = await acao("fontes");
    if (r.ok) receber(r.dados); else if (!fontes) corpo.replaceChildren(el("p", { class: "aviso", texto: r.erro }), link("Tentar de novo", { onclick: recarregar }));
  };
}
