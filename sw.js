const V='roadbook-v4';
const PRE=["./", "index.html", "data.js", "relief-lo.jpg", "relief-hi.jpg", "manifest.json", "icon-192.png", "icon-512.png", "photos/akur.jpg", "photos/arnar.jpg", "photos/diamond.jpg", "photos/dimmu.jpg", "photos/djupa.jpg", "photos/dyrh.jpg", "photos/eldh.jpg", "photos/fjadr.jpg", "photos/fjall.jpg", "photos/geysir.jpg", "photos/goda.jpg", "photos/grjot.jpg", "photos/gullfoss.jpg", "photos/gunnu.jpg", "photos/hverir.jpg", "photos/jok.jpg", "photos/kerid.jpg", "photos/kirkju.jpg", "photos/reyn.jpg", "photos/selja.jpg", "photos/skaft.jpg", "photos/skoga.jpg", "photos/solh.jpg", "photos/stokk.jpg", "photos/thing.jpg"];
self.addEventListener('install',e=>{e.waitUntil(caches.open(V).then(c=>c.addAll(PRE)).then(()=>self.skipWaiting()))});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==V).map(k=>caches.delete(k)))).then(()=>self.clients.claim()))});
self.addEventListener('fetch',e=>{
  const r=e.request;if(r.method!=='GET')return;
  const u=new URL(r.url);
  const same=u.origin===location.origin, font=/fonts\.(googleapis|gstatic)\.com$/.test(u.hostname);
  if(!same&&!font)return;
  // network first for the page and data so updates arrive; cache first for images and fonts
  const netFirst=same&&(r.mode==='navigate'||/\.(html|js|json)$/.test(u.pathname)||u.pathname.endsWith('/'));
  e.respondWith(caches.open(V).then(async c=>{
    if(netFirst){try{const n=await fetch(r);if(n.ok)c.put(r,n.clone());return n}catch(_){return (await c.match(r,{ignoreSearch:true}))||c.match('index.html')}}
    const hit=await c.match(r);if(hit)return hit;
    const n=await fetch(r);if(n.ok||n.type==='opaque')c.put(r,n.clone());return n;
  }));
});
