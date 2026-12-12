"use strict";
/* Vue « Journal » (administrateur) : piste d'audit des saisies, lue via GET /api/audit. Lecture seule.
   Pas de rafraîchissement automatique (live.js l'ignore : les filtres sont des champs de saisie) : bouton « Actualiser ». */
const JN={sheet:"",action:"",actor:"",rows:[],next:null};
const JN_ACT={create:["Création","tag t1"],update:["Modification","tag"],delete:["Suppression","tag"]},
 JN_SHEET={suivi:"Suivi",affectation:"Affectation"};
const jnWhen=iso=>new Date(iso).toLocaleString("fr-FR",{timeZone:TZ,day:"2-digit",month:"2-digit",year:"numeric",hour:"2-digit",minute:"2-digit",second:"2-digit"});
const jnLabel=(sheet,k)=>{const c=(typeof COLS!="undefined"&&COLS[sheet]||[]).find(x=>x[0]==k);return c?c[1]:k};
const jnVal=v=>v==null||v===""?"∅":/^\d{4}-\d{2}-\d{2}$/.test(v)?v.split("-").reverse().join("/"):v;
function jnDetail(e){
 if(e.changes)return Object.entries(e.changes).map(([k,[a,b]])=>`${esc(jnLabel(e.sheet,k))} : ${esc(jnVal(a))} → ${esc(jnVal(b))}`).join(" ; ");
 return Object.entries(e.after||e.before||{}).map(([k,v])=>`${esc(jnLabel(e.sheet,k))}=${esc(jnVal(v))}`).join(" ; ")}
const jnRow=e=>{const a=JN_ACT[e.action]||[e.action,"tag"];
 return `<tr><td>${esc(jnWhen(e.at))}<td>${esc(e.actor_name||"")} <small style="color:var(--mu)">${esc(e.actor||"")}</small><td><span class="${a[1]}">${esc(a[0])}</span><td>${esc(JN_SHEET[e.sheet]||e.sheet||"")}<td>${jnDetail(e)}`};
const jnOpts=(list,v)=>list.map(([k,t])=>`<option value="${esc(k)}"${k==v?" selected":""}>${esc(t)}</option>`).join("");

async function journal(more){
 const el=$("#v-journal");
 try{
  const q=new URLSearchParams({limit:100});
  ["sheet","action","actor"].forEach(k=>{if(JN[k])q.set(k,JN[k])});
  if(more&&JN.next)q.set("before",JN.next);
  const r=await api("/api/audit?"+q);
  JN.rows=more?JN.rows.concat(r.items):r.items;JN.next=r.next}
 catch(x){el.innerHTML=`<div class=card><p role=alert style="color:var(--rd)">${esc(x.message)}</p></div>`;return}
 el.innerHTML=`<div class=card><h3>Journal des saisies <span class=tag>${JN.rows.length}${JN.next?"+":""} entrée(s)</span></h3>
<p style="color:var(--mu)">Qui a créé, modifié ou supprimé une saisie de suivi ou une affectation (heure de Tunis). Ce journal est en lecture seule : il ne peut être ni modifié ni effacé depuis l’application.</p>
<div class=tools><label>Feuille<select id="jn-sheet">${jnOpts([["","Toutes"],["suivi","Suivi"],["affectation","Affectations"]],JN.sheet)}</select></label>
<label>Action<select id="jn-action">${jnOpts([["","Toutes"],["create","Créations"],["update","Modifications"],["delete","Suppressions"]],JN.action)}</select></label>
<label>Compte<input id="jn-actor" placeholder="S01, admin…" maxlength="32" value="${esc(JN.actor)}"></label>
<button class=btn id="jn-refresh">Actualiser</button></div>
${JN.rows.length?`<div class=tw><table><tr><th>Date<th>Compte<th>Action<th>Feuille<th>Détail</tr>${JN.rows.map(jnRow).join("")}</table></div>`:`<p style="color:var(--mu)">Aucune entrée.</p>`}
<div style="text-align:center;margin-top:10px">${JN.next?`<button class=btn id="jn-more">Afficher plus</button>`:""}</div></div>`;
 const set=(id,k)=>{$(id).onchange=e=>{JN[k]=e.target.value.trim();journal()}};   // « change » (pas « input ») : la saisie n'est pas interrompue par un redessin
 set("#jn-sheet","sheet");set("#jn-action","action");set("#jn-actor","actor");
 $("#jn-refresh").onclick=()=>journal();
 const m=$("#jn-more");if(m)m.onclick=()=>journal(true)}
