#!/usr/bin/env python3
"""Expertise en valeur vénale : logement (appartement, maison, viager), immeuble de rapport, terrain à
bâtir, murs de commerce, bureaux, hôtel, murs d'exploitation, bien d'exception, bien rural.

  python scripts/expertise.py dossier.json [--sortie sortie/] [--hors-ligne] [--sans-extraits]

Le calcul est celui de l'application Expertisia, copié à l'identique dans moteur_app/ : mêmes méthodes,
mêmes ventes de comparaison, même pondération des méthodes, mêmes curseurs de décote. Ce script prépare
les entrées du moteur (moteur_app/pont.py) et met son résultat en forme ; il ne calcule rien d'autre.

Entrée : dossier.json (voir exemples/). Sorties dans --sortie :
  dvf-application.json  lignes DVF du carré de 1 km (Paris), réutilisées si on relance
  cerema.json           réponses de l'API DVF du Cerema (hors Paris), réutilisées si on relance
  extraits/             vignettes des extraits justificatifs (pièce, page, zone surlignée)
  carte-*.png           plan de situation et carte des comparables (fond Plan IGN, sans clé)
  resultat.json         tous les chiffres, les entrées et le résultat du moteur
  rapport.json          le contenu du rapport, à mettre en forme avec immo_commun.rapport

Les nombres sortent du moteur, jamais du modèle de langage : le modèle collecte, structure et rédige.
"""
import argparse
import datetime as dt
import json
import os
import statistics
import sys
import threading

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
RACINE = os.path.dirname(ICI)

import yaml  # noqa: E402

from immo_commun import comparaison as C  # noqa: E402
from immo_commun import dvf as D  # noqa: E402
from immo_commun import marche as M  # noqa: E402
from immo_commun import donnees as DP  # noqa: E402
from immo_commun import secteur as SE  # noqa: E402
from immo_commun import types_bien as TB  # noqa: E402
import app_rapport as APP  # noqa: E402
from immo_commun.rapport import euros, nombre, pct  # noqa: E402
from moteur_app import bareme as BA  # noqa: E402
from moteur_app import pont as PONT  # noqa: E402
from moteur_app import rapport as RAPP  # noqa: E402
from moteur_app import selection as SEL  # noqa: E402

FISCALES = {"succession", "donation", "ifi", "fiscale"}
# Tous les types du formulaire d'expertise de l'application ; le viager est un logement vendu en viager.
TYPES = ("appartement", "maison") + PONT.TYPES_DEDIES + ("viager",)
DIVERGENCE = BA.REFERENTIEL["charte_fr"]["ponderation"]["divergence"]["seuil"]   # seuil d'alerte de l'application


def _y(nom):
    with open(os.path.join(RACINE, "bareme", nom), encoding="utf-8") as f:
        return yaml.safe_load(f)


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




# ── Ventes et calcul : le moteur de l'application ───────────────────────────
def _lecteur_cerema(chemin):
    """Lecteur de l'API DVF du Cerema dont les réponses restent dans la sortie : une relance (choix de
    l'expert sur les ventes) relit exactement les mêmes mutations."""
    memo, verrou = {}, threading.Lock()
    if os.path.exists(chemin):
        with open(chemin, encoding="utf-8") as f:
            memo = json.load(f)

    def lire(loc, annee, codtype, s_min, s_max):
        k = f"{loc}|{annee}|{codtype}|{s_min}|{s_max}"
        if k in memo:
            return [dict(m) for m in memo[k]]
        r = SEL.geomutations_cerema(loc, annee, codtype, s_min, s_max)
        if r:   # une réponse vide (année pas encore publiée, panne) n'est pas gardée
            with verrou:
                memo[k] = r
                with open(chemin, "w", encoding="utf-8") as f:
                    json.dump(memo, f, ensure_ascii=False)
        return [dict(m) for m in r]
    return lire


