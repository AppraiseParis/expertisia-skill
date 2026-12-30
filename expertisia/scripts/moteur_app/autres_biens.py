"""Moteurs des biens autres que le logement, portés ligne pour ligne depuis l'application.

Source : `functions/api/expertise.js` de l'application (régénéré de `app.html`), fonctions
`_dcfFlux`, `_bailConstruction`, `calculerRural`, `calculerException`, `calculerImmeuble`,
`calculerRecupFonciere`, `calculerTerrain`, `calculerExploitation`, `calculerHotel`,
`calculerBureaux` et `calculerMursCommerce`. `calculerExpertise` y renvoie directement leur
résultat : aucune décote, aucun démembrement ni aucune grille ne s'y ajoute ensuite.

Chaque fonction reçoit le contexte `Ctx` du moteur (lecture des champs `expXx` comme
`getExpVal` / `getExpSel`) et rend le même objet que l'application, libellés compris.
"""
import math

from .js import arrondi, est_fini, fmt, js_str, to_fixed, vrai

_UNDEF = object()   # `undefined` JavaScript : la clé disparaît du JSON


def _f2(v):
    """`String(Math.round(v * 100) / 100).replace(".", ",")`."""
    return js_str(arrondi(v * 100) / 100).replace(".", ",")


def _r(v):
    return arrondi(v)


def _fr(v):
    """`fmt(Math.round(v))`."""
    return fmt(arrondi(v))


def _p1(e):
    """`${e >= 0 ? "+" : ""}${(e * 100).toFixed(1).replace(".", ",")}`."""
    return ("+" if e >= 0 else "") + to_fixed(e * 100, 1).replace(".", ",")


def _gt0(x):
    """`x > 0` en JavaScript (null et undefined sont faux)."""
    return x is not None and x is not _UNDEF and x > 0


def _niveau(s):
    return "élevée" if s >= 80 else "correcte" if s >= 60 else "moyenne" if s >= 40 else "indicatif"


def _borne(s):
    return max(0, min(100, s))


def _cle(d, k):
    """`tdv.k` : la valeur, ou `undefined` si la clé manque."""
    return d[k] if k in d else _UNDEF


def _ou(*v):
    for x in v[:-1]:
        if x is not _UNDEF and vrai(x):
            return x
    return v[-1]


def nettoyer(o):
    """`JSON.stringify` retire les clés `undefined`."""
    if isinstance(o, dict):
        return {k: nettoyer(v) for k, v in o.items() if v is not _UNDEF}
    if isinstance(o, list):
        return [nettoyer(v) for v in o]
    return o


def _annuite(n, c, t):
    """Somme actualisée d'un écart sur la durée restante, fraction d'année comprise."""
    a = 0.0
    for i in range(1, math.floor(n) + 1):
        a += math.pow((1 + c) / (1 + t), i)
    frac = n - math.floor(n)
    if frac > 0:
        a += frac * math.pow((1 + c) / (1 + t), math.ceil(n))
    return a


def _base(ctx, **k):
    """Champs communs à tous les résultats non résidentiels."""
    d = {"crn": None, "comparables": [], "divergenceMethodes": None, "periodeComps": None,
         "coefFinalite": 1, "noteFinalite": "", "finalite": ctx.sel("expFinalite"), "decoteJuridique": 0,
         "noteJuridique": "", "droit": ctx.sel("expDroit"), "decoteOccupation": 0, "isAppart": False,
         "zone": None, "dvfMed": None, "valeurLibreTheorique": None, "annexesBrutes": 0, "annexesDetail": None}
    d.update(k)
    return d


# ── DCF, module commun aux biens de rapport ─────────────────────────────────
def dcf_flux(ctx, o):
    val, sel = ctx.val, ctx.sel
    mode = sel("expDcfMode")
    if mode != "recoupement" and mode != "principal":
        return None
    n = max(1, arrondi(val("expDcfDuree") or 10))
    r = val("expDcfTaux") / 100
    ex = val("expDcfSortie") / 100
    if not r > 0 or not ex > 0:
        return {"erreur": "Actualisation des flux : renseignez le taux d'actualisation et le taux de sortie."}
    g = val("expDcfCroissance") / 100
    fc = val("expDcfFrais") / 100
    cx = val("expDcfCapex") / 100
    vac_m = val("expDcfVacance")
    ech = max(0, o.get("annees") or 0)
    lc = o["loyerActuel"]
    lr = o["loyerRenouvellement"] if o.get("loyerRenouvellement") is not None else o["loyerActuel"]
    chg = o.get("charges") or 0
    vac_init = o.get("vacanceInitialeMois")

    def revenu(t):
        L = (lc if t <= ech else lr) * math.pow(1 + g, t - 1)
        v = L
        if vrai(vac_init) and t == 1:
            v -= L * min(12, vac_init) / 12
        if ech > 0 and vac_m > 0 and t == math.floor(ech) + 1:
            v -= L * min(12, vac_m) / 12
        return v

    def net(t):
        b = revenu(t)
        return b - b * cx - chg * math.pow(1 + g, t - 1)

    pv = 0.0
    for t in range(1, n + 1):
        pv += net(t) / math.pow(1 + r, t)
    revente = (lr * math.pow(1 + g, n) * (1 - cx) - chg * math.pow(1 + g, n)) / ex * (1 - fc)
    pv_rev = revente / math.pow(1 + r, n)
    valeur = pv + pv_rev
    ref = o.get("reference")
    e = (valeur - ref) / ref if ref is not None and ref > 0 else None
    loyer = (f"en place {_fr(lc)} €/an jusqu'à l'échéance ({_f2(ech)} an(s)), puis {_fr(lr)} €/an"
             if ech > 0 else f"{_fr(lr)} €/an")
    lignes = [
        f"Actualisation des flux sur {n} ans au taux de {_f2(r * 100)} % : revenus nets actualisés {_fr(pv)} € "
        f"(loyer {loyer}, croissance {_f2(g * 100)} %/an, provision pour travaux {_f2(cx * 100)} %"
        f"{f', {_f2(vac_m)} mois de vacance à la relocation' if vac_m > 0 and ech > 0 else ''}"
        f"{f', charges {_fr(chg)} €/an' if chg > 0 else ''})",
        f"Revente en année {n} : revenu de l'année suivante / {_f2(ex * 100)} %, frais de cession {_f2(fc * 100)} % = "
        f"{_fr(revente)} €, actualisée {_fr(pv_rev)} € ({js_str(arrondi(pv_rev / valeur * 100))} % de la valeur)",
        f"Valeur par actualisation des flux : {_fr(valeur)} €"
        f"{f' ({_p1(e)} % par rapport à la capitalisation)' if e is not None else ''}"
        f"{' — méthode principale retenue par l' + chr(39) + 'expert' if mode == 'principal' else ' — recoupement, sans poids'}",
    ]
    if n > 10:
        lignes.append(f"Horizon de {n} ans : au-delà de 10 ans, les hypothèses de projection deviennent fragiles "
                      f"(6 à 10 ans recommandés) — à justifier")
    return {"valeur": valeur, "principal": mode == "principal", "lignes": lignes}


def _appliquer_dcf(ctx, o, V, detail_comp):
    d = dcf_flux(ctx, o)
    if d and d.get("erreur"):
        return d, V
    if d:
        detail_comp.extend(d["lignes"])
        if d["principal"]:
            V = d["valeur"]
    return d, V


# ── Bail à construction : droits du preneur ─────────────────────────────────
def bail_construction(ctx, V, revenu, taux_pct, travaux, detail):
    val = ctx.val
    if ctx.sel("expDroit") != "bac":
        return {"V": V, "applique": False}
    n = val("expBcDuree")
    red = val("expBcRedevance") if val("expBcRedevance") > 0 else 0
    t_pct = val("expBcTaux") if val("expBcTaux") > 0 else taux_pct
    if not n > 0:
        return {"erreur": "Bail à construction : renseignez le nombre d'années restant à courir jusqu'à l'échéance du bail."}
    R = revenu - red
    i = t_pct / 100
    if not R > 0:
        return {"erreur": "Bail à construction : la redevance absorbe le revenu — vérifiez les montants."}
    a = (1 - math.pow(1 + i, -n)) / i
    vb = R * a - (travaux if travaux > 0 else 0)
    detail.append(
        f"Bail à construction — droits du preneur : les constructions reviennent au bailleur du terrain dans {_f2(n)} an(s). "
        f"Revenu {_fr(revenu)} €/an{f' − redevance {_fr(red)} €/an' if red > 0 else ''} = {_fr(R)} €/an, "
        f"actualisé à {_f2(t_pct)} % sur {_f2(n)} an(s) (coefficient {_f2(a)})"
        f"{', travaux déduits' if travaux > 0 else ''} = {_fr(vb)} € — valeur en pleine propriété, pour mémoire : {_fr(V)} €")
    return {"V": vb, "applique": True}


def _nom_revenu(bc, dcf):
    if bc is not None and bc["applique"]:
        return "Actualisation des revenus (bail à construction)"
    return "Actualisation des flux" if dcf and dcf["principal"] else "Capitalisation"


# ── Bien rural ──────────────────────────────────────────────────────────────
class _Manque(Exception):
    pass


