"""Murs de commerce, locaux d'activité et entrepôts. Port de `calculerMursCommerce` (application Expertisia).

Méthode par le revenu, sur la valeur locative de renouvellement (dite judiciaire, C. com. L.145-33) et non
sur un loyer de marché : un loyer supérieur y revient au renouvellement, un loyer inférieur n'y monte qu'en
cas de déplafonnement. Grille de décision des ouvrages d'expertise (six cas) ; surloyer et sous-loyer
actualisés sur la durée restante du bail. Surfaces pondérées par zone selon le format (Charte de
l'expertise, chap. 6 ; entrepôts et locaux d'activité, ouvrages d'expertise, ch. 27).

Le droit au bail et l'indemnité d'éviction (C. com. L.145-14) sont chiffrés à part, sans effet sur la valeur
des murs. Toutes les hypothèses (valeur locative de 1re zone, coefficients, taux) sont saisies par l'expert :
un champ manquant arrête le calcul et le dit. Le prix de murs comparables, s'il est donné, sert de
recoupement sans poids.
"""
import math

import dcf as DCF

from . import Manque, arrondi, bail_construction, exiger, f2, fmt, niveau, pct_ecart, val

# Grilles de pondération : (clé, libellé, coefficient minimal usuel, maximal usuel)
GRILLES = {
    "boutique": [
        ("angle", "Zone d'angle", 1.1, 1.3), ("z1", "Zone 1", 1.0, 1.0), ("z2", "Zone 2", 0.8, 1.0),
        ("z3", "Zone 3", 0.4, 0.6), ("z4", "Zone 4", 0.25, 0.35),
        ("annexes_rdc", "Réserves et locaux annexes du RDC", 0.1, 0.4), ("sous_sol_vente", "Sous-sol, vente reliée", 0.3, 0.4),
        ("sous_sol_annexes", "Sous-sol, annexes", 0.1, 0.25), ("etage1_vente", "1er étage, vente", 0.3, 0.5),
        ("etage1_annexes", "1er étage, annexes", 0.15, 0.25), ("etage2", "2e étage et au-delà", 0.1, 0.3)],
    "moyenne": [
        ("rdc_vente", "RDC, vente", 1.0, 1.0), ("rdc_annexes", "RDC, annexes", 0.2, 0.3),
        ("techniques", "Locaux techniques", 0.0, 0.1), ("sous_sol_vente", "Sous-sol, vente", 0.4, 0.4),
        ("etage1_vente", "1er étage, vente", 0.4, 0.5), ("mezzanine", "Mezzanine", 0.3, 0.4),
        ("etage2_vente", "2e étage, vente", 0.3, 0.3), ("etage3_vente", "3e étage et au-delà, vente", 0.2, 0.2),
        ("annexes_etages", "Annexes des étages et du sous-sol", 0.1, 0.2)],
    "grand": [("vente", "Surfaces de vente", 1.0, 1.0), ("annexes", "Annexes", 0.1, 0.1)],
    "centre": [
        ("rdc", "RDC (GLA)", 1.0, 1.0), ("etage1_mail", "1er étage accessible par le mail", 1.0, 1.0),
        ("etage1_boutique", "1er étage accessible par la boutique", 0.5, 0.5), ("mezzanine", "Mezzanine structurelle", 0.4, 0.4)],
    "retail": [
        ("rdc", "RDC (GLA)", 1.0, 1.0), ("etage1_vente", "1er étage, vente (GLA)", 0.5, 0.5),
        ("mezzanine_vente", "Mezzanine structurelle, vente", 0.4, 0.4), ("mezzanine_reserves", "Mezzanine structurelle, réserves", 0.1, 0.15),
        ("annexes", "Annexes reliées", 0.2, 0.3), ("ext_couverte", "Aire de vente extérieure couverte", 0.3, 0.3),
        ("ext_decouverte", "Aire de vente découverte", 0.2, 0.2), ("reserves_decouvertes", "Réserves découvertes", 0.1, 0.1)],
    "entrepot": [
        ("stockage", "Stockage", 1.0, 1.0), ("bureaux", "Bureaux d'accompagnement", 1.5, 2.0),
        ("sociaux", "Locaux sociaux", 1.0, 1.5), ("mezzanine", "Mezzanine", 0.2, 0.5), ("techniques", "Locaux techniques", 0.0, 0.1)],
    "activite": [
        ("production", "Production, atelier", 1.0, 1.0), ("bureaux", "Bureaux et locaux sociaux", 1.2, 2.0),
        ("etage", "Étage ou sous-sol", 0.2, 0.7), ("reserves", "Réserves aveugles", 0.2, 0.5), ("techniques", "Locaux techniques", 0.0, 0.1)],
}
FORMATS = {"boutique": "boutique", "moyenne": "moyenne surface", "grand": "grande surface", "centre": "centre commercial",
           "retail": "retail park", "entrepot": "entrepôt", "activite": "local d'activité"}
