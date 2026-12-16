# 0013 — Centro de distribuição como linha de `abrigos`
status: accepted · date: 2026-12-16

## Context
Fecha o escopo da fatia 2a. O centro de distribuição é um lugar com estoque, status e sobra, sem pessoas, criado e gerido pelo Regional e pelo admin. No "Mandar" ele é uma origem, com as regras da ADR 0012; cobertura e visão seguem as dos abrigos (ADR 0011). Falta também a quem gere a origem ver o que saiu. João aprovou o desenho em 16 de dezembro de 2026, com as respostas Q21 a Q32; os documentos do cliente ficam fora do Git, então as decisões estão repetidas aqui.

Dois fatos do código pesam na escolha. `abrigo_itens`, `pedidos` (destino e origem) e `abrigo_regional` apontam para `abrigos`. E o `brasil.db` só recebe tabela ou vista nova: `db.conectar` só roda `CREATE ... IF NOT EXISTS`, sem passo de `ALTER`, então uma coluna nova numa tabela que já existe não chega aos bancos existentes.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Linha em `abrigos` e uma tabela nova, `centros`, que a marca (Q21 a) | um id só: estoque, pedidos, visão e "assumir" funcionam sem regra nova; o centro também pode ser destino; aditiva; o merge só ganha uma tabela na lista | `abrigos` exige capacidade e tipo, que não fazem sentido no centro; toda leitura de `abrigos` precisa decidir se quer centros; revertido o código, o centro aparece como abrigo | atende (escolhida) |
| Tabelas próprias, `centros` e `centro_itens` (Q21 b) | modelo mais limpo | pede `pedidos.fonte_centro_id`, coluna nova em tabela existente; o centro não pode ser destino, porque `pedidos.abrigo_id` é obrigatório; as regras de estoque e de "assumir" passam a valer para duas tabelas | pior |
| Coluna `abrigos.centro` | uma tabela a menos | muda tabela existente, e a coluna não chega aos bancos que já existem | pior |

## Decision
- **Tabela** `centros (abrigo_id, origem)`: a linha diz que aquele `abrigos.id` é um centro. Quem criou e quando já estão em `abrigos` (`gestor_id`, `criado_em`). As duas linhas são gravadas na mesma transação. `centros` entra no merge logo depois de `abrigos`.
- **O filtro é o padrão, em duas vistas do esquema (Q32):** `vista_abrigos` só tem os abrigos; `vista_lugares` tem abrigos e centros, com a coluna `centro`. Toda leitura passa por uma delas, inclusive a da semente de teste. A exceção é o merge, que copia a tabela inteira para o outro banco, e o teste que guarda o filtro não a vê, porque ali o nome da tabela é montado na hora. Gravar continua na tabela. As funções com "abrigo" no nome excluem centros; só as com "lugar" no nome os incluem, e devolvem capacidade e tipo vazios no centro. Quem esquecer do centro o exclui. `abrigo_do_gestor` recusa centro. Dois testes guardam a regra: um percorre as rotas e confere que o centro nunca aparece em pessoas, busca, abrigos de proteção nem verificação; o outro lê o código e falha se um módulo lê a tabela `abrigos` direto, ou se passa a ler os centros sem estar na lista dos conferidos. O merge só copia tabelas, e o banco unido ganha as vistas quando a API o abre. Alternativas recusadas: o filtro como texto em Python, colado em cada consulta, que o Bandit e o Semgrep acusam como SQL montado; e marcar essas linhas com `# nosec`, porque a regra é não silenciar analisador.
- **Mudar uma vista depois:** `CREATE VIEW IF NOT EXISTS` não atualiza a vista de um banco que já a tem. É preciso um `DROP VIEW` antes do `CREATE`, na mesma publicação do código que usa a forma nova e com autorização. Coluna nova em `abrigos` aparece sozinha em `vista_abrigos`; em `vista_lugares` entra só de propósito.
- **Nunca sensível, nunca somado:** o centro é gravado com `sensivel = 0`, e o pedido não muda isso. Capacidade (gravada como 1 só porque a coluna exige) e pessoas de centro não entram em soma nenhuma; isso vale para os relatórios do Regional e para os totais da Área.
- **Quem cria e onde (Q24):** o Regional, só em município que cobre; o admin, em qualquer um. Na edição, o município só é conferido quando muda, para o centro visto como "mais próximo" continuar editável. Alternativa recusada: o Regional criar em qualquer lugar.
- **Mudar de município (Q28):** o Regional só muda o centro para um município que ele cobre, e, se outro Regional também vê o centro, precisa assumi-lo antes (409). Depois da mudança o centro fica assumido por quem mudou. O admin muda para qualquer um. Alternativa recusada: deixar livre, porque quem vê gere. Um Regional levaria embora o centro que o outro também usa, sem aviso, e uma atribuição antiga de outro Regional poderia voltar a valer no município novo e tirar o centro de quem acabou de editar.
- **Quem gere (Q23):** todo Regional que vê o centro, até um assumir, e o admin. Alternativa recusada: só quem criou.
- **O centro criado por um Regional nasce assumido por ele (Q25):** vale a regra do dono da ADR 0011, e se ele deixar de cobrir o município o centro volta para quem cobre. O criado pelo admin segue a regra normal. Alternativa recusada: nascer sem dono. A cobertura não pede aprovação, então qualquer Regional confirmado poderia incluir o município, mexer no estoque e assumir o centro, e quem criou sozinho não conseguiria assumir antes (409). O preço é que os outros Regionais do município não o usam como origem.
- **O centro também pede (Q22):** Urgente ou Precisa com quantidade abre pedido, e ele recebe envios. Alternativa recusada: só mandar.
- **Centro inativo (Q30):** não manda (some de "De onde vem", e a API responde 409) e não abre pedido. Ao desativar, os pedidos abertos e escalados dele fecham; o que já está a caminho chega normalmente. Ao reativar, o que continua Urgente ou Precisa volta a ser pedido, pela conta única da ADR 0012. O abrigo inativo não muda. Alternativa recusada: o selo ser só informação, como no abrigo, o que deixaria o interruptor "Ativo" sem efeito.
- **Desativar um centro compartilhado (Q31):** se outro Regional também vê o centro, é preciso assumi-lo antes de desativar (409), como na mudança de município, porque desativar fecha pedidos que o outro acompanha. Reativar continua livre para quem vê, e o admin desativa qualquer um. Alternativa recusada: deixar livre, porque quem vê gere (Q23).
- **Chegada no centro:** o que chega entra como Sobrando, somando ao que já sobra, porque o centro existe para redistribuir. No abrigo, a regra da ADR 0012 não muda.
  | Item no centro | Chegam X |
  |---|---|
  | fora da lista, ou OK sem quantidade | Sobrando X |
  | OK N ou Sobrando N | Sobrando N + X (Q26) |
  | Sobrando sem quantidade | continua sem quantidade |
  | Urgente ou Precisa N | cobre a falta primeiro: cai para N − X; em 0, OK sem quantidade; o excedente vira Sobrando |
  | Precisa sem quantidade | não muda |
  Q26, alternativa recusada: OK N continuar OK com a soma, o que obrigaria a marcar Sobrando à mão para redistribuir. Cada item tem um status só, então não há como manter N em OK e X em Sobrando.