def calculer_rural(ctx):
    val, sel = ctx.val, ctx.sel
    L, detail_comp, detail_cap = [], [], []

    def pair(ha, px, lib, err):
        if not ha > 0:
            return 0
        if not px > 0:
            raise _Manque(err)
        v = ha * px
        L.append([lib, v])
        detail_comp.append(f"{lib} : {_f2(ha)} ha × {fmt(px)} €/ha = {_fr(v)} €")
        return v

    V = 0
    try:
        V += pair(val("expRuTerresLibresHa"), val("expRuTerresLibresPrix"), "Terres et prés libres", "terres libres")
        V += pair(val("expRuTerresLoueesHa"), val("expRuTerresLoueesPrix"), "Terres et prés loués", "terres louées")
        V += pair(val("expRuVignesHa"), val("expRuVignesPrix"), "Vignes", "vignes")
        V += pair(val("expRuForetHa"), val("expRuForetFonds"), "Forêt — fonds", "fonds forestier")
    except _Manque as quoi:
        return {"error": "rural_prix", "message": f"Bien rural : renseignez le prix à l'hectare des {quoi}."}
    peu = val("expRuPeuplement")
    if peu > 0:
        ab = min(50, max(0, val("expRuPeuplementAbat"))) / 100
        vp = peu * (1 - ab)
        V += vp
        L.append(["Forêt — peuplement", vp])
        detail_comp.append(
            f"Forêt — peuplement (bois sur pied) : {_fr(peu)} € − abattement de {js_str(arrondi(ab * 100))} % "
            f"(coupe à blanc non permise, bois non mûrs, risques) = {_fr(vp)} €" if ab > 0 else
            f"Forêt — peuplement (bois sur pied) : {_fr(peu)} € — sans abattement : la forêt vaut en général moins que "
            f"la somme du fonds et du peuplement (abattement usuel inférieur à 30 %), à apprécier")
    ch, cht = val("expRuChasse"), val("expRuChasseTaux")
    if ch > 0:
        if not cht > 0:
            return {"error": "rural_chasse", "message": "Bien rural : renseignez le taux de capitalisation de la chasse."}
        v = ch / (cht / 100)
        V += v
        L.append(["Chasse", v])
        detail_comp.append(f"Chasse : {_fr(ch)} €/an capitalisés à {_f2(cht)} % = {_fr(v)} €")
    hm, hp = val("expRuHabM2"), val("expRuHabPrix")
    if hm > 0:
        if not hp > 0:
            return {"error": "rural_habitation", "message": "Bien rural : renseignez le prix au m² de l'habitation."}
        V += hm * hp
        L.append(["Habitation", hm * hp])
        detail_comp.append(f"Habitation : {_fr(hm)} m² × {fmt(hp)} €/m² = {_fr(hm * hp)} €")
    bm, bp = val("expRuBatM2"), val("expRuBatPrix")
    if bm > 0:
        if not bp > 0:
            return {"error": "rural_batiments", "message": "Bien rural : renseignez la valeur au m² des bâtiments d'exploitation."}
        V += bm * bp
        L.append(["Bâtiments d'exploitation", bm * bp])
        detail_comp.append(f"Bâtiments d'exploitation : {_fr(bm)} m² × {fmt(bp)} €/m² = {_fr(bm * bp)} €")
    if not V > 0:
        return {"error": "rural_vide", "message": "Bien rural : renseignez au moins une composante (terres, vignes, forêt, bâtiments)."}
    trav = val("expRuTravaux")
    if trav > 0:
        V -= trav
        detail_comp.append(f"Travaux ou mise aux normes : −{_fr(trav)} €")
    detail_comp.append(f"Valeur par composantes : {_fr(V)} €")
    hl, fe, ft = val("expRuTerresLoueesHa"), val("expRuFermage"), val("expRuFermageTaux")
    val_cap = None
    if hl > 0 and fe > 0 and ft > 0:
        val_cap = hl * fe / (ft / 100)
        vL = hl * val("expRuTerresLoueesPrix")
        e = (val_cap - vL) / vL
        detail_cap.append(
            f"Recoupement des terres louées par la capitalisation des fermages : {_f2(hl)} ha × {fmt(fe)} €/ha/an / {_f2(ft)} % "
            f"= {_fr(val_cap)} € ({_p1(e)} % par rapport au prix des terres louées) — sans poids ; le marché des terres "
            f"paie d'ordinaire plus que le seul fermage capitalisé")
    ha_tot = val("expRuTerresLibresHa") + hl + val("expRuVignesHa") + val("expRuForetHa")
    score = 35
    fiab = ["Fiabilité fondée sur les prix à l'hectare retenus par l'expert (barème indicatif annuel, ventes Safer) — non mesurée.", "+35 : base"]
    v_ = sel("expVisite")
    if v_ in ("interieure", "partielle", "exterieure"):
        score += 15
        fiab.append("+15 : bien visité")
    if vrai(val_cap):
        score += 10
        fiab.append("+10 : recoupement par les fermages")
    score = _borne(score)
    vr = _r(V)
    return _base(ctx,
        comparaison=vr, capitalisation=_r(val_cap) if vrai(val_cap) else None,
        valeurRetenue=vr, fourchetteBas=_r(V * 0.85), fourchetteHaut=_r(V * 1.15), atypique=True,
        methodes=[{"nom": "Comparaison", "val": V, "poids": 1}], profilPonderation="bien rural — somme des composantes",
        detailComp=detail_comp, detailCap=detail_cap, detailCRN=["Sans objet."], impacts=[],
        occupation="loue" if hl > 0 else "libre", deductions=trav or 0, poidsDetail="Comparaison: 100%",
        surface=hm or 0, type="rural", tauxCap=None, surfaceUtilePonderee=0,
        scoreFiabilite=score, niveauFiabilite=_niveau(score), fiabiliteDetails=fiab, visite=v_,
        rural={"composantes": [{"nom": n, "valeur": _r(v)} for n, v in L], "hectares": arrondi(ha_tot * 100) / 100,
               "terresLoueesHa": hl, "fermage": fe, "valCap": _r(val_cap) if vrai(val_cap) else None, "travaux": trav})


# ── Bien d'exception ────────────────────────────────────────────────────────
def calculer_exception(ctx):
    val, sel = ctx.val, ctx.sel
    LIB = {"demeure": "demeure de caractère", "chateau": "château, manoir",
           "propriete": "propriété avec parc ou domaine", "atypique": "bien atypique"}
    fmt_ = sel("expXcFormat") if sel("expXcFormat") in LIB else "demeure"
    S, p = val("expXcSurface"), val("expXcPrix")
    if not S > 0:
        return {"error": "exception_surface", "message": "Bien d'exception : renseignez la surface habitable."}
    if not p > 0:
        return {"error": "exception_prix", "message": "Bien d'exception : renseignez le prix de référence tiré de vos références élargies."}
    detail_comp, detail_crn = [], []
    po, ng = val("expXcPartOffres") / 100, val("expXcNego") / 100
    p_net = p * (1 - po * ng)
    offres = (f", dont {js_str(arrondi(po * 100))} % tirés d'offres ramenés de {js_str(arrondi(ng * 100))} % de négociation "
              f"→ {_fr(p_net)} €/m²") if po > 0 and ng > 0 else ""
    detail_comp.append(f"Comparaison élargie : {fmt(p)} €/m²{offres} × {_fr(S)} m² = {_fr(p_net * S)} €")
    V = p_net * S
    dep = val("expXcDep")
    dc = val("expXcDepCoef") or 0.30
    if dep > 0:
        v = dep * dc * p_net
        V += v
        detail_comp.append(f"Dépendances : {_fr(dep)} m² × {_f2(dc)} × {_fr(p_net)} €/m² = {_fr(v)} €")
    ha, ph = val("expXcParcHa"), val("expXcParcPrix")
    if ha > 0:
        if not ph > 0:
            return {"error": "exception_parc", "message": "Bien d'exception : renseignez le prix à l'hectare du parc ou des terres."}
        v = ha * ph
        V += v
        detail_comp.append(f"Parc ou terres : {_f2(ha)} ha × {fmt(ph)} €/ha = {_fr(v)} €")
    dl, ch = val("expXcDelai"), val("expXcCharges")
    if dl > 0 and ch > 0:
        port = ch * dl / 12
        V -= port
        detail_comp.append(f"Délai de vente excédentaire : {_f2(dl)} mois × {_fr(ch)} €/an de charges de détention = −{_fr(port)} € (coût de portage)")
    trav = val("expXcTravaux")
    if trav > 0:
        V -= trav
        detail_comp.append(f"Travaux de remise en état : −{_fr(trav)} €")
    detail_comp.append(f"Valeur par comparaison élargie : {_fr(V)} € ({_fr(V / S)} €/m² tout compris)")
    if fmt_ == "chateau" and S > 700:
        detail_comp.append("Au-delà d'environ 700 à 1 000 m² pondérés, un château vaut de moins en moins cher au m², parfois moins "
                           "en valeur totale, le poids des charges l'emportant : ne comparer qu'avec des châteaux de la même "
                           "catégorie de taille.")
    detail_comp.append("Une valeur de convenance — ce qu'un acquéreur particulier paierait pour un motif personnel — est écartée du raisonnement.")
    cn, vt, tr = val("expXcCoutNeuf"), val("expXcVetuste") / 100, val("expXcTerrain")
    val_crn = None
    if cn > 0 and fmt_ == "chateau":
        detail_crn.append("Vérification sol + construction écartée pour un château : on ne reconstruit plus de tels bâtiments, "
                          "et les notions de coût de reconstruction et d'abattement pour vétusté y seraient artificielles.")
    elif cn > 0:
        constr = cn * (S + dep * dc) * (1 - vt)
        val_crn = constr + tr + (ha * ph if ha > 0 else 0)
        e = (val_crn - V) / V
        detail_crn.append(
            f"Vérification sol + construction : bâti {fmt(cn)} €/m² × {_fr(S + dep * dc)} m² × (1 − {js_str(arrondi(vt * 100))} % "
            f"de vétusté) = {_fr(constr)} €{f' + terrain {_fr(tr)} €' if tr > 0 else ''}"
            f"{f' + parc {_fr(ha * ph)} €' if ha > 0 else ''} = {_fr(val_crn)} € ({_p1(e)} % par rapport à la comparaison) "
            f"— méthode de vérification, sans poids")
        if e > 0.3:
            detail_crn.append("Le coût de reconstruction dépasse nettement la valeur de marché : c'est la règle pour un bien "
                              "d'exception — le marché ne paie pas ce qu'il coûterait à bâtir.")
    else:
        detail_crn.append("Vérification sol + construction non renseignée.")
    nr = val("expXcNbRefs")
    score, fiab = 25, ["+25 : base"]
    if nr >= 5:
        score += 25
        fiab.append(f"+25 : {js_str(nr)} références")
    elif nr >= 3:
        score += 15
        fiab.append(f"+15 : {js_str(nr)} références")
    else:
        fiab.append(f"+0 : {js_str(nr) if vrai(nr) else 'aucune'} référence(s) déclarée(s) — marché très étroit")
    if po > 0.5:
        score -= 10
        fiab.append("−10 : références majoritairement tirées d'offres")
    v_ = sel("expVisite")
    if v_ == "interieure":
        score += 15
        fiab.append("+15 : visite intérieure complète")
    if vrai(val_crn):
        score += 10
        fiab.append("+10 : vérification sol + construction effectuée")
    score = _borne(score)
    vr = _r(V)
    return _base(ctx,
        comparaison=vr, capitalisation=None, crn=_r(val_crn) if vrai(val_crn) else None,
        valeurRetenue=vr, fourchetteBas=_r(V * 0.85), fourchetteHaut=_r(V * 1.15), atypique=True,
        methodes=[{"nom": "Comparaison", "val": V, "poids": 1}], profilPonderation=LIB[fmt_] + " — comparaison élargie",
        detailComp=detail_comp, detailCap=[], detailCRN=detail_crn, impacts=[],
        occupation="libre", deductions=trav or 0, poidsDetail="Comparaison: 100%",
        surface=S, type="exception", tauxCap=None, surfaceUtilePonderee=S,
        scoreFiabilite=score, niveauFiabilite=_niveau(score), fiabiliteDetails=fiab, visite=v_,
        exception={"format": fmt_, "libelle": LIB[fmt_], "surface": S, "prix": p, "prixNet": _r(p_net), "nbRefs": nr,
                   "partOffres": po * 100, "nego": ng * 100, "dependances": dep, "parcHa": ha, "parcPrix": ph, "delai": dl,
                   "charges": ch, "travaux": trav, "valCRN": _r(val_crn) if vrai(val_crn) else None})


