"""Viager. Port du bloc viager du moteur Expertisia (`_viagerSurvie`, `_viagerAnnuite`).

Le viager s'applique à un logement (appartement ou maison) évalué libre par le moteur résidentiel :
valeur libre → valeur occupée, en retirant le droit d'usage et d'habitation réservé au crédirentier,
valorisé comme le loyer de marché actualisé sur la durée d'occupation probable → bouquet + rente viagère.
Table de mortalité INSEE 2020-2022 (`bareme/mortalite-insee-2020-2022.json`), taux technique saisi par
l'expert. Annuité viagère à terme échu a(x) = Σ S(x+t)/S(x) × (1+i)^−t ; paiements mensuels :
a + 11/24 (Woolhouse). Deux têtes, rente réversible : probabilité du dernier survivant. Recoupement
par le barème fiscal (CGI art. 669 et 762 II), sans effet sur la valeur.
"""
import json
import os

from . import Manque, arrondi, f2, fmt

_TABLE = None


def table():
    global _TABLE
    if _TABLE is None:
        p = os.path.join(os.path.dirname(__file__), "..", "..", "bareme", "mortalite-insee-2020-2022.json")
        with open(p, encoding="utf-8") as f:
            _TABLE = json.load(f)
    return _TABLE


def survie(sexe, age, t):
    T = table()
    tab, i0 = T["F" if sexe == "F" else "H"], int(age) - T["age0"]
    if i0 < 0 or i0 >= len(tab) or not tab[i0] > 0:
        return None
    j = i0 + t
    return 0.0 if j >= len(tab) else tab[j] / tab[i0]


def annuite(tetes, i):
    """Facteurs de rente : annuel (terme échu), mensuel (Woolhouse) et espérance de vie (dernier survivant)."""
    a = e = 0.0
    for t in range(1, 71):
        p = [survie(x["sexe"], x["age"], t) for x in tetes]
        if any(v is None for v in p):
            return None
        pd = p[0] if len(p) == 1 else p[0] + p[1] - p[0] * p[1]
        a += pd / (1 + i) ** t
        e += pd
        if pd < 1e-6:
            break
    return {"annuel": a, "mensuel": a + 11 / 24, "esperance": e + 0.5}


def _fiscal(age):
    return (0.90 if age < 21 else 0.80 if age < 31 else 0.70 if age < 41 else 0.60 if age < 51 else 0.50 if age < 61
            else 0.40 if age < 71 else 0.30 if age < 81 else 0.20 if age < 91 else 0.10)


def calculer(h, valeur_libre, droit):
    """`h` : dossier, clé "viager". Rend le détail du viager et la valeur occupée (ou libre)."""
    mode = h.get("mode")
    if mode not in ("occupe", "libre"):
        raise Manque("Viager : précisez le mode (viager.mode : occupe ou libre)")
    if (droit or {}).get("type", "pleine_propriete") != "pleine_propriete":
        raise Manque("Viager : le bien vendu en viager s'évalue en pleine propriété (droit.type : pleine_propriete)")
    tetes = h.get("credirentiers") or []
    if not 1 <= len(tetes) <= 2 or any(x.get("sexe") not in ("F", "H") or not x.get("age") for x in tetes):
        raise Manque("Viager : renseignez le sexe (F ou H) et l'âge de un ou deux crédirentiers (viager.credirentiers)")
    if h.get("taux_technique") in (None, ""):
        raise Manque("Viager : renseignez le taux technique (%) retenu par l'expert (viager.taux_technique)")
    i = float(h["taux_technique"]) / 100
    if not i > 0:
        raise Manque("Viager : le taux technique doit être positif")
    ann = annuite(tetes, i)
    if not ann:
        raise Manque("Viager : âge hors de la table de mortalité (40 à 104 ans)")
    duh, lignes = 0.0, []
    if mode == "occupe":
        if h.get("loyer_mensuel") in (None, "") or not float(h["loyer_mensuel"]) > 0:
            raise Manque("Viager occupé : renseignez le loyer de marché mensuel du bien (viager.loyer_mensuel), qui fonde la valeur "
                         "du droit d'usage et d'habitation")
        duh = float(h["loyer_mensuel"]) * 12 * ann["mensuel"]
    if h.get("bouquet") in (None, ""):
        raise Manque("Viager : renseignez le bouquet (€) convenu ou envisagé (viager.bouquet, 0 si aucun)")
    occ = valeur_libre - duh
    bq = min(float(h["bouquet"]), occ)
    cap = occ - bq
    rente = cap / ann["mensuel"]
    jeune = min(x["age"] for x in tetes)
    duh_fiscal = valeur_libre * 0.6 * _fiscal(jeune) if mode == "occupe" else 0
    qui = " et ".join(f"{'femme' if x['sexe'] == 'F' else 'homme'} de {x['age']} ans" for x in tetes)
    lignes.append(f"Crédirentier(s) : {qui}{', rente réversible' if len(tetes) == 2 else ''} ; espérance de vie {f2(ann['esperance'])} ans "
                  f"({table()['source']}) ; taux technique {f2(i * 100)} % ; facteur de rente mensuelle {f2(ann['mensuel'])} années")
    lignes.append(f"Valeur libre du bien : {fmt(valeur_libre)} €")
    if mode == "occupe":
        lignes.append(f"Droit d'usage et d'habitation réservé : loyer de marché {fmt(h['loyer_mensuel'])} €/mois × 12 × {f2(ann['mensuel'])} = "
                      f"{fmt(duh)} € → valeur occupée {fmt(occ)} € ({f2((occ / valeur_libre - 1) * 100)} %)")
        lignes.append(f"Recoupement fiscal (CGI art. 669 et 762 II) : droit d'usage et d'habitation à 60 % de l'usufruit au barème = "
                      f"{fmt(duh_fiscal)} € ; sans effet sur la valeur")
    lignes.append(f"Bouquet {fmt(bq)} € ; capital à convertir en rente {fmt(cap)} € → rente viagère de {fmt(rente)} €/an, "
                  f"soit {fmt(rente / 12)} €/mois")
    return {"mode": mode, "credirentiers": tetes, "taux": i * 100, "esperance": round(ann["esperance"], 1),
            "facteur": round(ann["mensuel"], 3), "valeur_libre": arrondi(valeur_libre), "duh": arrondi(duh),
            "valeur_occupee": arrondi(occ), "bouquet": arrondi(bq), "capital": arrondi(cap), "rente_annuelle": arrondi(rente),
            "rente_mensuelle": arrondi(rente / 12), "duh_fiscal": arrondi(duh_fiscal), "source": table()["source"], "lignes": lignes,
            "ratio": occ / valeur_libre if valeur_libre else 1.0}
