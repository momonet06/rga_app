"use strict";
/* Vues « Suivi journalier » et « Affectations » : tableau filtrable + formulaire d'ajout/modification. */
const COLS={suivi:[["date_jour","Date"],["Delegation","Délégation"],["ZDA","ZDA"],["Interviewer","Enquêteur"],["nbre_Entretien","Entretiens"]],
 affectation:[["Jour","Jour"],["Delegation","Délégation"],["Secteur","Secteur"],["ZDA","ZDA"],["Supervisor","Superviseur"]]};
function grid(n){const rows=[...D[n]].reverse(),el=$("#v-"+n);
 el.innerHTML=`<div class=tools><button class="btn p" data-act="add" data-n="${n}">+ Ajouter</button><label>Recherche<input id="q-${n}" placeholder="Filtrer…"></label><span style="color:var(--mu)">${rows.length} ligne(s)</span></div><div class=card><div class=tw><table><tr>${COLS[n].map(c=>`<th>${c[1]}`).join("")}<th></tr><tbody id="b-${n}"></tbody></table></div></div>`;
 const body=()=>{const q=$("#q-"+n).value.toLowerCase();$("#b-"+n).innerHTML=rows.filter(r=>!q||JSON.stringify(r).toLowerCase().includes(q)).map(r=>`<tr>${COLS[n].map(c=>`<td>${esc(c[0].match(/date|Jour/)&&r[c[0]]?r[c[0]].split("-").reverse().join("/"):r[c[0]]??"")}`).join("")}<td style="white-space:nowrap"><button class="btn icon" data-act="edit" data-n="${n}" data-id="${r.id}" aria-label="Modifier" title="Modifier">✎</button> <button class="btn icon d" data-act="del" data-n="${n}" data-id="${r.id}" aria-label="Supprimer" title="Supprimer">🗑</button>`).join("")};
 $("#q-"+n).oninput=body;body()}
