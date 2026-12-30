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
from immo_commun import donnees as DP  # noqa: E402
from immo_commun import dvf as D  # noqa: E402
from immo_commun import rapport as R  # noqa: E402
from immo_commun import rapport_html as H  # noqa: E402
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


class Reseau:
    """Remplace DP._get : la réponse dépend d'un motif de l'URL. Aucun appel réseau réel."""

    def __init__(self, routes):
        self.routes, self.appels = routes, []

    def __call__(self, url, texte=False, timeout=30):
        self.appels.append(url)
        for motif, rep in self.routes:
            if motif in url:
                if isinstance(rep, Exception):
                    raise rep
                return rep(url) if callable(rep) else rep
        return {"data": []} if not texte else ""


class TestDonneesPubliques(unittest.TestCase):
    def setUp(self):
        self._get, self._zon = DP._get, DP._zonages

    def tearDown(self):
        DP._get, DP._zonages = self._get, self._zon

    def brancher(self, routes):
        DP._get = Reseau(routes)
        return DP._get

    def test_taxe_fonciere_arrondissement_puis_commune(self):
        r = self.brancher([("75056", {"data": [{"Taux_Global_TFB": "20,5", "EXERCICE": 2024, "LIBCOM": "PARIS"},
                                               {"Taux_Global_TFB": "21,21", "EXERCICE": 2025, "LIBCOM": "PARIS"}]})])
        t = DP.taxe_fonciere("75111")
        self.assertEqual((t["etat"], t["valeur"], t["millesime"]), ("ok", 21.21, "exercice 2025"))
        self.assertEqual(len(r.appels), 2)  # 75111 d'abord, puis 75056
        for k in ("source", "url", "millesime", "consulte_le"):
            self.assertTrue(t[k])

    def test_estimation_taxe_fonciere(self):
        self.assertEqual(DP.estimer_taxe_fonciere(20.0, 50, "appartement", {"appartement": 150, "maison": 130}), 750)
        self.assertEqual(DP.estimer_taxe_fonciere(20.0, 100, "maison", {"appartement": 150, "maison": 130, "abattement": 0.5}), 1300)

    def test_zone_tendue(self):
        self.brancher([("CODGEO25", {"data": [{"Zonage TLV post décret 22/12/2025": "1. Zone tendue", "LIBGEO": "Lyon"}]})])
        z = DP.zonage_tlv("69381")
        self.assertTrue(z["valeur"])
        self.assertEqual(z["detail"]["zonage"], "Zone tendue")
        self.brancher([("CODGEO25", {"data": [{"Zonage TLV post décret 22/12/2025": "3. Non tendue"}]})])
        self.assertFalse(DP.zonage_tlv("23096")["valeur"])
        self.brancher([])
        self.assertFalse(DP.zonage_tlv("23096")["valeur"])  # commune absente du fichier : hors zonage

    def test_encadrement(self):
        r = self.brancher([("opendata.paris.fr", {"results": [
            {"annee": "2025", "nom_quartier": "Folie-Méricourt", "epoque": "Avant 1946", "ref": 24.9, "max": 29.9, "min": 17.4},
            {"annee": "2025", "nom_quartier": "Folie-Méricourt", "epoque": "Apres 1990", "ref": 23.0, "max": 27.6, "min": 16.1},
            {"annee": "2024", "nom_quartier": "Folie-Méricourt", "epoque": "Avant 1946", "ref": 30.0, "max": 36.0, "min": 21.0}]})])
        e = DP.encadrement("75111", 48.86, 2.37, 6)
        self.assertEqual((e["detail"]["plafond"], e["millesime"], e["detail"]["pieces"]), (29.9, "arrêté 2025", 4))
        self.assertIn("piece%3D4", r.appels[0])
        self.assertIn("complément de loyer", DP.texte("encadrement", e))
        self.assertIsNone(DP.encadrement("75111")["detail"]["plafond"])  # sans position : pas de plafond inventé
        self.assertEqual(DP._epoque(1970), "1946-1970")

    def test_encadrement_hors_paris(self):
        carre = {"type": "Polygon", "coordinates": [[[4.0, 45.0], [5.0, 45.0], [5.0, 46.0], [4.0, 46.0], [4.0, 45.0]]]}
        self.assertTrue(DP.dans_geometrie(4.5, 45.5, carre))
        self.assertFalse(DP.dans_geometrie(5.5, 45.5, carre))
        ligne = lambda mil, deb, z, maj, amin, amax, typ="tous": {
            "millesime": mil, "date_debut": deb, "zone": z, "zone_nom": f"Zone {z}", "type_logement": typ,
            "annee_construction_min": amin, "annee_construction_max": amax, "epoque_construction": f"{amin}-{amax}",
            "loyer_reference": round(maj / 1.2, 1), "loyer_reference_majore": maj, "arrete_date": "2026-06-20",
            "source_url": "https://prefecture.example/arrete.pdf"}
        DP._zonages = lambda: {"features": [{"properties": {"territoire": "lyon", "zone": "3"}, "geometry": carre}]}
        r = self.brancher([
            (DP.RES_ENC_COMMUNES, {"data": [{"territoire": "lyon", "territoire_nom": "Lyon", "nom": "Lyon 3e", "zones": "2|3"}]}),
            (DP.RES_ENC_LOYERS, {"data": [ligne(2027, "2099-01-01", "3", 99.0, 1946, 1970),  # pas encore en vigueur
                                          ligne(2026, "2026-07-15", "3", 16.7, 1946, 1970),
                                          ligne(2026, "2026-07-15", "3", 18.0, 1900, 1945),
                                          ligne(2025, "2025-07-15", "3", 15.0, 1946, 1970)]})])
        e = DP.encadrement("69383", 45.5, 4.5, 2, 1960)
        self.assertEqual((e["detail"]["plafond"], e["millesime"], e["url"]), (16.7, "millésime 2026", "https://prefecture.example/arrete.pdf"))
        self.assertIn("zone__exact=3", [u for u in r.appels if DP.RES_ENC_LOYERS in u][0])
        e = DP.encadrement("69383", 46.5, 4.5, 2)  # hors carte : plafond le plus haut des deux secteurs, signalé
        self.assertEqual(e["detail"]["plafond"], 18.0)
        self.assertIn("non déterminé", e["detail"]["note"])
        self.brancher([(DP.RES_ENC_COMMUNES, {"data": []})])
        self.assertFalse(DP.encadrement("23096", 46.1, 1.8)["valeur"])

    def test_loyer_annonce_segment_puis_repli(self):
        ligne = {"loypredm2": "12.345", "lwr.IPm2": "10.1", "upr.IPm2": "15.2", "nbobs_com": 140, "LIBGEO": "X"}
        self.brancher([(DP.RES["loyers_app"][0], {"data": [ligne]})])  # le segment 3 pièces et plus est vide
        l = DP.loyers_annonce("33063", "appartement", 3)
        self.assertEqual((l["valeur"], l["detail"]["segment"]), (12.35, "appartement, tous types"))
        self.assertIn("pas un loyer proposé", DP.texte("loyers_annonce", l))

    def test_dpe_casse_et_surface(self):
        res = [{"etiquette_dpe": "E", "date_etablissement_dpe": "2023-05-02", "surface_habitable_logement": 30, "numero_dpe": "A"},
               {"etiquette_dpe": "D", "date_etablissement_dpe": "2022-01-10", "surface_habitable_logement": 61, "numero_dpe": "B"}]
        r = self.brancher([("Rue+de+la+Roquette", {"total": 2, "results": res})])
        d = DP.dpe("12 rue de la roquette", "75111", 60)
        self.assertEqual((d["valeur"], d["detail"]["numero"], d["detail"]["choix"]), ("D", "B", "surface la plus proche (± 15 %)"))
        self.assertEqual(len(r.appels), 1)
        d = DP.dpe("12 rue de la roquette", "75111", 45)  # aucune surface à ± 15 % : le plus récent, signalé ambigu
        self.assertEqual((d["valeur"], d["detail"]["ambigu"]), ("E", True))

    def test_dpe_repli_sans_casse(self):
        res = [{"etiquette_dpe": "C", "adresse_ban": "3 Rue d'Alésia 75014 Paris", "date_etablissement_dpe": "2024-02-01"},
               {"etiquette_dpe": "G", "adresse_ban": "3 Avenue du Maine 75014 Paris", "date_etablissement_dpe": "2025-02-01"}]
        self.brancher([("nom_rue_ban", {"total": 0, "results": []}), ("size=1000", {"total": 2, "results": res})])
        d = DP.dpe("3 RUE D'ALESIA", "75114")
        self.assertEqual((d["valeur"], d["detail"]["dpe_a_l_adresse"]), ("C", 1))
        self.assertEqual(DP.dpe("rue sans numéro", "75114")["etat"], "indisponible")

    def test_argiles(self):
        self.brancher([("brgm", "GetFeatureInfo results:\nLayer 'ALEARG_REALISE'\n  niveau = '2'\n")])
        a = DP.argiles(45.0, 1.0)
        self.assertEqual((a["valeur"], a["detail"]["etude_geotechnique"]), ("moyen", True))
        self.brancher([("brgm", "GetFeatureInfo results:\n\nSearch returned no results.")])
        self.assertEqual(DP.argiles(48.86, 2.36)["valeur"], "hors zone exposée")
        self.brancher([("brgm", "<html>502 Bad Gateway</html>")])  # une page d'erreur n'est pas « hors zone »
        self.assertEqual(DP.argiles(48.86, 2.36)["etat"], "indisponible")

    def test_bruit(self):
        couches = DP._couches_bruit()
        self.assertIn("75", couches)
        c = couches["75"][0]
        self.brancher([(c["couche"], f"<wfs:FeatureCollection><ms:{c['champ']}>70</ms:{c['champ']}></wfs:FeatureCollection>"),
                       ("TYPENAME", "<wfs:FeatureCollection></wfs:FeatureCollection>")])
        b = DP.bruit(48.86, 2.37, "75")
        self.assertEqual(b["detail"]["max_db"], 70)
        self.assertEqual(DP.bruit(48.0, 2.0, "2A")["etat"] if "2A" not in couches else "indisponible", "indisponible")
        self.brancher([("TYPENAME", OSError("hors ligne"))])
        self.assertEqual(DP.bruit(48.86, 2.37, "75")["etat"], "indisponible")

    def test_antennes(self):
        recs = [{"fields": {"sup_id": 1, "coordonnees": "48.8649, 2.3686", "statut": "Techniquement opérationnel", "date_maj": "2026-11-02"}},
                {"fields": {"sup_id": 1, "coordonnees": "48.8649, 2.3686", "statut": "Projet approuvé"}},
                {"fields": {"sup_id": 2, "coordonnees": "48.8700, 2.3685", "statut": "Projet approuvé"}}]
        r = self.brancher([("anfr", {"records": recs})])
        a = DP.antennes(48.8648, 2.3685)
        self.assertEqual((a["valeur"], a["detail"]["projets"]), (1, 1))
        self.assertLess(a["detail"]["plus_proche_m"], 20)
        self.assertIn("48.864800,2.368500,500", r.appels[0])  # virgules laissées littérales

    def test_vacance_population_irl(self):
        self.brancher([("CODGEO_26", {"data": [{"pp_vacant_24": 50, "pp_vacant_plus_2ans_24": 20, "ff_pp_total_24": 1000,
                                                 "pp_vacant_25": 60, "pp_vacant_plus_2ans_25": 25, "pp_total_25": 1000}]}),
                       ("CODGEO_27", ValueError("colonne inconnue")),
                       ("melodi", {"observations": [
                           {"dimensions": {"TIME_PERIOD": "2012"}, "measures": {"OBS_VALUE_NIVEAU": {"value": 1000}}},
                           {"dimensions": {"TIME_PERIOD": "2017"}, "measures": {"OBS_VALUE_NIVEAU": {"value": 1100}}},
                           {"dimensions": {"TIME_PERIOD": "2022"}, "measures": {"OBS_VALUE_NIVEAU": {"value": 1210}}}]}),
                       ("bdm", '<Obs TIME_PERIOD="2025-Q3" OBS_VALUE="145.77"/><Obs TIME_PERIOD="2026-Q3" OBS_VALUE="148.06"/>')])
        v = DP.vacance("12345")
        self.assertEqual((v["valeur"], v["millesime"], v["detail"]["taux_plus_2ans"]), (6.0, "2025", 2.5))
        p = DP.population("12345")
        self.assertEqual((p["valeur"], p["detail"]["evolution_5_ans_pct"], p["detail"]["evolution_10_ans_pct"]), (1210, 10.0, 21.0))
        i = DP.irl()
        self.assertEqual((i["valeur"], i["millesime"], i["detail"]["glissement_annuel_pct"]), (148.06, "2026 T3", 1.57))

    def test_echec_jamais_silencieux(self):
        self.brancher([("", OSError("réseau coupé"))])
        d = DP.collecter({"code_commune": "75111", "lat": 48.86, "lon": 2.37, "adresse": "10 rue Oberkampf"}, "expertisia")
        self.assertEqual(set(d), set(DP.PROFILS["expertisia"]))
        for k, r in d.items():
            if k == "zonage_tlv":
                continue
            self.assertEqual(r["etat"], "indisponible", k)
            self.assertIn("indisponible (", DP.texte(k, r))
        rub = DP.rubrique(d)
        self.assertIn("indisponible", rub["blocs"][0]["note"])
        self.assertEqual(len(rub["blocs"][0]["lignes"]), len(d))
        sans_point = DP.collecter({"code_commune": "75111"}, "avm")
        self.assertEqual(sans_point["argiles"]["etat"], "indisponible")


