import json
import os
import subprocess
import sys
import tempfile
import unittest

ICI = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(ICI), "expertisia")
sys.path.insert(0, ICI)
from fixtures import LAT, LON, fabriquer  # noqa: E402


def lancer(dossier):
    tmp = tempfile.mkdtemp()
    dossier.setdefault("dvf_csv", [fabriquer(os.path.join(tmp, "dvf.csv"))])
    p = os.path.join(tmp, "dossier.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(dossier, f)
    r = subprocess.run([sys.executable, os.path.join(SKILL, "scripts", "expertise.py"), p, "--sortie", os.path.join(tmp, "s")],
                       capture_output=True, text=True)
    res = None
    if r.returncode == 0:
        with open(os.path.join(tmp, "s", "resultat.json"), encoding="utf-8") as f:
            res = json.load(f)
        with open(os.path.join(tmp, "s", "comparables.json"), encoding="utf-8") as f:
            res["_comparables"] = json.load(f)
    return r, res


def base(**bien):
    b = {"adresse": "1 rue de Test, 75011 Paris", "type": "appartement", "surface": 62, "pieces": 3, "etage": 2,
         "etages_total": 5, "ascenseur": True, "etat": "bon", "dpe": "D", "lat": LAT, "lon": LON, "code_commune": "75111"}
    b.update(bien)
    return {"mission": {"finalite": "vente", "date_valeur": "2026-01-15", "visite": "complete"}, "bien": b}


class TestExpertise(unittest.TestCase):
    def test_deterministe(self):
        _, a = lancer(base())
        _, b = lancer(base())
        self.assertEqual(a["valeur_retenue"], b["valeur_retenue"])

    def test_bien_de_reference_proche_de_la_mediane(self):
        _, r = lancer(base())
        self.assertAlmostEqual(r["valeur_retenue"] / 62, r["prix_m2_base"], delta=r["prix_m2_base"] * 0.02)

    def test_occupe_inferieur_a_libre(self):
        _, libre = lancer(base())
        _, loue = lancer(base(occupation="loue", loyer_annuel_hc=20000, loyer_marche_m2_mensuel=30))
        self.assertLess(loue["valeur_retenue"], libre["valeur_retenue"])

    def test_decote_sans_justification_refusee(self):
        d = base()
        d["decotes"] = {"bruit": -0.05}
        r, _ = lancer(d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("justification", r.stderr)

    def test_non_cumul(self):
        d = base()
        d["decotes"] = {"luminosite": {"valeur": -0.10, "justification": "sombre"},
                        "exposition": {"valeur": -0.04, "justification": "nord"}}
        _, r = lancer(d)
        self.assertAlmostEqual(r["coef_decotes"], 1 - 0.10 - 0.02, places=4)

    def test_nue_propriete_art_669(self):
        d = base()
        d["droit"] = {"type": "nue_propriete", "age_usufruitier": 72}
        _, np_ = lancer(d)
        self.assertEqual(np_["ratio_droit"], 0.70)

    def test_finalite_fiscale_ventes_anterieures(self):
        d = base()
        d["mission"].update(finalite="succession", date_valeur="2024-01-01")
        _, r = lancer(d)
        self.assertTrue(all(c["date"] <= "2024-01-01" for c in r["_comparables"]["retenues"]))


if __name__ == "__main__":
    unittest.main()
