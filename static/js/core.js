"use strict";
/* Noyau : utilitaires, état partagé, appels API, fin de session. */
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])),$=s=>document.querySelector(s),fmt=n=>(+n||0).toLocaleString("fr-FR"),pc=(a,b)=>b?Math.min(100,a/b*100):0;
let D,M,CH={},V="dash",ROLE,ME={};
const debounce=(f,ms=200)=>{let t;return(...a)=>{clearTimeout(t);t=setTimeout(()=>f(...a),ms)}};   // évite un rendu complet à chaque frappe
/* Toutes les dates/heures affichées sont en heure de Tunisie (Africa/Tunis, UTC+1), quel que soit le fuseau de l'appareil. */
const TZ="Africa/Tunis",today=()=>new Date().toLocaleDateString("en-CA",{timeZone:TZ});
const dlg=$("#dlg");
let IDLE_S=300;   // durée d'inactivité autorisée (secondes), fournie par le serveur à la connexion
const dur=s=>s%60?`${s} secondes`:`${s/60} minute${s>60?"s":""}`;
const msgExpired=()=>`Votre session a expiré après ${dur(IDLE_S)} d’inactivité. Veuillez vous reconnecter.`;
const MSG_INVALID="Votre session n’est plus valide. Veuillez vous reconnecter.";
/* Messages personnalisés : clé = texte exact renvoyé par le serveur (j.error), valeur = texte affiché */
const ERR_MSG={
 "Inconnu":"Élément introuvable (il a peut-être déjà été supprimé).",
 "Accès refusé":"Vous n’avez pas l’autorisation d’effectuer cette action.",
 "Réservé à l’administrateur":"Cette action est réservée à l’administrateur.",
 "Méthode non autorisée":"Action non autorisée.",
 "Requête trop volumineuse":"Les données envoyées sont trop volumineuses.",
 "Erreur interne du serveur":"Une erreur est survenue sur le serveur. Réessayez dans un instant.",
 "Base de données indisponible, réessayez dans un instant.":"Service momentanément indisponible. Réessayez dans un instant."
};
/* Messages par défaut selon le code HTTP, si le serveur n’a rien précisé */
const ERR_HTTP={400:"Données invalides.",403:"Accès refusé.",404:"Élément introuvable.",429:"Trop de tentatives. Réessayez plus tard.",500:"Erreur du serveur.",503:"Service indisponible."};

async function api(u,o={}){
 let r;
 try{r=await fetch(u,{credentials:"same-origin",headers:{"Content-Type":"application/json"},...o})}
 catch(e){throw new Error("Connexion impossible")}
 const j=await r.json().catch(()=>({}));
 if(r.status===401&&u!="/api/login"){endSession(j.expired?"expired":"invalid");throw new Error(j.expired?msgExpired():MSG_INVALID)}
 if(!r.ok){const e=new Error(ERR_MSG[j.error]||j.error||ERR_HTTP[r.status]||"Erreur");e.data=j;throw e}
 return j}

/* Télécharge un PDF protégé par la session (fetch + lien temporaire) : session expirée = retour à la connexion, au lieu de télécharger une réponse d'erreur. */
async function pdfGet(url,name){
 let r;
 try{r=await fetch(url,{credentials:"same-origin"})}catch(e){throw new Error("Connexion impossible")}
 if(r.status===401){const j=await r.json().catch(()=>({}));endSession(j.expired?"expired":"invalid");return false}
 if(!r.ok){const j=await r.json().catch(()=>({}));throw new Error(ERR_MSG[j.error]||j.error||ERR_HTTP[r.status]||"Téléchargement impossible")}
 const u=URL.createObjectURL(await r.blob()),a=document.createElement("a");
 a.href=u;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),5000);return true}

/* Champ mot de passe de la connexion : affiché en clair (on=true) ou masqué. Toujours remasqué à l'envoi et au retour sur l'écran de connexion. */
function pwVisible(on){const p=$("#pw"),b=$("#pwv");if(!p||!b)return;p.type=on?"text":"password";b.setAttribute("aria-pressed",String(on));b.setAttribute("aria-label",on?"Masquer le mot de passe":"Afficher le mot de passe")}
function show(ok){if(!ok)pwVisible(false);$("#login").hidden=ok;$("#app").hidden=!ok;FX.screen(ok?$("#app"):$("#login"),!ok)}

/* Ferme la session côté navigateur : efface toutes les données affichées puis revient à l'écran de connexion. */
function endSession(reason,silent){
 Idle.stop();Live.stop();stopPresence();cartoReset();noteReset();
 document.querySelectorAll("dialog[open]").forEach(d=>d.close());
 Object.values(CH).forEach(c=>c&&c.destroy());CH={};D=M=null;ME={};ZCTX=null;
 ["kpis","tdel","tzda","fd","cpres","csup"].forEach(i=>$("#"+i).innerHTML="");
 ["carto","suivi","affectation","comptes","journal","note","profil"].forEach(k=>$("#v-"+k).innerHTML="");
 $("#err").textContent="";
 show(false);
 $("#lerr").textContent=reason==="expired"?msgExpired():reason==="invalid"?MSG_INVALID:"";
 if(!silent){try{localStorage.setItem("rga:logout",(reason||"logout")+":"+Date.now())}catch(e){}}
}
