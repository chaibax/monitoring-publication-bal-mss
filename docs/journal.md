# Journal des décisions et des surprises

Consigne les décisions techniques et ce que les données ont démenti. Une entrée par décision, datée, avec le motif. Ce fichier n'est pas un compte rendu d'avancement : il n'enregistre que ce qui engage la suite.

---

## 26/08/2026 — Étape 0

### Décision 1 — La source de contenu est le webservice de l'ANS ; data.gouv est le témoin de diffusion

*Cette décision a été prise dans les deux sens le même jour. La première rédaction écartait le webservice de l'ANS ; une mesure complémentaire l'a renversée. Les deux états sont conservés ici, parce que le motif du renversement importe autant que la conclusion.*

**Première rédaction, écartant l'ANS.** La chaîne TLS de `service.annuaire.sante.fr` a pour racine **IGC-Santé**, absente des magasins de confiance publics : `curl` comme Python échouent en vérification depuis un poste standard, et un exécuteur GitHub échouerait de même. J'en avais conclu que le miroir data.gouv, servi derrière une autorité publique, était la seule voie raisonnable.

**Ce que la mesure complémentaire a montré.** Fournie explicitement en ancre de confiance, la racine IGC-Santé fait aboutir la connexion : en-têtes en HTTP 200, téléchargement complet en 1,9 s. Cette racine est un certificat **public**, valable jusqu'au **25 juin 2033**, versionnable dans le dépôt et passé au client sans jamais modifier le magasin du système. L'obstacle était réel mais franchissable, et il ne coûte ni secret, ni dépendance à l'environnement.

Une fois franchi, la source ANS est supérieure sur trois points que le miroir ne peut pas égaler :

- la réponse d'en-têtes porte `Content-Disposition: filename=Extraction_Correspondance_MSSante_202608261013.zip`, soit **l'horodatage de génération réel, sans transférer un octet de contenu** ;
- l'archive pèse **20 Mo** contre 89 Mo en clair, soit un facteur 4,4 ;
- elle est **en amont**, là où le miroir est un report.

**Ce que le miroir garde comme rôle.** Il ne disparaît pas du dispositif, il change de fonction. L'écart entre l'horodatage de génération ANS et l'horodatage de dépôt data.gouv **mesure le délai de diffusion** : deux minutes trente au 26/08/2026. Une source qui avance pendant que l'autre stagne localise la rupture sans ambiguïté. La deuxième cellule du bulletin météo, que le brief laissait non instrumentée en v1, devient donc alimentée dès la v1, pour une requête légère par cycle. data.gouv fournit en outre la mémoire du calendrier via l'API `activity`, que l'ANS n'expose nulle part, et une solution de repli en cas d'indisponibilité du webservice.

**Conséquence sur le modèle de données.** Le champ `source_timestamp` retrouve le sens que lui donnait le brief : **date et heure de génération par l'ANS**. La réserve inscrite en première rédaction est levée.

**Point à ne pas confondre.** L'extraction `Correspondance_MSSante` est en **libre accès** : la requête aboutit sans clé ni certificat client. Des droits d'accès étendus ne changent rien à ce fichier ; ils n'ouvriraient que des extractions en accès restreint, écartées pour préserver la reproductibilité par un tiers sur un dépôt public.

**Ce qui n'a pas changé : l'API FHIR n'est pas et ne sera pas la source quotidienne.** Mesuré : elle ne sait pas compter par domaine de messagerie — `mailbox-mss` ne répond qu'en égalité stricte, et le modificateur `:contains` donne des résultats incohérents. Reconstituer la vue par domaine y supposerait de parcourir plus de quatre millions de ressources chaque jour, ce qui pèserait sur les services de l'ANS pour un résultat moins bon que la lecture d'un fichier de 20 Mo. **L'API FHIR reste le signal de vie de l'annuaire, via `_lastUpdated`** — troisième point d'observation, irremplaçable dans ce rôle, inadapté à tout autre.

### Décision 2 — L'incident de référence est celui de l'été 2026

Le brief le datait de l'été 2025 ; c'était une erreur de millésime. L'interruption mesurée dans l'historique des publications court du **30 juillet au 8 août 2026**, dix jours.

Conséquence utile : le jeu de données de test du critère d'acceptation n°1 se construit sur un épisode réel vieux de trois semaines, et non sur un scénario reconstitué.

