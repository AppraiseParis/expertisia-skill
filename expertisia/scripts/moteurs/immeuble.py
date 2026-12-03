"""Immeuble de rapport en bloc. Port de `calculerImmeuble` (application Expertisia, E41).

Revenu net de l'état locatif (loyers en place + loyer de marché des lots vacants, moins vacance, impayés
et charges non récupérables), capitalisé au taux des ventes d'immeubles entiers (Charte III-1.2.3 ;
RICS VPGA 9). Découpe en contrôle, sans poids : revente lot par lot, décote des lots occupés, frais,
délais et marge de l'opérateur. Comparaison d'immeubles entiers en recoupement. Actualisation des flux
en recoupement ou, si l'expert le décide, en méthode principale. Hypothèses de l'expert.
"""
import dcf as DCF

from . import Manque, arrondi, bail_construction, exiger, f2, fmt, niveau, pct_ecart, val

CHAMPS = {"loyers_en_place": "les loyers en place de l'état locatif (€/an HC)",
          "vacance_impayes": "la vacance et les impayés (%)",
          "charges_non_recuperables": "les charges non récupérables (€/an)",
          "taux_capitalisation": "le taux de capitalisation en bloc tiré de vos références (%)"}


def calculer(dos, bien, ctx):
    h = dos.get("immeuble") or {}
    S = float(bien.get("surface") or 0)
    if not S > 0:
        raise Manque("Immeuble : renseignez la surface habitable totale (bien.surface)")
    exiger(h, CHAMPS, "Immeuble")
    lots = val(h, "lots", val(bien, "lots") if str(bien.get("lots") or "").replace(".", "").isdigit() else 0)
    Lp, Lv, taux_pct = val(h, "loyers_en_place"), val(h, "loyers_vacants"), val(h, "taux_capitalisation")
    if not Lp + Lv > 0:
        raise Manque("Immeuble : renseignez les loyers de l'état locatif")
    if not taux_pct > 0:
        raise Manque("Immeuble : le taux de capitalisation en bloc doit être positif")
    tau, vac, chg = taux_pct / 100, val(h, "vacance_impayes") / 100, val(h, "charges_non_recuperables")
    d_cap, d_comp = [], []
    brut = Lp + Lv
    net = brut * (1 - vac) - chg
    d_cap.append(f"Loyers en place {fmt(Lp)} €/an" + (f" + loyer de marché des lots vacants {fmt(Lv)} €/an" if Lv > 0 else "")
                 + f" = {fmt(brut)} €/an HC ({fmt(brut / S)} €/m²/an)")
    d_cap.append(f"Vacance et impayés {f2(vac * 100)} %, charges non récupérables {fmt(chg)} € : revenu net {fmt(net)} €/an")
    if not net > 0:
        raise Manque("Immeuble : le revenu net est nul ou négatif ; vérifiez les charges")
    V = net / tau
    v_cap = V
    d_cap.append(f"Valeur en bloc : {fmt(net)} / {f2(taux_pct)} % = {fmt(V)} € (taux brut {f2(brut / V * 100)} %, valeur hors droits)")
    trav = val(h, "travaux")
    if trav > 0:
        V -= trav
        d_cap.append(f"Travaux : −{fmt(trav)} € → {fmt(V)} €")
    d_cap.append(f"Soit {fmt(V / S)} €/m²" + (f" et {fmt(V / lots)} € par lot" if lots > 0 else ""))
    reserves = []
    if lots > 5:
        t = ("Plus de cinq lots : si ce sont des logements, la vente en bloc ouvre un droit de préemption aux locataires "
             "(loi du 31 décembre 1975, art. 10-1), sauf si l'acquéreur s'engage à proroger les baux en cours pour six ans ; "
             "à vérifier avant la vente.")
        d_cap.append(t)
        reserves.append(t)
    if (dos.get("mission") or {}).get("finalite") == "succession":
        d_cap.append("Succession : l'immeuble transmis entier s'évalue en bloc ; une valeur par lot ne se déduit pas "
                     "d'une division de la valeur en bloc.")
    v_comp = v_dec = None
    pb = val(h, "prix_bloc_m2")
    if pb > 0:
        v_comp = pb * S - (trav if trav > 0 else 0)
        d_comp.append(f"Recoupement par la comparaison d'immeubles entiers : {fmt(pb)} €/m² × {fmt(S)} m² = {fmt(v_comp)} € "
                      f"({pct_ecart((v_comp - V) / V)}) ; méthode de contrôle, sans poids")
    dec = h.get("decoupe") or {}
    pl = val(dec, "prix_lot_m2")
    if pl > 0:
        exiger(dec, {"frais": "les frais, délais et marge de l'opérateur (%)"}, "Immeuble, contrôle par la découpe")
        po, d_o, fd = val(dec, "part_occupee") / 100, val(dec, "decote_occupation") / 100, val(dec, "frais") / 100
        if po > 0 and dec.get("decote_occupation") in (None, ""):
            raise Manque("Immeuble, contrôle par la découpe : renseignez la décote des lots occupés (%)")
        revente = S * pl * (1 - po * d_o)
        v_dec = revente * (1 - fd) - (trav if trav > 0 else 0)
        d_comp.append(f"Contrôle par la découpe : {fmt(S)} m² × {fmt(pl)} €/m²"
                      + (f", {arrondi(po * 100)} % occupés décotés de {arrondi(d_o * 100)} %" if po > 0 else "")
                      + f" = {fmt(revente)} € de revente, moins {arrondi(fd * 100)} % de frais, délais et marge = {fmt(v_dec)} € "
                      f"({pct_ecart((v_dec - V) / V)} par rapport à la valeur en bloc) ; prix qu'un opérateur pourrait payer, "
                      "pas la valeur vénale")
    score, fdet = 30, []
    vis = (dos.get("mission") or {}).get("visite")
    if vis == "complete":
        score += 15; fdet.append("+15 : visite intérieure")
    elif vis == "partielle":
        score += 5; fdet.append("+5 : visite partielle")
    if chg > 0:
        score += 10; fdet.append("+10 : charges non récupérables renseignées")
    else:
        score -= 10; fdet.append("−10 : aucune charge non récupérable saisie ; revenu net probablement surévalué")
    if v_comp:
        e = abs((v_comp - V) / V)
        score += 20 if e <= 0.15 else 5
        fdet.append(f"+20 : comparaison concordante (écart {arrondi(e * 100)} %)" if e <= 0.15
                    else f"+5 : écart de {arrondi(e * 100)} % avec la comparaison, à expliquer")
    if v_dec:
        score += 10; fdet.append("+10 : contrôle par la découpe effectué")
    score = max(0, min(100, score))
    # DCF (module commun) : le revenu net projeté, sans échéance
    flux = DCF.flux(dos.get("dcf"), net, net, 0, reference=V) if DCF.verifier(dos.get("dcf")) else None
    if flux:
        d_comp.extend(flux["lignes"])
        if flux["principal"]:
            V = flux["valeur"]
    V, bac = bail_construction(V, net, taux_pct, trav, d_cap, dos.get("droit"))
    nom = ("Actualisation des revenus (bail à construction)" if bac else
           "Actualisation des flux" if flux and flux["principal"] else "Capitalisation du revenu net")
    methodes = [{"id": "capitalisation", "nom": nom, "valeur": arrondi(V), "poids": 1.0}]
    if flux and not flux["principal"]:
        methodes.append({"id": "dcf", "nom": "Actualisation des flux", "valeur": arrondi(flux["valeur"]), "poids": 0.0})
    if flux and flux["principal"]:
        methodes.append({"id": "capitalisation_controle", "nom": "Capitalisation du revenu net", "valeur": arrondi(v_cap - trav), "poids": 0.0})
    if v_comp:
        methodes.append({"id": "comparaison", "nom": "Comparaison d'immeubles entiers", "valeur": arrondi(v_comp), "poids": 0.0})
    if v_dec:
        methodes.append({"id": "decoupe", "nom": "Contrôle par la découpe", "valeur": arrondi(v_dec), "poids": 0.0})
    return {
        "valeur": arrondi(V), "bas": arrondi(V * 0.90), "haut": arrondi(V * 1.10), "methodes": methodes,
        "profil": "immeuble de rapport, valeur en bloc",
        "detail": [("Capitalisation du revenu net de l'état locatif", d_cap), ("Recoupements", d_comp)],
        "flux": flux, "reserves": reserves, "fiabilite": score, "fiabilite_detail": fdet, "niveau": niveau(score),
        "designation": [["Surface habitable totale", f"{f2(S)} m²"]] + ([["Nombre de lots", str(int(lots))]] if lots else []),
        "situation_locative": [["Loyers en place", f"{fmt(Lp)} €/an HC"]]
                              + ([["Loyer de marché des lots vacants", f"{fmt(Lv)} €/an"]] if Lv else [])
                              + [["Vacance et impayés", f"{f2(vac * 100)} %"], ["Charges non récupérables", f"{fmt(chg)} €/an"],
                                 ["Revenu net", f"{fmt(net)} €/an"], ["Taux de capitalisation en bloc", f"{f2(taux_pct)} %"]],
        "chiffres": {"surface": S, "lots": lots, "loyers": Lp, "loyers_vacants": Lv, "vacance": vac * 100, "charges": chg,
                     "net": arrondi(net), "taux": taux_pct, "prix_bloc": pb, "valeur_comparaison": arrondi(v_comp) if v_comp else None,
                     "valeur_decoupe": arrondi(v_dec) if v_dec else None, "travaux": trav, "bail_construction": bac},
    }
