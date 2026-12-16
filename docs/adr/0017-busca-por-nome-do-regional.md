# ADR 0017: busca de pessoas por nome pelo Gestor Regional (emenda à 0008)

Status: aceita · 2026-12-16

## Context
A ADR 0008 deixou a busca de nomes só com o gestor de abrigo. O Regional confirmado precisa achar uma pessoa nos abrigos que vê, sem receber lista de nomes no painel (ADR 0011: "o Regional nunca vê nomes").

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Busca por palavras inteiras, em qualquer ordem, nos abrigos da visão, com limite e registro | achar "Joana Reis" em "Joana Fictícia Reis"; pouca exposição | exige duas palavras | atende (escolhida) |
| Termo inteiro em sequência com `LIKE '%termo%'` (como o gestor) | simples | não acha "reis joana"; casa pedaço de palavra | pior |

## Decision
`POST /brasil/regional/busca` (nome no corpo, nunca na URL), só Regional confirmado (403 aos outros papéis).
- Cada palavra que conta (2+ letras, fora de, da, do, dos, das, e) é palavra inteira do nome, em qualquer ordem; pelo menos duas palavras diferentes, até seis usadas; senão 422.
- Escopo: os abrigos da visão do painel (`cobertura.abrigos_visiveis_ids`), recalculada a cada busca; sensível só com aprovação; centros nunca; quem saiu não aparece. Fora da visão responde igual a "ninguém".
- Até 10 resultados e 30 buscas por hora por usuário (429), contadas em `buscas_abrigados_log`; cada busca válida grava a linha e os abrigos que apareceram em `buscas_abrigados_resultados`, na mesma transação `BEGIN IMMEDIATE`.
- Resposta com campos fechados: nome, abrigo (nome, município, UF), sensível e, nesse caso, o aviso "Abrigo de proteção: não informe o local a quem procura." Nunca mãe, CPF, endereço nem total.
- Q37: cobertura sem aprovação continua como no protótipo; bloqueio de deploy no BACKLOG (item 18).

## Consequences
A busca do gestor de abrigo não muda (falha dela no BACKLOG, item 21). O registro de buscas passa a guardar nomes buscados por Regionais (BACKLOG, item 19).
