"""Grille de décotes de l'application, portée ligne pour ligne.

Le moteur (`moteur.py`) rend la valeur libre théorique. L'écran de l'application pose ensuite
les curseurs de décote sur leur suggestion (`suggestDecotes`), les ramène dans la fourchette du
référentiel (`referentielForSlider`), applique le non-cumul des facteurs corrélés, puis déroule
la cascade (`recalcDecotes`) jusqu'à la valeur retenue (`getValeurRetenueFinale`). Ce module
refait exactement ce chemin, sans écran : les curseurs restent sur la suggestion, comme dans
l'application tant que l'expert ne les a pas déplacés.
"""
import math

from . import bareme as BA
from .js import arrondi, date_locale, parse_float, parse_int, vrai
from .moteur import Ctx, coef_etage, coef_surface_pieces, dpe_coef_bien

NC = BA.REFERENTIEL["charte_fr"]["decotes"]["nonCumul"]


def _r2(x):
    """`Math.round(x * 100) / 100`."""
    return arrondi(x * 100) / 100


def _int0(v):
    """`parseInt(v) || 0`."""
    x = parse_int(v)
    return x if vrai(x) else 0


# JS : referentielForSlider — fourchette documentée du référentiel pour un curseur
def referentiel_pour_curseur(ctx, cle):
    R = BA.DECOTE_REFERENTIEL
    if cle == "bruit":
        return R.get("bruit")
    if cle == "visavis":
        return R.get("vis_a_vis")
    if cle == "dpe":
        e = ((ctx.st.get("dpe") or {}).get("etiquette")) or ""
        dz = str(ctx.geo("citycode") or "")[:2]
        dm = "_maison" if ctx.sel("expBienType") == "maison" else ""
        if e in ("G", "F") and R.get("dpe_" + e.lower() + "_" + dz):
            return R["dpe_" + e.lower() + "_" + dz]
        r = dpe_coef_bien(e, ctx.geo("citycode"), dm == "_maison")
        if r.get("zone") and vrai(r.get("ecart")) and e != "D":
            a = abs(r["ecart"])
            return {"min": max(0, a - 2) if r["ecart"] < 0 else None,
                    "max": a + 2 if r["ecart"] < 0 else None}
        if e == "G":
            return R.get("dpe_g" + dm) or R.get("dpe_g")
        if e == "F":
            return R.get("dpe_f" + dm) or R.get("dpe_f")
        return None
    fin = ctx.dom("expFinalite")
    fiscal = (fin or "") in ("succession", "ifi")
    if cle == "occupation":
        occ = ctx.dom("expOccupation") or ""
        protege = ctx.dom("expLocProtege") == "1"
        if occ == "loi1948":
            return R.get("loi1948")
        if protege:
            return R.get("occupation_protege")
        if fiscal and occ in ("loue_vide", "loue_meuble"):
            return R.get("fiscal_bail_habitation")
        if occ in ("loue_vide", "loue_meuble"):
            return R.get("occupation_bail")
        return None
    if cle == "juridique":
        droit = ctx.dom("expDroit") or ""
        if fiscal and droit == "indivision":
            return R.get("fiscal_indivision")
        if droit == "indivision":
            return R.get("indivision_simple")
        return None
    return None


