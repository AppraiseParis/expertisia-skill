"""Environnement du bien, d'après des services publics en accès libre (sans clé ni inscription) :

- Géorisques (ministère de la Transition écologique) : risques naturels et technologiques
  connus à l'adresse ;
- Géoportail de l'urbanisme (API Carto de l'IGN) : zone du document d'urbanisme (PLU, PLUi)
  à l'emplacement du bien.

Ces données décrivent ; elles n'entrent pas dans le calcul de la valeur. Un service injoignable
laisse la rubrique « non disponible », jamais une valeur inventée.

Usage : python -m immo_commun.environnement --lat 48.863 --lon 2.3685
"""
import argparse
import json
import sys
import urllib.parse
import urllib.request

GEORISQUES = "https://georisques.gouv.fr/api/v1/resultats_rapport_risque?latlon={lon},{lat}"
GPU = "https://apicarto.ign.fr/api/gpu/zone-urba?geom={geom}"
AGENT = {"User-Agent": "immo-skill/0.2"}


def _get(url, timeout=25):
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=timeout) as r:
        return json.load(r)


def risques(lat, lon):
    """{"naturels": [(libellé, statut)], "technologiques": [...], "url": lien Géorisques} ou None."""
    try:
        d = _get(GEORISQUES.format(lat=lat, lon=lon))
    except Exception as e:
        print(f"[environnement] Géorisques indisponible ({e})", file=sys.stderr)
        return None

    def liste(bloc):
        out = []
        for r in (bloc or {}).values():
            if isinstance(r, dict) and r.get("present"):
                out.append((r.get("libelle"), r.get("libelleStatutAdresse") or r.get("libelleStatutCommune") or "existant"))
        return out
    return {"naturels": liste(d.get("risquesNaturels")), "technologiques": liste(d.get("risquesTechnologiques")),
            "url": d.get("url")}


def urbanisme(lat, lon):
    """Zone(s) du document d'urbanisme au point : [{libelle, libelong, typezone, document, date}] ou None."""
    geom = urllib.parse.quote(json.dumps({"type": "Point", "coordinates": [lon, lat]}))
    try:
        d = _get(GPU.format(geom=geom))
    except Exception as e:
        print(f"[environnement] Géoportail de l'urbanisme indisponible ({e})", file=sys.stderr)
        return None
    out = []
    for f in d.get("features") or []:
        p = f.get("properties") or {}
        date = str(p.get("datvalid") or p.get("datappro") or "")
        out.append({"libelle": p.get("libelle"), "libelong": p.get("libelong"), "typezone": p.get("typezone"),
                    "document": p.get("partition"),
                    "date": f"{date[6:8]}/{date[4:6]}/{date[:4]}" if len(date) == 8 and date.isdigit() else date})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Risques et urbanisme au point (services publics, sans clé)")
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    a = ap.parse_args(argv)
    print(json.dumps({"risques": risques(a.lat, a.lon), "urbanisme": urbanisme(a.lat, a.lon)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
