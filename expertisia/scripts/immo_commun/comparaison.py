"""Méthode par comparaison : médiane des ventes DVF, ajustée par le barème, appliquée à la surface.

Partagée par AVM et Expertisia. Le calcul est déterministe : mêmes entrées, même valeur.
Chaque étape laisse une ligne de détail lisible, pour qu'un chiffre puisse être pointé du doigt.
"""
import statistics

from . import bareme as B
from . import dvf as D

ETAGE_OPTIONS = {0: "rdc", 1: "1er", 2: "2e", 3: "3e", 4: "4e"}


def tension(bien, base_m2, b):
    """Zone de marché : saisie, sinon repère tiré du prix au m² local (seuils dans le barème)."""
    if bien.get("tension") in ("tendu", "moyen", "detendu"):
        return bien["tension"], "saisie"
    s = B.parametre(b, "seuils_tension") if "seuils_tension" in b.get("parametres", {}) else {"tendu": 6000, "moyen": 3000}
    if base_m2 >= s["tendu"]:
        return "tendu", f"repère : médiane locale ≥ {s['tendu']} €/m²"
    if base_m2 >= s["moyen"]:
        return "moyen", f"repère : médiane locale ≥ {s['moyen']} €/m²"
    return "detendu", f"repère : médiane locale < {s['moyen']} €/m²"


def selections_auto(bien, b):
    """Déduit les options du barème des champs factuels du bien. L'utilisateur peut les forcer."""
    sel = dict(bien.get("selections") or {})
    crit = b["criteres"]
    maison = bien.get("type") == "maison"
    if "etat" in crit and bien.get("etat"):
        sel.setdefault("etat", bien["etat"])
    et, tot = bien.get("etage"), bien.get("etages_total")
    if not maison and et is not None and "etage" in crit:
        dernier = tot and et >= tot and et > 0
        sel.setdefault("etage", "dernier" if dernier else ETAGE_OPTIONS.get(et, "5e_et_plus"))
        if "sans_ascenseur" in crit:
            if bien.get("ascenseur") or et < 3:
                o = "non_concerne"
            else:
                familial = (bien.get("pieces") or 0) >= 3
                o = ("familial_" if familial else "") + ("dernier" if dernier and not familial else
                                                         {3: "3e", 4: "4e"}.get(et, "5e_et_plus"))
            sel.setdefault("sans_ascenseur", o)
    for k in ("vue", "vis_a_vis", "cote", "exterieur"):
        if k in crit and bien.get(k):
            sel.setdefault(k, bien[k])
    if bien.get("dpe"):
        k = "dpe_maison" if maison and "dpe_maison" in crit else "dpe"
        if k in crit:
            sel.setdefault(k, bien["dpe"].upper())
    return sel


def criteres_applicables(bien, b):
    maison = bien.get("type") == "maison"
    out = []
    for c in b["criteres"]:
        if maison and c in ("etage", "sans_ascenseur", "dpe", "vis_a_vis", "cote"):
            continue
        if not maison and c == "dpe_maison":
            continue
        out.append(c)
    return out


def ajustement_dpe_regional(bien, b, sel):
    """Barème DPE régional (si le barème en porte un) : remplace la valeur nationale, dans sa plage."""
    R = (b.get("parametres") or {}).get("dpe_regions")
    dpe = (bien.get("dpe") or "").upper()
    if not R or not dpe or dpe == "D" or not bien.get("code_commune"):
        return {}
    dep = str(bien["code_commune"])[:2]
    reg = next((r for r, deps in R["departements"].items() if dep in str(deps).split(",")), None)
    t = reg and R["valeur"]["maison" if bien.get("type") == "maison" else "appartement"].get(reg)
    if not t:
        return {}
    v = t[{"A": 0, "B": 0, "C": 1, "E": 2, "F": 3, "G": 4}[dpe]]
    if v is None:
        return {}
    k = "dpe_maison" if bien.get("type") == "maison" and "dpe_maison" in b["criteres"] else "dpe"
    return {k: {"coef": round(1 + v / 100, 3),
                "justification": f"Barème régional ({R['libelles'][reg]}) : {v:+d} % par rapport à la classe D, "
                                 f"toutes choses égales par ailleurs. {R['source']}"}}


