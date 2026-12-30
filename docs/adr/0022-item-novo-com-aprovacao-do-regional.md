# 0022 — Item novo com aprovação do Regional
status: accepted · date: 2026-12-30

## Context
A ADR 0007 deixava o item criado por um gestor aparecer para todos na hora, e dizia que faltava quem cuidasse da lista. Com o status calculado (ADR 0019), cada item também precisa de um tipo e de um consumo, que o gestor não tem como definir para todos os abrigos. João aprovou o desenho em 28 de dezembro de 2026.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| O item vale na hora só no abrigo que criou; um Regional aprova ou junta a outro | não trava o gestor; a lista fica limpa; o consumo tem quem o defina | o item espera uma pessoa para valer em todo lugar | atende (escolhida) |
| Aparece para todos na hora (ADR 0007) | ninguém espera | quase iguais se acumulam; não há consumo | substituída |
| Só o admin aprova | uma pessoa só decide | o admin não conhece o que falta na região | pior |

## Decision
- **Quem decide:** qualquer Regional confirmado, mesmo sem cobrir o abrigo. A fila (`GET /regional/itens-novos`) mostra nome, grupo e unidade, nunca o abrigo nem quem criou. Quem decide depois recebe 409.
- **Aprovar:** o Regional pode corrigir o nome, que é texto livre e passa a aparecer para todos. Ele define grupo, tipo e consumo por pessoa. Sem consumo, o item fica "sem referência", como os alimentos. O consumo começa a contar na aprovação. A unidade não muda, porque as quantidades já registradas estão nela.
- **Juntar:** o Regional escolhe um item aprovado, que fica. O estoque e os pedidos do outro passam para ele em todos os abrigos, somados. Unidades diferentes pedem a conversão ("1 pacote = 30 unidades"), que fica escrita em `itens_tipo.fonte` do item juntado.
- **O que passa:** o pedido aberto fecha no item antigo e abre no que ficou, com a data e a escalada; o envio em curso, e o que venceu e ainda aceita "Chegou mesmo assim", muda de item. A marca Urgente ou Precisa do gestor passa se for pior; a que o sistema pôs ao pedir nunca apaga a marca do gestor. O que já foi recebido ou fechado continua no item antigo. O abrigo que marcou "Não usamos" fica de fora.
- **O que fica guardado:** nenhuma linha é apagada, e o item fica como `juntado`, apontando para o que ficou. O pedido, o estoque e a marca atuais passam para o outro, e o valor de antes de cada abrigo não fica em separado. Quem criar um item com aquele nome recebe o que ficou.
- Nenhuma tabela nem coluna nova: tudo já estava em `itens_tipo` (ADR 0019).

## Consequences
Positivo: a lista passa a ter curadoria, e o item novo ganha conta em todo lugar. Negativo: juntar não tem volta pela tela, por isso pede um segundo toque. A quantidade original de um envio em curso só se recupera pela conversão guardada. Um Regional pode aprovar com um consumo errado, e hoje não há tela para corrigir depois; o abrigo ainda muda o próprio consumo em "Taxas".

## Sources
- ADRs 0007, 0019 e 0020 do próprio repositório; decisões de João de 28 de dezembro de 2026, repetidas aqui.