### Décision 3 — Les domaines sous 30 BAL sont regroupés en agrégat « autres »

Mesuré au 25/08/2026 sur 5 018 domaines : la médiane est de **4 BAL** et 64 % des domaines en comptent moins de dix. Le seuil de 30 sépare **1 001 domaines, qui portent 95,8 % du volume**, des 4 017 autres, qui en portent 4,2 %.

Le regroupement retire les deux tiers du bruit de la matrice sans rien retrancher de significatif, et évite d'exposer plusieurs milliers de très petits exploitants à une lecture erronée. Seuil à documenter dans la page méthode, avec ces chiffres.

### Décision 4 — Un retrait de domaine n'est pas une interruption de publication

**Le problème.** Sur 75 jours, 482 domaines ont disparu de l'extraction. Sans règle, chacun produirait une ligne de zéros indiscernable d'une panne, à demeure. Une matrice de supervision qui accuse en permanence des domaines qui n'existent plus est inutilisable.

**Le discriminant est le volume total du domaine, jamais ses créations.**

| Observation | Lecture |
|---|---|
| `total_bal` stable, `creations` à 0 | Le domaine publie toujours, il ne crée rien. Signal de publication éventuel. |
| `total_bal` s'effondre vers 0 | Le domaine sort de l'extraction. Ce n'est pas un signal de publication. |

**Trois états internes de domaine**, jamais affichés comme verdict :

- `actif` — `total_bal` supérieur à zéro, stable ou croissant ;
- `en_extinction` — `total_bal` a perdu au moins 80 % de sa médiane des trente derniers jours ;
- `retire` — `total_bal` nul sur au moins deux observations consécutives.

**Quatre effets, qui sont la décision proprement dite :**

1. Un domaine `en_extinction` ou `retire` est **exclu du calcul de Poisson de la couche 3**. Ses créations nulles sont expliquées ; elles ne peuvent plus ouvrir d'incident. Sans cette exclusion, la fermeture d'un seul EHPAD produirait un faux signal permanent.
2. Le journal des incidents reçoit un événement `retrait_domaine`, **distinct** de `interruption_publication` : périmètre d'un domaine, volume au dernier jour observé, **sans durée** — ce n'est pas un incident, c'est un fait.
3. Dans la matrice, la ligne d'un domaine retiré est rendue **hors périmètre** à compter de la date de retrait : même traitement graphique que les données manquantes, jamais une file de zéros. Idem avant la première apparition d'un domaine. La correspondance exigée au critère d'acceptation n°8 entre bande chronologique et histogramme s'étend donc à ce quatrième état.
4. Un retrait n'est **jamais qualifié**. Ni fermeture, ni migration, ni bascule en liste rouge. Le libellé public est « domaine plus présent dans l'extraction depuis le … ». Le ton reste celui du §14 du brief : l'outil décrit, il n'impute pas.

**Ce que la mesure dit du risque réel.** Sur les 482 domaines disparus, **6 seulement dépassaient 30 BAL**, le plus gros en comptant 44, et l'ensemble ne représente que **1 633 BAL**. Le seuil de la décision 3 absorbe donc l'essentiel du phénomène : à peine une poignée de cas atteindront la vue publiée sur un trimestre. La règle ci-dessus n'a pas besoin d'être sophistiquée, elle a besoin d'exister.

**Réserve à documenter dans la page méthode.** Un basculement collectif en liste rouge est **indiscernable** d'un retrait de domaine : dans les deux cas les adresses sortent de l'extraction. L'outil ne peut pas trancher et ne doit pas prétendre le faire.

**Renvoyé en v2.** La détection de migration — un domaine qui disparaît pendant qu'un autre apparaît avec la même population — est faisable en comparant les empreintes salées des parties locales des adresses, qui survivent généralement à un changement de domaine. Hors périmètre v1 : le gain est faible tant que les cas se comptent sur les doigts d'une main.

### Décision 5 — Deux jobs dans une tâche, plutôt que deux tâches distinctes

Le §6.1 du brief prévoyait deux workflows séparés. L'implémentation en retient
un seul, avec deux jobs enchaînés par `needs` et une condition.

Le motif du brief est respecté à la lettre — « et non un seul job lourd
répété » : la sonde interroge les en-têtes cinq fois par jour sans transférer
de contenu, et le traitement ne part que si l'horodatage de génération a
bougé, soit une fois par jour en rythme nominal. Deux jobs suffisent à cela,
et évitent le déclenchement croisé d'un workflow par un autre, qui exige un
jeton supplémentaire et rend le lien entre sonde et traitement invisible dans
l'historique d'exécution. Les plafonds de durée restent distincts, trois
minutes pour la sonde et quinze pour le traitement.

