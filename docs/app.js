/* SpotHunter – mapa miejscówek do klipów. Czysty JS, bez bundlera. */
{
'use strict';

// ---------- stałe ----------
const R = {ID:0,LAT:1,LON:2,CAT:3,SC:4,NAME:5,PLACE:6,AGE:7,FL:8,VOIV:9,LEGAL:10,RISK:11,PH:12,YEAR:13};
const FL = {PHOTO:1,PAID:2,WIKI:4,NODRONE:8,CONTACT:16,HERIT:32,NEW:64};
const STATUSES = [
  ['fav','Ulubione'],['todo','Do sprawdzenia'],['been','Byłem / rekonesans'],['shot','Nagrane'],['nope','Odpada']
];
const RISK_TXT = ['Niskie ryzyko','Uważaj','Podwyższone ryzyko','Niebezpieczne'];
const WMO = c => c===0?'słońce':c<=2?'lekkie chmury':c===3?'pochmurno':c<=48?'mgła':c<=57?'mżawka':c<=67?'deszcz':c<=77?'śnieg':c<=82?'przelotny deszcz':c<=86?'przelotny śnieg':'burza';
const ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services/';
const LAYERS = {
  auto:{name:'Mapa (auto)', url:null},
  light:{name:'Jasna (OSM)', url:'https://tile.openstreetmap.org/{z}/{x}/{y}.png', att:'© OpenStreetMap', max:19},
  dark:{name:'Ciemna (OSM)', url:'https://tile.openstreetmap.org/{z}/{x}/{y}.png', att:'© OpenStreetMap', max:19, invert:true},
  graphite:{name:'Grafit', url:ESRI+'Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}', att:'Tiles © Esri — Esri, HERE, Garmin, © OpenStreetMap', max:16, labels:ESRI+'Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}'},
  sat:{name:'Satelita', url:ESRI+'World_Imagery/MapServer/tile/{z}/{y}/{x}', att:'Imagery © Esri, Maxar, Earthstar Geographics', max:19, labels:ESRI+'Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}'},
  topo:{name:'Teren', url:'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', att:'© OpenStreetMap, SRTM, © OpenTopoMap', max:17},
};

// ---------- pomocnicze ----------
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const norm = s => String(s||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/ł/g,'l');
const enc = encodeURIComponent;
const fmt1 = n => (Math.round(n*10)/10).toLocaleString('pl-PL',{minimumFractionDigits:1});
const km = (a,b,c,d) => {const r=Math.PI/180, x=(d-b)*r*Math.cos((a+c)/2*r), y=(c-a)*r; return Math.sqrt(x*x+y*y)*6371;};
const hm = d => d && !isNaN(d) ? d.toLocaleTimeString('pl-PL',{hour:'2-digit',minute:'2-digit'}) : '–';
const localISO = d => { const z=new Date(d.getTime()-d.getTimezoneOffset()*60000); return z.toISOString().slice(0,10); };
function toast(msg){ const t=$('#toast'); t.textContent=msg; t.classList.add('show'); clearTimeout(toast.t); toast.t=setTimeout(()=>t.classList.remove('show'),2600); }
function load(k,d){ try{ const v=localStorage.getItem(k); return v?Object.assign(structuredClone(d),JSON.parse(v)):structuredClone(d);}catch{return structuredClone(d);} }
function persist(){ try{ localStorage.setItem('sh:v1', JSON.stringify(store)); }catch{} }
function persistF(){ try{ localStorage.setItem('sh:f', JSON.stringify({...F, cats:[...F.off]})); }catch{} }
async function copy(text, msg='Skopiowano'){ try{ await navigator.clipboard.writeText(text); toast(msg);}catch{ prompt2('Skopiuj ręcznie', text); } }
function thumb(ph, w){
  if(!ph) return '';
  const i=ph.indexOf('/'), h=ph.slice(0,i), f=ph.slice(i+1).replace(/ /g,'_'), e=enc(f);
  return `https://upload.wikimedia.org/wikipedia/commons/thumb/${h[0]}/${h}/${e}/${w}px-${e}${/\.(tiff?)$/i.test(f)?'.jpg':''}`;
}
// widok z satelity (Esri World Imagery) wyśrodkowany na punkcie – siatka n×n kafelków jako tła CSS
function satStyle(lat, lon, z, w, h, n){
  const sc = 2**z, fx = (lon+180)/360*sc, lr = lat*Math.PI/180;
  const fy = (1 - Math.log(Math.tan(lr) + 1/Math.cos(lr))/Math.PI)/2*sc;
  const tx0 = n===2 ? Math.floor(fx-0.5) : Math.floor(fx)-1, ty0 = n===2 ? Math.floor(fy-0.5) : Math.floor(fy)-1;
  const img=[], pos=[];
  for(let j=0;j<n;j++) for(let i=0;i<n;i++){
    img.push(`url('${ESRI}World_Imagery/MapServer/tile/${z}/${ty0+j}/${tx0+i}')`);
    pos.push(`${Math.round(w/2-(fx-tx0-i)*256)}px ${Math.round(h/2-(fy-ty0-j)*256)}px`);
  }
  return `background-image:${img.join(',')};background-position:${pos.join(',')};background-size:256px 256px;background-repeat:no-repeat`;
}
function figHTML(p, name){
  const src = p.u || thumb(p.h+'/'+p.f, 500);
  return `<figure><img loading="lazy" src="${esc(src)}" alt="${esc(name)}">
      <figcaption>${p.s==='okolica'?`Z okolicy (~${p.d??'?'} m) · `:''}Fot. ${esc(p.a||'autor nieznany')}, ${esc(p.l||'')} · <a href="${esc(commonsPage(p.f))}" target="_blank" rel="noopener">Commons</a></figcaption></figure>`;
}
const wpHTML = wp => `<p class="wp">${esc(wp.x)}</p><p class="src">Źródło: <a href="https://pl.wikipedia.org/wiki/${enc(wp.t.replace(/ /g,'_'))}" target="_blank" rel="noopener">Wikipedia – ${esc(wp.t)}</a> (CC BY-SA)</p>`;

// ---------- zdjęcia i opis na żywo (z przeglądarki: Commons, Wikidata, Wikipedia) ----------
// Skaner w chmurze bywa dławiony przez Wikimedia, więc karta sama dociąga zdjęcia z okolicy i opis.
const LIVE = new Map();
const WM = 'https://commons.wikimedia.org/w/api.php?format=json&formatversion=2&origin=*&';
const IMG_OK = /\.(jpe?g|png|webp)$/i;
const IMG_BAD = /(\bmap\b|mapa|\bplan\b|herb|logo|coat.of.arms|flag|flaga|diagram|schemat|location|lokalizacja|locator|signature|podpis|tabliczka|scan|skan|dokument|document|\bpdf\b|ikona|icon|qr)/i;
const plainText = h => (new DOMParser().parseFromString(h||'', 'text/html').body.textContent || '').replace(/\s+/g,' ').trim();
function wmPhotos(pages, lat, lon){
  return (pages||[]).filter(p => p.imageinfo?.[0]?.thumburl).map(p => {
    const ii = p.imageinfo[0], md = ii.extmetadata || {}, c = p.coordinates?.[0];
    return {f: p.title.replace(/^File:/,''), u: ii.thumburl, a: plainText(md.Artist?.value).slice(0,80), l: plainText(md.LicenseShortName?.value),
            d: c ? Math.round(km(lat, lon, c.lat, c.lon)*1000) : null};
  }).filter(p => IMG_OK.test(p.f) && !IMG_BAD.test(p.f));
}
function liveEnrich(r, d){
  const id = r[R.ID];
  if(LIVE.has(id)) return LIVE.get(id);
  const pr = (async () => {
    const lat = r[R.LAT], lon = r[R.LON], out = {photos: [], wp: null};
    let wpTitle = d.wpt || '';
    const wd = /^Q\d+$/.test(d.wd||'') ? d.wd : '';
    const jobs = [];
    if(wd) jobs.push((async () => {
      const j = await fetchJSON(`https://www.wikidata.org/w/api.php?action=wbgetentities&ids=${wd}&props=claims|sitelinks&sitefilter=plwiki&format=json&formatversion=2&origin=*`);
      const e = j.entities?.[wd], f = e?.claims?.P18?.[0]?.mainsnak?.datavalue?.value;
      if(!wpTitle && e?.sitelinks?.plwiki?.title) wpTitle = e.sitelinks.plwiki.title;
      if(f){
        const k = await fetchJSON(WM+'action=query&prop=imageinfo&iiprop=url|extmetadata&iiurlwidth=500&iiextmetadatafilter=Artist|LicenseShortName&titles='+enc('File:'+f));
        out.photos.unshift(...wmPhotos(k.query?.pages, lat, lon).map(p => ({...p, s:'wd'})));
      }
    })().catch(() => {}));
    const rad = Math.round(Math.min(400, Math.max(120, Math.sqrt(d.area||0)/2 + 80)));
    jobs.push(fetchJSON(WM+`action=query&generator=geosearch&ggscoord=${lat}|${lon}&ggsradius=${rad}&ggsnamespace=6&ggslimit=20&prop=imageinfo|coordinates&iiprop=url|extmetadata&iiurlwidth=500&iiextmetadatafilter=Artist|LicenseShortName`)
      .then(j => { out.photos.push(...wmPhotos(j.query?.pages, lat, lon).map(p => ({...p, s:'okolica'})).sort((a,b) => (a.d??1e9)-(b.d??1e9)).slice(0,10)); })
      .catch(() => {}));
    await Promise.all(jobs);
    if(wpTitle && !d.wp?.x){
      try{
        const j = await fetchJSON(`https://pl.wikipedia.org/w/api.php?action=query&prop=extracts&exintro=1&explaintext=1&exsentences=5&redirects=1&format=json&formatversion=2&origin=*&titles=${enc(wpTitle)}`);
        const p = j.query?.pages?.[0];
        if(p?.extract) out.wp = {t: p.title, x: p.extract};
      }catch{}
    }
    return out;
  })();
  LIVE.set(id, pr);
  return pr;
}
function applyLive(r, d, live, upd){
  if(S.cur !== r[R.ID] || !$('#gal')) return;
  const key = f => f.replace(/_/g,' ');
  const have = new Set((d.photos||[]).map(p => key(p.f)));
  const add = live.photos.filter(p => !have.has(key(p.f)) && have.add(key(p.f)));
  const name = r[R.NAME] || 'Bez nazwy';
  if(add.length){
    const g = $('#gal'), atStart = g.scrollLeft < 5;
    g.querySelector('.satfig').insertAdjacentHTML('beforebegin', add.map(p => figHTML(p, name)).join(''));
    if(atStart) g.scrollLeft = 0;  // przeglądarka trzyma widoczny slajd (satelitę) – wracamy do pierwszego zdjęcia
    $('#galLinks').hidden = true;
  }
  $('#satcap').textContent = 'Widok z satelity · Esri, Maxar, Earthstar Geographics' + ((d.photos||[]).length || add.length ? '' : ' · brak zdjęć w wolnych źródłach');
  upd();
  if(live.wp && !d.wp?.x){ $('#wpBox').innerHTML = wpHTML(live.wp); $('#secDesc').hidden = false; }
}
const commonsPage = f => 'https://commons.wikimedia.org/wiki/File:'+enc(f.replace(/ /g,'_'));

// ---------- stan ----------
const store = load('sh:v1', {st:{}, rate:{}, notes:{}, boards:[], own:[], seen:null, layer:'auto', panel:'half'});
const FDEF = {score:1, paid:'all', risk:3, legal:[], photo:false, wiki:false, contact:false, drone:false, hideNope:false, voiv:-1, radius:0, vibes:[], off:[]};
const fl = load('sh:f', {...FDEF, cats:[]});
const F = {...FDEF, ...fl, off:new Set(fl.cats||[])};
const S = {meta:null, rows:[], own:[], all:[], filtered:[], cells:{}, map:null, sc:null, layer:null, me:null, meMarker:null,
           selMarker:null, tab:'list', limit:60, sort:'score', inView:true, q:'', cur:null, addMode:false, board:null, mineTab:'fav'};

// ---------- start ----------
async function boot(){
  initMap();
  bindUI();
  try{
    const meta = await fetchJSON('data/meta.json?'+Date.now(), null);
    S.meta = meta;
    S.cats = meta.cats; S.groups = Object.fromEntries(meta.groups.map((g,i)=>[g.id,{...g,i}]));
    S.catByIdx = meta.cats; S.catById = Object.fromEntries(meta.cats.map((c,i)=>[c.id,{...c,i}]));
    const idx = await fetchJSON('data/index.json?v='+enc(meta.gen), p => setLoad(p));
    S.rows = idx.rows;
  }catch(e){
    $('#loadtxt').textContent = /404/.test(e.message)
      ? 'Trwa pierwszy skan całej Polski (ok. 1,5 h). Odśwież stronę później.'
      : (navigator.onLine===false ? 'Brak internetu, a dane nie są jeszcze zapisane offline.' : 'Nie udało się wczytać danych: '+e.message);
    $('#loadbar').style.width='100%';
    return;
  }
  buildOwnRows();
  buildFilterUI();
  $('#loading').remove();
  const seen = store.seen; store.seen = new Date().toISOString(); persist();
  S.prevSeen = seen;
  applyFilters();
  route();
  if('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(()=>{});
}

// cała Polska w kadrze (na telefonie z zapasem na dolny panel)
function homeView(){
  const PL = [[49.0, 14.12], [54.84, 24.15]];
  const mob = innerWidth < 900;
  S.map.fitBounds(PL, mob ? {paddingTopLeft:[8, 8], paddingBottomRight:[8, Math.round(innerHeight*0.35)]} : {padding:[20, 20]});
}
async function fetchJSON(url, onProgress){
  const r = await fetch(url);
  if(!r.ok) throw new Error(r.status+' '+url);
  if(!onProgress || !r.body) return r.json();
  const total = +r.headers.get('Content-Length') || 0;
  const reader = r.body.getReader(); const chunks=[]; let got=0;
  for(;;){ const {done,value}=await reader.read(); if(done) break; chunks.push(value); got+=value.length; onProgress(got,total); }
  const buf = new Uint8Array(got); let o=0; for(const c of chunks){ buf.set(c,o); o+=c.length; }
  return JSON.parse(new TextDecoder().decode(buf));
}
function setLoad(got,total){
  $('#loadbar').style.width = total ? Math.min(100,got/total*100)+'%' : Math.min(95, 5+got/60000)+'%';
  $('#loadtxt').textContent = `Ładuję spoty… ${(got/1048576).toFixed(1)} MB`;
}

// ---------- własne spoty ----------
function buildOwnRows(){
  S.own = store.own.map(o => [o.id, o.lat, o.lon, S.catById[o.cat]?.i ?? 0, 80, o.name||'Mój spot', o.place||'Własny spot', 0, 0, -1,
                              ['public','heritage','private','restricted','business'].indexOf(S.catById[o.cat]?.legal||'private'), S.catById[o.cat]?.risk ?? 1, '', 0, true]);
  S.all = S.own.concat(S.rows);
  S.byId = new Map(S.all.map(r=>[r[R.ID], r]));
}

// ---------- mapa ----------
function initMap(){
  const m = S.map = L.map('map', {zoomControl:false, preferCanvas:true, worldCopyJump:false, minZoom:5, maxZoom:20, zoomSnap:0.25});
  homeView();
  L.control.zoom({position:'bottomright'}).addTo(m);
  L.control.scale({imperial:false, position:'bottomleft'}).addTo(m);
  S.markers = L.layerGroup().addTo(m);
  setLayer(store.layer||'auto');
  m.on('moveend', () => { renderMap(); if(S.tab==='list' && S.inView && !S.cur) renderList(); });
  m.on('click', e => { if(S.addMode) addSpotAt(e.latlng); });
  matchMedia('(prefers-color-scheme: dark)').addEventListener?.('change', () => store.layer==='auto' && setLayer('auto'));
}
function setLayer(k){
  store.layer = k; persist();
  if(S.layer) S.map.removeLayer(S.layer);
  if(S.labels){ S.map.removeLayer(S.labels); S.labels=null; }
  let L0 = LAYERS[k] || LAYERS.auto;
  if(!L0.url) L0 = matchMedia('(prefers-color-scheme: dark)').matches ? LAYERS.dark : LAYERS.light;
  S.layer = L.tileLayer(L0.url, {attribution:L0.att, maxNativeZoom:L0.max||19, maxZoom:20, subdomains:'abc', className:L0.invert?'inv':''}).addTo(S.map);
  S.layer.bringToBack();
  if(L0.labels) S.labels = L.tileLayer(L0.labels, {maxNativeZoom:L0.max||19, maxZoom:20, pane:'shadowPane'}).addTo(S.map);
  $('#btnLayer').textContent = (LAYERS[k]||LAYERS.auto).name.replace(' (auto)','');
}
const groupColor = gi => S.meta.groups[gi]?.color || '#888';
const rowGroup = r => S.groups[S.catByIdx[r[R.CAT]].group].i;

function buildCluster(){
  const feats = S.filtered.map((r,i) => ({type:'Feature', geometry:{type:'Point', coordinates:[r[R.LON], r[R.LAT]]}, properties:{i, g:rowGroup(r)}}));
  S.sc = new Supercluster({radius: innerWidth < 900 ? 72 : 60, maxZoom:15, minPoints:3,
    map: p => ({c:{[p.g]:1}}),
    reduce: (a,b) => { for(const k in b.c) a.c[k]=(a.c[k]||0)+b.c[k]; }});
  S.sc.load(feats);
}
function renderMap(){
  if(!S.sc) return;
  const b = S.map.getBounds(), z = Math.round(S.map.getZoom());
  const cl = S.sc.getClusters([b.getWest()-.2, b.getSouth()-.1, b.getEast()+.2, b.getNorth()+.1], z);
  S.markers.clearLayers();
  for(const f of cl){
    const [lon,lat] = f.geometry.coordinates;
    if(f.properties.cluster){
      const n = f.properties.point_count, c = f.properties.c;
      let best=0,bv=-1; for(const k in c) if(c[k]>bv){bv=c[k];best=+k;}
      const size = Math.round(24 + Math.min(24, Math.log10(n)*10));
      const icon = L.divIcon({html:`<div class="cl-bub" style="width:${size}px;height:${size}px;background:${groupColor(best)}">${n>=1000?Math.round(n/100)/10+'k':n}</div>`, className:'', iconSize:[size,size]});
      L.marker([lat,lon], {icon, keyboard:false}).on('click', () => S.map.setView([lat,lon], Math.min(S.sc.getClusterExpansionZoom(f.properties.cluster_id), 17))).addTo(S.markers);
    }else{
      const r = S.filtered[f.properties.i];
      const own = r[14];
      const st = store.st[r[R.ID]];
      const cm = L.circleMarker([lat,lon], {radius: z>=13?9:7, weight: st?3:2, color: st==='fav'?'#fff':own?'#fff':'rgba(0,0,0,.55)', fillColor: own?'#2d8cff':groupColor(f.properties.g), fillOpacity: st==='nope'?.35:.95});
      cm.bindTooltip(esc(r[R.NAME]||S.catByIdx[r[R.CAT]].label), {direction:'top', offset:[0,-6], className:'tt'});
      cm.on('click', () => openSpot(r[R.ID], false));
      cm.addTo(S.markers);
    }
  }
}

// ---------- filtry ----------
function vibeSet(){
  const set = new Map();
  for(const c of S.cats) for(const v of (c.vibes||[])) set.set(v, (set.get(v)||0)+c.n);
  return [...set.entries()].sort((a,b)=>b[1]-a[1]).map(x=>x[0]);
}
function buildFilterUI(){
  $('#fVoiv').innerHTML = '<option value="-1">Cała Polska</option>' + S.meta.voiv.map((v,i)=>`<option value="${i}">${esc(v)}</option>`).join('');
  $('#fLegal').innerHTML = '<div class="ftitle">Status prawny (pusto = wszystkie)</div>' + S.meta.legal_order.map(k=>`<button class="chip" data-legal="${k}">${esc(S.meta.legal[k].t)}</button>`).join('');
  $('#fVibes').innerHTML = '<div class="ftitle">Klimat (pusto = dowolny)</div>' + vibeSet().slice(0,30).map(v=>`<button class="chip" data-vibe="${esc(v)}">${esc(v)}</button>`).join('');
  $('#fCats').innerHTML = S.meta.groups.map(g => {
    const cs = S.cats.filter(c=>c.group===g.id);
    return `<div class="fgroup"><h3><i style="background:${g.color}"></i><span class="sp">${esc(g.name)}</span><button data-gall="${g.id}">wszystkie / żadne</button></h3>
      <div class="chips">${cs.map(c=>`<button class="chip" data-cat="${c.id}">${esc(c.label)}<small>${c.n.toLocaleString('pl-PL')}</small></button>`).join('')}</div></div>`;
  }).join('');
  syncFilterUI();
}
function syncFilterUI(){
  $('#fScore').value = F.score; $('#fScoreV').textContent = fmt1(F.score);
  document.querySelectorAll('[data-paid]').forEach(b=>b.classList.toggle('on', b.dataset.paid===F.paid));
  document.querySelectorAll('[data-risk]').forEach(b=>b.classList.toggle('on', +b.dataset.risk===F.risk));
  document.querySelectorAll('[data-legal]').forEach(b=>b.classList.toggle('on', F.legal.includes(b.dataset.legal)));
  document.querySelectorAll('[data-vibe]').forEach(b=>b.classList.toggle('on', F.vibes.includes(b.dataset.vibe)));
  document.querySelectorAll('[data-cat]').forEach(b=>b.classList.toggle('on', !F.off.has(b.dataset.cat)));
  for(const k of ['photo','wiki','contact','drone','hideNope']) $('#f'+k[0].toUpperCase()+k.slice(1)).checked = F[k];
  $('#fVoiv').value = F.voiv; $('#fRadius').value = String(F.radius);
}
function activeFilters(){
  let n=0;
  if(F.score>1) n++; if(F.paid!=='all') n++; if(F.risk<3) n++; if(F.legal.length) n++; if(F.vibes.length) n++;
  if(F.photo) n++; if(F.wiki) n++; if(F.contact) n++; if(F.drone) n++; if(F.hideNope) n++; if(F.voiv>=0) n++; if(F.radius) n++; if(F.off.size) n++;
  return n;
}
function applyFilters(){
  const words = norm(S.q).split(/\s+/).filter(Boolean);
  const legalIdx = F.legal.map(k=>S.meta.legal_order.indexOf(k));
  const vib = F.vibes;
  const catOk = S.cats.map(c => !F.off.has(c.id) && (!vib.length || (c.vibes||[]).some(v=>vib.includes(v))));
  const catTxt = S.cats.map(c => norm(c.label));
  const minSc = F.score*10;
  const out = [];
  for(const r of S.all){
    const ci = r[R.CAT];
    if(!catOk[ci]) continue;
    if(r[R.SC] < minSc && !r[14]) continue;
    const f = r[R.FL];
    if(F.paid==='free' && (f&FL.PAID)) continue;
    if(F.paid==='paid' && !(f&FL.PAID)) continue;
    if(r[R.RISK] > F.risk) continue;
    if(legalIdx.length && !legalIdx.includes(r[R.LEGAL])) continue;
    if(F.photo && !(f&FL.PHOTO)) continue;
    if(F.wiki && !(f&FL.WIKI)) continue;
    if(F.contact && !(f&FL.CONTACT)) continue;
    if(F.drone && (f&FL.NODRONE)) continue;
    if(F.hideNope && store.st[r[R.ID]]==='nope') continue;
    if(F.voiv>=0 && r[R.VOIV]!==F.voiv) continue;
    if(F.radius && S.me && km(S.me[0],S.me[1],r[R.LAT],r[R.LON]) > F.radius) continue;
    if(words.length){
      const t = norm(r[R.NAME]+' '+r[R.PLACE])+' '+catTxt[ci];
      if(!words.every(w=>t.includes(w))) continue;
    }
    out.push(r);
  }
  S.filtered = out;
  const n = activeFilters();
  $('#fcount').textContent = n || '';
  $('#fshow').textContent = out.length.toLocaleString('pl-PL');
  buildCluster(); renderMap();
  const nn = S.all.filter(r=>r[R.FL]&FL.NEW && r[R.AGE]<=7).length;
  $('#newcount').textContent = nn || '';
  if(!S.cur) renderTab();
}
let fTimer;
function filtersChanged(){ persistF(); syncFilterUI(); clearTimeout(fTimer); fTimer=setTimeout(applyFilters, 120); }

// ---------- UI ----------
function bindUI(){
  $('#q').addEventListener('keydown', async e => {
    if(e.key !== 'Enter' || !S.q.trim()) return;
    clearTimeout(fTimer); applyFilters(); S.inView=false; setTab('list');
    const res = S.filtered, qn = norm(S.q.trim());
    // „Płock” ma pokazać Płock, a nie też stację metra „Płocka” w Warszawie
    const inPlace = res.filter(r => norm(r[R.PLACE]||'').replace(/^k\. /,'').startsWith(qn));
    if(res.length){
      const pts = (inPlace.length ? inPlace : res).slice(0, 3000).map(r=>[r[R.LAT], r[R.LON]]);
      if(pts.length===1) S.map.setView(pts[0], 16); else S.map.fitBounds(pts, {padding:[40,40], maxZoom:15});
    }else{
      try{ // brak spotów o tej nazwie → szukam miejscowości
        const g = await (await fetch('https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=pl&accept-language=pl&q='+enc(S.q.trim()))).json();
        if(g[0]){ S.q=''; e.target.value=''; applyFilters(); S.inView=true; S.map.setView([+g[0].lat, +g[0].lon], 13); setTab('list'); toast(g[0].display_name.split(',').slice(0,2).join(',')); }
        else toast('Nic nie znaleziono');
      }catch{ toast('Wyszukiwanie miejscowości niedostępne'); }
    }
    if(innerWidth<900){ e.target.blur(); setPanel('half'); }
  });
  $('#q').addEventListener('input', e => { S.q = e.target.value; clearTimeout(fTimer); fTimer=setTimeout(()=>{ applyFilters(); if(S.q){ S.inView=false; setTab('list'); } }, 220); });
  $('#btnFilters').onclick = () => toggleFilters(true);
  $('#fClose').onclick = () => toggleFilters(false);
  $('#fReset').onclick = () => { Object.assign(F, structuredClone({...FDEF, off:[]})); F.off=new Set(); filtersChanged(); };
  $('#fScore').oninput = e => { F.score = +e.target.value; $('#fScoreV').textContent = fmt1(F.score); clearTimeout(fTimer); fTimer=setTimeout(()=>{persistF();applyFilters();},200); };
  $('#filters').addEventListener('click', e => {
    const b = e.target.closest('button'); if(!b) return;
    if(b.dataset.paid){ F.paid=b.dataset.paid; filtersChanged(); }
    else if(b.dataset.risk){ F.risk=+b.dataset.risk; filtersChanged(); }
    else if(b.dataset.legal){ const k=b.dataset.legal; F.legal = F.legal.includes(k)?F.legal.filter(x=>x!==k):[...F.legal,k]; filtersChanged(); }
    else if(b.dataset.vibe){ const k=b.dataset.vibe; F.vibes = F.vibes.includes(k)?F.vibes.filter(x=>x!==k):[...F.vibes,k]; filtersChanged(); }
    else if(b.dataset.cat){ const k=b.dataset.cat; F.off.has(k)?F.off.delete(k):F.off.add(k); filtersChanged(); }
    else if(b.dataset.gall){ const ids=S.cats.filter(c=>c.group===b.dataset.gall).map(c=>c.id); const allOn=ids.every(i=>!F.off.has(i)); ids.forEach(i=>allOn?F.off.add(i):F.off.delete(i)); filtersChanged(); }
  });
  for(const k of ['photo','wiki','contact','drone','hideNope']) $('#f'+k[0].toUpperCase()+k.slice(1)).onchange = e => { F[k]=e.target.checked; filtersChanged(); };
  $('#fVoiv').onchange = e => { F.voiv=+e.target.value; filtersChanged(); if(F.voiv>=0) fitFiltered(); };
  $('#fRadius').onchange = e => { F.radius=+e.target.value; if(F.radius && !S.me){ locate(true); } filtersChanged(); };
  $('#tabs').onclick = e => { const b=e.target.closest('[data-tab]'); if(b){ S.cur=null; if(location.hash.startsWith('#s/')) history.replaceState(null,'',location.pathname); setTab(b.dataset.tab);} };
  $('#handle').onclick = () => { const p=$('#panel'); const st = p.classList.contains('peek')?'half':p.classList.contains('half')?'full':'peek'; setPanel(st); };
  $('#btnLocate').onclick = () => locate(false);
  $('#btnLayer').onclick = layerMenu;
  $('#btnLegend').onclick = () => modal(`<h2>Legenda</h2><div class="legend">${S.meta.groups.map(g=>`<div><i style="background:${g.color}"></i>${esc(g.name)}</div>`).join('')}
    <div><i style="background:#2d8cff"></i>Twoje własne spoty</div><div><i style="background:#888;box-shadow:0 0 0 3px #fff inset"></i>Biała obwódka = masz status (np. ulubione)</div></div>
    <p class="mute">Liczba w kółku to liczba spotów w okolicy – kliknij, żeby przybliżyć. Kolor kółka to najczęstsza grupa.</p><div class="mbtns"><button class="btn" data-close>OK</button></div>`);
  $('#btnAdd').onclick = () => { S.addMode = !S.addMode; document.body.classList.toggle('addmode', S.addMode); $('#btnAdd').classList.toggle('acc', S.addMode); $('#addbar').hidden = !S.addMode; if(S.addMode){ toast('Kliknij na mapie miejsce nowego spotu'); if(innerWidth<900) setPanel('peek'); } };
  $('#addbar').onsubmit = e => { e.preventDefault(); addFromText($('#addLL').value); };
  $('#addLL').onpaste = () => setTimeout(()=>{ if(parseLL($('#addLL').value)) addFromText($('#addLL').value); }, 0);
  $('#modal').addEventListener('click', e => { if(e.target.id==='modal') closeModal(); });
  addEventListener('keydown', e => { if(e.key==='Escape'){ if(!$('#modal').hidden) closeModal(); else if(!$('#filters').hidden) toggleFilters(false); else if(S.cur) back(); } });
  addEventListener('hashchange', route);
  $('#brand').onclick = e => { e.preventDefault(); S.cur=null; history.replaceState(null,'',location.pathname); homeView(); setTab('list'); };
  setPanel(innerWidth<900 ? (store.panel||'half') : 'half');
}
function setPanel(st){ const p=$('#panel'); p.classList.remove('peek','half','full'); p.classList.add(st); if(!S.cur){store.panel=st; persist();} setTimeout(()=>S.map.invalidateSize(),300); }
function toggleFilters(open){ $('#filters').hidden = !open; $('#btnFilters').setAttribute('aria-expanded', open); if(!open) applyFilters(); }
function fitFiltered(){
  if(!S.filtered.length) return;
  let s=90,w=180,n=-90,e=-180; for(const r of S.filtered){ s=Math.min(s,r[R.LAT]); n=Math.max(n,r[R.LAT]); w=Math.min(w,r[R.LON]); e=Math.max(e,r[R.LON]); }
  S.map.fitBounds([[s,w],[n,e]], {padding:[30,30]});
}
function layerMenu(){
  modal(`<h2>Podkład mapy</h2><div class="layers">${Object.entries(LAYERS).map(([k,v])=>`<button class="btn ${store.layer===k?'on':''}" data-layer="${k}">${esc(v.name)}</button>`).join('')}</div>
  <p class="mute">Satelita przydaje się do szukania dachów, placów i wejść. Teren pokazuje skarpy i wzniesienia.</p><div class="mbtns"><button class="btn" data-close>Zamknij</button></div>`,
  b => { if(b.dataset.layer){ setLayer(b.dataset.layer); closeModal(); } });
}
function locate(silent){
  if(!navigator.geolocation){ toast('Przeglądarka nie udostępnia lokalizacji'); return; }
  navigator.geolocation.getCurrentPosition(p => {
    S.me = [p.coords.latitude, p.coords.longitude];
    if(S.meMarker) S.meMarker.remove();
    S.meMarker = L.marker(S.me, {icon:L.divIcon({className:'', html:'<div class="me-dot"></div>', iconSize:[16,16]}), interactive:false}).addTo(S.map);
    if(!silent) S.map.setView(S.me, 12);
    applyFilters();
  }, () => toast('Nie mam dostępu do lokalizacji'), {enableHighAccuracy:true, timeout:12000});
}

// ---------- modale ----------
function modal(html, onClick){
  $('#mbody').innerHTML = html; $('#modal').hidden = false;
  $('#mbody').onclick = e => { const b=e.target.closest('button'); if(!b) return; if(b.hasAttribute('data-close')) return closeModal(); onClick && onClick(b, e); };
  setTimeout(()=>$('#mbody').querySelector('input,textarea,select,button')?.focus(), 30);
}
function closeModal(){ $('#modal').hidden = true; $('#mbody').innerHTML=''; }
function prompt2(title, text){ modal(`<h2>${esc(title)}</h2><textarea readonly>${esc(text)}</textarea><div class="mbtns"><button class="btn" data-close>OK</button></div>`); }

// ---------- zakładki ----------
function setTab(t){
  S.tab = t;
  document.querySelectorAll('#tabs [data-tab]').forEach(b => b.setAttribute('aria-selected', b.dataset.tab===t));
  renderTab();
}
function renderTab(){
  if(S.cur) return;
  ({list:renderList, new:renderNew, mine:renderMine, boards:renderBoards, info:renderInfo})[S.tab]();
}
function cardHTML(r){
  const c = S.catByIdx[r[R.CAT]], g = S.groups[c.group];
  const st = store.st[r[R.ID]], stName = st && STATUSES.find(s=>s[0]===st)?.[1];
  const sc = r[R.SC]/10;
  const ph = r[R.PH];
  const dist = S.me ? ` · ${fmt1(km(S.me[0],S.me[1],r[R.LAT],r[R.LON]))} km` : '';
  return `<li class="card" tabindex="0" data-id="${esc(r[R.ID])}">
    <div class="thumb ${ph?'':'sat'}" style="${ph?`background-image:url('${esc(thumb(ph,330))}')`:satStyle(r[R.LAT],r[R.LON],17,96,72,2)}"><i class="dot" style="background:${g.color}"></i></div>
    <div><h3>${esc(r[R.NAME] || 'Bez nazwy')}</h3>
    <div class="meta">${esc(c.label)}<br>${esc(r[R.PLACE]||'')}${dist}</div>
    <div class="row"><span class="score ${sc>=8?'hi':''}" title="Ocena klipowości">${fmt1(sc)}</span>
    ${r[R.FL]&FL.NEW && r[R.AGE]<=30?'<span class="tag new">nowy</span>':''}
    ${stName?`<span class="tag st">${esc(stName)}</span>`:''}
    ${r[R.FL]&FL.PAID?'<span class="tag">płatne</span>':''}
    ${r[R.RISK]>=2?`<span class="tag">${RISK_TXT[r[R.RISK]].toLowerCase()}</span>`:''}
    ${store.rate[r[R.ID]]?`<span class="tag">ekipa ${'★'.repeat(store.rate[r[R.ID]])}</span>`:''}</div></div></li>`;
}
function bindCards(root){
  root.querySelectorAll('.card').forEach(el => {
    el.onclick = () => openSpot(el.dataset.id, true);
    el.onkeydown = e => { if(e.key==='Enter') openSpot(el.dataset.id, true); };
  });
}
function sortRows(arr){
  const c = S.map.getCenter(), ref = S.me || [c.lat, c.lng];
  const by = {
    score: (a,b) => b[R.SC]-a[R.SC],
    dist: (a,b) => km(ref[0],ref[1],a[R.LAT],a[R.LON]) - km(ref[0],ref[1],b[R.LAT],b[R.LON]),
    new: (a,b) => a[R.AGE]-b[R.AGE] || b[R.SC]-a[R.SC],
    name: (a,b) => (a[R.NAME]||'~').localeCompare(b[R.NAME]||'~','pl'),
  }[S.sort];
  return arr.slice().sort(by);
}
function renderList(){
  let arr = S.filtered;
  if(S.inView){ const b = S.map.getBounds(); arr = arr.filter(r => b.contains([r[R.LAT], r[R.LON]])); }
  arr = sortRows(arr);
  const v = $('#view');
  v.innerHTML = `<div class="lhead"><div class="stat"><b>${arr.length.toLocaleString('pl-PL')}</b> ${S.inView?'spotów w widoku mapy':'spotów'} · ${S.filtered.length.toLocaleString('pl-PL')} po filtrach</div>
    <label><input type="checkbox" id="inView" ${S.inView?'checked':''}> tylko w widoku</label>
    <button class="btn small" id="rnd" title="Losowy dobry spot ze zdjęciem">Losuj</button>
    <select id="sort" aria-label="Sortowanie"><option value="score">Najlepsze</option><option value="dist">Najbliżej</option><option value="new">Najnowsze</option><option value="name">Nazwa A–Z</option></select></div>
    ${arr.length?`<ul class="cards">${arr.slice(0,S.limit).map(cardHTML).join('')}</ul>${arr.length>S.limit?`<button class="btn more" id="more">Pokaż więcej (${(arr.length-S.limit).toLocaleString('pl-PL')})</button>`:''}`
    :`<p class="empty">Brak spotów ${S.inView?'w tym widoku. Oddal mapę albo odznacz „tylko w widoku”.':'dla tych filtrów.'}</p>`}`;
  $('#sort').value = S.sort;
  $('#sort').onchange = e => { S.sort=e.target.value; S.limit=60; renderList(); };
  $('#inView').onchange = e => { S.inView=e.target.checked; S.limit=60; renderList(); };
  const m = $('#more'); if(m) m.onclick = () => { S.limit += 80; renderList(); };
  $('#rnd').onclick = () => {
    const pool = arr.filter(r => (r[R.FL]&FL.PHOTO) && r[R.SC]>=65 && store.st[r[R.ID]]!=='nope');
    const src = pool.length ? pool : arr;
    if(src.length) openSpot(src[Math.floor(Math.random()*src.length)][R.ID], true);
  };
  bindCards(v);
}
function renderNew(){
  const meta = S.meta;
  const arr = S.all.filter(r => r[R.FL]&FL.NEW).sort((a,b)=>a[R.AGE]-b[R.AGE] || b[R.SC]-a[R.SC]);
  const since = S.prevSeen ? new Date(S.prevSeen) : null;
  const sinceN = since ? arr.filter(r => r[R.AGE] <= Math.floor((Date.now()-since)/864e5)).length : 0;
  const last = meta.last_scan ? new Date(meta.last_scan).toLocaleString('pl-PL',{dateStyle:'medium',timeStyle:'short'}) : '–';
  $('#view').innerHTML = `<div class="pad"><h2>Nowe spoty</h2>
    <p class="mute">Skaner sprawdza całą Polskę codziennie. Ostatni skan: <b>${esc(last)}</b>. Nowe w 7 dni: <b>${meta.new7}</b>, w 30 dni: <b>${meta.new30}</b>${since?`, od Twojej ostatniej wizyty: <b>${sinceN}</b>`:''}.</p>
    ${arr.length?'':`<p class="empty">Pierwszy skan był ${esc(new Date(meta.initial).toLocaleDateString('pl-PL'))} – wszystko, co wtedy znaleziono, jest w zakładce „Spoty”. Tutaj będą pojawiać się miejsca dodane później (nowe wpisy w OpenStreetMap, zgłoszenia ekipy).</p>`}</div>
    <ul class="cards">${arr.slice(0,200).map(cardHTML).join('')}</ul>`;
  bindCards($('#view'));
}
function renderMine(){
  const tabs = [...STATUSES, ['own','Własne'], ['notes','Z notatkami']];
  const t = S.mineTab;
  let arr;
  if(t==='own') arr = S.own;
  else if(t==='notes') arr = S.all.filter(r => store.notes[r[R.ID]] || store.rate[r[R.ID]]);
  else arr = Object.entries(store.st).filter(([,v])=>v===t).map(([k])=>S.byId.get(k)).filter(Boolean);
  const counts = Object.fromEntries(tabs.map(([k])=>[k, k==='own'?S.own.length : k==='notes'? Object.keys({...store.notes,...store.rate}).length : Object.values(store.st).filter(v=>v===k).length]));
  $('#view').innerHTML = `<div class="pad"><div class="chips">${tabs.map(([k,n])=>`<button class="chip ${k===t?'on':''}" data-mt="${k}">${esc(n)} <small>${counts[k]}</small></button>`).join('')}</div>
    <p class="mute" style="margin-top:10px">Statusy, oceny i notatki zapisują się na tym urządzeniu. Żeby zgrać je z ekipą, użyj eksportu i importu w zakładce Info.</p></div>
    ${arr.length?`<ul class="cards">${sortRows(arr).map(cardHTML).join('')}</ul>`:`<p class="empty">Pusto. Otwórz spot i ustaw status, np. „Do sprawdzenia”.${t==='own'?' Własne spoty dodasz przyciskiem „+ Dodaj spot” na mapie.':''}</p>`}
    ${t==='own'?'<div class="pad"><div class="links"><a href="#" id="impGeo2">Wczytaj mapę (KML, KMZ, GPX, GeoJSON, CSV)</a></div></div>':''}`;
  $('#view').querySelectorAll('[data-mt]').forEach(b => b.onclick = () => { S.mineTab=b.dataset.mt; renderMine(); });
  const ig = $('#impGeo2'); if(ig) ig.onclick = e => { e.preventDefault(); importGeoDialog(); };
  bindCards($('#view'));
}

// ---------- plany (moodboardy) ----------
function boardRoute(bd){
  const pts = bd.spots.map(id=>S.byId.get(id)).filter(Boolean).slice(0,10);
  if(!pts.length) return '';
  return 'https://www.google.com/maps/dir/' + pts.map(r=>r[R.LAT]+','+r[R.LON]).join('/');
}
function boardShare(bd){
  const json = JSON.stringify({n:bd.name, s:bd.spots, d:bd.date||''});
  const b64 = btoa(unescape(enc(json))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
  return location.origin + location.pathname + '#b/' + b64;
}
function pathKm(arr){ let t=0; for(let i=1;i<arr.length;i++) t+=km(arr[i-1][R.LAT],arr[i-1][R.LON],arr[i][R.LAT],arr[i][R.LON]); return t; }
// najbliższy sąsiad + 2-opt (trasa otwarta; start = moja lokalizacja albo pierwszy spot)
function optimizeOrder(pts, me){
  const D = (a,b) => km(a[R.LAT],a[R.LON],b[R.LAT],b[R.LON]);
  const rem = pts.slice(), route = [];
  if(!me) route.push(rem.shift());
  while(rem.length){
    const last = route[route.length-1];
    let bi = 0, bd = Infinity;
    rem.forEach((p,i) => { const d = last ? D(last,p) : km(me[0],me[1],p[R.LAT],p[R.LON]); if(d<bd){ bd=d; bi=i; } });
    route.push(rem.splice(bi,1)[0]);
  }
  for(let it=0, imp=true; imp && it<60; it++){
    imp = false;
    for(let i=0;i<route.length-2;i++) for(let j=i+2;j<route.length;j++){
      const a=route[i], b=route[i+1], c=route[j], d=route[j+1];
      if(D(a,c) + (d?D(b,d):0) < D(a,b) + (d?D(c,d):0) - 1e-9){ route.splice(i+1, j-i, ...route.slice(i+1, j+1).reverse()); imp = true; }
    }
  }
  return route;
}
// arkusz zdjęciowy: osobne okno do druku / zapisu PDF
async function callSheet(bd, arr){
  const w = window.open('', '_blank');
  if(!w){ toast('Przeglądarka zablokowała nowe okno'); return; }
  w.document.write('<p style="font:16px sans-serif">Przygotowuję arkusz…</p>');
  const date = bd.date ? new Date(bd.date+'T12:00:00') : new Date();
  const dIso = localISO(date);
  const dets = await Promise.all(arr.map(getDetail));
  const wx = await Promise.all(arr.map(async r => {
    try{
      const u = `https://api.open-meteo.com/v1/forecast?latitude=${r[R.LAT]}&longitude=${r[R.LON]}&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max&timezone=Europe%2FWarsaw&forecast_days=16`;
      const d = (await (await fetch(u)).json()).daily; const i = d.time.indexOf(dIso);
      return i<0 ? '' : `${WMO(d.weather_code[i])}, ${Math.round(d.temperature_2m_min[i])}–${Math.round(d.temperature_2m_max[i])}°C, deszcz ${d.precipitation_probability_max[i]??0}%, wiatr ${Math.round(d.wind_speed_10m_max[i])} km/h`;
    }catch{ return ''; }
  }));
  const rows = arr.map((r, i) => {
    const d = dets[i], c = S.catByIdx[r[R.CAT]], t = SunCalc.getTimes(date, r[R.LAT], r[R.LON]);
    const ll = r[R.LAT].toFixed(6)+', '+r[R.LON].toFixed(6);
    const legal = S.meta.legal[S.meta.legal_order[r[R.LEGAL]]];
    const con = (d.contacts||[]).map(([k,v])=>esc(v)).join(' · ');
    const note = store.notes[r[R.ID]];
    return `<section><h2>${i+1}. ${esc(r[R.NAME]||c.label)}</h2>
      <p class="m">${esc(c.label)} · ${esc(r[R.PLACE]||'')}${d.addr?' · '+esc(d.addr):''}</p>
      <table>
        <tr><th>Współrzędne</th><td>${ll} · <a href="https://www.google.com/maps/search/?api=1&query=${enc(ll)}">mapa</a></td></tr>
        <tr><th>Światło</th><td>wschód ${hm(t.sunrise)} · złota ${hm(t.goldenHour)}–${hm(t.sunset)} · zachód ${hm(t.sunset)} · niebieska do ${hm(t.dusk)}</td></tr>
        ${wx[i]?`<tr><th>Prognoza</th><td>${esc(wx[i])}</td></tr>`:''}
        <tr><th>Status</th><td>${esc(legal?.t||'')} · ${esc(RISK_TXT[r[R.RISK]]||'')}${d.drone?.txt?' · dron: '+esc(d.drone.txt):''}</td></tr>
        ${con?`<tr><th>Kontakt</th><td>${con}</td></tr>`:''}
        ${(d.warn||[]).length?`<tr><th>Uwaga</th><td>${d.warn.map(esc).join(' · ')}</td></tr>`:''}
        ${note?`<tr><th>Notatka</th><td>${esc(note)}</td></tr>`:''}
      </table></section>`;
  }).join('');
  const total = arr.length>1 ? ` · trasa ok. ${fmt1(pathKm(arr))} km w linii prostej` : '';
  w.document.open();
  w.document.write(`<!DOCTYPE html><html lang="pl"><head><meta charset="utf-8"><title>${esc(bd.name)} – arkusz zdjęciowy</title>
    <style>body{font:13px/1.45 system-ui,sans-serif;color:#111;max-width:820px;margin:24px auto;padding:0 16px}h1{font-size:22px;margin:0}h2{font-size:16px;margin:18px 0 2px}
    .m{color:#555;margin:0 0 6px}table{border-collapse:collapse;width:100%}th{text-align:left;width:110px;color:#555;font-weight:600;vertical-align:top;padding:2px 8px 2px 0}td{padding:2px 0}
    section{border-top:1px solid #ccc;padding-top:4px;break-inside:avoid}a{color:#b33b00}.bar{margin:12px 0}button{font:inherit;padding:6px 14px}@media print{.bar{display:none}}</style></head>
    <body><h1>${esc(bd.name)}</h1><p class="m">Dzień zdjęć: ${date.toLocaleDateString('pl-PL',{weekday:'long',day:'numeric',month:'long',year:'numeric'})} · ${arr.length} spotów${total}</p>
    <div class="bar"><button onclick="print()">Drukuj / zapisz PDF</button> <a href="${esc(boardRoute(bd))}">Trasa w Google Maps</a></div>
    ${rows}<p class="m" style="margin-top:20px">SpotHunter · dane: OpenStreetMap, Wikimedia, Open-Meteo. Legalność i dron – orientacyjnie, sprawdź przed zdjęciami.</p></body></html>`);
  w.document.close();
}
function downloadKML(bd, arr){
  const x = v => String(v??'').replace(/[<>&'"]/g, ch => ({'<':'&lt;','>':'&gt;','&':'&amp;',"'":'&apos;','"':'&quot;'}[ch]));
  const pm = arr.map((r, i) => { const c = S.catByIdx[r[R.CAT]]; const note = store.notes[r[R.ID]] || '';
    const url = location.origin + location.pathname + '#s/' + enc(r[R.ID]);
    return `<Placemark><name>${x((i+1)+'. '+(r[R.NAME]||c.label))}</name><description>${x(c.label+(r[R.PLACE]?' · '+r[R.PLACE]:'')+(note?'\n'+note:'')+'\n'+url)}</description><Point><coordinates>${r[R.LON]},${r[R.LAT]},0</coordinates></Point></Placemark>`; }).join('\n');
  const kml = `<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>${x(bd.name)}</name>\n${pm}\n</Document></kml>\n`;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([kml], {type:'application/vnd.google-earth.kml+xml'}));
  a.download = (bd.name.replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '') || 'plan') + '.kml';
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  toast('KML pobrany – zaimportuj w Google My Maps lub Organic Maps');
}
function renderBoards(){
  const v = $('#view');
  if(S.board){
    const bd = store.boards.find(b=>b.id===S.board);
    if(!bd){ S.board=null; return renderBoards(); }
    const arr = bd.spots.map(id=>S.byId.get(id)).filter(Boolean);
    v.innerHTML = `<div class="pad"><button class="btn small" id="bBack">← Wszystkie plany</button>
      <h2>${esc(bd.name)}</h2>
      <label class="mute">Data zdjęć <input type="date" id="bDate" value="${esc(bd.date||'')}"></label>
      <div class="links" style="margin-top:10px">
        ${arr.length?`<a href="${esc(boardRoute(bd))}" target="_blank" rel="noopener">Trasa w Google Maps</a>`:''}
        ${arr.length>2?'<a href="#" id="bOpt">Ułóż trasę (najkrócej)</a>':''}${arr.length?'<a href="#" id="bSheet">Arkusz zdjęciowy (druk / PDF)</a><a href="#" id="bKml" title="Google My Maps, Google Earth, Organic Maps, Mapy.com">Pobierz KML</a>':''}
        <a href="#" id="bShow">Pokaż na mapie</a><a href="#" id="bShare">Udostępnij link ekipie</a><a href="#" id="bRen">Zmień nazwę</a><a href="#" id="bDel">Usuń plan</a></div>
      ${arr.length>1?`<p class="mute">Trasa: ok. ${fmt1(pathKm(arr))} km w linii prostej (drogą zwykle 1,3–1,5×).</p>`:''}
      ${arr.length>10?'<p class="mute">Google Maps przyjmuje do 10 punktów trasy – bierzemy pierwsze 10.</p>':''}</div>
      ${arr.length?`<ol class="cards bitems">${arr.map(cardHTML).join('')}</ol>`:'<p class="empty">Plan jest pusty. Otwórz spot i kliknij „Do planu”.</p>'}`;
    v.querySelectorAll('.bitems .card').forEach((el, i) => {
      const ctl = document.createElement('div'); ctl.className = 'bctl';
      ctl.innerHTML = `<b>${i+1}</b><button data-mv="-1" aria-label="Wyżej" ${i?'':'disabled'}>↑</button><button data-mv="1" aria-label="Niżej" ${i<arr.length-1?'':'disabled'}>↓</button><button data-rm aria-label="Usuń z planu">✕</button>`;
      ctl.onclick = e => { e.stopPropagation(); const b = e.target.closest('button'); if(!b) return;
        const sid = el.dataset.id, j = bd.spots.indexOf(sid);
        if(b.hasAttribute('data-rm')) bd.spots.splice(j, 1);
        else { const k = j + +b.dataset.mv; if(k<0 || k>=bd.spots.length) return; [bd.spots[j], bd.spots[k]] = [bd.spots[k], bd.spots[j]]; }
        persist(); renderBoards(); };
      el.prepend(ctl);
    });
    if($('#bOpt')) $('#bOpt').onclick = e => { e.preventDefault(); const before = pathKm(arr);
      const opt = optimizeOrder(arr, S.me); bd.spots = opt.map(r=>r[R.ID]).concat(bd.spots.filter(id=>!S.byId.get(id))); persist(); renderBoards();
      toast(S.me ? 'Trasa od Twojej lokalizacji' : `Trasa: ${fmt1(before)} → ${fmt1(pathKm(opt))} km`); };
    if($('#bSheet')) $('#bSheet').onclick = e => { e.preventDefault(); callSheet(bd, arr); };
    if($('#bKml')) $('#bKml').onclick = e => { e.preventDefault(); downloadKML(bd, arr); };
    $('#bBack').onclick = () => { S.board=null; renderBoards(); };
    $('#bDate').onchange = e => { bd.date = e.target.value; persist(); };
    $('#bShow').onclick = e => { e.preventDefault(); if(!arr.length) return; S.map.fitBounds(arr.map(r=>[r[R.LAT],r[R.LON]]), {padding:[40,40], maxZoom:15}); if(innerWidth<900) setPanel('peek'); };
    $('#bShare').onclick = e => { e.preventDefault(); copy(boardShare(bd), 'Link do planu skopiowany'); };
    $('#bRen').onclick = e => { e.preventDefault(); askText('Nazwa planu', bd.name, n => { bd.name=n; persist(); renderBoards(); }); };
    $('#bDel').onclick = e => { e.preventDefault(); modal(`<h2>Usunąć plan „${esc(bd.name)}”?</h2><p class="mute">Spoty zostają, znika tylko plan.</p><div class="mbtns"><button class="btn" data-close>Anuluj</button><button class="btn acc" data-del>Usuń</button></div>`, b => { if(b.hasAttribute('data-del')){ store.boards = store.boards.filter(x=>x!==bd); persist(); S.board=null; closeModal(); renderBoards(); } }); };
    bindCards(v);
    return;
  }
  v.innerHTML = `<div class="pad"><h2>Plany zdjęciowe</h2>
    <p class="mute">Zbieraj spoty pod konkretny klip, ustaw datę, wyznacz trasę i wyślij ekipie link.</p>
    <button class="btn acc" id="bNew">+ Nowy plan</button>
    ${store.boards.map(bd=>`<div class="board"><h3>${esc(bd.name)}</h3><div class="mute">${bd.spots.length} spotów${bd.date?' · '+esc(new Date(bd.date).toLocaleDateString('pl-PL')):''}</div>
      <div class="links"><a href="#" data-open="${esc(bd.id)}">Otwórz</a>${bd.spots.length?`<a href="${esc(boardRoute(bd))}" target="_blank" rel="noopener">Trasa</a>`:''}</div></div>`).join('') || '<p class="empty">Nie masz jeszcze planów.</p>'}</div>`;
  $('#bNew').onclick = () => askText('Nazwa planu (np. „Klip – nocka Praga”)', '', n => { store.boards.unshift({id:'b'+Date.now().toString(36), name:n, spots:[], created:Date.now()}); persist(); renderBoards(); });
  v.querySelectorAll('[data-open]').forEach(a => a.onclick = e => { e.preventDefault(); S.board=a.dataset.open; renderBoards(); });
}
function askText(title, val, cb){
  modal(`<h2>${esc(title)}</h2><label>Nazwa<input id="askv" value="${esc(val)}" maxlength="80"></label><div class="mbtns"><button class="btn" data-close>Anuluj</button><button class="btn acc" data-ok>Zapisz</button></div>`,
    b => { if(b.hasAttribute('data-ok')){ const v=$('#askv').value.trim(); if(v){ closeModal(); cb(v); } } });
  $('#askv').onkeydown = e => { if(e.key==='Enter'){ const v=e.target.value.trim(); if(v){ closeModal(); cb(v);} } };
}
function addToBoard(id){
  modal(`<h2>Dodaj do planu</h2>${store.boards.length?`<div class="layers">${store.boards.map(b=>`<button class="btn" data-b="${esc(b.id)}">${esc(b.name)} ${b.spots.includes(id)?'✓':''}</button>`).join('')}</div>`:'<p class="mute">Nie masz jeszcze planów.</p>'}
    <div class="mbtns"><button class="btn" data-close>Zamknij</button><button class="btn acc" data-newb>+ Nowy plan</button></div>`,
    b => {
      if(b.dataset.b){ const bd=store.boards.find(x=>x.id===b.dataset.b); if(!bd.spots.includes(id)){ bd.spots.push(id); toast('Dodano do „'+bd.name+'”'); } else { bd.spots=bd.spots.filter(x=>x!==id); toast('Usunięto z planu'); } persist(); closeModal(); }
      else if(b.hasAttribute('data-newb')){ closeModal(); askText('Nazwa nowego planu', '', n => { store.boards.unshift({id:'b'+Date.now().toString(36), name:n, spots:[id], created:Date.now()}); persist(); toast('Utworzono plan „'+n+'”'); }); }
    });
}

// ---------- info ----------
function renderInfo(){
  const m = S.meta;
  const gcount = m.groups.map(g => [g, S.cats.filter(c=>c.group===g.id).reduce((a,c)=>a+c.n,0)]);
  const max = Math.max(...gcount.map(x=>x[1]));
  const last = m.last_scan ? new Date(m.last_scan).toLocaleString('pl-PL',{dateStyle:'medium',timeStyle:'short'}) : '–';
  const photos = S.rows.filter(r=>r[R.FL]&FL.PHOTO).length;
  $('#view').innerHTML = `<div class="pad">
    <div class="big">${m.total.toLocaleString('pl-PL')}</div><p class="mute">spotów w całej Polsce · ostatni skan ${esc(last)}</p>
    <div class="stats"><div><b>${photos.toLocaleString('pl-PL')}</b><br><span>ze zdjęciami</span></div><div><b>${m.new7}</b><br><span>nowych w 7 dni</span></div><div><b>${S.cats.length}</b><br><span>kategorii</span></div></div>
    <div class="bars">${gcount.map(([g,n])=>`<div class="b"><span>${esc(g.name)}</span><span><i style="width:${(n/max*100).toFixed(1)}%;background:${g.color}"></i></span><span>${n.toLocaleString('pl-PL')}</span></div>`).join('')}</div>

    <h3>Na telefon</h3>
    <p><b>iPhone (Safari):</b> Udostępnij → „Do ekranu początkowego”. <b>Android (Chrome):</b> menu ⋮ → „Zainstaluj aplikację”. Odwiedzone spoty działają też offline.</p>
    <h3>Szybki start</h3>
    <ul>
      <li>Przesuń mapę albo wpisz miasto w wyszukiwarkę. Lista po lewej (na telefonie na dole) pokazuje najlepsze spoty w widoku.</li>
      <li><b>Filtry:</b> wybierz kategorie, klimat (beton, PRL, noc…), koszt, ryzyko, województwo albo promień od siebie.</li>
      <li>W karcie spotu masz nawigację, Street View, zdjęcia i satelitę, legalność, bezpieczeństwo, drona, złotą godzinę, pogodę, działkę i właściciela, kontakt, opinie i spoty w pobliżu.</li>
      <li>Ustaw status (Do sprawdzenia, Byłem, Nagrane…), oceń i dopisz notatkę. Zbieraj spoty w <b>Plany</b> i wysyłaj ekipie link.</li>
      <li>Nie ma spotu na mapie? <b>+ Dodaj spot</b>, kliknij miejsce, a potem możesz go zgłosić do wspólnej bazy.</li>
    </ul>
    <h3>Jak to działa</h3>
    <p>Codziennie automat pobiera świeży zrzut OpenStreetMap całej Polski i wyłapuje miejsca pasujące do 52 typów: opuszczone fabryki, szpitale, dworce, kościoły, pałace i jednostki wojskowe, bunkry, forty, wieże ciśnień, chłodnie kominowe, brutalizm i PRL, parkingi wielopoziomowe, wieżowce, murale, skateparki, tunele, zalane kamieniołomy, wydmy, jaskinie, kluby, studia, sale eventowe, tory kartingowe i więcej. Do tego z Wikidaty dochodzą nieczynne stacje kolejowe, ruiny i opuszczone obiekty, których nie ma w OpenStreetMap, a z Wikimedia Commons (otwarta biblioteka zdjęć) – opuszczone miejsca i ruiny sfotografowane przez ludzi, od razu ze zdjęciami. Potem dociąga zdjęcia z Wikimedia Commons, opisy z Wikipedii i dane z Wikidata, liczy ocenę „klipowości”, ryzyko, status prawny i strefy dronowe.</p>
    <p class="mute">Ocena klipowości (1–10) to wynik reguł: typ miejsca, rozmiar, zdjęcia, wpis w Wikipedii, zabytek, nazwa. To podpowiedź, nie wyrocznia. Najlepiej sprawdzić miejsce na zdjęciach i w Street View.</p>

    <h3>Ekipa: eksport i import</h3>
    <p>Statusy, oceny, notatki, plany i własne spoty są zapisane na tym telefonie. Żeby się wymienić: jedna osoba eksportuje, druga importuje (dane się łączą, nic nie znika). Plany możesz też wysyłać linkiem.</p>
    <div class="links"><a href="#" id="exp">Eksportuj (kopiuj)</a><a href="#" id="expf">Pobierz plik</a><a href="#" id="imp">Importuj</a></div>

    <h3>Portale urbexowe</h3>
    <p>Tych baz nie kopiujemy do aplikacji: zdjęcia, opisy i zbiory lokacji należą do autorów i portali (prawo autorskie, ochrona baz danych, regulaminy). W karcie każdego opuszczonego spotu są przyciski, które od razu szukają go na tych portalach. Zamiast tego aplikacja bierze opuszczone miejsca z Wikimedia Commons – tam fotografowie sami udostępniają zdjęcia na wolnych licencjach.</p>
    <ul class="plist">${PORTALS.map(([n,u,t])=>`<li><a href="${u}" target="_blank" rel="noopener">${esc(n)}</a> <span class="mute">${esc(t)}</span></li>`).join('')}</ul>
    <p>Pojedyncze miejsce, które znalazłeś na portalu albo w sieci, dodasz przez „+ Dodaj spot”: kliknij na mapie albo wklej link z Google Maps lub współrzędne. Masz własną mapę miejscówek (Google My Maps, mapa od ekipy, plik z GPS)? Wczytaj ją, a punkty staną się Twoimi spotami.</p>
    <div class="links"><a href="#" id="impGeo">Wczytaj mapę: KML, KMZ, GPX, GeoJSON, CSV</a></div>

    <h3>Prawo i zgody – w skrócie</h3>
    <ul>
      <li><b>Przestrzeń publiczna:</b> kręcenie z ręki zwykle bez formalności. Statywy, światła, zajęcie chodnika lub jezdni w Warszawie wymagają zezwolenia zarządcy drogi: <a href="https://warszawa19115.pl/-/zdm-wydanie-zezwolenia-na-zajecie-pasa-drogi-dla-potrzeb-zorganizowania-imprezy-wystawy-lub-realizacji-zdjec" target="_blank" rel="noopener">ZDM (19115)</a>, a dla dróg gminnych <a href="https://warszawa19115.pl/-/wydanie-zezwolenia-na-zajecie-pasa-drogi-dla-potrzeb-zorganizowania-imprezy-wystawy-lub-realizacji-zdjec%C4%87" target="_blank" rel="noopener">ZTP</a>.</li>
      <li><b>Pustostany i fabryki:</b> to prawie zawsze czyjaś własność. Wejście na ogrodzony teren bez zgody jest karalne (art. 193 KK). W karcie spotu jest przycisk do sprawdzenia działki i gminy, od tego zaczyna się szukanie właściciela.</li>
      <li><b>Teren kolejowy, wojskowy, kopalnie:</b> tylko za zgodą zarządcy. Na czynne tory nie wchodzimy.</li>
      <li><b>Drony:</b> zawsze sprawdź <a href="https://dronemap.pansa.pl/" target="_blank" rel="noopener">DroneMap PAŻP</a>. W parkach narodowych i strefach lotnisk obowiązują zakazy i zgody.</li>
    </ul>
    <h3>Komisje filmowe (pomagają z lokacjami i zgodami)</h3>
    <div class="links"><a href="https://mwfc.pl/" target="_blank" rel="noopener">Mazovia Warsaw Film Commission</a><a href="https://ec1lodz.pl/lodz-film-commission/intro/guide" target="_blank" rel="noopener">Łódź Film Commission</a><a href="https://film-commission.pl/" target="_blank" rel="noopener">Kraków Film Commission</a><a href="https://www.google.com/search?q=film+commission+Polska+lokacje" target="_blank" rel="noopener">Inne regiony</a></div>
    <h3>Bezpieczeństwo na urbexie</h3>
    <ul><li>Nigdy sam, zawsze ktoś wie, gdzie jesteś.</li><li>Czołówka, rękawice, mocne buty, apteczka, naładowany telefon.</li><li>Nie wchodzisz na stropy i schody, których nie widzisz. Unikaj piwnic z wodą.</li><li>Azbest (płyty eternitu, izolacje): nie kruszysz, nie wdychasz pyłu.</li><li>Ochrona albo właściciel każe wyjść? Wychodzisz.</li></ul>
    <h3>Źródła i licencje</h3>
    <p class="src">Dane miejsc: © współtwórcy OpenStreetMap (ODbL), zrzut przez Geofabrik, oraz Wikidata (CC0). Opuszczone miejsca i zdjęcia: Wikimedia Commons (autor i licencja przy każdym zdjęciu). Opisy: Wikipedia (CC BY-SA). Pogoda: Open-Meteo. Działki: GUGiK ULDK. Adresy: Nominatim. Podkłady: CARTO, OSM, Esri, OpenTopoMap. Opinii z Google nie kopiujemy (zakazuje tego regulamin Google), ale każdy spot ma do nich bezpośredni link.</p>
    <p class="src">Dane z mapy mogą być nieaktualne: budynek mógł zostać wyburzony albo zabezpieczony. Status prawny i ryzyko są orientacyjne.</p>
  </div>`;
  $('#exp').onclick = e => { e.preventDefault(); copy(exportData(), 'Dane skopiowane – wyślij je ekipie'); };
  $('#expf').onclick = e => { e.preventDefault(); const a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([exportData()],{type:'application/json'})); a.download='spothunter-'+localISO(new Date())+'.json'; a.click(); };
  $('#imp').onclick = e => { e.preventDefault(); importDialog(); };
  $('#impGeo').onclick = e => { e.preventDefault(); importGeoDialog(); };
}
function exportData(){ const {seen, layer, panel, ...d} = store; return JSON.stringify({app:'spothunter', v:1, ...d}); }
function importDialog(){
  modal(`<h2>Import danych ekipy</h2><p class="mute">Wklej tekst z eksportu albo wybierz plik. Dane zostaną połączone z Twoimi.</p>
    <textarea id="impt" placeholder='{"app":"spothunter",…}'></textarea><label>albo plik <input type="file" id="impf" accept=".json,application/json"></label>
    <div class="mbtns"><button class="btn" data-close>Anuluj</button><button class="btn acc" data-imp>Importuj</button></div>`,
    async b => { if(!b.hasAttribute('data-imp')) return;
      let txt = $('#impt').value.trim(); const f = $('#impf').files[0]; if(!txt && f) txt = await f.text();
      try{ const n = mergeImport(JSON.parse(txt)); closeModal(); toast(`Zaimportowano: ${n}`); buildOwnRows(); applyFilters(); }catch(err){ toast('To nie wygląda na eksport SpotHuntera'); } });
}
function mergeImport(d){
  if(d.app!=='spothunter') throw new Error('bad');
  let n=0;
  for(const [k,v] of Object.entries(d.st||{})) if(!store.st[k]){ store.st[k]=v; n++; }
  for(const [k,v] of Object.entries(d.rate||{})) if(!store.rate[k]){ store.rate[k]=v; n++; }
  for(const [k,v] of Object.entries(d.notes||{})){ if(!store.notes[k]){ store.notes[k]=v; n++; } else if(!store.notes[k].includes(v)){ store.notes[k]+='\n— '+v; n++; } }
  for(const b of d.boards||[]){ const ex=store.boards.find(x=>x.id===b.id); if(!ex){ store.boards.push(b); n++; } else { ex.spots=[...new Set([...ex.spots,...b.spots])]; } }
  for(const o of d.own||[]) if(!store.own.find(x=>x.id===o.id)){ store.own.push(o); n++; }
  persist(); return n;
}

// ---------- import map (KML, KMZ, GPX, GeoJSON, CSV) ----------
function importGeoDialog(){
  modal(`<h2>Wczytaj mapę</h2>
    <p class="mute">Punkty z pliku staną się Twoimi spotami (zapisane na tym urządzeniu, możesz je potem zgłosić do wspólnej bazy). Google My Maps: menu ⋮ → „Eksportuj do KML/KMZ”.</p>
    <label>Plik<input type="file" id="gFile" accept=".kml,.kmz,.gpx,.geojson,.json,.csv,.txt"></label>
    <label>Kategoria dla wszystkich punktów<select id="gCat">${S.meta.groups.map(g=>`<optgroup label="${esc(g.name)}">${S.cats.filter(c=>c.group===g.id).map(c=>`<option value="${c.id}" ${c.id==='abandoned_building'?'selected':''}>${esc(c.label)}</option>`).join('')}</optgroup>`).join('')}</select></label>
    <p id="gInfo" class="mute"></p>
    <div class="mbtns"><button class="btn" data-close>Anuluj</button><button class="btn acc" data-imp>Wczytaj</button></div>`,
    async b => { if(!b.hasAttribute('data-imp')) return;
      const f = $('#gFile').files[0]; if(!f){ $('#gInfo').textContent = 'Wybierz plik.'; return; }
      try{
        const pts = await parseGeoFile(f);
        if(!pts.length){ $('#gInfo').textContent = 'Nie znalazłem w pliku żadnych punktów ze współrzędnymi.'; return; }
        const n = addImported(pts, $('#gCat').value, f.name);
        closeModal(); buildOwnRows(); applyFilters(); toast(`Wczytano ${n} z ${pts.length} punktów`);
        if(n){ S.mineTab='own'; setTab('mine'); const b = L.latLngBounds(pts.map(p=>[p.lat,p.lon])); S.map.fitBounds(b.pad(0.1), {maxZoom:14}); }
      }catch(err){ console.warn(err); $('#gInfo').textContent = 'Nie udało się odczytać pliku: ' + (err.message||err); }
    });
}
async function parseGeoFile(f){
  const ext = f.name.toLowerCase().split('.').pop();
  if(ext==='kmz') return parseKML(await unzipFirst(await f.arrayBuffer(), /\.kml$/i));
  const txt = await f.text();
  if(ext==='kml' || /^\s*<\?xml[^>]*>\s*<kml|<kml[\s>]/i.test(txt.slice(0,400))) return parseKML(txt);
  if(ext==='gpx' || /<gpx[\s>]/i.test(txt.slice(0,600))) return parseGPX(txt);
  if(ext==='geojson' || ext==='json' || /^\s*[{[]/.test(txt)) return parseGeoJSON(JSON.parse(txt));
  return parseCSV(txt);
}
const okLL = (lat, lon) => isFinite(lat) && isFinite(lon) && Math.abs(lat)<=90 && Math.abs(lon)<=180 && (lat||lon);
const clip = (t, n) => (t||'').replace(/\s+/g,' ').trim().slice(0, n);
function centerOf(coords){ // [[lon,lat],…] → środek
  const p = coords.filter(c=>okLL(c[1],c[0])); if(!p.length) return null;
  return [p.reduce((a,c)=>a+c[0],0)/p.length, p.reduce((a,c)=>a+c[1],0)/p.length];
}
function parseKML(txt){
  const doc = new DOMParser().parseFromString(txt, 'text/xml');
  if(doc.querySelector('parsererror')) throw new Error('uszkodzony plik KML');
  const out = [];
  for(const pm of doc.getElementsByTagName('Placemark')){
    const cs = [...pm.getElementsByTagName('coordinates')].flatMap(c => c.textContent.trim().split(/\s+/).map(x=>x.split(',').map(Number)));
    const c = pm.getElementsByTagName('Point').length ? cs[0] : centerOf(cs);
    if(!c || !okLL(c[1], c[0])) continue;
    const g = t => pm.getElementsByTagName(t)[0]?.textContent || '';
    out.push({lat:c[1], lon:c[0], name:clip(g('name'),80), note:clip(plainText(g('description')),600)});
  }
  return out;
}
function parseGPX(txt){
  const doc = new DOMParser().parseFromString(txt, 'text/xml');
  if(doc.querySelector('parsererror')) throw new Error('uszkodzony plik GPX');
  return [...doc.getElementsByTagName('wpt')].map(w => ({lat:+w.getAttribute('lat'), lon:+w.getAttribute('lon'),
    name:clip(w.getElementsByTagName('name')[0]?.textContent,80), note:clip(plainText(w.getElementsByTagName('desc')[0]?.textContent||w.getElementsByTagName('cmt')[0]?.textContent||''),600)}))
    .filter(p=>okLL(p.lat,p.lon));
}
function parseGeoJSON(j){
  const feats = j.type==='FeatureCollection' ? j.features : j.type==='Feature' ? [j] : Array.isArray(j) ? j : [];
  const flat = g => !g ? [] : g.type==='Point' ? [g.coordinates] : g.type==='GeometryCollection' ? g.geometries.flatMap(flat) : JSON.stringify(g.coordinates).match(/-?\d+(\.\d+)?,-?\d+(\.\d+)?/g)?.map(x=>x.split(',').map(Number)) || [];
  const out = [];
  for(const f of feats){
    const cs = flat(f.geometry); const c = f.geometry?.type==='Point' ? cs[0] : centerOf(cs);
    if(!c || !okLL(c[1], c[0])) continue;
    const p = f.properties || {};
    out.push({lat:c[1], lon:c[0], name:clip(p.name||p.Name||p.title||p.Title||p.nazwa||(p.location&&p.location.name)||'',80),
      note:clip(plainText(String(p.description||p.desc||p.opis||p.address||(p.location&&p.location.address)||'')),600)});
  }
  return out;
}
function parseCSV(txt){
  const lines = txt.replace(/^\uFEFF/,'').split(/\r?\n/).filter(l=>l.trim());
  if(!lines.length) return [];
  const sep = [';','\t',','].map(d=>[d, lines[0].split(d).length]).sort((a,b)=>b[1]-a[1])[0][0];
  const split = l => { const out=[]; let cur='', q=false; for(const ch of l){ if(ch==='"') q=!q; else if(ch===sep && !q){ out.push(cur); cur=''; } else cur+=ch; } out.push(cur); return out.map(x=>x.trim()); };
  const head = split(lines[0]).map(h=>h.toLowerCase());
  const col = re => head.findIndex(h=>re.test(h));
  let iLat = col(/^(lat|latitude|szer|y$)/), iLon = col(/^(lon|lng|long|longitude|dług|dlug|x$)/);
  const iName = col(/^(name|nazwa|title|tytuł|tytul)/), iNote = col(/^(desc|opis|note|notatka|comment)/), iUrl = col(/url|link|google/);
  const rows = (iLat>=0 || iName>=0 || iUrl>=0) ? lines.slice(1) : lines;
  const out = [];
  for(const l of rows){
    const v = split(l); let lat = +String(v[iLat]??'').replace(',','.'), lon = +String(v[iLon]??'').replace(',','.');
    if(!okLL(lat, lon)){ const m = l.match(/(-?\d{1,2}\.\d{3,})\s*[, ]\s*(-?\d{1,3}\.\d{3,})/); if(m){ lat=+m[1]; lon=+m[2]; } }
    if(!okLL(lat, lon)) continue;
    out.push({lat, lon, name:clip(iName>=0?v[iName]:'',80), note:clip(iNote>=0?v[iNote]:'',600)});
  }
  return out;
}
async function unzipFirst(buf, re){ // minimalny czytnik ZIP (KMZ) – bez bibliotek
  const dv = new DataView(buf); let e = buf.byteLength - 22;
  while(e >= 0 && dv.getUint32(e, true) !== 0x06054b50) e--;
  if(e < 0) throw new Error('to nie jest plik KMZ');
  let p = dv.getUint32(e + 16, true); const n = dv.getUint16(e + 10, true);
  for(let i = 0; i < n; i++){
    const method = dv.getUint16(p + 10, true), size = dv.getUint32(p + 20, true), nl = dv.getUint16(p + 28, true),
          xl = dv.getUint16(p + 30, true), cl = dv.getUint16(p + 32, true), off = dv.getUint32(p + 42, true);
    const name = new TextDecoder().decode(new Uint8Array(buf, p + 46, nl));
    p += 46 + nl + xl + cl;
    if(!re.test(name)) continue;
    const start = off + 30 + dv.getUint16(off + 26, true) + dv.getUint16(off + 28, true);
    const data = new Uint8Array(buf, start, size);
    if(method === 0) return new TextDecoder().decode(data);
    if(method !== 8 || !window.DecompressionStream) throw new Error('nieobsługiwana kompresja – wyeksportuj jako KML');
    return await new Response(new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).text();
  }
  throw new Error('w KMZ nie ma pliku KML');
}
function addImported(pts, cat, file){
  let n = 0; const t0 = Date.now(); const src = clip(file, 60);
  for(const p of pts.slice(0, 5000)){
    const lat = +p.lat.toFixed(6), lon = +p.lon.toFixed(6);
    if(store.own.some(o => Math.abs(o.lat-lat) < 0.0003 && Math.abs(o.lon-lon) < 0.0004 && (o.name||'') === (p.name||'Mój spot'))) continue;
    store.own.push({id:'u'+(t0+n).toString(36), lat, lon, name:p.name||'Mój spot', cat, note:p.note||'', img:'', created:t0, place:'Z mapy: '+src});
    n++;
  }
  persist(); return n;
}

// ---------- routing ----------
function route(){
  const h = location.hash;
  if(h.startsWith('#s/')){ const id = decodeURIComponent(h.slice(3)); if(S.byId?.has(id) && S.cur!==id) openSpot(id, true, true); }
  else if(h.startsWith('#b/')){
    try{
      const json = decodeURIComponent(escape(atob(h.slice(3).replace(/-/g,'+').replace(/_/g,'/'))));
      const d = JSON.parse(json);
      history.replaceState(null,'',location.pathname);
      modal(`<h2>Plan od ekipy: „${esc(d.n)}”</h2><p>${d.s.length} spotów${d.d?' · '+esc(d.d):''}. Dodać do Twoich planów?</p><div class="mbtns"><button class="btn" data-close>Nie</button><button class="btn acc" data-ok>Dodaj</button></div>`,
        b => { if(b.hasAttribute('data-ok')){ store.boards.unshift({id:'b'+Date.now().toString(36), name:d.n, spots:d.s.filter(x=>S.byId.has(x)), date:d.d, created:Date.now()}); persist(); closeModal(); setTab('boards'); } });
    }catch{ toast('Nieprawidłowy link planu'); }
  }else if(S.cur){ S.cur=null; renderTab(); }
}
function back(){ S.cur=null; if(location.hash.startsWith('#s/')) history.replaceState(null,'',location.pathname); if(S.selMarker){S.selMarker.remove(); S.selMarker=null;} renderTab(); if(innerWidth<900) setPanel(store.panel||'half'); }

// ---------- karta spotu ----------
function cellKey(lat,lon){ return Math.floor(lat*4)+'_'+Math.floor(lon*4); }
async function getDetail(r){
  if(r[14]){ const o = store.own.find(x=>x.id===r[R.ID]); return {own:o, photos:[], contacts:[], warn:[], vibes:[], tags:{}, drone:{lvl:1,txt:'Sprawdź DroneMap przed lotem'}}; }
  const k = cellKey(r[R.LAT], r[R.LON]);
  if(!S.cells[k]) S.cells[k] = fetchJSON('data/cells/'+k+'.json?v='+enc(S.meta.gen)).catch(()=>({}));
  return (await S.cells[k])[r[R.ID]] || {photos:[],contacts:[],warn:[],vibes:[],tags:{},drone:{lvl:1,txt:''}};
}
function highlight(r){
  if(S.selMarker) S.selMarker.remove();
  S.selMarker = L.circleMarker([r[R.LAT], r[R.LON]], {radius:16, color:'#ff5a1f', weight:3, fill:false, interactive:false}).addTo(S.map);
}
async function openSpot(id, pan, fromRoute){
  const r = S.byId.get(id); if(!r) return;
  S.cur = id;
  if(!fromRoute && location.hash !== '#s/'+enc(id)) history.replaceState(null, '', '#s/'+enc(id));
  highlight(r);
  if(pan){ const z = Math.max(S.map.getZoom(), 15); S.map.setView([r[R.LAT], r[R.LON]], z); }
  if(innerWidth<900) setPanel('full');
  const v = $('#view'); v.innerHTML = '<p class="empty">Ładuję…</p>';
  const d = await getDetail(r);
  if(S.cur !== id) return;
  v.innerHTML = detailHTML(r, d);
  v.scrollTop = 0;
  bindDetail(r, d);
}
const PORTALS = [
  ['urbexy.pl', 'https://urbexy.pl/mapa', 'Największa polska baza opuszczonych miejsc z mapą, kategoriami i aplikacją.'],
  ['Eksploratorzy.com.pl', 'https://eksploratorzy.com.pl/', 'Forum eksploratorów: relacje, historia obiektów, militaria.'],
  ['opuszczone-miejsca.pl', 'https://opuszczone-miejsca.pl/', 'Blog z opisami opuszczonych fabryk, szpitali i baz.'],
  ['opuszczone.com', 'https://opuszczone.com/', 'Galerie z wypraw od 2004 roku.'],
  ['fotopolska.eu', 'https://fotopolska.eu/', 'Stare i nowe zdjęcia miejsc w całej Polsce, z mapą.'],
  ['polska-org.pl', 'https://polska-org.pl/', 'Archiwalne zdjęcia, mocne na Dolnym Śląsku.'],
];
const PORTAL_SITES = '(site:urbexy.pl OR site:opuszczone.com OR site:opuszczone-miejsca.pl OR site:eksploratorzy.com.pl OR site:polska-org.pl OR site:fotopolska.eu)';
const SRC_NAME = {osm:'OpenStreetMap', wd:'Wikidata', cm:'Wikimedia Commons', user:'zgłoszenie ekipy', own:'Twój spot'};
const commonsCat = t => 'https://commons.wikimedia.org/wiki/Category:'+enc(t.replace(/ /g,'_'));
const townOf = r => (r[R.PLACE]||'').replace(/^k\. /,'').split(',')[0].trim();
function linkSet(r, d){
  const lat=r[R.LAT], lon=r[R.LON], ll=lat+','+lon;
  const name = r[R.NAME] || S.catByIdx[r[R.CAT]].label;
  const qn = enc(name + (r[R.PLACE]?' '+r[R.PLACE].replace(/^k\. /,''):''));
  const town = townOf(r);
  return {
    nav:`https://www.google.com/maps/dir/?api=1&destination=${ll}`,
    pin:`https://www.google.com/maps/search/?api=1&query=${ll}`,
    gname:`https://www.google.com/maps/search/?api=1&query=${qn}`,
    sv:`https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${ll}`,
    waze:`https://waze.com/ul?ll=${ll}&navigate=yes`,
    gimg:`https://www.google.com/search?tbm=isch&q=${qn}`,
    gsearch:`https://www.google.com/search?q=${qn}`,
    ig:`https://www.instagram.com/explore/search/keyword/?q=${enc(name)}`,
    tt:`https://www.tiktok.com/search?q=${qn}`,
    yt:`https://www.youtube.com/results?search_query=${qn}`,
    fb:`https://www.facebook.com/search/top?q=${qn}`,
    // relacje z urbexu i wątki na Reddicie – tylko wyszukiwanie, nic nie jest kopiowane do aplikacji
    urbex:`https://www.google.com/search?q=${enc(name+' '+town+' urbex')}`,
    reddit:`https://www.reddit.com/search/?q=${enc(name+' '+town)}`,
    // portale urbexowe: tylko wyszukiwanie u nich (ich bazy i zdjęcia są chronione, nie kopiujemy)
    urbexy:`https://urbexy.pl/miejsca?fraza=${enc(town||name)}`,
    eksp:`https://eksploratorzy.com.pl/search.php?keywords=${enc(town||name)}`,
    opm:`https://opuszczone-miejsca.pl/?s=${enc(town||name)}`,
    portals:`https://www.google.com/search?q=${enc(name+' '+town+' '+PORTAL_SITES)}`,
    commons:`https://commons.wikimedia.org/wiki/Special:Nearby#/coord/${ll}`,
    osm: r[R.ID].match(/^[nwr]\d/) ? `https://www.openstreetmap.org/${{n:'node',w:'way',r:'relation'}[r[R.ID][0]]}/${r[R.ID].slice(1)}` : '',
    mapillary:`https://www.mapillary.com/app/?lat=${lat}&lng=${lon}&z=17`,
    drone:'https://dronemap.pansa.pl/',
    geoportal:`https://mapy.geoportal.gov.pl/imap/Imgp_2.html?locale=pl&gui=new&sessionID=0#zoom=16&x=${lon}&y=${lat}`,
  };
}
const TAGNAMES = {historic:'Historia', ruins:'Ruina', building:'Budynek', 'building:levels':'Kondygnacje', height:'Wysokość (m)', start_date:'Data budowy',
  architect:'Architekt', 'building:architecture':'Styl', 'building:material':'Materiał', man_made:'Obiekt', military:'Wojsko', bunker_type:'Typ bunkra',
  amenity:'Funkcja', tourism:'Turystyka', leisure:'Rekreacja', sport:'Sport', natural:'Natura', access:'Dostęp', fee:'Opłata', opening_hours:'Godziny',
  operator:'Zarządca', owner:'Właściciel', heritage:'Zabytek (poziom)', surface:'Nawierzchnia', artist_name:'Artysta', artwork_type:'Typ dzieła',
  studio:'Typ studia', capacity:'Pojemność', lit:'Oświetlenie', covered:'Zadaszone', ele:'Wysokość n.p.m.', depth:'Głębokość', length:'Długość'};
function detailHTML(r, d){
  const c = S.catByIdx[r[R.CAT]], g = S.groups[c.group];
  const L_ = linkSet(r, d);
  const name = r[R.NAME] || 'Bez nazwy';
  const legalK = S.meta.legal_order[r[R.LEGAL]], legal = S.meta.legal[legalK];
  const sc = r[R.SC]/10;
  const voiv = r[R.VOIV]>=0 ? S.meta.voiv[r[R.VOIV]] : '';
  const photos = d.photos || [];
  const st = store.st[r[R.ID]];
  const gal = `<div class="gal" id="gal">${photos.map(p=>figHTML(p, name)).join('')}
      <figure class="satfig"><div class="satimg" id="satimg"></div><i class="cross"></i><figcaption id="satcap">Widok z satelity · Esri, Maxar, Earthstar Geographics${photos.length?'':' · szukam zdjęć…'}</figcaption></figure></div>
      <div class="galnav"><button id="gPrev" aria-label="Poprzednie zdjęcie" hidden>‹</button><span id="gNum"></span>
      <span class="links" id="galLinks" ${photos.length?'hidden':''}><a href="${L_.sv}" target="_blank" rel="noopener">Street View</a><a href="${L_.gimg}" target="_blank" rel="noopener">Google Grafika</a><a href="${L_.gname}" target="_blank" rel="noopener">Zdjęcia w Google Maps</a></span>
      <button id="gNext" aria-label="Następne zdjęcie" hidden>›</button></div>`;
  const tagRows = Object.entries(d.tags||{}).filter(([k])=>TAGNAMES[k]).map(([k,v])=>`<dt>${esc(TAGNAMES[k])}</dt><dd>${esc(v)}</dd>`).join('');
  const contacts = (d.contacts||[]).map(([k,v]) => {
    if(k==='tel') return `<dt>Telefon</dt><dd><a href="tel:${esc(v.replace(/\s/g,''))}">${esc(v)}</a></dd>`;
    if(k==='mail') return `<dt>E-mail</dt><dd><a href="mailto:${esc(v)}">${esc(v)}</a></dd>`;
    const url = /^https?:/.test(v) ? v : (k==='fb'?'https://facebook.com/':k==='ig'?'https://instagram.com/':'https://')+v.replace(/^@/,'');
    return `<dt>${k==='fb'?'Facebook':k==='ig'?'Instagram':'Strona'}</dt><dd><a href="${esc(url)}" target="_blank" rel="noopener">${esc(v.replace(/^https?:\/\/(www\.)?/,'').slice(0,60))}</a></dd>`;
  }).join('');
  const own = d.own;
  return `<div class="det">
  <div class="dtop"><button class="btn small" id="dBack">← Wróć</button><span class="sp"></span><button class="btn small" id="dMap">Mapa</button><button class="btn small" id="dShare">Udostępnij</button></div>
  ${gal}
  <div class="dh"><h1>${esc(name)}</h1>
    <div class="sub"><span style="color:${g.color}">●</span> ${esc(c.label)}${r[R.PLACE]?' · '+esc(r[R.PLACE]):''}${voiv?' · woj. '+esc(voiv):''}</div>
    <div class="chips"><span class="chip static on">Klipowość ${fmt1(sc)}/10</span>${r[R.YEAR]?`<span class="chip static">od ${r[R.YEAR]}</span>`:''}${r[R.FL]&FL.NEW?'<span class="chip static">nowy spot</span>':''}${(d.vibes||[]).map(x=>`<span class="chip static">${esc(x)}</span>`).join('')}</div>
  </div>
  <div class="acts">
    <a class="btn acc" href="${L_.nav}" target="_blank" rel="noopener">Nawiguj</a>
    <a class="btn" href="${L_.pin}" target="_blank" rel="noopener">Pinezka</a>
    <a class="btn" href="${L_.sv}" target="_blank" rel="noopener">Street View</a>
    <button class="btn" id="dCoords">Współrzędne</button>
    <button class="btn" id="dBoard">Do planu</button>
    <a class="btn" href="${L_.waze}" target="_blank" rel="noopener">Waze</a>
  </div>

  <div class="sec"><h2>Moje / ekipa</h2>
    <div class="mystat">${STATUSES.map(([k,n])=>`<button class="chip ${st===k?'on':''}" data-st="${k}">${esc(n)}</button>`).join('')}</div>
    <div class="stars" style="margin-top:10px" aria-label="Ocena ekipy">${[1,2,3,4,5].map(i=>`<button data-rate="${i}" class="${(store.rate[r[R.ID]]||0)>=i?'on':''}" aria-label="${i} na 5">★</button>`).join('')}</div>
    <textarea id="dNote" placeholder="Notatki: wejście od strony…, ochrona do 22:00, prąd z agregatu…" style="margin-top:8px">${esc(store.notes[r[R.ID]]||'')}</textarea>
    ${own?`<div class="links" style="margin-top:8px"><a href="#" id="ownSend">Zgłoś do wspólnej bazy (GitHub)</a><a href="#" id="ownDel">Usuń mój spot</a></div>`:''}
  </div>

  <div class="sec" id="secDesc" ${(d.wp?.x || d.desc || own?.note || d.alt?.length || d.style?.length || d.arch?.length)?'':'hidden'}><h2>Opis</h2>
    ${own?.note?`<p>${esc(own.note)}</p>`:''}
    <div id="wpBox">${d.wp?.x?wpHTML(d.wp):''}</div>
    ${d.desc && d.desc!==d.wp?.x?`<p>${esc(d.desc)}</p>`:''}
    ${d.alt?.length?`<p class="mute">Inne nazwy: ${esc(d.alt.join(', '))}</p>`:''}
    ${d.style?.length?`<p class="mute">Styl: ${esc(d.style.join(', '))}</p>`:''}${d.arch?.length?`<p class="mute">Architekt: ${esc(d.arch.join(', '))}</p>`:''}
  </div>

  <div class="sec"><h2>Legalność i zgody <span class="badge lv${[0,1,2,3,1][r[R.LEGAL]]}">${esc(legal.t)}</span></h2>
    <p>${esc(legal.d)}</p>
    ${legalExtra(r, legalK)}
  </div>

  <div class="sec"><h2>Bezpieczeństwo <span class="badge lv${r[R.RISK]}">${RISK_TXT[r[R.RISK]]}</span></h2>
    ${(d.warn||[]).length?`<ul class="warn">${d.warn.map(w=>`<li>${esc(w)}</li>`).join('')}</ul>`:'<p class="mute">Brak szczególnych ostrzeżeń w danych. Zawsze zrób rekonesans za dnia.</p>'}
    ${c.group==='urbex'?'<p class="mute">Urbex: nigdy sam, czołówka, rękawice, mocne buty. Ochrona każe wyjść? Wychodzisz.</p>':''}
    ${erHTML(d.er)}
  </div>

  <div class="sec"><h2>Dron <span class="badge lv${d.drone?.lvl===3?3:d.drone?.lvl===2?2:0}">${d.drone?.lvl===3?'zakaz':d.drone?.lvl===2?'strefa':'sprawdź'}</span></h2>
    <p>${esc(d.drone?.txt||'Sprawdź DroneMap przed lotem.')}</p><div class="links"><a href="${L_.drone}" target="_blank" rel="noopener">DroneMap PAŻP</a></div>
    <p class="src">Orientacyjnie, na podstawie odległości od lotnisk i granic parków narodowych. Wiążąca jest tylko DroneMap.</p>
  </div>

  <div class="sec"><h2>Światło</h2>
    <label class="mute">Dzień zdjęć <input type="date" id="sunDate" value="${localISO(new Date())}"></label>
    <div class="sun" id="sun" style="margin-top:8px"></div>
  </div>

  <div class="sec"><h2>Pogoda – 7 dni</h2><div id="wx"><p class="mute">Ładuję prognozę…</p></div></div>

  <div class="sec"><h2>Kontakt</h2>
    ${contacts?`<dl class="kv">${contacts}</dl>`:'<p class="mute">Brak kontaktu w danych. Właściciela znajdziesz przez działkę poniżej, albo zapytaj w gminie.</p>'}
    ${d.tags?.operator?`<p class="mute">Zarządca: ${esc(d.tags.operator)}</p>`:''}${d.tags?.owner?`<p class="mute">Właściciel: ${esc(d.tags.owner)}</p>`:''}
    ${d.addr?`<p class="mute">Adres: ${esc(d.addr)}</p>`:''}
    ${whoToAsk(r, d, c)}
  </div>

  <div class="sec"><h2>Właściciel i działka</h2>
    <p class="mute">Sprawdź numer działki i gminę (dane GUGiK). Z numerem działki pytasz w starostwie (wypis z ewidencji gruntów) albo w urzędzie gminy, kto jest właścicielem lub zarządcą.</p>
    <button class="btn" id="dParcel">Sprawdź działkę i adres</button><div id="parcel" style="margin-top:8px"></div>
  </div>

  <div class="sec"><h2>Opinie ludzi</h2>
    ${(d.reviews||[]).length ? `<ul class="revs">${d.reviews.slice().reverse().map(v=>`<li><b>${v.r?'★'.repeat(v.r)+'☆'.repeat(5-v.r):''}</b> <span class="mute">${esc(v.by)} · ${esc(v.d)}</span>${v.t?`<p>${esc(v.t)}</p>`:''}</li>`).join('')}</ul>` : '<p class="mute">Brak wspólnych opinii ekipy. Dodaj pierwszą – zobaczą ją wszyscy.</p>'}
    <div class="links" style="margin-bottom:10px"><a href="#" id="revAdd">Dodaj wspólną opinię (GitHub)</a></div>
    <p class="mute">Opinie, relacje i zdjęcia innych: w Google Maps, social mediach, na stronach urbexowych i na Reddicie.</p>
    <div class="links"><a href="${L_.gname}" target="_blank" rel="noopener">Google Maps (opinie)</a><a href="${L_.gsearch}" target="_blank" rel="noopener">Google</a><a href="${L_.ig}" target="_blank" rel="noopener">Instagram</a><a href="${L_.tt}" target="_blank" rel="noopener">TikTok</a><a href="${L_.yt}" target="_blank" rel="noopener">YouTube</a><a href="${L_.fb}" target="_blank" rel="noopener">Facebook</a><a href="${L_.urbex}" target="_blank" rel="noopener">Urbex w Google</a><a href="${L_.reddit}" target="_blank" rel="noopener">Reddit</a></div>
    ${['urbex','industrial','heritage','rail'].includes(c.group) || /forts|bunkers|mines|tunnel/.test(c.id) ? `<h3>Na portalach urbexowych</h3>
    <div class="links"><a href="${L_.urbexy}" target="_blank" rel="noopener">urbexy.pl${townOf(r)?' – '+esc(townOf(r)):''}</a><a href="${L_.eksp}" target="_blank" rel="noopener">Forum Eksploratorzy</a><a href="${L_.opm}" target="_blank" rel="noopener">opuszczone-miejsca.pl</a><a href="${L_.portals}" target="_blank" rel="noopener">Wszystkie portale (Google)</a></div>
    <p class="src">Relacje, zdjęcia i aktualny stan miejsca. Treści portali zostają u nich, otwierasz je u źródła.</p>` : ''}
  </div>

  <div class="sec"><h2>W pobliżu (do 3 km)</h2><p class="mute">Na jeden dzień zdjęciowy: inne spoty blisko tego miejsca.</p><ul class="cards" id="near"></ul></div>

  <div class="sec"><h2>Szczegóły i źródła</h2>
    ${tagRows?`<dl class="kv">${tagRows}${d.parts>1?`<dt>Obiektów w zespole</dt><dd>${d.parts} (pinezka = ${c.id==='blocks'?'najwyższy blok':'największy obiekt'})</dd>`:''}${d.area?`<dt>Obrys (ok.)</dt><dd>${d.area>=10000?fmt1(d.area/10000)+' ha':d.area.toLocaleString('pl-PL')+' m²'}</dd>`:''}</dl>`:''}
    <div class="links" style="margin-top:10px">${L_.osm?`<a href="${L_.osm}" target="_blank" rel="noopener">OpenStreetMap</a>`:''}${d.cmc?`<a href="${esc(commonsCat(d.cmc))}" target="_blank" rel="noopener">Galeria miejsca (Commons)</a>`:''}<a href="${L_.commons}" target="_blank" rel="noopener">Zdjęcia w okolicy (Commons)</a><a href="${L_.mapillary}" target="_blank" rel="noopener">Mapillary</a>${d.wd?`<a href="https://www.wikidata.org/wiki/${esc(d.wd)}" target="_blank" rel="noopener">Wikidata</a>`:''}${d.img_ext?`<a href="${esc(d.img_ext)}" target="_blank" rel="noopener">Zdjęcie (link z OSM)</a>`:''}</div>
    <p class="src">ID ${esc(r[R.ID])} · źródło: ${SRC_NAME[d.own?'own':d.src||'osm']||'OpenStreetMap'} · w bazie od ${esc(d.first||'–')} · ${r[R.LAT].toFixed(5)}, ${r[R.LON].toFixed(5)}</p>
  </div>
  </div>`;
}
// „Kogo zapytać” – podpowiedź zależna od rodzaju miejsca (linki: strony instytucji albo wyszukiwanie)
function whoToAsk(r, d, c){
  const town = (r[R.PLACE]||'').replace(/^k\. /,'').split(',')[0];
  const name = r[R.NAME] || '';
  const g = s => `https://www.google.com/search?q=${enc(s)}`;
  const A = (u, t) => `<a href="${u}" target="_blank" rel="noopener">${esc(t)}</a>`;
  const tips = [];
  const park = /Park narodowy \(([^)]+)\)/.exec(d.drone?.txt||'');
  if(park) tips.push([`W granicach ${park[1]}: zdjęcia komercyjne i dron tylko za zgodą dyrekcji parku.`, [A(g(park[1]+' zgoda na zdjęcia filmowe'), 'Dyrekcja parku – zgoda')]]);
  const id = c.id, grp = c.group;
  if(id==='abandoned_rail' || id==='rail_heritage') tips.push(['Teren kolejowy: dworce zwykle należą do PKP S.A., tory i perony do PKP PLK. Wejście na tory bez zgody jest zabronione i niebezpieczne.',
    [A('https://www.pkp.pl/', 'PKP S.A.'), A('https://www.plk-sa.pl/', 'PKP PLK'), A(g('PKP zgoda na zdjęcia filmowe dworzec'), 'Zgoda na zdjęcia – jak')]]);
  if(id==='abandoned_military') tips.push(['Dawne tereny wojskowe zwykle zarządza Agencja Mienia Wojskowego (AMW) albo – po przekazaniu – gmina. Czynnych obiektów wojskowych oznaczonych zakazem fotografowania nie wolno filmować.',
    [A('https://amw.com.pl/', 'Agencja Mienia Wojskowego'), A(g((name||'teren wojskowy')+' '+town+' właściciel'), 'Kto jest właścicielem')]]);
  if(id==='abandoned_church') tips.push(['Kościoły i kaplice, także opuszczone, zwykle należą do parafii (kuria diecezjalna podpowie, do której). Cerkwie – do parafii prawosławnej lub greckokatolickiej, czasem do gminy. Zabytki – zapytaj też wojewódzkiego konserwatora.',
    [A(g('parafia '+town+' kontakt'), 'Parafia – kontakt'), A(g('wojewódzki konserwator zabytków '+town), 'Konserwator zabytków')]]);
  if(id==='abandoned_palace') tips.push(['Opuszczone pałace i dwory mają różnych właścicieli: prywatny inwestor, gmina albo KOWR (dawne majątki PGR). Często jest dozorca albo sąsiad, który zna właściciela.',
    [A('https://www.kowr.gov.pl/', 'KOWR'), A(g((name||'pałac')+' '+town+' właściciel'), 'Kto jest właścicielem')]]);
  if(id==='subway') tips.push(['Stacje metra: na zdjęcia komercyjne potrzebna zgoda przewoźnika.', [A('https://www.metro.waw.pl/', 'Metro Warszawskie'), A(g('Metro Warszawskie zgoda na zdjęcia filmowe'), 'Zgoda na zdjęcia – jak')]]);
  if(grp==='nature' && !park) tips.push(['Jeśli to las państwowy, komercyjne zdjęcia wymagają zgody nadleśnictwa. Nadleśnictwo sprawdzisz na mapie Banku Danych o Lasach.',
    [A('https://www.bdl.lasy.gov.pl/portal/mapy', 'Mapa nadleśnictw (BDL)'), A(g('nadleśnictwo '+town+' kontakt'), 'Nadleśnictwo – kontakt')]]);
  if(id==='blocks' || id==='garages') tips.push([id==='blocks' ? 'Bloki: dachy, klatki i podwórka to teren spółdzielni lub wspólnoty – pytaj w administracji osiedla.' : 'Garaże: zwykle spółdzielnia lub stowarzyszenie użytkowników – pytaj w administracji albo samych właścicieli boksów.',
    [A(g('spółdzielnia mieszkaniowa '+town+' administracja'), 'Spółdzielnie w okolicy')]]);
  if(grp==='heritage' || id==='forts') tips.push(['Zamki, pałace i forty często mają zarządcę (muzeum, hotel, fundacja, gmina) z cennikiem sesji zdjęciowych.', [A(g((name||c.label)+' '+town+' sesja zdjęciowa zgoda'), 'Sesja zdjęciowa – zasady')]]);
  if(grp==='paid' || c.paid) tips.push(['Miejsce komercyjne: zapytaj o wynajem na zdjęcia (często taniej poza godzinami otwarcia).', [A(g((name||c.label)+' '+town+' wynajem na zdjęcia'), 'Wynajem – kontakt')]]);
  if(grp==='urbex' || grp==='industrial') tips.push(['Właściciela ustalisz przez numer działki (sekcja niżej) – w starostwie dostaniesz wypis z ewidencji. Ochrona na miejscu często poda kontakt do zarządcy.', []]);
  if(id==='stadium' || id==='parking_ms' || id==='skyscraper') tips.push(['Obiekt ma zarządcę – kontakt zwykle na tablicy przy wejściu lub na stronie obiektu (dział marketingu / PR).', [A(g((name||c.label)+' '+town+' zarządca kontakt'), 'Zarządca – kontakt')]]);
  if(!tips.length) return '';
  return `<h3 style="margin-top:12px">Kogo zapytać o zgodę</h3>${tips.map(([t, l])=>`<p class="mute">${esc(t)}</p>${l.length?`<div class="links">${l.join('')}</div>`:''}`).join('')}`;
}
function erHTML(er){
  const nav = h => `https://www.google.com/maps/dir/?api=1&destination=${h.lat},${h.lon}`;
  const row = (t, h) => `<dt>${t}</dt><dd>${esc(h.n)} · ${fmt1(h.d)} km <a href="${nav(h)}" target="_blank" rel="noopener">trasa</a></dd>`;
  let h = '<dl class="kv" style="margin-top:10px"><dt>Alarmowy</dt><dd><a href="tel:112"><b>112</b></a></dd>';
  if(er?.sor) h += row('Najbliższy SOR', er.sor);
  if(er?.any) h += row(er.sor ? 'Bliżej: szpital' : 'Najbliższy szpital', er.any);
  return h + '</dl>' + (er?.sor||er?.any ? '<p class="src">Odległość w linii prostej, dane OpenStreetMap – SOR tylko tam, gdzie oznaczono izbę przyjęć. Przed nocką sprawdź, czy szpital ma SOR.</p>' : '');
}
function legalExtra(r, k){
  const lat=r[R.LAT], lon=r[R.LON];
  const waw = lat>52.09 && lat<52.37 && lon>20.85 && lon<21.28;
  const voiv = S.meta.voiv[r[R.VOIV]] || '';
  const fc = {'mazowieckie':['Mazovia Warsaw Film Commission','https://mwfc.pl/'], 'łódzkie':['Łódź Film Commission','https://ec1lodz.pl/lodz-film-commission/intro/guide'], 'małopolskie':['Kraków Film Commission','https://film-commission.pl/']}[voiv];
  let h = '';
  if(waw && (k==='public'||k==='heritage')) h += `<p class="mute">Warszawa: przy zajęciu chodnika lub jezdni (statywy, światła, ekipa) potrzebne jest zezwolenie. <a href="https://warszawa19115.pl/-/zdm-wydanie-zezwolenia-na-zajecie-pasa-drogi-dla-potrzeb-zorganizowania-imprezy-wystawy-lub-realizacji-zdjec" target="_blank" rel="noopener">Procedura ZDM</a></p>`;
  if(r[R.FL]&FL.HERIT) h += '<p class="mute">Obiekt oznaczony jako zabytek: na komercyjne zdjęcia zapytaj właściciela lub zarządcę.</p>';
  h += `<div class="links">${fc?`<a href="${fc[1]}" target="_blank" rel="noopener">${fc[0]}</a>`:''}<a href="https://www.google.com/search?q=${enc('urząd gminy '+(r[R.PLACE]||'').replace(/^k\. /,'').split(',')[0]+' kontakt')}" target="_blank" rel="noopener">Urząd gminy – kontakt</a></div>`;
  return h;
}
function bindDetail(r, d){
  const id = r[R.ID];
  $('#dBack').onclick = back;
  $('#dMap').onclick = () => { S.map.setView([r[R.LAT], r[R.LON]], Math.max(S.map.getZoom(),16)); if(innerWidth<900) setPanel('peek'); };
  $('#dShare').onclick = () => { const url = location.origin+location.pathname+'#s/'+enc(id); if(navigator.share) navigator.share({title:r[R.NAME]||'Spot', url}).catch(()=>{}); else copy(url, 'Link do spotu skopiowany'); };
  $('#dCoords').onclick = () => copy(r[R.LAT].toFixed(6)+', '+r[R.LON].toFixed(6), 'Współrzędne skopiowane');
  $('#dBoard').onclick = () => addToBoard(id);
  $('#view').querySelectorAll('[data-st]').forEach(b => b.onclick = () => {
    store.st[id] = store.st[id]===b.dataset.st ? undefined : b.dataset.st; if(!store.st[id]) delete store.st[id]; persist();
    $('#view').querySelectorAll('[data-st]').forEach(x=>x.classList.toggle('on', x.dataset.st===store.st[id])); renderMap();
  });
  $('#view').querySelectorAll('[data-rate]').forEach(b => b.onclick = () => {
    const v = +b.dataset.rate; store.rate[id] = store.rate[id]===v ? 0 : v; if(!store.rate[id]) delete store.rate[id]; persist();
    $('#view').querySelectorAll('[data-rate]').forEach(x=>x.classList.toggle('on', +x.dataset.rate <= (store.rate[id]||0)));
  });
  $('#dNote').oninput = e => { const v=e.target.value; if(v.trim()) store.notes[id]=v; else delete store.notes[id]; clearTimeout(bindDetail.t); bindDetail.t=setTimeout(persist,400); };
  const gal = $('#gal');
  const si = $('#satimg');
  if(si){ const big = (d.area||0) > 20000; si.setAttribute('style', satStyle(r[R.LAT], r[R.LON], big?17:18, gal.clientWidth, 250, 3)); }
  if(gal){
    const n = () => gal.children.length, cur = () => Math.round(gal.scrollLeft / gal.clientWidth);
    const go = i => gal.scrollTo({left: Math.max(0,Math.min(n()-1,i))*gal.clientWidth, behavior:'smooth'});
    const upd = () => { const N = n(); $('#gNum').textContent = N>1 ? (cur()+1)+' / '+N : ''; $('#gPrev').hidden = $('#gNext').hidden = N<=1; };
    $('#gNext').onclick = () => go(cur()+1); $('#gPrev').onclick = () => go(cur()-1);
    gal.onscroll = upd; upd();
    gal.tabIndex = 0; gal.onkeydown = e => { if(e.key==='ArrowRight') go(cur()+1); if(e.key==='ArrowLeft') go(cur()-1); };
    if(!d.own) liveEnrich(r, d).then(live => applyLive(r, d, live, upd));
  }
  const sd = $('#sunDate'); const drawSun = () => renderSun(r, new Date(sd.value+'T12:00:00')); sd.onchange = drawSun; drawSun();
  loadWeather(r);
  $('#dParcel').onclick = () => loadParcel(r);
  $('#revAdd').onclick = e => { e.preventDefault(); reviewDialog(r); };
  const near = S.filtered.filter(x => x!==r && Math.abs(x[R.LAT]-r[R.LAT])<0.03 && Math.abs(x[R.LON]-r[R.LON])<0.05)
    .map(x => [x, km(r[R.LAT],r[R.LON],x[R.LAT],x[R.LON])]).filter(([,d]) => d<=3)
    .sort((a,b) => (b[0][R.SC]-a[0][R.SC]) || a[1]-b[1]).slice(0,6);
  $('#near').innerHTML = near.length ? near.map(([x])=>cardHTML(x)).join('') : '<li class="mute">Brak innych spotów (przy obecnych filtrach).</li>';
  bindCards($('#near'));
  if(d.own){
    $('#ownDel').onclick = e => { e.preventDefault(); store.own = store.own.filter(o=>o.id!==id); persist(); buildOwnRows(); applyFilters(); back(); toast('Usunięto'); };
    $('#ownSend').onclick = e => { e.preventDefault(); const o=d.own;
      ghIssue('spot.yml', 'Spot: '+o.name, {name:o.name, cat:o.cat, lat:+o.lat.toFixed(6), lon:+o.lon.toFixed(6), note:o.note||'', img:o.img||''}); };
  }
}
const REPO = 'jakubrissne/spothunter';
// formularz GitHub (etykieta nadaje się sama, także dla osób bez uprawnień do repo); dane w polu „dane” + kopia w schowku
function ghIssue(tpl, title, data){
  const json = JSON.stringify(data, null, 1);
  navigator.clipboard?.writeText(json).catch(()=>{});
  window.open(`https://github.com/${REPO}/issues/new?template=${tpl}&title=${enc(title)}&dane=${enc(json)}`, '_blank', 'noopener');
  toast('Dane skopiowane – jeśli pole na GitHubie jest puste, wklej je');
}
function reviewDialog(r){
  const mine = store.rate[r[R.ID]] || 0;
  modal(`<h2>Wspólna opinia</h2><p class="mute">Opinia trafi do wszystkich przez GitHub (potrzebne darmowe konto). Pojawi się po najbliższym codziennym skanie.</p>
    <label>Ocena (1–5)<select id="rvR">${[0,1,2,3,4,5].map(i=>`<option value="${i}" ${i===mine?'selected':''}>${i?('★'.repeat(i)):'bez oceny'}</option>`).join('')}</select></label>
    <label>Opinia<textarea id="rvT" placeholder="Jak wejść, ochrona, światło, czy warto…">${esc(store.notes[r[R.ID]]||'')}</textarea></label>
    <div class="mbtns"><button class="btn" data-close>Anuluj</button><button class="btn acc" data-go>Otwórz GitHub</button></div>`,
    b => { if(!b.hasAttribute('data-go')) return;
      const d = {id:r[R.ID], rating:+$('#rvR').value, text:$('#rvT').value.trim()};
      ghIssue('opinia.yml', 'Opinia: '+(r[R.NAME]||r[R.ID]), d);
      closeModal(); });
}
function renderSun(r, date){
  const t = SunCalc.getTimes(date, r[R.LAT], r[R.LON]);
  const cells = [
    ['Niebieska godzina (rano)', hm(t.dawn)+'–'+hm(t.sunrise)],
    ['Wschód', hm(t.sunrise)], ['Złota godzina (rano)', hm(t.sunrise)+'–'+hm(t.goldenHourEnd)],
    ['Południe słoneczne', hm(t.solarNoon)],
    ['Złota godzina (wieczór)', hm(t.goldenHour)+'–'+hm(t.sunset)], ['Zachód', hm(t.sunset)],
    ['Niebieska godzina (wieczór)', hm(t.sunset)+'–'+hm(t.dusk)], ['Pełna noc od', hm(t.night)],
  ];
  // księżyc – ważny przy nockach (pełnia = jasno, nów = ciemno)
  const mi = SunCalc.getMoonIllumination(date), mt = SunCalc.getMoonTimes(date, r[R.LAT], r[R.LON]);
  const ph = mi.phase, pct = Math.round(mi.fraction*100);
  const phName = pct<=3 ? 'nów' : pct>=97 ? 'pełnia' : (ph<0.5 ? 'przybywa' : 'ubywa');
  cells.push(['Księżyc', `${pct}% · ${phName}`], ['Księżyc wschód / zachód', (mt.alwaysUp?'cały czas na niebie':mt.alwaysDown?'nie wschodzi':hm(mt.rise)+' / '+hm(mt.set))]);
  $('#sun').innerHTML = cells.map(([a,b])=>`<div><span>${a}</span><b>${b}</b></div>`).join('');
}
async function loadWeather(r){
  const box = $('#wx');
  try{
    const u = `https://api.open-meteo.com/v1/forecast?latitude=${r[R.LAT]}&longitude=${r[R.LON]}&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max,cloud_cover_mean&timezone=Europe%2FWarsaw&forecast_days=7`;
    const d = (await (await fetch(u)).json()).daily;
    if(S.cur !== r[R.ID]) return;
    let best = 0, bs = 1e9;
    d.time.forEach((t,i) => { const s = (d.precipitation_probability_max[i]||0)*2 + (d.cloud_cover_mean?.[i]||0) + (d.wind_speed_10m_max[i]||0); if(s<bs){bs=s;best=i;} });
    box.innerHTML = `<div class="wx">${d.time.map((t,i)=>{ const dt=new Date(t+'T12:00:00'); const cc=d.cloud_cover_mean?.[i]??0;
      return `<div class="${i===best?'best':''}" title="${esc(WMO(d.weather_code[i]))}"><span>${dt.toLocaleDateString('pl-PL',{weekday:'short'})}</span><b>${Math.round(d.temperature_2m_max[i])}°</b><span>${Math.round(d.temperature_2m_min[i])}°</span><br><span>${esc(WMO(d.weather_code[i]))}</span><br><span>deszcz ${d.precipitation_probability_max[i]??0}%</span><br><span>wiatr ${Math.round(d.wind_speed_10m_max[i])}</span><div class="cl" title="zachmurzenie ${cc}%"><i style="width:${cc}%"></i></div></div>`; }).join('')}</div>
      <p class="src">Obwódka = dzień z najmniejszą szansą deszczu, chmur i wiatru. Wiatr w km/h. Prognoza: Open-Meteo.</p>`;
  }catch{ box.innerHTML = '<p class="mute">Prognoza niedostępna (brak internetu?).</p>'; }
}
async function loadParcel(r){
  const box = $('#parcel'); box.innerHTML = '<p class="mute">Sprawdzam…</p>';
  let html = '';
  try{
    const t = await (await fetch(`https://uldk.gugik.gov.pl/?request=GetParcelByXY&xy=${r[R.LON]},${r[R.LAT]},4326&result=id,voivodeship,county,commune,region,parcel`)).text();
    const lines = t.trim().split('\n');
    if(lines[0].trim()==='0' && lines[1]){
      const [pid, woj, pow, gm, obr, nr] = lines[1].split('|');
      html += `<dl class="kv"><dt>Działka</dt><dd><b>${esc(nr)}</b> (obręb ${esc(obr)})</dd><dt>Identyfikator</dt><dd>${esc(pid)}</dd><dt>Gmina</dt><dd>${esc(gm)}</dd><dt>Powiat</dt><dd>${esc(pow)}</dd><dt>Województwo</dt><dd>${esc(woj)}</dd></dl>
        <div class="links" style="margin-top:8px"><a href="https://mapy.geoportal.gov.pl/imap/Imgp_2.html?identifyParcel=${enc(pid)}" target="_blank" rel="noopener">Pokaż w Geoportalu</a><a href="#" id="cpPid">Kopiuj nr działki</a><a href="https://www.google.com/search?q=${enc('starostwo '+pow+' wypis z rejestru gruntów')}" target="_blank" rel="noopener">Starostwo – wypis z ewidencji</a></div>`;
    }else html += '<p class="mute">GUGiK nie zwrócił działki dla tego punktu.</p>';
  }catch{ html += '<p class="mute">Usługa GUGiK nie odpowiada.</p>'; }
  try{
    const a = await (await fetch(`https://nominatim.openstreetmap.org/reverse?lat=${r[R.LAT]}&lon=${r[R.LON]}&format=jsonv2&accept-language=pl&zoom=18`)).json();
    if(a?.display_name) html += `<p class="mute" style="margin-top:8px">Najbliższy adres: ${esc(a.display_name)}</p>`;
  }catch{}
  box.innerHTML = html;
  const cp = $('#cpPid'); if(cp) cp.onclick = e => { e.preventDefault(); copy(box.querySelector('dd:nth-of-type(2)').textContent, 'Numer działki skopiowany'); };
}

// ---------- dodawanie własnego spotu ----------
// link z Google Maps / OSM albo współrzędne (dziesiętne, z przecinkiem, stopnie-minuty-sekundy) → {lat, lng, name}
function parseLL(raw){
  let s = String(raw||'').trim(); if(!s) return null;
  try{ s = decodeURIComponent(s.replace(/\+/g,' ')); }catch(e){}
  const num = x => +String(x).replace(',','.');
  const pick = (a, b) => { let lat=num(a), lon=num(b); if(lat>=13 && lat<=25 && lon>=48 && lon<=56) [lat, lon] = [lon, lat]; return okLL(lat, lon) ? {lat, lng:lon} : null; };
  const place = (/\/place\/([^/@]+)/.exec(s)||[])[1];
  const name = place && !/^-?\d/.test(place) ? place.trim().slice(0,80) : '';
  const tries = [/!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)/, /[?&](?:q|query|ll|destination|daddr|center|viewpoint)=(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)/,
    /mlat=(-?\d+\.\d+).*?mlon=(-?\d+\.\d+)/, /#map=[\d.]+\/(-?\d+\.\d+)\/(-?\d+\.\d+)/, /@(-?\d+\.\d+),(-?\d+\.\d+)/];
  for(const re of tries){ const m = re.exec(s); if(m){ const r = pick(m[1], m[2]); if(r) return {...r, name}; } }
  const dms = /(\d{1,3})°\s*(\d{1,2})['′’]\s*(?:(\d{1,2}(?:[.,]\d+)?)["″”]?)?\s*([NS])[\s,;]+(\d{1,3})°\s*(\d{1,2})['′’]\s*(?:(\d{1,2}(?:[.,]\d+)?)["″”]?)?\s*([EW])/i.exec(s);
  if(dms){ const d = (a,b,c,h) => (+a + +b/60 + num(c||0)/3600) * (/[SW]/i.test(h)?-1:1); const r = pick(d(dms[1],dms[2],dms[3],dms[4]), d(dms[5],dms[6],dms[7],dms[8])); if(r) return {...r, name}; }
  const m = /(-?\d{1,3}[.,]\d{3,})\s*[,; ]\s*(-?\d{1,3}[.,]\d{3,})/.exec(s);
  if(m){ const r = pick(m[1], m[2]); if(r) return {...r, name}; }
  return null;
}
function addFromText(txt){
  const ll = parseLL(txt);
  if(!ll){ toast(/goo\.gl|maps\.app/.test(txt) ? 'Krótki link – otwórz go i skopiuj pełny adres z paska albo współrzędne pinezki' : 'Nie widzę tu współrzędnych ani linku z mapy'); return; }
  S.map.setView([ll.lat, ll.lng], Math.max(S.map.getZoom(), 16));
  $('#addLL').value = '';
  addSpotAt(ll, ll.name);
}
function addSpotAt(ll, name0=''){
  S.addMode = false; document.body.classList.remove('addmode'); $('#btnAdd').classList.remove('acc'); $('#addbar').hidden = true;
  modal(`<h2>Nowy spot</h2><p class="mute">${ll.lat.toFixed(5)}, ${ll.lng.toFixed(5)}</p>
    <label>Nazwa<input id="nName" maxlength="80" value="${esc(name0)}" placeholder="np. Dach parkingu przy Złotych Tarasach"></label>
    <label>Kategoria<select id="nCat">${S.meta.groups.map(g=>`<optgroup label="${esc(g.name)}">${S.cats.filter(c=>c.group===g.id).map(c=>`<option value="${c.id}">${esc(c.label)}</option>`).join('')}</optgroup>`).join('')}</select></label>
    <label>Notatka<textarea id="nNote" placeholder="Jak wejść, kogo pytać, o której najlepiej…"></textarea></label>
    <label>Link do zdjęcia (opcjonalnie)<input id="nImg" type="url" placeholder="https://…"></label>
    <div class="mbtns"><button class="btn" data-close>Anuluj</button><button class="btn acc" data-save>Zapisz spot</button></div>`,
    b => { if(!b.hasAttribute('data-save')) return;
      const name = $('#nName').value.trim() || 'Mój spot';
      const o = {id:'u'+Date.now().toString(36), lat:+ll.lat.toFixed(6), lon:+ll.lng.toFixed(6), name, cat:$('#nCat').value, note:$('#nNote').value.trim(), img:$('#nImg').value.trim(), created:Date.now()};
      store.own.unshift(o); persist(); buildOwnRows(); applyFilters(); closeModal(); openSpot(o.id, false); toast('Spot zapisany');
    });
}

boot();
}