def moteur_application(a, dos, bien, pub, date_valeur):
    """Valeur du moteur de l'application pour ce dossier.

    Ventes : celles fournies par l'utilisateur (`dvf_fichiers`, `terrains_fichiers`), sinon, dans Paris, les
    lignes DVF autour du bien (1 km au plus), sinon l'API DVF du Cerema."""
    base = os.path.dirname(os.path.abspath(a.dossier))
    absolu = lambda c: c if os.path.isabs(c) else os.path.join(base, c)  # noqa: E731
    fournis = (dos.get("dvf_fichiers") or dos.get("dvf_csv") or []) + (dos.get("terrains_fichiers") or [])
    lire = None if a.hors_ligne else _lecteur_cerema(os.path.join(a.sortie, "cerema.json"))
    fich = dos.get("dvf_application_fichier")
    cache = os.path.join(a.sortie, "dvf-application.json")
    if fournis:
        lignes = D.lire([absolu(c) for c in fournis])
    elif fich or (os.path.exists(cache) and os.path.getsize(cache) > 2):   # un cache vide ne se relit pas
        with open(absolu(fich) if fich else cache, encoding="utf-8") as f:
            lignes = json.load(f)
    elif not a.hors_ligne and bien["type"] not in PONT.TYPES_DEDIES and SEL.dans_base_interne(bien["lat"], bien["lon"]):
        an = dt.date.today().year
        lignes = D.charger(annees=range(an - 2, an + 1), lat=bien["lat"], lon=bien["lon"], rayon=1000)
        if lignes:
            with open(cache, "w", encoding="utf-8") as f:
                json.dump(lignes, f, ensure_ascii=False)
        else:
            # Ni l'API ni les fichiers : le moteur passe à l'API du Cerema, moins fournie. On le dit.
            print("ATTENTION : ventes DVF de Paris inaccessibles. Le calcul repose sur l'API du Cerema, avec "
                  "moins de ventes ; relancez quand le réseau répond, ou fournissez `dvf_fichiers`.", file=sys.stderr)
    else:
        lignes = None
    try:
        return PONT.evaluer(dos, bien, pub, date_valeur, lignes, en_ligne=not a.hors_ligne, lire=lire)
    except PONT.ChampInconnu as e:
        sys.exit(f"Dossier refusé : {e}.")
    except PONT.CalculImpossible as e:
        sys.exit(f"Calcul arrêté : {e}")


def _libelle(k):
    return k.replace("_", " ").capitalize()


def _saisies(d, prefixe=""):
    """Paires « donnée retenue : valeur » d'un bloc du dossier, pour la désignation."""
    out = []
    for k, v in (d or {}).items():
        if isinstance(v, dict):
            out += _saisies(v, f"{prefixe}{_libelle(k)} › ")
        elif v not in (None, "", []):
            out.append([prefixe + _libelle(k), "oui" if v is True else "non" if v is False else
                        (nombre(v, 2) if isinstance(v, float) else str(v))])
    return out


TITRES_DETAIL = (("detailCap", "Approche par le revenu ou le bilan"), ("detailComp", "Approche par le marché"),
                 ("detailCRN", "Approche par le coût"))


