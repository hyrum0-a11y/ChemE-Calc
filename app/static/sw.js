// App-shell cache. Bump VERSION whenever static files change.
const VERSION = "cheme-calc-v23";
const SHELL = ["/", "/index.html", "/styles.css", "/app.js", "/manifest.webmanifest",
  "/icons/icon-192.png", "/icons/icon-512.png"];

// Always ask the server (a cheap 304 when unchanged). The browser's HTTP cache may otherwise
// hand back an old app.js for hours, by its own guess at freshness.
const fresh = (url) => fetch(url, { cache: "no-cache", credentials: "same-origin" });

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => Promise.all(SHELL.map((u) =>
    fresh(u).then((res) => res.ok && c.put(u, res))))));
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil((async () => {
    const old = (await caches.keys()).filter((k) => k !== VERSION);
    await Promise.all(old.map((k) => caches.delete(k)));
    await self.clients.claim();
    // Pages from before v22 can't reload themselves on an update: reload them once.
    const legacy = old.some((k) => /^cheme-calc-v(\d+)$/.test(k) && Number(k.split("-v")[1]) < 22);
    if (legacy) for (const c of await self.clients.matchAll({ type: "window" })) c.navigate(c.url).catch(() => {});
  })());
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  // Account data and saved calculations are never cached (they're per user).
  if (url.pathname.startsWith("/api/") && url.pathname !== "/api/calculators") return;
  // Network first, revalidating with the server; fall back to the cached shell offline.
  e.respondWith(
    fresh(url.href)
      .then((res) => {
        if (res.ok) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(e.request, copy)); }
        return res;
      })
      .catch(() => caches.match(e.request).then((r) => r || caches.match("/")))
  );
});