class TestTypesBien(unittest.TestCase):
    def test_alias_et_refus(self):
        from immo_commun import types_bien as TB
        b = TB.normaliser({"type": "Loft"})
        self.assertEqual((b["type"], b["atypique"], b["type_saisi"]), ("appartement", True, "Loft"))
        self.assertEqual(TB.normaliser({"type": "villa"})["type"], "maison")
        self.assertNotIn("atypique", TB.normaliser({"type": "Studio"}))
        self.assertEqual(TB.normaliser({})["type"], "appartement")
        for t in ("bureaux", "commerce", "Local d'activité", "terrain", "immeuble", "Entrepôt", "viager"):
            with self.assertRaisesRegex(TB.TypeNonCouvert, "non couvert par cette version.*à venir"):
                TB.normaliser({"type": t})
        for t in ("parking", "péniche"):
            with self.assertRaisesRegex(TB.TypeNonCouvert, "non reconnu"):
                TB.normaliser({"type": t})
        with self.assertRaisesRegex(TB.TypeNonCouvert, "manquant.*types calculés : appartement, maison ; à venir : commerce"):
            TB.normaliser({}, obligatoire=True)
        self.assertEqual(len(TB.CATALOGUE), 11)
        self.assertEqual(TB.normaliser({"type": "terrain"}, ("appartement", "terrain"))["type"], "terrain")


