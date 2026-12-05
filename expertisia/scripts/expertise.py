#!/usr/bin/env python3
"""Expertise en valeur vénale d'un logement (appartement ou maison).

  python scripts/expertise.py dossier.json [--sortie sortie/]
      [--bareme bareme/bareme.yaml] [--mon-bareme bareme/mon-bareme.yaml]

Entrée : dossier.json (voir exemples/dossier-exemple.json). Sorties dans --sortie :
  comparables.json   ventes DVF retenues et écartées (réutilisées si on relance)
  extraits/          vignettes des extraits justificatifs (pièce, page, zone surlignée)
  carte-*.png        plan de situation et carte des comparables (fond Plan IGN, sans clé)
  resultat.json      tous les chiffres et le détail du calcul
  rapport.json       le contenu du rapport, à mettre en forme avec immo_commun.rapport

Les nombres sortent d'ici, jamais du modèle de langage : le modèle collecte, structure et rédige.
"""
import argparse
import datetime as dt
import json
import os
import statistics
import sys
import types

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
RACINE = os.path.dirname(ICI)

import yaml  # noqa: E402

from immo_commun import bareme as B  # noqa: E402
from immo_commun import comparaison as C  # noqa: E402
from immo_commun import dvf as D  # noqa: E402
from immo_commun import marche as M  # noqa: E402
from immo_commun import donnees as DP  # noqa: E402
from immo_commun import types_bien as TB  # noqa: E402
import app_rapport as APP  # noqa: E402
import dcf as DCF  # noqa: E402
import moteurs as MOT  # noqa: E402
from moteurs import immeuble as M_IMMEUBLE  # noqa: E402
from moteurs import bureaux as M_BUREAUX  # noqa: E402
from moteurs import commerce as M_COMMERCE  # noqa: E402
from moteurs import exception as M_EXCEPTION  # noqa: E402
from moteurs import exploitation as M_EXPL  # noqa: E402
from moteurs import rural as M_RURAL  # noqa: E402
from moteurs import terrain as M_TERRAIN  # noqa: E402
from moteurs import viager as M_VIAGER  # noqa: E402
from immo_commun import selection as S  # noqa: E402
from immo_commun.rapport import euros, nombre, pct  # noqa: E402
from moteur_app import pont as PONT  # noqa: E402
from moteur_app import rapport as RAPP  # noqa: E402

FISCALES = {"succession", "donation", "ifi", "fiscale"}


def _y(nom):
    with open(os.path.join(RACINE, "bareme", nom), encoding="utf-8") as f:
        return yaml.safe_load(f)


# ── loyer capitalisé pour un bien libre ──────────────────────────────────
def loyer_libre(bien, pub, regle):
    """Loyer de marché (€/m²/mois) capitalisé pour un bien libre, et sa source écrite au rapport.
    Ordre : saisie de l'expert, loyer de référence de l'encadrement, loyer d'annonce DHUP. Jamais l'IA."""
    if bien.get("loyer_marche_m2_mensuel"):
        return float(bien["loyer_marche_m2_mensuel"]), "loyer de marché saisi par l'expert", "expert"
    enc = pub.get("encadrement") or {}
    if enc.get("etat") == "ok" and enc.get("valeur"):
        d = enc.get("detail") or {}
        majore = (regle or {}).get("encadrement") == "majore"
        m2 = d.get("plafond") if majore else d.get("reference")
        if m2:
            precis = ", ".join(x for x in (d.get("quartier"), f"{d['pieces']} pièce(s)" if d.get("pieces") else None,
                                            f"époque {d['epoque']}" if d.get("epoque") else None,
                                            "meublé" if d.get("meuble") else "non meublé") if x)
            lib = "loyer de référence majoré" if majore else "loyer de référence"
            return float(m2), f"{lib} de l'encadrement, {enc.get('millesime')} ({precis}) ; source : {enc.get('source')}", "encadrement"
    la = pub.get("loyers_annonce") or {}
    if la.get("etat") == "ok" and la.get("valeur"):
        d = la.get("detail") or {}
        return (float(la["valeur"]), f"loyer d'annonce moyen DHUP {la.get('millesime')} ({d.get('segment') or 'segment du bien'}, "
                f"charges comprises) ; source : {la.get('source')}", "dhup")
    return None, None, None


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


# Moteurs propres aux biens qui ne s'évaluent pas comme un logement (un lot de portage chacun).
MOTEURS = {"immeuble": M_IMMEUBLE, "terrain": M_TERRAIN, "commerce": M_COMMERCE, "bureaux": M_BUREAUX,
           "hotel": types.SimpleNamespace(calculer=M_EXPL.calculer_hotel),
           "exploitation": types.SimpleNamespace(calculer=M_EXPL.calculer_exploitation),
           "exception": M_EXCEPTION, "rural": M_RURAL}
TYPES = ("appartement", "maison") + tuple(MOTEURS) + ("viager",)  # types dont le moteur est porté
# Le viager n'a pas de moteur propre : c'est une couche posée sur la valeur libre d'un logement.
# Types où l'actualisation des flux peut être méthode principale (biens de rapport, lots suivants).
# Pour un logement, le DCF n'est qu'un recoupement sans poids.
TYPES_DCF_PRINCIPAL = ("immeuble",)


def _pieces_et_extraits(a, dos, srcs):
    base_dos = os.path.dirname(os.path.abspath(a.dossier))
    rep_pieces = os.path.join(base_dos, dos.get("pieces", "pieces"))
    extraits = []
    if srcs and not a.sans_extraits:
        try:
            from immo_commun import extraits as X
            extraits = X.produire(srcs, rep_pieces, os.path.join(a.sortie, "extraits"))
        except ImportError:
            print("[extraits] pypdfium2 ou Pillow manquant : pip install -r requirements.txt", file=sys.stderr)
    n_extrait = {}
    for e in extraits:
        for c in e["champs"]:
            n_extrait[c] = e["n"]
            if e["etat"] == "exact":
                s_ = srcs[c]
                if e.get("page") and s_.get("page") != e["page"]:
                    s_["statut"] = f"vérifiée (page corrigée, annoncée p. {s_.get('page')})"
                    s_["page"] = e["page"]
                s_["verifiee"] = True
    recues = sorted({s.get("doc") for s in srcs.values() if s.get("doc")}
                    | set(dos.get("pieces_recues") or [])
                    | ({f for f in os.listdir(rep_pieces) if not f.startswith(".")} if os.path.isdir(rep_pieces) else set()))
    return extraits, n_extrait, recues


def _annexes_tracabilite(secs, extraits, srcs, n_extrait):
    if extraits:
        bl = [{"type": "texte", "texte": "Chaque donnée reprise ci-dessous a été lue dans une pièce communiquée. L'extrait "
                                          "reproduit la zone d'où elle provient, surlignée, avec son contexte, pour qu'elle se "
                                          "contrôle sans rouvrir le dossier."}]
        for e in extraits:
            bl.append({"type": "extrait", "titre": f"Extrait {e['n']} — {e['doc']}" + (f", page {e['page']}" if e.get("page") else ""),
                       "sous_titre": f"Justifie : {', '.join(e['champs'])} — {e['statut']}",
                       "citation": e.get("citation"), "chemin": e.get("img")})
        secs["annexe_extraits"] = {"titre": "Annexe — Extraits justificatifs", "blocs": bl}
    if srcs:
        secs["sources"] = {"titre": "Annexe — Traçabilité des informations lues", "blocs": [{"type": "tableau",
            "colonnes": ["Information", "Pièce", "Page", "Citation", "Statut", "Extrait"],
            "lignes": [[k, s.get("doc", ""), str(s.get("page", "")), f"« {s.get('citation', '')} »",
                        s.get("statut") or ("vérifiée" if s.get("verifiee") else "non vérifiée"),
                        str(n_extrait.get(k, "—"))] for k, s in srcs.items()],
            "largeurs": [0.13, 0.19, 0.07, 0.38, 0.15, 0.08]}]}


CERTIF = ["Les faits exposés dans le présent rapport sont exacts à ma connaissance.",
          "Les analyses et conclusions n'engagent que l'expert soussigné et sont impartiales.",
          "L'expert n'a aucun intérêt dans le bien objet du présent rapport."]
INDEPENDANCE = ("L'évaluateur déclare avoir conduit la présente mission en toute indépendance et objectivité. Il atteste "
                "n'avoir aucun intérêt, présent ou futur, dans le bien évalué, ni de lien avec les parties susceptible "
                "d'affecter son impartialité. Sa rémunération n'est pas liée au résultat de l'évaluation.")


def _mission_paires(mission, norme, dv_fr, bien, dos):
    return [x for x in [
        ["Mandant", mission.get("mandant")], ["Finalité", mission.get("finalite")],
        ["Référentiel", norme["organisme"]], ["Visite", {"complete": "Visite intérieure complète", "exterieure": "Visite extérieure",
                                                         "partielle": "Visite partielle",
                                                         "sans": "Sans visite (sur pièces)"}.get(mission.get("visite"), "—")],
        ["Date de visite", mission.get("date_visite")], ["Date de valeur", dv_fr],
        ["Type de bien", TB.CATALOGUE.get(bien["type"], bien["type"])
         + (" (requalifié : " + " ; ".join(f"{h.get('de')} → {h.get('vers')}" + (f" le {h['date']}" if h.get("date") else "")
                                           for h in dos["type_historique"]) + ")" if dos.get("type_historique") else "")]] if x[1]]


