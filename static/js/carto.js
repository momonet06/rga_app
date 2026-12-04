"use strict";
/* Vue « Cartographie » : une carte des ZDA (Leaflet, chargé à la demande après connexion et hébergé sur notre domaine : CSP script-src 'self').
   - Les géométries viennent de /api/carto (champ `geographie` de la collection zda), récupérées une seule fois par session.
   - Les chiffres viennent de D (/api/data), donc ils suivent le temps réel de live.js : à chaque mise à jour on ne fait que restyler
     les formes déjà dessinées, la position et le zoom de la carte sont conservés.
   - « Entretiens approuvés » = somme de `nbre_Entretien` du suivi pour la ZDA ; avancement = approuvés / prévu (`expl`), plafonné à 100 %,
     exactement comme le tableau de bord. */
const LABEL_ZOOM=12;   // en dessous de ce zoom, les étiquettes permanentes sont masquées (le survol et le clic donnent le détail)
let LMAP,LGEO,LAY={},CARTO,cartoP,leafLoad,cartoQ=Promise.resolve(),CST={},cartoKey=null,CRO=null,VIS=[],USER=false;

function ensureLeaflet(){
 if(window.L)return Promise.resolve();
 return leafLoad||(leafLoad=new Promise((ok,ko)=>{
  const l=document.createElement("link");l.rel="stylesheet";l.href=document.body.dataset.leafletCss;document.head.appendChild(l);
  const s=document.createElement("script");s.src=document.body.dataset.leaflet;s.onload=ok;
  s.onerror=()=>{leafLoad=null;ko(new Error("Leaflet"))};document.head.appendChild(s)}))}

function cartoData(){return CARTO?Promise.resolve(CARTO):cartoP||(cartoP=api("/api/carto").then(j=>CARTO=j,e=>{cartoP=null;throw e}))}

/* Approuvés et prévu par ZDA, pour les ZDA visibles de l'utilisateur (M.zd). */
function zdaStats(){
 const st={};Object.values(M.zd).forEach(z=>st[z.code]={r:0,p:+z.expl||0});
 D.suivi.forEach(r=>{const s=st[r.ZDA];if(s)s.r+=+r.nbre_Entretien||0});
 return st}

const statut=s=>s.r&&s.r>=s.p?"Terminée":s.r?"En cours":"Non démarrée";
/* Classe de couleur : 0 = rien d'approuvé, 5 = terminée (100 %). Échelle fixe, lisible en thème clair comme sombre. */
const bin=s=>{if(s.r<=0)return 0;const p=pc(s.r,s.p);return p>=100?5:p<25?1:p<50?2:p<75?3:4};
const BINS=[["Aucun entretien",null],["< 25 %","#E9C46A"],["25 – 50 %","#BFD66B"],["50 – 75 %","#7CC47C"],["75 – 100 %","#3AA86A"],["100 % (terminée)","#146C3A"]];
const bcol=i=>i?BINS[i][1]:cv("--c4");

const zstat=code=>CST[String(code)]||{r:0,p:0};
function lstyle(f){
 const s=zstat(f.properties.code),b=bin(s);
 return{color:cv("--tx"),weight:b==5?2.5:1.2,opacity:.75,fillColor:bcol(b),fillOpacity:.68}}
function label(code){const s=zstat(code);return`<b>${esc(code)}</b><br>${fmt(s.r)} · ${pc(s.r,s.p).toFixed(0)} %`}
function popup(code){
 const s=zstat(code),z=M.zd[code]||{},p=pc(s.r,s.p),st=statut(s);
 return`<div class="cp"><b>ZDA ${esc(code)}</b><small>${esc(z.snom||"")}${z.dnom?" — "+esc(z.dnom):""}</small>`+
  `<div>Entretiens approuvés : <b>${fmt(s.r)}</b> / ${fmt(s.p)}</div><div class="bar"><i style="width:${p}%"></i></div>`+
  `<div>Avancement : <b>${p.toFixed(1)} %</b> <span class="tag ${st=="Terminée"?"t1":st=="En cours"?"t2":""}">${st}</span></div></div>`}

