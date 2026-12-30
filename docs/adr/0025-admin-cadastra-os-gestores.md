# 0025 — O admin cadastra os gestores, e o cadastro aberto fecha
status: accepted · date: 2026-12-30

## Context
As ADRs 0005 e 0010 deixavam qualquer pessoa criar uma conta de Gestor de Abrigo ou de Gestor Regional. João decidiu em 30 de dezembro de 2026 que, por enquanto, só o admin ou o Gestor de Área cadastra. O Gestor de Área ainda não existe.

## Decision
- **Saem** `POST /brasil/cadastro`, `POST /brasil/cadastro/regional` e as duas páginas. Os endereços respondem 404.
- **Entram** `POST /brasil/admin/gestores-abrigo` e `POST /brasil/admin/regionais`, e a tela `/brasil/admin/contas` ("Cadastrar gestor").
- Quem pode é `QUEM_CONFIRMA_REGIONAL`, hoje `("admin",)`. Quando o Gestor de Área existir, a troca é nessa constante, na API e no frontend.
- O papel é fixado pela rota, nunca vem do corpo.
- O Regional cadastrado aqui nasce confirmado, com quem o criou em `confirmado_por`. A fila de confirmação continua para quem já estava pendente.
- **A senha é gerada pelo servidor** (16 letras e números), aparece uma vez para o admin e não vai para o log nem para o banco, que guarda só o hash.
- Voluntário e ONG continuam como estão.

## Consequences
Positivo: ninguém de fora cria conta de gestor nem descobre quais e-mails já têm conta (item 16 do BACKLOG). Negativo: quem recebe um convite de gestão de uma ONG e não tem conta depende do admin. Ainda não há tela para a pessoa trocar a senha, então o admin que a criou a conhece. O hash continua sem sal (item 17 do BACKLOG).

## Sources
- Decisão de João de 30 de dezembro de 2026; ADRs 0005 e 0010 do próprio repositório.
