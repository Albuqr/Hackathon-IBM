# 0023 — Status por grupo para a ONG
status: accepted (as bolinhas viraram ícones na 0024) · date: 2026-12-30

## Context
A ONG não via nada do estoque dos abrigos dela (ADR 0018, Q43), então não sabia para qual pedir. Com dias de cobertura ou quantidade sugerida ela deduziria o estoque e, na água, quantas pessoas têm problema de saúde.

## Decision
Esta ADR acrescenta à 0018. `GET /ong/abrigos` passa a trazer, para cada um dos quatro grupos, **só o status do pior item** (Urgente, Precisa, OK, Sobrando ou nenhum). Não vão o nome do item, dias, porcentagem, sugestão, consumo nem estoque. Na tela são quatro bolinhas, sempre com o nome do status ao lado. Um teste percorre toda rota de leitura `/ong/...` e falha se aparecer um desses dados; rota nova entra nele sozinha.

## Consequences
Positivo: a ONG vê onde falta sem pedir a ninguém. Negativo: ela não sabe qual item do grupo falta, e precisa falar com o gestor. O item que espera aprovação (ADR 0022) conta no status, mas o nome dele não aparece.

## Sources
- ADRs 0018, 0019 e 0022 do próprio repositório; decisão 23 do handoff e desenho aprovados por João em 28 de dezembro de 2026.
