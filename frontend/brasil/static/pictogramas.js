// Dash Brasil — um pictograma por item do estoque. Ele enche de baixo para cima conforme `nivel` (0 a 1); a cor é a do
// tipo (`corDoItem`): a do grupo, ou `cor`, quando o item tem a sua. `forma` é o contorno fechado que enche; `tracos`, os
// detalhes por cima. Grade de 24 × 24.
const RODAS = "M7 15a1.9 1.9 0 1 0 0 3.8 1.9 1.9 0 0 0 0-3.8zM17 15a1.9 1.9 0 1 0 0 3.8 1.9 1.9 0 0 0 0-3.8z";
export const ITENS = {
  "Água": { cor: "agua", forma: "M12 3c3.5 4.4 6 7.6 6 11a6 6 0 0 1-12 0c0-3.4 2.5-6.6 6-11z" },
  "Alimentos": { forma: "M12 8c-2-1.6-6.5-1.3-6.5 4 0 4.6 3 8.5 5 8.5.7 0 1-.4 1.5-.4s.8.4 1.5.4c2 0 5-3.9 5-8.5 0-5.3-4.5-5.6-6.5-4z",
    tracos: "M12 8c0-2 .8-3.6 2.6-4.5" },
  "Cesta básica": { forma: "M3.5 10h17l-1.8 10h-13.4z", tracos: "M7.5 10l3-6M16.5 10l-3-6M9.5 13.5v3M14.5 13.5v3" },
  "Equipe de saúde": { forma: "M9.5 4h5v5.5h5.5v5h-5.5v5.5h-5v-5.5h-5.5v-5h5.5z" },
  "Bombeiros": { forma: "M12.5 3c0 3.6 5.5 5.6 5.5 11.2a6 6 0 0 1-12 0c0-2.4 1.1-4 2.5-5.2.1 1.7.8 2.6 1.7 2.9-.5-3.4.6-6.8 2.3-8.9z" },
  "Polícia": { cor: "policia", forma: "M12 3l7.5 2.7v5.3c0 4.7-3 8.2-7.5 10-4.5-1.8-7.5-5.3-7.5-10v-5.3z",
    tracos: "M12 8.5l1.1 2.2 2.4.3-1.8 1.7.5 2.4-2.2-1.2-2.2 1.2.5-2.4-1.8-1.7 2.4-.3z" },
  "Gasolina": { forma: "M5 20.5v-15a2 2 0 0 1 2-2h5a2 2 0 0 1 2 2v15z",
    tracos: "M3.5 20.5h12M7.5 7h4v3.5h-4zM14 12h1.5a1.5 1.5 0 0 1 1.5 1.5v3a1.5 1.5 0 0 0 3 0v-7.5l-3-3" },
  "Etanol": { forma: "M5.5 18.5c-2-8 4-14 14.5-14 0 10.5-6 16.5-14.5 14z", tracos: "M3.5 20.5l9.5-9.5" },
  "Diesel": { forma: "M6 4h12v16h-12z", tracos: "M4.5 4h15M4.5 20h15M6 9.3h12M6 14.7h12" },
  "AVGAS": { forma: "M12 2.5c1 0 1.6 1.2 1.6 2.6v4.4l7.4 4.3v2l-7.4-2v4l2.1 1.6v1.6l-3.7-1-3.7 1v-1.6l2.1-1.6v-4l-7.4 2v-2l7.4-4.3v-4.4c0-1.4.6-2.6 1.6-2.6z" },
  "Carro": { cor: "veiculo", forma: "M2.5 17v-4.2l2.7-1 2.3-4.8h8.5l2.7 4.8 2.8 1v4.2z", tracos: `M5.2 11.8h13.5M11.8 7v4.8${RODAS}` },
  "Caminhão": { cor: "veiculo", forma: "M2.5 6h11.5v11h-11.5zM14 9.5h4l3.5 3.7v3.8h-7.5z", tracos: RODAS },
  "Ambulância": { cor: "saude", forma: "M2.5 6.5h12.5l3.5 5 3 1v4.5h-19z", tracos: `M8.5 8.3v5M6 10.8h5${RODAS}` },
  "Colchões": { forma: "M5 7h14a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-6a2 2 0 0 1 2-2z", tracos: "M3 13h18M8 10h.01M12 10h.01M16 10h.01M5 17v2M19 17v2" },
  "Cobertores": { forma: "M4 5h13a3 3 0 0 1 3 3v11h-13a3 3 0 0 1-3-3z", tracos: "M4 9.5h16M4 14.5h16" },
  "Roupas": { cor: "roupa", forma: "M8.5 4l-6 3.2 2.2 4.3 2.3-1v10h10v-10l2.3 1 2.2-4.3-6-3.2a3.5 3.5 0 0 1-7 0z" },
  "Ferramentas": { cor: "ferramenta", forma: "M14.5 6.5a4 4 0 0 1 5-3.8l-2.3 2.3.3 1.5 1.5.3 2.3-2.3a4 4 0 0 1-5.3 4.8l-8.7 8.7a1.9 1.9 0 0 1-2.7-2.7l8.7-8.7a4 4 0 0 1 1.2-.1z" },
};
const CAIXA = { forma: "M4 7.5l8-4 8 4v9l-8 4-8-4z", tracos: "M4 7.5l8 4 8-4M12 11.5v9" };  // o item criado em "Outro item"

