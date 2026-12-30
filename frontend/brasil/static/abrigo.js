// Dash Brasil — gestor de abrigo (ADR 0005): cadastrar/editar o abrigo em etapas; no painel, o seletor de abrigo,
// o mapa do abrigo e o botão de verificação de teste.
// Cadastro leve para sinal fraco: sem mapa; o local vem do GPS do navegador ou de lat/lon digitados, e a API devolve o município.
import { el, acao, avisar, nivel, textoSeguro, lerNumero, erroPerto, protegerSaida, comConfirmacao } from "./cliente.js";
import { checklist, continuar } from "./etapas.js";
import { criarEtapaLocal, lugarTexto } from "./local.js";
import { grupoDe, ordemDeDesenho, raioMarcador } from "./visao.js";
import { lerCores, estiloMun, camadaMunicipios, camadaUfs, motorPixels, focoNoPonto, opcoesDeToque, avisarDoisDedos } from "./camadas.js";

const TIPO = { temporario: "Temporário", permanente: "Permanente" };
const linhaAcoes = (...f) => el("div", { class: "acoes" }, f);
const fmtInteiro = new Intl.NumberFormat("pt-BR");
const plural = (n, um, varios) => `${fmtInteiro.format(n)} ${n === 1 ? um : varios}`;  // "1.000 pessoas"

// Capacidade: um inteiro de 1 a 100.000 (o limite da API).
export const CAPACIDADE_MAXIMA = 100000;
export const DICA_CAPACIDADE = "A capacidade vai de 1 a 100.000 pessoas.";
export const capacidadeValida = (n) => Number.isInteger(n) && n >= 1 && n <= CAPACIDADE_MAXIMA;

// Salvar a edição derruba a aprovação do admin (ADR 0011, aprovacoes.py) quando o abrigo era sensível e deixa de ser,
// ou muda de município: aí o Salvar pede confirmação, com a consequência escrita.
export function precisaConfirmarAoSalvar(editar, A) {
  if (!editar?.sensivel) return false;
  if (!A.sensivel) return true;
  return Boolean(A.lugar) && (A.lugar.municipio !== editar.municipio || A.lugar.uf !== editar.uf);
}
export const AVISO_APROVACAO = "Ao tirar Sensível (ou mudar de município), a aprovação do admin para este abrigo cai. Se ele continuar sensível, nenhum Regional vê os pedidos até o admin aprovar de novo.";

// O abrigo como a tela de edição o carregou: vai junto no Salvar, e a API recusa (409) se ele mudou em outra tela.
export function vistoAoAbrir(editar) {
  return { nome: editar.nome, endereco: editar.endereco, lat: editar.lat, lon: editar.lon, capacidade: editar.capacidade,
    tipo: editar.tipo, ativo: editar.ativo, sensivel: editar.sensivel, crises: editar.crises.map((c) => c.id).sort() };
}

