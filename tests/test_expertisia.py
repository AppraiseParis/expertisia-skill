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
        with open(os.path.join(tmp, "s", "comparables.json"), encoding="utf-8") as f:
            res["_comparables"] = json.load(f)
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


class TestExpertise(unittest.TestCase):
    def test_selection_des_comparables(self):
        _, r = lancer(base())
        c = r["_comparables"]
        self.assertGreaterEqual(len(c["retenues"]), 10)
        self.assertLessEqual(len(c["retenues"]), 15)
        self.assertTrue(all("score" in v and v["motif"] for v in c["retenues"]))
        self.assertIn("Pourquoi", r["_rapport"]["sections"]["annexe_comparables"]["blocs"][0]["colonnes"])

    def test_exclusion_par_l_expert(self):
        _, r = lancer(base())
        ex = r["_comparables"]["retenues"][0]["id_mutation"]
        d = base()
        d["comparables_choix"] = {"exclure": {ex: ""}}
        p, _ = lancer(d)
        self.assertNotEqual(p.returncode, 0, "exclusion sans motif refusée")
        d["comparables_choix"] = {"exclure": {ex: "vente entre apparentés (acte consulté)"}}
        _, r2 = lancer(d)
        self.assertNotIn(ex, [v["id_mutation"] for v in r2["_comparables"]["retenues"]])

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

    def test_ponderation_profil_loue(self):
        _, r = lancer(base(occupation="loue", loyer_annuel_hc=22000, loyer_marche_m2_mensuel=30))
        self.assertEqual(r["profil"], "loue_marche")
        self.assertEqual(r["ponderation"], {"comparaison": 0.6, "capitalisation": 0.4})
        m = {x["id"]: x for x in r["methodes"]}
        attendu = m["comparaison"]["valeur"] * 0.6 + m["capitalisation"]["valeur"] * 0.4
        self.assertAlmostEqual(r["valeur_pleine_propriete"], attendu, delta=1000)

    def test_donnees_publiques(self):
        d = base(dpe=None, occupation="loue", loyer_annuel_hc=22000, loyer_marche_m2_mensuel=30)
        d["donnees_publiques"] = PUB
        _, r = lancer(d)
        desig = dict(r["_rapport"]["sections"]["designation"]["blocs"][0]["paires"])
        self.assertIn("C (prérempli depuis la base des DPE de l'ADEME", desig["DPE"])
        lignes = r["_rapport"]["sections"]["donnees_publiques"]["blocs"][0]["lignes"]
        self.assertIn("indisponible (service injoignable)", [l[1] for l in lignes if "argiles" in l[0]][0])
        self.assertEqual(r["zone_capitalisation"], "tendu")
        # la tension saisie par l'expert prime sur le zonage
        d["bien"]["tension"] = "moyen"
        _, r2 = lancer(d)
        self.assertEqual(r2["zone_capitalisation"], "moyen")
        # une pièce fournie prime sur le DPE publié
        d2 = base(dpe="E")
        d2["donnees_publiques"] = PUB
        _, r3 = lancer(d2)
        self.assertEqual(dict(r3["_rapport"]["sections"]["designation"]["blocs"][0]["paires"])["DPE"], "E")

    def test_type_non_couvert(self):
        r, _ = lancer(base(type="bureaux"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("non couvert par cette version", r.stderr)
        _, ok = lancer(base(type="duplex"))
        self.assertEqual(ok["_rapport"]["sections"]["designation"]["blocs"][0]["paires"][1][1], "Appartement")

    def test_ponderation_expert_justifiee(self):
        d = base(loyer_marche_m2_mensuel=30)
        d["ponderation"] = {"comparaison": 85, "capitalisation": 15}
        r, _ = lancer(d)
        self.assertNotEqual(r.returncode, 0, "une pondération de l'expert sans justification est refusée")
        d["ponderation"]["justification"] = "Marché locatif profond, ventes rares dans l'immeuble."
        _, r = lancer(d)
        self.assertEqual(r["ponderation"], {"comparaison": 0.85, "capitalisation": 0.15})
        self.assertIn("pondération de l'expert", r["ponderation_origine"])
        d["ponderation"].update(comparaison=3, capitalisation=1)
        r, _ = lancer(d)
        self.assertNotEqual(r.returncode, 0, "bien libre : hors de la plage 80/20 à 90/10, refusé")
        self.assertIn("entre 80% et 90%", r.stderr)

    # ── bien libre : deux méthodes, et l'ordre des loyers ───────────────────
    def libre(self, r, origine):
        self.assertEqual(r["profil"], "libre")
        self.assertEqual(r["ponderation"], {"comparaison": 0.8, "capitalisation": 0.2})
        self.assertEqual(r["capitalisation"]["origine_loyer"], origine)
        m = {x["id"]: x for x in r["methodes"]}
        self.assertAlmostEqual(r["valeur_pleine_propriete"], m["comparaison"]["valeur"] * 0.8 + m["capitalisation"]["valeur"] * 0.2,
                               delta=1000)
        paires = dict(r["_rapport"]["sections"]["ponderation"]["blocs"][2]["paires"])
        self.assertIn("Écart entre les deux méthodes", paires)

    ENC = {"etat": "ok", "valeur": True, "source": "Référentiel des loyers, d'après l'arrêté du 01/07/2025",
           "url": "https://exemple.org/enc", "millesime": "millésime 2025", "consulte_le": "2026-12-01",
           "detail": {"plafond": 30.0, "reference": 25.0, "quartier": "Folie-Méricourt", "pieces": 3, "epoque": "Avant 1946",
                      "meuble": False}}
    DHUP = {"etat": "ok", "valeur": 27.5, "source": "DHUP — Carte des loyers", "url": "https://exemple.org/dhup",
            "millesime": "2025", "consulte_le": "2026-12-01", "detail": {"segment": "appartement 3 pièces et plus"}}

    def test_libre_a_loyer_de_l_expert(self):
        d = base(loyer_marche_m2_mensuel=30)
        d["donnees_publiques"] = {"encadrement": self.ENC, "loyers_annonce": self.DHUP}
        _, r = lancer(d)
        self.libre(r, "expert")
        self.assertEqual(r["capitalisation"]["loyer_annuel"], round(30 * 62 * 12), "la saisie de l'expert prime")

    def test_libre_b_loyer_de_reference_encadrement(self):
        d = base()
        d["donnees_publiques"] = {"encadrement": self.ENC, "loyers_annonce": self.DHUP}
        _, r = lancer(d)
        self.libre(r, "encadrement")
        self.assertEqual(r["capitalisation"]["loyer_annuel"], round(25 * 62 * 12), "loyer de référence, non majoré")
        self.assertIn("arrêté du 01/07/2025", r["capitalisation"]["base"])

    def test_libre_c_loyer_d_annonce_dhup(self):
        d = base()
        d["donnees_publiques"] = {"encadrement": {**self.ENC, "valeur": False, "detail": {}}, "loyers_annonce": self.DHUP}
        _, r = lancer(d)
        self.libre(r, "dhup")
        self.assertEqual(r["capitalisation"]["loyer_annuel"], round(27.5 * 62 * 12))
        self.assertIn("DHUP 2025", r["capitalisation"]["base"])

    def test_libre_sans_loyer_comparaison_seule(self):
        d = base()
        d["donnees_publiques"] = {"loyers_annonce": {"etat": "indisponible", "raison": "commune non couverte", "source": "DHUP",
                                                     "url": "https://exemple.org", "consulte_le": "2026-12-01"}}
        _, r = lancer(d)
        self.assertIsNone(r["capitalisation"])
        self.assertEqual(r["ponderation"], {"comparaison": 1.0})
        reserves = r["_rapport"]["sections"]["reserves"]["blocs"][0]["elements"]
        self.assertTrue(any("Aucun loyer de marché" in x for x in reserves))

    def test_exemple_oberkampf_valeur_figee(self):
        # Exemple du skill, sur les ventes de test (hors ligne). 482 000 € en comparaison seule avant le passage
        # du bien libre à deux méthodes ; 502 000 € avec la capitalisation à 20 % sur le loyer de l'expert
        # (32 €/m²), qui ressort à 581 925 € contre 481 861 € par comparaison.
        with open(os.path.join(SKILL, "exemples", "dossier-exemple.json"), encoding="utf-8") as f:
            d = json.load(f)
        d["bien"].update(lat=LAT, lon=LON, code_commune="75111")
        d["donnees_publiques"] = {}
        _, r = lancer(d)
        m = {x["id"]: x["valeur"] for x in r["methodes"]}
        self.assertEqual((m["comparaison"], m["capitalisation"]), (481861, 581925))
        self.assertEqual(r["valeur_retenue"], 502000)

    def test_sol_construction_en_controle(self):
        d = base(type="maison", terrain=400, surface=65, pieces=3)
        csv_ = fabriquer(os.path.join(tempfile.mkdtemp(), "dvf.csv"))
        with open(csv_, encoding="utf-8") as f:
            t = f.read().replace(",Appartement,", ",Maison,").replace(",2,Maison,", ",1,Maison,")
        with open(csv_, "w", encoding="utf-8") as f:
            f.write(t)
        d["dvf_csv"] = [csv_]
        d["bien"]["sol_construction"] = {"terrain_prix_m2": 300, "cout_construction_m2": 2000, "vetuste": 0.25}
        _, r = lancer(d)
        self.assertEqual(r["sol_construction"]["valeur"], 400 * 300 + 65 * 2000 * 0.75)
        self.assertEqual(r["ponderation"].get("cout"), 0.0, "contrôle sans poids par défaut")

    def test_controle_piece_principale(self):
        d = base()
        d["bien"]["plan_pieces"] = [{"nom": "Séjour", "m2": 22}, {"nom": "Chambre", "m2": 11},
                                    {"nom": "Bureau", "m2": 7}, {"nom": "Cuisine", "m2": 9, "service": True}]
        _, r = lancer(d)
        c = r["controle_piece_principale"]
        self.assertEqual(c["nb"], 2, "pièce de moins de 9 m² et cuisine écartées")
        self.assertEqual(c["valeur"], c["par_piece"] * 2)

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


if __name__ == "__main__":
    unittest.main()
