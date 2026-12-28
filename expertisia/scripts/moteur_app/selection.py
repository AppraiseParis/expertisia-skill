"""Choix des ventes de comparaison, tel que l'application le fait, porté ligne pour ligne.

Chemin de l'application pour un logement à Paris :
1. `_ventesNettoyer` ne garde que les ventes d'un seul logement, d'un prix au m² entre 2 000 et
   40 000 €, géolocalisées et datées ;
2. `_ventesEnLigne` part du bien et élargit le cercle jusqu'à 30 ventes semblables (même type,
   surface à ±15 %, moins de deux ans), 1 000 m au plus. Dans ce cercle, elle garde les ventes de
   surface entre 55 % et 145 % de celle du bien ; au-delà de 10 ventes, celles sous 40 % de la
   médiane sont écartées ;
3. l'écran (`_autoFilterDvfComps`) décoche ce qui sort des seuils (surface, prix au m² aberrant,
   distance, ancienneté), rattache chaque vente à son IRIS, la note (`_compPertinence`) et ne
   coche que les 12 plus pertinentes ; la liste est plafonnée à 100 (`_compsPlafonner`).

L'application et le skill lisent en ligne le même fichier publié (DVF géolocalisées, data.gouv.fr).
"""
import datetime as dt
import json
import math
import re
import statistics
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .js import arrondi, date_locale, date_parse, parse_float, parse_int, to_fixed, vrai

# JS (_ventesEnLigne)
EPOCH = dt.date(2021, 1, 1)
EPOCH_MS = 1609459200000.0          # Date.UTC(2021, 0, 1)
R_TERRE = 6371000
SEMBLABLES, ECART_SURF, RECENTES = 30, 0.15, 2 * 365.25   # JS : _VENTES_SEMBLABLES…
SEUIL_PRIX_BAS = 0.40
MIN_REF = 10

# JS (ops/refresh-dvf.py)
HAB = {"Appartement", "Maison"}
OK_TYPES = {"Appartement", "Maison", "Dépendance"}
FUSIONS = {"93059": "93066", "95282": "95169"}

# JS : COMPARABLE_FILTER
F = {"surfBandVille": 0.15, "surfBandRural": 0.30, "ageMaxVilleM": 24, "ageMaxRuralM": 36,
     "distMaxVilleM": 2000, "distMaxRuralM": 6000, "distMaxDenseM": 1200, "hyperDenseDistM": 1100,
     "iqrK": 1.5, "iqrMinRelDev": 0.25, "dpeMaxEcart": 2, "fewComps": 8, "denseDistM": 2000,
     "minKeep": 5, "maxKeep": 12, "memeImmeubleM": 40, "voieSuffit": 5}
COMP_MAX_LISTE = 100

# JS : _VOIE_TYPES, _voieNorm, _voieSujet, _compRang (2.27.0) — même immeuble, puis même voie
VOIE_TYPES = {"IMPASSE": "IMP", "BOULEVARD": "BD", "AVENUE": "AV", "PASSAGE": "PAS", "PLACE": "PL", "ALLEE": "ALL",
              "CHEMIN": "CHE", "SQUARE": "SQ", "VILLA": "VLA", "ROUTE": "RTE", "FAUBOURG": "FG", "COURS": "CRS",
              "QUAI": "QUAI", "CITE": "CITE", "RUE": "RUE"}


def voie_norm(v):
    import unicodedata
    if not v:
        return ""
    t = "".join(ch for ch in unicodedata.normalize("NFD", str(v)) if not ("\u0300" <= ch <= "\u036f")).upper()
    t = re.sub(r"\s+", " ", re.sub(r"[-'’.,]", " ", t)).strip()
    t = re.sub(r"\bSTE\b", "SAINTE", re.sub(r"\bST\b", "SAINT", t))
    w = t.split(" ")
    if w and w[0] in VOIE_TYPES:
        w[0] = VOIE_TYPES[w[0]]
    return " ".join(w)


def voie_sujet(label):
    """« 8 Impasse Saint-Sébastien 75011 Paris » → « IMP SAINT SEBASTIEN »."""
    t = re.sub(r"^\s*\d+\s*(?:bis|ter|quater|[a-z])?\s+", "", label or "", flags=re.I)
    return voie_norm(re.sub(r"\s+\d{5}\b.*$", "", t))


def rang(c, voie):
    if c.get("_distanceM") is not None and c["_distanceM"] <= F["memeImmeubleM"]:
        return 2
    if voie and c.get("l_adresse") and voie_norm(c["l_adresse"]) == voie:
        return 1
    return 0

# JS : NOTAIRES_REF (évolution sur un an, Notaires-INSEE)
NOTAIRES_EVO1AN = {"75": 0.014, "77": 0.007, "78": 0.011, "91": 0.006, "92": 0.015, "93": 0.010, "94": 0.006,
                   "95": 0.000, "69": -0.005, "13": 0.025, "59": 0.010, "FR": 0.015}

IRIS_WFS = ("https://data.geopf.fr/wfs/ows?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature"
            "&TYPENAMES=STATISTICALUNITS.IRIS:contours_iris&OUTPUTFORMAT=application/json&SRSNAME=EPSG:4326&COUNT=1500")


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