MODES_EVICTION = {"droit_bail": "Valeur du droit au bail", "perte": "Indemnité d'éviction (perte du fonds)",
                  "transfert": "Indemnité d'éviction (transfert du fonds)"}


def _annuite(n, c, t):
    """Somme des facteurs ((1 + c) / (1 + t))^i sur la durée restante, fraction d'année comprise."""
    A = sum(((1 + c) / (1 + t)) ** i for i in range(1, math.floor(n) + 1))
    frac = n - math.floor(n)
    if frac > 0:
        A += frac * ((1 + c) / (1 + t)) ** math.ceil(n)
    return A


def _eviction(e, occupe, L, n, c, VL, deplaf):
    """Droit au bail = (valeur locative de marché − loyer du bail renouvelé) × coefficient de situation ;
    indemnité d'éviction = indemnité principale + remploi + trouble + déménagement + autres."""
    mode = e.get("mode")
    if mode not in MODES_EVICTION:
        raise Manque("Droit au bail : mode « droit_bail », « perte » ou « transfert »")
    lib = MODES_EVICTION[mode]
    if not occupe:
        raise Manque(f"{lib} : le local est libre, il n'y a pas de bail à indemniser")
    exiger(e, {"coef": "le coefficient de situation tiré de vos références"}, lib)
    coef = val(e, "coef")
    vl_saisie = val(e, "vl_marche") > 0
    vlm = val(e, "vl_marche") if vl_saisie else VL
    l_ind = L * (1 + c) ** n
    lren = VL if deplaf else min(l_ind, VL)
    diff = max(0.0, vlm - lren)
    dab = diff * coef
    lignes = [
        f"Valeur locative de marché : {fmt(vlm)} €/an" + (" (saisie par l'expert)" if vl_saisie else " (valeur locative calculée)"),
        f"Loyer du bail renouvelé : {fmt(lren)} €/an, " + ("déplafonné, à la valeur locative" if deplaf else
            f"plafonné : le plus faible du loyer indexé à l'échéance ({fmt(l_ind)} €) et de la valeur locative"),
        f"Droit au bail = différentiel de {fmt(diff)} €/an × coefficient de situation {f2(coef)} = {fmt(dab)} €" if diff > 0 else
        "Aucun avantage locatif : le loyer du bail renouvelé atteint la valeur locative de marché, le droit au bail est nul par le différentiel"]
    ref = val(e, "reference")
    if ref > 0:
        lignes.append(f"Recoupement : droit au bail constaté {fmt(ref)} €" + (f" ({pct_ecart((ref - dab) / dab)})" if dab > 0 else "") + " ; sans poids")
    out = {"mode": mode, "libelle": lib, "vl_marche": arrondi(vlm), "loyer_renouvele": arrondi(lren), "differentiel": arrondi(diff),
           "coef": coef, "droit_bail": arrondi(dab), "lignes": lignes}
    if mode == "droit_bail":
        out["total"] = arrondi(dab)
        return out
    if mode == "perte":
        exiger(e, {"fonds": "la valeur du fonds de commerce établie selon les usages de la profession"}, lib)
        fonds = val(e, "fonds")
        principal = max(fonds, dab)
        lignes.append(f"Indemnité principale : valeur du fonds {fmt(fonds)} €"
                      + (f", portée à la valeur du droit au bail ({fmt(dab)} €), qui en est le minimum" if dab > fonds else "")
                      + f" = {fmt(principal)} €")
    else:
        principal = dab
        lignes.append(f"Indemnité principale (transfert sans perte significative de clientèle) : valeur du droit au bail = {fmt(dab)} €")
    pct = val(e, "remploi")
    total = principal
    for lab, v, suf in (("Frais de remploi", principal * max(pct, 0) / 100, f" ({f2(pct)} %)" if pct > 0 else ""),
                        ("Trouble commercial", val(e, "trouble"), ""), ("Déménagement et réinstallation", val(e, "demenagement"), ""),
                        ("Autres indemnités accessoires", val(e, "autres"), "")):
        if v > 0:
            total += v
            lignes.append(f"{lab}{suf} : {fmt(v)} €")
    lignes.append(f"{lib} : {fmt(total)} €")
    out.update(principal=arrondi(principal), total=arrondi(total))
    return out