### Décision 6 — Le déploiement passe par un jeton, pas par un liage OAuth

Le site n'est pas relié au dépôt côté Netlify. C'est la tâche planifiée qui
appelle `netlify deploy` avec un jeton en secret de dépôt. Cela évite une
autorisation croisée entre GitHub et Netlify et garde tout le déclenchement
dans le dépôt, donc lisible par n'importe qui.

Conséquence à connaître : tant que le secret `NETLIFY_AUTH_TOKEN` est absent,
les agrégats sont publiés dans Git mais le site n'est pas redéployé. La tâche
émet alors un avertissement explicite plutôt que de sauter l'étape en silence.

### Décision 7 — La vue par domaine est triée par volume décroissant

*Cette décision revient sur le §8 du brief, qui écrivait : « Éviter le
classement. Ne pas trier les domaines par volume décroissant par défaut, ne
pas produire de palmarès. » Arbitrage rendu le 27/08/2026.*

Le tableau s'ouvre désormais sur le volume décroissant, et les trois colonnes
chiffrées — boîtes publiées, publiées ce jour, retirées ce jour — sont
triables dans les deux sens.

Ce que la précaution initiale visait reste valable et reste en place : la
page ne publie que des dénombrements, aucun statut par domaine, aucun
pictogramme météo en face d'un exploitant, et la note de lecture rappelle
qu'un domaine à faible volume peut rester à zéro sans anomalie. Le seuil de
regroupement à 30 boîtes continue d'écarter plusieurs milliers de très petits
domaines de toute lecture individuelle.

Ce qui change est l'ordre de lecture, pas la nature de l'information. Un tri
alphabétique sur mille domaines rendait la table inutilisable pour qui
cherche son propre domaine ou veut situer un ordre de grandeur, et le tri
reste sous le contrôle du lecteur.

### Décision 8 — La mise en production ne passe plus par `netlify deploy --prod`

*Arbitrage rendu le 07/09/2026, après quatre jours de site figé.*

Du 2026-09-04 au 2026-09-07, le site a servi les données du 3 septembre
pendant que les agrégats des 4, 5 et 6 arrivaient normalement dans Git. Les
trois exécutions concernées ont échoué à la dernière étape, sur un
`JSONHTTPError: Forbidden` émis par le CLI sans corps de réponse.

Le refus a été circonscrit par élimination. Le jeton lit tout — utilisateur,
projets, projet cible, déploiements, comptes, variables d'environnement du
compte, membres : sept points d'API, sept fois 200. Il construit, il
téléverse, il crée des déploiements en brouillon. Il publie même un
déploiement existant, `POST /sites/{id}/deploys/{id}/restore` répondant 200.
Le projet n'est ni verrouillé ni protégé par mot de passe, ses constructions
sont actives, et le CLI n'a pas dérivé — la 26.2.0 date du 7 juillet. Seul le
chemin `--prod` du CLI échoue, avant même que la construction ne démarre.

La publication est donc décomposée en deux opérations dont on a la preuve
qu'elles passent : `netlify deploy` construit et téléverse, puis l'API bascule
le déploiement obtenu en production. La version du CLI est figée au passage —
sur une étape qui ne s'exécute qu'une fois par jour et sans personne pour la
regarder, une dérive amont ne doit pas pouvoir s'inviter. Et le corps de la
réponse HTTP est désormais recraché dans le journal en cas de refus : c'est
son absence qui a coûté l'essentiel de l'enquête.

La cause première du refus reste inconnue et vit côté Netlify, hors du dépôt.
Le contournement ne la masque pas : il emprunte un chemin dont chaque étape
est vérifiée, et rend le prochain refus lisible du premier coup d'œil.

Effet de bord à connaître : créé sans `--prod`, le déploiement porte le
contexte `deploy-preview` alors qu'il est bien celui que sert le domaine de
production. Sans conséquence tant que `netlify.toml` ne définit aucun bloc
`[context.production]` — il n'en a aucun, et les en-têtes de sécurité, eux,
sont bien appliqués. Le jour où un tel bloc apparaîtra, il faudra le savoir :
il ne s'appliquerait pas.

