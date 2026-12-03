"""Terrain à bâtir. Port de `calculerTerrain` et `collecterTerrainsDVF` (application Expertisia, E28).

Comparaison avec les ventes de terrains à bâtir du secteur (DVF), par zones de valeur décroissante pour un
terrain nettement plus grand que la parcelle courante et non divisible : ni la moyenne des prix au m², ni
la moyenne pondérée ne conviennent à un terrain plus grand que les références. Compte à rebours
(Charte III-2.8) dès qu'une surface de plancher est saisie : il devient la méthode principale, la
comparaison le recoupe. Hypothèses de l'expert ; rien d'inventé.

Ventes de terrains : jeu DVF géolocalisées de data.gouv.fr (même API que les comparables), lignes de
nature de culture « terrains à bâtir » (code AB) sans local bâti, des trois derniers millésimes avant la
date de valeur ; la commune d'abord, puis environ 5 km autour si elle en compte moins de cinq. L'application
lit les mêmes ventes DVF par l'API du Cerema (type de bien « terrain à bâtir »).
"""
import sys

from immo_commun import dvf as D

from . import Manque, arrondi, exiger, f2, fmt, niveau, sans_bail_construction, val


# ── ventes de terrains à bâtir ──────────────────────────────────────────────
def nettoyer(lignes):
    """Une vente par mutation : surface = somme des parcelles « terrains à bâtir » ; aucun local bâti ;
    bornes de l'application (prix > 1 000 €, 100 à 10 000 m², 5 à 5 000 €/m²)."""
    muts = {}
    for l in lignes:
        if l.get("nature_mutation", "Vente") != "Vente" or str(l.get("code_nature_culture") or "") != "AB":
            continue
        muts.setdefault(l.get("id_mutation"), []).append(l)
    ventes = []
    for mid, ls in muts.items():
        if any(l.get("type_local") for l in ls):
            continue
        v = D._f(ls[0].get("valeur_fonciere"))
        t = sum(D._f(l.get("surface_terrain")) or 0 for l in {l.get("id_parcelle"): l for l in ls}.values())
        if v and v > 1000 and 100 <= t <= 10000 and 5 <= v / t <= 5000:
            ventes.append({"id": mid, "v": v, "t": t, "d": str(ls[0].get("date_mutation") or "")[:10],
                           "lat": D._f(ls[0].get("latitude")), "lon": D._f(ls[0].get("longitude"))})
    return ventes


