// Offline copy for the yard. Network first, so a fresh page and fresh lists always win when there is signal.
// With no signal, or none within 5 seconds, the last copy this phone loaded is used. Photos and fonts are not kept.
const CACHE = "scout-v1";
const SHELL = ["./", "styles.css", "app.js", "report.js", "manifest.webmanifest", "assets/emblem-128.webp", "assets/logo-480.webp",
  "assets/logo-960.webp", "assets/favicon.svg", "assets/apple-touch-icon.png"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).catch(() => {}).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

function saved(hit, mark) {
  if (!mark) return hit;
  const h = new Headers(hit.headers);
  h.set("x-scout-offline", "1");                      // lets the page say it is showing a saved copy
  return new Response(hit.body, { status: hit.status, statusText: hit.statusText, headers: h });
}

self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || u.pathname.endsWith(".ics")) return;
  const key = u.origin + u.pathname;                  // one copy per file, whatever the cache buster
  const isData = u.pathname.endsWith("/data/auctions.json");
  e.respondWith((async () => {
    const cache = await caches.open(CACHE), hit = await cache.match(key);
    const net = fetch(e.request).then(r => {
      if (r.ok) {
        const keep = cache.put(key, r.clone()).catch(() => {});
        try { e.waitUntil(keep); } catch (err) {}     // too late to extend the event after a timeout, the save still runs
      }
      return r;
    });
    if (!hit) return net;
    const slow = new Promise(res => setTimeout(res, 5000, null));
    try {
      const r = await Promise.race([net, slow]);
      if (r) return r;
    } catch (err) {}
    net.catch(() => {});
    return saved(hit, isData);
  })());
});
