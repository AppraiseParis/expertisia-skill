"""Barèmes du moteur résidentiel de l'application, recopiés tels quels.

Source : bloc moteur d'`app.html` (Expertisia), extrait par l'application vers
`functions/api/expertise.js`. Chaque constante porte le nom de son original JavaScript.
Ces tables sont des calibrages du moteur, pas des prescriptions de la Charte : la Charte fonde
les méthodes, pas ces pourcentages (l'application le dit à chaque table, ce fichier aussi).
"""

# JS : VETUSTOMETRE — poids des lots dans la vétusté (méthode du coût de remplacement)
VETUSTOMETRE = {
    "gros_oeuvre": 0.368, "charpente_couverture": 0.077, "terrassement_vrd": 0.065,
    "plomberie": 0.059, "chauffage": 0.057, "cloisons_isolation": 0.054,
    "electricite": 0.051, "peinture": 0.051, "menuiseries_int": 0.043,
    "menuiseries_ext": 0.029, "facades": 0.022, "serrurerie": 0.021,
    "revetements_sols": 0.019, "carrelage": 0.017, "enrobes": 0.015,
    "travaux_divers": 0.014, "vmc": 0.013, "courants_faibles": 0.012, "etancheite": 0.010,
}

# JS : DUREE_VIE_LOTS — durée de vie de chaque lot, en années
DUREE_VIE_LOTS = {
    "gros_oeuvre": 100, "charpente_couverture": 40, "terrassement_vrd": 60,
    "plomberie": 30, "chauffage": 20, "cloisons_isolation": 40,
    "electricite": 30, "peinture": 10, "menuiseries_int": 30,
    "menuiseries_ext": 25, "facades": 30, "serrurerie": 30,
    "revetements_sols": 15, "carrelage": 30, "enrobes": 25,
    "travaux_divers": 20, "vmc": 20, "courants_faibles": 20, "etancheite": 20,
}

# JS : COUT_CONSTRUCTION_BASE / _COEF / _M2 — coût de reconstruction à neuf, €/m² hors terrain (juin 2026)
COUT_CONSTRUCTION_BASE = {"tendu": 2200, "moyen": 1800, "detendu": 1500}
COUT_CONSTRUCTION_COEF = 1.00
COUT_CONSTRUCTION_M2 = {k: int(__import__("math").floor(v * COUT_CONSTRUCTION_COEF + 0.5)) for k, v in COUT_CONSTRUCTION_BASE.items()}

# JS : NEGO_MARGE / _negoMarge — marge de négociation (prix affiché → prix signé) selon la tension du marché,
# table datée de l'application (T1 2026) ; zone lue comme expertiseZoneCout
NEGO_MARGE_DATE = "T1 2026"
NEGO_MARGE = {"tendu": 0.032, "moyen": 0.054, "detendu": 0.080}


def zone_tension(st):
    """JS : expertiseZoneCout — tendu (zone TLV ou tension élevée), moyen, détendu."""
    tension = (st or {}).get("tension") or "Moyenne"
    if (st or {}).get("tlv") or tension == "Élevée":
        return "tendu"
    return "moyen" if tension == "Moyenne" else "detendu"

