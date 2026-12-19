"use strict";
/* Vues « Suivi journalier » et « Affectations » : tableau filtrable + formulaire d'ajout/modification. */
const COLS={suivi:[["date_jour","Date"],["Delegation","Délégation"],["ZDA","ZDA"],["Interviewer","Enquêteur"],["nbre_Entretien","Entretiens"]],
 affectation:[["Jour","Jour"],["Delegation","Délégation"],["Secteur","Secteur"],["ZDA","ZDA"],["Supervisor","Superviseur"]]};
function grid(n){const all=[...D[n]].reverse().map(r=>[r,JSON.stringify(r).toLowerCase()]),PAGE=200,el=$("#v-"+n);let lim=PAGE,rows=sortList(all,n,(p,k)=>p[0][k]);   // [ligne, texte de recherche] construit une seule fois ; rows = all trié (sort.js)
 el.innerHTML=`<div class=tools><button class="btn p" data-act="add" data-n="${n}">+ Ajouter</button><label>Recherche<input id="q-${n}" placeholder="Filtrer…"></label><span id="c-${n}" style="color:var(--mu)">${rows.length} ligne(s)</span></div><div class=card><div class=tw><table data-sortable=own><tr>${COLS[n].map(c=>`<th data-k="${c[0]}" aria-sort=none><button type=button class=sb data-sid="${n}" data-k="${c[0]}">${c[1]}</button>`).join("")}<th></tr><tbody id="b-${n}"></tbody></table></div><div id="m-${n}" style="text-align:center;margin-top:10px"></div></div>`;
 const body=()=>{const q=$("#q-"+n).value.toLowerCase(),L=rows.filter(p=>!q||p[1].includes(q)),sh=L.slice(0,lim);$("#b-"+n).innerHTML=sh.map(([r])=>{const lk=Opt.locked(r.id);return`<tr${lk?" class=pend aria-busy=true":""}>${COLS[n].map(c=>`<td>${esc(c[0].match(/date|Jour/)&&r[c[0]]?r[c[0]].split("-").reverse().join("/"):r[c[0]]??"")}`).join("")}<td style="white-space:nowrap"><button class="btn icon"${lk?" disabled":""} data-act="edit" data-n="${n}" data-id="${esc(r.id)}" aria-label="Modifier" title="Modifier">✎</button> <button class="btn icon d"${lk?" disabled":""} data-act="del" data-n="${n}" data-id="${esc(r.id)}" aria-label="Supprimer" title="Supprimer">🗑</button>`}).join("");
  $("#c-"+n).textContent=L.length>sh.length?`${sh.length} affichée(s) sur ${fmt(L.length)}`:`${L.length} ligne(s)`;
  const m=$("#m-"+n);m.innerHTML=L.length>sh.length?`<button class=btn>Afficher plus</button>`:"";
  const mb=m.querySelector("button");if(mb)mb.onclick=()=>{lim+=PAGE;body()}};
 SORTCB[n]=()=>{rows=sortList(all,n,(p,k)=>p[0][k]);sortMark(el.querySelector("table"),n);lim=PAGE;body()};sortMark(el.querySelector("table"),n);
 const qi=$("#q-"+n);qi.applyNow=()=>{lim=PAGE;body()};qi.oninput=debounce(qi.applyNow,150);body()}
/* Les lignes telles que l'écran les affichera avant la réponse du serveur : mêmes champs et mêmes types que /api/data (ZDA et entretiens en nombres). */
function optRows(n,b,multi,mz){
 if(multi)return b.lignes.map(x=>({date_jour:b.date_jour,Delegation:b.Delegation,ZDA:+b.ZDA,Interviewer:x.Interviewer,nbre_Entretien:+x.nbre_Entretien}));
 if(mz)return b.zda.map(z=>({Jour:b.Jour,Delegation:b.Delegation,Secteur:b.Secteur,ZDA:+z,Supervisor:b.Supervisor}));
 return[n=="suivi"?{...b,ZDA:+b.ZDA,nbre_Entretien:+b.nbre_Entretien}:{...b,ZDA:+b.ZDA}]}
