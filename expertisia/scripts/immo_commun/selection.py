"""Choix des comparables : parmi les ventes DVF du secteur, les N plus semblables au bien.

La valeur ne part plus de la médiane de toutes les ventes du rayon, mais d'une sélection :

1. Filtres d'admission (une vente qui en échoue un est écartée, avec sa raison) :
   même type (déjà assuré par la recomposition DVF), distance, ancienneté de la vente,
   écart de surface, écart de pièces, vente avec dépendance (cave, parking) quand le bien
   n'en a pas, prix au m² aberrant (hors des clôtures IQR ET loin de la médiane).
   Les seuils dépendent de la densité du secteur : ville (seuils serrés) ou rural (plus larges).
2. Score de similarité de 0 à 100 pour chaque vente admise : moyenne pondérée de la proximité,
   de la récence, de l'écart de surface, de l'écart de pièces et de l'étage quand il est connu
   des deux côtés. Les poids et les seuils sont dans le barème (`selection:`), chacun justifié.
3. Les N meilleurs scores sont retenus (N entre `nombre.min` et `nombre.max`). S'il en manque,
   on élargit dans cet ordre : rayon (× 1,5 jusqu'au plafond), ancienneté, surface. Chaque
   élargissement est noté.
4. L'expert ou l'agent peut forcer l'inclusion ou l'exclusion d'une vente par son identifiant
   de mutation. En expertise, une exclusion sans motif est refusée.

Rien ne disparaît : chaque vente proche non retenue garde la raison de son exclusion, et
l'ensemble des ventes du rayon reste décrit comme contexte de marché.
Le calcul est déterministe : mêmes ventes, même barème, même choix → même sélection.
"""
import copy
import datetime as dt
import statistics

# Valeurs par défaut, reprises du filtre validé en production (Expertisia, v1.6.8).
# Un barème peut les surcharger sous la clé `selection:` (même forme).
DEFAUT = {
    "nombre": {"valeur": {"min": 8, "max": 12}, "plage": [3, 30],
               "justification": "Assez de ventes pour qu'une médiane soit stable, assez peu pour qu'elles se ressemblent "
                                "vraiment. La Charte de l'expertise demande des termes de comparaison pertinents, pas nombreux.",
               "source": "Charte de l'expertise (6ᵉ éd.), méthode par comparaison ; usage des experts"},
    "surface_tolerance": {"valeur": {"ville": 0.15, "rural": 0.30}, "plage": [0.05, 0.6],
                          "justification": "Le prix au m² varie avec la taille du logement : ± 15 % en ville où les ventes "
                                           "abondent, ± 30 % en zone peu dense pour en trouver assez.",
                          "source": "Filtre des comparables Expertisia, seuils validés"},
    "anciennete_mois": {"valeur": {"ville": 24, "rural": 36}, "plage": [6, 72],
                        "justification": "Une vente ancienne reflète un autre marché, même indexée : 24 mois en ville, "
                                         "36 mois en zone peu dense.",
                        "source": "Filtre des comparables Expertisia, seuils validés"},
    "pieces_ecart_max": {"valeur": 1, "plage": [0, 3],
                         "justification": "Un studio et un quatre-pièces ne se vendent pas au même prix au m².",
                         "source": "Usage des experts"},
    "aberrant": {"valeur": {"iqr": 1.5, "ecart_mediane": 0.25}, "plage": [0.1, 3],
                 "justification": "Une vente n'est dite aberrante que si elle sort des clôtures de Tukey (1,5 × l'écart "
                                  "interquartile) ET s'écarte de plus de 25 % de la médiane : on évite d'écarter à tort.",
                 "source": "Filtre des comparables Expertisia ; Tukey (1977)"},
    "densite": {"valeur": {"rayon_m": 1000, "mois": 24, "ventes_ville": 40}, "plage": [1, 5000],
                "justification": "Le secteur est traité en ville s'il compte au moins 40 ventes du même type à moins "
                                 "d'1 km sur 24 mois ; sinon en zone peu dense. Dans le doute, seuils larges.",
                "source": "Filtre des comparables Expertisia (signal tiré de la donnée)"},
    "poids": {"valeur": {"distance": 0.35, "anciennete": 0.25, "surface": 0.25, "pieces": 0.10, "etage": 0.05},
              "plage": [0, 1],
              "justification": "La localisation pèse le plus sur le prix, puis la date et la taille ; les pièces et "
                               "l'étage affinent. Un critère inconnu (étage absent des DVF) sort du calcul et les "
                               "autres poids sont renormalisés.",
              "source": "Usage des experts ; Charte de l'expertise (6ᵉ éd.), choix des termes de comparaison"},
}


