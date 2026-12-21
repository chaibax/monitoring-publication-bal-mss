"""Supervision en continu, hors GitHub Actions.

    python -m serveur.boucle          boucle sans fin, un cycle par heure
    python -m serveur.boucle unique   un seul cycle, code de sortie 0 ou 1

Un cycle : sonder la source, traiter si elle a bougé, contrôler, publier,
vérifier la fraîcheur, prévenir. Il remplace les tâches Supervision et Vigie.
Voir la décision 13 du journal.

Dossiers :

- /donnees/agregats        l'historique publié, seul exemplaire de référence
- /donnees/etat/etat.bin   les empreintes salées ; jamais servies par le site
- /publie                  ce que lit le visiteur, et rien d'autre
- /secrets                 `sel` ; facultatifs, `tchap-jeton`, `healthcheck-url`
"""

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

from ingest.garde_fou import verifier

RACINE = Path(__file__).resolve().parent.parent
DONNEES = Path(os.environ.get("BOUCLE_DONNEES", "/donnees"))
PUBLIE = Path(os.environ.get("BOUCLE_PUBLIE", "/publie"))
SECRETS = Path(os.environ.get("BOUCLE_SECRETS", "/secrets"))
INTERVALLE = int(os.environ.get("BOUCLE_INTERVALLE", "3600"))

SEUIL_ECHECS = 3
"""Échecs consécutifs avant d'alerter : un accroc passager de la source
n'est pas une panne, trois heures d'affilée en sont une."""

AGE_MAXIMAL = 2
"""Jours. Au-delà, l'outil ne produit ou ne publie plus."""


def journal(message):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}", flush=True)


def secret(nom):
    """Contenu d'un fichier secret, ou None s'il n'est pas posé."""
    try:
        return (SECRETS / nom).read_text().strip() or None
    except FileNotFoundError:
        return None


# --- Collecte ---------------------------------------------------------------

def commande_cycle(commande, donnees, etat, delai):
    """Lance `ingest.cycle` dans son propre processus, avec un plafond de durée."""
    execution = subprocess.run(
        [sys.executable, "-m", "ingest.cycle", commande],
        cwd=RACINE, capture_output=True, text=True, timeout=delai,
        env={**os.environ, "MONITORING_DONNEES": str(donnees),
             "MONITORING_ETAT": str(etat), "MONITORING_SEL": secret("sel") or ""},
    )
    if execution.returncode != 0:
        motif = execution.stderr.strip().splitlines()[-1:] or ["sans message"]
        raise RuntimeError(f"{commande} en échec : {motif[0]}")
    return json.loads(execution.stdout)


def collecter():
    """Sonde, puis traite dans une copie de travail si la source a bougé.

    Rien n'atteint les données de référence avant le garde-fou : un cycle
    interrompu ou refusé laisse tout en l'état, et le suivant recommence.
    """
    agregats, etat = DONNEES / "agregats", DONNEES / "etat" / "etat.bin"
    resultat = commande_cycle("sonde", agregats, etat, 180)
    if not resultat["traitement_requis"] and etat.exists():
        return f"source inchangée ({resultat['horodatage_generation']})"

    travail = DONNEES / "travail"
    shutil.rmtree(travail, ignore_errors=True)
    shutil.copytree(agregats, travail / "data")
    if etat.exists():
        shutil.copy2(etat, travail / "etat.bin")
    resultat = commande_cycle("traitement", travail / "data", travail / "etat.bin", 900)
    verifier(sorted((travail / "data").rglob("*.json")))

    # Les agrégats d'abord, la mémoire ensuite. Interrompu entre les deux, le
    # prochain relevé compare à un état plus ancien : aucun mouvement perdu.
    for fichier in sorted((travail / "data").rglob("*.json")):
        cible = agregats / fichier.relative_to(travail / "data")
        cible.parent.mkdir(parents=True, exist_ok=True)
        os.replace(fichier, cible)
    etat.parent.mkdir(parents=True, exist_ok=True)
    os.replace(travail / "etat.bin", etat)
    shutil.rmtree(travail, ignore_errors=True)
    return f"traité : {resultat['ecrit']} ({resultat['statut']})"


# --- Publication ------------------------------------------------------------

def ecrire(cible, contenu):
    """Écriture atomique : le site ne sert jamais un fichier à moitié écrit."""
    cible.parent.mkdir(parents=True, exist_ok=True)
    provisoire = cible.with_name(cible.name + ".tmp")
    provisoire.write_bytes(contenu)
    provisoire.chmod(0o644)
    os.replace(provisoire, cible)