class TestSourcesMarche(unittest.TestCase):
    def test_fichier_livre_valide(self):
        from immo_commun import marche as M
        liste = M.charger_sources()
        self.assertGreater(len(liste), 10)
        self.assertEqual(M.verifier_sources(liste), [])

    def test_filtre_emplacement_skill_type(self):
        from immo_commun import marche as M
        liste = M.charger_sources()
        paris = [s["nom"] for s in M.filtrer(liste, "avm", "appartement", "75111")]
        self.assertTrue(any("Grand Paris" in n for n in paris))
        lyon = [s["nom"] for s in M.filtrer(liste, "avm", "appartement", "69383")]
        self.assertFalse(any("Grand Paris" in n for n in lyon))
        self.assertFalse(any("Immostat" in s["nom"] for s in M.filtrer(liste, "expertisia", "appartement", "75111")))
        pri = [s["priorite"] for s in M.filtrer(liste, "renta", "appartement", "75111")]
        self.assertEqual(pri, sorted(pri))
        self.assertIn("Sources à consulter d'abord", M.consigne("avm", "Paris 11e", {"type": "appartement", "code_commune": "75111"}))
        lyon = [s["nom"] for s in M.filtrer(liste, "avm", "appartement", "69383")]
        self.assertTrue(any("notaires de Lyon" in n for n in lyon) and not any("Gironde" in n for n in lyon))
        bdx = [s["nom"] for s in M.filtrer(liste, "expertisia", "bureaux", "33063")]
        self.assertTrue(any("OIEB" in n for n in bdx))
        self.assertFalse(any("OIEB" in s["nom"] for s in M.filtrer(liste, "avm", "appartement", "33063")))
        terrain = [s["nom"] for s in M.filtrer(liste, "expertisia", "terrain", "44109")]
        self.assertTrue(any("EPTB" in n for n in terrain) and any("Sitadel" in n for n in terrain))

    def test_mes_sources_et_erreurs(self):
        from immo_commun import marche as M
        import shutil
        d = tempfile.mkdtemp()
        shutil.copy(os.path.join(M.RACINE, "marche", "sources.yaml"), d)
        liste = M.charger_sources(d)
        premier = liste[0]["nom"]
        with open(os.path.join(d, "mes-sources.yaml"), "w", encoding="utf-8") as f:
            f.write(f"sources:\n  - nom: {premier}\n    retirer: true\n"
                    "  - {nom: Observatoire local, url: 'http://exemple.org', themes: [loyers], portee: national,"
                    " skills: [renta], types: [tous], priorite: 5, fraicheur_mois: 12, consigne: lire}\n")
        liste2 = M.charger_sources(d)
        self.assertNotIn(premier, [s["nom"] for s in liste2])
        # Le fichier de ~/.config/immo-skills/ survit aux mises à jour : il passe avant celui du skill.
        maison = tempfile.mkdtemp()
        os.makedirs(os.path.join(maison, ".config", "immo-skills"))
        with open(os.path.join(maison, ".config", "immo-skills", "mes-sources.yaml"), "w", encoding="utf-8") as f:
            f.write(f"sources:\n  - nom: {liste[1]['nom']}\n    retirer: true\n")
        avant = os.environ.get("HOME")
        os.environ["HOME"] = maison
        try:
            noms = [s["nom"] for s in M.charger_sources(d)]
        finally:
            os.environ["HOME"] = avant or ""
        self.assertIn(premier, noms)
        self.assertNotIn(liste[1]["nom"], noms)
        err = M.verifier_sources(liste2)
        self.assertTrue(any("https" in e for e in err) and any("priorité" in e for e in err), err)


