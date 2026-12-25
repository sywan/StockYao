/* Generated configuration is confined to the StockYao project, never the personal site root. */
const CONFIG=__STOCKYAO_PWA_CONFIG__;
const PREFIX='stockyao-pwa-StockYao-';
const CACHE=PREFIX+CONFIG.revision;
const root=new URL(self.registration.scope);
const allowed=new Set(CONFIG.files.map(name=>new URL(name,root).href));
self.addEventListener('install',event=>{
 event.waitUntil((async()=>{
  const cache=await caches.open(CACHE);
  try{await cache.addAll([...allowed].map(url=>new Request(url,{cache:'reload'})))}
  catch(error){await caches.delete(CACHE);throw error}
  // Updated code waits until the user saves work and explicitly updates or closes all windows.
 })());
});
self.addEventListener('activate',event=>event.waitUntil((async()=>{
 const keys=await caches.keys();await Promise.all(keys.filter(key=>key.startsWith(PREFIX)&&key!==CACHE).map(key=>caches.delete(key)));
 await self.clients.claim();
})()));
self.addEventListener('message',event=>{
 if(event.data?.type==='ACTIVATE_STOCKYAO_UPDATE')self.skipWaiting();
});
self.addEventListener('fetch',event=>{
 const request=event.request,url=new URL(request.url);
 if(request.method!=='GET'||url.origin!==root.origin||!url.pathname.startsWith(root.pathname))return;
 url.search='';url.hash='';
 const key=url.href;
 if(!allowed.has(key))return; // No /api, download archives, other apps or dynamic data are cached.
 event.respondWith((async()=>{
  const cache=await caches.open(CACHE);const saved=await cache.match(key);
  return saved||fetch(request);
 })());
});
