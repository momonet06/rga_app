# RGA 2026/2027 – Suivi des entretiens (CRDA Nabeul)

Application web pour le suivi des entretiens réalisés dans le Gouvernorat de Nabeul au profit du projet RGA 2026/2027.
Flask + MongoDB, hébergée sur Render.

## Structure

```
app.py                  point d'entrée (gunicorn app:app)
rga/
  __init__.py           fabrique create_app()
  config.py             variables d'environnement + .env (Settings)
  db.py, ctx.py         connexion MongoDB, accès à cfg / db / throttle
  auth.py               sessions, décorateurs @auth / @admin, expiration par inactivité
  security.py           HTTPS, CSRF, en-têtes (CSP stricte), cache, compression gzip
  throttle.py           limiteur de tentatives de connexion
  totp.py, mfa.py       double authentification de l'administrateur (TOTP, RFC 6238)
  device.py             cookie « appareil connu » (verrou de compte)
  validation.py         validation des lignes suivi / affectation (dates, délégation de la ZDA, affectations)
  integrity.py          contrôle d'intégrité des données existantes (lecture seule, `scripts/check_integrity.py`)
  audit.py              piste d'audit des saisies (qui a créé / modifié / supprimé quoi) ; consultation : routes/audit_routes.py
  notes.py              notation mensuelle : barèmes, catégories, validation (logique pure)
  pdf.py                PDF des notes (ReportLab)
  report.py             rapport PDF d'avancement par délégation (calculs jour/semaine/mois + graphiques ReportLab)
  manual.py             manuels d'utilisation en PDF (administrateur, superviseur, observateur)
  site.py               rendu du gabarit HTML (URL publique, version des assets)
  errors.py             erreurs JSON (API) et vraie page 404
  templates/index.html  gabarit de la page d'accueil (SEO)
  rev.py                numéro de révision des données (temps réel)
  routes/               auth_routes, data_routes, admin_routes, audit_routes, live_routes, notes_routes, manual_routes, carto_routes, report_routes, site_routes
static/
  css/app.css
  js/                   theme (clair/sombre), core, fx (animations), session (inactivité), sort (tri des colonnes), dashboard, tables, account, journal (piste d'audit), carto (carte), notes (menu Note), live (temps réel), main
  assets/               logo, Chart.js et Leaflet (chargés seulement après connexion), motion.min.js (animations)
scripts/migrate_to_mongo.py   import unique Excel/JSON -> MongoDB
scripts/motion/entry.js       point d'entrée pour régénérer static/assets/motion.min.js
tests/                  303 tests, sans MongoDB ni réseau (python -m unittest discover -s tests -t .)
render.yaml             blueprint Render (optionnel)
```

## Lancer en local

```bash
pip install -r requirements.txt
cp .env.example .env          # puis renseigner APP_PASSWORD, MONGO_URI… et décommenter DEV=1
python app.py                 # http://127.0.0.1:5000
python -m unittest discover -s tests -t .   # aucune connexion MongoDB : base factice en mémoire (RGA_TEST_REAL_MONGO=1 pour un vrai MongoDB jetable)
```

## Variables d'environnement

| Variable | Rôle |
|---|---|
| `APP_PASSWORD` | mot de passe administrateur (12 caractères minimum en production) |
| `SECRET_KEY` | clé de signature des sessions (32+ caractères aléatoires) |
| `MONGO_URI`, `MONGO_DB` | base MongoDB (obligatoire en production) |
| `ADMIN_LOGIN` | identifiant administrateur (défaut `admin`) |
| `PUBLIC_URL` | URL publique : canonical, Open Graph, `robots.txt`, `sitemap.xml` |
| `SESSION_IDLE_SECONDS` | expiration par inactivité, défaut **300 (5 min)** |
| `SESSION_MAX_SECONDS` | durée absolue maximale d'une session, défaut 28800 (8 h) |
| `ADMIN_TOTP_SECRET` | secret TOTP de l'administrateur (base32, généré par `scripts/totp_setup.py`) : active la double authentification |
| `SUIVI_MIN_DATE` | premier jour de campagne (AAAA-MM-JJ, défaut `2026-01-01`) : une saisie de suivi ne peut être ni antérieure, ni postérieure à aujourd'hui (heure de Tunis) |
| `OWNER_NAME`, `OWNER_PHONE` | coordonnées affichées **uniquement à l'administrateur connecté** |

Par défaut (sans `DEV=1`), l'application se comporte comme en production : elle refuse de démarrer sans `APP_PASSWORD` (12 caractères minimum), `SECRET_KEY` (32 minimum) et `MONGO_URI`. Pour le développement local, définir `DEV=1` (cookie non `Secure`, mot de passe par défaut toléré).

