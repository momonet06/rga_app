"use strict";
/* Tableau de bord : graphiques (Chart.js chargé à la demande, après connexion) et tableaux de synthèse. */
let chartLoad;
function ensureChart(){
 if(window.Chart)return Promise.resolve();
 return chartLoad||(chartLoad=new Promise((ok,ko)=>{
  const s=document.createElement("script");s.src=document.body.dataset.chart;s.onload=ok;
  s.onerror=()=>{chartLoad=null;ko(new Error("Chart.js"))};document.head.appendChild(s)}))}
/* Un graphique existant est mis à jour (données seulement) au lieu d'être détruit puis recréé ; chartsReset() sert au changement de thème,
   car les couleurs par défaut de Chart.js ne sont lues qu'à la création. */
function chart(id,cfg){const c=CH[id];
 if(c&&c.canvas&&c.canvas.isConnected){c.data=cfg.data;c.update();return}
 c&&c.destroy();CH[id]=new Chart($("#"+id),cfg)}
function chartsReset(){Object.values(CH).forEach(c=>c&&c.destroy());CH={}}
const cv=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
let C1,C2,C3,C4;
function themeCharts(){
 C1=cv("--ac");C2=cv("--c2");C3=cv("--c3");C4=cv("--c4");
 Chart.defaults.color=cv("--mu");
 Chart.defaults.borderColor=cv("--bd");
 Chart.defaults.font.family=getComputedStyle(document.body).fontFamily;
 Chart.defaults.plugins.legend.labels.usePointStyle=true;
 Chart.defaults.elements.bar.borderRadius=4;
 Chart.defaults.elements.arc.borderColor=cv("--card");
}
function dash(){
 themeCharts();
 supCount();
 const f1=$("#f1").value,f2=$("#f2").value,fd=$("#fd").value;
 const S=D.suivi.filter(r=>(!f1||r.date_jour>=f1)&&(!f2||r.date_jour<=f2)&&(!fd||r.Delegation==fd));
 const zs=Object.values(M.zd).filter(z=>!fd||z.dnom==fd);
 const prev=zs.reduce((a,z)=>a+(+z.expl||0),0),real=S.reduce((a,r)=>a+(+r.nbre_Entretien||0),0);
 const byZ={};S.forEach(r=>byZ[r.ZDA]=(byZ[r.ZDA]||0)+(+r.nbre_Entretien||0));
 const days=[...new Set(S.map(r=>r.date_jour))].sort(),avg=days.length?real/days.length:0;
 const inter=new Set(S.map(r=>r.Interviewer)),aff=new Set(D.affectation.filter(r=>!fd||r.Delegation==fd).map(r=>r.ZDA));
 const cov=Object.keys(byZ).filter(k=>byZ[k]>0).length,rest=Math.max(prev-real,0),affN=[...aff].filter(z=>M.zd[z]).length;
 /* « ZDA couvertes » et « ZDA affectées » : pour un superviseur, le total est celui de la délégation (toutes ses ZDA, y compris celles des
    autres superviseurs), fourni par le serveur sous forme de simples compteurs (ref.zda_par_deleg). Pour l'administrateur, c'est le total des ZDA visibles. */
 const ZD=D.ref.zda_par_deleg,totC=` / ${ZD?D.ref.delegations.filter(d=>!fd||d.nom==fd).reduce((a,d)=>a+(ZD[d.code]||0),0):zs.length}`;
 /* Indicateur = [libellé, texte final, valeur numérique, décimales, suffixe]. Le texte final fait foi ; les 3 derniers champs
    (facultatifs) ne servent qu'au compteur animé de fx.js, qui rétablit toujours le texte exact à la fin. */
 const K=[["Taux d’avancement",pc(real,prev).toFixed(1)+" %",pc(real,prev),1," %"],["Entretiens réalisés",fmt(real),real],["Entretiens prévus",fmt(prev),prev],["Reste à réaliser",fmt(rest),rest],
  ["ZDA touchées",cov+totC,cov,0,totC],["ZDA affectées",affN+totC,affN,0,totC],["Enquêteurs actifs",inter.size,inter.size],
  ["Moyenne / jour",avg.toFixed(1),avg,1],["Jours restants (estim.)",avg?Math.ceil(rest/avg):"—",avg?Math.ceil(rest/avg):null],["Dernière saisie",days.length?days[days.length-1].split("-").reverse().join("/"):"—"]];
 $("#kpis").innerHTML=K.map(k=>`<div class="card kpi"><span>${esc(k[0])}</span><b${k[2]!=null?` data-v="${esc(k[2])}" data-d="${esc(k[3]||0)}" data-s="${esc(k[4]||"")}" data-t="${esc(k[1])}"`:""}>${esc(k[1])}</b></div>`).join("");
 FX.count($("#kpis"));
 const dd={};S.forEach(r=>dd[r.date_jour]=(dd[r.date_jour]||0)+(+r.nbre_Entretien||0));let cu=0;
 chart("ch1",{data:{labels:days.map(d=>d.slice(5).split("-").reverse().join("/")),datasets:[{type:"bar",label:"Par jour",data:days.map(d=>dd[d]),backgroundColor:C1},{type:"line",label:"Cumul",data:days.map(d=>cu+=dd[d]),borderColor:C2,yAxisID:"y2",tension:.2}]},options:{scales:{y2:{position:"right",grid:{drawOnChartArea:false}}}}});
 const dl=D.ref.delegations.map(d=>d.nom).filter(n=>!fd||n==fd),P={},R={};
 Object.values(M.zd).forEach(z=>P[z.dnom]=(P[z.dnom]||0)+(+z.expl||0));S.forEach(r=>R[r.Delegation]=(R[r.Delegation]||0)+(+r.nbre_Entretien||0));
 chart("ch2",{type:"bar",data:{labels:dl,datasets:[{label:"Prévu",data:dl.map(n=>P[n]||0),backgroundColor:C4},{label:"Réalisé",data:dl.map(n=>R[n]||0),backgroundColor:C1}]}});
 const iv={};S.forEach(r=>iv[r.Interviewer]=(iv[r.Interviewer]||0)+(+r.nbre_Entretien||0));const il=Object.keys(iv).sort((a,b)=>iv[b]-iv[a]);
 chart("ch3",{type:"bar",data:{labels:il,datasets:[{label:"Entretiens",data:il.map(n=>iv[n]),backgroundColor:C3}]},options:{indexAxis:"y"}});
 const st=z=>{const r=byZ[z.code]||0;return r&&r>=z.expl?"Terminée":r?"En cours":"Non démarrée"},cnt={Terminée:0,"En cours":0,"Non démarrée":0};zs.forEach(z=>cnt[st(z)]++);
 /* Superviseur : « Non démarrée » = total des ZDA de la délégation (fourni par le serveur, ref.zda_par_deleg) moins celles terminées ou en cours,
    cohérent avec « ZDA couvertes x / total » ; les ZDA des autres superviseurs ne sont jamais envoyées, seulement ce compteur. Administrateur : inchangé. */
 if(ZD){const tot=D.ref.delegations.filter(d=>!fd||d.nom==fd).reduce((a,d)=>a+(ZD[d.code]||0),0);cnt["Non démarrée"]=Math.max(tot-cnt["Terminée"]-cnt["En cours"],0)}
 chart("ch4",{type:"doughnut",data:{labels:Object.keys(cnt),datasets:[{data:Object.values(cnt),backgroundColor:[C1,C2,C4]}]}});
 $("#tdel").innerHTML="<tr><th>Délégation<th class=n>ZDA<th class=n>Prévu<th class=n>Réalisé<th>Avancement"+dl.map(n=>{const zz=zs.filter(z=>z.dnom==n),p=P[n]||0,r=R[n]||0;
  return`<tr><td>${esc(n)}<td class=n>${zz.length}<td class=n>${fmt(p)}<td class=n>${fmt(r)}<td><div style="display:flex;gap:8px;align-items:center"><div class=bar style="flex:1"><i style="width:${pc(r,p)}%"></i></div>${pc(r,p).toFixed(0)}%</div>`}).join("");
 ZCTX={zs,st,byZ};tzdaRender()}

