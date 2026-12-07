"""Manuels d'utilisation en PDF : un pour l'administrateur, un pour le superviseur (ReportLab, polices PDF standard).

Le contenu est écrit ici, en clair, dans `contenu(role, ...)` : une liste de blocs ("h1", "h2", "p", "ul", "etapes", "table", "astuce", "attention").
Dans les textes, **gras** met en gras. Seuls les caractères Latin (accents français compris) sont rendus : pas d'émojis ni de flèches.
"""
import io
import os
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import notes as N
from .config import BASE
from .pdf import CAT_COLORS, GREEN, GRID, SOFT, _t

ROLES = ("admin", "superviseur", "observateur")
TITRES = {"admin": "Manuel de l'administrateur", "superviseur": "Manuel du superviseur", "observateur": "Manuel de l'observateur"}
FICHIERS = {"admin": "manuel_administrateur.pdf", "superviseur": "manuel_superviseur.pdf", "observateur": "manuel_observateur.pdf"}
GOLD = colors.HexColor("#7A5700")


def _m(txt):
    """Échappe le texte puis applique le gras **…**."""
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", _t(txt))


def _minutes(sec):
    m = sec / 60
    return f"{int(m)} minute{'s' if m >= 2 else ''}" if m == int(m) else f"{m:.1f} minutes".replace(".", ",")


# ---------------------------------------------------------------------------------------------------------------- contenu
def _lecture(role):
    """Chapitres « Tableau de bord » (4) et « Cartographie » (5), communs aux trois manuels."""
    adm, obs = role == "admin", role == "observateur"
    B = []
    add = B.append
    # 4 ------------------------------------------------------------------------------------------------- Tableau de bord
    add(("h1", "4. Tableau de bord"))
    add(("p", "C'est la page d'accueil. En haut, les **filtres** : **Du** et **Au** (période), **Délégation**, et le bouton **Réinitialiser** pour tout remettre à zéro. "
              "Tous les chiffres et graphiques se recalculent selon ces filtres."
              + (" Vous consultez les données de l'ensemble du gouvernorat." if role != "superviseur" else " Vous ne voyez que les ZDA qui vous sont affectées.")))
    add(("table", ["Indicateur", "Signification"], [
        ["Taux d'avancement", "Entretiens réalisés par rapport aux entretiens prévus."],
        ["Entretiens réalisés / prévus", "Entretiens approuvés saisis dans le suivi, et objectif de la zone."],
        ["Reste à réaliser", "Entretiens prévus moins entretiens réalisés."],
        ["ZDA touchées / affectées", "Nombre de ZDA où au moins un entretien est saisi, sur le nombre de ZDA affectées."],
        ["Enquêteurs actifs", "Enquêteurs ayant au moins un entretien dans la période."],
        ["Moyenne / jour", "Entretiens par jour de travail."],
        ["Jours restants (estim.)", "Estimation du temps nécessaire au rythme actuel."],
        ["Dernière saisie", "Date de la dernière saisie du suivi."],
    ], [58, 112]))
    if adm:
        add(("ul", ["**Statut des connexions** : indique quels superviseurs sont en ligne, leur dernier accès et leur dernière connexion (heure de Tunis).",
                    "**Enquêteurs par superviseur** : nombre d'enquêteurs rattachés à chaque superviseur."]))
    elif obs:
        add(("ul", ["**Enquêteurs par superviseur** : nombre d'enquêteurs rattachés à chaque superviseur. (Le statut des connexions des superviseurs n'est pas affiché pour un observateur.)"]))
    add(("ul", ["**Graphiques** : entretiens par jour et cumul, prévu et réalisé par délégation, entretiens par enquêteur, statut des ZDA.",
                "**Avancement par délégation** : tableau récapitulatif.",
                "**Détail par ZDA** : tableau avec une zone de **Recherche** (n° de ZDA, secteur) et un filtre de **Statut** : "
                "Terminée (objectif atteint), En cours, Non démarrée."]))

    # 5 -------------------------------------------------------------------------------------------------------- Cartographie
    add(("h1", "5. Cartographie"))
    add(("p", "La carte affiche les ZDA et leur **avancement** : plus la couleur est avancée, plus la part d'entretiens approuvés est grande ; une ZDA terminée "
              "(100 %) a un contour épaissi. Les étiquettes (numéro de ZDA, entretiens, pourcentage) apparaissent quand on **zoome**."))
    add(("ul", ["Filtrez avec **Délégation** et **Recherche** (n° de ZDA, secteur).",
                "Touchez ou cliquez une ZDA pour ouvrir sa fiche ; sur ordinateur, le survol la met en évidence.",
                "Sous la carte, la liste **Avancement par ZDA** donne les entretiens approuvés sur le prévu."]))
    return B


