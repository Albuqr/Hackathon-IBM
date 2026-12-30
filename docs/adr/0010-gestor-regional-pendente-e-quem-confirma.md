# 0010 — Gestor Regional: cadastro pendente e quem confirma num lugar só
status: accepted (o cadastro aberto foi fechado na 0025) · date: 2026-12-09

## Context
A fatia 2a traz o Gestor Regional: pessoal da Defesa Civil que cobre um conjunto de municípios, verifica abrigos e move insumos entre eles. O cliente decidiu que todo mundo se cadastra sozinho e que cada nível é confirmado pelo nível de cima. Pela regra final, a Área confirma os Regionais. A decisão de 9 de dezembro de 2026 adianta a confirmação: ela é construída agora, com o admin da plataforma confirmando. Na fatia 3, a mesma ação passa para o Gestor de Área sem outra mudança. Até ser confirmado, o Regional não vê nada além do próprio status. A ADR 0005 reservou `gestor_regional` como valor de `users.role`. Os documentos do cliente ficam fora do Git (`docs-cliente/` está no `.gitignore`), então as decisões estão repetidas aqui.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Tabela nova `regionais` (`user_id` PK, `orgao`, `status` pendente/confirmado, quem e quando confirmou) | aditiva; guarda o órgão e quem confirmou; nenhuma tabela existente muda | uma tabela a mais no merge (`ORDEM`, `REFERENCIAS`) | atende |
| Reusar `users.approved` | sem tabela nova | coluna do Crisis que nasce `1` e quer dizer outra coisa lá; não guarda órgão nem quem confirmou; o merge misturaria os sentidos | pior |
| Papel `gestor_regional_pendente` que vira `gestor_regional` | só `users.role` | dois papéis para uma pessoa; cada checagem de papel precisaria lembrar dos dois | pior |

## Decision
- O cadastro é `POST /brasil/cadastro/regional` (nome, e-mail, senha, telefone opcional e órgão). O papel é fixado pela rota, nunca vem do corpo, como em `/cadastro` (ADR 0005). A conta nasce com `regionais.status = 'pendente'`.
- Quem confirma está num lugar só: `acesso.QUEM_CONFIRMA_REGIONAL = ("admin",)`. As rotas `GET /brasil/admin/regionais` (fila de pendentes) e `POST /brasil/admin/regionais/{uid}/confirmar` usam essa constante. No frontend, as duas linhas da `POLITICA` usam `encaminhador.QUEM_CONFIRMA_REGIONAL`, e um teste confere que as duas constantes são iguais. Na fatia 3, troca-se `("admin",)` por `("gestor_area",)` nos dois lugares e nada mais muda.
- Confirmar alguém que não é Regional, ou um id que não existe, dá 404. Confirmar de novo não muda nada.
- `GET /brasil/regional/eu` devolve só `{status, orgao}`, e é a única rota de Regional que um pendente alcança. As rotas das próximas branches exigem `status = 'confirmado'`.
- A tela `/brasil/regional` mostra "Cadastro em análise" ao pendente, sem mapa nem abrigos. O Regional confirmado abre o mapa de crises só para ler: as únicas ações dele nesta branch são `crises` e `meu_status_regional`, as duas GET. A ADR 0011 acrescenta as ações da cobertura. O pendente não: a API recusa `GET /brasil/crises` com 403 quando a identidade é de um Regional não confirmado (`Acesso.sem_regional_pendente`; sem identidade a rota segue como antes), `/brasil/mapa` o devolve para a própria tela e o link "Mapa" não aparece no menu dele. As previsões ficam fechadas para o Regional nos dois casos (`PAPEIS_DAS_PREVISOES`). A confirmação é uma etapa da rotina do admin, que só aparece quando há alguém esperando.
- Ainda não existe recusar um Regional. Quem não for confirmado fica pendente.
- Perfis de teste: `regional` e `regional2` (confirmados) e `regional_pendente`. A semente devolve cada um ao status inicial.
- `regionais` entra em `ORDEM` e `REFERENCIAS` do merge (ADR 0002). Não tem id próprio: a chave `user_id` e `confirmado_por` são remapeadas como usuários. Se o banco do Crisis já tiver a linha daquele usuário (só num merge repetido com `--forcar`), a do Crisis fica e a do Brasil é ignorada (`INSERT OR IGNORE`). Por isso nenhuma rota confia só na linha: a confirmação exige papel `gestor_regional` e `status = 'confirmado'` juntos.

## Consequences
Positivo: a passagem para a Área na fatia 3 é a troca de uma constante em cada processo, e um teste impede que os dois lados divirjam. O cadastro do Regional fica com o órgão e com quem o confirmou. Negativo: um cadastro indevido fica pendente para sempre até existir a recusa. A regra mora em dois processos (API e frontend) porque eles não compartilham código; o teste cobre isso. Futuro: recusa de Regional, e a Área confirmando Regionais da sua região (fatia 3).