# JS : EXPERTISE_COEFS — coefficients d'ajustement de la méthode par comparaison
EXPERTISE_COEFS = {
    "etat": {"neuf": 1.15, "tresbon": 1.05, "bon": 1.0, "moyen": 0.90, "renover": 0.80, "lourd": 0.65},
    "etat_label": {"neuf": "Neuf/refait", "tresbon": "Très bon", "bon": "Bon (réf.)", "moyen": "Moyen",
                   "renover": "À rénover", "lourd": "Rénov. lourde"},
    "etage_avec_asc": {0: 0.90, 1: 0.98, 2: 1.0, 3: 1.03, 4: 1.05, 5: 1.07, "dernier": 1.10},
    "etage_sans_asc": {0: 0.90, 1: 0.98, 2: 1.0, 3: 1.0, 4: 0.97, 5: 0.94, "dernier": 1.05},
    "sans_asc_familial": {3: 0.15, 4: 0.20, 5: 0.25},
    "vue": {"standard": 1.0, "degagee": 1.05, "exceptionnelle": 1.15},
    "vue_label": {"standard": "Standard (réf.)", "degagee": "Dégagée", "exceptionnelle": "Exceptionnelle"},
    "visavis": {"aucun": 1.0, "modere": 0.97, "fort": 0.92},
    "visavis_label": {"aucun": "Aucun (dégagé)", "modere": "Modéré (>10m)", "fort": "Fort (<10m)"},
    "cote": {"cour": 1.03, "mixte": 1.0, "rue": 0.95},
    "cote_label": {"cour": "Sur cour (+3%)", "mixte": "Traversant (réf.)", "rue": "Sur rue (-5%)"},
    # Valeur verte, référence D = 1 (Notaires de France, transactions 2024)
    "dpe": {"A": 1.16, "B": 1.12, "C": 1.06, "D": 1.0, "E": 0.96, "F": 0.92, "G": 0.88},
    "dpe_maison": {"A": 1.17, "B": 1.13, "C": 1.07, "D": 1.0, "E": 0.91, "F": 0.82, "G": 0.75},
    "dpe_zones": {},
    "dpe_regions": {
        "source": "Notaires de France, valeur verte des logements, transactions 2024 (analyse détaillée, décembre 2025 ; calcul ADNOV, bases BIEN et Perval)",
        "appartement": {
            "hdf": [None, None, -7, -14, -19], "nor": [15, 7, -4, -8, -18], "bre": [13, 6, -3, -11, -20], "pdl": [11, 4, -5, -10, -15],
            "cvl": [None, None, None, None, -15], "ges": [12, 6, -8, -13, -24], "bfc": [13, 4, -6, -16, -25], "naq": [12, 5, -8, -13, -22],
            "ara": [11, 5, -6, -9, -15], "occ": [20, 7, -5, -9, -14], "pac": [13, 6, -5, -10, -21],
            "paris": [None, None, -2, -6, -10], "pc": [8, 3, -3, -7, -14], "gc": [7, 3, -4, -9, -17],
        },
        "maison": {
            "hdf": [12, 7, -10, -21, -29], "nor": [13, 6, -7, -17, -24], "bre": [13, 6, -9, -19, -22], "pdl": [11, 6, -9, -18, -24],
            "cvl": [14, 7, -10, -20, -27], "ges": [17, 11, -11, -21, -30], "bfc": [17, 8, -9, -21, -29], "naq": [16, 8, -11, -23, -32],
            "ara": [12, 6, -7, -17, -24], "occ": [19, 9, -10, -16, -21], "pac": [12, 5, -8, -12, -20],
            "paris": [None, None, -3, -7, -11], "pc": [None, None, -3, -7, -11], "gc": [8, 4, -5, -11, -16],
        },
        "libelles": {"hdf": "Hauts-de-France", "nor": "Normandie", "bre": "Bretagne", "pdl": "Pays de la Loire",
                     "cvl": "Centre-Val de Loire", "ges": "Grand Est", "bfc": "Bourgogne-Franche-Comté",
                     "naq": "Nouvelle-Aquitaine", "ara": "Auvergne-Rhône-Alpes", "occ": "Occitanie",
                     "pac": "Provence-Alpes-Côte d'Azur", "paris": "Paris", "pc": "petite couronne", "gc": "grande couronne"},
        "departements": "02,59,60,62,80:hdf|14,27,50,61,76:nor|22,29,35,56:bre|44,49,53,72,85:pdl|18,28,36,37,41,45:cvl|"
                        "08,10,51,52,54,55,57,67,68,88:ges|21,25,39,58,70,71,89,90:bfc|16,17,19,23,24,33,40,47,64,79,86,87:naq|"
                        "01,03,07,15,26,38,42,43,63,69,73,74:ara|09,11,12,30,31,32,34,46,48,65,66,81,82:occ|04,05,06,13,83,84:pac|"
                        "75:paris|92,93,94:pc|77,78,91,95:gc",
    },
    "occupation_decote": 0.10,
}

