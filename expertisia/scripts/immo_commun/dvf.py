"""Ventes DVF (Demandes de valeurs foncières, DGFiP) : interrogation en ligne, nettoyage, comparables.

Source : jeu « Demandes de valeurs foncières géolocalisées » de data.gouv.fr (une ligne par local
et par parcelle), INTERROGÉ par l'API tabulaire de data.gouv.fr : aucun fichier n'est téléchargé.
On ne demande que les lignes du carré autour du bien (ou de la commune), année par année.
C'est la même API que celle du serveur MCP public de data.gouv.fr (outil `query_resource_data`) :
des lignes obtenues par ce MCP se relisent avec `lire()` (fichier JSON).
Les règles de nettoyage reprennent celles éprouvées dans Expertisia :

- une mutation est RECOMPOSÉE (plusieurs lignes = une vente), jamais comptée deux fois ;
- seules les ventes d'UN seul logement (avec ou sans dépendances) sont gardées : le prix
  d'une vente de plusieurs logements ne se partage pas ;
- le filtrage se fait sur le prix au m², jamais sur le prix absolu ;
- les comparables sont CHOISIS (module `selection`) : filtres d'admission, score de
  similarité, N meilleures ventes ; chaque vente proche non retenue est RENVOYÉE à part avec
  sa raison : un comparable disparu sans explication rend un rapport contestable.

Usage en ligne de commande :
  python -m immo_commun.dvf --lat 48.863 --lon 2.3685 \
      --type appartement --surface 62 --rayon 500 --annees 2022-2025 --sortie comparables.json
  # lignes déjà obtenues par le MCP data.gouv.fr (ou fichier fourni) : --fichiers lignes.json
"""
import argparse
import concurrent.futures as cf
import csv
import datetime as dt
import gzip
import json
import math
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from . import selection as S

JEU = "5cc1b94a634f4165e96436c1"  # « Demandes de valeurs foncières géolocalisées », data.gouv.fr
API_JEU = f"https://www.data.gouv.fr/api/1/datasets/{JEU}/"
API_TABULAIRE = "https://tabular-api.data.gouv.fr/api/resources/{rid}/data/"
# Repli si l'API du catalogue ne répond pas (publication d'octobre 2026). Relu en ligne à chaque usage.
RESSOURCES_CONNUES = {
    2021: ["57ec266f-be5f-4daf-a9ce-b3af60391708"],  # 2nd semestre seulement
    2022: ["8e32f824-9382-40b3-b0f5-3997aa4c4351"],
    2023: ["c7cc1608-2e27-4754-8f59-54391ef363c6"],
    2024: ["e7421d40-c719-459c-a942-38d3a0a23fdf"],
    2025: ["b3a0c6d2-2a5a-45a3-81a8-9e860caf5e14"],
    2026: ["4fa87df4-ac08-447f-8460-2daed16c2cfb"],  # 1er semestre
}
PAR_PAGE = 200          # maximum accepté par l'API tabulaire
PAGES_MAX = 150         # garde-fou : 30 000 lignes par année et par zone
AGENT = {"User-Agent": "immo-skill/0.2"}
TYPES = {"appartement": "Appartement", "maison": "Maison"}
R_TERRE = 6371000


def _get_json(url, timeout=60, essais=4):
    req = urllib.request.Request(url, headers=AGENT)
    for i in range(essais):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or i == essais - 1:
                raise
        except urllib.error.URLError:
            if i == essais - 1:
                raise
        time.sleep(1.5 * (i + 1))


def ressources_par_annee():
    """{année: [identifiants de ressource]} d'après le catalogue data.gouv.fr (repli : liste connue)."""
    try:
        jeu = _get_json(API_JEU, timeout=20, essais=2)
    except Exception as e:
        print(f"[dvf] catalogue data.gouv.fr injoignable ({e}) : liste de ressources connue", file=sys.stderr)
        return dict(RESSOURCES_CONNUES)
    res = {}
    for r in jeu.get("resources", []):
        titre = r.get("title") or ""
        m = re.match(r"\s*DVF (\d{4})\b", titre)
        if not m or "unique" in titre.lower() or "csv" not in (r.get("format") or "").lower():
            continue
        res.setdefault(int(m.group(1)), []).append(r["id"])
    return res or dict(RESSOURCES_CONNUES)


