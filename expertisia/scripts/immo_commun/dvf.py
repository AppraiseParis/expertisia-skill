"""Ventes DVF (Demandes de valeurs foncières, DGFiP) : téléchargement, nettoyage, comparables.

Source : fichiers geo-dvf publiés sur data.gouv.fr (une ligne par local et par parcelle).
Les règles de nettoyage reprennent celles éprouvées dans Expertisia :

- une mutation est RECOMPOSÉE (plusieurs lignes = une vente), jamais comptée deux fois ;
- seules les ventes d'UN seul logement (avec ou sans dépendances) sont gardées : le prix
  d'une vente de plusieurs logements ne se partage pas ;
- le filtrage se fait sur le prix au m², jamais sur le prix absolu ;
- un prix anormalement bas (< 40 % de la médiane locale, dès 10 ventes) est écarté et
  RENVOYÉ à part : un comparable disparu sans explication rend un rapport contestable.

Usage en ligne de commande :
  python -m immo_commun.dvf --lat 48.863 --lon 2.3685 --commune 75111 \
      --type appartement --surface 62 --rayon 500 --annees 2022-2025 --sortie comparables.json
  # sans réseau (ChatGPT, poste fermé) : --csv fichier1.csv fichier2.csv
"""
import argparse
import csv
import datetime as dt
import gzip
import io
import json
import math
import os
import statistics
import sys
import urllib.request

BASE = "https://files.data.gouv.fr/geo-dvf/latest/csv/{annee}/communes/{dep}/{commune}.csv"
TYPES = {"appartement": "Appartement", "maison": "Maison"}
SEUIL_PRIX_BAS = 0.40
SEUIL_PRIX_HAUT = 2.50
MIN_REF = 10
R_TERRE = 6371000


def _dep(code_commune):
    c = str(code_commune)
    return c[:3] if c.startswith("97") else c[:2]


