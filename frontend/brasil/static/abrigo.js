// Dash Brasil — gestor de abrigo (ADR 0005): cadastrar/editar o abrigo em etapas; no painel, o seletor de abrigo,
// o mapa do abrigo e o botão de verificação de teste.
// Cadastro leve para sinal fraco: sem mapa; o local vem do GPS do navegador ou de lat/lon digitados, e a API devolve o município.
import { el, acao, avisar, nivel, textoSeguro } from "./cliente.js";
import { checklist, continuar } from "./etapas.js";
import { acender, grupoDe, ordemDeDesenho, raioMarcador } from "./visao.js";
import { lerCores, estiloMun, camadaMunicipios, camadaUfs, LADO, CELULA, mascara, gradeNaTela, focosNaTela } from "./camadas.js";

const TIPO = { temporario: "Temporário", permanente: "Permanente" };
const linhaAcoes = (...f) => el("div", { class: "acoes" }, f);
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

// raiz: onde montar as etapas · msg: elemento .aviso · editar: abrigo vindo da API (ou null para criar) · painel: URL do painel
export function iniciarCadastro(raiz, { msg, editar = null, painel }) {
  const A = editar
    ? { nome: editar.nome, tipo: editar.tipo, endereco: editar.endereco || "", lat: editar.lat, lon: editar.lon,
        lugar: { municipio: editar.municipio, uf: editar.uf }, capacidade: editar.capacidade, ativo: editar.ativo,
        sensivel: editar.sensivel, crises: new Map(editar.crises.map((c) => [c.id, c])) }
    : { nome: "", tipo: "temporario", endereco: "", lat: null, lon: null, lugar: null, capacidade: 50, ativo: true,
        sensivel: false, crises: new Map() };
  const lugarTexto = () => (A.lugar ? [A.lugar.municipio, A.lugar.uf].filter(Boolean).join(" · ") : "");

  // ---------- 1. nome e tipo ----------
  const etapaNome = {
    nome: "Nome e tipo", pergunta: "Como o abrigo se chama?", ajuda: "O nome que as equipes e as famílias conhecem.",
    resumo: () => `${A.nome} · ${TIPO[A.tipo]}`,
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
  const etapaLocal = {
    nome: "Local", pergunta: "Onde fica?", ajuda: "Use a localização do celular estando no abrigo, ou digite latitude e longitude.",
    resumo: () => [lugarTexto(), A.endereco].filter(Boolean).join(" · "),
    corpo(c, ok) {
      const b = continuar("Continuar", () => Boolean(A.lugar));
      const endereco = el("input", { value: A.endereco, maxlength: "300", autocomplete: "street-address", placeholder: "ex.: Rua das Flores, 100, Centro",
        oninput: (e) => { A.endereco = e.target.value; } });
      const num = (v, rot) => el("input", { type: "number", step: "any", inputmode: "decimal", value: v == null ? "" : String(v), "aria-label": rot });
      const lat = num(A.lat, "Latitude"), lon = num(A.lon, "Longitude");
      const achado = el("p", { class: "municipio-achado", "aria-live": "polite" });
      const gps = el("button", { type: "button", class: "botao botao-secundario", texto: "Usar minha localização" });
      const mostrar = (texto, falta = false) => { achado.textContent = texto; achado.classList.toggle("falta", falta); };
      if (A.lugar) mostrar(`Município: ${lugarTexto()}`);
      else mostrar("Informe o local para ver o município.", true);
      let t, pedido = 0;
      async function conferir() {
        const la = Number(lat.value), lo = Number(lon.value);
        A.lugar = null; b.disabled = true;
        if (lat.value === "" || lon.value === "" || !Number.isFinite(la) || !Number.isFinite(lo)) { mostrar("Informe latitude e longitude.", true); return; }
        A.lat = la; A.lon = lo;
        const meu = ++pedido;
        mostrar("Procurando o município…", true);
        const r = await acao("municipio_abrigo", { q: { lat: la, lon: lo } });
        if (meu !== pedido) return;
        if (!r.ok) { mostrar(r.erro, true); return; }
        A.lugar = r.dados;
        mostrar(`Município: ${lugarTexto()}`);
        b.disabled = false;
      }
      const depois = () => { clearTimeout(t); t = setTimeout(conferir, 400); };
      lat.addEventListener("input", depois); lon.addEventListener("input", depois);
      gps.addEventListener("click", () => {
        if (!navigator.geolocation) { mostrar("Este navegador não informa a localização. Digite latitude e longitude.", true); return; }
        gps.disabled = true; gps.textContent = "Localizando…";
        navigator.geolocation.getCurrentPosition((p) => {
          gps.disabled = false; gps.textContent = "Usar minha localização";
          lat.value = p.coords.latitude.toFixed(5); lon.value = p.coords.longitude.toFixed(5);
          conferir();
        }, () => {
          gps.disabled = false; gps.textContent = "Usar minha localização";
          mostrar("Não foi possível pegar a localização. Permita o acesso ou digite latitude e longitude.", true);
        }, { enableHighAccuracy: false, timeout: 15000, maximumAge: 60000 });
      });
      c.append(el("label", { class: "rotulo" }, ["Endereço", endereco]), linhaAcoes(gps),
        el("div", { class: "linha" }, [el("label", { class: "rotulo" }, ["Latitude", lat]), el("label", { class: "rotulo" }, ["Longitude", lon])]),
        achado, linhaAcoes(b));
      b.addEventListener("click", () => { A.endereco = A.endereco.trim(); ok(); });
    },
  };

  // ---------- 3. capacidade ----------
  const etapaCapacidade = {
    nome: "Capacidade", pergunta: "Quantas pessoas cabem?", ajuda: "Quantas pessoas o abrigo consegue receber para dormir.",
    resumo: () => plural(A.capacidade, "pessoa", "pessoas"),
    corpo(c, ok) {
      const pode = () => Number.isInteger(A.capacidade) && A.capacidade > 0;
      const b = continuar("Continuar", pode);
      const cap = el("input", { type: "number", min: "1", max: "100000", step: "1", inputmode: "numeric", value: String(A.capacidade),
        oninput: (e) => { A.capacidade = Number(e.target.value); b.disabled = !pode(); } });
      c.append(el("label", { class: "rotulo" }, ["Capacidade (pessoas)", cap]), linhaAcoes(b));
      b.addEventListener("click", ok);
    },
  };

  // ---------- 4. situação ----------
  const etapaSituacao = {
    nome: "Situação", pergunta: "Como está o abrigo agora?", ajuda: "Dá para mudar depois, a qualquer momento.",
    resumo: () => [A.ativo ? "Ativo" : "Inativo", A.sensivel ? "sensível" : null].filter(Boolean).join(" · "),
    corpo(c, ok) {
      const ativo = el("input", { type: "checkbox", checked: A.ativo, onchange: (e) => { A.ativo = e.target.checked; } });
      const sensivel = el("input", { type: "checkbox", checked: A.sensivel, onchange: (e) => { A.sensivel = e.target.checked; } });
      const b = continuar();
      c.append(el("label", { class: "interruptor" }, [el("span", { texto: "Ativo, recebendo pessoas" }), ativo]),
        el("label", { class: "interruptor" }, [el("span", { texto: "Abrigo sensível" }), sensivel]),
        el("p", { class: "dica", texto: "Sensível (abrigo de proteção, como de mulheres ou crianças): o local não deve ser divulgado e as pessoas daqui não aparecem na busca de outros abrigos." }),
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
      for (const [k, v] of [["Abrigo", `${A.nome} · ${TIPO[A.tipo]}`], ["Local", [lugarTexto(), A.endereco].filter(Boolean).join(" · ")],
        ["Capacidade", plural(A.capacidade, "pessoa", "pessoas")], ["Situação", etapaSituacao.resumo()],
        ["Crises", A.crises.size ? [...A.crises.values()].map((x) => x.title).join(", ") : "Nenhuma"]]) dl.append(el("dt", { texto: k }), el("dd", { texto: v }));
      const rotuloBotao = editar ? "Salvar alterações" : "Criar abrigo";
      const b = continuar(rotuloBotao);
      c.append(dl, linhaAcoes(b, el("a", { class: "texto-link pequeno", href: painel, texto: "Cancelar" })));
      b.addEventListener("click", async () => {
        b.disabled = true; b.textContent = editar ? "Salvando…" : "Criando…";
        const corpo = { nome: A.nome, endereco: A.endereco, lat: A.lat, lon: A.lon, capacidade: A.capacidade, tipo: A.tipo,
          ativo: A.ativo, sensivel: A.sensivel, crises: [...A.crises.keys()] };
        const r = editar ? await acao("editar_abrigo", { p: { abrigo_id: editar.id }, corpo }) : await acao("criar_abrigo", { corpo });
        if (!r.ok) { avisar(msg, r.erro); b.disabled = false; b.textContent = rotuloBotao; return; }
        location.href = `${painel}?abrigo=${r.dados.id}&${editar ? "salvo" : "criado"}=1`;
      });
    },
  };

  const etapas = [etapaNome, etapaLocal, etapaCapacidade, etapaSituacao, etapaCrises, etapaCriar];
  checklist(raiz, {
    titulo: editar ? "Editar abrigo." : "Cadastrar abrigo.",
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
  const mapa = L.map(caixa, opcoesDoMapa(r.dados));
  mapa.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>').addAttribution("IBGE · INPE · CEMADEN · INMET");
  const mun = camadaMunicipios(r.dados.municipios, () => cores).addTo(mapa);
  const ufs = camadaUfs(r.dados.estados, () => cores).addTo(mapa);
  const camada = L.layerGroup().addTo(mapa);
  const icone = L.divIcon({ className: "marca-abrigo", iconSize: [22, 22] });
  const pixels = camadaPixels(mapa, r.dados, () => cores);
  // por cima da grade e embaixo do abrigo; sem hover, para não esconder o nome da crise nas células acesas
  const painel = mapa.createPane("contornos");
  painel.style.zIndex = 460;
  painel.style.pointerEvents = "none";
  const oc = opcoesContorno(() => cores);
  const contorno = L.geoJSON(r.dados.municipios, oc.mun), ufsContorno = L.geoJSON(r.dados.estados, oc.uf);
  const contornos = L.layerGroup([contorno, ufsContorno]);
  let modo = "municipios";
  const desenhar = () => {
    camada.clearLayers();
    if (modo === "pixels") { mapa.removeLayer(mun); mapa.removeLayer(ufs); contornos.addTo(mapa); }
    else if (!mapa.hasLayer(mun)) { mapa.removeLayer(contornos); mun.addTo(mapa); ufs.addTo(mapa); }
    pixels.ligar(modo === "pixels");
    for (const m of marcas(r.dados, { pixels: modo === "pixels" })) {
      (m.abrigo
        ? L.marker([m.lat, m.lon], { icon: icone, keyboard: false })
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
    contorno.setStyle(oc.mun.style); ufsContorno.setStyle(oc.uf.style); desenhar();
  });
}

// A crise da célula acesa embaixo do ponto {x, y} (px do mapa), ou null. vista: a última grade desenhada (null = desligado).
export function criseNoPonto(vista, crises, { x, y }) {
  if (!vista) return null;
  const { grade, gx0, gy0, foco, focos } = vista;
  const i = Math.floor((x - gx0) / LADO), j = Math.floor((y - gy0) / LADO);
  if (i < 0 || j < 0 || i >= grade.cols || j >= grade.lins || foco[j * grade.cols + i] < 0) return null;
  return crises.find((c) => c.id === focos[foco[j * grade.cols + i]].id) ?? null;
}

// Modo Pixels: a mesma grade do Mapa (camadas.js), sem a animação; a máscara é a malha que a API mandou.
// Redesenha no fim de cada movimento e some durante o zoom. O nome da crise aparece no hover, numa dica do Leaflet
// que segue o mouse: o title do contêiner só aparecia depois de o mouse parar e não trocava de uma crise para outra.
function camadaPixels(mapa, { municipios, crises }, cores) {
  const tela = el("canvas", { "aria-hidden": "true", class: "abrigo-pixels" });
  const painel = mapa.createPane("pixels");
  painel.style.zIndex = 450;
  painel.style.pointerEvents = "none";
  painel.append(tela);
  const masc = mascara(municipios.features, 0.005);  // graus (~500 m)
  let ligado = false, vista = null;
  const dica = L.tooltip({ direction: "top", offset: [0, -8] });
  function desenhar() {
    const ctx = tela.getContext("2d");
    tela.style.visibility = "";
    if (!ligado) { ctx.clearRect(0, 0, tela.width, tela.height); vista = null; mapa.closeTooltip(dica); return; }
    const t = mapa.getSize(), dpr = Math.min(window.devicePixelRatio || 1, 2);
    tela.width = Math.round(t.x * dpr); tela.height = Math.round(t.y * dpr);
    tela.style.width = t.x + "px"; tela.style.height = t.y + "px";
    L.DomUtil.setPosition(tela, mapa.containerPointToLayerPoint([0, 0]));
    const { grade, gx0, gy0 } = gradeNaTela(mapa, masc, t);
    const focos = focosNaTela(mapa, crises, t, gx0, gy0);
    const { foco, k } = acender(grade, focos);
    const c = cores();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    for (let j = 0; j < grade.lins; j++) for (let i = 0; i < grade.cols; i++) {
      const idx = j * grade.cols + i;
      if (!grade.dentro[idx]) continue;
      const acesa = foco[idx] >= 0, tam = acesa ? CELULA.acesa(k[idx]) : CELULA.apagada;
      ctx.globalAlpha = acesa ? CELULA.alfa(k[idx]) : 1;
      ctx.fillStyle = acesa ? c.tipo[focos[foco[idx]].grupo] : c.pixel;
      ctx.fillRect(gx0 + i * LADO + (LADO - tam) / 2, gy0 + j * LADO + (LADO - tam) / 2, tam, tam);
    }
    ctx.globalAlpha = 1;
    vista = { grade, gx0, gy0, foco, focos };
  }
  mapa.on("zoomstart", () => { tela.style.visibility = "hidden"; });
  mapa.on("moveend resize", desenhar);
  mapa.on("mousemove", (e) => {
    // em cima do abrigo vale a dica dele
    const crise = e.originalEvent.target.closest?.(".marca-abrigo") ? null : criseNoPonto(vista, crises, e.containerPoint);
    if (!crise) { mapa.closeTooltip(dica); return; }
    dica.setLatLng(e.latlng).setContent(textoSeguro(rotuloCrise(crise)));
    if (!mapa.hasLayer(dica)) mapa.openTooltip(dica);
  });
  mapa.on("mouseout zoomstart", () => mapa.closeTooltip(dica));
  return { ligar(sim) { ligado = sim; desenhar(); } };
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
