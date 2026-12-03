"""Type de bien : vérifié par le script, pas seulement par la consigne.

Chaque skill déclare les types que son moteur calcule. Un alias courant est ramené à son type
(un loft est un appartement, une villa une maison) ; un type que le skill ne calcule pas arrête le
calcul avec un message clair, plutôt que de produire une valeur de logement pour des bureaux.
"""
import unicodedata

ALIAS = {
    "appartement": ("appartement", False), "studio": ("appartement", False), "duplex": ("appartement", False),
    "triplex": ("appartement", False), "loft": ("appartement", True), "souplex": ("appartement", True),
    "maison": ("maison", False), "pavillon": ("maison", False), "villa": ("maison", False),
}


class TypeNonCouvert(ValueError):
    pass


def _cle(t):
    t = unicodedata.normalize("NFD", str(t or "").strip().lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn").replace("-", " ").replace("_", " ")


def normaliser(bien, admis=("appartement", "maison")):
    """Ramène bien["type"] à un type admis (alias compris) et pose « atypique » pour un loft ou un souplex.
    Lève TypeNonCouvert sinon. Modifie et rend le dictionnaire."""
    brut = bien.get("type") or "appartement"
    k = _cle(brut)
    t, atyp = ALIAS.get(k, (k.replace(" ", "_"), False))
    if t not in admis:
        raise TypeNonCouvert(f"type « {brut} » non couvert par cette version (types calculés : {', '.join(admis)})")
    if t != brut:
        bien["type_saisi"] = brut
    bien["type"] = t
    if atyp and "atypique" not in bien:
        bien["atypique"] = True
    return bien
