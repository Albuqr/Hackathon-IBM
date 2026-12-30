// Dash Brasil — pessoas do abrigo (ADR 0006): lotação, registrar chegada em etapas, saída e busca por nome.
// Leve para sinal fraco: sem mapa, sem diálogos do navegador; a confirmação de saída fica na própria linha.
// Nada aqui escreve dados de pessoas no console do navegador.
import { el, acao, avisar, data, toast } from "./cliente.js";
import { checklist, continuar } from "./etapas.js";

const NECESSIDADES = { idoso: "Idoso", deficiencia: "Pessoa com deficiência", saude: "Problema de saúde", gestante: "Gestante" };
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
const digitos = (s) => String(s || "").replace(/\D/g, "");
const cpfFormatado = (c) => (c && c.length === 11 ? `${c.slice(0, 3)}.${c.slice(3, 6)}.${c.slice(6, 9)}-${c.slice(9)}` : "");
// CPF sempre num <span class="cpf"> (nowrap no CSS): o rótulo "CPF " pode quebrar antes, o número nunca no meio.
const cpfParte = (c) => ["CPF ", el("span", { class: "cpf", texto: cpfFormatado(c) })];
// junta partes (texto, nó ou lista deles) com " · ", ignorando as vazias
const juntar = (partes) => partes.filter((p) => p != null && p !== false && p !== "")
  .flatMap((p, i) => (i ? [" · ", ...[].concat(p)] : [].concat(p)));
const linhaAcoes = (...f) => el("div", { class: "acoes" }, f);
const novaPessoa = () => ({ nome: "", nome_mae: "", cpf: "", necessidades: new Set() });

// ---------- data e hora da chegada e da saída ----------
// O <input type="datetime-local"> dá a hora local, sem fuso. A tela manda o instante em UTC (toISOString) e a API guarda
// em UTC: o servidor nunca adivinha o fuso de quem digitou. Campo intocado não manda nada: a API grava a hora do registro.
export const FOLGA_FUTURO_MS = 10 * 60 * 1000;  // a mesma folga da API (FOLGA_FUTURO): relógio do celular adiantado
const doisDigitos = (n) => String(n).padStart(2, "0");
export const valorLocal = (d) =>
  `${d.getFullYear()}-${doisDigitos(d.getMonth() + 1)}-${doisDigitos(d.getDate())}T${doisDigitos(d.getHours())}:${doisDigitos(d.getMinutes())}`;
export const atributosDataHora = (agora, desde = null) =>
  ({ type: "datetime-local", value: valorLocal(agora), max: valorLocal(agora), min: desde ? valorLocal(new Date(desde)) : null, required: true });
export const dataParaEnviar = (valor, inicial) => (valor === inicial ? null : new Date(valor).toISOString());
export function erroDataHora(valor, { agora, desde = null, campo }) {
  const d = new Date(valor);
  if (!valor || Number.isNaN(d.getTime())) return "Informe a data e a hora.";
  if (d.getTime() > agora.getTime() + FOLGA_FUTURO_MS) return `A ${campo} não pode estar no futuro.`;
  if (desde && d < new Date(desde)) return "A saída não pode ser antes da entrada.";
  return "";
}

// Campo "Data e hora da <campo>", começando em agora. `valido()` mostra o erro; `valor()` é o que vai para a API.
function campoDataHora(campo, desde = null) {
  const attrs = atributosDataHora(new Date(), desde);
  const input = el("input", attrs);
  const erro = el("p", { class: "erro-campo", "aria-live": "polite" });
  const valido = () => !(erro.textContent = erroDataHora(input.value, { agora: new Date(), desde, campo }));
  input.addEventListener("input", valido);
  return { nos: [el("label", { class: "rotulo" }, [`Data e hora da ${campo}`, input]), erro], input, valido,
    valor: () => dataParaEnviar(input.value, attrs.value) };
}

