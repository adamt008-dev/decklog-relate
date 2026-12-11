// App-shell cache only. Private data (/api/*) is never stored by the service
// worker; per-user saved briefs and queued captures live in IndexedDB, scoped
// to the signed-in technician.
const SHELL = "decklog-shell-switchboard-v2";
const ASSETS = ["/", "/static/app.js", "/static/outbox.js", "/static/styles.css",
  "/static/manifest.webmanifest", "/static/icon.svg", "/static/switchboard.svg",
  "/static/archivo-narrow.woff2", "/static/atkinson-next.woff2"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => Promise.all(ASSETS.map((a) => fetch(a, { cache: "no-cache" }).then((r) => { if (!r.ok) throw new Error(a); return c.put(a, r); })))).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== SHELL).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  const key = url.pathname === "/" || url.pathname === "/index.html" ? "/" : url.pathname;
  // Network first so a running server always serves the latest shell; cache when offline.
  // "no-cache" revalidates, so an updated app.js is never paired with a stale outbox.js from the HTTP cache.
  // (Navigations keep their own request: the server already marks index.html no-cache.)
  e.respondWith((e.request.mode === "navigate" ? fetch(e.request) : fetch(e.request, { cache: "no-cache" })).then((res) => {
    if (res.ok && ASSETS.includes(key)) { const copy = res.clone(); caches.open(SHELL).then((c) => c.put(key, copy)); }
    return res;
  }).catch(() => caches.match(key)));
});
