/* Mises à jour optimistes (static/js/optimistic.js + tables.js + live.js) dans jsdom, avec la vraie page et un faux serveur dont on
   retient les réponses : on voit ainsi l'écran AVANT la réponse, puis après un succès ou un refus. Lancé par tests/test_front_sort.py. */
const {JSDOM,VirtualConsole}=require("jsdom"),fs=require("fs"),R=require("path").join(__dirname,"..","..")+"/";
const errs=[],vc=new VirtualConsole();vc.on("jsdomError",e=>errs.push(e.message.split("\n")[0]));
const html=fs.readFileSync(R+"rga/templates/index.html","utf8").replace(/<script[^>]*src=[^>]*><\/script>/g,"").replace(/<script type="application\/ld\+json">[\s\S]*?<\/script>/,"").replace(/{{[A-Z_]+}}/g,"x");
const dom=new JSDOM(html,{runScripts:"dangerously",pretendToBeVisual:true,virtualConsole:vc,url:"https://exemple.test/"});
const w=dom.window,$=s=>w.document.querySelector(s),$$=s=>[...w.document.querySelectorAll(s)];
w.matchMedia=w.matchMedia||(()=>({matches:false,addEventListener(){},addListener(){}}));
w.requestAnimationFrame=cb=>setTimeout(cb,0);w.scrollTo=()=>{};
w.HTMLDialogElement.prototype.showModal=function(){this.setAttribute("open","")};      // jsdom n'implémente pas <dialog>
w.HTMLDialogElement.prototype.close=function(){this.removeAttribute("open")};
const alerts=[];w.alert=m=>alerts.push(m);w.confirm=()=>true;
/* jsdom n'a pas l'accès aux champs par leur nom (form.g, form.z…) que les navigateurs offrent et que tables.js utilise : on le fournit pour #frm. */
const qs0=w.document.querySelector.bind(w.document);
w.document.querySelector=s=>{const e=qs0(s);return s=="#frm"&&e?new Proxy(e,{get(t,p){if(typeof p=="string"&&!(p in t)){const x=t.elements.namedItem(p);if(x)return x}const v=t[p];return typeof v=="function"?v.bind(t):v},set(t,p,v){t[p]=v;return true}}):e};

/* ---- faux serveur : état en mémoire ; hold = les écritures (et, si holdGet, la lecture /api/data) attendent qu'on les libère ---- */
let REV=1,N=10,hold=true,holdGet=false,expired=false;const held=[],calls=[];
const REF={delegations:[{code:"D1",nom:"Nabeul"}],sectors:[{deleg:"D1",code:"S1",nom:"Secteur 1"}],zda:[{sect:"S1",code:101,expl:50},{sect:"S1",code:102,expl:30}],
 supervisors:[{code:"S01",nom:"Ali",email:"",gsm:""},{code:"S02",nom:"Sami",email:"",gsm:""}],
 interviewers:[{code_s:"S01",code:"E1",nom:"Enq1"},{code_s:"S02",code:"E2",nom:"Enq2"},{code_s:"S01",code:"E3",nom:"Enq3"}]};
const S={suivi:[{id:"s1",date_jour:"2026-11-02",Delegation:"Nabeul",ZDA:101,Interviewer:"Enq1",nbre_Entretien:3},
 {id:"s2",date_jour:"2026-11-03",Delegation:"Nabeul",ZDA:102,Interviewer:"Enq2",nbre_Entretien:4},
 {id:"s3",date_jour:"2026-11-04",Delegation:"Nabeul",ZDA:101,Interviewer:"Enq3",nbre_Entretien:5}],
 affectation:[{id:"a1",Jour:"2026-11-01",Delegation:"Nabeul",Secteur:"Secteur 1",ZDA:101,Supervisor:"Ali"},{id:"a2",Jour:"2026-11-01",Delegation:"Nabeul",Secteur:"Secteur 1",ZDA:102,Supervisor:"Sami"}]};
const J=(st,j)=>({ok:st<400,status:st,json:async()=>j});
function apply(m,u,b){   // ce que fait le serveur quand il accepte une écriture
 const [,,n,id]=u.split("/");REV++;
 if(m=="DELETE")S[n]=S[n].filter(r=>r.id!=id);
 else if(m=="PUT")Object.assign(S[n].find(r=>r.id==id),b);
 else if(id=="multi"){const L=n=="suivi"?b.lignes.map(x=>({date_jour:b.date_jour,Delegation:b.Delegation,ZDA:+b.ZDA,Interviewer:x.Interviewer,nbre_Entretien:+x.nbre_Entretien}))
   :b.zda.map(z=>({Jour:b.Jour,Delegation:b.Delegation,Secteur:b.Secteur,ZDA:+z,Supervisor:b.Supervisor}));L.forEach(r=>S[n].push({id:"srv"+(++N),...r}))}
 return J(200,{ok:true})}
