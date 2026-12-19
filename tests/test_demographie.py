import os
import sys
import unittest
from unittest import mock

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("IMMO_SCRIPTS", os.path.join(ICI, "..")))

from immo_commun import donnees as DP  # noqa: E402


def _obs(an, dim, cle, v):
    return {"dimensions": {"TIME_PERIOD": str(an), dim: cle}, "measures": {"OBS_VALUE_NIVEAU": {"value": v}}}


AGE = {"observations": [_obs(a, "AGE", k, v) for a, k, v in [
    (2017, "_T", 1000), (2017, "Y_LT20", 200), (2017, "Y_GE65", 190),
    (2023, "_T", 950), (2023, "Y_LT20", 170), (2023, "Y_GE65", 210)]]}
SH = {"observations": [_obs(a, "RP_MEASURE", k, v) for a, k, v in [
    (2017, "POP", 1000), (2023, "POP", 950), (2023, "BRTH", 60), (2023, "DEATH", 80)]]}


class TestDemographie(unittest.TestCase):
    def test_lecture(self):
        self.assertEqual(DP.lire_dynamique(110, -0.01)[0], "fragile")
        self.assertEqual(DP.lire_dynamique(80, -0.01)[0], "en déclin")
        self.assertEqual(DP.lire_dynamique(110, 0.0)[0], "vieillissante")
        self.assertEqual(DP.lire_dynamique(70, 0.01)[0], "dynamique")
        self.assertEqual(DP.lire_dynamique(70, 0.0)[0], "stable")
        self.assertEqual(DP.lire_dynamique(None, 0.0)[0], "inconnue")

    def test_calcul(self):
        with mock.patch.object(DP, "_get", side_effect=lambda url, **k: AGE if "POPULATION_PRINC" in url else SH):
            r = DP.demographie("12345")
        d = r["detail"]
        self.assertEqual((r["valeur"], d["indice_vieillissement"], d["indice_vieillissement_ref"]), ("fragile", 124, 95))
        # −50 habitants dont −20 de solde naturel → −30 de solde migratoire, sur 6 ans et 975 habitants en moyenne
        self.assertAlmostEqual(d["solde_naturel_an_pct"], round(-20 / 975 / 6 * 100, 2))
        self.assertAlmostEqual(d["solde_migratoire_an_pct"], round(-30 / 975 / 6 * 100, 2))
        self.assertIn("fragile", DP.texte("demographie", r))

    def test_profils(self):
        for p in DP.PROFILS.values():
            self.assertIn("demographie", p)


if __name__ == "__main__":
    unittest.main()
