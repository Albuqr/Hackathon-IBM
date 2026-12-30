# 0026 — O que chega a mais espera a decisão do Regional
status: accepted · date: 2026-12-30

## Context
No "Chegou", o destino podia digitar qualquer número. Num envio de 200, quem digitava 5.000 somava 5.000 ao próprio estoque, e sem o "Saiu" a origem perdia 5.000. João pediu o limite, com a possibilidade de contestar, em 30 de dezembro de 2026.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Só limitar ao enviado | simples | a carga que veio a mais de verdade some do sistema | não atende |
| Limitar e contestar, com o Regional decidindo | quem mandou vê os dois lados | mais uma tarefa para o Regional | atende (escolhida) |
| A origem decide | sabe o que carregou | não sabe para onde o item foi (Q14) | pior |

## Decision
- **Só o enviado entra na hora**, no estoque dos dois lados. O que passa não muda nada até a decisão.
- **Contestar** é digitar mais do que o enviado no "Chegou", com o motivo, de 3 a 500 caracteres. Sem motivo, 422.
- **Quem decide** é qualquer Regional confirmado que vê o destino, em `POST /regional/pedidos/{id}/contestacao`. A lista fica em `GET /regional/contestacoes` e na tela Necessidades. Vale uma resposta só.
- **Ninguém aceita a própria contestação** (João, 30 de dezembro de 2026). No centro de distribuição, quem recebe é um Regional: ele pode recusar a sua, mas outro Regional precisa aceitar. Quando o Gestor de Área existir, esse caso fica com ele.
- **Aceitar:** o destino ganha, o pedido dele diminui e a origem perde, sem passar de zero. Do doador, só o destino muda.
- **Quem contou depois** já tem o número certo: nada muda num lugar (nem o estoque, nem o pedido) se ele contou o item depois de a carga chegar (destino) ou sair (origem).
- **Recusar** não muda nenhum estoque.
- **O gestor vê a resposta** nos avisos do abrigo, por 48 horas.
- **Tabela nova** `pedido_contestacoes`, uma linha por envio, com quem contestou, quem decidiu e quando. Nenhuma tabela existente muda.

## Consequences
- A contestação não vence: fica na lista até um Regional responder.
- O centro criado por um Regional é só dele: a contestação ali fica parada até existir o Gestor de Área. Enquanto isso, contar o item no centro acerta o estoque do centro, mas não o da origem.
- `pedido_recebimentos.recebida` guarda só o que entrou na hora. O relatório não soma o que foi aceito depois.
- Ao juntar um item, a contestação sem resposta passa para o item que fica, com a quantidade convertida. A contagem feita no item antigo, entre a chegada e a junção, não conta como "contou depois".
