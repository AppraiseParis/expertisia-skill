"""Données publiques autour du bien, interrogées en direct, sans clé ni inscription.

Chaque fonction rend un dictionnaire qui porte TOUJOURS sa provenance :
  {"etat": "ok", "valeur": …, "detail": {…}, "source": "…", "url": "…", "millesime": "…", "consulte_le": "AAAA-MM-JJ"}
ou, si l'appel échoue ou que la commune n'est pas couverte :
  {"etat": "indisponible", "raison": "…", "source": "…", "url": "…", "consulte_le": "…"}
Jamais d'échec silencieux : une donnée absente est écrite « indisponible » au rapport, avec la raison.

Ces données décrivent. Elles ne fixent ni la valeur ni le loyer du bien : un loyer d'annonce
est une référence affichée avec sa source, jamais un loyer proposé à la place de l'utilisateur.

Sources (toutes publiques) : API tabulaire de data.gouv.fr (DGFiP, DHUP, zonage TLV, DVF,
LOVAC), API DPE de l'ADEME, BRGM (argiles), plateforme geo-ide de l'État (bruit), ANFR
(antennes), INSEE (populations, IRL).

Usage : python -m immo_commun.donnees --insee 75111 --lat 48.8648 --lon 2.3685 --type appartement --pieces 3
"""
import argparse
import datetime as dt
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request

AGENT = {"User-Agent": "immo-skill/0.5"}
TABULAIRE = "https://tabular-api.data.gouv.fr/api/resources/{rid}/data/?{q}"
# Ressources data.gouv.fr. Un producteur peut republier sous un autre identifiant : en cas de
# 404, la donnée sort « indisponible » avec la raison, et l'identifiant se corrige ici.
RES = {
    "fiscalite": ("f48d0fcc-f732-445d-ba2d-886ec4952bce", "https://www.data.gouv.fr/datasets/fiscalite-locale-des-particuliers"),
    "tlv": ("efe71da1-15f8-4526-bcb8-5b9a9419c58c", "https://www.data.gouv.fr/datasets/liste-des-communes-selon-le-zonage-tlv-1"),
    "loyers_app": ("55b34088-0964-415f-9df7-d87dd98a09be", "https://www.data.gouv.fr/datasets/carte-des-loyers-indicateurs-de-loyers-dannonce-par-commune-en-2025"),
    "loyers_app12": ("14a1fe11-b2d1-49b3-9f6b-83d12df9482c", "https://www.data.gouv.fr/datasets/carte-des-loyers-indicateurs-de-loyers-dannonce-par-commune-en-2025"),
    "loyers_app3": ("5e3b28a4-cf56-43a3-ae79-43cceeb27f8c", "https://www.data.gouv.fr/datasets/carte-des-loyers-indicateurs-de-loyers-dannonce-par-commune-en-2025"),
    "loyers_mai": ("129f764d-b613-44e4-952c-5ff50a8c9b73", "https://www.data.gouv.fr/datasets/carte-des-loyers-indicateurs-de-loyers-dannonce-par-commune-en-2025"),
    "dvf_stats": ("851d342f-9c96-41c1-924a-11a7a7aae8a6", "https://www.data.gouv.fr/datasets/statistiques-dvf"),
    "lovac": ("2e0417b4-902d-4c60-90e7-bf5df148cb87", "https://www.data.gouv.fr/datasets/logements-vacants-du-parc-prive-par-commune"),
}
DPE_JEU = "meg-83tjwtg8dyz4vv7h1dqe"   # ADEME « DPE logements existants (depuis juillet 2021) »
DPE_API = "https://data.ademe.fr/data-fair/api/v1/datasets/" + DPE_JEU + "/lines?"
BRGM = "https://geoservices.brgm.fr/risques"
ANFR = "https://data.anfr.fr/d4c/api/records/1.0/search/"
MELODI = "https://api.insee.fr/melodi/data/DS_POPULATIONS_HISTORIQUES"
BDM = "https://bdm.insee.fr/series/sdmx/data/SERIES_BDM/{serie}?lastNObservations={n}"
# Paris, Lyon, Marseille : certaines bases ne connaissent que la commune, pas l'arrondissement.
PLM = {"75": "75056", "69": "69123", "13": "13055"}


def _aujourdhui():
    return dt.date.today().isoformat()


def ok(valeur, source, url, millesime, **detail):
    return {"etat": "ok", "valeur": valeur, "detail": detail, "source": source, "url": url,
            "millesime": millesime, "consulte_le": _aujourdhui()}


def indisponible(raison, source, url):
    return {"etat": "indisponible", "raison": raison, "source": source, "url": url, "consulte_le": _aujourdhui()}


def _get(url, texte=False, timeout=30):
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=timeout) as r:
        t = r.read().decode("utf-8", "replace")
    return t if texte else json.loads(t)


def _tab(cle, filtres, n=2):
    rid, _ = RES[cle]
    q = urllib.parse.urlencode({**filtres, "page_size": n})
    return (_get(TABULAIRE.format(rid=rid, q=q)).get("data") or [])


def _codes(insee):
    """Code de l'arrondissement puis de la commune (Paris, Lyon, Marseille)."""
    c = [insee]
    m = PLM.get(str(insee)[:2])
    if m and insee != m and str(insee)[:3] in ("751", "693", "132"):
        c.append(m)
    return c