class TestRapport(unittest.TestCase):
    def test_pdf_xlsx(self):
        tmp = tempfile.mkdtemp()
        rap = {"titre": "Test", "valeur": {"retenue": 100000, "bas": 92000, "haut": 108000},
               "sections": {"a": {"titre": "A", "blocs": [{"type": "texte", "texte": "Bonjour − test"},
                                                         {"type": "tableau", "colonnes": ["x"], "lignes": [["1"]]}]}}}
        modele = {"sections": [{"id": "b", "titre": "B", "fixe": ["Réserve recopiée"]}]}
        _, moteur = R.pdf(rap, modele, {"nom": "Cabinet"}, os.path.join(tmp, "r.pdf"))
        self.assertIn(moteur, ("weasyprint", "chromium", "reportlab"))
        R.xlsx(rap, modele, {"nom": "Cabinet"}, os.path.join(tmp, "r.xlsx"))
        self.assertGreater(os.path.getsize(os.path.join(tmp, "r.pdf")), 1000)
        ordre = [s["id"] for s in R.ordonner(rap, modele)]
        self.assertEqual(ordre, ["b", "a"], "une rubrique hors modèle est ajoutée, jamais perdue")

    def test_reportlab_en_repli(self):
        tmp = tempfile.mkdtemp()
        rap = {"titre": "Test", "sections": {"a": {"titre": "A", "blocs": [{"type": "texte", "texte": "Bonjour"}]}}}
        sortie = os.path.join(tmp, "r.pdf")
        avant = dict(H.MOTEURS)
        H.MOTEURS.clear()
        try:
            _, moteur = R.pdf(rap, {}, {"nom": "Cabinet"}, sortie)
        finally:
            H.MOTEURS.update(avant)
        self.assertEqual(moteur, "reportlab")
        self.assertGreater(os.path.getsize(sortie), 1000)