# JS : DECOTES_CONFIG — curseurs de la grille de décotes (familles, bornes, plafonds)
DECOTES_CONFIG = {
    "commercialite": {"label": "Commercialité", "plafond": -0.45, "plafondSurcote": 0.30, "items": {
        "etage": {"label": "Étage / RDC", "min": -0.35, "max": 0.20},
        "bruit": {"label": "Bruit", "min": -0.25, "max": 0.03},
        "visavis": {"label": "Vis-à-vis / Intimité", "min": -0.25, "max": 0.05},
        "luminosite": {"label": "Luminosité", "min": -0.20, "max": 0.12},
        "vue": {"label": "Vue", "min": -0.15, "max": 0.30},
        "plan": {"label": "Plan / Distribution", "min": -0.15, "max": 0.08},
        "standing": {"label": "Standing immeuble", "min": -0.15, "max": 0.20},
        "exposition": {"label": "Exposition / Orientation", "min": -0.05, "max": 0.08},
        "surface_typo": {"label": "Typologie / Surface", "min": -0.15, "max": 0.08},
        "localisation": {"label": "Localisation micro", "min": -0.15, "max": 0.12},
    }},
    "couts": {"label": "Coûts objectivables", "plafond": None, "items": {
        "etat_interieur": {"label": "État / vétusté du bien", "min": -0.30, "max": 0.15},
        "vetuste_immeuble": {"label": "État / vétusté immeuble / copro", "min": -0.25, "max": 0.10},
        "dpe": {"label": "DPE / Énergie", "min": -0.20, "max": 0.05},
        "copropriete": {"label": "Copropriété / Charges", "min": -0.25, "max": 0.08},
    }},
    "droit_risque": {"label": "Droit & Risque", "plafond": -0.50, "items": {
        "occupation": {"label": "Occupation locative", "min": -0.70, "max": 0.0},
        "juridique": {"label": "Risque juridique", "min": -0.30, "max": 0.0},
        "technique": {"label": "Risques techniques", "min": -0.25, "max": 0.0},
        "liquidite": {"label": "Liquidité", "min": -0.20, "max": 0.0},
    }},
}

# JS : ANNEXES_COEF (libellés seulement : le moteur lit le coefficient saisi) → ANNEXES_COEF_BY_ID
ANNEXES_LABEL = {
    "expAxTerrasse": "Terrasse / balcon", "expAxMansarde": "Parties mansardées", "expAxJardin": "Jardin",
    "expAxCave": "Cave (surfacique)", "expAxMezzanine": "Mezzanine",
    "expMxNiveaux": "Niveaux & combles habitables", "expMxSousSol": "Sous-sol", "expMxCombles": "Combles",
    "expMxGarage": "Garage en annexe", "expMxTerrasse": "Terrasse / balcon", "expMxJardin": "Jardin",
}

