"use strict";
/* Point d'entrée : connexion, navigation, filtres, actions déléguées, démarrage. */

$("#lf").onsubmit=async e=>{
 e.preventDefault();const b=$("#lb");b.disabled=true;$("#lerr").textContent="";
 try{const s=await api("/api/login",{method:"POST",body:JSON.stringify({login:$("#lg").value,password:$("#pw").value})});$("#pw").value="";enter(s)}
 catch(x){$("#lerr").textContent=x.message}
 finally{b.disabled=false}};

function enter(s){
 show(s.ok);if(!s.ok)return;
 ME=s;ROLE=s.role;const rl=ROLE=="admin"?"Accès complet":"Superviseur";
 $("#uname").textContent=$("#uname2").textContent=s.name;$("#urole").textContent=$("#urole2").textContent=rl;
 $("#av").textContent=s.name.split(/\s+/).filter(Boolean).slice(0,2).map(w=>w[0].toUpperCase()).join("");
 document.querySelectorAll(".adm").forEach(e=>e.classList.toggle("hide",ROLE!="admin"));
 IDLE_S=s.idle_max||300;Idle.start(IDLE_S);go("dash");load()}

async function logout(){try{await api("/api/logout",{method:"POST"})}catch(e){}endSession(null)}
$("#out").onclick=logout;
async function load(){try{D=await api("/api/data");maps();render();$("#err").textContent=""}catch(e){$("#err").textContent=e.message}}
function maps(){const r=D.ref;M={dn:{},sc:{},zd:{}};r.delegations.forEach(d=>M.dn[d.code]=d.nom);
 r.sectors.forEach(s=>M.sc[s.code]={...s,dnom:M.dn[s.deleg]});
 r.zda.forEach(z=>{const s=M.sc[z.sect]||{};M.zd[z.code]={...z,snom:s.nom,dnom:s.dnom}});
 $("#fd").innerHTML="<option value=''>Toutes</option>"+r.delegations.map(d=>`<option>${esc(d.nom)}</option>`).join("")}
function go(v){V=v;document.querySelectorAll("nav button").forEach(x=>x.classList.toggle("on",x.dataset.v==v));
 ["dash","suivi","affectation","comptes","profil"].forEach(k=>$("#v-"+k).classList.toggle("hide",k!=v));render()}
document.querySelectorAll("nav button").forEach(b=>b.onclick=()=>go(b.dataset.v));
const um=$("#um"),mn=$("#umenu"),setM=o=>{mn.classList.toggle("open",o);$("#ub").setAttribute("aria-expanded",o)};
$("#ub").onclick=e=>{e.stopPropagation();setM(!mn.classList.contains("open"))};
document.addEventListener("click",e=>{if(!um.contains(e.target)||e.target.closest("#umenu a,#umenu button"))setM(false)});
document.addEventListener("keydown",e=>{if(e.key=="Escape")setM(false)});
mn.querySelectorAll("[data-go]").forEach(b=>b.onclick=()=>go(b.dataset.go));
["f1","f2","fd","zq","zs"].forEach(i=>$("#"+i).oninput=render);
$("#fr").onclick=()=>{["f1","f2","fd"].forEach(i=>$("#"+i).value="");render()};

matchMedia("(prefers-color-scheme:dark)").addEventListener("change",()=>render());
function render(){
 if(!D)return;
 if(V=="dash"){ensureChart().then(()=>{if(D&&V=="dash")dash()}).catch(()=>{$("#err").textContent="Impossible de charger les graphiques."});return}
 V=="comptes"?comptes():V=="profil"?profil():grid(V)}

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
 else if(a=="stay")Idle.stay();
 else if(a=="idle-out")logout()});
$("#idle").addEventListener("cancel",e=>{e.preventDefault();Idle.stay()});   // Échap = rester connecté

// Le logo est facultatif : s'il ne charge pas, on le retire (remplace onerror inline).
document.querySelectorAll("img.logo").forEach(i=>{const rm=()=>i.remove();i.addEventListener("error",rm);if(i.complete&&!i.naturalWidth)rm()});

const OWNER="Jhinaoui Med"; // nom affiché dans le copyright
$("#ft").textContent=`© ${new Date().getFullYear()} ${OWNER} — Tous droits réservés (v2)`;

function boot(){
 api("/api/session").then(s=>{
  if(s.ok)enter(s);
  else{show(false);if(s.expired){IDLE_S=s.idle_max||IDLE_S;$("#lerr").textContent=msgExpired()}}
 }).catch(()=>show(false))}
addEventListener("pageshow",e=>{if(e.persisted)boot()});   // retour arrière (bfcache) : revérifie la session
boot();
