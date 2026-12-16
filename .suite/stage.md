# Stage board

feature: <feature-slug>
idea: <one line>

| Stage | Owner | Status | Artifact |
|---|---|---|---|
| 0 Assess | | n/a | .suite/assess/assessment.md |
| 1 Define | | todo | .scratch/<feature>/decision-record.md or brief.md |
| 2 Requirements | | todo | .scratch/<feature>/spec.md |
| 3 Dev model | | todo | docs/adr/ |
| 4 Build | | todo | .scratch/<feature>/issues/ |
| 5 E2E / UX | | todo | .scratch/<feature>/e2e-report.md |
| 6 Review | | todo | .scratch/<feature>/review.md |
| 7 Docs & release | | todo | CHANGELOG.md |
| Media kit | | todo | .suite/media/ |

Status values: todo · doing · blocked · done · n/a (stage 0 is n/a for a new product)

## Last session
date: 2026-12-16 · agent: Claude Code (Opus 5.5, com agentes Sonnet) · what was done: Gestor Regional fechado em PRs —
#38 lote 2 (busca por nome do Regional, ADR 0017; ONG e seus abrigos, ADR 0018), #39 lote 3 (cenário final pela API,
WALKTHROUGH, e2e Playwright do lote 2), #40 link_code em banco antigo, #41 teste da caixa de confirmação, e este kit de agentes.

## Next action
Merge na ordem: #40, #41, kit de agentes, #38, #39 (o #39 aponta para a branch lote2 até o #38 entrar). Depois: revisão de
segurança (Bandit/Semgrep) do código do lote 2 e, só então, retomar a fatia 3 (Gestor de Área, docs-cliente/fatia3-pausada).

## Open questions for the human
- Bloqueios de deploy no BACKLOG: 16, 17, 18 (Q37), 24 e 25 (riscos da ONG), além de CSRF e prazo LGPD.
- ReliefWeb responde 403: o appname precisa de aprovação do lado deles.
