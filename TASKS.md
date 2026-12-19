# TASKS.md — tâches en cours

Une ligne par tâche. Mettre à jour en début et en fin de tâche. Un seul outil par branche à la fois.
Statuts : à faire · en cours · à valider par Eddy · terminée · fusionnée dans main.

| Tâche | Branche | Outil | Statut |
|---|---|---|---|
| Application 1.0.14 : Clients, Manifeste et recherche de colis ouverts depuis l'accueil (page introuvable en 1.0.13), « Modifier mon nom », photo, moyen de paiement, annulation d'une vente par erreur, places de l'agence | `cc/app-suite` | Claude Code | à valider par Eddy |
| Places de devant : vendues par tout membre de l'agence, fermées aux clients, comptées seulement si un billet est vendu | `cc/places-agence` (part de `cc/app-colis`) | Claude Code | à valider par Eddy |
| Application 1.0.13 et retours de l'équipe : manifeste (14 jours passés, fiche du passager, code, validation), contrôle par code tapé, recherche de client sur les accueils, excédent de bagage, partage et recherche de colis, nom et photo du personnel, journée de chaque agent pour l'admin, page admin utilisable sur téléphone (migrations 0044, 0045) | `cc/app-colis` | Claude Code | à valider par Eddy |
| Application, contrôleur : « Montées à confirmer » ne bloque plus (départ d'un autre jour = liste vide au lieu d'une erreur) | `cc/montees-controleur` | Claude Code | à valider par Eddy |
| Site, contrôleur : le verdict du contrôle (valide, refusé, report possible) s'affiche sous l'image de la caméra, sans défiler | `cc/controle-verdict-visible` | Claude Code | à valider par Eddy |
| Admin : un seul bouton « Enregistrer » par tarif (prix + jour du voyage) ; contrôleur web : plan des sièges dans l'ordre du car | `cc/tarifs-un-bouton-sieges` | Claude Code | à valider par Eddy |
| Site : adresses du personnel masquées derrière un code secret (`AXIS_STAFF_PATH`), page introuvable en français | `cc/adresses-personnel-masquees` | Claude Code | à valider par Eddy |
| /admin « Billets » : « Retirer l’encaissement » d'un billet déjà annulé (vente par erreur, espèces) | `cc/encaissement-billet-annule` | Claude Code | à valider par Eddy |
| Pages publiques : durée de conservation « aucune fixée pour l'instant » à la place de « À CONFIRMER » | `cc/conservation-sans-duree` | Claude Code | à valider par Eddy |
| Suppression de compte sans l'application : bouton « Supprimer mon compte maintenant » sur /suppression-compte, formulaire /supprimer-mon-compte (téléphone + mot de passe) | `cc/suppression-compte-formulaire` | Claude Code | à valider par Eddy |
| Sièges en trop sur les départs à venir (car passé de 45 à 43 places) : commande `remove_extra_seats` (liste, puis `--apply`) | `cc/sieges-en-trop` | Claude Code | à valider par Eddy |
| Manifeste au format papier de l'agence : n° = ordre de réservation, siège à côté, feuille A4 paysage (compagnie, trajet, date, immatriculation, lignes vides jusqu'à la capacité, total, signature, observations) | `cc/manifeste-papier` | Claude Code | à valider par Eddy |
| Vente faite par erreur : annulation par le vendeur (espèces, 15 min, motif) depuis « Ma journée », et par l'admin sans délai (« Vente par erreur ») ; montant retiré des espèces | `cc/annulation-vente` | Claude Code | à valider par Eddy |
| /admin sans alerte « trajets sans prix » (tableau de bord et « Tarifs par tronçon »), quatre tarifs décidés notés | `cc/tarifs-sans-alerte` | Claude Code | à valider par Eddy |
| Guichet : rechercher un colis (code, téléphone, nom), noter chargé, arrivé, remis | `cc/recherche-colis` | Claude Code | à valider par Eddy |
| Trajets vendus en agence : prix du tronçon partout (site, application, guichet), plus le prix du trajet complet | `cc/prix-agence` | Claude Code | à valider par Eddy |
| Accueil du personnel à boutons (guichet : vendre ou colis ; contrôleur : vendre, colis, contrôler), vente en trois choix (départ, arrivée, date), affichage téléphone vérifié | `cc/accueil-personnel` | Claude Code | à valider par Eddy |
| Contrôleur : arrivée refusée avant l’heure de départ ; guichet : bouton « Choisissez le départ » | `cc/controle-depart` | Claude Code | à valider par Eddy |
| Listes de choix Axis communes à tout le site | `cc/listes-axis` | Claude Code | à valider par Eddy |
| Vente en ligne limitée à Parakou ↔ Cotonou : montées en cours de ligne fermées par défaut | `cc/en-ligne-terminus` | Claude Code | à valider par Eddy |
| Accueil : arrivée filtrée, résultat unique, trajets repliés | `cc/accueil-allege` | Claude Code | à valider par Eddy |
| Site : trajet fermé à la vente en ligne, motif affiché au lieu de « Continuer » | `cc/achat-ferme` | Claude Code | à valider par Eddy |
| Flotte : nombres négatifs refusés (écran et serveur), champs marque et modèle retirés | `cc/saisies-flotte` | Claude Code | à valider par Eddy |
| Calendrier Axis commun à toutes les dates du site | `cc/calendrier` | Claude Code | à valider par Eddy |
| Préparation du lancement : verrou clôture/encaissement, répétition des migrations 0035 à 0040 et du nettoyage, déroulé DEPLOY.md 5.14, alerte « aucun départ demain » | `cc/preparation-lancement` | Claude Code | à valider par Eddy |
| Clôture de caisse : écran admin, billets + reports + colis, agent qui encaisse enregistré (migrations 0039, 0040) | `cc/b3-caisse` | Claude Code | à valider par Eddy |
| Report payant d'un billet raté (contrôleur, client, admin), notifications (migration 0038) | `cc/b2-report` | Claude Code | à valider par Eddy |
| Corrections de la priorité 1 : transition de l'ancienne application, conditions acceptées enregistrées (migration 0037), deux prix et montées dans l'application, prix à l'avance du personnel, documents | `cc/b1-corrections` | Claude Code | à valider par Eddy |
| Deux tests du site cassés par les lots précédents (mot de passe, politique) | `cc/correctifs-tests-site` | Claude Code | à valider par Eddy |
| Règles de vente serveur : deux prix, réservable en ligne par sens, montée en cours de ligne, places du contrôleur, contact d'urgence, montées à confirmer (migrations 0035, 0036) | `cc/regles-vente` | Claude Code | à valider par Eddy |
| Règles de vente sur le site et dans /admin, conditions de vente | `cc/regles-vente-site` | Claude Code | à valider par Eddy |
| Règles de vente dans l'application | `cc/regles-vente-app` | Claude Code | à valider par Eddy |
| Outil de nettoyage des données de test (`purge_test_data`) | `cc/nettoyage-donnees` | Claude Code | à valider par Eddy |
| Comptes allégés : inscription téléphone + mot de passe (le numéro est l'identifiant), e-mail vérifié par code (migration 0031), IFU acheteur retiré, recherche de billet au guichet (référence ou téléphone), terminus confirmé avant de terminer le voyage, arrêt le plus avancé dans le suivi | `cc/comptes-allege` | Claude Code | à valider par Eddy |
| Admin journalier : tableau de bord du jour, bloc « À traiter », filtres jour / période / statut | `cc/admin-journalier` | Claude Code | à valider par Eddy |
| Location : nom, CIP, permis, zone de circulation (migration 0032), guichet consulte et enregistre ; correctif permissions « manage » | `cc/location-champs` | Claude Code | à valider par Eddy |
| Compte ADMIN refusé dans l'application | `cc/app-sans-admin` | Claude Code | à valider par Eddy |
| Mot de passe provisoire relu, WhatsApp direct, formulaire de vente, lien Google Maps des points (migration 0033) | `cc/vente-whatsapp-carte` | Claude Code | à valider par Eddy |
| Retours testeurs : limites de réservation, montée intermédiaire bloquée sur le site, recherche et billet, clôture de caisse (migration 0034) | `cc/correctifs-testeurs` | Claude Code | à valider par Eddy |
| Recherche jusqu'à 8 passagers, lien Play Store corrigé (hors chaîne) | `cc/site-passagers-lien` | Claude Code | à valider par Eddy |
| Variables SMTP transmises au serveur (hors chaîne) | `cc/smtp-vps` | Claude Code | à valider par Eddy |
| Lot 3 : suivi colis — dernière ville confirmée du bus (chargé ou en route, heure du Bénin), ligne du trajet sur le site et l'app, photos agrandissables sur le site, colis annulé sans erreur 500 | `cc/suivi-colis-bus` | Claude Code | à valider par Eddy |
| Lots 2 + 5 : recherche dans l'adresse, résumé au lieu de tout redemander, aucun départ (prochain départ, jours voisins), inversion, quatre étapes, heure du Bénin, champs 16 px, indicatif WhatsApp ; app : retour des résultats, raccourcis vers les résultats, session expirée | `cc/recherche-flux` | Claude Code | à valider par Eddy |
| Lot 1a : vente Mobile Money du personnel — retour FedaPay par espace (liste fixe), page de retour qui vérifie seule, fenêtre d'origine mise à jour, ventes en attente, copier/partager le billet, bouton Accueil | `cc/vente-momo-retour` | Claude Code | à valider par Eddy |
| Scanner : session perdue (401) ou compte non habilité (403) affichés comme tels avec « Se reconnecter », jamais « Billet refusé » | `cc/scan-session-expiree` | Claude Code | à valider par Eddy |
| App : en-tête bleu fixe commun à la connexion et à l'inscription, « Bon retour, connectez-vous », champs arrondis à 30 et indicatifs, formulaire centré ; test des barres du système sur tout le parcours de commande | `cc/app-connexion-commande` | Claude Code | à valider par Eddy |
| App : points d'embarquement — une ville sans point (Savè, Glazoué, Dassa…) n'en reçoit plus d'une autre ; test des 16 trajets de la ligne ; branche remise à jour sur main | `cc/parcours-reservation` | Claude Code | à valider par Eddy |
| Parcours de réservation : points d'embarquement (libellés, point unique affiché, erreurs après action, plus de point d'une autre ville), nombre de passagers de la recherche prioritaire (app et site), app 1.0.8+10 | `cc/parcours-reservation` | Claude Code | à valider par Eddy |
| Site client : location complète (formule, dates, envoi, mes demandes) ; contrôleur garde son écran si les départs échouent ; logo du personnel vers son espace ; message réseau en français ; onglets admin signalés comme défilables | `cc/web-location-controleur` | Claude Code | à valider par Eddy |
| Site client sur téléphone : barre d'onglets en bas (Accueil, Billets, Location, Colis, Profil), comme l'application | `cc/web-onglets-bas` | Claude Code | à valider par Eddy |
| Site : renouvellement automatique du jeton (une requête à la fois, une nouvelle tentative), déconnexion après 30 min d'inactivité, reconnexion « Session expirée » par-dessus le portail sans perdre les saisies | `cc/site-session-renouvelee` | Claude Code | à valider par Eddy |
| PWA par espace (manifestes et portées `/`, `/admin`, `/guichet`, `/controleur`), service worker limité au contrôleur, paiement FedaPay dans la page (Checkout.js, clé publique `NEXT_PUBLIC_FEDAPAY_PUBLIC_KEY`, repli redirection), vérification automatique au retour au premier plan | `cc/pwa-par-role` | Claude Code | à valider par Eddy |
| Site : émojis remplacés par des icônes SVG inline (`components/icons.tsx`) | `cc/web-icones` | Claude Code | à valider par Eddy |
| Correctifs d'audit 1 : plus d'adresse ni d'hôte SMTP réels par défaut, répartition des ventes aux mêmes dates que les cartes, bandeau « espèces » dans /admin, nettoyages, DEPLOY.md conforme à la réalité, traduction française de la connexion | `cc/correctifs-audit-1` | Claude Code | à valider par Eddy |
| Accueil admin sans « Cumul global » : bloc « Aujourd'hui » seul, bouton vers le bilan, cumul complet accessible depuis « Bilan global » | `cc/accueil-sans-cumul` | Claude Code | à valider par Eddy |
| Tableau de bord admin : cartes « Aujourd'hui » et « Cumul global » (définitions partagées dans `reporting.py`), onglet « Bilan global » par période (jours, trajets, agents, canaux) | `cc/tableau-bord-journalier` | Claude Code | à valider par Eddy |
| Mot de passe : lien de réinitialisation client, mot de passe provisoire du personnel, invitation sans reprise de client, app 1.0.8+10 | `cc/mot-de-passe` | Claude Code | à valider par Eddy |
| Conformité Play : pages /privacy et /suppression-compte (HTML sans script), redirection /confidentialite ; suppression de compte (anonymisation) dans l'app, app 1.0.7+9 | `cc/conformite-play` | Claude Code | à valider par Eddy |
| Profil client modifiable (nom, téléphone, e-mail) et barre du bas masquée sur les écrans secondaires, app 1.0.6+8 | `cc/profil-client` | Claude Code | à valider par Eddy |
| Admin : défauts restants de la revue (double envoi, moyen de paiement confirmé, avertissement tarif) | `cc/admin-defauts` | Claude Code | à valider par Eddy |
| Mon compte : e-mail du client et changement de mot de passe (app et site) | `cc/changer-mot-de-passe-v2` | Claude Code | à valider par Eddy |
| Couleur principale de l'app alignée sur le bleu du site (mise de côté, `git stash`) | `cc/couleur-primaire` | Claude Code | en attente |
| Nouvel axe Parakou–Savè–Glazoué–Dassa–Bohicon–Cotonou, tarifs, points, démarrage sans réécriture | `cc/nouvel-axe` | Claude Code | à valider par Eddy |
| Mot de passe oublié : code e-mail clients, réinitialisation admin, fermeture des sessions | `cc/mot-de-passe-oublie` | Claude Code | à valider par Eddy |
| Bandeau dynamique d'accueil (sens du bus), prochains départs tous sens et next_available | `ag/accueil-bandeau-sens-du-bus` | Antigravity | à valider par Eddy |
| Réservation multi-passagers, choix/attribution de places et paiements tardifs | `ag/reservation-places-attribution` | Antigravity | fusionnée dans main |
| Points d'embarquement et de débarquement par ville | `ag/points-embarquement` | Antigravity | fusionnée dans main |
| Vente par tronçon : réservation, tarification, montée/descente et billets de bout en bout | `ag/vente-par-troncon` | Antigravity | terminée, en attente de fusion sur GitHub |
| Escales ordonnées, sens de circulation et recherche multi-tronçons | `ag/feature-waypoint-direction-search` | Antigravity | fusionnée dans main |
| Planning hebdomadaire par défaut et validation des dates | `ag/fix-planning-and-dates` | Antigravity | fusionnée dans main |
| Multi-passagers, plan Yutong, retrait TVA et signature mobile | `ag/mobile-alignment` | Antigravity | fusionnée dans main |
| Frais FedaPay supportés par l'agence (montant net FedaPay) | `ag/fedapay-fees` | Antigravity | fusionnée dans main |
| Multi-passagers, alignement car Yutong et suppression TVA | `ag/seats-and-vat` | Antigravity | fusionnée dans main |
| Flux complet d'invitations du personnel (SMTP, backend, frontend) | `ag/admin-invitations` | Antigravity | fusionnée dans main |
| IFU de l'acheteur et partages de l'app du personnel | `ag/billet-personnel` | Antigravity | fusionnée dans main |
| Bouton « Vérifier mon paiement », rattrapage automatique en local, vérification patiente | `confirmation-paiement` | Claude Code | fusionnée dans main |
| Dates passées refusées (site, app et serveur), heure du Bénin | `cc/dates-passees` | Claude Code | fusionnée dans main |
| Planning quotidien à sens alterné et départs vendables au guichet | `cc/planning-guichet` | Claude Code | fusionnée dans main |
| Pages réservées : affichage strict 403 sans mention de rôle | `cc/page-403` | Claude Code | à faire |
| Corrections QA mobile : prix du tronçon, mentions légales, TVA, logo et notifications | `cc/corrections-qa-mobile` | Claude Code | à valider par Eddy |
| Espace contrôleur : tronçons, compteurs, arrivées, colis avec photos | `cc/controleur-fonctions` | Claude Code | à valider par Eddy |
| Accueil : un tronçon par carte et par sens, endpoint des tronçons, plus de prix de repli | `cc/accueil-tous-troncons` | Claude Code | à valider par Eddy |

