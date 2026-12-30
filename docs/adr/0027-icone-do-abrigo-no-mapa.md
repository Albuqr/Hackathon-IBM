# 0027 — O gestor escolhe o ícone e a cor do abrigo, e vê todos os seus no mapa
status: accepted · date: 2026-12-30

## Context
O mapa da tela "Meus abrigos" mostrava só o abrigo aberto, num quadrado verde. Quem cuida de vários abrigos não via onde ficam os outros. João pediu um mapa parecido com o do Gestor Regional, com um ícone colorido por abrigo, escolhido no cadastro.

## Decision
- `GET /brasil/abrigos/{id}/mapa` passa a trazer **os abrigos do próprio gestor**. Abrigo de outro gestor continua fora, até existir a regra do mapa público.
- As crises vêm de até ~10 km em volta de cada abrigo. Os municípios também só em volta de cada um, para que abrigos distantes não tragam meio país.
- O ícone (8 opções) e a cor (8 opções) são listas fechadas, validadas pela API. Os desenhos ficam em `pictogramas.js` e as cores em `brasil.css`, todas com contraste de 4,5:1 com o branco.
- Ficam numa **tabela nova, `abrigos_aparencia`**, no molde de `centros`: não mexe em `abrigos` nem nas vistas. Sem linha, o abrigo é uma casa verde.
- O mapa do Regional continua com os ícones de situação: é assim que ele vê quem precisa de ajuda.

## Consequences
Positivo: a tabela nasce sozinha quando a API sobe, e nenhum dado existente muda. Negativo: a lista de opções existe na API e no frontend; um teste confere que são iguais.

## Sources
- Decisão de João de 30 de dezembro de 2026; ADRs 0005 e 0013 do próprio repositório.
