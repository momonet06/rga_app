"use strict";
/* Profil, changement de mot de passe et gestion des comptes superviseurs (administrateur). */
function profil(){const el=$("#v-profil"),r=D.ref,s=r.supervisors[0]||{},adm=ROLE=="admin",obs=ROLE=="observateur";
 const prev=r.zda.reduce((a,z)=>a+(+z.expl||0),0),real=D.suivi.reduce((a,x)=>a+(+x.nbre_Entretien||0),0),row=(k,v)=>`<tr><th style="width:42%">${esc(k)}<td>${esc(v||"—")}`;
 el.innerHTML=`<div class="grid c2"><div class=card><h3>Mon profil</h3><table>${adm?row("Compte","Administrateur")+row("Double authentification",ME.totp?"Activée":"Non activée — recommandée")+(ME.contact&&ME.contact.phone?row(ME.contact.name||"Contact",ME.contact.phone):""):obs?row("Compte","Observateur (lecture seule)")+row("Identifiant",ME.code)+row("Nom",ME.name):row("Identifiant",s.code)+row("Nom",s.nom)+row("E-mail",s.email)+row("Téléphone",s.gsm)+row("Délégations",r.delegations.map(d=>d.nom).join(", "))+row("ZDA affectées",r.zda.length)+row("Exploitations prévues",fmt(prev))+row("Entretiens réalisés",fmt(real))+row("Avancement",pc(real,prev).toFixed(1)+" %")}</table></div>
 <div class=card><h3>Changer mon mot de passe</h3>${adm?'<p style="color:var(--mu)">Le mot de passe administrateur se modifie dans la variable d’environnement <b>APP_PASSWORD</b> de l’hébergeur, ou contactez le créateur de l’application : <b><i>Jhinaoui Med</i></b></p>':`<div class=grid style="gap:10px"><label>Mot de passe actuel<input type=password id=pf0 autocomplete=current-password></label><label>Nouveau mot de passe (8 caractères min.)<input type=password id=pf1 autocomplete=new-password></label><label>Confirmer le nouveau mot de passe<input type=password id=pf2 autocomplete=new-password></label><p id=pfm style="margin:0"></p><button class="btn p" data-act="chpw">Enregistrer</button></div>`}</div></div>
 ${adm||obs?"":`<div class=card style="margin-top:14px"><h3>Mes enquêteurs (${r.interviewers.length})</h3><div class=tw><table><tr><th>Code<th>Nom</tr>${r.interviewers.map(i=>`<tr><td>${esc(i.code)}<td>${esc(i.nom)}`).join("")}</table></div></div>`}`}
async function chPw(){const m=$("#pfm"),c=$("#pf0").value,n=$("#pf1").value;m.style.color="var(--rd)";
 if(n!=$("#pf2").value){m.textContent="La confirmation ne correspond pas";return}
 try{await api("/api/profile/password",{method:"POST",body:JSON.stringify({current:c,new:n})});["pf0","pf1","pf2"].forEach(i=>$("#"+i).value="");m.style.color="var(--ac)";m.textContent="Mot de passe modifié ✔"}catch(e){m.textContent=e.message}}
async function comptes(){const el=$("#v-comptes");try{const[U,O]=await Promise.all([api("/api/users"),api("/api/observers")]);
 el.innerHTML=`<div class=card><h3>Gestion des Comptes</h3><p style="color:var(--mu)">Comptes des Superviseurs. <i>Identifiant= Code Superviseur (S01,S02...).</i></p><div class=tw><table><tr><th>Identifiant<th>Superviseur<th>Compte<th></tr>${U.map(u=>`<tr><td>${esc(u.code)}<td>${esc(u.nom)}<td>${u.actif?'<span class="tag t1">Actif</span>':'<span class=tag>Non créé</span>'}<td style="white-space:nowrap"><button class=btn data-c="${esc(u.code)}" data-act="setpw">${u.actif?"Réinitialiser":"Créer"}</button> ${u.actif?`<button class="btn d" data-c="${esc(u.code)}" data-act="offpw">Désactiver</button>`:""}`).join("")}</table></div></div>
 <div class=card style="margin-top:14px"><h3>Observateurs <span class=tag>${O.length}</span></h3><p style="color:var(--mu)">Comptes en <b>lecture seule</b> : tableau de bord (sans le statut des connexions) et cartographie. <i>Identifiant = O01, O02…</i></p>
 <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:6px"><input id="obn" maxlength="60" placeholder="Nom de l’observateur" aria-label="Nom de l’observateur" autocomplete="off" style="flex:1 1 180px;min-width:0"><button class="btn p" data-act="addobs">+ Ajouter</button></div>
 <p id="obe" role="alert" style="color:var(--rd);margin:0 0 8px"></p>
 ${O.length?`<ul class="oul">${O.map(u=>`<li><div class="oin"><b>${esc(u.nom)}</b> <small>${esc(u.code)}</small> ${u.actif?'<span class="tag t1">Actif</span>':'<span class=tag>Désactivé</span>'}</div>
  <div class="oact"><button class=btn data-c="${esc(u.code)}" data-act="setpw">${u.actif?"Réinitialiser":"Activer"}</button>${u.actif?`<button class="btn d" data-c="${esc(u.code)}" data-act="offpw">Désactiver</button>`:""}<button class="btn d" data-c="${esc(u.code)}" data-n="${esc(u.nom)}" data-act="delobs">Supprimer</button></div>`).join("")}</ul>`:'<p style="color:var(--mu);margin:0">Aucun observateur pour le moment.</p>'}</div>`}catch(e){el.textContent=e.message}}
