"use strict";
/* Point d'entrée : connexion, navigation, filtres, actions déléguées, démarrage. */

$("#pwv").onclick=()=>{pwVisible($("#pw").type=="password");$("#pw").focus()};

$("#lf").onsubmit=async e=>{
 e.preventDefault();pwVisible(false);const b=$("#lb");b.disabled=true;b.setAttribute("aria-busy","true");$("#lerr").textContent="";
 try{const s=await api("/api/login",{method:"POST",body:JSON.stringify({login:$("#lg").value,password:$("#pw").value,totp:$("#tp").value})});$("#pw").value="";$("#tp").value="";$("#tl").style.display="none";enter(s)}
 catch(x){if(x.data&&x.data.totp_required){$("#tl").style.display="";$("#tp").focus()}   // administrateur avec double authentification : le serveur réclame le code
  $("#lerr").textContent=x.message;FX.pop($("#lerr"));FX.shake($(".login-card"))}
 finally{b.disabled=false;b.removeAttribute("aria-busy")}};

function enter(s){
 show(s.ok);if(!s.ok)return;
 ME=s;ROLE=s.role;const rl=ROLE=="admin"?"Accès complet":ROLE=="observateur"?"Observateur (lecture seule)":"Superviseur";
 $("#uname").textContent=$("#uname2").textContent=s.name;$("#urole").textContent=$("#urole2").textContent=rl;
 $("#av").textContent=s.name.split(/\s+/).filter(Boolean).slice(0,2).map(w=>w[0].toUpperCase()).join("");
 document.querySelectorAll(".adm").forEach(e=>e.classList.toggle("hide",ROLE!="admin"));
 document.querySelectorAll("[data-roles]").forEach(e=>e.classList.toggle("hide",!e.dataset.roles.split(" ").includes(ROLE)));   // menus propres à certains rôles
 IDLE_S=s.idle_max||300;Idle.start(IDLE_S);setM(false);
 if(s.must_change){forcePw(()=>{ME.must_change=false;startApp()});return}   // mot de passe temporaire : changement obligatoire d'abord
 startApp()}
function startApp(){FX.arm();go("dash");load();Live.start()}

async function logout(){try{await api("/api/logout",{method:"POST"})}catch(e){}endSession(null)}
$("#out").onclick=logout;
async function load(){try{D=await api("/api/data");Live.seen(D.rev);maps();render();$("#err").textContent=""}catch(e){skelClear();$("#err").textContent=e.message}}

/* Squelettes de chargement : affichés tant que les premières données (D) ne sont pas arrivées, puis remplacés par le vrai contenu
   (dash(), grid(), carto()… réécrivent la vue). Le rafraîchissement temps réel, lui, ne montre jamais de squelette. */
const sk=(c,n=1)=>`<span class="sk ${c}"></span>`.repeat(n),
 skRows=(c,n)=>Array.from({length:n},()=>`<tr>${("<td>"+sk("sk-r")).repeat(c)}</tr>`).join("");
function skelOn(v){
 $("#content").setAttribute("aria-busy","true");
 if(v=="dash"){
  const d=$("#v-dash");if(d.classList.contains("loading"))return;
  d.classList.add("loading");
  $("#kpis").innerHTML=Array.from({length:10},()=>`<div class="card kpi">${sk("sk-t")}<b class="sk sk-n"></b></div>`).join("");
  $("#tdel").innerHTML=skRows(5,4);$("#tzda").innerHTML=skRows(7,8);
  (ROLE=="admin"?["cpres","csup"]:ROLE=="observateur"?["csup"]:[]).forEach(i=>$("#"+i).innerHTML=sk("sk-h")+sk("sk-l",3));
  return}
 const el=$("#v-"+v);if(!el||el.querySelector(".sk"))return;
 el.innerHTML=`<div class="tools">${sk("sk-btn")}${sk("sk-in")}</div>`+(v=="carto"
  ?`<div class="card nopad">${sk("sk-map")}</div><div class="card mt14">${sk("sk-h")}${sk("sk-l")}</div>`
  :`<div class="card">${sk("sk-h")+sk("sk-l",6)}</div>`)}