# JS (_ventesNettoyer) — ventes recomposées depuis les fichiers DVF
def lignes_base(lignes_dvf):
    """Recompose les mutations comme le chargement de la base de l'application."""
    per_mut = {}
    for r in lignes_dvf:
        if r.get("nature_mutation") == "Vente":
            per_mut.setdefault(r["id_mutation"], []).append(r)
    rows = []
    for _idm, rs in per_mut.items():
        types = {x.get("type_local") for x in rs if x.get("type_local")}
        if not types or not types <= OK_TYPES:
            continue
        nhab = sum(1 for x in rs if x.get("type_local") in HAB)
        if nhab != 1:
            continue
        vf = _f(rs[0].get("valeur_fonciere"))
        if vf is None:
            continue
        surf = sum((_f(x.get("surface_reelle_bati")) or 0) for x in rs if x.get("type_local") in HAB)
        if vf <= 0 or surf <= 8:
            continue
        pm2 = vf / surf
        if not (2000 < pm2 < 40000):
            continue
        m0 = next(x for x in rs if x.get("type_local") in HAB)
        lat, lon = _f(m0.get("latitude")) or 0.0, _f(m0.get("longitude")) or 0.0
        pieces = int(_f(m0.get("nombre_pieces_principales")) or 0)
        dm = str(m0.get("date_mutation") or "")
        if len(dm) < 10:
            continue
        try:
            dj = (dt.date(int(dm[:4]), int(dm[5:7]), int(dm[8:10])) - EPOCH).days
        except ValueError:
            continue
        cc = (m0.get("code_commune") or "")
        cc = FUSIONS.get(str(cc).strip(), str(cc).strip())
        cv = str(m0.get("adresse_code_voie") or "").strip()
        nv = str(m0.get("adresse_nom_voie") or "").strip()
        if not cc or (not cv and not nv):
            continue
        rows.append({"d": dj, "p": int(round(vf)), "s": int(round(surf)), "r": pieces or None,
                     "t": 1 if "Maison" in types else 0, "lat": round(lat, 6) or None, "lon": round(lon, 6) or None,
                     "cc": cc, "cv": cv, "nv": nv})
    return rows


def _hav(lat1, lon1, lat2, lon2):
    p1, p2 = lat1 * math.pi / 180, lat2 * math.pi / 180
    dp, dl = (lat2 - lat1) * math.pi / 180, (lon2 - lon1) * math.pi / 180
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_TERRE * math.asin(math.sqrt(a))


def _mediane(v):
    if not v:
        return None
    a = sorted(v)
    m = len(a) >> 1
    return a[m] if len(a) % 2 else (a[m - 1] + a[m]) / 2


class Ventes(list):
    """Ventes lues, avec `total` : celles de taille proche dans tout le rayon (profondeur du marché)."""
    total = None


# JS : _fetchDvfLocal, _ventesEnLigne (application 2.32.0)
def ventes_rayon(rows, lat, lon, type_bien, surface, maintenant_ms, annees=2, rayon=1000):
    s_min, s_max = arrondi(surface * 0.55), arrondi(surface * 1.45)
    t = 1 if str(type_bien).lower().startswith("mai") else 0
    d_lat = rayon / 111320
    d_lon = rayon / (111320 * math.cos(lat * math.pi / 180))
    d_min = math.floor((maintenant_ms - annees * 365.25 * 86400000 - EPOCH_MS) / 86400000)
    d_rec = math.floor((maintenant_ms - RECENTES * 86400000 - EPOCH_MS) / 86400000)
    toutes = []
    for r in rows:
        if (r["lat"] is None or r["lon"] is None or r["t"] != t or r["d"] < d_min
                or not (lat - d_lat <= r["lat"] <= lat + d_lat and lon - d_lon <= r["lon"] <= lon + d_lon)):
            continue
        dist = _hav(lat, lon, r["lat"], r["lon"])
        if dist <= rayon:
            toutes.append((dist, r))
    toutes.sort(key=lambda x: (x[0], x[1]["lat"], x[1]["lon"], x[1]["d"], x[1]["p"], x[1]["s"]))
    # Le cercle s'arrête à la 30e vente semblable (surface ±15 %, moins de deux ans), `rayon` au plus.
    semblables = [d for d, r in toutes if abs(r["s"] - surface) <= surface * ECART_SURF and r["d"] >= d_rec]
    cercle = semblables[SEMBLABLES - 1] if len(semblables) > SEMBLABLES else rayon
    im = F["memeImmeubleM"]   # 2.27.0 : ventes du même immeuble gardées quelle que soit leur surface
    total = sum(1 for d, r in toutes if s_min <= r["s"] <= s_max or d <= im)
    out = Ventes()
    for dist, r in toutes:
        if not (s_min <= r["s"] <= s_max and dist <= cercle) and dist > im:
            continue
        out.append({"valeurfonc": r["p"], "sbati": r["s"], "nombre_pieces_principales": r["r"],
                    "datemut": (EPOCH + dt.timedelta(days=r["d"])).isoformat(),
                    "codtypbien": "111" if r["t"] == 1 else "121",
                    "libtypbien": "UNE MAISON" if r["t"] == 1 else "UN APPARTEMENT",
                    "l_idpar": [r["cc"] + (r["cv"] or "")], "l_adresse": r["nv"] or None,
                    "_lat": r["lat"], "_lon": r["lon"], "_distanceM": arrondi(dist), "_src": "geo-dvf"})
    ecartes = []
    if len(out) >= MIN_REF:
        med = _mediane([c["valeurfonc"] / c["sbati"] for c in out])
        seuil = arrondi(SEUIL_PRIX_BAS * med)
        garde = Ventes()
        for c in out:
            (ecartes if (c["valeurfonc"] / c["sbati"]) < seuil else garde).append(c)
        out = garde
    if len(out) < 3:   # l'application bascule alors sur une autre source : hors du périmètre porté
        return None, ecartes
    out.total = total
    return out, ecartes


