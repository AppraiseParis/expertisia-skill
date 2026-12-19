import os
import sys
import unittest
from unittest import mock

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("IMMO_SCRIPTS", os.path.join(ICI, "..")))

from immo_commun import donnees as DP  # noqa: E402
from immo_commun import secteur as SE  # noqa: E402


def _o(an, v, **dim):
    return {"dimensions": {"TIME_PERIOD": str(an), **dim}, "measures": {"OBS_VALUE_NIVEAU": {"value": v}}}


T = dict(CARS="_T", BUILD_END="_T", NRG_SRC="_T", TDW="_T", CARPARK="_T", NOR="_T", L_STAY="_T", RP_MEASURE="DWELLINGS")
LOG = {"observations": [_o(2023, 1000, TSH="_T", OCS="_T", **T), _o(2023, 850, TSH="_T", OCS="DW_MAIN", **T),
                        _o(2023, 120, TSH="_T", OCS="DW_VAC", **T), _o(2023, 300, TSH="100", OCS="DW_MAIN", **T),
                        _o(2023, 540, TSH="200", OCS="DW_MAIN", **T), _o(2023, 340, TSH="221", OCS="DW_MAIN", **T)]}
E15 = dict(SEX="_T", EDUC="_T", AGE="Y15T64", RP_MEASURE="POP")
EMP = {"observations": [_o(2023, 1000, EMPSTA_ENQ="_T", **E15), _o(2023, 700, EMPSTA_ENQ="1T2", **E15),
                        _o(2023, 119, EMPSTA_ENQ="2", **E15), _o(2023, 581, EMPSTA_ENQ="1", **E15)]}
FIL = {"observations": [_o(2023, 18130, FILOSOFI_MEASURE="MED_SL"), _o(2023, 38.6, FILOSOFI_MEASURE="PR_MD60")]}


def _faux_get(url, **_):
    return LOG if "LOGEMENT" in url else EMP if "EMPLOI" in url else FIL


class TestSecteur(unittest.TestCase):
    def test_regles(self):
        self.assertEqual(SE.note_chomage(None), 1)
        self.assertEqual(SE.note_chomage(0.09), 2)
        self.assertEqual(SE.note_chomage(0.183), -1)
        self.assertEqual(SE.note_vacance(0.079), 0)
        self.assertEqual(SE.note_vacance(0.12), -1)
        self.assertEqual(SE.note_vacance(0.13), -2)
        self.assertEqual(SE.note_hlm(0.386), 1)
        self.assertEqual(SE.note_age(108, "fragile"), -2)

    def test_portrait_et_note(self):
        with mock.patch.object(DP, "_get", side_effect=_faux_get):
            r = DP.portrait("93066")
        self.assertEqual(r["etat"], "ok")
        d = r["detail"]
        self.assertEqual(d["chomage_pct"], 17.0)
        self.assertEqual(d["vacance_pct"], 12.0)
        self.assertEqual(d["locataires_hlm_pct"], 40.0)
        self.assertEqual(d["revenu_median"], 18130)
        n = SE.note({"portrait": r})
        self.assertEqual(n["titre"], "Note de secteur renta.immo")
        pts = {l[0]: l[2] for l in n["lignes"]}
        self.assertEqual(pts["Chômage déclaré au recensement"], -1)
        self.assertEqual(pts["Logements vacants (recensement)"], -1)
        self.assertEqual(n["max"], 7)
        self.assertIn("renta.immo", SE.html(n))
        self.assertIn("ne pas recalculer", SE.contexte(n))
        self.assertEqual(SE.rubrique(n)["titre"], "Note de secteur renta.immo")

    def test_sans_donnees(self):
        self.assertIsNone(SE.note({}))


if __name__ == "__main__":
    unittest.main()