# ── Immeuble de rapport en bloc ─────────────────────────────────────────────
def calculer_immeuble(ctx):
    val, sel = ctx.val, ctx.sel
    S, lots, Lp, Lv = val("expImSurface"), val("expImLots"), val("expImLoyers"), val("expImLoyersVacants")
    taux_pct = val("expImTaux")
    if not S > 0:
        return {"error": "immeuble_surface", "message": "Immeuble : renseignez la surface habitable totale."}
    if not Lp + Lv > 0:
        return {"error": "immeuble_loyers", "message": "Immeuble : renseignez les loyers de l'état locatif."}
    if not taux_pct > 0:
        return {"error": "immeuble_taux", "message": "Immeuble : renseignez le taux de capitalisation en bloc tiré de vos références."}
    tau, vac, chg = taux_pct / 100, val("expImVacance") / 100, val("expImCharges")
    detail_cap, detail_comp = [], []
    brut = Lp + Lv
    net = brut * (1 - vac) - chg
    detail_cap.append(f"Loyers en place {_fr(Lp)} €/an{f' + loyer de marché des lots vacants {_fr(Lv)} €/an' if Lv > 0 else ''} "
                      f"= {_fr(brut)} €/an HC ({_fr(brut / S)} €/m²/an)")
    detail_cap.append(f"Vacance et impayés {_f2(vac * 100)} %, charges non récupérables {_fr(chg)} € → revenu net {_fr(net)} €/an")
    if not net > 0:
        return {"error": "immeuble_net", "message": "Immeuble : le revenu net est nul ou négatif — vérifiez les charges."}
    V = net / tau
    detail_cap.append(f"Valeur en bloc : {_fr(net)} / {_f2(taux_pct)} % = {_fr(V)} € (taux brut {_f2(brut / V * 100)} %, valeur hors droits)")
    trav = val("expImTravaux")
    if trav > 0:
        V -= trav
        detail_cap.append(f"Travaux : −{_fr(trav)} € → {_fr(V)} €")
    detail_cap.append(f"Soit {_fr(V / S)} €/m²{f' et {_fr(V / lots)} € par lot' if lots > 0 else ''}")
    if lots > 5:
        detail_cap.append("Plus de cinq lots : si ce sont des logements, la vente en bloc ouvre un droit de préemption aux locataires "
                          "(loi du 31 décembre 1975, art. 10-1), sauf si l'acquéreur s'engage à proroger les baux en cours pour "
                          "six ans — à vérifier avant la vente.")
    if sel("expFinalite") == "succession":
        detail_cap.append("Succession : l'immeuble transmis entier s'évalue en bloc ; une valeur par lot ne se déduit pas d'une "
                          "division de la valeur en bloc.")
    val_comp = val_dec = None
    pb = val("expImPrixBloc")
    if pb > 0:
        val_comp = pb * S - (trav if trav > 0 else 0)
        e = (val_comp - V) / V
        detail_comp.append(f"Recoupement par la comparaison d'immeubles entiers : {fmt(pb)} €/m² × {_fr(S)} m² = {_fr(val_comp)} € "
                           f"({_p1(e)} %) — méthode de contrôle, sans poids")
    pl = val("expImPrixLot")
    if pl > 0:
        po, dO, fd = val("expImPartOccupee") / 100, val("expImDecoteOcc") / 100, val("expImFraisDecoupe") / 100
        revente = S * pl * (1 - po * dO)
        val_dec = revente * (1 - fd) - (trav if trav > 0 else 0)
        e = (val_dec - V) / V
        occ = f", {js_str(arrondi(po * 100))} % occupés décotés de {js_str(arrondi(dO * 100))} %" if po > 0 else ""
        detail_comp.append(f"Contrôle par la découpe : {_fr(S)} m² × {fmt(pl)} €/m²{occ} = {_fr(revente)} € de revente, moins "
                           f"{js_str(arrondi(fd * 100))} % de frais, délais et marge = {_fr(val_dec)} € ({_p1(e)} % par rapport à "
                           f"la valeur en bloc) — prix qu'un opérateur pourrait payer, pas la valeur vénale")
    score, fiab = 30, ["+30 : base"]
    v_ = sel("expVisite")
    if v_ == "interieure":
        score += 15
        fiab.append("+15 : visite intérieure")
    elif v_ == "partielle":
        score += 5
        fiab.append("+5 : visite partielle")
    if chg > 0:
        score += 10
        fiab.append("+10 : charges non récupérables renseignées")
    else:
        score -= 10
        fiab.append("−10 : aucune charge non récupérable saisie — revenu net probablement surévalué")
    if vrai(val_comp):
        e = abs((val_comp - V) / V)
        score += 20 if e <= 0.15 else 5
        fiab.append(f"+20 : comparaison concordante (écart {js_str(arrondi(e * 100))} %)" if e <= 0.15
                    else f"+5 : écart de {js_str(arrondi(e * 100))} % avec la comparaison, à expliquer")
    if vrai(val_dec):
        score += 10
        fiab.append("+10 : contrôle par la découpe effectué")
    score = _borne(score)
    dcf, V = _appliquer_dcf(ctx, {"loyerActuel": net, "loyerRenouvellement": net, "annees": 0, "reference": V}, V, detail_comp)
    if dcf and dcf.get("erreur"):
        return {"error": "dcf", "message": dcf["erreur"]}
    bc = bail_construction(ctx, V, net, taux_pct, trav, detail_cap)
    if bc.get("erreur"):
        return {"error": "bail_construction", "message": bc["erreur"]}
    V = bc["V"]
    vr = _r(V)
    return _base(ctx,
        comparaison=_r(val_comp) if vrai(val_comp) else None, capitalisation=vr,
        valeurRetenue=vr, fourchetteBas=_r(V * 0.90), fourchetteHaut=_r(V * 1.10), atypique=False,
        methodes=[{"nom": _nom_revenu(bc, dcf), "val": V, "poids": 1}], profilPonderation="immeuble de rapport — valeur en bloc",
        detailComp=detail_comp, detailCap=detail_cap, detailCRN=["Méthode non retenue pour un immeuble de rapport en état d'usage."],
        impacts=[], occupation="loue", deductions=trav or 0, poidsDetail="Capitalisation: 100%",
        surface=S, type="immeuble", tauxCap=tau, surfaceUtilePonderee=S,
        scoreFiabilite=score, niveauFiabilite=_niveau(score), fiabiliteDetails=fiab, visite=v_,
        immeuble={"surface": S, "lots": lots, "loyers": Lp, "loyersVacants": Lv, "vacance": vac * 100, "charges": chg,
                  "net": _r(net), "taux": taux_pct, "prixBloc": pb, "valComp": _r(val_comp) if vrai(val_comp) else None,
                  "valDecoupe": _r(val_dec) if vrai(val_dec) else None, "travaux": trav})


# ── Récupération foncière ───────────────────────────────────────────────────
def calculer_recup_fonciere(ctx):
    val, sel = ctx.val, ctx.sel
    T = val("expTerrain")
    if not T > 0:
        return {"error": "recup_terrain", "message": "Récupération foncière : renseignez la surface du terrain."}
    tdv = ctx.st.get("terrainsDvf") or None
    p_saisi = val("expTerrainPrixM2") or 0
    pT = p_saisi if p_saisi > 0 else (tdv["prixM2"] if tdv and _gt0(_cle(tdv, "n")) and tdv["n"] >= 3
                                      and _gt0(_cle(tdv, "prixM2")) else 0)
    if not pT > 0:
        return {"error": "recup_prix", "message": "Récupération foncière : renseignez le prix du terrain nu, faute de ventes de terrains à bâtir dans le secteur."}
    dem = val("expDemolition")
    if not dem > 0:
        return {"error": "recup_demolition", "message": "Récupération foncière : renseignez le coût de démolition et de libération (devis)."}
    nu = T * pT
    V = max(0, nu - dem)
    src = ("prix de terrain nu retenu par l'expert" if p_saisi > 0 else
           f"médiane de {js_str(tdv['n'])} ventes de terrains à bâtir ({_ou(_cle(tdv, 'perimetre'), 'secteur')}, "
           f"{_ou(_cle(tdv, 'periode'), 'DVF')})")
    detail_crn = [
        "Bâti sans valeur d'usage : récupération foncière (choix de l'expert)",
        f"Terrain nu, libéré : {fmt(T)} m² × {fmt(pT)} €/m² = {_fr(nu)} € — {src}",
        f"Démolition et libération du terrain (devis) : −{_fr(dem)} €",
        f"Valeur = {_fr(V)} €{f' (démolition = {to_fixed(dem / nu * 100, 1).replace(chr(46), chr(44))} % du terrain nu)' if nu > 0 else ''}",
    ]
    score, fiab = 30, ["+30 : base"]
    if p_saisi > 0:
        score += 10
        fiab.append("+10 : prix de terrain nu retenu par l'expert")
    n = _cle(tdv, "n") if tdv else _UNDEF
    if tdv and _gt0(n) and n >= 10:
        score += 20
        fiab.append(f"+20 : {js_str(n)} ventes de terrains dans le secteur")
    elif tdv and _gt0(n) and n >= 3:
        score += 10
        fiab.append(f"+10 : {js_str(n)} ventes de terrains seulement")
    score += 15
    fiab.append("+15 : coût de démolition chiffré")
    if sel("expVisite") in ("interieure", "partielle", "exterieure"):
        score += 10
        fiab.append("+10 : bien visité")
    score = _borne(score)
    vr = _r(V)
    return _base(ctx,
        comparaison=None, capitalisation=None, crn=vr,
        valeurRetenue=vr, fourchetteBas=_r(V * 0.85), fourchetteHaut=_r(V * 1.15), atypique=True,
        methodes=[{"nom": "Récupération foncière", "val": V, "poids": 1}],
        profilPonderation="maison — récupération foncière (bâti sans valeur d'usage)",
        detailComp=["Comparaison avec des maisons en état d'usage : sans objet pour un bâti à démolir."],
        detailCap=["Sans objet pour un bâti à démolir."], detailCRN=detail_crn,
        impacts=[{"carac": "Récupération foncière", "valeur": "Bâti à démolir", "coef": None, "impact_pct": None, "impact_eur": -dem}],
        periodeComps=_cle(tdv, "periode") if tdv else None,
        occupation=sel("expOccupation") or "libre", deductions=dem, poidsDetail="Récupération foncière: 100%",
        surface=val("expSurface") or 0, type="maison", tauxCap=None, surfaceUtilePonderee=T,
        scoreFiabilite=score, niveauFiabilite=_niveau(score), fiabiliteDetails=fiab, visite=sel("expVisite"),
        recupFonciere={"terrain": T, "prixM2": pT, "source": src, "terrainNu": _r(nu), "demolition": _r(dem)})


