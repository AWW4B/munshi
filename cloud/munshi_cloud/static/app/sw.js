// Keeps the app shell available on a weak connection: network first, cached copy when offline.
// API responses (shop data) are never cached on the device.
const CACHE = "munshi-shell-v4";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) =>
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()))
);
self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  const shell = url.origin === location.origin && (url.pathname.startsWith("/app/") || url.pathname.startsWith("/common/"));
  if (event.request.method !== "GET" || !shell) return;
  event.respondWith(
    fetch(event.request, { cache: "no-cache" })   // always revalidate, so an updated screen is never replaced by a stale copy
      .then((response) => {
        if (response.ok) { const copy = response.clone(); caches.open(CACHE).then((c) => c.put(event.request, copy)); }
        return response;
      })
      .catch(() => caches.match(event.request))
  );
});
