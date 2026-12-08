# 0009 — Busca liberada por abrigo verificado (substitui a liberação por gestor de 0006/0008)
status: accepted · date: 2026-12-08

## Context
As ADRs 0006 e 0008 liberavam a busca em todos os abrigos para o gestor com algum abrigo verificado (`gestor_verificado`), e a busca (`POST /brasil/abrigados/busca`) não sabia de qual abrigo partia. Assim, um gestor com um abrigo verificado buscava em todos a partir de qualquer abrigo dele, inclusive de um que ninguém conferiu. O cliente decidiu em 8 de dezembro de 2026 que a liberação é por abrigo, não por gestor: um abrigo não verificado vê só as próprias pessoas; depois de verificado, busca em todos.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Busca a partir de um abrigo (`/abrigos/{id}/busca`); a verificação desse abrigo decide o escopo | segue a regra do cliente; abrigo não conferido não vê ninguém de fora | o gestor busca de novo a partir do abrigo verificado | atende (decisão do cliente) |
| Manter a liberação por gestor | nada muda | abrigo não verificado busca em todos se outro do gestor for verificado | contraria a regra |
| Abrigo de origem no corpo (`{"abrigo_id", "nome"}`) na rota antiga | URL igual | foge do padrão das rotas por abrigo (`/abrigos/{id}/...`) e da checagem de dono | pior |

## Decision
- A busca é `POST /brasil/abrigos/{abrigo_id}/busca`, com `{"nome": ...}` no corpo (o nome continua fora da URL e do log de acesso). Abrigo inexistente ou de outro gestor responde 404 (`abrigo_do_gestor`), como as outras rotas do abrigo, sem consultar pessoas nem gravar registro. A rota `POST /brasil/abrigados/busca` foi removida; a ação `buscar_abrigados` da `POLITICA` aponta para a nova, e a tela manda `p: {abrigo_id}`.
- Abrigo de origem não verificado: só pessoas desse abrigo, com os dados completos. Não consulta outros abrigos, não conta no limite de 30 por hora e não grava em `buscas_abrigados_log`. `escopo` = `este_abrigo` (era `meus_abrigos`); a tela diz "Buscando só neste abrigo até ele ser verificado."
- Abrigo de origem verificado: `escopo` = `todos`. Os "próprios" são todos os abrigos do gestor, com dados completos, inclusive os não verificados. Os "outros" seguem todas as regras da ADR 0008 sem mudança: nome e sobrenome, até 10, 30 buscas por hora, sem abrigos sensíveis, sem quem saiu, só nome + contato, registro como antes.
- Sem mudança de esquema. O registro continua por usuário, sem o abrigo de origem. `gestor_verificado` saiu do código.

## Consequences
Positivo: um abrigo não conferido não enxerga gente de outros abrigos, mesmo que o gestor tenha outro abrigo verificado. Negativo: o gestor precisa buscar a partir do abrigo verificado para achar alguém fora; o registro não diz de qual abrigo partiu a busca, e o limite de 30 por hora segue por gestor. Futuro: se a auditoria precisar da origem, uma coluna nova (aditiva) em `buscas_abrigados_log`.