# ── Terrain à bâtir ─────────────────────────────────────────────────────────
def calculer_terrain(ctx):
    val, sel = ctx.val, ctx.sel
    S = val("expTeSurface")
    if not S > 0:
        return {"error": "terrain_surface", "message": "Terrain : renseignez la surface."}
    tdv = ctx.st.get("terrainsDvf") or None
    n_ref = _cle(tdv, "n") if tdv else _UNDEF
    p_ref = val("expTePrixRef") if val("expTePrixRef") > 0 else (
        tdv["prixM2"] if tdv and _gt0(n_ref) and n_ref >= 3 and _gt0(_cle(tdv, "prixM2")) else 0)
    detail_comp, detail_cap = [], []
    val_comp = None
    if p_ref > 0:
        src = ("référence saisie par l'expert" if val("expTePrixRef") > 0 else
               f"médiane de {js_str(tdv['n'])} ventes de terrains à bâtir ({_ou(_cle(tdv, 'perimetre'), 'secteur')}, "
               f"{_ou(_cle(tdv, 'periode'), 'DVF')})")
        typ = val("expTeTypique") if val("expTeTypique") > 0 else ((_ou(_cle(tdv, "surfaceTypique"), 0) if tdv else 0) or 0)
        k2 = max(0.1, min(1, val("expTeCoefZ2") or 0.40))
        if sel("expTeDivisible") != "oui" and typ > 0 and S > 1.5 * typ:
            val_comp = typ * p_ref + (S - typ) * p_ref * k2
            detail_comp.append(
                f"Zones de valeur décroissante (terrain non divisible) : parcelle courante {_fr(typ)} m² × {fmt(p_ref)} €/m² + "
                f"surplus {_fr(S - typ)} m² × {_fr(p_ref * k2)} €/m² ({js_str(arrondi(k2 * 100))} %) = {_fr(val_comp)} € — "
                f"prix de référence : {src}")
        else:
            val_comp = S * p_ref
            detail_comp.append(f"Comparaison : {_fr(S)} m² × {fmt(p_ref)} €/m² = {_fr(val_comp)} € — {src}")
            if typ > 0 and S < 0.67 * typ:
                detail_comp.append(
                    f"Terrain nettement plus petit que la parcelle courante du secteur ({_fr(typ)} m²) : au prix moyen du m², il "
                    f"est sous-évalué, les petits terrains se vendant plus cher au m². S'il reste constructible seul, raisonnez au "
                    f"lot — prix d'une parcelle constructible du secteur — et saisissez le prix au m² qui en découle.")
    else:
        detail_comp.append("Comparaison impossible : aucune vente de terrain à bâtir exploitable dans le secteur et aucun prix de référence saisi.")
    sdp = val("expTeSdp")
    val_cr = None
    if sdp > 0:
        r = val("expTeRendement") or 0.86
        pv, cc = val("expTePrixVente"), val("expTeCout")
        if not pv > 0 or not cc > 0:
            return {"error": "terrain_bilan", "message": "Terrain : pour le compte à rebours, renseignez le prix de vente du neuf et le coût de construction."}
        shab = sdp * r
        ca_ttc = shab * pv
        ca_ht = ca_ttc / 1.2
        constr = sdp * cc
        hon = constr * (val("expTeHonoraires") / 100)
        fg = ca_ttc * (val("expTeFraisGen") / 100)
        marge = ca_ttc * (val("expTeMarge") / 100)
        chg = val("expTeCharges")
        cf = ca_ht - constr - hon - fg - marge - chg
        fa = val("expTeFraisAcq") / 100
        val_cr = cf / (1 + fa)
        detail_cap.append(f"Programme : {_fr(sdp)} m² de plancher × rendement {_f2(r)} = {_fr(shab)} m² habitables × {fmt(pv)} €/m² TTC "
                          f"= {_fr(ca_ttc)} € TTC ({_fr(ca_ht)} € HT)")
        detail_cap.append(f"Coût de construction : {_fr(sdp)} m² × {fmt(cc)} €/m² = {_fr(constr)} € ; honoraires et imprévus "
                          f"{_f2(val('expTeHonoraires'))} % : {_fr(hon)} €")
        detail_cap.append(f"Frais généraux {_f2(val('expTeFraisGen'))} % et marge {_f2(val('expTeMarge'))} % du chiffre d'affaires TTC : "
                          f"{_fr(fg + marge)} €{f' ; taxes d{chr(39)}urbanisme et frais de libération : {_fr(chg)} €' if chg > 0 else ''}")
        detail_cap.append(f"Charge foncière = {_fr(ca_ht)} − {_fr(constr + hon + fg + marge + chg)} = {_fr(cf)} € HT ; valeur du terrain, "
                          f"frais d'acquisition de {_f2(fa * 100)} % déduits : {_fr(val_cr)} €")
        if val_cr <= 0:
            detail_cap.append("Bilan négatif : aucune promotion n'est faisable aujourd'hui dans ces conditions ; cela ne signifie pas "
                              "que le terrain ne vaut rien — il peut avoir un autre usage.")
    methodes = []
    if val_cr is not None and val_cr > 0:
        methodes.append({"nom": "Compte à rebours", "val": val_cr, "poids": 1})
    if val_comp is not None:
        methodes.append({"nom": "Comparaison", "val": val_comp, "poids": 0 if methodes else 1})
    if not methodes:
        return {"error": "terrain_donnees", "message": "Terrain : ni ventes de terrains exploitables, ni prix de référence, ni bilan positif — renseignez un prix de référence ou un projet."}
    V = next(m for m in methodes if m["poids"] == 1)["val"]
    methodes = [m for m in methodes if m["poids"] > 0]
    if _gt0(val_cr) and vrai(val_comp):
        e = (val_comp - val_cr) / val_cr
        detail_comp.append(f"Recoupement : la comparaison s'écarte de {to_fixed(e * 100, 1).replace('.', ',')} % du compte à rebours — "
                           f"méthode de contrôle, sans poids")
    score, fiab = 30, ["+30 : base"]
    if tdv and _gt0(n_ref) and n_ref >= 10:
        score += 20
        fiab.append(f"+20 : {js_str(n_ref)} ventes de terrains dans le secteur")
    elif tdv and _gt0(n_ref) and n_ref >= 3:
        score += 10
        fiab.append(f"+10 : {js_str(n_ref)} ventes de terrains seulement")
    else:
        fiab.append("+0 : pas de ventes de terrains exploitables")
    if _gt0(val_cr) and vrai(val_comp):
        e = abs((val_comp - val_cr) / val_cr)
        score += 20 if e <= 0.2 else 5
        fiab.append("+20 : compte à rebours et comparaison concordent" if e <= 0.2
                    else f"+5 : écart de {js_str(arrondi(e * 100))} % entre compte à rebours et comparaison, à expliquer")
    if sel("expVisite") in ("interieure", "partielle", "exterieure"):
        score += 10
        fiab.append("+10 : terrain visité")
    score = _borne(score)
    vr = _r(V)
    return _base(ctx,
        comparaison=_r(val_comp) if vrai(val_comp) else None, capitalisation=None,
        valeurRetenue=vr, fourchetteBas=_r(V * 0.85), fourchetteHaut=_r(V * 1.15), atypique=True,
        methodes=methodes,
        profilPonderation="terrain à bâtir — compte à rebours" if _gt0(val_cr) else "terrain à bâtir — comparaison",
        detailComp=detail_comp, detailCap=detail_cap, detailCRN=["Sans objet pour un terrain nu."], impacts=[],
        periodeComps=_cle(tdv, "periode") if tdv else None,
        occupation="libre", deductions=0,
        poidsDetail=" / ".join(f"{m['nom']}: {to_fixed(m['poids'] * 100, 0)}%" for m in methodes),
        surface=S, type="terrain", tauxCap=None, surfaceUtilePonderee=S,
        scoreFiabilite=score, niveauFiabilite=_niveau(score), fiabiliteDetails=fiab, visite=sel("expVisite"),
        terrain={"surface": S, "prixRef": p_ref, "refs": n_ref if tdv else 0,
                 "perimetre": _cle(tdv, "perimetre") if tdv else None, "periode": _cle(tdv, "periode") if tdv else None,
                 "sdp": sdp, "valComp": _r(val_comp) if vrai(val_comp) else None,
                 "valCR": _r(val_cr) if val_cr is not None else None})


