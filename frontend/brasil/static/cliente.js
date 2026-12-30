// Dash Brasil — cliente de página (candidato 3 do relatório de arquitetura).
// Tudo que as páginas repetiam: construir DOM, falar com o encaminhador (/brasil/acao/<nome>) com erro legível,
// rótulos e cores de crise, datas, tema, barra lateral e badge de convites. Sem estado de página.

export const TIPOS = {
  wildfire: "Queimada", meteorological: "Meteorológico", hydrological: "Hidrológico", geological: "Geológico",
  seismic: "Sísmico", drought: "Seca", humanitarian: "Humanitário", conflict: "Conflito", sanitary: "Sanitário",
};
export const FONTES = {
  inpe: "INPE", cemaden: "CEMADEN", inmet: "INMET", noticias: "Notícias", usgs: "USGS", gdacs: "GDACS",
  eonet: "NASA EONET", reliefweb: "ReliefWeb", gdelt: "GDELT", defesacivil: "Defesa Civil",
  emergencias: "Emergências reconhecidas (MIDR)", secas: "Monitor de Secas (ANA)", rios: "Nível dos rios (SGB)",
  infodengue: "InfoDengue", sismos: "Sismologia USP",
};
export const SEVERIDADE = { 1: "Baixa", 2: "Moderada", 3: "Alta", 4: "Crítica", 5: "Extrema" };
export const CONVITE = { selected: "Convite pendente", confirmed: "Confirmado", declined: "Recusado" };
export const URGENCIA = { baixa: "Baixa", media: "Média", alta: "Alta", critica: "Crítica" };
export const VERIFICACAO = { verificada: "Verificada", nao_verificada: "Não verificada" };

export const rotulo = (dic, k) => dic[k] || (k ? String(k) : "—");
export const nivel = (s) => Math.max(1, Math.min(5, Math.round(Number(s) || 1)));

// Unidade no singular para a quantidade 1 ("1 veículo", "2 veículos"). Vale para a lista base e para a unidade que o
// gestor digita: muda só a primeira palavra (-ões/-ães → -ão, -res/-zes → -r/-z, -s final depois de vogal sem acento
// sai); o resto fica igual. Não mudam: "gás", "mês" (vogal acentuada antes do s) e "ônibus", "lápis" (acentuada e -us/-is).
function singular(unidade) {
  const [primeira, ...resto] = unidade.split(" ");
  if (/[áéíóúâêô].*[ui]s$/i.test(primeira)) return unidade;
  const s = primeira.replace(/[õã]es$/, "ão").replace(/([rz])es$/i, "$1").replace(/([aeiou])s$/i, "$1");
  return [s, ...resto].join(" ");
}
const fmtQtd = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 });
export const comUnidade = (n, unidade) => `${fmtQtd.format(n)} ${Number(n) === 1 ? singular(unidade) : unidade}`;
// Ordem alfabética em português pelo campo `nome` (ou outro campo, ex.: "abrigo_nome").
export const porNome = (a, b, campo = "nome") => a[campo].localeCompare(b[campo], "pt-BR");

// Itens do abrigo: o rótulo do estado e o item com a quantidade ("Água (200 litros)", "Ambulância (1 veículo)" ou só
// "Equipe de saúde" quando não há quantidade).
export const NOME_STATUS = { urgente: "Urgente", precisa: "Precisa", ok: "OK", sobrando: "Sobrando" };
// Um status em ícone (static/icones): o texto aparece ao passar o mouse, ao tocar ou no foco (`iniciarDicas`) e é o que o leitor de
// tela diz. `attrs`: { tabindex: "0" } onde o ícone não está dentro de um link ou botão.
export const icone = (tipo, texto, attrs = {}) => el("span", { class: `icone-status ${tipo}`, role: "img", "aria-label": texto, ...attrs });
export const iconeEstado = (s, attrs) => icone(s ?? "espera", NOME_STATUS[s] ?? "Sem status", attrs);
export const textoItem = (x) => (x.quantidade ? `${x.nome} (${comUnidade(x.quantidade, x.unidade)})` : x.nome);

const fmtData = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });
// O padrão do banco ("2026-12-30 14:15:42") está em UTC, mas não diz: sem o Z, o navegador o leria como hora local.
export const instante = (iso) => new Date(/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(iso) ? `${iso.replace(" ", "T")}Z` : iso);
export function data(iso) {
  if (!iso) return "—";
  const d = instante(iso);
  return Number.isNaN(d.getTime()) ? "—" : fmtData.format(d);
}

