# Backlog: regional-painel

**Mapa refaz a visão do painel**
`GET /regional/mapa` calcula de novo os abrigos visíveis que o painel já calculou na mesma abertura da página (`middleware/brasil/cobertura.py`); o cliente já tem os pontos.

**Nomes de status repetidos no front**
`NOME_STATUS` em `regional.js` repete `STATUS` de `estoque.js`; `regional.js` esconde a quantidade 0 e `estoque.js` não.

**Caixa do mapa em duas ordens**
`malha.caixa()` devolve (oeste, sul, leste, norte) e `malha.na_caixa()` recebe (sul, oeste, norte, leste); `cobertura.py` reordena à mão. `feicao()` devolve None para código ausente e `caixa()` lança KeyError.

**Duas formas de saber se o Regional está confirmado**
`frontend/brasil/__init__.py` pergunta pelo status de dois jeitos diferentes nas rotas do Regional.

**WALKTHROUGH da fatia 2a**
`middleware/brasil/WALKTHROUGH.md` não tem nada do Regional (handoff, "Done when"). Escrever no fim da fatia 2a, na `regional-pedidos-telas`. Resolvido na `regional-pedidos-telas` (seção "Fatia 2a: Gestor Regional").