# ── IRIS ─────────────────────────────────────────────────────────────────────

def _pip_ring(ring, lon, lat):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi, xj, yj = ring[i][0], ring[i][1], ring[j][0], ring[j][1]
        if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


def _pip_poly(poly, lon, lat):
    b = poly["bbox"]
    if lon < b[0] or lon > b[2] or lat < b[1] or lat > b[3]:
        return False
    for parts in poly["rings"]:
        if not _pip_ring(parts[0], lon, lat):
            continue
        if not any(_pip_ring(parts[k], lon, lat) for k in range(1, len(parts))):
            return True
    return False


def _to_fixed5(x):
    from .js import to_fixed
    return to_fixed(x, 5)


# JS : getIrisAutour — contours IRIS (IGN) à ~3 km autour du bien, IRIS du bien et IRIS limitrophes
def iris_autour(lat, lon, geojson=None, timeout=20):
    if not (lat and lon):
        return None
    if geojson is None:
        d_lat, d_lon = 0.028, 0.028 / math.cos(lat * math.pi / 180)
        bbox = ",".join(_to_fixed5(x) for x in (lon - d_lon, lat - d_lat, lon + d_lon, lat + d_lat))
        url = f"{IRIS_WFS}&BBOX={bbox},EPSG:4326"
        req = urllib.request.Request(url, headers={"User-Agent": "expertisia-skill"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            geojson = json.loads(r.read().decode("utf-8"))
    polys = []
    for f in geojson.get("features") or []:
        g = f.get("geometry")
        if not g:
            continue
        multi = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]] if g["type"] == "Polygon" else []
        if not multi:
            continue
        x0, y0, x1, y1 = 180, 90, -180, -90
        for parts in multi:
            for pt in parts[0]:
                x0, x1, y0, y1 = min(x0, pt[0]), max(x1, pt[0]), min(y0, pt[1]), max(y1, pt[1])
        pr = f.get("properties") or {}
        polys.append({"code": pr.get("code_iris") or "", "nom": pr.get("nom_iris") or "", "insee": pr.get("code_insee") or "",
                      "rings": multi, "bbox": [x0, y0, x1, y1]})
    sujet = next((p for p in polys if _pip_poly(p, lon, lat)), None)
    voisins = set()
    if sujet:
        m, b = 0.0006, sujet["bbox"]
        for p in polys:
            if p is sujet:
                continue
            q = p["bbox"]
            if q[0] <= b[2] + m and q[2] >= b[0] - m and q[1] <= b[3] + m and q[3] >= b[1] - m:
                voisins.add(p["code"])
    return {"polys": polys, "voisins": voisins, "sujet": {"code": sujet["code"], "nom": sujet["nom"], "insee": sujet["insee"]} if sujet else None}


# JS : _compQuartier
def _quartier(c, iris):
    if not iris or not iris.get("sujet"):
        c["_iris"] = None
        return None
    lat, lon = parse_float(c.get("_lat")), parse_float(c.get("_lon"))
    if not (vrai(lat) and vrai(lon)):
        c["_iris"] = None
        return None
    p = next((q for q in iris["polys"] if _pip_poly(q, lon, lat)), None)
    if not p:
        c["_iris"] = None
        return None
    rel = "meme" if p["code"] == iris["sujet"]["code"] else ("voisin" if p["code"] in iris["voisins"] else "autre")
    c["_iris"] = {"code": p["code"], "nom": p["nom"], "rel": rel}
    return c["_iris"]


# JS : _compPertinence — note /100 : quartier 30 · distance 20 · surface 20 · typologie 10 · récence 15
def pertinence(c, surface, is_appart, maintenant_ms):
    q = c["_iris"]["rel"] if c.get("_iris") else None
    sc_q = 100 if q == "meme" else 70 if q == "voisin" else 20 if q == "autre" else 50
    d = c.get("_distanceM")
    sc_dist = 50 if d is None else max(0, 100 - d / 12)
    sd = parse_float(c.get("sbati"))
    sd = sd if vrai(sd) else 0
    sc_surf = max(0, 100 - abs(sd - surface) / surface * 250) if (sd > 0 and surface > 0) else 50
    codtype = "111" if is_appart is False else "121"
    sc_typo = 50 if c.get("codtypbien") is None else (100 if str(c["codtypbien"]) == codtype else 50)
    sc_rec = 50
    if c.get("datemut"):
        age_m = (maintenant_ms - date_parse(c["datemut"])) / (30 * 86400000)
        sc_rec = max(0, 100 - age_m * 2.5)
    bonus = 12 if (d is not None and d <= 40) else 6 if (d is not None and d <= 100) else 0
    return max(0, min(100, arrondi((sc_q * 30 + sc_dist * 20 + sc_surf * 20 + sc_typo * 10 + sc_rec * 15) / 95) + bonus))


def _dense(items, thr):
    ds = sorted(x for x in (c.get("_distanceM") for c in items) if x is not None and x >= 0)
    if not ds:
        return False
    return ds[len(ds) // 2] < thr


def _iqr(values, k):
    xs = sorted(x for x in values if x > 0 and math.isfinite(x))
    if len(xs) < 6:
        return None

    def q(p):
        i = (len(xs) - 1) * p
        lo, hi = math.floor(i), math.ceil(i)
        return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)
    q1, q3 = q(0.25), q(0.75)
    return {"lo": q1 - k * (q3 - q1), "hi": q3 + k * (q3 - q1)}