def _observateur(idle_seconds, max_seconds):
    B = []
    add = B.append
    add(("h1", "1. Présentation"))
    add(("p", "L'application **RGA Nabeul** permet au CRDA de Nabeul de suivre l'avancement des entretiens du Recensement Général de l'Agriculture 2026/2027 "
              "dans le gouvernorat de Nabeul. Elle s'utilise dans un navigateur, sur ordinateur, tablette ou téléphone : il n'y a rien à installer."))
    add(("p", "Votre compte est un compte **observateur** : il sert à **consulter**, rien de plus."))
    add(("table", ["Vous pouvez", "Vous ne pouvez pas"], [
        ["Consulter le **tableau de bord** de l'ensemble du gouvernorat", "Saisir ou modifier le suivi, les affectations ou les notes"],
        ["Consulter la **cartographie** des ZDA", "Voir le statut des connexions des superviseurs"],
        ["Changer votre mot de passe", "Créer des comptes ni exporter les données"],
    ], [85, 85]))
    add(("h1", "2. Se connecter et se déconnecter"))
    add(("etapes", ["Ouvrez l'adresse de l'application dans votre navigateur.",
                    "Saisissez votre **identifiant** (par exemple O01, communiqué par l'administrateur) et votre **mot de passe**, puis touchez **Se connecter**.",
                    "À votre **première connexion**, l'application vous demande de remplacer le mot de passe temporaire par un mot de passe personnel (8 caractères minimum).",
                    "Pour vous déconnecter : touchez votre avatar (en haut à droite), puis **Déconnexion**."]))
    add(("astuce", "**Mot de passe oublié ?** Demandez à l'administrateur de le réinitialiser : il vous en donnera un nouveau, temporaire, à remplacer dès la connexion suivante."))
    add(("ul", [f"**Sécurité** : sans activité de votre part, la session se ferme après **{_minutes(idle_seconds)}**. Un avertissement apparaît 30 secondes avant, "
                f"avec le bouton **Rester connecté**. Au bout de {int(max_seconds // 3600)} heures au maximum, une nouvelle connexion est de toute façon demandée.",
                "Après plusieurs mots de passe erronés, la connexion est **bloquée temporairement** : patientez avant de réessayer."]))
    add(("h1", "3. Découvrir l'écran"))
    add(("p", "**Barre de navigation.** Sur ordinateur, elle se trouve en haut de l'écran. Sur **téléphone et tablette tenus à la verticale**, elle devient une "
              "barre d'onglets en bas de l'écran. Vous disposez de deux menus :"))
    add(("table", ["Menu", "À quoi il sert"], [["Tableau de bord", "Avancement global des entretiens (chiffres et graphiques)."],
                                              ["Cartographie", "Carte des ZDA, colorées selon leur avancement."]], [42, 128]))
    add(("p", "**En haut à droite** : l'**interrupteur de thème** (clair ou sombre) et votre **avatar**, qui ouvre le menu utilisateur."))
    add(("table", ["Menu utilisateur", "Rôle"], [["Mon profil", "Vos informations et le changement de mot de passe."],
                                                 ["Manuel de l'observateur (PDF)", "Télécharge ce manuel."],
                                                 ["Déconnexion", "Ferme votre session."]], [52, 118]))
    B += _lecture("observateur")
    add(("h1", "6. Mon profil"))
    add(("p", "Ouvrez le menu utilisateur puis **Mon profil** : vous y trouvez votre identifiant et votre nom, et le formulaire **Changer mon mot de passe**."))
    add(("etapes", ["Saisissez votre **mot de passe actuel**.", "Saisissez le **nouveau mot de passe** (8 caractères minimum), puis confirmez-le.",
                    "Touchez le bouton de validation : le message « Mot de passe modifié » confirme le changement."]))
    add(("h1", "7. Questions fréquentes"))
    add(("table", ["Situation", "Que faire"], [
        ["Je suis déconnecté sans prévenir", f"La session se ferme après {_minutes(idle_seconds)} d'inactivité. Reconnectez-vous."],
        ["J'ai oublié mon mot de passe", "Demandez à l'administrateur de le réinitialiser, puis remplacez le mot de passe temporaire."],
        ["Je ne trouve pas le menu Suivi, Note ou Comptes", "Votre compte est en lecture seule : seuls le tableau de bord et la cartographie sont proposés."],
        ["Un chiffre me semble anormal", "Signalez-le à l'administrateur : il peut vérifier le suivi saisi."],
    ], [62, 108]))
    return B