export function iniciarPessoas({ abrigo, msg }) {
  const lotNum = document.getElementById("lot-num");
  const lotAviso = document.getElementById("lot-aviso");
  const lista = document.getElementById("presentes");

  function mostrarLotacao(l) {
    lotNum.textContent = `${l.presentes} de ${l.capacidade}`;
    lotAviso.hidden = !l.lotado;
    lotAviso.textContent = l.acima ? `Acima da capacidade: ${plural(l.acima, "pessoa", "pessoas")} a mais.` : "Abrigo lotado: não há vagas livres.";
  }

  // ---------- lista de presentes, por grupo familiar ----------
  function linhaPessoa(p) {
    const meta = [`Mãe: ${p.nome_mae}`, p.cpf ? cpfParte(p.cpf) : null, `Entrada ${data(p.entrada_em)}`]
      .concat(p.necessidades.map((n) => NECESSIDADES[n] || n));
    const acoes = el("div", { class: "confirma" });
    const botaoSaida = el("button", { type: "button", class: "botao botao-secundario botao-pequeno", texto: "Registrar saída" });
    acoes.append(botaoSaida);
    botaoSaida.addEventListener("click", () => {
      const sim = el("button", { type: "button", class: "botao botao-primario botao-pequeno", texto: "Confirmar saída" });
      const nao = el("button", { type: "button", class: "texto-link pequeno", texto: "Cancelar" });
      const quando = campoDataHora("saída", p.entrada_em);
      acoes.replaceChildren(el("span", { class: "dica", texto: `Saída de ${p.nome}?` }), ...quando.nos, sim, nao);
      sim.focus();
      nao.addEventListener("click", () => { acoes.replaceChildren(botaoSaida); botaoSaida.focus(); });
      sim.addEventListener("click", async () => {
        if (!quando.valido()) { quando.input.focus(); return; }
        sim.disabled = true; sim.textContent = "Registrando…";
        const saida = quando.valor();
        const r = await acao("registrar_saida", { p: { pessoa_id: p.id }, corpo: saida ? { saida_em: saida } : {} });
        if (!r.ok) { avisar(msg, r.erro); sim.disabled = false; sim.textContent = "Confirmar saída"; return; }
        avisar(msg, "");
        mostrarLotacao(r.dados.lotacao);
        toast("Saída registrada.");
        carregar();
      });
    });
    return el("div", { class: "pessoa", "data-pessoa": String(p.id) }, [
      el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: p.nome }), el("span", { class: "item-meta" }, juntar(meta))]),
      acoes,
    ]);
  }

  async function carregar() {
    const r = await acao("pessoas_abrigo", { p: { abrigo_id: abrigo.id } });
    if (!r.ok) { lista.replaceChildren(el("li", { class: "vazio", texto: r.erro })); return; }
    mostrarLotacao(r.dados.lotacao);
    const grupos = r.dados.grupos;
    if (!grupos.length) {
      const dica = abrir ? " Use “Registrar chegada” quando alguém chegar." : "";
      lista.replaceChildren(el("li", { class: "vazio", texto: `Ninguém presente agora.${dica}` }));
      return;
    }
    lista.replaceChildren(...grupos.map((g) => el("li", { class: "grupo" }, [
      g.pessoas.length > 1 ? el("span", { class: "grupo-rotulo", texto: `Grupo familiar · ${plural(g.pessoas.length, "pessoa", "pessoas")}` }) : null,
      ...g.pessoas.map(linhaPessoa),
    ])));
  }

  // ---------- registrar chegada: Quem chegou › Necessidades especiais › Confirmar ----------
  const caixa = document.getElementById("chegada");
  const abrir = document.getElementById("abrir-chegada");
  const acoesTopo = document.getElementById("chegada-acoes");
  let P = [novaPessoa()];
  const nomeDe = (p, i) => p.nome.trim() || `Pessoa ${i + 1}`;

  function fechar() { caixa.hidden = true; caixa.replaceChildren(); acoesTopo.hidden = false; abrir.focus(); }

  const etapaQuem = {
    nome: "Quem chegou", pergunta: "Quem chegou?", ajuda: "Uma pessoa, ou todas as que chegaram juntas (família, grupo). O nome e o nome da mãe são obrigatórios.",
    resumo: () => P.map(nomeDe).join(", "),
    corpo(c, ok) {
      const valida = (p) => p.nome.trim() && p.nome_mae.trim() && [0, 11].includes(digitos(p.cpf).length);
      const b = continuar("Continuar", () => P.every(valida));
      const atualizar = () => { b.disabled = !P.every(valida); };
      function desenhar(focarUltima = false) {
        const blocos = P.map((p, i) => {
          const erroCpf = el("p", { class: "erro-campo", "aria-live": "polite" });
          const conferirCpf = () => {
            const n = digitos(p.cpf).length;
            erroCpf.textContent = n && n !== 11 ? `O CPF tem 11 números (aqui tem ${n}). Corrija ou deixe em branco.` : "";
          };
          const campo = (rot, k, extra = {}) => el("label", { class: "rotulo" }, [rot, el("input", {
            value: p[k], maxlength: "200", autocomplete: "off", ...extra,
            oninput: (e) => { p[k] = e.target.value; if (k === "cpf") conferirCpf(); atualizar(); } })]);
          conferirCpf();
          return el("fieldset", { class: "pessoa-campos" }, [
            el("legend", { texto: P.length > 1 ? `Pessoa ${i + 1}` : "Pessoa" }),
            campo("Nome", "nome"),
            campo("Nome da mãe", "nome_mae"),
            campo("CPF (opcional)", "cpf", { inputmode: "numeric", maxlength: "14", placeholder: "só números" }),
            el("p", { class: "dica", texto: "Deixe em branco se não souber." }),
            erroCpf,
            i > 0 ? el("button", { type: "button", class: "texto-link pequeno", texto: "Tirar esta pessoa",
              onclick: () => { P.splice(i, 1); desenhar(); } }) : null,
          ]);
        });
        const mais = el("button", { type: "button", class: "botao botao-secundario", texto: "Adicionar outra pessoa do mesmo grupo",
          onclick: () => { P.push(novaPessoa()); desenhar(true); } });
        c.replaceChildren(...blocos, linhaAcoes(mais), linhaAcoes(b, el("button", { type: "button", class: "texto-link pequeno", texto: "Cancelar", onclick: fechar })));
        atualizar();
        if (focarUltima) c.querySelectorAll(".pessoa-campos")[P.length - 1]?.querySelector("input")?.focus();
      }
      b.addEventListener("click", () => {
        for (const p of P) { p.nome = p.nome.trim(); p.nome_mae = p.nome_mae.trim(); }
        ok();
      });
      desenhar();
    },
  };

  const etapaNecessidades = {
    nome: "Necessidades especiais", pergunta: "Alguém precisa de cuidado especial?", ajuda: "Marque o que valer para cada pessoa. Se ninguém, é só continuar.",
    resumo: () => {
      const n = P.filter((p) => p.necessidades.size).length;
      return n ? plural(n, "pessoa com necessidade", "pessoas com necessidades") : "Nenhuma";
    },
    corpo(c, ok) {
      const b = continuar();
      const blocos = P.map((p, i) => el("fieldset", { class: "pessoa-campos" }, [
        el("legend", { texto: nomeDe(p, i) }),
        ...Object.entries(NECESSIDADES).map(([k, rot]) => el("label", { class: "item" }, [
          el("input", { type: "checkbox", checked: p.necessidades.has(k),
            onchange: (e) => { e.target.checked ? p.necessidades.add(k) : p.necessidades.delete(k); } }),
          el("span", { texto: rot }),
        ])),
      ]));
      c.append(...blocos, linhaAcoes(b));
      b.addEventListener("click", ok);
    },
  };

  const etapaConfirmar = {
    nome: "Confirmar", pergunta: "Registrar a chegada?", ajuda: "Confira os nomes. Se chegaram antes, mude a hora.",
    resumo: () => "",
    corpo(c) {
      const dl = el("dl", { class: "revisao" });
      P.forEach((p, i) => {
        const extra = [`Mãe: ${p.nome_mae}`, digitos(p.cpf) ? cpfParte(digitos(p.cpf)) : "Sem CPF",
          ...[...p.necessidades].map((k) => NECESSIDADES[k])];
        dl.append(el("dt", { texto: nomeDe(p, i) }), el("dd", {}, juntar(extra)));
      });
      const rotulo = P.length > 1 ? `Registrar ${P.length} pessoas` : "Registrar chegada";
      const b = continuar(rotulo);
      const quando = campoDataHora("chegada");
      c.append(
        ...(P.length > 1 ? [el("p", { class: "dica", texto: "Elas ficam juntas como um grupo familiar." })] : []),  // append(null) escreveria "null"
        dl,
        ...quando.nos,
        linhaAcoes(b, el("button", { type: "button", class: "texto-link pequeno", texto: "Cancelar", onclick: fechar })),
      );
      b.addEventListener("click", async () => {
        if (!quando.valido()) { quando.input.focus(); return; }
        b.disabled = true; b.textContent = "Registrando…";
        const corpo = { pessoas: P.map((p) => ({ nome: p.nome, nome_mae: p.nome_mae, cpf: digitos(p.cpf) || null, necessidades: [...p.necessidades] })) };
        const entrada = quando.valor();
        if (entrada) corpo.entrada_em = entrada;
        const r = await acao("registrar_chegada", { p: { abrigo_id: abrigo.id }, corpo });
        if (!r.ok) { avisar(msg, r.erro); b.disabled = false; b.textContent = rotulo; return; }
        const feito = `Chegada registrada: ${plural(r.dados.pessoas.length, "pessoa", "pessoas")}.`;
        avisar(msg, [feito, ...r.dados.avisos].join(" "), r.dados.avisos.length === 0);
        mostrarLotacao(r.dados.lotacao);
        P = [novaPessoa()];
        fechar();
        carregar();
      });
    },
  };

  // abrigo inativo: a página não traz o botão, só o aviso para reativar (a API recusa com 409)
  abrir?.addEventListener("click", () => {
    avisar(msg, "");
    P = [novaPessoa()];
    acoesTopo.hidden = true;
    caixa.hidden = false;
    checklist(caixa, {
      titulo: "Registrar chegada.", sub: "Três etapas curtas. Nada é salvo até a última.",
      etapas: [etapaQuem, etapaNecessidades, etapaConfirmar], inicio: { atual: 0 },
    });
  });

  // ---------- busca por nome ----------
  const busca = document.getElementById("busca");
  const resultados = document.getElementById("resultados");
  const escopo = document.getElementById("escopo");
  const ESCOPO = { todos: "Buscando em todos os abrigos, menos os sensíveis. De outros abrigos aparece só o nome.", este_abrigo: "Buscando só neste abrigo até ele ser verificado." };
  let t, pedido = 0;
  async function procurar() {
    const termo = busca.value.trim();
    const meu = ++pedido;
    if (termo.length < 2) { resultados.hidden = true; resultados.replaceChildren(); return; }
    const r = await acao("buscar_abrigados", { p: { abrigo_id: abrigo.id }, corpo: { nome: termo } });
    if (meu !== pedido) return;
    resultados.hidden = false;
    if (!r.ok) { resultados.replaceChildren(el("li", { class: "vazio", texto: r.erro })); return; }
    escopo.textContent = ESCOPO[r.dados.escopo] || escopo.textContent;
    const achados = r.dados.resultados;
    const dica = r.dados.aviso ? [el("li", { class: "vazio", texto: r.dados.aviso })] : [];  // outros abrigos pedem nome e sobrenome
    if (!achados.length) { resultados.replaceChildren(el("li", { class: "vazio", texto: "Ninguém com esse nome." }), ...dica); return; }
    resultados.replaceChildren(...achados.map((x) => {
      // de outro abrigo só vêm o nome e o contato (ADR 0008)
      const meta = !x.meu_abrigo ? ["Em outro abrigo", x.contato] : [`Mãe: ${x.nome_mae}`,
        x.cpf ? cpfParte(x.cpf) : null, [x.abrigo.nome, x.abrigo.municipio].filter(Boolean).join(", "),
        `Entrada ${data(x.entrada_em)}`, x.presente ? "Presente" : `Saiu ${data(x.saida_em)}`];
      return el("li", {}, [el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: x.nome }), el("span", { class: "item-meta" }, juntar(meta))])]);
    }), ...dica);
    // cada grupo tem seu limite: `limite` para os seus abrigos e `limite_outros` para os outros
    const limiteOutros = r.dados.limite_outros || r.dados.limite;
    const meus = achados.filter((x) => x.meu_abrigo).length;
    if (meus >= r.dados.limite || achados.length - meus >= limiteOutros) resultados.append(el("li", { class: "vazio", texto: `Mostrando até ${r.dados.limite} dos seus abrigos e ${limiteOutros} de outros. Digite mais do nome.` }));
  }
  busca.addEventListener("input", () => { clearTimeout(t); t = setTimeout(procurar, 350); });

  carregar();
}