def _f(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def protege(source, url):
    """Décorateur : toute exception devient « indisponible », avec la raison."""
    def deco(fn):
        def f(*a, **k):
            try:
                return fn(*a, **k)
            except Exception as e:  # réseau, format inattendu : jamais silencieux
                return indisponible(f"{type(e).__name__} : {e}"[:200], source, url)
        f.__name__ = fn.__name__
        f.__doc__ = fn.__doc__
        return f
    return deco


# ── 1. Taxe foncière ─────────────────────────────────────────────────────────
SRC_TF = "DGFiP — Fiscalité locale des particuliers (taux global de taxe foncière sur les propriétés bâties)"


@protege(SRC_TF, RES["fiscalite"][1])
def taxe_fonciere(insee):
    """Taux global TFB de la commune, exercice le plus récent (en %)."""
    for code in _codes(insee):
        lignes = _tab("fiscalite", {"INSEE COM__exact": code}, 5)
        if lignes:
            l = max(lignes, key=lambda x: x.get("EXERCICE") or 0)
            t = _f(l.get("Taux_Global_TFB"))
            if t is None:
                break
            return ok(t, SRC_TF, RES["fiscalite"][1], f"exercice {l.get('EXERCICE')}", commune=l.get("LIBCOM"), code=code)
    return indisponible("commune absente du fichier de la DGFiP", SRC_TF, RES["fiscalite"][1])


def estimer_taxe_fonciere(taux, surface, type_bien, tarifs):
    """Estimation indicative : surface × tarif cadastral moyen × 50 % × taux. Hors avis d'imposition."""
    tarif = tarifs["maison" if type_bien == "maison" else "appartement"]
    return round(surface * tarif * tarifs.get("abattement", 0.5) * taux / 100)


# ── 2. Zone tendue (zonage TLV) ──────────────────────────────────────────────
SRC_TLV = "Zonage TLV des communes, décret n° 2025-1267 du 22 décembre 2025"


@protege(SRC_TLV, RES["tlv"][1])
def zonage_tlv(insee):
    for code in _codes(insee):
        lignes = _tab("tlv", {"CODGEO25__exact": code}, 1)
        if lignes:
            l = lignes[0]
            z = l.get("Zonage TLV post décret 22/12/2025") or l.get("Zonage TLV 2023") or ""
            tendue = "tendue" in z.lower() and "non" not in z.lower()
            return ok(tendue, SRC_TLV, RES["tlv"][1], "zonage en vigueur", zonage=re.sub(r"^\s*\d+\.\s*", "", z), commune=l.get("LIBGEO"))
    return ok(False, SRC_TLV, RES["tlv"][1], "zonage en vigueur", zonage="commune hors zonage tendu")


# ── 2 bis. Encadrement du niveau des loyers ──────────────────────────────────
SRC_ENC = "Encadrement des loyers : arrêtés préfectoraux (loi ELAN, art. 140, prolongé jusqu'en 2028)"
URL_ENC = "https://www.service-public.fr/particuliers/vosdroits/F1314"
SRC_ENC_PARIS = "Ville de Paris — loyers de référence de l'encadrement (arrêté préfectoral annuel)"
URL_ENC_PARIS = "https://opendata.paris.fr/explore/dataset/logement-encadrement-des-loyers/"
API_ENC_PARIS = "https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/logement-encadrement-des-loyers/records?"
# Hors Paris : référentiel national des loyers de référence (9 territoires, un seul format, chaque ligne
# renvoyant à l'arrêté préfectoral d'origine), publié sur data.gouv.fr sous licence ODbL.
SRC_ENC_NAT = "Référentiel national des loyers de référence de l'encadrement (Loyer Conforme, data.gouv.fr, ODbL)"
URL_ENC_NAT = "https://www.data.gouv.fr/datasets/encadrement-des-loyers-loyers-de-reference-de-toutes-les-villes-encadrees-depuis-2019"
RES_ENC_LOYERS = "aa1212cb-54c9-45e9-b6f4-3aad6386dcd7"
RES_ENC_COMMUNES = "da44ea17-aa88-4991-a711-d7be981bcadb"
ZONAGES_ENC = "https://loyerconforme.com/open-data/encadrement-des-loyers/zonages.geojson"


def _est_paris(insee):
    return bool(re.match(r"^751(0[1-9]|1\d|20)$", str(insee or ""))) or str(insee) == "75056"


def _epoque(annee):
    if not annee:
        return None
    a = int(annee)
    return "Avant 1946" if a < 1946 else "1946-1970" if a <= 1970 else "1971-1990" if a <= 1990 else "Apres 1990"


@protege(SRC_ENC, URL_ENC)
def encadrement(insee, lat=None, lon=None, pieces=None, annee_construction=None, meuble=False, type_bien="appartement"):
    """Loyer de référence majoré (plafond, €/m²/mois hors charges) du secteur du bien : Paris par l'open data de la
    Ville, les autres territoires par le référentiel national. Jamais de plafond inventé : faute de secteur ou de
    ligne, la donnée le dit."""
    if _est_paris(insee):
        if lat is None or lon is None:
            return ok(True, SRC_ENC_PARIS, URL_ENC_PARIS, "arrêté en vigueur", territoire="Paris", plafond=None)
        return _encadrement_paris(lat, lon, pieces, annee_construction, meuble)
    return _encadrement_national(insee, lat, lon, pieces, annee_construction, meuble, type_bien)


def _encadrement_paris(lat, lon, pieces, annee_construction, meuble):
    filtre = [f"intersects(geo_shape, geom'POINT({lon:.6f} {lat:.6f})')", f"piece={min(max(int(pieces or 1), 1), 4)}",
              f"meuble_txt='{'meublé' if meuble else 'non meublé'}'"]
    ep = _epoque(annee_construction)
    if ep:
        filtre.append(f"epoque='{ep}'")
    q = urllib.parse.urlencode({"where": " and ".join(filtre), "order_by": "annee desc", "limit": 8,
                                "select": "annee,nom_quartier,epoque,ref,max,min"})
    res = _get(API_ENC_PARIS + q).get("results") or []
    if not res:
        return indisponible("aucun loyer de référence trouvé pour ce quartier", SRC_ENC_PARIS, URL_ENC_PARIS)
    an = res[0]["annee"]
    res = [r for r in res if r["annee"] == an]
    haut = max(r["max"] for r in res)  # époque inconnue : le plafond le plus élevé du quartier, signalé
    return ok(True, SRC_ENC_PARIS, URL_ENC_PARIS, f"arrêté {an}", territoire="Paris", plafond=haut,
              reference=max(r["ref"] for r in res), quartier=res[0].get("nom_quartier"),
              epoque=ep or "inconnue (plafond le plus élevé des époques)", pieces=min(int(pieces or 1), 4),
              meuble=bool(meuble))


def _dans_anneau(x, y, anneau):
    dedans = False
    for (x1, y1), (x2, y2) in zip(anneau, anneau[1:] + anneau[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            dedans = not dedans
    return dedans


def dans_geometrie(lon, lat, g):
    """Point dans un Polygon ou MultiPolygon GeoJSON (trous compris)."""
    polys = [g["coordinates"]] if g.get("type") == "Polygon" else g.get("coordinates") or [] if g.get("type") == "MultiPolygon" else []
    return any(_dans_anneau(lon, lat, p[0]) and not any(_dans_anneau(lon, lat, h) for h in p[1:]) for p in polys if p)


def _zonages(duree_jours=30):
    """Carte des zones (1,6 Mo), gardée un mois dans le dossier temporaire pour ne pas la recharger à chaque dossier."""
    import tempfile
    import time
    f = os.path.join(tempfile.gettempdir(), "immo-encadrement-zonages.geojson")
    if not os.path.exists(f) or time.time() - os.path.getmtime(f) > duree_jours * 86400:
        d = _get(ZONAGES_ENC)
        with open(f, "w", encoding="utf-8") as h:
            json.dump(d, h)
        return d
    with open(f, encoding="utf-8") as h:
        return json.load(h)


def _encadrement_national(insee, lat, lon, pieces, annee_construction, meuble, type_bien):
    rid = RES_ENC_COMMUNES
    com = _get(TABULAIRE.format(rid=rid, q=urllib.parse.urlencode({"code_insee__exact": insee, "page_size": 1}))).get("data") or []
    if not com:
        return ok(False, SRC_ENC_NAT, URL_ENC_NAT, "référentiel en vigueur", territoire=None)
    c = com[0]
    terr, zones = c["territoire"], [z for z in str(c.get("zones") or "").split("|") if z]
    base = dict(territoire=c.get("territoire_nom"), commune=c.get("nom"))
    zone, note = (zones[0] if len(zones) == 1 and zones[0] != "commune" else None), None
    if zone is None and lat is not None and lon is not None:
        for f in _zonages().get("features") or []:
            pr = f.get("properties") or {}
            if pr.get("territoire") == terr and dans_geometrie(lon, lat, f.get("geometry") or {}):
                zone = str(pr.get("zone"))
                break
    if zone is None and zones and all(z != "commune" for z in zones):
        note = "secteur exact non déterminé, plafond le plus élevé des secteurs de la commune"
    elif zone is None:
        return ok(True, SRC_ENC_NAT, URL_ENC_NAT, "référentiel en vigueur", plafond=None, **base,
                  raison="secteur du bien introuvable dans la carte des zones")
    p = min(max(int(pieces or 1), 1), 4)
    lignes = []
    for z in ([zone] if zone else zones):
        q = {"territoire__exact": terr, "zone__exact": z, "nombre_pieces__exact": p,
             "meuble__exact": "true" if meuble else "false", "millesime__sort": "desc", "page_size": 40}
        lignes += _get(TABULAIRE.format(rid=RES_ENC_LOYERS, q=urllib.parse.urlencode(q))).get("data") or []
    auj = _aujourdhui()
    lignes = [l for l in lignes if str(l.get("date_debut") or "") <= auj]
    if not lignes:
        return indisponible("aucun loyer de référence en vigueur pour ce secteur", SRC_ENC_NAT, URL_ENC_NAT)
    mil = max(l["millesime"] for l in lignes)
    lignes = [l for l in lignes if l["millesime"] == mil]
    typ = [l for l in lignes if l.get("type_logement") == ("maison" if type_bien == "maison" else "appartement")]
    lignes = typ or [l for l in lignes if l.get("type_logement") == "tous"] or lignes
    if annee_construction:
        a = int(annee_construction)
        ep = [l for l in lignes if (l.get("annee_construction_min") or 0) <= a <= (l.get("annee_construction_max") or 9999)]
        lignes = ep or lignes
    haut = max(lignes, key=lambda l: l["loyer_reference_majore"])
    epoque = haut.get("epoque_construction") if annee_construction and len({l.get("epoque_construction") for l in lignes}) == 1 \
        else "inconnue (plafond le plus élevé des époques)"
    return ok(True, SRC_ENC_NAT + (f", d'après l'arrêté du {_jma(haut.get('arrete_date'))}" if haut.get("arrete_date") else ""),
              haut.get("source_url") or URL_ENC_NAT, f"millésime {mil}", plafond=haut["loyer_reference_majore"],
              reference=haut["loyer_reference"],
              quartier=(c.get("nom") if note else haut.get("quartier_nom") or haut.get("zone_nom") or f"zone {zone}"),
              epoque=epoque, pieces=p, meuble=bool(meuble), note=note, referentiel=URL_ENC_NAT, **base)


# ── 3. Loyers d'annonce (DHUP) ───────────────────────────────────────────────
SRC_LOY = "DHUP — Carte des loyers, indicateurs de loyers d'annonce par commune (2025)"


@protege(SRC_LOY, RES["loyers_app"][1])
def loyers_annonce(insee, type_bien="appartement", pieces=None):
    """Loyer d'annonce prédit (€/m²/mois charges comprises) et son intervalle. Référence, pas proposition."""
    cle = "loyers_mai" if type_bien == "maison" else ("loyers_app12" if (pieces or 2) <= 2 else "loyers_app3")
    lib = {"loyers_mai": "maison", "loyers_app12": "appartement 1-2 pièces", "loyers_app3": "appartement 3 pièces et plus"}[cle]
    for c, l_ in ((cle, lib), ("loyers_app", "appartement, tous types")):
        lignes = _tab(c, {"INSEE_C__exact": insee}, 1)
        if lignes:
            l = lignes[0]
            return ok(round(_f(l.get("loypredm2")), 2), SRC_LOY, RES[c][1], "2025",
                      bas=round(_f(l.get("lwr.IPm2")), 2), haut=round(_f(l.get("upr.IPm2")), 2),
                      observations=l.get("nbobs_com"), commune=l.get("LIBGEO"), segment=l_, maille=l.get("TYPPRED"))
    return indisponible("commune non couverte par la carte des loyers", SRC_LOY, RES["loyers_app"][1])


# ── 4. DPE par adresse (ADEME) ───────────────────────────────────────────────
PARTICULES = {"de", "du", "des", "la", "le", "les", "et", "sur", "aux", "au", "en"}


def _casse_ban(voie):
    """« rue de la roquette » → « Rue de la Roquette », comme l'écrit la Base adresse nationale."""
    mots = re.split(r"(\s+|-|')", voie.strip().lower())
    out = []
    for i, w in enumerate(mots):
        if not w.strip() or w in ("-", "'") or (i and w in PARTICULES) or (w in ("d", "l") and i + 1 < len(mots) and mots[i + 1] == "'"):
            out.append(w)
        else:
            out.append(w[:1].upper() + w[1:])
    return "".join(out)


def _plat(t):
    import unicodedata
    t = unicodedata.normalize("NFD", str(t or "").lower())
    return re.sub(r"\s+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn")).strip()


SRC_DPE = "ADEME — DPE des logements existants (depuis juillet 2021)"
URL_DPE = "https://data.ademe.fr/datasets/dpe03existant"
DPE_CHAMPS = "etiquette_dpe,etiquette_ges,date_etablissement_dpe,adresse_ban,surface_habitable_logement,numero_dpe"


@protege(SRC_DPE, URL_DPE)
def dpe(adresse, insee, surface=None, numero=None):
    """DPE à l'adresse : par numéro s'il est connu, sinon numéro + voie ; en copropriété, le plus proche en surface."""
    if numero:
        qs = f'numero_dpe:"{str(numero).strip().upper()}"'
    else:
        m = re.match(r"^\s*(\d+\s?(?:bis|ter|quater)?[a-z]?)\s*,?\s+(.+)$", str(adresse or ""), re.I)
        if not m or not insee:
            return indisponible("adresse sans numéro de voie : DPE non recherché", SRC_DPE, URL_DPE)
        voie = re.sub(r",?\s*\b\d{5}\b.*$", "", m.group(2)).strip()
        base = f'code_insee_ban:"{insee}" AND numero_voie_ban:"{m.group(1).strip()}"'
        qs = f'{base} AND nom_rue_ban:"{_casse_ban(voie)}"'
    d = _get(DPE_API + urllib.parse.urlencode({"size": 30, "qs": qs, "select": DPE_CHAMPS}))
    res = d.get("results") or []
    if not res and not numero:
        # la recherche respecte la casse de la BAN : repli sur le numéro, voie comparée sans casse ni accent
        d = _get(DPE_API + urllib.parse.urlencode({"size": 1000, "qs": base, "select": DPE_CHAMPS}))
        res = [x for x in d.get("results") or [] if _plat(voie) in _plat(x.get("adresse_ban"))]
        d = {"total": len(res)}
    if not res:
        return indisponible("aucun DPE publié à cette adresse", SRC_DPE, URL_DPE)
    choisi, mode = None, "le plus récent à l'adresse"
    if surface:
        p = min(res, key=lambda x: abs((_f(x.get("surface_habitable_logement")) or 0) - surface))
        if abs((_f(p.get("surface_habitable_logement")) or 0) - surface) <= 0.15 * surface:
            choisi, mode = p, "surface la plus proche (± 15 %)"
    if numero:
        mode = "numéro de DPE"
    choisi = choisi or max(res, key=lambda x: x.get("date_etablissement_dpe") or "")
    etiq = {x.get("etiquette_dpe") for x in res if x.get("etiquette_dpe")}
    return ok(choisi.get("etiquette_dpe"), SRC_DPE, URL_DPE, f"DPE du {_jma(choisi.get('date_etablissement_dpe'))}",
              ges=choisi.get("etiquette_ges"), date=choisi.get("date_etablissement_dpe"), numero=choisi.get("numero_dpe"),
              surface=choisi.get("surface_habitable_logement"), adresse=choisi.get("adresse_ban"),
              dpe_a_l_adresse=d.get("total", len(res)), choix=mode,
              ambigu=len(etiq) > 1 and mode == "le plus récent à l'adresse")


# ── 5. Risques et nuisances ──────────────────────────────────────────────────
SRC_ARG = "BRGM — carte d'exposition au retrait-gonflement des argiles"
URL_ARG = "https://www.georisques.gouv.fr/risques/retrait-gonflement-des-argiles"


@protege(SRC_ARG, URL_ARG)
def argiles(lat, lon):
    d = 0.0012
    q = urllib.parse.urlencode({
        "SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetFeatureInfo", "LAYERS": "ALEARG_REALISE",
        "QUERY_LAYERS": "ALEARG_REALISE", "SRS": "EPSG:4326",
        "BBOX": ",".join(f"{v:.6f}" for v in (lon - d, lat - d, lon + d, lat + d)),
        "WIDTH": 101, "HEIGHT": 101, "X": 50, "Y": 50, "INFO_FORMAT": "text/plain", "FEATURE_COUNT": 3})
    t = _get(f"{BRGM}?{q}", texte=True)
    # une page d'erreur n'est jamais lue comme « hors zone »
    if not re.search(r"GetFeatureInfo results|Layer 'ALEARG_REALISE'", t):
        return indisponible("réponse inattendue du service du BRGM", SRC_ARG, URL_ARG)
    niv = [int(n) for n in re.findall(r"niveau\s*=\s*'(\d)'", t) if 1 <= int(n) <= 3]
    n = max(niv) if niv else 0
    lib = {0: "hors zone exposée", 1: "faible", 2: "moyen", 3: "fort"}[n]
    return ok(lib, SRC_ARG, URL_ARG, "carte en vigueur", niveau=n, etude_geotechnique=n >= 2)


SRC_BRUIT = "Cartes de bruit stratégiques de l'État, type A, indice Lden, 4ᵉ échéance (plateforme geo-ide)"
URL_BRUIT = "https://www.data.gouv.fr/datasets/?q=carte%20de%20bruit%20strat%C3%A9gique"
LIMITE_LDEN = {"route": 68, "fer": 73}


def _couches_bruit():
    with open(os.path.join(os.path.dirname(__file__), "donnees_publiques", "bruit_couches.json"), encoding="utf-8") as f:
        return json.load(f)


def _db(v):
    m = re.search(r"(\d{2})(?:[.,]\d+)?", str(v or ""))
    n = int(m.group(1)) if m else None
    return n if n and 45 <= n <= 90 else None


@protege(SRC_BRUIT, URL_BRUIT)
def bruit(lat, lon, departement):
    couches = _couches_bruit().get(str(departement or "")[:3 if str(departement).startswith("97") else 2]) or []
    if not couches:
        return indisponible("aucune carte de bruit interrogeable publiée pour ce département", SRC_BRUIT, URL_BRUIT)
    d, par_src, echecs = 0.00002, {}, 0
    for c in couches:
        q = urllib.parse.urlencode({"SERVICE": "WFS", "VERSION": "1.1.0", "REQUEST": "GetFeature", "TYPENAME": c["couche"],
                                    "SRSNAME": "EPSG:4326", "PROPERTYNAME": c["champ"], "MAXFEATURES": 20,
                                    "BBOX": ",".join(f"{v:.6f}" for v in (lat - d, lon - d, lat + d, lon + d)) + ",EPSG:4326"})
        try:
            t = _get(f"{c['map']}&{q}", texte=True)
            if re.search(r"ExceptionReport|ServiceException", t) or "FeatureCollection" not in t:
                raise ValueError("réponse inattendue")
        except Exception:
            echecs += 1
            continue
        dbs = [x for x in (_db(v) for v in re.findall(rf"<ms:{c['champ']}>([^<]*)</ms:{c['champ']}>", t)) if x]
        s = par_src.setdefault(c["source"], None)
        if dbs and (s is None or max(dbs) > s):
            par_src[c["source"]] = max(dbs)
    if echecs == len(couches):
        return indisponible("services cartographiques de l'État injoignables", SRC_BRUIT, URL_BRUIT)
    dbs = [v for v in par_src.values() if v]
    mx = max(dbs) if dbs else None
    return ok(f"{mx}-{mx + 5} dB(A) Lden" if mx else "sous 55 dB(A) Lden pour les infrastructures cartographiées",
              SRC_BRUIT, URL_BRUIT, "4ᵉ échéance", max_db=mx, partiel=echecs > 0,
              par_source={k: v for k, v in par_src.items()},
              depasse_limite=any(v and v >= LIMITE_LDEN.get(k, 99) for k, v in par_src.items()))


SRC_ANT = "ANFR — observatoire des réseaux mobiles"
URL_ANT = "https://data.anfr.fr/"


def _dist(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return round(2 * 6371000 * math.asin(math.sqrt(h)))


@protege(SRC_ANT, URL_ANT)
def antennes(lat, lon, rayon=500):
    # virgules du filtre laissées littérales : encodées, l'API répond « error » et zéro résultat
    d = _get(f"{ANFR}?dataset=observatoire_2g_3g_4g&rows=1000&geofilter.distance={lat:.6f},{lon:.6f},{rayon}")
    if d.get("status") == "error":
        return indisponible("requête refusée par l'observatoire de l'ANFR", SRC_ANT, URL_ANT)
    sites, maj = {}, ""
    for r in d.get("records") or []:
        f = r.get("fields") or {}
        m = re.match(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)", str(f.get("coordonnees") or ""))
        if not m:
            continue
        la, lo = float(m.group(1)), float(m.group(2))
        s = sites.setdefault(str(f.get("sup_id") or f"{la},{lo}"), {"distance_m": _dist(lat, lon, la, lo), "service": False})
        if re.search(r"op[ée]rationnel|en service", str(f.get("statut") or ""), re.I):
            s["service"] = True
        maj = max(maj, str(f.get("date_maj") or ""))
    actifs = sorted(s["distance_m"] for s in sites.values() if s["service"])
    return ok(len(actifs), SRC_ANT, URL_ANT, f"mise à jour du {maj[:10]}" if maj else "mensuelle",
              rayon_m=rayon, plus_proche_m=actifs[0] if actifs else None,
              a_moins_de_100m=sum(1 for x in actifs if x <= 100), projets=sum(1 for s in sites.values() if not s["service"]))


# ── 6. Contexte de marché ────────────────────────────────────────────────────
SRC_DVFS = "Statistiques DVF agrégées par commune (data.gouv.fr)"


@protege(SRC_DVFS, RES["dvf_stats"][1])
def statistiques_dvf(insee):
    for code in _codes(insee):
        lignes = _tab("dvf_stats", {"code_geo__exact": code, "echelle_geo__exact": "commune"}, 1)
        if lignes:
            l = lignes[0]
            return ok(int(_f(l.get("nb_ventes_whole_apt_maison")) or 0), SRC_DVFS, RES["dvf_stats"][1], "cumul publié",
                      appartements=int(_f(l.get("nb_ventes_whole_appartement")) or 0),
                      maisons=int(_f(l.get("nb_ventes_whole_maison")) or 0),
                      mediane_m2_appartement=_f(l.get("med_prix_m2_whole_appartement")),
                      mediane_m2_maison=_f(l.get("med_prix_m2_whole_maison")), commune=l.get("libelle_geo"))
    return indisponible("commune absente des statistiques DVF", SRC_DVFS, RES["dvf_stats"][1])


SRC_LOVAC = "LOVAC — logements vacants du parc privé (DGFiP, Cerema)"


@protege(SRC_LOVAC, RES["lovac"][1])
def vacance(insee):
    """Taux de vacance du parc privé, dernière année qui porte à la fois des vacants et un total."""
    ligne = None
    for col in ("CODGEO_27", "CODGEO_26", "CODGEO_25"):  # le producteur renomme la colonne à chaque millésime
        try:
            ls = _tab("lovac", {col + "__exact": insee}, 1)
        except Exception:
            continue
        if ls:
            ligne = ls[0]
            break
    if not ligne:
        return indisponible("commune absente de LOVAC (ou secret statistique)", SRC_LOVAC, RES["lovac"][1])
    for a in sorted({m.group(1) for k in ligne for m in [re.match(r"^pp_vacant_(\d{2})$", k)] if m}, reverse=True):
        total = _f(ligne.get(f"ff_pp_total_{a}") or ligne.get(f"pp_total_{a}"))
        v = _f(ligne.get(f"pp_vacant_{a}"))
        if total and v is not None:
            v2 = _f(ligne.get(f"pp_vacant_plus_2ans_{a}")) or 0
            return ok(round(v / total * 100, 1), SRC_LOVAC, RES["lovac"][1], f"20{a}",
                      parc_prive=int(total), vacants=int(v), vacants_plus_2ans=int(v2),
                      taux_plus_2ans=round(v2 / total * 100, 1))
    return indisponible("aucune année complète dans LOVAC pour cette commune", SRC_LOVAC, RES["lovac"][1])


SRC_POP = "INSEE — populations municipales historiques (API Melodi)"
URL_POP = "https://www.insee.fr/fr/statistiques/fichier/3698339/"


@protege(SRC_POP, URL_POP)
def population(insee):
    n = int(insee) if str(insee).isdigit() else 0
    arm = 75101 <= n <= 75120 or 69381 <= n <= 69389 or 13201 <= n <= 13216
    d = _get(f"{MELODI}?GEO={'ARM' if arm else 'COM'}-{insee}&maxResult=200")
    serie = {}
    for o in d.get("observations") or []:
        if (o.get("dimensions") or {}).get("POPREF_MEASURE", "PMUN") != "PMUN":
            continue
        v = ((o.get("measures") or {}).get("OBS_VALUE_NIVEAU") or {}).get("value")
        if v is not None:
            serie[int(o["dimensions"]["TIME_PERIOD"])] = v
    if not serie:
        return indisponible("aucune série de population pour ce territoire", SRC_POP, URL_POP)
    der = max(serie)

    def evo(ans):
        ref = max((a for a in serie if a <= der - ans), default=None)
        return round((serie[der] / serie[ref] - 1) * 100, 1) if ref else None
    return ok(int(serie[der]), SRC_POP, URL_POP, str(der), evolution_5_ans_pct=evo(5), evolution_10_ans_pct=evo(10))


SRC_DEMO = "INSEE — recensement de la population : âge, naissances et décès (API Melodi)"
URL_DEMO = "https://api.insee.fr/melodi/data/DS_RP_POPULATION_PRINC"
MELODI_AGE = "https://api.insee.fr/melodi/data/DS_RP_POPULATION_PRINC"
MELODI_SH = "https://api.insee.fr/melodi/data/DS_RP_SERIE_HISTORIQUE"


def lire_dynamique(iv, evol_an):
    """Règles de lecture — identiques dans renta, Expertisia, AVM et les sites .immo.
       « fragile » : la commune perd des habitants ET compte plus de 65 ans que de moins de 20 ans."""
    if iv is None or evol_an is None:
        return "inconnue", ""
    declin, vieux = evol_an <= -0.003, iv >= 100
    if declin and vieux:
        return "fragile", "population en baisse et vieillissante : la demande future se renouvelle mal"
    if declin:
        return "en déclin", "la commune perd des habitants"
    if vieux:
        return "vieillissante", "plus de 65 ans que de moins de 20 ans, mais la population se maintient"
    if evol_an >= 0.003:
        return "dynamique", "population en hausse et plutôt jeune"
    return "stable", "population stable, structure d'âge proche de la moyenne"


@protege(SRC_DEMO, URL_DEMO)
def demographie(insee):
    """Indice de vieillissement (65 ans et plus pour 100 moins de 20 ans, France 2023 : 91), évolution
       annuelle entre les deux derniers recensements, décomposée en solde naturel et solde migratoire
       apparent (variation − naissances + décès, définition INSEE). Contexte : n'entre pas dans le calcul."""
    n = int(insee) if str(insee).isdigit() else 0
    geo = ("ARM" if (75101 <= n <= 75120 or 69381 <= n <= 69389 or 13201 <= n <= 13216) else "COM") + f"-{insee}"
    val = lambda o: ((o.get("measures") or {}).get("OBS_VALUE_NIVEAU") or {}).get("value")
    A, H = {}, {}
    for o in _get(f"{MELODI_AGE}?GEO={geo}&SEX=_T&maxResult=500").get("observations") or []:
        di = o.get("dimensions") or {}
        if di.get("RP_MEASURE", "POP") == "POP" and val(o) is not None:
            A.setdefault(int(di["TIME_PERIOD"]), {})[di["AGE"]] = val(o)
    for o in _get(f"{MELODI_SH}?GEO={geo}&maxResult=500").get("observations") or []:
        di = o.get("dimensions") or {}
        if di.get("OCS", "_T") == "_T" and val(o) is not None:
            H.setdefault(int(di["TIME_PERIOD"]), {})[di["RP_MEASURE"]] = val(o)
    ans = sorted(a for a, x in A.items() if (x.get("_T") or 0) > 0 and x.get("Y_LT20"))
    if not ans:
        return indisponible("aucune structure d'âge pour ce territoire", SRC_DEMO, URL_DEMO)
    a1 = ans[-1]
    a0 = max((a for a in ans if a < a1), default=None)
    cur = A[a1]
    iv = round(100 * cur["Y_GE65"] / cur["Y_LT20"])
    iv0 = round(100 * A[a0]["Y_GE65"] / A[a0]["Y_LT20"]) if a0 else None
    evo = sn = sm = None
    p0, p1 = (H.get(a0) or {}).get("POP"), (H.get(a1) or {}).get("POP")
    nai, dec = (H.get(a1) or {}).get("BRTH"), (H.get(a1) or {}).get("DEATH")
    if a0 and p0 and p1:
        nb, moy = a1 - a0, (p0 + p1) / 2
        evo = (p1 / p0) ** (1 / nb) - 1
        if nai is not None and dec is not None and (nai or dec):
            sn = (nai - dec) / moy / nb
            sm = (p1 - p0 - (nai - dec)) / moy / nb
    verdict, lecture = lire_dynamique(iv, evo)
    pc = lambda x: round(x * 100, 2) if x is not None else None
    return ok(verdict, SRC_DEMO, URL_DEMO, f"RP {a1}", indice_vieillissement=iv, indice_vieillissement_ref=iv0,
              annee_ref=a0, annee=a1, part_moins20_pct=round(cur["Y_LT20"] / cur["_T"] * 100, 1),
              part_65plus_pct=round(cur["Y_GE65"] / cur["_T"] * 100, 1), evolution_an_pct=pc(evo),
              solde_naturel_an_pct=pc(sn), solde_migratoire_an_pct=pc(sm), lecture=lecture,
              reference_france_iv=91)


SRC_PORTRAIT = "INSEE — recensement de la population (logement, emploi) et Filosofi (revenus), API Melodi"
URL_PORTRAIT = "https://api.insee.fr/melodi/data/DS_RP_LOGEMENT_PRINC"
MELODI_DATA = "https://api.insee.fr/melodi/data/"


@protege(SRC_PORTRAIT, URL_PORTRAIT)
def portrait(insee):
    """Logements (propriétaires, locataires, HLM, vacance), emploi des 15-64 ans et revenus de la commune.
       Même lecture que renta.immo et les sites .immo. Le chômage est celui DÉCLARÉ au recensement
       (France 2023 : 11,4 %), plus haut que le taux BIT. Contexte : n'entre pas dans le calcul."""
    n = int(insee) if str(insee).isdigit() else 0
    geo = ("ARM" if (75101 <= n <= 75120 or 69381 <= n <= 69389 or 13201 <= n <= 13216) else "COM") + f"-{insee}"
    val = lambda o: ((o.get("measures") or {}).get("OBS_VALUE_NIVEAU") or {}).get("value")
    part = lambda a, b: round(a / b * 100, 1) if a is not None and b else None
    autres = ("CARS", "BUILD_END", "NRG_SRC", "TDW", "CARPARK", "NOR", "L_STAY")
    L, E, R, an_r = {}, {}, {}, None
    for o in _get(f"{MELODI_DATA}DS_RP_LOGEMENT_PRINC?GEO={geo}&maxResult=10000").get("observations") or []:
        di = o.get("dimensions") or {}
        if di.get("RP_MEASURE") == "DWELLINGS" and all(di.get(k, "_T") == "_T" for k in autres) and val(o) is not None:
            L.setdefault(int(di["TIME_PERIOD"]), {})[(di.get("TSH"), di.get("OCS"))] = val(o)
    if not L:
        return indisponible("aucune donnée de logement pour ce territoire", SRC_PORTRAIT, URL_PORTRAIT)
    for o in _get(f"{MELODI_DATA}DS_RP_EMPLOI_LR_PRINC?GEO={geo}&maxResult=10000").get("observations") or []:
        di = o.get("dimensions") or {}
        if (di.get("SEX"), di.get("EDUC"), di.get("AGE"), di.get("RP_MEASURE")) == ("_T", "_T", "Y15T64", "POP") and val(o) is not None:
            E.setdefault(int(di["TIME_PERIOD"]), {})[di["EMPSTA_ENQ"]] = val(o)
    try:
        for o in _get(f"{MELODI_DATA}DS_FILOSOFI_CC?GEO={geo}&maxResult=100").get("observations") or []:
            if val(o) is not None:
                R[(o.get("dimensions") or {}).get("FILOSOFI_MEASURE")] = val(o)
                an_r = int((o.get("dimensions") or {}).get("TIME_PERIOD"))
    except Exception:
        pass  # Filosofi absent (secret statistique des petites communes) : le reste suffit
    a = max(L)
    x, e = L[a], E.get(max(E)) if E else {}
    tot, rp = x.get(("_T", "_T")), x.get(("_T", "DW_MAIN"))
    chom = part(e.get("2"), e.get("1T2"))
    return ok(chom, SRC_PORTRAIT, URL_PORTRAIT, f"RP {a}" + (f", Filosofi {an_r}" if an_r else ""),
              chomage_pct=chom, taux_emploi_pct=part(e.get("1"), e.get("_T")),
              proprietaires_pct=part(x.get(("100", "DW_MAIN")), rp), locataires_pct=part(x.get(("200", "DW_MAIN")), rp),
              locataires_hlm_pct=part(x.get(("221", "DW_MAIN")), rp), vacance_pct=part(x.get(("_T", "DW_VAC")), tot),
              revenu_median=R.get("MED_SL"), pauvrete_pct=R.get("PR_MD60"),
              reference_france={"chomage_pct": 11.4, "vacance_pct": 7.9, "proprietaires_pct": 57.5,
                                "revenu_median": 25920, "pauvrete_pct": 15.9})


SRC_IRL = "INSEE — indice de référence des loyers (série 001515333)"
URL_IRL = "https://www.insee.fr/fr/statistiques/serie/001515333"


@protege(SRC_IRL, URL_IRL)
def irl():
    t = _get(BDM.format(serie="001515333", n=5), texte=True)
    obs = re.findall(r'<Obs TIME_PERIOD="(\d{4}-Q\d)" OBS_VALUE="([\d.]+)"', t)
    if not obs:
        return indisponible("série IRL non lue", SRC_IRL, URL_IRL)
    obs = sorted(obs)
    per, val = obs[-1]
    an = dict(obs).get(f"{int(per[:4]) - 1}{per[4:]}")
    return ok(float(val), SRC_IRL, URL_IRL, per.replace("-Q", " T"),
              glissement_annuel_pct=round((float(val) / float(an) - 1) * 100, 2) if an else None)


# ── Collecte et rubrique ─────────────────────────────────────────────────────
PROFILS = {
    "renta": ("taxe_fonciere", "zonage_tlv", "encadrement", "loyers_annonce", "dpe", "vacance", "population", "demographie", "portrait", "statistiques_dvf", "irl"),
    "avm": ("taxe_fonciere", "dpe", "argiles", "bruit", "antennes", "statistiques_dvf", "population", "demographie", "portrait", "zonage_tlv", "encadrement"),
    "expertisia": ("taxe_fonciere", "zonage_tlv", "encadrement", "loyers_annonce", "dpe", "argiles", "bruit", "antennes",
                   "statistiques_dvf", "vacance", "population", "demographie", "portrait", "irl"),
}
LIBELLES = {
    "taxe_fonciere": "Taux global de taxe foncière (TFB)", "zonage_tlv": "Zone tendue (zonage TLV)",
    "encadrement": "Encadrement du niveau des loyers",
    "loyers_annonce": "Loyer d'annonce de la commune (référence)", "dpe": "DPE publié à l'adresse",
    "argiles": "Retrait-gonflement des argiles", "bruit": "Bruit des grandes infrastructures (Lden)",
    "antennes": "Antennes de téléphonie en service à moins de 500 m", "statistiques_dvf": "Ventes DVF de la commune (logements)",
    "vacance": "Vacance du parc privé (LOVAC)", "population": "Population municipale",
    "demographie": "Dynamique démographique (âge, naissances, arrivées)",
    "portrait": "Logements, emploi et revenus de la commune", "irl": "Indice de référence des loyers",
}


def collecter(bien, profil):
    """Interroge les sources du profil ; une absence de coordonnée ou de code commune se dit aussi."""
    insee, lat, lon = bien.get("code_commune"), bien.get("lat"), bien.get("lon")
    dep = (str(insee)[:3] if str(insee).startswith("97") else str(insee)[:2]) if insee else None
    appels = {
        "taxe_fonciere": lambda: taxe_fonciere(insee), "zonage_tlv": lambda: zonage_tlv(insee),
        "encadrement": lambda: encadrement(insee, lat, lon, bien.get("pieces"), bien.get("annee_construction"),
                                           bien.get("meuble", False), bien.get("type", "appartement")),
        "loyers_annonce": lambda: loyers_annonce(insee, bien.get("type", "appartement"), bien.get("pieces")),
        "dpe": lambda: dpe(bien.get("adresse_normalisee") or bien.get("adresse"), insee, bien.get("surface"), bien.get("numero_dpe")),
        "argiles": lambda: argiles(lat, lon), "bruit": lambda: bruit(lat, lon, dep), "antennes": lambda: antennes(lat, lon),
        "statistiques_dvf": lambda: statistiques_dvf(insee), "vacance": lambda: vacance(insee),
        "population": lambda: population(insee), "demographie": lambda: demographie(insee),
        "portrait": lambda: portrait(insee), "irl": irl,
    }
    out = {}
    for k in PROFILS[profil]:
        besoin_point = k in ("argiles", "bruit", "antennes")
        if (besoin_point and (lat is None or lon is None)) or (not besoin_point and k != "irl" and not insee):
            out[k] = indisponible("coordonnées ou code commune du bien inconnus", "—", "")
        else:
            out[k] = appels[k]()
    return out


def _jma(iso):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(iso or ""))
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}" if m else (iso or "—")


def _nb(x, d=0):
    if x is None:
        return "—"
    s = f"{x:,.{d}f}".replace(",", " ").replace(".", ",")
    return s


def texte(k, r):
    """Valeur lisible d'une donnée, ou « indisponible (raison) »."""
    if r.get("etat") != "ok":
        return f"indisponible ({r.get('raison', 'raison inconnue')})"
    v, d = r["valeur"], r.get("detail") or {}
    if k == "taxe_fonciere":
        return f"{_nb(v, 2)} % ({d.get('commune')})"
    if k == "zonage_tlv":
        return ("oui" if v else "non") + f" — {d.get('zonage')}" + (" : hausse de loyer encadrée à la relocation" if v else "")
    if k == "encadrement":
        if not v:
            return "non : pas d'arrêté fixant des loyers de référence dans la commune"
        if d.get("plafond"):
            return (f"oui ({d.get('territoire')}), secteur {d.get('quartier')} : loyer de référence majoré {_nb(d['plafond'], 1)} €/m²/mois hors charges "
                    f"(référence {_nb(d.get('reference'), 1)} ; {d.get('pieces')} pièce(s), {'meublé' if d.get('meuble') else 'vide'}, "
                    f"construction {d.get('epoque')})" + (f" ; {d['note']}" if d.get("note") else "")
                    + ". Un loyer au-dessus exige un complément de loyer justifié")
        return (f"oui ({d.get('territoire')}) : plafond non déterminé" + (f" ({d['raison']})" if d.get("raison") else "")
                + " ; vérifiez-le sur le simulateur officiel du territoire")
    if k == "loyers_annonce":
        return (f"{_nb(v, 2)} €/m²/mois charges comprises, intervalle {_nb(d.get('bas'), 2)} à {_nb(d.get('haut'), 2)} "
                f"({d.get('segment')}, {d.get('observations')} annonces). Référence publique, pas un loyer proposé")
    if k == "dpe":
        return (f"classe {v}, GES {d.get('ges')}, établi le {_jma(d.get('date'))} (n° {d.get('numero')}, {_nb(d.get('surface'), 1)} m² ; "
                f"{d.get('dpe_a_l_adresse')} DPE à l'adresse, choix : {d.get('choix')})" + (" — plusieurs étiquettes à l'adresse, à confirmer" if d.get("ambigu") else ""))
    if k == "argiles":
        return f"exposition {v}" + (" : étude géotechnique exigée pour vendre un terrain constructible" if d.get("etude_geotechnique") else "")
    if k == "bruit":
        return v + (" — valeur limite dépassée" if d.get("depasse_limite") else "") + (" (couverture partielle)" if d.get("partiel") else "")
    if k == "antennes":
        return f"{v} site(s)" + (f", le plus proche à {d.get('plus_proche_m')} m" if d.get("plus_proche_m") is not None else "") + \
               (f" ; {d.get('projets')} projet(s) autorisé(s)" if d.get("projets") else "")
    if k == "statistiques_dvf":
        return (f"{_nb(v)} ventes ({_nb(d.get('appartements'))} appartements, {_nb(d.get('maisons'))} maisons), médiane "
                f"{_nb(d.get('mediane_m2_appartement'))} €/m² en appartement")
    if k == "vacance":
        return f"{_nb(v, 1)} % du parc privé, dont {_nb(d.get('taux_plus_2ans'), 1)} % depuis plus de deux ans"
    if k == "population":
        e5, e10 = d.get("evolution_5_ans_pct"), d.get("evolution_10_ans_pct")
        return f"{_nb(v)} habitants" + (f" ({_nb(e5, 1)} % sur 5 ans, {_nb(e10, 1)} % sur 10 ans)" if e5 is not None else "")
    if k == "demographie":
        sg = lambda x: ("+" if x is not None and x >= 0 else "") + _nb(x, 2) + " %" if x is not None else "n.c."
        return (f"{v} : {d.get('indice_vieillissement')} personnes de 65 ans et plus pour 100 de moins de 20 ans "
                f"(France : {d.get('reference_france_iv')}) ; population {sg(d.get('evolution_an_pct'))}/an "
                f"{d.get('annee_ref')}-{d.get('annee')}, dont solde naturel {sg(d.get('solde_naturel_an_pct'))} "
                f"et migratoire {sg(d.get('solde_migratoire_an_pct'))}" + (f" ({d.get('lecture')})" if d.get("lecture") else ""))
    if k == "portrait":
        pc = lambda x: "n.c." if x is None else _nb(x, 1) + " %"
        return (f"{pc(d.get('proprietaires_pct'))} de propriétaires, {pc(d.get('locataires_pct'))} de locataires dont "
                f"{pc(d.get('locataires_hlm_pct'))} en HLM ; {pc(d.get('vacance_pct'))} de logements vacants (France 7,9 %) ; "
                f"chômage déclaré {pc(d.get('chomage_pct'))} (France 11,4 %)"
                + (f" ; revenu médian {_nb(d['revenu_median'])} € par an et par unité de consommation, pauvreté "
                   f"{pc(d.get('pauvrete_pct'))}" if d.get("revenu_median") else ""))
    if k == "irl":
        return f"{_nb(v, 2)}" + (f" ({_nb(d.get('glissement_annuel_pct'), 2)} % sur un an)" if d.get("glissement_annuel_pct") is not None else "")
    return str(v)


def rubrique(donnees, titre="Données publiques"):
    lignes = [[LIBELLES.get(k, k), texte(k, r),
               f"{r.get('source')}" + (f", {r.get('millesime')}" if r.get("millesime") else "") + f" — {r.get('url')}"]
              for k, r in donnees.items()]
    n_ko = sum(1 for r in donnees.values() if r.get("etat") != "ok")
    return {"titre": titre, "blocs": [
        {"type": "tableau", "colonnes": ["Donnée", "Valeur", "Source et millésime"], "lignes": lignes,
         "largeurs": [0.22, 0.43, 0.35],
         "note": f"Données publiques consultées le {_jma(min((r.get('consulte_le') or _aujourdhui()) for r in donnees.values()))}. "
                 "Elles décrivent le contexte ; elles n'entrent pas dans le calcul de la valeur, sauf mention contraire."
                 + (f" {n_ko} donnée(s) indisponible(s), raison indiquée." if n_ko else "")}]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Données publiques autour d'un bien (sans clé)")
    ap.add_argument("--insee", required=True)
    ap.add_argument("--lat", type=float)
    ap.add_argument("--lon", type=float)
    ap.add_argument("--adresse")
    ap.add_argument("--type", default="appartement")
    ap.add_argument("--pieces", type=int)
    ap.add_argument("--surface", type=float)
    ap.add_argument("--profil", choices=list(PROFILS), default="expertisia")
    a = ap.parse_args(argv)
    d = collecter({"code_commune": a.insee, "lat": a.lat, "lon": a.lon, "adresse": a.adresse, "type": a.type,
                   "pieces": a.pieces, "surface": a.surface}, a.profil)
    for k, r in d.items():
        print(f"- {LIBELLES[k]} : {texte(k, r)}")
    if any(r["etat"] != "ok" for r in d.values()):
        print("(les données indisponibles le sont avec leur raison ; rien n'est inventé)", file=sys.stderr)


if __name__ == "__main__":
    main()
