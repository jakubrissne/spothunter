// SpotHunter service worker: aplikacja działa offline, dane odświeżają się w tle.
const V = 'sh-v21';
const SHELL = ['./', 'index.html', 'style.css?v=10', 'app.js?v=21', 'manifest.webmanifest', 'icons/icon.svg', 'icons/icon-192.png',
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css', 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js',
  'https://unpkg.com/supercluster@8.0.1/dist/supercluster.min.js', 'https://unpkg.com/suncalc@1.9.0/suncalc.js'];
self.addEventListener('install', e => { e.waitUntil(caches.open(V).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== V && k !== 'sh-data').map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET') return;
  // strona główna: najpierw sieć (żeby od razu było widać nowe wersje)
  if (e.request.mode === 'navigate') {
    e.respondWith(fetch(e.request).then(r => { const c = r.clone(); caches.open(V).then(ca => ca.put('./', c)); return r; })
      .catch(() => caches.match('./')));
    return;
  }
  // dane spotów: najpierw sieć, w razie braku internetu – kopia
  if (u.origin === location.origin && u.pathname.includes('/data/')) {
    const key = u.origin + u.pathname;
    e.respondWith(fetch(e.request).then(r => { if (r.ok) { const c = r.clone(); caches.open('sh-data').then(ca => ca.put(key, c)); } return r; })
      .catch(() => caches.open('sh-data').then(ca => ca.match(key)).then(r => r || Response.error())));
    return;
  }
  if (SHELL.some(s => e.request.url.endsWith(s.replace('./', '')) || e.request.url === s) || u.origin === location.origin) {
    e.respondWith(caches.match(e.request).then(hit => {
      const net = fetch(e.request).then(r => { if (r.ok) { const cp = r.clone(); caches.open(V).then(c => c.put(e.request, cp)); } return r; }).catch(() => hit);
      return hit || net;
    }));
  }
});
