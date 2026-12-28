# ADR 0019: status do estoque calculado por cobertura

Status: aceita · 2026-12-28 · substitui o status marcado à mão da ADR 0007 e o "marcar é pedir" da ADR 0012

## Context
O gestor marcava Urgente, Precisa, OK ou Sobrando por conta própria, e `abrigo_itens.quantidade` guardava ou o que o abrigo tem ou o que falta, conforme o status. João decidiu em 28 de dezembro de 2026 que o status é calculado pelos dias de cobertura, e que o gestor só pode aumentar a urgência. Para isso, estoque e pedido precisam existir ao mesmo tempo.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Tabelas novas ao lado das atuais, conta num módulo puro e estimativa na leitura | nenhuma tabela muda; cada regra é um teste curto; nada roda em segundo plano | `abrigo_itens` fica parada no banco até ser apagada com autorização | atende (escolhida) |
| Colunas novas em `abrigo_itens` e `itens` | menos tabelas | o banco não tem passo de `ALTER`: a coluna não chegaria aos bancos que já existem | não atende |
| Tarefa diária que desconta o consumo | número pronto para ler | mais um processo para vigiar; se ele para, o estoque fica errado sem aviso | pior |

## Decision
- **Tabelas:** `itens_tipo`, `abrigo_estoque`, `estoque_contagens`, `abrigo_taxas` e `abrigo_margem`. `pedido_saidas`, `pedido_recebimentos` e a vista `vista_pedidos` entram junto no esquema, e a ADR 0020 decide o uso delas.
- **Três tipos de item:** consumido por dia, um por pessoa e só pedido. Item criado por gestor é só pedido até um Regional aprovar.
- **A conta** fica em `necessidade.py`, sem banco e sem relógio:
  - consumo por dia = (presentes × taxa + pessoas com saúde ou gestantes × extra) × (1 + margem);
  - por dia: Urgente abaixo de 1 dia, Precisa abaixo de 3, OK até 7, Sobrando acima;
  - por pessoa: Urgente abaixo de 80% das pessoas, Precisa abaixo de 100%, OK até 120%, Sobrando acima. A margem não entra.
- **Taxas de fábrica:** água 15 L por pessoa por dia, mais 5 L para saúde ou gestante, do padrão Sphere. Colchões e cobertores, um por pessoa. Alimentos, cesta básica e roupas ficam sem taxa até João dar o valor com a fonte. Combustível usa o consumo que o abrigo informar.
- **Sem conta possível** (sem taxa, nunca contado, ninguém registrado, só pedido), vale o status marcado à mão.
- **Estimativa contínua:** o estoque da última contagem menos o consumo de cada pessoa enquanto ela esteve no abrigo.
- **Sugestão de pedido:** o que falta para 7 dias, ou para uma unidade por pessoa, menos o que já está vindo, para cima, de 10 em 10 a partir de 100.
- **Contagem:** vale por 2 dias, fica para sempre no histórico, no nome de quem contou, e zera a estimativa.
- **Taxas do abrigo:** só água e combustíveis, mais a margem, de 10% a 100%: ela é sempre para mais (João, 28 de dezembro de 2026). Mudar uma delas fixa antes a estimativa dos itens afetados, para não mudar o que já foi consumido. Cada mudança é uma linha nova, com o valor anterior, o novo, quem e quando; a última linha é a que vale, e nenhuma é apagada.
- **Item pendente** só aparece para quem o criou e no lugar que já o usa. O estoque que ele já tinha fica guardado, fora da tela, até a aprovação (João, 28 de dezembro de 2026).
- **Cópia de `abrigo_itens`:** roda sozinha ao abrir o banco e nunca muda uma linha que já existe. OK e Sobrando com quantidade viram estoque; Urgente e Precisa com quantidade viram pedido e status à mão. Ferramentas com estoque não são copiadas, porque o item passou a ser só pedido. OK de um item com conta possível não vira status à mão, para não esconder depois uma sobra calculada.
- **Pedir:** `pedida` é tudo o que falta chegar, e `aberto = pedida − o que já vem`. Marcar Urgente não pede mais. O pedido só diminui sozinho: na chegada, sem passar de zero, e quando uma contagem ou uma marca deixa o item Sobrando. O que passa do pedido só sobe o estoque.
- **Dois status à mão.** O que veio da cópia, ou que o sistema pôs ao pedir, vale até a primeira contagem, chegada ou taxa que permita calcular. O que o gestor marcou no sistema novo vale até ele desfazer (P7), mesmo depois de contar ou de receber tudo. `status_manual_em` distingue os dois: só a marca do gestor tem data. Exceções: Sobrando que chega a zero deixa de ser Sobrando, e o centro atendido vira Sobrando (ADR 0013).
- **O que a origem cede:** o abrigo, só o que passa de 7 dias ou de 120% das pessoas; o item sem conta, só se o gestor marcou Sobrando; o centro, tudo o que tem.
- **ONG** só vê e pede item aprovado. O abrigo que marcou "Não usamos" fica de fora só para aquele item: nada é gravado nele, e o resultado do pedido diz "Não usa este item". O total dividido igual é repartido só entre os que usam. Mudar um pedido que já existe não muda o status, para ela não deduzir quanto o abrigo já pedia.
- **"Outro item"** vale na hora no lugar que criou. Nome parecido pede confirmação antes de criar, sem mostrar o item pendente de outro lugar. Se o nome já existe e espera aprovação, o lugar passa a usar o mesmo item. A busca de itens saiu.
- **Leitura única:** `cartoes.py` monta o item para o gestor, o Regional, o relatório e a ONG. A ONG só recebe o status. Quantas pessoas entram na conta, inclusive com saúde ou gestante, só vai para o gestor do abrigo: nem o Regional nem a ONG recebem (João, 28 de dezembro de 2026).

## Consequences
- O número na tela é arredondado para baixo: 0,97 dia aparece como "0,9 dia", nunca como "1 dia" num item Urgente.
- Registrar uma entrada ou saída com data passada muda a estimativa, porque a conta usa as datas de presença.
- Mudar uma taxa de fábrica no código não muda um banco que já a tem: a lista entra com `INSERT OR IGNORE`, para nunca desfazer uma decisão.
- Depois da troca não se volta à versão antiga: ela leria `abrigo_itens` como estava e poderia reabrir um pedido já recebido. Na publicação, a versão antiga para antes de a nova começar, com backup conferido.
- A vista também usa `IF NOT EXISTS`: mudá-la depois pede `DROP VIEW`, com autorização.
