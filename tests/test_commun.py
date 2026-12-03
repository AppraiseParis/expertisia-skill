import os
import sys
import tempfile
import unittest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.environ.get("IMMO_SCRIPTS", os.path.join(ICI, "..")))

from fixtures import LAT, LON, fabriquer  # noqa: E402
from immo_commun import bareme as B  # noqa: E402
from immo_commun import dvf as D  # noqa: E402
from immo_commun import rapport as R  # noqa: E402

BAREME = {
    "criteres": {"vue": {"defaut": "std", "options": {
        "std": {"coef": 1.0, "plage": [1.0, 1.0], "justification": "réf", "source": "réf"},
        "deg": {"coef": 1.05, "plage": [1.02, 1.10], "justification": "dégagée", "source": "test"}}}},
    "parametres": {},
}


class TestDvf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.lignes = D.lire_csv([fabriquer(os.path.join(cls.tmp, "dvf.csv"))])

    def test_recomposition(self):
        v = D.recomposer(self.lignes, "appartement")
        ids = {x["id_mutation"] for x in v}
        self.assertNotIn("MULTI", ids, "une vente de deux logements ne se partage pas")
        self.assertEqual(len([x for x in v if x["id_mutation"] == "M0"]), 1, "une mutation = une vente")

    def test_prix_bas_ecarte_et_liste(self):
        c = D.comparables(self.lignes, "appartement", LAT, LON, 500, 62, date_valeur="2026-01-01")
        self.assertIn("BAS", {e["id_mutation"] for e in c["ecartees"]})
        self.assertNotIn("BAS", {e["id_mutation"] for e in c["retenues"]})

    def test_tendance(self):
        v = D.recomposer(self.lignes, "appartement")
        t = D.tendance_annuelle([x for x in v if x["id_mutation"] != "BAS"])
        self.assertAlmostEqual(t, -0.027, delta=0.03)

    def test_anterieures(self):
        c = D.comparables(self.lignes, "appartement", LAT, LON, 500, 62, date_valeur="2023-12-31",
                          anterieures_seulement=True)
        self.assertTrue(all(x["date"] <= "2023-12-31" for x in c["retenues"]))


class TestDvfEnLigne(unittest.TestCase):
    """Interrogation de l'API tabulaire, simulée : aucun appel réseau dans les tests."""

    def setUp(self):
        self.lignes = D.lire_csv([fabriquer(os.path.join(tempfile.mkdtemp(), "dvf.csv"))])
        self.urls = []
        self._get, self._ress = D._get_json, D.ressources_par_annee

        def faux_get(url, **_):
            self.urls.append(url)
            page = int(url.split("page=")[1].split("&")[0])
            return {"data": self.lignes[(page - 1) * 30: page * 30], "meta": {"total": len(self.lignes)}}

        D._get_json = faux_get
        D.ressources_par_annee = lambda: {2025: ["RID"]}
        D.PAR_PAGE = 30

    def tearDown(self):
        D._get_json, D.ressources_par_annee, D.PAR_PAGE = self._get, self._ress, 200

    def test_carre_autour_du_bien_et_pagination(self):
        lignes = D.charger(annees=[2024, 2025], lat=LAT, lon=LON, rayon=500)
        self.assertEqual(len(lignes), len(self.lignes), "toutes les pages sont lues")
        self.assertTrue(all("latitude__greater" in u and "nature_mutation__exact=Vente" in u for u in self.urls))
        self.assertTrue(all("RID" in u for u in self.urls), "2024 absent du catalogue : ignoré")

    def test_rechercher(self):
        c = D.rechercher("appartement", LAT, LON, [2025], 500, surface=62, date_valeur="2026-01-01")
        self.assertGreater(len(c["retenues"]), 0)
        self.assertIn("BAS", {e["id_mutation"] for e in c["ecartees"]})

    def test_carre(self):
        a, b, c, d = D.carre(48.86, 2.37, 1000)
        self.assertAlmostEqual(D.distance_m(a, 2.37, b, 2.37), 2000, delta=5)
        self.assertAlmostEqual(D.distance_m(48.86, c, 48.86, d), 2000, delta=5)


