// Dash Brasil — pessoas do abrigo (ADR 0006): lotação, registrar chegada em etapas, saída e busca por nome.
// Leve para sinal fraco: sem mapa, sem diálogos do navegador; a confirmação de saída fica na própria linha.
// Nada aqui escreve dados de pessoas no console do navegador.
import { el, acao, avisar, data, toast, erroPerto, protegerSaida } from "./cliente.js";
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
const fmtNumero = new Intl.NumberFormat("pt-BR");

// Uma chegada leva até 50 pessoas (o max_length de Chegada.pessoas na API). A dica é a mesma que a tela dá ao 422 da API.
export const LIMITE_PESSOAS = 50;
export const dicaDoLimite = (n) => (n >= LIMITE_PESSOAS ? `Registre até ${LIMITE_PESSOAS} pessoas por chegada.` : "");

// Depois de uma chegada que falhou. Sem resposta ou com erro do servidor (r.talvezGravado, do acao()), a família pode já
// ter entrado: a tela não deixa repetir na hora, recarrega a lista e pede para conferir (repetir duplicaria a família).
export const SEM_RESPOSTA_DA_CHEGADA = "Não recebemos resposta. Confira na lista se a chegada já entrou antes de tentar de novo.";
export const aposFalhaDaChegada = (r) =>
  (r.talvezGravado ? { conferir: true, texto: SEM_RESPOSTA_DA_CHEGADA } : { conferir: false, texto: r.erro });
// Junto do aviso acima: "Editar" numa etapa feita abre o Confirmar de novo, com o botão ligado.
export const COMO_TENTAR_DE_NOVO = "Se não entrou, toque em “Editar” numa etapa acima.";

// Depois de uma saída que falhou. 409: a saída já foi registrada (por outra tela): a lista recarrega e o aviso fica
// junto dela. Os outros erros ficam na linha da pessoa, com o Confirmar ligado (repetir uma saída já gravada dá 409).
export const aposFalhaDaSaida = (r) => ({ recarregar: r.status === 409, texto: r.erro });

// A lista de quem chegou mudou: se Necessidades já estava feita, ela volta a ser pendente (a pessoa nova precisa da
// pergunta) e o checklist redesenha tudo. Devolve se redesenhou.
export const ETAPA_NECESSIDADES = 1;
export function reabrirNecessidades(ck) {
  if (!ck?.feitas.delete(ETAPA_NECESSIDADES)) return false;
  ck.render();
  return true;
}

// Aviso no fim da busca quando ela bateu no limite. Neste abrigo (não verificado) só há um grupo; em todos os abrigos,
// `limite` vale para os seus abrigos e `limite_outros` para os outros.
export function avisoDoLimite(dados, achados) {
  const { escopo, limite } = dados;
  if (escopo === "este_abrigo") {
    return achados.length >= limite ? `Mostrando as ${limite} primeiras pessoas deste abrigo. Digite mais do nome.` : "";
  }
  const limiteOutros = dados.limite_outros || limite;
  const meus = achados.filter((x) => x.meu_abrigo).length;
  return meus >= limite || achados.length - meus >= limiteOutros
    ? `Mostrando até ${limite} dos seus abrigos e ${limiteOutros} de outros. Digite mais do nome.` : "";
}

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
// O campo não tem segundos: a entrada às 14:30:45 vira 14:30 na comparação, e a saída às 14:30 vale (a API também
// confere). Campo intocado não acusa "antes da entrada": ele não vai para a API, que usa a hora do registro.
export function erroDataHora(valor, { agora, desde = null, campo, intocado = false }) {
  const d = new Date(valor);
  if (!valor || Number.isNaN(d.getTime())) return "Informe a data e a hora.";
  if (d.getTime() > agora.getTime() + FOLGA_FUTURO_MS) return `A ${campo} não pode estar no futuro.`;
  if (desde && !intocado) {
    const minuto = new Date(desde);
    minuto.setSeconds(0, 0);
    if (d < minuto) return "A saída não pode ser antes da entrada.";
  }
  return "";
}