## Déploiement sur Render

- Build : `pip install -r requirements.txt`
- Démarrage : `gunicorn app:app --workers 1 --threads 4 --timeout 60 --access-logfile -`
  (un seul worker : le limiteur de tentatives de connexion est en mémoire)
- Health check : `/healthz`
- `runtime.txt` n'est pas lu par Render : la version de Python est fixée par la variable `PYTHON_VERSION` (voir `render.yaml`, ou le tableau de bord pour un service créé à la main).

## Caches en mémoire

Tout est gardé **dans le processus** (un seul worker sur Render, voir plus haut) : pas de Redis, pas de service supplémentaire. Chaque cache a une durée de vie maximale et, quand c'est possible, une invalidation à l'écriture.

| Cache | Contenu | Durée | Vidé quand |
|---|---|---|---|
| Révision (`rev.py`) | numéro de révision des données | 3 s | chaque écriture du processus (`rev.bump()`) |
| `/api/data` (`PayloadCache`) | réponse JSON, **une entrée par périmètre** (administrateur, observateur, un superviseur donné) | 60 s | chaque écriture : la clé contient la révision |
| `/api/carto` | géométries, par jeu de ZDA visibles | 600 s | une affectation modifiée change le jeu de ZDA, donc la clé ; sinon expiration |
| **Référentiel** (`data_routes.read_ref`) | superviseurs, enquêteurs, secteurs, délégations, ZDA : copie **complète**, la même pour tous | 300 s | expiration ou redémarrage |