---

## Point d'étape 19/10/2026

### 0. RÈGLES DE TRAVAIL (inchangées)
- Réponds en français, de façon concise. AUCUNE SUPPOSITION : lis le code, cite fichier:ligne, distingue « vérifié » et « non vérifié ».
- Quand Eddy propose une idée, expose d'abord ses limites. Ce qu'Eddy transmet du boss est « décision validée par le boss (transmise par Eddy) ». Une inconnue technique n'est pas une décision.
- Une branche par tâche (ag/<nom> pour toi, cc/<nom> pour Claude Code), un outil à la fois, dans un worktree (.worktrees/, ignoré par Git). Claude Code relit seulement les diffs (git diff main...ag/<nom>) pour économiser les jetons. Jamais de fusion ni de push sans l'accord d'Eddy.
- Secrets jamais dans le dépôt, les prompts ni les discussions. Données légales de l'agence (RCCM, IFU, raison sociale) : saisies uniquement dans la page admin « Agence et taxes ».
- Ne touche pas à la logique de paiement sans relecture. N'ajoute jamais AXIS_ENVIRONMENT, AXIS_PAYMENT_SIMULATION ou DJANGO_DEBUG dans .env.vps.

### 1. PROJET
Billetterie en ligne de bus Yutong (Parakou–Savè–Glazoué–Dassa–Bohicon–Cotonou), puis colis et location. Stack : Django 5.1/DRF + PostgreSQL, site Next.js, application Flutter unique (mobile-flutter). Dépôt GitHub Oluwafemi006/AxisTransport.

