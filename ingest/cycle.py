"""Un cycle de supervision, en deux commandes.

    python -m ingest.cycle sonde        couche 0, quelques kilo-octets
    python -m ingest.cycle traitement   cycle complet, 20 Mo

La sonde tourne toutes les quatre heures ; le traitement n'est déclenché
que si l'horodatage de génération a changé. En rythme nominal, cela fait
un traitement lourd par jour au lieu de cinq, et autant de charge en moins
sur les serveurs de l'ANS.

L'heure d'exécution n'est jamais l'horodatage de référence : c'est celui
du fichier source qui fait foi.
"""

import argparse
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

from ingest.agregat import agregat_quotidien, delai_diffusion, instantane_totaux
from ingest.etat import charger_etat, ecrire_etat
from ingest.parse import lire_extraction
from ingest.reconstitution import (
    calendrier_depuis_evenements,
    fusionner_calendriers,
    interruptions,
    telecharger_evenements,
)
from ingest.sources import (
    contexte_public,
    lignes_de_l_archive,
    sonder_datagouv,
    sonder_source,
    telecharger_archive,
)

RACINE = Path(__file__).resolve().parent.parent
DONNEES = Path(os.environ.get("MONITORING_DONNEES", RACINE / "data"))
DOSSIER_AGREGATS = DONNEES / "daily"
DOSSIER_INSTANTANES = DONNEES / "snapshots"
CHEMIN_CALENDRIER = DONNEES / "calendrier-publications.json"
CHEMIN_ETAT = Path(os.environ.get("MONITORING_ETAT", RACINE / ".cache" / "etat.bin"))


def sel():
    """Sel cryptographique, secret de dépôt. Jamais de valeur par défaut."""
    valeur = os.environ.get("MONITORING_SEL")
    if not valeur:
        raise SystemExit(
            "MONITORING_SEL est absent. Sans sel secret, une empreinte "
            "d'adresse professionnelle est réidentifiable par force brute."
        )
    return valeur.encode("utf-8")


def agregat_precedent(jour):
    """Le plus récent enregistrement quotidien antérieur à `jour`.

    Strictement antérieur : rejouer une journée déjà traitée comparerait
    sinon le fichier à sa propre empreinte, et la couche 1 conclurait à une
    republication à l'identique sur une chaîne parfaitement saine.
    """
    anterieurs = [c for c in sorted(DOSSIER_AGREGATS.glob("*.json"))
                  if c.stem < jour.isoformat()]
    return json.loads(anterieurs[-1].read_text()) if anterieurs else None


def sonde():
    """Couche 0 : la source produit-elle, et est-ce nouveau ?"""
    ans = sonder_source()
    connus = sorted(DOSSIER_AGREGATS.glob("*.json"))
    dernier = json.loads(connus[-1].read_text()) if connus else None
    connu = dernier["source_timestamp"] if dernier else None
    horodatage = ans.horodatage_generation.isoformat()

    return {
        "horodatage_generation": horodatage,
        "taille_archive": ans.taille_archive,
        "nom_fichier": ans.nom_fichier,
        "dernier_traite": connu,
        "traitement_requis": horodatage != connu,
    }


def etat_de_reference(jour, etat_charge):
    """L'état de la veille, ou None s'il n'y a rien à quoi comparer.

    Un état portant le jour traité vient d'un cycle rejoué sur la même
    source. Le comparer reviendrait à comparer l'observation à elle-même :
    zéro mouvement, et l'outil annoncerait « aucune adresse publiée » sans
    avoir rien mesuré. Mieux vaut une journée indéterminée qu'un chiffre faux.
    """
    if etat_charge is None:
        return None
    jour_de_l_etat, empreintes = etat_charge
    return None if jour_de_l_etat >= jour else empreintes


def doit_conserver_l_existant(jour, enregistrement):
    """Vrai si l'enregistrement déjà écrit vaut mieux que celui qu'on produit.

    Un cycle rejoué sur une source inchangée ne peut rien mesurer de plus :
    l'état de référence porte déjà cette journée. S'il écrasait le fichier,
    il détruirait la mesure du jour, irrécupérable — l'extraction de la
    veille n'existe plus ni chez l'ANS ni sur le miroir.
    """
    existant = DOSSIER_AGREGATS / f"{jour.isoformat()}.json"
    if not existant.exists() or enregistrement["statut"] != "indetermine":
        return False
    precedent = json.loads(existant.read_text())
    return (
        precedent.get("source_fingerprint") == enregistrement["source_fingerprint"]
        and precedent.get("statut") != "indetermine"
    )