# JS : suggestDecotes — position suggérée de chaque curseur, non-cumul appliqué
def suggerer_decotes(ctx, r):
    s = {}
    sel, val = ctx.sel, ctx.val
    is_appart = sel("expBienType") == "appartement"
    surface = val("expSurface")
    pieces = val("expPieces") or 3
    etage = val("expEtage")
    etage_total = val("expEtageTotal") or 5
    ascenseur = _int0(sel("expAscenseur"))

    s["etage"] = _r2(coef_etage(etage, etage_total, ascenseur, val("expPieces")) - 1) if is_appart else 0
    s["bruit"] = {"calme": 0, "modere": -0.04, "fort": -0.12}.get(sel("expBruit")) or 0
    s["visavis"] = {"aucun": 0, "modere": -0.03, "fort": -0.08}.get(sel("expVisAVis")) or 0
    s["luminosite"] = {"faible": -0.07, "moyenne": -0.02, "bonne": 0, "excellente": 0.04}.get(sel("expLuminosite")) or 0
    s["vue"] = {"standard": 0, "degagee": 0.05, "exceptionnelle": 0.15}.get(sel("expVue")) or 0
    # Plan / distribution : ne vient que de la lecture d'un plan par l'IA (absente ici) → 0
    s["plan"] = 0
    s["standing"] = {"faible": -0.08, "standard": 0, "bon": 0.06, "luxe": 0.15}.get(sel("expStanding")) or 0
    s["exposition"] = {"nord": -0.03, "est": -0.01, "sud": 0.03, "traversant": 0.05}.get(sel("expExposition")) or 0
    if is_appart and sel("expEtage") == "0" and s["exposition"] > 0:
        s["exposition"] = 0
    s["surface_typo"] = _r2(coef_surface_pieces(surface, pieces) - 1)

    loc = 0.05 if sel("expAdressePrime") == "oui" else 0
    if not (r and r.get("locNeutralisee")):
        loc += {"devalorisee": -0.08, "standard": 0, "recherchee": 0.06}.get(sel("expQualiteRue")) or 0
        loc += {"eloigne": -0.03, "correcte": 0, "proche": 0.03}.get(sel("expTransport")) or 0
        loc += {"faible": -0.03, "standard": 0, "tresbon": 0.03}.get(sel("expCommerces")) or 0
        loc += {"faible": -0.07, "moyenne": 0, "bonne": 0.05}.get(sel("expSecurite")) or 0
    loc += {"voie_ferree": -0.12, "boulevard": -0.06, "rue_calme": 0, "cour_jardin": 0.05}.get(sel("expEnvironnement")) or 0
    s["localisation"] = max(-0.12, min(0.12, _r2(loc)))

    travaux = val("expTravaux") or 0
    etat_map = {"neuf": 0.15, "tresbon": 0.05, "bon": 0, "moyen": -0.10, "renover": -0.20, "lourd": -0.35}
    s["etat_interieur"] = 0 if travaux > 0 else (etat_map.get(sel("expEtat")) or 0)

    dpe_etiq = sel("expDPE") or ((ctx.st.get("dpe") or {}).get("etiquette")) or ""
    s["dpe"] = _r2(dpe_coef_bien(dpe_etiq, ctx.geo("citycode"), sel("expBienType") == "maison")["coef"] - 1)

    pc_map = {"degrade": -0.10, "moyen": -0.03, "bon": 0, "excellent": 0.04}
    copro_fragile = _int0(sel("expCoproFragile"))
    is_appart_v = (sel("expBienType") or "appartement") == "appartement"
    bat = ((ctx.st.get("cadastre") or {}).get("batiment") or {}) if isinstance(ctx.st.get("cadastre"), dict) else {}
    annee = parse_int(bat.get("annee_construction"))
    annee = annee if vrai(annee) else (val("expAnnee") or 0)
    age = (date_locale(ctx.now).year - annee) if vrai(annee) else 0
    age_dec = -0.06 if age >= 100 else -0.04 if age >= 60 else -0.02 if age >= 35 else 0
    s["vetuste_immeuble"] = max(-0.25, (pc_map.get(sel("expPartiesComm")) or 0) + age_dec) if is_appart_v else 0
    s["copropriete"] = -0.12 if copro_fragile else 0

    occupation = sel("expOccupation")
    occ = 0
    if occupation.startswith("loue"):
        occ = -0.10
        if sel("expDureeBail") == "long":
            occ -= 0.05
        if _int0(sel("expLocProtege")):
            occ -= 0.20
        if _int0(sel("expImpayes")):
            occ -= 0.10
        loyer, loyer_m = val("expLoyer"), val("expLoyerMarche")
        if loyer > 0 and loyer_m > 0 and loyer < loyer_m * 0.75:
            occ -= 0.10
        if sel("expLoueMethode") == "revenu" and (val("expLoueTaux") > 0 or val("expTauxCapOverride") > 0) and loyer > 0:
            occ = 0
    if occupation == "loi1948":
        occ = -0.45
    if occupation == "sans_titre":
        occ = -0.15
    s["occupation"] = max(-0.50, occ)
    s["juridique"] = max(-0.30, {"pp": 0, "indivision": -0.15}.get(sel("expDroit")) or 0)

    tech = 0
    am = sel("expDiagAmiante")
    if am == "presence_travaux":
        tech -= 0.05
    elif am == "presence_sans_danger":
        tech -= 0.01
    if sel("expDiagPlomb") == "positif":
        tech -= 0.04
    el = sel("expDiagElec")
    if el == "vetuste":
        tech -= 0.05
    elif el == "anomalies":
        tech -= 0.02
    if sel("expDiagGaz") == "anomalies":
        tech -= 0.02
    if sel("expDiagERP") == "zone_risque":
        tech -= 0.03
    tm = sel("expDiagTermites")
    if tm == "presence":
        tech -= 0.10
    elif tm == "presence_traitee":
        tech -= 0.03
    s["technique"] = max(-0.25, tech)
    s["liquidite"] = 0

    # Bornes des curseurs
    for fam in BA.DECOTES_CONFIG.values():
        for k, cfg in fam["items"].items():
            s[k] = max(cfg["min"], min(cfg["max"], _r2(s.get(k, 0))))
    # Une décote suggérée reste dans la fourchette documentée du référentiel
    for fam in BA.DECOTES_CONFIG.values():
        for k in fam["items"]:
            v = s[k]
            if not v < 0:
                continue
            ref = referentiel_pour_curseur(ctx, k)
            if not ref or ref.get("min") is None or ref.get("max") is None:
                continue
            lo, hi = -ref["max"] / 100, -ref["min"] / 100
            s[k] = _r2(max(lo, min(hi, v)))

    # Non-cumul des facteurs corrélés : le plus sévère à 100 %, puis 50 % et 30 %
    am = NC.get("facteursAmortis") or [1, 0.5]
    rdc = is_appart and sel("expEtage") == "0"
    clusters = [list(NC["clusterRdc"])] if (rdc and NC.get("clusterRdc")) else [list(c) for c in NC["clustersCorreles"]]
    sugg = []
    for cl in clusters:
        negs = sorted([k for k in cl if (s.get(k) or 0) < 0], key=lambda k: s[k])
        if len(negs) < 2:
            continue
        sugg.append([(k, s[k], _r2(s[k] * am[min(i, len(am) - 1)]), am[min(i, len(am) - 1)]) for i, k in enumerate(negs)])
    for cl in sugg:
        for k, _plein, net, _f in cl:
            s[k] = net
    return s, sugg


