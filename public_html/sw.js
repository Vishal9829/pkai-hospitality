const CACHE_NAME = "pkai-hosp-v1";
const PRECACHE_URLS = [
  "/checkin.html",
  "/css/app.css",
  "/js/common.js",
  "https://cdn.jsdelivr.net/npm/html5-qrcode@2.3.8/html5-qrcode.min.js",
  "https://cdn.jsdelivr.net/npm/jsqr@1.4.0/dist/jsQR.min.js",
  "https://cdn.jsdelivr.net/npm/zxing-wasm@1.3.4/dist/iife/reader/index.js",
  "https://cdn.jsdelivr.net/npm/tesseract.js@5/dist/tesseract.min.js",
  "https://cdn.jsdelivr.net/npm/browser-image-compression@2.0.2/dist/browser-image-compression.js",
  "https://tessdata.projectnaptha.com/4.0.0_fast/eng.traineddata.gz"
];

self.addEventListener("install", (event) => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      Promise.allSettled(PRECACHE_URLS.map((u) => cache.add(u)))
    )
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  const url = event.request.url;
  if (event.request.method !== "GET") return;
  const shouldCache =
    url.includes("cdn.jsdelivr.net") ||
    url.includes("tessdata.projectnaptha.com") ||
    url.endsWith("/checkin.html") ||
    url.endsWith("/css/app.css") ||
    url.endsWith("/js/common.js");

  if (!shouldCache) return;

  event.respondWith(
    caches.match(event.request).then((cached) => {
      if (cached) return cached;
      return fetch(event.request).then((resp) => {
        if (resp && resp.ok) {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(event.request, clone));
        }
        return resp;
      });
    })
  );
});
