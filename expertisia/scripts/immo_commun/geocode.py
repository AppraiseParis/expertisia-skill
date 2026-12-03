"""Géocodage d'une adresse française (Géoplateforme IGN, service public, sans clé).

Usage : python -m immo_commun.geocode "10 rue Oberkampf, Paris"
"""
import json
import sys
import urllib.parse
import urllib.request

URL = "https://data.geopf.fr/geocodage/search"


def geocoder(adresse, timeout=15):
    """Renvoie {label, lat, lon, code_commune, code_postal, ville, score} ou None."""
    q = urllib.parse.urlencode({"q": adresse, "limit": 1})
    req = urllib.request.Request(f"{URL}?{q}", headers={"User-Agent": "immo-skill/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    feats = data.get("features") or []
    if not feats:
        return None
    f = feats[0]
    p = f["properties"]
    lon, lat = f["geometry"]["coordinates"]
    return {
        "label": p.get("label"),
        "lat": lat,
        "lon": lon,
        "code_commune": p.get("citycode"),
        "code_postal": p.get("postcode"),
        "ville": p.get("city"),
        "score": round(p.get("score", 0), 3),
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Usage : python -m immo_commun.geocode \"adresse\"")
    print(json.dumps(geocoder(" ".join(sys.argv[1:])), ensure_ascii=False, indent=2))
