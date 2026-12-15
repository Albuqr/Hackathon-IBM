// Dash Brasil — Gestor Regional (ADR 0011): o painel (mapa da cobertura e os abrigos que ele vê) e a escolha dos
// municípios. A API decide quem vê o quê; aqui só se desenha. Pessoas só em contagem, nunca nomes.
import { el, acao, avisar, textoSeguro, toast, comUnidade } from "./cliente.js";
import { css, lerCores, estiloMun, camadaMunicipios, camadaUfs } from "./camadas.js";

const umaCasa = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const num = new Intl.NumberFormat("pt-BR");
const porNome = (a, b) => a.nome.localeCompare(b.nome, "pt-BR");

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

// "Água (200 litros)", "Ambulância (1 veículo)" ou só "Equipe de saúde" quando não há quantidade.
export const textoItem = (x) => (x.quantidade ? `${x.nome} (${comUnidade(x.quantidade, x.unidade)})` : x.nome);

// Pontos para o mapa, só dos abrigos com local.
export const marcasAbrigos = (abrigos) =>
  abrigos.filter((a) => a.lat != null && a.lon != null).map((a) => ({ id: a.id, lat: a.lat, lon: a.lon, rotulo: a.nome, verificado: a.verificado }));

// Lista de municípios cobertos: incluir sem repetir (em ordem de nome), tirar pelo id.
export const incluirMunicipio = (lista, m) => (lista.some((x) => x.id === m.id) ? lista : [...lista, m].sort(porNome));
export const tirarMunicipio = (lista, id) => lista.filter((x) => x.id !== id);
export const MAXIMO_MUNICIPIOS = 200;  // o mesmo limite da API (cobertura.MUNICIPIOS_POR_REGIONAL)

// ---------- painel ----------

const NOME_STATUS = { urgente: "Urgente", precisa: "Precisa", sobrando: "Sobrando" };

function itens(titulo, lista) {
  return lista.length > 0 && el("div", { class: "regional-itens" }, [
    el("h4", { texto: titulo }),
    el("ul", {}, lista.map((x) => el("li", {}, [el("span", { class: `estado ${x.status}`, texto: NOME_STATUS[x.status] }), ` ${textoItem(x)}`]))),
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
    const abrir = el("button", { type: "button", class: "botao botao-primario", texto: "Verificar" });
    const confirmar = el("div", { class: "regional-confirmar", hidden: true }, [
      el("p", { class: "dica", texto: "Verificado, o abrigo passa a buscar pessoas em todos os abrigos. Não dá para desfazer." }),
      el("div", { class: "acoes" }, [
        el("button", { type: "button", class: "botao botao-primario", texto: "Confirmar verificação",
          onclick: chamar("verificar_abrigo", `${a.nome}: verificado`) }),
        el("button", { type: "button", class: "botao botao-neutro", texto: "Cancelar",
          onclick: () => { confirmar.hidden = true; abrir.hidden = false; abrir.focus(); } })])]);
    abrir.addEventListener("click", () => { abrir.hidden = true; confirmar.hidden = false; confirmar.querySelector("button").focus(); });
    acoes.append(abrir);
    art.append(confirmar);
  }
  return art;
}

export function iniciarPainel(raiz, { msg, painel, mapa }) {
  let abrigos = ordenarAbrigos(painel.abrigos);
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
  const marcadores = new Map();
  const trocar = (novo) => {
    abrigos = abrigos.map((a) => (a.id === novo.id ? novo : a));
    desenhar();
    marcadores.get(novo.id)?.setIcon(iconeAbrigo(novo.verificado));
    document.getElementById(`abrigo-${novo.id}`)?.focus();
  };
  desenhar();
  if (mapa) montarMapa(mapa, painel.abrigos, marcadores);
}

const iconeAbrigo = (verificado) => L.divIcon({ className: verificado ? "marca-abrigo" : "marca-abrigo nv", iconSize: [22, 22] });

// marcadores: id do abrigo → marcador, preenchido aqui para o painel trocar o ícone depois de verificar.
async function montarMapa(caixa, abrigos, marcadores) {
  const r = await acao("mapa_regional");
  if (!r.ok || !window.L || !r.dados.limites) {
    caixa.replaceChildren(el("p", { class: "dica", texto: r.ok ? (r.dados.limites ? "Não foi possível carregar o mapa." : "Sem municípios ainda.") : r.erro }));
    return;
  }
  caixa.replaceChildren();
  // a cobertura no verde do tema (o laranja é das crises)
  const ler = () => ({ ...lerCores(), mun: css("--verde-suave"), munTraco: css("--verde") });
  let cores = ler();
  const mapa = L.map(caixa, { zoomSnap: 0.5 }).fitBounds(r.dados.limites);
  mapa.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>').addAttribution("IBGE");
  const mun = camadaMunicipios(r.dados.municipios, () => cores).addTo(mapa);
  const ufs = camadaUfs(r.dados.estados, () => cores).addTo(mapa);
  for (const m of marcasAbrigos(abrigos)) {
    const marcador = L.marker([m.lat, m.lon], { icon: iconeAbrigo(m.verificado), title: m.rotulo, alt: m.rotulo })
      .bindTooltip(textoSeguro(m.rotulo), { direction: "top", offset: [0, -8] })
      .on("click", () => { const c = document.getElementById(`abrigo-${m.id}`); c?.scrollIntoView({ block: "center" }); c?.focus({ preventScroll: true }); })
      .addTo(mapa);
    marcadores.set(m.id, marcador);
  }
  document.addEventListener("br:tema", () => {
    cores = ler();
    mun.setStyle(() => estiloMun(cores));
    ufs.setStyle({ color: cores.uf });
  });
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
