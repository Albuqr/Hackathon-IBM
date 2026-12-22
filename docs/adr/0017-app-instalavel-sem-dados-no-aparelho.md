# ADR 0017: o Dash Brasil vira app instalável sem guardar dados no aparelho

Status: aceita · 2026-12-22

## Context
O cliente quer um aplicativo, e a tarefa desta rodada é preparar o Dash Brasil para isso (2026-12-21). As telas já foram feitas para o celular (abas embaixo, tamanhos de toque), mas abrem no navegador, com a barra de endereço, e sem rede mostram a página de erro do navegador. Um app de loja seria outro código para manter. Um PWA (manifest e service worker) deixa instalar pelo próprio navegador, abrir em tela cheia com ícone e escolher o que fica no aparelho. O que não pode ficar: as telas e as respostas da API trazem dados de abrigos, inclusive sensíveis, e de pessoas abrigadas ([ADR 0006](0006-dados-de-abrigados-e-escopo-da-busca.md), [ADR 0011](0011-cobertura-do-regional-e-regional-mais-proximo.md)), e o celular de quem trabalha num abrigo pode ser compartilhado, perdido ou passar de mão.

## Options considered
| Option | Pros | Cons | Fit |
|---|---|---|---|
| Instalável, com um service worker que só guarda a página "sem conexão" e o CSS dela | instala e abre em tela cheia; sem rede mostra uma página do app; nenhum dado fica no aparelho | sem rede não se consulta nada | atende (escolhida) |
| Guardar as telas já vistas (cache de HTML) para ler sem rede | consulta sem rede | nomes, endereços de abrigos sensíveis e dados de pessoas ficariam no aparelho depois de sair da conta | contraria o ADR 0006 |
| Modo offline com fila (registrar chegadas sem rede e mandar depois) | útil em abrigo sem sinal | dados pessoais guardados no aparelho; conflito com o que outra pessoa fez nesse meio-tempo (ADR 0012); muito código novo | só com decisão própria, se o cliente pedir |
| Só o manifest, sem service worker | mais simples | sem rede continua a página de erro do navegador | pouco |

## Decision
- **Manifest** em `/brasil/manifest.webmanifest`: `id`, `start_url` e `scope` iguais a `/brasil/` (o início leva cada perfil à sua tela), `display: standalone`, nome "Crisis Monitor Brasil" e nome curto "Crisis Brasil", ícones 192 e 512 (`any`) e 512 `maskable` em `frontend/brasil/static/icones/`, feitos do logo da marca.
- **Service worker** em `/brasil/sw.js`, escopo `/brasil/`. A fonte é `frontend/brasil/static/sw.js`; a rota troca nela a versão, o endereço da página offline e a lista de arquivos.
  - Na instalação guarda só `/brasil/offline` e `brasil.css`.
  - Toda navegação vai à rede, com pré-carga de navegação; só se a rede falha ele devolve a página guardada.
  - O CSS guardado vem da rede e, sem rede, da cópia.
  - Nada mais passa por ele: POST (o encaminhador `/brasil/acao/` e os formulários), outra origem (Leaflet e fontes de CDN) e os outros arquivos seguem direto.
  - Nunca guarda uma tela nem uma resposta do encaminhador. `frontend/brasil/tests/test_pwa.py` falha se o SW ganhar `cache.put`, outro `caches.match` ou outra lista; mudar isso pede rever este ADR.
- **Versão:** o cache se chama `brasil-<hash>`, e o hash cobre o próprio SW, a página offline e o CSS. Quando um deles muda, o navegador instala o SW novo, que assume na hora (`skipWaiting` e `clients.claim`) e apaga os caches `brasil-*` antigos. Como o SW não serve telas guardadas, assumir na hora não mistura versões. `/brasil/sw.js` sai com `Cache-Control: no-cache` e ETag.
- **Página sem conexão** (`/brasil/offline`): igual para todos, sem nada da sessão, porque fica no aparelho. "Tentar de novo" recarrega o endereço pedido, e a volta da rede tenta sozinha.
- **Cabeça comum** (`frontend/brasil/templates/brasil/_cabeca.html`), incluída por `base.html` e pelas páginas soltas: o tema antes da pintura, a `theme-color` com a cor do topo em cada tema (`aplicarTema` em `cliente.js` a troca junto com o tema), `viewport-fit=cover` (o CSS já usa `env(safe-area-inset-*)`), o manifest, o ícone do iOS e o registro do SW.
- O service worker só existe em contexto seguro: HTTPS ou `localhost`. Pelo IP da rede local (`http://192.168.x.x`) o Dash abre como site comum, sem registrar o SW e sem erro.

## Consequences
Positivo: instala no Android, no iOS (Compartilhar → Adicionar à Tela de Início) e no desktop; abre em tela cheia, com ícone e a barra do sistema na cor do tema; sem rede mostra uma página do app em vez da do navegador; o SW não guarda dado de abrigo nem de pessoa.

Negativo: sem rede não se consulta nada. O navegador continua guardando o que já guardava por conta própria (cache HTTP, histórico), como antes do PWA. Em produção o Dash precisa de HTTPS para instalar.

Reverter: tirar o registro de `_cabeca.html` e servir em `/brasil/sw.js` um SW que apaga os caches `brasil-*` e se desregistra.

Futuro, cada item com decisão própria: botão "Instalar" na tela, notificações (push), atalhos por perfil e modo offline com fila. Ainda falta testar num iPhone a sessão do app instalado, que no iOS guarda cookies separados dos do Safari e pede para entrar de novo.

## Sources
- [MDN — Web application manifest](https://developer.mozilla.org/en-US/docs/Web/Manifest) · tier A · 2026-12-22
- [MDN — Service Worker API](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API) · tier A · 2026-12-22
- Pedido do cliente por um aplicativo, repassado na conversa de 2026-12-21; validação no Edge em 2026-12-22 (`Page.getInstallabilityErrors` sem erros, cache só com a página offline e o CSS depois de navegar logado).
