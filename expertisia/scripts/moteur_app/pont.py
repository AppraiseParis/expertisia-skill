"""Pont entre un dossier du skill et le moteur de l'application.

Le moteur copié (`moteur.py`, `decotes.py`, `selection.py`) lit ce que lit l'application : le
formulaire d'expertise (`f`), l'état chargé à l'adresse (`st`) et les ventes retenues à l'écran.
Ce module fabrique ces trois entrées à partir du dossier JSON du skill et des données publiques,
en suivant les fonctions de chargement de l'application (citées en tête de chaque fonction).

Ce qui diffère de l'application, et seulement cela :
- les ventes viennent de geo-dvf en ligne, pas de la copie DVF interne de l'application ;
- l'emplacement chiffré (équipements, desserte) n'est pas interrogé : il vient d'un service
  privé de l'application ; les curseurs « transport » et « commerces » gardent leur défaut, sauf
  saisie dans le dossier ;
- la tendance de marché, les loyers d'annonce, le zonage et les risques sont lus le jour du
  calcul, comme l'application le fait le jour où l'adresse est saisie.
Un écart de valeur entre l'application et le skill sur un même dossier vient donc des données.
"""
import json
import os
import time
import urllib.parse
import urllib.request

from . import selection as S
from .decotes import appliquer_grille
from .js import date_parse
from .moteur import calculer_expertise

ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(ICI, "defauts.json"), encoding="utf-8") as _f:
    _D = json.load(_f)
DEFAUTS, OPTIONS = _D["f"], _D["opts"]

TABULAIRE = "https://tabular-api.data.gouv.fr/api/resources/{rid}/data/?{q}"
RES = {   # JS : const RES (identifiants data.gouv.fr de l'application)
    "LOYERS_APP": "55b34088-0964-415f-9df7-d87dd98a09be", "LOYERS_APP12": "14a1fe11-b2d1-49b3-9f6b-83d12df9482c",
    "LOYERS_APP3": "5e3b28a4-cf56-43a3-ae79-43cceeb27f8c", "LOYERS_MAI": "129f764d-b613-44e4-952c-5ff50a8c9b73",
    "TLV_ZONAGE": "efe71da1-15f8-4526-bcb8-5b9a9419c58c", "DVF_STATS": "851d342f-9c96-41c1-924a-11a7a7aae8a6",
}
PLM = {"75": "75056", "69": "69123", "13": "13055"}
AGENT = {"User-Agent": "expertisia-skill"}

# Vocabulaire du skill → valeur du formulaire de l'application
FINALITES = {"vente": "vente", "achat": "achat", "succession": "succession", "donation": "succession",
             "divorce": "divorce", "partage": "divorce", "banque": "banque", "garantie": "banque", "ifi": "ifi",
             "fiscale": "ifi"}
VISITES = {"complete": "interieure", "interieure": "interieure", "partielle": "partielle",
           "exterieure": "exterieure", "sur_pieces": "dossier", "dossier": "dossier", "sans": "dossier"}
DROITS = {"pleine_propriete": "pp", "indivision": "indivision", "nue_propriete": "np", "usufruit_viager": "usufruit",
          "usufruit": "usufruit", "usufruit_temporaire": "usufruit_temp", "nue_propriete_temporaire": "np_temp",
          "usage_habitation": "duh", "droit_usage_habitation": "duh", "bail_construction": "bac"}
# champ du dossier (bien.*) → champ du formulaire, valeur prise telle quelle dans les options de l'appli
SELECTS = {"etat": "expEtat", "vue": "expVue", "vis_a_vis": "expVisAVis", "cote": "expCote", "bruit": "expBruit",
           "luminosite": "expLuminosite", "exposition": "expExposition", "standing": "expStanding",
           "environnement": "expEnvironnement", "qualite_rue": "expQualiteRue", "transport": "expTransport",
           "commerces": "expCommerces", "securite": "expSecurite", "parties_communes": "expPartiesComm",
           "hauteur": "expHauteur", "duree_bail": "expDureeBail", "base_surface": "expBaseSurface"}
