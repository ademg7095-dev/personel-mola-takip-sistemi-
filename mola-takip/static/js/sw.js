// Service worker: uygulama kabuğunu önbelleğe alır, internet yokken de açılır (PWA)
const ONBELLEK = 'mola-takip-v1';
const DOSYALAR = ['/static/css/app.css', '/static/js/calisan.js', '/static/img/ikon.svg', '/static/img/ikon-192.png', '/manifest.webmanifest'];
self.addEventListener('install', e => { e.waitUntil(caches.open(ONBELLEK).then(c => c.addAll(DOSYALAR))); self.skipWaiting(); });
self.addEventListener('activate', e => { e.waitUntil(self.clients.claim()); });
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.pathname.startsWith('/api/')) return;
  if (u.pathname.startsWith('/static/')) {
    e.respondWith(caches.match(e.request).then(r => r || fetch(e.request)));
    return;
  }
  // Sayfalar: önce ağ, olmazsa önbellekteki son hali
  e.respondWith(fetch(e.request).then(r => { const k = r.clone(); caches.open(ONBELLEK).then(c => c.put(e.request, k)); return r; })
    .catch(() => caches.match(e.request)));
});