def traitement():
    """Cycle complet : télécharger, lire, comparer, écrire."""
    ans = sonder_source()
    jour = ans.horodatage_generation.date()

    with tempfile.TemporaryDirectory() as travail:
        archive = telecharger_archive(Path(travail) / ans.nom_fichier)
        observation = lire_extraction(lignes_de_l_archive(archive), sel=sel())

    precedent = agregat_precedent(jour)
    enregistrement = agregat_quotidien(
        jour=jour,
        observation=observation,
        etat_veille=etat_de_reference(jour, charger_etat(CHEMIN_ETAT, sel=sel())),
        empreinte_veille=precedent["source_fingerprint"] if precedent else None,
        horodatage_source=ans.horodatage_generation,
        diffusion=_diffusion(ans),
    )

    DOSSIER_AGREGATS.mkdir(parents=True, exist_ok=True)
    destination = DOSSIER_AGREGATS / f"{jour.isoformat()}.json"
    conserve = doit_conserver_l_existant(jour, enregistrement)
    if not conserve:
        destination.write_text(
            json.dumps(enregistrement, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
        )

    instantane = _ecrire_instantane_si_necessaire(jour, observation, enregistrement)
    calendrier = _rafraichir_calendrier()

    CHEMIN_ETAT.parent.mkdir(parents=True, exist_ok=True)
    ecrire_etat(CHEMIN_ETAT, observation.empreintes_par_domaine, sel=sel(), jour=jour)

    return {
        "ecrit": str(destination.relative_to(DONNEES.parent)),
        "instantane": instantane,
        "statut": "conserve" if conserve else enregistrement["statut"],
        "calendrier": calendrier,
        "domaines_en_mouvement": len(enregistrement["domaines"]),
    }


def _rafraichir_calendrier():
    """Met à jour le calendrier de production depuis l'historique des dépôts.

    Sans ce rafraîchissement, la chronologie fige la dernière reconstitution
    et finit par annoncer « aucun fichier produit » les jours mêmes où
    l'outil mesure des publications — une page qui se contredit.

    Le calendrier est secondaire : son indisponibilité ne fait pas échouer
    le cycle, elle laisse simplement la version précédente en place.
    """
    try:
        nouveau = calendrier_depuis_evenements(telecharger_evenements(contexte_public()))
    except Exception as erreur:  # noqa: BLE001 - source secondaire
        return {"rafraichi": False, "motif": type(erreur).__name__}

    ancien = {}
    if CHEMIN_CALENDRIER.exists():
        ancien = json.loads(CHEMIN_CALENDRIER.read_text()).get("calendrier", {})
    fusion = fusionner_calendriers(ancien, nouveau)
    trous = interruptions(fusion)

    CHEMIN_CALENDRIER.write_text(json.dumps({
        "source": "https://www.data.gouv.fr/api/1/activity/ — dépôts du jeu "
                  "annuaire-sante-extraction-des-bal-mssante",
        "portee": "couche 0 uniquement : présence ou absence de publication, "
                  "sans volume ni ventilation par domaine",
        "reconstitue_le": date.today().isoformat(),
        "premier_jour": min(fusion), "dernier_jour": max(fusion),
        "jours_publies": len(fusion),
        "interruptions": [
            {"debut": d.isoformat(), "fin": f.isoformat(), "jours": (f - d).days + 1}
            for d, f in trous
        ],
        "calendrier": fusion,
    }, ensure_ascii=False, indent=1) + "\n")
    return {"rafraichi": True, "jours": len(fusion), "interruptions": len(trous)}


def _ecrire_instantane_si_necessaire(jour, observation, enregistrement):
    """Point de resynchronisation : un par mois, plus un à chaque journée
    indéterminée, où les écarts ne sont pas calculables."""
    DOSSIER_INSTANTANES.mkdir(parents=True, exist_ok=True)
    du_mois = sorted(DOSSIER_INSTANTANES.glob(f"{jour:%Y-%m}-*.json"))
    if du_mois and enregistrement["statut"] != "indetermine":
        return None
    chemin = DOSSIER_INSTANTANES / f"{jour.isoformat()}.json"
    chemin.write_text(
        json.dumps(instantane_totaux(observation), ensure_ascii=False, sort_keys=True) + "\n"
    )
    return str(chemin.relative_to(DONNEES.parent))


def _diffusion(ans):
    """Délai entre génération par l'ANS et dépôt sur data.gouv.

    Deuxième cellule du bulletin météo. Une indisponibilité du miroir ne
    doit pas faire échouer le cycle : le maillon est alors non mesuré, ce
    qui n'est pas la même chose que mesuré favorable.
    """
    try:
        miroir = sonder_datagouv()
    except Exception as erreur:  # noqa: BLE001 - le miroir est secondaire
        return {"mesure": False, "motif": type(erreur).__name__}
    return {
        "mesure": True,
        "genere_le": ans.horodatage_generation.isoformat(),
        "depose_le": miroir["depose_le"],
        "delai_secondes": delai_diffusion(ans.horodatage_generation, miroir["depose_le"]),
        "empreinte_miroir": miroir["empreinte_sha1"],
    }


def main(arguments=None):
    analyseur = argparse.ArgumentParser(description=__doc__)
    analyseur.add_argument("commande", choices=["sonde", "traitement"])
    choix = analyseur.parse_args(arguments)
    resultat = sonde() if choix.commande == "sonde" else traitement()
    json.dump(resultat, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
