/* Vue « Journal » (static/js/journal.js) dans jsdom : rendu, échappement, heure de Tunis, filtres, pagination, erreur. Lancé par tests/test_front_sort.py. */
const {JSDOM,VirtualConsole}=require("jsdom"),fs=require("fs"),R=require("path").join(__dirname,"..","..","static","js")+"/";
const errs=[],vc=new VirtualConsole();vc.on("jsdomError",e=>errs.push(e.message.split("\n")[0]));
const dom=new JSDOM(`<body><section id="v-journal"></section></body>`,{runScripts:"dangerously",pretendToBeVisual:true,virtualConsole:vc,url:"https://exemple.test/"});
const w=dom.window;
for(const f of ["core.js","sort.js","tables.js","journal.js"]){const e=w.document.createElement("script");e.textContent=fs.readFileSync(R+f,"utf8");w.document.body.appendChild(e)}
let ok=0,bad=0;const t=(n,c)=>{c?ok++:(bad++,console.log("ÉCHEC",n))};
const tick=()=>new Promise(r=>setTimeout(r,20));
const calls=[];let reponses=[];
w.fetch=async u=>{calls.push(u);const r=reponses.shift(),st=r.status||200;return{ok:st<400,status:st,json:async()=>r.json}};
const E=(o)=>({id:"x"+Math.random(),at:"2026-12-12T13:05:09Z",actor:"S01",actor_name:"Ali",role:"superviseur",action:"create",sheet:"suivi",ref:"r1",...o});
const page1=[
 E({after:{date_jour:"2026-11-05",Delegation:"Nabeul",ZDA:101,Interviewer:"Enq1",nbre_Entretien:4}}),
 E({action:"update",changes:{nbre_Entretien:[4,9],Interviewer:["Enq1",null]},actor_name:'<img src=x onerror="window.pwn=1">'}),
 E({action:"delete",sheet:"affectation",actor:"admin",actor_name:"Administrateur",role:"admin",before:{Jour:"2026-11-05",ZDA:101,Supervisor:"Ali"}})];
const txt=()=>w.document.querySelector("#v-journal").textContent;
const rows=()=>[...w.document.querySelectorAll("#v-journal tr")].slice(1);
(async()=>{
 reponses=[{json:{items:page1,next:"CURSEUR1"}}];
 await w.journal();
 t("3 lignes affichées",rows().length==3);
 t("requête : limite 100, sans filtre",calls[0]=="/api/audit?limit=100");
 t("heure de Tunis (13:05:09 UTC = 14:05:09)",/12\/12\/2026.*14:05:09/.test(rows()[0].cells[0].textContent));
 t("libellés français et dates jj/mm/aaaa",/Date=05\/11\/2026/.test(rows()[0].cells[4].textContent)&&/Entretiens=4/.test(rows()[0].cells[4].textContent)&&/ZDA=101/.test(rows()[0].cells[4].textContent));
 t("modification : avant → après, vide = ∅",/Entretiens : 4 → 9/.test(rows()[1].cells[4].textContent)&&/Enquêteur : Enq1 → ∅/.test(rows()[1].cells[4].textContent));
 t("suppression d'une affectation",rows()[2].cells[2].textContent=="Suppression"&&rows()[2].cells[3].textContent=="Affectation"&&/Superviseur=Ali/.test(rows()[2].cells[4].textContent));
 t("aucun HTML injecté par un nom de compte",w.document.querySelectorAll("#v-journal img").length==0&&w.pwn===undefined&&/<img src=x/.test(rows()[1].cells[1].textContent));
 t("« Afficher plus » présent",!!w.document.querySelector("#jn-more"));
 // pagination : curseur renvoyé tel quel, lignes ajoutées
 reponses=[{json:{items:[E({after:{ZDA:7}})],next:null}}];
 w.document.querySelector("#jn-more").click();await tick();
 t("page suivante demandée avec le curseur",calls[1]=="/api/audit?limit=100&before=CURSEUR1");
 t("4 lignes après « Afficher plus », bouton retiré",rows().length==4&&!w.document.querySelector("#jn-more"));
 // filtres : repartent de la première page
 reponses=[{json:{items:[],next:null}}];
 const s=w.document.querySelector("#jn-sheet");s.value="suivi";s.dispatchEvent(new w.Event("change"));await tick();
 t("filtre feuille",calls[2]=="/api/audit?limit=100&sheet=suivi");
 t("liste vide : message",/Aucune entrée/.test(txt())&&rows().length==0);
 t("le filtre choisi reste sélectionné après redessin",w.document.querySelector("#jn-sheet").value=="suivi");
 reponses=[{json:{items:[],next:null}}];
 const a=w.document.querySelector("#jn-actor");a.value=" S01 ";a.dispatchEvent(new w.Event("change"));await tick();
 t("filtre compte (espaces retirés) + feuille conservée",calls[3]=="/api/audit?limit=100&sheet=suivi&actor=S01");
 reponses=[{json:{items:[],next:null}}];
 const ac=w.document.querySelector("#jn-action");ac.value="delete";ac.dispatchEvent(new w.Event("change"));await tick();
 t("filtre action",calls[4]=="/api/audit?limit=100&sheet=suivi&action=delete&actor=S01");
 // actualiser
 reponses=[{json:{items:page1.slice(0,1),next:null}}];
 w.document.querySelector("#jn-refresh").click();await tick();
 t("actualiser garde les filtres",calls[5]==calls[4]&&rows().length==1);
 // erreur : refus du serveur (compte non administrateur) -> message, pas d'exception
 reponses=[{status:403,json:{error:"Accès refusé"}}];
 await w.journal();
 t("erreur affichée (message de l'application)",/n’avez pas l’autorisation/.test(txt())&&!w.document.querySelector("#jn-more"));
 t("aucune erreur JavaScript dans la page",errs.length==0);
 if(errs.length)console.log(errs);
 console.log(`${ok} vérifications OK, ${bad} échec(s)`);process.exit(bad?1:0)})();