def publier():
    """Même contenu que `web/build.sh`, l'index en dernier."""
    agregats = DONNEES / "agregats"
    ecrire(PUBLIE / "calendrier-publications.json",
           (agregats / "calendrier-publications.json").read_bytes())
    jours = sorted((agregats / "daily").glob("*.json"))
    for fichier in jours:
        ecrire(PUBLIE / "daily" / fichier.name, fichier.read_bytes())
    instantanes = sorted((agregats / "snapshots").glob("*.json"))
    if instantanes:
        ecrire(PUBLIE / "instantane.json", instantanes[-1].read_bytes())
    ecrire(PUBLIE / "index.json", json.dumps({
        "jours": [f.stem for f in jours],
        "instantane": "instantane.json" if instantanes else None,
    }).encode())


def verifier_fraicheur(aujourd_hui=None):
    """Mesure ce qui est publié, pas ce qui est collecté (décision 9)."""
    jours = json.loads((PUBLIE / "index.json").read_text())["jours"]
    if not jours:
        raise RuntimeError("le site ne sert aucun agrégat")
    age = ((aujourd_hui or date.today()) - date.fromisoformat(jours[-1])).days
    if age > AGE_MAXIMAL:
        raise RuntimeError(f"le site sert des données vieilles de {age} jours ({jours[-1]})")


# --- Remontée humaine -------------------------------------------------------

def tchap(*arguments):
    """Renvoie False si le canal est configuré mais ne répond pas."""
    jeton = secret("tchap-jeton")
    if not jeton:
        return True
    execution = subprocess.run(
        [sys.executable, str(RACINE / ".github" / "tchap.py"), *arguments],
        capture_output=True, text=True, timeout=90,
        env={**os.environ, "TCHAP_ACCESS_TOKEN": jeton},
    )
    if execution.returncode != 0:
        journal(f"Tchap : {execution.stderr.strip()[-300:]}")
    return execution.returncode == 0


def signaler_veilleur(suffixe=""):
    """Veilleur externe (healthchecks.io) : lui seul voit un serveur éteint."""
    url = secret("healthcheck-url")
    if not url:
        return
    try:
        urllib.request.urlopen(url + suffixe, timeout=15).close()
    except Exception as erreur:  # noqa: BLE001 - son silence est déjà une alerte
        journal(f"veilleur externe injoignable : {type(erreur).__name__}")


def alerter(erreurs):
    """Un message à l'ouverture de la panne, un au rétablissement, rien entre."""
    chemin = DONNEES / "etat" / "alerte.json"
    suivi = json.loads(chemin.read_text()) if chemin.exists() else {"echecs": 0, "ouverte": False}
    site = os.environ.get("SITE_PUBLIE", "")

    if erreurs:
        suivi["echecs"] += 1
        if suivi["echecs"] >= SEUIL_ECHECS:
            signaler_veilleur("/fail")
            if not suivi["ouverte"]:
                suivi["ouverte"] = tchap(
                    "envoyer",
                    f"🔴 Supervision BAL MSSanté — panne de l'outil, {suivi['echecs']} échecs "
                    f"de suite.\n{' | '.join(erreurs)[:500]}\nSite : {site}")
    else:
        signaler_veilleur()
        suivi["echecs"] = 0
        if suivi["ouverte"]:
            suivi["ouverte"] = not tchap(
                "envoyer", f"🟢 Supervision BAL MSSanté — rétabli.\nSite : {site}")
    ecrire(chemin, json.dumps(suivi).encode())


# --- Cycle ------------------------------------------------------------------

def cycle():
    """Chaque étape s'exécute même si la précédente a échoué."""
    erreurs = []
    for nom, etape in (("collecte", collecter), ("publication", publier),
                       ("fraîcheur", verifier_fraicheur)):
        try:
            journal(f"{nom} : {etape() or 'ok'}")
        except (Exception, SystemExit) as erreur:  # noqa: BLE001 - aucune liste fermée
            erreurs.append(f"{nom} : {erreur}")
            journal(f"ÉCHEC {erreurs[-1]}")
    if not tchap("verifier"):
        erreurs.append("canal Tchap hors service")
    alerter(erreurs)
    return not erreurs


def main(arguments):
    if arguments == ["unique"]:
        sys.exit(0 if cycle() else 1)
    while True:
        try:
            cycle()
        except Exception as erreur:  # noqa: BLE001 - la boucle ne s'arrête jamais
            journal(f"ÉCHEC inattendu : {type(erreur).__name__}: {erreur}")
        (DONNEES / "etat" / "battement").touch()
        time.sleep(INTERVALLE)


if __name__ == "__main__":
    main(sys.argv[1:])
