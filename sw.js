'use strict';
const CACHE='emco-public-v4.1';
const ASSETS=['/','/style.css','/app.js','/extras.js','/industrial-atlas.webp','/manifest.webmanifest','/icon-192.png','/icon-512.png','/offline.html','/wall-truck.webp','/wall-ship.webp','/wall-coal.webp','/wall-conveyor.webp'];
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(c=>c.addAll(ASSETS)).then(()=>self.skipWaiting())));
self.addEventListener('activate',event=>event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('emco-public-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',event=>{
  const u=new URL(event.request.url);
  if(event.request.method!=='GET'||u.origin!==self.location.origin||u.pathname.startsWith('/api/'))return;
  if(event.request.mode==='navigate'){event.respondWith(fetch(event.request).catch(()=>caches.match('/offline.html')));return}
  if(!ASSETS.includes(u.pathname)||u.search)return;
  event.respondWith(fetch(event.request).catch(()=>caches.match(u.pathname)));
});