# JS : recalcDecotes — cascade de la valeur libre théorique à la valeur retenue
def cascade(ctx, r, valeurs, valeur_libre):
    V = valeurs
    EV = lambda k: V.get(k) or 0
    VL = valeur_libre
    etapes = [("Valeur de marché brute", VL)]

    items = BA.DECOTES_CONFIG["commercialite"]["items"]
    etg = ctx.dom("expEtage")
    etg_raw = str(etg).strip() if etg is not None else ""
    seuil = NC["rdcSeuil"] if NC.get("rdcSeuil") is not None else 0
    is_rdc = etg_raw != "" and parse_float(etg_raw) <= seuil
    clusters = [list(NC["clusterRdc"])] if (is_rdc and NC.get("clusterRdc")) else [list(c) for c in NC["clustersCorreles"]]
    cles_cl = {k for cl in clusters for k in cl}
    somme = 0
    for k in items:
        if k not in cles_cl:
            somme += EV(k)
    for cl in clusters:   # valeurs déjà nettes : appliquées telles quelles (pas de second amortissement)
        vals = [(k, EV(k)) for k in cl if EV(k) != 0]
        for _k, v in vals:
            if v > 0:
                somme += v
        for _k, v in sorted([x for x in vals if x[1] < 0], key=lambda x: x[1]):
            somme += v * 1
    plaf, plaf_sur = BA.DECOTES_CONFIG["commercialite"]["plafond"], BA.DECOTES_CONFIG["commercialite"]["plafondSurcote"]
    if plaf is not None and somme < plaf:
        somme = plaf
    if plaf_sur is not None and somme > plaf_sur:
        somme = plaf_sur
    v_comm = VL * (1 + somme)
    etapes.append(("Commercialité", v_comm))

    travaux_copro = ctx.val("expTravauxCopro") or 0
    gros = arrondi((ctx.val("expSurface") or 0) * 150) if _int0(ctx.sel("expGrosTravauxPrev")) else 0
    v_copro = v_comm * (1 + EV("copropriete") + EV("vetuste_immeuble")) - travaux_copro - gros
    etapes.append(("Copropriété et immeuble", v_copro))
    v_dpe = v_copro * (1 + EV("dpe"))
    etapes.append(("DPE / énergie", v_dpe))
    etat = EV("etat_interieur")
    travaux = ctx.val("expTravaux") or 0
    v_trav = v_dpe * (1 + etat) if etat != 0 else v_dpe - travaux
    etapes.append(("État / travaux", v_trav))
    v_occ = v_trav * (1 + EV("occupation"))
    etapes.append(("Occupation", v_occ))
    v_jur = v_occ * (1 + EV("juridique") + EV("technique") + EV("liquidite"))
    etapes.append(("Juridique et risques", v_jur))
    valeur_auto = arrondi(v_jur)

    meth = r.get("methodes") if isinstance(r.get("methodes"), list) else None
    if meth and any(m.get("nom") != "Comparaison" for m in meth):
        def _p(i):
            x = parse_float((ctx.dom(i) or "").replace(",", ".", 1))
            return x
        sais = {"Comparaison": _p("expPoidsComp"), "Capitalisation": _p("expPoidsCap"), "Coût remplacement": _p("expPoidsCRN")}
        dispo = [m for m in meth if math.isfinite(sais.get(m["nom"], math.nan)) and sais[m["nom"]] >= 0]
        tot = sum(sais[m["nom"]] for m in dispo)
        poids_de = lambda m: (sais[m["nom"]] / tot) if (len(dispo) == len(meth) and tot > 0) else m["poids"]
        w_comp, autres = 0, 0
        for m in meth:
            if m["nom"] == "Comparaison":
                w_comp = poids_de(m)
            else:
                autres += m["val"] * poids_de(m)
        if w_comp < 1:
            ded = (1 - w_comp) * (travaux_copro + gros + (0 if etat != 0 else travaux))
            valeur_auto = arrondi(v_jur * w_comp + autres - ded)
            etapes.append(("Pondération multi-méthodes", valeur_auto))

    ad = r.get("annexesDetail")
    surf = ctx.val("expSurface") or 0
    retenu_m2 = arrondi(valeur_auto / surf) if surf > 0 else (ad["prixM2"] if ad else 0)
    surf_eur = 0
    if ad:
        if ad.get("integreesSurfacePonderee"):
            surf_eur = 0
        elif (ad.get("surfPond") or 0) > 0 and retenu_m2 > 0:
            surf_eur = arrondi(ad["surfPond"] * retenu_m2)
        else:
            surf_eur = ad.get("surfaciques") or 0
        annexes = surf_eur + (ad.get("parking") or 0) + (ad.get("cave") or 0) + (ad.get("piscine") or 0) + (ad.get("chambreService") or 0)
    else:
        annexes = r.get("annexesBrutes") or 0
    if annexes > 0:
        valeur_auto = arrondi(valeur_auto + annexes)
        etapes.append(("Annexes", valeur_auto))

    rv = r.get("ratioViager")
    if vrai(rv) and abs(rv - 1) > 1e-6:
        valeur_auto = arrondi(valeur_auto * rv)
        etapes.append(("Viager occupé", valeur_auto))
    rd = r.get("ratioDroit")
    if vrai(rd) and abs(rd - 1) > 1e-6:
        valeur_auto = arrondi(valeur_auto * rd)
        etapes.append(("Droit évalué", valeur_auto))
    cf = r.get("coefFinalite") or 1
    if vrai(cf) and abs(cf - 1) > 1e-6:
        valeur_auto = arrondi(valeur_auto * cf)
        etapes.append(("Finalité", valeur_auto))
    return valeur_auto, etapes