// Liga o campo já criado (com value = agora) às regras: `erro()` é o texto do erro, e `valor()`, o que vai para a API.
// Intocado é o campo ainda com o valor inicial. Com a caixa aberta por muito tempo, focar o campo traz o agora de novo
// (value, se intocado, e max). `agora` é o relógio (trocado nos testes).
export function ligarDataHora(input, { campo, desde = null, agora = () => new Date() }) {
  let inicial = input.value;
  input.addEventListener("focus", () => {
    const v = valorLocal(agora());
    if (input.value === inicial) { input.value = v; inicial = v; }
    input.max = v;
  });
  return {
    erro: () => erroDataHora(input.value, { agora: agora(), desde, campo, intocado: input.value === inicial }),
    valor: () => dataParaEnviar(input.value, inicial),
  };
}

// Campo "Data e hora da <campo>", começando em agora. `valido()` mostra o erro; `valor()` é o que vai para a API.
function campoDataHora(campo, desde = null) {
  const input = el("input", atributosDataHora(new Date(), desde));
  const erro = el("p", { class: "erro-campo", "aria-live": "polite" });
  const regras = ligarDataHora(input, { campo, desde });
  const valido = () => !(erro.textContent = regras.erro());
  input.addEventListener("input", valido);
  return { nos: [el("label", { class: "rotulo" }, [`Data e hora da ${campo}`, input]), erro], input, valido, valor: regras.valor };
}