w.fetch=(u,o={})=>{
 const m=o.method||"GET",b=o.body?JSON.parse(o.body):null;calls.push([m,u,b]);
 if(expired&&m!="GET")return Promise.resolve(J(401,{error:"Session expirée après inactivité",expired:true}));
 if(m!="GET"&&hold)return new Promise(res=>held.push({m,u,b,ok:()=>res(apply(m,u,b)),fail:(st,e)=>res(J(st,{error:e})),status:res}));
 if(u=="/api/data"){const snap=J(200,{ref:REF,suivi:S.suivi.map(r=>({...r})),affectation:S.affectation.map(r=>({...r})),rev:REV});
  return holdGet?new Promise(res=>held.push({m,u,release:()=>res(snap)})):Promise.resolve(snap)}
 if(u.startsWith("/api/changes"))return Promise.resolve(J(200,{rev:REV}));
 if(u=="/api/session")return Promise.resolve(J(200,{ok:true,role:"admin",name:"Admin",idle_max:300,idle_ttl:300,contact:{},totp:false}));
 return Promise.resolve(m=="GET"?J(200,{}):apply(m,u,b))};

const load=f=>{const e=w.document.createElement("script");e.textContent=fs.readFileSync(R+"static/js/"+f,"utf8");w.document.body.appendChild(e)};
for(const f of ["theme.js","core.js","sort.js","fx.js","session.js","dashboard.js","tables.js","optimistic.js","carto.js","account.js","notes.js","live.js","main.js"])load(f);
const tick=(ms=30)=>new Promise(r=>setTimeout(r,ms));
let ok=0,bad=0;const t=(n,c)=>{c?ok++:(bad++,console.log("ÉCHEC",n))};
const rows=n=>$$("#b-"+n+" tr"),txt=tr=>[...tr.cells].slice(0,-1).map(c=>c.textContent).join("|"),
 Dn=n=>w.eval("D")[n],gets=()=>calls.filter(c=>c[1]=="/api/data").length,dlgOpen=()=>$("#dlg").hasAttribute("open"),
 click=el=>el.dispatchEvent(new w.MouseEvent("click",{bubbles:true})),
 submit=async()=>{$("#frm").dispatchEvent(new w.Event("submit",{cancelable:true,bubbles:true}));await tick()},
 type=(el,v)=>{el.value=v;el.dispatchEvent(new w.Event("input",{bubbles:true}))},
 release=async(h,how="ok",...a)=>{h[how](...a);await tick(60)};
const TODAY=()=>w.eval("today()");