def rapport_special(a, dos, mission, bien, norme, pub, dv_fr, APPM):
    """Biens à moteur propre (immeuble, terrain, murs, bureaux, hôtel, exploitation, exception, rural) et
    récupération foncière : le résultat de l'application, mis en forme."""
    r = APPM["resultat"]
    valeur, (bas, haut) = APPM["valeur"], APPM["fourchette"]
    srcs = dos.get("sources") or {}
    extraits, n_extrait, recues = _pieces_et_extraits(a, dos, srcs)
    manquantes = list(dos.get("pieces_manquantes") or [])
    reserves = _reserves_communes(norme, mission, dos, manquantes, srcs)
    for x in (r.get("noteJuridique"), r.get("noteFinalite"), r.get("divergenceMethodes")):
        if x:
            reserves.append(x if x.endswith(".") else x + ".")
    t = bien["type"]
    lib_type = TB.CATALOGUE.get(t, t) + (" — récupération foncière" if "recupFonciere" in r else "")
    adresse = bien.get("adresse_normalisee") or bien.get("adresse", "")
    desig = [["Adresse", adresse], ["Nature", lib_type]]
    if bien.get("surface"):
        desig.append(["Surface", f"{nombre(bien['surface'], 2)} m²"])
    for k, lib in (("cadastre", "Références cadastrales"), ("annee_construction", "Année de construction"), ("etat", "État"),
                   ("dpe", "DPE"), ("diagnostics", "Diagnostics techniques"), ("servitudes", "Servitudes"),
                   ("procedures", "Procédures en cours")):
        if bien.get(k):
            desig.append([lib, str(bien[k])])
    bloc = dos.get("recuperation_fonciere" if "recupFonciere" in r else t) or {}
    donnees = _saisies(bloc) + _saisies(dos.get("dcf"), "Actualisation des flux › ")
    methodes = [{"id": m["nom"].lower().replace(" ", "_"), "nom": m["nom"], "valeur": round(m["val"]), "poids": m["poids"],
                 "contribution": round(m["val"] * m["poids"])} for m in r.get("methodes") or []]
    principale = max(methodes, key=lambda m: m["poids"]) if methodes else {"nom": "—", "valeur": valeur}
    blocs_meth = []
    for cle, titre in TITRES_DETAIL:
        if r.get(cle):
            blocs_meth += [{"type": "texte", "texte": f"<b>{titre}.</b>"}, {"type": "liste", "elements": list(r[cle])}]
    impacts = [f"{i['carac']} : {i['valeur']}" + (f" ({i['impact_pct']} %)" if i.get("impact_pct") not in (None, "") else "")
               for i in r.get("impacts") or []]
    if impacts:
        blocs_meth += [{"type": "texte", "texte": "<b>Éléments pris en compte.</b>"}, {"type": "liste", "elements": impacts}]
    pond_blocs = [{"type": "texte", "texte": f"Profil : {r.get('profilPonderation')} — {r.get('poidsDetail')}."},
                  {"type": "tableau", "colonnes": ["Méthode", "Valeur", "Poids", "Contribution"],
                   "lignes": [[m["nom"], euros(m["valeur"]), pct(m["poids"], 0, False), euros(m["contribution"])] for m in methodes],
                   "largeurs": [0.4, 0.2, 0.15, 0.25]}]
    ap_ = dos.get("appreciation") or {}
    secs = {
        "synthese": {"titre": "Synthèse", "blocs": [{"type": "cles", "paires": [
            ["Bien", f"{lib_type}, {adresse}"], [norme["valeurTerme"], euros(valeur)], ["Fourchette", f"{euros(bas)} à {euros(haut)}"],
            ["Méthode", principale["nom"].lower()], ["Date de valeur", dv_fr],
            ["Indice de fiabilité", f"{r.get('scoreFiabilite')}/100 ({r.get('niveauFiabilite')})"]]}]},
        "mission": {"titre": "Mission", "blocs": [{"type": "cles", "paires": _mission_paires(mission, norme, dv_fr, bien, dos)},
                                                  {"type": "texte", "texte": f"<b>{norme['valeurTerme']}</b> — {norme['valeurDef']}"}]},
        "pieces": {"titre": "Pièces communiquées", "blocs": (
            [{"type": "liste", "elements": recues}] if recues else [{"type": "texte", "texte": "Aucune pièce justificative."}])
            + ([{"type": "texte", "texte": "<b>Non communiquées :</b> " + ", ".join(manquantes) + "."}] if manquantes else [])},
        "designation": {"titre": "Désignation et description du bien", "blocs": [{"type": "cles", "paires": desig}]},
        "situation_locative": {"titre": "Données retenues pour le calcul", "blocs": [{"type": "cles", "paires": donnees}] if donnees
                               else [{"type": "texte", "texte": "Aucune donnée propre au type de bien."}]},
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
        "fiabilite": {"titre": "Indice de fiabilité", "blocs": [{"type": "liste", "elements": list(r.get("fiabiliteDetails") or [])}]},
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
    if pub and dos.get("note_secteur"):  # Note de secteur renta.immo : au choix de l'expert, hors calcul
        _ns = SE.note(pub)
        if _ns:
            secs["note_secteur"] = SE.rubrique(_ns)
    resultat = {"valeur_retenue": valeur, "fourchette": [bas, haut], "type": t, "methodes": methodes,
                "profil": r.get("profilPonderation"), "fiabilite": r.get("scoreFiabilite"),
                "fiabilite_detail": list(r.get("fiabiliteDetails") or []), "extraits": extraits, "donnees_publiques": pub,
                "moteur": "application",
                "moteur_application": {"entree": {k: APPM["entree"][k] for k in ("f", "st")}, "resultat": r,
                                       "horloge_ms": APPM["horloge"]}}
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
          f"fiabilité {r.get('scoreFiabilite')}/100 → {a.sortie}/rapport.json")


