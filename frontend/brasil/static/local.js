// Dash Brasil — a etapa "Local" dos cadastros de abrigo (abrigo.js) e de centro de distribuição (centro.js): endereço e
// ponto, do GPS do navegador ou digitado; a API devolve o município.
import { el, acao } from "./cliente.js";
import { continuar } from "./etapas.js";

const linhaAcoes = (...f) => el("div", { class: "acoes" }, f);
export const lugarTexto = (A) => (A.lugar ? [A.lugar.municipio, A.lugar.uf].filter(Boolean).join(" · ") : "");

// A: o rascunho do cadastro, com endereco, lat, lon e lugar ({ municipio, uf } ou null), que a etapa preenche.
// Mexer no ponto desliga o Continuar na hora e esquece o município até a API responder: a revisão nunca mostra um
// município e grava outro. A resposta que chega depois de a etapa fechar não mexe no rascunho. O ponto digitado fica no
// rascunho na hora: quem sai da etapa antes da conferência volta com ele, e a etapa confere sozinha ao reabrir.
export function criarEtapaLocal(A, { acaoMunicipio, ajuda }) {
  return {
    nome: "Local", pergunta: "Onde fica?", ajuda,
    resumo: () => [lugarTexto(A), A.endereco].filter(Boolean).join(" · "),
    valida: () => Boolean(A.lugar),
    corpo(c, ok) {
      const b = continuar("Continuar", () => Boolean(A.lugar));
      const endereco = el("input", { value: A.endereco, maxlength: "300", autocomplete: "street-address", placeholder: "ex.: Rua das Flores, 100, Centro",
        oninput: (e) => { A.endereco = e.target.value; } });
      const num = (v, rot) => el("input", { type: "number", step: "any", inputmode: "decimal", value: v == null ? "" : String(v), "aria-label": rot });
      const lat = num(A.lat, "Latitude"), lon = num(A.lon, "Longitude");
      const achado = el("p", { class: "municipio-achado", "aria-live": "polite" });
      const gps = el("button", { type: "button", class: "botao botao-secundario", texto: "Usar minha localização" });
      const mostrar = (texto, falta = false) => { achado.textContent = texto; achado.classList.toggle("falta", falta); };
      if (A.lugar) mostrar(`Município: ${lugarTexto(A)}`);
      else mostrar("Informe o local para ver o município.", true);
      let t, pedido = 0;
      async function conferir() {
        if (!lat.isConnected) return;  // a etapa já fechou
        const la = Number(lat.value), lo = Number(lon.value);
        A.lugar = null; b.disabled = true;
        if (lat.value === "" || lon.value === "" || !Number.isFinite(la) || !Number.isFinite(lo)) { mostrar("Informe latitude e longitude.", true); return; }
        A.lat = la; A.lon = lo;
        const meu = ++pedido;
        mostrar("Procurando o município…", true);
        const r = await acao(acaoMunicipio, { q: { lat: la, lon: lo } });
        if (meu !== pedido || !lat.isConnected) return;
        if (!r.ok) { mostrar(r.erro, true); return; }
        A.lugar = r.dados;
        mostrar(`Município: ${lugarTexto(A)}`);
        b.disabled = false;
      }
      const depois = () => {
        clearTimeout(t);
        ++pedido;  // a resposta de um ponto anterior não vale mais
        const la = Number(lat.value), lo = Number(lon.value);
        if (lat.value !== "" && lon.value !== "" && Number.isFinite(la) && Number.isFinite(lo)) { A.lat = la; A.lon = lo; }
        A.lugar = null; b.disabled = true;
        mostrar("Procurando o município…", true);
        t = setTimeout(conferir, 400);
      };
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
      // reaberta com um ponto ainda sem município: confere logo (depois do desenho, com a etapa já na página)
      if (!A.lugar && A.lat != null && A.lon != null) t = setTimeout(conferir, 0);
    },
  };
}