# ── Établissement d'exploitation (EHPAD, clinique, résidence gérée) ─────────
def calculer_exploitation(ctx):
    val, sel = ctx.val, ctx.sel
    LIB = {"ehpad": "EHPAD", "clinique": "clinique", "residence_etudiante": "résidence étudiante",
           "residence_services": "résidence de services", "autre": "local monovalent"}
    fmt_ = sel("expExFormat") if sel("expExFormat") in LIB else "ehpad"
    u, ca_saisi, px, occ = val("expExUnites"), val("expExCA"), val("expExPrix"), val("expExOcc") / 100
    eff, taux_pct = val("expExEffort") / 100, val("expExTaux")
    if not u > 0:
        return {"error": "expl_unites", "message": "Établissement : renseignez le nombre d'unités (lits, chambres ou logements)."}
    par_mois = sel("expExPeriode") == "mois"
    ca_theo = u * px * (12 if par_mois else 365) * occ if px > 0 and occ > 0 else 0
    ca = ca_saisi if ca_saisi > 0 else ca_theo
    if not ca > 0:
        return {"error": "expl_ca", "message": "Établissement : renseignez le chiffre d'affaires des comptes, ou le prix unitaire et le taux d'occupation."}
    if not eff > 0:
        return {"error": "expl_effort", "message": "Établissement : renseignez le taux d'effort de la branche."}
    if not taux_pct > 0:
        return {"error": "expl_taux", "message": "Établissement : renseignez le taux de capitalisation tiré de vos références."}
    tau, detail_cap, detail_comp = taux_pct / 100, [], []
    detail_cap.append(
        f"Chiffre d'affaires des comptes : {_fr(ca)} € HT{f' (théorique : {_fr(ca_theo)} €)' if ca_theo > 0 else ''}" if ca_saisi > 0 else
        f"Chiffre d'affaires théorique : {_f2(u)} unités × {fmt(px)} € × {'12 mois' if par_mois else '365 jours'} × {_f2(occ * 100)} % "
        f"= {_fr(ca)} € HT")
    LN = ca * eff
    detail_cap.append(f"Loyer normatif selon les usages de la branche ({LIB[fmt_]}) : {_fr(ca)} € × {_f2(eff * 100)} % = {_fr(LN)} €/an HT")
    chg = val("expExCharges")
    net = LN - chg
    if chg > 0:
        detail_cap.append(f"Charges non récupérables du bailleur : −{_fr(chg)} € → revenu net {_fr(net)} €/an")
    detail_cap.append(f"Taux de capitalisation : {_f2(taux_pct)} % (saisi par l'expert, valeur hors droits)")
    V = net / tau
    detail_cap.append(f"Valeur des murs en revenu normatif : {_fr(net)} / {_f2(taux_pct)} % = {_fr(V)} €")
    occupe = sel("expExOccupation") == "occupe"
    cas = "murs loués, loyer au niveau des usages de la branche" if occupe else "murs libres"
    if occupe:
        L = val("expExLoyer")
        if not L > 0:
            return {"error": "expl_loyer", "message": "Établissement : renseignez le loyer annuel en place."}
        n = max(0, val("expExAnnees"))
        tA = (val("expExActu") or taux_pct) / 100
        A = _annuite(n, 0, tA)
        ecart = L - LN
        corr = ecart * A
        V += corr
        if abs(ecart / LN) > 0.05:
            cas = "murs loués, loyer au-dessus du loyer normatif" if ecart > 0 else "murs loués, loyer au-dessous du loyer normatif"
        detail_cap.append(f"Loyer en place : {_fr(L)} €/an, soit {_p1(ecart / LN)} % ; écart retenu jusqu'à l'échéance ({_f2(n)} an(s), "
                          f"actualisé à {_f2(tA * 100)} %) : {'+' if corr >= 0 else '−'}{_fr(abs(corr))} €")
        if ecart > 0 and fmt_ in ("residence_services", "residence_etudiante"):
            detail_cap.append("Vigilance : un loyer d'origine supérieur au loyer supportable est fréquent dans les résidences vendues "
                              "par lots ; il baisse le plus souvent au renouvellement.")
    trav = val("expExTravaux")
    if trav > 0:
        V -= trav
        detail_cap.append(f"Travaux de mise aux normes : −{_fr(trav)} €")
    detail_cap.insert(0, f"Cas retenu : {cas}")
    detail_cap.append(f"Valeur par le revenu : {_fr(V)} € ({_fr(V / u)} € par unité)")
    rbe = val("expExRbe")
    if rbe > 0:
        detail_comp.append(f"Recoupement : le loyer normatif représente {to_fixed(LN / rbe * 100, 0)} % du résultat brut d'exploitation "
                           f"({_fr(rbe)} €) — un loyer qui en absorbe l'essentiel n'est pas durable")
    val_comp = None
    pu = val("expExPrixUnite")
    if pu > 0:
        val_comp = pu * u - (trav if trav > 0 else 0)
        e = (val_comp - V) / V
        detail_comp.append(f"Recoupement par la comparaison : {fmt(pu)} € par unité × {_f2(u)}{' − travaux' if trav > 0 else ''} = "
                           f"{_fr(val_comp)} € ({_p1(e)} % par rapport au revenu) — méthode de contrôle, sans poids")
    score, fiab = 30, ["+30 : base"]
    v_ = sel("expVisite")
    if v_ == "interieure":
        score += 15
        fiab.append("+15 : visite intérieure complète")
    elif v_ == "partielle":
        score += 5
        fiab.append("+5 : visite partielle")
    if ca_saisi > 0:
        score += 15
        fiab.append("+15 : chiffre d'affaires tiré des comptes")
    else:
        fiab.append("+0 : chiffre d'affaires théorique")
    if rbe > 0:
        part = LN / rbe
        score += 10 if part <= 0.7 else 0
        fiab.append("+10 : loyer supportable au regard du résultat brut d'exploitation" if part <= 0.7
                    else "+0 : loyer qui absorbe l'essentiel du résultat brut d'exploitation")
    if vrai(val_comp):
        e = abs((val_comp - V) / V)
        score += 15 if e <= 0.15 else 5
        fiab.append(f"+15 : prix par unité concordant (écart {js_str(arrondi(e * 100))} %)" if e <= 0.15
                    else f"+5 : écart de {js_str(arrondi(e * 100))} % avec le prix par unité, à expliquer")
    if occupe and not val("expExAnnees") > 0:
        score -= 10
        fiab.append("−10 : durée restante du bail inconnue")
    score = _borne(score)
    dcf, V = _appliquer_dcf(ctx, {"loyerActuel": val("expExLoyer") if occupe else LN, "loyerRenouvellement": LN,
                                  "annees": val("expExAnnees") if occupe else 0, "charges": chg, "reference": V}, V, detail_comp)
    if dcf and dcf.get("erreur"):
        return {"error": "dcf", "message": dcf["erreur"]}
    vr = _r(V)
    return _base(ctx,
        comparaison=_r(val_comp) if vrai(val_comp) else None, capitalisation=vr,
        valeurRetenue=vr, fourchetteBas=_r(V * 0.90), fourchetteHaut=_r(V * 1.10), atypique=False,
        methodes=[{"nom": _nom_revenu(None, dcf), "val": V, "poids": 1}], profilPonderation=LIB[fmt_] + " — " + cas,
        detailComp=detail_comp, detailCap=detail_cap,
        detailCRN=["Méthode non retenue pour les murs d'un établissement en exploitation."],
        impacts=[{"carac": "Situation locative", "valeur": cas, "coef": None, "impact_pct": None}],
        occupation="occupe" if occupe else "libre", deductions=trav or 0, poidsDetail="Capitalisation: 100%",
        surface=0, type="exploitation", tauxCap=tau, surfaceUtilePonderee=0,
        scoreFiabilite=score, niveauFiabilite=_niveau(score), fiabiliteDetails=fiab, visite=v_,
        exploitation={"format": fmt_, "libelle": LIB[fmt_], "cas": cas, "unites": u, "ca": _r(ca), "caComptes": ca_saisi > 0,
                      "effort": eff * 100, "loyerNormatif": _r(LN), "charges": chg, "taux": taux_pct, "occupe": occupe,
                      "loyer": val("expExLoyer") if occupe else None, "annees": val("expExAnnees") if occupe else None,
                      "rbe": rbe, "prixUnite": pu, "travaux": trav, "valeurParUnite": _r(V / u)})


# ── Hôtel ───────────────────────────────────────────────────────────────────
def calculer_hotel(ctx):
    val, sel = ctx.val, ctx.sel
    ch, px, occ = val("expHoChambres"), val("expHoPrix"), val("expHoOcc") / 100
    comm, eff, taux_pct = val("expHoComm") / 100, val("expHoEffort") / 100, val("expHoTaux")
    if not ch > 0 or not px > 0 or not occ > 0:
        return {"error": "hotel_exploitation", "message": "Hôtel : renseignez le nombre de chambres, le prix moyen réel par nuitée et le taux d'occupation."}
    if not eff > 0:
        return {"error": "hotel_effort", "message": "Hôtel : renseignez le taux d'effort sur l'hébergement."}
    if not taux_pct > 0:
        return {"error": "hotel_taux", "message": "Hôtel : renseignez le taux de capitalisation tiré de vos références."}
    tau, detail_cap, detail_comp = taux_pct / 100, [], []
    ca_brut = ch * 365 * occ * px
    ca = ca_brut * (1 - comm)
    detail_cap.append(f"Chiffre d'affaires hébergement théorique : {_f2(ch)} chambres × 365 nuits × {_f2(occ * 100)} % × {fmt(px)} € = "
                      f"{_fr(ca_brut)} € HT{f', moins {_f2(comm * 100)} % de commissions = {_fr(ca)} €' if comm > 0 else ''}")
    ann, eff_a = val("expHoAnnexes"), val("expHoEffortAnn") / 100
    loyer_h, loyer_a = ca * eff, ann * eff_a
    LH = loyer_h + loyer_a
    detail_cap.append(f"Loyer selon la méthode hôtelière : {_fr(ca)} € × {_f2(eff * 100)} %"
                      f"{f' + recettes annexes {_fr(ann)} € × {_f2(eff_a * 100)} %' if loyer_a > 0 else ''} = {_fr(LH)} €/an HT")
    chg = val("expHoCharges")
    net = LH - chg
    if chg > 0:
        detail_cap.append(f"Charges non récupérables du bailleur : −{_fr(chg)} € → revenu net {_fr(net)} €/an")
    detail_cap.append(f"Taux de capitalisation : {_f2(taux_pct)} % (saisi par l'expert, valeur hors droits)")
    V = net / tau
    detail_cap.append(f"Valeur des murs en revenu normatif : {_fr(net)} / {_f2(taux_pct)} % = {_fr(V)} €")
    occupe = sel("expHoOccupation") == "occupe"
    cas = "murs loués, loyer au niveau de la méthode hôtelière" if occupe else "murs libres"
    if occupe:
        L = val("expHoLoyer")
        if not L > 0:
            return {"error": "hotel_loyer", "message": "Hôtel : renseignez le loyer annuel en place."}
        n = max(0, val("expHoAnnees"))
        tA = (val("expHoActu") or taux_pct) / 100
        A = _annuite(n, 0, tA)
        ecart = L - LH
        corr = ecart * A
        V += corr
        if abs(ecart / LH) > 0.05:
            cas = "murs loués, loyer au-dessus de la méthode hôtelière" if ecart > 0 else "murs loués, loyer au-dessous de la méthode hôtelière"
        detail_cap.append(f"Loyer en place : {_fr(L)} €/an, soit {_p1(ecart / LH)} % ; écart retenu jusqu'à l'échéance ({_f2(n)} an(s), "
                          f"actualisé à {_f2(tA * 100)} %) : {'+' if corr >= 0 else '−'}{_fr(abs(corr))} €")
    trav = val("expHoTravaux")
    if trav > 0:
        V -= trav
        detail_cap.append(f"Travaux de remise à niveau : −{_fr(trav)} €")
    detail_cap.insert(0, f"Cas retenu : {cas}")
    detail_cap.append(f"Valeur par le revenu : {_fr(V)} € ({_fr(V / ch)} € par chambre)")
    rbe = val("expHoRbe")
    if rbe > 0:
        l2 = rbe / 2
        e = (l2 - LH) / LH
        detail_comp.append(f"Recoupement par le résultat brut d'exploitation : la moitié de {_fr(rbe)} € = {_fr(l2)} €/an de loyer "
                           f"supportable ({_p1(e)} % par rapport à la méthode hôtelière)")
    val_comp = None
    pc = val("expHoPrixChambre")
    if pc > 0:
        val_comp = pc * ch - (trav if trav > 0 else 0)
        e = (val_comp - V) / V
        detail_comp.append(f"Recoupement par la comparaison : {fmt(pc)} € par chambre × {_f2(ch)}{' − travaux' if trav > 0 else ''} = "
                           f"{_fr(val_comp)} € ({_p1(e)} % par rapport au revenu) — méthode de contrôle, sans poids")
    score, fiab = 30, ["+30 : base"]
    v_ = sel("expVisite")
    if v_ == "interieure":
        score += 15
        fiab.append("+15 : visite intérieure complète")
    elif v_ == "partielle":
        score += 5
        fiab.append("+5 : visite partielle")
    if rbe > 0:
        e = abs((rbe / 2 - LH) / LH)
        score += 15 if e <= 0.15 else 5
        fiab.append(f"+15 : loyer cohérent avec le résultat brut d'exploitation (écart {js_str(arrondi(e * 100))} %)" if e <= 0.15
                    else f"+5 : écart de {js_str(arrondi(e * 100))} % avec le résultat brut d'exploitation, à expliquer")
    else:
        fiab.append("+0 : résultat brut d'exploitation non fourni")
    if vrai(val_comp):
        e = abs((val_comp - V) / V)
        score += 20 if e <= 0.15 else 5
        fiab.append(f"+20 : prix par chambre concordant (écart {js_str(arrondi(e * 100))} %)" if e <= 0.15
                    else f"+5 : écart de {js_str(arrondi(e * 100))} % avec le prix par chambre, à expliquer")
    else:
        fiab.append("+0 : aucun prix par chambre en recoupement")
    if occupe and not val("expHoAnnees") > 0:
        score -= 10
        fiab.append("−10 : durée restante du bail inconnue")
    score = _borne(score)
    dcf, V = _appliquer_dcf(ctx, {"loyerActuel": val("expHoLoyer") if occupe else LH, "loyerRenouvellement": LH,
                                  "annees": val("expHoAnnees") if occupe else 0, "charges": chg, "reference": V}, V, detail_comp)
    if dcf and dcf.get("erreur"):
        return {"error": "dcf", "message": dcf["erreur"]}
    vr = _r(V)
    return _base(ctx,
        comparaison=_r(val_comp) if vrai(val_comp) else None, capitalisation=vr,
        valeurRetenue=vr, fourchetteBas=_r(V * 0.90), fourchetteHaut=_r(V * 1.10), atypique=False,
        methodes=[{"nom": _nom_revenu(None, dcf), "val": V, "poids": 1}], profilPonderation="hôtel — " + cas,
        detailComp=detail_comp, detailCap=detail_cap, detailCRN=["Méthode non retenue pour les murs d'un hôtel en exploitation."],
        impacts=[{"carac": "Situation locative", "valeur": cas, "coef": None, "impact_pct": None}],
        occupation="occupe" if occupe else "libre", deductions=trav or 0, poidsDetail="Capitalisation: 100%",
        surface=0, type="hotel", tauxCap=tau, surfaceUtilePonderee=0,
        scoreFiabilite=score, niveauFiabilite=_niveau(score), fiabiliteDetails=fiab, visite=v_,
        hotel={"cas": cas, "chambres": ch, "prix": px, "occupation": occ * 100, "commissions": comm * 100, "ca": _r(ca),
               "effort": eff * 100, "annexes": ann, "effortAnnexes": eff_a * 100, "loyerNormatif": _r(LH), "charges": chg,
               "taux": taux_pct, "occupe": occupe, "loyer": val("expHoLoyer") if occupe else None,
               "annees": val("expHoAnnees") if occupe else None, "rbe": rbe, "prixChambre": pc, "travaux": trav,
               "valeurParChambre": _r(V / ch)})