def _med_haute(values):
    xs = sorted(x for x in values if x > 0 and math.isfinite(x))
    return xs[len(xs) // 2] if xs else 0


# JS : _autoFilterDvfComps — seuils automatiques (aucun réglage de l'expert), puis plafond de 12 cochées
def filtrer(arr, surface_bien, f, iris, maintenant_ms, label=None):
    sel = lambda i: "" if f.get(i) is None else str(f.get(i))
    dense = _dense(arr, F["denseDistM"])
    hyper = _dense(arr, F["hyperDenseDistM"])
    few = len(arr) < F["fewComps"]
    band = F["surfBandVille"] if dense else F["surfBandRural"]
    dist_max = F["distMaxDenseM"] if hyper else (F["distMaxVilleM"] if dense else F["distMaxRuralM"])
    age_max = F["ageMaxVilleM"] if (dense and not few) else F["ageMaxRuralM"]
    pk, cv = sel("expParking"), sel("expCave")
    subj_annex = bool((pk and pk != "0") or cv == "1")

    def px(c):
        s, v = parse_float(c.get("sbati")), parse_float(c.get("valeurfonc"))
        s, v = (s if vrai(s) else 0), (v if vrai(v) else 0)
        return v / s if s > 0 else 0
    fences = _iqr([px(c) for c in arr], F["iqrK"])
    med = _med_haute([px(c) for c in arr])
    voie = voie_sujet(label)
    for c in arr:
        raisons = []
        s = parse_float(c.get("sbati"))
        s = s if vrai(s) else 0
        p = px(c)
        c["_rang"] = rang(c, voie)
        # même immeuble : la surface n'écarte pas (le prix se ramène au m²)
        if c["_rang"] < 2 and surface_bien > 0 and s > 0 and abs(s - surface_bien) / surface_bien > band:
            raisons.append("surface")
        if p > 0 and fences and not (fences["lo"] <= p <= fences["hi"]) and not (med > 0 and abs(p - med) / med <= F["iqrMinRelDev"]):
            raisons.append("€/m²")
        if c.get("_distanceM") is not None and c["_distanceM"] > dist_max:
            raisons.append("distance")
        if c.get("datemut"):
            age_m = (maintenant_ms - date_parse(c["datemut"])) / (30.44 * 86400000)
            if age_m > age_max:
                raisons.append("ancienneté")
        if not subj_annex and parse_int(c.get("nblocmut")) == 2:
            raisons.append("annexe")
        c["_exclReasons"] = raisons
        c["_selected"] = not raisons
        c["_exclByRelevance"] = not c["_selected"]
    if sum(1 for c in arr if c["_selected"]) < F["minKeep"] and arr:
        def ecart(c):
            s = parse_float(c.get("sbati"))
            return abs((s if vrai(s) else 0) - surface_bien)
        for c in sorted(arr, key=ecart)[:min(F["minKeep"], len(arr))]:
            c.update(_selected=True, _exclReasons=[], _exclByRelevance=False)
    is_app = sel("expBienType") != "maison" if "expBienType" in f else True
    for c in arr:
        _quartier(c, iris)
        c["_compScore"] = pertinence(c, surface_bien, is_app, maintenant_ms)
    # Application 2.28.1 : dès voieSuffit ventes de l'immeuble ou de la voie, elles seules fondent la valeur.
    meme_voie = [c for c in arr if c["_selected"] and (c.get("_rang") or 0) >= 1]
    if len(meme_voie) >= F["voieSuffit"]:
        for c in arr:
            if c["_selected"] and not (c.get("_rang") or 0) >= 1:
                c.update(_selected=False, _exclByRelevance=True,
                         _exclReasons=[f"{len(meme_voie)} ventes dans l'immeuble ou la même voie"])
    retenues = sorted([c for c in arr if c["_selected"]], key=lambda c: (-(c.get("_rang") or 0), -(c["_compScore"] or 0)))
    for c in retenues[F["maxKeep"]:]:
        c.update(_selected=False, _exclByRelevance=True, _exclReasons=[f"au-delà des {F['maxKeep']} plus pertinentes"])
    return arr


# JS : _compsPlafonner — la liste garde les 100 ventes les plus pertinentes
def plafonner(arr, surface, is_appart, iris, maintenant_ms):
    total = getattr(arr, "total", None) or len(arr)
    for c in arr:
        if not c.get("_iris"):
            _quartier(c, iris)
        c["_compScore"] = pertinence(c, surface, is_appart, maintenant_ms)
    out = sorted(arr, key=lambda c: -(c["_compScore"] or 0))[:COMP_MAX_LISTE] if len(arr) > COMP_MAX_LISTE else arr
    return out, {"total": total, "irisSujet": iris["sujet"]["nom"] if iris and iris.get("sujet") else None}


PAGES_MAX = 10            # JS : fetchAnnee, PAGES_MAX
TRIMESTRE_NB_MIN = 15    # JS : calcTrimestres, NB_MIN
TENDANCE_MAX_AN = 0.05   # JS : TENDANCE_MAX_AN (2.26.1, était ±15 %)


def borne_tendance(r):
    """JS : _apBorneTendance — tendance annuelle bornée à ±5 %/an."""
    r = parse_float(r)
    return max(-TENDANCE_MAX_AN, min(TENDANCE_MAX_AN, r)) if math.isfinite(r) else 0


def _tendance_cerema(lat, lon, insee, type_bien, maintenant_ms, timeout=25):
    """JS : fetchTendance24mois — médianes trimestrielles (API DVF du Cerema). Rien si l'API ne répond pas."""
    codtype = "111" if type_bien == "maison" else "121"
    now = dt.datetime.fromtimestamp(maintenant_ms / 1000, tz=dt.timezone.utc)
    annees = [now.year - 1, now.year - 2, now.year - 3]
    code_arr = insee if str(insee or "").startswith(("751", "6938", "132")) else None
    code_ville = None if code_arr else insee

    def page(url):
        # Une page qui ne répond pas rend l'année incomplète : on réessaie, pour qu'un même dossier
        # rende la même valeur (l'application, elle, écarte l'année dès le premier échec).
        for essai in range(4):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "expertisia-skill"}),
                                            timeout=timeout) as r:
                    j = json.loads(r.read().decode("utf-8"))
                return j if isinstance(j, dict) and isinstance(j.get("results"), list) else None
            except Exception:
                time.sleep(1.5 * (essai + 1))
        return None

    def annee(params, y):
        """JS : fetchAnnee (2.26.1) — TOUTES les pages de l'année, 10 au plus ; année incomplète écartée."""
        url = (f"https://apidf-preprod.cerema.fr/dvf_opendata/mutations/?{params}&anneemut={y}"
               f"&codtypbien={codtype}&libnatmut=Vente&page_size=500")
        out = []
        for _ in range(PAGES_MAX):
            if not url:
                break
            j = page(url)
            if j is None:
                print(f"[tendance] observatoire DVF muet pour {params} {y} : année écartée", file=sys.stderr)
                return None
            out += j["results"]
            url = re.sub(r"^http://", "https://", str(j["next"])) if j.get("next") else None
        return None if url else out          # encore des pages au-delà du plafond → année incomplète

    def mutations(params):
        with ThreadPoolExecutor(len(annees)) as ex:
            par_an = list(ex.map(lambda y: annee(params, y), annees))
        return [m for a in par_an if a for m in a]
    d = 0.0098
    bbox = f"{lon - d:.4f},{lat - d:.4f},{lon + d:.4f},{lat + d:.4f}"
    def trimestres(muts):
        if not muts:
            return None
        # JS 2.26.1 : fenêtre de 24 mois comptée depuis la DERNIÈRE vente publiée (DVF paraît avec
        # 6 à 12 mois de retard), et non depuis aujourd'hui.
        t_max = 0
        for m in muts:
            t_ = date_parse(str(m.get("datemut") or ""))
            if math.isfinite(t_) and t_ > t_max:
                t_max = t_
        loc = date_locale(t_max or maintenant_ms)   # JS : dateLimit.setMonth(getMonth() - 24), heure de Paris
        try:
            limite = loc.replace(year=loc.year - 2)
        except ValueError:                 # 29 février → 1er mars, comme Date
            limite = loc.replace(year=loc.year - 2, month=3, day=1)
        g = {}
        for m in muts:
            try:
                dd = dt.datetime.fromisoformat(str(m.get("datemut"))[:10]).replace(tzinfo=dt.timezone.utc)
            except ValueError:
                continue
            s, v = _f(m.get("sbati")) or 0, _f(m.get("valeurfonc")) or 0
            if dd >= limite and s > 10 and v > 5000:
                g.setdefault(f"{dd.year}-T{(dd.month - 1) // 3 + 1}", []).append(v / s)
        # JS 2.26.1 : un trimestre de moins de NB_MIN ventes est écarté (sa médiane est du bruit)
        res = [{"trimestre": q, "mediane": arrondi(statistics.median(v)), "nb": len(v)}
               for q, v in sorted(g.items()) if len(v) >= TRIMESTRE_NB_MIN]
        return res if len(res) >= 2 else None
    return {"quartier": trimestres(mutations(f"in_bbox={bbox}")),
            "arrondissement": trimestres(mutations(f"code_insee={code_arr}")) if code_arr else None,
            "ville": trimestres(mutations(f"code_insee={code_ville}")) if code_ville else None}