def config(b=None, nombre=None):
    """Paramètres de sélection : défauts, surchargés par `selection:` du barème, puis par `nombre`."""
    cfg = copy.deepcopy(DEFAUT)
    for k, e in ((b or {}).get("selection") or {}).items():
        if k in cfg and isinstance(e, dict) and "valeur" in e:
            v = e["valeur"]
            cfg[k] = {**cfg[k], **e, "valeur": ({**cfg[k]["valeur"], **v} if isinstance(v, dict) else v)}
        elif k in cfg:
            cfg[k]["valeur"] = e
    if nombre:
        cfg["nombre"]["valeur"] = {"min": int(nombre[0]), "max": int(nombre[1])}
    return cfg


def verifier(cfg):
    """Erreurs de forme du bloc `selection` (vide si tout va bien)."""
    err = []
    n = cfg["nombre"]["valeur"]
    if not (1 <= n["min"] <= n["max"]):
        err.append(f"selection.nombre : min {n['min']} et max {n['max']} incohérents")
    if sum(cfg["poids"]["valeur"].values()) <= 0:
        err.append("selection.poids : au moins un poids positif")
    for k, e in cfg.items():
        if not str(e.get("justification", "")).strip():
            err.append(f"selection.{k} : justification absente")
    return err


def _v(cfg, k):
    return cfg[k]["valeur"]


def _mois(d, dv):
    return abs((dv - dt.date.fromisoformat(d)).days) / 30.44


def _a_une_dependance(bien):
    return bool(bien.get("cave") or bien.get("parking") or bien.get("dependances") or bien.get("avec_dependance"))


def densite(ventes, bien, cfg, dv):
    """'ville' ou 'rural' : saisie (bien.densite), sinon comptage des ventes du secteur."""
    if bien.get("densite") in ("ville", "rural"):
        return bien["densite"], "saisie"
    p = _v(cfg, "densite")
    n = sum(1 for v in ventes if v.get("distance_m") is not None and v["distance_m"] <= p["rayon_m"]
            and _mois(v["date"], dv) <= p["mois"])
    if n >= p["ventes_ville"]:
        return "ville", f"{n} ventes du même type à moins de {p['rayon_m']} m sur {p['mois']} mois"
    return "rural", f"seulement {n} ventes du même type à moins de {p['rayon_m']} m sur {p['mois']} mois"


def clotures(prix):
    """Clôtures de Tukey et médiane, ou None s'il y a moins de 10 prix."""
    if len(prix) < 10:
        return None
    q1, _, q3 = statistics.quantiles(prix, n=4)
    return q1, q3, statistics.median(prix)


def _aberrant(pm2, cl, cfg):
    if not cl:
        return None
    q1, q3, med = cl
    a = _v(cfg, "aberrant")
    bas, haut = q1 - a["iqr"] * (q3 - q1), q3 + a["iqr"] * (q3 - q1)
    if (pm2 < bas or pm2 > haut) and abs(pm2 / med - 1) > a["ecart_mediane"]:
        sens = "bas" if pm2 < med else "haut"
        return f"prix au m² aberrant ({sens} : {pm2:,} €/m² pour une médiane locale de {round(med):,} €/m²)".replace(",", " ")
    return None