# ── Bureaux ─────────────────────────────────────────────────────────────────
def calculer_bureaux(ctx):
    val, sel = ctx.val, ctx.sel
    S, nP = val("expBuSurface"), val("expBuParkings")
    lm2, lP, taux_pct = val("expBuLoyerM2"), val("expBuLoyerPark"), val("expBuTaux")
    if not S > 0:
        return {"error": "bureaux_surface", "message": "Bureaux : renseignez la surface utile."}
    if not lm2 > 0:
        return {"error": "bureaux_loyer_marche", "message": "Bureaux : renseignez le loyer de marché tiré de vos références."}
    if not taux_pct > 0:
        return {"error": "bureaux_taux", "message": "Bureaux : renseignez le taux de capitalisation tiré de vos références."}
    if nP > 0 and not lP > 0:
        return {"error": "bureaux_parking", "message": "Bureaux : renseignez le loyer de marché d'une place de stationnement."}
    tau, detail_cap, detail_comp = taux_pct / 100, [], []
    LM = lm2 * S + nP * lP
    detail_cap.append(f"Loyer de marché : {fmt(lm2)} €/m²/an × {_f2(S)} m²{f' + {_f2(nP)} place(s) × {fmt(lP)} €/an' if nP > 0 else ''} "
                      f"= {_fr(LM)} €/an HT HC")
    aem = sel("expBuTauxBase") == "aem"
    dr = (val("expBuDroits") if val("expBuDroits") > 0 else 6.9) / 100 if aem else 0
    detail_cap.append(f"Taux de capitalisation : {_f2(taux_pct)} % (saisi par l'expert, "
                      f"{'taux acte en main, rapporté à la valeur droits inclus' if aem else 'valeur hors droits'})")
    occupe = sel("expBuOccupation") == "occupe"
    V = LM / tau / (1 + dr)
    detail_cap.append(
        f"Valeur en revenu de marché : {_fr(LM)} / {_f2(taux_pct)} % = {_fr(LM / tau)} € acte en main, soit {_fr(V)} € hors droits "
        f"(droits et frais de {_f2(dr * 100)} % déduits)" if aem else
        f"Valeur en revenu de marché : {_fr(LM)} / {_f2(taux_pct)} % = {_fr(V)} €")
    if not occupe:
        vac, fr = val("expBuVacance"), val("expBuFranchise")
        perte = LM * (vac + fr) / 12
        V -= perte
        cas = "locaux libres"
        if perte > 0:
            detail_cap.append(f"Vacance de {_f2(vac)} mois et franchise de {_f2(fr)} mois à consentir : −{_fr(perte)} €")
    else:
        L = val("expBuLoyer")
        if not L > 0:
            return {"error": "bureaux_loyer", "message": "Bureaux : renseignez le loyer annuel en place."}
        n = max(0, val("expBuAnnees"))
        c = val("expBuIlat") / 100
        tA = (val("expBuActu") or taux_pct) / 100
        A = _annuite(n, c, tA)
        ecart = L - LM
        corr = ecart * A
        V += corr
        cas = ("locaux occupés, loyer au niveau du marché" if abs(ecart / LM) <= 0.05 else
               "locaux occupés, loyer au-dessus du marché" if ecart > 0 else "locaux occupés, loyer au-dessous du marché")
        detail_cap.append(f"Loyer en place : {_fr(L)} €/an, soit {_p1(ecart / LM)} % par rapport au marché")
        if abs(corr) >= 1:
            detail_cap.append(f"{'Surloyer' if ecart > 0 else 'Sous-loyer'} de {_fr(abs(ecart))} €/an sur {_f2(n)} an(s), indexé à "
                              f"{_f2(c * 100)} % et actualisé à {_f2(tA * 100)} % : {'+' if ecart > 0 else '−'}{_fr(abs(corr))} €")
        fr = val("expBuFranchiseRest")
        if fr > 0:
            pf = L * fr / 12
            V -= pf
            detail_cap.append(f"Franchise restant à courir ({_f2(fr)} mois) : −{_fr(pf)} €")
    trav = val("expBuTravaux")
    if trav > 0:
        V -= trav
        detail_cap.append(f"Travaux de remise en état : −{_fr(trav)} €")
    detail_cap.insert(0, f"Cas retenu : {cas}")
    detail_cap.append(f"Valeur par le revenu : {_fr(V)} €")
    val_comp = None
    pm = val("expBuPrixM2")
    if pm > 0:
        val_comp = pm * S - (trav if trav > 0 else 0)
        e = (val_comp - V) / V
        detail_comp.append(f"Recoupement par la comparaison : {fmt(pm)} €/m² × {_f2(S)} m²{' − travaux' if trav > 0 else ''} = "
                           f"{_fr(val_comp)} € ({_p1(e)} % par rapport au revenu) — méthode de contrôle, sans poids")
    score, fiab = 30, ["+30 : base"]
    v_ = sel("expVisite")
    if v_ == "interieure":
        score += 15
        fiab.append("+15 : visite intérieure complète")
    elif v_ == "partielle":
        score += 5
        fiab.append("+5 : visite partielle")
    if occupe:
        if val("expBuAnnees") > 0:
            score += 10
            fiab.append("+10 : durée restante du bail connue")
        else:
            score -= 10
            fiab.append("−10 : durée restante du bail inconnue")
    else:
        score += 10
        fiab.append("+10 : locaux libres, loyer de marché seul en jeu")
    if vrai(val_comp):
        e = abs((val_comp - V) / V)
        if e <= 0.15:
            score += 25
            fiab.append(f"+25 : recoupement concordant (écart {js_str(arrondi(e * 100))} %)")
        else:
            score += 5
            fiab.append(f"+5 : recoupement, écart de {js_str(arrondi(e * 100))} % à expliquer")
    else:
        fiab.append("+0 : aucun prix de vente en recoupement")
    score = _borne(score)
    dcf, V = _appliquer_dcf(ctx, {"loyerActuel": val("expBuLoyer") if occupe else LM, "loyerRenouvellement": LM,
                                  "annees": val("expBuAnnees") if occupe else 0,
                                  "vacanceInitialeMois": 0 if occupe else val("expBuVacance") + val("expBuFranchise"),
                                  "reference": V}, V, detail_comp)
    if dcf and dcf.get("erreur"):
        return {"error": "dcf", "message": dcf["erreur"]}
    bc = bail_construction(ctx, V, val("expBuLoyer") if occupe else LM, taux_pct, trav, detail_cap)
    if bc.get("erreur"):
        return {"error": "bail_construction", "message": bc["erreur"]}
    V = bc["V"]
    vr = _r(V)
    return _base(ctx,
        comparaison=_r(val_comp) if vrai(val_comp) else None, capitalisation=vr,
        valeurRetenue=vr, fourchetteBas=_r(V * 0.90), fourchetteHaut=_r(V * 1.10), atypique=False,
        methodes=[{"nom": _nom_revenu(bc, dcf), "val": V, "poids": 1}], profilPonderation="bureaux — " + cas,
        detailComp=detail_comp, detailCap=detail_cap, detailCRN=["Méthode non retenue pour des bureaux en état d'usage."],
        impacts=[{"carac": "Situation locative", "valeur": cas, "coef": None, "impact_pct": None}],
        occupation="occupe" if occupe else "libre", deductions=trav or 0, poidsDetail="Capitalisation: 100%",
        surface=S, type="bureaux", tauxCap=tau, surfaceUtilePonderee=S,
        scoreFiabilite=score, niveauFiabilite=_niveau(score), fiabiliteDetails=fiab, visite=v_,
        bureaux={"cas": cas, "surface": S, "parkings": nP, "loyerM2": lm2, "loyerPark": lP, "loyerMarche": _r(LM),
                 "taux": taux_pct, "occupe": occupe, "loyer": val("expBuLoyer") if occupe else None,
                 "annees": val("expBuAnnees") if occupe else None, "ilat": val("expBuIlat"),
                 "actu": val("expBuActu") or taux_pct, "vacance": val("expBuVacance"), "franchise": val("expBuFranchise"),
                 "franchiseRest": val("expBuFranchiseRest"), "prixM2": pm, "travaux": trav})


