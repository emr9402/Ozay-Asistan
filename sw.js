const CACHE_NAME = 'ozay-offline-v3';
const APP_SHELL = [
  './',
  './index.html',
  './manifest.json',
  './icon-192.png',
  './icon-512.png'
];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => cache.addAll(APP_SHELL))
      .catch(() => {})
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(
        keys.filter(k => k !== CACHE_NAME && k !== 'ozay-data').map(k => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);

  // Yapay zeka API isteklerini asla onbellege alma
  if (
    url.hostname.includes('googleapis.com') && !url.hostname.includes('fonts.googleapis.com') ||
    url.hostname.includes('groq.com')
  ) {
    return;
  }

  // Google Fonts dosyalarini onbellekte tut (cevrimdisi da calissin)
  if (url.hostname.includes('fonts.googleapis.com') || url.hostname.includes('fonts.gstatic.com')) {
    event.respondWith(
      caches.match(req).then(cached => cached || fetch(req).then(res => {
        if (res && res.ok) {
          const clone = res.clone();
          caches.open(CACHE_NAME).then(c => c.put(req, clone));
        }
        return res;
      }).catch(() => cached))
    );
    return;
  }

  // Ayni alan adindaki uygulama dosyalari: once ag, cevrimdisiysa onbellek
  if (url.origin === self.location.origin) {
    event.respondWith(
      fetch(req).then(res => {
        if (res && res.ok) {
          const clone = res.clone();
          caches.open(CACHE_NAME).then(c => c.put(req, clone));
        }
        return res;
      }).catch(() =>
        caches.match(req).then(cached => cached || caches.match('./index.html'))
      )
    );
  }
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil(
    clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => {
      for (const client of list) {
        if ('focus' in client) return client.focus();
      }
      if (clients.openWindow) return clients.openWindow('./');
    })
  );
});
self.addEventListener('periodicsync', event => {
  if (event.tag === 'ozay-hw') event.waitUntil(hwBg());
});
async function hwBg() {
  const c = await caches.open('ozay-data'), r = await c.match('hw.json');
  if (!r) return;
  const d = await r.json();
  if (!d.on || Notification.permission !== 'granted') return;
  const ymd = x => x.getFullYear() + '-' + String(x.getMonth() + 1).padStart(2, '0') + '-' + String(x.getDate()).padStart(2, '0');
  const today = ymd(new Date());
  let ch = false;
  for (const h of d.hw) {
    if (h.done || h.n === today) continue;
    const n = Math.round((new Date(h.due + 'T00:00:00') - new Date(today + 'T00:00:00')) / 864e5);
    if (n < 0 || n > 3) continue;
    h.n = today; ch = true;
    const dd = new Date(h.due + 'T00:00:00').toLocaleDateString('tr-TR', { day: 'numeric', month: 'long' });
    await self.registration.showNotification('Ödev hatırlatma', {
      body: `Sizin ${h.ders} dersinden “${h.text}” ödeviniz var. Teslim: ${dd} (${n === 0 ? 'bugün' : n === 1 ? 'yarın' : n + ' gün kaldı'}).`,
      icon: 'icon-192.png', badge: 'icon-192.png', tag: 'ozay-hw-' + h.id
    });
  }
  if (ch) await c.put('hw.json', new Response(JSON.stringify(d)));
}