def contenu(role, idle_seconds=300, max_seconds=8 * 3600):
    if role == "observateur":
        return _observateur(idle_seconds, max_seconds)
    adm = role == "admin"
    B = []   # blocs
    add = B.append

    # 1 ---------------------------------------------------------------------------------------------------- Présentation
    add(("h1", "1. Présentation"))
    add(("p", "L'application **RGA Nabeul** permet au CRDA de Nabeul de suivre l'avancement des entretiens du Recensement Général de "
              "l'Agriculture 2026/2027 dans le gouvernorat de Nabeul, et de **noter chaque mois** les membres de l'équipe. "
              "Elle s'utilise dans un navigateur, sur ordinateur, tablette ou téléphone : il n'y a rien à installer."))
    if adm:
        add(("p", "Ce manuel s'adresse à l'**administrateur**, qui a un accès complet. Il décrit chaque menu et la marche à suivre pour les tâches courantes."))
        add(("table", ["Rôle", "Ce qu'il peut faire"], [
            ["Administrateur", "Tout voir, tout gérer : tableau de bord global, carte, suivi, affectations des ZDA, comptes des superviseurs, "
                               "chauffeurs, notes de toute l'équipe, export Excel."],
            ["Superviseur", "Voir et saisir le suivi de ses ZDA, noter **ses** chauffeurs et **ses** enquêteurs. Il se connecte avec un compte créé par l'administrateur."],
            ["Observateur", "Compte en **lecture seule**, créé par l'administrateur : il voit le tableau de bord (sans le statut des connexions) et la cartographie, et ne peut rien modifier."],
            ["Enquêteur, chauffeur", "N'ont pas de compte de connexion : ils apparaissent dans les listes et sont notés chaque mois par leur superviseur ou par l'administrateur."],
        ], [38, 132]))
    else:
        add(("p", "Ce manuel s'adresse au **superviseur**. Vous suivez les entretiens de vos ZDA, vous saisissez le suivi journalier, "
                  "et vous **notez chaque mois vos chauffeurs et vos enquêteurs**."))
        add(("table", ["Vous pouvez", "Vous ne pouvez pas"], [
            ["Consulter le tableau de bord et la carte de votre périmètre", "Voir les données des autres superviseurs"],
            ["Saisir, modifier et supprimer le suivi journalier de vos ZDA", "Créer des comptes ou affecter des ZDA (réservé à l'administrateur)"],
            ["Noter vos chauffeurs et vos enquêteurs, consulter l'historique des notes", "Noter un autre superviseur, ou les chauffeurs et enquêteurs d'un collègue"],
            ["Changer votre mot de passe", "Ajouter ou supprimer un chauffeur (réservé à l'administrateur)"],
        ], [85, 85]))

    # 2 ---------------------------------------------------------------------------------------------------------- Connexion
    add(("h1", "2. Se connecter et se déconnecter"))
    if adm:
        add(("etapes", ["Ouvrez l'adresse de l'application dans votre navigateur.",
                        "Saisissez l'**identifiant** de l'administrateur (« admin ») et son **mot de passe**, puis touchez **Se connecter**.",
                        "Pour vous déconnecter : touchez votre avatar (en haut à droite), puis **Déconnexion**."]))
        add(("p", "Le mot de passe de l'administrateur n'est pas modifiable dans l'application : il est défini dans la variable d'environnement "
                  "**APP_PASSWORD** chez l'hébergeur. Changez-le là-bas si besoin, puis redémarrez le service."))
    else:
        add(("etapes", ["Ouvrez l'adresse de l'application dans votre navigateur.",
                        "Saisissez votre **identifiant** (votre code superviseur, par exemple S01) et votre **mot de passe**, puis touchez **Se connecter**.",
                        "À votre **première connexion**, l'application vous demande de remplacer le mot de passe temporaire fourni par l'administrateur "
                        "(8 caractères minimum).",
                        "Pour vous déconnecter : touchez votre avatar (en haut à droite), puis **Déconnexion**."]))
        add(("astuce", "**Mot de passe oublié ?** Demandez à l'administrateur de le réinitialiser : il vous en donnera un nouveau, temporaire, à remplacer dès la connexion suivante."))
    add(("ul", [f"**Sécurité** : sans activité de votre part, la session se ferme après **{_minutes(idle_seconds)}**. Un avertissement apparaît 30 secondes avant, "
                "avec le bouton **Rester connecté**. Au bout de "
                f"{int(max_seconds // 3600)} heures au maximum, une nouvelle connexion est de toute façon demandée.",
                "Après plusieurs mots de passe erronés, la connexion est **bloquée temporairement** : patientez avant de réessayer."]))

    # 3 -------------------------------------------------------------------------------------------------------------- Écran
    add(("h1", "3. Découvrir l'écran"))
    add(("p", "**Barre de navigation.** Sur ordinateur, elle se trouve en haut de l'écran. Sur **téléphone et tablette tenus à la verticale**, elle devient une "
              "barre d'onglets en bas de l'écran, à portée du pouce. L'onglet actif est surligné."))
    onglets = [["Tableau de bord", "Avancement global des entretiens (chiffres et graphiques)."],
               ["Cartographie", "Carte des ZDA, colorées selon leur avancement."],
               ["Suivi journalier", "Entretiens approuvés saisis jour par jour."]]
    if adm:
        onglets += [["Affectations", "Quelle ZDA est confiée à quel superviseur, quel jour (administrateur)."],
                    ["Comptes", "Comptes de connexion des superviseurs et des observateurs (administrateur)."]]
    onglets += [["Note", "Notation mensuelle de l'équipe, historique et PDF."]]
    add(("table", ["Menu", "À quoi il sert"], onglets, [42, 128]))
    add(("p", "**En haut à droite**, deux commandes :"))
    entrees = ["l'**interrupteur de thème** : bascule entre le thème clair et le thème sombre ;",
               "votre **avatar** : ouvre le menu utilisateur."]
    add(("ul", entrees))
    menu = [["Mon profil", "Vos informations" + (" et le changement de mot de passe." if not adm else ".")],
            ["Manuel d'utilisation (PDF)", "Télécharge ce manuel." + (" L'administrateur peut aussi télécharger les manuels du superviseur et de l'observateur pour les leur transmettre." if adm else "")]]
    if adm:
        menu.append(["Télécharger Excel", "Exporte les données de suivi dans un fichier Excel."])
    menu.append(["Déconnexion", "Ferme votre session."])
    add(("table", ["Menu utilisateur", "Rôle"], menu, [52, 118]))

    B += _lecture(role)

    # 6 ----------------------------------------------------------------------------------------------------- Suivi journalier
    add(("h1", "6. Suivi journalier"))
    add(("p", "Le tableau liste les saisies : **Date**, **Délégation**, **ZDA**, **Enquêteur**, **Entretiens** (entretiens approuvés ce jour-là). "
              "Utilisez la zone **Recherche** pour filtrer."))
    add(("etapes", ["Touchez **+ Ajouter**. La fenêtre « Ajouter — saisie multiple » s'ouvre.",
                    "Choisissez la **Date**, la **Délégation**, puis la **ZDA** (seules les ZDA affectées sont proposées).",
                    "Pour chaque enquêteur, indiquez le nombre d'**entretiens approuvés**. Vous pouvez saisir plusieurs enquêteurs d'un coup.",
                    "Touchez **Enregistrer**. Le tableau de bord et la carte se mettent à jour."]))
    add(("ul", ["**Modifier** une ligne : touchez le crayon (modifier), corrigez, enregistrez.",
                "**Supprimer** une ligne : touchez la corbeille puis confirmez. La suppression est définitive."]))

    # 7 -------------------------------------------------------------------------------------------------------- Affectations (admin)
    if adm:
        add(("h1", "7. Affectations (administrateur)"))
        add(("p", "Ce menu indique **quelle ZDA est confiée à quel superviseur, à quelle date**. Colonnes : **Jour**, **Délégation**, **Secteur**, **ZDA**, **Superviseur**. "
                  "Un superviseur ne voit dans l'application que les ZDA qui lui sont affectées : une ZDA non affectée ne peut donc pas recevoir de suivi."))
        add(("etapes", ["Touchez **+ Ajouter** (« Ajouter — plusieurs ZDA »).",
                        "Choisissez la **date**, la **délégation**, le **secteur** et le **superviseur**.",
                        "Cochez les ZDA du secteur, ou **Tout sélectionner**. Une ZDA déjà affectée à quelqu'un est signalée.",
                        "Enregistrez. Modifiez ou supprimez une ligne avec le crayon ou la corbeille."]))

        add(("h1", "8. Comptes (administrateur)"))
        add(("p", "Ce menu gère les **comptes de connexion des superviseurs**. L'identifiant d'un superviseur est son code (S01, S02…)."))
        add(("ul", ["**Mot de passe** : donne un mot de passe **temporaire** à un superviseur. Laissez la case vide pour en faire générer un automatiquement "
                    "(8 caractères minimum si vous le choisissez). Le mot de passe s'affiche **une seule fois**, avec un bouton **Copier** : transmettez-le au superviseur, "
                    "qui devra le remplacer à sa première connexion.",
                    "**Désactiver** un compte : le superviseur ne peut plus se connecter (une confirmation est demandée)."]))
        add(("attention", "Le mot de passe temporaire n'est plus consultable après fermeture de la fenêtre. S'il est perdu, réinitialisez-le simplement."))
        add(("h2", "Comptes observateurs (lecture seule)"))
        add(("p", "Un **observateur** consulte le **tableau de bord** (sans le statut des connexions) et la **cartographie** de l'ensemble du gouvernorat. "
                  "Il ne peut rien saisir ni modifier : ni suivi, ni affectations, ni notes, ni comptes, ni export."))
        add(("etapes", ["Dans le menu **Comptes**, rubrique **Observateurs**, tapez le **nom** de la personne puis touchez **+ Ajouter**.",
                        "L'application crée l'identifiant (O01, O02…) et affiche un **mot de passe temporaire**, **une seule fois** : copiez-le et transmettez-le avec l'identifiant.",
                        "L'observateur le remplace à sa première connexion. Pour un mot de passe perdu, touchez **Réinitialiser**.",
                        "**Désactiver** bloque la connexion (le compte reste dans la liste) ; **Supprimer** retire l'observateur définitivement."]))

    # Note ------------------------------------------------------------------------------------------------------------- Note
    n = 9 if adm else 7
    add(("h1", f"{n}. Note : la notation mensuelle"))
    add(("p", "Chaque mois, les membres de l'équipe reçoivent **une note** (une par personne et par mois). "
              + ("L'**administrateur** note les superviseurs, les chauffeurs et les enquêteurs ; chaque **superviseur** note ses chauffeurs et ses enquêteurs."
                 if adm else "Vous notez **vos chauffeurs** et **vos enquêteurs**. Vous ne notez pas les autres superviseurs, ni les équipes de vos collègues.")))
    add(("h2", "Les barèmes"))
    add(("table", ["Qui", "Calcul de la note"], [
        ["Superviseur, enquêteur", "Présence /3  +  Rentabilité /8  +  Qualité du travail /5  +  1 point par samedi travaillé (4 points au maximum)  =  note sur 20."],
        ["Chauffeur", "(jours travaillés dans le mois / 24) × 120, plafonnée à 120  =  note sur 120. Les jours travaillés ne peuvent pas dépasser le nombre de jours du mois noté."],
    ], [42, 128]))
    add(("p", "Pour les superviseurs et les enquêteurs, les points de présence, de rentabilité et de qualité peuvent être décimaux (par exemple 6,5). "
              "Les samedis se saisissent en nombre entier (0 à 5) : seuls 4 points sont attribués."))
    add(("h2", "Les catégories"))
    add(("p", "La note d'un superviseur ou d'un enquêteur est classée dans une catégorie. Une note décimale reste dans la catégorie de sa partie entière : "
              "17,5 est en catégorie 3, et 4,5 en catégorie 0."))
    add(("cats", None))
    add(("attention", "**Les chauffeurs n'ont pas de catégorie** : ils sont notés sur 120 uniquement."))
    add(("h2", "Noter une personne"))
    add(("etapes", ["Ouvrez le menu **Note**. Choisissez le **mois** avec les flèches ‹ et › ou le sélecteur de mois. Le mois en cours est le plus récent possible : "
                    "un mois qui n'a pas commencé ne peut pas être noté.",
                    "Retrouvez la personne dans la liste (rubriques **Superviseurs**, **Chauffeurs**, **Enquêteurs**), ou tapez son nom dans **Rechercher**. "
                    "Les boutons de rôle (Tous, Superviseurs…) filtrent la liste.",
                    "Touchez **Noter** (ou **Modifier** si elle a déjà une note).",
                    "Renseignez les champs : la **note et la catégorie** s'affichent en direct au fur et à mesure.",
                    "Touchez **Enregistrer**. Pour retirer une note, ouvrez-la puis **Supprimer la note** (confirmation demandée)."]))
    add(("h2", "Lire la liste"))
    add(("ul", ["Chaque rubrique (**Superviseurs**, **Chauffeurs**, **Enquêteurs**) se **déroule et s'enroule** en touchant son titre.",
                "Les personnes sont triées par **code superviseur** (S01, S02…) ; chaque superviseur forme un sous-groupe." if adm else
                "Vos chauffeurs et vos enquêteurs sont classés sous votre code superviseur.",
                "Le **résumé du mois** compte les personnes déjà notées et le nombre de personnes par catégorie (hors chauffeurs).",
                "Les personnes pas encore notées sont indiquées **Non noté**."]))
    add(("h2", "Historique des notes"))
    add(("p", "Rien n'est perdu : chaque création, modification ou suppression de note est conservée dans l'**historique**, avec l'auteur, la date et les valeurs avant / après."))
    add(("ul", ["Dans la fenêtre de saisie : « Créée par… » / « Modifiée par… », et le volet **Historique de cette note**.",
                "Sous la liste : **Historique du mois**, qui regroupe toutes les modifications du mois" + (" pour toute l'équipe." if adm else " pour vos chauffeurs et vos enquêteurs."),
                "Enregistrer une note **sans rien changer** n'ajoute aucune entrée."]))
    add(("h2", "Télécharger le PDF"))
    add(("p", "Touchez **Télécharger en PDF** (en haut du menu Note) : vous obtenez le récapitulatif du mois affiché, avec un tableau par rôle "
              "(superviseurs, chauffeurs, enquêteurs), les notes détaillées et la répartition par catégorie."
              + ("" if adm else " Le document ne contient que les personnes que vous avez le droit de noter.")))
    if adm:
        add(("h2", "Gérer les chauffeurs"))
        add(("p", "Les chauffeurs n'ont pas de compte : c'est l'administrateur qui les crée, dans la rubrique **Gérer les chauffeurs** (en bas du menu Note). "
                  "**Chaque chauffeur est rattaché à un superviseur** ; un superviseur peut avoir aucun, un ou plusieurs chauffeurs."))
        add(("etapes", ["Dépliez **Gérer les chauffeurs**.",
                        "Choisissez le **superviseur**, tapez le **nom du chauffeur**, puis **+ Ajouter**.",
                        "Pour changer un chauffeur de superviseur, utilisez la liste déroulante sur sa ligne : ses notes le suivent.",
                        "Pour le supprimer, touchez la corbeille : **ses notes sont supprimées**, mais leur historique est conservé."]))
        add(("astuce", "Un chauffeur affiché « Sans superviseur » (créé avant le rattachement) n'est visible que de vous : choisissez-lui un superviseur pour que celui-ci puisse le noter."))

    # Profil ------------------------------------------------------------------------------------------------------------ Profil
    n += 1
    add(("h1", f"{n}. Mon profil"))
    if adm:
        add(("p", "Ouvrez le menu utilisateur puis **Mon profil** : vous y trouvez les informations du compte administrateur. "
                  "Le mot de passe se modifie chez l'hébergeur (variable APP_PASSWORD)."))
        n += 1
        add(("h1", f"{n}. Exporter les données"))
        add(("p", "Menu utilisateur › **Télécharger Excel** : exporte les données de suivi dans un fichier Excel pour les analyser ou les archiver."))
    else:
        add(("p", "Ouvrez le menu utilisateur puis **Mon profil** : vous y trouvez votre identifiant, votre nom, la liste de **vos enquêteurs**, "
                  "et le formulaire **Changer mon mot de passe**."))
        add(("etapes", ["Saisissez votre **mot de passe actuel**.", "Saisissez le **nouveau mot de passe** (8 caractères minimum), puis confirmez-le.",
                        "Touchez le bouton de validation : le message « Mot de passe modifié » confirme le changement."]))
    n += 1

    # Dépannage ---------------------------------------------------------------------------------------------------------- FAQ
    add(("h1", f"{n}. Questions fréquentes"))
    faq = [["Je suis déconnecté sans prévenir", f"La session se ferme après {_minutes(idle_seconds)} d'inactivité. Reconnectez-vous ; ce que vous aviez enregistré est conservé."],
           ["« Impossible de noter un mois qui n'a pas encore commencé »", "Choisissez le mois en cours ou un mois passé."],
           ["« Jours travaillés : doit être compris entre 0 et … »", "Le nombre de jours d'un chauffeur ne peut pas dépasser le nombre de jours du mois noté (28 à 31)."],
           ["Je ne vois pas un enquêteur ou un chauffeur dans « Note »",
            "Vous ne voyez que vos propres chauffeurs et enquêteurs. Si l'un d'eux manque, signalez-le à l'administrateur." if not adm else
            "Vérifiez qu'il est rattaché au bon superviseur (Affectations pour les enquêteurs, « Gérer les chauffeurs » pour les chauffeurs)."],
           ["Une note a été modifiée par erreur", "Corrigez-la : l'ancienne valeur reste visible dans l'historique de la note."]]
    if not adm:
        faq.insert(1, ["J'ai oublié mon mot de passe", "Demandez à l'administrateur de le réinitialiser, puis remplacez le mot de passe temporaire."])
    add(("table", ["Situation", "Que faire"], faq, [62, 108]))
    return B


