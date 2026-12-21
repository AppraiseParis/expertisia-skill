"""Données du rapport au format de l'export Expertisia (clé "app" de rapport.json).

Le PDF reprend le document que l'appli Expertisia exporte (genererRapportHTML, norme charte_fr) :
mêmes rubriques, même ordre, mêmes titres numérotés, mêmes tableaux. Ce module ne calcule rien de
nouveau : il range les résultats du skill dans les rubriques de l'appli et les met en forme comme
elle (séparateur de milliers, dates longues, libellés). Une donnée que le skill n'a pas n'est pas
inventée : la ligne ou la rubrique est omise, ou porte « — » là où l'appli imprime « — ».

Gabarits : immo_commun/gabarits/expertisia/. Forme « expertise » (rapport complet) ou « avis »
(avis de valeur : _FORME.avis de l'appli retire environnement, description, situation locative, marché,
méthodes, appréciation, annexes, pièces, sommaire et cadre de la mission).
"""
import datetime as dt
import os
import re
import statistics

from immo_commun import rapport_app as RA  # noqa: F401
from immo_commun import secteur as SE  # noqa: E402
from immo_commun.app_format import *  # noqa: F401,F403
from immo_commun.app_format import ROMAINS, MOIS  # noqa: F401

# ── construction ────────────────────────────────────────────────────────────

# libellés du formulaire de l'application (T.br, T.hsp, app.html)
BRUIT = {"calme": "Calme", "modere": "Modéré", "fort": "Élevé"}
HSP = {"bas": "<2.50m", "standard": "Standard", "haut": ">2.80m", "treshaut": ">3.20m"}
LUMI = {"faible": "Faible", "moyenne": "Moyenne", "bonne": "Bonne", "excellente": "Excellente"}
ETAT = {"neuf": "Neuf / Refait premium", "tresbon": "Très bon état", "bon": "Bon état", "moyen": "À rafraîchir",
        "renover": "À rénover", "lourd": "Rénovation lourde"}
VAV = {"aucun": "Aucun", "modere": "Modéré", "fort": "Fort"}
COTE = {"cour": "Sur cour", "rue": "Sur rue", "mixte": "Traversant"}
EXPO = {"nord": "Nord", "est": "Est", "sud": "Sud", "ouest": "Ouest", "traversant": "Traversant"}