(async()=>{
 await tick(80);                       // /api/session puis /api/data
 w.go("suivi");await tick();
 t("départ : 3 lignes affichées, aucune grisée",rows("suivi").length==3&&!$$("#b-suivi tr.pend").length);

 /* ---------- suppression ---------- */
 let n0=gets();
 click($("#b-suivi button[data-act=del][data-id=s2]"));await tick();
 t("suppression : la ligne disparaît AVANT la réponse du serveur",rows("suivi").length==2&&held.length==1&&held[0].m=="DELETE"&&held[0].u=="/api/suivi/s2");
 t("suppression : rien n'a été relu pendant l'attente",gets()==n0);
 await release(held.shift(),"fail",500,"Erreur interne du serveur");
 t("suppression refusée : la ligne revient à sa place",rows("suivi").length==3&&/Enq2/.test(txt(rows("suivi")[1])));   // affichage du plus récent au plus ancien : s3, s2, s1
 t("suppression refusée : message affiché",alerts.length==1&&/erreur est survenue/.test(alerts[0]));
 t("suppression refusée : le serveur est relu (il fait foi)",gets()==n0+1);
 click($("#b-suivi button[data-act=del][data-id=s2]"));await tick();
 await release(held.shift());
 t("suppression acceptée : 2 lignes, serveur relu, plus aucune ligne grisée",rows("suivi").length==2&&S.suivi.length==2&&gets()==n0+2&&!$$("#b-suivi tr.pend").length);

 /* ---------- ajout groupé (suivi) ---------- */
 click($("#v-suivi button[data-act=add]"));await tick();
 t("formulaire d'ajout ouvert",dlgOpen());
 type($("#lines input[data-k='0']"),"2");click($("#lad"));await tick();type($("#lines input[data-k='1']"),"4");
 await submit();
 t("ajout : formulaire fermé tout de suite",!dlgOpen());
 t("ajout : 2 nouvelles lignes visibles AVANT la réponse, grisées, boutons désactivés",rows("suivi").length==4&&$$("#b-suivi tr.pend").length==2&&$$("#b-suivi tr.pend button:not([disabled])").length==0);
 t("ajout : valeurs affichées (enquêteur et nombre)",/Enq1.*2/.test(txt(rows("suivi")[0]))||/Enq1.*2/.test(txt(rows("suivi")[1])));
 t("ajout : requête envoyée avec les 2 lignes",held.length==1&&held[0].u=="/api/suivi/multi"&&held[0].b.lignes.length==2);
 t("ajout : D contient les lignes provisoires",Dn("suivi").filter(r=>String(r.id).startsWith("tmp-")).length==2);
 click($("#b-suivi tr.pend button[data-act=edit]"));await tick();
 t("ligne grisée : modification impossible",!dlgOpen());
 await release(held.shift(),"fail",400,"Une saisie existe déjà pour Enq3 à cette date et pour cette ZDA");
 t("ajout refusé : lignes provisoires retirées",rows("suivi").length==2&&!Dn("suivi").some(r=>String(r.id).startsWith("tmp-")));
 t("ajout refusé : formulaire rouvert avec le message du serveur",dlgOpen()&&/Enq3/.test($("#fe").textContent));
 t("ajout refusé : les 2 lignes saisies sont reprises (enquêteurs et nombres)",$$("#lines .ln").length==2&&$("#lines input[data-k='0']").value=="2"&&$("#lines input[data-k='1']").value=="4");
 await submit();await release(held.shift());   // on renvoie : cette fois le serveur accepte
 t("ajout renvoyé puis accepté : 4 lignes définitives (identifiants du serveur), plus de grisé",rows("suivi").length==4&&!$$("#b-suivi tr.pend").length&&Dn("suivi").every(r=>!String(r.id).startsWith("tmp-")));

 /* ---------- modification ---------- */
 click($("#b-suivi button[data-act=edit][data-id=s1]"));await tick();
 t("formulaire de modification ouvert, valeur actuelle",dlgOpen()&&$("#frm [name=n]").value=="3");
 $("#frm [name=g]").dispatchEvent(new w.Event("change",{bubbles:true}));
 t("ouvrir le formulaire et changer de délégation ne modifie pas la ligne affichée",Dn("suivi").find(r=>r.id=="s1").ZDA==101);
 $("#frm [name=n]").value="9";await submit();
 t("modification : nouvelle valeur affichée AVANT la réponse, ligne grisée",!dlgOpen()&&/9$/.test(txt(rows("suivi").find(tr=>tr.querySelector("[data-id=s1]"))))&&$$("#b-suivi tr.pend").length==1);
 t("modification : PUT envoyé",held.length==1&&held[0].m=="PUT"&&held[0].u=="/api/suivi/s1"&&held[0].b.nbre_Entretien=="9");
 await release(held.shift(),"fail",400,"Cet enquêteur n’appartient pas au superviseur affecté à cette ZDA");
 t("modification refusée : ancienne valeur rétablie",/3$/.test(txt(rows("suivi").find(tr=>tr.querySelector("[data-id=s1]")))));
 t("modification refusée : formulaire rouvert avec 9 et le message",dlgOpen()&&$("#frm [name=n]").value=="9"&&/n’appartient pas/.test($("#fe").textContent));
 await submit();await release(held.shift());
 t("modification acceptée : 9 confirmé par le serveur",S.suivi.find(r=>r.id=="s1").nbre_Entretien==9&&!$$("#b-suivi tr.pend").length);

 /* ---------- ajout groupé de ZDA (affectations) ---------- */
 w.go("affectation");await tick();
 t("affectations : 2 lignes au départ",rows("affectation").length==2);
 click($("#v-affectation button[data-act=add]"));await tick();
 $$("#zbox input").forEach(x=>x.checked=true);$("#frm").dispatchEvent(new w.Event("change",{bubbles:true}));
 await submit();
 t("affectations : 2 lignes ajoutées avant la réponse",!dlgOpen()&&rows("affectation").length==4&&$$("#b-affectation tr.pend").length==2);
 await release(held.shift(),"fail",400,"ZDA 101 inconnue");
 t("affectations refusées : lignes retirées, formulaire rouvert avec les 2 ZDA cochées",rows("affectation").length==2&&dlgOpen()&&$$("#zbox input:checked").length==2&&/ZDA 101/.test($("#fe").textContent));
 click($("#frm [data-act=cancel]"));t("annuler ferme le formulaire",!dlgOpen());

 /* ---------- erreurs de contrôle local : le formulaire reste ouvert, rien n'est envoyé ---------- */
 const sent=calls.length;
 click($("#v-affectation button[data-act=add]"));await tick();await submit();
 t("aucune ZDA cochée : message local, formulaire ouvert, rien envoyé, aucune ligne ajoutée",dlgOpen()&&/au moins une ZDA/.test($("#fe").textContent)&&calls.length==sent&&rows("affectation").length==2);
 click($("#frm [data-act=cancel]"));

 /* ---------- temps réel ---------- */
 w.go("suivi");await tick();
 const base=gets();
 click($("#b-suivi button[data-act=del][data-id=s3]"));await tick();
 REV++;w.document.dispatchEvent(new w.Event("visibilitychange"));await tick(60);    // un autre utilisateur a écrit : le sondage voit une nouvelle révision
 t("écriture en cours : le temps réel ne remplace pas l'écran (la ligne supprimée ne réapparaît pas)",gets()==base&&rows("suivi").length==3);
 await release(held.shift());
 t("fin de l'écriture : une seule relecture",gets()==base+1&&rows("suivi").length==3);

 holdGet=true;const g0=held.length;
 const slow=w.eval("Live").refresh();await tick();                                           // une lecture part… (retenue)
 click($("#b-suivi button[data-act=del][data-id=srv11]"));await tick();             // …puis une suppression est lancée
 const rd=held.splice(g0,1)[0],del2=held.splice(0)[0];
 holdGet=false;rd.release();await slow;await tick();
 t("lecture partie avant l'écriture : sa réponse périmée est ignorée (la ligne supprimée ne revient pas)",rows("suivi").length==2);
 await release(del2);

 /* ---------- deux écritures en parallèle ---------- */
 const b2=gets();
 click($("#b-suivi button[data-act=del][data-id=s1]"));await tick();
 const ids2=rows("suivi").map(tr=>tr.querySelector("[data-id]")?.dataset.id);
 t("une ligne de moins",rows("suivi").length==ids2.length&&held.length==1);
 click($("#v-suivi button[data-act=add]"));await tick();type($("#lines input[data-k='0']"),"1");await submit();
 t("deux écritures en vol",held.length==2);
 await release(held[0],"fail",500,"Erreur interne du serveur");held.shift();
 t("la 1re échoue : seule SA suppression est annulée, l'ajout en cours reste affiché",$$("#b-suivi tr.pend").length==1&&Dn("suivi").some(r=>r.id=="s1")&&gets()==b2);
 await release(held.shift());
 t("la dernière terminée relance UNE synchronisation",gets()==b2+1&&!$$("#b-suivi tr.pend").length);

 /* ---------- session expirée pendant l'enregistrement ---------- */
 const alertsBefore=alerts.length;expired=true;
 click($("#v-suivi button[data-act=add]"));await tick();
 $("#frm [name=z]").value="102";$("#frm [name=z]").dispatchEvent(new w.Event("change",{bubbles:true}));await tick();   // ZDA 101 : plus aucun enquêteur libre aujourd'hui
 type($("#lines input[data-k='0']"),"1");await submit();await tick(60);
 t("session expirée : retour à l'écran de connexion, pas de formulaire rouvert, pas d'erreur de script",!$("#login").hidden&&!dlgOpen()&&w.eval("D")==null&&errs.length==0);
 t("session expirée : le message de connexion est affiché",/expiré/.test($("#lerr").textContent));
 void alertsBefore;
 t("aucune erreur JavaScript dans la page",errs.length==0);if(errs.length)console.log(errs.slice(0,5));
 console.log(`${ok} vérifications OK, ${bad} échec(s)`);process.exit(bad?1:0)})().catch(e=>{console.log("EXCEPTION",e);process.exit(1)});