export function iniciarPessoas({ abrigo, msg }) {
  const lotNum = document.getElementById("lot-num");
  const lotAviso = document.getElementById("lot-aviso");
  const lista = document.getElementById("presentes");
  const tituloLista = document.getElementById("t-presentes");

  function mostrarLotacao(l) {
    lotNum.textContent = `${fmtNumero.format(l.presentes)} de ${fmtNumero.format(l.capacidade)}`;
    lotAviso.hidden = !l.lotado;
    lotAviso.textContent = l.acima ? `Acima da capacidade: ${fmtNumero.format(l.acima)} ${l.acima === 1 ? "pessoa" : "pessoas"} a mais.` : "Abrigo lotado: não há vagas livres.";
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
        erroPerto(nao, "");
        sim.disabled = true; sim.textContent = "Registrando…";
        const saida = quando.valor();
        const r = await acao("registrar_saida", { p: { pessoa_id: p.id }, corpo: saida ? { saida_em: saida } : {} });
        if (!r.ok) {
          sim.disabled = false; sim.textContent = "Confirmar saída";
          const f = aposFalhaDaSaida(r);
          if (f.recarregar) { await carregar({ focar: true }); erroPerto(tituloLista, f.texto); return; }
          erroPerto(nao, f.texto); sim.focus(); return;
        }
        avisar(msg, ""); erroPerto(tituloLista, "");
        mostrarLotacao(r.dados.lotacao);
        toast("Saída registrada.");
        carregar({ focar: true });
      });
    });
    return el("div", { class: "pessoa", "data-pessoa": String(p.id) }, [
      el("div", { class: "item-texto" }, [el("span", { class: "item-titulo", texto: p.nome }), el("span", { class: "item-meta" }, juntar(meta))]),
      acoes,
    ]);
  }

  // focar: depois de uma saída a linha some, e o foco vai para o título da lista (sem rolar a tela).
  async function carregar({ focar = false } = {}) {
    desenharLista(await acao("pessoas_abrigo", { p: { abrigo_id: abrigo.id } }));
    if (focar) tituloLista.focus({ preventScroll: true });
  }
  let desenhada = false;  // a lista já apareceu uma vez
  function desenharLista(r) {
    if (!r.ok) {
      // Recarregar que falhou (sem rede, por exemplo) não apaga quem já estava na tela: o aviso fica junto do título.
      if (desenhada) erroPerto(tituloLista, r.erro);
      else lista.replaceChildren(el("li", { class: "vazio", texto: r.erro }));
      return;
    }
    desenhada = true;
    erroPerto(tituloLista, "");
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
  let ck = null;  // o checklist aberto (etapas.js)
  const nomeDe = (p, i) => p.nome.trim() || `Pessoa ${i + 1}`;
  // Com algo digitado na chegada, o navegador pergunta antes de sair da tela. Fechar a caixa (Cancelar ou sucesso) libera.
  if (caixa) protegerSaida(() => !caixa.hidden && P.some((p) => p.nome.trim() || p.nome_mae.trim() || digitos(p.cpf)));

  function fechar() { caixa.hidden = true; caixa.replaceChildren(); ck = null; acoesTopo.hidden = false; abrir.focus(); }

  // A lista de quem chegou mudou: Necessidades volta a ser pendente, para a pessoa nova receber a pergunta. Se ela já
  // estava feita, o checklist redesenha tudo (e a etapa Quem chegou com ele); senão, `desenhar` redesenha só os campos.
  // Depois, o foco vai para o Nome da pessoa `foco` (a nova, ou a que ficou no lugar da que saiu).
  function mudouLista(foco, desenhar) {
    if (!reabrirNecessidades(ck)) desenhar();
    caixa.querySelectorAll(".etapa.atual .pessoa-campos")[foco]?.querySelector("input")?.focus();
  }

  const etapaQuem = {
    nome: "Quem chegou", pergunta: "Quem chegou?", ajuda: "Uma pessoa, ou todas as que chegaram juntas (família, grupo).",
    resumo: () => P.map(nomeDe).join(", "),
    corpo(c, ok) {
      const valida = (p) => p.nome.trim() && p.nome_mae.trim() && [0, 11].includes(digitos(p.cpf).length);
      const b = continuar("Continuar", () => P.every(valida));
      const atualizar = () => { b.disabled = !P.every(valida); };
      function desenhar() {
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
              onclick: () => { P.splice(i, 1); mudouLista(Math.min(i, P.length - 1), desenhar); } }) : null,
          ]);
        });
        const limite = dicaDoLimite(P.length);
        const mais = el("button", { type: "button", class: "botao botao-secundario", texto: "Adicionar outra pessoa do mesmo grupo",
          disabled: Boolean(limite), onclick: () => {
            if (dicaDoLimite(P.length)) return;
            P.push(novaPessoa()); mudouLista(P.length - 1, desenhar);
          } });
        c.replaceChildren(...blocos, linhaAcoes(mais), ...(limite ? [el("p", { class: "dica", texto: limite })] : []),
          linhaAcoes(b, el("button", { type: "button", class: "texto-link pequeno", texto: "Cancelar", onclick: fechar })));
        atualizar();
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
      const linha = linhaAcoes(b, el("button", { type: "button", class: "texto-link pequeno", texto: "Cancelar", onclick: fechar }));
      c.append(
        ...(P.length > 1 ? [el("p", { class: "dica", texto: "Elas ficam juntas como um grupo familiar." })] : []),  // append(null) escreveria "null"
        dl,
        ...quando.nos,
        linha,
      );
      b.addEventListener("click", async () => {
        if (!quando.valido()) { quando.input.focus(); return; }
        erroPerto(linha, "");
        b.disabled = true; b.textContent = "Registrando…";
        const corpo = { pessoas: P.map((p) => ({ nome: p.nome, nome_mae: p.nome_mae, cpf: digitos(p.cpf) || null, necessidades: [...p.necessidades] })) };
        const entrada = quando.valor();
        if (entrada) corpo.entrada_em = entrada;
        const r = await acao("registrar_chegada", { p: { abrigo_id: abrigo.id }, corpo });
        if (!r.ok) {
          // O erro fica na etapa, junto do botão. Sem resposta, o botão continua desligado (repetir duplicaria a
          // família): a lista recarrega para conferir, e a tela diz como tentar de novo ("Editar" uma etapa).
          const f = aposFalhaDaChegada(r);
          b.textContent = rotulo;
          if (f.conferir) {
            await carregar(); erroPerto(linha, `${f.texto} ${COMO_TENTAR_DE_NOVO}`); tituloLista.focus({ preventScroll: true }); return;
          }
          b.disabled = false; erroPerto(linha, f.texto); b.focus(); return;
        }
        erroPerto(tituloLista, "");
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
    ck = checklist(caixa, {
      titulo: "Registrar chegada", sub: "Três etapas curtas. Nada é salvo até a última.",
      etapas: [etapaQuem, etapaNecessidades, etapaConfirmar], inicio: { atual: 0 },
    });
    // o botão tocado sumiu: o foco vai para a pergunta da etapa aberta
    const pergunta = caixa.querySelector(".etapa.atual h2");
    pergunta?.setAttribute("tabindex", "-1");
    pergunta?.focus();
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
    const limite = avisoDoLimite(r.dados, achados);
    if (limite) resultados.append(el("li", { class: "vazio", texto: limite }));
  }
  busca.addEventListener("input", () => { clearTimeout(t); t = setTimeout(procurar, 350); });

  carregar();
}