/* Échec du chargement : on enlève tous les squelettes. */
function skelClear(){
 $("#content").removeAttribute("aria-busy");$("#v-dash").classList.remove("loading");
 ["kpis","tdel","tzda","cpres","csup","v-carto","v-suivi","v-affectation","v-comptes","v-journal","v-note","v-profil"].forEach(i=>{const e=$("#"+i);if(e&&e.querySelector(".sk"))e.innerHTML=""})}
function maps(){const r=D.ref;M={dn:{},sc:{},zd:{}};r.delegations.forEach(d=>M.dn[d.code]=d.nom);
 r.sectors.forEach(s=>M.sc[s.code]={...s,dnom:M.dn[s.deleg]});
 r.zda.forEach(z=>{const s=M.sc[z.sect]||{};M.zd[z.code]={...z,snom:s.nom,dnom:s.dnom}});
 $("#fd").innerHTML="<option value=''>Toutes</option>"+r.delegations.map(d=>`<option>${esc(d.nom)}</option>`).join("")}
function go(v){const p=V;V=v;if(v!="dash")stopPresence();if(v=="note"&&p!=v)NT.reload=true;
 document.querySelectorAll("nav button").forEach(x=>{const a=x.dataset.v==v;x.classList.toggle("on",a);a?x.setAttribute("aria-current","page"):x.removeAttribute("aria-current")});
 ["dash","carto","suivi","affectation","comptes","journal","note","profil"].forEach(k=>$("#v-"+k).classList.toggle("hide",k!=v));
 FX.tab();if(p!=v){FX.arm();FX.view($("#v-"+v),p,v);scrollTo(0,0)}render()}
document.querySelectorAll("nav button").forEach(b=>b.onclick=()=>go(b.dataset.v));
/* Menu utilisateur : l'état logique (mo) est séparé de la présence dans le DOM, que FX.menu garde le temps de l'animation de sortie. */
const um=$("#um"),mn=$("#umenu"),bd=$("#umbd");let mo=false;
const setM=o=>{if(o===mo)return;mo=o;$("#ub").setAttribute("aria-expanded",o);FX.menu(mn,bd,o)},
 mitems=()=>[...mn.querySelectorAll("[role=menuitem]:not(.hide)")];
$("#ub").onclick=e=>{e.stopPropagation();setM(!mo);if(mo&&e.detail===0)mitems()[0]?.focus()};   // clavier : focus sur le 1er choix
bd.onclick=()=>setM(false);
document.addEventListener("click",e=>{if(!um.contains(e.target)||e.target.closest("#umenu a,#umenu button"))setM(false)});
document.addEventListener("keydown",e=>{if(e.key=="Escape"&&mo){setM(false);$("#ub").focus()}});
mn.addEventListener("keydown",e=>{const L=mitems(),i=L.indexOf(document.activeElement);let n=-1;
 if(e.key=="ArrowDown")n=(i+1)%L.length;else if(e.key=="ArrowUp")n=(i-1+L.length)%L.length;else if(e.key=="Home")n=0;else if(e.key=="End")n=L.length-1;
 if(n>=0){e.preventDefault();L[n].focus()}});
mn.querySelectorAll("[data-go]").forEach(b=>b.onclick=()=>go(b.dataset.go));
mn.querySelectorAll("[data-manual]").forEach(b=>b.onclick=async()=>{const r=b.dataset.manual;$("#err").textContent="";
 try{await pdfGet("/api/manual/"+r,"manuel_"+({admin:"administrateur"}[r]||r)+".pdf")}catch(e){$("#err").textContent=e.message}});