# JS : getValeurRetenueFinale — valeur que l'application retient et consigne
def valeur_retenue_finale(ctx, r, valeur_auto, valeur_libre):
    expert = parse_float(ctx.dom("expValeurExpert"))
    if vrai(expert) and expert > 0:
        return arrondi(expert)
    va, vl = valeur_auto or 0, valeur_libre or 0
    if va > 0 and abs(va - vl) > 1:
        return arrondi(va)
    return r.get("valeurRetenue") or va or 0


def appliquer_grille(entree, r, maintenant_ms, forcees=None):
    """Chemin de l'écran : suggestion des curseurs, cascade, valeur retenue finale.

    `forcees` : curseurs réglés à la main par l'expert (JS : `_decotesState.userSet`) ; ils
    remplacent la suggestion, non-cumul compris, comme dans renderDecotes."""
    ctx = Ctx(entree, maintenant_ms)
    vl = r.get("valeurLibreTheorique")
    if not vl:
        return {"valeurs": {}, "nonCumul": [], "etapes": [], "valeurAuto": None,
                "valeurFinale": r.get("valeurRetenue")}
    valeurs, nc = suggerer_decotes(ctx, r)
    for k, v in (forcees or {}).items():
        valeurs[k] = v
    va, etapes = cascade(ctx, r, valeurs, vl)
    return {"valeurs": valeurs, "nonCumul": nc, "etapes": etapes, "valeurAuto": va,
            "valeurFinale": valeur_retenue_finale(ctx, r, va, vl)}