Chaîne vérifiée de bout en bout le 07/09/2026 : sonde, cycle complet,
garde-fou, commit des agrégats du jour, construction, téléversement, mise en
production. Déploiement `6a9ec017` publié à 13:46:13 UTC.

### Décision 9 — La vigie mesure ce que sert le site, pas ce que contient Git

*Corollaire de la décision 8, même date.*

Pendant les quatre jours de panne, la vigie est restée verte chaque matin.
Elle mesurait l'âge du dernier fichier de `data/daily`, qui était
irréprochable. La panne s'était logée exactement dans son angle mort : entre
le commit et le déploiement.

Pour un outil dont la raison d'être est de dater les ruptures de publication
d'autrui, ne pas voir la sienne est le défaut à corriger en premier. La vigie
porte donc deux règles, parce qu'il y a deux façons de s'arrêter : produire, et
publier. La seconde se lit du dehors, comme un visiteur — elle interroge
`data/index.json` sur le site en ligne et compare le dernier jour servi à la
date du jour. Elle s'exécute même si la première a échoué, une collecte en
panne ne devant pas masquer une publication en panne.

Défaut corrigé au passage : `SLACK_WEBHOOK` était déclaré sur l'étape d'alerte
elle-même, et testé dans le `if` de cette même étape. C'est précisément le
piège que la tâche Supervision documentait déjà en toutes lettres — un `env`
défini sur un step n'est pas lisible dans le `if` de ce step. La condition
était donc toujours fausse : l'alerte Slack n'aurait pas été émise même si la
vigie avait vu la panne. Le webhook est remonté au niveau du job.
## 16/10/2026 — Panne de l'outil, du 10 au 16 octobre

### Décision 10 — Deux ancres de confiance, et une voie de repli

**Ce qui s'est passé.** Le service d'extraction de l'ANS ne sert plus le
fichier : depuis octobre 2026 il répond en **302 vers data.gouv.fr**. Notre
contexte TLS n'ancrait que la racine IGC-Santé, nécessaire au premier saut
et à lui seul ; le saut suivant, vers un hôte à autorité publique, échouait
donc en vérification de certificat. La sonde a cessé de fonctionner le
10 octobre et l'outil est resté aveugle six jours.

La chaîne MSSanté, elle, a publié normalement pendant toute la période.

**Ce qui a bien fonctionné.** La vigie a détecté la panne et a échoué chaque
jour, comme prévu. Le dispositif a signalé sa propre défaillance ; c'est la
remontée humaine qui a manqué, pas la détection.

**Ce qui est corrigé.** Le contexte TLS porte désormais **deux ancres** : le
magasin du système, pour les hôtes publics, et la racine IGC-Santé pour le
premier saut. Épingler une autorité privée n'était pas l'erreur — l'erreur
était de n'épingler qu'elle.

La sonde et le téléchargement ont en outre une **voie de repli** vers le
miroir, qui est la cible de la redirection de l'ANS. Le service de l'ANS
limite le débit et répond 429 ; un refus passager ne doit pas interrompre
la supervision. L'enregistrement note la voie empruntée.

**Un format qui a changé au passage.** Le nom de fichier porte toujours
l'horodatage de génération, mais le séparateur est devenu un tiret —
`…-202610161108.zip` au lieu de `…_202608261013.zip` — et la réponse finale
de data.gouv ne porte plus de nom dans `Content-Disposition` : l'horodatage
ne subsiste que dans l'URL finale.

**Ce que cet épisode dit de la décision 1.** Le choix du service de l'ANS
comme source reposait sur son caractère amont. Cet amont n'existe plus : la
distribution est passée à data.gouv, par décision de l'ANS lui-même. Router
par l'URL de l'ANS garde son sens — elle restera valable si la distribution
change encore — mais ce n'est plus une source indépendante du miroir, et le
contrôle croisé entre les deux a perdu son objet. À reprendre.

## 29/10/2026 — Le trou dans la série des retraits

### Décision 11 — La mémoire de l'outil est relue chaque jour

**Ce que la panne a coûté.** Chaque relevé compare l'extraction du jour à
l'état du dernier relevé réussi, quel que soit l'écart : un jour sans relevé
ne fait perdre aucun mouvement, ils sont comptés au relevé suivant. Cet état
vit dans le cache GitHub, qui évince toute entrée non consultée pendant sept
jours. La panne du 10 au 16 octobre a duré juste assez : l'état du 9 a été
évincé, le relevé du 16 est sorti indéterminé, et les retraits de la semaine
sont perdus. Ils ne sont pas récupérables : data.gouv ne conserve que la
version courante du fichier, et l'Internet Archive n'en a capturé aucune sur
la période.

