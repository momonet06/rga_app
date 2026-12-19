"use strict";
/* Mises à jour optimistes des tableaux « Suivi journalier » et « Affectations ».

   Ajout, modification et suppression sont d'abord appliqués à l'écran (D, puis redessin qui conserve filtres, recherche et défilement),
   PUIS envoyés au serveur. Si le serveur refuse ou ne répond pas, le changement est retiré et l'erreur est affichée ; dans tous les cas
   les données du serveur sont relues à la fin (c'est lui qui fait foi : identifiants définitifs, ou état réel après une réponse perdue).

   - Une ligne en cours d'enregistrement (identifiant provisoire « tmp-… », ou ligne en cours de modification) est grisée et ses boutons
     sont désactivés : impossible de la modifier ou de la supprimer avant la réponse du serveur.
   - Tant qu'une écriture est en vol, le temps réel (live.js) ne remplace pas D : sinon l'écran « reculerait » le temps que le serveur
     enregistre. La dernière écriture terminée relance la synchronisation.
   - Annuler = défaire CE changement seulement (par identifiant), jamais restaurer une copie complète de D : d'autres changements
     arrivés entre-temps ne sont pas perdus. */
const Opt=(()=>{
 let pending=0,gen=0,seq=0;const busy=new Set();
 const tmp=()=>"tmp-"+(++seq),
  locked=id=>busy.has(id)||String(id).startsWith("tmp-");

 /* op = {ids (verrouillés pendant l'envoi), apply(), undo(), send()}. Rejette avec l'erreur du serveur APRÈS avoir défait le changement. */
 async function run(op){
  pending++;gen++;op.ids.forEach(i=>busy.add(i));
  op.apply();Live.redraw();
  const done=()=>{pending--;op.ids.forEach(i=>busy.delete(i))};
  try{await op.send()}
  catch(e){
   done();
   if(D){op.undo();Live.redraw();if(!pending)Live.refresh().catch(()=>{})}   // session terminée (D vide) : rien à défaire ni à relire
   throw e}
  done();
  if(D&&!pending)Live.refresh().catch(()=>{})}

 const add=(n,docs,send)=>{
  const rows=docs.map(d=>({...d,id:tmp()})),ids=rows.map(r=>r.id);
  return run({ids,apply:()=>D[n].push(...rows),undo:()=>{D[n]=D[n].filter(r=>!ids.includes(r.id))},send})};

 const edit=(n,id,vals,send)=>{
  let before=null;
  return run({ids:[id],
   apply:()=>{const r=D[n].find(x=>x.id===id);if(r){before={...r};Object.assign(r,vals)}},
   undo:()=>{const r=D[n].find(x=>x.id===id);if(r&&before)Object.assign(r,before)},send})};

 const remove=(n,id,send)=>{
  let row=null,i=-1;
  return run({ids:[id],
   apply:()=>{i=D[n].findIndex(x=>x.id===id);if(i>=0)row=D[n].splice(i,1)[0]},
   undo:()=>{if(row&&!D[n].some(x=>x.id===id))D[n].splice(Math.min(i,D[n].length),0,row)},send})};

 return{add,edit,remove,locked,get pending(){return pending},get gen(){return gen}};
})();
