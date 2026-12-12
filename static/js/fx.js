"use strict";
/* Animations de l'interface.
   Moteur : « motion » (la version sans React de Framer Motion), auto-hébergé dans static/assets/motion.min.js
   (la CSP n'autorise que 'self' : pas de CDN).
   Tout est facultatif : si le moteur est absent, ou si l'utilisateur demande moins de mouvement
   (prefers-reduced-motion), chaque fonction applique simplement l'état final, sans animation. */
const FX=(()=>{
 const M=window.Motion,rm=matchMedia("(prefers-reduced-motion:reduce)"),on=()=>!!M&&!rm.matches;
 const EASE=[.22,1,.36,1],SPRING={type:"spring",stiffness:430,damping:34,mass:.9};
 const $$=(r,s)=>[...r.querySelectorAll(s)];
 const A=(el,kf,o)=>{try{return M.animate(el,kf,o)}catch(e){return null}};   // jamais d'exception : au pire, pas d'animation

 /* ── Retour d'appui sur tous les boutons (délégué : fonctionne aussi pour les boutons créés dynamiquement) ── */
 let down=null;
 addEventListener("pointerdown",e=>{
  if(!on()||e.button>0||!e.target.closest)return;
  const b=e.target.closest("button,.umenu a");
  if(!b||b.disabled)return;
  down=b;A(b,{scale:b.offsetWidth>240?.985:.96},{type:"spring",stiffness:700,damping:32})},true);
 const up=()=>{if(!down)return;const b=down;down=null;A(b,{scale:1},{type:"spring",stiffness:520,damping:20})};
 addEventListener("pointerup",up,true);addEventListener("pointercancel",up,true);

 /* ── Onglets : un seul indicateur qui glisse d'un onglet à l'autre (équivalent de layoutId) ── */
 let placed=false;
 function tab(animated=true){
  const nav=$("nav"),p=nav&&nav.querySelector(".nav-pill"),b=nav&&nav.querySelector("button.on");
  if(!p)return;
  if(!b){p.style.opacity=0;return}                    // vue hors onglets (ex. profil) : pas d'indicateur
  if(!b.offsetWidth)return;                            // application masquée : on recalculera à l'affichage
  const x=b.offsetLeft,w=b.offsetWidth,anim=animated&&placed&&on();
  const a=M&&A(p,{x,width:w},anim?SPRING:{duration:0});
  if(!a){p.style.transform=`translateX(${x}px)`;p.style.width=w+"px"}
  p.style.opacity=1;placed=true;
  if(nav.scrollWidth>nav.clientWidth+1)               // mobile : l'onglet actif reste visible
   nav.scrollTo({left:x-(nav.clientWidth-w)/2,behavior:anim?"smooth":"auto"})}

 /* ── Menu utilisateur : apparition / disparition animées (équivalent d'AnimatePresence) ──
    Ordinateur : petit menu déroulant. Mobile (≤ 640 px) : panneau qui monte du bas avec fond assombri.
    L'élément reste dans le DOM tant que l'animation de sortie n'est pas terminée. */
 let mt=0;
 const sheet=()=>matchMedia("(max-width:640px)").matches;
 function menu(el,bd,open){
  const t=++mt,s=sheet();
  if(open){
   el.style.opacity="0";el.classList.add("open");bd&&bd.classList.add("open");
   if(!on()){el.style.opacity="";return}
   A(el,{opacity:[0,1]},{duration:.16});
   A(el,s?{y:["100%","0%"],scale:[1,1]}:{y:[-8,0],scale:[.96,1]},{type:"spring",stiffness:s?380:520,damping:34});
   if(bd)A(bd,{opacity:[0,1]},{duration:.2});
   A($$(el,"[role=menuitem]:not(.hide)"),{opacity:[0,1],x:[-8,0]},{duration:.22,ease:EASE,delay:M.stagger(.035,{startDelay:.05})});
  }else{
   if(!el.classList.contains("open"))return;
   const end=()=>{if(t===mt){el.classList.remove("open");bd&&bd.classList.remove("open")}};
   const a=on()&&A(el,s?{y:"100%",opacity:1}:{opacity:0,y:-6,scale:.97},{duration:.16,ease:"easeIn"});
   if(bd&&on())A(bd,{opacity:0},{duration:.16});
   a?a.then(end):end()}}

 /* ── Transition de page : la vue entre en glissant dans le sens de la navigation ── */
 const ORDER=["dash","carto","suivi","affectation","comptes","journal","note"];
 function view(el,from,to){
  if(!on()||!el)return;
  const d=Math.sign(ORDER.indexOf(to)-ORDER.indexOf(from)),dir=ORDER.includes(from)&&ORDER.includes(to)&&d;
  A(el,dir?{opacity:[0,1],x:[dir*28,0]}:{opacity:[0,1],y:[10,0]},{duration:.34,ease:EASE})}

 /* ── Écran de connexion / application ── */
 function screen(el,lift){
  if(!on()||!el||el.hidden)return;
  A(el,lift?{opacity:[0,1],y:[14,0]}:{opacity:[0,1]},{duration:.4,ease:EASE})}

 /* ── Apparition progressive au défilement ──
    Déclenchée seulement après un changement de vue ou une connexion (arm), jamais à chaque filtre ou saisie,
    pour ne pas rejouer l'animation à chaque rafraîchissement des données. */
 let armed=0;
 const arm=()=>{armed=Date.now()};
 function reveal(root){
  if(!armed||!root||!root.offsetParent)return;
  if(Date.now()-armed>4000){armed=0;return}
  armed=0;
  if(!on())return;
  const T=$$(root,".card,.tools").filter(e=>{const p=e.parentElement.closest(".card,.tools");return !p||!root.contains(p)});
  const vh=innerHeight,first=[],later=[];
  T.forEach(e=>{
   e.style.opacity="0";
   $$(e,".bar i").forEach(i=>{i.dataset.w=i.style.width;i.style.width="0%"});     // les barres se remplissent ensuite
   (e.getBoundingClientRect().top<vh*.95?first:later).push(e)});
  const run=(e,delay)=>{
   const a=A(e,{opacity:[0,1],y:[16,0]},{duration:.45,ease:EASE,delay});
   if(!a)e.style.opacity="";
   $$(e,".bar i[data-w]").forEach(i=>{                  // seulement les barres préparées (celles d'un tableau ré-rendu entre-temps sont déjà exactes)
    const w=i.dataset.w,fill=()=>{i.style.width=w};
    A(i,{width:["0%",w]},{duration:.8,ease:EASE,delay:delay+.15})||fill();
    setTimeout(fill,(delay+1.2)*1000)})};            // filet de sécurité : la valeur exacte est toujours rétablie
  first.forEach((e,i)=>run(e,Math.min(i,9)*.045));
  later.forEach(e=>{
   try{const stop=M.inView(e,()=>{run(e,0);stop()},{margin:"0px 0px -6% 0px"})}
   catch(x){e.style.opacity="";$$(e,".bar i[data-w]").forEach(i=>{i.style.width=i.dataset.w})}})}

 /* ── Compteurs des indicateurs ──
    Après une navigation ou une connexion (même condition que reveal) : de 0 à la valeur, calé sur l'apparition en cascade des cartes.
    Ensuite, quand un filtre change : de la valeur affichée à la nouvelle, sans repartir de 0 (et rien ne bouge si la valeur est identique).
    Le texte exact (data-t) est rétabli à la fin ; sans animation, le texte final est déjà dans la page. */
 const cur={},ctl={};
 const fmtN=(x,d)=>d?x.toFixed(d):Math.round(x).toLocaleString("fr-FR");     // mêmes formats que fmt() et toFixed() de dashboard.js
 function count(root){
  const first=!!armed&&Date.now()-armed<=4000;
  $$(root,"b[data-v]").forEach((b,i)=>{
   const v=+b.dataset.v,d=+b.dataset.d||0,suf=b.dataset.s||"",final=()=>{b.textContent=b.dataset.t;cur[i]=v};
   ctl[i]&&ctl[i].stop();ctl[i]=null;                                              // un tween en cours est interrompu
   const from=first?0:(i in cur?cur[i]:v);
   if(!on()||!isFinite(v)||from===v){final();return}
   const show=x=>{cur[i]=x;b.textContent=fmtN(x,d)+suf};
   show(from);
   ctl[i]=A(from,v,{duration:first?.9:.5,ease:EASE,delay:first?Math.min(i+1,9)*.045+.1:0,onUpdate:show,onComplete:final});
   if(!ctl[i])final()})}

 /* ── Micro-interactions ── */
 const shake=el=>{if(on()&&el)A(el,{x:[0,-9,8,-6,4,0]},{duration:.4})};                  // erreur de connexion
 const pop=el=>{if(on()&&el)A(el,{opacity:[0,1],y:[-4,0]},{duration:.25,ease:EASE})};     // message qui apparaît

 /* Fenêtres de dialogue : entrée animée (le fond est animé en CSS). */
 document.querySelectorAll("dialog").forEach(d=>new MutationObserver(()=>{
  if(d.open&&on())A(d,{opacity:[0,1],y:[14,0],scale:[.97,1]},{type:"spring",stiffness:500,damping:34})
 }).observe(d,{attributes:true,attributeFilter:["open"]}));

 /* L'indicateur d'onglet suit les changements de taille (rotation, redimensionnement, police chargée). */
 const nav=$("nav");
 if(nav&&window.ResizeObserver)new ResizeObserver(()=>tab(false)).observe(nav);
 document.fonts&&document.fonts.ready.then(()=>tab(false));

 return{tab,menu,view,screen,arm,reveal,count,shake,pop};
})();