def carre(lat, lon, rayon_m):
    """Carré (lat_min, lat_max, lon_min, lon_max) qui contient le cercle de rayon `rayon_m`."""
    dlat = rayon_m / 111320
    dlon = rayon_m / (111320 * max(0.01, math.cos(math.radians(lat))))
    return lat - dlat, lat + dlat, lon - dlon, lon + dlon


def _filtres(commune=None, zone=None):
    f = {"nature_mutation__exact": "Vente"}
    if commune:
        f["code_commune__exact"] = str(commune)
    if zone:
        f.update({"latitude__greater": round(zone[0], 6), "latitude__less": round(zone[1], 6),
                  "longitude__greater": round(zone[2], 6), "longitude__less": round(zone[3], 6)})
    return f


def _page(rid, filtres, page):
    q = urllib.parse.urlencode({**filtres, "page": page, "page_size": PAR_PAGE})
    return _get_json(API_TABULAIRE.format(rid=rid) + "?" + q)


def interroger_ressource(rid, filtres, paralleles=4):
    """Toutes les lignes d'une ressource qui passent les filtres, page par page."""
    p1 = _page(rid, filtres, 1)
    lignes = list(p1.get("data") or [])
    total = (p1.get("meta") or {}).get("total") or len(lignes)
    n_pages = min(PAGES_MAX, math.ceil(total / PAR_PAGE))
    if math.ceil(total / PAR_PAGE) > PAGES_MAX:
        print(f"[dvf] {total} lignes dans la zone : seules les {PAGES_MAX * PAR_PAGE} premières sont lues",
              file=sys.stderr)
    if n_pages > 1:
        with cf.ThreadPoolExecutor(paralleles) as ex:
            for d in ex.map(lambda p: _page(rid, filtres, p), range(2, n_pages + 1)):
                lignes.extend(d.get("data") or [])
    return lignes


def charger(communes=None, annees=(), lat=None, lon=None, rayon=None):
    """Lignes DVF des années demandées, interrogées en ligne (rien n'est téléchargé).

    Avec `lat`, `lon` et `rayon` : les ventes du carré autour du bien, toutes communes confondues
    (les communes voisines viennent d'elles-mêmes). Sinon : les ventes des communes données.
    """
    ress = ressources_par_annee()
    if lat is not None and lon is not None and rayon:
        requetes = [_filtres(zone=carre(lat, lon, rayon))]
    else:
        requetes = [_filtres(commune=c) for c in (communes or [])]
    taches = []
    for a in annees:
        rids = ress.get(int(a))
        if not rids:
            print(f"[dvf] {a} : pas encore publié sur data.gouv.fr", file=sys.stderr)
            continue
        taches += [(a, rid, f) for rid in rids for f in requetes]

    def une(t):
        a, rid, f = t
        try:
            return interroger_ressource(rid, f)
        except Exception as e:
            print(f"[dvf] {a} indisponible ({e})", file=sys.stderr)
            return []

    lignes = []
    with cf.ThreadPoolExecutor(3) as ex:  # trois années à la fois, sans charger l'API
        for ls in ex.map(une, taches):
            lignes.extend(ls)
    if not lignes and lat is not None and lon is not None and rayon:
        # L'API tabulaire ne répond pas (réseau filtré, panne) : sans repli, le calcul partait en silence
        # sur une autre source, avec moins de ventes (7 au lieu de 12 le 07/12/2026, 8 impasse Saint-Sébastien).
        lignes = charger_fichiers(annees, lat, lon, rayon)
    return lignes


GEO_DVF = "https://files.data.gouv.fr/geo-dvf/latest/csv/{annee}/communes/{dep}/{insee}.csv"
REVERSE = "https://data.geopf.fr/geocodage/reverse?lon={lon}&lat={lat}&limit=1&index=address"


