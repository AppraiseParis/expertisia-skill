#!/usr/bin/env python3
"""Expertise en valeur vénale d'un logement (appartement ou maison).

  python scripts/expertise.py dossier.json [--sortie sortie/]
      [--bareme bareme/bareme.yaml] [--mon-bareme bareme/mon-bareme.yaml]

Entrée : dossier.json (voir exemples/dossier-exemple.json). Sorties dans --sortie :
  comparables.json   ventes DVF retenues et écartées (réutilisées si on relance)
  resultat.json      tous les chiffres et le détail du calcul
  rapport.json       le contenu du rapport, à mettre en forme avec immo_commun.rapport

Les nombres sortent d'ici, jamais du modèle de langage : le modèle collecte, structure et rédige.
"""
import argparse
import datetime as dt
import json
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
RACINE = os.path.dirname(ICI)

import yaml  # noqa: E402

from immo_commun import bareme as B  # noqa: E402
from immo_commun import comparaison as C  # noqa: E402
from immo_commun import dvf as D  # noqa: E402
from immo_commun.rapport import euros, nombre, pct  # noqa: E402

FISCALES = {"succession", "donation", "ifi", "fiscale"}


def _y(nom):
    with open(os.path.join(RACINE, "bareme", nom), encoding="utf-8") as f:
        return yaml.safe_load(f)


# ── décotes de l'expert ─────────────────────────────────────────────────────
def decotes(saisies, cfg):
    """Applique les curseurs saisis : bornes, justification obligatoire, non-cumul, plafonds de famille."""
    lignes, erreurs = [], []
    nc = cfg["non_cumul"]
    for fam_id, fam in cfg["familles"].items():
        vals = {}
        for it, d in fam["items"].items():
            s = saisies.get(it)
            if s is None:
                continue
            v = s["valeur"] if isinstance(s, dict) else s
            j = s.get("justification", "") if isinstance(s, dict) else ""
            if not v:
                continue
            if not (d["min"] <= v <= d["max"]):
                erreurs.append(f"{d['libelle']} : {v:+.0%} hors de [{d['min']:+.0%} ; {d['max']:+.0%}]")
                continue
            if not j.strip():
                erreurs.append(f"{d['libelle']} : justification obligatoire pour une décote ou surcote non nulle")
                continue
            vals[it] = (v, j)
        # non-cumul dégressif dans les clusters corrélés
        effectifs = {it: v for it, (v, _) in vals.items()}
        for cl in nc["clusters"]:
            membres = sorted([it for it in cl if it in vals and vals[it][0] < 0], key=lambda i: vals[i][0])
            for rang, it in enumerate(membres):
                f = nc["facteurs"][min(rang, len(nc["facteurs"]) - 1)]
                effectifs[it] = vals[it][0] * f
        total_neg = sum(v for v in effectifs.values() if v < 0)
        total_pos = sum(v for v in effectifs.values() if v > 0)
        plaf_txt = None
        if fam.get("plafond") is not None and total_neg < fam["plafond"]:
            plaf_txt = f"décotes plafonnées à {fam['plafond']:+.0%} (somme saisie {total_neg:+.1%})"
            total_neg = fam["plafond"]
        if fam.get("plafond_surcote") is not None and total_pos > fam["plafond_surcote"]:
            total_pos = fam["plafond_surcote"]
        for it, (v, j) in vals.items():
            lignes.append({"famille": fam["libelle"], "item": fam["items"][it]["libelle"], "saisie": v,
                           "retenue": round(effectifs[it], 4), "justification": j,
                           "non_cumul": round(effectifs[it], 4) != v})
        if vals:
            lignes.append({"famille": fam["libelle"], "item": "Total de la famille", "saisie": None,
                           "retenue": round(total_neg + total_pos, 4), "justification": plaf_txt or "", "total": True})
    total = 1.0
    for l in lignes:
        if l.get("total"):
            total *= 1 + l["retenue"]
    return round(total, 4), lignes, erreurs