# ----------------------------------------------------------------------------------------------------------------- mise en page
def build(role, maintenant, idle_seconds=300, max_seconds=8 * 3600):
    """Octets du PDF du manuel `role` ('admin' ou 'superviseur'), A4 portrait."""
    if role not in ROLES:
        raise ValueError(role)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
                            title=f"{TITRES[role]} - RGA Nabeul", author="RGA Nabeul - CRDA Nabeul")
    ss = getSampleStyleSheet()
    grey = colors.HexColor("#5A675C")
    st = {
        "titre": ParagraphStyle("titre", parent=ss["Title"], fontSize=24, leading=28, textColor=GREEN, alignment=0, spaceAfter=4),
        "sous": ParagraphStyle("sous", parent=ss["Normal"], fontSize=11, leading=15, textColor=grey),
        "h1": ParagraphStyle("h1", parent=ss["Heading1"], fontSize=15, leading=19, textColor=GREEN, spaceBefore=16, spaceAfter=6, keepWithNext=1),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontSize=11.5, leading=15, textColor=GOLD, spaceBefore=10, spaceAfter=4, keepWithNext=1),
        "p": ParagraphStyle("p", parent=ss["Normal"], fontSize=10, leading=14, spaceAfter=5),
        "pk": ParagraphStyle("pk", parent=ss["Normal"], fontSize=10, leading=14, spaceAfter=5, keepWithNext=1),
        "li": ParagraphStyle("li", parent=ss["Normal"], fontSize=10, leading=14, leftIndent=14, bulletIndent=2, spaceAfter=2),
        "cell": ParagraphStyle("cell", parent=ss["Normal"], fontSize=9, leading=12),
        "head": ParagraphStyle("head", parent=ss["Normal"], fontSize=9, leading=12, textColor=colors.white, fontName="Helvetica-Bold"),
        "toc": ParagraphStyle("toc", parent=ss["Normal"], fontSize=10.5, leading=17, leftIndent=6),
    }
    W = A4[0] - 40 * mm
    blocs = contenu(role, idle_seconds, max_seconds)
    story = []

    # couverture
    logo = os.path.join(BASE, "static", "assets", "logo.png")
    tete = [Paragraph("RGA 2026/2027 – CRDA Nabeul", st["sous"]), Paragraph(_t(TITRES[role]), st["titre"]),
            Paragraph(f"Application de suivi des entretiens et de notation mensuelle de l'équipe<br/>Édition du {maintenant:%d/%m/%Y}", st["sous"])]
    try:
        t = Table([[Image(logo, width=22 * mm, height=24 * mm), tete]], colWidths=[30 * mm, None])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story.append(t)
    except Exception:   # logo absent ou illisible : le manuel reste valable sans lui
        story += tete
    story += [Spacer(1, 10), Table([[""]], colWidths=[W], rowHeights=[2], style=[("BACKGROUND", (0, 0), (-1, -1), GREEN)]), Spacer(1, 10)]

    # sommaire (sans numéros de page : le manuel est court et chaque titre est numéroté)
    story.append(Paragraph("<b>Sommaire</b>", st["h2"]))
    for b in blocs:
        if b[0] == "h1":
            story.append(Paragraph(_t(b[1]), st["toc"]))
    story += [Spacer(1, 8)]

    def table(head, rows, widths):
        data = [[Paragraph(_t(c), st["head"]) for c in head]] + [[Paragraph(_m(c), st["cell"]) for c in r] for r in rows]
        k = sum(widths)
        t = Table(data, colWidths=[W * w / k for w in widths], repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), GREEN), ("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                 ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
        style += [("BACKGROUND", (0, i), (-1, i), colors.HexColor("#F6F8F5")) for i in range(2, len(data), 2)]
        t.setStyle(TableStyle(style))
        return t

    def callout(txt, fond, bord, titre):
        t = Table([[Paragraph(f"<b>{titre}</b> " + _m(txt), st["cell"])]], colWidths=[W])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), fond), ("LINEBEFORE", (0, 0), (0, -1), 3, bord), ("TOPPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (-1, -1), 9)]))
        return KeepTogether([Spacer(1, 3), t, Spacer(1, 5)])

    def categories():
        lignes = [[Paragraph(f"<b>Catégorie {c}</b>", ParagraphStyle(f"c{c}", parent=st["cell"], textColor=colors.white, alignment=TA_CENTER)),
                   Paragraph(f"de {lo} à {hi} points", st["cell"])] for c, lo, hi in N.CATEGORIES]
        t = Table(lignes, colWidths=[38 * mm, W - 38 * mm])
        style = [("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
        style += [("BACKGROUND", (0, i), (0, i), colors.HexColor(CAT_COLORS[c])) for i, (c, _, _) in enumerate(N.CATEGORIES)]
        t.setStyle(TableStyle(style))
        return [t, Spacer(1, 6)]

    commencer = True
    for b in blocs:
        typ = b[0]
        if typ == "h1":
            if commencer:   # le premier chapitre commence sur une nouvelle page, après la couverture et le sommaire
                story.append(PageBreak())
                commencer = False
            story.append(Paragraph(_t(b[1]), st["h1"]))
        elif typ == "h2":
            story.append(Paragraph(_t(b[1]), st["h2"]))
        elif typ == "p":
            story.append(Paragraph(_m(b[1]), st["pk"] if b[1].rstrip().endswith(":") else st["p"]))
        elif typ == "ul":
            story += [Paragraph(_m(x), st["li"], bulletText="•") for x in b[1]] + [Spacer(1, 3)]
        elif typ == "etapes":
            story += [Paragraph(_m(x), st["li"], bulletText=f"{i}.") for i, x in enumerate(b[1], 1)] + [Spacer(1, 3)]
        elif typ == "table":
            story += [table(b[1], b[2], b[3]), Spacer(1, 6)]
        elif typ == "cats":
            story += categories()
        elif typ == "astuce":
            story.append(callout(b[1], SOFT, GREEN, "À retenir."))
        elif typ == "attention":
            story.append(callout(b[1], colors.HexColor("#FBF3DC"), GOLD, "Attention."))

    def pied(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(grey)
        canvas.drawString(20 * mm, 9 * mm, f"RGA Nabeul – {TITRES[role]}")
        canvas.drawRightString(A4[0] - 20 * mm, 9 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=pied, onLaterPages=pied)
    return buf.getvalue()