def _taux_serie(ts):
    """JS : _tauxSerieTrimestrielle — pente de Theil-Sen sur le logarithme des médianes."""
    pts = []
    for t in ts or []:
        q = str(t.get("trimestre") or "")
        if len(q) == 7 and q[4:6] == "-T" and t.get("mediane", 0) > 0:
            pts.append((int(q[:4]) + (int(q[6]) - 1) / 4, math.log(t["mediane"])))
    if len(pts) < 2:
        return None
    pentes = sorted((pts[b][1] - pts[a][1]) / (pts[b][0] - pts[a][0]) for a in range(len(pts)) for b in range(a + 1, len(pts)))
    r = math.exp(pentes[len(pentes) >> 1]) - 1
    return r if math.isfinite(r) else None


# JS : _apTendanceSecteur — tendance du secteur : observatoire DVF, sinon indice Notaires-INSEE
def tendance_secteur(lat, lon, insee, type_bien, maintenant_ms, en_ligne=True):
    rate, source = 0, ""
    t = _tendance_cerema(lat, lon, insee, type_bien, maintenant_ms) if en_ligne else None
    ts = None
    if t:
        for k in ("quartier", "arrondissement", "ville"):
            if t.get(k) and len(t[k]) >= 2:
                ts = t[k]
                break
    if ts and ts[0]["mediane"] > 0:
        r = _taux_serie(ts)
        rate = r if r is not None else (ts[-1]["mediane"] / ts[0]["mediane"]) ** (1 / max(0.5, (len(ts) - 1) / 4)) - 1
        source = "observatoire local (DVF)"
    else:
        dep = str(insee or "")[:2]
        if dep in NOTAIRES_EVO1AN:
            rate, source = NOTAIRES_EVO1AN[dep], "indice Notaires-INSEE (dépt)"
        else:
            rate, source = NOTAIRES_EVO1AN["FR"], "indice Notaires-INSEE (national)"
    if not math.isfinite(rate):
        rate = 0
    return borne_tendance(rate), source


