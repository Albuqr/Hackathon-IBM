# 0012 — Pedidos do abrigo, envio pelo Regional e estoque que se move sozinho
status: accepted · date: 2026-12-14

## Context
O item 5 do handoff da fatia 2a: marcar um item Urgente ou Precisa com quantidade **é** o pedido, sem passo a mais para o gestor do abrigo. O Regional escolhe a fonte (a sobra de outro abrigo, um centro de distribuição ou um doador de fora do sistema), pode mandar menos do que foi pedido e pode escalar o pedido para a Área. O abrigo de destino confirma a chegada. O estoque muda sozinho: a origem perde ao enviar, o destino ganha ao receber, o doador não conta. Profissionais e veículos são pedidos do mesmo jeito, mas nunca viram estoque. `abrigo_itens.quantidade` tem dois sentidos (ADR 0007): com Urgente/Precisa é "precisa de X"; com OK/Sobrando é a quantidade aproximada que há. João aprovou, em 14 de dezembro de 2026, a tabela de estados e as respostas Q1 a Q9 abaixo, e em 15 de dezembro as respostas Q10 a Q14; os documentos do cliente ficam fora do Git, então as decisões estão repetidas aqui.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Tabela `pedidos` com uma linha por envio, e "aberto = precisa − soma do que está a caminho" calculado num lugar só | aditiva; o histórico fica (quem enviou, de onde, quando); o envio parcial é só uma linha a mais | a regra "um aberto por (abrigo, item)" mora no código | atende (escolhida) |
| Guardar o pedido em colunas novas de `abrigo_itens` | sem tabela nova | uma linha por item não guarda dois envios a caminho nem o histórico; muda uma tabela existente | pior |
| `pedidos` com índice único parcial `(abrigo_id, item_id) WHERE estado IN ('aberto','escalado')` | o banco garante a regra | o merge copia só o DDL das tabelas (`merge_brasil.py`, `_preparar_crisis`): o índice some no banco do Crisis; mudar o merge é "pare e pergunte" no handoff | trocada (ver Concorrência) |
| Prioridade guardada no pedido | o pedido carrega a urgência | duas fontes para a mesma informação; ela já está em `abrigo_itens.status` | pior |

## Decision
- **Tabela** `pedidos` (aditiva): destino `abrigo_id`, `item_id`, `quantidade` (> 0), `estado`, a fonte (`fonte_tipo` `abrigo`/`centro`/`doador`, `fonte_abrigo_id`, `fonte_nome`), quem enviou e quem escalou, e as datas de cada passo. A prioridade vem de `abrigo_itens.status`. `pedidos` entra em `ORDEM` e `REFERENCIAS` do merge (ADR 0002): destino e origem como abrigos, item como item, autores como usuários.
- **Estados e quem os move:**
  | Estado | Como chega | Quem |
  |---|---|---|
  | `aberto` | marcar Urgente/Precisa com quantidade | gestor do abrigo (`PUT /brasil/abrigos/{id}/estoque/{item}`) |
  | `escalado` | `POST /brasil/regional/pedidos/{id}/escalar`, só de `aberto` | Regional confirmado |
  | `a_caminho` | `POST /brasil/regional/pedidos/{id}/enviar`, de `aberto` ou `escalado` | Regional confirmado |
  | `recebido` | `POST /brasil/abrigos/{id}/pedidos/{pid}/receber`, só de `a_caminho` | gestor do abrigo de destino |
  | `fechado` | o "precisa de" acaba: sem quantidade, OK, Sobrando, item tirado da lista, ou tudo já a caminho | o sistema |
  O escalado continua atendível pelo Regional nesta fatia (Q4). `GET /brasil/regional/pedidos` traz aberto, escalado e a caminho dos abrigos na visão do Regional (`cobertura.abrigos_visiveis`); `GET /brasil/abrigos/{id}/pedidos` traz tudo do abrigo para o gestor dele.
