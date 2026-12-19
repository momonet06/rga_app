"use strict";
/* Temps réel : toutes les 5 s, le navigateur demande à /api/changes un simple numéro de révision (plus l'état des connexions
   pour l'administrateur). Si le numéro a changé, les données sont rechargées et l'écran mis à jour en conservant les filtres,
   la recherche et la position de défilement.
   - Ces requêtes ne prolongent PAS la session (l'expiration par inactivité reste exacte) et ne comptent pas comme une activité.
   - Rien n'est demandé quand l'onglet est caché ; au retour sur l'onglet, une vérification immédiate a lieu.
   - Sondage plutôt que flux permanent (SSE/WebSocket) : le serveur n'a que 4 threads, un flux par onglet les épuiserait. */
const Live=(()=>{
 const EVERY=5000;
 let timer=null,rev=null,busy=false;

 /* Appelé après chaque chargement complet des données (le serveur y joint la révision correspondante). */
 const seen=r=>{rev=r??null};

 /* Applique `change()` (qui modifie D) puis redessine l'écran en conservant la délégation choisie, la recherche, le focus et le défilement. */
 function keep(change){
  const fd=$("#fd").value,sy=scrollY,grid=V=="suivi"||V=="affectation",
   q=grid?$("#q-"+V):null,qs=q?{v:q.value,focus:document.activeElement===q,a:q.selectionStart,b:q.selectionEnd}:null,
   tw=grid?document.querySelector("#v-"+V+" .tw"):null,ts=tw?tw.scrollTop:0,
   anim=window.Chart?Chart.defaults.animation:undefined;
  change();
  if([...$("#fd").options].some(o=>o.value===fd))$("#fd").value=fd;   // maps() reconstruit la liste des délégations
  if(V=="comptes"||V=="profil"||V=="journal")return;                               // ces vues ne dépendent pas des données et contiennent des champs de saisie
  if(window.Chart)Chart.defaults.animation=false;                     // pas de graphiques qui se redessinent en s'animant à chaque mise à jour
  render();
  const restore=()=>{                                                 // tableaux : la recherche, le focus et le défilement sont conservés
   const q2=grid?$("#q-"+V):null;
   if(qs&&q2){q2.value=qs.v;(q2.applyNow||q2.oninput)&&(q2.applyNow||q2.oninput)();if(qs.focus){q2.focus();try{q2.setSelectionRange(qs.a,qs.b)}catch(e){}}}
   const tw2=grid?document.querySelector("#v-"+V+" .tw"):null;if(tw2)tw2.scrollTop=ts;
   scrollTo(0,sy)};
  restore();                                                          // tout de suite (pas de scintillement), puis après le rendu asynchrone du tableau de bord
  setTimeout(()=>{if(window.Chart)Chart.defaults.animation=anim;restore()},0)}

 /* Recharge les données sans perdre l'état de l'écran. */
 async function refresh(){
  const g=Opt.gen,d=await api("/api/data");
  if(!D||Opt.pending||Opt.gen!==g)return;   // session terminée, ou une écriture est partie pendant la requête : ces données sont déjà périmées (la fin de l'écriture relance une synchronisation)
  keep(()=>{D=d;rev=d.rev??null;maps()})}

 /* Redessine D tel quel (changement optimiste appliqué ou annulé), sans aller chercher le serveur. */
 const redraw=()=>{if(D)keep(()=>{})};

 async function tick(){
  if(busy||document.hidden||!D)return;
  busy=true;
  try{
   const j=await api("/api/changes"+(ROLE=="admin"&&V=="dash"?"?presence=1":""));   // la présence n'est calculée que si la card est visible
   if(j.presence&&V=="dash")renderPresence(j.presence);
   if(rev!==null&&j.rev!==rev&&!Opt.pending)await refresh()}
  catch(e){/* 401 : api() ferme déjà la session ; réseau coupé ou autre erreur : on réessaie au prochain tour */}
  finally{busy=false}}

 const vis=()=>{if(!document.hidden)tick()};
 function start(){stop();timer=setInterval(tick,EVERY);document.addEventListener("visibilitychange",vis);addEventListener("online",vis)}
 function stop(){clearInterval(timer);timer=null;rev=null;busy=false;document.removeEventListener("visibilitychange",vis);removeEventListener("online",vis)}
 return{start,stop,seen,refresh,redraw};
})();