/* Une infobulle permanente par ZDA est coûteuse : on ne les crée qu'au zoom d'affichage des étiquettes, pour les formes visibles,
   et on les retire en dessous (le survol et le clic donnent toujours le détail). */
function tips(){
 if(!LMAP||!LGEO)return;
 const on=LMAP.getZoom()>=LABEL_ZOOM;
 Object.entries(LAY).forEach(([code,l])=>{
  if(!LGEO.hasLayer(l)){l.getTooltip()&&l.unbindTooltip();return}
  if(!on){l.getTooltip()&&l.unbindTooltip();return}
  if(l.getTooltip())l.setTooltipContent(label(code));
  else l.bindTooltip(label(code),{permanent:true,direction:"center",className:"zl"})})}

/* Cadre la carte sur les ZDA affichées (pour un superviseur : les siennes, le serveur n'envoie que celles-là), sans animation.
   Refait tant que l'utilisateur n'a pas touché la carte : la taille du conteneur peut encore bouger juste après l'affichage
   (animation de la vue, barre d'adresse mobile), et un cadrage calculé trop tôt donnerait un zoom faux. */
function fitVis(){
 if(!LMAP||!VIS.length)return;
 const b=L.featureGroup(VIS).getBounds();if(!b.isValid())return;
 LMAP.invalidateSize({pan:false});
 LMAP.fitBounds(b,{padding:[24,24],maxZoom:16,animate:false})}
const refit=()=>{if(!USER)fitVis()};

function cartoBuild(gj){
 const el=$("#v-carto");
 el.innerHTML=`<div class="tools"><label>Délégation<select id="cd"></select></label><label>Recherche<input id="cq" placeholder="N° de ZDA, secteur…"></label><span id="cinfo" style="color:var(--mu)"></span></div>`+
  `<div class="card" style="padding:0;overflow:hidden"><div id="cmap" role="application" aria-label="Carte des ZDA"></div></div>`+
  `<div class="card" style="margin-top:14px"><h3>Avancement par ZDA <small style="color:var(--mu);font-weight:400">approuvés / prévu</small></h3><div class="lg" id="clg"></div></div>`;
 const osm=L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:19,attribution:"© OpenStreetMap"}),nobase=L.layerGroup();
 LMAP=L.map("cmap",{layers:[osm],zoomSnap:.5,preferCanvas:false});
 /* Fond animé (classe .ld) jusqu'à l'arrivée des premières tuiles ; « Sans fond » ou un réseau lent ne le laissent pas tourner indéfiniment. */
 const mapEl=$("#cmap"),tilesDone=()=>mapEl.classList.remove("ld");
 mapEl.classList.add("ld");osm.once("load",tilesDone);LMAP.once("baselayerchange",tilesDone);setTimeout(tilesDone,10000);
 L.control.layers({"Plan":osm,"Sans fond":nobase},null,{position:"topright"}).addTo(LMAP);
 LGEO=L.geoJSON(gj,{style:lstyle,
  pointToLayer:(f,ll)=>L.circleMarker(ll,{radius:8}),
  onEachFeature:(f,l)=>{
   const c=f.properties.code;LAY[String(c)]=l;
   l.bindPopup(()=>popup(c));
   l.on("mouseover",()=>{l.setStyle({weight:3.5,fillOpacity:.88});l.bringToFront&&l.bringToFront()});
   l.on("mouseout",()=>LGEO.resetStyle(l))}}).addTo(LMAP);
 const lab=()=>{$("#cmap").classList.toggle("nolab",LMAP.getZoom()<LABEL_ZOOM);tips()};
 LMAP.on("zoomend",lab);
 $("#cd").oninput=$("#cq").oninput=()=>carto().catch(()=>{});
 LMAP.setView([36.6,10.7],9);   // Nabeul, en attendant l'ajustement sur les ZDA affichées
 ["pointerdown","wheel","keydown","touchstart"].forEach(e=>mapEl.addEventListener(e,()=>{USER=true},{passive:true}));   // l'utilisateur a pris la main : on ne recadre plus
 if(window.ResizeObserver){CRO=new ResizeObserver(()=>{if(!LMAP)return;LMAP.invalidateSize({pan:false});refit()});CRO.observe(mapEl)}
 setTimeout(()=>{LMAP&&LMAP.invalidateSize();lab();refit()},0);
 setTimeout(()=>{LMAP&&refit()},600)}   // après l'animation d'apparition de la vue