def reference(ventes, terrain, perimetre="commune", periode=None):
    """Médiane €/m² des ventes gardées, parcelle courante, périmètre et période : de quoi les citer.
    Même statistique que l'application (parcelles de taille voisine si assez, écart interquartile)."""
    ts = sorted(x["t"] for x in ventes)
    typique = arrondi(ts[len(ts) >> 1]) if ts else None
    proches = [x for x in ventes if terrain / 2 <= x["t"] <= terrain * 2]
    if len(proches) >= 5:
        ventes, perimetre = proches, perimetre + ", parcelles de taille voisine"
    pm2 = sorted(x["v"] / x["t"] for x in ventes)

    def q(p):
        return pm2[min(len(pm2) - 1, int(p * (len(pm2) - 1)))]
    iq = ([q(0.25) - 1.5 * (q(0.75) - q(0.25)), q(0.75) + 1.5 * (q(0.75) - q(0.25))] if len(pm2) >= 8
          else [float("-inf"), float("inf")])
    gardes = [v for v in pm2 if iq[0] <= v <= iq[1]]
    if len(gardes) < 3:
        return {"n": len(gardes), "prix_m2": None, "perimetre": perimetre, "periode": periode}
    n = len(gardes)
    med = gardes[n >> 1] if n % 2 else (gardes[n // 2 - 1] + gardes[n // 2]) / 2
    dates = sorted(x["d"] for x in ventes if x["d"])
    return {"n": n, "prix_m2": arrondi(med), "perimetre": perimetre, "surface_typique": typique,
            "periode": f"{dates[0][:7]} à {dates[-1][:7]}" if dates else periode}


def collecter(bien, date_valeur, fichiers=None):
    """Ventes de terrains à bâtir autour du bien (DVF), ou relues dans des fichiers fournis."""
    terrain = float(bien.get("surface") or 0)
    an = int(date_valeur[:4])
    annees = [an - 1, an - 2, an - 3]
    periode = f"{annees[2]}–{annees[0]}"
    if fichiers:
        return reference(nettoyer(D.lire(fichiers)), terrain, "ventes fournies", periode)
    if not bien.get("code_commune"):
        return None
    ress = D.ressources_par_annee()

    def lire(filtres):
        out = []
        for a in annees:
            for rid in ress.get(a) or []:
                try:
                    out += D.interroger_ressource(rid, {**filtres, "code_nature_culture__exact": "AB"})
                except Exception as e:
                    print(f"[terrains] {a} indisponible ({e})", file=sys.stderr)
        return out
    perimetre, ventes = "commune", nettoyer(lire(D._filtres(commune=bien["code_commune"])))
    if len(ventes) < 5 and bien.get("lat") is not None:
        d = 0.045
        perimetre = "environ 5 km"
        z = (bien["lat"] - d, bien["lat"] + d, bien["lon"] - d, bien["lon"] + d)
        ventes = nettoyer(lire(D._filtres(zone=z)))
    return reference(ventes, terrain, perimetre, periode)


# ── moteur ──────────────────────────────────────────────────────────────────
CR = {"prix_vente_m2": "le prix de vente du neuf (€/m² habitable TTC)", "cout_construction_m2": "le coût de construction (€/m² de plancher)",
      "rendement": "le rendement plancher / habitable (ex. 0,86)", "honoraires": "les honoraires et imprévus (% de la construction)",
      "frais_generaux": "les frais généraux (% du chiffre d'affaires TTC)", "marge": "la marge du promoteur (% du chiffre d'affaires TTC)",
      "frais_acquisition": "les frais d'acquisition du terrain (%)"}


def calculer(dos, bien, ctx):
    h = dos.get("terrain") or {}
    sans_bail_construction(dos, "Terrain")
    S = float(bien.get("surface") or 0)
    if not S > 0:
        raise Manque("Terrain : renseignez la surface (bien.surface, contenance cadastrale en m²)")
    tdv = ctx.get("terrains_dvf")
    saisi = val(h, "prix_reference_m2")
    p_ref = saisi if saisi > 0 else (tdv["prix_m2"] if tdv and tdv["n"] >= 3 and tdv.get("prix_m2") else 0)
    d_comp, d_cap = [], []
    v_comp = None
    if p_ref > 0:
        src = ("référence saisie par l'expert" if saisi > 0 else
               f"médiane de {tdv['n']} ventes de terrains à bâtir ({tdv.get('perimetre') or 'secteur'}, {tdv.get('periode') or 'DVF'})")
        typ = val(h, "surface_typique") or ((tdv or {}).get("surface_typique") or 0)
        divisible = h.get("divisible")
        if divisible is not True and typ > 0 and S > 1.5 * typ:
            if divisible is None:
                raise Manque("Terrain : le terrain est plus d'une fois et demie plus grand que la parcelle courante "
                             f"({fmt(typ)} m²) ; dites s'il est divisible (terrain.divisible : true ou false)")
            exiger(h, {"coef_surplus": "le coefficient du surplus (zones de valeur décroissante, entre 0,1 et 1)"}, "Terrain")
            k2 = max(0.1, min(1, val(h, "coef_surplus")))
            v_comp = typ * p_ref + (S - typ) * p_ref * k2
            d_comp.append(f"Zones de valeur décroissante (terrain non divisible) : parcelle courante {fmt(typ)} m² × {fmt(p_ref)} €/m² "
                          f"+ surplus {fmt(S - typ)} m² × {fmt(p_ref * k2)} €/m² ({arrondi(k2 * 100)} %) = {fmt(v_comp)} € ; "
                          f"prix de référence : {src}")
        else:
            v_comp = S * p_ref
            d_comp.append(f"Comparaison : {fmt(S)} m² × {fmt(p_ref)} €/m² = {fmt(v_comp)} € ; {src}")
            if typ > 0 and S < 0.67 * typ:
                d_comp.append(f"Terrain nettement plus petit que la parcelle courante du secteur ({fmt(typ)} m²) : au prix moyen du m², "
                              "il est sous-évalué, les petits terrains se vendant plus cher au m². S'il reste constructible seul, "
                              "raisonnez au lot (prix d'une parcelle constructible du secteur) et saisissez le prix au m² qui en découle.")
    else:
        d_comp.append("Comparaison impossible : aucune vente de terrain à bâtir exploitable dans le secteur et aucun prix de référence saisi.")
    sdp = val(h, "surface_plancher")
    v_cr = None
    if sdp > 0:
        exiger(h, CR, "Terrain, compte à rebours")
        r, pv, cc = val(h, "rendement"), val(h, "prix_vente_m2"), val(h, "cout_construction_m2")
        if not pv > 0 or not cc > 0:
            raise Manque("Terrain : pour le compte à rebours, renseignez le prix de vente du neuf et le coût de construction")
        shab = sdp * r
        ca_ttc = shab * pv
        ca_ht = ca_ttc / 1.2
        constr = sdp * cc
        hon = constr * (val(h, "honoraires") / 100)
        fg, marge, chg = ca_ttc * (val(h, "frais_generaux") / 100), ca_ttc * (val(h, "marge") / 100), val(h, "charges")
        cf = ca_ht - constr - hon - fg - marge - chg
        fa = val(h, "frais_acquisition") / 100
        v_cr = cf / (1 + fa)
        d_cap += [
            f"Programme : {fmt(sdp)} m² de plancher × rendement {f2(r)} = {fmt(shab)} m² habitables × {fmt(pv)} €/m² TTC = "
            f"{fmt(ca_ttc)} € TTC ({fmt(ca_ht)} € HT)",
            f"Coût de construction : {fmt(sdp)} m² × {fmt(cc)} €/m² = {fmt(constr)} € ; honoraires et imprévus "
            f"{f2(val(h, 'honoraires'))} % : {fmt(hon)} €",
            f"Frais généraux {f2(val(h, 'frais_generaux'))} % et marge {f2(val(h, 'marge'))} % du chiffre d'affaires TTC : {fmt(fg + marge)} €"
            + (f" ; taxes d'urbanisme et frais de libération : {fmt(chg)} €" if chg > 0 else ""),
            f"Charge foncière = {fmt(ca_ht)} − {fmt(constr + hon + fg + marge + chg)} = {fmt(cf)} € HT ; valeur du terrain, "
            f"frais d'acquisition de {f2(fa * 100)} % déduits : {fmt(v_cr)} €"]
        if v_cr <= 0:
            d_cap.append("Bilan négatif : aucune promotion n'est faisable aujourd'hui dans ces conditions ; cela ne signifie pas que "
                         "le terrain ne vaut rien, il peut avoir un autre usage.")
    methodes = []
    if v_cr is not None and v_cr > 0:
        methodes.append({"id": "compte_a_rebours", "nom": "Compte à rebours", "valeur": arrondi(v_cr), "poids": 1.0})
    if v_comp is not None:
        methodes.append({"id": "comparaison", "nom": "Comparaison des terrains à bâtir", "valeur": arrondi(v_comp),
                         "poids": 0.0 if methodes else 1.0})
    if not methodes:
        raise Manque("Terrain : ni ventes de terrains exploitables, ni prix de référence, ni bilan positif ; renseignez un prix "
                     "de référence (terrain.prix_reference_m2) ou un projet (terrain.surface_plancher)")
    V_exact = v_cr if v_cr is not None and v_cr > 0 else v_comp
    if v_cr and v_cr > 0 and v_comp:
        d_comp.append(f"Recoupement : la comparaison s'écarte de {f'{(v_comp - v_cr) / v_cr * 100:.1f}'.replace('.', ',')} % "
                      "du compte à rebours ; méthode de contrôle, sans poids")
    score, fdet = 30, []
    if tdv and tdv["n"] >= 10:
        score += 20; fdet.append(f"+20 : {tdv['n']} ventes de terrains dans le secteur")
    elif tdv and tdv["n"] >= 3:
        score += 10; fdet.append(f"+10 : {tdv['n']} ventes de terrains seulement")
    else:
        fdet.append("+0 : pas de ventes de terrains exploitables")
    if v_cr and v_cr > 0 and v_comp:
        e = abs((v_comp - v_cr) / v_cr)
        score += 20 if e <= 0.2 else 5
        fdet.append("+20 : compte à rebours et comparaison concordent" if e <= 0.2
                    else f"+5 : écart de {arrondi(e * 100)} % entre compte à rebours et comparaison, à expliquer")
    if (dos.get("mission") or {}).get("visite") in ("complete", "partielle", "exterieure"):
        score += 10; fdet.append("+10 : terrain visité")
    score = max(0, min(100, score))
    desig = [["Contenance", f"{fmt(S)} m²"]]
    if h.get("zonage"):
        desig.append(["Zonage d'urbanisme", str(h["zonage"])])
    if sdp:
        desig.append(["Surface de plancher du projet", f"{fmt(sdp)} m²"])
    if tdv:
        desig.append(["Ventes de terrains à bâtir", f"{tdv['n']} ({tdv.get('perimetre')}, {tdv.get('periode')})"
                      + (f", médiane {fmt(tdv['prix_m2'])} €/m²" if tdv.get("prix_m2") else "")])
    return {
        "valeur": arrondi(V_exact), "bas": arrondi(V_exact * 0.85), "haut": arrondi(V_exact * 1.15), "methodes": methodes,
        "profil": "terrain à bâtir, compte à rebours" if v_cr and v_cr > 0 else "terrain à bâtir, comparaison",
        "detail": [("Compte à rebours promoteur (Charte III-2.8)", d_cap), ("Comparaison des terrains à bâtir", d_comp)],
        "flux": None, "reserves": [], "fiabilite": score, "fiabilite_detail": fdet, "niveau": niveau(score),
        "designation": desig, "situation_locative": [["Occupation", "Libre (terrain nu)"]],
        "chiffres": {"surface": S, "prix_reference": p_ref, "references": tdv["n"] if tdv else 0, "surface_plancher": sdp,
                     "valeur_comparaison": arrondi(v_comp) if v_comp else None,
                     "valeur_compte_a_rebours": arrondi(v_cr) if v_cr is not None else None, "terrains_dvf": tdv},
    }