def communes_du_carre(lat, lon, rayon):
    """Codes INSEE (arrondissements à Paris, Lyon, Marseille) des neuf points du carré autour du bien."""
    z = carre(lat, lon, rayon)
    codes = set()
    for la in (z[0], lat, z[1]):
        for lo in (z[2], lon, z[3]):
            try:
                f = (_get_json(REVERSE.format(lon=round(lo, 6), lat=round(la, 6)), timeout=20, essais=2)
                     .get("features") or [])
                if f and f[0]["properties"].get("citycode"):
                    codes.add(f[0]["properties"]["citycode"])
            except Exception:
                continue
    return sorted(codes)


def charger_fichiers(annees, lat, lon, rayon):
    """Repli : fichiers communaux geo-dvf (même jeu, même format), lignes gardées dans le carré."""
    codes = communes_du_carre(lat, lon, rayon)
    if not codes:
        return []
    z = carre(lat, lon, rayon)
    lignes = []
    for a in annees:
        for c in codes:
            url = GEO_DVF.format(annee=a, dep=c[:3] if c.startswith("97") else c[:2], insee=c)
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=90) as r:
                    texte = r.read().decode("utf-8")
            except urllib.error.HTTPError as e:
                if e.code != 404:   # 404 : année pas encore publiée
                    print(f"[dvf] fichier {c} {a} indisponible ({e})", file=sys.stderr)
                continue
            except Exception as e:
                print(f"[dvf] fichier {c} {a} indisponible ({e})", file=sys.stderr)
                continue
            for l in csv.DictReader(texte.splitlines()):
                try:
                    la, lo = float(l.get("latitude") or "nan"), float(l.get("longitude") or "nan")
                except ValueError:
                    continue
                if l.get("nature_mutation") == "Vente" and z[0] < la < z[1] and z[2] < lo < z[3]:
                    lignes.append(l)
    print(f"[dvf] API indisponible : {len(lignes)} lignes lues dans les fichiers geo-dvf ({', '.join(codes)})",
          file=sys.stderr)
    return lignes


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def recomposer(lignes, type_bien):
    """Regroupe les lignes par mutation et garde les ventes d'un seul logement du type voulu."""
    cible = TYPES[type_bien]
    mutations = {}
    for l in lignes:
        if l.get("nature_mutation") != "Vente":
            continue
        mutations.setdefault(l["id_mutation"], []).append(l)
    ventes = []
    for mid, ls in mutations.items():
        locaux = {}
        for l in ls:
            t = l.get("type_local")
            if not t:
                continue
            cle = (t, l.get("id_parcelle"), l.get("lot1_numero"), l.get("surface_reelle_bati"))
            locaux[cle] = l
        principaux = [l for (t, *_), l in locaux.items() if t in ("Appartement", "Maison", "Local industriel. commercial ou assimilé")]
        if len(principaux) != 1 or principaux[0]["type_local"] != cible:
            continue
        p = principaux[0]
        prix = _f(p.get("valeur_fonciere"))
        surf = _f(p.get("surface_reelle_bati"))
        lat, lon = _f(p.get("latitude")), _f(p.get("longitude"))
        if not prix or not surf or surf < 9:
            continue
        terrain = sum(_f(l.get("surface_terrain")) or 0 for l in {l.get("id_parcelle"): l for l in ls}.values())
        dependances = sum(1 for (t, *_), _l in locaux.items() if t == "Dépendance")
        adresse = " ".join(str(x) for x in (p.get("adresse_numero"), p.get("adresse_suffixe"), p.get("adresse_nom_voie")) if x)
        ventes.append({
            "id_mutation": mid,
            "date": str(p["date_mutation"])[:10],
            "prix": prix,
            "surface": surf,
            "carrez": _f(p.get("lot1_surface_carrez")),
            "pieces": int(_f(p.get("nombre_pieces_principales")) or 0),
            "terrain": terrain or None,
            "dependances": dependances,
            "prix_m2": round(prix / surf),
            "adresse": f"{adresse}, {p.get('code_postal', '')} {p.get('nom_commune', '')}".strip(", "),
            "code_commune": str(p.get("code_commune") or "") or None,
            "lat": lat,
            "lon": lon,
            "source": "DVF (DGFiP), DVF géolocalisées, data.gouv.fr",
        })
    return ventes