async function addObs(){
 const i=$("#obn"),m=$("#obe"),nom=i.value.trim();m.textContent="";
 if(!nom){m.textContent="Saisissez le nom de l’observateur";i.focus();return}
 try{const r=await api("/api/observers",{method:"POST",body:JSON.stringify({nom})});pwShow(r.code,r.password);comptes()}
 catch(x){m.textContent=x.message}}
async function delObs(c,n){if(!confirm(`Supprimer l’observateur « ${n} » ? Son compte sera supprimé.`))return;try{await api(`/api/observers/${encodeURIComponent(c)}`,{method:"DELETE"});comptes()}catch(e){alert(e.message)}}
document.addEventListener("keydown",e=>{if(e.key=="Enter"&&e.target.id=="obn"){e.preventDefault();addObs()}});
/* Boîte de dialogue des mots de passe (remplace prompt()/alert()) : saisie masquée, mot de passe généré affiché avec un bouton « Copier ». */
const pwBox=html=>{const d=$("#pwdlg");d.innerHTML=`<form method="dialog" id="pwf">${html}</form>`;if(!d.open)d.showModal();return d},
 pwErr=m=>`<p id="pwe" role="alert" style="color:var(--rd);margin:0">${esc(m||"")}</p>`;
function setPw(c){
 const d=pwBox(`<h3 id="pwt">Mot de passe de ${esc(c)}</h3>
  <p style="margin:0;color:var(--mu)">Laissez vide pour en générer un automatiquement. Ce mot de passe est temporaire : l’utilisateur devra le remplacer dès sa première connexion.</p>
  <label>Mot de passe temporaire (facultatif, 8 caractères min.)<input type="password" id="sp1" autocomplete="new-password"></label>${pwErr()}
  <div style="display:flex;gap:8px;justify-content:flex-end"><button type="button" class="btn" data-act="pwclose">Annuler</button><button class="btn p">Valider</button></div>`);
 d.oncancel=null;
 $("#pwf").onsubmit=async e=>{e.preventDefault();const sb=e.target.querySelector(".p");sb.disabled=true;
  try{const r=await api(`/api/users/${encodeURIComponent(c)}/password`,{method:"POST",body:JSON.stringify({password:$("#sp1").value})});pwShow(c,r.password);comptes()}
  catch(x){$("#pwe").textContent=x.message;sb.disabled=false;FX.shake(d)}}}
function pwShow(c,p){
 pwBox(`<h3 id="pwt">Mot de passe créé</h3>
  <label>Identifiant<input id="rv0" readonly value="${esc(c)}"></label>
  <label>Mot de passe temporaire<input id="rv1" readonly value="${esc(p)}" autocomplete="off" spellcheck="false"></label>
  <p style="margin:0;color:var(--mu)">Notez-le ou copiez-le maintenant : il ne sera plus affiché. L’utilisateur devra le remplacer à sa première connexion.</p>
  <p id="pwc" role="status" style="margin:0;color:var(--ac)"></p>
  <div style="display:flex;gap:8px;justify-content:flex-end"><button type="button" class="btn" data-act="pwcopy">Copier</button><button type="button" class="btn p" data-act="pwclose">Fermer</button></div>`);
 $("#rv1").select()}
async function pwCopy(){
 const i=$("#rv1"),m=$("#pwc");
 try{await navigator.clipboard.writeText(i.value);m.textContent="Mot de passe copié ✔"}
 catch(e){i.focus();i.select();m.textContent=document.execCommand&&document.execCommand("copy")?"Mot de passe copié ✔":"Sélectionné : faites Ctrl+C pour le copier."}}
/* Mot de passe temporaire : le superviseur doit le remplacer avant d'accéder aux données (le serveur le impose aussi). */
function forcePw(done){
 const d=pwBox(`<h3 id="pwt">Choisissez votre mot de passe</h3>
  <p style="margin:0;color:var(--mu)">Votre mot de passe est temporaire. Pour continuer, définissez un mot de passe personnel (8 caractères minimum).</p>
  <label>Mot de passe temporaire<input type="password" id="fp0" autocomplete="current-password" required></label>
  <label>Nouveau mot de passe<input type="password" id="fp1" autocomplete="new-password" minlength="8" required></label>
  <label>Confirmer le nouveau mot de passe<input type="password" id="fp2" autocomplete="new-password" required></label>${pwErr()}
  <div style="display:flex;gap:8px;justify-content:flex-end"><button type="button" class="btn" data-act="idle-out">Se déconnecter</button><button class="btn p">Enregistrer</button></div>`);
 d.oncancel=e=>e.preventDefault();   // Échap ne contourne pas le changement obligatoire
 $("#fp0").focus();
 $("#pwf").onsubmit=async e=>{e.preventDefault();const m=$("#pwe"),sb=e.target.querySelector(".p");
  if($("#fp1").value!=$("#fp2").value){m.textContent="La confirmation ne correspond pas";return}
  sb.disabled=true;
  try{await api("/api/profile/password",{method:"POST",body:JSON.stringify({current:$("#fp0").value,new:$("#fp1").value})});
   d.oncancel=null;d.close();d.innerHTML="";done()}
  catch(x){m.textContent=x.message;sb.disabled=false;FX.shake(d)}}}
async function offPw(c){if(!confirm("Désactiver ce compte ?"))return;try{await api(`/api/users/${encodeURIComponent(c)}`,{method:"DELETE"});comptes()}catch(e){alert(e.message)}}
