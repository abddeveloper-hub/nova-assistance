const CACHE_NAME = "nova-pwa-v10";
const STATIC_ASSETS = [
  "./manifest.json",
  "./icon.svg",
  "./icon-192.png",
  "./icon-512.png",
];

self.addEventListener("install", (event) => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS)).catch(() => {})
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = req.url;
  const accept = req.headers.get("accept") || "";
  if (
    req.method !== "GET" ||
    req.mode === "navigate" ||
    accept.includes("text/html") ||
    url.includes("/api/") ||
    url.includes("tunnel.json") ||
    url.includes("trycloudflare.com") ||
    url.includes("lhr.life") ||
    url.includes("serveo.net") ||
    url.includes("serveousercontent.com") ||
    url.includes("api.github.com") ||
    url.includes("raw.githubusercontent.com") ||
    url.includes("generativelanguage.googleapis.com")
  ) {
    return;
  }
  event.respondWith(
    fetch(req)
      .then((res) => {
        if (res && res.status === 200) {
          const clone = res.clone();
          caches.open(CACHE_NAME).then((c) => c.put(req, clone)).catch(() => {});
        }
        return res;
      })
      .catch(() => caches.match(req))
  );
});
