// Service worker: app shell offline. A API nunca é cacheada (dados sempre frescos).
const CACHE = "balanco-v11";
const SHELL = ["/", "/settings.html", "/credit_card.html", "/stats.html", "/app.js?v=11", "/manifest.json", "/icon.svg", "/icon-192.png", "/icon-512.png"];

self.addEventListener("install", (e) => {
  self.skipWaiting();
  e.waitUntil(
    caches.open(CACHE).then((c) =>
      Promise.all(SHELL.map((url) => fetch(url, { cache: "reload" }).then((r) => c.put(url, r))))
    )
  );
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.pathname.startsWith("/api/")) return;

  // rede primeiro ignorando cache HTTP antigo do navegador, fallback para cache offline
  e.respondWith(
    fetch(req, { cache: "no-store" })
      .then((res) => {
        if (res.ok || res.type === "opaque") {
          const copia = res.clone();
          caches.open(CACHE).then((c) => c.put(req, copia));
        }
        return res;
      })
      .catch(() => caches.match(req, { ignoreSearch: true }))
  );
});
