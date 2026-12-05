"""Parité à l'euro avec le moteur de l'application Expertisia.

Trois bancs, tous figés (horloge comprise) :
- les 30 dossiers du banc de l'application (`tests/moteur-reference.json` du dépôt de l'appli,
  témoin 541 935) : entrées et sorties du moteur JavaScript, relues ici ;
- le dossier du 10 rue Oberkampf, tel que l'application l'a calculé : moteur, curseurs de
  décote, valeur retenue finale ;
- le choix des ventes sur les lignes DVF de ce même secteur : la route de la base interne, puis
  le filtre et le plafond de l'écran, comparés à la sortie du code JavaScript sur les mêmes lignes.
"""
import json
import os
import sys
import unittest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(ICI), "expertisia", "scripts"))

from moteur_app import calculer_expertise  # noqa: E402
from moteur_app import selection as S  # noqa: E402
from moteur_app import pont as PONT  # noqa: E402
from moteur_app.decotes import appliquer_grille  # noqa: E402
from moteur_app.js import date_parse  # noqa: E402

BANC = os.path.join(ICI, "moteur_app")
CHAMPS = ["valeurRetenue", "fourchetteBas", "fourchetteHaut", "comparaison", "capitalisation", "crn",
          "decoteOccupation", "decoteJuridique", "coefFinalite", "surfaceUtilePonderee", "poidsDetail"]
DETAILS = ["detailComp", "detailCap", "detailCRN", "impacts", "fiabiliteDetails", "scores", "valeurLibreTheorique",
           "annexesBrutes", "annexesDetail", "deductions", "profilPonderation", "methodes", "scoreFiabilite", "dvfMed"]


def _charger(nom):
    with open(os.path.join(BANC, nom), encoding="utf-8") as f:
        return json.load(f)


def _n(x):
    """JavaScript n'a qu'un type de nombre : 0 et 0.0 sont la même valeur."""
    if isinstance(x, float) and x.is_integer():
        return int(x)
    if isinstance(x, dict):
        return {k: _n(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_n(v) for v in x]
    return x


def _copie(x):
    return json.loads(json.dumps(x))


class BancTrenteDossiers(unittest.TestCase):
    def test_trente_dossiers_a_l_euro(self):
        banc = _charger("banc-30-dossiers.json")
        now = date_parse(banc["horloge"])
        self.assertEqual(len(banc["cas"]), 30)
        for nom, c in banc["cas"].items():
            with self.subTest(dossier=nom):
                r = calculer_expertise(_copie(c["entree"]), now)
                for k in CHAMPS:
                    self.assertEqual(_n(r.get(k)), _n(c["sortie"].get(k)), k)
                for k in DETAILS:
                    if k in c["sortie"]:
                        self.assertEqual(_n(r.get(k)), _n(c["sortie"][k]), k)

    def test_temoin_541935(self):
        banc = _charger("banc-30-dossiers.json")
        now = date_parse(banc["horloge"])
        temoins = [n for n, c in banc["cas"].items() if c["sortie"].get("valeurRetenue") == 541935]
        self.assertTrue(temoins)
        self.assertEqual(calculer_expertise(_copie(banc["cas"][temoins[0]]["entree"]), now)["valeurRetenue"], 541935)


class Oberkampf(unittest.TestCase):
    def test_moteur_grille_et_valeur_finale(self):
        d = _charger("oberkampf.json")
        now = date_parse(d["horloge"])
        r = calculer_expertise(_copie(d["entree"]), now)
        self.assertEqual(r["valeurRetenue"], d["attendu"]["valeur_moteur"])           # 723 555
        self.assertEqual(r["fourchetteBas"], d["attendu"]["fourchette_bas"])
        self.assertEqual(r["fourchetteHaut"], d["attendu"]["fourchette_haut"])
        g = appliquer_grille(d["entree"], r, now)
        self.assertEqual(g["valeurs"], d["attendu"]["decotes"])                       # curseurs de l'appli
        self.assertEqual(g["valeurFinale"], d["attendu"]["valeur_finale"])            # 595 233


class PontDossier(unittest.TestCase):
    """Le dossier d'exemple du skill, passé par le pont, remplit le formulaire comme l'expert l'a fait
    dans l'application : avec l'état et les ventes figés, la valeur finale est la même, à l'euro."""

    def test_dossier_exemple_donne_la_valeur_de_l_appli(self):
        d = _charger("oberkampf.json")
        now = date_parse(d["horloge"])
        with open(os.path.join(os.path.dirname(ICI), "expertisia", "exemples", "dossier-exemple.json"), encoding="utf-8") as f:
            dos = json.load(f)
        bien = dict(dos["bien"], environnement="boulevard")   # suggéré par les nuisances relevées à l'adresse
        f_ = PONT.champs(dos, bien, dos["mission"]["date_valeur"])
        self.assertEqual({k: v for k, v in f_.items() if str(v) != str(d["entree"]["f"].get(k, ""))}, {})
        entree = dict(_copie(d["entree"]), f=f_)
        r = calculer_expertise(_copie(entree), now)
        self.assertEqual(appliquer_grille(entree, r, now)["valeurFinale"], d["attendu"]["valeur_finale"])

    def test_suggestion_environnement(self):
        self.assertEqual(PONT.environnement([{"cat": "ICPE", "severity": "medium"}]), "boulevard")
        self.assertEqual(PONT.environnement([{"cat": "Voie ferrée", "severity": "high"}]), "voie_ferree")
        self.assertEqual(PONT.environnement([{"cat": "Bars", "severity": "low"}]), "rue_calme")


class ChoixDesVentes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = _charger("selection-oberkampf.json")
        cls.now = date_parse(cls.d["horloge"])

    def test_route_base_interne(self):
        b = self.d["bien"]
        out, _ec = S.ventes_rayon(self.d["lignes_base"], b["lat"], b["lon"], b["type"], b["surface"], self.now)
        self.assertEqual(out, self.d["attendu_route"])

    def test_filtre_iris_score_plafond(self):
        b, att = self.d["bien"], self.d["attendu_ecran"]
        iris = S.iris_autour(b["lat"], b["lon"], self.d["iris"])
        self.assertEqual(iris["sujet"], att["sujet"])
        self.assertEqual(sorted(iris["voisins"]), att["voisins"])
        arr = _copie(self.d["attendu_route"])
        for i, c in enumerate(arr):
            c["_key"] = f"{c['datemut']}|{c['valeurfonc']}|{c['sbati']}|{c.get('l_adresse') or i}"
            c["_selected"] = True
        S.filtrer(arr, b["surface"], {"expBienType": b["type"]}, iris, self.now)
        out, meta = S.plafonner(arr, b["surface"], b["type"] != "maison", iris, self.now)
        self.assertEqual(meta["total"], att["total"])
        cles = ["_key", "_selected", "_compScore", "_iris", "_exclReasons", "_exclByRelevance", "_distanceM"]
        self.assertEqual([{k: c.get(k) for k in cles} for c in out],
                         [{k: c.get(k) for k in cles} for c in att["comparables"]])
        self.assertEqual(sum(1 for c in out if c["_selected"]), 12)


if __name__ == "__main__":
    unittest.main()