export function el(tag, attrs = {}, filhos = []) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "texto") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...[].concat(filhos).filter((c) => c != null && c !== false));
  return n;
}

export function mostrarItensNovos(n) {
  for (const x of document.querySelectorAll(".contagem-novos")) {
    x.replaceChildren(String(n), el("span", { class: "so-leitor", texto: n === 1 ? " item novo" : " itens novos" }));
    x.hidden = n === 0;
  }
}

// Conteúdo seguro para tooltips/popups do Leaflet (string vira innerHTML lá dentro).
export const textoSeguro = (s) => el("span", { texto: String(s ?? "") });
// Só links http(s) viram href (bloqueia javascript: vindo de feeds/eventos).
export const linkSeguro = (u) => (/^https?:\/\//i.test(String(u || "")) ? u : null);

// Selo de severidade colorido pela escala do tema.
export const selSev = (s) => el("span", { class: `sev s${nivel(s)}`, style: `background:var(--sev${nivel(s)})`, title: `Severidade ${nivel(s)}`, texto: String(nivel(s)) });

// Mensagem legível para qualquer falha (inclui respostas que não são JSON, ex.: 502 do proxy).
export function mensagemDeErro(status, corpo) {
  const d = corpo && corpo.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d[0]?.msg) return d.map((x) => x.msg).join("; ");
  if (status === 401) return "Sua sessão expirou. Entre de novo.";
  if (status === 403) return "Seu perfil não pode fazer isto.";
  if (status >= 500 || status === 0) return "Serviço indisponível no momento. Tente de novo.";
  return `Não foi possível concluir (erro ${status}).`;
}

