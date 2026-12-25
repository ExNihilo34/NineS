// NineS {{VERSION}}: keeps the page itself on the phone, so it opens without a signal.
// With a signal the page always comes from NineS, so a new version is there the next time the app is opened.
// Only the empty page and its icons are kept: never an answer of NineS, never the private link in the address.
const KEPT = "nines-{{VERSION}}";
const FILES = ["/app", "/app/icon-180.png", "/app/icon-512.png"];
const PATIENCE = 5000;

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(KEPT).then((c) => c.addAll(FILES)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((all) => Promise.all(all.filter((k) => k.startsWith("nines-") && k !== KEPT).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

async function fresh(path, request) {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), PATIENCE);
  try {
    const answer = await fetch(request, { signal: stop.signal, cache: "no-store" });
    if (!answer.ok) throw new Error("status " + answer.status);
    const copy = answer.clone();
    caches.open(KEPT).then((c) => c.put(path, copy)).catch(() => {});
    return answer;
  } catch (err) {
    const kept = await caches.match(path);
    if (kept) return kept;
    throw err;
  } finally { clearTimeout(timer); }
}
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method === "GET" && url.origin === self.location.origin && FILES.includes(url.pathname))
    e.respondWith(fresh(url.pathname, url.pathname));
});
