// Dash Brasil — regras puras do Começar da voluntária e do perfil da ONG (templates/brasil/perfil.html).
import { rotulo, URGENCIA } from "./cliente.js";

const plural = (n, palavra) => `${n} ${palavra}${n === 1 ? "" : "s"}`;

// Nome com pelo menos 2 letras depois de tirar os espaços das pontas (a API pede de 2 a 200).
export const podeNome = (nome) => String(nome ?? "").trim().length >= 2;

// A ordem da etapa "Onde ajudar", fixada uma vez ao abrir: as crises do raio na ordem de `perto` (gravidade e
// distância), com as inscritas marcadas no lugar; e, à parte, as inscritas que não estão no raio. Inscrever-se não
// muda a ordem: o item fica onde o dedo tocou.
export function ordemOnde(perto, inscritas) {
  const ids = new Set(inscritas.map((c) => c.id));
  const noRaio = perto.map((c) => ({ ...c, inscrito: ids.has(c.id) }));
  const vistos = new Set(noRaio.map((c) => c.id));
  const fora = inscritas.filter((c) => !vistos.has(c.id)).map((c) => ({ ...c, inscrito: true }));
  return { noRaio, fora };
}

// Resumo da etapa "Onde ajudar": quem pulou a etapa vê quantas crises há no raio.
export function resumoOnde(inscritas, noRaio) {
  if (inscritas) return `Inscrito(a) em ${plural(inscritas, "crise")}`;
  if (noRaio) return `Nenhuma inscrição ainda · ${plural(noRaio, "crise")} no seu raio`;
  return "Nenhuma crise no seu raio agora";
}

// A mesma habilidade com outra grafia (maiúscula, acento, espaços) não vira outra.
const chave = (s) => String(s ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
export function juntarHabilidade(skills, nova, padrao = []) {
  const k = chave(nova);
  if (!k || skills.some((s) => chave(s) === k)) return skills;
  return [...skills, padrao.find((h) => chave(h) === k) ?? String(nova).trim()];
}

// A linha de um convite, igual à de Minhas campanhas: ONG · crise · UF · urgência.
export const metaConvite = (k) =>
  `${k.org_name || "ONG"} · ${k.crisis_title || ""}${k.crisis_uf ? " · " + k.crisis_uf : ""} · urgência ${rotulo(URGENCIA, k.urgency)}`;

// O título do Começar: muda quando a última etapa termina.
export const tituloComecar = (feitas, total, nome) => (feitas >= total ? `Tudo pronto${nome ? ", " + nome : ""}.` : "Comece por aqui.");
