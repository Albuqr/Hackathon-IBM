# ADR 0020: o envio só sai quando a origem confirma

Status: aceita · 2026-12-30 · muda a ADR 0012 (o estoque da origem caía ao enviar) e a ADR 0014 (cancelar sempre devolvia)

## Context
Quando o Regional mandava um item de um abrigo para outro, o estoque da origem caía na hora, sem a origem saber. Se nada saísse, os dois lados ficavam com números errados. A chegada também era tudo ou nada: não dava para dizer que chegaram 160 dos 200 litros. João aprovou o desenho do estoque em 28 de dezembro de 2026.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Um passo novo, com linha em `pedido_saidas` e o estado lido de `vista_pedidos` | a tabela `pedidos` não muda; o que aguarda já conta como o que vem | quem lê `pedidos` direto não vê a diferença | atende (escolhida) |
| Estado novo na coluna `pedidos.estado` | um lugar só | a coluna tem `CHECK`: mudá-lo pede refazer a tabela | não atende |
| Tarefa em segundo plano para vencer os prazos | cancela na hora exata | mais um processo para vigiar; se ele para, o envio fica preso | pior |

## Decision
- **Aguardando saída.** O envio de um abrigo nasce assim. O estoque da origem não muda, mas a quantidade fica reservada: a origem não pode ceder o mesmo item duas vezes.
- **"Saiu"** é do gestor do abrigo de origem. Só então o estoque dela cai, sem passar de zero. Centro e doador pulam esse passo.
- **"Não vai sair"** cancela sem esperar o prazo. O motivo fica no registro como "A origem avisou que não vai sair", no nome do gestor.
- **Prazo:** 2 horas se o item está Urgente no destino no momento do envio, 12 horas nos outros casos. O prazo não muda depois.
- **Vencer** acontece na leitura ou gravação seguinte, com a hora do prazo, e não a da leitura. As rotas que mostram pedido ou estoque passam por `pedidos.em_dia`.
- **O que não chega reabre** com a data do pedido original, e volta escalado se estava escalado.
- **"Chegou" leva a quantidade.** O que foi enviado vem preenchido. A diferença reabre. `pedidos.quantidade` continua sendo a enviada, e a recebida fica em `pedido_recebimentos`.
- **Chegou sem "Saiu".** Vale pelos dois passos: a origem perde o que chegou, no máximo o que foi enviado. O que chega a mais segue a ADR 0026. Depois do prazo, o destino ainda tem 24 horas para dizer "Chegou mesmo assim". O que alguém cancelou não aceita chegada.
- **Cancelar** antes do "Saiu" só solta a reserva. Depois, a quantidade enviada volta inteira para a origem, porque ela saiu de verdade, mesmo que o estoque registrado fosse menor.
- **Privacidade.** A origem vê "Outro abrigo da região", nunca o nome do destino. O transporte é combinado com o Regional.
- **Avisos do gestor** em `GET /abrigos/{id}/avisos`: saídas a confirmar, itens para contar e pedidos sugeridos. As saídas são de todos os abrigos do gestor, cada uma com o nome do abrigo de onde sai (João, 30 de dezembro de 2026). As contagens são só do abrigo aberto. A faixa se atualiza a cada minuto.

## Consequences
- Um GET pode gravar: a primeira leitura depois do prazo cancela o envio vencido. Sem nada vencido, é só uma consulta.
- Código novo que mostra pedido lê `vista_pedidos`. Um teste limita quem lê a tabela `pedidos`.
- O relatório ainda soma o que aguarda saída como "a caminho", para usar o índice da ADR 0016.
- O envio que já estava a caminho na publicação não tem linha em `pedido_saidas` e segue a regra antiga: a origem já tinha perdido a quantidade.
