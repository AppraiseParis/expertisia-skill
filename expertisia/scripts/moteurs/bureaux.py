"""Bureaux. Port de `calculerBureaux` (application Expertisia).

Hors plafonnement : on capitalise le loyer de marché, réputé durable, et on corrige de l'écart entre le loyer en
place et ce loyer jusqu'à l'échéance (surloyer ou sous-loyer indexés et actualisés), de la franchise restant à
courir, ou, pour des locaux libres, de la vacance et des mesures d'accompagnement à consentir. Valeur hors
droits ; un taux « acte en main » se ramène hors droits en divisant par (1 + droits). Toutes les hypothèses
sont saisies par l'expert : un champ manquant arrête le calcul et le dit.
"""
import dcf as DCF

from . import Manque, arrondi, bail_construction, exiger, f2, fmt, niveau, pct_ecart, val
from .commerce import _annuite


def calculer(dos, bien, ctx):
    h = dos.get("bureaux") or {}
    S = float(bien.get("surface") or 0)
    if not S > 0:
        raise Manque("Bureaux : renseignez la surface utile (bien.surface)")
    exiger(h, {"loyer_m2": "le loyer de marché (€/m²/an HT HC) tiré de vos références",
               "taux": "le taux de capitalisation tiré de vos références (%)", "occupation": "l'occupation (libre ou occupe)"}, "Bureaux")
    nP, lm2, lP, taux_pct = val(h, "parkings"), val(h, "loyer_m2"), val(h, "loyer_parking"), val(h, "taux")
    if not lm2 > 0 or not taux_pct > 0:
        raise Manque("Bureaux : le loyer de marché et le taux doivent être positifs")
    if nP > 0 and not lP > 0:
        raise Manque("Bureaux : renseignez le loyer de marché d'une place de stationnement (bureaux.loyer_parking)")
    aem = h.get("base_taux") == "acte_en_main"
    if aem:
        exiger(h, {"droits": "les droits et frais de mutation (%) à déduire d'un taux acte en main"}, "Bureaux")
    dr = val(h, "droits") / 100 if aem else 0.0
    tau, d_cap, d_comp = taux_pct / 100, [], []
    LM = lm2 * S + nP * lP
    d_cap.append(f"Loyer de marché : {fmt(lm2)} €/m²/an × {f2(S)} m²" + (f" + {f2(nP)} place(s) × {fmt(lP)} €/an" if nP > 0 else "")
                 + f" = {fmt(LM)} €/an HT HC")
    d_cap.append(f"Taux de capitalisation : {f2(taux_pct)} % (saisi par l'expert, "
                 + ("taux acte en main, rapporté à la valeur droits inclus)" if aem else "valeur hors droits)"))
    occupe = h["occupation"] == "occupe"
    V = LM / tau / (1 + dr)
    d_cap.append(f"Valeur en revenu de marché : {fmt(LM)} / {f2(taux_pct)} % = {fmt(LM / tau)} € acte en main, soit {fmt(V)} € hors droits "
                 f"(droits et frais de {f2(dr * 100)} % déduits)" if aem else f"Valeur en revenu de marché : {fmt(LM)} / {f2(taux_pct)} % = {fmt(V)} €")
    L = n = 0.0
    if not occupe:
        exiger(h, {"vacance_mois": "la vacance attendue avant location (mois, 0 si aucune)",
                   "franchise_mois": "la franchise de loyer à consentir au preneur (mois, 0 si aucune)"}, "Bureaux, locaux libres")
        vac, fr = val(h, "vacance_mois"), val(h, "franchise_mois")
        perte = LM * (vac + fr) / 12
        V -= perte
        cas = "locaux libres"
        if perte > 0:
            d_cap.append(f"Vacance de {f2(vac)} mois et franchise de {f2(fr)} mois à consentir : −{fmt(perte)} €")
    else:
        exiger(h, {"loyer": "le loyer annuel en place (€ HT HC)", "annees": "la durée restant à courir du bail (années)"}, "Bureaux, locaux occupés")
        L, n = val(h, "loyer"), max(0.0, val(h, "annees"))
        if not L > 0:
            raise Manque("Bureaux : le loyer en place doit être positif")
        if L != LM and n > 0:
            exiger(h, {"indexation": "l'indexation annuelle du loyer (ILAT, %)"}, "Bureaux, locaux occupés")
        c, tA = val(h, "indexation") / 100, (val(h, "actualisation") or taux_pct) / 100
        ecart = L - LM
        corr = ecart * _annuite(n, c, tA)
        V += corr
        cas = ("locaux occupés, loyer au niveau du marché" if abs(ecart / LM) <= 0.05 else
               "locaux occupés, loyer au-dessus du marché" if ecart > 0 else "locaux occupés, loyer au-dessous du marché")
        d_cap.append(f"Loyer en place : {fmt(L)} €/an, soit {pct_ecart(ecart / LM)} par rapport au marché")
        if abs(corr) >= 1:
            d_cap.append(f"{'Surloyer' if ecart > 0 else 'Sous-loyer'} de {fmt(abs(ecart))} €/an sur {f2(n)} an(s), indexé à {f2(c * 100)} % "
                         f"et actualisé à {f2(tA * 100)} % : {'+' if ecart > 0 else '−'}{fmt(abs(corr))} €")
        frr = val(h, "franchise_restante_mois")
        if frr > 0:
            V -= L * frr / 12
            d_cap.append(f"Franchise restant à courir ({f2(frr)} mois) : −{fmt(L * frr / 12)} €")
    trav = val(h, "travaux")
    if trav > 0:
        V -= trav
        d_cap.append(f"Travaux de remise en état : −{fmt(trav)} €")
    d_cap.insert(0, f"Cas retenu : {cas}")
    d_cap.append(f"Valeur par le revenu : {fmt(V)} €")
    v_comp = None
    pm = val(h, "prix_m2")
    if pm > 0:
        v_comp = pm * S - (trav if trav > 0 else 0)
        d_comp.append(f"Recoupement par la comparaison : {fmt(pm)} €/m² × {f2(S)} m²" + (" − travaux" if trav > 0 else "")
                      + f" = {fmt(v_comp)} € ({pct_ecart((v_comp - V) / V)} par rapport au revenu) ; méthode de contrôle, sans poids")
    score, fdet = 30, []
    vis = (dos.get("mission") or {}).get("visite")
    if vis == "complete":
        score += 15; fdet.append("+15 : visite intérieure complète")
    elif vis == "partielle":
        score += 5; fdet.append("+5 : visite partielle")
    if occupe:
        if n > 0:
            score += 10; fdet.append("+10 : durée restante du bail connue")
        else:
            score -= 10; fdet.append("−10 : durée restante du bail inconnue")
    else:
        score += 10; fdet.append("+10 : locaux libres, loyer de marché seul en jeu")
    if v_comp:
        e = abs((v_comp - V) / V)
        score += 25 if e <= 0.15 else 5
        fdet.append(f"+25 : recoupement concordant (écart {arrondi(e * 100)} %)" if e <= 0.15
                    else f"+5 : recoupement, écart de {arrondi(e * 100)} % à expliquer")
    else:
        fdet.append("+0 : aucun prix de vente en recoupement")
    score = max(0, min(100, score))
    flux = None
    if DCF.verifier(dos.get("dcf")):
        flux = DCF.flux(dos["dcf"], L if occupe else LM, LM, n if occupe else 0,
                        vacance_initiale_mois=0 if occupe else val(h, "vacance_mois") + val(h, "franchise_mois"), reference=V)
        d_comp.extend(flux["lignes"])
        if flux["principal"]:
            V = flux["valeur"]
    V, bac = bail_construction(V, L if occupe else LM, taux_pct, trav, d_cap, dos.get("droit"))
    nom = ("Actualisation des revenus (bail à construction)" if bac else
           "Actualisation des flux" if flux and flux["principal"] else "Capitalisation du loyer de marché")
    methodes = [{"id": "capitalisation", "nom": nom, "valeur": arrondi(V), "poids": 1.0}]
    if flux and not flux["principal"]:
        methodes.append({"id": "dcf", "nom": "Actualisation des flux", "valeur": arrondi(flux["valeur"]), "poids": 0.0})
    if v_comp:
        methodes.append({"id": "comparaison", "nom": "Comparaison de bureaux", "valeur": arrondi(v_comp), "poids": 0.0})
    situ = [["Occupation", "occupés" if occupe else "libres"], ["Loyer de marché", f"{fmt(LM)} €/an HT HC"]]
    if occupe:
        situ += [["Loyer en place", f"{fmt(L)} €/an HT HC"], ["Durée restant à courir", f"{f2(n)} an(s)"]]
    situ.append(["Cas retenu", cas])
    desig = [["Surface utile", f"{f2(S)} m²"]] + ([["Places de stationnement", f2(nP)]] if nP else [])
    return {
        "valeur": arrondi(V), "bas": arrondi(V * 0.90), "haut": arrondi(V * 1.10), "methodes": methodes,
        "profil": f"bureaux, {cas}", "detail": [("Capitalisation du loyer de marché", d_cap), ("Recoupements", d_comp)],
        "flux": flux, "reserves": [], "fiabilite": score, "fiabilite_detail": fdet, "niveau": niveau(score),
        "designation": desig, "situation_locative": situ,
        "chiffres": {"surface": S, "parkings": nP, "loyer_marche": arrondi(LM), "taux": taux_pct, "acte_en_main": aem, "cas": cas,
                     "valeur_comparaison": arrondi(v_comp) if v_comp else None},
    }