# ── Murs de commerce, entrepôts, locaux d'activité ──────────────────────────
def _grilles(val):
    g = lambda lab, s, c, mn, mx: [lab, val(s), val(c), mn, mx]
    return {
        "boutique": [
            g("Zone d'angle", "expCoAngleSurf", "expCoAngleCoef", 1.1, 1.3),
            g("Zone 1", "expCoZ1Surf", "expCoZ1Coef", 1.0, 1.0),
            g("Zone 2", "expCoZ2Surf", "expCoZ2Coef", 0.8, 1.0),
            g("Zone 3", "expCoZ3Surf", "expCoZ3Coef", 0.4, 0.6),
            g("Zone 4", "expCoZ4Surf", "expCoZ4Coef", 0.25, 0.35),
            g("Réserves et locaux annexes du RDC", "expCoAnnRdcSurf", "expCoAnnRdcCoef", 0.1, 0.4),
            g("Sous-sol, vente reliée", "expCoSsVenteSurf", "expCoSsVenteCoef", 0.3, 0.4),
            g("Sous-sol, annexes", "expCoSsAnnSurf", "expCoSsAnnCoef", 0.1, 0.25),
            g("1er étage, vente", "expCoEt1VenteSurf", "expCoEt1VenteCoef", 0.3, 0.5),
            g("1er étage, annexes", "expCoEt1AnnSurf", "expCoEt1AnnCoef", 0.15, 0.25),
            g("2e étage et au-delà", "expCoEt2Surf", "expCoEt2Coef", 0.1, 0.3)],
        "moyenne": [
            g("RDC, vente", "expCoMsRdcSurf", "expCoMsRdcCoef", 1.0, 1.0),
            g("RDC, annexes", "expCoMsRdcAnnSurf", "expCoMsRdcAnnCoef", 0.2, 0.3),
            g("Locaux techniques", "expCoMsTechSurf", "expCoMsTechCoef", 0.0, 0.1),
            g("Sous-sol, vente", "expCoMsSsSurf", "expCoMsSsCoef", 0.4, 0.4),
            g("1er étage, vente", "expCoMsEt1Surf", "expCoMsEt1Coef", 0.4, 0.5),
            g("Mezzanine", "expCoMsMezzSurf", "expCoMsMezzCoef", 0.3, 0.4),
            g("2e étage, vente", "expCoMsEt2Surf", "expCoMsEt2Coef", 0.3, 0.3),
            g("3e étage et au-delà, vente", "expCoMsEt3Surf", "expCoMsEt3Coef", 0.2, 0.2),
            g("Annexes des étages et du sous-sol", "expCoMsAnnSurf", "expCoMsAnnCoef", 0.1, 0.2)],
        "grand": [
            g("Surfaces de vente", "expCoGmVenteSurf", "expCoGmVenteCoef", 1.0, 1.0),
            g("Annexes", "expCoGmAnnSurf", "expCoGmAnnCoef", 0.1, 0.1)],
        "centre": [
            g("RDC (GLA)", "expCoCcRdcSurf", "expCoCcRdcCoef", 1.0, 1.0),
            g("1er étage accessible par le mail", "expCoCcEt1MailSurf", "expCoCcEt1MailCoef", 1.0, 1.0),
            g("1er étage accessible par la boutique", "expCoCcEt1BoutSurf", "expCoCcEt1BoutCoef", 0.5, 0.5),
            g("Mezzanine structurelle", "expCoCcMezzSurf", "expCoCcMezzCoef", 0.4, 0.4)],
        "retail": [
            g("RDC (GLA)", "expCoRpRdcSurf", "expCoRpRdcCoef", 1.0, 1.0),
            g("1er étage, vente (GLA)", "expCoRpEt1Surf", "expCoRpEt1Coef", 0.5, 0.5),
            g("Mezzanine structurelle, vente", "expCoRpMezzVSurf", "expCoRpMezzVCoef", 0.4, 0.4),
            g("Mezzanine structurelle, réserves", "expCoRpMezzRSurf", "expCoRpMezzRCoef", 0.1, 0.15),
            g("Annexes reliées", "expCoRpAnnSurf", "expCoRpAnnCoef", 0.2, 0.3),
            g("Aire de vente extérieure couverte", "expCoRpExtCouvSurf", "expCoRpExtCouvCoef", 0.3, 0.3),
            g("Aire de vente découverte", "expCoRpExtDecSurf", "expCoRpExtDecCoef", 0.2, 0.2),
            g("Réserves découvertes", "expCoRpResDecSurf", "expCoRpResDecCoef", 0.1, 0.1)],
        "entrepot": [
            g("Stockage", "expCoEnStockSurf", "expCoEnStockCoef", 1.0, 1.0),
            g("Bureaux d'accompagnement", "expCoEnBurSurf", "expCoEnBurCoef", 1.5, 2.0),
            g("Locaux sociaux", "expCoEnSocSurf", "expCoEnSocCoef", 1.0, 1.5),
            g("Mezzanine", "expCoEnMezzSurf", "expCoEnMezzCoef", 0.2, 0.5),
            g("Locaux techniques", "expCoEnTechSurf", "expCoEnTechCoef", 0.0, 0.1)],
        "activite": [
            g("Production, atelier", "expCoAcProdSurf", "expCoAcProdCoef", 1.0, 1.0),
            g("Bureaux et locaux sociaux", "expCoAcBurSurf", "expCoAcBurCoef", 1.2, 2.0),
            g("Étage ou sous-sol", "expCoAcEtSurf", "expCoAcEtCoef", 0.2, 0.7),
            g("Réserves aveugles", "expCoAcResSurf", "expCoAcResCoef", 0.2, 0.5),
            g("Locaux techniques", "expCoAcTechSurf", "expCoAcTechCoef", 0.0, 0.1)],
    }


def calculer_murs_commerce(ctx):
    val, sel = ctx.val, ctx.sel
    G = _grilles(val)
    format_ = sel("expCoFormat") if sel("expCoFormat") in G else "boutique"
    detail_cap, detail_comp, impacts = [], [], []
    surf_pond = surf_brute = 0
    zones = []
    for lab, sf, cf, mn, mx in G[format_]:
        if not sf > 0:
            continue
        k = cf if cf > 0 else mn
        surf_pond += sf * k
        surf_brute += sf
        hors = k < mn - 1e-9 or k > mx + 1e-9
        zones.append({"lab": lab, "surf": sf, "coef": k, "pond": arrondi(sf * k * 100) / 100, "min": mn, "max": mx, "hors": hors})
        detail_cap.append(f"{lab} : {_f2(sf)} m² × {_f2(k)} = {_f2(sf * k)} m² pondérés"
                          f"{f' — hors de la fourchette usuelle {_f2(mn)}–{_f2(mx)}, à justifier' if hors else ''}")
    if not surf_pond > 0:
        return {"error": "commerce_surfaces", "message": "Murs de commerce : renseignez les surfaces par zone."}
    prix_z1, taux_pct = val("expCoPrixZ1"), val("expCoTaux")
    if not prix_z1 > 0:
        return {"error": "commerce_vl", "message": "Murs de commerce : renseignez la valeur locative de 1re zone tirée de vos références."}
    if not taux_pct > 0:
        return {"error": "commerce_taux", "message": "Murs de commerce : renseignez le taux de capitalisation tiré de vos références."}
    tau = taux_pct / 100
    VL = prix_z1 * surf_pond
    detail_cap.append(f"Surface pondérée : {_f2(surf_pond)} m² (surface utile {_f2(surf_brute)} m²)")
    detail_cap.append(f"Valeur locative de renouvellement : {fmt(prix_z1)} €/m² pondéré/an × {_f2(surf_pond)} m² = {_fr(VL)} €/an HT HC")
    detail_cap.append(f"Taux de capitalisation : {_f2(taux_pct)} % (saisi par l'expert, valeur hors droits)")
    occupe = sel("expCoOccupation") == "occupe"
    if not occupe:
        if sel("expCoSecteur") == "secondaire":
            mois = val("expCoVacance")
            perte = VL * mois / 12
            V = VL / tau - perte
            cas = "local libre, secteur secondaire"
            detail_cap.append(f"Valeur = {_fr(VL)} / {_f2(taux_pct)} % − perte de loyer pendant {_f2(mois)} mois de vacance "
                              f"({_fr(perte)} €) = {_fr(V)} €")
        else:
            de = val("expCoDroitEntree")
            V = VL / tau + de
            cas = "local libre, secteur actif"
            detail_cap.append(f"Valeur = {_fr(VL)} / {_f2(taux_pct)} %{f' + droit d{chr(39)}entrée obtenable {_fr(de)} €' if de > 0 else ''} "
                              f"= {_fr(V)} €")
    else:
        L = val("expCoLoyer")
        if not L > 0:
            return {"error": "commerce_loyer", "message": "Murs de commerce : renseignez le loyer annuel en place."}
        n = max(0, val("expCoAnnees"))
        c = val("expCoIlc") / 100
        t_actu = (val("expCoActu") or taux_pct) / 100
        A = _annuite(n, c, t_actu)
        ecart = (L - VL) / VL
        detail_cap.append(f"Loyer en place : {_fr(L)} €/an, soit {_p1(ecart)} % par rapport à la valeur locative")
        if abs(ecart) <= 0.05:
            V = L / tau
            cas = "local occupé, loyer proche de la valeur locative"
            detail_cap.append(f"Valeur = loyer en place / {_f2(taux_pct)} % = {_fr(V)} €")
        elif L > VL:
            sur = (L - VL) * A
            V = VL / tau + sur
            cas = "local occupé, loyer supérieur à la valeur locative"
            detail_cap.append(f"Le loyer reviendra à la valeur locative au renouvellement : valeur = {_fr(VL)} / {_f2(taux_pct)} % + "
                              f"surloyer de {_fr(L - VL)} €/an perçu {_f2(n)} an(s), indexé à {_f2(c * 100)} % et actualisé à "
                              f"{_f2(t_actu * 100)} % ({_fr(sur)} €) = {_fr(V)} €")
        elif sel("expCoDeplafonnement") == "oui":
            sous = (VL - L) * A
            V = VL / tau - sous
            cas = "local occupé, loyer inférieur, déplafonnement probable"
            detail_cap.append(f"Déplafonnement probable au renouvellement : valeur = {_fr(VL)} / {_f2(taux_pct)} % − sous-loyer de "
                              f"{_fr(VL - L)} €/an sur {_f2(n)} an(s), indexé à {_f2(c * 100)} % et actualisé à "
                              f"{_f2(t_actu * 100)} % ({_fr(sous)} €) = {_fr(V)} €")
            lis = sel("expCoLissage")
            if lis == "oui":
                manque, ans = 0.0, 0
                for k in range(1, 41):
                    vlk = VL * math.pow(1 + c, n + k)
                    lk = L * math.pow(1 + c, n) * math.pow(1.10, k)
                    if lk >= vlk:
                        break
                    manque += (vlk - lk) / math.pow(1 + t_actu, n + k)
                    ans = k
                V -= manque
                detail_cap.append(f"Étalement de la hausse (C. com. L.145-34, 10 % par an) : le loyer rejoint la valeur locative "
                                  f"{ans + 1} an(s) après le renouvellement ; manque à gagner actualisé −{_fr(manque)} € → {_fr(V)} €")
            elif lis == "non":
                detail_cap.append("Étalement de la hausse écarté par le bail : le loyer rejoint la valeur locative dès le renouvellement.")
            else:
                detail_cap.append("Étalement de la hausse non précisé : sauf clause contraire du bail, la loi limite la hausse à 10 % "
                                  "par an (C. com. L.145-34), ce qui réduit la valeur — à préciser.")
        else:
            V = L / tau
            cas = "local occupé, loyer inférieur, plafonné"
            detail_cap.append(f"Loyer plafonné, sans déplafonnement probable : il ne rejoindra pas la valeur locative. Valeur = loyer en "
                              f"place / {_f2(taux_pct)} % = {_fr(V)} €")
    trav = val("expCoTravaux")
    if trav > 0:
        V -= trav
        detail_cap.append(f"Travaux de remise en état : −{_fr(trav)} € → {_fr(V)} €")
    detail_cap.insert(0, f"Cas retenu : {cas}")
    val_comp = None
    pm = val("expCoPrixMurs")
    if pm > 0:
        val_comp = pm * surf_pond - (trav if trav > 0 else 0)
        e = (val_comp - V) / V
        detail_comp.append(f"Recoupement par la comparaison : {fmt(pm)} €/m² pondéré × {_f2(surf_pond)} m²{' − travaux' if trav > 0 else ''} "
                           f"= {_fr(val_comp)} € ({_p1(e)} % par rapport au revenu) — méthode de contrôle, sans poids")
    ca_ = val("expCoCA")
    if ca_ > 0 and format_ in ("moyenne", "grand"):
        lo = val("expCoLoyer") if occupe else VL
        te = lo / ca_ * 100
        rep = (" — au-dessus des repères : loyer difficilement supportable par l'exploitation" if te > 5 else
               " — sous les repères" if te < 2 else "")
        detail_comp.append(f"Recoupement par le taux d'effort : {'loyer en place' if occupe else 'valeur locative'} {_fr(lo)} €/an / "
                           f"chiffre d'affaires {_fr(ca_)} € TTC = {_f2(te)} % (repères : 2 à 3 % pour un supermarché, jusqu'à 5 % en "
                           f"locaux neufs){rep} — contrôle, sans poids")
    loyer_ = val("expCoLoyer")
    dcf, V = _appliquer_dcf(ctx, {
        "loyerActuel": loyer_ if occupe else VL,
        "loyerRenouvellement": (VL if (loyer_ > VL or sel("expCoDeplafonnement") == "oui") else loyer_) if occupe else VL,
        "annees": val("expCoAnnees") if occupe else 0,
        "vacanceInitialeMois": val("expCoVacance") if (not occupe and sel("expCoSecteur") == "secondaire") else 0,
        "reference": V}, V, detail_comp)
    if dcf and dcf.get("erreur"):
        return {"error": "dcf", "message": dcf["erreur"]}
    bc = bail_construction(ctx, V, loyer_ if occupe else VL, taux_pct, trav, detail_cap)
    if bc.get("erreur"):
        return {"error": "bail_construction", "message": bc["erreur"]}
    V = bc["V"]
    vr = _r(V)
    impacts.append({"carac": "Situation locative", "valeur": cas, "coef": None, "impact_pct": None})
    eviction = _eviction(ctx, occupe, VL) if sel("expCoEvMode") and occupe else None
    score, fiab = 30, ["+30 : base"]
    visite = sel("expVisite")
    if visite == "interieure":
        score += 15
        fiab.append("+15 : visite intérieure complète")
    elif visite == "partielle":
        score += 5
        fiab.append("+5 : visite partielle")
    else:
        fiab.append("+0 : pas de visite intérieure")
    if occupe:
        if val("expCoAnnees") > 0 or sel("expCoEcheance"):
            score += 10
            fiab.append("+10 : échéance du bail connue")
        else:
            score -= 10
            fiab.append("−10 : échéance du bail inconnue")
        if sel("expCoDestination"):
            score += 5
            fiab.append("+5 : destination du bail renseignée")
    else:
        score += 10
        fiab.append("+10 : local libre, valeur locative seule en jeu")
    if vrai(val_comp):
        e = abs((val_comp - V) / V)
        if e <= 0.15:
            score += 25
            fiab.append(f"+25 : recoupement par la comparaison concordant (écart {js_str(arrondi(e * 100))} %)")
        else:
            score += 5
            fiab.append(f"+5 : recoupement par la comparaison, mais écart de {js_str(arrondi(e * 100))} % à expliquer")
    else:
        fiab.append("+0 : aucun prix de murs en recoupement")
    hors = len([z for z in zones if z["hors"]])
    if not hors:
        score += 10
        fiab.append("+10 : coefficients de pondération dans les fourchettes usuelles")
    else:
        fiab.append(f"+0 : {hors} coefficient(s) hors fourchette, à justifier")
    score = _borne(score)
    return _base(ctx,
        comparaison=_r(val_comp) if vrai(val_comp) else None, capitalisation=vr,
        valeurRetenue=vr, fourchetteBas=_r(V * 0.90), fourchetteHaut=_r(V * 1.10), atypique=False,
        methodes=[{"nom": _nom_revenu(bc, dcf), "val": V, "poids": 1}], profilPonderation="murs de commerce — " + cas,
        detailComp=detail_comp, detailCap=detail_cap, detailCRN=["Méthode non retenue pour des murs de commerce."], impacts=impacts,
        occupation="occupe" if occupe else "libre", deductions=trav or 0, poidsDetail="Capitalisation: 100%",
        surface=surf_brute, type="commerce", tauxCap=tau, surfaceUtilePonderee=arrondi(surf_pond * 100) / 100,
        scoreFiabilite=score, niveauFiabilite=_niveau(score), fiabiliteDetails=fiab, visite=visite,
        commerce={"format": format_, "cas": cas, "surfPond": arrondi(surf_pond * 100) / 100, "surfUtile": surf_brute,
                  "valeurLocative": _r(VL), "prixZ1": prix_z1, "taux": taux_pct, "occupe": occupe, "zones": zones,
                  "loyer": loyer_ if occupe else None, "annees": val("expCoAnnees") if occupe else None,
                  "deplafonnement": sel("expCoDeplafonnement") == "oui", "ilc": val("expCoIlc"),
                  "actu": val("expCoActu") or taux_pct, "secteur": sel("expCoSecteur") or "actif",
                  "droitEntree": val("expCoDroitEntree"), "vacance": val("expCoVacance"), "prixMurs": val("expCoPrixMurs"),
                  "travaux": val("expCoTravaux"), "eviction": eviction})