**Ce qui est corrigé.** La vigie, qui tourne chaque jour indépendamment de la
collecte, relit désormais l'état de référence. Une relecture compte comme
une consultation : l'état ne peut plus être évincé tant que la vigie tourne,
et une panne de la collecte, quelle que soit sa durée, ne coûte plus que du
retard. La vigie échoue si aucun état n'existe.

**Ce que la page en dit.** La période perdue reste hachurée. Ses retraits y
sont estimés au rythme mesuré autour d'elle et tracés en pointillés,
distincts de la mesure, et la synthèse les présente sur une ligne à part.

## 25/11/2026 — Deuxième panne de l'outil, du 17 au 25 novembre

### Décision 12 — Le miroir d'abord, aucune liste fermée d'erreurs, et un ticket nominatif

**Ce qui s'est passé.** Le 17 novembre, le service d'extraction de l'ANS a
commencé à renégocier la connexion TLS après réception de la requête, pour
exiger un certificat client que l'outil n'a pas. Python lève alors une
`ssl.SSLError` brute — `urllib` ne l'enveloppe pas en `URLError`, contrairement
à une erreur pendant la poignée de main. La voie de repli vers data.gouv,
posée par la décision 10, n'attrapait qu'une liste fermée d'exceptions : celle-ci
l'a traversée, et la sonde a échoué cinq fois par jour pendant huit jours. Le
miroir data.gouv, lui, a été alimenté normalement tous les jours.

**Ce que coûte la panne.** Rien sur les mouvements : la vigie a gardé l'état de
référence en vie (décision 11), le relevé du 25 compare donc au 16 et compte
tout ce qui a bougé entre-temps. En revanche les jours du 17 au 24 n'ont pas de
relevé propre ; leur détail jour par jour est perdu, data.gouv ne conservant
que la version courante.

**Ce qui a de nouveau manqué : la remontée.** La vigie a sonné dès le 19 et
chaque jour ensuite. La décision 10 l'avait déjà écrit — « c'est la remontée
humaine qui a manqué, pas la détection » — sans que rien change : le webhook
Slack n'a jamais été posé, et le courriel générique de GitHub sur l'échec d'une
tâche planifiée se noie. C'est la vraie cause de la récidive.

**Ce qui est corrigé.**

1. **Le miroir d'abord.** Sonde et téléchargement interrogent data.gouv en
   premier, le service de l'ANS en second. L'ANS ne faisait plus que rediriger
   vers ce même miroir ; il exige désormais un certificat client. C'est le
   même fichier au même horodatage, par une voie de moins. Cela clôt la reprise
   de la décision 1 annoncée par la décision 10 : la source de contenu est
   data.gouv, le service de l'ANS n'est plus qu'une voie de secours.
2. **Aucune liste fermée.** Toute exception compte comme l'échec d'une voie et
   fait passer à la suivante ; si toutes tombent, l'erreur les cite toutes. On
   ne peut pas énumérer les façons de tomber d'un serveur tiers. La sonde a son
   propre délai de 60 s, sous le plafond de trois minutes de son job.
3. **Un ticket nominatif.** Supervision et Vigie se terminent par un job
   `alerte` qui ouvre un ticket GitHub mentionnant le propriétaire du dépôt au
   premier échec (étiquettes `panne-collecte` et `panne-vigie`), n'en ouvre
   jamais un second tant que le premier est ouvert, et le ferme seul au premier
   succès. Une mention produit une notification nominative ; un ticket ouvert
   reste visible tant que dure la panne. Supervision alerte dès le premier
   échec, sans attendre les 48 heures de la vigie.

**Complément du même jour — Tchap plutôt que Slack.** L'équipe n'utilise
plus Slack ; l'étape Slack de la vigie est retirée. Tchap n'offre pas de webhook
entrant : la voie documentée est un compte utilisateur dédié au robot, qui
poste par l'API client de Matrix (`.github/tchap.py`). Le ticket reste le canal
de référence, Tchap s'y ajoute. Un compte Tchap expire faute de renouvellement
périodique : la vigie vérifie donc chaque jour, sans rien poster, que le jeton
est valide et le robot membre du salon, et ouvre un ticket `panne-tchap`
sinon — pour que le canal d'alerte ne puisse pas, lui non plus, tomber en
silence. Le compte robot doit être distinct de celui du destinataire : Matrix
ne notifie pas ses propres messages.