const opt=(a,v)=>a.map(x=>`<option ${x==v?"selected":""}>${esc(x)}</option>`).join("");
function openForm(n,id){let LN=[],IL=[];const multi=n=="suivi"&&!id,r=id?D[n].find(x=>x.id==id):{},d=D.ref,dl=n=="suivi"?[...new Set(D.affectation.filter(a=>M.zd[a.ZDA]).map(a=>M.zd[a.ZDA].dnom))]:d.delegations.map(x=>x.nom);if(!dl.length){alert("Aucune ZDA dans la liste des affectations : ajoutez d’abord une affectation.");return}const dn=dl.includes(r.Delegation)?r.Delegation:dl[0],dcode=Object.keys(M.dn).find(k=>M.dn[k]==dn);
 const sects=()=>d.sectors.filter(s=>s.deleg==dcode);
 $("#frm").innerHTML=`<h3>${id?"Modifier":multi?"Ajouter — saisie multiple":"Ajouter"}</h3><label>Date<input type=date name=d required value="${esc(r.date_jour||r.Jour||today())}"></label>
 <label>Délégation<select name=g>${opt(dl,dn)}</select></label>
 ${n=="suivi"?`<label>ZDA<select name=z></select></label>${multi?`<div><div class=lh><span>Enquêteurs</span><i>Entretiens approuvés</i></div><div class=lines id=lines></div><small id=sup style="color:var(--mu)"></small></div><div class=lt><button type=button class=btn id=lad data-ln=add>+ Ajouter un enquêteur</button><span>Total : <b id=ltot>0</b></span></div>`:`<label>Enquêteur<select name=i></select><small id=sup style="color:var(--mu)"></small></label><label><span>Entretiens <i style="color:var(--ac);font-weight:700;font-style:normal">Approuvés</i></span><input type=number min=0 name=n required value="${esc(r.nbre_Entretien??"")}"></label>`}`
 :`<label>Secteur<select name=s></select></label><label>ZDA<select name=z></select></label><label>Superviseur<select name=p>${opt(d.supervisors.map(x=>x.nom),r.Supervisor)}</select></label>`}
 <p id=fe style="color:var(--rd);margin:0"></p><div style="display:flex;gap:8px;justify-content:flex-end"><button type=button class=btn data-act="cancel">Annuler</button><button class="btn p">Enregistrer</button></div>`;
 const f=$("#frm"),fill=()=>{const code=Object.keys(M.dn).find(k=>M.dn[k]==f.g.value);
  if(n=="suivi"){f.z.innerHTML=[...new Set(D.affectation.filter(a=>M.zd[a.ZDA]?.dnom==f.g.value).map(a=>a.ZDA))].map(z=>`<option value="${esc(z)}" ${z==r.ZDA?"selected":""}>${esc(z)} — ${esc(M.zd[z].snom)} (${esc(M.zd[z].expl)})</option>`).join("");ints()}
  else{f.s.innerHTML=d.sectors.filter(s=>s.deleg==code).map(s=>`<option value="${esc(s.code)}" ${s.nom==r.Secteur?"selected":""}>${esc(s.nom)}</option>`).join("");zf()}},
  zf=()=>{f.z.innerHTML=d.zda.filter(z=>z.sect==f.s.value).map(z=>`<option ${z.code==r.ZDA?"selected":""}>${esc(z.code)}</option>`).join("")};
 const tot=()=>{$("#ltot").textContent=fmt(LN.reduce((a,x)=>a+(+x.n||0),0))},
  lines=()=>{const u=LN.map(x=>x.i);$("#lines").innerHTML=LN.map((x,k)=>`<div class=ln><select data-k="${k}" aria-label="Enquêteur">${IL.filter(m=>m==x.i||!u.includes(m)).map(m=>`<option ${m==x.i?"selected":""}>${esc(m)}</option>`).join("")}</select><input type=number min=0 max=10000 data-k="${k}" placeholder="Nb" aria-label="Nombre d’entretiens" required value="${esc(x.n)}">${LN.length>1?`<button type=button class="btn icon d" data-ln=rm data-k="${k}" aria-label="Retirer cet enquêteur" title="Retirer">✕</button>`:""}</div>`).join("");$("#lad").disabled=LN.length>=IL.length;tot()};
 const ints=()=>{const z=+f.z.value,rw=D.affectation.filter(a=>a.ZDA==z),m=rw.filter(a=>a.Jour==f.d.value),sp=[...new Set((m.length?m:rw).map(a=>a.Supervisor))],cd=new Set(d.supervisors.filter(s=>sp.includes(s.nom)).map(s=>s.code)),A=d.interviewers.filter(i=>cd.has(i.code_s)),
  pris=new Set(D.suivi.filter(s=>s.ZDA==z&&s.date_jour==f.d.value&&s.id!=id).map(s=>String(s.Interviewer).toLowerCase())),/* une seule saisie par enquêteur, date et ZDA */
  L=A.filter(i=>!pris.has(i.nom.toLowerCase()));
 if(multi){IL=L.map(i=>i.nom);LN=LN.filter(x=>IL.includes(x.i));if(!LN.length&&IL.length)LN=[{i:IL[0],n:""}];lines()}else f.i.innerHTML=L.map(i=>`<option ${i.nom==r.Interviewer?"selected":""}>${esc(i.nom)}</option>`).join("");$("#sup").textContent="Superviseur : "+(sp.join(", ")||"—")+" · "+L.length+" enquêteur(s) disponible(s)"+(A.length>L.length?" · "+(A.length-L.length)+" déjà saisi(s) à cette date":"")};
 f.g.onchange=()=>{r.ZDA=r.Secteur=null;fill()};if(n=="affectation")f.s.onchange=zf;else{f.z.onchange=ints;f.d.onchange=ints}fill();
 f.oninput=e=>{const t=e.target;if(multi&&t.matches("input[data-k]")){LN[+t.dataset.k].n=t.value;tot()}};
 f.onchange=e=>{const t=e.target;if(multi&&t.matches("select[data-k]")){const k=+t.dataset.k;LN[k].i=t.value;lines();$("#lines").querySelector(`select[data-k="${k}"]`)?.focus()}};
 f.onclick=e=>{const b=e.target.closest("[data-ln]");if(!multi||!b)return;
  if(b.dataset.ln=="add"){const nx=IL.find(m=>!LN.some(x=>x.i==m));if(nx){LN.push({i:nx,n:""});lines();$("#lines").querySelector(".ln:last-child input").focus()}}
  else{LN.splice(+b.dataset.k,1);lines()}};
 f.onsubmit=async e=>{e.preventDefault();const b=multi?{date_jour:f.d.value,Delegation:f.g.value,ZDA:f.z.value,lignes:LN.map(x=>({Interviewer:x.i,nbre_Entretien:x.n}))}:n=="suivi"?{date_jour:f.d.value,Delegation:f.g.value,ZDA:f.z.value,Interviewer:f.i.value,nbre_Entretien:f.n.value}
  :{Jour:f.d.value,Delegation:f.g.value,Secteur:M.sc[f.s.value]?.nom,ZDA:f.z.value,Supervisor:f.p.value};
  const sb=f.querySelector(".p");sb.disabled=true;sb.setAttribute("aria-busy","true");sb.textContent="Enregistrement…";
  try{if(multi&&!LN.length)throw new Error("Aucun enquêteur disponible pour cette ZDA à cette date (déjà saisis ou non affectés)");await api(multi?"/api/suivi/multi":`/api/${n}${id?"/"+id:""}`,{method:id?"PUT":"POST",body:JSON.stringify(b)});dlg.close();await load()}catch(x){$("#fe").textContent=x.message;sb.disabled=false;sb.removeAttribute("aria-busy");sb.textContent="Enregistrer";FX.shake(dlg)}};
 dlg.showModal()}
async function del(n,id){if(!confirm("Supprimer cette ligne ?"))return;try{await api(`/api/${n}/${id}`,{method:"DELETE"});await load()}catch(e){alert(e.message)}}
