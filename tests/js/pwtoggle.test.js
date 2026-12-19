/* Bouton « afficher / masquer le mot de passe » du formulaire de connexion, dans jsdom. Lancé par tests/test_front_sort.py. */
const {JSDOM,VirtualConsole}=require("jsdom"),fs=require("fs"),R=require("path").join(__dirname,"..","..")+"/";
const vc=new VirtualConsole();const errs=[];vc.on("jsdomError",e=>errs.push(e.message.split("\n")[0]));
let html=fs.readFileSync(R+"rga/templates/index.html","utf8").replace(/<script[^>]*src=[^>]*><\/script>/g,"").replace(/<script type="application\/ld\+json">[\s\S]*?<\/script>/,"").replace(/{{[A-Z_]+}}/g,"x");
const dom=new JSDOM(html,{runScripts:"dangerously",pretendToBeVisual:true,virtualConsole:vc,url:"https://exemple.test/"});
const w=dom.window;const calls=[];
w.fetch=async(u,o={})=>{const b=o.body?JSON.parse(o.body):{};calls.push([u,b]);
 const J=(s,j)=>({ok:s<400,status:s,json:async()=>j});
 if(u=="/api/session")return J(200,{ok:false,idle_max:300,idle_ttl:0});
 if(u=="/api/login")return J(401,{error:"Identifiant ou mot de passe incorrect"});
 return J(200,{})};
w.matchMedia=w.matchMedia||(()=>({matches:false,addEventListener(){},addListener(){}}));
w.requestAnimationFrame=cb=>setTimeout(cb,0);
const load=f=>{const e=w.document.createElement("script");e.textContent=fs.readFileSync(R+"static/js/"+f,"utf8");w.document.body.appendChild(e)};
for(const f of ["theme.js","core.js","sort.js","fx.js","session.js","dashboard.js","tables.js","carto.js","account.js","notes.js","live.js","main.js"])load(f);
const $=s=>w.document.querySelector(s),tick=()=>new Promise(r=>setTimeout(r,30));
const submit=async()=>{$("#lf").dispatchEvent(new w.Event("submit",{cancelable:true,bubbles:true}));await tick();await tick()};

let ok=0,bad=0;const t=(n,c)=>{c?ok++:(bad++,console.log("ÉCHEC",n))};
const etat=()=>[$("#pw").type,$("#pwv").getAttribute("aria-pressed"),$("#pwv").getAttribute("aria-label")].join("|");
(async()=>{
 await tick();
 const b=$("#pwv");
 t("le bouton existe, est un vrai <button type=button> (ne soumet pas le formulaire)",b&&b.tagName=="BUTTON"&&b.type=="button"&&!b.disabled);
 t("au départ : masqué, annoncé « Afficher le mot de passe »",etat()=="password|false|Afficher le mot de passe");
 t("le bouton désigne le champ (aria-controls)",b.getAttribute("aria-controls")=="pw");
 t("le champ garde pour nom « Mot de passe » (pas pollué par le texte du bouton)",$("#pw").getAttribute("aria-labelledby")=="pwl"&&$("#pwl").textContent.trim()=="Mot de passe");
 t("deux icônes SVG décoratives (œil / œil barré), cachées aux lecteurs d'écran",[...b.querySelectorAll("svg")].length==2&&[...b.querySelectorAll("svg")].every(s=>s.getAttribute("aria-hidden")=="true"&&s.getAttribute("focusable")=="false")&&!!b.querySelector("svg.on")&&!!b.querySelector("svg.off"));
 $("#pw").value="Secret-123";
 const avant=calls.length;
 b.click();
 t("clic : affiché en clair, bouton « pressé », libellé « Masquer… »",etat()=="text|true|Masquer le mot de passe");
 t("la valeur est conservée et le champ garde le focus",$("#pw").value=="Secret-123"&&w.document.activeElement===$("#pw"));
 t("cliquer ne soumet pas le formulaire (aucun appel /api/login)",calls.length==avant);
 b.click();
 t("2e clic : de nouveau masqué",etat()=="password|false|Afficher le mot de passe"&&$("#pw").value=="Secret-123");
 t("le champ code de vérification n'est pas concerné",$("#tp").type!="password"&&!$("#tl").contains(b));
 // à l'envoi : remasqué (hygiène : le mot de passe ne reste pas affiché pendant ni après la tentative), valeur gardée
 $("#lg").value="admin";b.click();
 $("#lf").dispatchEvent(new w.Event("submit",{cancelable:true,bubbles:true}));await tick();await tick();
 t("envoi du formulaire : remasqué, valeur conservée pour réessayer",etat()=="password|false|Afficher le mot de passe"&&$("#pw").value=="Secret-123"&&calls.some(c=>c[0]=="/api/login"&&c[1].password=="Secret-123"));
 t("le message d'erreur est affiché",$("#lerr").textContent=="Identifiant ou mot de passe incorrect");
 // retour sur l'écran de connexion (déconnexion / expiration) : remasqué
 b.click();t("(préparation) affiché",$("#pw").type=="text");
 w.show(false);
 t("retour sur l'écran de connexion : remasqué",etat()=="password|false|Afficher le mot de passe");
 // robustesse : sans le formulaire (page applicative seule) pwVisible ne casse rien
 const p=$("#pw");p.id="autre";w.pwVisible(true);p.id="pw";
 t("sans champ, aucune exception",true);
 t("aucune erreur de script",errs.length==0);if(errs.length)console.log(errs.slice(0,3));
 console.log(`${ok} vérifications OK, ${bad} échec(s)`);process.exit(bad?1:0)})();
