// Keeps the website's heavy parts (scripts, pictures, the short clip, the typeface) on the visitor's device, so a second visit is quick.
// It never touches the shop's data: anything under /api, /q, /cloud, /install or /app goes straight to the network.
const CACHE = "upos-site-v1";
const KEEP = 90; // files; the oldest go first, so old versions do not pile up
const STATIC = /^\/(assets|media)\//;
const NEVER = /^\/(api|q|cloud|install|app)\//;

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    for (const name of await caches.keys()) if (name !== CACHE) await caches.delete(name);
    await self.clients.claim();
  })());
});

async function trim(cache) {
  const keys = await cache.keys();
  for (const key of keys.slice(0, Math.max(0, keys.length - KEEP))) await cache.delete(key);
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  // a video is fetched in pieces by the browser, which keeps it by itself
  if (url.origin !== self.location.origin || NEVER.test(url.pathname) || /\.(mp4|webm)$/.test(url.pathname)) return;

  if (STATIC.test(url.pathname)) {
    // the file name carries its content, so a kept copy is always the right one
    event.respondWith((async () => {
      const cache = await caches.open(CACHE);
      const kept = await cache.match(request);
      if (kept) return kept;
      const fresh = await fetch(request);
      if (fresh.ok) { cache.put(request, fresh.clone()); trim(cache); }
      return fresh;
    })());
    return;
  }

  if (request.mode === "navigate") {
    // the page shell: the newest when there is a connection, the last one when there is not
    event.respondWith((async () => {
      const cache = await caches.open(CACHE);
      try {
        const fresh = await fetch(request);
        if (fresh.ok && (fresh.headers.get("content-type") || "").includes("text/html")) cache.put("/__shell", fresh.clone());
        return fresh;
      } catch {
        return (await cache.match("/__shell")) || Response.error();
      }
    })());
  }
});