class TestRapportHtml(unittest.TestCase):
    RAP = {"titre": "Avis", "sous_titre": "1 rue X", "reference": "R-1", "date": "04/12/2026",
           "valeur": {"libelle": "Valeur", "retenue": 708000, "bas": 651000, "haut": 765000, "prix_m2": 11346},
           "sections": {"a": {"titre": "A", "blocs": [
               {"type": "texte", "texte": "<b>Gras</b> et <script>x</script>"},
               {"type": "cles", "paires": [["Clé", "Valeur"]]},
               {"type": "tableau", "colonnes": ["n", "€/m²"], "lignes": [["1", "9 985 €/m²"]], "note": "Note"}]},
               "annexe_x": {"titre": "Annexe", "blocs": [{"type": "liste", "elements": ["un"]}]}}}

    def test_themes(self):
        for theme in H.THEMES:
            doc = H.document(self.RAP, {"pied_de_page": "{marque.nom} — {marque.absente}"}, {"nom": "Cabinet X"}, theme)
            self.assertIn("708 000 €", doc)
            self.assertIn("<b>Gras</b>", doc)
            self.assertNotIn("<script>", doc, "le texte est échappé, hormis les balises de mise en forme")
            self.assertIn('content: "Cabinet X"', doc, "une mention absente de la marque disparaît du pied")
            self.assertIn('class="num"', doc)
        self.assertIn("Fraunces", H.document(self.RAP, {}, {}, "expertisia"))
        self.assertIn(H.theme_par_defaut(), H.THEMES)

    def test_marque_par_dessus_le_theme(self):
        tmp = tempfile.mkdtemp()
        css = os.path.join(tmp, "perso.css")
        with open(css, "w", encoding="utf-8") as f:
            f.write(".perso-test { color: red; }")
        marque = {"nom": "Agence", "couleur_principale": "#123456", "police": "Ma Police", "css": css,
                  "siret": "000", "carte_professionnelle": "CPI 1",
                  "assurance": {"compagnie": "Assureur", "numero_police": "42", "garantie": "1 M€"}}
        doc = H.document(self.RAP, {}, marque, "avm")
        self.assertIn("--accent: #123456", doc)
        self.assertIn('"Ma Police"', doc)
        self.assertLess(doc.index("--accent: #4f46e5"), doc.index("--accent: #123456"), "la marque vient après le thème")
        self.assertLess(doc.index("--accent: #123456"), doc.index(".perso-test"), "la feuille de l'utilisateur vient en dernier")
        self.assertIn("Assurance RCP : Assureur, police n° 42 (1 M€)", doc)
        self.assertIn("SIRET 000", doc)

    def test_recherche_du_profil(self):
        tmp = tempfile.mkdtemp()
        profil, env, opt = (os.path.join(tmp, n) for n in ("profil.yaml", "env.yaml", "opt.yaml"))
        for chemin, nom in ((profil, "profil"), (env, "env"), (opt, "opt")):
            with open(chemin, "w", encoding="utf-8") as f:
                f.write(f"nom: {nom}\nlogo: logo.png\nassurance:\n  logo: assureur.png\n")
        ancien_profil, ancien_env = R.PROFIL, os.environ.pop("IMMO_MARQUE", None)
        R.PROFIL = R.Path(profil)
        try:
            self.assertEqual(R.charger_marque()["nom"], "profil")
            os.environ["IMMO_MARQUE"] = env
            self.assertEqual(R.charger_marque()["nom"], "env")
            m = R.charger_marque(opt)
            self.assertEqual(m["nom"], "opt")
            self.assertEqual(m["logo"], os.path.join(tmp, "logo.png"), "chemins lus depuis le dossier du fichier")
            self.assertEqual(m["assurance"]["logo"], os.path.join(tmp, "assureur.png"))
            R.PROFIL = R.Path(os.path.join(tmp, "absent.yaml"))
            del os.environ["IMMO_MARQUE"]
            self.assertEqual(R.charger_marque(), {})
        finally:
            R.PROFIL = ancien_profil
            os.environ.pop("IMMO_MARQUE", None)
            if ancien_env is not None:
                os.environ["IMMO_MARQUE"] = ancien_env