def distance_m(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_TERRE * math.asin(math.sqrt(a))


def lignes_mcp(texte):
    """Lignes d'une réponse texte de l'outil `query_resource_data` du MCP data.gouv.fr
    (« Row 1: » puis une ligne « colonne: valeur » par champ)."""
    lignes = []
    for bloc in re.split(r"^\s*Row \d+:\s*$", texte, flags=re.M)[1:]:
        d = {}
        for l in bloc.splitlines():
            m = re.match(r"^\s{2,}([a-z_0-9]+): ?(.*)$", l)
            if m:
                d[m.group(1)] = m.group(2).strip()
            elif l.strip() and d:
                break  # fin du bloc de données (pied de réponse)
        if d.get("id_mutation"):
            lignes.append(d)
    return lignes


def lire(chemins):
    """Relit des lignes DVF déjà obtenues, sans appel réseau :
    - réponses du MCP data.gouv.fr (`query_resource_data`), texte brut ou JSON {"result": "..."} ;
    - JSON de l'API tabulaire (objets {"data": [...]}) ou liste de lignes ;
    - CSV au format geo-dvf fourni par l'utilisateur (.csv ou .csv.gz)."""
    lignes = []
    for c in chemins or []:
        if c.endswith((".csv", ".gz")):
            ouvrir = gzip.open if c.endswith(".gz") else open
            with ouvrir(c, "rt", encoding="utf-8") as f:
                lignes.extend(csv.DictReader(f))
            continue
        with open(c, encoding="utf-8") as f:
            texte = f.read()
        try:
            d = json.loads(texte)
        except ValueError:
            lignes.extend(lignes_mcp(texte))
            continue
        for bloc in (d if isinstance(d, list) else [d]):
            if isinstance(bloc, dict) and isinstance(bloc.get("result"), str):
                lignes.extend(lignes_mcp(bloc["result"]))
            elif isinstance(bloc, dict) and "data" in bloc:
                lignes.extend(bloc["data"])
            elif isinstance(bloc, dict):
                lignes.append(bloc)
            elif isinstance(bloc, str):
                lignes.extend(lignes_mcp(bloc))
    return lignes


lire_csv = lire  # nom historique


def _annees(spec):
    if "-" in str(spec):
        a, b = str(spec).split("-")
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in str(spec).split(",")]


def tendance_annuelle(ventes):
    """Taux annuel d'évolution du prix au m² (régression log-linéaire), si au moins 20 ventes sur 2 ans."""
    pts = [(dt.date.fromisoformat(v["date"]).toordinal() / 365.25, math.log(v["prix_m2"])) for v in ventes]
    if len(pts) < 20:
        return None
    xs, ys = zip(*pts)
    if max(xs) - min(xs) < 2:
        return None
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    var = sum((x - mx) ** 2 for x in xs)
    if not var:
        return None
    pente = sum((x - mx) * (y - my) for x, y in pts) / var
    return round(math.exp(pente) - 1, 4)


def _distances(ventes, lat, lon):
    for v in ventes:
        v["distance_m"] = (round(distance_m(lat, lon, v["lat"], v["lon"]))
                           if lat is not None and lon is not None and v["lat"] and v["lon"] else None)
    return ventes


