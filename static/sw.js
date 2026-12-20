// Минимальный service worker: network-first с кэш-фолбэком (для устанавливаемости PWA).
// Авторизованные/персональные страницы и HTML-навигации НЕ кэшируются.
const CACHE = 'blind-v2';

const AUTH_PREFIXES = [
  '/account/',
  '/meetings/',
  '/booking/',
  '/matching/',
  '/threat/',
  '/appeal/',
  '/app/',
  '/venue/',
];

self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Не кэшируем навигации (HTML) и авторизованные маршруты — там могут быть персональные данные.
  if (req.mode === 'navigate' || AUTH_PREFIXES.some((p) => url.pathname.startsWith(p))) {
    event.respondWith(fetch(req));
    return;
  }

  event.respondWith(
    fetch(req)
      .then((response) => {
        const copy = response.clone();
        caches.open(CACHE).then((cache) => cache.put(req, copy));
        return response;
      })
      .catch(() => caches.match(req))
  );
});