/* Tableau « détail par ZDA » : seul ce tableau est recalculé quand on tape dans la recherche ou change le statut (pas les graphiques). */
let ZCTX;
function tzdaRender(){
 if(!ZCTX)return;
 const{zs,st,byZ}=ZCTX,q=$("#zq").value.toLowerCase(),sf=$("#zs").value,LIM=300,
  L=zs.filter(z=>(!sf||st(z)==sf)&&(!q||`${z.code} ${z.snom}`.toLowerCase().includes(q)));
 $("#tzda").innerHTML="<tr><th>ZDA<th>Secteur<th>Délégation<th class=n>Prévu<th class=n>Réalisé<th>Avancement<th>Statut"+L.slice(0,LIM).map(z=>{const r=byZ[z.code]||0,s=st(z);return`<tr><td>${esc(z.code)}<td>${esc(z.snom)}<td>${esc(z.dnom)}<td class=n>${esc(z.expl)}<td class=n>${r}<td><div class=bar><i style="width:${pc(r,z.expl)}%"></i></div><td><span class="tag ${s=="Terminée"?"t1":s=="En cours"?"t2":""}">${s}</span>`}).join("")+
  (L.length>LIM?`<tr><td colspan=7 style="color:var(--mu)">Affichage de ${LIM} ZDA sur ${fmt(L.length)} : affinez la recherche ou le statut pour voir les autres.`:"")}

