import json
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
from immo_commun import selection as S  # noqa: E402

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


def vente(mid, date, surface, pieces, distance, prix_m2=10000, dependances=0, etage=None):
    v = {"id_mutation": mid, "date": date, "surface": surface, "pieces": pieces, "distance_m": distance,
         "prix_m2": prix_m2, "prix": prix_m2 * surface, "dependances": dependances, "adresse": f"{mid} rue de Test",
         "lat": LAT, "lon": LON}
    if etage is not None:
        v["etage"] = etage
    return v


class TestSelection(unittest.TestCase):
    """Choix des comparables : filtres, score, N meilleures, choix de l'expert. Sans réseau."""

    BIEN = {"type": "appartement", "surface": 60, "pieces": 3, "densite": "ville"}
    DV = "2026-01-01"

    def secteur(self):
        vs = [vente(f"V{i:02d}", f"2025-{1 + i % 12:02d}-10", 56 + i % 9, 3, 40 * i, 9500 + 50 * i) for i in range(1, 25)]
        vs += [vente("LOIN", "2025-06-01", 60, 3, 1900), vente("VIEILLE", "2021-03-01", 60, 3, 50),
               vente("GRANDE", "2025-06-01", 95, 3, 60), vente("STUDIO", "2025-06-01", 58, 1, 70),
               vente("CAVE", "2025-06-01", 60, 3, 80, dependances=1), vente("ABERR", "2025-06-01", 60, 3, 90, 2500)]
        return vs

    def choisir(self, **kw):
        return S.selectionner(self.secteur(), {**self.BIEN, **kw.pop("bien", {})}, S.config(nombre=(8, 12)),
                              rayon=1000, rayon_max=1000, date_valeur=self.DV, **kw)

    def test_n_meilleures_et_mediane_sur_la_selection(self):
        r = self.choisir()
        self.assertEqual(len(r["retenues"]), 12)
        scores = [v["score"] for v in r["retenues"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(all(v["motif"] for v in r["retenues"]), "chaque comparable dit pourquoi il est retenu")
        self.assertGreater(r["contexte"]["n"], len(r["retenues"]), "le marché large reste décrit")

    def test_chaque_vente_proche_ecartee_a_sa_raison(self):
        r = self.choisir()
        motifs = {e["id_mutation"]: e["motif"] for e in r["ecartees"]}
        self.assertIn("mois", motifs["VIEILLE"])
        self.assertIn("surface", motifs["GRANDE"])
        self.assertIn("pièces", motifs["STUDIO"])
        self.assertIn("dépendance", motifs["CAVE"])
        self.assertIn("aberrant", motifs["ABERR"])
        self.assertNotIn("LOIN", motifs, "hors du rayon : ni retenue ni listée")
        self.assertTrue(any("au-delà des 12" in m for m in motifs.values()))

    def test_bien_avec_cave_garde_les_ventes_avec_dependance(self):
        r = self.choisir(bien={"cave": 1})
        self.assertNotIn("dépendance", {e["id_mutation"]: e["motif"] for e in r["ecartees"]}.get("CAVE", ""))

    def test_deterministe(self):
        a, b = self.choisir(), self.choisir()
        self.assertEqual([v["id_mutation"] for v in a["retenues"]], [v["id_mutation"] for v in b["retenues"]])

    def test_exclusion_par_l_expert_et_remplacement(self):
        avant = self.choisir()
        premiere = avant["retenues"][0]["id_mutation"]
        r = self.choisir(choix={"exclure": {premiere: "vente entre apparentés"}}, motif_obligatoire=True)
        self.assertNotIn(premiere, [v["id_mutation"] for v in r["retenues"]])
        self.assertEqual(len(r["retenues"]), 12, "la suivante prend la place")
        e = next(e for e in r["ecartees"] if e["id_mutation"] == premiere)
        self.assertEqual(e["par"], "expert")
        self.assertIn("apparentés", e["motif"])

    def test_exclusion_sans_motif_refusee_en_expertise(self):
        with self.assertRaises(S.ChoixRefuse):
            self.choisir(choix={"exclure": ["V01"]}, motif_obligatoire=True)
        self.choisir(choix={"exclure": ["V01"]})  # admise hors expertise

    def test_inclusion_forcee(self):
        r = self.choisir(choix={"inclure": {"GRANDE": "même immeuble, même étage"}})
        g = next(v for v in r["retenues"] if v["id_mutation"] == "GRANDE")
        self.assertIn("incluse par l'expert", g["motif"])
        self.assertIn("aurait été écartée", g["motif"])
        self.assertEqual(len(r["retenues"]), 12)

    def test_identifiant_inconnu_refuse(self):
        with self.assertRaises(S.ChoixRefuse):
            self.choisir(choix={"exclure": {"XXX": "motif"}})

    def test_elargissement_note(self):
        vs = [vente(f"V{i}", "2025-05-01", 60, 3, 300 + 100 * i) for i in range(10)]
        r = S.selectionner(vs, self.BIEN, S.config(nombre=(8, 12)), rayon=500, rayon_max=2000, date_valeur=self.DV)
        self.assertGreaterEqual(len(r["retenues"]), 8)
        self.assertTrue(r["elargi"])
        self.assertIn("rayon", r["elargissements"][0])

    def test_etage_compte_seulement_s_il_est_connu(self):
        bien = {**self.BIEN, "etage": 3}
        cfg = S.config()
        etat = {"rayon": 1000, "anciennete": 24, "tolerance": 0.15}
        import datetime as dt
        dv = dt.date(2026, 1, 1)
        sans, det = S.score(vente("A", "2025-06-01", 60, 3, 100), bien, cfg, etat, dv)
        self.assertIsNone(det["etage"])
        meme, _ = S.score(vente("B", "2025-06-01", 60, 3, 100, etage=3), bien, cfg, etat, dv)
        loin, _ = S.score(vente("C", "2025-06-01", 60, 3, 100, etage=0), bien, cfg, etat, dv)
        self.assertGreater(meme, loin)

    def test_bareme_surcharge(self):
        cfg = S.config({"selection": {"nombre": {"valeur": {"min": 10, "max": 15}}}})
        self.assertEqual(cfg["nombre"]["valeur"], {"min": 10, "max": 15})
        self.assertEqual(cfg["poids"]["valeur"]["distance"], 0.35, "le reste garde ses défauts")
        self.assertEqual(S.verifier(cfg), [])

    def test_reselection_depuis_le_cache(self):
        tmp = tempfile.mkdtemp()
        cache = os.path.join(tmp, "comparables.json")
        fich = [fabriquer(os.path.join(tmp, "dvf.csv"))]
        bien = {"type": "appartement", "surface": 62, "pieces": 3, "lat": LAT, "lon": LON}
        a = D.obtenir(bien, "2026-01-01", cache, fich)
        ex = a["retenues"][0]["id_mutation"]
        os.remove(fich[0])  # plus aucune source : la re-sélection lit le cache
        b = D.obtenir(bien, "2026-01-01", cache, None, choix={"exclure": {ex: "test"}})
        self.assertNotIn(ex, [v["id_mutation"] for v in b["retenues"]])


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


class TestConfigurationIA(unittest.TestCase):
    def setUp(self):
        self.env = {k: os.environ.pop(k, None) for k in ("IMMO_LLM_API_KEY", "IMMO_LLM_URL", "IMMO_LLM_MODELE")}

    def tearDown(self):
        for k, v in self.env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_aucune_valeur_par_defaut(self):
        from immo_commun import extraction as X
        with self.assertRaises(X.ConfigurationManquante):
            X.configuration()
        os.environ["IMMO_LLM_API_KEY"] = "cle-de-test"
        with self.assertRaises(X.ConfigurationManquante) as e:
            X.configuration()
        self.assertIn("IMMO_LLM_URL", str(e.exception))
        os.environ.update(IMMO_LLM_URL="http://localhost:9/v1/chat/completions", IMMO_LLM_MODELE="modele-test")
        self.assertEqual(X.configuration()[2], "modele-test")

    def test_seules_les_variables_immo_sont_lues(self):
        import glob
        import re
        from immo_commun import extraction as X
        noms = set()
        for f in glob.glob(os.path.join(os.path.dirname(X.__file__), "*.py")):
            with open(f, encoding="utf-8") as fh:
                noms |= set(re.findall(r"environ(?:\.get\(|\[)\"([A-Z_]+)\"", fh.read()))
        self.assertTrue(noms, "au moins IMMO_LLM_API_KEY")
        self.assertEqual([n for n in noms if not n.startswith("IMMO_")], [], "aucune autre variable n'est lue")


NOTE = {"texte": "Les prix du secteur ont reculé de 2,1 % sur un an [1].\n\nLes délais de vente s'allongent [2].",
        "sources": [{"titre": "Note de conjoncture", "url": "https://exemple.org/a", "date": "2026-10"},
                    {"titre": "Baromètre des délais", "url": "https://exemple.org/b", "date": "2026-09"}]}


class TestEtudeMarche(unittest.TestCase):
    def setUp(self):
        self.env = {k: os.environ.pop(k, None) for k in ("IMMO_LLM_API_KEY", "IMMO_LLM_URL", "IMMO_LLM_MODELE",
                                                          "IMMO_LLM_OPTIONS")}

    def tearDown(self):
        for k, v in self.env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_note_valide(self):
        from immo_commun import marche as M
        self.assertEqual(M.valider(NOTE), [])
        r = M.rubrique(NOTE, "avm")
        self.assertEqual(r["titre"], "Le marché local")
        self.assertIn("https://exemple.org/a", r["blocs"][-2]["elements"][0])

    def test_refus_quand_une_source_manque(self):
        from immo_commun import marche as M
        sans_url = {**NOTE, "sources": [{"titre": "x", "date": "2026-10"}, NOTE["sources"][1]]}
        self.assertTrue(any("url" in e for e in M.valider(sans_url)))
        self.assertTrue(M.valider({**NOTE, "sources": []}))
        self.assertTrue(any("renvoi" in e for e in M.valider({**NOTE, "texte": "Hausse de 3 % sur un an."})))
        self.assertTrue(any("estime" in e for e in M.valider({**NOTE, "texte": "La valeur du bien serait de 500 000 € [1]."})))

    def test_fichier_absent_ou_refuse(self):
        from immo_commun import marche as M
        self.assertIsNone(M.charger(os.path.join(tempfile.mkdtemp(), "marche.json")))
        p = os.path.join(tempfile.mkdtemp(), "marche.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({**NOTE, "sources": []}, f)
        with self.assertRaises(ValueError):
            M.charger(p)

    def test_appel_simule_avec_options(self):
        from immo_commun import marche as M
        import io
        import urllib.request
        envoye = {}

        class Rep(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def faux(req, timeout=None):
            envoye.update(json.loads(req.data))
            return Rep(json.dumps({"choices": [{"message": {"content": json.dumps(NOTE)}}]}).encode())

        os.environ.update(IMMO_LLM_API_KEY="cle-de-test", IMMO_LLM_URL="http://localhost:9/v1/chat/completions",
                          IMMO_LLM_MODELE="modele-test", IMMO_LLM_OPTIONS='{"plugins": [{"id": "web"}]}')
        vrai, urllib.request.urlopen = urllib.request.urlopen, faux
        try:
            m = M.demander("renta", "Paris 11e")
        finally:
            urllib.request.urlopen = vrai
        self.assertEqual(m["sources"][0]["url"], "https://exemple.org/a")
        self.assertEqual(envoye["model"], "modele-test")
        self.assertEqual(envoye["plugins"], [{"id": "web"}], "les options du fournisseur passent telles quelles")
        self.assertIn("aucun loyer", envoye["messages"][0]["content"].lower())

    def test_sans_cle_rien_n_est_demande(self):
        from immo_commun import marche as M
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            M.main(["--skill", "avm", "--commune", "Lyon 3e", "--sortie", os.path.join(tempfile.mkdtemp(), "m.json")])
        self.assertIn("Aucune clé", out.getvalue())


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