// Chama o encaminhador. Devolve { ok, status, dados, erro } e nunca lança.
export async function acao(nome, { p, q, corpo } = {}) {
  let r;
  try {
    r = await fetch(`/brasil/acao/${encodeURIComponent(nome)}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ p, q, corpo }),
    });
  } catch {
    return { ok: false, status: 0, dados: null, erro: mensagemDeErro(0) };
  }
  let dados = null;
  try { dados = await r.json(); } catch { /* corpo não-JSON */ }
  return r.ok ? { ok: true, status: r.status, dados, erro: null } : { ok: false, status: r.status, dados, erro: mensagemDeErro(r.status, dados) };
}

// Aviso curto no rodapé da tela (some sozinho).
export function toast(texto) {
  document.querySelector(".toast")?.remove();  // um por vez: dois ficariam um em cima do outro
  const t = el("div", { class: "toast", role: "status", texto });
  document.body.append(t);
  setTimeout(() => t.remove(), 3200);
}

// Mostra um aviso (ok/erro) num elemento .aviso.
export function avisar(alvo, texto, ok = false) {
  if (!alvo) return;
  alvo.hidden = !texto;
  alvo.className = ok ? "aviso ok" : "aviso";
  alvo.textContent = texto || "";
}

// Ação que não se desfaz fácil: o botão abre uma caixa com o que muda escrito, e só o segundo toque faz.
// classes: { abrir, confirmar, cancelar } dos três botões. Devolve o botão e a caixa; quem chama põe cada um no lugar.
// nomes: { abrir, confirmar }, o nome para leitor de tela quando o rótulo sozinho não diz de quê (começa pelo rótulo).
// fazendo: o texto do botão de confirmar durante o pedido. fazer(e) pode devolver uma mensagem de erro, que aparece
// dentro da caixa. A caixa abre com o foco em "Cancelar"; Esc ou "Cancelar" fecham e devolvem o foco ao botão.
// aviso: o texto, ou uma função que o monta na hora de abrir (quando ele depende do que a pessoa preencheu).
// aoAbrir() e aoFechar(), opcionais: rodam quando a caixa abre (antes de montar o aviso) e quando Esc ou "Cancelar" a
// fecham (antes de o foco voltar ao botão). tipo: o do botão de abrir; "submit" faz Enter num campo do formulário
// abrir a caixa (e nada, com o botão desligado), e quem chama cancela o submit do formulário. desistir: o rótulo do botão
// que fecha, para quando "Cancelar" se confundiria com a própria ação.
// Enquanto fazer não responde, nem Esc nem "Cancelar" fecham: o pedido já saiu, e fechar pareceria cancelar.
// Por isso fazer não pode lançar: a caixa ficaria presa. O Esc da caixa sobe já com preventDefault: um Esc de fora
// confere defaultPrevented.
// Quando fazer dá certo, a caixa não fecha aqui: quem chama redesenha.
let confirmacoes = 0;
export function comConfirmacao({ rotulo, aviso, confirmar, fazendo, fazer, classes, nomes = {}, tipo = "button", aoAbrir,
  aoFechar, desistir = "Cancelar" }) {
  const idAviso = `confirmacao-aviso-${++confirmacoes}`;
  const montarAviso = typeof aviso === "function" ? aviso : () => aviso;
  const botao = el("button", { type: tipo, class: classes.abrir, texto: rotulo, "aria-label": nomes.abrir });
  const sim = el("button", { type: "button", class: classes.confirmar, texto: confirmar, "aria-label": nomes.confirmar,
    "aria-describedby": idAviso });
  const nao = el("button", { type: "button", class: classes.cancelar, texto: desistir, "aria-describedby": idAviso });
  const textoAviso = el("p", { class: "dica", id: idAviso });
  const caixa = el("div", { class: "regional-confirmar", hidden: true }, [textoAviso, el("div", { class: "acoes" }, [sim, nao])]);
  const limparErro = () => caixa.querySelector("[role=alert]")?.remove();
  const fechar = () => { caixa.hidden = true; aoFechar?.(); botao.hidden = false; botao.focus(); };
  nao.addEventListener("click", fechar);
  caixa.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); if (!nao.disabled) fechar(); } });
  botao.addEventListener("click", () => {
    aoAbrir?.();
    textoAviso.textContent = montarAviso();
    limparErro(); botao.hidden = true; caixa.hidden = false; nao.focus();
  });
  sim.addEventListener("click", async (e) => {
    limparErro();
    sim.disabled = nao.disabled = true;
    if (fazendo) { sim.textContent = fazendo; sim.removeAttribute("aria-label"); }
    const erro = await fazer(e);
    sim.disabled = nao.disabled = false; sim.textContent = confirmar;
    if (nomes.confirmar) sim.setAttribute("aria-label", nomes.confirmar);
    if (erro) { caixa.append(el("p", { class: "erro-campo", role: "alert", texto: erro })); sim.focus(); }
  });
  return { botao, caixa };
}

export function distanciaKm(a, b) {
  const R = 6371, rad = Math.PI / 180;
  const dLat = (b.lat - a.lat) * rad, dLon = (b.lon - a.lon) * rad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

// O texto do ícone de status numa etiqueta só, presa à janela para não ser cortada pelo cartão. No toque, o ícone mostra o
// texto em vez de abrir o link ou o botão em volta.
function iniciarDicas() {
  const dica = el("div", { class: "dica-icone", "aria-hidden": "true", hidden: true });
  const iconeEm = (alvo) => alvo.closest?.(".icone-status");
  const esconder = () => { dica.hidden = true; };
  const mostrar = (alvo) => {
    dica.textContent = alvo.getAttribute("aria-label");
    (alvo.closest("dialog") ?? document.body).append(dica);  // a gaveta fica por cima de tudo o que está fora dela
    dica.hidden = false;
    const r = alvo.getBoundingClientRect(), acima = r.top - dica.offsetHeight - 8;
    dica.style.left = `${Math.max(8, Math.min(r.left + (r.width - dica.offsetWidth) / 2, innerWidth - dica.offsetWidth - 8))}px`;
    dica.style.top = `${acima < 8 ? r.bottom + 8 : acima}px`;
  };
  let toque = false;
  document.addEventListener("pointerdown", (e) => { toque = e.pointerType === "touch"; if (!iconeEm(e.target)) esconder(); }, true);
  document.addEventListener("pointerover", (e) => {
    if (e.pointerType !== "mouse") return;
    const alvo = iconeEm(e.target);
    if (alvo) mostrar(alvo); else esconder();
  });
  document.addEventListener("click", (e) => {
    const alvo = toque && iconeEm(e.target);
    if (alvo) { e.preventDefault(); e.stopPropagation(); mostrar(alvo); }
  }, true);
  document.addEventListener("focusin", (e) => {
    const alvo = e.target.matches("a, button, .icone-status") && e.target.matches(":focus-visible") && (iconeEm(e.target) ?? e.target.querySelector(".icone-status"));
    if (alvo) mostrar(alvo); else if (!toque) esconder();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") esconder(); });
  document.addEventListener("scroll", esconder, true);
}

// ---------- shell: tema, barra lateral, menu, badge, status da coleta ----------
const guardar = (k, v) => { try { localStorage.setItem(k, v); } catch { /* sem armazenamento */ } };
const ler = (k) => { try { return localStorage.getItem(k); } catch { return null; } };

export function temaAtual() { return document.documentElement.dataset.theme || "light"; }
export function aplicarTema(t) {
  document.documentElement.dataset.theme = t;
  document.dispatchEvent(new CustomEvent("br:tema", { detail: t }));
}

export function iniciarShell() {
  iniciarDicas();
  const corpo = document.body;
  // barra lateral recolhível, lembrada (FR-001); no celular começa fechada
  const lateral = document.getElementById("lateral");
  if (lateral) {
    const salvo = ler("br-lateral");
    if (salvo === "fechada" || (salvo == null && window.matchMedia("(max-width: 860px)").matches)) corpo.classList.add("recolhida");
    const botao = document.getElementById("alternar-lateral");
    const sincronizar = () => {
      const fechada = corpo.classList.contains("recolhida");
      botao?.setAttribute("aria-expanded", String(!fechada));
      botao?.setAttribute("aria-label", fechada ? "Mostrar barra lateral" : "Recolher barra lateral");
    };
    botao?.addEventListener("click", () => {
      corpo.classList.toggle("recolhida");
      guardar("br-lateral", corpo.classList.contains("recolhida") ? "fechada" : "aberta");
      sincronizar();
      setTimeout(() => window.dispatchEvent(new Event("resize")), 220);
    });
    sincronizar();
  }
  // tema (FR-021): o script do <head> já aplicou o salvo ou o do sistema
  document.getElementById("alternar-tema")?.addEventListener("click", () => {
    const novo = temaAtual() === "dark" ? "light" : "dark";
    guardar("br-tema", novo);
    aplicarTema(novo);
  });
  // menu no celular
  const menu = document.getElementById("menu");
  document.getElementById("menu-botao")?.addEventListener("click", (e) => {
    const aberto = menu.classList.toggle("aberto");
    e.currentTarget.setAttribute("aria-expanded", String(aberto));
  });
  // itens novos esperando o Regional (ADR 0022), no menu e na aba de Configurações
  if (document.querySelector(".contagem-novos")) acao("itens_novos").then((r) => { if (r.ok) mostrarItensNovos(r.dados.itens.length); });
  // badge de convites pendentes (FR-016)
  const badge = document.getElementById("badge-convites");
  if (badge) {
    acao("meus_convites").then(({ ok, dados }) => {
      const n = ok && Array.isArray(dados) ? dados.filter((c) => c.status === "selected").length : 0;
      badge.textContent = String(n);
      badge.hidden = n === 0;
    });
  }
}

// ---------- chat com o assistente (perfil do voluntário e campanha da ONG) ----------
// Remove marcação que os agentes às vezes devolvem (**negrito**, cabeçalhos).
export const limparTexto = (t) => String(t || "").replace(/\*\*(.+?)\*\*/g, "$1").replace(/^#+\s*/gm, "").trim();

// `aplicar(texto)`: quando a resposta traz um plano que dá para aplicar, a mensagem ganha o botão "Aplicar ao plano".
export function montarChat(raiz, { saudacao, crisis_id = null, aplicar = null, podeAplicar = () => true } = {}) {
  const msgs = raiz.querySelector(".chat-msgs");
  const form = raiz.querySelector("form");
  const campo = form.querySelector("textarea");
  const falar = (texto, quem) => {
    const m = el("div", { class: `msg ${quem}`, texto });
    msgs.append(m);
    msgs.scrollTop = msgs.scrollHeight;
    return m;
  };
  if (saudacao) falar(saudacao, "agente");
  campo.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const texto = campo.value.trim();
    if (!texto) return;
    campo.value = "";
    falar(texto, "eu");
    const espera = falar("…", "agente digitando");
    const r = await acao("chat", { corpo: { mensagem: texto, crisis_id } });
    espera.remove();
    const resposta = r.ok ? limparTexto(r.dados.texto) || "Sem resposta." : r.erro;
    const m = falar(resposta, "agente");
    if (r.ok && aplicar && podeAplicar(resposta)) {
      m.append(el("button", { type: "button", class: "botao botao-secundario botao-pequeno", texto: "Aplicar ao plano", onclick: (e) => {
        aplicar(resposta); e.currentTarget.textContent = "Aplicado"; e.currentTarget.disabled = true; } }));
    }
  });
}
