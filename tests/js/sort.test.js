/* Tri par colonne (static/js/sort.js + tables.js) dans un vrai DOM (jsdom). Lancé par tests/test_front_sort.py. */
const {JSDOM,VirtualConsole}=require("jsdom"),fs=require("fs"),R=require("path").join(__dirname,"..","..","static","js")+"/";
const vc=new VirtualConsole();vc.on("jsdomError",e=>console.log("jsdomError:",e.message.split("\n")[0]));vc.on("error",e=>console.log("console.error:",e));
const dom=new JSDOM(`<body><div id="v-suivi"></div><div id="v-account"><div class="tw"><table><tr><th>Code<th>Nom<th class=n>Entretiens<th>Dernier accès<th></tr><tr><td>S01<td>Ali<td>1 200<td>05/11/2026 09:30<td><button>x</button><tr><td>S02<td>Émir<td>85,5 %<td>05/11/2026 08:15<td><tr><td>S10<td>Zied<td>—<td>—<td></table></div></div></body>`,{runScripts:"dangerously",pretendToBeVisual:true,virtualConsole:vc});
const w=dom.window;const load=src=>{const e=w.document.createElement("script");e.textContent=src;w.document.body.appendChild(e)};

for(const f of ["core.js","sort.js","optimistic.js","tables.js"])load(fs.readFileSync(R+f,"utf8"));
let ok=0,bad=0;const t=(n,c)=>{c?ok++:(bad++,console.log("ÉCHEC",n))};
const tick=()=>new Promise(r=>setTimeout(r,20));
(async()=>{
 // --- tableau principal : 250 lignes > une page de 200 : le tri doit porter sur TOUTES les données
 const rows=[];for(let i=0;i<250;i++)rows.push({id:"i"+i,date_jour:"2026-11-"+String(1+i%28).padStart(2,"0"),Delegation:"Nabeul",ZDA:1000-i,Interviewer:"E"+i,nbre_Entretien:(i*37)%1000});
 w.eval("D={suivi:"+JSON.stringify(rows)+",affectation:[],ref:{}}");
 w.eval('grid("suivi")');
 const col=(k)=>[...w.document.querySelectorAll("#b-suivi tr")].map(r=>r.cells[k].textContent);
 t("défaut : plus récent d'abord (ordre inversé)",col(2)[0]=="751");
 const btn=k=>w.document.querySelector(`#v-suivi button.sb[data-k="${k}"]`);
 btn("ZDA").click();
 t("ZDA croissant sur toutes les lignes (pas seulement la page)",col(2)[0]=="751"&&col(2)[199]=="950");
 t("aria-sort ascending",btn("ZDA").parentNode.getAttribute("aria-sort")=="ascending");
 btn("ZDA").click();t("ZDA décroissant",col(2)[0]=="1000");
 t("aria-sort descending",btn("ZDA").parentNode.getAttribute("aria-sort")=="descending");
 btn("ZDA").click();t("3e clic : ordre d'origine",col(2)[0]=="751"&&w.document.querySelector("#v-suivi th[aria-sort=ascending],#v-suivi th[aria-sort=descending]")==null);
 btn("nbre_Entretien").click();{const v=col(4).map(Number),all=rows.map(r=>r.nbre_Entretien).sort((a,b)=>a-b);t("numérique (9 < 100 < 1000), pas tri texte, sur toutes les lignes",v.every((x,i)=>!i||x>=v[i-1])&&v[0]==all[0]&&v[199]==all[199]&&v.some(x=>x<100)&&v.some(x=>x>=100))}
 btn("date_jour").click();t("date : 01/11/2026 en premier",col(0)[0]=="01/11/2026");
 w.eval('grid("suivi")');   // redessin (actualisation automatique) : le tri doit survivre
 t("tri conservé après redessin",col(0)[0]=="01/11/2026"&&w.document.querySelector('#v-suivi button[data-k="date_jour"]').parentNode.getAttribute("aria-sort")=="ascending");
 const q=w.document.querySelector("#q-suivi");q.value="e249";q.applyNow();t("filtre + tri ensemble",col(3).length==1&&col(3)[0]=="E249");
 // --- tableaux triés dans le DOM (MutationObserver)
 await tick();
 const tb=w.document.querySelector("#v-account table"),cells=k=>[...tb.rows].slice(1).map(r=>r.cells[k].textContent);
 t("tableau DOM : en-têtes transformés en boutons",tb.querySelectorAll("button.sb").length==4&&tb.rows[0].cells[4].querySelector("button.sb")==null);
 const b=k=>tb.querySelector(`button.sb[data-k="${k}"]`);
 b(2).click();t("nombres fr (1 200 / 85,5 %) : 85,5 avant 1 200, vide en dernier",cells(2).join("|")=="85,5 %|1 200|—");
 b(2).click();t("décroissant : vide toujours en dernier",cells(2).join("|")=="1 200|85,5 %|—");
 b(3).click();t("dates jj/mm/aaaa hh:mm",cells(3)[0]=="05/11/2026 08:15");
 b(1).click();t("texte, accents (Ali < Émir < Zied)",cells(1).join("|")=="Ali|Émir|Zied");
 b(1).click();b(1).click();t("retour à l'ordre d'origine",cells(0).join("|")=="S01|S02|S10");
 console.log(`${ok} vérifications OK, ${bad} échec(s)`);process.exit(bad?1:0)})();
