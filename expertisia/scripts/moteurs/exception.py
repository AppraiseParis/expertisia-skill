"""Bien d'exception. Port de `calculerException` (application Expertisia).

Marché étroit : comparaison élargie sur les références de l'expert, offres admises avec leur marge de
négociation déduite (Charte III-2.1.2, 2.1.5) ; dépendances et parc valorisés à part ; délai de vente
excédentaire traduit en coût de portage ; vérification sol + construction sans poids (III-2.7), écartée
pour un château. La valeur de convenance est écartée. Fourchette élargie (±15 %). Hypothèses de l'expert ;
un champ manquant arrête le calcul et le dit.
"""
from . import Manque, arrondi, exiger, f2, fmt, niveau, pct_ecart, sans_bail_construction, val

FORMATS = {"demeure": "demeure de caractère", "chateau": "château, manoir", "propriete": "propriété avec parc ou domaine",
           "atypique": "bien atypique"}


def calculer(dos, bien, ctx):
    h = dos.get("exception") or {}
    sans_bail_construction(dos, "Bien d'exception")
    fm = h.get("format")
    if fm not in FORMATS:
        raise Manque("Bien d'exception : précisez le format (exception.format : " + ", ".join(FORMATS) + ")")
    S = float(bien.get("surface") or 0)
    if not S > 0:
        raise Manque("Bien d'exception : renseignez la surface habitable (bien.surface)")
    exiger(h, {"prix_m2": "le prix de référence au m² tiré de vos références élargies",
               "nb_references": "le nombre de références retenues"}, "Bien d'exception")
    p, nr = val(h, "prix_m2"), val(h, "nb_references")
    po = val(h, "part_offres") / 100
    if po > 0:
        exiger(h, {"negociation": "la marge de négociation déduite des offres (%)"}, "Bien d'exception")
    ng = val(h, "negociation") / 100
    d_comp, d_crn = [], []
    p_net = p * (1 - po * ng)
    d_comp.append(f"Comparaison élargie : {fmt(p)} €/m²"
                  + (f", dont {arrondi(po * 100)} % tirés d'offres ramenés de {arrondi(ng * 100)} % de négociation → {fmt(p_net)} €/m²" if po > 0 and ng > 0 else "")
                  + f" × {fmt(S)} m² = {fmt(p_net * S)} €")
    V = p_net * S
    dep = val(h, "dependances_m2")
    dc = 0.0
    if dep > 0:
        exiger(h, {"dependances_coef": "le coefficient des dépendances (usuel : 0,3)"}, "Bien d'exception")
        dc = val(h, "dependances_coef")
        V += dep * dc * p_net
        d_comp.append(f"Dépendances : {fmt(dep)} m² × {f2(dc)} × {fmt(p_net)} €/m² = {fmt(dep * dc * p_net)} €")
    ha, ph = val(h, "parc_ha"), val(h, "parc_prix_ha")
    if ha > 0:
        if not ph > 0:
            raise Manque("Bien d'exception : renseignez le prix à l'hectare du parc ou des terres (exception.parc_prix_ha)")
        V += ha * ph
        d_comp.append(f"Parc ou terres : {f2(ha)} ha × {fmt(ph)} €/ha = {fmt(ha * ph)} €")
    dl = val(h, "delai_mois")
    if dl > 0:
        exiger(h, {"charges_detention": "les charges annuelles de détention (€/an) pour le coût de portage"}, "Bien d'exception")
        ch = val(h, "charges_detention")
        if ch > 0:
            V -= ch * dl / 12
            d_comp.append(f"Délai de vente excédentaire : {f2(dl)} mois × {fmt(ch)} €/an de charges de détention = −{fmt(ch * dl / 12)} € (coût de portage)")
    trav = val(h, "travaux")
    if trav > 0:
        V -= trav
        d_comp.append(f"Travaux de remise en état : −{fmt(trav)} €")
    d_comp.append(f"Valeur par comparaison élargie : {fmt(V)} € ({fmt(V / S)} €/m² tout compris)")
    if fm == "chateau" and S > 700:
        d_comp.append("Au-delà d'environ 700 à 1 000 m² pondérés, un château vaut de moins en moins cher au m², parfois moins en valeur "
                      "totale, le poids des charges l'emportant : ne comparer qu'avec des châteaux de la même catégorie de taille.")
    d_comp.append("Une valeur de convenance, ce qu'un acquéreur particulier paierait pour un motif personnel, est écartée du raisonnement.")
    cn = val(h, "cout_neuf_m2")
    v_crn = None
    if cn > 0 and fm == "chateau":
        d_crn.append("Vérification sol + construction écartée pour un château : on ne reconstruit plus de tels bâtiments, et les notions "
                     "de coût de reconstruction et d'abattement pour vétusté y seraient artificielles.")
    elif cn > 0:
        exiger(h, {"vetuste": "l'abattement pour vétusté (%)"}, "Bien d'exception, sol + construction")
        vt, tr = val(h, "vetuste") / 100, val(h, "terrain")
        constr = cn * (S + dep * dc) * (1 - vt)
        v_crn = constr + tr + (ha * ph if ha > 0 else 0)
        e = (v_crn - V) / V
        d_crn.append(f"Vérification sol + construction : bâti {fmt(cn)} €/m² × {fmt(S + dep * dc)} m² × (1 − {arrondi(vt * 100)} % de vétusté) = "
                     f"{fmt(constr)} €" + (f" + terrain {fmt(tr)} €" if tr > 0 else "") + (f" + parc {fmt(ha * ph)} €" if ha > 0 else "")
                     + f" = {fmt(v_crn)} € ({pct_ecart(e)} par rapport à la comparaison) ; méthode de vérification, sans poids")
        if e > 0.3:
            d_crn.append("Le coût de reconstruction dépasse nettement la valeur de marché : c'est la règle pour un bien d'exception, "
                         "le marché ne paie pas ce qu'il coûterait à bâtir.")
    else:
        d_crn.append("Vérification sol + construction non renseignée.")
    score, fdet = 25, []
    if nr >= 5:
        score += 25; fdet.append(f"+25 : {f2(nr)} références")
    elif nr >= 3:
        score += 15; fdet.append(f"+15 : {f2(nr)} références")
    else:
        fdet.append(f"+0 : {f2(nr) if nr else 'aucune'} référence(s) déclarée(s) ; marché très étroit")
    if po > 0.5:
        score -= 10; fdet.append("−10 : références majoritairement tirées d'offres")
    if (dos.get("mission") or {}).get("visite") == "complete":
        score += 15; fdet.append("+15 : visite intérieure complète")
    if v_crn:
        score += 10; fdet.append("+10 : vérification sol + construction effectuée")
    score = max(0, min(100, score))
    methodes = [{"id": "comparaison", "nom": "Comparaison élargie", "valeur": arrondi(V), "poids": 1.0}]
    if v_crn:
        methodes.append({"id": "sol_construction", "nom": "Sol + construction", "valeur": arrondi(v_crn), "poids": 0.0})
    desig = [["Format", FORMATS[fm]], ["Surface habitable", f"{fmt(S)} m²"]]
    if dep:
        desig.append(["Dépendances", f"{fmt(dep)} m²"])
    if ha:
        desig.append(["Parc ou terres", f"{f2(ha)} ha"])
    return {
        "valeur": arrondi(V), "bas": arrondi(V * 0.85), "haut": arrondi(V * 1.15), "methodes": methodes,
        "profil": f"{FORMATS[fm]}, comparaison élargie",
        "detail": [("Comparaison élargie (Charte III-2.1)", d_comp), ("Vérification sol + construction (Charte III-2.7)", d_crn)],
        "flux": None, "reserves": ["Marché étroit : la valeur repose sur un petit nombre de références choisies par l'expert ; "
                                   "la fourchette est élargie à ±15 %."],
        "fiabilite": score, "fiabilite_detail": fdet, "niveau": niveau(score), "designation": desig,
        "situation_locative": [["Occupation", "libre"]],
        "chiffres": {"format": fm, "surface": S, "prix_m2": p, "prix_net_m2": arrondi(p_net), "references": nr,
                     "valeur_sol_construction": arrondi(v_crn) if v_crn else None},
    }
