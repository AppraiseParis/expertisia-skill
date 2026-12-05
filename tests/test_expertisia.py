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
    # Ces tests décrivent l'ancien calcul du skill ; le moteur de l'application a les siens
    # (tests/test_moteur_app.py et TestMoteurApplication ci-dessous).
    dossier.setdefault("moteur", "skill")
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
        cj = os.path.join(tmp, "s", "comparables.json")
        res["_comparables"] = {}
        if os.path.exists(cj):
            with open(cj, encoding="utf-8") as f:
                res["_comparables"] = json.load(f)
        with open(os.path.join(tmp, "s", "rapport.json"), encoding="utf-8") as f:
            res["_rapport"] = json.load(f)
    return r, res


def base(**bien):
    b = {"adresse": "1 rue de Test, 75011 Paris", "type": "appartement", "surface": 62, "pieces": 3, "etage": 2,
         "etages_total": 5, "ascenseur": True, "etat": "bon", "dpe": "D", "lat": LAT, "lon": LON, "code_commune": "75111"}
    b.update(bien)
    # Les ventes de test n'ont pas de loyer : la méthode unique est posée ici, les tests du loyer libre la retirent.
    return {"mission": {"finalite": "vente", "date_valeur": "2026-01-15", "visite": "complete"}, "bien": b,
            "methode_unique": {"justification": "Dossier de test, sans référence locative."}}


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
        r, _ = lancer(base(type="viager"))  # tous les types sont portés : reste le viager sans nature
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("bien.nature", r.stderr)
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
        self.assertTrue(any("Aucun loyer de marché" in x and "Dossier de test" in x for x in reserves))

    def test_libre_deux_methodes_obligatoires(self):
        d = base()
        del d["methode_unique"]
        p, _ = lancer(d)
        self.assertNotEqual(p.returncode, 0, "bien libre sans loyer : calcul arrêté")
        self.assertIn("bien.loyer_marche_m2_mensuel", p.stderr)
        d["methode_unique"] = {"justification": "  "}
        p, _ = lancer(d)
        self.assertNotEqual(p.returncode, 0, "méthode unique sans justification refusée")
        d = base(loyer_marche_m2_mensuel=30)
        del d["methode_unique"]
        _, r = lancer(d)
        self.assertEqual(set(r["ponderation"]), {"comparaison", "capitalisation"})

    def test_exemple_oberkampf_valeur_figee(self):
        # Exemple du skill, sur les ventes de test (hors ligne). 482 000 € en comparaison seule avant le passage
        # du bien libre à deux méthodes ; 502 000 € avec la capitalisation à 20 % sur le loyer de l'expert
        # (32 €/m²), qui ressort à 581 925 € contre 481 861 € par comparaison.
        with open(os.path.join(SKILL, "exemples", "dossier-exemple.json"), encoding="utf-8") as f:
            d = json.load(f)
        d["bien"].update(lat=LAT, lon=LON, code_commune="75111")
        d["donnees_publiques"] = {}
        d["decotes"] = {"bruit": {"valeur": -0.03, "justification": "Rue passante, double vitrage ancien côté rue."},
                        "luminosite": {"valeur": -0.04, "justification": "Séjour au nord, immeuble en face à 12 m."},
                        "exposition": {"valeur": -0.02, "justification": "Orientation nord."}}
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

    # ── étape 0 : le type de bien ───────────────────────────────────────────
    def test_type_obligatoire(self):
        d = base()
        del d["bien"]["type"]
        r, _ = lancer(d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("type de bien manquant", r.stderr)
        self.assertNotIn("à venir", r.stderr)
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

    # ── actualisation des flux (DCF) ─────────────────────────────────────────
    H = {"mode": "recoupement", "duree": 10, "taux_actualisation": 6.5, "taux_sortie": 5.25, "croissance": 1.5,
         "frais_cession": 2, "provision_travaux": 2}

    def test_dcf_parite_moteur_application(self):
        # Valeurs rendues par _dcfFlux de l'application sur les mêmes hypothèses (node, 03/12/2026).
        sys.path.insert(0, os.path.join(SKILL, "scripts"))
        import dcf
        cas = [((30000,), {}, self.H, 563765),
               ((24000, 30000, 3.5, 2500), {}, {**self.H, "duree": 7, "vacance_relocation_mois": 6}, 484638),
               ((120000, 100000, 2), {"vacance_initiale_mois": 4}, {**self.H, "mode": "principal", "duree": 12, "croissance": -1}, 1522967),
               ((50000, None, 5, 1000), {}, {**self.H, "duree": 6.5, "vacance_relocation_mois": 18}, 878115)]
        for args, kw, h, attendu in cas:
            self.assertEqual(round(dcf.flux(h, *args, **kw)["valeur"]), attendu)
        r = dcf.flux({**self.H, "duree": 12}, 30000)
        self.assertIn("au-delà de 10 ans", r["alerte_horizon"])
        self.assertIsNone(dcf.flux({**self.H, "duree": 8}, 30000)["alerte_horizon"])
        with self.assertRaisesRegex(dcf.HypotheseManquante, "taux de sortie"):
            dcf.verifier({k: v for k, v in self.H.items() if k != "taux_sortie"})
        self.assertIsNone(dcf.verifier({"mode": "non"}))

    def test_dcf_en_recoupement_sans_poids(self):
        d = base(occupation="loue", loyer_annuel_hc=20000, loyer_marche_m2_mensuel=30)
        d["dcf"] = {**self.H, "echeance_annees": 2, "vacance_relocation_mois": 3}
        _, r = lancer(d)
        m = {x["id"]: x for x in r["methodes"]}
        self.assertEqual(m["dcf"]["poids"], 0)
        self.assertEqual(r["ponderation"]["comparaison"], 0.5, "pondération du profil inchangée")
        meth = r["_rapport"]["sections"]["methodologie"]["blocs"]
        self.assertTrue(any(b.get("colonnes", [None])[0] == "Année" for b in meth))
        d["dcf"]["duree"] = 12
        _, r = lancer(d)
        self.assertTrue(any("au-delà de 10 ans" in x for x in r["_rapport"]["sections"]["reserves"]["blocs"][0]["elements"]))

    def test_dcf_hypotheses_de_l_expert(self):
        d = base(loyer_marche_m2_mensuel=30)
        d["dcf"] = {k: v for k, v in self.H.items() if k != "taux_actualisation"}
        r, _ = lancer(d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("taux d'actualisation", r.stderr)
        d["dcf"] = {**self.H, "mode": "principal"}
        r, _ = lancer(d)
        self.assertIn("ne peut servir qu'en recoupement", r.stderr)
        d = base()
        d["dcf"] = self.H
        r, _ = lancer(d)
        self.assertIn("aucun loyer à projeter", r.stderr)

    # ── lot 2 : immeuble de rapport en bloc ─────────────────────────────────
    def immeuble(self, **maj):
        with open(os.path.join(SKILL, "exemples", "dossier-immeuble.json"), encoding="utf-8") as f:
            d = json.load(f)
        d["bien"].update(lat=LAT, lon=LON, code_commune="75111")
        d["donnees_publiques"] = {}
        d.update(maj)
        return d

    def test_immeuble_parite_application(self):
        # Valeur rendue par calculerImmeuble de l'application sur les mêmes saisies (node, 03/12/2026).
        _, r = lancer(self.immeuble())
        self.assertEqual(r["valeur_retenue"], 2765263)
        self.assertEqual((r["chiffres"]["valeur_comparaison"], r["chiffres"]["valeur_decoupe"]), (2820000, 2875296))
        self.assertEqual(r["fiabilite"], 85)
        m = {x["id"]: x for x in r["methodes"]}
        self.assertEqual((m["capitalisation"]["poids"], m["decoupe"]["poids"], m["dcf"]["poids"]), (1.0, 0.0, 0.0))
        self.assertTrue(any("préemption" in x for x in r["_rapport"]["sections"]["reserves"]["blocs"][0]["elements"]))
        self.assertEqual(r["_comparables"], {}, "pas de ventes DVF pour un immeuble en bloc")

    def test_immeuble_dcf_principal_et_bail_a_construction(self):
        d = self.immeuble(dcf={**self.H, "mode": "principal", "duree": 8})
        d["immeuble"] = {"loyers_en_place": 60000, "vacance_impayes": 5, "charges_non_recuperables": 9000, "taux_capitalisation": 5.5}
        d["bien"]["surface"] = 300
        _, r = lancer(d)
        self.assertEqual(r["valeur_retenue"], 898109)
        self.assertEqual(r["methodes"][0]["nom"], "Actualisation des flux")
        d = self.immeuble(dcf=self.H, droit={"type": "bail_construction", "duree_restante": 22, "redevance": 8000})
        d["immeuble"] = {"loyers_en_place": 90000, "vacance_impayes": 2, "charges_non_recuperables": 12000,
                         "taux_capitalisation": 5, "travaux": 30000}
        d["bien"]["surface"] = 450
        _, r = lancer(d)
        self.assertEqual(r["valeur_retenue"], 867717)

    def test_immeuble_saisie_manquante(self):
        d = self.immeuble()
        del d["immeuble"]["taux_capitalisation"]
        r, _ = lancer(d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("taux de capitalisation en bloc", r.stderr)
        d = self.immeuble()
        del d["immeuble"]["decoupe"]["frais"]
        r, _ = lancer(d)
        self.assertIn("frais, délais et marge", r.stderr)

    # ── lot 3 : terrain à bâtir ─────────────────────────────────────────────
    def terrain(self, ventes=12, **maj):
        with open(os.path.join(SKILL, "exemples", "dossier-terrain.json"), encoding="utf-8") as f:
            d = json.load(f)
        d["bien"].update(lat=LAT, lon=LON)
        d["donnees_publiques"] = {}
        if ventes:
            tmp = tempfile.mkdtemp()
            lignes = [{"id_mutation": f"T{i}", "nature_mutation": "Vente", "code_nature_culture": "AB", "type_local": "",
                       "id_parcelle": f"P{i}", "date_mutation": f"2024-{1 + i % 12:02d}-10", "surface_terrain": 500 + 25 * i,
                       "valeur_fonciere": (500 + 25 * i) * (300 + 5 * i)} for i in range(ventes)]
            lignes.append({**lignes[0], "id_mutation": "BATI", "type_local": "Maison"})  # vente bâtie : écartée
            lignes.append({**lignes[0], "id_mutation": "AGRI", "code_nature_culture": "T"})  # terre : écartée
            chemin = os.path.join(tmp, "terrains.json")
            with open(chemin, "w", encoding="utf-8") as f:
                json.dump({"data": lignes}, f)
            d["terrains_fichiers"] = [chemin]
        for k, v in maj.items():
            d["terrain"][k] = v
            if v is None:
                del d["terrain"][k]
        return d

    def test_terrain_parite_application(self):
        # Mêmes saisies passées à calculerTerrain de l'application (node, 03/12/2026) : 424 182 €,
        # comparaison 462 000 €, score 70 sans visite (+10 ici : visite extérieure).
        _, r = lancer(self.terrain())
        self.assertEqual(r["valeur_retenue"], 424182)
        self.assertEqual((r["chiffres"]["valeur_comparaison"], r["chiffres"]["valeur_compte_a_rebours"]), (462000, 424182))
        self.assertEqual(r["fiabilite"], 80)
        m = {x["id"]: x for x in r["methodes"]}
        self.assertEqual((m["compte_a_rebours"]["poids"], m["comparaison"]["poids"]), (1.0, 0.0))
        self.assertEqual(r["chiffres"]["references"], 10, "ventes bâties, terres agricoles et parcelles hors ½–2× écartées")

    def test_terrain_reference_dvf_et_zones_decroissantes(self):
        sys.path.insert(0, os.path.join(SKILL, "scripts"))
        from moteurs import terrain as T
        ventes = [{"id": i, "v": t * p, "t": t, "d": "2024-05-01"} for i, (t, p) in
                  enumerate([(400, 250), (500, 300), (600, 310), (700, 320), (800, 330), (900, 2000)])]
        ref = T.reference(ventes, 650)
        self.assertEqual((ref["n"], ref["prix_m2"], ref["surface_typique"]), (6, 315, 700))
        self.assertIn("taille voisine", ref["perimetre"])
        d = self.terrain(ventes=0, surface_plancher=None, divisible=None)
        r, _ = lancer(d)
        self.assertIn("dites s'il est divisible", r.stderr)
        d = self.terrain(ventes=0, surface_plancher=None, divisible=False, coef_surplus=0.4)
        _, r = lancer(d)
        self.assertEqual(r["valeur_retenue"], 600 * 420 + 500 * 420 * 0.4)

    def test_terrain_saisies_manquantes_et_bilan_negatif(self):
        r, _ = lancer(self.terrain(marge=None))
        self.assertIn("la marge du promoteur", r.stderr)
        r, _ = lancer(self.terrain(ventes=0, prix_reference_m2=None, surface_plancher=None))
        self.assertIn("ni ventes de terrains exploitables", r.stderr)
        _, r = lancer(self.terrain(cout_construction_m2=6000))
        self.assertEqual(r["valeur_retenue"], 462000, "bilan négatif : la comparaison seule")
        self.assertIsNone(next((x for x in r["methodes"] if x["id"] == "compte_a_rebours"), None))

    # ── lot 4 : murs de commerce, local d'activité, entrepôt ────────────────
    def commerce(self):
        with open(os.path.join(SKILL, "exemples", "dossier-commerce.json"), encoding="utf-8") as f:
            d = json.load(f)
        d["bien"].update(lat=LAT, lon=LON, code_commune="75111")
        d["donnees_publiques"] = {}
        return d

    def test_commerce_parite_application(self):
        # calculerMursCommerce de l'application, mêmes saisies (node, 03/12/2026) : 1 103 263 €, murs comparables
        # 1 021 500 €, score 85, indemnité d'éviction (perte du fonds) 290 000 €.
        _, r = lancer(self.commerce())
        self.assertEqual(r["valeur_retenue"], 1103263)
        self.assertEqual((r["chiffres"]["valeur_comparaison"], r["fiabilite"]), (1021500, 85))
        self.assertEqual(r["chiffres"]["cas"], "local occupé, loyer supérieur à la valeur locative")
        ev = r["chiffres"]["droit_au_bail"]
        self.assertEqual((ev["droit_bail"], ev["total"]), (131400, 290000))
        m = {x["id"]: x for x in r["methodes"]}
        self.assertEqual((m["capitalisation"]["poids"], m["dcf"]["poids"], m["comparaison"]["poids"]), (1.0, 0.0, 0.0))
        blocs = r["_rapport"]["sections"]["methodologie"]["blocs"]
        self.assertTrue(any("sans effet sur la valeur des murs" in b.get("texte", "") for b in blocs))

    def test_commerce_six_cas(self):
        d = self.commerce()
        c = d["commerce"]
        del c["droit_au_bail"]
        c["loyer"] = 48000
        r, _ = lancer(d)
        self.assertIn("déplafonnement est probable", r.stderr, "loyer sous la valeur locative : l'expert tranche")
        c.update(deplafonnement=False)
        _, r = lancer(d)
        self.assertEqual(r["chiffres"]["cas"], "local occupé, loyer inférieur, plafonné")
        self.assertEqual(r["methodes"][0]["valeur"], round(48000 / 0.065))
        c.update(deplafonnement=True)
        _, r = lancer(d)
        self.assertEqual(r["chiffres"]["cas"], "local occupé, loyer inférieur, déplafonnement probable")
        self.assertTrue(any("L.145-34" in x for x in r["_rapport"]["sections"]["reserves"]["blocs"][0]["elements"]))
        c.update(loyer=69000)
        _, r = lancer(d)
        self.assertEqual(r["chiffres"]["cas"], "local occupé, loyer proche de la valeur locative")
        c.update(occupation="libre", secteur="secondaire")
        r, _ = lancer(d)
        self.assertIn("vacance attendue", r.stderr)
        c.update(vacance_mois=6)
        _, r = lancer(d)
        self.assertEqual(r["chiffres"]["cas"], "local libre, secteur secondaire")
        c.update(secteur="actif")
        _, r = lancer(d)
        self.assertEqual(r["chiffres"]["cas"], "local libre, secteur actif")

    def test_commerce_saisies_et_coefficients(self):
        d = self.commerce()
        del d["commerce"]["valeur_locative_m2"]
        r, _ = lancer(d)
        self.assertIn("valeur locative de 1re zone", r.stderr)
        d = self.commerce()
        del d["commerce"]["zones"]["z2"]["coef"]
        r, _ = lancer(d)
        self.assertIn("coefficient de pondération de la zone « Zone 2 »", r.stderr)
        d = self.commerce()
        d["commerce"]["zones"]["z2"]["coef"] = 1.2
        r, _ = lancer(d)
        self.assertIn("sort de la fourchette usuelle", r.stderr)
        d["commerce"]["zones"]["z2"]["justification"] = "vitrine sur deux rues, profondeur faible"
        _, r = lancer(d)
        self.assertIn("+0 : 1 coefficient(s) hors fourchette", " ".join(r["fiabilite_detail"]))
        d = self.commerce()
        del d["commerce"]["droit_au_bail"]["fonds"]
        r, _ = lancer(d)
        self.assertIn("valeur du fonds de commerce", r.stderr)
        d = self.commerce()
        d["commerce"]["format"] = "entrepot"
        r, _ = lancer(d)
        self.assertIn("inconnue(s) pour le format entrepot", r.stderr)

    # ── lot 5 : bureaux ─────────────────────────────────────────────────────
    def bureaux(self):
        with open(os.path.join(SKILL, "exemples", "dossier-bureaux.json"), encoding="utf-8") as f:
            d = json.load(f)
        d["bien"].update(lat=LAT, lon=LON, code_commune="75111")
        d["donnees_publiques"] = {}
        return d

    def test_bureaux_parite_application(self):
        # calculerBureaux de l'application, mêmes saisies (node, 03/12/2026) : 4 074 151 €, comparaison 3 570 000 €, score 70.
        _, r = lancer(self.bureaux())
        self.assertEqual(r["valeur_retenue"], 4074151)
        self.assertEqual((r["chiffres"]["valeur_comparaison"], r["fiabilite"]), (3570000, 70))
        self.assertEqual(r["chiffres"]["cas"], "locaux occupés, loyer au-dessus du marché")
        self.assertTrue(r["chiffres"]["acte_en_main"])
        d = self.bureaux()
        d["bureaux"] = {"loyer_m2": 420, "taux": 4.75, "occupation": "libre", "vacance_mois": 9, "franchise_mois": 6,
                        "parkings": 20, "loyer_parking": 1800, "prix_m2": 9500, "travaux": 150000}
        d["bien"]["surface"] = 1200
        del d["dcf"]
        _, r = lancer(d)
        self.assertEqual((r["valeur_retenue"], r["chiffres"]["cas"]), (10543421, "locaux libres"))

    def test_bureaux_saisies_manquantes(self):
        d = self.bureaux()
        del d["bureaux"]["droits"]
        r, _ = lancer(d)
        self.assertIn("droits et frais de mutation", r.stderr, "taux acte en main : les droits sont une saisie")
        d = self.bureaux()
        del d["bureaux"]["indexation"]
        r, _ = lancer(d)
        self.assertIn("indexation annuelle du loyer", r.stderr)
        d = self.bureaux()
        d["bureaux"].update(occupation="libre")
        r, _ = lancer(d)
        self.assertIn("vacance attendue", r.stderr)
        d = self.bureaux()
        d["bureaux"]["parkings"] = 10
        r, _ = lancer(d)
        self.assertIn("place de stationnement", r.stderr)

    # ── lot 6 : hôtel, établissement en exploitation ───────────────────────
    def exemple(self, nom):
        with open(os.path.join(SKILL, "exemples", f"dossier-{nom}.json"), encoding="utf-8") as f:
            d = json.load(f)
        d["bien"].update(lat=LAT, lon=LON, code_commune="75111")
        d["donnees_publiques"] = {}
        return d

    def test_hotel_et_exploitation_parite_application(self):
        # calculerHotel et calculerExploitation de l'application, mêmes saisies (node, 03/12/2026).
        _, r = lancer(self.exemple("hotel"))
        self.assertEqual((r["valeur_retenue"], r["chiffres"]["valeur_comparaison"], r["fiabilite"]), (7578080, 7680000, 80))
        self.assertEqual(r["chiffres"]["cas"], "murs loués, loyer au-dessous de la méthode hôtelière")
        _, r = lancer(self.exemple("exploitation"))
        self.assertEqual((r["valeur_retenue"], r["chiffres"]["valeur_comparaison"], r["fiabilite"]), (9092079, 10080000, 85))
        self.assertTrue(r["chiffres"]["ca_comptes"])

    def test_exploitation_saisies_manquantes(self):
        d = self.exemple("exploitation")
        del d["exploitation"]["chiffre_affaires"]
        r, _ = lancer(d)
        self.assertIn("chiffre d'affaires des comptes", r.stderr)
        d["exploitation"].update(prix_unitaire=3100, occupation_pct=95)
        r, _ = lancer(d)
        self.assertIn("période du prix unitaire", r.stderr)
        d["exploitation"]["periode"] = "mois"
        _, r = lancer(d)
        self.assertFalse(r["chiffres"]["ca_comptes"])
        d = self.exemple("hotel")
        del d["hotel"]["effort_annexes"]
        r, _ = lancer(d)
        self.assertIn("recettes annexes", r.stderr)
        d = self.exemple("hotel")
        d["droit"] = {"type": "bail_construction", "duree_restante": 20}
        r, _ = lancer(d)
        self.assertIn("bail à construction n'est pas pris en charge", r.stderr)

    # ── lot 7 : bien d'exception ───────────────────────────────────────────
    def test_exception_parite_application(self):
        # calculerException de l'application, mêmes saisies (node, 03/12/2026) : 3 512 982 €, sol + construction 1 437 400 €, score 75.
        _, r = lancer(self.exemple("exception"))
        self.assertEqual((r["valeur_retenue"], r["chiffres"]["valeur_sol_construction"], r["fiabilite"]), (3512982, 1437400, 75))
        self.assertAlmostEqual(r["fourchette"][1] / r["valeur_retenue"], 1.15, places=4, msg="fourchette élargie à ±15 %")
        self.assertTrue(any("convenance" in x for b in r["_rapport"]["sections"]["methodologie"]["blocs"] for x in b.get("elements", [])))
        d = self.exemple("exception")
        d["exception"]["format"] = "chateau"
        _, r = lancer(d)
        self.assertIsNone(r["chiffres"]["valeur_sol_construction"], "pas de sol + construction pour un château")

    def test_exception_saisies_manquantes(self):
        for cle, msg in (("negociation", "marge de négociation"), ("dependances_coef", "coefficient des dépendances"),
                         ("nb_references", "nombre de références"), ("vetuste", "vétusté")):
            d = self.exemple("exception")
            del d["exception"][cle]
            r, _ = lancer(d)
            self.assertIn(msg, r.stderr)

    # ── lot 8 : bien rural ─────────────────────────────────────────────────
    def test_rural_parite_application(self):
        # calculerRural de l'application, mêmes saisies (node, 03/12/2026) : 1 038 900 €, fermages capitalisés 383 036 €, score 60.
        _, r = lancer(self.exemple("rural"))
        self.assertEqual((r["valeur_retenue"], r["chiffres"]["valeur_fermages"], r["fiabilite"]), (1038900, 383036, 60))
        self.assertEqual(r["chiffres"]["hectares"], 107)
        self.assertEqual([m["poids"] for m in r["methodes"]], [1.0, 0.0])

    def test_rural_saisies_manquantes(self):
        d = self.exemple("rural")
        del d["rural"]["terres_louees_prix_ha"]
        r, _ = lancer(d)
        self.assertIn("prix à l'hectare des terres louées", r.stderr)
        d = self.exemple("rural")
        d["rural"]["peuplement"] = 200000
        r, _ = lancer(d)
        self.assertIn("abattement sur le peuplement", r.stderr)
        d = self.exemple("rural")
        del d["rural"]["fermage_taux"]
        r, _ = lancer(d)
        self.assertIn("capitalisation des fermages", r.stderr)
        d = self.exemple("rural")
        d["rural"] = {}
        r, _ = lancer(d)
        self.assertIn("au moins une composante", r.stderr)

    def test_viager_parite_application(self):
        # bloc viager de l'application (_viagerSurvie, _viagerAnnuite), mêmes saisies (node, 03/12/2026).
        sys.path.insert(0, os.path.join(SKILL, "scripts"))
        from moteurs import viager as VI
        r = VI.calculer({"mode": "occupe", "credirentiers": [{"sexe": "F", "age": 78}], "taux_technique": 3,
                         "loyer_mensuel": 1450, "bouquet": 90000}, 450000, {})
        self.assertEqual((r["valeur_occupee"], r["duh"], r["bouquet"], r["rente_annuelle"]), (276142, 173858, 90000, 18629))
        r = VI.calculer({"mode": "occupe", "credirentiers": [{"sexe": "H", "age": 74}, {"sexe": "F", "age": 71}],
                         "taux_technique": 2.5, "loyer_mensuel": 1900, "bouquet": 120000}, 620000, {})
        self.assertEqual((r["valeur_occupee"], r["duh"], r["rente_annuelle"]), (268957, 351043, 9675))
        r = VI.calculer({"mode": "libre", "credirentiers": [{"sexe": "H", "age": 85}], "taux_technique": 4, "bouquet": 50000},
                        300000, {})
        self.assertEqual((r["valeur_occupee"], r["duh"], r["rente_annuelle"], r["ratio"]), (300000, 0, 48583, 1.0))
        r = VI.calculer({"mode": "occupe", "credirentiers": [{"sexe": "F", "age": 92}], "taux_technique": 3.5,
                         "loyer_mensuel": 1200, "bouquet": 400000}, 380000, {})
        self.assertEqual((r["valeur_occupee"], r["bouquet"], r["rente_annuelle"]), (326047, 326047, 0))

    def test_viager_sur_la_valeur_libre(self):
        d = self.exemple("viager")
        d["bien"]["type"] = d["bien"].pop("nature")
        del d["viager"]
        _, libre = lancer(d)  # le même logement, évalué libre
        _, r = lancer(self.exemple("viager"))
        v = r["viager"]
        self.assertAlmostEqual(v["valeur_libre"], libre["valeur_pleine_propriete"], delta=500)
        self.assertAlmostEqual(r["valeur_retenue"] / libre["valeur_retenue"], v["ratio"], delta=0.002)
        self.assertAlmostEqual(v["duh"], 1950 * 12 * v["facteur"], delta=15)
        self.assertEqual(v["valeur_libre"] - v["duh"], v["valeur_occupee"])
        self.assertIn("viager occupé", r["_rapport"]["sections"]["designation"]["blocs"][0]["paires"][1][1])
        self.assertIn("viager", r["_rapport"]["sections"])
        self.assertTrue(any(x.startswith("Viager :") for x in r["_rapport"]["sections"]["reserves"]["blocs"][0]["elements"]))

    def test_viager_saisies_manquantes(self):
        for champ, msg in (("mode", "viager.mode"), ("taux_technique", "taux technique"), ("loyer_mensuel", "loyer de marché mensuel"),
                           ("bouquet", "bouquet"), ("credirentiers", "crédirentiers")):
            d = self.exemple("viager")
            del d["viager"][champ]
            r, _ = lancer(d)
            self.assertNotEqual(r.returncode, 0, champ)
            self.assertIn(msg, r.stderr)
        d = self.exemple("viager")
        d["bien"]["nature"] = "bureaux"
        r, _ = lancer(d)
        self.assertIn("appartement ou maison", r.stderr)
        d = self.exemple("viager")
        d["droit"] = {"type": "nue_propriete", "age_usufruitier": 70}
        r, _ = lancer(d)
        self.assertIn("pleine propriété", r.stderr)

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


class TestMoteurApplication(unittest.TestCase):
    """Le dossier passe par le moteur de l'application (hors ligne, ventes de test, horloge figée)."""

    def dossier(self, **bien):
        d = base(**bien)
        d.pop("methode_unique")
        d.update(moteur="application", horloge="2026-01-15T10:00:00Z")
        return d

    def test_valeur_du_moteur_et_de_sa_grille(self):
        _, r = lancer(self.dossier(bruit="modere", luminosite="faible"))
        self.assertEqual(r["moteur"], "application")
        m = r["moteur_application"]
        self.assertEqual(r["valeur_retenue"], round(m["cascade"][-1][1]))
        self.assertEqual(m["entree"]["f"]["expBruit"], "modere")
        self.assertLess(m["curseurs"]["luminosite"], 0)
        self.assertEqual(r["fourchette"], [round(r["valeur_retenue"] * 0.92), round(r["valeur_retenue"] * 1.08)])
        self.assertEqual(sum(1 for v in m["ventes"] if v["retenue"]), 
                         len(next(b for b in r["_rapport"]["sections"]["annexe_comparables"]["blocs"] if b.get("brut"))["brut"]))
        p = {x["id"]: x["poids"] for x in r["methodes"]}
        self.assertEqual(p["comparaison"], 1.0)

    def test_curseur_regle_par_l_expert(self):
        d = self.dossier(bruit="modere")
        d["decotes"] = {"bruit": {"valeur": -0.02, "justification": "Double vitrage récent."}}
        _, r = lancer(d)
        self.assertEqual(r["moteur_application"]["curseurs"]["bruit"], -0.02)
        self.assertIn("Double vitrage récent.", [l["justification"] for l in r["decotes"]])

    def test_vente_decochee(self):
        _, r = lancer(self.dossier())
        cle = next(v["cle"] for v in r["moteur_application"]["ventes"] if v["retenue"])
        d = self.dossier()
        d["comparables_choix"] = {"exclure": {cle: "vente entre apparentés"}}
        _, r2 = lancer(d)
        self.assertFalse(next(v for v in r2["moteur_application"]["ventes"] if v["cle"] == cle)["retenue"])


    def test_reserve_fiscale_seulement_si_le_filtre_est_applique(self):
        def reserves(d):
            _, r = lancer(d)
            return " ".join(next(b for b in r["_rapport"]["sections"]["reserves"]["blocs"])["elements"])
        d = self.dossier()
        d["mission"]["finalite"] = "succession"
        self.assertNotIn("ventes antérieures à la date de valeur", reserves(d))
        d["moteur"] = "skill"
        d["methode_unique"] = {"justification": "test"}
        self.assertIn("ventes antérieures à la date de valeur", reserves(d))


if __name__ == "__main__":
    unittest.main()