// raiz: onde montar as etapas · msg: elemento .aviso · editar: abrigo vindo da API (ou null para criar) · painel: URL do painel
export function iniciarCadastro(raiz, { msg, editar = null, painel }) {
  const A = editar
    ? { nome: editar.nome, tipo: editar.tipo, endereco: editar.endereco || "", lat: editar.lat, lon: editar.lon,
        lugar: { municipio: editar.municipio, uf: editar.uf }, capacidade: editar.capacidade, ativo: editar.ativo,
        sensivel: editar.sensivel, crises: new Map(editar.crises.map((c) => [c.id, c])) }
    : { nome: "", tipo: "temporario", endereco: "", lat: null, lon: null, lugar: null, capacidade: 50, ativo: true,
        sensivel: false, crises: new Map() };
  const antes = editar ? vistoAoAbrir(editar) : null;
  const corpoDe = () => ({ nome: A.nome, endereco: A.endereco, lat: A.lat, lon: A.lon, capacidade: A.capacidade, tipo: A.tipo,
    ativo: A.ativo, sensivel: A.sensivel, crises: [...A.crises.keys()] });
  // Sair da tela com o rascunho mudado pergunta antes (o voltar do celular sairia sem aviso)
  const inicial = JSON.stringify(corpoDe());
  const soltarSaida = protegerSaida(() => JSON.stringify(corpoDe()) !== inicial);

  // ---------- 1. nome e tipo ----------
  const etapaNome = {
    nome: "Nome e tipo", pergunta: "Como o abrigo se chama?", ajuda: "O nome que as equipes e as famílias conhecem.",
    resumo: () => `${A.nome} · ${TIPO[A.tipo]}`,
    valida: () => A.nome.trim().length >= 2,
    corpo(c, ok) {
      const pode = () => A.nome.trim().length >= 2;
      const b = continuar("Continuar", pode);
      const nome = el("input", { value: A.nome, maxlength: "200", autocomplete: "off", placeholder: "ex.: Ginásio Municipal",
        oninput: (e) => { A.nome = e.target.value; b.disabled = !pode(); } });
      const tipo = el("div", { class: "segmentado", role: "group", "aria-label": "Tipo de abrigo" },
        Object.entries(TIPO).map(([k, v]) => el("button", { type: "button", "aria-pressed": String(A.tipo === k), texto: v,
          onclick: () => { A.tipo = k; for (const x of tipo.children) x.setAttribute("aria-pressed", String(x.textContent === v)); } })));
      c.append(el("label", { class: "rotulo" }, ["Nome do abrigo", nome]), el("div", { class: "rotulo" }, ["Tipo", tipo]),
        el("p", { class: "dica", texto: "Temporário: montado para esta crise (escola, ginásio). Permanente: abrigo que já existia." }), linhaAcoes(b));
      b.addEventListener("click", () => { A.nome = A.nome.trim(); ok(); });
    },
  };

  // ---------- 2. local ----------
  const etapaLocal = criarEtapaLocal(A, { acaoMunicipio: "municipio_abrigo",
    ajuda: "Use a localização do celular estando no abrigo, ou digite latitude e longitude." });

  // ---------- 3. capacidade ----------
  const etapaCapacidade = {
    nome: "Capacidade", pergunta: "Quantas pessoas cabem?", ajuda: "Quantas pessoas o abrigo consegue receber para dormir.",
    resumo: () => plural(A.capacidade, "pessoa", "pessoas"),
    valida: () => capacidadeValida(A.capacidade),
    corpo(c, ok) {
      const pode = () => capacidadeValida(A.capacidade);
      const b = continuar("Continuar", pode);
      const dica = el("p", { class: "erro-campo", id: "dica-capacidade", "aria-live": "polite" });
      const mostrar = () => { b.disabled = !pode(); dica.textContent = pode() ? "" : DICA_CAPACIDADE; };
      // texto, e não number: "1.000" é mil (lerNumero), e o que não é inteiro de 1 a 100.000 diz por quê
      const cap = el("input", { type: "text", inputmode: "numeric", autocomplete: "off", "aria-describedby": "dica-capacidade",
        value: A.capacidade == null ? "" : String(A.capacidade),
        oninput: (e) => { A.capacidade = lerNumero(e.target.value); mostrar(); } });
      c.append(el("label", { class: "rotulo" }, ["Capacidade (pessoas)", cap]), dica, linhaAcoes(b));
      mostrar();
      b.addEventListener("click", ok);
    },
  };

  // ---------- 4. situação ----------
  const etapaSituacao = {
    nome: "Situação", pergunta: "Como está o abrigo agora?", ajuda: "Dá para mudar depois, a qualquer momento.",
    resumo: () => [A.ativo ? "Ativo" : "Inativo", A.sensivel ? "sensível" : editar?.sensivel ? "deixa de ser sensível" : null]
      .filter(Boolean).join(" · "),
    corpo(c, ok) {
      const ativo = el("input", { type: "checkbox", checked: A.ativo, onchange: (e) => { A.ativo = e.target.checked; } });
      const sensivel = el("input", { type: "checkbox", checked: A.sensivel, onchange: (e) => { A.sensivel = e.target.checked; } });
      const b = continuar();
      c.append(el("label", { class: "interruptor" }, [el("span", { texto: "Ativo, recebendo pessoas" }), ativo]),
        el("label", { class: "interruptor" }, [el("span", { texto: "Abrigo sensível" }), sensivel]),
        el("p", { class: "dica", texto: "Sensível (abrigo de proteção, como de mulheres ou crianças): o local não deve ser divulgado e as pessoas daqui não aparecem na busca de outros abrigos. Os pedidos só chegam ao Regional depois que o admin aprova." }),
        linhaAcoes(b));
      b.addEventListener("click", ok);
    },
  };

  // ---------- 5. crises (opcional) ----------
  const etapaCrises = {
    nome: "Crises", pergunta: "Atende a alguma crise?", ajuda: "Opcional. Marque as crises cujas famílias o abrigo recebe.",
    resumo: () => (A.crises.size ? plural(A.crises.size, "crise vinculada", "crises vinculadas") : "Nenhuma crise vinculada"),
    async corpo(c, ok) {
      const b = continuar(A.crises.size ? "Continuar" : "Pular");
      const atualizarBotao = () => { b.textContent = A.crises.size ? "Continuar" : "Pular"; };
      const busca = el("input", { type: "search", placeholder: "ex.: chuva Porto Alegre", autocomplete: "off", "aria-label": "Buscar crise" });
      const lista = el("ul", { class: "lista" }, [el("li", { class: "vazio", texto: "Carregando crises…" })]);
      const linha = (x) => el("label", { class: "item" }, [
        el("input", { type: "checkbox", checked: A.crises.has(x.id), onchange: (e) => { e.target.checked ? A.crises.set(x.id, x) : A.crises.delete(x.id); atualizarBotao(); } }),
        el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: x.title }), el("span", { class: "item-meta", texto: x.uf || "" })]),
      ]);
      async function carregar() {
        const q = busca.value.trim();
        const r = await acao("crises", { q: q ? { q, limite: 20 } : { uf: A.lugar?.uf || "", limite: 15 } });
        const achadas = r.ok ? r.dados : [];
        const marcadas = [...A.crises.values()].filter((x) => !achadas.some((y) => y.id === x.id));
        lista.replaceChildren(...([...marcadas, ...achadas].length ? [...marcadas, ...achadas].map(linha)
          : [el("li", { class: "vazio", texto: r.ok ? (q ? "Nenhuma crise com esse nome." : "Nenhuma crise ativa na sua UF agora.") : r.erro })]));
      }
      let t;
      busca.addEventListener("input", () => { clearTimeout(t); t = setTimeout(carregar, 300); });
      c.append(el("label", { class: "rotulo" }, [A.lugar?.uf ? `Crises ativas em ${A.lugar.uf}, ou busque outra` : "Busque a crise", busca]), lista, linhaAcoes(b));
      b.addEventListener("click", ok);
      await carregar();
    },
  };

  // ---------- 6. criar ----------
  const etapaCriar = {
    nome: editar ? "Salvar" : "Criar", pergunta: editar ? "Salvar as mudanças?" : "Tudo certo?",
    ajuda: editar ? "As mudanças valem na hora." : "O abrigo já funciona assim que for criado, marcado como não verificado.",
    resumo: () => "",
    corpo(c) {
      const dl = el("dl", { class: "revisao" });
      for (const [k, v] of [["Abrigo", `${A.nome} · ${TIPO[A.tipo]}`], ["Local", [lugarTexto(A), A.endereco].filter(Boolean).join(" · ")],
        ["Capacidade", plural(A.capacidade, "pessoa", "pessoas")], ["Situação", etapaSituacao.resumo()],
        ["Crises", A.crises.size ? [...A.crises.values()].map((x) => x.title).join(", ") : "Nenhuma"]]) dl.append(el("dt", { texto: k }), el("dd", { texto: v }));
      const rotuloBotao = editar ? "Salvar alterações" : "Criar abrigo";
      const cancelar = el("a", { class: "texto-link pequeno", href: painel, texto: "Cancelar" });
      // Grava e devolve o erro (ou nada, saindo da tela). Na edição, leva o abrigo como a tela o viu (antes).
      const gravar = async () => {
        const corpo = { ...corpoDe(), ...(antes && { antes }) };
        const r = editar ? await acao("editar_abrigo", { p: { abrigo_id: editar.id }, corpo }) : await acao("criar_abrigo", { corpo });
        if (!r.ok) return r.erro;
        avisar(msg, "");
        soltarSaida();
        location.href = `${painel}?abrigo=${r.dados.id}&${editar ? "salvo" : "criado"}=1`;
        return null;
      };
      if (editar && precisaConfirmarAoSalvar(editar, A)) {
        const { botao, caixa } = comConfirmacao({ rotulo: rotuloBotao, aviso: AVISO_APROVACAO, confirmar: "Salvar mesmo assim",
          fazendo: "Salvando…", fazer: gravar, desistir: "Voltar",
          classes: { abrir: "pilula", confirmar: "pilula", cancelar: "texto-link pequeno" } });
        c.append(dl, linhaAcoes(botao, cancelar), caixa);
        return;
      }
      const b = continuar(rotuloBotao);
      const acoes = linhaAcoes(b, cancelar);
      c.append(dl, acoes);
      b.addEventListener("click", async () => {
        b.disabled = true; b.textContent = editar ? "Salvando…" : "Criando…";
        erroPerto(acoes, "");
        const erro = await gravar();
        if (!erro) return;
        erroPerto(acoes, erro);  // junto do botão: no celular, o topo da página fica fora da vista
        b.disabled = false; b.textContent = rotuloBotao; b.focus();
      });
    },
  };

  const etapas = [etapaNome, etapaLocal, etapaCapacidade, etapaSituacao, etapaCrises, etapaCriar];
  checklist(raiz, {
    titulo: editar ? "Editar abrigo" : "Cadastrar abrigo",
    sub: editar ? "Abra a etapa que quer mudar e salve no fim." : "Seis etapas curtas. Nada é salvo até a última.",
    etapas,
    inicio: editar ? { feitas: [0, 1, 2, 3, 4], atual: 5 } : { atual: 0 },
  });
}