OUI_NON = {"adresse_prime": "expAdressePrime", "atypique": "expAtypique", "ventilation": "expVentilation"}
UN_ZERO = {"ascenseur": "expAscenseur", "copro_fragile": "expCoproFragile", "gros_travaux_prevus": "expGrosTravauxPrev",
           "piscine": "expPiscine", "cave": "expCave", "impayes": "expImpayes", "local_protege": "expLocProtege"}
NOMBRES = {"surface": "expSurface", "pieces": "expPieces", "etage": "expEtage", "etages_total": "expEtageTotal",
           "terrain": "expTerrain", "annee_construction": "expAnnee", "renovation_annee": "expRenovAnnee",
           "travaux": "expTravaux", "travaux_copro": "expTravauxCopro", "charges_mensuelles": "expCharges",
           "loyer_marche_m2_mensuel": "expLoyerMarche", "taux_capitalisation_pct": "expTauxCapOverride"}
TERRASSES = {"balcon", "terrasse", "loggia"}


class HorsPerimetre(Exception):
    """L'application passerait à une autre source ou à un autre moteur : le skill garde le sien."""


def _s(x):
    if x is None:
        return ""
    if isinstance(x, bool):
        return "1" if x else "0"
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return str(x)


def _get(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _tab(rid, filtres, n=1):
    """JS : fetchTabular."""
    q = urllib.parse.urlencode({**filtres, "page_size": n})
    return _get(TABULAIRE.format(rid=rid, q=q)).get("data") or []


# ── Formulaire ────────────────────────────────────────────────────────────────

def champs(dos, bien, date_valeur):
    """Le formulaire d'expertise tel que l'expert l'aurait rempli dans l'application."""
    f = dict(DEFAUTS)
    mission = dos.get("mission") or {}
    f["expBienType"] = bien["type"]
    for k, i in NOMBRES.items():
        if bien.get(k) not in (None, ""):
            f[i] = _s(bien[k])
    for k, i in SELECTS.items():
        v = bien.get(k)
        if v not in (None, "") and str(v) in OPTIONS.get(i, [str(v)]):
            f[i] = str(v)
    for k, i in OUI_NON.items():
        if bien.get(k) is not None:
            f[i] = "oui" if bien[k] in (True, "oui", 1) else "non"
    for k, i in UN_ZERO.items():
        if bien.get(k) is not None:
            f[i] = "1" if bien[k] in (True, "oui") or (isinstance(bien[k], (int, float)) and bien[k] > 0) else "0"
    if bien.get("dpe"):
        f["expDPE"] = str(bien["dpe"]).upper()
    if bien.get("parking") is not None:
        f["expParking"] = str(max(0, min(2, int(bien["parking"] or 0))))
    annexes = bien.get("annexes") or []
    terr = sum(float(a.get("surface") or 0) for a in annexes if a.get("categorie") in TERRASSES)
    jard = sum(float(a.get("surface") or 0) for a in annexes if a.get("categorie") == "jardin")
    if terr:
        f["expTerrasse"] = _s(terr)
    if jard or bien.get("jardin"):
        f["expJardin"] = _s(jard or bien.get("jardin"))
    occ = bien.get("occupation") or "libre"
    f["expOccupation"] = {"libre": "vacant", "vacant": "vacant", "proprietaire": "proprio", "proprio": "proprio",
                          "loue": "loue_meuble" if bien.get("meuble") else "loue_vide"}.get(occ, occ if occ in OPTIONS["expOccupation"] else "")
    if bien.get("loyer_annuel_hc"):
        f["expLoyer"] = _s(round(float(bien["loyer_annuel_hc"]) / 12, 2))   # l'application saisit le loyer mensuel
    elif bien.get("loyer_mensuel_hc"):
        f["expLoyer"] = _s(bien["loyer_mensuel_hc"])
    f["expFinalite"] = FINALITES.get(mission.get("finalite") or "vente", "vente")
    f["expDateValeur"] = date_valeur
    if mission.get("visite"):
        f["expVisite"] = VISITES.get(mission["visite"], "")
    droit = dos.get("droit") or {}
    f["expDroit"] = DROITS.get(droit.get("type") or "pleine_propriete", "pp")
    if droit.get("duree_annees"):
        f["expUsufDuree"] = _s(droit["duree_annees"])
    via = dos.get("viager")
    if via:
        f["expViager"] = via.get("mode") or "occupe"
        for n, t in enumerate((via.get("credirentiers") or [])[:2], 1):
            f[f"expViaSexe{n}"] = "H" if str(t.get("sexe", "F")).upper().startswith(("H", "M")) else "F"
            f[f"expViaAge{n}"] = _s(t.get("age"))
        for k, i in (("taux_technique", "expViaTaux"), ("loyer_mensuel", "expViaLoyer"), ("bouquet", "expViaBouquet")):
            if via.get(k) is not None:
                f[i] = _s(via[k])
    p = dos.get("ponderation") or {}
    for k, i in (("comparaison", "expPoidsComp"), ("capitalisation", "expPoidsCap"), ("cout", "expPoidsCRN")):
        if p.get(k) is not None:
            f[i] = _s(p[k])
    if dos.get("valeur_expert"):
        f["expValeurExpert"] = _s(dos["valeur_expert"])
    return f


# ── État chargé à l'adresse ──────────────────────────────────────────────────

def _loyer_commune(insee, type_bien, nb_pieces=2):
    """JS : getLoyerCommune. L'application passe le nombre de pièces du formulaire investisseur
    (`inp_nbpieces`, 2 par défaut) à la saisie de l'adresse : un 3 pièces y est lu comme un T1-T2."""
    if type_bien == "maison":
        rid, lib = RES["LOYERS_MAI"], "maison"
    elif nb_pieces <= 2:
        rid, lib = RES["LOYERS_APP12"], "appartement T1-T2"
    else:
        rid, lib = RES["LOYERS_APP3"], "appartement T3+"
    for r, l_ in ((rid, lib), (RES["LOYERS_APP"], "appartement (fallback)")):
        d = _tab(r, {"INSEE_C__exact": insee})
        if d:
            x = d[0]
            return {"loypredm2": x.get("loypredm2"), "lwr": x.get("lwr.IPm2"), "upr": x.get("upr.IPm2"),
                    "libgeo": x.get("LIBGEO"), "nbobs": x.get("nbobs_com"), "bienType": l_}
    return None


def _codes(insee):
    c = [insee]
    if insee and len(insee) == 5 and insee[:3] in ("751", "693", "132") and PLM.get(insee[:2]):
        c.append(PLM[insee[:2]])
    return c


def _zonage_tlv(insee):
    """JS : getZonageTLV."""
    for code in _codes(insee):
        d = _tab(RES["TLV_ZONAGE"], {"CODGEO25__exact": code})
        if d:
            x = d[0]
            z = x.get("Zonage TLV post décret 22/12/2025") or x.get("Zonage TLV 2023") or ""
            return {"tendue": "tendue" in z.lower() and "non" not in z.lower(), "zonage": z, "libgeo": x.get("LIBGEO"), "code": code}
    return None


def _f(v):
    try:
        return float(v) or 0
    except (TypeError, ValueError):
        return 0


def _dvf_stats(insee, dep):
    """JS : getDvfStats."""
    for code in _codes(insee):
        d = _tab(RES["DVF_STATS"], {"code_geo__exact": code, "echelle_geo__exact": "commune"})
        if d:
            x = d[0]
            dep_row = None
            if dep:
                dd = _tab(RES["DVF_STATS"], {"code_geo__exact": dep, "echelle_geo__exact": "departement"})
                dep_row = dd[0] if dd else None
            na, nm = _f(x.get("nb_ventes_whole_appartement")), _f(x.get("nb_ventes_whole_maison"))
            return {"nb_appartement": na, "nb_maison": nm, "nb_total": _f(x.get("nb_ventes_whole_apt_maison")) or (na + nm),
                    "med_app": _f(x.get("med_prix_m2_whole_appartement")) or None,
                    "med_mai": _f(x.get("med_prix_m2_whole_maison")) or None,
                    "libgeo": x.get("libelle_geo"), "code": x.get("code_geo"), "depRow": dep_row}
    return None


def _georisques(insee):
    """JS : getGeorisques → state.georisqueLevel."""
    j = _get(f"https://www.georisques.gouv.fr/api/v1/gaspar/risques?code_insee={insee}&page=1&page_size=20")
    total = j.get("total") or len(j.get("data") or [])
    return "Fort" if total >= 5 else "Modéré" if total >= 2 else "Faible"


def nuisances(lat, lon, rayon=500):
    """JS : getNuisances — points de nuisance (OpenStreetMap) et installations classées (Géorisques)."""
    q = (f'[out:json][timeout:15];('
         f'node["amenity"~"bar|restaurant|nightclub|pub|fast_food|place_of_worship|fuel"](around:{rayon},{lat},{lon});'
         f'node["railway"~"station|subway_entrance|halt"](around:{rayon},{lat},{lon});'
         f'way["railway"~"rail|subway|tram"](around:200,{lat},{lon});'
         f'node["shop"~"car_repair|funeral_directors"](around:{rayon},{lat},{lon});'
         f'way["landuse"~"industrial"](around:{rayon},{lat},{lon});'
         f'node["aeroway"~"aerodrome"](around:5000,{lat},{lon});'
         f'way["aeroway"~"aerodrome|runway"](around:5000,{lat},{lon});'
         f'way["highway"~"motorway|trunk"](around:200,{lat},{lon});'
         f');out body;>;out skel qt;')
    ov = icpe = None
    try:
        req = urllib.request.Request("https://overpass-api.de/api/interpreter",
                                     data=("data=" + urllib.parse.quote(q)).encode(), headers=AGENT)
        with urllib.request.urlopen(req, timeout=25) as r:
            ov = json.loads(r.read().decode("utf-8"))
    except Exception:
        ov = None
    try:
        icpe = _get(f"https://georisques.gouv.fr/api/v1/installations_classees?latlon={lon},{lat}&rayon={rayon}&page=1&page_size=20")
    except Exception:
        icpe = None
    if ov is None and icpe is None:
        return None
    ns = []
    if ov and ov.get("elements"):
        c = {k: [] for k in ("bar", "restaurant", "nightclub", "culte", "metro", "rail", "industrial", "airport", "highway", "other")}
        for el in ov["elements"]:
            t = el.get("tags") or {}
            a = t.get("amenity")
            if a in ("bar", "pub"):
                c["bar"].append(1)
            elif a == "nightclub":
                c["nightclub"].append(1)
            elif a in ("restaurant", "fast_food"):
                c["restaurant"].append(1)
            elif a == "place_of_worship":
                c["culte"].append(1)
            elif t.get("railway") in ("station", "subway_entrance", "halt"):
                c["metro"].append("aerien" if (t.get("location") == "elevated" or t.get("bridge") == "yes") else "souterrain")
            elif t.get("railway") in ("rail", "subway", "tram"):
                c["rail"].append(1)
            elif t.get("landuse") == "industrial":
                c["industrial"].append(1)
            elif t.get("aeroway"):
                c["airport"].append(1)
            elif t.get("highway") in ("motorway", "trunk"):
                c["highway"].append(1)
            elif a == "fuel" or t.get("shop") == "car_repair":
                c["other"].append(1)
        nb = len(c["bar"])
        if c["nightclub"]:
            ns.append({"cat": "Vie nocturne", "severity": "high", "n": len(c["nightclub"])})
        if nb > 3:
            ns.append({"cat": "Bars", "severity": "high" if nb > 8 else "medium", "n": nb})
        elif nb:
            ns.append({"cat": "Bars", "severity": "low", "n": nb})
        if len(c["restaurant"]) > 5:
            ns.append({"cat": "Restaurants", "severity": "low", "n": len(c["restaurant"])})
        if c["culte"]:
            ns.append({"cat": "Lieux de culte", "severity": "low", "n": len(c["culte"])})
        if "aerien" in c["metro"]:
            ns.append({"cat": "Métro aérien", "severity": "high", "n": c["metro"].count("aerien")})
        if any(m != "aerien" for m in c["metro"]):
            ns.append({"cat": "Métro", "severity": "medium", "n": sum(1 for m in c["metro"] if m != "aerien")})
        if c["rail"]:
            ns.append({"cat": "Voie ferrée", "severity": "high", "n": len(c["rail"])})
        if c["highway"]:
            ns.append({"cat": "Voie rapide", "severity": "high", "n": len(c["highway"])})
        if c["industrial"]:
            ns.append({"cat": "Zone industrielle", "severity": "medium", "n": len(c["industrial"])})
        if c["airport"]:
            ns.append({"cat": "Aérodrome", "severity": "high", "n": len(c["airport"])})
        if c["other"]:
            ns.append({"cat": "Autres", "severity": "low", "n": len(c["other"])})
    if icpe and icpe.get("data"):
        n = len(icpe["data"])
        ns.append({"cat": "ICPE", "severity": "high" if n > 3 else "medium", "n": n})
    return ns or None


def environnement(ns):
    """JS : _suggestEnvironnementFromNuisances."""
    ns = ns or []
    if any(n["cat"] in ("Voie ferrée", "Voie rapide", "Métro aérien", "Aérodrome") for n in ns):
        return "voie_ferree"
    if any(n["cat"] in ("Vie nocturne", "Bars", "Zone industrielle", "ICPE") and n["severity"] in ("high", "medium") for n in ns):
        return "boulevard"
    return "rue_calme"


def _essai(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return None


def etat(bien, pub, en_ligne=True):
    """L'état que l'application charge à la saisie de l'adresse (st)."""
    insee = str(bien.get("code_commune") or "")
    st = {"expNorme": "charte_fr", "terrainsDvf": None,
          "geo": {"label": bien.get("adresse_normalisee") or bien.get("adresse"), "citycode": insee,
                  "lat": bien["lat"], "lon": bien["lon"], "_geoSource": "ban"}}
    d = (pub or {}).get("dpe") or {}
    if d.get("etat") == "ok":
        st["dpe"] = {**(d.get("detail") or {}), "etiquette": d.get("valeur")}
        st["dpeAuto"] = True
    if en_ligne and insee:
        loy = _essai(_loyer_commune, insee, bien["type"])
        if loy:
            st["loyerm2"] = loy
            lp = loy.get("loypredm2") or 0
            st["tension"] = "Élevée" if lp > 20 else ("Moyenne" if lp > 15 else "Faible")
        tlv = _essai(_zonage_tlv, insee)
        if tlv:
            st["tlv"] = tlv
        dvf = _essai(_dvf_stats, insee, insee[:2])
        if dvf:
            st["dvf"] = dvf
        g = _essai(_georisques, insee)
        if g:
            st["georisqueLevel"] = g
    return st


# ── Ventes ───────────────────────────────────────────────────────────────────

def ventes(bien, lignes_dvf, maintenant_ms, en_ligne=True, iris_geojson=None, choix=None):
    """Le chemin de l'écran : route de la base interne, IRIS, filtre, plafond, tendance du secteur."""
    rows = S.lignes_base(lignes_dvf)
    out, ecartes = S.ventes_rayon(rows, bien["lat"], bien["lon"], bien["type"], float(bien["surface"]), maintenant_ms)
    if not out:
        raise HorsPerimetre("moins de 3 ventes à 1 km : l'application passe alors à une autre source de ventes")
    iris = None
    if en_ligne or iris_geojson is not None:
        iris = _essai(S.iris_autour, bien["lat"], bien["lon"], iris_geojson)
    for i, c in enumerate(out):
        c["_key"] = f"{c['datemut']}|{c['valeurfonc']}|{c['sbati']}|{c.get('l_adresse') or i}"
        c["_selected"] = True
    S.filtrer(out, float(bien["surface"]), {"expBienType": bien["type"]}, iris, maintenant_ms)
    comps, meta = S.plafonner(out, float(bien["surface"]), bien["type"] != "maison", iris, maintenant_ms)
    # l'expert coche ou décoche une vente à l'écran (identifiant : la clé `_key` de l'application)
    ch = choix or {}
    for c in comps:
        if c["_key"] in (ch.get("exclure") or {}):
            c["_selected"] = False
        elif c["_key"] in (ch.get("inclure") or {}):
            c["_selected"] = True
    taux, src = S.tendance_secteur(bien["lat"], bien["lon"], bien.get("code_commune"), bien["type"], maintenant_ms, en_ligne)
    meta["tauxAnnuelSecteur"] = taux
    return comps, meta, {"iris": (iris or {}).get("sujet"), "tendance_source": src, "ecartes_prix_bas": len(ecartes),
                         "lignes": len(rows)}


# ── Calcul ───────────────────────────────────────────────────────────────────

DECOTES_APPLI = ("etage", "bruit", "visavis", "luminosite", "vue", "plan", "standing", "exposition", "surface_typo",
                 "localisation", "etat_interieur", "dpe", "vetuste_immeuble", "copropriete", "occupation",
                 "juridique", "technique", "liquidite")


def evaluer(dos, bien, pub, date_valeur, lignes_dvf, en_ligne=True, maintenant_ms=None, nuis=None):
    """Valeur de l'application pour ce dossier.

    `maintenant_ms` : l'horloge (l'application prend l'heure du calcul ; un dossier peut la figer
    par `"horloge": "AAAA-MM-JJTHH:MM:SSZ"`)."""
    now = maintenant_ms if maintenant_ms is not None else (
        date_parse(dos["horloge"]) if dos.get("horloge") else time.time() * 1000)
    f = champs(dos, bien, date_valeur)
    if not bien.get("environnement"):
        if nuis is None and en_ligne:
            nuis = nuisances(bien["lat"], bien["lon"])
        if nuis is not None:
            f["expEnvironnement"] = environnement(nuis)
    st = etat(bien, pub, en_ligne)
    comps, meta, info = ventes(bien, lignes_dvf, now, en_ligne, choix=dos.get("comparables_choix"))
    entree = {"f": f, "st": st, "docsCount": 0, "comparables": comps, "compMeta": meta, "mode": "expertise", "opts": []}
    calc = json.loads(json.dumps(entree))
    r = calculer_expertise(calc, now)            # le moteur indexe les ventes sur `calc` (prix au m² indexé)
    if r.get("error"):
        raise HorsPerimetre(r.get("message") or r["error"])
    forcees = {k: float(v["valeur"] if isinstance(v, dict) else v) for k, v in (dos.get("decotes") or {}).items()
               if k in DECOTES_APPLI}
    g = appliquer_grille(entree, r, now, forcees)
    spread = 0.15 if r.get("atypique") else 0.08     # JS : _demiFourchette (logement)
    vf = g["valeurFinale"]
    return {"entree": entree, "resultat": r, "grille": g, "valeur": vf,
            "fourchette": [round(vf * (1 - spread)), round(vf * (1 + spread))],
            "comparables": calc["comparables"], "meta": meta, "info": info, "nuisances": nuis, "forcees": forcees, "horloge": now}
