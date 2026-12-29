// Regras puras do Começar da voluntária (frontend/brasil/static/perfil.js). Rodar: node --test frontend/brasil/tests/
import { test } from "node:test";
import assert from "node:assert/strict";
import { ordemOnde, resumoOnde, juntarHabilidade, metaConvite, tituloComecar, podeNome } from "../static/perfil.js";

const crise = (id, severity, distancia) => ({ id, title: `Crise ${id}`, severity, distancia });

test("ordemOnde: a inscrita do raio fica no lugar, marcada; a de fora do raio vai para o bloco à parte", () => {
  const perto = [crise("a", 5, 10), crise("b", 4, 20), crise("c", 3, 5)];
  const { noRaio, fora } = ordemOnde(perto, [crise("b", 4, 20), crise("recife", 2, 2978)]);
  assert.deepEqual(noRaio.map((c) => [c.id, c.inscrito]), [["a", false], ["b", true], ["c", false]]);
  assert.deepEqual(fora.map((c) => [c.id, c.inscrito]), [["recife", true]]);
});

test("ordemOnde: inscrever-se não muda a ordem", () => {
  const perto = [crise("a", 5, 10), crise("b", 4, 20), crise("c", 3, 5)];
  const antes = ordemOnde(perto, []).noRaio.map((c) => c.id);
  const depois = ordemOnde(perto, [crise("c", 3, 5)]).noRaio.map((c) => c.id);
  assert.deepEqual(depois, antes);
  assert.deepEqual(ordemOnde(perto, [crise("c", 3, 5)]).fora, []);
});

test("resumoOnde distingue quem pulou a etapa de quem não tem crise no raio", () => {
  assert.equal(resumoOnde(0, 5), "Nenhuma inscrição ainda · 5 crises no seu raio");
  assert.equal(resumoOnde(0, 1), "Nenhuma inscrição ainda · 1 crise no seu raio");
  assert.equal(resumoOnde(0, 0), "Nenhuma crise no seu raio agora");
  assert.equal(resumoOnde(2, 5), "Inscrito(a) em 2 crises");
  assert.equal(resumoOnde(1, 0), "Inscrito(a) em 1 crise");
});

test("juntarHabilidade não repete a mesma habilidade com outra grafia e usa a grafia da padrão", () => {
  const skills = ["Logística"];
  assert.equal(juntarHabilidade(skills, "logística", ["logística"]), skills);
  assert.deepEqual(juntarHabilidade([], " logistica ", ["resgate", "logística"]), ["logística"]);
  assert.deepEqual(juntarHabilidade(["resgate"], "  Cozinha ", ["logística"]), ["resgate", "Cozinha"]);
  assert.deepEqual(juntarHabilidade(["resgate"], "   ", ["logística"]), ["resgate"]);
});

test("metaConvite mostra a UF e a urgência com o rótulo, como Minhas campanhas", () => {
  const k = { org_name: "ONG Brasil Solidário", crisis_title: "Teste Caxias do Sul chuva", crisis_uf: "RS", urgency: "media" };
  assert.equal(metaConvite(k), "ONG Brasil Solidário · Teste Caxias do Sul chuva · RS · urgência Média");
  assert.match(metaConvite(k), /· RS · urgência Média$/);
  assert.equal(metaConvite({ urgency: "alta" }), "ONG ·  · urgência Alta");
});

test("tituloComecar muda quando as cinco etapas terminam", () => {
  assert.equal(tituloComecar(5, 5, "Maria"), "Tudo pronto, Maria.");
  assert.equal(tituloComecar(5, 5, ""), "Tudo pronto.");
  assert.equal(tituloComecar(4, 5, "Maria"), "Comece por aqui.");
});

test("podeNome pede 2 letras depois de tirar os espaços", () => {
  assert.equal(podeNome("  a "), false);
  assert.equal(podeNome(""), false);
  assert.equal(podeNome(undefined), false);
  assert.equal(podeNome("Ana"), true);
});