/* Leaflet attend des coordonnées WGS84 [longitude, latitude]. Des coordonnées projetées (UTM, Lambert…) ou une autre référence
   placeraient les formes au mauvais endroit : on le signale au lieu de laisser la carte décalée sans explication. */
function badCoords(gj){
 const xy=c=>{while(Array.isArray(c)&&Array.isArray(c[0]))c=c[0];return Array.isArray(c)?c:null};
 return (gj.features||[]).filter(f=>{const p=xy(f.geometry&&f.geometry.coordinates);return p&&(Math.abs(p[0])>180||Math.abs(p[1])>90)}).length}

function cartoDraw(gj){
 if(!$("#cmap")||!LMAP){cartoBuild(gj)}
 const sel=$("#cd"),fd0=sel.value,names=D.ref.delegations.map(d=>d.nom),sig=names.join("|");
 if(sel.dataset.sig!==sig){sel.innerHTML="<option value=''>Toutes</option>"+names.map(n=>`<option>${esc(n)}</option>`).join("");sel.dataset.sig=sig;if(names.includes(fd0))sel.value=fd0}
 const fd=sel.value,q=$("#cq").value.trim().toLowerCase();
 CST=zdaStats();
 let nz=0,sr=0,sp=0,vis=[];
 Object.entries(LAY).forEach(([code,l])=>{
  const z=M.zd[code],ok=!!z&&(!fd||z.dnom==fd)&&(!q||`${z.code} ${z.snom}`.toLowerCase().includes(q));
  if(ok){
   if(!LGEO.hasLayer(l))LGEO.addLayer(l);
   LGEO.resetStyle(l);
   vis.push(l);const s=zstat(code);sr+=s.r;sp+=s.p
  }else if(LGEO.hasLayer(l))LGEO.removeLayer(l)});
 /* ZDA du périmètre sans géographie : signalées, pour repérer les données manquantes dans la base. */
 Object.values(M.zd).forEach(z=>{if((!fd||z.dnom==fd)&&(!q||`${z.code} ${z.snom}`.toLowerCase().includes(q))&&!LAY[String(z.code)])nz++});
 $("#cinfo").textContent=`${vis.length} ZDA sur la carte · ${fmt(sr)} / ${fmt(sp)} entretiens approuvés (${pc(sr,sp).toFixed(1)} %)`+(nz?` · ${nz} ZDA sans géographie`:"")+(badCoords(gj)?` · ⚠ ${badCoords(gj)} géométrie(s) hors WGS84 (EPSG:4326) : elles seront mal placées`:"");
 $("#clg").innerHTML=BINS.map((b,i)=>`<span class="lgi"><i style="background:${bcol(i)}"></i>${b[0]}</span>`).join("");
 const key=fd+"|"+q;
 if(key!==cartoKey){   // le cadrage ne change que si le filtre change : une mise à jour temps réel ne déplace jamais la carte
  cartoKey=key;USER=false;VIS=vis;fitVis()}
 VIS=vis;
 tips();LMAP.invalidateSize()}

/* Les appels sont mis en file : un rafraîchissement temps réel pendant le premier chargement ne construit jamais la carte deux fois. */
function carto(){
 return cartoQ=cartoQ.catch(()=>{}).then(async()=>{
  if(V!="carto"||!D)return;
  if(!LMAP)skelOn("carto");   // 1re ouverture : squelette pendant le chargement de Leaflet et des géométries
  try{
   await ensureLeaflet();const gj=await cartoData();
   if(V!="carto"||!D)return;
   cartoDraw(gj)}
  finally{$("#content").removeAttribute("aria-busy")}})}

/* Fin de session : la carte et les géométries (données réservées) sont effacées. */
function cartoReset(){
 if(CRO){CRO.disconnect();CRO=null}
 if(LMAP){LMAP.remove();LMAP=LGEO=null}
 LAY={};CARTO=cartoP=null;CST={};cartoKey=null;VIS=[];USER=false;cartoQ=Promise.resolve()}