def _eviction(ctx, occupe, VL):
    """Droit au bail et indemnité d'éviction : chiffrés à part, sans effet sur la valeur des murs."""
    val, sel = ctx.val, ctx.sel
    mode = sel("expCoEvMode")
    lib = {"droit_bail": "Valeur du droit au bail", "perte": "Indemnité d'éviction (perte du fonds)",
           "transfert": "Indemnité d'éviction (transfert du fonds)"}.get(mode) or "Droit au bail"
    coef = val("expCoEvCoef")
    if not coef > 0:
        return {"mode": mode, "libelle": lib, "erreur": f"{lib} : renseignez le coefficient de situation tiré de vos références."}
    L, n, c = val("expCoLoyer"), max(0, val("expCoAnnees")), val("expCoIlc") / 100
    vl_saisie = val("expCoEvVlMarche") > 0
    vlm = val("expCoEvVlMarche") if vl_saisie else VL
    deplaf = sel("expCoDeplafonnement") == "oui"
    l_ind = L * math.pow(1 + c, n)
    lren = VL if deplaf else min(l_ind, VL)
    diff = max(0, vlm - lren)
    dab = diff * coef
    lignes = [
        f"Valeur locative de marché : {_fr(vlm)} €/an{' (saisie par l' + chr(39) + 'expert)' if vl_saisie else ' (valeur locative calculée)'}",
        f"Loyer du bail renouvelé : {_fr(lren)} €/an — "
        + ("déplafonné, à la valeur locative" if deplaf else
           f"plafonné : le plus faible du loyer indexé à l'échéance ({_fr(l_ind)} €) et de la valeur locative"),
        f"Droit au bail = différentiel de {_fr(diff)} €/an × coefficient de situation {_f2(coef)} = {_fr(dab)} €" if diff > 0 else
        "Aucun avantage locatif : le loyer du bail renouvelé atteint la valeur locative de marché, le droit au bail est nul par le différentiel",
    ]
    ref = val("expCoEvDabRef")
    if ref > 0:
        pct = f" ({'+' if ref >= dab else ''}{to_fixed((ref - dab) / dab * 100, 1).replace('.', ',')} %)" if dab > 0 else ""
        lignes.append(f"Recoupement : droit au bail constaté {_fr(ref)} €{pct} — sans poids")
    ev = {"mode": mode, "libelle": lib, "vlMarche": _r(vlm), "loyerRenouvele": _r(lren), "differentiel": _r(diff), "coef": coef,
          "droitBail": _r(dab), "dabRef": _r(ref) if ref > 0 else None, "lignes": lignes}
    if mode == "droit_bail":
        ev["total"] = _r(dab)
        return ev
    principal = None
    if mode == "perte":
        fonds = val("expCoEvFonds")
        if not fonds > 0:
            ev["erreur"] = f"{lib} : renseignez la valeur du fonds de commerce établie selon les usages de la profession."
        else:
            principal = max(fonds, dab)
            ev["fonds"] = _r(fonds)
            plancher = (f", portée à la valeur du droit au bail ({_fr(dab)} €), qui en est le minimum" if dab > fonds else "")
            lignes.append(f"Indemnité principale : valeur du fonds {_fr(fonds)} €{plancher} = {_fr(principal)} €")
    else:
        principal = dab
        lignes.append(f"Indemnité principale (transfert sans perte significative de clientèle) : valeur du droit au bail = {_fr(dab)} €")
    if principal is not None:
        pct = val("expCoEvRemploi")
        remploi = principal * (pct if pct > 0 else 0) / 100
        acc = [["Frais de remploi", remploi, f" ({_f2(pct)} %)" if pct > 0 else ""],
               ["Trouble commercial", val("expCoEvTrouble"), ""],
               ["Déménagement et réinstallation", val("expCoEvDemenag"), ""],
               ["Autres indemnités accessoires", val("expCoEvAutres"), ""]]
        total = principal
        for lab, v, suf in acc:
            if v > 0:
                total += v
                lignes.append(f"{lab}{suf} : {_fr(v)} €")
        lignes.append(f"{lib} : {_fr(total)} €")
        ev.update({"principal": _r(principal), "remploiPct": pct if pct > 0 else 0, "remploi": _r(remploi),
                   "trouble": val("expCoEvTrouble") or 0, "demenag": val("expCoEvDemenag") or 0,
                   "autres": val("expCoEvAutres") or 0, "total": _r(total)})
    return ev


def dispatcher(ctx):
    """JS : tête de `calculerExpertise`. Rend le résultat d'un moteur dédié, ou None pour un logement."""
    t = ctx.sel("expBienType")
    m = {"commerce": calculer_murs_commerce, "bureaux": calculer_bureaux, "hotel": calculer_hotel,
         "exploitation": calculer_exploitation, "terrain": calculer_terrain, "immeuble": calculer_immeuble,
         "exception": calculer_exception, "rural": calculer_rural}.get(t)
    if m is None and t == "maison" and ctx.sel("expRecupFonciere") == "oui":
        m = calculer_recup_fonciere
    return nettoyer(m(ctx)) if m else None
