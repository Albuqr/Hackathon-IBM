# ADR 0014: cancelar um envio a caminho

Status: aceita · 2026-12-16

## Context
O Regional manda um recurso e o estoque da origem cai na hora (ADR 0012). Se o envio não vai chegar, hoje só resta o destino confirmar algo que não recebeu, ou deixar o pedido a caminho para sempre. O cliente decidiu que o Regional cancela, com motivo, a quantidade volta à origem como Sobrando e o pedido reabre. Faltava dizer o que acontece quando a origem mexeu no item depois do envio, e quem pode cancelar; João respondeu em 16 de dezembro de 2026 (Q33 e Q34).

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| O pedido vira `cancelado`, e o registro vai numa tabela nova | o estado já existe no `CHECK` de `pedidos`; aditiva; quem, quando e por quê ficam guardados | uma tabela a mais no merge | atende (escolhida) |
| Colunas de motivo e autor em `pedidos` | uma tabela a menos | o `brasil.db` que já existe não recebe coluna nova (ADR 0013) | pior |
| Voltar o mesmo pedido para `aberto` | nada novo | apaga que houve um envio; com envio parcial, ficariam dois pedidos abertos do mesmo item | pior |

## Decision
- **Só o que está a caminho cancela.** O resto responde 409. Receber e cancelar ao mesmo tempo: vale o primeiro, porque a conferência e a gravação ficam na mesma transação.
- **O destino** é refeito pela conta única da ADR 0012: o que ainda falta volta a ser pedido, somado ao aberto que existir. O escalado volta escalado, mandado em parte ou inteiro: a Área já tinha recebido esse pedido, e cancelar o envio não muda isso. Se ele não precisa mais, nada abre.
- **A origem** recebe a quantidade X de volta (Q33). Doador: nada volta.
  | Item na origem agora | Depois |
  |---|---|
  | Sobrando N | Sobrando N + X |
  | OK sem quantidade, que é o que fica quando o envio levou tudo, ou fora da lista | Sobrando X |
  | OK N | no abrigo, OK N + X; no centro, Sobrando N + X |
  | Urgente ou Precisa N | cobre a falta primeiro: N − X; em 0, OK sem quantidade; o excedente vira Sobrando |
  | sem quantidade, em qualquer outro status | não muda |
  Alternativa recusada: marcar sempre Sobrando. Cada item tem um status só, então o N que o abrigo separou para si seria oferecido a outros.
- **Quem cancela (Q34):** todo Regional que vê o destino, a mesma porta de mandar e escalar. Alternativa recusada: só quem mandou, porque ninguém poderia cancelar se essa pessoa deixasse de cobrir o município.
- **O motivo** é obrigatório (3 a 500 caracteres) e fica em `pedido_cancelamentos`, com quem cancelou e quando. Nenhum gestor de abrigo o recebe: o texto é livre e poderia dizer de onde o recurso vinha, o que a ADR 0012 esconde (Q14). "O que saiu" não mostra o cancelado.

## Consequences
Positivo: o estoque e os pedidos voltam a dizer a verdade, e nada do histórico some. Negativo: ninguém é avisado; o destino vê o pedido sair de "A caminho" e a necessidade continuar. Não há tela para ler os motivos. Reverter o código não perde dado: os cancelados continuam cancelados, e a tabela fica sem uso.

## Sources
- `docs-cliente/HANDOFF_regional_completo.md`, item 3, e `docs-cliente/decisoes-abrigos.md` (fora do Git); respostas de João de 2026-12-16 (Q33 e Q34), repetidas aqui.