def telecharger(code_commune, annee, cache=None, timeout=60):
    """Renvoie le texte CSV d'une commune pour une année (None si absent)."""
    cache = cache or os.path.join(os.path.expanduser("~"), ".cache", "immo-dvf")
    os.makedirs(cache, exist_ok=True)
    chemin = os.path.join(cache, f"{annee}-{code_commune}.csv")
    if os.path.exists(chemin):
        with open(chemin, encoding="utf-8") as f:
            return f.read()
    url = BASE.format(annee=annee, dep=_dep(code_commune), commune=code_commune)
    req = urllib.request.Request(url, headers={"User-Agent": "immo-skill/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            brut = r.read()
    except Exception as e:  # 404 : année pas encore publiée, ou commune sans vente
        print(f"[dvf] {annee} {code_commune} indisponible ({e})", file=sys.stderr)
        return None
    if brut[:2] == b"\x1f\x8b":
        brut = gzip.decompress(brut)
    texte = brut.decode("utf-8")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    return texte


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
        adresse = " ".join(x for x in (p.get("adresse_numero"), p.get("adresse_suffixe"), p.get("adresse_nom_voie")) if x)
        ventes.append({
            "id_mutation": mid,
            "date": p["date_mutation"],
            "prix": prix,
            "surface": surf,
            "carrez": _f(p.get("lot1_surface_carrez")),
            "pieces": int(_f(p.get("nombre_pieces_principales")) or 0),
            "terrain": terrain or None,
            "dependances": dependances,
            "prix_m2": round(prix / surf),
            "adresse": f"{adresse}, {p.get('code_postal', '')} {p.get('nom_commune', '')}".strip(", "),
            "code_commune": p.get("code_commune"),
            "lat": lat,
            "lon": lon,
            "source": "DVF (DGFiP), fichiers geo-dvf, data.gouv.fr",
        })
    return ventes


def distance_m(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_TERRE * math.asin(math.sqrt(a))


def lire_csv(chemins):
    lignes = []
    for c in chemins:
        ouvrir = gzip.open if c.endswith(".gz") else open
        with ouvrir(c, "rt", encoding="utf-8") as f:
            lignes.extend(csv.DictReader(f))
    return lignes


def charger(communes, annees, cache=None):
    lignes = []
    for c in communes:
        for a in annees:
            t = telecharger(c, a, cache)
            if t:
                lignes.extend(csv.DictReader(io.StringIO(t)))
    return lignes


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


def comparables(lignes, type_bien, lat=None, lon=None, rayon=500, surface=None, tolerance=0.30,
                pieces=None, date_valeur=None, anterieures_seulement=False, rayon_max=2000, minimum=8):
    """Sélectionne les comparables. Élargit le rayon par paliers tant qu'il y en a moins que `minimum`.

    `anterieures_seulement` : en matière fiscale (succession, donation, IFI), seules les ventes
    antérieures à la date de valeur sont admises par le juge.
    """
    ventes = recomposer(lignes, type_bien)
    dv = dt.date.fromisoformat(date_valeur) if date_valeur else dt.date.today()
    if anterieures_seulement:
        ventes = [v for v in ventes if dt.date.fromisoformat(v["date"]) <= dv]
    if surface:
        ventes = [v for v in ventes if surface * (1 - tolerance) <= v["surface"] <= surface * (1 + tolerance)]
    if pieces:
        ventes = [v for v in ventes if not v["pieces"] or abs(v["pieces"] - pieces) <= 1]
    r = rayon
    retenues = ventes
    if lat is not None and lon is not None:
        for v in ventes:
            v["distance_m"] = round(distance_m(lat, lon, v["lat"], v["lon"])) if v["lat"] and v["lon"] else None
        while True:
            retenues = [v for v in ventes if v["distance_m"] is not None and v["distance_m"] <= r]
            if len(retenues) >= minimum or r >= rayon_max:
                break
            r = min(rayon_max, int(r * 1.5))
    ecartees = []
    if len(retenues) >= MIN_REF:
        med = statistics.median(v["prix_m2"] for v in retenues)
        garde = []
        for v in retenues:
            if v["prix_m2"] < SEUIL_PRIX_BAS * med:
                ecartees.append({**v, "motif": f"prix au m² < {int(SEUIL_PRIX_BAS*100)} % de la médiane locale ({round(med)} €/m²)"})
            elif v["prix_m2"] > SEUIL_PRIX_HAUT * med:
                ecartees.append({**v, "motif": f"prix au m² > {int(SEUIL_PRIX_HAUT*100)} % de la médiane locale ({round(med)} €/m²)"})
            else:
                garde.append(v)
        retenues = garde
    retenues.sort(key=lambda v: (v.get("distance_m") or 0, v["date"]))
    return {"retenues": retenues, "ecartees": ecartees, "rayon_utilise_m": r, "elargi": r != rayon,
            "date_valeur": dv.isoformat()}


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
    ap.add_argument("--csv", nargs="*", default=[], help="fichiers geo-dvf déjà téléchargés (mode hors ligne)")
    ap.add_argument("--annees", default=f"{dt.date.today().year-4}-{dt.date.today().year}")
    ap.add_argument("--type", choices=list(TYPES), default="appartement")
    ap.add_argument("--lat", type=float)
    ap.add_argument("--lon", type=float)
    ap.add_argument("--rayon", type=int, default=500)
    ap.add_argument("--surface", type=float)
    ap.add_argument("--pieces", type=int)
    ap.add_argument("--date-valeur")
    ap.add_argument("--anterieures", action="store_true", help="seulement les ventes antérieures à la date de valeur")
    ap.add_argument("--sortie", help="fichier JSON de sortie (sinon stdout)")
    a = ap.parse_args(argv)
    if not a.csv and not a.commune:
        ap.error("--commune ou --csv requis")
    lignes = lire_csv(a.csv) if a.csv else charger(a.commune, _annees(a.annees))
    res = comparables(lignes, a.type, a.lat, a.lon, a.rayon, a.surface, pieces=a.pieces,
                      date_valeur=a.date_valeur, anterieures_seulement=a.anterieures)
    res["tendance_annuelle"] = tendance_annuelle(res["retenues"])
    res["statistiques"] = statistiques(res["retenues"])
    txt = json.dumps(res, ensure_ascii=False, indent=2)
    if a.sortie:
        with open(a.sortie, "w", encoding="utf-8") as f:
            f.write(txt)
        s = res["statistiques"]
        print(f"{s.get('n', 0)} comparables (rayon {res['rayon_utilise_m']} m), médiane {s.get('mediane')} €/m² → {a.sortie}")
    else:
        print(txt)


if __name__ == "__main__":
    main()
