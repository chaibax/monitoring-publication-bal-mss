import json
from datetime import date

import pytest

from serveur import boucle


@pytest.fixture
def lieux(tmp_path, monkeypatch):
    for nom in ("DONNEES", "PUBLIE", "SECRETS"):
        dossier = tmp_path / nom.lower()
        dossier.mkdir()
        monkeypatch.setattr(boucle, nom, dossier)
    agregats = tmp_path / "donnees" / "agregats"
    (agregats / "daily").mkdir(parents=True)
    (agregats / "snapshots").mkdir()
    (agregats / "calendrier-publications.json").write_text("{}")
    (agregats / "daily" / "2026-12-20.json").write_text('{"v": 1}')
    (agregats / "snapshots" / "2026-12-01.json").write_text("{}")
    (tmp_path / "donnees" / "etat").mkdir()
    (tmp_path / "donnees" / "etat" / "etat.bin").write_bytes(b"veille")
    return tmp_path


def faux_cycle(contenu, requis=True):
    def commande(nom, donnees, etat, delai):
        if nom == "sonde":
            return {"traitement_requis": requis, "horodatage_generation": "x"}
        (donnees / "daily" / "2026-12-21.json").write_text(contenu)
        etat.write_bytes(b"jour")
        return {"ecrit": "2026-12-21", "statut": "nominal"}
    return commande


def test_un_traitement_reussi_promeut_agregats_et_memoire(lieux, monkeypatch):
    monkeypatch.setattr(boucle, "commande_cycle", faux_cycle('{"v": 2}'))
    boucle.collecter()
    assert (boucle.DONNEES / "agregats/daily/2026-12-21.json").exists()
    assert (boucle.DONNEES / "etat/etat.bin").read_bytes() == b"jour"


def test_un_refus_du_garde_fou_ne_touche_a_rien(lieux, monkeypatch):
    monkeypatch.setattr(boucle, "commande_cycle", faux_cycle('{"v": "a.b@exemple.fr"}'))
    with pytest.raises(SystemExit):
        boucle.collecter()
    assert not (boucle.DONNEES / "agregats/daily/2026-12-21.json").exists()
    assert (boucle.DONNEES / "etat/etat.bin").read_bytes() == b"veille"


def test_source_inchangee_sans_memoire_declenche_un_traitement(lieux, monkeypatch):
    (boucle.DONNEES / "etat/etat.bin").unlink()
    monkeypatch.setattr(boucle, "commande_cycle", faux_cycle("{}", requis=False))
    boucle.collecter()
    assert (boucle.DONNEES / "etat/etat.bin").exists()


def test_publier_n_expose_que_les_agregats(lieux):
    boucle.publier()
    fichiers = {str(f.relative_to(boucle.PUBLIE)) for f in boucle.PUBLIE.rglob("*") if f.is_file()}
    assert fichiers == {"index.json", "calendrier-publications.json", "instantane.json",
                        "daily/2026-12-20.json"}
    assert json.loads((boucle.PUBLIE / "index.json").read_text())["jours"] == ["2026-12-20"]


def test_fraicheur(lieux):
    boucle.publier()
    boucle.verifier_fraicheur(date(2026, 12, 22))
    with pytest.raises(RuntimeError):
        boucle.verifier_fraicheur(date(2026, 12, 23))


def test_alerte_une_fois_au_troisieme_echec_puis_au_retablissement(lieux, monkeypatch):
    envois = []
    monkeypatch.setattr(boucle, "tchap", lambda *a: envois.append(a[1][0]) or True)
    for _ in range(5):
        boucle.alerter(["collecte : x"])
    assert envois == ["🔴"]
    boucle.alerter([])
    boucle.alerter([])
    assert envois == ["🔴", "🟢"]


def test_un_echec_de_collecte_n_empeche_pas_de_publier(lieux, monkeypatch):
    def tombe(*_):
        raise RuntimeError("source injoignable")
    monkeypatch.setattr(boucle, "commande_cycle", tombe)
    assert boucle.cycle() is False
    assert (boucle.PUBLIE / "index.json").exists()