# ── Ventes hors de Paris : API DVF du Cerema ───────────────────────
# L'application lit ses ventes dans les fichiers DVF (Paris intra-muros) ; ailleurs, ou si la lecture
# rend moins de trois ventes, elle interroge l'API DVF du Cerema avec une cascade de rayons et
# d'années (`fetchDvfComparables`). Même cascade ici, même source en ligne.

CEREMA = "https://apidf-preprod.cerema.fr/dvf_opendata"
PARIS_BASE = (48.80, 48.92, 2.20, 2.48)   # JS : _ventesEnLigne, périmètre lu dans les fichiers de Paris


def dans_base_interne(lat, lon):
    return PARIS_BASE[0] <= lat <= PARIS_BASE[1] and PARIS_BASE[2] <= lon <= PARIS_BASE[3]


def _cerema_json(url, timeout=25):
    """JS : fetchCerema — une réponse, ou None. Trois essais : un même dossier doit rendre la même valeur."""
    for essai in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "expertisia-skill"}),
                                        timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            time.sleep(1.5 * (essai + 1))
    return None


def _centroide(geom):
    """JS : geomCentroid — moyenne des points du premier anneau ([lon, lat])."""
    if not geom or not geom.get("coordinates"):
        return None
    ring = None
    if geom.get("type") == "MultiPolygon":
        ring = geom["coordinates"][0] and geom["coordinates"][0][0]
    elif geom.get("type") == "Polygon":
        ring = geom["coordinates"][0]
    elif geom.get("type") == "Point":
        return geom["coordinates"]
    if not isinstance(ring, list) or not ring:
        return None
    pts = [p for p in ring if isinstance(p, list) and len(p) >= 2]
    return [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)] if pts else None


def _haversine_m(lat1, lon1, lat2, lon2):
    """JS : haversineMeters."""
    to_r = lambda d: d * math.pi / 180
    d_lat, d_lon = to_r(lat2 - lat1), to_r(lon2 - lon1)
    a = math.sin(d_lat / 2) ** 2 + math.cos(to_r(lat1)) * math.cos(to_r(lat2)) * math.sin(d_lon / 2) ** 2
    return 6371000 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def geomutations_cerema(loc, annee, codtype, s_min, s_max):
    """Une année de l'API `geomutations`, par pages de 500 (4 au plus, comme l'application)."""
    url = (f"{CEREMA}/geomutations/?{loc}&anneemut={annee}&codtypbien={codtype}&libnatmut=Vente"
                     f"&sbati_min={s_min}&sbati_max={s_max}&page_size=500")
    j = _cerema_json(url)
    if not j:
        print(f"[DVF] {loc} {annee} : pas de réponse", file=sys.stderr)
        return []
    feats = list(j.get("features") or j.get("results") or [])
    for p in range(2, min(4, math.ceil((j.get("count") or 0) / 500)) + 1):
        s = _cerema_json(f"{url}&page={p}") or {}
        feats += s.get("features") or s.get("results") or []
    out = []
    for f in feats:
        props = f.get("properties") or f
        cen = _centroide(f.get("geometry"))
        out.append({**props, "_lon": cen[0] if cen else None, "_lat": cen[1] if cen else None})
    return out


def geomutations_lignes(lignes_dvf):
    """Hors ligne : les mêmes mutations recomposées depuis des lignes DVF géolocalisées fournies
    (une ligne par local) ; le point de l'adresse tient lieu de centroïde de la parcelle."""
    muts = {}
    for r in lignes_dvf:
        muts.setdefault(r.get("id_mutation"), []).append(r)
    out = []
    for idm, rs in muts.items():
        r0 = rs[0]
        locs = [x for x in rs if x.get("type_local")]
        hab = [x for x in locs if x.get("type_local") in HAB]
        if len(hab) != 1 or any(x.get("type_local") not in OK_TYPES for x in locs):
            continue
        codtype = "111" if hab[0]["type_local"] == "Maison" else "121"
        nat = str(r0.get("nature_mutation") or "")
        dm = str(r0.get("date_mutation") or "")[:10]
        out.append({"idmutation": idm, "datemut": dm, "anneemut": dm[:4], "valeurfonc": r0.get("valeur_fonciere"),
                    "sbati": sum((_f(x.get("surface_reelle_bati")) or 0) for x in hab), "codtypbien": codtype,
                    "libnatmut": "Vente" if nat == "Vente" else nat, "vefa": nat.startswith("Vente en l'état futur"),
                    "nblocmut": len(locs), "nbparmut": len({x.get("id_parcelle") for x in rs}),
                    "nbcomm": len({x.get("code_commune") for x in rs}), "l_codinsee": [r0.get("code_commune")],
                    "l_adresse": r0.get("adresse_nom_voie"), "nombre_pieces_principales": hab[0].get("nombre_pieces_principales"),
                    "_lat": _f(r0.get("latitude")), "_lon": _f(r0.get("longitude"))})
    return out


