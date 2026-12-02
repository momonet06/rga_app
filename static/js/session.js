"use strict";
/* Expiration de session après 5 minutes d'inactivité (le serveur applique la même règle).
   - Toute action de l'utilisateur repousse l'échéance ; un signal /api/ping synchronise le serveur.
   - 30 s avant l'échéance : fenêtre d'avertissement avec compte à rebours.
   - Plusieurs onglets : l'activité (et la déconnexion) est partagée via localStorage. */
const Idle=(()=>{
 const WARN=30000,SETTLE=5000,EVERY=30000,KEY="rga:act",EV=["pointerdown","pointermove","keydown","wheel","scroll","touchstart"];
 let max=300000,deadline=0,lastAct=0,lastPing=0,timer=null,warn=false;
 const box=()=>$("#idle");
 const shared=()=>{try{return +localStorage.getItem(KEY)||0}catch(e){return 0}};
 const publish=t=>{try{localStorage.setItem(KEY,String(t))}catch(e){}};
 const post=u=>fetch(u,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"}});

 function act(){
  if(!timer||warn)return;               // pendant l'avertissement, seul le bouton « Rester connecté » prolonge
  const n=Date.now();if(n-lastAct<1000)return;
  lastAct=n;deadline=n+max;publish(n)}

 async function ping(){
  try{const r=await post("/api/ping");if(r.status===401){endSession("expired");return false}return true}
  catch(e){return true}                 // réseau coupé : on laisse l'échéance locale décider
 }
 function showWarn(left){if(!warn){warn=true;if(!box().open)box().showModal()}$("#idle-s").textContent=Math.max(1,Math.ceil(left/1000))}
 function hideWarn(){if(warn){warn=false;if(box().open)box().close()}}
 function expire(){post("/api/logout").catch(()=>{});endSession("expired")}

 function tick(){
  if(!timer)return;
  const sa=shared();
  if(sa>lastAct){lastAct=sa;deadline=sa+max;hideWarn()}   // activité détectée dans un autre onglet
  const n=Date.now(),left=deadline-n;
  if(left<=0)return expire();
  if(left<=WARN)return showWarn(left);
  hideWarn();
  // le serveur est prévenu 5 s après la dernière action, puis au plus toutes les 30 s pendant l'activité
  if(lastAct>lastPing&&(n-lastAct>=SETTLE||n-lastPing>=EVERY)){lastPing=n;ping()}
 }
 async function stay(){
  if(await ping()){const n=Date.now();lastAct=lastPing=n;deadline=n+max;publish(n);hideWarn()}}
 function onVis(){if(!document.hidden)tick()}

 function start(maxSeconds){
  stop();
  max=maxSeconds*1000;const n=Date.now();
  lastAct=lastPing=n;deadline=n+max;publish(n);
  EV.forEach(e=>addEventListener(e,act,{passive:true,capture:true}));
  document.addEventListener("visibilitychange",onVis);
  timer=setInterval(tick,1000)}
 function stop(){
  if(timer)clearInterval(timer);timer=null;
  EV.forEach(e=>removeEventListener(e,act,{capture:true}));
  document.removeEventListener("visibilitychange",onVis);
  hideWarn()}

 // Déconnexion/expiration dans un autre onglet
 addEventListener("storage",e=>{if(e.key==="rga:logout"&&timer)endSession(String(e.newValue||"").startsWith("expired")?"expired":null,true)});
 return {start,stop,stay,tick}
})();
