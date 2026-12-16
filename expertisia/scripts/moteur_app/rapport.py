"""Mise en forme, pour le rapport du skill, du calcul fait par le moteur de l'application.

Rien n'est recalculé ici : les nombres sortent de `pont.evaluer` (moteur, curseurs, cascade).
"""
import statistics

from . import bareme as BA

NOMS = {"Comparaison": ("comparaison", "Comparaison directe"),
        "Capitalisation": ("capitalisation", "Capitalisation du revenu"),
        "Coût remplacement": ("cout", "Coût de remplacement")}
REL = {"meme": "même quartier (IRIS)", "voisin": "quartier limitrophe", "autre": "autre quartier"}


def comparables(comps):
    """Ventes de l'écran au format du skill : (retenues, écartées)."""
    ret, ec = [], []
    for c in comps:
        s = float(c.get("sbati") or 0)          # l'API du Cerema rend des nombres en texte
        prix = float(c["valeurfonc"])
        pm2 = round(prix / s) if s else None
        idx = c.get("_pm2Indexed")
        rel = (c.get("_iris") or {}).get("rel")
        v = {"id_mutation": c.get("_key"), "date": c["datemut"], "adresse": c.get("l_adresse") or "",
             "surface": s, "pieces": c.get("nombre_pieces_principales"), "prix": prix, "prix_m2": pm2,
             "prix_m2_indexe": round(idx) if idx else pm2, "distance_m": c.get("_distanceM"),
             "lat": c.get("_lat"), "lon": c.get("_lon"), "code_commune": ((c.get("l_idpar") or [""])[0][:5] or (c.get("l_codinsee") or [""])[0]),
             "score": c.get("_compScore"), "motif": {2: "même immeuble, ", 1: "même voie, "}.get(c.get("_rang"), "") + REL.get(rel, "")}
        if c.get("_selected"):
            ret.append(v)
        else:
            v["motif"] = "; ".join(c.get("_exclReasons") or []) or ("moins pertinente que les 12 retenues"
                                                                     if c.get("_exclByRelevance") else "non retenue")
            ec.append(v)
    return ret, ec


def stats(ret):
    xs = sorted(v["prix_m2_indexe"] for v in ret if v.get("prix_m2_indexe"))
    if not xs:
        return {"n": 0}
    q = statistics.quantiles(xs, n=4) if len(xs) >= 4 else [xs[0], statistics.median(xs), xs[-1]]
    return {"n": len(xs), "mediane": round(statistics.median(xs)), "q1": round(q[0]), "q3": round(q[2]),
            "min": xs[0], "max": xs[-1], "moyenne": round(statistics.fmean(xs))}


def methodes(r):
    """Méthodes de l'application : valeur, poids, écart à la comparaison."""
    poids = {m["nom"]: m["poids"] for m in r.get("methodes") or []}
    out = []
    for nom, cle in (("Comparaison", "comparaison"), ("Capitalisation", "capitalisation"), ("Coût remplacement", "crn")):
        if r.get(cle):
            i, lib = NOMS[nom]
            out.append({"id": i, "nom": lib, "valeur": round(r[cle]), "poids": round(poids.get(nom, 0), 4)})
    comp = r.get("comparaison") or 0
    for m in out:
        m["contribution"] = round(m["valeur"] * m["poids"])
        m["ecart_comparaison"] = round((m["valeur"] - comp) / comp, 4) if (m["id"] != "comparaison" and comp) else None
    return out


def lignes_decotes(g, forcees, justifs, observations):
    """Curseurs de la grille au format des lignes de décote du skill."""
    pleins = {k: plein for cl in g.get("nonCumul") or [] for k, plein, _net, _f in cl}
    out = []
    for fam in BA.DECOTES_CONFIG.values():
        for k, cfg in fam["items"].items():
            v = g["valeurs"].get(k) or 0
            if not v:
                continue
            if k in forcees:
                j = justifs.get(k) or "réglé par l'expert"
            else:
                j = "curseur pré-rempli par la grille de l'application d'après la description du bien"
                if observations.get(k):
                    j += f" ; {observations[k]}"
            out.append({"famille": fam.get("label") or fam.get("libelle"), "item": cfg.get("label") or cfg.get("libelle"),
                        "saisie": pleins.get(k, v), "retenue": v, "justification": j, "non_cumul": k in pleins,
                        "cle": k, "forcee": k in forcees})
    return out


def blocs(am, euros, pct, nombre):
    """Blocs du rapport PDF : méthodes, cascade, pondération."""
    r, g = am["resultat"], am["grille"]
    meth = [{"type": "texte", "texte": "<b>Comparaison directe.</b>"}, {"type": "liste", "elements": list(r.get("detailComp") or [])}]
    if r.get("capitalisation"):
        meth += [{"type": "texte", "texte": "<b>Capitalisation du revenu.</b>"}, {"type": "liste", "elements": list(r.get("detailCap") or [])}]
    if r.get("detailCRN"):
        meth += [{"type": "texte", "texte": "<b>Coût de remplacement.</b>"}, {"type": "liste", "elements": list(r["detailCRN"])}]
    casc = [[lib, euros(round(v))] for lib, v in g.get("etapes") or []]
    cascade = [{"type": "texte", "texte": "Les curseurs de la grille partent de la valeur de marché brute (médiane des ventes "
                                          "× surface pondérée, annexes à part) et s'appliquent famille par famille ; les "
                                          "facteurs corrélés ne se cumulent pas (le plus sévère à 100 %, le suivant à 50 %)."},
               {"type": "tableau", "colonnes": ["Étape", "Valeur"], "lignes": casc, "largeurs": [0.6, 0.4]}]
    return meth, cascade
