# Publication des BAL MSSanté dans l'Annuaire Santé — suivi quotidien

Observatoire automatisé de la chaîne de publication des boîtes aux lettres
MSSanté dans l'Annuaire Santé. Il détecte et date les ruptures, et distingue
une panne globale du système d'information d'une défaillance limitée à
certains domaines de messagerie.

**L'outil décrit ce qu'il observe. Il ne qualifie aucune responsabilité.**

## Ce qu'il publie

Pour chaque jour, le nombre d'adresses nouvellement publiées dans l'Annuaire
Santé, au niveau national et par domaine de messagerie. Des dénombrements,
pas des verdicts : un opérateur voit son propre chiffre, voit celui des
autres, et tire lui-même sa conclusion. C'est le point de comparaison qui
lui manque aujourd'hui.

Les seules qualifications affichées portent sur la chaîne nationale et ses
maillons, jamais sur un domaine pris isolément.

## Sources

| Source | Rôle | Accès |
|---|---|---|
| [Archive data.gouv.fr](https://www.data.gouv.fr/datasets/annuaire-sante-extraction-des-bal-mssante-format-zip) | contenu (voie principale depuis le 25/11/2026) | libre |
| [Extraction MSSanté de l'ANS](https://annuaire.sante.fr/web/site-pro/extractions-mss) | voie de secours ; redirige vers data.gouv | libre |
| [Miroir data.gouv.fr (texte)](https://www.data.gouv.fr/datasets/annuaire-sante-extraction-des-bal-mssante) | témoin du délai de diffusion | libre |
| [API FHIR Annuaire Santé](https://gateway.api.esante.gouv.fr/fhir/v2) | signal de vie de l'annuaire | clé publique gratuite |

Leur intérêt vient de leur indépendance : croiser deux sources localise le
maillon en cause. La méthode, les limites connues et les mesures qui ont
fondé les choix techniques sont dans [`docs/00-sources.md`](docs/00-sources.md) ;
les décisions et leurs motifs dans [`docs/journal.md`](docs/journal.md).

## Données personnelles

Les extractions contiennent des données relatives à des professionnels de
santé. Le principe de minimisation s'applique sans exception :

- aucun enregistrement nominatif n'est jamais conservé, seuls des agrégats ;
- les différences se calculent sur des **empreintes salées** des adresses,
  jamais sur les adresses ; le sel est un secret de dépôt ;
- ces empreintes vivent dans le cache d'exécution, jamais dans Git ;
- le grain minimal exposé est le **domaine de messagerie**.

## Exécution

```bash
export MONITORING_SEL="…"          # secret de dépôt, jamais de valeur par défaut
python -m ingest.cycle sonde       # couche 0, quelques kilo-octets
python -m ingest.cycle traitement  # cycle complet, 20 Mo
```

Tests : `python -m pytest`

## Hébergement sur serveur

`compose.yml` lance deux conteneurs : `web` (site statique) et `collecteur`
(un cycle par heure, voir `serveur/boucle.py`). Dossiers attendus sur l'hôte,
appartenant à l'utilisateur 1000 :

| Chemin | Contenu |
|---|---|
| `/srv/bal-mss/donnees/agregats` | copie initiale de `data/` |
| `/srv/bal-mss/donnees/etat` | mémoire de l'outil, à sauvegarder, jamais servie |
| `/srv/bal-mss/publie` | ce que sert le site |
| `/srv/bal-mss/secrets/sel` | sel des empreintes |
| `/srv/bal-mss/secrets/tchap-jeton` | facultatif, posé par `python3 .github/tchap-jeton.py --ssh HOTE` |
| `/srv/bal-mss/secrets/healthcheck-url` | facultatif, veilleur externe |

Variables facultatives : `SITE_PUBLIE`, `TCHAP_HOMESERVER`, `TCHAP_ROOM_ID`.

## Automatisation (GitHub Actions)

| Tâche | Cadence | Rôle |
|---|---|---|
| `Supervision` | 03:10, 07:10, 11:10, 15:10, 19:10 UTC | sonde les en-têtes, traite si la source a bougé, publie et déploie |
| `Vigie de l'outil` | 09:40 UTC | échoue si plus aucun agrégat depuis 48 h |

Chaque tâche se termine par un job `alerte` : au premier échec, il ouvre un
ticket GitHub qui mentionne le propriétaire du dépôt (étiquette
`panne-collecte` ou `panne-vigie`), et le ferme au premier succès. C'est ce
ticket, et non l'échec de la tâche, qui prévient quelqu'un. Si le canal Tchap
est configuré, chaque ouverture et fermeture y est aussi postée, et la vigie
vérifie chaque jour que le compte robot peut encore poster (ticket
`panne-tchap` sinon).

Secrets et variables attendus dans le dépôt :

| Nom | Type | Nécessaire à |
|---|---|---|
| `MONITORING_SEL` | secret | empreintes salées des adresses |
| `NETLIFY_AUTH_TOKEN` | secret | redéploiement du site |
| `NETLIFY_SITE_ID` | variable | redéploiement du site |
| `TCHAP_HOMESERVER` | variable, facultative | serveur Tchap du compte robot |
| `TCHAP_ROOM_ID` | variable, facultative | salon Tchap d'alerte (`!…:…`) |
| `TCHAP_ACCESS_TOKEN` | secret, facultatif | jeton du compte robot Tchap |

`TCHAP_ACCESS_TOKEN` et `TCHAP_HOMESERVER` se posent ensemble avec
`python3 .github/tchap-jeton.py`, lancé soi-même : le jeton affiché par Tchap
web est de courte durée et ne convient pas.

Sans `NETLIFY_AUTH_TOKEN`, les agrégats sont publiés dans Git mais le site
n'est pas redéployé ; la tâche le signale par un avertissement.

## Licence

Code sous licence MIT. Données sources sous
[Licence Ouverte v2](https://www.etalab.gouv.fr/licence-ouverte-open-licence/).
