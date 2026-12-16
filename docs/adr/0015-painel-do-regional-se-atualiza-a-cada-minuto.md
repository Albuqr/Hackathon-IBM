# ADR 0015: o painel do Regional se atualiza a cada minuto

Status: aceita · 2026-12-16

## Context
O cliente pediu o painel "em tempo real": o servidor avisa a tela quando algo muda. Hoje o Regional só vê o que outro fez quando recarrega a página. Todo pedido do navegador passa pelo encaminhador do Flask, com identidade assinada (ADR 0004), então um aviso do servidor teria de atravessar o Flask e a API com a mesma conferência de identidade e de visão. Em 16 de dezembro de 2026 João trocou isso, por enquanto, por uma recarga de minuto em minuto.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Recarregar a cada 60 s com a aba visível | usa as rotas que já existem, com as conferências que já existem; nada novo no servidor | atraso de até um minuto; pede dados mesmo sem novidade | atende (escolhida) |
| Aviso do servidor (server-sent events) | a tela muda na hora | conexão aberta por pessoa no Flask e na API, reconexão, e a visão conferida a cada aviso | depois do teste com o cliente |

## Decision
- A hora de recarregar mora em `frontend/brasil/static/atualizacao.js`, sem DOM nem timer, e é testada com um relógio falso. A tela (`regional.js`) diz se está visível ou ocupada e faz a recarga pelas ações `pedidos_regional` e `painel_regional`.
- **Quando:** a cada 60 s com a aba visível; ao voltar para a aba, na hora, se já passou o minuto; e no botão "Atualizar".
- **Quando não:** com um formulário ou uma confirmação aberta, nem pelo botão, que pede para terminar ou cancelar antes e não adia a próxima recarga. Uma ação que já recarrega o painel, como mandar, conta como atualização. Uma resposta que chega depois de a pessoa abrir um formulário ou fazer uma ação é descartada, porque apagaria o que ela digitou ou mostraria dado velho.
- **Sem novidade, nada é redesenhado.** Com novidade, o cartão à vista fica na mesma altura e o foco volta ao mesmo botão, ou ao cartão, se o botão não existe mais. Quem continua fica no lugar; abrigo ou centro novo entra no fim da lista.
- **Falhou:** os dados ficam na tela, e o texto diz há quanto tempo são e que não deu para atualizar, numa linha que acompanha a rolagem. Com 401 ou 403, para e pede para entrar de novo.
- O texto dos minutos não é anunciado pelo leitor de tela; a falha é.

## Consequences
Positivo: nenhuma rota, conexão ou dependência nova. Negativo: até um minuto de atraso, e duas chamadas por minuto para cada painel aberto. Reverter volta à recarga manual, sem efeito em dados. Futuro: o aviso do servidor está em `backlog/regional-tempo-real.md`.

## Sources
- `docs-cliente/HANDOFF_regional_completo.md`, item 5, e `docs-cliente/decisoes-abrigos.md` (fora do Git); ordem de João de 2026-12-16.
