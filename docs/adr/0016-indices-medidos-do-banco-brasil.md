# ADR 0016: índices medidos do banco do Brasil

Status: aceita · 2026-12-16

## Context
O `brasil.db` só tinha dois índices além das chaves. Com poucos dados isso não aparece; com milhares de abrigos e pedidos, consultas feitas a cada gravação leem a tabela inteira. João pediu os índices em 16 de dezembro de 2026, só aditivos e com a medição antes e depois.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Só os índices com ganho claro na medição | cada um paga o próprio custo, e a lista é curta | outras consultas continuam lendo a tabela inteira | atende (escolhida) |
| Um índice por coluna de busca | cobre tudo | espaço, gravação mais cara, e alguns pioram outras consultas, como `abrigos (sensivel)` | pior |

## Decision
Sete índices, com `CREATE INDEX IF NOT EXISTS` no esquema. Medidos numa base fictícia de 5 mil abrigos, 100 mil pessoas e 100 mil pedidos (SQLite 3.45.1, mediana de 30 execuções):

| Índice | Consulta | Antes → depois (ms) |
|---|---|---|
| `pedidos_abrigo_item` | pedido aberto e a caminho de um item, a cada gravação de estoque | 5,0 → 0,02 |
| `pedidos_estado_recebido` | pedidos do relatório, 7 dias | 17,9 → 6,6 |
| `pedidos_fonte` | "O que saiu" | 5,8 → 0,1 |
| `abrigo_aprovacoes_log_regional_abrigo` | endereço alterado de abrigo sensível, na tela do admin | 499 → 5,1 |
| `abrigos_gestor` | busca de pessoas nos abrigos do gestor | 9,6 → 0,1 |
| `buscas_abrigados_log_user` | limite de buscas por hora, com a escrita reservada | 1,6 → 0,02 |
| `classifications_log_crisis` | histórico de uma crise na ingestão | 2,2 → 0,01 |

- **Na semente não há diferença:** toda consulta leva menos de 0,06 ms com ou sem índice, porque são 4 abrigos.
- **Gravar** fica mais rápido no conjunto, porque gravar começa procurando o pedido aberto: marcar um item no estoque, sem contar o commit, vai de 4,7 para 0,15 ms. Um `INSERT` isolado em `pedidos` vai de 0,08 para 0,11 ms.
- **`pedidos_abrigo_item` e `pedidos_estado_recebido` andam juntos.** Só com o primeiro, o relatório fica mais lento.
- **Recusados, com a medida:** `pedidos (estado)` sozinho, que piora "O que saiu"; `abrigo_aprovacoes (abrigo_id)`, 0,05 → 0,02 ms; `abrigos (sensivel)`, que piora a busca entre abrigos de 9,5 para 40 ms; `abrigados (nome_busca)`, que faria uma segunda cópia dos nomes para ganhar 4 ms.

## Consequences
Positivo: nenhuma linha nem resposta muda. Negativo: cerca de 11 MB a mais em 65 MB, e até 1,5 s na primeira abertura de um banco grande. Reverter o código deixa os índices no banco, sem efeito nas respostas. Um índice não resolve: a lista de pedidos do Regional lê todos os pedidos ativos e filtra em Python, e a visão faz uma consulta por abrigo (`backlog/indices-db.md`).

## Sources
- [SQLite: CREATE INDEX](https://www.sqlite.org/lang_createindex.html) · tier A
- Ordem de João de 2026-12-16 (fora do Git).