# ── démembrement ────────────────────────────────────────────────────────────
def ratio_droit(droit, demb):
    t = (droit or {}).get("type", "pleine_propriete")
    if t == "pleine_propriete":
        return 1.0, None
    if t in ("usufruit_viager", "nue_propriete"):
        age = droit.get("age_usufruitier")
        if age is None:
            raise ValueError("Démembrement : âge de l'usufruitier requis")
        u = next(p for a, p in demb["usufruit_viager"] if age < a)
    elif t in ("usufruit_temporaire", "nue_propriete_temporaire"):
        n = droit.get("duree_annees")
        if not n:
            raise ValueError("Usufruit temporaire : durée requise")
        periodes = -(-int(n) // 10)
        u = demb["usufruit_temporaire"]["par_periode_de_10_ans"] * periodes
        if droit.get("age_usufruitier") is not None:
            u = min(u, next(p for a, p in demb["usufruit_viager"] if droit["age_usufruitier"] < a))
    else:
        raise ValueError(f"Droit inconnu : {t}")
    r = u if t.startswith("usufruit") else 1 - u
    lib = {"usufruit_viager": "Usufruit viager", "nue_propriete": "Nue-propriété",
           "usufruit_temporaire": "Usufruit temporaire", "nue_propriete_temporaire": "Nue-propriété (usufruit temporaire)"}[t]
    return r, f"{lib} : {r:.0%} de la pleine propriété ({demb['source']})"


def fiabilite(res, mission, sources):
    pts, det = 40, []
    n = res["stats"]["n"]
    if n >= 15: pts += 20; det.append(f"+20 : {n} ventes comparables")
    elif n >= 8: pts += 12; det.append(f"+12 : {n} ventes comparables")
    else: pts += 4; det.append(f"+4 : seulement {n} ventes comparables")
    d = res.get("dispersion")
    if d is not None and d < 0.20: pts += 10; det.append(f"+10 : ventes homogènes (écart interquartile {d:.0%} de la médiane)")
    elif d is not None: det.append(f"+0 : ventes dispersées (écart interquartile {d:.0%})")
    if (res.get("rayon_m") or 9999) <= 500: pts += 10; det.append(f"+10 : ventes à moins de {res['rayon_m']} m")
    else: det.append(f"+0 : rayon élargi à {res.get('rayon_m')} m")
    if mission.get("visite") == "complete": pts += 15; det.append("+15 : visite intérieure complète")
    else: det.append("+0 : pas de visite intérieure complète")
    if sources:
        ok = sum(1 for s in sources.values() if s.get("verifiee"))
        p = round(5 * ok / len(sources)); pts += p
        det.append(f"+{p} : {ok}/{len(sources)} valeurs lues avec citation retrouvée dans la pièce")
    return min(100, pts), det


def main(argv=None):
    ap = argparse.ArgumentParser(description="Expertise en valeur vénale")
    ap.add_argument("dossier")
    ap.add_argument("--sortie", default="sortie")
    ap.add_argument("--bareme", default=os.path.join(RACINE, "bareme", "bareme.yaml"))
    ap.add_argument("--mon-bareme", help="barème personnel, fusionné par-dessus")
    a = ap.parse_args(argv)
    os.makedirs(a.sortie, exist_ok=True)
    with open(a.dossier, encoding="utf-8") as f:
        dos = json.load(f)
    b = B.charger(a.bareme)
    perso = a.mon_bareme or (os.path.exists(os.path.join(RACINE, "bareme", "mon-bareme.yaml"))
                             and os.path.join(RACINE, "bareme", "mon-bareme.yaml"))
    if perso:
        with open(perso, encoding="utf-8") as f:
            b = B.fusionner(b, yaml.safe_load(f) or {})
        err = B.verifier(b)
        if err:
            sys.exit("Barème personnel invalide :\n- " + "\n- ".join(err))
    cfg_dec, demb, normes = _y("decotes.yaml"), _y("demembrement.yaml"), _y("normes.yaml")["normes"]
    mission, bien = dos.get("mission", {}), dos["bien"]
    date_valeur = mission.get("date_valeur") or dt.date.today().isoformat()
    fiscale = mission.get("finalite") in FISCALES
    dv_fr = dt.date.fromisoformat(date_valeur).strftime("%d/%m/%Y")
    norme = normes.get(mission.get("norme", "charte_fr"), normes["charte_fr"])

    # Comparables : fichier fourni, sinon DVF en ligne
    cf = dos.get("comparables_fichier") or os.path.join(a.sortie, "comparables.json")
    if bien.get("lat") is None or not bien.get("code_commune"):
        from immo_commun.geocode import geocoder
        g = geocoder(bien["adresse"])
        if not g:
            sys.exit("Adresse introuvable : précisez-la ou donnez lat/lon/code_commune.")
        bien.update(lat=g["lat"], lon=g["lon"], code_commune=g["code_commune"], adresse_normalisee=g["label"])
    if os.path.exists(cf):
        with open(cf, encoding="utf-8") as f:
            comps = json.load(f)
    else:
        an = int(date_valeur[:4])
        crit = dict(surface=bien["surface"], pieces=bien.get("pieces"), date_valeur=date_valeur,
                    anterieures_seulement=fiscale)
        fichiers = dos.get("dvf_fichiers") or dos.get("dvf_csv")
        if fichiers:  # lignes déjà obtenues (MCP data.gouv.fr) : pas d'appel réseau
            comps = D.comparables(D.lire(fichiers), bien.get("type", "appartement"), bien["lat"], bien["lon"],
                                  dos.get("rayon", 500), **crit)
        else:  # API tabulaire data.gouv.fr, carré autour du bien
            comps = D.rechercher(bien.get("type", "appartement"), bien["lat"], bien["lon"],
                                 range(an - 4, an + 1), dos.get("rayon", 500), **crit)
        with open(cf, "w", encoding="utf-8") as f:
            json.dump(comps, f, ensure_ascii=False, indent=1)

    res = C.evaluer(bien, comps, b, date_valeur)
    P = b["parametres"]
    forf = sum(f["valeur"] for f in res["forfaits"])
    corps = res["valeur"] - forf + res["travaux"]

    # Décotes de l'expert (curseurs)
    k_dec, l_dec, err = decotes(dos.get("decotes") or {}, cfg_dec)
    if err:
        sys.exit("Décotes refusées :\n- " + "\n- ".join(err))
    v_comp = corps * k_dec + forf - res["travaux"]

    # Occupation et capitalisation
    pond = cfg_dec["ponderation"]
    loue = bien.get("occupation") == "loue"
    zone = res["zone"]
    taux = P["taux_capitalisation"]["valeur"][zone]
    dpe = (bien.get("dpe") or "").upper()
    taux += 0.008 if dpe in ("F", "G") else (-0.003 if dpe in ("A", "B") else 0)
    taux = bien.get("taux_capitalisation") or taux
    loyer_marche = (bien.get("loyer_marche_m2_mensuel") or 0) * bien["surface"] * 12
    loyer = bien.get("loyer_annuel_hc") if loue else None
    revenu = loyer or loyer_marche
    cap = None
    if revenu:
        net = revenu * (1 - pond["charges_non_recuperables"])
        cap = {"loyer_annuel": round(revenu), "revenu_net": round(net), "taux": round(taux, 4),
               "valeur": round(net / taux), "base": "loyer en place" if loyer else "loyer de marché fourni par l'expert"}
    profil = "libre"
    if loue:
        v_comp *= 1 - P["occupation_decote"]["valeur"]
        if loyer and loyer_marche:
            r = loyer / loyer_marche
            profil = ("loue_tres_sous_marche" if r < pond["seuil_tres_sous_marche"] else
                      "loue_sous_marche" if r < pond["seuil_sous_marche"] else "loue_marche")
        else:
            profil = "loue_marche"
    poids = dos.get("ponderation") or {k: pond[profil][k] for k in ("comparaison", "capitalisation")}
    if not cap:
        poids = {"comparaison": 1.0, "capitalisation": 0.0}
    v = v_comp * poids["comparaison"] + (cap["valeur"] if cap else 0) * poids["capitalisation"]
    divergence = abs(cap["valeur"] - v_comp) / v_comp if cap else None
    r_droit, droit_txt = ratio_droit(dos.get("droit"), demb)
    v_pp = v
    v *= r_droit
    atyp = bool(bien.get("atypique"))
    ecart = P["fourchette"]["valeur"]["atypique" if atyp else "courant"]
    valeur = C.arrondi(v)
    bas, haut = C.fourchette(valeur, ecart)
    srcs = dos.get("sources") or {}
    score, score_det = fiabilite(res, mission, srcs)

    resultat = {"valeur_retenue": valeur, "fourchette": [bas, haut], "valeur_pleine_propriete": C.arrondi(v_pp),
                "valeur_comparaison": round(v_comp), "capitalisation": cap, "ponderation": poids, "profil": profil,
                "divergence": divergence, "coef_decotes": k_dec, "decotes": l_dec, "ratio_droit": r_droit,
                "fiabilite": score, "fiabilite_detail": score_det, **{k: res[k] for k in res if k not in ("comparables",)}}
    with open(os.path.join(a.sortie, "resultat.json"), "w", encoding="utf-8") as f:
        json.dump(resultat, f, ensure_ascii=False, indent=1)

    # ── rapport ─────────────────────────────────────────────────────────────
    reserves = [r for r in norme["responsabilite"]
                if not (mission.get("visite") == "complete" and r.startswith("En l'absence de visite"))]
    if mission.get("visite") != "complete":
        reserves.append("Le bien n'a pas fait l'objet d'une visite intérieure complète : la valeur est donnée sous réserve de son état réel.")
    if comps.get("elargi"):
        reserves.append(f"Faute de ventes suffisantes à proximité, le rayon de recherche a été élargi à {res['rayon_m']} m.")
    if fiscale:
        reserves.append("Finalité fiscale : seules les ventes antérieures à la date de valeur ont été retenues "
                        "(Cass. com. 29/11/1994 n° 92-21898 ; 18/12/2007 n° 06-18879).")
    if atyp:
        reserves.append(f"Bien atypique, sans comparable strict : la fourchette est élargie à ± {ecart:.0%}.")
    if divergence and divergence > pond["divergence"]:
        reserves.append(f"La comparaison et la capitalisation divergent de {divergence:.0%} : la valeur s'appuie en priorité sur la méthode la mieux étayée.")
    nv = [k for k, s in srcs.items() if not s.get("verifiee")]
    if nv:
        reserves.append(f"{len(nv)} information(s) lue(s) dans les pièces n'ont pas pu être rapprochées mot pour mot de leur source "
                        f"({', '.join(nv)}) : elles sont signalées « non vérifiées » en annexe.")
    if droit_txt:
        reserves.append(droit_txt + ("." if fiscale else ". Barème fiscal retenu à défaut d'approche économique ; pour une finalité non fiscale, le marché peut s'en écarter."))

    lib_type = {"appartement": "Appartement", "maison": "Maison"}.get(bien.get("type"), "Logement")
    desig = [["Adresse", bien.get("adresse_normalisee") or bien.get("adresse", "")], ["Nature", lib_type],
             ["Surface habitable", f"{nombre(bien['surface'], 2)} m²"], ["Pièces principales", str(bien.get("pieces") or "—")]]
    if bien.get("type") != "maison" and bien.get("etage") is not None:
        desig.append(["Étage", f"{bien['etage']} / {bien.get('etages_total') or '?'} — {'avec' if bien.get('ascenseur') else 'sans'} ascenseur"])
    for k, lib in (("etat", "État"), ("dpe", "DPE"), ("terrain", "Terrain (m²)"), ("annee_construction", "Année de construction")):
        if bien.get(k):
            desig.append([lib, str(bien[k])])
    if res["annexes"]:
        desig.append(["Annexes", ", ".join(f"{x['libelle']} {nombre(x['surface'], 1)} m²" for x in res["annexes"])])
    if res["forfaits"]:
        desig.append(["Dépendances", ", ".join(x["libelle"] for x in res["forfaits"])])
    desig.append(["Occupation", "Loué" + (f" ({euros(loyer)}/an HC)" if loyer else "") if loue else "Libre"])

    st = res["stats"]
    meth = [f"Méthode principale : comparaison directe avec {st['n']} ventes de logements comparables "
            f"(DVF, rayon {res['rayon_m']} m, surfaces ± 30 %), ramenées à la date de valeur."]
    if cap:
        meth.append(f"Méthode de contrôle : capitalisation du revenu ({cap['base']}). Poids retenus : comparaison "
                    f"{poids['comparaison']:.0%}, capitalisation {poids['capitalisation']:.0%}."
                    + (" Bien libre : capitaliser un loyer théorique ne donnerait qu'une valeur occupée, la capitalisation reste un contrôle." if profil == "libre" else ""))
    meth.append(f"Zone de marché : {zone} ({res['zone_source']}).")

    calc = [["Médiane des ventes (indexée)", f"{nombre(res['prix_m2_base'])} €/m²"],
            ["Coefficient du barème", f"× {res['coef_global']:.4f}".replace(".", ",")],
            ["Prix au m² ajusté", f"{nombre(res['prix_m2_ajuste'])} €/m²"],
            ["Surface pondérée", f"{nombre(res['surface_ponderee'], 2)} m²"]]
    for x in res["forfaits"]:
        calc.append([x["libelle"], euros(x["valeur"])])
    if res["travaux"]:
        calc.append(["Travaux déduits", "−" + euros(res["travaux"])])
    if k_dec != 1:
        calc.append(["Décotes de l'expert", pct(k_dec - 1)])
    if loue:
        calc.append(["Décote d'occupation", pct(-P["occupation_decote"]["valeur"])])
    calc.append(["Valeur par comparaison", euros(round(v_comp))])
    if cap:
        calc.append(["Valeur par capitalisation", f"{euros(cap['valeur'])} ({euros(cap['revenu_net'])} nets / {pct(cap['taux'], 2, False)})"])
    if r_droit != 1:
        calc += [["Valeur en pleine propriété", euros(C.arrondi(v_pp))], ["Ratio du droit évalué", pct(r_droit, 0, False)]]

    secs = {
        "synthese": {"titre": "Synthèse", "blocs": [{"type": "cles", "paires": [
            ["Bien", f"{lib_type}, {nombre(bien['surface'], 2)} m², {bien.get('adresse_normalisee') or bien.get('adresse', '')}"],
            [norme["valeurTerme"], euros(valeur)], ["Fourchette", f"{euros(bas)} à {euros(haut)}"],
            ["Date de valeur", dv_fr], ["Indice de fiabilité", f"{score}/100"]]}]},
        "mission": {"titre": "Mission", "blocs": [{"type": "cles", "paires": [x for x in [
            ["Mandant", mission.get("mandant")], ["Finalité", mission.get("finalite")],
            ["Référentiel", norme["organisme"]], ["Visite", {"complete": "Visite intérieure complète", "exterieure": "Visite extérieure",
                                                             "sans": "Sans visite (sur pièces)"}.get(mission.get("visite"), "—")],
            ["Date de visite", mission.get("date_visite")]] if x[1]]},
            {"type": "texte", "texte": f"<b>{norme['valeurTerme']}</b> — {norme['valeurDef']}"}]},
        "designation": {"titre": "Désignation du bien", "blocs": [{"type": "cles", "paires": desig}]},
        "methodologie": {"titre": "Méthodologie", "blocs": [{"type": "texte", "texte": t} for t in meth]},
        "marche": {"titre": "Ventes de comparaison", "blocs": [
            {"type": "texte", "texte": " ".join(res["detail"][:2])}, C.tableau_comparables(res["comparables"])]
            + ([{"type": "tableau", "colonnes": ["Date", "Adresse", "€/m²", "Motif d'exclusion"],
                 "lignes": [[e["date"], e["adresse"][:45], nombre(e["prix_m2"]), e["motif"]] for e in res["ecartees"][:10]],
                 "largeurs": [0.12, 0.38, 0.1, 0.4],
                 "note": f"{len(res['ecartees'])} vente(s) écartée(s) — montrées pour que rien ne disparaisse sans explication."}]
               if res["ecartees"] else [])},
        "ajustements": {"titre": "Ajustements du barème", "blocs": [C.tableau_bareme(res["lignes_bareme"])]
                        + ([{"type": "tableau", "colonnes": ["Annexe", "m²", "Coef.", "m² pondérés", "Justification"],
                             "lignes": [[x["libelle"], nombre(x["surface"], 1), nombre(x["coef"], 2), nombre(x["surface_ponderee"], 2), x["justification"]]
                                        for x in res["annexes"]], "largeurs": [0.22, 0.08, 0.08, 0.12, 0.5]}] if res["annexes"] else [])},
        "decotes": {"titre": "Décotes et surcotes d'appréciation", "blocs": [
            {"type": "tableau", "colonnes": ["Famille", "Ajustement", "Saisi", "Retenu", "Justification"],
             "lignes": [[l["famille"], l["item"], pct(l["saisie"]) if l["saisie"] is not None else "", pct(l["retenue"]),
                         l["justification"] + (" — non-cumul avec un ajustement corrélé" if l.get("non_cumul") else "")] for l in l_dec],
             "largeurs": [0.15, 0.2, 0.09, 0.09, 0.47]}] if l_dec else [
            {"type": "texte", "texte": "Aucune décote ni surcote d'appréciation n'a été retenue."}]},
        "calcul": {"titre": "Calcul de la valeur", "blocs": [{"type": "cles", "paires": calc}]},
        "conclusion": {"titre": "Conclusion", "blocs": [{"type": "texte", "texte":
            f"Au {dv_fr}, nous estimons la {norme['valeurTerme'].lower()} du bien à <b>{euros(valeur)}</b>, "
            f"dans une fourchette de {euros(bas)} à {euros(haut)}. {norme['expressionValeur']}"},
            {"type": "texte", "texte": norme["conformite"]}]},
        "reserves": {"titre": norme["hypothesesLabel"], "blocs": [{"type": "liste", "elements": reserves}]},
        "fiabilite": {"titre": "Indice de fiabilité", "blocs": [{"type": "liste", "elements": score_det}]},
    }
    if srcs:
        secs["sources"] = {"titre": "Traçabilité des informations lues", "blocs": [{"type": "tableau",
            "colonnes": ["Information", "Pièce", "Page", "Citation", "Statut"],
            "lignes": [[k, s.get("doc", ""), str(s.get("page", "")), f"« {s.get('citation', '')} »",
                        s.get("statut") or ("vérifiée" if s.get("verifiee") else "non vérifiée")] for k, s in srcs.items()],
            "largeurs": [0.16, 0.2, 0.06, 0.43, 0.15]}]}
    rapport = {"titre": dos.get("titre") or "Rapport d'expertise en valeur vénale",
               "sous_titre": bien.get("adresse_normalisee") or bien.get("adresse"),
               "reference": mission.get("reference"), "date": dt.date.today().strftime("%d/%m/%Y"),
               "valeur": {"libelle": f"{norme['valeurTerme']} au {dv_fr}", "retenue": valeur, "bas": bas, "haut": haut,
                          "prix_m2": round(valeur / bien["surface"]), "mention": norme["expressionValeur"]},
               "sections": secs}
    with open(os.path.join(a.sortie, "rapport.json"), "w", encoding="utf-8") as f:
        json.dump(rapport, f, ensure_ascii=False, indent=1)
    print(f"Valeur retenue : {euros(valeur)} (fourchette {euros(bas)} – {euros(haut)}), "
          f"{st['n']} comparables, fiabilité {score}/100 → {a.sortie}/rapport.json")


if __name__ == "__main__":
    main()