def calculer(dos, bien, ctx):
    h = dos.get("commerce") or {}
    fmt_ = h.get("format")
    if fmt_ not in GRILLES:
        raise Manque("Murs de commerce : précisez le format (commerce.format : " + ", ".join(GRILLES) + ")")
    zones = h.get("zones") or {}
    inconnues = [k for k in zones if k not in {z[0] for z in GRILLES[fmt_]}]
    if inconnues:
        raise Manque(f"Murs de commerce : zone(s) {', '.join(inconnues)} inconnue(s) pour le format {fmt_} "
                     f"(zones : {', '.join(z[0] for z in GRILLES[fmt_])})")
    d_cap, d_comp = [], []
    surf_pond = surf_brute = 0.0
    retenues = []
    for cle, lab, mn, mx in GRILLES[fmt_]:
        z = zones.get(cle) or {}
        sf = val(z, "surface")
        if not sf > 0:
            continue
        if z.get("coef") in (None, ""):
            raise Manque(f"Murs de commerce : renseignez le coefficient de pondération de la zone « {lab} » "
                         f"(usuel : {f2(mn)} à {f2(mx)})")
        k = val(z, "coef")
        hors = k < mn - 1e-9 or k > mx + 1e-9
        if hors and not z.get("justification"):
            raise Manque(f"Murs de commerce : le coefficient {f2(k)} de la zone « {lab} » sort de la fourchette usuelle "
                         f"{f2(mn)}–{f2(mx)} ; justifiez-le (zones.{cle}.justification)")
        surf_pond += sf * k
        surf_brute += sf
        retenues.append({"zone": lab, "surface": sf, "coef": k, "ponderee": arrondi(sf * k * 100) / 100, "hors": hors})
        d_cap.append(f"{lab} : {f2(sf)} m² × {f2(k)} = {f2(sf * k)} m² pondérés"
                     + (f" ; hors de la fourchette usuelle {f2(mn)}–{f2(mx)} : {z['justification']}" if hors else ""))
    if not surf_pond > 0:
        raise Manque("Murs de commerce : renseignez les surfaces par zone (commerce.zones)")
    exiger(h, {"valeur_locative_m2": "la valeur locative de 1re zone (€/m² pondéré/an) tirée de vos références",
               "taux": "le taux de capitalisation tiré de vos références (%)",
               "occupation": "l'occupation (libre ou occupe)"}, "Murs de commerce")
    prix_z1, taux_pct = val(h, "valeur_locative_m2"), val(h, "taux")
    if not prix_z1 > 0 or not taux_pct > 0:
        raise Manque("Murs de commerce : la valeur locative et le taux doivent être positifs")
    tau = taux_pct / 100
    VL = prix_z1 * surf_pond
    d_cap += [f"Surface pondérée : {f2(surf_pond)} m² (surface utile {f2(surf_brute)} m²)",
              f"Valeur locative de renouvellement : {fmt(prix_z1)} €/m² pondéré/an × {f2(surf_pond)} m² = {fmt(VL)} €/an HT HC",
              f"Taux de capitalisation : {f2(taux_pct)} % (saisi par l'expert, valeur hors droits)"]
    occupe = h["occupation"] == "occupe"
    reserves = []
    L = n = c = 0.0
    deplaf = h.get("deplafonnement") is True
    if not occupe:
        exiger(h, {"secteur": "le secteur (actif ou secondaire)"}, "Murs de commerce, local libre")
        if h["secteur"] == "secondaire":
            exiger(h, {"vacance_mois": "la vacance attendue avant relocation (mois)"}, "Murs de commerce, secteur secondaire")
            mois = val(h, "vacance_mois")
            perte = VL * mois / 12
            V, cas = VL / tau - perte, "local libre, secteur secondaire"
            d_cap.append(f"Valeur = {fmt(VL)} / {f2(taux_pct)} % − perte de loyer pendant {f2(mois)} mois de vacance ({fmt(perte)} €) = {fmt(V)} €")
        else:
            de = val(h, "droit_entree")
            V, cas = VL / tau + de, "local libre, secteur actif"
            d_cap.append(f"Valeur = {fmt(VL)} / {f2(taux_pct)} %" + (f" + droit d'entrée obtenable {fmt(de)} €" if de > 0 else "") + f" = {fmt(V)} €")
    else:
        exiger(h, {"loyer": "le loyer annuel en place (€ HT HC)", "annees": "la durée restant à courir du bail (années)"},
               "Murs de commerce, local occupé")
        L, n = val(h, "loyer"), max(0.0, val(h, "annees"))
        if not L > 0:
            raise Manque("Murs de commerce : le loyer en place doit être positif")
        ecart = (L - VL) / VL
        d_cap.append(f"Loyer en place : {fmt(L)} €/an, soit {pct_ecart(ecart)} par rapport à la valeur locative")
        if abs(ecart) > 0.05:
            exiger(h, {"indexation": "l'indexation annuelle du loyer (ILC ou ILAT, %)"}, "Murs de commerce, local occupé")
            if L < VL and h.get("deplafonnement") not in (True, False):
                raise Manque("Murs de commerce : le loyer est sous la valeur locative ; dites si le déplafonnement est probable "
                             "au renouvellement (commerce.deplafonnement : true ou false)")
        c = val(h, "indexation") / 100
        t_actu = (val(h, "actualisation") or taux_pct) / 100
        A = _annuite(n, c, t_actu)
        if abs(ecart) <= 0.05:
            V, cas = L / tau, "local occupé, loyer proche de la valeur locative"
            d_cap.append(f"Valeur = loyer en place / {f2(taux_pct)} % = {fmt(V)} €")
        elif L > VL:
            sur = (L - VL) * A
            V, cas = VL / tau + sur, "local occupé, loyer supérieur à la valeur locative"
            d_cap.append(f"Le loyer reviendra à la valeur locative au renouvellement : valeur = {fmt(VL)} / {f2(taux_pct)} % + surloyer de "
                         f"{fmt(L - VL)} €/an perçu {f2(n)} an(s), indexé à {f2(c * 100)} % et actualisé à {f2(t_actu * 100)} % "
                         f"({fmt(sur)} €) = {fmt(V)} €")
        elif deplaf:
            sous = (VL - L) * A
            V, cas = VL / tau - sous, "local occupé, loyer inférieur, déplafonnement probable"
            d_cap.append(f"Déplafonnement probable au renouvellement : valeur = {fmt(VL)} / {f2(taux_pct)} % − sous-loyer de {fmt(VL - L)} €/an "
                         f"sur {f2(n)} an(s), indexé à {f2(c * 100)} % et actualisé à {f2(t_actu * 100)} % ({fmt(sous)} €) = {fmt(V)} €")
            # Étalement de la hausse (C. com. L.145-34) : 10 % par an au plus, sauf clause contraire du bail.
            lis = h.get("etalement")
            if lis is True:
                manque, ans = 0.0, 0
                for k in range(1, 41):
                    vlk, lk = VL * (1 + c) ** (n + k), L * (1 + c) ** n * 1.10 ** k
                    if lk >= vlk:
                        break
                    manque += (vlk - lk) / (1 + t_actu) ** (n + k)
                    ans = k
                V -= manque
                d_cap.append(f"Étalement de la hausse (C. com. L.145-34, 10 % par an) : le loyer rejoint la valeur locative {ans + 1} an(s) "
                             f"après le renouvellement ; manque à gagner actualisé −{fmt(manque)} € → {fmt(V)} €")
            elif lis is False:
                d_cap.append("Étalement de la hausse écarté par le bail : le loyer rejoint la valeur locative dès le renouvellement.")
            else:
                d_cap.append("Étalement de la hausse non précisé : sauf clause contraire du bail, la loi limite la hausse à 10 % par an "
                             "(C. com. L.145-34), ce qui réduit la valeur ; à préciser.")
                reserves.append("L'étalement de la hausse de loyer après déplafonnement (C. com. L.145-34) n'a pas été précisé : "
                                "la valeur ne le prend pas en compte.")
        else:
            V, cas = L / tau, "local occupé, loyer inférieur, plafonné"
            d_cap.append(f"Loyer plafonné, sans déplafonnement probable : il ne rejoindra pas la valeur locative. "
                         f"Valeur = loyer en place / {f2(taux_pct)} % = {fmt(V)} €")
    trav = val(h, "travaux")
    if trav > 0:
        V -= trav
        d_cap.append(f"Travaux de remise en état : −{fmt(trav)} € → {fmt(V)} €")
    d_cap.insert(0, f"Cas retenu : {cas}")
    v_comp = None
    pm = val(h, "prix_murs_m2")
    if pm > 0:
        v_comp = pm * surf_pond - (trav if trav > 0 else 0)
        d_comp.append(f"Recoupement par la comparaison : {fmt(pm)} €/m² pondéré × {f2(surf_pond)} m²" + (" − travaux" if trav > 0 else "")
                      + f" = {fmt(v_comp)} € ({pct_ecart((v_comp - V) / V)} par rapport au revenu) ; méthode de contrôle, sans poids")
    ca = val(h, "chiffre_affaires")
    if ca > 0 and fmt_ in ("moyenne", "grand"):
        lo = L if occupe else VL
        te = lo / ca * 100
        d_comp.append(f"Recoupement par le taux d'effort : {'loyer en place' if occupe else 'valeur locative'} {fmt(lo)} €/an / chiffre "
                      f"d'affaires {fmt(ca)} € TTC = {f2(te)} % (repères : 2 à 3 % pour un supermarché, jusqu'à 5 % en locaux neufs)"
                      + (" ; au-dessus des repères : loyer difficilement supportable par l'exploitation" if te > 5 else
                         " ; sous les repères" if te < 2 else "") + " ; contrôle, sans poids")
    # Actualisation des flux (module commun)
    flux = None
    if DCF.verifier(dos.get("dcf")):
        l_ren = (VL if (L > VL or deplaf) else L) if occupe else VL
        vac0 = val(h, "vacance_mois") if (not occupe and h.get("secteur") == "secondaire") else 0
        flux = DCF.flux(dos["dcf"], L if occupe else VL, l_ren, n if occupe else 0, vacance_initiale_mois=vac0, reference=V)
        d_comp.extend(flux["lignes"])
        if flux["principal"]:
            V = flux["valeur"]
    V, bac = bail_construction(V, L if occupe else VL, taux_pct, trav, d_cap, dos.get("droit"))
    # Droit au bail, indemnité d'éviction : à part, sans effet sur la valeur des murs
    ev = _eviction(h["droit_au_bail"], occupe, L, n, c, VL, deplaf) if h.get("droit_au_bail") else None
    # Fiabilité : ce qui rend la valeur vérifiable
    score, fdet = 30, []
    vis = (dos.get("mission") or {}).get("visite")
    if vis == "complete":
        score += 15; fdet.append("+15 : visite intérieure complète")
    elif vis == "partielle":
        score += 5; fdet.append("+5 : visite partielle")
    else:
        fdet.append("+0 : pas de visite intérieure")
    if occupe:
        if n > 0 or h.get("echeance"):
            score += 10; fdet.append("+10 : échéance du bail connue")
        else:
            score -= 10; fdet.append("−10 : échéance du bail inconnue")
        if h.get("destination"):
            score += 5; fdet.append("+5 : destination du bail renseignée")
    else:
        score += 10; fdet.append("+10 : local libre, valeur locative seule en jeu")
    if v_comp:
        e = abs((v_comp - V) / V)
        score += 25 if e <= 0.15 else 5
        fdet.append(f"+25 : recoupement par la comparaison concordant (écart {arrondi(e * 100)} %)" if e <= 0.15
                    else f"+5 : recoupement par la comparaison, mais écart de {arrondi(e * 100)} % à expliquer")
    else:
        fdet.append("+0 : aucun prix de murs en recoupement")
    nh = sum(1 for z in retenues if z["hors"])
    if not nh:
        score += 10; fdet.append("+10 : coefficients de pondération dans les fourchettes usuelles")
    else:
        fdet.append(f"+0 : {nh} coefficient(s) hors fourchette, justifié(s)")
    score = max(0, min(100, score))
    nom = ("Actualisation des revenus (bail à construction)" if bac else
           "Actualisation des flux" if flux and flux["principal"] else "Capitalisation de la valeur locative")
    methodes = [{"id": "capitalisation", "nom": nom, "valeur": arrondi(V), "poids": 1.0}]
    if flux and not flux["principal"]:
        methodes.append({"id": "dcf", "nom": "Actualisation des flux", "valeur": arrondi(flux["valeur"]), "poids": 0.0})
    if v_comp:
        methodes.append({"id": "comparaison", "nom": "Comparaison de murs", "valeur": arrondi(v_comp), "poids": 0.0})
    detail = [(f"Capitalisation de la valeur locative de renouvellement ({FORMATS[fmt_]})", d_cap), ("Recoupements", d_comp)]
    if ev:
        detail.append((f"{ev['libelle']}, chiffré à part et sans effet sur la valeur des murs", ev["lignes"]))
    situ = [["Occupation", "occupé" if occupe else "libre"], ["Valeur locative de renouvellement", f"{fmt(VL)} €/an HT HC"]]
    if occupe:
        situ += [["Loyer en place", f"{fmt(L)} €/an HT HC"], ["Durée restant à courir", f"{f2(n)} an(s)"]]
        if h.get("destination"):
            situ.append(["Destination du bail", str(h["destination"])])
        if h.get("echeance"):
            situ.append(["Échéance du bail", str(h["echeance"])])
    situ.append(["Cas retenu", cas])
    return {
        "valeur": arrondi(V), "bas": arrondi(V * 0.90), "haut": arrondi(V * 1.10), "methodes": methodes,
        "profil": f"murs de commerce, {cas}", "detail": detail, "flux": flux, "reserves": reserves,
        "fiabilite": score, "fiabilite_detail": fdet, "niveau": niveau(score),
        "designation": [["Format", FORMATS[fmt_]], ["Surface utile", f"{f2(surf_brute)} m²"], ["Surface pondérée", f"{f2(surf_pond)} m²"]],
        "situation_locative": situ,
        "chiffres": {"format": fmt_, "surface_utile": surf_brute, "surface_ponderee": arrondi(surf_pond * 100) / 100,
                     "valeur_locative": arrondi(VL), "taux": taux_pct, "cas": cas, "zones": retenues,
                     "valeur_comparaison": arrondi(v_comp) if v_comp else None, "droit_au_bail": ev},
    }
