// Rotina do admin (frontend/brasil/static/admin.js). Rodar: node --test frontend/brasil/tests/admin.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { textoConfirmarRegional, semEste, rotinaCarregou, coletaRecente, dicaColeta, textoFinalRotina, sensiveisEsperando,
  resumoNoticias, ultimoSucesso } from "../static/admin.js";

const G = { id: 21, name: "Rita Fictícia", orgao: "Defesa Civil de Canoas", email: "rita@teste.brasil" };

test("o segundo toque do Confirmar diz quem é, o que muda e que não se desfaz", () => {
  const t = textoConfirmarRegional(G);
  assert.ok(t.startsWith("Confirmar Rita Fictícia (Defesa Civil de Canoas, rita@teste.brasil) como Gestor Regional?"), t);
  assert.ok(t.includes("A pessoa passa a ver os abrigos dos municípios que escolher."));
  assert.ok(t.endsWith("Não dá para desfazer pela tela."));
});

test("semEste tira só o confirmado e diz se ele ainda estava na lista", () => {
  const lista = [G, { id: 22, name: "Outro" }];
  const primeira = semEste(lista, 21);
  assert.deepEqual(primeira.lista.map((x) => x.id), [22]);
  assert.equal(primeira.estava, true);
  assert.equal(lista.length, 2);  // não mexe na lista recebida
  const repetida = semEste(primeira.lista, 21);  // a resposta do segundo pedido não conta de novo
  assert.deepEqual(repetida.lista.map((x) => x.id), [22]);
  assert.equal(repetida.estava, false);
});

const OK = { ok: true, dados: [] }, FORA = { ok: false, status: 503, erro: "x" };
const QUATRO = { status_coleta: OK, nao_verificadas: OK, regionais_pendentes: OK, sensiveis_pendentes: OK };

test("a rotina só monta com as quatro listas que decidem as etapas", () => {
  assert.equal(rotinaCarregou(QUATRO), true);
  for (const nome of Object.keys(QUATRO)) {
    assert.equal(rotinaCarregou({ ...QUATRO, [nome]: FORA }), false, nome);
    assert.equal(rotinaCarregou({ ...QUATRO, [nome]: undefined }), false, nome);
  }
});

test("distribuição e fila fora não derrubam a rotina", () => {
  assert.equal(rotinaCarregou({ ...QUATRO, distribuicao: FORA, notificacoes: FORA }), true);
  assert.equal(rotinaCarregou({ ...QUATRO }), true);
});

const AGORA = Date.parse("2026-12-29T12:00:00Z");
const fonte = (nome, ok, ultimoOk, tentativa = "2026-12-29T11:50:00+00:00") =>
  ({ fonte: nome, ok, tentativa_em: tentativa, ultimo_ok_em: ultimoOk, erro: ok ? null : "falhou" });

test("coleta de agora em que nenhuma fonte respondeu não conta como feita", () => {
  const coleta = ["inpe", "cemaden", "inmet", "noticias"].map((n) => fonte(n, 0, "2026-12-27T09:00:00+00:00"));
  assert.equal(coletaRecente(coleta, AGORA), false);
  assert.equal(coletaRecente([], AGORA), false);
});

test("coleta conta como feita com uma fonte ok e sucesso de menos de 6 h", () => {
  assert.equal(coletaRecente([fonte("inpe", 1, "2026-12-29T11:00:00+00:00"), fonte("inmet", 0, null)], AGORA), true);
  assert.equal(coletaRecente([fonte("inpe", 1, "2026-12-29T05:00:00+00:00")], AGORA), false);  // 7 h
  assert.equal(coletaRecente([fonte("inpe", 1, "2026-12-29T11:00:00+00:00")], new Date(AGORA)), true);
});

test("ultimo_ok_em sem fuso é UTC", () => {
  // 11:00 em UTC é 1 h antes; lido como hora local de Brasília seria 14:00 UTC (no futuro)
  assert.equal(coletaRecente([fonte("inpe", 1, "2026-12-29 11:00:00")], AGORA), true);
  assert.equal(coletaRecente([fonte("inpe", 1, "2026-12-29 05:00:00")], AGORA), false);
});