def _reserves_communes(norme, mission, dos, manquantes, srcs):
    reserves = [r for r in norme["responsabilite"]
                if not (mission.get("visite") == "complete" and r.startswith("En l'absence de visite"))]
    if manquantes:
        reserves.insert(0, "Les pièces suivantes n'ont pas été communiquées et n'ont donc pu être vérifiées : "
                        + ", ".join(manquantes) + ". La valeur est établie sous réserve de leur contenu.")
    if mission.get("visite") != "complete":
        reserves.append("Le bien n'a pas fait l'objet d'une visite intérieure complète : la valeur est donnée sous réserve de son état réel.")
    if dos.get("type_historique"):
        der = dos["type_historique"][-1]
        reserves.append(f"Le type de bien a été requalifié en cours de mission ({der.get('de')} → {der.get('vers')}"
                        + (f", {der['motif']}" if der.get("motif") else "") + ") : les questions propres au nouveau type ont été reprises.")
    nv = [k for k, s in srcs.items() if not s.get("verifiee")]
    if nv:
        reserves.append(f"{len(nv)} information(s) lue(s) dans les pièces n'ont pas pu être rapprochées mot pour mot de leur source "
                        f"({', '.join(nv)}) : elles sont signalées « non vérifiées » en annexe.")
    return reserves


def evaluer_special(a, dos, mission, bien, norme, pub, dv_fr, fiscale, demb, date_valeur):
    """Biens évalués par un moteur propre (immeuble, terrain, murs…) : même trame de rapport, autres méthodes."""
    ctx = {"pub": pub, "fiscale": fiscale, "date_valeur": date_valeur}
    if bien["type"] == "terrain":  # ventes de terrains à bâtir du secteur (DVF), ou fichiers fournis
        fich = dos.get("terrains_fichiers")
        if fich or not a.hors_ligne:
            base_dos = os.path.dirname(os.path.abspath(a.dossier))
            ctx["terrains_dvf"] = M_TERRAIN.collecter(bien, date_valeur, [os.path.join(base_dos, x) for x in fich or []])
    try:
        r = MOTEURS[bien["type"]].calculer(dos, bien, ctx)
    except (MOT.Manque, DCF.HypotheseManquante) as e:
        sys.exit(f"Calcul arrêté : {e}.")
    droit = dos.get("droit") or {}
    if droit.get("type") == "bail_construction":
        r_droit, droit_txt = 1.0, None
    else:
        try:
            r_droit, droit_txt = ratio_droit(droit, demb)
        except ValueError as e:
            sys.exit(f"Droit évalué : {e}.")
    v_pp = r["valeur"]
    valeur, bas, haut = round(v_pp * r_droit), round(r["bas"] * r_droit), round(r["haut"] * r_droit)
    srcs = dos.get("sources") or {}
    extraits, n_extrait, recues = _pieces_et_extraits(a, dos, srcs)
    manquantes = list(dos.get("pieces_manquantes") or [])
    reserves = _reserves_communes(norme, mission, dos, manquantes, srcs) + r["reserves"]
    if r["flux"] and r["flux"]["alerte_horizon"]:
        reserves.append(r["flux"]["alerte_horizon"])
    if droit_txt:
        reserves.append(droit_txt + ("." if fiscale else ". Barème fiscal retenu à défaut d'approche économique ; pour une finalité non fiscale, le marché peut s'en écarter."))
    lib_type = TB.CATALOGUE[bien["type"]]
    adresse = bien.get("adresse_normalisee") or bien.get("adresse", "")
    desig = [["Adresse", adresse], ["Nature", lib_type]] + r["designation"]
    for k, lib in (("cadastre", "Références cadastrales"), ("annee_construction", "Année de construction"), ("etat", "État"),
                   ("dpe", "DPE"), ("diagnostics", "Diagnostics techniques"), ("servitudes", "Servitudes"),
                   ("procedures", "Procédures en cours")):
        if bien.get(k):
            desig.append([lib, str(bien[k])])
    principale = r["methodes"][0]
    blocs_meth = []
    for titre, lignes in r["detail"]:
        if lignes:
            blocs_meth += [{"type": "texte", "texte": f"<b>{titre}.</b>"}, {"type": "liste", "elements": lignes}]
    f_ = r["flux"]
    if f_:
        blocs_meth.append({"type": "tableau", "colonnes": ["Année", "Revenu brut", "Revenu net", "Valeur actualisée"],
                           "lignes": [[str(x["annee"]), euros(round(x["revenu_brut"])), euros(round(x["revenu_net"])),
                                       euros(round(x["actualise"]))] for x in f_["annuel"]]
                                     + [["Revente", "", euros(round(f_["revente"])), euros(round(f_["revente_actualisee"]))]],
                           "largeurs": [0.16, 0.28, 0.28, 0.28]})
    lignes_pond = [[m["nom"], euros(m["valeur"]), pct(m["poids"], 0, False),
                    euros(round(m["valeur"] * m["poids"])) if m["poids"] else "—",
                    "méthode principale" if m["poids"] else
                    f"contrôle sans poids ; écart {pct((m['valeur'] - principale['valeur']) / principale['valeur'], 1)} avec la méthode principale"]
                   for m in r["methodes"]]
    pond_blocs = [{"type": "texte", "texte": f"Profil : {r['profil']}."},
                  {"type": "tableau", "colonnes": ["Méthode", "Valeur", "Poids", "Contribution", "Rôle"], "lignes": lignes_pond,
                   "largeurs": [0.26, 0.15, 0.09, 0.15, 0.35]}]
    if r_droit != 1:
        pond_blocs.append({"type": "cles", "paires": [["Valeur en pleine propriété", euros(v_pp)],
                                                      ["Ratio du droit évalué", pct(r_droit, 0, False)], ["Valeur du droit", euros(valeur)]]})
    ap_ = dos.get("appreciation") or {}
    secs = {
        "synthese": {"titre": "Synthèse", "blocs": [{"type": "cles", "paires": [
            ["Bien", f"{lib_type}, {adresse}"], [norme["valeurTerme"], euros(valeur)], ["Fourchette", f"{euros(bas)} à {euros(haut)}"],
            ["Méthode", principale["nom"].lower()], ["Date de valeur", dv_fr], ["Indice de fiabilité", f"{r['fiabilite']}/100"]]}]},
        "mission": {"titre": "Mission", "blocs": [{"type": "cles", "paires": _mission_paires(mission, norme, dv_fr, bien, dos)},
                                                  {"type": "texte", "texte": f"<b>{norme['valeurTerme']}</b> — {norme['valeurDef']}"}]},
        "pieces": {"titre": "Pièces communiquées", "blocs": (
            [{"type": "liste", "elements": recues}] if recues else [{"type": "texte", "texte": "Aucune pièce justificative."}])
            + ([{"type": "texte", "texte": "<b>Non communiquées :</b> " + ", ".join(manquantes) + "."}] if manquantes else [])},
        "designation": {"titre": "Désignation et description du bien", "blocs": [{"type": "cles", "paires": desig}]},
        "situation_locative": {"titre": "Situation locative et charges", "blocs": [{"type": "cles", "paires": r["situation_locative"]}]},
        "methodologie": {"titre": "Méthodes d'évaluation", "blocs": blocs_meth},
        "ponderation": {"titre": "Synthèse des méthodes", "blocs": pond_blocs},
        "appreciation": {"titre": "Appréciation générale", "blocs": [
            {"type": "texte", "texte": "<b>Éléments de plus-value</b>"},
            {"type": "liste", "elements": ap_["atouts"]} if ap_.get("atouts") else {"type": "texte", "texte": "Aucun atout marquant relevé."},
            {"type": "texte", "texte": "<b>Éléments de moins-value</b>"},
            {"type": "liste", "elements": ap_["faiblesses"]} if ap_.get("faiblesses") else {"type": "texte", "texte": "Aucune faiblesse marquante relevée."}]},
        "conclusion": {"titre": "Conclusion", "blocs": [{"type": "texte", "texte":
            f"Au {dv_fr}, nous estimons la {norme['valeurTerme'].lower()} du bien à <b>{euros(valeur)}</b>, "
            f"dans une fourchette de {euros(bas)} à {euros(haut)}. {norme['expressionValeur']}"},
            {"type": "texte", "texte": norme["conformite"]}]},
        "reserves": {"titre": norme["hypothesesLabel"], "blocs": [{"type": "liste", "elements": reserves}]},
        "fiabilite": {"titre": "Indice de fiabilité", "blocs": [{"type": "liste", "elements": r["fiabilite_detail"]}]},
        "attestation": {"titre": "Certification et déclaration d'indépendance", "blocs": [
            {"type": "texte", "texte": "Je soussigné certifie que :"}, {"type": "liste", "elements": CERTIF},
            {"type": "texte", "texte": dos.get("independance") or INDEPENDANCE}]},
    }
    _annexes_tracabilite(secs, extraits, srcs, n_extrait)
    try:
        note = M.charger(M.chemin(a.dossier, a.sortie, dos.get("marche")))
    except ValueError as e:
        sys.exit(f"Étude de marché refusée : {e}")
    if note:
        secs["analyse_marche"] = M.rubrique(note, "expertisia")
    if pub:
        secs["donnees_publiques"] = DP.rubrique(pub)
    resultat = {"valeur_retenue": valeur, "fourchette": [bas, haut], "valeur_pleine_propriete": v_pp, "type": bien["type"],
                "methodes": r["methodes"], "profil": r["profil"], "dcf": f_, "ratio_droit": r_droit,
                "fiabilite": r["fiabilite"], "fiabilite_detail": r["fiabilite_detail"], "extraits": extraits,
                "donnees_publiques": pub, "chiffres": r["chiffres"]}
    with open(os.path.join(a.sortie, "resultat.json"), "w", encoding="utf-8") as f:
        json.dump(resultat, f, ensure_ascii=False, indent=1)
    surf = float(bien.get("surface") or 0)
    rapport = {"titre": dos.get("titre") or "Rapport d'expertise en valeur vénale", "sous_titre": adresse,
               "reference": mission.get("reference"), "date": dt.date.today().strftime("%d/%m/%Y"),
               "valeur": {"libelle": f"{norme['valeurTerme']} au {dv_fr}", "retenue": valeur, "bas": bas, "haut": haut,
                          "prix_m2": round(valeur / surf) if surf else None, "mention": norme["expressionValeur"]},
               "sections": secs}
    with open(os.path.join(a.sortie, "rapport.json"), "w", encoding="utf-8") as f:
        json.dump(rapport, f, ensure_ascii=False, indent=1)
    print(f"Valeur retenue : {euros(valeur)} (fourchette {euros(bas)} – {euros(haut)}), {principale['nom'].lower()}, "
          f"fiabilité {r['fiabilite']}/100 → {a.sortie}/rapport.json")


