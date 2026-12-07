"use strict";
/* Vue « Note » : notation mensuelle de l'équipe (superviseurs, chauffeurs, enquêteurs), catégories 0 à 4 et export PDF.
   Les totaux et les catégories sont calculés par le serveur : l'aperçu du formulaire ne sert qu'à guider la saisie. */
const NT={mois:"",d:null,role:"",q:"",open:false,hm:false,ds:"",go:[],reload:true,t:0,cur:null};
const NROLES=["superviseur","chauffeur","enqueteur"],
 NLAB={superviseur:["Superviseur","Superviseurs"],chauffeur:["Chauffeur","Chauffeurs"],enqueteur:["Enquêteur","Enquêteurs"]},
 NEMO={superviseur:"👔",chauffeur:"🚗",enqueteur:"📋"};   // rubriques repliables, en jaune foncé (voir .ngrp)
const nf=v=>v==null?"—":(+v).toLocaleString("fr-FR",{maximumFractionDigits:2}),
 nmLabel=m=>{const[y,k]=m.split("-"),s=new Date(+y,+k-1,1).toLocaleDateString("fr-FR",{month:"long",year:"numeric"});return s[0].toUpperCase()+s.slice(1)},
 nmAdd=(m,n)=>{const[y,k]=m.split("-").map(Number),d=new Date(y,k-1+n,1);return d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0")},
 nCat=(t,sur=NT.d.total)=>{const c=[...NT.d.categories].reverse().find(c=>t*NT.d.total>=c.de*sur);return c?c.cat:0},   // seuils sur 20 : comparaison sans division
 nSur=p=>p.role=="chauffeur"?NT.d.total_chauffeur:NT.d.total;

/* Historique : dates en heure de Tunis, auteur = { code, nom, role } enregistré par le serveur */
const NHL={presence:"Présence",rentabilite:"Rentabilité",qualite:"Qualité",samedis:"Samedis",jours:"Jours",total:"Total",categorie:"Cat."},
 NACT={create:"Note créée",update:"Note modifiée",delete:"Note supprimée"},
 nWhen=t=>t?new Date(t*1000).toLocaleString("fr-FR",{timeZone:"Africa/Tunis",day:"2-digit",month:"2-digit",year:"numeric",hour:"2-digit",minute:"2-digit"}):"",
 nWho=u=>u?esc(u.nom||u.code||"—"):"—";
function nHist(L,named){
 if(!L.length)return `<p class="nempty">Aucun historique.</p>`;
 return `<ul class="nhl">${L.map(e=>{
  const sur=e.role=="chauffeur"?NT.d.total_chauffeur:NT.d.total,a=e.before,b=e.after,s=b||a,
   det=e.action=="update"?Object.keys(NHL).filter(k=>a&&b&&k in b&&a[k]!==b[k]).map(k=>`${NHL[k]} ${nf(a[k])} → ${nf(b[k])}`).join(" · ")
    :s?`${e.action=="delete"?"Était : ":""}${nf(s.total)} / ${sur}${s.categorie!=null?` · Cat. ${s.categorie}`:""}`:"";
  return `<li class="nhi"><div class="nhh"><b>${NACT[e.action]||esc(e.action)}</b> <span>· ${nWho(e.changedBy)} · ${nWhen(e.changedAt)}</span></div>
   ${named?`<div class="nhw">${esc(e.nom||e.code)} <small>${esc(e.code)}</small></div>`:""}
   ${det?`<div class="nhd">${esc(det)}</div>`:""}${e.reason?`<div class="nhd">${esc(e.reason)}</div>`:""}</li>`}).join("")}</ul>`}
async function histLoad(el,qs,named){
 const t=el._t=(el._t||0)+1;el.textContent="Chargement…";
 try{const r=await api("/api/notes/history?"+qs);if(el._t==t)el.innerHTML=nHist(r.historique,named)}
 catch(x){if(el._t==t)el.textContent=x.message}}
const histMonth=()=>{const el=$("#nhm .nhx");if(el)histLoad(el,"mois="+NT.d.mois,true)};

function noteReset(){Object.assign(NT,{mois:"",d:null,role:"",q:"",open:false,hm:false,ds:"",go:[],reload:true,cur:null});NT.t++}

/* Chargement : le rendu temps réel (Live → render) ne réécrit pas la vue tant qu'on ne l'a pas demandé, pour ne pas effacer une saisie en cours. */
async function note(){
 const el=$("#v-note");
 if(!NT.reload&&NT.d)return;
 NT.reload=false;const t=++NT.t;
 try{
  const d=await api("/api/notes"+(NT.mois?"?mois="+NT.mois:""));
  if(t!=NT.t)return;                       // une requête plus récente (changement de mois) a pris le relais
  NT.d=d;NT.mois=d.mois;noteDraw()}
 catch(e){if(t==NT.t){NT.reload=true;el.innerHTML=`<p role="alert" style="color:var(--rd)">${esc(e.message)}</p>`}}}
const noteRefresh=()=>{NT.reload=true;return note()};

function noteDraw(){
 const d=NT.d,el=$("#v-note"),adm=ROLE=="admin",done=d.equipe.filter(p=>p.note),classes=done.filter(p=>p.role!="chauffeur"),
  roles=NROLES.filter(r=>d.equipe.some(p=>p.role==r)),chs=d.equipe.filter(p=>p.role=="chauffeur"),sups=d.equipe.filter(p=>p.role=="superviseur"),
  opts=sel=>sups.map(s=>`<option value="${esc(s.code)}"${s.code==sel?" selected":""}>${esc(s.nom||s.code)}</option>`).join("");
 if(NT.role&&!roles.includes(NT.role))NT.role="";
 const chip=(r,l,n)=>`<button type="button" class="chip" data-nact="role" data-r="${r}" aria-pressed="${NT.role==r}">${NEMO[r]?`<span aria-hidden="true">${NEMO[r]}</span> `:""}${l} (${n})</button>`;
 el.innerHTML=`<div class="tools">
  <div class="mnav"><button class="btn icon" data-nact="prev" aria-label="Mois précédent" title="Mois précédent">‹</button>
   <label>Mois<input type="month" id="nm" value="${esc(d.mois)}" max="${esc(d.maintenant)}"></label>
   <button class="btn icon" data-nact="next" aria-label="Mois suivant" title="Mois suivant" ${d.mois>=d.maintenant?"disabled":""}>›</button></div>
  <button class="btn p" data-nact="pdf">⬇ Télécharger en PDF</button></div>
 <p id="nerr" role="alert" style="color:var(--rd);margin:0 0 8px"></p>
 <div class="card"><div class="nhead"><h3>${esc(nmLabel(d.mois))}</h3><span>${done.length} / ${d.equipe.length} noté(s)</span></div>
  <div class="ncats">${d.categories.map(c=>`<div class="ncat k${c.cat}"><b>Cat. ${c.cat}</b><span>${c.de}–${c.a} pts</span><strong>${classes.filter(p=>p.note.categorie==c.cat).length}</strong></div>`).join("")}</div>
  <p class="nhint" style="margin:8px 0 0">Les catégories concernent les superviseurs et les enquêteurs. Les chauffeurs sont notés sur ${d.total_chauffeur}, sans catégorie.</p></div>
 <div class="card" style="margin-top:14px"><div class="nfilt">
  <div class="nchips" role="group" aria-label="Filtrer par rôle">${chip("","Tous",d.equipe.length)}${roles.map(r=>chip(r,NLAB[r][1],d.equipe.filter(p=>p.role==r).length)).join("")}</div>
  <input type="search" id="nq" placeholder="Rechercher un nom…" aria-label="Rechercher une personne" autocomplete="off" value="${esc(NT.q)}"></div>
  <div id="nlist"></div></div>
 <details class="card nhm" id="nhm" style="margin-top:14px" ${NT.hm?"open":""}><summary>Historique du mois</summary><div class="nhx"></div></details>
 ${adm?`<details class="card ndrv" id="ndrv" style="margin-top:14px" ${NT.open?"open":""}><summary><span class="ne" aria-hidden="true">🚗</span><span>Gérer les chauffeurs</span> <small>(${chs.length})</small></summary>
  <p class="nhint">Les chauffeurs n’ont pas de compte : ajoutez-les ici, avec leur superviseur. Chaque superviseur ne note que ses chauffeurs (il peut en avoir plusieurs, ou aucun). Supprimer un chauffeur supprime aussi ses notes.</p>
  ${sups.length?`<form id="ndf" class="ndadd"><select name="code_s" aria-label="Superviseur du chauffeur" required><option value="">Superviseur…</option>${opts(NT.ds)}</select>
   <input name="nom" maxlength="60" placeholder="Nom du chauffeur" aria-label="Nom du chauffeur" autocomplete="off" required><button class="btn p">+ Ajouter</button></form>`
   :`<p class="nhint">Créez d’abord un superviseur : un chauffeur est toujours rattaché à un superviseur.</p>`}
  <p id="ndr" role="alert" style="color:var(--rd);margin:6px 0 0"></p>
  <ul class="ndl">${chs.map(p=>`<li><span class="ndn"><b>${esc(p.nom)}</b> <small>${esc(p.code)}</small></span>
   <select class="ndsel" data-c="${esc(p.code)}" aria-label="Superviseur de ${esc(p.nom)}">${p.sup?"":`<option value="" selected disabled>Sans superviseur</option>`}${opts(p.sup)}</select>
   <button class="btn icon d" data-nact="deldrv" data-c="${esc(p.code)}" data-n="${esc(p.nom)}" aria-label="Supprimer le chauffeur ${esc(p.nom)}" title="Supprimer">🗑</button></li>`).join("")}</ul></details>`:""}`;
 noteList();if(NT.hm)histMonth()}

function noteRow(p){
 const n=p.note,sub=p.code;
 return `<li class="nrow"><div class="nwho"><b>${esc(p.nom||p.code)}</b><small>${esc(sub)}</small></div>
  <div class="nsc">${n?`<b>${nf(n.total)}</b><span>/ ${nSur(p)}</span>${n.categorie!=null?`<span class="cat k${n.categorie}">Cat. ${n.categorie}</span>`:""}`:`<span class="nno">Non noté</span>`}</div>
  <button class="btn${n?"":" p"}" data-nact="edit" data-r="${esc(p.role)}" data-k="${esc(p.cle)}" aria-label="${n?"Modifier la note de":"Noter"} ${esc(p.nom)}">${n?"Modifier":"Noter"}</button></li>`}

function noteList(){
 const d=NT.d,q=NT.q.trim().toLowerCase(),
  L=d.equipe.filter(p=>(!NT.role||p.role==NT.role)&&(!q||`${p.nom} ${p.code} ${p.groupe}`.toLowerCase().includes(q))),
  grp=r=>{const g=L.filter(p=>p.role==r);if(!g.length)return"";let last=null;
   const rows=g.map(p=>{const h=r!="superviseur"&&p.sup!==last?(last=p.sup,`<li class="nsub">${esc(p.sup?`${p.sup} · ${p.groupe}`:p.groupe)}</li>`):"";return h+noteRow(p)}).join(""),
    open=q||!NT.go.includes(r);   // pendant une recherche, les rubriques restent dépliées
   return `<details class="ngrp" data-r="${r}" ${open?"open":""}><summary><span class="ne" aria-hidden="true">${NEMO[r]}</span><span>${NLAB[r][1]}</span> <small>(${g.length})</small></summary><ul>${rows}</ul></details>`},
  out=NROLES.map(grp).join("");
 document.querySelectorAll("#v-note .chip").forEach(c=>c.setAttribute("aria-pressed",c.dataset.r==NT.role));
 $("#nlist").innerHTML=out||`<p class="nempty">${d.equipe.length?"Aucun résultat.":"Personne à noter pour le moment."+(ROLE=="admin"?" Ajoutez des chauffeurs ci-dessous.":"")}</p>`}
const noteListD=debounce(noteList,150);

function noteMonth(m){if(m>NT.d.maintenant)m=NT.d.maintenant;if(m==NT.d.mois)return;NT.mois=m;NT.reload=true;note()}

/* Formulaire de saisie (boîte de dialogue partagée #dlg / #frm) */
function noteForm(role,cle){
 const d=NT.d,p=d.equipe.find(x=>x.role==role&&x.cle==cle);if(!p)return;
 const n=p.note||{},B=d.bareme,f=$("#frm"),ch=role=="chauffeur",
  meta=[n.createdBy?`Créée par ${nWho(n.createdBy)} · ${nWhen(n.createdAt)}`:"",n.updatedBy&&n.updatedAt!==n.createdAt?`Modifiée par ${nWho(n.updatedBy)} · ${nWhen(n.updatedAt)}`:""].filter(Boolean),
  fld=(k,l,mx,st)=>`<label><span>${l} <small>(0 à ${mx})</small></span><input type="number" name="${k}" min="0" max="${mx}" step="${st}" inputmode="${st==1?"numeric":"decimal"}" required value="${esc(n[k]??"")}"></label>`;
 f.innerHTML=`<h3>${NLAB[role][0]} · ${esc(p.nom)}</h3>
  <p style="margin:0;color:var(--mu)">${esc(nmLabel(d.mois))}${role!="superviseur"&&p.groupe?" · "+esc(p.groupe):""}</p>
  ${ch?fld("jours","Jours travaillés dans le mois",d.jours_max,1)+`<small class="nhint">Note = jours travaillés ÷ ${d.jours_ref} × ${d.total_chauffeur}, plafonnée à ${d.total_chauffeur}. Maximum : ${d.jours_max} jours (${esc(nmLabel(d.mois))}). Pas de catégorie pour les chauffeurs.</small>`
   :fld("presence","Présence",B.presence,"any")+fld("rentabilite","Rentabilité",B.rentabilite,"any")+fld("qualite","Qualité du travail",B.qualite,"any")+fld("samedis","Samedis travaillés",d.samedis_max,1)
    +`<small class="nhint">Samedis : 1 point par samedi travaillé, ${B.samedis} points au maximum.</small>`}
  <div class="nprev" id="np" aria-live="polite"></div><p id="fe" style="color:var(--rd);margin:0"></p>
  ${meta.length?`<p class="nhint nmeta">${meta.join("<br>")}</p>`:""}
  <details class="nhist" id="nh"><summary>Historique de cette note</summary><div class="nhx"></div></details>
  <div class="nbtns">${p.note?`<button type="button" class="btn d" data-nact="delnote">Supprimer la note</button>`:""}<span></span><button type="button" class="btn" data-act="cancel">Annuler</button><button class="btn p">Enregistrer</button></div>`;
 NT.cur={role,cle,nom:p.nom};
 const prev=()=>{
  const g=k=>{const v=f.elements[k].value;return v===""||isNaN(+v)?null:+v};let t=null;
  if(ch){const j=g("jours");if(j!=null)t=Math.min(d.total_chauffeur,j/d.jours_ref*d.total_chauffeur)}
  else{const a=["presence","rentabilite","qualite","samedis"].map(g);if(a.every(x=>x!=null))t=a[0]+a[1]+a[2]+Math.min(a[3],B.samedis)}
  if(t==null){$("#np").textContent="";return}
  t=Math.round(t*100)/100;const sur=ch?d.total_chauffeur:d.total,c=ch?null:nCat(t);
  $("#np").innerHTML=`<span>Note</span><b>${nf(t)} / ${sur}</b>${ch?"":`<span class="cat k${c}">Catégorie ${c}</span>`}`};
 f.oninput=prev;f.onchange=null;f.onclick=null;     // le formulaire est partagé : on retire les gestionnaires des autres vues
 f.onsubmit=async e=>{e.preventDefault();const sb=f.querySelector(".p");sb.disabled=true;sb.setAttribute("aria-busy","true");
  const b={mois:d.mois,role,cle};[...f.elements].forEach(x=>{if(x.name)b[x.name]=x.value});
  try{await api("/api/notes",{method:"PUT",body:JSON.stringify(b)});dlg.close();noteRefresh()}
  catch(x){$("#fe").textContent=x.message;sb.disabled=false;sb.removeAttribute("aria-busy");FX.shake(dlg)}};
 prev();dlg.showModal()}

async function noteDel(){
 const c=NT.cur;if(!c||!confirm(`Supprimer la note de ${c.nom} pour ${nmLabel(NT.d.mois)} ?`))return;
 try{await api(`/api/notes?mois=${NT.d.mois}&role=${encodeURIComponent(c.role)}&cle=${encodeURIComponent(c.cle)}`,{method:"DELETE"});dlg.close();noteRefresh()}
 catch(x){$("#fe").textContent=x.message}}

/* PDF : récupéré en JS pour réagir proprement si la session a expiré (sinon le navigateur téléchargerait la réponse d'erreur). */
async function notePdf(b){
 const m=$("#nerr");m.textContent="";b.disabled=true;b.setAttribute("aria-busy","true");
 try{const mois=NT.d.mois;await pdfGet("/api/notes/pdf?mois="+mois,`notes_${mois}.pdf`)}
 catch(e){m.textContent=e.message}
 finally{b.disabled=false;b.removeAttribute("aria-busy")}}

/* Chauffeurs (administrateur) */
async function drvAdd(f){
 const nom=f.elements.nom.value.trim(),m=$("#ndr"),b=f.querySelector("button");NT.ds=f.elements.code_s.value;if(!nom)return;
 b.disabled=true;m.textContent="";
 try{await api("/api/drivers",{method:"POST",body:JSON.stringify({nom,code_s:NT.ds})});NT.open=true;await noteRefresh();$("#ndf input")?.focus()}
 catch(x){m.textContent=x.message;b.disabled=false;FX.shake($("#ndrv"))}}
async function drvDel(code,nom){
 if(!confirm(`Supprimer le chauffeur « ${nom} » ? Ses notes seront supprimées avec lui.`))return;
 try{await api(`/api/drivers/${encodeURIComponent(code)}`,{method:"DELETE"});NT.open=true;await noteRefresh()}
 catch(x){const m=$("#ndr");if(m)m.textContent=x.message}}

async function drvMove(s){
 try{await api(`/api/drivers/${encodeURIComponent(s.dataset.c)}`,{method:"PUT",body:JSON.stringify({code_s:s.value})});NT.open=true;await noteRefresh()}
 catch(x){await noteRefresh();const m=$("#ndr");if(m)m.textContent=x.message}}

/* Actions déléguées (la CSP interdit les gestionnaires en ligne) */
document.addEventListener("click",e=>{
 const b=e.target.closest("[data-nact]");if(!b)return;
 const a=b.dataset.nact;
 if(a=="prev"||a=="next")noteMonth(nmAdd(NT.d.mois,a=="prev"?-1:1));
 else if(a=="role"){NT.role=b.dataset.r;noteList()}
 else if(a=="edit")noteForm(b.dataset.r,b.dataset.k);
 else if(a=="delnote")noteDel();
 else if(a=="pdf")notePdf(b);
 else if(a=="deldrv")drvDel(b.dataset.c,b.dataset.n)});
document.addEventListener("input",e=>{if(e.target.id=="nq"){NT.q=e.target.value;noteListD()}});
document.addEventListener("change",e=>{
 if(e.target.id=="nm"&&/^\d{4}-\d{2}$/.test(e.target.value))noteMonth(e.target.value);
 else if(e.target.classList.contains("ndsel"))drvMove(e.target)});
document.addEventListener("submit",e=>{if(e.target.id=="ndf"){e.preventDefault();drvAdd(e.target)}});
document.addEventListener("toggle",e=>{const t=e.target;
 if(t.id=="ndrv")NT.open=t.open;
 else if(t.id=="nhm"){NT.hm=t.open;if(t.open)histMonth()}
 else if(t.classList.contains("ngrp")&&!NT.q){const r=t.dataset.r;NT.go=t.open?NT.go.filter(x=>x!=r):[...new Set([...NT.go,r])]}
 else if(t.id=="nh"&&t.open&&NT.cur)histLoad(t.querySelector(".nhx"),`mois=${NT.d.mois}&role=${NT.cur.role}&cle=${encodeURIComponent(NT.cur.cle)}`,false)},true);