class TestFormatAppli(unittest.TestCase):
    """Mise en page au format de l'export des applis : formats recopiés et gabarits qui se rendent."""

    def test_formats_de_l_appli(self):
        from immo_commun import app_format as AF
        self.assertEqual(AF.fmtE(551735), "551\u202f735 €")
        self.assertEqual(AF.nombre_en_lettres(551735), "cinq cent cinquante et un mille sept cent trente-cinq")
        self.assertEqual(AF.date_longue("2026-10-15"), "15 octobre 2026")
        cles, romains = AF.numeroter({"cover", "mission", "bases_valeur", "identification", "conclusion", "footer"}, "avis")
        self.assertEqual(romains["conclusion"], "IV) ")

    def test_bloc_expert_repris_du_profil(self):
        """Page de garde : avec un profil, ses données (comme state.profilCabinet dans l'appli) ; sans
        profil, le repère à compléter et rien d'autre."""
        from immo_commun import rapport_app as RA
        m = {"nom": "Cabinet X", "adresse": "1 rue A, 75001 Paris", "siret": "123", "email": "a@x.fr", "telephone": "01",
             "qualification": "Agrément Y", "assurance": {"compagnie": "Assureur Z", "numero_police": "42"},
             "signataire": {"nom": "Jeanne Martin", "titre": "Expert près la cour d'appel"}}
        e = RA.bloc_expert(m)
        self.assertEqual((e["cabinet"], e["nom"], e["qualite"], e["adresse"]),
                         ("Cabinet X", "Jeanne Martin", "Expert près la cour d'appel", "1 rue A, 75001 Paris"))
        self.assertEqual(e["qualifications"], "Assurance RC professionnelle : Assureur Z, contrat n° 42 · Agrément Y")
        self.assertEqual(e["mentions"], "SIRET 123 · 01 · a@x.fr")
        vide = RA.bloc_expert({})
        self.assertIsNone(vide["nom"])  # pas de repère entre crochets sans profil
        self.assertEqual((vide["qualifications"], vide["adresse"], vide["mentions"]), ("", "", ""))

    def test_gabarit_avis_se_rend(self):
        from immo_commun import rapport_app as RA
        app = {"gabarit": "expertisia", "titre_document": "t", "sections": [
            {"cle": "conclusion", "romain": "I) ", "methode_html": "", "valeur_terme": "valeur vénale", "valeur": "100\u202f000 €",
             "en_lettres": "cent mille", "prix_m2": "1\u202f000 €/m²", "bas": "90\u202f000 €", "haut": "110\u202f000 €",
             "vente_forcee": None, "viager": None, "situations": []}]}
        h = RA.document(app, {})
        self.assertIn('class="valeur-box"', h)
        self.assertIn("I) CONCLUSION", h)
        self.assertNotIn("__POLICES__", h)


if __name__ == "__main__":
    unittest.main()


class TestDvfRepliFichiers(unittest.TestCase):
    """API tabulaire muette : les fichiers geo-dvf prennent le relais (07/12/2026)."""

    def test_repli_sur_les_fichiers(self):
        import io
        from unittest import mock
        from immo_commun import dvf as D
        entete = "id_mutation,nature_mutation,latitude,longitude,valeur_fonciere\n"
        dedans = f"m1,Vente,{LAT},{LON},100000\n"
        dehors = f"m2,Vente,{LAT + 1},{LON},100000\n"

        def ouvrir(req, timeout=None):
            return io.BytesIO((entete + dedans + dehors).encode())

        with mock.patch.object(D, "ressources_par_annee", return_value={2025: ["r"]}), \
                mock.patch.object(D, "interroger_ressource", side_effect=OSError("reset")), \
                mock.patch.object(D, "communes_du_carre", return_value=["75111"]), \
                mock.patch.object(D.urllib.request, "urlopen", side_effect=ouvrir):
            lignes = D.charger(annees=[2025], lat=LAT, lon=LON, rayon=1000)
        self.assertEqual([l["id_mutation"] for l in lignes], ["m1"])
