"use strict";
/* Vues « Suivi journalier » et « Affectations » : tableau filtrable + formulaire d'ajout/modification. */
const COLS={suivi:[["date_jour","Date"],["Delegation","Délégation"],["ZDA","ZDA"],["Interviewer","Enquêteur"],["nbre_Entretien","Entretiens"]],
 affectation:[["Jour","Jour"],["Delegation","Délégation"],["Secteur","Secteur"],["ZDA","ZDA"],["Supervisor","Superviseur"]]};
function grid(n){const rows=[...D[n]].reverse(),el=$("#v-"+n);
 el.innerHTML=`<div class=tools><button class="btn p" data-act="add" data-n="${n}">+ Ajouter</button><label>Recherche<input id="q-${n}" placeholder="Filtrer…"></label><span style="color:var(--mu)">${rows.length} ligne(s)</span></div><div class=card><div class=tw><table><tr>${COLS[n].map(c=>`<th>${c[1]}`).join("")}<th></tr><tbody id="b-${n}"></tbody></table></div></div>`;
 const body=()=>{const q=$("#q-"+n).value.toLowerCase();$("#b-"+n).innerHTML=rows.filter(r=>!q||JSON.stringify(r).toLowerCase().includes(q)).map(r=>`<tr>${COLS[n].map(c=>`<td>${esc(c[0].match(/date|Jour/)&&r[c[0]]?r[c[0]].split("-").reverse().join("/"):r[c[0]]??"")}`).join("")}<td style="white-space:nowrap"><button class="btn icon" data-act="edit" data-n="${n}" data-id="${r.id}" aria-label="Modifier" title="Modifier">✎</button> <button class="btn icon d" data-act="del" data-n="${n}" data-id="${r.id}" aria-label="Supprimer" title="Supprimer">🗑</button>`).join("")};
 $("#q-"+n).oninput=body;body()}
const opt=(a,v)=>a.map(x=>`<option ${x==v?"selected":""}>${esc(x)}</option>`).join("");
function openForm(n,id){const r=id?D[n].find(x=>x.id==id):{},d=D.ref,dl=n=="suivi"?[...new Set(D.affectation.filter(a=>M.zd[a.ZDA]).map(a=>M.zd[a.ZDA].dnom))]:d.delegations.map(x=>x.nom);if(!dl.length){alert("Aucune ZDA dans la liste des affectations : ajoutez d’abord une affectation.");return}const dn=dl.includes(r.Delegation)?r.Delegation:dl[0],dcode=Object.keys(M.dn).find(k=>M.dn[k]==dn);
 const sects=()=>d.sectors.filter(s=>s.deleg==dcode);
 $("#frm").innerHTML=`<h3>${id?"Modifier":"Ajouter"}</h3><label>Date<input type=date name=d required value="${esc(r.date_jour||r.Jour||new Date().toISOString().slice(0,10))}"></label>
 <label>Délégation<select name=g>${opt(dl,dn)}</select></label>
 ${n=="suivi"?`<label>ZDA<select name=z></select></label><label>Enquêteur<select name=i></select><small id=sup style="color:var(--mu)"></small></label><label><span>Entretiens <i style="color:var(--ac);font-weight:700;font-style:normal">Approuvés</i></span><input type=number min=0 name=n required value="${esc(r.nbre_Entretien??"")}"></label>`
 :`<label>Secteur<select name=s></select></label><label>ZDA<select name=z></select></label><label>Superviseur<select name=p>${opt(d.supervisors.map(x=>x.nom),r.Supervisor)}</select></label>`}
 <p id=fe style="color:var(--rd);margin:0"></p><div style="display:flex;gap:8px;justify-content:flex-end"><button type=button class=btn data-act="cancel">Annuler</button><button class="btn p">Enregistrer</button></div>`;
 const f=$("#frm"),fill=()=>{const code=Object.keys(M.dn).find(k=>M.dn[k]==f.g.value);
  if(n=="suivi"){f.z.innerHTML=[...new Set(D.affectation.filter(a=>M.zd[a.ZDA]?.dnom==f.g.value).map(a=>a.ZDA))].map(z=>`<option value="${esc(z)}" ${z==r.ZDA?"selected":""}>${esc(z)} — ${esc(M.zd[z].snom)} (${esc(M.zd[z].expl)})</option>`).join("");ints()}
  else{f.s.innerHTML=d.sectors.filter(s=>s.deleg==code).map(s=>`<option value="${esc(s.code)}" ${s.nom==r.Secteur?"selected":""}>${esc(s.nom)}</option>`).join("");zf()}},
  zf=()=>{f.z.innerHTML=d.zda.filter(z=>z.sect==f.s.value).map(z=>`<option ${z.code==r.ZDA?"selected":""}>${esc(z.code)}</option>`).join("")};
 const ints=()=>{const z=+f.z.value,rw=D.affectation.filter(a=>a.ZDA==z),m=rw.filter(a=>a.Jour==f.d.value),sp=[...new Set((m.length?m:rw).map(a=>a.Supervisor))],cd=new Set(d.supervisors.filter(s=>sp.includes(s.nom)).map(s=>s.code)),L=d.interviewers.filter(i=>cd.has(i.code_s));
 f.i.innerHTML=L.map(i=>`<option ${i.nom==r.Interviewer?"selected":""}>${esc(i.nom)}</option>`).join("");$("#sup").textContent="Superviseur : "+(sp.join(", ")||"—")+" · "+L.length+" enquêteur(s)"};
 f.g.onchange=()=>{r.ZDA=r.Secteur=null;fill()};if(n=="affectation")f.s.onchange=zf;else{f.z.onchange=ints;f.d.onchange=ints}fill();
 f.onsubmit=async e=>{e.preventDefault();const b=n=="suivi"?{date_jour:f.d.value,Delegation:f.g.value,ZDA:f.z.value,Interviewer:f.i.value,nbre_Entretien:f.n.value}
  :{Jour:f.d.value,Delegation:f.g.value,Secteur:M.sc[f.s.value]?.nom,ZDA:f.z.value,Supervisor:f.p.value};
  const sb=f.querySelector(".p");sb.disabled=true;sb.setAttribute("aria-busy","true");sb.textContent="Enregistrement…";
  try{await api(`/api/${n}${id?"/"+id:""}`,{method:id?"PUT":"POST",body:JSON.stringify(b)});dlg.close();await load()}catch(x){$("#fe").textContent=x.message;sb.disabled=false;sb.removeAttribute("aria-busy");sb.textContent="Enregistrer";FX.shake(dlg)}};
 dlg.showModal()}
async function del(n,id){if(!confirm("Supprimer cette ligne ?"))return;try{await api(`/api/${n}/${id}`,{method:"DELETE"});await load()}catch(e){alert(e.message)}}