def _filtre_lignes(muts):
    """Interrogation de l'API rejouée sur des mutations fournies (hors ligne)."""
    def lire(loc, annee, codtype, s_min, s_max):
        k, v = loc.split("=", 1)
        if k == "code_insee":
            ok = lambda m: v in (m.get("l_codinsee") or [])
        else:
            x0, y0, x1, y1 = (float(t) for t in v.split(","))
            ok = lambda m: m["_lat"] is not None and m["_lon"] is not None and x0 <= m["_lon"] <= x1 and y0 <= m["_lat"] <= y1
        return [dict(m) for m in muts if str(m["anneemut"]) == str(annee) and m["codtypbien"] == codtype
                and m["libnatmut"] == "Vente" and s_min <= (m["sbati"] or 0) <= s_max and ok(m)]
    return lire


def _parse_int_ok(v):
    x = parse_int(v)
    return x if math.isfinite(x) else None


def ventes_cerema(lat, lon, insee, type_bien, surface, maintenant_ms, lire=None):
    """JS : fetchDvfComparables (rayon « auto », profondeur « auto »). `lire(loc, annee, codtype, smin, smax)`
    rend les mutations d'une interrogation : l'API du Cerema en ligne, des lignes fournies hors ligne."""
    from functools import cmp_to_key
    lire = lire or geomutations_cerema
    codtype = "111" if type_bien == "maison" else "121"
    annee = date_locale(maintenant_ms).year
    annees = [annee, annee - 1]
    bornes = [arrondi(surface * 0.55), arrondi(surface * 1.45)]

    def a_rayon(rayon):
        if rayon == "commune" or not lat or not lon:
            loc = f"code_insee={insee}"
        else:
            d = {1: 0.009, 2: 0.018, 5: 0.045}.get(rayon, 0.009)
            loc = (f"in_bbox={to_fixed(lon - d, 4)},{to_fixed(lat - d, 4)},{to_fixed(lon + d, 4)},{to_fixed(lat + d, 4)}")
        with ThreadPoolExecutor(len(annees)) as ex:
            par_an = list(ex.map(lambda y: lire(loc, y, codtype, bornes[0], bornes[1]), annees))
        return [m for a in par_an for m in a]

    def traiter(bruts):
        res = [r for r in bruts if (parse_float(r.get("valeurfonc")) or 0) > 10000]
        vus, garde = set(), []
        for r in res:   # dédoublonnage par identifiant de mutation
            k = r.get("idmutation") or r.get("idmutinvar")
            if k:
                if k in vus:
                    continue
                vus.add(k)
            garde.append(r)
        res = []
        for r in garde:   # hors VEFA, hors ventes de plusieurs lots, parcelles ou communes
            if r.get("vefa") in (True, "true", 1):
                continue
            nloc, npar, ncom = (_parse_int_ok(r.get(k)) for k in ("nblocmut", "nbparmut", "nbcomm"))
            if (nloc is not None and nloc >= 3) or (npar is not None and npar > 1) or (ncom is not None and ncom > 1):
                continue
            res.append(r)
        for r in res:
            c_lat, c_lon = parse_float(r.get("_lat")), parse_float(r.get("_lon"))
            r["_distanceM"] = (arrondi(_haversine_m(lat, lon, c_lat, c_lon))
                               if lat and lon and vrai(c_lat) and vrai(c_lon) else None)
        res.sort(key=lambda r: -date_parse(str(r.get("datemut"))))

        def cmp(a, b):
            sd = abs(parse_float(a.get("sbati")) - surface) - abs(parse_float(b.get("sbati")) - surface)
            if abs(sd) > 5:
                return sd
            dd = (a.get("_distanceM") or 99999) - (b.get("_distanceM") or 99999)
            if dd:
                return dd
            ka = str(a.get("idmutation") or a.get("idmutinvar") or a.get("_key") or "")
            kb = str(b.get("idmutation") or b.get("idmutinvar") or b.get("_key") or "")
            return (ka > kb) - (ka < kb)
        res.sort(key=cmp_to_key(cmp))
        return res[:25]

    def cascade():
        r1, r2 = a_rayon(1), a_rayon(2)
        p1 = traiter(r1)
        if len(p1) >= 3 or (len(r1) >= 12 and len(p1) >= 2):
            return p1, 1
        p2 = traiter(r2)
        if len(p2) >= 3:
            return p2, 2
        p5 = traiter(a_rayon(5))
        if len(p5) >= 3:
            return p5, 5
        pc = traiter(a_rayon("commune"))
        tous = sorted([(1, p1), (2, p2), (5, p5), ("commune", pc)], key=lambda x: -len(x[1]))
        return tous[0][1], tous[0][0]

    best, rayon = cascade()
    if len(best) < 5 and (annee - 2) not in annees:   # repli : on ajoute l'année n − 2
        annees = [annee, annee - 1, annee - 2]
        fb, fr = cascade()
        if len(fb) > len(best):
            best, rayon = fb, fr
    elargi = False
    if len(best) < 6:   # dernier recours : bande de surface élargie, sur trois ans
        bornes[:] = [arrondi(surface * 0.5), arrondi(surface * 1.6)]
        if (annee - 2) not in annees:
            annees = [annee, annee - 1, annee - 2]
        wb, wr = cascade()
        serre = rayon == 1 and len(best) >= 3
        def inf_egal(a, b):   # JS : `a <= b`, « commune » face à un nombre donne faux
            if isinstance(a, str) or isinstance(b, str):
                return isinstance(a, str) and isinstance(b, str) and a <= b
            return a <= b
        if len(wb) > len(best) and (not serre or inf_egal(wr, rayon)):
            best, rayon, elargi = wb, wr, True
    return best, {"rayon": rayon, "elargi": elargi, "source": "API DVF du Cerema"}