def _viager(ra, valeur, v_libre):
    """Le viager tel que le moteur l'a calculé (valeur libre avant curseurs, droit d'usage, bouquet, rente)."""
    va = ra.get("viager") or {}
    if not va or va.get("erreur"):
        return None
    lignes = ["Crédirentier(s) : " + ", ".join(f"{'homme' if x['sexe'] == 'H' else 'femme'} de {nombre(x['age'])} ans"
                                               for x in va.get("tetes") or []) + f" ; espérance de vie {nombre(va.get('esperance'), 1)} ans.",
              f"Taux technique {nombre(va['taux'], 2)} % ; facteur de rente mensuelle {nombre(va['facteur'], 3)} ({va.get('source')}).",
              f"Valeur libre du moteur avant curseurs : {euros(va['valeurLibre'])}."]
    if va["mode"] == "occupe":
        lignes.append(f"Droit d'usage et d'habitation : {euros(va['duh'])} ; valeur occupée {euros(va['valeurOccupee'])}, "
                      f"soit un ratio occupé/libre de {pct(ra.get('ratioViager') or 1, 1, False)}, appliqué à la valeur libre "
                      f"retenue après curseurs ({euros(round(v_libre))}) : {euros(valeur)}.")
    lignes.append(f"Bouquet {euros(va['bouquet'])} ; capital converti en rente {euros(va['capital'])}.")
    return {"mode": va["mode"], "taux": va["taux"], "valeur_libre": va["valeurLibre"], "duh": va["duh"],
            "valeur_occupee": va["valeurOccupee"], "bouquet": va["bouquet"], "capital": va["capital"],
            "rente_annuelle": va["renteAnnuelle"], "rente_mensuelle": va["renteMensuelle"], "ratio": ra.get("ratioViager") or 1,
            "lignes": lignes}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Expertise en valeur vénale")
    ap.add_argument("dossier")
    ap.add_argument("--sortie", default="sortie")
    ap.add_argument("--hors-ligne", action="store_true", help="sans appel réseau : ventes et données fournies dans le dossier")
    ap.add_argument("--sans-extraits", action="store_true", help="ne pas produire les vignettes des extraits")
    a = ap.parse_args(argv)
    os.makedirs(a.sortie, exist_ok=True)
    with open(a.dossier, encoding="utf-8") as f:
        dos = json.load(f)
    normes = _y("normes.yaml")["normes"]
    mission, bien = dos.get("mission", {}), dos["bien"]
    try:
        TB.normaliser(bien, TYPES, obligatoire=True)
    except TB.TypeNonCouvert as e:
        sys.exit(f"Dossier refusé : {e}.")
    if bien["type"] == "viager":
        # le viager s'évalue sur un logement : la nature dit lequel, le moteur fait le reste (champs expVia*)
        nat = {"type": bien.get("nature")}
        try:
            TB.normaliser(nat, ("appartement", "maison"), obligatoire=True)
        except TB.TypeNonCouvert:
            sys.exit("Dossier refusé : viager : précisez la nature du bien vendu en viager (bien.nature : appartement ou maison).")
        bien["type"] = nat["type"]
        dos.setdefault("viager", {}).setdefault("mode", "occupe")
    date_valeur = mission.get("date_valeur") or dt.date.today().isoformat()
    fiscale = mission.get("finalite") in FISCALES
    dv_fr = dt.date.fromisoformat(date_valeur).strftime("%d/%m/%Y")
    norme = normes.get(mission.get("norme", "charte_fr"), normes["charte_fr"])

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

    APPM = moteur_application(a, dos, bien, pub, date_valeur)
    if APPM["grille"] is None:   # moteur propre au type de bien : pas de comparables de logements ni de curseurs
        return rapport_special(a, dos, mission, bien, norme, pub, dv_fr, APPM)

    # ── Logement : le résultat de l'application ─────────────────────────────
    ra, ga = APPM["resultat"], APPM["grille"]
    valeur, (bas, haut) = APPM["valeur"], APPM["fourchette"]
    maison = bien.get("type") == "maison"
    loue = bien.get("occupation") == "loue"
    loyer = bien.get("loyer_annuel_hc") if loue else None
    loyer_marche = (bien.get("loyer_marche_m2_mensuel") or 0) * bien["surface"] * 12
    dpe = (bien.get("dpe") or "").upper()
    methodes = RAPP.methodes(ra)
    poids = {m["id"]: m["poids"] for m in methodes}
    v_comp = ra.get("comparaison") or 0
    cap = None
    if ra.get("capitalisation") and ra.get("tauxCap"):
        t = ra["tauxCap"] if ra["tauxCap"] < 1 else ra["tauxCap"] / 100
        cap = {"valeur": round(ra["capitalisation"]), "taux": t, "revenu_net": round(ra["capitalisation"] * t),
               "loyer_annuel": round(ra["capitalisation"] * t / 0.85), "origine_loyer": None,
               "base": ("loyer en place du bail" if loue else "loyer d'annonce DHUP de la commune, selon l'état du bien")}
    cout = ({"valeur": round(ra["crn"]), "detail": list(ra.get("detailCRN") or [])} if ra.get("crn") else None)
    flux, piece = None, None
    divergence = abs(cap["valeur"] - v_comp) / v_comp if cap and v_comp else None
    pond = {"divergence": DIVERGENCE}
    profil, zone, zone_src = ra.get("profilPonderation"), ra.get("zone"), None
    origine = f"pondération du moteur ({ra.get('poidsDetail')})"
    v_pp = ra["valeurRetenue"]          # moyenne pondérée des méthodes, avant les curseurs
    v_libre = next((v_ for lib, v_ in reversed(ga.get("etapes") or []) if lib not in ("Viager occupé", "Droit évalué", "Finalité")), valeur)
    r_droit = ra.get("ratioDroit") or 1
    droit_txt = ra.get("noteJuridique") or None
    vg = _viager(ra, valeur, v_libre) if dos.get("viager") else None
    l_dec = RAPP.lignes_decotes(ga, APPM["forcees"],
                                {k: (v_ or {}).get("justification") for k, v_ in (dos.get("decotes") or {}).items() if isinstance(v_, dict)},
                                bien.get("observations") or {})
    ret_a, ec_a = RAPP.comparables(APPM["comparables"])
    st_a = RAPP.stats(ret_a)
    inf = APPM["info"]
    rayon_m = (1000 if inf.get("route") == "base" else
               None if inf.get("rayon") in (None, "commune") else int(inf["rayon"]) * 1000)
    res = {"comparables": ret_a, "ecartees": ec_a, "stats": st_a, "prix_m2_base": st_a.get("mediane") or 0,
           "dispersion": ((st_a["q3"] - st_a["q1"]) / st_a["mediane"]) if st_a.get("mediane") else None,
           "surface_ponderee": ra.get("surfaceUtilePonderee") or bien["surface"], "indexation": APPM["meta"].get("tauxAnnuelSecteur") or 0,
           "rayon_m": rayon_m, "lignes_bareme": [], "annexes": [], "forfaits": [], "travaux": 0, "detail": [], "selection": None,
           "zone": zone, "zone_source": "moteur de l'application", "marche": None}
    atyp = bool(ra.get("atypique"))
    ecart = 0.15 if atyp else 0.08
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
    score, score_det = ra.get("scoreFiabilite"), list(ra.get("fiabiliteDetails") or [])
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

    resultat = {"valeur_retenue": valeur, "fourchette": [bas, haut], "valeur_pleine_propriete": round(v_libre),
                "valeur_ponderee": round(v_pp), "valeur_comparaison": round(v_comp), "valeur_libre": round(v_libre),
                "capitalisation": cap, "cout_remplacement": cout, "methodes": methodes,
                "ponderation": poids, "ponderation_origine": origine, "profil": profil,
                "divergence": divergence, "decotes": l_dec, "ratio_droit": r_droit,
                "viager": {k: x for k, x in vg.items() if k != "lignes"} if vg else None, "fiabilite": score, "fiabilite_detail": score_det, "extraits": extraits, "environnement": env,
                "donnees_publiques": pub, "zone_capitalisation": zone, "zone_capitalisation_source": zone_src,
                "cartes": cartes, **{k: res[k] for k in res if k not in ("comparables",)}}
    # trace du calcul de l'application : entrées du moteur, résultat, curseurs, cascade
    resultat.update(moteur="application",
                    moteur_application={"entree": {k: APPM["entree"][k] for k in ("f", "st", "compMeta")},
                                        "resultat": APPM["resultat"], "curseurs": APPM["grille"]["valeurs"],
                                        "non_cumul": APPM["grille"]["nonCumul"], "cascade": APPM["grille"]["etapes"],
                                        "nuisances": APPM["nuisances"], "horloge_ms": APPM["horloge"],
                                        "ventes_source": {k: inf.get(k) for k in ("route", "rayon", "elargi")},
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
    if inf.get("route") == "cerema" and (inf.get("rayon") not in (1, None) or inf.get("elargi")):
        reserves.append("Faute de ventes suffisantes à proximité, la recherche a été élargie ("
                        + ("commune entière" if inf.get("rayon") == "commune" else f"rayon de {inf.get('rayon')} km")
                        + (", bande de surface élargie" if inf.get("elargi") else "") + ").")
    if atyp:
        reserves.append(f"Bien atypique, sans comparable strict : la fourchette est élargie à ± {ecart:.0%}.")
    if dos.get("type_historique"):
        der = dos["type_historique"][-1]
        reserves.append(f"Le type de bien a été requalifié en cours de mission ({der.get('de')} → {der.get('vers')}"
                        + (f", {der['motif']}" if der.get("motif") else "") + ") : les questions propres au nouveau type ont été reprises.")
    if ra.get("divergenceMethodes"):
        reserves.append(ra["divergenceMethodes"])
    nv = [k for k, s in srcs.items() if not s.get("verifiee")]
    if nv:
        reserves.append(f"{len(nv)} information(s) lue(s) dans les pièces n'ont pas pu être rapprochées mot pour mot de leur source "
                        f"({', '.join(nv)}) : elles sont signalées « non vérifiées » en annexe.")
    if droit_txt:
        reserves.append(droit_txt + ".")
    if ra.get("noteFinalite"):
        reserves.append(ra["noteFinalite"])
    if (ra.get("viager") or {}).get("erreur"):
        reserves.append(ra["viager"]["erreur"] + " Le viager n'a pas été calculé.")
        print(f"[viager] {ra['viager']['erreur']}", file=sys.stderr)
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
    if ra.get("divergenceMethodes"):
        pond_blocs.append({"type": "texte", "texte": f"⚠ {ra['divergenceMethodes']}"})
    if r_droit != 1:
        pond_blocs.append({"type": "cles", "paires": [["Valeur en pleine propriété", euros(round(v_libre))],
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
        "methodologie": {"titre": "Méthodes d'évaluation", "blocs": []},
        "ajustements": {"titre": "De la valeur de marché brute à la valeur retenue", "blocs": []},
        "decotes": {"titre": "Décotes et surcotes d'appréciation", "blocs": []},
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
    meth_a, casc_a = RAPP.blocs(APPM, euros, pct, nombre)
    secs["methodologie"]["blocs"] = meth_a
    secs["ajustements"]["blocs"] = casc_a
    vl_a = APPM["resultat"].get("valeurLibreTheorique") or 0
    secs["decotes"]["blocs"] = [
        {"type": "tableau", "colonnes": ["Famille", "Curseur", "Plein", "Retenu", "Impact", "Justification"],
         "lignes": [[l["famille"], l["item"], pct(l["saisie"]), pct(l["retenue"]), euros(round(vl_a * l["retenue"])),
                     l["justification"] + (" — non-cumul avec un facteur corrélé" if l["non_cumul"] else "")] for l in l_dec],
         "largeurs": [0.13, 0.17, 0.08, 0.08, 0.11, 0.43]}] if l_dec else [
        {"type": "texte", "texte": "Aucun curseur de décote ou de surcote n'est déplacé."}]
    perim = ("autour du bien (cercle élargi jusqu'à 30 ventes semblables, 1 km au plus), des deux dernières années (fichiers publics DVF)" if inf.get("route") == "base" else
             ("dans la commune" if inf.get("rayon") == "commune" else f"dans un rayon de {inf.get('rayon')} km")
             + " (API DVF du Cerema, rayons croissants jusqu'à trois ventes)")
    secs["marche"]["blocs"].insert(1, {"type": "texte", "texte":
        f"Ventes choisies comme dans l'application : ventes d'un seul logement du même type {perim}, "
        f"de surface comprise entre 55 % et 145 % de celle du bien ; filtre de l'écran (surface, prix "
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
    if pub and dos.get("note_secteur"):  # Note de secteur renta.immo : au choix de l'expert, hors calcul
        _ns = SE.note(pub)
        if _ns:
            secs["note_secteur"] = SE.rubrique(_ns)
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