def _motifs_exclusion(v, bien, cfg, etat, dv, cl):
    m = []
    if v.get("distance_m") is None or v["distance_m"] > etat["rayon"]:
        m.append(f"à plus de {etat['rayon']} m")
    if _mois(v["date"], dv) > etat["anciennete"]:
        m.append(f"vente de plus de {etat['anciennete']} mois")
    s = bien.get("surface")
    if s and abs(v["surface"] / s - 1) > etat["tolerance"]:
        m.append(f"surface {v['surface']:.0f} m² hors de ± {round(etat['tolerance'] * 100)} %")
    p, ecart = bien.get("pieces"), _v(cfg, "pieces_ecart_max")
    if p and v.get("pieces") and abs(v["pieces"] - p) > ecart:
        m.append(f"{v['pieces']} pièces (le bien en a {p})")
    if v.get("dependances") and not _a_une_dependance(bien):
        m.append("vendue avec une dépendance (cave, parking) alors que le bien n'en a pas : prix au m² gonflé")
    ab = _aberrant(v["prix_m2"], cl, cfg)
    if ab:
        m.append(ab)
    return m


def score(v, bien, cfg, etat, dv):
    """Score de 0 à 100 et composantes (chacune de 0 à 1)."""
    w = dict(_v(cfg, "poids"))
    c = {"distance": max(0.0, 1 - (v.get("distance_m") or 0) / max(etat["rayon"], 1)),
         "anciennete": max(0.0, 1 - _mois(v["date"], dv) / max(etat["anciennete"], 1))}
    s = bien.get("surface")
    c["surface"] = max(0.0, 1 - abs(v["surface"] / s - 1) / max(etat["tolerance"], 0.01)) if s else None
    p = bien.get("pieces")
    if p and v.get("pieces"):
        d = abs(v["pieces"] - p)
        c["pieces"] = 1.0 if d == 0 else (0.5 if d == 1 else 0.0)
    else:
        c["pieces"] = None
    e = bien.get("etage")
    c["etage"] = (max(0.0, 1 - min(abs(v["etage"] - e), 3) / 3)
                  if e is not None and v.get("etage") is not None and bien.get("type") != "maison" else None)
    tot = sum(w[k] for k in c if c[k] is not None and w.get(k))
    sc = sum(w[k] * c[k] for k in c if c[k] is not None and w.get(k)) / tot if tot else 0
    return round(100 * sc, 1), {k: (round(x, 3) if x is not None else None) for k, x in c.items()}


def motif_lisible(v, bien, dv):
    d, mo = v.get("distance_m"), _mois(v["date"], dv)
    out = []
    if d is not None:
        out.append(("très proche" if d <= 300 else "proche" if d <= 700 else "plus éloignée") + f" ({d} m)")
    out.append(("récente" if mo <= 12 else "assez récente" if mo <= 24 else "plus ancienne") + f" ({round(mo)} mois)")
    s = bien.get("surface")
    if s:
        e = v["surface"] / s - 1
        out.append(("surface très voisine" if abs(e) <= 0.05 else "surface voisine" if abs(e) <= 0.15 else "surface plus éloignée")
                   + f" ({e * 100:+.0f} %)")
    p = bien.get("pieces")
    if p and v.get("pieces"):
        out.append("même nombre de pièces" if v["pieces"] == p else f"{v['pieces']} pièces")
    return ", ".join(out)


def _ids(x):
    if not x:
        return {}
    if isinstance(x, dict):
        return {str(k): (m or "") for k, m in x.items()}
    return {str(k): "" for k in x}


class ChoixRefuse(ValueError):
    pass


