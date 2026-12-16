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


def lancer(dossier, marche=None):
    tmp = tempfile.mkdtemp()
    if marche is not None:
        with open(os.path.join(tmp, "marche.json"), "w", encoding="utf-8") as f:
            json.dump(marche, f)
    dossier.setdefault("dvf_csv", [fabriquer(os.path.join(tmp, "dvf.csv"))])
    dossier.setdefault("horloge", "2026-01-15T10:00:00Z")   # l'horloge du moteur, figée pour les tests
    p = os.path.join(tmp, "dossier.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(dossier, f)
    r = subprocess.run([sys.executable, os.path.join(SKILL, "scripts", "expertise.py"), p, "--sortie", os.path.join(tmp, "s"),
                        "--hors-ligne"],
                       capture_output=True, text=True)
    res = None
    if r.returncode == 0:
        with open(os.path.join(tmp, "s", "resultat.json"), encoding="utf-8") as f:
            res = json.load(f)
        with open(os.path.join(tmp, "s", "rapport.json"), encoding="utf-8") as f:
            res["_rapport"] = json.load(f)
    return r, res


def base(**bien):
    b = {"adresse": "1 rue de Test, 75011 Paris", "type": "appartement", "surface": 62, "pieces": 3, "etage": 2,
         "etages_total": 5, "ascenseur": True, "etat": "bon", "dpe": "D", "lat": LAT, "lon": LON, "code_commune": "75111"}
    b.update(bien)
    return {"mission": {"finalite": "vente", "date_valeur": "2026-01-15", "visite": "complete"}, "bien": b}


NOTE = {"texte": "Les prix ont reculé de 2 % sur un an [1].",
        "sources": [{"titre": "Note de conjoncture", "url": "https://exemple.org/a", "date": "2026-10"}]}


PUB = {
    "zonage_tlv": {"etat": "ok", "valeur": True, "detail": {"zonage": "Zone tendue"}, "source": "Zonage TLV",
                   "url": "https://exemple.org/tlv", "millesime": "zonage en vigueur", "consulte_le": "2026-12-01"},
    "dpe": {"etat": "ok", "valeur": "C", "detail": {"numero": "2675E0000000X", "date": "2025-03-01", "ambigu": False,
                                                    "ges": "A", "surface": 62, "dpe_a_l_adresse": 1, "choix": "numéro"},
            "source": "ADEME", "url": "https://exemple.org/dpe", "millesime": "DPE du 01/03/2025", "consulte_le": "2026-12-01"},
    "taxe_fonciere": {"etat": "ok", "valeur": 20.0, "detail": {"commune": "TEST"}, "source": "DGFiP",
                      "url": "https://exemple.org/tf", "millesime": "exercice 2025", "consulte_le": "2026-12-01"},
    "argiles": {"etat": "indisponible", "raison": "service injoignable", "source": "BRGM", "url": "https://exemple.org/a",
                "consulte_le": "2026-12-01"},
}


class TestLogement(unittest.TestCase):
    """Logement : le moteur de l'application (hors ligne, ventes de test, horloge figée)."""

    def test_valeur_du_moteur_et_de_sa_grille(self):
        _, r = lancer(base(bruit="modere", luminosite="faible"))
        self.assertEqual(r["moteur"], "application")
        m = r["moteur_application"]
        self.assertEqual(r["valeur_retenue"], round(m["cascade"][-1][1]))
        self.assertEqual(m["entree"]["f"]["expBruit"], "modere")
        self.assertLess(m["curseurs"]["luminosite"], 0)
        self.assertEqual(r["fourchette"], [round(r["valeur_retenue"] * 0.92), round(r["valeur_retenue"] * 1.08)])
        self.assertEqual(m["ventes_source"]["route"], "base", "dans Paris : la base DVF interne de l'application")
        self.assertEqual(sum(1 for v in m["ventes"] if v["retenue"]),
                         len(next(b for b in r["_rapport"]["sections"]["annexe_comparables"]["blocs"] if b.get("brut"))["brut"]))

    def test_rien_du_calcul_de_l_ancien_skill(self):
        # « moteur »: « skill », barème YAML, 80/20, méthode unique : sans effet, le moteur de l'application seul décide
        _, a = lancer(base())
        d = base()
        d.update(moteur="skill", methode_unique={"justification": "test"})
        _, b = lancer(d)
        self.assertEqual((a["valeur_retenue"], a["methodes"]), (b["valeur_retenue"], b["methodes"]))
        self.assertFalse(os.path.exists(os.path.join(SKILL, "bareme", "bareme.yaml")))
        self.assertFalse(os.path.exists(os.path.join(SKILL, "bareme", "ponderation.yaml")))

    def test_curseur_regle_par_l_expert(self):
        d = base(bruit="modere")
        d["decotes"] = {"bruit": {"valeur": -0.02, "justification": "Double vitrage récent."}}
        _, r = lancer(d)
        self.assertEqual(r["moteur_application"]["curseurs"]["bruit"], -0.02)
        self.assertIn("Double vitrage récent.", [l["justification"] for l in r["decotes"]])

    def test_vente_decochee(self):
        _, r = lancer(base())
        cle = next(v["cle"] for v in r["moteur_application"]["ventes"] if v["retenue"])
        d = base()
        d["comparables_choix"] = {"exclure": {cle: "vente entre apparentés"}}
        _, r2 = lancer(d)
        self.assertFalse(next(v for v in r2["moteur_application"]["ventes"] if v["cle"] == cle)["retenue"])

    def test_ponderation_de_l_expert(self):
        # les poids de l'expert passent dans les champs de pondération de l'application (expPoidsComp, expPoidsCap)
        # bien libre : l'application ne capitalise que le loyer d'annonce DHUP ; ici, un bien loué
        d = base(occupation="loue", loyer_annuel_hc=20000)
        _, a = lancer(d)
        self.assertIn("capitalisation", {m["id"] for m in a["methodes"]})
        d["ponderation"] = {"comparaison": 50, "capitalisation": 50}
        _, b = lancer(d)
        self.assertEqual(b["moteur_application"]["entree"]["f"]["expPoidsComp"], "50")
        self.assertEqual({m["id"]: m["poids"] for m in b["methodes"]}, {"comparaison": 0.5, "capitalisation": 0.5})

    def test_formulaire_de_l_application(self):
        d = base()
        d["formulaire"] = {"expDiagElec": "vetuste"}
        _, r = lancer(d)
        self.assertEqual(r["moteur_application"]["curseurs"]["technique"], -0.05)
        d["formulaire"] = {"expInconnu": "1"}
        p, _ = lancer(d)
        self.assertIn("n'est pas lu par le moteur", p.stderr)

    def test_annexe_de_l_application(self):
        _, r = lancer(base(annexes=[{"categorie": "loggia", "surface": 6}]))
        f = r["moteur_application"]["entree"]["f"]
        self.assertEqual((f["expAxTerrasseCat"], f["expAxTerrasseSurf"], f["expAxTerrasseCoef"]), ("loggia", "6", "0.3"))

    def test_occupe_inferieur_a_libre(self):
        _, libre = lancer(base())
        _, loue = lancer(base(occupation="loue", loyer_annuel_hc=20000, loyer_marche_m2_mensuel=30))
        self.assertLess(loue["valeur_retenue"], libre["valeur_retenue"])

    def test_nue_propriete_art_669(self):
        d = base()
        d["droit"] = {"type": "nue_propriete", "age_usufruitier": 72}
        _, np_ = lancer(d)
        self.assertEqual(np_["ratio_droit"], 0.70)

    def test_route_cerema_hors_paris(self):
        # hors Paris, l'application interroge l'API DVF du Cerema (rayons 1, 2, 5 km, commune) : hors ligne,
        # les lignes fournies rejouent ses réponses
        import csv
        tmp = tempfile.mkdtemp()
        src = fabriquer(os.path.join(tmp, "dvf.csv"))
        with open(src, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for x in rows:
            x.update(latitude=f"{float(x['latitude']) - 3.1:.6f}", code_commune="69383", code_postal="69003")
        dst = os.path.join(tmp, "lyon.csv")
        with open(dst, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        d = base(lat=LAT - 3.1, code_commune="69383", adresse="1 rue de Test, 69003 Lyon")
        d["dvf_csv"] = [dst]
        _, r = lancer(d)
        src_ = r["moteur_application"]["ventes_source"]
        self.assertEqual((src_["route"], src_["rayon"]), ("cerema", 1))
        self.assertGreaterEqual(sum(1 for v in r["moteur_application"]["ventes"] if v["retenue"]), 3)

    def test_sans_vente_le_calcul_s_arrete(self):
        d = base()
        d["dvf_csv"] = []
        p, _ = lancer(d)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("Calcul arrêté", p.stderr)

    def test_etude_de_marche(self):
        _, sans = lancer(base())
        self.assertNotIn("analyse_marche", sans["_rapport"]["sections"])
        _, avec = lancer(base(), NOTE)
        self.assertEqual(avec["_rapport"]["sections"]["analyse_marche"]["titre"], "Analyse du marché")
        r, _ = lancer(base(), {**NOTE, "sources": []})
        self.assertNotEqual(r.returncode, 0, "note sans source refusée")

    def test_deterministe(self):
        _, a = lancer(base())
        _, b = lancer(base())
        self.assertEqual(a["valeur_retenue"], b["valeur_retenue"])

    def test_donnees_publiques(self):
        d = base(dpe=None)
        d["donnees_publiques"] = PUB
        _, r = lancer(d)
        desig = dict(r["_rapport"]["sections"]["designation"]["blocs"][0]["paires"])
        self.assertIn("C (prérempli depuis la base des DPE de l'ADEME", desig["DPE"])
        self.assertEqual(r["moteur_application"]["entree"]["f"]["expDPE"], "C")
        lignes = r["_rapport"]["sections"]["donnees_publiques"]["blocs"][0]["lignes"]
        self.assertIn("indisponible (service injoignable)", [l[1] for l in lignes if "argiles" in l[0]][0])
        d2 = base(dpe="E")   # une pièce fournie prime sur le DPE publié
        d2["donnees_publiques"] = PUB
        _, r3 = lancer(d2)
        self.assertEqual(dict(r3["_rapport"]["sections"]["designation"]["blocs"][0]["paires"])["DPE"], "E")

    def test_type_non_couvert(self):
        r, _ = lancer(base(type="viager"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("bien.nature", r.stderr)
        _, ok = lancer(base(type="duplex"))
        self.assertEqual(ok["_rapport"]["sections"]["designation"]["blocs"][0]["paires"][1][1], "Appartement")

    def test_type_obligatoire(self):
        d = base()
        del d["bien"]["type"]
        r, _ = lancer(d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("type de bien manquant", r.stderr)
        r, _ = lancer(base(type="péniche"))
        self.assertIn("non reconnu", r.stderr)

    def test_changement_de_type_trace(self):
        d = base()
        d["type_historique"] = [{"de": "maison", "vers": "appartement", "date": "2026-11-02",
                                 "motif": "le titre désigne un lot de copropriété"}]
        _, r = lancer(d)
        mission = dict(r["_rapport"]["sections"]["mission"]["blocs"][0]["paires"])
        self.assertIn("requalifié : maison → appartement le 2026-11-02", mission["Type de bien"])
        self.assertTrue(any("requalifié" in x for x in r["_rapport"]["sections"]["reserves"]["blocs"][0]["elements"]))

    def test_viager(self):
        d = base(type="viager", nature="appartement", loyer_marche_m2_mensuel=30)
        d["viager"] = {"mode": "occupe", "credirentiers": [{"sexe": "F", "age": 78}], "taux_technique": 2.5,
                       "loyer_mensuel": 1800, "bouquet": 60000}
        _, r = lancer(d)
        va = r["moteur_application"]["resultat"]["viager"]
        self.assertEqual((r["viager"]["valeur_occupee"], r["viager"]["bouquet"]), (va["valeurOccupee"], va["bouquet"]))
        self.assertIn("Viager occupé", [e for e, _ in r["moteur_application"]["cascade"]])
        self.assertIn("viager", r["_rapport"]["sections"])

    def test_extraits_vignettes(self):
        try:
            import pypdfium2  # noqa: F401
            from reportlab.pdfgen import canvas
        except ImportError:
            self.skipTest("pypdfium2 ou reportlab absent")
        tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(tmp, "pieces"))
        c = canvas.Canvas(os.path.join(tmp, "pieces", "carrez.pdf"))
        c.drawString(72, 700, "Le lot presente une superficie privative de 62,40 m2 au sens de la loi Carrez.")
        c.save()
        sys.path.insert(0, os.path.join(SKILL, "scripts"))
        from immo_commun import extraits as X
        ex = X.produire({"surface": {"doc": "carrez.pdf", "page": 3, "citation": "superficie privative de 62,40 m2"},
                         "dpe": {"doc": "absent.pdf", "page": 1, "citation": "Classe E"}},
                        os.path.join(tmp, "pieces"), os.path.join(tmp, "ex"))
        self.assertEqual(ex[0]["etat"], "exact")
        self.assertEqual(ex[0]["page"], 1, "la page retrouvée fait foi")
        self.assertTrue(os.path.exists(ex[0]["img"]))
        self.assertEqual(ex[1]["etat"], "absent", "une pièce manquante garde son extrait, avec son statut")


def exemple(t):
    with open(os.path.join(SKILL, "exemples", f"dossier-{t}.json"), encoding="utf-8") as f:
        d = json.load(f)
    d["bien"].setdefault("lat", LAT)
    d["bien"].setdefault("lon", LON)
    d["bien"].setdefault("code_commune", "75111")
    d["donnees_publiques"] = {}
    d["dvf_csv"] = []   # comme à la génération des résultats de référence : aucune vente fournie
    return d


class TestAutresBiens(unittest.TestCase):
    """Immeuble, terrain, murs, bureaux, hôtel, exploitation, exception, rural : le dossier d'exemple
    passe par le pont et le moteur ; les entrées et le résultat sont ceux de l'application (node, main 2.26.1)."""

    def test_exemples_parite_application(self):
        with open(os.path.join(ICI, "moteur_app", "exemples.json"), encoding="utf-8") as f:
            cas = json.load(f)["cas"]
        self.assertEqual(len(cas), 8)
        for c in cas:
            t = c["nom"].split("dossier-")[1][:-5]
            with self.subTest(t):
                _, r = lancer(exemple(t))
                m = r["moteur_application"]
                self.assertEqual(m["entree"]["f"], c["entree"]["f"], "le pont remplit le formulaire comme l'expert à l'écran")
                self.assertEqual(m["resultat"], c["resultat"])
                self.assertEqual((r["valeur_retenue"], r["fourchette"]),
                                 (c["resultat"]["valeurRetenue"], [c["resultat"]["fourchetteBas"], c["resultat"]["fourchetteHaut"]]))
                self.assertIn(c["resultat"]["detailCap"][0] if c["resultat"]["detailCap"] else c["resultat"]["detailComp"][0],
                              json.dumps(r["_rapport"]["sections"]["methodologie"], ensure_ascii=False))

    def test_zones_de_commerce_inconnues_refusees(self):
        d = exemple("commerce")
        d["commerce"]["zones"]["mezzanine"] = {"surface": 10}
        p, _ = lancer(d)
        self.assertIn("zone inconnue", p.stderr)

    def test_message_du_moteur_si_saisie_manquante(self):
        d = exemple("bureaux")
        del d["bureaux"]["taux"]
        p, _ = lancer(d)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("Calcul arrêté", p.stderr)
        self.assertIn("taux", p.stderr.lower(), "le message de l'application est rendu tel quel")

    def test_terrain_ventes_de_terrains_fournies(self):
        # collecterTerrainsDVF : ventes « terrain à bâtir » de la commune, médiane hors valeurs extrêmes
        d = exemple("terrain")
        d["terrain"].pop("prix_reference_m2")
        tmp = tempfile.mkdtemp()
        lignes = [{"id_mutation": f"T{i}", "nature_mutation": "Vente", "code_nature_culture": "AB", "type_local": "",
                   "id_parcelle": f"P{i}", "date_mutation": f"2024-{1 + i % 12:02d}-10", "surface_terrain": 500 + 25 * i,
                   "valeur_fonciere": (500 + 25 * i) * (300 + 5 * i), "code_commune": "44109",
                   "latitude": LAT, "longitude": LON} for i in range(12)]
        lignes.append({**lignes[0], "id_mutation": "BATI", "type_local": "Maison"})   # vente bâtie : écartée
        lignes.append({**lignes[0], "id_mutation": "AGRI", "code_nature_culture": "T"})   # terre : écartée
        chemin = os.path.join(tmp, "terrains.json")
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump({"data": lignes}, f)
        d["terrains_fichiers"] = [chemin]
        _, r = lancer(d)
        tdv = r["moteur_application"]["entree"]["st"]["terrainsDvf"]
        self.assertEqual((tdv["n"], tdv["perimetre"]), (10, "commune, parcelles de taille voisine"))
        self.assertIn("ventes de terrains à bâtir", json.dumps(r["_rapport"]["sections"]["methodologie"], ensure_ascii=False))

    def test_recuperation_fonciere(self):
        d = base(type="maison", terrain=600, surface=90)
        d["recuperation_fonciere"] = {"terrain_prix_m2": 450, "demolition": 60000}
        _, r = lancer(d)
        self.assertEqual((r["valeur_retenue"], r["fourchette"]), (210000, [178500, 241500]))


if __name__ == "__main__":
    unittest.main()