test("dica da coleta: algumas falharam, todas falharam, nenhuma falhou", () => {
  const nome = (s) => s.fonte.toUpperCase(), fmt = (iso) => `[${iso}]`;
  assert.equal(dicaColeta([fonte("inpe", 1, "x"), fonte("inmet", 0, null)], nome, fmt), "Falharam: INMET. As outras responderam.");
  assert.equal(dicaColeta([fonte("inpe", 1, "x")], nome, fmt), null);
  assert.equal(dicaColeta([fonte("inpe", 0, "2026-12-27T09:00:00+00:00"), fonte("inmet", 0, "2026-12-26T09:00:00+00:00")], nome, fmt),
    "Nenhuma fonte respondeu na última coleta ([2026-12-29T11:50:00+00:00]). Último sucesso: [2026-12-27T09:00:00+00:00].");
  assert.equal(dicaColeta([fonte("inpe", 0, null)], nome, fmt),
    "Nenhuma fonte respondeu na última coleta ([2026-12-29T11:50:00+00:00]). Nenhuma coleta deu certo ainda.");
});

test("'Usar a coleta de' usa o último sucesso, não a tentativa que falhou", () => {
  const coleta = [fonte("inpe", 0, "2026-12-27T09:00:00+00:00"), fonte("inmet", 0, "2026-12-26T09:00:00+00:00")];
  assert.equal(ultimoSucesso(coleta), "2026-12-27T09:00:00+00:00");
  assert.equal(ultimoSucesso([fonte("inpe", 0, null)]), null);  // sem sucesso nenhum, não há botão
  assert.equal(ultimoSucesso([]), null);
});

test("sem coleta recente, o fim não diz que os dados do mapa são de hoje", () => {
  assert.equal(textoFinalRotina({ dadosDeHoje: false }),
    "Notícias decididas e lacunas conferidas. As previsões de risco estão prontas para consulta.");
  assert.equal(textoFinalRotina({ noticias: 1, dadosDeHoje: false }), "Ficou para depois: 1 notícia. Lacunas conferidas.");
  assert.ok(textoFinalRotina({ noticias: 1, dadosDeHoje: true }).endsWith("Dados de hoje no mapa e lacunas conferidas."));
});

test("o fim da rotina sem pendência continua o de hoje", () => {
  const t = "Dados de hoje no mapa, notícias decididas e lacunas conferidas. As previsões de risco estão prontas para consulta.";
  assert.equal(textoFinalRotina({ noticias: 0, regionais: 0, sensiveis: 0 }), t);
  assert.equal(textoFinalRotina(), t);
});

test("o fim da rotina diz o que ficou para depois, com singular, plural e 'e'", () => {
  assert.ok(textoFinalRotina({ noticias: 1, regionais: 2 }).startsWith("Ficou para depois: 1 notícia e 2 Regionais."));
  assert.equal(textoFinalRotina({ noticias: 1, regionais: 1 }), "Ficou para depois: 1 notícia e 1 Regional. Dados de hoje no mapa e lacunas conferidas.");
  assert.ok(textoFinalRotina({ noticias: 3, regionais: 1, sensiveis: 2 })
    .startsWith("Ficou para depois: 3 notícias, 1 Regional e 2 abrigos de proteção."));
  assert.ok(textoFinalRotina({ sensiveis: 1 }).startsWith("Ficou para depois: 1 abrigo de proteção."));
  assert.ok(!textoFinalRotina({ noticias: 1 }).includes("notícias decididas"));
});

test("abrigos de proteção esperando: par pendente ou endereço alterado, contados por abrigo", () => {
  const par = (abrigo, regional, extra = {}) => ({ abrigo: { id: abrigo }, regional: { id: regional }, necessidades: [], ...extra });
  assert.equal(sensiveisEsperando({ pendentes: [], aprovados: [par(7, 21)] }), 0);
  assert.equal(sensiveisEsperando({ pendentes: [par(7, 21), par(7, 22)], aprovados: [] }), 1);
  assert.equal(sensiveisEsperando({ pendentes: [par(7, 21)], aprovados: [par(8, 21, { endereco_alterado_em: "2026-12-15" })] }), 2);
});

test("resumo da etapa de notícias junta o decidido e o que espera", () => {
  assert.equal(resumoNoticias({ confirmar: 1, descartar: 0 }, 1), "1 confirmada(s), 0 descartada(s) · 1 esperando");
  assert.equal(resumoNoticias({ confirmar: 1, descartar: 0 }, 0), "1 confirmada(s), 0 descartada(s)");
  assert.equal(resumoNoticias({ confirmar: 0, descartar: 0 }, 2), "2 esperando");
  assert.equal(resumoNoticias({ confirmar: 0, descartar: 0 }, 0), "Nenhuma notícia esperando");
});
