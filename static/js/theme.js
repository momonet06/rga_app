"use strict";
/* Thème clair / sombre.
   Chargé dans <head> SANS defer : le thème est appliqué avant le premier affichage (pas de flash).
   Par défaut on suit le réglage du système ; dès que l'utilisateur se sert de l'interrupteur, son choix est mémorisé (localStorage)
   et partagé entre les onglets. Chaque changement émet l'évènement « rga:theme » (main.js y réagit : interrupteur, graphiques). */
const Theme=(()=>{
 const KEY="rga:theme",root=document.documentElement,mq=matchMedia("(prefers-color-scheme:dark)");
 const stored=()=>{try{const v=localStorage.getItem(KEY);return v==="light"||v==="dark"?v:null}catch(e){return null}};
 const wanted=()=>stored()||(mq.matches?"dark":"light");
 const apply=t=>{root.dataset.theme=t;dispatchEvent(new CustomEvent("rga:theme",{detail:t}))};
 const get=()=>root.dataset.theme;
 function set(t){
  if(t===get())return;
  try{localStorage.setItem(KEY,t)}catch(e){}
  /* Fondu enchaîné de toute la page quand le navigateur sait le faire (View Transitions), sinon changement immédiat. */
  if(document.startViewTransition&&!matchMedia("(prefers-reduced-motion:reduce)").matches)document.startViewTransition(()=>apply(t));
  else apply(t)}
 root.dataset.theme=wanted();                                                   // sans évènement : personne n'écoute encore
 mq.addEventListener("change",()=>{if(!stored())apply(wanted())});            // le système change et l'utilisateur n'a rien choisi
 addEventListener("storage",e=>{if(e.key===KEY&&wanted()!==get())apply(wanted())});   // choix fait dans un autre onglet
 return{get,set,toggle:()=>set(get()==="dark"?"light":"dark")};
})();