def comparables(lignes, type_bien, lat=None, lon=None, rayon=500, surface=None, tolerance=None,
                pieces=None, date_valeur=None, anterieures_seulement=False, rayon_max=2000, minimum=None,
                bien=None, selection=None, choix=None, motif_obligatoire=False, elargir_criteres=True):
    """Choisit les comparables dans des lignes DVF (cf. module `selection`).

    `bien` : caractéristiques du bien (surface, pieces, etage, cave, parking, densite) ; à défaut,
    `surface` et `pieces`. `selection` : paramètres (selection.config(barème)). `choix` : inclusions
    et exclusions forcées par identifiant de mutation. `anterieures_seulement` : en matière fiscale
    (succession, donation, IFI), seules les ventes antérieures à la date de valeur sont admises.
    """
    bien = dict(bien or {})
    bien.setdefault("type", type_bien)
    if surface is not None:
        bien.setdefault("surface", surface)
    if pieces is not None:
        bien.setdefault("pieces", pieces)
    cfg = selection or S.config()
    if minimum:
        cfg = {**cfg, "nombre": {**cfg["nombre"], "valeur": {**cfg["nombre"]["valeur"], "min": minimum,
                                                              "max": max(minimum, cfg["nombre"]["valeur"]["max"])}}}
    ventes = _distances(recomposer(lignes, type_bien), lat, lon)
    res = S.selectionner(ventes, bien, cfg, choix, rayon, rayon_max, date_valeur, anterieures_seulement,
                         motif_obligatoire, elargir_criteres, tolerance)
    res["candidats"] = ventes
    res["tendance_marche"] = tendance_annuelle(res["contexte_ventes"])
    return res


def rechercher(type_bien, lat, lon, annees, rayon=500, rayon_max=2000, minimum=None, **criteres):
    """Interroge DVF autour du bien et choisit les comparables.

    On ne demande d'abord que le carré du rayon de départ ; s'il manque des ventes admises, on
    élargit le rayon par paliers (× 1,5) jusqu'à `rayon_max` en réinterrogeant l'API, et
    seulement ensuite on relâche l'ancienneté puis la surface.
    `criteres` : cf. comparables() (surface, pieces, bien, selection, choix, date_valeur…).
    """
    r = rayon
    elargis = []
    while True:
        lignes = charger(annees=annees, lat=lat, lon=lon, rayon=r)
        dernier = r >= rayon_max
        res = comparables(lignes, type_bien, lat, lon, r, rayon_max=r, minimum=minimum,
                          elargir_criteres=dernier, **criteres)
        if not res["insuffisant"] or dernier:
            res["elargissements"] = elargis + res["elargissements"]
            res["elargi"] = bool(res["elargissements"])
            res["rayon_interroge_m"] = r
            return res
        n = min(rayon_max, int(r * 1.5))
        elargis.append(f"rayon porté de {r} à {n} m (nouvelle interrogation DVF)")
        r = n


