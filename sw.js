const V='roadbook-v13';
const PRE=["./", "index.html", "data.js", "relief-lo.webp", "relief-hi.webp", "manifest.json", "icon-192.png", "icon-512.png", "photos/akur.webp", "photos/arnar.webp", "photos/diamond.webp", "photos/dimmu.webp", "photos/djupa.webp", "photos/dyrh.webp", "photos/eldh.webp", "photos/fjadr.webp", "photos/fjall.webp", "photos/geysir.webp", "photos/goda.webp", "photos/grjot.webp", "photos/gullfoss.webp", "photos/gunnu.webp", "photos/hverir.webp", "photos/jok.webp", "photos/kerid.webp", "photos/kirkju.webp", "photos/reyn.webp", "photos/selja.webp", "photos/skaft.webp", "photos/skoga.webp", "photos/solh.webp", "photos/stokk.webp", "photos/thing.webp", "photos/t/akur.webp", "photos/t/arnar.webp", "photos/t/diamond.webp", "photos/t/dimmu.webp", "photos/t/djupa.webp", "photos/t/dyrh.webp", "photos/t/eldh.webp", "photos/t/fjadr.webp", "photos/t/fjall.webp", "photos/t/geysir.webp", "photos/t/goda.webp", "photos/t/grjot.webp", "photos/t/gullfoss.webp", "photos/t/gunnu.webp", "photos/t/hverir.webp", "photos/t/jok.webp", "photos/t/kerid.webp", "photos/t/kirkju.webp", "photos/t/reyn.webp", "photos/t/selja.webp", "photos/t/skaft.webp", "photos/t/skoga.webp", "photos/t/solh.webp", "photos/t/stokk.webp", "photos/t/thing.webp"];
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