# JS : REFERENTIEL.charte_fr — décotes (non-cumul), pondération des méthodes, surfaces des annexes
REFERENTIEL = {
    "charte_fr": {
        "decotes": {"nonCumul": {
            "clustersCorreles": [["luminosite", "exposition"], ["visavis"]],
            "clusterRdc": ["etage", "luminosite", "visavis"],
            "rdcSeuil": 0,
            "facteursAmortis": [1.0, 0.5, 0.3],
            "facteurAmortiSecondaire": 0.5,
        }},
        "ponderation": {
            "appartement": {
                "libre": {"comparaison": 1.00, "capitalisation": 0},
                "loue_tres_sousmarche": {"comparaison": 0.40, "capitalisation": 0.60},
                "loue_sousmarche": {"comparaison": 0.50, "capitalisation": 0.50},
                "loue_marche": {"comparaison": 0.60, "capitalisation": 0.40},
                "defaut": {"comparaison": 0.65, "capitalisation": 0.35},
            },
            "maison": {
                "libre": {"comparaison": 1.00, "capitalisation": 0, "cout": 0},
                "peu_de_ventes": {"comparaison": 1.00, "capitalisation": 0, "cout": 0},
                "seuilVentes": 3,
            },
            "seuilSousMarche": 0.90, "seuilTresSousMarche": 0.75,
            "divergence": {"seuil": 0.20, "message": "Les deux méthodes (comparaison vs capitalisation) divergent fortement — prudence : la valeur s'appuie en priorité sur la méthode la plus étayée par les comparables."},
        },
        "surfaces": {
            "carrez": 1.0,
            "terrasse_ratio": 0.20,
            "jardin_m2": {"tendu": 300, "moyen": 150, "detendu": 80},
            "parking": {"tendu": 25000, "moyen": 15000, "detendu": 8000},
            "cave": {"tendu": 8000, "moyen": 5000, "detendu": 3000},
            "piscine": 25000,
            "coefBornes": {"min": 0.0, "max": 1.0},
            "ratioUtileHorsOeuvre": 0.80,
            "annexesHorsOeuvre": ["expMxSousSol", "expMxCombles", "expMxGarage"],
        },
    },
}

# JS : SURFACE_PAR_PIECE_REF — m² attendus par pièce
SURFACE_PAR_PIECE_REF = {1: 28, 2: 22, 3: 20, 4: 18, 5: 17}

# JS : AGE_APPARENT_ETAT — âge apparent du second œuvre selon l'état déclaré
AGE_APPARENT_ETAT = {"neuf": 3, "tresbon": 8, "bon": 15, "moyen": 25}

# JS : VIAGER_TABLE — table de mortalité INSEE 2020-2022 (tableau 68), survivants de 40 à 104 ans
VIAGER_TABLE = {
    "age0": 40, "source": "INSEE, table de mortalité 2020-2022 (tableau 68)",
    "H": [97589, 97444, 97286, 97112, 96924, 96725, 96499, 96261, 95996, 95703, 95387, 95036, 94651, 94226, 93763, 93267, 92732, 92139, 91500, 90805, 90058, 89241, 88346, 87378, 86332, 85228, 84050, 82765, 81442, 80042, 78574, 77033, 75410, 73703, 71893, 69977, 67946, 65763, 63464, 61016, 58390, 55629, 52708, 49607, 46306, 42813, 39166, 35383, 31465, 27519, 23612, 19831, 16257, 12945, 10033, 7519, 5466, 3825, 2587, 1703, 1083, 657, 381, 222, 132],
    "F": [98757, 98688, 98608, 98523, 98429, 98327, 98214, 98092, 97954, 97804, 97632, 97444, 97233, 97009, 96762, 96498, 96215, 95912, 95581, 95223, 94834, 94417, 93965, 93475, 92945, 92375, 91763, 91112, 90426, 89693, 88906, 88047, 87130, 86157, 85107, 83937, 82657, 81249, 79699, 78014, 76148, 74056, 71731, 69160, 66314, 63175, 59749, 55991, 51900, 47544, 42941, 38106, 33125, 28238, 23521, 19097, 15090, 11552, 8566, 6127, 4257, 2832, 1815, 1120, 664],
}

# JS : DECOTE_REFERENTIEL (entrées que lit referentielForSlider) — fourchettes documentées, en %
DECOTE_REFERENTIEL = {
    "occupation_bail": {"min": 5, "max": 20},
    "occupation_protege": {"min": 15, "max": 40},
    "loi1948": {"min": 30, "max": 70},
    "indivision_simple": {"min": 5, "max": 20},
    "dpe_f": {"min": 7, "max": 8},
    "dpe_g": {"min": 12, "max": 13},
    "dpe_f_maison": {"min": 18, "max": 19},
    "dpe_g_maison": {"min": 24, "max": 25},
    "bruit": {"min": 5, "max": 25},
    "vis_a_vis": {"min": 5, "max": 15},
    "fiscal_indivision": {"min": 10, "max": 20},
    "fiscal_bail_habitation": {"min": 10, "max": 20},
}
