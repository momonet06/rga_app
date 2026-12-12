"use strict";
/* Tri par colonne. Clic (ou Entrée / Espace) sur un en-tête : croissant, puis décroissant, puis ordre d'origine.
   Le tableau principal (tables.js) trie ses DONNÉES avant la pagination ; les autres tableaux « .tw » sont triés dans le DOM.
   Ces écrans se redessinent à chaque actualisation : l'état du tri est gardé ici (SORT) et ré-appliqué à chaque nouveau tableau. */
const SORT={},SORTCB={};   // SORT[id]={k:colonne,dir:1|-1} ; SORTCB[id]=fonction qui ré-applique le tri
const FR=new Intl.Collator("fr",{numeric:true,sensitivity:"base"});

/* Valeur de tri d'une cellule : nombre (« 1 234 », « 85,5 % »), date (« jj/mm/aaaa [hh:mm] ») ou texte ; null = vide. */
function sortKey(v){
 if(v==null)return null;if(typeof v=="number")return v;
 const s=String(v).trim();if(!s||s=="—"||s=="-")return null;
 let m=/^(\d{2})\/(\d{2})\/(\d{4})(?:\D+(\d{2}):(\d{2}))?/.exec(s);
 if(m)return Date.UTC(+m[3],m[2]-1,+m[1],+(m[4]||0),+(m[5]||0));
 if(/^[-+]?\d[\d\s\u00a0\u202f]*([.,]\d+)?\s*%?$/.test(s))return parseFloat(s.replace(/[\s\u00a0\u202f%]/g,"").replace(",","."));
 return s}
const sortCmp=(a,b)=>typeof a=="number"&&typeof b=="number"?a-b:FR.compare(String(a),String(b));

/* Copie triée de `list` selon SORT[sid] (`get(élément, colonne)` donne la valeur). Sans tri actif : `list` telle quelle.
   Égalités : ordre d'origine conservé. Cellules vides : toujours en dernier, quel que soit le sens. */
function sortList(list,sid,get){
 const st=SORT[sid];if(!st)return list;
 return list.map((x,i)=>[x,sortKey(get(x,st.k)),i]).sort((p,q)=>{
  const a=p[1],b=q[1];
  if(a===null||b===null)return a===b?p[2]-q[2]:a===null?1:-1;
  return sortCmp(a,b)*st.dir||p[2]-q[2]}).map(p=>p[0])}

function sortToggle(sid,k){
 const st=SORT[sid];
 if(!st||st.k!==k)SORT[sid]={k,dir:1};else if(st.dir==1)st.dir=-1;else delete SORT[sid];
 if(SORTCB[sid])SORTCB[sid]()}

/* aria-sort sur les en-têtes (lecteurs d'écran) ; la flèche est dessinée par le CSS. */
function sortMark(t,sid){
 const st=SORT[sid];
 if(t)t.querySelectorAll("th[data-k]").forEach(h=>h.setAttribute("aria-sort",st&&st.k==h.dataset.k?(st.dir==1?"ascending":"descending"):"none"))}

/* Tableau déjà dans le DOM : en-têtes en boutons, lignes réordonnées sur place. */
function sortEnhance(t,sid){
 t.dataset.sortable="1";
 const rows=[...t.rows].slice(1);if(!rows.length)return;
 [...t.rows[0].cells].forEach((c,i)=>{
  if(!c.textContent.trim())return;
  c.dataset.k=i;c.setAttribute("aria-sort","none");
  c.innerHTML=`<button type="button" class="sb" data-sid="${sid}" data-k="${i}">${c.innerHTML}</button>`});
 const tb=rows[0].parentNode;
 SORTCB[sid]=()=>{
  sortList(rows,sid,(r,k)=>{const c=r.cells[k];return c?(c.dataset.v??c.textContent):""}).forEach(r=>tb.appendChild(r));
  sortMark(t,sid)};
 SORTCB[sid]()}

document.addEventListener("click",e=>{const b=e.target.closest&&e.target.closest("button.sb");if(b)sortToggle(b.dataset.sid,b.dataset.k)});

/* Identifiant stable d'un tableau (pour retrouver son tri après redessin) : conteneur à id + rang du tableau dans ce conteneur. */
new MutationObserver(()=>{
 document.querySelectorAll(".tw table:not([data-sortable])").forEach(t=>{
  const h=t.closest("[id]")||document;
  sortEnhance(t,(h.id||"")+":"+[...h.querySelectorAll(".tw table")].indexOf(t))})
}).observe(document.body,{childList:true,subtree:true});