## 21/12/2026 — Hébergement sur serveur

### Décision 13 — Une boucle sur un serveur plutôt que des tâches GitHub Actions

**Motif.** Les deux longues pannes d'octobre et de novembre venaient des
sources, pas de GitHub ; elles sont corrigées (décisions 10 et 12). Mais trois
fragilités tenaient bien à l'hébergement : des tâches planifiées cinq fois par
jour et exécutées une à trois fois, à des heures imprévisibles ; une mémoire
logée dans un cache qui s'évince au bout de sept jours (décision 11) ; une mise
en ligne par un tiers qui a déjà refusé de publier (décision 8).

**Ce qui change.** Deux conteneurs décrits par `compose.yml`. Le collecteur
(`serveur/boucle.py`) sonde la source toutes les heures et traite dans une
copie de travail, promue seulement après le garde-fou. Le site est servi en
fichiers statiques par nginx, qui ne voit que le dossier publié : la mémoire
et les secrets n'y sont jamais montés. Le code de collecte est inchangé.

**Changement de sel.** Le secret GitHub ne se relit pas ; le serveur a donc
son propre sel, et sa mémoire a été reconstruite depuis l'extraction du jour.

**Remontée humaine.** Alerte Tchap au troisième échec consécutif et au
rétablissement, plus un veilleur externe facultatif, seul capable de signaler
un serveur éteint. Les tickets GitHub disparaissent avec les tâches.

**Ce qu'on perd.** Les agrégats ne sont plus commités chaque jour : la
référence est sur le serveur, sauvegardée, et consultable sous `/data/`.

---

## Surprises sur les données

**Le miroir et la source ne servent pas le même emballage.** L'ANS livre bien l'archive `Extraction_Correspondance_MSSante_AAAAMMJJhhmm.zip` décrite au brief, 20 Mo, contenant un unique fichier texte de 89 Mo ; data.gouv sert ce même texte décompressé, sans horodatage dans le nom. Identité vérifiée au 26/08/2026, taille interne et nombre de lignes identiques des deux côtés : le miroir est un report strict.

**Le fichier ne porte aucune date.** Ni création, ni modification, ni identifiant technique de BAL : l'adresse est la seule clé. L'historique par domaine ne peut donc pas être reconstitué, il doit être observé. C'est le constat qui a fermé l'option « rattraper le passé ».

**Le calendrier, lui, était déjà connu.** L'API `activity` de data.gouv conserve 294 événements de publication depuis octobre 2025 : publication **quotidienne, 7 j/7, week-ends et jours fériés compris**, 95,7 % des jours. La période d'apprentissage sans alerte prévue au brief est devenue sans objet pour la couche 0, et l'état météo « hors calendrier » restera inutilisé — aucun jour n'est normalement non publié.

**Il n'y a pas de BAL applicative dans cette source.** Deux types seulement, `PER` et `ORG`. La restitution n'affichera que deux catégories, et la page méthode devra dire pourquoi.

**La couche 0 ne coûte plus de téléchargement.** Le nom de fichier renvoyé dans les en-têtes de l'ANS porte l'horodatage de génération : la fraîcheur se vérifie sans transférer un octet de contenu, et le traitement complet ne se déclenche que si cet horodatage a bougé.

**L'annuaire vivait pendant que l'extraction était morte.** Du 30 juillet au 8 août 2026, aucune extraction déposée, mais `Organization?_lastUpdated` retourne 98 176 sur la même fenêtre. Le découpage du bulletin météo en maillons distincts est validé sur un cas réel avant d'avoir été construit.

**La contraction ne vient pas des domaines qui ferment.** Entre le 11 juin et le 25 août : 25 756 créations pour 36 119 suppressions, soit un solde de −10 363 masquant 61 875 mouvements. Sur ces 36 119 suppressions, **1 633 seulement s'expliquent par la disparition d'un domaine** : 95 % surviennent à l'intérieur de domaines toujours actifs, très majoritairement sur des BAL organisationnelles (−12 857). Le solde net est donc doublement trompeur, et le calcul séparé des créations et des suppressions prescrit au §8 du brief se vérifie sur données réelles.