- **Envio:** fonte `{"tipo": "centro", "centro_id"}`, com a mesma exigência de sobra do abrigo. Tipo e id que não combinam dão 404. O nome do centro é gravado no envio e aparece a quem recebe como "Centro de distribuição: [nome]".
- **O que saiu (Q18):** `GET /brasil/abrigos/{id}/saidas` mostra a quem gere a origem, abrigo ou centro, o item, a quantidade, a data e o destino, sempre como "Outro abrigo da região", pela regra do Q14 da ADR 0012. Só os 50 envios mais recentes, a caminho ou recebidos.
- **Acesso:** as rotas de estoque, pedidos e recebimento passam por uma porta só, `cobertura.lugar_do_gestor`: o gestor no próprio abrigo, o Regional confirmado num centro que ele vê, o admin em qualquer centro. O resto é o mesmo 404; o id de um abrigo comum também, para Regional e admin. O catálogo de itens, que é um só para todos, abre para Regional confirmado e admin. O Regional pendente continua com 403. **Muda o que já foi entregue:** nas rotas de um abrigo, admin e Regional recebiam 403 e passam a receber 404 (Q27).

## Consequences
Positivo: nenhuma tabela existente muda, e o envio, a chegada e o "assumir" têm uma regra só. Negativo: `abrigos` guarda duas coisas, e a separação depende das duas vistas e dos dois testes. **Reverter o código** depois de haver centros faz cada um aparecer no painel do Regional como abrigo comum, com capacidade 1 e "não verificado", até o código voltar; nenhum dado se perde, mas ninguém deve verificá-los nesse intervalo. As duas vistas ficam no banco, sem efeito no código antigo; renomear ou remover coluna de `abrigos` ou `centros` é conferido contra elas, e apagar uma dessas tabelas pede apagar as vistas antes. Futuro: índice em `pedidos` para "O que saiu" (branch `indices-db`); cancelar envio a partir de um centro.

## Sources
- `docs-cliente/HANDOFF_regional_completo.md`, item 1, e `docs-cliente/decisoes-abrigos.md` (fora do Git), e as respostas de João de 2026-12-16 (Q21 a Q32), repetidas aqui.
- [SQLite: ALTER TABLE](https://www.sqlite.org/lang_altertable.html) · tier A
- [SQLite: CREATE VIEW](https://www.sqlite.org/lang_createview.html) · tier A