const opt=(a,v)=>a.map(x=>`<option ${x==v?"selected":""}>${esc(x)}</option>`).join("");
/* `pre` : valeurs saisies à reprendre (formulaire rouvert après un refus du serveur) ; `err` : message à afficher en haut du formulaire. */
function openForm(n,id,pre,err){if(id&&Opt.locked(id))return;
 let LN=(pre&&pre.lignes||[]).map(x=>({i:x.Interviewer,n:x.nbre_Entretien})),IL=[],zpre=pre&&pre.zda;
 const row=id?D[n].find(x=>x.id==id):{};if(!row){alert("Cette ligne n’existe plus (elle a peut-être été supprimée).");return}
 const multi=n=="suivi"&&!id,mz=n=="affectation"&&!id,r={...row,...pre},d=D.ref,dl=n=="suivi"?[...new Set(D.affectation.filter(a=>M.zd[a.ZDA]).map(a=>M.zd[a.ZDA].dnom))]:d.delegations.map(x=>x.nom);if(!dl.length){alert("Aucune ZDA dans la liste des affectations : ajoutez d’abord une affectation.");return}const dn=dl.includes(r.Delegation)?r.Delegation:dl[0],dcode=Object.keys(M.dn).find(k=>M.dn[k]==dn);
 const sects=()=>d.sectors.filter(s=>s.deleg==dcode);
 $("#frm").innerHTML=`<h3>${id?"Modifier":multi?"Ajouter — saisie multiple":mz?"Ajouter — plusieurs ZDA":"Ajouter"}</h3><label>Date<input type=date name=d required${n=="suivi"?` max="${today()}"`:""} value="${esc(r.date_jour||r.Jour||today())}"></label>
 <label>Délégation<select name=g>${opt(dl,dn)}</select></label>
 ${n=="suivi"?`<label>ZDA<select name=z></select></label>${multi?`<div><div class=lh><span>Enquêteurs</span><i>Entretiens approuvés</i></div><div class=lines id=lines></div><small id=sup style="color:var(--mu)"></small></div><div class=lt><button type=button class=btn id=lad data-ln=add>+ Ajouter un enquêteur</button><span>Total : <b id=ltot>0</b></span></div>`:`<label>Enquêteur<select name=i></select><small id=sup style="color:var(--mu)"></small></label><label><span>Entretiens <i style="color:var(--ac);font-weight:700;font-style:normal">Approuvés</i></span><input type=number min=0 name=n required value="${esc(r.nbre_Entretien??"")}"></label>`}`
 :`<label>Secteur<select name=s></select></label>${mz?`<fieldset class=zpick><legend>ZDA du secteur <b id=zc></b></legend><label class=zrow><input type=checkbox id=zall> <b>Tout sélectionner</b></label><div class=zbox id=zbox></div></fieldset>`:`<label>ZDA<select name=z></select></label>`}<label>Superviseur<select name=p>${opt(d.supervisors.map(x=>x.nom),r.Supervisor)}</select></label>`}
 <p id=fe style="color:var(--rd);margin:0"></p><div style="display:flex;gap:8px;justify-content:flex-end"><button type=button class=btn data-act="cancel">Annuler</button><button class="btn p">Enregistrer</button></div>`;
 $("#fe").textContent=err||"";
 const f=$("#frm"),fill=()=>{const code=Object.keys(M.dn).find(k=>M.dn[k]==f.g.value);
  if(n=="suivi"){f.z.innerHTML=[...new Set(D.affectation.filter(a=>M.zd[a.ZDA]?.dnom==f.g.value).map(a=>a.ZDA))].map(z=>`<option value="${esc(z)}" ${z==r.ZDA?"selected":""}>${esc(z)} — ${esc(M.zd[z].snom)} (${esc(M.zd[z].expl)})</option>`).join("");ints()}
  else{f.s.innerHTML=d.sectors.filter(s=>s.deleg==code).map(s=>`<option value="${esc(s.code)}" ${s.nom==r.Secteur?"selected":""}>${esc(s.nom)}</option>`).join("");zf()}},
  zc=()=>{const bx=[...$("#zbox").querySelectorAll("input")],k=bx.filter(x=>x.checked).length;$("#zc").textContent=`— ${k} sélectionnée(s) / ${bx.length}`;$("#zall").checked=!!bx.length&&k==bx.length;$("#zall").indeterminate=k>0&&k<bx.length},
  zf=()=>{if(mz){const aff={};D.affectation.forEach(a=>(aff[a.ZDA]=aff[a.ZDA]||[]).push(a.Supervisor));const L=d.zda.filter(z=>z.sect==f.s.value);
   $("#zbox").innerHTML=L.length?L.map(z=>`<label class=zrow><input type=checkbox value="${esc(z.code)}"> ZDA ${esc(z.code)} <small>prévu ${esc(z.expl)}${aff[z.code]?` · déjà affectée : ${esc([...new Set(aff[z.code])].join(", "))}`:""}</small></label>`).join(""):"<p class=zno>Aucune ZDA dans ce secteur</p>";if(zpre){$("#zbox").querySelectorAll("input").forEach(x=>{x.checked=zpre.includes(x.value)});zpre=null}zc();return}
   f.z.innerHTML=d.zda.filter(z=>z.sect==f.s.value).map(z=>`<option ${z.code==r.ZDA?"selected":""}>${esc(z.code)}</option>`).join("")};
 const tot=()=>{$("#ltot").textContent=fmt(LN.reduce((a,x)=>a+(+x.n||0),0))},
  lines=()=>{const u=LN.map(x=>x.i);$("#lines").innerHTML=LN.map((x,k)=>`<div class=ln><select data-k="${k}" aria-label="Enquêteur">${IL.filter(m=>m==x.i||!u.includes(m)).map(m=>`<option ${m==x.i?"selected":""}>${esc(m)}</option>`).join("")}</select><input type=number min=0 max=10000 data-k="${k}" placeholder="Nb" aria-label="Nombre d’entretiens" required value="${esc(x.n)}">${LN.length>1?`<button type=button class="btn icon d" data-ln=rm data-k="${k}" aria-label="Retirer cet enquêteur" title="Retirer">✕</button>`:""}</div>`).join("");$("#lad").disabled=LN.length>=IL.length;tot()};
 const ints=()=>{const z=+f.z.value,rw=D.affectation.filter(a=>a.ZDA==z),m=rw.filter(a=>a.Jour==f.d.value),sp=[...new Set((m.length?m:rw).map(a=>a.Supervisor))],cd=new Set(d.supervisors.filter(s=>sp.includes(s.nom)).map(s=>s.code)),A=d.interviewers.filter(i=>cd.has(i.code_s)),
  pris=new Set(D.suivi.filter(s=>s.ZDA==z&&s.date_jour==f.d.value&&s.id!=id).map(s=>String(s.Interviewer).toLowerCase())),/* une seule saisie par enquêteur, date et ZDA */
  L=A.filter(i=>!pris.has(i.nom.toLowerCase()));
 if(multi){IL=L.map(i=>i.nom);LN=LN.filter(x=>IL.includes(x.i));if(!LN.length&&IL.length)LN=[{i:IL[0],n:""}];lines()}else f.i.innerHTML=L.map(i=>`<option ${i.nom==r.Interviewer?"selected":""}>${esc(i.nom)}</option>`).join("");$("#sup").textContent="Superviseur : "+(sp.join(", ")||"—")+" · "+L.length+" enquêteur(s) disponible(s)"+(A.length>L.length?" · "+(A.length-L.length)+" déjà saisi(s) à cette date":"")};
 f.g.onchange=()=>{r.ZDA=r.Secteur=null;fill()};if(n=="affectation")f.s.onchange=zf;else{f.z.onchange=ints;f.d.onchange=ints}fill();
 f.oninput=e=>{const t=e.target;if(multi&&t.matches("input[data-k]")){LN[+t.dataset.k].n=t.value;tot()}};
 f.onchange=e=>{const t=e.target;if(mz&&t.id=="zall"){$("#zbox").querySelectorAll("input").forEach(x=>x.checked=t.checked);zc();return}if(mz&&t.closest("#zbox")){zc();return}if(multi&&t.matches("select[data-k]")){const k=+t.dataset.k;LN[k].i=t.value;lines();$("#lines").querySelector(`select[data-k="${k}"]`)?.focus()}};
 f.onclick=e=>{const b=e.target.closest("[data-ln]");if(!multi||!b)return;
  if(b.dataset.ln=="add"){const nx=IL.find(m=>!LN.some(x=>x.i==m));if(nx){LN.push({i:nx,n:""});lines();$("#lines").querySelector(".ln:last-child input").focus()}}
  else{LN.splice(+b.dataset.k,1);lines()}};
 f.onsubmit=async e=>{e.preventDefault();const b=mz?{Jour:f.d.value,Delegation:f.g.value,Secteur:M.sc[f.s.value]?.nom,Supervisor:f.p.value,zda:[...$("#zbox").querySelectorAll("input:checked")].map(x=>x.value)}:multi?{date_jour:f.d.value,Delegation:f.g.value,ZDA:f.z.value,lignes:LN.map(x=>({Interviewer:x.i,nbre_Entretien:x.n}))}:n=="suivi"?{date_jour:f.d.value,Delegation:f.g.value,ZDA:f.z.value,Interviewer:f.i.value,nbre_Entretien:f.n.value}
  :{Jour:f.d.value,Delegation:f.g.value,Secteur:M.sc[f.s.value]?.nom,ZDA:f.z.value,Supervisor:f.p.value};
  try{if(mz&&!b.zda.length)throw new Error("Sélectionnez au moins une ZDA");if(multi&&!LN.length)throw new Error("Aucun enquêteur disponible pour cette ZDA à cette date (déjà saisis ou non affectés)");}catch(x){$("#fe").textContent=x.message;FX.shake(dlg);return}   // contrôles locaux : le formulaire reste ouvert
  const send=()=>api(multi?"/api/suivi/multi":mz?"/api/affectation/multi":`/api/${n}${id?"/"+id:""}`,{method:id?"PUT":"POST",body:JSON.stringify(b)}),docs=optRows(n,b,multi,mz);
  dlg.close();   // optimiste : la ligne apparaît tout de suite, grisée jusqu'à la réponse du serveur
  try{await(id?Opt.edit(n,id,docs[0],send):Opt.add(n,docs,send))}
  catch(x){if(D){openForm(n,id,b,x.message);FX.shake(dlg)}}};   // refusé : changement retiré (voir optimistic.js), formulaire rouvert avec ce qui avait été saisi
 dlg.showModal()}
async function del(n,id){if(!confirm("Supprimer cette ligne ?"))return;try{await Opt.remove(n,id,()=>api(`/api/${n}/${id}`,{method:"DELETE"}))}catch(e){alert(e.message)}}   // la ligne disparaît tout de suite ; réapparaît si le serveur refuse