// ---------- mapa do abrigo ----------
// A API devolve só este abrigo, as crises ativas a até ~10 km (limites) e a malha de ~40 km em volta;
// aqui nada é filtrado, só desenhado, com as mesmas camadas de fundo do Mapa.
export const ZOOM = Object.freeze({ inicial: 11, minimo: 10, maximo: 12 });
export const rotuloCrise = (c) => `Crise: ${c.title} (sev ${nivel(c.severity)})`;

// Opções do Leaflet: centrado no abrigo e preso aos limites.
export function opcoesDoMapa({ abrigo, limites }) {
  return { center: [abrigo.lat, abrigo.lon], zoom: ZOOM.inicial, minZoom: ZOOM.minimo, maxZoom: ZOOM.maximo,
    maxBounds: limites, maxBoundsViscosity: 1 };
}

// Distância em km entre dois pontos {lat, lon} (haversine).
export function distanciaKm(a, b) {
  const rad = (g) => (g * Math.PI) / 180;
  const h = Math.sin(rad(b.lat - a.lat) / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(rad(b.lon - a.lon) / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(h));
}

// Lista embaixo do mapa: só as crises a até 10 km (a caixa da API é quadrada, então a quina chega a ~14 km),
// da mais perto para a mais longe.
const umaCasa = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
export function crisesPerto({ abrigo, crises }, km = 10) {
  return crises.map((c) => ({ c, km: distanciaKm(abrigo, c) })).filter((x) => x.km <= km).sort((x, y) => x.km - y.km)
    .map(({ c, km: d }) => ({ id: c.id, texto: `${c.title} · sev ${nivel(c.severity)} · ${umaCasa.format(d)} km` }));
}

// O que desenhar, de baixo para cima: as crises (cor = tipo, tamanho = severidade, como no mapa) e o abrigo por cima,
// num quadrado verde para não se confundir com as crises, que são círculos. No modo Pixels as crises viram pixels.
export function marcas({ abrigo, crises }, { pixels = false } = {}) {
  return [
    ...ordemDeDesenho(pixels ? [] : crises).map((c) => ({ lat: c.lat, lon: c.lon, raio: raioMarcador(c.severity), grupo: grupoDe(c.crisis_type),
      tracejada: c.verificacao === "nao_verificada", rotulo: rotuloCrise(c) })),
    { lat: abrigo.lat, lon: abrigo.lon, abrigo: true, rotulo: abrigo.nome },
  ];
}

// No modo Pixels a malha dos municípios sai (o fundo vira a grade); fica só o traço, um pouco mais forte que no modo
// Municípios para aparecer entre as células, e a UF mais forte ainda. Sem hover: não esconde o nome da crise.
// cores: função que devolve as cores atuais (o tema pode mudar depois de montar).
export function opcoesContorno(cores) {
  const base = { pane: "contornos", interactive: false };
  return {
    mun: { ...base, style: () => ({ fill: false, color: cores().contorno, weight: 0.7, opacity: 1 }) },
    uf: { ...base, style: () => ({ fill: false, color: cores().uf, weight: 1.4, opacity: 1 }) },
  };
}

async function montarMapa(caixa) {
  const r = await acao("mapa_abrigo", { p: { abrigo_id: caixa.dataset.abrigo } });
  if (!r.ok || !window.L) {
    caixa.replaceChildren(el("p", { class: "dica", texto: r.ok ? "Não foi possível carregar o mapa." : r.erro }));
    document.querySelector(".abrigo-perto")?.setAttribute("hidden", "");
    return;
  }
  caixa.replaceChildren();
  const perto = crisesPerto(r.dados);
  document.getElementById("crises-perto")?.replaceChildren(...(perto.length
    ? perto.map((x) => el("li", { texto: x.texto }))
    : [el("li", { class: "dica", texto: "Nenhuma crise ativa a até 10 km" })]));
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  let cores = lerCores();
  const mapa = L.map(caixa, { ...opcoesDoMapa(r.dados), ...opcoesDeToque() });  // no toque, um dedo rola a página
  avisarDoisDedos(mapa);
  mapa.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>').addAttribution("IBGE · INPE · CEMADEN · INMET");
  const mun = camadaMunicipios(r.dados.municipios, () => cores).addTo(mapa);
  const ufs = camadaUfs(r.dados.estados, () => cores).addTo(mapa);
  const camada = L.layerGroup().addTo(mapa);
  const icone = L.divIcon({ className: "marca-abrigo", iconSize: [22, 22] });
  let modo = "municipios";
  // Modo Pixels: o mesmo motor do Mapa (camadas.js), com a malha que a API mandou como máscara (~500 m).
  const painelPixels = mapa.createPane("pixels");
  painelPixels.style.zIndex = 450;
  painelPixels.style.pointerEvents = "none";
  const pixels = motorPixels(mapa, painelPixels, el("canvas", { "aria-hidden": "true", class: "abrigo-pixels" }),
    { feicoes: r.dados.municipios.features, passo: 0.005, crises: () => r.dados.crises, cores: () => cores, ativo: () => modo === "pixels" });
  // por cima da grade e embaixo do abrigo; sem hover, para não esconder o nome da crise nas células acesas
  const painel = mapa.createPane("contornos");
  painel.style.zIndex = 460;
  painel.style.pointerEvents = "none";
  const oc = opcoesContorno(() => cores);
  const contorno = L.geoJSON(r.dados.municipios, oc.mun), ufsContorno = L.geoJSON(r.dados.estados, oc.uf);
  const contornos = L.layerGroup([contorno, ufsContorno]);
  // Pontaria do modo Pixels, num só handler (mouse e toque): o nome numa dica do Leaflet que segue o mouse (o title do
  // contêiner só aparecia com o mouse parado). Prioridade em alvoDoPonteiro; o município realça como no modo Municípios.
  const dica = L.tooltip({ direction: "top", offset: [0, -8] });
  const camadaDe = new Map();
  contorno.eachLayer((l) => camadaDe.set(l.feature, l));
  let realce = null;
  // no toque, o navegador manda mouseout logo depois do click: a dica do toque fica até o próximo toque
  let toque = false;
  for (const t of ["pointermove", "pointerdown"]) mapa.getContainer().addEventListener(t, (e) => { toque = e.pointerType !== "mouse"; });
  const realcar = (camadaMun) => {
    if (camadaMun === realce) return;
    if (realce) contorno.resetStyle(realce);
    realce = camadaMun;
    realce?.setStyle({ color: cores.munFoco, weight: 1.5 });
  };
  const soltar = () => { mapa.closeTooltip(dica); realcar(null); };
  const apontar = (e) => {
    if (modo !== "pixels") return soltar();
    const sobreAbrigo = Boolean(e.originalEvent.target.closest?.(".marca-abrigo"));
    const vista = sobreAbrigo ? null : pixels.vista();
    pixels.pairar(focoNoPonto(vista, e.containerPoint));
    const alvo = alvoDoPonteiro({ sobreAbrigo, abrigo: r.dados.abrigo, toque, crise: criseNoPonto(vista, r.dados.crises, e.containerPoint),
      municipio: municipioNoPonto(r.dados.municipios.features, { lat: e.latlng.lat, lon: e.latlng.lng }) });
    realcar(alvo.tipo === "municipio" ? camadaDe.get(alvo.municipio) : null);
    if (!alvo.texto) { mapa.closeTooltip(dica); return; }
    dica.setLatLng(e.latlng).setContent(textoSeguro(alvo.texto));
    if (!mapa.hasLayer(dica)) mapa.openTooltip(dica);
  };
  mapa.on("mousemove click", apontar);
  mapa.on("zoomstart", soltar);
  mapa.on("mouseout", () => { if (!toque) soltar(); });
  const desenhar = () => {
    camada.clearLayers();
    if (modo === "pixels") { mapa.removeLayer(mun); mapa.removeLayer(ufs); contornos.addTo(mapa); }
    else if (!mapa.hasLayer(mun)) { mapa.removeLayer(contornos); mun.addTo(mapa); ufs.addTo(mapa); }
    if (modo === "pixels") pixels.desenhar(); else { pixels.limpar(); soltar(); }
    for (const m of marcas(r.dados, { pixels: modo === "pixels" })) {
      (m.abrigo
        ? L.marker([m.lat, m.lon], { icon: icone, keyboard: false }).on("click", apontar)  // o marcador não repassa o click ao mapa
        : L.circleMarker([m.lat, m.lon], { radius: m.raio, fillColor: css(`--tipo-${m.grupo}`), fillOpacity: 0.9,
            color: m.tracejada ? css("--acento") : css("--anel"), weight: m.tracejada ? 1.5 : 1.2, dashArray: m.tracejada ? "3 2" : null }))
        .bindTooltip(textoSeguro(m.rotulo), { direction: "top", offset: [0, -8] })
        .addTo(camada);
    }
  };
  desenhar();
  const botoes = document.querySelectorAll("[data-modo]");
  for (const b of botoes) b.addEventListener("click", () => {
    modo = b.dataset.modo;
    for (const x of botoes) x.setAttribute("aria-pressed", String(x === b));
    desenhar();
  });
  botoes[0]?.parentElement.removeAttribute("hidden");
  document.addEventListener("br:tema", () => {
    cores = lerCores();
    mun.setStyle(() => estiloMun(cores)); ufs.setStyle({ color: cores.uf });
    realce = null; contorno.setStyle(oc.mun.style); ufsContorno.setStyle(oc.uf.style); desenhar();
  });
}

// O município (feição GeoJSON) que contém o ponto {lat, lon}, ou null. Par-ímpar sobre todos os anéis: buracos ficam fora.
export function municipioNoPonto(feicoes, { lat, lon }) {
  const dentroDoAnel = (anel) => {
    let dentro = false;
    for (let i = 0, j = anel.length - 1; i < anel.length; j = i++) {
      const [xi, yi] = anel[i], [xj, yj] = anel[j];
      if ((yi > lat) !== (yj > lat) && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) dentro = !dentro;
    }
    return dentro;
  };
  for (const f of feicoes) {
    const g = f.geometry;
    for (const pl of g.type === "Polygon" ? [g.coordinates] : g.coordinates)
      if (pl.filter(dentroDoAnel).length % 2 === 1) return f;
  }
  return null;
}

// De quem é a dica no modo Pixels: em cima do abrigo, a dele (a do marcador com o mouse; a nossa no toque, porque a
// do marcador fecha sozinha); na célula acesa, a da crise; no resto, a do município ("Nome · UF", como no modo
// Municípios); fora da malha, nenhuma.
export function alvoDoPonteiro({ sobreAbrigo, abrigo, toque = false, crise, municipio }) {
  if (sobreAbrigo) return toque ? { tipo: "abrigo", texto: abrigo.nome } : { tipo: "abrigo" };
  if (crise) return { tipo: "crise", texto: rotuloCrise(crise) };
  if (municipio) return { tipo: "municipio", texto: `${municipio.properties.nome} · ${municipio.properties.uf}`, municipio };
  return { tipo: null };
}

// A crise da célula acesa embaixo do ponto {x, y} (px do mapa), ou null. vista: a última grade desenhada (null = desligado).
export function criseNoPonto(vista, crises, ponto) {
  const f = focoNoPonto(vista, ponto);
  return f < 0 ? null : crises.find((c) => c.id === vista.focos[f].id) ?? null;
}

// Painel: seletor de abrigo, mapa e os botões "Marcar como verificado" (só com o login de teste ligado; a API também confere).
export function iniciarPainel({ msg, mapa }) {
  document.getElementById("escolher-abrigo")?.addEventListener("change", (e) => e.target.form.submit());
  if (mapa) montarMapa(mapa);
  for (const b of document.querySelectorAll("[data-verificar]")) {
    b.addEventListener("click", async () => {
      b.disabled = true;
      const r = await acao("dev_verificar_abrigo", { p: { abrigo_id: b.dataset.verificar } });
      if (!r.ok) { avisar(msg, r.erro); b.disabled = false; return; }
      location.href = `${location.pathname}?abrigo=${b.dataset.verificar}`;  // sem ?criado=, que fala em "não verificado"
    });
  }
}