def moteur_application(a, dos, bien, pub, date_valeur):
    """Valeur du moteur de l'application. Les ventes : lignes DVF du carré de 1 km autour du bien, des
    trois derniers millésimes (fichier `dvf_application_fichier` du dossier, sinon geo-dvf en ligne)."""
    fich = dos.get("dvf_application_fichier")
    cache = os.path.join(a.sortie, "dvf-application.json")
    fournis = dos.get("dvf_fichiers") or dos.get("dvf_csv")
    if fournis and not fich:   # ventes fournies par l'utilisateur (hors ligne) : les mêmes servent ici
        base = os.path.dirname(os.path.abspath(a.dossier))
        return PONT.evaluer(dos, bien, pub, date_valeur, D.lire([c if os.path.isabs(c) else os.path.join(base, c) for c in fournis]),
                            en_ligne=not a.hors_ligne)
    if fich or os.path.exists(cache):   # relance (choix de l'expert) : les ventes déjà interrogées servent
        with open(os.path.join(os.path.dirname(os.path.abspath(a.dossier)), fich) if fich else cache, encoding="utf-8") as f:
            lignes = json.load(f)
    else:
        an = dt.date.today().year
        lignes = D.charger(annees=range(an - 2, an + 1), lat=bien["lat"], lon=bien["lon"], rayon=1000)
        with open(cache, "w", encoding="utf-8") as f:
            json.dump(lignes, f, ensure_ascii=False)
    return PONT.evaluer(dos, bien, pub, date_valeur, lignes, en_ligne=not a.hors_ligne)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Expertise en valeur vénale")
    ap.add_argument("dossier")
    ap.add_argument("--sortie", default="sortie")
    ap.add_argument("--bareme", default=os.path.join(RACINE, "bareme", "bareme.yaml"))
    ap.add_argument("--mon-bareme", help="barème personnel, fusionné par-dessus")
    ap.add_argument("--hors-ligne", action="store_true", help="sans cartes ni risques/urbanisme (aucun appel réseau hors DVF)")
    ap.add_argument("--sans-extraits", action="store_true", help="ne pas produire les vignettes des extraits")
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
    cfg_dec, pond, demb, normes = _y("decotes.yaml"), _y("ponderation.yaml"), _y("demembrement.yaml"), _y("normes.yaml")["normes"]
    mission, bien = dos.get("mission", {}), dos["bien"]
    try:
        TB.normaliser(bien, TYPES, obligatoire=True)
    except TB.TypeNonCouvert as e:
        sys.exit(f"Dossier refusé : {e}.")
    viager = None
    if bien["type"] == "viager":
        # le viager s'évalue sur un logement : la nature dit lequel, le moteur résidentiel donne la valeur libre
        nat = {"type": bien.get("nature")}
        try:
            TB.normaliser(nat, ("appartement", "maison"), obligatoire=True)
        except TB.TypeNonCouvert:
            sys.exit("Dossier refusé : viager : précisez la nature du bien vendu en viager (bien.nature : appartement ou maison).")
        viager = dos.get("viager") or {}
        try:  # hypothèses vérifiées avant toute collecte : un champ manquant arrête tout de suite
            M_VIAGER.calculer(viager, 1.0, dos.get("droit"))
        except MOT.Manque as e:
            sys.exit(f"Calcul arrêté : {e}.")
        bien["type"] = nat["type"]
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
    # Données publiques (taxe foncière, zone tendue, DPE, risques, bruit…) : chacune avec sa source.
    pub = dos.get("donnees_publiques")
    if pub is None and not a.hors_ligne:
        pub = DP.collecter(bien, "expertisia")
        with open(os.path.join(a.sortie, "donnees_publiques.json"), "w", encoding="utf-8") as f:
            json.dump(pub, f, ensure_ascii=False, indent=1)
    pub = pub or {}
    d_pub = pub.get("dpe") or {}
    if not bien.get("dpe") and d_pub.get("etat") == "ok" and not d_pub["detail"].get("ambigu"):
        # préremplissage : le DPE publié à l'adresse sert, avec sa source ; une pièce fournie l'emporte toujours
        bien["dpe"] = d_pub["valeur"]
        bien["dpe_source"] = f"base des DPE de l'ADEME, n° {d_pub['detail'].get('numero')} du {d_pub['detail'].get('date')}"
    if bien["type"] in MOTEURS:
        return evaluer_special(a, dos, mission, bien, norme, pub, dv_fr, fiscale, demb, date_valeur)
    # Logement : la valeur sort du moteur de l'application, copié à l'identique (moteur_app/).
    # `"moteur": "skill"` dans le dossier garde l'ancien calcul du skill.
    APPM, appm_note = None, None
    if dos.get("moteur", "application") == "application":
        try:
            APPM = moteur_application(a, dos, bien, pub, date_valeur)
        except PONT.HorsPerimetre as e:
            appm_note = (f"Le moteur de l'application n'a pas pu servir ({e}) : la valeur est celle de l'ancien "
                         "calcul du skill, qui ne reproduit pas l'application.")
            print(f"[moteur] {appm_note}", file=sys.stderr)
    # Choix des comparables : filtres + score de similarité (barème `selection`), puis le choix de
    # l'expert (dossier `comparables_choix`). Une exclusion sans motif est refusée.
    choix = {} if APPM else (dos.get("comparables_choix") or {})   # avec l'application, le choix porte sur ses ventes
    an = int(date_valeur[:4])
    try:
        comps = D.obtenir(bien, date_valeur, cf, dos.get("dvf_fichiers") or dos.get("dvf_csv"), dos.get("rayon", 500),
                          range(an - 4, an + 1), S.config(b, choix.get("nombre")), choix,
                          anterieures_seulement=fiscale, motif_obligatoire=True)
    except S.ChoixRefuse as e:
        sys.exit(f"Choix des comparables refusé : {e}")

    res = C.evaluer(bien, comps, b, date_valeur)
    P = b["parametres"]
    forf = sum(f["valeur"] for f in res["forfaits"])
    corps = res["valeur"] - forf + res["travaux"]

    # Décotes de l'expert (curseurs)
    # avec le moteur de l'application, les décotes du dossier sont des curseurs de sa grille (moteur_app.pont)
    k_dec, l_dec, err = decotes({} if APPM else (dos.get("decotes") or {}), cfg_dec)
    if err:
        sys.exit("Décotes refusées :\n- " + "\n- ".join(err))
    v_comp = corps * k_dec + forf - res["travaux"]

    # ── Méthodes ────────────────────────────────────────────────────────────
    loue = bien.get("occupation") == "loue"
    maison = bien.get("type") == "maison"
    zone = res["zone"]
    # Zone tendue au sens du zonage TLV : elle qualifie la tension pour le taux de capitalisation,
    # sauf si l'expert a saisi `tension`.
    zone_src = res.get("zone_source")
    tlv = pub.get("zonage_tlv") or {}
    if not bien.get("tension") and tlv.get("etat") == "ok" and tlv["valeur"] and zone != "tendu":
        zone, zone_src = "tendu", f"commune en zone tendue ({tlv['source']})"
    taux = P["taux_capitalisation"]["valeur"][zone]
    dpe = (bien.get("dpe") or "").upper()
    taux += 0.008 if dpe in ("F", "G") else (-0.003 if dpe in ("A", "B") else 0)
    taux = bien.get("taux_capitalisation") or taux
    loyer_marche = (bien.get("loyer_marche_m2_mensuel") or 0) * bien["surface"] * 12
    loyer = bien.get("loyer_annuel_hc") if loue else None
    if loue:
        revenu, base_loyer, origine_loyer = loyer or loyer_marche, ("loyer en place" if loyer else "loyer de marché saisi par l'expert"), None
    else:
        m2_libre, base_loyer, origine_loyer = loyer_libre(bien, pub, pond.get("loyer_libre"))
        revenu = m2_libre * bien["surface"] * 12 if m2_libre else None
        if m2_libre:
            base_loyer = f"{nombre(m2_libre, 2)} €/m²/mois × {nombre(bien['surface'], 2)} m² × 12 ; {base_loyer}"
    v_libre = v_comp
    cap = None
    if revenu:
        net = revenu * (1 - pond["charges_non_recuperables"])
        cap = {"loyer_annuel": round(revenu), "revenu_net": round(net), "taux": round(taux, 4),
               "valeur": round(net / taux), "base": base_loyer, "origine_loyer": origine_loyer}
    profil = "libre"
    if loue:
        v_comp *= 1 - P["occupation_decote"]["valeur"]
        if loyer and loyer_marche:
            r = loyer / loyer_marche
            profil = ("loue_tres_sous_marche" if r < pond["seuil_tres_sous_marche"] else
                      "loue_sous_marche" if r < pond["seuil_sous_marche"] else "loue_marche")
        else:
            profil = "loue_marche"
    # Bien libre : toujours deux méthodes. Sans loyer de marché, le calcul s'arrête, sauf méthode unique
    # demandée expressément par l'expert, avec sa justification (reprise en réserve au rapport).
    unique = str((dos.get("methode_unique") or {}).get("justification") or "").strip()
    if profil == "libre" and not cap and not unique and not APPM:
        sys.exit("Calcul arrêté : un bien libre s'évalue par deux méthodes, et aucun loyer de marché n'est disponible "
                 "(ni loyer de référence de l'encadrement, ni loyer d'annonce publié pour la commune). Renseignez le loyer "
                 "de marché tiré de vos références (bien.loyer_marche_m2_mensuel, €/m²/mois) ou, à titre exceptionnel, "
                 "\"methode_unique\": {\"justification\": \"…\"}.")
    # Sol + construction (maison) : chiffres de l'expert, jamais devinés. Contrôle sans poids par défaut.
    sc = bien.get("sol_construction") or {}
    cout = None
    if maison and sc.get("terrain_prix_m2") and sc.get("cout_construction_m2") and bien.get("terrain"):
        vet = float(sc.get("vetuste") or 0)
        v_sol = bien["terrain"] * sc["terrain_prix_m2"]
        v_bati = bien["surface"] * sc["cout_construction_m2"] * (1 - vet)
        cout = {"terrain": round(v_sol), "construction": round(v_bati), "vetuste": vet, "valeur": round(v_sol + v_bati),
                "detail": [f"Terrain : {nombre(bien['terrain'])} m² × {nombre(sc['terrain_prix_m2'])} €/m² = {euros(round(v_sol))}",
                           f"Construction : {nombre(bien['surface'], 2)} m² × {nombre(sc['cout_construction_m2'])} €/m² "
                           f"× (1 − vétusté {pct(vet, 0, False)}) = {euros(round(v_bati))}"]
                          + ([f"Source des chiffres : {sc['source']}"] if sc.get("source") else [])}
    # Contrôle par la pièce principale (appartement) : seconde lecture, sans poids.
    piece = None
    ref_pp = {int(k): v for k, v in (P.get("surface_par_piece", {}).get("valeur") or {}).items()}
    pp = bien.get("plan_pieces")
    if pp:
        retenues = [x for x in pp if (x.get("m2") or 9) >= 9 and not x.get("service")]
        ecartees = [x for x in pp if x not in retenues]
        nb_pp = len(retenues)
    else:
        retenues, ecartees, nb_pp = None, None, int(bien.get("pieces") or 0)
    if not maison and nb_pp and ref_pp and v_comp:
        m2 = v_comp / bien["surface"]
        ref = ref_pp.get(min(nb_pp, 5), 20)
        par_piece = round(m2 * ref)
        v_piece = par_piece * nb_pp
        e = (v_piece - v_comp) / v_comp
        lecture = ("Les deux lectures concordent : la surface du bien est conforme à ce que sa typologie laisse attendre."
                   if abs(e) <= 0.08 else
                   f"La valeur à la pièce est inférieure de {abs(e):.0%} : le bien offre plus de surface que sa typologie n'en suppose."
                   if e < 0 else
                   f"La valeur à la pièce est supérieure de {e:.0%} : le bien est exigu pour sa typologie, ce que la valeur au m² seule ne montre pas.")
        piece = {"nb": nb_pp, "ref": ref, "par_piece": par_piece, "valeur": v_piece, "ecart": round(e, 4), "lecture": lecture,
                 "retenues": retenues, "ecartees": ecartees}

    # Actualisation des flux (DCF) : hypothèses de l'expert (dossier, clé "dcf"), jamais devinées.
    h_dcf = dos.get("dcf")
    flux = None
    try:
        mode_dcf = DCF.verifier(h_dcf)
    except DCF.HypotheseManquante as e:
        sys.exit(f"Actualisation des flux : {e}.")
    if mode_dcf:
        if mode_dcf == "principal" and bien["type"] not in TYPES_DCF_PRINCIPAL:
            sys.exit(f"Actualisation des flux : pour un bien de type « {bien['type']} », elle ne peut servir qu'en "
                     "recoupement (\"mode\": \"recoupement\") ; la comparaison reste la méthode principale.")
        if not cap:
            sys.exit("Actualisation des flux : aucun loyer à projeter (ni loyer en place, ni loyer de marché).")
        flux = DCF.flux(h_dcf, cap["loyer_annuel"],
                        loyer_renouvellement=(loyer_marche or None) if loue else None,
                        annees=h_dcf.get("echeance_annees") or 0,
                        charges=cap["loyer_annuel"] - cap["revenu_net"], reference=cap["valeur"])
    methodes = [{"id": "comparaison", "nom": "Comparaison directe", "valeur": round(v_comp)}]
    if cap:
        methodes.append({"id": "capitalisation", "nom": "Capitalisation du revenu", "valeur": cap["valeur"]})
    if cout:
        methodes.append({"id": "cout", "nom": "Sol + construction", "valeur": cout["valeur"]})
    if flux:
        methodes.append({"id": "dcf", "nom": "Actualisation des flux", "valeur": round(flux["valeur"])})
    defaut = {"comparaison": pond[profil]["comparaison"], "capitalisation": pond[profil]["capitalisation"], "cout": 0.0, "dcf": 0.0}
    saisie = dos.get("ponderation")
    if saisie:
        if not str(saisie.get("justification") or "").strip():
            sys.exit("Pondération de l'expert refusée : une justification est requise (\"ponderation\": {…, \"justification\": \"…\"}).")
        brut = {m["id"]: float(saisie.get(m["id"]) or 0) for m in methodes}
        pl = pond.get("plage_libre") or {}
        if profil == "libre" and cap and pl and (brut.get("comparaison", 0) + brut.get("capitalisation", 0)) > 0:
            part = brut.get("comparaison", 0) / (brut.get("comparaison", 0) + brut.get("capitalisation", 0))
            if not pl["comparaison_min"] - 1e-9 <= part <= pl["comparaison_max"] + 1e-9:
                sys.exit(f"Pondération de l'expert refusée : pour un bien libre, la comparaison doit peser entre "
                         f"{pl['comparaison_min']:.0%} et {pl['comparaison_max']:.0%} face à la capitalisation "
                         f"(demandé : {part:.0%}). Voir bareme/ponderation.yaml.")
        origine = "pondération de l'expert — " + saisie["justification"].strip()
    else:
        brut = {m["id"]: defaut[m["id"]] for m in methodes}
        origine = {"libre": ("profil « bien libre » : la comparaison reste principale, la capitalisation d'un loyer de marché la recoupe"
                            if cap else "profil « bien libre », sans loyer de marché disponible : comparaison seule"),
                   "loue_marche": "profil « loué au prix du marché »",
                   "loue_sous_marche": f"profil « loué sous le marché » (loyer < {pond['seuil_sous_marche']:.0%} du loyer de marché)",
                   "loue_tres_sous_marche": f"profil « loué très sous le marché » (loyer < {pond['seuil_tres_sous_marche']:.0%} du loyer de marché)"}[profil]
    if "dcf" in brut and bien["type"] not in TYPES_DCF_PRINCIPAL:
        brut["dcf"] = 0.0  # recoupement : jamais de poids pour un logement
    tot = sum(brut.values())
    if tot <= 0:
        brut, tot = {"comparaison": 1.0}, 1.0
    for m in methodes:
        m["poids"] = round(brut.get(m["id"], 0) / tot, 4)
        m["contribution"] = round(m["valeur"] * m["poids"])
        m["ecart_comparaison"] = round((m["valeur"] - v_comp) / v_comp, 4) if m["id"] != "comparaison" else None
    v = sum(m["valeur"] * m["poids"] for m in methodes)
    poids = {m["id"]: m["poids"] for m in methodes}
    divergence = abs(cap["valeur"] - v_comp) / v_comp if cap else None
    r_droit, droit_txt = ratio_droit(dos.get("droit"), demb)
    v_pp = v
    v *= r_droit
    vg = None
    if viager is not None:  # valeur libre → valeur occupée (droit d'usage et d'habitation), bouquet et rente
        vg = M_VIAGER.calculer(viager, v, dos.get("droit"))
        v *= vg["ratio"]
    atyp = bool(bien.get("atypique"))
    ecart = P["fourchette"]["valeur"]["atypique" if atyp else "courant"]
    valeur = C.arrondi(v)
    bas, haut = C.fourchette(valeur, ecart)
    if APPM:  # l'application prévaut : valeur, méthodes, curseurs, ventes
        ra, ga = APPM["resultat"], APPM["grille"]
        valeur, (bas, haut) = APPM["valeur"], APPM["fourchette"]
        methodes = RAPP.methodes(ra)
        poids = {m["id"]: m["poids"] for m in methodes}
        v_comp = ra["comparaison"]
        cap = None
        if ra.get("capitalisation") and ra.get("tauxCap"):
            t = ra["tauxCap"] if ra["tauxCap"] < 1 else ra["tauxCap"] / 100
            cap = {"valeur": round(ra["capitalisation"]), "taux": t, "revenu_net": round(ra["capitalisation"] * t),
                   "loyer_annuel": round(ra["capitalisation"] * t / 0.85), "origine_loyer": None,
                   "base": "loyer de marché retenu par le moteur (saisie de l'expert, sinon loyer d'annonce DHUP de la commune)"}
        divergence = abs(cap["valeur"] - v_comp) / v_comp if cap else None
        profil, zone, zone_src = ra.get("profilPonderation") or profil, ra.get("zone") or zone, None
        origine = f"pondération du moteur ({ra.get('poidsDetail')})"
        v_pp = ra["valeurRetenue"]          # moyenne pondérée des méthodes, avant les curseurs
        v_libre = next((v_ for lib, v_ in reversed(ga.get("etapes") or []) if lib not in ("Viager occupé", "Droit évalué", "Finalité")), valeur)
        r_droit = ra.get("ratioDroit") or 1
        droit_txt = ra.get("noteJuridique") or None
        if viager is not None:
            # Le moteur calcule le viager sur sa valeur avant la grille, puis applique le ratio occupé/libre à la
            # valeur après la grille : les montants du rapport sont ceux que ce ratio donne sur la valeur retenue.
            vg = M_VIAGER.calculer(viager, v_libre, dos.get("droit"))
            va_ = ra.get("viager") or {}
            if va_.get("valeurOccupee"):
                occ = valeur
                bq = min(float(viager.get("bouquet") or 0), occ)
                vg.update(valeur_libre=round(v_libre), valeur_occupee=occ, duh=round(v_libre - occ), bouquet=round(bq),
                          capital=round(occ - bq), rente_annuelle=round((occ - bq) / va_["facteur"]) if va_.get("facteur") else vg["rente_annuelle"],
                          ratio=ra.get("ratioViager") or vg["ratio"])
                vg["rente_mensuelle"] = round(vg["rente_annuelle"] / 12)
                vg["lignes"] = [x for x in vg["lignes"] if not x.startswith(("Bouquet", "Droit d'usage", "Valeur"))] + [
                    f"Moteur de l'application : droit d'usage et d'habitation de {euros(va_['duh'])} sur sa valeur avant "
                    f"curseurs ({euros(va_['valeurLibre'])}), soit un ratio occupé/libre de {pct(vg['ratio'], 1, False)}, "
                    f"appliqué à la valeur libre retenue de {euros(round(v_libre))} : valeur occupée {euros(occ)}.",
                    f"Bouquet {euros(vg['bouquet'])} ; capital converti en rente {euros(vg['capital'])}, soit "
                    f"{euros(vg['rente_annuelle'])} par an au facteur {nombre(va_['facteur'], 3)}."]
        l_dec = RAPP.lignes_decotes(ga, APPM["forcees"],
                                    {k: (v_ or {}).get("justification") for k, v_ in (dos.get("decotes") or {}).items() if isinstance(v_, dict)},
                                    bien.get("observations") or {})
        ret_a, ec_a = RAPP.comparables(APPM["comparables"])
        res.update(comparables=ret_a, ecartees=ec_a, stats=RAPP.stats(ret_a), prix_m2_base=ra.get("dvfMed") and RAPP.stats(ret_a).get("mediane") or 0,
                   surface_ponderee=ra.get("surfaceUtilePonderee") or bien["surface"], indexation=APPM["meta"].get("tauxAnnuelSecteur"),
                   rayon_m=1000, lignes_bareme=[], annexes=[], forfaits=[], travaux=0, detail=[], selection=None,
                   zone_source="moteur de l'application")
        atyp = bool(ra.get("atypique"))
    srcs = dos.get("sources") or {}

    # ── Pièces, extraits, environnement, cartes ────────────────────────────
    base_dos = os.path.dirname(os.path.abspath(a.dossier))
    rep_pieces = os.path.join(base_dos, dos.get("pieces", "pieces"))
    extraits = []
    if srcs and not a.sans_extraits:
        try:
            from immo_commun import extraits as X
            extraits = X.produire(srcs, rep_pieces, os.path.join(a.sortie, "extraits"))
        except ImportError:
            print("[extraits] pypdfium2 ou Pillow manquant : pip install -r requirements.txt", file=sys.stderr)
    n_extrait = {}
    for e in extraits:
        for c in e["champs"]:
            n_extrait[c] = e["n"]
            if e["etat"] == "exact":  # citation retrouvée sur la couche texte : c'est la page retrouvée qui fait foi
                s_ = srcs[c]
                if e.get("page") and s_.get("page") != e["page"]:
                    s_["statut"] = f"vérifiée (page corrigée, annoncée p. {s_.get('page')})"
                    s_["page"] = e["page"]
                s_["verifiee"] = True
    score, score_det = fiabilite(res, mission, srcs)
    if APPM:
        score, score_det = APPM["resultat"].get("scoreFiabilite") or score, list(APPM["resultat"].get("fiabiliteDetails") or score_det)
    env = dos.get("environnement_donnees")
    if env is None and not a.hors_ligne:
        from immo_commun import environnement as ENV
        env = {"risques": ENV.risques(bien["lat"], bien["lon"]), "urbanisme": ENV.urbanisme(bien["lat"], bien["lon"])}
    env = env or {}
    cartes = {}
    if not a.hors_ligne:
        try:
            from immo_commun import cartes as K
            cartes["situation"] = K.carte((bien["lat"], bien["lon"]), os.path.join(a.sortie, "carte-situation.png"),
                                          zoom=16, legende="repère rouge : le bien")["chemin"]
            pts = [(c.get("lat"), c.get("lon"), i) for i, c in enumerate(res["comparables"][:30], 1)]
            cartes["comparables"] = K.carte((bien["lat"], bien["lon"]), os.path.join(a.sortie, "carte-comparables.png"), pts,
                                            legende="ventes numérotées comme en annexe")["chemin"]
        except Exception as e:
            print(f"[cartes] non produites ({e})", file=sys.stderr)

    resultat = {"valeur_retenue": valeur, "fourchette": [bas, haut], "valeur_pleine_propriete": C.arrondi(v_pp),
                "valeur_comparaison": round(v_comp), "valeur_libre": round(v_libre), "capitalisation": cap,
                "sol_construction": cout, "dcf": flux, "controle_piece_principale": piece, "methodes": methodes,
                "ponderation": poids, "ponderation_origine": origine, "profil": profil,
                "divergence": divergence, "coef_decotes": k_dec, "decotes": l_dec, "ratio_droit": r_droit,
                "viager": {k: x for k, x in vg.items() if k != "lignes"} if vg else None, "fiabilite": score, "fiabilite_detail": score_det, "extraits": extraits, "environnement": env,
                "donnees_publiques": pub, "zone_capitalisation": zone, "zone_capitalisation_source": zone_src,
                "cartes": cartes, **{k: res[k] for k in res if k not in ("comparables",)}}
    if APPM:  # trace du calcul de l'application : entrées du moteur, résultat, curseurs, cascade
        resultat.update(valeur_pleine_propriete=round(v_libre), valeur_libre=round(v_libre), coef_decotes=None,
                        moteur="application",
                        moteur_application={"entree": {k: APPM["entree"][k] for k in ("f", "st", "compMeta")},
                                            "resultat": APPM["resultat"], "curseurs": APPM["grille"]["valeurs"],
                                            "non_cumul": APPM["grille"]["nonCumul"], "cascade": APPM["grille"]["etapes"],
                                            "nuisances": APPM["nuisances"], "horloge_ms": APPM["horloge"],
                                            "ventes": [{"cle": c["_key"], "retenue": bool(c.get("_selected")),
                                                        "score": c.get("_compScore"), "iris": (c.get("_iris") or {}).get("rel"),
                                                        "motifs": c.get("_exclReasons") or []} for c in APPM["comparables"]]})
    with open(os.path.join(a.sortie, "resultat.json"), "w", encoding="utf-8") as f:
        json.dump(resultat, f, ensure_ascii=False, indent=1)

    # ── rapport ─────────────────────────────────────────────────────────────
    recues = sorted({s.get("doc") for s in srcs.values() if s.get("doc")}
                    | set(dos.get("pieces_recues") or [])
                    | ({f for f in os.listdir(rep_pieces) if not f.startswith(".")} if os.path.isdir(rep_pieces) else set()))
    manquantes = list(dos.get("pieces_manquantes") or [])
    reserves = [r for r in norme["responsabilite"]
                if not (mission.get("visite") == "complete" and r.startswith("En l'absence de visite"))]
    if manquantes:
        reserves.insert(0, "Les pièces suivantes n'ont pas été communiquées et n'ont donc pu être vérifiées : "
                        + ", ".join(manquantes) + ". La valeur est établie sous réserve de leur contenu.")
    if mission.get("visite") != "complete":
        reserves.append("Le bien n'a pas fait l'objet d'une visite intérieure complète : la valeur est donnée sous réserve de son état réel.")
    if comps.get("elargi"):
        reserves.append(f"Faute de ventes suffisantes à proximité, le rayon de recherche a été élargi à {res['rayon_m']} m.")
    if fiscale and not APPM:   # filtre de l'ancien calcul seulement : le moteur de l'application ne le fait pas
        reserves.append("Finalité fiscale : seules les ventes antérieures à la date de valeur ont été retenues "
                        "(Cass. com. 29/11/1994 n° 92-21898 ; 18/12/2007 n° 06-18879).")
    if appm_note:
        reserves.append(appm_note)
    if atyp:
        reserves.append(f"Bien atypique, sans comparable strict : la fourchette est élargie à ± {ecart:.0%}.")
    if profil == "libre" and not cap and not APPM:
        reserves.append("Aucun loyer de marché n'a pu être retenu (ni saisi par l'expert, ni loyer de référence de l'encadrement, "
                        "ni loyer d'annonce publié pour la commune) : la capitalisation n'a pas été calculée et la valeur repose "
                        f"sur la seule comparaison, à la demande de l'expert ({unique.rstrip('.')}).")
    if flux and flux["alerte_horizon"]:
        reserves.append(flux["alerte_horizon"])
    if dos.get("type_historique"):
        der = dos["type_historique"][-1]
        reserves.append(f"Le type de bien a été requalifié en cours de mission ({der.get('de')} → {der.get('vers')}"
                        + (f", {der['motif']}" if der.get("motif") else "") + ") : les questions propres au nouveau type ont été reprises.")
    if divergence and divergence > pond["divergence"]:
        reserves.append(f"La comparaison et la capitalisation divergent de {divergence:.0%} : la valeur s'appuie en priorité sur la méthode la mieux étayée.")
    nv = [k for k, s in srcs.items() if not s.get("verifiee")]
    if nv:
        reserves.append(f"{len(nv)} information(s) lue(s) dans les pièces n'ont pas pu être rapprochées mot pour mot de leur source "
                        f"({', '.join(nv)}) : elles sont signalées « non vérifiées » en annexe.")
    if droit_txt:
        reserves.append(droit_txt + ("." if fiscale else ". Barème fiscal retenu à défaut d'approche économique ; pour une finalité non fiscale, le marché peut s'en écarter."))
    if vg:
        reserves.append(f"Viager : la valeur retenue est celle du bien {'occupé par le crédirentier' if vg['mode'] == 'occupe' else 'libre'}, "
                        f"établie avec la table de mortalité INSEE 2020-2022 et un taux technique de {nombre(vg['taux'], 2)} % "
                        "choisi par l'expert ; une autre table ou un autre taux donnent une autre valeur.")

    lib_type = {"appartement": "Appartement", "maison": "Maison"}.get(bien.get("type"), "Logement")
    if vg:
        lib_type += f", vendu en viager {'occupé' if vg['mode'] == 'occupe' else 'libre'}"
    adresse = bien.get("adresse_normalisee") or bien.get("adresse", "")
    desig = [["Adresse", adresse], ["Nature", lib_type],
             ["Surface habitable", f"{nombre(bien['surface'], 2)} m²"], ["Pièces principales", str(bien.get("pieces") or "—")]]
    for k, lib in (("lots", "Lots de copropriété"), ("cadastre", "Références cadastrales")):
        if bien.get(k):
            desig.insert(2, [lib, str(bien[k])])
    if not maison and bien.get("etage") is not None:
        desig.append(["Étage", f"{bien['etage']} / {bien.get('etages_total') or '?'} — {'avec' if bien.get('ascenseur') else 'sans'} ascenseur"])
    if bien.get("dpe_source"):
        desig.append(["DPE", f"{bien['dpe']} (prérempli depuis la {bien['dpe_source']})"])
    for k, lib in (("etat", "État"), ("dpe", "DPE"), ("terrain", "Terrain (m²)"), ("annee_construction", "Année de construction"),
                   ("vue", "Vue"), ("vis_a_vis", "Vis-à-vis"), ("cote", "Exposition sur rue ou cour")):
        if bien.get(k) and not (k == "dpe" and bien.get("dpe_source")):
            desig.append([lib, str(bien[k])])
    if res["annexes"]:
        desig.append(["Annexes", ", ".join(f"{x['libelle']} {nombre(x['surface'], 1)} m²" for x in res["annexes"])])
    if res["forfaits"]:
        desig.append(["Dépendances", ", ".join(x["libelle"] for x in res["forfaits"])])
    for k, lib in (("diagnostics", "Diagnostics techniques"), ("servitudes", "Servitudes"), ("travaux_votes", "Travaux votés en AG"),
                   ("procedures", "Procédures en cours")):
        if bien.get(k):
            desig.append([lib, str(bien[k])])
    # renvoi vers l'extrait justificatif : « (extrait 3) »
    renvoi = {"Surface habitable": "surface", "DPE": "dpe", "Lots de copropriété": "lots", "Étage": "etage",
              "Pièces principales": "pieces", "Année de construction": "annee_construction", "Terrain (m²)": "terrain",
              "Diagnostics techniques": "diagnostics", "Servitudes": "servitudes", "Travaux votés en AG": "travaux_votes"}
    for l in desig:
        c = renvoi.get(l[0])
        if c in srcs:
            s_ = srcs[c]
            l[1] += f" — {s_.get('doc', '')}, p. {s_.get('page', '?')}" + (f" (extrait {n_extrait[c]})" if c in n_extrait else "")

    st = res["stats"]
    # Marché local : ventes par année
    par_an = {}
    for c in res["comparables"]:
        par_an.setdefault(c["date"][:4], []).append(c.get("prix_m2"))
    marche_an = [[an, str(len(xs)), nombre(statistics.median(xs))] for an, xs in sorted(par_an.items())]
    sel, ml = res.get("selection") or {}, res.get("marche")
    cr = sel.get("criteres") or {}
    paires_sel = []
    if cr:
        paires_sel = [
            ["Choix des comparables", f"les {st['n']} ventes les plus semblables (score de similarité), parmi les ventes "
                                      f"d'un seul logement du même type à moins de {cr['rayon_m']} m, de moins de "
                                      f"{cr['anciennete_mois']} mois, de surface à ± {round(cr['surface_tolerance'] * 100)} %"],
            ["Secteur", f"{sel.get('densite')} ({sel.get('densite_source')})"]]
        if sel.get("elargissements"):
            paires_sel.append(["Élargissements", " ; ".join(sel["elargissements"])])
        ch = sel.get("choix") or {}
        if ch.get("exclure") or ch.get("inclure"):
            paires_sel.append(["Choix de l'expert", f"{len(ch.get('exclure') or {})} vente(s) écartée(s), "
                                                    f"{len(ch.get('inclure') or {})} imposée(s), motifs en annexe"])
    if ml and ml["stats"].get("n"):
        paires_sel.append(["Contexte de marché", f"{ml['n']} ventes du même type dans {ml['rayon_m']} m "
                                                 f"({ml['periode'][0][:7]} à {ml['periode'][1][:7]}), médiane "
                                                 f"{nombre(ml['stats']['mediane'])} €/m² non indexée (hors prix aberrants)"])
    marche = [{"type": "cles", "paires": [
        ["Ventes comparables retenues", f"{st['n']} ventes" if paires_sel else
         f"{st['n']} ventes d'un seul logement, rayon {res['rayon_m']} m"]] + paires_sel + [
        ["Période des ventes retenues", f"{min(par_an)} à {max(par_an)}" if par_an else "—"],
        ["Médiane des ventes retenues, indexée à la date de valeur", f"{nombre(res['prix_m2_base'])} €/m² (Q1 {nombre(st['q1'])} · Q3 {nombre(st['q3'])})"],
        ["Dispersion (écart interquartile / médiane)", pct(res.get("dispersion"), 0, False)],
        ["Tendance annuelle retenue", pct(res.get("indexation"), 2)],
        ["Zone de marché", f"{zone} ({res['zone_source']})"]]},
        {"type": "tableau", "colonnes": ["Année", "Ventes", "Médiane €/m² (non indexée)"], "lignes": marche_an,
         "largeurs": [0.2, 0.2, 0.6]},
        {"type": "texte", "texte": "DVF paraît deux fois par an avec environ six mois de retard : les ventes les plus "
                                   "récentes ne sont pas encore publiées. La médiane de chaque année est donnée hors "
                                   "indexation, telle que les ventes ont été signées."}]

    # Environnement
    env_blocs = []
    if cartes.get("situation"):
        env_blocs.append({"type": "image", "chemin": cartes["situation"], "hauteur_max_mm": 95,
                          "legende": "Plan de situation. Fond : Plan IGN, Géoplateforme."})
    env_paires = []
    urb = env.get("urbanisme")
    if urb:
        env_paires.append(["Urbanisme (PLU)", " ; ".join(f"zone {u['libelle']}" + (f" — {u['libelong']}" if u.get("libelong") else "")
                                                           + (f" ({u['date']})" if u.get("date") else "") for u in urb)])
    elif urb is not None:
        env_paires.append(["Urbanisme (PLU)", "aucun document d'urbanisme publié au Géoportail de l'urbanisme à cet emplacement"])
    rq = env.get("risques")
    if rq:
        env_paires.append(["Risques naturels", "; ".join(f"{l} ({s.lower()})" for l, s in rq["naturels"]) or "aucun recensé"])
        conc = [(l, s) for l, s in rq["technologiques"] if "non concern" not in str(s).lower()]
        env_paires.append(["Risques technologiques", "; ".join(f"{l} ({s.lower()})" for l, s in conc) or "aucun à l'adresse"])
    for k, lib in (("transports", "Transports"), ("commerces", "Commerces et services"), ("quartier", "Quartier")):
        if (dos.get("environnement") or {}).get(k):
            env_paires.append([lib, dos["environnement"][k]])
    if env_paires:
        env_blocs.append({"type": "cles", "paires": env_paires})
    if rq or urb:
        env_blocs.append({"type": "texte", "texte": "Sources : Géorisques (état des risques à l'adresse) et Géoportail de "
                                                    "l'urbanisme, consultés à la date du rapport. Ces éléments décrivent le "
                                                    "site ; ils n'entrent pas dans le calcul."})

    # Situation locative
    loc = [["Occupation", "Loué" if loue else "Libre"]]
    if loue:
        loc += [["Loyer annuel hors charges", euros(loyer) if loyer else "non communiqué"]]
        for k, lib in (("bail_date", "Prise d'effet du bail"), ("bail_type", "Type de bail")):
            if bien.get(k):
                loc.append([lib, str(bien[k])])
    if bien.get("loyer_marche_m2_mensuel"):
        loc.append(["Loyer de marché (selon l'expert)", f"{nombre(bien['loyer_marche_m2_mensuel'], 2)} €/m²/mois, soit {euros(round(loyer_marche))}/an"])
    elif cap and not loue:
        loc.append(["Loyer de marché retenu pour la capitalisation", cap["base"]])
    for k, lib in (("charges_copro", "Charges de copropriété (an)"), ("taxe_fonciere", "Taxe foncière (an)")):
        if bien.get(k):
            loc.append([lib, euros(bien[k])])

    # Méthodes
    blocs_meth = [
        {"type": "texte", "texte": "<b>Comparaison directe.</b> Valeur déduite des prix au m² de ventes comparables, "
                                   "ajustés aux différences du bien."},
        {"type": "cles", "paires": [["Médiane des ventes (indexée)", f"{nombre(res['prix_m2_base'])} €/m²"],
                                    ["Coefficient du barème", f"× {res['coef_global']:.4f}".replace(".", ",")],
                                    ["Prix au m² ajusté", f"{nombre(res['prix_m2_ajuste'])} €/m²"],
                                    ["Surface pondérée", f"{nombre(res['surface_ponderee'], 2)} m²"]]
                                   + [[x["libelle"], euros(x["valeur"])] for x in res["forfaits"]]
                                   + ([["Travaux déduits", "−" + euros(res["travaux"])]] if res["travaux"] else [])
                                   + ([["Décotes de l'expert", pct(k_dec - 1)]] if k_dec != 1 else [])
                                   + ([["Décote d'occupation", pct(-P["occupation_decote"]["valeur"])]] if loue else [])
                                   + [["<b>Valeur par comparaison</b>", f"<b>{euros(round(v_comp))}</b>"]]}]
    if cap:
        blocs_meth += [{"type": "texte", "texte": "<b>Capitalisation du revenu.</b> Valeur = revenu net annuel ÷ taux de "
                                                  "capitalisation de marché."},
                       {"type": "cles", "paires": [["Loyer annuel", f"{euros(cap['loyer_annuel'])} ({cap['base']})"],
                                                   ["Revenu net (charges non récupérables déduites)", euros(cap["revenu_net"])],
                                                   ["Taux de capitalisation", pct(cap["taux"], 2, False) + f" (zone {zone}" + (", DPE " + dpe if dpe in "ABFG" and dpe else "") + ")"
                                                    + (f" — {zone_src}" if zone_src and "TLV" in str(zone_src) else "")],
                                                   ["<b>Valeur par capitalisation</b>", f"<b>{euros(cap['valeur'])}</b>"]]}]
    if flux:
        blocs_meth += [{"type": "texte", "texte": "<b>Actualisation des flux.</b> Revenus nets projetés sur la durée de détention, "
                                                  "puis revente au taux de sortie, frais de cession déduits ; le tout actualisé au taux "
                                                  "exigé (Charte III-2.3). Hypothèses fournies par l'expert."},
                       {"type": "liste", "elements": flux["lignes"]},
                       {"type": "tableau", "colonnes": ["Année", "Revenu brut", "Revenu net", "Valeur actualisée"],
                        "lignes": [[str(a["annee"]), euros(round(a["revenu_brut"])), euros(round(a["revenu_net"])),
                                    euros(round(a["actualise"]))] for a in flux["annuel"]]
                                  + [["Revente", "", euros(round(flux["revente"])), euros(round(flux["revente_actualisee"]))]],
                        "largeurs": [0.16, 0.28, 0.28, 0.28]}]
    if cout:
        blocs_meth += [{"type": "texte", "texte": "<b>Sol + construction.</b> Valeur = terrain + coût de reconstruction "
                                                  "à neuf − vétusté (Charte III-2.7). Chiffres fournis par l'expert."},
                       {"type": "liste", "elements": cout["detail"] + [f"<b>Valeur sol + construction : {euros(cout['valeur'])}</b>"]}]
    if piece:
        det_p = [f"Seconde lecture, sans poids : elle sert de correctif à la méthode par la surface. Est pièce principale "
                 f"toute pièce d'au moins 9 m², éclairable et chauffable."]
        if piece["retenues"] is not None:
            det_p.append("Pièces principales retenues : " + ", ".join(f"{x.get('nom')} ({nombre(x.get('m2'), 1)} m²)" if x.get("m2") else str(x.get("nom")) for x in piece["retenues"]))
            if piece["ecartees"]:
                det_p.append("Écartées : " + ", ".join(f"{x.get('nom')}" + (" — pièce de service" if x.get("service") else f" — {nombre(x.get('m2'), 1)} m², sous 9 m²") for x in piece["ecartees"]))
        else:
            det_p.append("Aucun plan coté n'a été lu : le décompte reprend le nombre de pièces déclaré.")
        det_p += [f"Surface de référence {piece['ref']} m²/pièce × {nombre(round(v_comp / bien['surface']))} €/m² = "
                  f"{euros(piece['par_piece'])} la pièce principale ; × {piece['nb']} = {euros(piece['valeur'])}, contre "
                  f"{euros(round(v_comp))} par la surface.", piece["lecture"]]
        blocs_meth += [{"type": "texte", "texte": "<b>Contrôle par la pièce principale.</b>"}, {"type": "liste", "elements": det_p}]

    lignes_pond = [[m["nom"], euros(m["valeur"]), pct(m["poids"], 0, False),
                    euros(m["contribution"]) if m["poids"] else "—",
                    "méthode principale" if m["id"] == "comparaison" else
                    (f"retenue ; écart {pct(m['ecart_comparaison'], 1)} avec la comparaison" if m["poids"] else
                     f"contrôle sans poids ; écart {pct(m['ecart_comparaison'], 1)} avec la comparaison")] for m in methodes]
    lignes_pond.append(["<b>Valeur pondérée</b>", "", "100 %", f"<b>{euros(round(v_pp))}</b>", ""])
    pond_blocs = [{"type": "texte", "texte": f"Moyenne pondérée des méthodes applicables — {origine}."},
                  {"type": "tableau", "colonnes": ["Méthode", "Valeur", "Poids", "Contribution", "Rôle"], "lignes": lignes_pond,
                   "largeurs": [0.24, 0.15, 0.09, 0.15, 0.37]}]
    if cap:
        pond_blocs.append({"type": "cles", "paires": [
            ["Valeur par comparaison", euros(round(v_comp))], ["Valeur par capitalisation", euros(cap["valeur"])],
            ["Écart entre les deux méthodes", pct((cap["valeur"] - v_comp) / v_comp, 1) + " (capitalisation rapportée à la comparaison)"]]})
    if divergence and divergence > pond["divergence"]:
        pond_blocs.append({"type": "texte", "texte": f"⚠ Écart entre méthodes de {divergence:.0%} (seuil {pond['divergence']:.0%}) : "
                                                     "à commenter par l'expert."})
    if r_droit != 1:
        pond_blocs.append({"type": "cles", "paires": [["Valeur en pleine propriété", euros(round(v_libre) if APPM else C.arrondi(v_pp))],
                                                      ["Ratio du droit évalué", pct(r_droit, 0, False)],
                                                      ["Valeur du droit", euros(valeur)]]})

    # Appréciation : plus-values et moins-values, tirées des ajustements réellement appliqués
    plus = [f"{l['libelle']} : {l['option_libelle']} ({pct(l['coef'] - 1)})" for l in res["lignes_bareme"] if l["coef"] > 1]
    moins = [f"{l['libelle']} : {l['option_libelle']} ({pct(l['coef'] - 1)})" for l in res["lignes_bareme"] if l["coef"] < 1]
    for l in l_dec:
        if not l.get("total") and l["retenue"]:
            (plus if l["retenue"] > 0 else moins).append(f"{l['item']} ({pct(l['retenue'])}) — {l['justification']}")
    ap_ = dos.get("appreciation") or {}
    plus = list(ap_.get("atouts") or []) + plus
    moins = list(ap_.get("faiblesses") or []) + moins

    certif = ["Les faits exposés dans le présent rapport sont exacts à ma connaissance.",
              "Les analyses et conclusions n'engagent que l'expert soussigné et sont impartiales.",
              "L'expert n'a aucun intérêt dans le bien objet du présent rapport."]
    independance = (dos.get("independance") or
                    "L'évaluateur déclare avoir conduit la présente mission en toute indépendance et objectivité. Il atteste "
                    "n'avoir aucun intérêt, présent ou futur, dans le bien évalué, ni de lien avec les parties susceptible "
                    "d'affecter son impartialité. Sa rémunération n'est pas liée au résultat de l'évaluation.")

    secs = {
        "synthese": {"titre": "Synthèse", "blocs": [{"type": "cles", "paires": [
            ["Bien", f"{lib_type}, {nombre(bien['surface'], 2)} m², {adresse}"],
            [norme["valeurTerme"], euros(valeur)], ["Fourchette", f"{euros(bas)} à {euros(haut)}"],
            ["Méthodes", ", ".join(f"{m['nom'].lower()} {pct(m['poids'], 0, False)}" for m in methodes if m["poids"])],
            ["Date de valeur", dv_fr], ["Indice de fiabilité", f"{score}/100"]]}]},
        "mission": {"titre": "Mission", "blocs": [{"type": "cles", "paires": [x for x in [
            ["Mandant", mission.get("mandant")], ["Finalité", mission.get("finalite")],
            ["Référentiel", norme["organisme"]], ["Visite", {"complete": "Visite intérieure complète", "exterieure": "Visite extérieure",
                                                             "sans": "Sans visite (sur pièces)"}.get(mission.get("visite"), "—")],
            ["Date de visite", mission.get("date_visite")], ["Date de valeur", dv_fr],
            ["Type de bien", TB.CATALOGUE.get(bien["type"], bien["type"])
             + (" (requalifié : " + " ; ".join(f"{h.get('de')} → {h.get('vers')}" + (f" le {h['date']}" if h.get("date") else "")
                                               for h in dos["type_historique"]) + ")" if dos.get("type_historique") else "")]] if x[1]]},
            {"type": "texte", "texte": f"<b>{norme['valeurTerme']}</b> — {norme['valeurDef']}"}]},
        "pieces": {"titre": "Pièces communiquées", "blocs": (
            [{"type": "liste", "elements": recues}] if recues else [{"type": "texte", "texte": "Aucune pièce justificative."}])
            + ([{"type": "texte", "texte": "<b>Non communiquées :</b> " + ", ".join(manquantes) + "."}] if manquantes else [])},
        "designation": {"titre": "Désignation et description du bien", "blocs": [{"type": "cles", "paires": desig}]},
        "environnement": {"titre": "Situation et environnement", "blocs": env_blocs},
        "situation_locative": {"titre": "Situation locative et charges", "blocs": [{"type": "cles", "paires": loc}]},
        "marche": {"titre": "Marché local", "blocs": marche},
        "methodologie": {"titre": "Méthodes d'évaluation", "blocs": blocs_meth},
        "ajustements": {"titre": "Ajustements du barème", "blocs": [C.tableau_bareme(res["lignes_bareme"])]
                        + ([{"type": "tableau", "colonnes": ["Annexe", "m²", "Coef.", "m² pondérés", "Justification"],
                             "lignes": [[x["libelle"], nombre(x["surface"], 1), nombre(x["coef"], 2), nombre(x["surface_ponderee"], 2), x["justification"]]
                                        for x in res["annexes"]], "largeurs": [0.22, 0.08, 0.08, 0.12, 0.5]}] if res["annexes"] else [])},
        "decotes": {"titre": "Décotes et surcotes d'appréciation", "blocs": [
            {"type": "tableau", "colonnes": ["Famille", "Ajustement", "Saisi", "Retenu", "Impact", "Justification"],
             "lignes": [[l["famille"], l["item"], pct(l["saisie"]) if l["saisie"] is not None else "", pct(l["retenue"]),
                         ("" if l.get("total") else euros(round(corps * l["retenue"]))),
                         l["justification"] + (" — non-cumul avec un ajustement corrélé" if l.get("non_cumul") else "")] for l in l_dec],
             "largeurs": [0.13, 0.17, 0.08, 0.08, 0.11, 0.43]}] if l_dec else [
            {"type": "texte", "texte": "Aucune décote ni surcote d'appréciation n'a été retenue."}]},
        "ponderation": {"titre": "Synthèse pondérée des méthodes", "blocs": pond_blocs},
        **({"viager": {"titre": "Viager : valeur occupée, bouquet et rente", "blocs": [
            {"type": "liste", "elements": vg["lignes"]},
            {"type": "cles", "paires": [["Valeur libre", euros(vg["valeur_libre"])]]
             + ([["Droit d'usage et d'habitation", euros(vg["duh"])], ["Valeur occupée", euros(vg["valeur_occupee"])]]
                if vg["mode"] == "occupe" else [])
             + [["Bouquet", euros(vg["bouquet"])], ["Rente viagère", f"{euros(vg['rente_annuelle'])} par an, "
                                                                   f"{euros(vg['rente_mensuelle'])} par mois"]]},
            {"type": "texte", "texte": "La rente est un ordre de grandeur pour la négociation : elle suppose le taux technique "
                                       "et la table de mortalité retenus, et ne tient compte ni de l'indexation contractuelle "
                                       "ni de l'état de santé du crédirentier."}]}} if vg else {}),
        "appreciation": {"titre": "Appréciation générale", "blocs": [
            {"type": "texte", "texte": "<b>Éléments de plus-value</b>"},
            {"type": "liste", "elements": plus} if plus else {"type": "texte", "texte": "Aucun atout marquant relevé."},
            {"type": "texte", "texte": "<b>Éléments de moins-value</b>"},
            {"type": "liste", "elements": moins} if moins else {"type": "texte", "texte": "Aucune faiblesse marquante relevée."}]},
        "conclusion": {"titre": "Conclusion", "blocs": [{"type": "texte", "texte":
            f"Au {dv_fr}, nous estimons la {norme['valeurTerme'].lower()} du bien à <b>{euros(valeur)}</b>, "
            f"dans une fourchette de {euros(bas)} à {euros(haut)}. {norme['expressionValeur']}"},
            {"type": "texte", "texte": norme["conformite"]}]},
        "reserves": {"titre": norme["hypothesesLabel"], "blocs": [{"type": "liste", "elements": reserves}]},
        "fiabilite": {"titre": "Indice de fiabilité", "blocs": [{"type": "liste", "elements": score_det}]},
        "attestation": {"titre": "Certification et déclaration d'indépendance", "blocs": [
            {"type": "texte", "texte": "Je soussigné certifie que :"}, {"type": "liste", "elements": certif},
            {"type": "texte", "texte": independance}]},
    }
    if APPM:
        meth_a, casc_a = RAPP.blocs(APPM, euros, pct, nombre)
        secs["methodologie"]["blocs"] = meth_a
        secs["ajustements"] = {"titre": "De la valeur de marché brute à la valeur retenue", "blocs": casc_a}
        vl_a = APPM["resultat"].get("valeurLibreTheorique") or 0
        secs["decotes"]["blocs"] = [
            {"type": "tableau", "colonnes": ["Famille", "Curseur", "Plein", "Retenu", "Impact", "Justification"],
             "lignes": [[l["famille"], l["item"], pct(l["saisie"]), pct(l["retenue"]), euros(round(vl_a * l["retenue"])),
                         l["justification"] + (" — non-cumul avec un facteur corrélé" if l["non_cumul"] else "")] for l in l_dec],
             "largeurs": [0.13, 0.17, 0.08, 0.08, 0.11, 0.43]}] if l_dec else [
            {"type": "texte", "texte": "Aucun curseur de décote ou de surcote n'est déplacé."}]
        inf = APPM["info"]
        secs["marche"]["blocs"].insert(1, {"type": "texte", "texte":
            f"Ventes choisies comme dans l'application : ventes d'un seul logement du même type à moins de 1 km, des deux "
            f"dernières années, de surface comprise entre 55 % et 145 % de celle du bien ; filtre de l'écran (surface, prix "
            f"atypiques, distance, ancienneté), puis les 12 plus pertinentes, le quartier IRIS du bien comptant plus que la "
            f"distance{' (IRIS ' + inf['iris']['nom'] + ')' if inf.get('iris') else ''}. Tendance du secteur : "
            f"{pct(APPM['meta'].get('tauxAnnuelSecteur') or 0, 2)} par an ({inf.get('tendance_source') or 'n.d.'})."})
    if extraits:
        bl = [{"type": "texte", "texte": "Chaque donnée reprise ci-dessous a été lue dans une pièce communiquée. L'extrait "
                                          "reproduit la zone d'où elle provient, surlignée, avec son contexte, pour qu'elle se "
                                          "contrôle sans rouvrir le dossier."}]
        for e in extraits:
            bl.append({"type": "extrait", "titre": f"Extrait {e['n']} — {e['doc']}" + (f", page {e['page']}" if e.get("page") else ""),
                       "sous_titre": f"Justifie : {', '.join(e['champs'])} — {e['statut']}",
                       "citation": e.get("citation"), "chemin": e.get("img")})
        secs["annexe_extraits"] = {"titre": "Annexe — Extraits justificatifs", "blocs": bl}
    if srcs:
        secs["sources"] = {"titre": "Annexe — Traçabilité des informations lues", "blocs": [{"type": "tableau",
            "colonnes": ["Information", "Pièce", "Page", "Citation", "Statut", "Extrait"],
            "lignes": [[k, s.get("doc", ""), str(s.get("page", "")), f"« {s.get('citation', '')} »",
                        s.get("statut") or ("vérifiée" if s.get("verifiee") else "non vérifiée"),
                        str(n_extrait.get(k, "—"))] for k, s in srcs.items()],
            "largeurs": [0.13, 0.19, 0.07, 0.38, 0.15, 0.08]}]}
    comp_bl = [C.tableau_selection(res["comparables"], n=30) if any("score" in c for c in res["comparables"])
               else C.tableau_comparables(res["comparables"], n=30, numeros=True)]
    if cartes.get("comparables"):
        comp_bl.insert(0, {"type": "image", "chemin": cartes["comparables"], "hauteur_max_mm": 110,
                           "legende": "Ventes retenues, numérotées comme dans le tableau. Repère rouge : le bien. Fond : Plan IGN."})
    if res["ecartees"]:
        comp_bl.append({"type": "texte", "texte": "<b>Ventes proches non retenues</b>"})
        comp_bl.append(C.tableau_ecartees(res["ecartees"], 25))
    secs["annexe_comparables"] = {"titre": "Annexe — Ventes de comparaison", "blocs": comp_bl}
    try:  # étude de marché sourcée (marche.json), rubrique omise sans fichier
        note = M.charger(M.chemin(a.dossier, a.sortie, dos.get("marche")))
    except ValueError as e:
        sys.exit(f"Étude de marché refusée : {e}")
    if note:
        secs["analyse_marche"] = M.rubrique(note, "expertisia")
    if pub:
        secs["donnees_publiques"] = DP.rubrique(pub)
    rapport = {"titre": dos.get("titre") or "Rapport d'expertise en valeur vénale",
               "sous_titre": adresse,
               "reference": mission.get("reference"), "date": dt.date.today().strftime("%d/%m/%Y"),
               "valeur": {"libelle": f"{norme['valeurTerme']} au {dv_fr}", "retenue": valeur, "bas": bas, "haut": haut,
                          "prix_m2": round(valeur / bien["surface"]), "mention": norme["expressionValeur"]},
               "sections": secs}
    # Mise en page de l'export Expertisia (gabarits immo_commun/gabarits/expertisia) : données par rubrique.
    forme = "avis" if (mission.get("niveau") == "avis" or mission.get("forme") == "avis") else "expertise"
    rapport["app"] = APP.construire(dict(locals()), forme)
    with open(os.path.join(a.sortie, "rapport.json"), "w", encoding="utf-8") as f:
        json.dump(rapport, f, ensure_ascii=False, indent=1)
    print(f"Valeur retenue : {euros(valeur)} (fourchette {euros(bas)} – {euros(haut)}), "
          f"{st['n']} comparables, fiabilité {score}/100, {len(extraits)} extrait(s) → {a.sortie}/rapport.json")


if __name__ == "__main__":
    main()