def coef_surface_pieces(surface, pieces, ref):
    """Logement très spacieux ou très exigu pour son nombre de pièces : prix au m² corrigé."""
    if not surface or not pieces:
        return 1.0, None
    r = surface / (ref.get(min(pieces, 5), 20) * pieces)
    if r > 1.5:
        return round(1 - (r - 1.5) * 0.06, 4), f"logement spacieux pour {pieces} pièces (ratio {r:.2f})"
    if r < 0.65:
        return round(1 - (0.65 - r) * 0.15, 4), f"logement exigu pour {pieces} pièces (ratio {r:.2f})"
    return 1.0, None


def annexes(bien, b, prix_m2):
    """Surfaces annexes pondérées : surface × coef × prix au m² habitable."""
    cats = b.get("annexes") or {}
    lignes, surf_pond = [], 0.0
    for a in bien.get("annexes") or []:
        c = cats.get(a["categorie"])
        if not c:
            raise KeyError(f"annexe `{a['categorie']}` absente du barème (possibles : {', '.join(cats)})")
        coef = a.get("coef", c["coef"])
        lo, hi = c["plage"]
        if not (lo <= coef <= hi) and not a.get("justification"):
            raise B.HorsPlage(f"annexe {a['categorie']} : coef {coef} hors de [{lo} ; {hi}] — justification requise")
        sp = a["surface"] * coef
        surf_pond += sp
        lignes.append({"libelle": c["libelle"], "surface": a["surface"], "coef": coef, "surface_ponderee": round(sp, 2),
                       "valeur": round(sp * prix_m2), "justification": a.get("justification") or c["justification"],
                       "source": c["source"]})
    return surf_pond, lignes


def forfaits(bien, b, zone):
    P = b.get("parametres") or {}
    out = []
    for cle, champ, lib in (("parking", "parking", "Place de parking"), ("cave", "cave", "Cave")):
        n = int(bien.get(champ) or 0)
        if n and cle in P:
            pu = bien.get(f"prix_{cle}") or P[cle]["valeur"][zone]
            src = "prix saisi" if bien.get(f"prix_{cle}") else f"repère de zone ({zone}) — {P[cle]['source']}"
            out.append({"libelle": f"{lib} × {n}", "valeur": round(n * pu), "source": src})
    if bien.get("piscine") and "piscine" in P:
        out.append({"libelle": "Piscine", "valeur": P["piscine"]["valeur"], "source": P["piscine"]["source"]})
    return out


