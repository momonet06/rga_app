/* Parcours de connexion avec double authentification (static/js/main.js) dans jsdom. Lancé par tests/test_front_sort.py. */
const {JSDOM,VirtualConsole}=require("jsdom"),fs=require("fs"),R=require("path").join(__dirname,"..","..")+"/";
const vc=new VirtualConsole();const errs=[];vc.on("jsdomError",e=>errs.push(e.message.split("\n")[0]));
let html=fs.readFileSync(R+"rga/templates/index.html","utf8").replace(/<script[^>]*src=[^>]*><\/script>/g,"").replace(/<script type="application\/ld\+json">[\s\S]*?<\/script>/,"").replace(/{{[A-Z_]+}}/g,"x");
const dom=new JSDOM(html,{runScripts:"dangerously",pretendToBeVisual:true,virtualConsole:vc,url:"https://exemple.test/"});
const w=dom.window;const calls=[];
w.fetch=async(u,o={})=>{const b=o.body?JSON.parse(o.body):{};calls.push([u,b]);
 const J=(s,j)=>({ok:s<400,status:s,json:async()=>j});
 if(u=="/api/session")return J(200,{ok:false,idle_max:300,idle_ttl:0});
 if(u=="/api/login"){ if(b.password!="bon")return J(401,{error:"Identifiant ou mot de passe incorrect"});
  if(!b.totp)return J(401,{error:"Code de vérification requis",totp_required:true});
  if(b.totp!="123456")return J(401,{error:"Code de vérification incorrect",totp_required:true});
  return J(200,{ok:true,role:"observateur",name:"Test",code:"O01",idle_max:300,idle_ttl:300,totp:false})}
 return J(200,{})};
w.matchMedia=w.matchMedia||(()=>({matches:false,addEventListener(){},addListener(){}}));
w.requestAnimationFrame=cb=>setTimeout(cb,0);
const load=f=>{const e=w.document.createElement("script");e.textContent=fs.readFileSync(R+"static/js/"+f,"utf8");w.document.body.appendChild(e)};
for(const f of ["theme.js","core.js","sort.js","fx.js","session.js","dashboard.js","tables.js","carto.js","account.js","notes.js","live.js","main.js"])load(f);
const $=s=>w.document.querySelector(s),tick=()=>new Promise(r=>setTimeout(r,30));
const submit=async()=>{$("#lf").dispatchEvent(new w.Event("submit",{cancelable:true,bubbles:true}));await tick();await tick()};
let ok=0,bad=0;const t=(n,c)=>{c?ok++:(bad++,console.log("ÉCHEC",n))};
(async()=>{
 await tick();
 t("champ code masqué au départ",$("#tl").style.display=="none");
 $("#lg").value="admin";$("#pw").value="faux";await submit();
 t("mauvais mot de passe : champ code toujours masqué + message générique",$("#tl").style.display=="none"&&$("#lerr").textContent=="Identifiant ou mot de passe incorrect");
 $("#pw").value="bon";await submit();
 t("mot de passe juste : le champ code apparaît et le message le demande",$("#tl").style.display==""&&$("#lerr").textContent=="Code de vérification requis");
 t("le mot de passe est conservé dans le formulaire pour le 2e envoi",$("#pw").value=="bon");
 $("#tp").value="000000";await submit();
 t("code faux : message, champ toujours visible",$("#lerr").textContent=="Code de vérification incorrect"&&$("#tl").style.display=="");
 $("#tp").value="123456";await submit();
 const last=calls.filter(c=>c[0]=="/api/login").pop();
 t("le code est bien envoyé au serveur",last[1].totp=="123456"&&last[1].login=="admin");
 t("succès : champs vidés et champ code remasqué",$("#pw").value==""&&$("#tp").value==""&&$("#tl").style.display=="none");
 t("aucune erreur de script",errs.length==0);if(errs.length)console.log(errs.slice(0,3));
 console.log(`${ok} vérifications OK, ${bad} échec(s)`);process.exit(bad?1:0)})();