- **Uma conta só:** `pedidos._sincronizar` calcula aberto = "precisa de" − soma do que está a caminho. Maior que 0: cria ou atualiza o único aberto/escalado (o escalado continua escalado). Até 0: fecha. Toda gravação de estoque termina nela.
- **Envio de X:** X igual ao aberto, o próprio pedido vai a caminho; X menor, um pedido novo a caminho e o aberto (ou escalado) cai X; X maior, ou pedido que não está aberto nem escalado, 409; X até 0, 422. Fonte `abrigo`: fora da visão 404, o próprio destino 422, profissional ou veículo 422 (Q3: só doador ou órgão), origem sem Sobrando com quantidade de pelo menos X 409 (Q2). Fonte `doador`: precisa de nome.
- **Estoque nos movimentos (Q1, num lugar só, `pedidos._mover`):** ao enviar e ao receber, nunca se grava 0. No destino, ao receber X: Urgente/Precisa N cai para N − X; em exatamente 0 vira OK sem quantidade; abaixo de 0 vira OK com o excedente. Profissional ou veículo que chega a 0 ou abaixo sai da lista. OK/Sobrando soma X; sem quantidade continua sem. Item já tirado da lista volta como OK com X (profissional ou veículo: nada). Na origem, ao enviar: Sobrando cai X; em 0 vira OK sem quantidade. Precisa sem quantidade não muda ao receber (Q8: o pedido fica recebido e o gestor atualiza; o aviso na tela vem na branch das telas). O gestor continua corrigindo o estoque à mão.
- **O que o gestor digita (Q7):** a regra "nunca gravar 0" vale só para os movimentos automáticos. À mão, Urgente/Precisa com 0 é recusado com "Informe quantos precisa", Sobrando com 0 com "Informe quanto sobra", e OK com 0 grava 0, porque é a contagem do gestor. O status que o gestor escolheu nunca muda sem ele ver. **Muda a fatia 1:** antes, Urgente ou Sobrando com 0 eram gravados como digitados ("Urgente, 0").
- **Quem grava:** Pela API, `pedidos.py` é o único que grava `abrigo_itens` (só a semente de teste grava direto). O estoque valida e chama `pedidos.gravar`/`tirar`; `pedidos` nunca importa o estoque. Isso fecha a regra do Q1 e a sincronização num módulo.
- **Acesso:** as rotas do Regional exigem Regional confirmado (`Acesso.regional_confirmado`). Pedido inexistente e pedido de abrigo fora da visão dão o mesmo 404. O gestor só vê e recebe pedidos do próprio abrigo (`abrigo_do_gestor`, 404). As respostas ao Regional têm lista fechada de campos: pedido, abrigo, item e fonte, sem dado de abrigado e sem ids de outros Regionais (`enviado_por`, `escalado_por` ficam de fora, como na ADR 0011). O abrigo de origem só aparece (`fonte_abrigo_id`) se estiver na visão daquele Regional; num município dividido, o outro Regional vê só que veio de um abrigo. O gestor do abrigo não vê id de Regional nem id de abrigo de origem (Q13): a fonte chega a ele só como `fonte`, um texto com o tipo e o nome ("Doador: [nome]", "Centro de distribuição: [nome]"); abrigo de origem aparece sempre como "Outro abrigo da região", sem nome (Q14). Um rótulo sem nome só para o abrigo sensível diria ao gestor do destino que a doação veio de um abrigo de proteção: é o mesmo sinal que a ADR 0008 recusa na busca de pessoas.
- **Reservados:** `cancelado` existe no `CHECK` do estado, mas nada o usa: cancelar um envio fica para a issue #22 (Q5). `centro` existe no `CHECK` da fonte, mas a API responde 422 até existirem os centros de distribuição; se eles virarem tabela própria, entra `fonte_centro_id` (coluna aditiva).

## Concorrência: um só aberto por (abrigo, item), no código
A regra "um só pedido aberto ou escalado por (abrigo, item)" fica no código, e não num índice único parcial do banco, porque o merge (`merge_brasil.py`, `_preparar_crisis`) copia só o DDL das tabelas: o índice se perderia no banco do Crisis depois do merge, e mudar a lógica do merge é um item de "pare e pergunte" no handoff. Em vez do índice:
- toda escrita passa por `pedidos.gravar`/`tirar` ou pelas rotas de enviar, escalar e receber;
- cada uma abre `BEGIN IMMEDIATE` antes da primeira leitura e confere e grava na mesma transação; os ajudantes não dão commit;
- receber é um `UPDATE ... WHERE estado='a_caminho'` que precisa mudar exatamente uma linha (senão 409).
Dois testes de corrida guardam a regra: dois Regionais mandando 200 de um aberto de 300 ao mesmo tempo (só um vale) e o gestor marcando o mesmo item Urgente duas vezes ao mesmo tempo (fica um só aberto). Em `enviar`, tirar o `BEGIN IMMEDIATE` faz o primeiro teste falhar (conferido: 25 de 25 rodadas). Em `gravar`, o `BEGIN IMMEDIATE` é defesa: a primeira operação já é uma escrita, que trava o banco antes da leitura do pedido aberto, então o segundo teste só falha se alguém puser uma leitura antes da escrita sem a transação.

## Consequences
Positivo: o gestor não ganha passo novo; o envio parcial e o histórico saem de graça; o estoque e o pedido nunca divergem, porque uma conta só os liga. Negativo: a regra do único aberto depende de toda escrita passar por `pedidos.py`, sem rede no banco; um SQL solto contra `abrigo_itens` ou `pedidos` a quebraria. Itens que já estavam Urgente/Precisa antes desta mudança, e os que vêm da semente, só ganham pedido na primeira mudança feita pelo gestor (Q10: criá-los de uma vez seria escrita em massa); a semente com pedidos em cada estado vem com as telas (Q11). Um pedido escalado que fecha (o "precisa de" acabou) e depois reabre volta como `aberto`, sem a escalação: aceito por João em 15 de dezembro de 2026. Futuro: cancelar envio (issue #22), centros de distribuição como fonte, a tela da Área com os escalados (fatia 3).

## Sources
- `docs-cliente/HANDOFF abrigos fatia2a.md`, item 5 (fora do Git), e as decisões de João de 2026-12-14 (Q1 a Q9) e 2026-12-15 (Q10 a Q14), repetidas aqui.
- [SQLite: BEGIN IMMEDIATE](https://www.sqlite.org/lang_transaction.html) · tier A · a trava de escrita vem antes da primeira leitura.