def evaluer(bien, comps, b, date_valeur=None):
    """Valeur par comparaison. `comps` = sortie de dvf.comparables()."""
    ventes = comps["retenues"]
    if len(ventes) < 3:
        raise ValueError(f"Seulement {len(ventes)} vente(s) comparable(s) : élargissez le rayon ou les années.")
    date_valeur = date_valeur or comps.get("date_valeur")
    det = []
    P = b.get("parametres") or {}
    idx = P.get("indexation", {})
    taux = bien.get("indexation_annuelle")
    if taux is None:
        marche = comps.get("contexte_ventes")
        mes = comps.get("tendance_marche") if marche is not None else D.tendance_annuelle(ventes)
        lo, hi = idx.get("plage", [-0.10, 0.10])
        if mes is not None:
            taux = max(lo, min(hi, mes))
            src = (f"les {len(marche)} ventes du marché local (rayon {comps.get('rayon_utilise_m')} m)"
                   if marche is not None else f"les {len(ventes)} ventes retenues")
            det.append(f"Indexation : tendance mesurée sur {src}, {taux*100:+.2f} %/an")
        else:
            taux = idx.get("valeur", 0)
            det.append(f"Indexation : {taux*100:+.2f} %/an (valeur du barème, trop peu de ventes pour la mesurer)")
    else:
        det.append(f"Indexation saisie : {taux*100:+.2f} %/an")
    D.indexer(ventes, taux, date_valeur)
    st = D.statistiques(ventes, "prix_m2_indexe")
    base = st["mediane"]
    det.append(f"Médiane des {st['n']} ventes retenues, ramenées au {date_valeur} : {base:,} €/m² "
               f"(Q1 {st['q1']:,} · Q3 {st['q3']:,})".replace(",", " "))
    zone, zone_src = tension(bien, base, b)
    sel = selections_auto(bien, b)
    aj = {**ajustement_dpe_regional(bien, b, sel), **(bien.get("ajustements") or {})}
    produit, lignes = B.appliquer(b, sel, aj, criteres_applicables(bien, b))
    if "surface_par_piece" in P:
        k, motif = coef_surface_pieces(bien["surface"], bien.get("pieces"), {int(x): y for x, y in P["surface_par_piece"]["valeur"].items()})
        if motif:
            produit *= k
            lignes.append({"critere": "surface_par_piece", "libelle": "Surface par pièce", "option": motif,
                           "option_libelle": motif, "coef": k, "coef_defaut": k, "plage": [0.9, 1.0],
                           "ajuste": False, "impact_pct": round((k - 1) * 100, 1),
                           "justification": P["surface_par_piece"]["justification"], "source": P["surface_par_piece"]["source"]})
    produit = round(produit, 4)
    prix_ajuste = base * produit
    det.append(f"Coefficient global du barème : × {produit:.4f} → {round(prix_ajuste):,} €/m²".replace(",", " "))
    sp, lignes_annexes = annexes(bien, b, prix_ajuste)
    surface_ponderee = bien["surface"] + sp
    valeur = prix_ajuste * surface_ponderee
    det.append(f"Surface pondérée : {bien['surface']} m² + {sp:.2f} m² d'annexes = {surface_ponderee:.2f} m²")
    fl = forfaits(bien, b, zone)
    valeur += sum(f["valeur"] for f in fl)
    travaux = float(bien.get("travaux") or 0)
    if travaux:
        valeur -= travaux
        det.append(f"Travaux à déduire (devis ou chiffrage fourni) : −{round(travaux):,} €".replace(",", " "))
    disp = (st["q3"] - st["q1"]) / base if base else None
    return {
        "valeur": round(valeur), "prix_m2_base": base, "prix_m2_ajuste": round(prix_ajuste),
        "coef_global": produit, "lignes_bareme": lignes, "annexes": lignes_annexes, "forfaits": fl,
        "surface_ponderee": round(surface_ponderee, 2), "travaux": travaux, "zone": zone, "zone_source": zone_src,
        "indexation": taux, "stats": st, "dispersion": round(disp, 3) if disp is not None else None,
        "comparables": ventes, "ecartees": comps.get("ecartees", []), "rayon_m": comps.get("rayon_utilise_m"),
        "selection": {k: comps.get(k) for k in ("densite", "densite_source", "criteres", "elargissements", "choix",
                                                 "insuffisant")},
        "marche": marche_local(comps),
        "date_valeur": date_valeur, "detail": det,
    }


def marche_local(comps):
    """Contexte de marché : toutes les ventes du rayon (hors prix aberrants), pas seulement la sélection."""
    c = comps.get("contexte")
    if not c:
        return None
    st = D.statistiques([{"prix_m2": x} for x in c["prix_m2"]])
    return {"n": c["n"], "n_hors_aberrants": c["n_hors_aberrants"], "rayon_m": c["rayon_m"], "periode": c["periode"],
            "stats": st}


def tableau_selection(ventes, n=15):
    """Comparables retenus, numérotés comme sur la carte, avec leur score et la raison du choix."""
    lignes = [[str(i), v["date"], v["adresse"][:40], f"{v['surface']:.0f}", str(v.get("pieces") or ""),
               f"{v.get('prix_m2_indexe', v['prix_m2']):,}".replace(",", " "), f"{v.get('distance_m', '')}",
               f"{v['score']:.0f}" if v.get("score") is not None else "—", v.get("motif", "")]
              for i, v in enumerate(ventes[:n], 1)]
    brut = [[v["id_mutation"], v["date"], v["adresse"], v["surface"], v.get("pieces"), v["prix"], v["prix_m2"],
             v.get("prix_m2_indexe"), v.get("distance_m"), v.get("score"), v.get("motif")] for v in ventes]
    return {"type": "tableau", "colonnes": ["N°", "Date", "Adresse", "m²", "P.", "€/m² indexé", "Dist. m", "Score", "Pourquoi"],
            "lignes": lignes, "brut": brut, "largeurs": [0.05, 0.115, 0.215, 0.05, 0.04, 0.09, 0.065, 0.07, 0.305],
            "note": "Score de similarité sur 100 (proximité, récence, surface, pièces ; étage s'il est connu), "
                    "poids et seuils dans le barème. Source : DVF (DGFiP), DVF géolocalisées, data.gouv.fr."}


