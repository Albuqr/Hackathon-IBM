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
export const seloEstado = (s) => el("span", { class: `estado ${s}`, texto: NOME_STATUS[s] || s });
export const textoItem = (x) => (x.quantidade ? `${x.nome} (${comUnidade(x.quantidade, x.unidade)})` : x.nome);

// Instante de um texto de data da API. Sem fuso ("AAAA-MM-DD HH:MM[:SS[.ffffff]]", com espaço ou T) é UTC: é o que
// gravam o CURRENT_TIMESTAMP do SQLite e o utcnow().isoformat() (o JavaScript leria como hora local). Com fuso, ou só
// a data, como o navegador lê.
const SEM_FUSO = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/;
export function instante(iso) {
  const s = String(iso);
  return new Date(SEM_FUSO.test(s) ? `${s.replace(" ", "T")}Z` : s);
}

const fmtData = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });
export function data(iso) {
  if (!iso) return "—";
  const d = instante(iso);
  return Number.isNaN(d.getTime()) ? "—" : fmtData.format(d);
}

// Número digitado em português: "1.000" é mil, "1,5" é um e meio, "1.500,5" mil e quinhentos e meio. O que fica
// ambíguo ("1.5", "1.00") ou não é número devolve null, para a tela pedir de novo em vez de adivinhar.
export function lerNumero(texto) {
  const s = String(texto ?? "").trim();
  if (!/^-?\d{1,3}(\.\d{3})+(,\d+)?$/.test(s) && !/^-?\d+(,\d+)?$/.test(s)) return null;
  return Number(s.replace(/\./g, "").replace(",", "."));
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

// Conteúdo seguro para tooltips/popups do Leaflet (string vira innerHTML lá dentro).
export const textoSeguro = (s) => el("span", { texto: String(s ?? "") });
// Só links http(s) viram href (bloqueia javascript: vindo de feeds/eventos).
export const linkSeguro = (u) => (/^https?:\/\//i.test(String(u || "")) ? u : null);

// Selo de severidade colorido pela escala do tema.
export const selSev = (s) => el("span", { class: `sev s${nivel(s)}`, style: `background:var(--sev${nivel(s)})`, title: `Severidade ${nivel(s)}`, texto: String(nivel(s)) });

export const SESSAO_TERMINOU = "Sua sessão terminou. Entre de novo.";
const GENERICA = "Confira os dados e tente de novo.";

// Mensagem legível para qualquer falha (inclui respostas que não são JSON, ex.: 502 do proxy).
// Status 0 é o pedido que não teve resposta: sem rede, nada saiu; com rede, o pedido pode ter chegado e só a
// resposta se perdeu, e repetir uma gravação pode duplicar (proposta sem internet, 1.1).
export function mensagemDeErro(status, corpo, { online = globalThis.navigator?.onLine !== false } = {}) {
  if (status === 401) return SESSAO_TERMINOU;
  if (status === 0) return online ? "Não recebemos resposta. Confira antes de repetir."
    : "Sem conexão. Confira a internet do aparelho e tente de novo.";
  const d = corpo && corpo.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return traduzirValidacao(d);
  if (status === 403) return "Seu perfil não pode fazer isto.";
  if (status >= 500) return "Serviço indisponível no momento. Tente de novo.";
  return `Não foi possível concluir (erro ${status}).`;
}

// O 422 da API (lista do pydantic) em português, campo por campo. Nunca devolve o texto em inglês do pydantic.
const CAMPOS = {
  quantidade: "Quantidade", capacidade: "Capacidade", nome: "Nome", nome_mae: "Nome da mãe", cpf: "CPF", pessoas: "Pessoas",
  entrada_em: "Entrada", saida_em: "Saída", title: "Nome da campanha", description: "Descrição", target_volunteers: "Quantas pessoas",
  skills_needed: "Habilidades", urgency: "Urgência", start_date: "Início", end_date: "Fim", motivo: "Motivo", municipios: "Municípios",
  endereco: "Endereço", lat: "Latitude", lon: "Longitude", email: "E-mail", senha: "Senha", phone: "Telefone", orgao: "Órgão",
  unidade: "Unidade", grupo: "Grupo", radius_km: "Raio", mensagem: "Mensagem",
};
const fmtNumero = new Intl.NumberFormat("pt-BR");
const numero = (v) => (typeof v === "number" ? fmtNumero.format(v) : String(v ?? ""));

function fraseDaValidacao(item) {
  const loc = Array.isArray(item?.loc) ? item.loc : [];
  const nome = loc.filter((x) => typeof x === "string" && x in CAMPOS).at(-1);
  const campo = CAMPOS[nome] ?? "Um campo";
  const c = item?.ctx ?? {};
  const i = loc.indexOf("pessoas");
  const pessoa = i >= 0 && Number.isInteger(loc[i + 1]) ? `Pessoa ${loc[i + 1] + 1}: ` : "";
  const frase = {
    greater_than_equal: () => `${campo}: o mínimo é ${numero(c.ge)}.`,
    greater_than: () => `${campo}: precisa ser maior que ${numero(c.gt)}.`,
    less_than_equal: () => `${campo}: o máximo é ${numero(c.le)}.`,
    less_than: () => `${campo}: precisa ser menor que ${numero(c.lt)}.`,
    string_too_short: () => `${campo}: use pelo menos ${numero(c.min_length)} caracteres.`,
    string_too_long: () => `${campo}: use até ${numero(c.max_length)} caracteres.`,
    too_long: () => (nome === "pessoas" ? `Registre até ${numero(c.max_length)} pessoas por chegada.`
      : `${campo}: no máximo ${numero(c.max_length)} itens.`),
    too_short: () => `${campo}: inclua pelo menos ${numero(c.min_length)}.`,
    missing: () => `Preencha o campo ${campo}.`,
    int_parsing: () => `${campo}: use só números.`,
    float_parsing: () => `${campo}: use só números.`,
    decimal_parsing: () => `${campo}: use só números.`,
    int_from_float: () => `${campo}: use um número inteiro.`,
    literal_error: () => `${campo}: escolha uma das opções.`,
    enum: () => `${campo}: escolha uma das opções.`,
    bool_parsing: () => `${campo}: escolha uma das opções.`,
    finite_number: () => `${campo}: use um número válido.`,
  }[item?.type];
  return frase ? pessoa + frase() : GENERICA;
}

export function traduzirValidacao(lista) {
  const frases = [];
  for (const item of Array.isArray(lista) ? lista : []) {
    const f = fraseDaValidacao(item);
    if (!frases.includes(f)) frases.push(f);
  }
  return frases.length ? frases.join(" ") : GENERICA;
}

// Chama o encaminhador. Devolve { ok, status, dados, erro, semRede, talvezGravado } e nunca lança.
// semRede: o aparelho estava sem rede, e nada saiu. talvezGravado: sem resposta (status 0) ou erro do servidor
// (>= 500, que também vem de proxy ou de conexão cortada depois do envio): a gravação pode ter acontecido, e a tela
// confere antes de repetir (proposta sem internet, 1.1 e 1.2). Com 401, avisa a tela (br:sessao) para oferecer o Entrar.
export async function acao(nome, { p, q, corpo } = {}) {
  let r;
  try {
    r = await fetch(`/brasil/acao/${encodeURIComponent(nome)}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ p, q, corpo }),
    });
  } catch {
    const semRede = globalThis.navigator?.onLine === false;
    return { ok: false, status: 0, dados: null, erro: mensagemDeErro(0, null, { online: !semRede }), semRede, talvezGravado: true };
  }
  let dados = null;
  try { dados = await r.json(); } catch { /* corpo não-JSON */ }
  if (r.ok) return { ok: true, status: r.status, dados, erro: null, semRede: false, talvezGravado: false };
  if (r.status === 401 && typeof document !== "undefined") document.dispatchEvent?.(new CustomEvent("br:sessao"));
  return { ok: false, status: r.status, dados, erro: mensagemDeErro(r.status, dados), semRede: false, talvezGravado: r.status >= 500 };
}

// Aviso curto no rodapé da tela (some sozinho).
export function toast(texto) {
  const t = el("div", { class: "toast", role: "status", texto });
  document.body.append(t);
  setTimeout(() => t.remove(), 3200);
}

// Mostra um aviso (ok/erro) num elemento .aviso. O de erro é levado até a vista: o #msg fica no começo da página,
// longe do botão tocado.
export function avisar(alvo, texto, ok = false) {
  if (!alvo) return;
  alvo.hidden = !texto;
  alvo.className = ok ? "aviso ok" : "aviso";
  alvo.textContent = texto || "";
  if (texto && !ok) alvo.scrollIntoView?.({ block: "nearest" });
}

// O erro de uma ação logo depois de `perto` (um p.erro-campo com role=alert, criado ou reaproveitado); texto vazio o
// tira. `perto` nunca pode ser filho direto de ul ou ol: o p ficaria solto na lista, o HTML fica inválido e o leitor de
// tela conta um item a mais. Para um item de lista, passe um elemento de dentro do li (por exemplo, o .item-texto).
export function erroPerto(perto, texto) {
  if (!perto) return null;
  const vizinho = perto.nextElementSibling;
  let p = vizinho && vizinho.getAttribute("data-erro-perto") !== null ? vizinho : null;
  if (!texto) { p?.remove(); return null; }
  if (!p) {
    p = el("p", { class: "erro-campo", role: "alert", "data-erro-perto": true });
    perto.after(p);
  }
  p.textContent = texto;
  p.scrollIntoView?.({ block: "nearest" });
  return p;
}

// Ação de um botão: desliga o botão durante o pedido (com o texto `fazendo`, se veio), religa depois e mostra o erro
// perto dele (em `perto`, ou depois das .acoes do botão, ou depois do botão). No sucesso tira o erro e escreve `msg`
// no aviso, se veio. Devolve o resultado de acao(). Não serve para gravação que duplica se repetida: ali a tela olha
// r.talvezGravado antes de deixar repetir.
export async function executar(botao, nome, pedido, { fazendo, perto, msg } = {}) {
  const rotulo = botao.textContent;
  const alvo = perto ?? botao.closest?.(".acoes") ?? botao;
  botao.disabled = true;
  if (fazendo) botao.textContent = fazendo;
  const r = await acao(nome, pedido);
  botao.disabled = false;
  if (fazendo) botao.textContent = rotulo;
  if (r.ok) {
    erroPerto(alvo, "");
    if (msg) avisar(msg, "");
  } else {
    erroPerto(alvo, r.erro);
  }
  return r;
}

// Com algo digitado e não enviado, o navegador pergunta antes de sair da tela (temRascunho() diz se há). O Sair fica
// de fora: depois de um toque nele, não pergunta. Devolve a função que tira a proteção.
let saindo = false;
export function protegerSaida(temRascunho, alvo = globalThis) {
  const ouvinte = (e) => {
    if (saindo || !temRascunho()) return;
    e.preventDefault();
    e.returnValue = "";
  };
  alvo.addEventListener("beforeunload", ouvinte);
  return () => alvo.removeEventListener("beforeunload", ouvinte);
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

// ---------- shell: tema, barra lateral, menu, badge, status da coleta ----------
const guardar = (k, v) => { try { localStorage.setItem(k, v); } catch { /* sem armazenamento */ } };
const ler = (k) => { try { return localStorage.getItem(k); } catch { return null; } };

export function temaAtual() { return document.documentElement.dataset.theme || "light"; }
// Cor da barra do sistema (meta theme-color do app instalável) em cada tema: o --papel-claro de brasil.css, como em
// _cabeca.html e em COR_DA_BARRA de frontend/brasil/__init__.py.
export const COR_DA_BARRA = { light: "#ffffff", dark: "#1d1d1f" };
export function aplicarTema(t) {
  document.documentElement.dataset.theme = t;
  const barra = document.querySelector('meta[name="theme-color"]');
  if (barra) barra.content = COR_DA_BARRA[t] ?? COR_DA_BARRA.light;
  document.dispatchEvent(new CustomEvent("br:tema", { detail: t }));
}

export function iniciarShell() {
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
  // badge de convites pendentes (FR-016)
  if (document.querySelector('[data-badge="convites"]')) {
    acao("meus_convites").then(({ ok, dados }) => {
      marcarConvites(ok && Array.isArray(dados) ? dados.filter(convitePendente).length : 0);
    });
  }
  // Telas e dados não ficam no aparelho (ADR 0006 e 0017). A tela que volta da memória do Voltar (bfcache) é pedida
  // de novo ao servidor, que confere a sessão.
  globalThis.addEventListener?.("pageshow", (e) => { if (e.persisted) location.reload(); });
  // Sair que limpa: o toque no Sair esvazia a tela antes de a navegação sair. Sem rede o Sair não chega ao servidor
  // (a página sem conexão avisa), e a tela anterior não pode ficar na memória do Voltar com dados de pessoas.
  for (const sair of document.querySelectorAll('a[href$="/brasil/sair"]')) {
    sair.addEventListener("click", () => {
      saindo = true;
      document.querySelector(".principal")?.replaceChildren();
      for (const sel of [".quem-nome", ".avatar"]) { const n = document.querySelector(sel); if (n) n.textContent = ""; }
      document.querySelector("nav.abas")?.replaceChildren();
    });
  }
  // Sessão que terminou no meio de uma ação (401 em acao()): uma faixa só, com o caminho para entrar de novo.
  // Tela que já trata o 401 sozinha (o painel do Regional, com "O painel parou de atualizar" e o próprio Entrar) marca
  // um contêiner com data-trata-sessao, e a faixa não aparece: senão seriam duas mensagens e dois Entrar.
  document.addEventListener("br:sessao", () => {
    if (document.querySelector(".aviso-sessao") || document.querySelector("[data-trata-sessao]")) return;
    const aviso = el("div", { class: "aviso-sessao", role: "alert" },
      [`${SESSAO_TERMINOU} `, el("a", { href: "/brasil/entrar", texto: "Entrar" })]);
    (document.querySelector(".principal") ?? document.body).prepend(aviso);
  });
}

// Convite que ainda espera a resposta da voluntária: escolhida numa campanha que continua ativa (sem campanha_status,
// conta como ativa).
export const convitePendente = (c) => c?.status === "selected" && (c.campanha_status ?? "active") === "active";

// Badge de convites pendentes: o do menu do topo e o da aba do celular mostram o mesmo número. O número no badge é só
// visual; o leitor de tela lê o texto do span ao lado ("Minhas campanhas, 2 convites esperando resposta").
export function marcarConvites(n) {
  for (const b of document.querySelectorAll('[data-badge="convites"]')) {
    b.textContent = String(n);
    b.hidden = n === 0;
  }
  for (const s of document.querySelectorAll('[data-badge-leitor="convites"]')) {
    s.textContent = n ? `, ${n} convite${n === 1 ? "" : "s"} esperando resposta` : "";
    s.hidden = n === 0;
  }
}

// ---------- chat com o assistente (perfil do voluntário e campanha da ONG) ----------
// Remove marcação que os agentes às vezes devolvem (**negrito**, cabeçalhos).
export const limparTexto = (t) => String(t || "").replace(/\*\*(.+?)\*\*/g, "$1").replace(/^#+\s*/gm, "").trim();

// `aplicar(texto)`: quando a resposta traz um plano que dá para aplicar, a mensagem ganha o botão "Aplicar ao plano".
// A mensagem tem o limite da API (2.000 caracteres, inteligencia.py); enquanto a resposta não chega, não sai outra; na
// falha, o texto volta ao campo.
const LIMITE_DO_CHAT = 2000;
export function montarChat(raiz, { saudacao, crisis_id = null, aplicar = null, podeAplicar = () => true } = {}) {
  const msgs = raiz.querySelector(".chat-msgs");
  const form = raiz.querySelector("form");
  const campo = form.querySelector("textarea");
  if (campo.getAttribute("maxlength") == null) campo.maxLength = LIMITE_DO_CHAT;
  const limite = campo.maxLength > 0 ? campo.maxLength : LIMITE_DO_CHAT;
  const conferirLimite = () => erroPerto(form, campo.value.length >= limite
    ? `A mensagem chegou ao limite de ${numero(limite)} caracteres.` : "");
  let esperando = false;
  const falar = (texto, quem) => {
    const m = el("div", { class: `msg ${quem}`, texto });
    msgs.append(m);
    msgs.scrollTop = msgs.scrollHeight;
    return m;
  };
  if (saudacao) falar(saudacao, "agente");
  campo.addEventListener("input", conferirLimite);
  campo.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const texto = campo.value.trim();
    if (esperando || !texto) return;
    esperando = true;
    const enviar = form.querySelector("[type=submit]");
    if (enviar) enviar.disabled = true;
    campo.value = "";
    erroPerto(form, "");
    falar(texto, "eu");
    const espera = falar("…", "agente digitando");
    const r = await acao("chat", { corpo: { mensagem: texto, crisis_id } });
    espera.remove();
    esperando = false;
    if (enviar) enviar.disabled = false;
    if (!r.ok && !campo.value) { campo.value = texto; conferirLimite(); }
    const resposta = r.ok ? limparTexto(r.dados.texto) || "Sem resposta." : r.erro;
    const m = falar(resposta, "agente");
    if (r.ok && aplicar && podeAplicar(resposta)) {
      m.append(el("button", { type: "button", class: "botao botao-secundario botao-pequeno", texto: "Aplicar ao plano", onclick: (e) => {
        aplicar(resposta); e.currentTarget.textContent = "Aplicado"; e.currentTarget.disabled = true; } }));
    }
  });
}
