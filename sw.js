// 投資雷達 service worker：讓網站可加入主畫面、在手機上顯示通知，並讓 App 外殼離線也能打開
// 快取策略（空檔任務池「離線與速度」，皮皮 2026-12-23）：
//  ・App 外殼（index.html 等同網域檔案）：先連網拿最新版，連不上才用快取 → 上線新版不會卡舊版
//  ・圖表元件、字型（網址帶版本、內容不變）：先用快取、背景不更新 → 第二次開起來不用再等 unpkg、Google Fonts
//  ・團隊資料 JSON（raw.githubusercontent.com/Zac9319/invest-radar）：先連網，連不上才用快取，並加上 X-SW-Cached-At 標頭讓 App 標示「離線、資料是幾點的」
//  ・其他 API（Bybit、CoinGecko…）不快取：價格要即時，離線時就顯示讀取失敗
const V = 'radar-v6';
const SHELL = ['./', './index.html', './manifest.webmanifest', './icon-192.png', './icon-512.png'];
const STATIC = /^https:\/\/(unpkg\.com\/lightweight-charts@[\d.]+\/|fonts\.googleapis\.com\/css2|fonts\.gstatic\.com\/)/;
const DATA = /^https:\/\/raw\.githubusercontent\.com\/Zac9319\/invest-radar\//i;

const EXT = ['https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js', 'https://fonts.googleapis.com/css2?family=Orbitron:wght@500;700;900&family=Share+Tech+Mono&display=swap'];
self.addEventListener('install', e => {
  e.waitUntil(caches.open(V).then(c => Promise.all([
    c.addAll(SHELL).catch(() => {}),
    ...EXT.map(u => fetch(new Request(u, { mode: 'no-cors' })).then(r => c.put(u, r)).catch(() => {})) // 第一次安裝就先存好，第二次開就不用等 unpkg
  ])).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== V).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

const dataKey = url => { const u = new URL(url); u.search = ''; return u.href; }; // 資料網址帶 ?h=時間 防快取，存的時候拿掉

self.addEventListener('fetch', e => {
  const req = e.request; if (req.method !== 'GET') return;
  const url = req.url, same = url.startsWith(self.location.origin);
  if (same && (req.mode === 'navigate' || SHELL.some(p => new URL(p, self.location).href === url.split('?')[0]))) {
    e.respondWith(fetch(req).then(r => { if (r.ok) { const cp = r.clone(); caches.open(V).then(c => c.put(req.mode === 'navigate' ? './index.html' : req, cp)); } return r; })
      .catch(() => caches.match(req.mode === 'navigate' ? './index.html' : req, { ignoreSearch: true }).then(r => r || Response.error())));
    return;
  }
  if (STATIC.test(url)) {
    e.respondWith(caches.match(req).then(hit => hit || fetch(req).then(r => { if (r.ok || r.type === 'opaque') { const cp = r.clone(); caches.open(V).then(c => c.put(req, cp)); } return r; })));
    return;
  }
  if (DATA.test(url)) {
    const key = dataKey(url);
    e.respondWith(fetch(req).then(r => {
      if (r.ok) { const cp = r.clone(); cp.blob().then(b => caches.open(V).then(c => c.put(key, new Response(b, { headers: { 'Content-Type': 'application/json', 'X-SW-Cached-At': String(Date.now()) } })))); }
      return r;
    }).catch(() => caches.match(key).then(r => r || Response.error())));
  }
});

self.addEventListener('notificationclick', e => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => list.length ? list[0].focus() : self.clients.openWindow('./#today')));
});