class TestLectureMcp(unittest.TestCase):
    def test_reponse_texte_du_mcp(self):
        lignes = D.lire_csv([fabriquer(os.path.join(tempfile.mkdtemp(), "dvf.csv"))])
        texte = "Querying resource: DVF 2025\n\nData (%d rows):\n" % len(lignes)
        for i, l in enumerate(lignes, 1):
            texte += f"  Row {i}:\n" + "".join(f"    {k}: {v}\n" for k, v in l.items())
        texte += "\n📄 More data available. Use page=2 to see the next page.\n"
        chemin = os.path.join(tempfile.mkdtemp(), "dvf-2025-p1.txt")
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(texte)
        relues = D.lire([chemin])
        self.assertEqual(len(relues), len(lignes))
        self.assertEqual(D.recomposer(relues, "appartement"), D.recomposer(lignes, "appartement"))


class TestBareme(unittest.TestCase):
    def test_hors_plage_sans_justification(self):
        with self.assertRaises(B.HorsPlage):
            B.appliquer(BAREME, {"vue": "deg"}, {"vue": 1.2})

    def test_hors_plage_justifie(self):
        k, l = B.appliquer(BAREME, {"vue": "deg"}, {"vue": {"coef": 1.2, "justification": "vue sur la mer"}})
        self.assertEqual(k, 1.2)
        self.assertEqual(l[0]["justification"], "vue sur la mer")

    def test_verifier(self):
        mauvais = {"criteres": {"x": {"defaut": "a", "options": {"a": {"coef": 2, "plage": [0, 1]}}}}}
        self.assertTrue(len(B.verifier(mauvais)) >= 2)


class TestExtraction(unittest.TestCase):
    def test_citation_retrouvee_sur_la_bonne_page(self):
        from immo_commun import extraction as X
        pieces = [{"doc": "carrez.pdf", "texte": "[[page 1]]\nIntro\n[[page 2]]\nsuperficie privative de 62,40 m²"}]
        r = X.verifier_citations({"_sources": {"surface": {"doc": "carrez.pdf", "page": 1, "citation": "Superficie privative de 62,40 m2"},
                                               "dpe": {"doc": "carrez.pdf", "page": 1, "citation": "classe B"}}}, pieces)
        self.assertTrue(r["_sources"]["surface"]["verifiee"])
        self.assertEqual(r["_sources"]["surface"]["page"], 2, "c'est la page retrouvée qui fait foi")
        self.assertEqual(r["_sources"]["dpe"]["statut"], "non vérifiée")

    def test_consigne_interdit_estimation(self):
        from immo_commun import extraction as X
        c = X.consigne({"champs": {"surface": {"libelle": "Surface", "type": "nombre"}}})
        self.assertIn("Interdits : estimer une valeur", c)


class TestRapport(unittest.TestCase):
    def test_pdf_xlsx(self):
        tmp = tempfile.mkdtemp()
        rap = {"titre": "Test", "valeur": {"retenue": 100000, "bas": 92000, "haut": 108000},
               "sections": {"a": {"titre": "A", "blocs": [{"type": "texte", "texte": "Bonjour − test"},
                                                         {"type": "tableau", "colonnes": ["x"], "lignes": [["1"]]}]}}}
        modele = {"sections": [{"id": "b", "titre": "B", "fixe": ["Réserve recopiée"]}]}
        R.pdf(rap, modele, {"nom": "Cabinet"}, os.path.join(tmp, "r.pdf"))
        R.xlsx(rap, modele, {"nom": "Cabinet"}, os.path.join(tmp, "r.xlsx"))
        self.assertGreater(os.path.getsize(os.path.join(tmp, "r.pdf")), 1000)
        ordre = [s["id"] for s in R.ordonner(rap, modele)]
        self.assertEqual(ordre, ["b", "a"], "une rubrique hors modèle est ajoutée, jamais perdue")


if __name__ == "__main__":
    unittest.main()