// O desenho e a cor que o gestor escolhe para o abrigo no mapa (ADR 0027); as chaves são as que a API aceita. A cor é a
// classe `tom-<cor>` do brasil.css.
export const ICONES_ABRIGO = {
  casa: { nome: "Casa", tracos: "M4 11l8-7 8 7v9h-5.5v-6h-5v6h-5.5z" },
  escola: { nome: "Escola", tracos: "M12 8v-5.5h4.5v3h-4.5M3.5 20v-7.5l8.5-4.5 8.5 4.5v7.5zM10 20v-4.5h4v4.5" },
  ginasio: { nome: "Ginásio", tracos: "M3 20v-8c0-4.5 4-7 9-7s9 2.5 9 7v8zM3 12h18M8 20v-4h8v4" },
  igreja: { nome: "Igreja", tracos: "M12 2.5v5M10 4.5h4M6 20v-7.5l6-5 6 5v7.5zM10.3 20v-4a1.7 1.7 0 0 1 3.4 0v4" },
  hospital: { nome: "Hospital", tracos: "M4 4h16v16h-16zM12 8v8M8 12h8" },
  tenda: { nome: "Tenda", tracos: "M12 5l9.5 15h-19zM12 5l-1.5-2.5M12 5l1.5-2.5M12 12l4 8M12 12l-4 8" },
  predio: { nome: "Prédio", tracos: "M6 3.5h12v17h-12zM9.5 7.5h1M13.5 7.5h1M9.5 11.5h1M13.5 11.5h1M10.5 20.5v-4.5h3v4.5" },
  coracao: { nome: "Coração", tracos: "M12 20c-5-3.8-8.5-7-8.5-11a4.6 4.6 0 0 1 8.5-2.4 4.6 4.6 0 0 1 8.5 2.4c0 4-3.5 7.2-8.5 11z" },
};
export const CORES_ABRIGO = { verde: "Verde", azul: "Azul", roxo: "Roxo", rosa: "Rosa", vermelho: "Vermelho", laranja: "Laranja",
  turquesa: "Turquesa", grafite: "Grafite" };

export const corDoItem = (x) => `cor-${ITENS[x.nome]?.cor ?? x.grupo}`;

const SVG = "http://www.w3.org/2000/svg";
const no = (tag, attrs, filhos = []) => {
  const n = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  n.append(...filhos);
  return n;
};
export const desenho = (tracos) => no("svg", { viewBox: "0 0 24 24", "aria-hidden": "true", class: "pictograma" }, [no("path", { d: tracos })]);

function figura(x, nivel, corte, classe) {
  const { forma, tracos } = ITENS[x.nome] ?? CAIXA;
  return no("svg", { viewBox: "0 0 24 24", "aria-hidden": "true", class: `pictograma ${classe}` }, [
    no("clipPath", { id: corte, clipPathUnits: "objectBoundingBox" }, [no("rect", { x: 0, y: 1 - nivel, width: 1, height: nivel })]),
    no("path", { d: forma, class: "cheio", "clip-path": `url(#${corte})` }),
    no("path", { d: forma }),
    ...(tracos ? [no("path", { d: tracos })] : [])]);
}
export const pictogramaDoItem = (x, nivel) => figura(x, nivel, `nivel-${x.id}`, "pictograma-item");

// Quanto há diante do alvo, em desenhos do próprio item: um por unidade até 10; acima disso, cada um vale um décimo do alvo.
export const cheiosDaFileira = ({ estoque, alvo }) => {
  const n = Math.min(10, Math.ceil(alvo));
  return Array.from({ length: n }, (_, i) => Math.min(1, Math.max(0, (estoque / alvo) * n - i)));
};
export const fileiraDoItem = (x) => cheiosDaFileira(x).map((cheio, i) => figura(x, cheio, `fila-${x.id}-${i}`, "pictograma-fila"));