["f1","f2","fd"].forEach(i=>$("#"+i).oninput=render);
$("#zq").oninput=debounce(tzdaRender,200);$("#zs").oninput=tzdaRender;   // recherche/statut : seul le tableau est recalculé
$("#fr").onclick=()=>{["f1","f2","fd"].forEach(i=>$("#"+i).value="");render()};
/* Rapport détaillé (administrateur) : PDF généré par le serveur, qui refuse tout autre rôle (403). Les dates « Du » / « Au » du tableau de bord, si elles sont renseignées, limitent la période. */
$("#frep").onclick=async e=>{const b=e.currentTarget;if(ROLE!="admin"||b.disabled)return;b.disabled=true;b.setAttribute("aria-busy","true");$("#err").textContent="";
 const q=new URLSearchParams();if($("#f1").value)q.set("du",$("#f1").value);if($("#f2").value)q.set("au",$("#f2").value);
 try{await pdfGet("/api/report/pdf"+(q.toString()?"?"+q:""),"rapport_avancement_"+today()+".pdf")}catch(x){$("#err").textContent=x.message}
 finally{b.disabled=false;b.removeAttribute("aria-busy")}};

/* Interrupteur de thème : l'état affiché suit toujours le thème réel (choix, réglage du système ou autre onglet) ; les graphiques reprennent les nouvelles couleurs. */
const tsw=$("#tsw"),syncTheme=()=>{const dk=Theme.get()==="dark";tsw.setAttribute("aria-checked",dk);tsw.title=dk?"Passer au thème clair":"Passer au thème sombre"};
tsw.onclick=()=>Theme.toggle();
addEventListener("rga:theme",()=>{syncTheme();chartsReset();if(V=="dash"||V=="carto")render()});
syncTheme();
function render(){
 if(!D){skelOn(V);return}
 $("#content").removeAttribute("aria-busy");
 const R=()=>FX.reveal($("#v-"+V));
 if(V=="dash"){ensureChart().then(()=>{if(D&&V=="dash"){$("#v-dash").classList.remove("loading");dash();R();if(ROLE=="admin"&&!presT)startPresence()}}).catch(()=>{skelClear();$("#err").textContent="Impossible de charger les graphiques."});return}
 if(V=="carto"){carto().then(R).catch(()=>{skelClear();$("#err").textContent="Impossible de charger la carte."});return}
 if(V=="comptes"){comptes().then(R);return}
 if(V=="journal"){journal().then(R);return}
 if(V=="note"){note().then(R);return}
 V=="profil"?profil():grid(V);R()}

/* Actions déléguées (remplacent les onclick="…" inline : la CSP n'autorise plus de script en ligne). */
document.addEventListener("click",e=>{
 const b=e.target.closest("[data-act]");if(!b)return;
 const a=b.dataset.act;
 if(a=="add")openForm(b.dataset.n);
 else if(a=="edit")openForm(b.dataset.n,b.dataset.id);
 else if(a=="del")del(b.dataset.n,b.dataset.id);
 else if(a=="cancel")dlg.close();
 else if(a=="chpw")chPw();
 else if(a=="setpw")setPw(b.dataset.c);
 else if(a=="offpw")offPw(b.dataset.c);
 else if(a=="addobs")addObs();
 else if(a=="delobs")delObs(b.dataset.c,b.dataset.n);
 else if(a=="pwclose")$("#pwdlg").close();
 else if(a=="pwcopy")pwCopy();
 else if(a=="stay")Idle.stay();
 else if(a=="idle-out")logout()});
$("#idle").addEventListener("cancel",e=>{e.preventDefault();Idle.stay()});   // Échap = rester connecté

// Le logo est facultatif : s'il ne charge pas, on le retire (remplace onerror inline).
document.querySelectorAll("img.logo").forEach(i=>{const rm=()=>i.remove();i.addEventListener("error",rm);if(i.complete&&!i.naturalWidth)rm()});

const OWNER="Jhinaoui Med"; // nom affiché dans le copyright
$("#ft").textContent=`© ${new Date().toLocaleDateString("en-CA",{timeZone:TZ}).slice(0,4)} ${OWNER} — Tous droits réservés (v2)`;

function boot(){
 api("/api/session").then(s=>{
  if(s.ok)enter(s);
  else{show(false);if(s.expired){IDLE_S=s.idle_max||IDLE_S;$("#lerr").textContent=msgExpired()}}
 }).catch(()=>show(false))}
addEventListener("pageshow",e=>{if(e.persisted)boot()});   // retour arrière (bfcache) : revérifie la session
boot();