/* Card « Enquêteurs par superviseur » (administrateur et observateur) : calculée côté navigateur à partir de ref.supervisors / ref.interviewers,
   que l'administrateur reçoit en entier. */
function supCount(){
 const el=$("#csup");if(!el||!["admin","observateur"].includes(ROLE))return;
 const N={};D.ref.interviewers.forEach(i=>N[i.code_s]=(N[i.code_s]||0)+1);
 const L=D.ref.supervisors.map(s=>({nom:s.nom,code:s.code,n:N[s.code]||0})).sort((a,b)=>b.n-a.n||a.nom.localeCompare(b.nom,"fr"));
 const known=new Set(D.ref.supervisors.map(s=>s.code)),orph=D.ref.interviewers.filter(i=>!known.has(i.code_s)).length,tot=D.ref.interviewers.length;
 el.innerHTML=`<h3>Enquêteurs par superviseur <span class="tag">${fmt(tot)} enquêteur(s)</span></h3>`+(L.length?`<div class="tw"><table><tr><th>Superviseur<th class=n>Enquêteurs</tr>`+
  L.map(x=>`<tr><td>${esc(x.nom)} <small style="color:var(--mu)">${esc(x.code)}</small><td class=n>${x.n}`).join("")+
  (orph?`<tr><td><i>Sans superviseur</i><td class=n>${orph}`:"")+`</table></div>`:`<p style="color:var(--mu)">Aucun superviseur.</p>`)}

/* Card « Superviseurs connectés » (administrateur). Les durées sont calculées avec l'heure du serveur (pas de décalage d'horloge).
   Le sondage (30 s) n'est pas une activité : /api/presence ne prolonge pas la session. */
let presT;
function ago(s){
 if(s<60)return"à l’instant";
 const m=Math.floor(s/60);if(m<60)return`il y a ${m} min`;
 const h=Math.floor(m/60);if(h<24)return`il y a ${h} h`;
 const d=Math.floor(h/24);return`il y a ${d} j`}
const stamp=t=>new Date(t*1000).toLocaleString("fr-FR",{timeZone:TZ,day:"2-digit",month:"2-digit",year:"numeric",hour:"2-digit",minute:"2-digit"});
function renderPresence(j){
 const el=$("#cpres");if(!el||ROLE!="admin")return;
 const L=j.superviseurs,on=L.filter(x=>x.en_ligne).length;
 el.innerHTML=`<h3>Status des Connections <span class="tag ${on?"t1":""}">${on} / ${L.length}</span> <small style="color:var(--mu);font-weight:400">heure de Tunis</small></h3>`+(L.length?`<div class="tw"><table><tr><th>Superviseur<th>État<th>Dernier accès<th>Dernière connexion</tr>`+
  L.map(x=>`<tr><td>${esc(x.nom)} <small style="color:var(--mu)">${esc(x.code)}</small><td><span class="tag ${x.en_ligne?"t1":""}">${x.en_ligne?"● En ligne":"Hors ligne"}</span><td>${x.last_seen?`${ago(Math.max(0,j.now-x.last_seen))} <small style="color:var(--mu)">(${stamp(x.last_seen)})</small>`:"Jamais connecté"}<td>${x.last_login?stamp(x.last_login):"—"}`).join("")+`</table></div>`:`<p style="color:var(--mu)">Aucun compte superviseur actif.</p>`)}
async function presence(){
 try{renderPresence(await api("/api/presence"))}
 catch(e){/* 401 : api() ferme déjà la session ; autre erreur : on garde l'affichage précédent */
  const c=$("#cpres");if(c&&c.querySelector(".sk"))c.innerHTML=""}}
/* Premier affichage de la card ; ensuite Live (live.js) la met à jour toutes les 5 s avec /api/changes. */
function startPresence(){presT=true;presence()}
function stopPresence(){presT=null}