def obtenir(bien, date_valeur, cache, dvf_fichiers=None, rayon=500, annees=None, selection=None, choix=None,
            anterieures_seulement=False, motif_obligatoire=False, rayon_max=2000):
    """Comparables du bien, avec un cache : les ventes interrogées sont gardées dans `cache`
    (comparables.json) et la sélection est REFAITE à chaque appel, pour que le choix de l'expert
    (inclusions, exclusions) s'applique sans réinterroger DVF.

    Ancien format de cache (sans `candidats`) : relu tel quel.
    """
    import os
    t = bien.get("type", "appartement")
    kw = dict(bien=bien, selection=selection, choix=choix, date_valeur=date_valeur,
              anterieures_seulement=anterieures_seulement, motif_obligatoire=motif_obligatoire)
    if cache and os.path.exists(cache):
        with open(cache, encoding="utf-8") as f:
            prec = json.load(f)
        if "candidats" not in prec:
            return prec
        r_int = prec.get("rayon_interroge_m") or rayon_max
        res = S.selectionner(prec["candidats"], {**bien, "type": t}, selection or S.config(), choix, rayon,
                             r_int, date_valeur, anterieures_seulement, motif_obligatoire)
        res["candidats"] = prec["candidats"]
        res["rayon_interroge_m"] = prec.get("rayon_interroge_m")
        res["tendance_marche"] = tendance_annuelle(res["contexte_ventes"])
    elif dvf_fichiers:  # lignes déjà obtenues (MCP data.gouv.fr, fichier fourni) : pas d'appel réseau
        res = comparables(lire(dvf_fichiers), t, bien["lat"], bien["lon"], rayon, rayon_max=rayon_max, **kw)
    else:  # API tabulaire data.gouv.fr, carré autour du bien
        an = int(str(date_valeur or dt.date.today().isoformat())[:4])
        res = rechercher(t, bien["lat"], bien["lon"], annees or range(an - 3, an + 1), rayon, rayon_max, **kw)
    if cache:
        with open(cache, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
    return res


def indexer(ventes, taux_annuel, date_valeur):
    """Ramène chaque prix au m² à la date de valeur (taux composé)."""
    dv = dt.date.fromisoformat(date_valeur)
    for v in ventes:
        ans = (dv - dt.date.fromisoformat(v["date"])).days / 365.25
        v["prix_m2_indexe"] = round(v["prix_m2"] * (1 + (taux_annuel or 0)) ** ans)
    return ventes


def statistiques(ventes, cle="prix_m2"):
    xs = sorted(v[cle] for v in ventes if v.get(cle))
    if not xs:
        return {"n": 0}
    q = statistics.quantiles(xs, n=4) if len(xs) >= 4 else [xs[0], statistics.median(xs), xs[-1]]
    return {"n": len(xs), "mediane": round(statistics.median(xs)), "q1": round(q[0]), "q3": round(q[2]),
            "min": round(xs[0]), "max": round(xs[-1]), "moyenne": round(statistics.fmean(xs))}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Comparables DVF autour d'un bien")
    ap.add_argument("--commune", nargs="*", default=[], help="code(s) INSEE (75111 pour Paris 11e)")
    ap.add_argument("--fichiers", "--csv", nargs="*", default=[],
                    help="lignes déjà obtenues (JSON du MCP data.gouv.fr, ou CSV fourni) au lieu d'interroger l'API")
    ap.add_argument("--annees", default=f"{dt.date.today().year-4}-{dt.date.today().year}")
    ap.add_argument("--type", choices=list(TYPES), default="appartement")
    ap.add_argument("--lat", type=float)
    ap.add_argument("--lon", type=float)
    ap.add_argument("--rayon", type=int, default=500)
    ap.add_argument("--surface", type=float)
    ap.add_argument("--pieces", type=int)
    ap.add_argument("--date-valeur")
    ap.add_argument("--anterieures", action="store_true", help="seulement les ventes antérieures à la date de valeur")
    ap.add_argument("--nombre", help="nombre de comparables visé, min-max (ex. 10-15)")
    ap.add_argument("--exclure", nargs="*", default=[], help="identifiant=motif : vente écartée")
    ap.add_argument("--inclure", nargs="*", default=[], help="identifiant[=motif] : vente imposée")
    ap.add_argument("--sortie", help="fichier JSON de sortie (sinon stdout)")
    a = ap.parse_args(argv)
    choix = {"exclure": dict((x.split("=", 1) + [""])[:2] for x in a.exclure),
             "inclure": dict((x.split("=", 1) + [""])[:2] for x in a.inclure)}
    crit = dict(surface=a.surface, pieces=a.pieces, date_valeur=a.date_valeur, anterieures_seulement=a.anterieures,
                selection=S.config(nombre=a.nombre.split("-") if a.nombre else None), choix=choix)
    if a.fichiers:
        res = comparables(lire(a.fichiers), a.type, a.lat, a.lon, a.rayon, **crit)
    elif a.lat is not None and a.lon is not None:
        res = rechercher(a.type, a.lat, a.lon, _annees(a.annees), a.rayon, **crit)
    elif a.commune:
        res = comparables(charger(a.commune, _annees(a.annees)), a.type, None, None, a.rayon, **crit)
    else:
        ap.error("--lat/--lon, --commune ou --fichiers requis")
    res["statistiques"] = statistiques(res["retenues"])
    txt = json.dumps(res, ensure_ascii=False, indent=2)
    if a.sortie:
        with open(a.sortie, "w", encoding="utf-8") as f:
            f.write(txt)
        s = res["statistiques"]
        print(S.presenter(res))
        print(f"Médiane des {s.get('n', 0)} ventes retenues : {s.get('mediane')} €/m² → {a.sortie}")
    else:
        print(txt)


if __name__ == "__main__":
    main()