def selectionner(ventes, bien, cfg=None, choix=None, rayon=500, rayon_max=2000, date_valeur=None,
                 anterieures_seulement=False, motif_obligatoire=False, elargir_criteres=True, tolerance=None):
    """Choisit les comparables parmi `ventes` (sortie de dvf.recomposer, avec `distance_m`).

    `bien` : surface, pieces, etage, type, cave/parking, densite (facultatif).
    `choix` : {"inclure": [id] ou {id: motif}, "exclure": {id: motif}}.
    `elargir_criteres` : False pour n'élargir que le rayon (quand l'appelant peut réinterroger
    DVF plus loin avant de relâcher l'ancienneté ou la surface).
    """
    cfg = cfg or config()
    dv = dt.date.fromisoformat(date_valeur) if date_valeur else dt.date.today()
    choix = choix or {}
    inclure, exclure = _ids(choix.get("inclure")), _ids(choix.get("exclure"))
    if motif_obligatoire:
        sans = [k for k, m in exclure.items() if not str(m).strip()]
        if sans:
            raise ChoixRefuse("exclusion sans motif refusée pour : " + ", ".join(sans))
    connues = {str(v["id_mutation"]) for v in ventes}
    inconnues = [k for k in list(inclure) + list(exclure) if k not in connues]
    if inconnues:
        raise ChoixRefuse("identifiant(s) de mutation absent(s) des ventes interrogées : " + ", ".join(inconnues))
    commun = set(inclure) & set(exclure)
    if commun:
        raise ChoixRefuse("vente à la fois incluse et exclue : " + ", ".join(sorted(commun)))

    pool = [dict(v) for v in ventes]
    if anterieures_seulement:
        pool = [v for v in pool if dt.date.fromisoformat(v["date"]) <= dv]
    zone, zone_src = densite(pool, bien, cfg, dv)
    etat = {"rayon": rayon, "anciennete": _v(cfg, "anciennete_mois")[zone],
            "tolerance": tolerance if tolerance is not None else _v(cfg, "surface_tolerance")[zone]}
    nmin, nmax = _v(cfg, "nombre")["min"], _v(cfg, "nombre")["max"]
    larges = {"anciennete": max(_v(cfg, "anciennete_mois").values()),
              "tolerance": max(etat["tolerance"], max(_v(cfg, "surface_tolerance").values()))}
    elargissements = []

    def passe():
        proches = [v for v in pool if v.get("distance_m") is not None and v["distance_m"] <= etat["rayon"]]
        cl = clotures([v["prix_m2"] for v in proches])
        for v in pool:
            v["motifs_exclusion"] = _motifs_exclusion(v, bien, cfg, etat, dv, cl)
        return proches, [v for v in pool if not v["motifs_exclusion"] and str(v["id_mutation"]) not in exclure]

    proches, admises = passe()
    while len(admises) < nmin:
        if etat["rayon"] < rayon_max:
            r = min(rayon_max, int(etat["rayon"] * 1.5))
            elargissements.append(f"rayon porté de {etat['rayon']} à {r} m")
            etat["rayon"] = r
        elif elargir_criteres and etat["anciennete"] < larges["anciennete"]:
            elargissements.append(f"ancienneté portée de {etat['anciennete']} à {larges['anciennete']} mois")
            etat["anciennete"] = larges["anciennete"]
        elif elargir_criteres and etat["tolerance"] < larges["tolerance"]:
            elargissements.append(f"tolérance de surface portée de ± {round(etat['tolerance'] * 100)} % "
                                  f"à ± {round(larges['tolerance'] * 100)} %")
            etat["tolerance"] = larges["tolerance"]
        else:
            break
        proches, admises = passe()

    for v in pool:
        v["score"], v["score_detail"] = score(v, bien, cfg, etat, dv)
    admises.sort(key=lambda v: (-v["score"], v.get("distance_m") or 0, v["date"], str(v["id_mutation"])))
    forcees = [v for v in pool if str(v["id_mutation"]) in inclure]
    for v in forcees:
        v["force"] = "inclusion"
        v["motif"] = "incluse par l'expert" + (f" : {inclure[str(v['id_mutation'])]}" if inclure[str(v["id_mutation"])] else "") \
                     + (f" (aurait été écartée : {'; '.join(v['motifs_exclusion'])})" if v["motifs_exclusion"] else "")
    reste = [v for v in admises if str(v["id_mutation"]) not in inclure]
    retenues_auto = reste[:max(0, nmax - len(forcees))]
    for v in retenues_auto:
        v["motif"] = motif_lisible(v, bien, dv)
    retenues = sorted(forcees + retenues_auto, key=lambda v: (-v["score"], v.get("distance_m") or 0, str(v["id_mutation"])))

    ids_ret = {str(v["id_mutation"]) for v in retenues}
    ecartees = []
    for v in pool:
        k = str(v["id_mutation"])
        if k in ids_ret:
            continue
        if k in exclure:
            ecartees.append({**v, "motif": "écartée par l'expert" + (f" : {exclure[k]}" if exclure[k] else ""), "par": "expert"})
        elif v.get("distance_m") is not None and v["distance_m"] <= etat["rayon"]:
            m = "; ".join(v["motifs_exclusion"]) or f"score {v['score']} : au-delà des {nmax} ventes les plus semblables"
            ecartees.append({**v, "motif": m, "par": "filtre" if v["motifs_exclusion"] else "rang"})
    ordre = {"expert": 0, "rang": 1, "filtre": 2}  # les plus semblables d'abord
    ecartees.sort(key=lambda v: (ordre[v["par"]], v.get("distance_m") or 0, str(v["id_mutation"])))

    # Contexte de marché : toutes les ventes du rayon final (sans les prix aberrants)
    cl = clotures([v["prix_m2"] for v in proches])
    contexte = [v for v in proches if not _aberrant(v["prix_m2"], cl, cfg)]
    return {
        "retenues": retenues, "ecartees": ecartees,
        "contexte": {"n": len(proches), "n_hors_aberrants": len(contexte), "rayon_m": etat["rayon"],
                     "prix_m2": [v["prix_m2"] for v in contexte],
                     "periode": [min(v["date"] for v in proches), max(v["date"] for v in proches)] if proches else None},
        "contexte_ventes": contexte,
        "densite": zone, "densite_source": zone_src,
        "criteres": {"rayon_m": etat["rayon"], "anciennete_mois": etat["anciennete"],
                     "surface_tolerance": etat["tolerance"], "pieces_ecart_max": _v(cfg, "pieces_ecart_max"),
                     "nombre": {"min": nmin, "max": nmax}, "poids": _v(cfg, "poids")},
        "elargissements": elargissements, "insuffisant": len(retenues) < nmin,
        "choix": {"inclure": inclure, "exclure": exclure},
        "rayon_utilise_m": etat["rayon"], "elargi": bool(elargissements), "date_valeur": dv.isoformat(),
    }


def presenter(res, n=None):
    """Texte court de la sélection, pour que l'assistant la montre avant de calculer."""
    lignes = [f"{len(res['retenues'])} ventes retenues sur {res['contexte']['n']} dans {res['rayon_utilise_m']} m "
              f"(secteur {res['densite']} : {res['densite_source']})."]
    if res["elargissements"]:
        lignes.append("Élargissements : " + " ; ".join(res["elargissements"]) + ".")
    for i, v in enumerate(res["retenues"][:n], 1):
        pm2 = f"{v['prix_m2']:,}".replace(",", " ")
        lignes.append(f"{i:>2}. [{v['id_mutation']}] {v['date']} {v['adresse'][:40]} — {v['surface']:.0f} m², "
                      f"{pm2} €/m², score {v['score']} — {v['motif']}")
    lignes.append(f"Écartées à proximité : {len(res['ecartees'])} (motif de chacune dans comparables.json).")
    return "\n".join(lignes)