- **Référentiel** : aucune route de l'application n'écrit ces cinq collections (seuls `scripts/migrate_to_mongo.py` ou une modification à la main dans MongoDB le font), il n'y a donc pas d'écriture à laquelle brancher une invalidation. Une modification manuelle apparaît au plus tard après 300 s (+ 60 s de cache de `/api/data`) ; pour la voir aussitôt, redémarrer le service. Auparavant, chaque écriture faisait relire ces cinq collections pour chaque périmètre connecté.
- Le référentiel en cache n'est **jamais** envoyé tel quel : `build_data` le filtre ensuite selon le rôle (l'observateur ne reçoit pas les e-mails / GSM des superviseurs, un superviseur seulement son périmètre). `read_ref()` renvoie une copie du dictionnaire ; ne jamais modifier ses listes sur place. Tests : `tests/test_refcache.py`.
- **Jamais en cache** : comptes et mots de passe (`users`, relus à chaque requête pour qu'un mot de passe réinitialisé ou un compte supprimé coupe la session aussitôt), sessions, saisies (`suivi`) et affectations brutes, notes, journal d'audit.
- Plusieurs workers ou instances : chaque processus a ses propres caches ; les bornes de durée ci-dessus restent vraies, et la révision (stockée dans MongoDB) se propage en 3 s. C'est le moment où un cache partagé (Redis) deviendrait utile.

## Double authentification de l'administrateur (TOTP)

Le compte administrateur voit et exporte toutes les données : en plus du mot de passe, il peut exiger un code à 6 chiffres
renouvelé toutes les 30 s (Google Authenticator, Microsoft Authenticator, Aegis, FreeOTP…). Aucune dépendance supplémentaire.

1. `python scripts/totp_setup.py` : génère le secret, l'affiche (clé à saisir ou adresse `otpauth://`) et vérifie un premier code.
2. Définir `ADMIN_TOTP_SECRET` chez l'hébergeur (Render : *Environment*), redéployer.
3. À la connexion, après le mot de passe, le formulaire demande le code. Un code ne sert qu'une fois ; ±30 s de décalage d'horloge sont tolérés.

- **Facultatif au déploiement** : sans `ADMIN_TOTP_SECRET`, rien ne change (un avertissement est écrit au démarrage en production).
  L'imposer d'emblée vous aurait enfermé dehors lors de la mise à jour.
- **Téléphone perdu** : retirer `ADMIN_TOTP_SECRET`, redéployer, puis refaire la procédure. Garder le secret dans un gestionnaire de mots de passe.
- Un code faux compte comme un échec ; au-delà de 10 codes faux pour le compte, plus aucun essai pendant 5 min.
- Les superviseurs et observateurs ne sont pas concernés. Le secret n'est jamais journalisé.

## Verrou de compte et « appareil connu »

Le verrou par compte (20 échecs, toutes IP confondues) protège contre les attaques réparties, mais permettait à n'importe qui de **bloquer l'administrateur
ou un superviseur indéfiniment**, même avec le bon mot de passe. Un simple ralentissement n'y change rien (un attaquant patient occupe le créneau en permanence).
Maintenant, un navigateur qui s'est déjà connecté avec succès reçoit un cookie signé (HttpOnly, 30 jours) lié au compte **et** à son mot de passe actuel :
le verrou de compte ne le concerne plus. Un attaquant n'a pas ce cookie, pour lui le verrou reste entier.

- Le cookie ne remplace jamais le mot de passe et ne lève pas les limites par IP ni par couple (IP, identifiant).
- Il devient invalide si le mot de passe change (réinitialisation, changement), si `SECRET_KEY` change, ou après 30 jours.
- Premier accès depuis un nouvel appareil **pendant** une attaque : refusé (429) jusqu'à la fin du verrou (5 min). C'est le compromis assumé.

## Tri des colonnes

Dans tous les tableaux, un clic (ou Entrée / Espace au clavier) sur un en-tête trie : croissant, puis décroissant, puis ordre d'origine. Le tri comprend les nombres (`1 250`), les pourcentages, les dates `jj/mm/aaaa` et le texte (sans tenir compte de la casse ni des accents) ; les cellules vides restent en dernier.
Dans « Suivi journalier » et « Affectations », il s'applique à **toutes** les lignes, pas seulement aux 200 affichées, et se combine avec la recherche. Il est conservé quand l'écran se rafraîchit.
Tests : `npm install --no-save jsdom` (une fois, à la racine) ; la suite habituelle exécute alors les tests du front avec Node (ignorés si Node ou jsdom sont absents).

## Mises à jour optimistes (Suivi journalier et Affectations)

Ajouter, modifier ou supprimer une ligne se voit **tout de suite** à l'écran ; la requête part ensuite au serveur (`static/js/optimistic.js`, appelé par `tables.js`).

- **Ajout / modification** : le formulaire se ferme, la ligne apparaît (ou change), **grisée** et sans boutons tant que le serveur n'a pas répondu. Les tableaux de bord, la liste des enquêteurs encore libres, etc. en tiennent compte aussitôt.
- **Refus ou panne** (doublon, règle de gestion, réseau coupé, erreur 500…) : le changement est retiré, le **formulaire se rouvre avec ce qui avait été saisi** (y compris les lignes d'une saisie groupée et les ZDA cochées) et le message du serveur. Une **suppression** refusée remet la ligne à sa place et affiche le message.
- **Le serveur reste l'autorité** : il valide tout comme avant (rien n'est contourné côté client). Après chaque écriture, réussie ou non, l'écran relit `/api/data` : identifiants définitifs, ou état réel si la réponse s'est perdue. Les contrôles purement locaux (aucune ZDA cochée…) laissent le formulaire ouvert, sans rien envoyer.
- **Temps réel** : tant qu'une écriture est en vol, le sondage (`live.js`) ne remplace pas l'écran (sinon la ligne « reculerait » le temps que le serveur enregistre), et une lecture partie avant l'écriture est ignorée. La dernière écriture terminée relance une seule synchronisation. Annuler un changement ne défait que **ce** changement : un autre, arrivé entre-temps, est conservé.
- **Session expirée** pendant l'enregistrement : retour à l'écran de connexion, rien n'est rouvert.
- **Pas optimiste, volontairement** : comptes et mots de passe (le serveur génère le mot de passe), notes mensuelles et chauffeurs (le total et la catégorie sont calculés par le serveur), connexion. Rien n'y change : ils attendent la réponse.
- Tests : `tests/js/optimistic.test.js` (vraie page, faux serveur dont on retient les réponses ; nécessite `npm install --no-save jsdom`).

## Piste d'audit des saisies

Chaque création, modification ou suppression d'une ligne de **suivi** ou d'**affectation** (saisie simple, groupée, ou faite par l'administrateur) ajoute une entrée dans la collection MongoDB `audit` : date (UTC), compte et rôle de l'auteur, action, feuille, identifiant de la ligne et valeurs concernées (création : valeurs saisies ; modification : seulement les champs changés, `avant → après` ; suppression : la ligne supprimée est conservée). Une saisie groupée partage un même identifiant de lot (`batch`). Une modification qui ne change aucune valeur, un refus (403, 400…) ou une erreur ne laissent aucune entrée.

- **Consultation** : onglet **Journal** (administrateur uniquement) avec filtres feuille / action / compte et « Afficher plus » ; API `GET /api/audit?sheet=&action=&actor=&ref=&limit=&before=` ; feuille **Journal** dans l'export Excel (les 50 000 entrées les plus récentes).
- **Lecture seule** : l'application ne modifie ni ne supprime jamais une entrée. Pour une garantie plus forte, donner à l'utilisateur MongoDB de l'application un rôle sans `update`/`remove` sur `audit`.
- Les lignes portent aussi `created_by`, `created_at`, `updated_by`, `updated_at` (jamais envoyés au navigateur ni exportés dans les feuilles de données).
- **Limite connue** : l'entrée est écrite juste après la ligne, sans transaction. Si MongoDB tombe entre les deux, la saisie est conservée et l'entrée complète est écrite dans les journaux de l'application (`audit_ecriture_echec`, niveau ERROR) pour qu'aucune trace ne se perde en silence.
- **Volume** : environ 300 octets par entrée ; archiver ou purger périodiquement (export puis suppression directe dans MongoDB).

## Contrôles de cohérence des saisies

Appliqués par le serveur (jamais seulement par l'interface), à l'ajout comme à la modification :

- **Date du suivi** : pas dans le futur (heure de Tunis) et pas avant `SUIVI_MIN_DATE`. Une faute de frappe (2062 au lieu de 2026) décalait toute la fenêtre du rapport PDF.
- **Délégation du suivi** : doit être celle de la ZDA d'après le référentiel (ZDA → secteur → délégation). Sinon on pouvait créditer des entretiens à une autre délégation. Référentiel incomplet : pas de blocage.
- **Affectation** : ZDA présente au référentiel, délégation de cette ZDA, superviseur existant (les mêmes règles valent pour l'affectation multiple).

Avant de déployer ces contrôles sur une base existante, mesurer ce qu'ils refuseraient dans les données déjà saisies (lecture seule, ne modifie rien) :

```bash
python scripts/check_integrity.py     # MONGO_URI / MONGO_DB dans l'environnement ou dans .env
```

## Journal des connexions

`login_ok`, `login_echec` et `login_bloque` sont écrits dans les journaux (niveau INFO/WARNING) avec l'adresse IP et le code du compte. Le mot de passe n'est jamais écrit ;
un identifiant qui n'a pas la forme d'un code (S01, O02, admin) est remplacé par `?` (un mot de passe tapé dans le mauvais champ ne doit pas finir dans les journaux).
Les adresses IP étant des données personnelles, limiter la durée de conservation des journaux de l'hébergeur.

## Déconnexion et révocation des sessions

La session est un cookie signé côté navigateur. Une déconnexion **révoque** aussi son identifiant côté serveur : un cookie copié avant la déconnexion (poste partagé, malware) n'ouvre plus rien, pour tous les rôles. La liste des sessions révoquées est en mémoire, bornée (5 000) et s'efface d'elle-même (une entrée ne sert que `IDLE_SECONDS` + 1 min).
La session de l'administrateur est liée à `APP_PASSWORD` : **changer ce mot de passe déconnecte immédiatement toutes les sessions admin** (celles ouvertes avant la mise à jour de l'application doivent aussi se reconnecter une fois). Les sessions d'un superviseur ou d'un observateur sont, comme avant, invalidées par un changement ou une réinitialisation de leur mot de passe.

## Performances (mesurées, 30 000 lignes de suivi)

| Opération | Avant | Après |
|---|---|---|
| Export Excel `/api/export` | 154 s (au-delà du délai gunicorn de 60 s : échec) | 1,8 s |
| Affectation de 200 ZDA en une fois | ~1 000 requêtes MongoDB | 8 |
| `/api/data` après une écriture (administrateur / un superviseur) | 72 ms / 38 ms | inchangé (déjà compressé en gzip) |

L'export était quadratique : `ws.max_row` d'openpyxl recalcule le maximum de toutes les cellules à chaque appel, et il était appelé deux fois par ligne. Le numéro de ligne est maintenant compté localement (tests : `ExportExcel`, `AffectationEnLot`).

## Expiration de session (5 minutes)

Règle appliquée **des deux côtés** :

- **Serveur** : chaque requête API authentifiée met à jour l'heure de dernière activité ; au-delà de 5 min sans requête,
  la session est détruite (401 `expired`). `/api/session` est en lecture seule et ne prolonge pas la session.
  `/api/ping` sert de signal d'activité. Durée absolue maximale : 8 h.
- **Navigateur** (`static/js/session.js`) : toute action repousse l'échéance ; 30 s avant la fin une fenêtre propose
  « Rester connecté » ; à l'échéance, déconnexion, effacement des données affichées et message sur l'écran de connexion.
  L'activité et la déconnexion sont partagées entre onglets.

## Card « Superviseurs connectés » (tableau de bord administrateur)

Visible uniquement pour l'administrateur. Pour chaque superviseur ayant un compte : état (en ligne / hors ligne), dernier accès et dernière connexion.
Les dates sont stockées dans la collection `users` (`last_login`, `last_seen`, `online`, en secondes epoch). `last_seen` est rafraîchi à chaque requête
authentifiée du superviseur (écriture au plus toutes les 30 s). Un superviseur est « en ligne » s'il n'a pas cliqué sur Déconnexion et si son dernier accès
date de moins de `SESSION_IDLE_SECONDS`. Endpoint : `GET /api/presence` (admin). La card se rafraîchit toutes les 5 s tant qu’elle est affichée (voir « Temps réel ») ; ce sondage ne prolonge pas la session admin.

## Saisie multiple du suivi journalier

« + Ajouter » (vue *Suivi journalier*) ouvre un formulaire à lignes multiples : on choisit la date, la délégation et la ZDA, puis une ligne par enquêteur
(enquêteur + nombre d'entretiens). Le bouton « + Ajouter un enquêteur » ajoute une ligne (un enquêteur ne peut être choisi qu'une fois), « ✕ » la retire, et le total
est affiché. Un enregistrement est créé par enquêteur. Côté serveur : `POST /api/suivi/multi` (`{date_jour, Delegation, ZDA, lignes:[{Interviewer, nbre_Entretien}]}`,
50 lignes maximum), mêmes règles qu'une saisie simple, **tout ou rien** (rien n'est écrit si une seule ligne est invalide). La modification d'une ligne existante reste
un formulaire simple. La validation (`validate_suivi_lines` dans `rga/validation.py`) lit la base **5 fois en tout**, quel que soit le nombre de lignes (délégation, affectation, superviseurs,
enquêteurs autorisés, saisies déjà enregistrées) ; la première erreur dans l'ordre des lignes est celle qui est renvoyée. L'index unique reste le filet de sécurité contre une saisie simultanée.

## Rapport détaillé d'avancement (administrateur)

Bouton **« 📊 Rapport détaillé (PDF) »** dans la barre de filtres du tableau de bord, **visible et utilisable par l'administrateur seul** : `GET /api/report/pdf` répond 403 aux superviseurs et aux observateurs (contrôle côté serveur, décorateur `@admin`), 401 sans session.

Le PDF (A4 paysage, `rga/report.py`, graphiques dessinés avec `reportlab.graphics`, aucune dépendance en plus) contient :

1. **Synthèse par délégation** : prévu, réalisé, avancement, jours de saisie, moyenne par jour, dernière saisie, et deux histogrammes (prévu/réalisé, avancement %) ;
2. **Évolution quotidienne** : courbe des 30 derniers jours (avec moyenne mobile sur 7 jours) et tableau délégation × 14 derniers jours ;
3. **Évolution hebdomadaire** : histogramme des 12 dernières semaines (semaines ISO, lundi au dimanche) et tableau délégation × semaine ;
4. **Évolution mensuelle** : histogramme des 12 derniers mois et tableau délégation × mois ;
5. **Détail par délégation** : courbe par jour, histogrammes par semaine et par mois, pour chaque délégation.

Les tableaux ont des cases colorées selon le volume. Les définitions sont celles du tableau de bord (réalisé = somme de `nbre_Entretien`, prévu = somme de `expl` des ZDA, avancement plafonné à 100 %). Les dates « Du » / « Au » du tableau de bord, si elles sont renseignées, limitent la période du rapport (`?du=AAAA-MM-JJ&au=AAAA-MM-JJ`, 10 ans maximum, 400 si invalide) ; le prévu n'est pas filtré, comme sur le tableau de bord. Les jours sans saisie comptent pour 0. Une saisie dont la délégation n'est plus au référentiel apparaît quand même, en fin de liste.

## SEO – à faire après le déploiement

1. Renseigner `PUBLIC_URL` (ou votre domaine personnalisé) puis redéployer.
2. Google Search Console : ajouter la propriété, soumettre `/sitemap.xml`, tester `/` avec « Inspection d'URL ».
3. Seule la page d'accueil est indexable ; l'API et les données restent derrière l'authentification (`noindex`).
4. Idéal : ajouter une image Open Graph de 1200×630 px (le logo actuel est petit).
5. Plan Render gratuit : le service s'endort après ~15 min d'inactivité, ce qui ralentit le crawl.

## Animations

`static/js/fx.js` utilise [Motion](https://motion.dev) (MIT), la version sans React de Framer Motion, embarquée dans
`static/assets/motion.min.js` (auto-hébergée : la CSP n'autorise que `'self'`). Au programme : indicateur d'onglet qui glisse,
menu utilisateur animé (panneau bas sur mobile), transitions entre vues, apparition au défilement, compteurs animés sur les indicateurs, retour d'appui sur les boutons.
Tout est facultatif : si le fichier manque, ou si l'utilisateur a activé « réduire les animations », l'application fonctionne à l'identique, sans mouvement.

Régénérer le bundle (Node 18+) :

```bash
mkdir /tmp/mb && cd /tmp/mb && npm i motion esbuild && cp <dépôt>/scripts/motion/entry.js .
npx esbuild entry.js --bundle --minify --format=iife --target=es2019 \
  --banner:js="/* motion $(node -p "require('motion/package.json').version") (MIT) - https://motion.dev */" \
  --outfile=<dépôt>/static/assets/motion.min.js
```

## Thème clair / sombre

Interrupteur dans l'en-tête, à droite. Par défaut le thème suit le système ; dès qu'on utilise l'interrupteur, le choix est mémorisé
(`localStorage`, clé `rga:theme`) et partagé entre les onglets. `static/js/theme.js` est chargé dans `<head>` sans `defer` pour appliquer
le thème avant le premier affichage ; les couleurs sombres sont définies une seule fois, dans `:root[data-theme=dark]` (`app.css`).

## Card « Enquêteurs par superviseur » (tableau de bord administrateur)

Nombre d'enquêteurs rattachés à chaque superviseur (collection `interviewers`, champ `code_s`), du plus grand au plus petit, avec le total.
Les enquêteurs dont le code superviseur est inconnu sont comptés à part (« Sans superviseur »). Calcul côté navigateur, sans route supplémentaire.

## Fuseau horaire

Toutes les dates et heures affichées (dernier accès, dernière connexion, date du jour proposée dans les formulaires) sont en heure de Tunisie
(`Africa/Tunis`, constante `TZ` de `static/js/core.js`), quel que soit le fuseau de l'appareil. En base, les horodatages restent en secondes epoch (UTC).

## Temps réel

Les écrans se mettent à jour sans recharger la page, avec un délai de 5 s au plus.

- **Serveur** : un compteur de révision (collection `meta`, document `rev`) est incrémenté à chaque ajout, modification ou suppression de `suivi` / `affectation`.
  Il est gardé en mémoire 3 s (`rev.TTL`) pour que les sondages ne relisent pas MongoDB à chaque fois ; chaque écriture du processus l'invalide aussitôt.
  Une écriture venue d'un autre processus est donc vue avec 3 s de retard au plus.
  `GET /api/changes` renvoie ce numéro (et, pour l'administrateur, l'état des connexions). `GET /api/data` renvoie aussi la révision correspondant aux données.
- **Navigateur** (`static/js/live.js`) : toutes les 5 s, `/api/changes` est interrogé ; si la révision a changé, les données sont rechargées et l'écran redessiné
  en conservant le filtre de délégation, la recherche des tableaux (et leur focus) et la position de défilement. Aucune requête quand l'onglet est caché ;
  vérification immédiate au retour sur l'onglet.
- **Session** : ces sondages ne prolongent pas la session (`NO_REFRESH`) et ne comptent pas comme une activité du superviseur (`@watch`) : l'expiration
  après 5 min d'inactivité et l'état « en ligne » restent exacts.
- **Pourquoi un sondage et pas SSE/WebSocket** : Render est configuré avec 1 worker et 4 threads ; un flux permanent par onglet épuiserait les threads.
- Une modification faite directement dans la base (Atlas, `scripts/migrate_to_mongo.py`) n'incrémente pas la révision : elle apparaît au prochain
  rechargement de page ou à la prochaine écriture faite via l'application.

## Cartographie des ZDA

Menu « Cartographie » : chaque ZDA est dessinée sur la carte, colorée selon son avancement, avec son **nombre d'entretiens approuvés** et son **pourcentage d'avancement**
(étiquette sur la forme dès le zoom 12, détail complet au clic). Filtres : délégation et recherche (n° de ZDA ou secteur) ; la ligne de synthèse signale aussi les ZDA sans géographie.

- **Base** : champ `geographie` de la collection `zda`, un objet GeoJSON de type `Feature` (WGS84, ordre `[longitude, latitude]`). Une géométrie seule, un `FeatureCollection` d'un élément
  ou le même objet stocké en texte JSON sont aussi acceptés ; un contenu inutilisable est ignoré (la ZDA est comptée « sans géographie »).
- **Serveur** : `GET /api/carto` ne renvoie que les géométries (`properties.code` = code ZDA), avec le même périmètre que `/api/data` : un superviseur ne reçoit que les ZDA qui lui sont affectées.
  Le champ `geographie` n'est pas ajouté à `/api/data`, pour ne pas alourdir le sondage temps réel.
  La réponse (JSON déjà sérialisé, avec un ETag) est gardée en mémoire 10 min (`CARTO_TTL`) par **jeu de ZDA visibles** : une affectation modifiée change la clé, donc un superviseur ne voit jamais la carte d'un autre.
  Une géométrie modifiée **à la main** dans MongoDB apparaît au plus tard après 10 min (ou au redémarrage). Le cache est propre à chaque processus gunicorn.
- **Chiffres** : calculés dans le navigateur depuis `/api/data` (donc en temps réel, sans repositionner la carte). Approuvés = somme de `nbre_Entretien` pour la ZDA ; avancement = approuvés / prévu (`expl`), plafonné à 100 %,
  comme le tableau de bord.
- **Leaflet 1.9.4** est hébergé dans `static/assets/leaflet/` (la CSP n'autorise que `'self'` pour les scripts). Le fond OpenStreetMap est la seule ressource externe : `img-src` autorise
  `https://tile.openstreetmap.org`. Le bouton « Sans fond » de la carte permet de s'en passer.
- **Empilement** : la carte est isolée (`isolation:isolate` sur `#cmap`) car Leaflet utilise des z-index jusqu'à 1000 ; sans cela ses boutons passeraient au-dessus de l'en-tête et du menu utilisateur.

## Affectation de plusieurs ZDA à la fois

Dans la vue *Affectations*, « + Ajouter » propose, une fois le secteur choisi, la **liste de toutes ses ZDA avec des cases à cocher** (et « Tout sélectionner ») : une seule saisie crée une affectation par ZDA cochée,
pour le même superviseur et la même date. Les ZDA déjà affectées sont signalées (« déjà affectée : … ») mais restent sélectionnables. La modification d'une ligne existante reste un formulaire simple (une seule ZDA).
Côté serveur : `POST /api/affectation/multi` (`{Jour, Delegation, Secteur, Supervisor, zda:[…]}`, 200 ZDA maximum, administrateur uniquement), mêmes règles qu'une affectation simple, la ZDA devant en plus exister
dans le référentiel et n'être pas répétée ; **tout ou rien** (rien n'est écrit si une seule ZDA est invalide). Le compteur de révision est incrémenté une seule fois.

## Cache de `/api/data`

La réponse JSON est gardée en mémoire par révision des données et par périmètre (administrateur ou superviseur), pour que les rechargements simultanés qui suivent une écriture ne relisent pas MongoDB à chaque fois. Toute écriture de l'application change la révision. Une modification **faite à la main** dans MongoDB (référentiel) apparaît au plus tard après 60 s ; `scripts/migrate_to_mongo.py` change la révision lui-même. Le cache est propre à chaque processus gunicorn.

## Notation mensuelle (menu « Note »)

Une note par personne et par mois, sur 20, enregistrée dans la collection `notes` (index unique `mois` + `rôle` + `clé`). Le total et la catégorie sont **toujours recalculés par le serveur** (`rga/notes.py`) : les valeurs envoyées par le navigateur sont ignorées.

| Rôle noté | Calcul de la note /20 |
|---|---|
| Superviseur, enquêteur | présence /3 + rentabilité /8 + qualité du travail /5 + 1 point par samedi travaillé (4 points maximum) |
| Chauffeur | jours travaillés dans le mois ÷ 24 × **120**, plafonné à 120 (note sur 120). Les jours travaillés ne peuvent pas dépasser le nombre de jours du mois noté (28 à 31, années bissextiles comprises) |

| Catégorie | 0 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|---|
| Note | 0 à 4 | 5 à 10 | 11 à 13 | 14 à 17 | 18 à 20 |

Les catégories ne concernent que les superviseurs et les enquêteurs : **les chauffeurs n'ont pas de catégorie** (ni dans l'application, ni dans le PDF, ni dans la base).

Une note décimale reste dans la catégorie de sa partie entière (17,5 → catégorie 3 ; 4,5 → catégorie 0) : on n'arrondit jamais vers le haut.

- **Droits** : l'administrateur note les superviseurs, les chauffeurs et les enquêteurs (il n'est pas noté lui-même). Un superviseur note **ses** chauffeurs et **ses** enquêteurs (ceux dont `code_s` est le sien), jamais les autres superviseurs ni les chauffeurs et enquêteurs des autres. Un mois qui n'a pas commencé ne peut pas être noté.
- **Chauffeurs** : collection `drivers` (`code` C01, C02…, `nom`, `code_s` = superviseur). Un chauffeur est rattaché à un superviseur ; un superviseur peut en avoir 0, 1 ou plusieurs. Ils n'ont pas de compte de connexion. **Seul l'administrateur** les ajoute (en choisissant le superviseur), les change de superviseur ou les supprime, dans « Gérer les chauffeurs » du menu « Note » ; supprimer un chauffeur supprime ses notes. Un chauffeur créé avant ce rattachement (sans `code_s`) n'est visible que de l'administrateur, qui doit lui choisir un superviseur.
- **Auteurs** : chaque note enregistre `createdBy` / `createdAt` (premier enregistrement, jamais modifié) et `updatedBy` / `updatedAt` (dernier enregistrement). `createdBy` et `updatedBy` valent `{ code, nom, role }` de la personne connectée (`code` = `admin` pour l'administrateur) ; les dates sont en secondes depuis l'epoch.
- **Historique** : collection `notes_history`, en ajout seul (aucune route ne la modifie ni ne la supprime). Une entrée par création, modification ou suppression, avec les valeurs `before` / `after`, l'auteur `changedBy` et la date `changedAt`. Supprimer un chauffeur supprime ses notes mais **conserve** leur historique (entrée « supprimée », motif « Chauffeur supprimé »). Enregistrer une note sans rien changer n'ajoute aucune entrée. Consultation : « Historique de cette note » dans la fenêtre de saisie et « Historique du mois » sous la liste (`GET /api/notes/history?mois=AAAA-MM&role=…&cle=…`) ; un superviseur ne voit que les personnes qu'il a le droit de noter.
- **Liste** : trois rubriques repliables (Superviseurs 👔, Chauffeurs 🚗, Enquêteurs 📋, en jaune foncé), triées par rôle puis par **code superviseur** (S01, S02…) ; chauffeurs et enquêteurs sont regroupés sous le superviseur dont ils dépendent. Pendant une recherche, les rubriques restent dépliées.
- **PDF** : bouton « Télécharger en PDF » (`GET /api/notes/pdf?mois=AAAA-MM`) : résumé par catégorie, puis un tableau par rôle, limité aux personnes que l'utilisateur a le droit de voir (les chauffeurs y figurent avec leur superviseur, sans colonne « Catégorie »).
- **API** : `GET/PUT/DELETE /api/notes`, `GET /api/notes/history`, `POST /api/drivers`, `PUT /api/drivers/<code>` (changer de superviseur), `DELETE /api/drivers/<code>`, `GET /api/manual/<admin|superviseur>`.
- **Mobile et tablette (portrait)** : la navigation devient une barre d'onglets fixée en bas de l'écran ; en paysage et sur ordinateur, elle reste dans l'en-tête.

## Manuels d'utilisation (PDF)

Menu utilisateur (avatar) › sous « Mon profil » : **Manuel de l'administrateur (PDF)** (réservé à l'administrateur) et **Manuel du superviseur (PDF)**. L'administrateur peut télécharger les deux (il transmet celui du superviseur) ; un superviseur ne peut télécharger que le sien (`GET /api/manual/superviseur` ; l'autre répond 403).

Le contenu est écrit dans `rga/manual.py` (fonction `contenu`) : le modifier suffit à mettre les manuels à jour, ils sont générés à chaque téléchargement. La durée d'inactivité de la session y est lue dans la configuration (`SESSION_IDLE_SECONDS`). Les polices PDF standard ne rendent que les caractères Latin : pas d'émojis ni de flèches dans les manuels (un test le vérifie).

## Compte observateur (lecture seule)

Un **observateur** consulte le **tableau de bord** (sans la carte « Statut des connexions ») et la **cartographie** de l'ensemble du gouvernorat, et ne peut rien modifier.

- **Création** : l'administrateur, menu « Comptes » › rubrique « Observateurs » › nom › « + Ajouter ». L'application crée l'identifiant (`O01`, `O02`…, jamais le code d'un superviseur) et affiche **une seule fois** un mot de passe temporaire, à remplacer à la première connexion. L'administrateur peut ensuite réinitialiser le mot de passe, désactiver le compte ou supprimer l'observateur (`GET/POST /api/observers`, `DELETE /api/observers/<code>`, `POST /api/users/<code>/password`, `DELETE /api/users/<code>`).
- **Données** : collection `observers` (`code`, `nom`) ; le mot de passe est dans `users`, comme pour les superviseurs. Les observateurs n'apparaissent pas dans « Statut des connexions ».
- **Sécurité** : le refus est appliqué **côté serveur**, pour toutes les routes, par une liste fermée dans `rga/auth.py` (`OBSERVER_OK`) : un observateur ne peut appeler que `GET /api/data`, `GET /api/carto`, `GET /api/changes`, `POST /api/ping`, `POST /api/profile/password` et `GET /api/manual/observateur`. Tout le reste (suivi, affectations, notes, chauffeurs, comptes, export, présence) répond **403**, même si une nouvelle route était ajoutée plus tard sans y penser. Les menus masqués dans l'interface (`data-roles`) ne sont qu'un confort.
- **Manuel** : « Manuel de l'observateur (PDF) » dans le menu utilisateur (l'administrateur télécharge aussi celui-ci pour le transmettre).
