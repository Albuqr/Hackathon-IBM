/* Service worker do Dash Brasil (PWA, ADR 0017). Servido por /brasil/sw.js (frontend/brasil/__init__.py), que troca
   os três marcadores abaixo: a versão (hash do que fica guardado, para o aparelho trocar de SW quando algo muda), a
   página "sem conexão" e os arquivos que ela usa.

   O que este SW faz, e só isto:
   - guarda a página "sem conexão" e o CSS dela na instalação;
   - em toda navegação vai à rede; só quando a rede falha mostra a página guardada (a navegação para um arquivo .csv
     que falha recebe 204, e a tela de onde ele foi pedido fica onde está);
   - os arquivos guardados vêm da rede e, sem rede, da cópia guardada.
   O que ele nunca faz: guardar uma tela (HTML) ou uma resposta do encaminhador (/brasil/acao/), porque telas e
   respostas trazem dados de abrigos e de pessoas abrigadas, que não podem ficar no aparelho (ADR 0006). */
const VERSAO = "__VERSAO__";
const OFFLINE = "__OFFLINE__";
const ARQUIVOS = /*__ARQUIVOS__*/[];
const CACHE = `brasil-${VERSAO}`;

self.addEventListener("install", (evento) => {
  evento.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll([OFFLINE, ...ARQUIVOS]))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (evento) => {
  evento.waitUntil((async () => {
    for (const nome of await caches.keys()) {
      if (nome.startsWith("brasil-") && nome !== CACHE) await caches.delete(nome);
    }
    if (self.registration.navigationPreload) await self.registration.navigationPreload.enable();
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (evento) => {
  const pedido = evento.request;
  if (pedido.method !== "GET") return;  // o encaminhador e os formulários seguem direto para a rede
  const url = new URL(pedido.url);
  if (url.origin !== self.location.origin) return;  // fontes e Leaflet de CDN: com o navegador
  if (pedido.mode === "navigate") {
    evento.respondWith((async () => {
      try {
        return (await evento.preloadResponse) || (await fetch(pedido));
      } catch {
        if (url.pathname.endsWith(".csv")) return new Response(null, { status: 204 });
        return (await caches.match(OFFLINE)) || Response.error();
      }
    })());
    return;
  }
  if (ARQUIVOS.includes(url.pathname)) {
    evento.respondWith(fetch(pedido).catch(async () => (await caches.match(url.pathname)) || Response.error()));
  }
});