### 2. MISE EN LIGNE (VPS Contabo)
- Site https://axistransportlogistique.com ; API https://api.axistransportlogistique.com/api/v1 ; www redirige vers le domaine sans www. Docker Compose (compose.vps.yaml) + Caddy en HTTPS. Services : db, backend, holds, payments, frontend, caddy.
- FedaPay en SANDBOX (clés du compte d'Eddy). Aucune donnée de démonstration. Compte AXIS_ADMIN créé avec create_admin.
- Déploiement : sur le serveur (utilisateur axis) : cd ~/axis ; git pull ; C="docker compose --env-file .env.vps -f compose.vps.yaml" ; $C build backend holds payments frontend ; $C up -d. Dernière version déployée vérifiée : 38cbd6b.
- Sauvegarde quotidienne à 3 h (deploy/backup.sh). deploy/restore-test.sh pas encore lancé. Ces sauvegardes sont sur le même serveur.

### 3. DÉCISIONS VALIDÉES (boss, via Eddy)
- **Horaires** (29/11/2026) : départ unique à 07:00 de chaque côté, embarquement à 06:30 ; jours et sens réglés dans `/admin`.
- **TVA retirée de la billetterie** (validé le 19/10/2026) : pas de TVA sur le billet ni sur la facture (seul le montant net TTC en FCFA apparaît, aucune TVA séparée).
- **Frais FedaPay à la charge de l'agence** (confirmé le 19/10/2026) : le client paie exactement le prix affiché, l'agence absorbe les frais dans les paramètres de son compte FedaPay.
- **Prix par paire de villes**, identiques dans les deux sens (nouvel axe, validé par le boss) : Parakou–Cotonou 6500 en réservation, 7000 le jour du voyage ; Parakou–Bohicon 6000 ; Parakou–Glazoué 5000 ; Parakou–Dassa 5000 ; Parakou–Savè 3500 ; Savè–Cotonou 6000 ; Savè–Bohicon 3000 ; Bohicon–Cotonou 3000. Aucun autre tronçon n'a de tarif. Modifiables par l'administrateur (onglet « Tarifs par tronçon »).
- Billet : « Billet de transport », jamais « facture » ; FCFA (jamais XOF) ; aucun numéro de facture, NIM, code MeCeF/DGI ni QR DGI générés par Axis ; aucun compte bancaire imprimé.
- Embarquement = départ − 30 min. Heure du Bénin (UTC+1).
- Expiration du blocage de siège : 5 minutes (réglé dans l'admin).
- Paiement en ligne : FedaPay seulement (KKiaPay est inactif et non intégré). Le personnel encaisse en Espèces ou par Mobile Money.
- Comptes du personnel créés par l'admin, une seule application mobile, tableau de bord admin uniquement. Le boss aura un compte administrateur nominatif (pas de rôle « boss »).
- **Limite connue (vente par tronçon)** : le blocage et la vente de sièges restent globaux par trajet entier (un siège vendu sur un tronçon, ex. Parakou–Savè, bloque le siège pour tout le voyage du car et ne peut pas être revendu sur un autre tronçon du même départ). La réutilisation d'un même siège sur des tronçons disjoints fera l'objet d'une étape ultérieure.
- Kétou et Porto-Novo sont retirées de la ligne (désactivées, données conservées) ; le serveur refuse les nouvelles ventes vers ou depuis une ville inactive.

### 4. BRANCHES ET STATUTS
- `main` : fusions de `cc/dates-passees` et `cc/planning-guichet` intégrées.
- `cc/dates-passees` : dates passées refusées (site, app, serveur : réservation d'un départ parti refusée sauf vente du contrôleur à l'arrêt ; location au début passé refusée). 313 tests serveur. Fusionnée dans `main`.
- `cc/planning-guichet` : planning quotidien à sens alterné (1 à 90 jours, sans doublon) et tableau « Prochains départs » au guichet. Fusionnée dans `main`.
- `ag/billet-personnel` (0b7cd21) : relue par Claude Code, fusion possible APRÈS 3 corrections (tâche pour Antigravity) : (1) le partage du billet du personnel doit contenir aussi « Statut : Payé », « Vendeur », « Mode de paiement » et le bas de billet, comme le billet client (ticket_document.dart et frontend/src/lib/ticket-print.ts) ; (2) tests : IFU fait d'espaces, TVA à zéro, print_info nul, aucun « XOF », écran de fin de vente ; (3) ne pas afficher « Prix TTC 0 FCFA » si price_excl_tax est présent sans price_incl_tax (tenir compte de la suppression de la TVA décidée par le boss). Ne retouche pas le commit existant.
- `cc/page-403` : pages réservées (admin, guichet, etc.) doivent afficher uniquement « 403 / Accès interdit » à un compte sans le rôle, sans aucun texte sur l'administration ou le personnel. Statut : à faire.

### 5. À FAIRE, PAR PRIORITÉ
A. Déployer les fusions sur le VPS, puis tester dans le navigateur.
B. Configuration admin (Eddy) : blocage siège à 5 min ; capacité du Yutong ; moyen de paiement « Espèces » ; « Agence et taxes » ; WhatsApp ; planning quotidien selon la grille boss.
C. Serveur : restore-test.sh ; webhook FedaPay vers https://api.axistransportlogistique.com/api/v1/client/webhooks/fedapay/ ; test de paiement sandbox ; vérifier l'accès à /django-admin/.
D. Comptes du personnel, scénario A (environ 2 jours) : champ « doit changer son mot de passe », route « changer mon mot de passe », réinitialisation et désactivation par l'admin, écrans site et app. Plan écrit à faire valider d'abord.
E. Masquer ou retirer le formulaire « Ajouter un tarif » par parcours (obsolète).
F. Plus tard : réservation multi-passagers et plan de sièges web fidèle au car ; vente par tronçon (étape 3) ; recompiler l'APK avec l'adresse de l'API.

---

## Tâche suivante pour Antigravity
1. Reprendre `ag/billet-personnel` et appliquer les 3 corrections demandées au point 4 (en tenant compte de la décision du boss de ne plus afficher de TVA) ;
2. Ensuite seulement, proposer un plan écrit (sans code) pour le scénario A des comptes du personnel, à faire relire par Claude Code avant d'écrire du code.