# ── Ventes de terrains à bâtir (JS : collecterTerrainsDVF) ───────────────────
def _terrains_cerema(loc, annee):
    j = _cerema_json(f"{CEREMA}/mutations/?{loc}&anneemut={annee}&codtypbien=21&libnatmut=Vente&page_size=500")
    return (j or {}).get("results") or []


def terrains_dvf(insee, lat, lon, terrain, maintenant_ms, lire=None):
    """Médiane des ventes de terrains à bâtir du secteur, comme l'application (st.terrainsDvf)."""
    if not (terrain > 0) or not insee:
        return None
    lire = lire or _terrains_cerema
    an = date_locale(maintenant_ms).year
    annees = [an - 1, an - 2, an - 3]

    def lire_tout(loc):
        with ThreadPoolExecutor(3) as ex:
            return [m for a in ex.map(lambda y: lire(loc, y), annees) for m in a]

    def nettoyer(rs):
        vus, out = set(), []
        for x in rs:
            v, t = parse_float(x.get("valeurfonc")), parse_float(x.get("sterr"))
            i = x.get("idmutation")
            if i and i in vus:
                continue
            vus.add(i)
            if v > 1000 and 100 <= t <= 10000 and 5 <= v / t <= 5000:
                out.append({"id": i, "v": v, "t": t, "d": x.get("datemut")})
        return out
    perimetre, ventes = "commune", nettoyer(lire_tout(f"code_insee={insee}"))
    if len(ventes) < 5 and lat and lon:
        d = 0.045
        perimetre = "environ 5 km"
        ventes = nettoyer(lire_tout(f"in_bbox={to_fixed(lon - d, 4)},{to_fixed(lat - d, 4)},{to_fixed(lon + d, 4)},{to_fixed(lat + d, 4)}"))
    ts = sorted(x["t"] for x in ventes)
    typique = arrondi(ts[len(ts) >> 1]) if ts else None
    proches = [x for x in ventes if terrain / 2 <= x["t"] <= terrain * 2]
    if len(proches) >= 5:
        ventes, perimetre = proches, perimetre + ", parcelles de taille voisine"
    pm2 = sorted(x["v"] / x["t"] for x in ventes)
    q = lambda p: pm2[min(len(pm2) - 1, math.floor(p * (len(pm2) - 1)))]
    iq = ([q(0.25) - 1.5 * (q(0.75) - q(0.25)), q(0.75) + 1.5 * (q(0.75) - q(0.25))] if len(pm2) >= 8
          else [-math.inf, math.inf])
    gardes = [v for v in pm2 if iq[0] <= v <= iq[1]]
    sig = f"{insee}|{arrondi(math.log2(terrain) * 2)}"
    if len(gardes) < 3:
        return {"sig": sig, "n": len(gardes), "prixM2": None, "perimetre": perimetre, "periode": f"{annees[2]}–{annees[0]}"}
    n = len(gardes)
    med = gardes[n >> 1] if n % 2 else (gardes[n // 2 - 1] + gardes[n // 2]) / 2
    dates = sorted(x["d"] for x in ventes if x["d"])
    return {"sig": sig, "n": n, "prixM2": arrondi(med), "perimetre": perimetre, "surfaceTypique": typique,
            "periode": f"{dates[0][:7]} à {dates[-1][:7]}" if dates else f"{annees[2]}–{annees[0]}"}


def terrains_lignes(lignes_dvf):
    """Hors ligne : mutations « terrain à bâtir » recomposées depuis des lignes DVF fournies."""
    muts = {}
    for l in lignes_dvf:
        if l.get("nature_mutation", "Vente") == "Vente" and str(l.get("code_nature_culture") or "") == "AB":
            muts.setdefault(l.get("id_mutation"), []).append(l)
    out = []
    for mid, ls in muts.items():
        if any(l.get("type_local") for l in ls):
            continue
        t = sum((_f(l.get("surface_terrain")) or 0) for l in {l.get("id_parcelle"): l for l in ls}.values())
        out.append({"idmutation": mid, "valeurfonc": ls[0].get("valeur_fonciere"), "sterr": t,
                    "datemut": str(ls[0].get("date_mutation") or "")[:10], "anneemut": str(ls[0].get("date_mutation") or "")[:4],
                    "l_codinsee": [ls[0].get("code_commune")], "_lat": _f(ls[0].get("latitude")), "_lon": _f(ls[0].get("longitude"))})

    def lire(loc, annee):
        k, v = loc.split("=", 1)
        if k == "code_insee":
            ok = lambda m: v in m["l_codinsee"]
        else:
            x0, y0, x1, y1 = (float(t) for t in v.split(","))
            ok = lambda m: m["_lat"] is not None and m["_lon"] is not None and x0 <= m["_lon"] <= x1 and y0 <= m["_lat"] <= y1
        return [m for m in out if m["anneemut"] == str(annee) and ok(m)]
    return lire