def tableau_ecartees(ecartees, n=20):
    """Ventes proches non retenues, avec leur motif ; celles écartées par l'expert d'abord."""
    return {"type": "tableau", "colonnes": ["Mutation", "Date", "Adresse", "€/m²", "Motif"],
            "lignes": [[str(e["id_mutation"])[:14], e["date"], e["adresse"][:36], f"{e['prix_m2']:,}".replace(",", " "),
                        e["motif"]] for e in ecartees[:n]],
            "largeurs": [0.15, 0.115, 0.26, 0.08, 0.395],
            "note": f"{len(ecartees)} vente(s) proche(s) non retenue(s)" + (f", les {n} premières affichées" if len(ecartees) > n else "")
                    + " : aucune ne disparaît sans explication."}


def fourchette(valeur, ecart):
    return round(valeur * (1 - ecart), -3), round(valeur * (1 + ecart), -3)


def arrondi(v, pas=1000):
    return int(round(v / pas) * pas)


def tableau_comparables(ventes, n=15, numeros=False):
    """Tableau des ventes retenues. `numeros` : colonne N° qui renvoie aux repères de la carte."""
    lignes = []
    for i, v in enumerate(ventes[:n], 1):
        lignes.append(([str(i)] if numeros else []) + [v["date"], v["adresse"][:48], f"{v['surface']:.0f}", str(v.get("pieces") or ""),
                       f"{v['prix']:,.0f}".replace(",", " "), f"{v['prix_m2']:,}".replace(",", " "),
                       f"{v.get('prix_m2_indexe', v['prix_m2']):,}".replace(",", " "),
                       f"{v.get('distance_m', '')}"])
    brut = [[v["date"], v["adresse"], v["surface"], v.get("pieces"), v["prix"], v["prix_m2"],
             v.get("prix_m2_indexe"), v.get("distance_m"), v["id_mutation"]] for v in ventes]
    cols = ["Date", "Adresse", "m²", "P.", "Prix €", "€/m²", "€/m² indexé", "Dist. m"]
    larg = [0.11, 0.33, 0.06, 0.04, 0.12, 0.1, 0.12, 0.08]
    if numeros:
        cols, larg = ["N°"] + cols, [0.04, 0.1, 0.34, 0.06, 0.04, 0.11, 0.09, 0.11, 0.07]
    return {"type": "tableau", "colonnes": cols,
            "lignes": lignes, "brut": brut, "largeurs": larg,
            "note": f"{len(ventes)} ventes retenues" + (f", les {n} plus proches affichées ; liste complète dans l'export Excel." if len(ventes) > n else ".")
                    + " Source : DVF (DGFiP), DVF géolocalisées, data.gouv.fr (interrogées en ligne)."}


def tableau_bareme(lignes):
    return {"type": "tableau", "colonnes": ["Critère", "Retenu", "Coef.", "Plage", "Justification"],
            "lignes": [[l["libelle"], l["option_libelle"], f"{l['coef']:.3f}".replace(".", ","),
                        f"{l['plage'][0]:.2f} – {l['plage'][1]:.2f}".replace(".", ","),
                        l["justification"] + (" (ajusté)" if l["ajuste"] else "")] for l in lignes if l["coef"] != 1 or l["ajuste"]]
            or [["—", "Aucun ajustement", "1,000", "", "Bien conforme à la référence des comparables."]],
            "largeurs": [0.16, 0.16, 0.08, 0.12, 0.48]}


def mediane(xs):
    return statistics.median(xs) if xs else None