def construire(c, forme="expertise"):
    """`c` : les variables de expertise.main() au moment d'écrire rapport.json."""
    dos, mission, bien, norme, res = c["dos"], c["mission"], c["bien"], c["norme"], c["res"]
    pub, env, cartes, srcs = c["pub"] or {}, c["env"] or {}, c["cartes"] or {}, c["srcs"] or {}
    valeur, bas, haut = c["valeur"], c["bas"], c["haut"]
    loue = c["loue"]
    adresse = c["adresse"]
    ville, cp = ville_cp(adresse)
    terme = norme["valeurTerme"].lower()
    fin = FIN.get(mission.get("finalite"), str(mission.get("finalite") or "—").capitalize())
    vis = VIS.get(mission.get("visite"))
    niv = NIV.get(mission.get("niveau") or ("avis" if forme == "avis" else "expertise"))
    droit = DROIT.get((dos.get("droit") or {}).get("type") or "pleine_propriete", "Pleine propriété")
    occ = "Occupé / Loué" if loue else "Libre / Vacant"
    comps = res["comparables"]
    nb = len(comps)
    st = res["stats"]
    surf = bien["surface"]
    type_bien = {"appartement": "Appartement", "maison": "Maison"}.get(bien["type"], "Logement")
    td = mission.get("type_document") or "expertise"
    S = {}

    S["cover"] = {"titre": TYPES_DOC.get(td) or f"Estimation de la {terme}",
                  "type_bien": type_bien.lower(), "adresse": adresse, "type_rapport": niv, "finalite": fin,
                  "note": ("Document établi sur les éléments communiqués à l'expert. La valeur est donnée sous ces réserves."
                           if td in TYPES_DOC else None),
                  "lieu_date": f"{ville}, le {date_longue(c['date_valeur'])}"}

    apres = ("Les conditions de la visite restent à préciser." if not vis else
             "Après " + {"interieure": "s'être rendu sur place", "partielle": "une visite partielle des lieux",
                         "exterieure": "une visite extérieure"}.get(vis, "examen du dossier") + ", l'expert a rédigé le présent rapport.")
    lm = []
    if mission.get("mandant"):
        lm.append(["Demandeur / Mandant", esc(mission["mandant"])])
    lm += [["Finalité", esc(fin)], ["Date de valeur", date_longue(c["date_valeur"])], ["Type de visite", VIS_LIB.get(vis, "n.d.")]]
    if mission.get("date_visite"):
        lm.append(["Date de visite", date_longue(mission["date_visite"])])
    lm += [["Niveau de rapport", niv], ["Droit évalué", droit]]
    if mission.get("reference"):
        lm.append(["Référence du dossier", esc(mission["reference"])])
    lm += [["Nature de la mission", "Expertise en évaluation immobilière"], ["Situation d'occupation", occ]]
    S["mission"] = {"valeur_terme": terme, "adresse": adresse, "apres_visite": apres, "lignes": lm}

    recues, manq = list(c["recues"]), list(c["manquantes"])
    rec_txt = ", ".join(recues) if recues else "aucune pièce justificative"
    doc_html = (f"La présente évaluation s'appuie sur les pièces transmises ({esc(rec_txt)})."
                + (f" Les pièces suivantes <strong>n'ont pas été communiquées</strong> et n'ont donc pu être vérifiées : "
                   f"{esc(', '.join(manq))} — la valeur est établie sous réserve de leur contenu." if manq
                   else " Le dossier documentaire fourni est complet."))
    hyp = (dos.get("hypotheses") or "").strip()
    lim = (dos.get("limitations") or "").strip()
    S["scope"] = {"recues": ", ".join(recues), "manquantes": ", ".join(manq), "visite": VIS_LIB.get(vis, "n.d."),
                  "finalite": fin, "hypotheses": hyp, "hypotheses_titre": norme["hypothesesLabel"],
                  "documents_html": doc_html, "limitations": lim}

    score = c["score"]
    niveau, fond = fiabilite_niveau(score)
    S["bases_valeur"] = {"referentiel": norme["organisme"], "valeur_terme": norme["valeurTerme"],
                         "valeur_def": norme["valeurDef"], "cadre_hypotheses": "Hypothèses · Réserves",
                         "expression": norme["expressionValeur"], "conformite": norme["conformite"],
                         "fiabilite": score, "fiabilite_niveau": niveau, "fiabilite_fond": fond,
                         "scores": [], "fiabilite_detail": c["score_det"], "atypique": c["atyp"]}

    S["pieces"] = {"fichiers": recues, "manquantes": ", ".join(manq)}

    def src(cle, txt):
        s_ = srcs.get(cle)
        if not s_:
            return txt
        n = c["n_extrait"].get(cle)
        return txt + f" — {esc(s_.get('doc', ''))}, p. {s_.get('page', '?')}" + (f" (extrait {n})" if n else "")

    li = [["Type", type_bien], ["Adresse", esc(adresse)]]
    if bien.get("code_commune"):
        li.append(["Commune / Code INSEE", f"{esc(ville)} / {bien['code_commune']}"])
    if bien.get("lat") is not None:
        li.append(["Coordonnées", f"{bien['lat']:.5f}, {bien['lon']:.5f}"])
    for k, lib in (("lots", "Lots de copropriété"), ("cadastre", "Références cadastrales")):
        if bien.get(k):
            li.append([lib, src(k, esc(bien[k]))])
    li.append(["Surface Carrez" if bien["type"] == "appartement" else "Surface habitable", src("surface", f"{brut(surf)} m²")])
    li.append(["Nombre de pièces", src("pieces", str(bien.get("pieces") or "—"))])
    if bien["type"] != "maison" and bien.get("etage") is not None:
        li.append(["Étage", src("etage", f"{bien['etage']}/{bien.get('etages_total') or '?'}")])
    li.append(["Année de construction", src("annee_construction", str(bien.get("annee_construction") or "—"))])
    if bien.get("terrain"):
        li.append(["Terrain", src("terrain", f"{brut(bien['terrain'])} m²")])
    rec = []
    d_pub = (pub.get("dpe") or {})
    if d_pub.get("etat") == "ok":
        dd = d_pub.get("detail") or {}
        if dd.get("surface"):
            e = abs(surf - dd["surface"]) / surf
            rec.append(["Surface habitable", f"saisie {brut(surf)} m² · DPE {brut(dd['surface'])} m²"
                        + (f" <span style=\"color:#b91c1c;font-weight:600;\">⚠ écart {e:.0%}</span>" if e > 0.10 else "")])
        if bien.get("dpe") and not bien.get("dpe_source"):
            rec.append(["Étiquette énergie", f"saisie {esc(bien['dpe'])} · DPE publié {esc(d_pub['valeur'])} (n° {esc(dd.get('numero', ''))})"
                        + ("" if str(bien["dpe"]).upper() == str(d_pub["valeur"]).upper()
                           else " <span style=\"color:#b91c1c;font-weight:600;\">⚠ classe différente</span>")])
    S["identification"] = {"lignes": li, "recoupement": rec,
                           "recoupement_note": "Recoupement automatique entre la saisie de l'expert et le DPE publié à "
                                               "l'adresse (ADEME). Les ⚠ signalent un écart à vérifier."}

    # Environnement
    ctx = []
    sd = pub.get("statistiques_dvf") or {}
    if sd.get("etat") == "ok":
        d = sd["detail"]
        m2 = d.get("mediane_m2_maison" if bien["type"] == "maison" else "mediane_m2_appartement")
        ctx.append(["Marché local (DVF)", f"médiane {fmt(m2)} €/m² · {sd['valeur']} ventes / 5 ans"])
    la = pub.get("loyers_annonce") or {}
    if la.get("etat") == "ok":
        ctx.append(["Loyer de marché (DHUP)", f"{brut(la['valeur'])} €/m² · {esc(la['detail'].get('commune', ''))}"])
    po = pub.get("population") or {}
    if po.get("etat") == "ok":
        ctx.append(["Population (commune)", f"{fmt(po['valeur'])} habitants <span style=\"color:var(--c-muted-soft);\">"
                                            f"(INSEE, {virgule(po['detail'].get('evolution_5_ans_pct', 0))} % sur 5 ans)</span>"])
    point = lambda col: (f"<span style=\"display:inline-block;width:8pt;height:8pt;border-radius:50%;background:{col};"
                         "border:1pt solid #fff;box-shadow:0 0 0 .5pt #8a939c;vertical-align:-1pt;margin-right:3pt;\"></span>")
    carte = cartes.get("comparables") or cartes.get("situation")
    legende = (f"Plan de situation — {point('#b91c1c')}le bien" + (f" · {point('#1f3a5f')}{min(nb, 30)} vente(s) DVF localisée(s), "
               "numérotées comme en annexe" if cartes.get("comparables") else "") + " · fond IGN")
    le = []
    rq = env.get("risques")
    if rq:
        exist = [l for l, s_ in rq["naturels"] if "existant" in str(s_).lower()]
        tech = [l for l, s_ in rq["technologiques"] if "non concern" not in str(s_).lower()]
        le.append(["Risques (Géorisques)", f"{len(exist) + len(tech)} risque(s) identifié(s)"
                   + (" — " + ", ".join(esc(x) for x in exist + tech) if exist or tech else "")])
    tlv = pub.get("zonage_tlv") or {}
    le.append(["Zonage TLV", esc(tlv["detail"].get("zonage")) if tlv.get("etat") == "ok" and tlv.get("valeur") else "Non concerné"])
    urb = env.get("urbanisme")
    if urb:
        le.append(["Urbanisme (PLU)", " ; ".join(esc(u["libelle"]) + (f" — {esc(u['libelong'])}" if u.get("libelong") else "") for u in urb)])
    br = pub.get("bruit") or {}
    if br.get("etat") == "ok":
        le.append(["Bruit (cartes stratégiques)", esc(br["valeur"])])
    for k, lib in (("quartier", "Sécurité quartier"), ("transports", "Transports"), ("commerces", "Commerces / Écoles")):
        if (dos.get("environnement") or {}).get(k):
            le.append([lib, esc(dos["environnement"][k])])
    S["environnement"] = {"situe": f"{ville}, {cp}" if cp.startswith("75") else ville, "contexte": ctx,
                          "carte": carte, "carte_legende": legende, "lignes": le}

    # Description
    lb = {l["critere"]: l for l in res["lignes_bareme"]}
    opt = lambda k, defaut="—": esc(lb[k]["option_libelle"]) if k in lb else (esc(bien[k]) if bien.get(k) else defaut)
    oui = lambda v: "Oui" if v else "Non"
    imm = []
    if bien.get("annee_construction"):
        imm.append(["Année de construction", str(bien["annee_construction"])])
    if bien["type"] != "maison":
        imm += [["Ascenseur", oui(bien.get("ascenseur"))]]
    for k, lib in (("standing", "Standing"), ("parties_communes", "Parties communes"), ("gardien", "Gardien")):
        if bien.get(k) is not None:
            imm.append([lib, esc(bien[k]) if not isinstance(bien[k], bool) else oui(bien[k])])
    annexes = res.get("annexes") or []
    ter = next((a for a in annexes if re.search(r"balcon|terrasse|loggia", a["libelle"], re.I)), None)
    lot = [["Surface Carrez" if bien["type"] == "appartement" else "Surface habitable", f"{brut(surf)} m²"],
           ["Pièces / Chambres", f"{bien.get('pieces') or '—'} / {bien.get('chambres') or '—'}"],
           ["État général", esc(ETAT.get(bien.get("etat"), opt("etat")))], ["DPE", esc(bien.get("dpe") or "—")], ["Vue", opt("vue")],
           ["Vis-à-vis", esc(VAV.get(bien.get("vis_a_vis"), opt("vis_a_vis")))],
           ["Côté", esc(COTE.get(bien.get("cote"), opt("cote")))],
           ["Hauteur sous plafond", esc(HSP.get(bien.get("hauteur"), bien.get("hauteur") or "—"))],
           ["Parking", oui(bien.get("parking"))], ["Cave", oui(bien.get("cave"))],
           ["Terrasse / Balcon", f"{brut(ter['surface'])} m²" if ter else "—"]]
    # exposition, luminosité et bruit après le DPE, comme _lotTable() (app.html) : la description
    # saisie, pas la justification du curseur (qui figure au tableau des ajustements)
    lot[4:4] = [["Exposition", esc(EXPO.get(bien.get("exposition"), bien.get("exposition") or "—"))],
                ["Luminosité", esc(LUMI.get(bien.get("luminosite"), bien.get("luminosite") or "—"))],
                ["Bruit", esc(BRUIT.get(bien.get("bruit"), bien.get("bruit") or "—"))]]
    pond_l = [["Surface habitable (Carrez)" if bien["type"] == "appartement" else "Surface habitable", f"{brut(surf)} m²", "1,00", f"{brut(surf)} m²"]]
    pond_l += [[esc(a["libelle"]), f"{brut(a['surface'])} m²", virgule(a["coef"], 2), f"{brut(a['surface_ponderee'])} m²"] for a in annexes]
    diag = []
    if bien.get("dpe"):
        prov = (f"{srcs['dpe'].get('doc')}, p. {srcs['dpe'].get('page', '?')}" if "dpe" in srcs
                else "Base publique des diagnostics" if bien.get("dpe_source") else "Saisie de l'expert")
        diag.append(["Performance énergétique (DPE)", f"Classe {bien['dpe']}", prov])
    S["description"] = {"immeuble": imm, "lot": lot, "ponderation": pond_l if annexes else [],
                        "total_pondere": f"{brut(res['surface_ponderee'])} m²",
                        "ponderation_note": ("Pondération indicative (usage). Annexes (" + ", ".join(f["libelle"].split(" ×")[0].lower() for f in res["forfaits"])
                                             + ") valorisées séparément.") if res.get("forfaits") else None,
                        "diagnostics": diag, "diagnostics_absents": None,
                        "servitudes": esc(bien["servitudes"]) if bien.get("servitudes") else None}

    loc = [["Occupation", occ]]
    if loue:
        loc.append(["Loyer annuel hors charges", fmtE(c["loyer"]) if c["loyer"] else "non communiqué"])
        for k, lib in (("bail_date", "Prise d'effet du bail"), ("bail_type", "Type de bail")):
            if bien.get(k):
                loc.append([lib, esc(bien[k])])
    loc += [["Charges copro", fmtE(bien.get("charges_copro")) if bien.get("charges_copro") else "—"],
            ["Taxe foncière", fmtE(bien.get("taxe_fonciere")) if bien.get("taxe_fonciere") else "—"]]
    S["situation_locative"] = {"lignes": loc}

    # Marché local
    loyer_m2 = bien.get("loyer_marche_m2_mensuel") or (la.get("valeur") if la.get("etat") == "ok" else None)
    med_sect = (sd["detail"].get("mediane_m2_appartement") if sd.get("etat") == "ok" else None) or (res.get("marche") or {}).get("stats", {}).get("mediane")
    kpi = []
    if med_sect:
        kpi.append(["Prix médian", f"{fmt(med_sect)} €/m²", "secteur"])
    if la.get("etat") == "ok":
        kpi.append(["Loyer de marché", f"{brut(la['valeur'])} €/m²", "DHUP / mois"])
    if med_sect and la.get("etat") == "ok":
        kpi.append(["Rendement brut", f"{brut(round(la['valeur'] * 12 / med_sect * 100, 1))} %", "indicatif secteur"])
    dates = sorted(x["date"] for x in comps)
    rayon = res.get("rayon_m")
    per = f"ventes de {mois_court(dates[0])} à {mois_court(dates[-1])}" if dates else ""
    lm_ = []
    if med_sect:
        lm_.append(["Prix médian (DVF)", f"Médiane {'maisons' if bien['type'] == 'maison' else 'apparts'} : {fmt(med_sect)} €/m² (DVF 5 ans glissants)"])
    if la.get("etat") == "ok":
        lm_.append(["Loyer réf. DHUP", f"{brut(la['valeur'])} €/m²/mois"])
    lm_.append(["Comparables DVF", f"{nb} ventes similaires ({per}, rayon {rayon} m)"])
    tens = []
    if tlv.get("etat") == "ok" and tlv.get("valeur"):
        tens.append("commune classée en zone tendue (décret 2025-1267)")
    va = pub.get("vacance") or {}
    if va.get("etat") == "ok":
        tens.append(f"vacance {virgule(va['valeur'])} % du parc (LOVAC)")
    if res.get("indexation") is not None:
        tens.append(f"prix {'+' if res['indexation'] >= 0 else ''}{virgule(res['indexation'] * 100)} %/an (tendance mesurée sur les ventes du secteur)")
    if tens:
        lm_.append(["Tension du marché", " ; ".join(tens) + "."])
    if res.get("marche") and res["marche"].get("n"):
        ml = res["marche"]
        lm_.append(["Contexte de marché", f"{ml['n']} ventes du même type dans {ml['rayon_m']} m ({mois_court(ml['periode'][0])} à "
                                          f"{mois_court(ml['periode'][1])}), médiane {fmt(ml['stats']['mediane'])} €/m² non indexée"])
    pm = [x["prix_m2"] for x in comps]
    disp = None
    if pm:
        mn, mx, md = min(pm), max(pm), statistics.median(pm)
        et = (mx - mn) / md
        disp = (f"Dispersion du panel retenu : de <strong>{fmt(mn)} €/m²</strong> à <strong>{fmt(mx)} €/m²</strong>, médiane "
                f"{fmt(md)} €/m² — soit une étendue de {et:.0%} de la médiane. "
                + ("L'écart étant supérieur à 20 %, les références ne décrivent pas un marché homogène : la valeur unitaire "
                   "retenue procède d'un raisonnement sur les caractéristiques du bien, et non d'une moyenne des mutations."
                   if et > 0.20 else "L'écart restant contenu, les références décrivent un marché homogène.")).replace(" %", " %")
    rdt = lambda p: (virgule(loyer_m2 * 12 / p * 100) + " %") if loyer_m2 and p else "—"
    ventes = [[x["date"], str(x.get("code_commune") or "—"), f"{fmt(x.get('distance_m'))} m" if x.get("distance_m") is not None else "—",
               f"{fmt(x['surface'])} m²", f"{fmt(x['terrain'])} m²" if x.get("terrain") else "—",
               f"{x['dependances']} dép." if x.get("dependances") else "—", fmtE(x["prix"]), f"{fmt(x['prix_m2'])} €/m²", rdt(x["prix_m2"])]
              for x in comps]
    S["marche_local"] = {"kpi": kpi, "lignes": lm_, "ventes": ventes, "dispersion_html": disp}
    # Note de secteur renta.immo, si l'expert l'a demandée (dossier : "note_secteur": true). Hors calcul.
    if (c.get("dos") or {}).get("note_secteur") and c.get("pub"):
        _ns = SE.note(c["pub"])
        if _ns:
            S["marche_local"]["secteur_html"] = SE.html(_ns)

    # Méthodes
    brute = res["prix_m2_base"] * res["surface_ponderee"] + sum(f["valeur"] for f in res["forfaits"])
    am = c.get("APPM")   # logement calculé par le moteur de l'application : ses lignes de calcul font foi
    if am:
        brute = am["resultat"].get("valeurLibreTheorique") or brute
    cr = (res.get("selection") or {}).get("criteres") or {}
    dc = [f"{nb} retenues sur {len(comps) + len(res.get('ecartees') or [])} ventes similaires ({per}, rayon {rayon} m"
          + (f", surface ±{round(cr['surface_tolerance'] * 100)}%" if cr.get("surface_tolerance") else "") + ")",
          f"Médiane prix/m² comparables DVF : {fmt(st['mediane'])} €/m² (moy. {fmt(st['moyenne'])} €/m²)"]
    dc += [esc(d) for d in res.get("detail") or [] if not d.startswith("Médiane des")]
    dc.append("Assiette retenue : surface utile pondérée (Charte de l'expertise, 6ᵉ éd., p. 93) — les annexes sont intégrées à la surface.")
    dc.append(f"Surface habitable : {brut(surf)} m²")
    for a in annexes:
        dc.append(f"Surface pondérée — {esc(a['libelle'])} : {brut(a['surface'])} m² × {virgule(a['coef'], 1)} = "
                  f"{virgule(a['surface_ponderee'], 1)} m² pondérés — {esc(a.get('source') or '')}")
    if annexes:
        dc.append(f"Surface pondérée retenue : {brut(surf)} + {' + '.join(virgule(a['surface_ponderee'], 1) for a in annexes)} = "
                  f"<strong>{virgule(res['surface_ponderee'], 1)} m²</strong>")
    for f in res["forfaits"]:
        dc.append(f"{esc(f['libelle'])} : {fmtE(f['valeur'])} ({esc(f.get('source') or '')})")
    cap = c["cap"]
    capd = []
    if cap:
        tx_ch = 1 - cap["revenu_net"] / cap["loyer_annuel"]
        capd = [f"Loyer de marché : {esc(cap['base'])} = {fmtE(cap['loyer_annuel'])}/an brut",
                f"Net (−{round(tx_ch * 100)}% vacance/charges non récup.) : {fmtE(cap['revenu_net'])}/an",
                f"Taux de capitalisation (côté vendeur → valeur hors droits) : {cap['taux'] * 100:.2f}% — zone {esc(c['zone'])}"
                + (f" ({esc(c['zone_src'])})" if c.get("zone_src") else ""),
                f"Valeur hors droits (HD, net vendeur) = {fmtE(cap['revenu_net'])} / {cap['taux'] * 100:.2f}% = {fmtE(cap['valeur'])}"]
        mc = next((m for m in c["methodes"] if m["id"] == "capitalisation"), None)
        if mc and mc.get("ecart_comparaison") is not None:
            capd.append(("Méthode de contrôle, sans poids. " if not mc["poids"] else f"Poids retenu : {round(mc['poids'] * 100)} %. ")
                        + f"Écart de {'+' if mc['ecart_comparaison'] >= 0 else ''}{virgule(mc['ecart_comparaison'] * 100)} % avec la comparaison")
    autres = []
    if c.get("cout"):
        autres.append({"titre": "Méthode par le coût de remplacement (sol + construction)",
                       "intro": "Valeur = terrain + coût de reconstruction à neuf − vétusté (Charte III-2.7). Chiffres fournis par l'expert.",
                       "detail": [esc(x) for x in c["cout"]["detail"]], "valeur_libelle": "Valeur sol + construction",
                       "valeur": fmtE(c["cout"]["valeur"])})
    if c.get("flux"):
        autres.append({"titre": "Actualisation des flux",
                       "intro": "Revenus nets projetés sur la durée de détention, puis revente au taux de sortie, frais de cession déduits ; "
                                "le tout actualisé au taux exigé (Charte III-2.3). Hypothèses fournies par l'expert.",
                       "detail": [esc(x) for x in c["flux"]["lignes"]], "valeur_libelle": "Valeur par actualisation des flux",
                       "valeur": fmtE(round(c["flux"]["valeur"]))})
    pc_ = c.get("piece")
    piece = None
    if pc_:
        plan = []
        if pc_["retenues"] is None:
            plan.append("Aucun plan coté n'a été lu : le décompte reprend le nombre de pièces déclaré, sans vérification des surfaces ni des exclusions.")
        else:
            plan.append("Pièces principales retenues : " + ", ".join(f"{x.get('nom')} ({virgule(x['m2'])} m²)" if x.get("m2") else str(x.get("nom")) for x in pc_["retenues"]))
        piece = {"plan": plan, "ref": pc_["ref"], "nb": pc_["nb"], "prix_m2": fmt(round(c["v_comp"] / surf)),
                 "par_piece": fmtE(pc_["par_piece"]), "valeur": fmtE(pc_["valeur"]), "surface": fmtE(round(c["v_comp"])),
                 "lecture": pc_["lecture"]}
    aj = []
    for l in res["lignes_bareme"]:
        if l["coef"] != 1:
            net = round((l["coef"] - 1) * 100)
            aj.append([esc(l["libelle"]), "Donnée objective", f"{'+' if net > 0 else ''}{net}%",
                       ("+" if net > 0 else "−") + fmtE(abs(round(brute * (l["coef"] - 1)))),
                       esc(f"{l['option_libelle']} : {l['justification']} Source : {l['source']}.")])
    nc = []
    for l in c["l_dec"]:
        if l.get("total") or not l["retenue"]:
            continue
        net = round(l["retenue"] * 100)
        ajust = f"{'+' if net > 0 else ''}{net}%"
        if l.get("non_cumul") and l["saisie"] is not None and l["saisie"] != l["retenue"]:
            b_ = round(l["saisie"] * 100)
            ajust += f" <span style=\"color:#5b6068;\">(brut {'+' if b_ > 0 else ''}{b_}%, corrélé)</span>"
            nc.append(f"{l['item']} {virgule(l['saisie'] * 100, 0)} %→{virgule(l['retenue'] * 100, 0)} %")
        aj.append([esc(l["item"]), "Appréciation expert" if l.get("forcee", True) else "Donnée objective", ajust, ("+" if net > 0 else "−") + fmtE(abs(round(brute * l["retenue"]))),
                   esc(l["justification"])])
    prof = {"libre": "libre", "loue_marche": "loué au prix du marché", "loue_sous_marche": "loué sous le marché",
            "loue_tres_sous_marche": "loué très sous le marché"}.get(c["profil"], c["profil"])
    div = None
    if c.get("divergence") and c["divergence"] > c["pond"]["divergence"]:
        div = f"La comparaison et la capitalisation divergent de {c['divergence']:.0%} : la valeur s'appuie en priorité sur la méthode la mieux étayée."
    nomc = {"comparaison": "Comparaison", "capitalisation": "Capitalisation", "cout": "Coût remplacement", "dcf": "Actualisation des flux"}
    S["methodes"] = {"comparaison": {"detail": dc, "brute": fmtE(round(brute))},
                     "capitalisation": {"detail": capd, "valeur": fmtE(cap["valeur"]) if cap else None},
                     "autres": autres, "piece": piece, "ajustements": aj,
                     "non_cumul": ("Non-cumul appliqué (clusters corrélés) : " + " ; ".join(nc)
                                   + ". Le plus sévère par cluster à 100 %, les suivants amortis (50 / 30 %).") if nc else None,
                     "profil": prof,
                     "ponderation": [[nomc.get(m["id"], m["nom"]), fmtE(round(m["valeur"])), round(m["poids"] * 100)]
                                     for m in c["methodes"] if m["poids"]],
                     "divergence": div, "droit": droit,
                     "note_juridique": esc(c["droit_txt"]) if c.get("droit_txt") else None,
                     "deductions": fmtE(res["travaux"]) if res.get("travaux") else None}

    if am:
        ra = am["resultat"]
        S["methodes"]["comparaison"] = {"detail": list(ra.get("detailComp") or []), "brute": fmtE(round(brute))}
        S["methodes"]["capitalisation"] = {"detail": list(ra.get("detailCap") or []) if ra.get("capitalisation") else [],
                                           "valeur": fmtE(round(ra["capitalisation"])) if ra.get("capitalisation") else None}

    # Appréciation : ajustements réellement appliqués
    plus, moins = [], []
    ap_ = dos.get("appreciation") or {}
    plus += [[esc(x), None] for x in ap_.get("atouts") or []]
    moins += [[esc(x), None] for x in ap_.get("faiblesses") or []]
    for l in res["lignes_bareme"]:
        if l["coef"] != 1:
            p = round((l["coef"] - 1) * 100)
            (plus if p > 0 else moins).append([f"{l['libelle']} : {l['option_libelle']}", f"{'+' if p > 0 else ''}{p} %"])
    for l in c["l_dec"]:
        if not l.get("total") and l["retenue"]:
            p = round(l["retenue"] * 100)
            (plus if p > 0 else moins).append([f"{l['item']} : {l['justification']}", f"{'+' if p > 0 else ''}{p} %"])
    S["appreciation"] = {"plus": plus, "moins": moins}

    vg = c.get("vg")
    vgl = []
    if vg:
        vgl = [["Valeur libre", fmtE(vg["valeur_libre"])]]
        if vg["mode"] == "occupe":
            vgl += [["Droit d'usage et d'habitation réservé", fmtE(vg["duh"])], ["Valeur occupée", fmtE(vg["valeur_occupee"])]]
        vgl += [["Bouquet", fmtE(vg["bouquet"])],
                ["Rente viagère", f"{fmtE(vg['rente_mensuelle'])} par mois ({fmtE(vg['rente_annuelle'])} par an)"]]
    S["conclusion"] = {"methode_html": methode_retenue(c["methodes"], nb, loue, c["atyp"]), "valeur_terme": terme,
                       "valeur": fmtE(valeur), "en_lettres": nombre_en_lettres(valeur),
                       "prix_m2": f"{fmt(round(valeur / surf))} €/m²", "bas": fmtE(bas), "haut": fmtE(haut),
                       "vente_forcee": f"{fmtE(round(valeur * 0.8))} — {fmtE(round(valeur * 0.9))}",
                       "viager": vgl, "situations": situations(valeur)}

    # Réserves : celles que le dossier déclenche, puis les limites de responsabilité de la norme
    resp = [r for r in norme["responsabilite"] if not (mission.get("visite") == "complete" and r.startswith("En l'absence de visite"))]
    cond = [esc(r) for r in c["reserves"] if r not in resp and not r.startswith("Les pièces suivantes n'ont pas été communiquées")]
    S["hypotheses_reserves"] = {"conditionnelles": cond, "documents_html": doc_html, "hypotheses": hyp,
                                "hypotheses_titre": norme["hypothesesLabel"], "limitations": lim, "responsabilite": resp}

    S["attestation_independance"] = {"certif": c["certif"], "independance": c["independance"],
                                     "visiteur": mission.get("visiteur"), "visite": vis in ("interieure", "partielle", "exterieure"),
                                     "date_visite": date_longue(mission["date_visite"]) if mission.get("date_visite") else None,
                                     "outils": "Moteur de calcul de l'application Expertisia (comparables DVF, méthodes de la Charte) ; "
                                               "aucune valeur proposée par une IA",
                                     "date": dt.date.today().strftime("%d/%m/%Y")}

    # Annexe : comparables retenus, prix indexés, écart à la médiane, pertinence
    pmi = [x.get("prix_m2_indexe", x["prix_m2"]) for x in comps]
    mdi = statistics.median(pmi) if pmi else 0
    av = []
    for x, pi in zip(comps, pmi):
        e = (pi - mdi) / mdi * 100 if mdi else 0
        av.append([x["date"], str(x.get("code_commune") or "—"), f"{fmt(x['distance_m'])} m" if x.get("distance_m") is not None else "—",
                   esc(str(x.get("adresse") or "—").split(",")[0]), f"{fmt(x['surface'])} m²", fmtE(x["prix"]), fmt(x["prix_m2"]), fmt(pi),
                   f"{'+' if e > 0 else ''}{virgule(e) if abs(e - round(e)) > 0.05 else round(e)} %",
                   f"{round(x['score'])}/100" if x.get("score") is not None else "—",
                   # Motif au format de l'appli : « <proximité>, pertinence NN/100 »
                   ", ".join(t for t in [str(x.get("motif") or "").split(",")[0].strip(),
                                         f"pertinence {round(x['score'])}/100" if x.get("score") is not None else ""] if t) or "—"])
    ec = res.get("ecartees") or []
    motifs = {}
    for x in ec:
        # Une catégorie par vente, celle du premier motif, comme l'appli
        # (« au-delà des 12 plus pertinentes (43), surface (40), €/m² (5), ancienneté (2) »).
        m0 = str(x.get("motif") or "autre").split(";")[0].strip()
        m = ("surface" if m0.startswith("surface") else "ancienneté" if m0.startswith("vente de plus")
             else "€/m²" if "prix au m²" in m0 else "pièces" if "pièces" in m0
             else f"au-delà des {nb} plus pertinentes" if "au-delà" in m0 else m0.split(" (")[0])
        motifs[m] = motifs.get(m, 0) + 1
    ext = []
    for e in c["extraits"]:
        ext.append({"titre": f"Extrait {e['n']} — {e['doc']}" + (f", page {e['page']}" if e.get("page") else ""),
                    "statut": e["statut"], "champs": "Justifie : " + ", ".join(e["champs"]), "citation": e.get("citation"),
                    "img": e.get("img")})
    S["annexes"] = {"intro": f"{nb} vente(s) retenue(s) sur {nb + len(ec)} examinée(s) — médiane des prix indexés retenus : "
                             f"{fmt(mdi)} €/m². Le prix indexé ramène chaque vente à la date de valeur au taux de tendance du "
                             "secteur ; l'écart se lit par rapport à cette médiane.",
                    "ventes": av,
                    "ecartees": (f"{len(ec)} vente(s) écartée(s), par motif : "
                                 + ", ".join(f"{m} ({n})" for m, n in sorted(motifs.items(), key=lambda t: -t[1]))
                                 + ". Les ventes écartées restent consultables dans comparables.json ; aucune n'a été supprimée.") if ec else None,
                    "extraits": ext}

    sources = ["DVF (DGFiP, Cerema)"]
    for k, lib in (("loyers_annonce", "DHUP"), ("taxe_fonciere", "DGFiP"), ("dpe", "ADEME"), ("population", "INSEE"),
                   ("vacance", "LOVAC")):
        if (pub.get(k) or {}).get("etat") == "ok":
            sources.append(lib)
    if env.get("risques"):
        sources.append("Géorisques")
    if env.get("urbanisme") is not None:
        sources.append("Géoportail de l'urbanisme")
    if cartes:
        sources.append("IGN")
    S["footer"] = {"date": dt.date.today().strftime("%d/%m/%Y"), "sources": ", ".join(sources)}

    S["sommaire"] = {}
    cles, romains = numeroter(set(S), forme)
    S["sommaire"]["entrees"] = [SOMMAIRE[k] for k in cles if k in SOMMAIRE]
    sections = []
    for k in cles:
        d = dict(S[k])
        d["cle"], d["romain"] = k, romains.get(k, "")
        sections.append(d)
    titre_doc = f"{S['cover']['titre']} — {adresse}"
    return {"gabarit": "expertisia", "forme": forme, "titre_document": titre_doc, "sections": sections}
