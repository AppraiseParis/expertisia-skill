"""Bien rural. Port de `calculerRural` (application Expertisia).

Somme des composantes, chacune comparée à son marché (TEGoVA, EVGN 4) : terres et prés libres et loués à
l'hectare (barème indicatif annuel de la valeur vénale des terres agricoles et ventes Safer, saisis par
l'expert), vignes, forêt décomposée (fonds, peuplement abattu, chasse capitalisée), habitation et bâtiments
d'exploitation. Recoupement sans poids : la capitalisation des fermages des terres louées. Hypothèses de
l'expert ; un champ manquant arrête le calcul et le dit.
"""
from . import Manque, arrondi, exiger, f2, fmt, niveau, pct_ecart, sans_bail_construction, val


def calculer(dos, bien, ctx):
    h = dos.get("rural") or {}
    sans_bail_construction(dos, "Bien rural")
    comp, d_comp, d_cap = [], [], []
    V = 0.0
    for ha_k, px_k, lib, quoi in (("terres_libres_ha", "terres_libres_prix_ha", "Terres et prés libres", "des terres libres"),
                                  ("terres_louees_ha", "terres_louees_prix_ha", "Terres et prés loués", "des terres louées"),
                                  ("vignes_ha", "vignes_prix_ha", "Vignes", "des vignes"),
                                  ("foret_ha", "foret_fonds_prix_ha", "Forêt, fonds", "du fonds forestier")):
        ha, px = val(h, ha_k), val(h, px_k)
        if not ha > 0:
            continue
        if not px > 0:
            raise Manque(f"Bien rural : renseignez le prix à l'hectare {quoi} (rural.{px_k})")
        V += ha * px
        comp.append({"nom": lib, "valeur": arrondi(ha * px)})
        d_comp.append(f"{lib} : {f2(ha)} ha × {fmt(px)} €/ha = {fmt(ha * px)} €")
    peu = val(h, "peuplement")
    if peu > 0:
        exiger(h, {"peuplement_abattement": "l'abattement sur le peuplement (%, 0 à 50 ; usuel : moins de 30)"}, "Bien rural, forêt")
        ab = min(50.0, max(0.0, val(h, "peuplement_abattement"))) / 100
        vp = peu * (1 - ab)
        V += vp
        comp.append({"nom": "Forêt, peuplement", "valeur": arrondi(vp)})
        d_comp.append(f"Forêt, peuplement (bois sur pied) : {fmt(peu)} € − abattement de {arrondi(ab * 100)} % (coupe à blanc non permise, "
                      f"bois non mûrs, risques) = {fmt(vp)} €" if ab > 0 else
                      f"Forêt, peuplement (bois sur pied) : {fmt(peu)} €, sans abattement retenu par l'expert")
    ch = val(h, "chasse_loyer")
    if ch > 0:
        exiger(h, {"chasse_taux": "le taux de capitalisation de la chasse (%)"}, "Bien rural")
        cht = val(h, "chasse_taux")
        V += ch / (cht / 100)
        comp.append({"nom": "Chasse", "valeur": arrondi(ch / (cht / 100))})
        d_comp.append(f"Chasse : {fmt(ch)} €/an capitalisés à {f2(cht)} % = {fmt(ch / (cht / 100))} €")
    for m_k, p_k, lib, quoi in (("habitation_m2", "habitation_prix_m2", "Habitation", "le prix au m² de l'habitation"),
                                ("batiments_m2", "batiments_prix_m2", "Bâtiments d'exploitation", "la valeur au m² des bâtiments d'exploitation")):
        m, p = val(h, m_k), val(h, p_k)
        if not m > 0:
            continue
        if not p > 0:
            raise Manque(f"Bien rural : renseignez {quoi} (rural.{p_k})")
        V += m * p
        comp.append({"nom": lib, "valeur": arrondi(m * p)})
        d_comp.append(f"{lib} : {fmt(m)} m² × {fmt(p)} €/m² = {fmt(m * p)} €")
    if not V > 0:
        raise Manque("Bien rural : renseignez au moins une composante (terres, vignes, forêt, chasse, bâtiments)")
    trav = val(h, "travaux")
    if trav > 0:
        V -= trav
        d_comp.append(f"Travaux ou mise aux normes : −{fmt(trav)} €")
    d_comp.append(f"Valeur par composantes : {fmt(V)} €")
    hl, fe, ft = val(h, "terres_louees_ha"), val(h, "fermage_ha"), val(h, "fermage_taux")
    v_cap = None
    if hl > 0 and fe > 0:
        exiger(h, {"fermage_taux": "le taux de capitalisation des fermages (%)"}, "Bien rural, recoupement")
        v_cap = hl * fe / (ft / 100)
        vL = hl * val(h, "terres_louees_prix_ha")
        d_cap.append(f"Recoupement des terres louées par la capitalisation des fermages : {f2(hl)} ha × {fmt(fe)} €/ha/an / {f2(ft)} % = "
                     f"{fmt(v_cap)} € ({pct_ecart((v_cap - vL) / vL)} par rapport au prix des terres louées) ; sans poids ; le marché "
                     "des terres paie d'ordinaire plus que le seul fermage capitalisé")
    ha_tot = sum(val(h, k) for k in ("terres_libres_ha", "terres_louees_ha", "vignes_ha", "foret_ha"))
    score = 35
    fdet = ["Fiabilité fondée sur les prix à l'hectare retenus par l'expert (barème indicatif annuel, ventes Safer), non mesurée."]
    if (dos.get("mission") or {}).get("visite") in ("complete", "partielle", "exterieure"):
        score += 15; fdet.append("+15 : bien visité")
    if v_cap:
        score += 10; fdet.append("+10 : recoupement par les fermages")
    score = max(0, min(100, score))
    methodes = [{"id": "composantes", "nom": "Somme des composantes", "valeur": arrondi(V), "poids": 1.0}]
    if v_cap:
        methodes.append({"id": "fermages", "nom": "Capitalisation des fermages (terres louées seules)", "valeur": arrondi(v_cap), "poids": 0.0})
    desig = [["Surface totale", f"{f2(ha_tot)} ha"]] + [[c["nom"], f"{fmt(c['valeur'])} €"] for c in comp]
    situ = [["Terres louées", f"{f2(hl)} ha" + (f", fermage {fmt(fe)} €/ha/an" if fe else "")]] if hl else [["Occupation", "libre"]]
    return {
        "valeur": arrondi(V), "bas": arrondi(V * 0.85), "haut": arrondi(V * 1.15), "methodes": methodes,
        "profil": "bien rural, somme des composantes",
        "detail": [("Somme des composantes (EVGN 4)", d_comp), ("Recoupement par les fermages", d_cap)],
        "flux": None, "reserves": [], "fiabilite": score, "fiabilite_detail": fdet, "niveau": niveau(score),
        "designation": desig, "situation_locative": situ,
        "chiffres": {"composantes": comp, "hectares": arrondi(ha_tot * 100) / 100, "terres_louees_ha": hl, "fermage_ha": fe,
                     "valeur_fermages": arrondi(v_cap) if v_cap else None, "travaux": trav},
    }
