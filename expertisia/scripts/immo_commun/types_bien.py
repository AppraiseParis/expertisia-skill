"""Type de bien : vérifié par le script, pas seulement par la consigne.

Chaque skill déclare les types que son moteur calcule. Un alias courant est ramené à son type
(un loft est un appartement, une villa une maison) ; un type que le skill ne calcule pas arrête le
calcul avec un message clair, plutôt que de produire une valeur de logement pour des bureaux.
"""
import unicodedata

# Les onze types d'une expertise, dans l'ordre où l'assistant les propose (étape 0).
CATALOGUE = {
    "appartement": "Appartement",
    "maison": "Maison",
    "commerce": "Murs de commerce, local d'activité, entrepôt",
    "bureaux": "Bureaux",
    "hotel": "Hôtel (murs)",
    "exploitation": "EHPAD, clinique, résidence gérée (murs)",
    "terrain": "Terrain à bâtir",
    "immeuble": "Immeuble de rapport (en bloc)",
    "exception": "Bien d'exception (château, demeure, propriété atypique)",
    "rural": "Bien rural (terres, vignes, forêt, ferme)",
    "viager": "Viager",
}

ALIAS = {
    "appartement": ("appartement", False), "studio": ("appartement", False), "duplex": ("appartement", False),
    "triplex": ("appartement", False), "loft": ("appartement", True), "souplex": ("appartement", True),
    "maison": ("maison", False), "pavillon": ("maison", False), "villa": ("maison", False),
    "commerce": ("commerce", False), "murs de commerce": ("commerce", False), "local commercial": ("commerce", False),
    "boutique": ("commerce", False), "local d activite": ("commerce", False), "local activite": ("commerce", False),
    "entrepot": ("commerce", False), "bureau": ("bureaux", False), "bureaux": ("bureaux", False),
    "hotel": ("hotel", False), "exploitation": ("exploitation", False), "ehpad": ("exploitation", False),
    "clinique": ("exploitation", False), "residence geree": ("exploitation", False),
    "terrain": ("terrain", False), "terrain a batir": ("terrain", False),
    "immeuble": ("immeuble", False), "immeuble de rapport": ("immeuble", False),
    "exception": ("exception", False), "bien d exception": ("exception", False), "chateau": ("exception", False),
    "demeure": ("exception", False), "rural": ("rural", False), "bien rural": ("rural", False),
    "ferme": ("rural", False), "terres": ("rural", False), "vignes": ("rural", False), "foret": ("rural", False),
    "viager": ("viager", False),
}


class TypeNonCouvert(ValueError):
    pass


def _cle(t):
    t = unicodedata.normalize("NFD", str(t or "").strip().lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn").replace("-", " ").replace("_", " ").replace("'", " ")


def _listes(admis):
    a = ", ".join(admis)
    venir = [t for t in CATALOGUE if t not in admis]
    return f"types calculés : {a}" + (f" ; à venir : {', '.join(venir)}" if venir else "")


def normaliser(bien, admis=("appartement", "maison"), obligatoire=False):
    """Ramène bien["type"] à un type admis (alias compris) et pose « atypique » pour un loft ou un souplex.
    Lève TypeNonCouvert sinon. Avec `obligatoire`, un type absent est refusé au lieu de valoir
    « appartement ». Modifie et rend le dictionnaire."""
    brut = bien.get("type")
    if not brut:
        if obligatoire:
            raise TypeNonCouvert(f"type de bien manquant : renseignez bien.type ({_listes(admis)})")
        brut = "appartement"
    k = _cle(brut)
    if k not in ALIAS and k.replace(" ", "_") not in CATALOGUE:
        raise TypeNonCouvert(f"type « {brut} » non reconnu ({_listes(admis)})")
    t, atyp = ALIAS.get(k, (k.replace(" ", "_"), False))
    if t not in admis:
        raise TypeNonCouvert(f"type « {brut} » non couvert par cette version ({_listes(admis)})")
    if t != brut:
        bien["type_saisi"] = brut
    bien["type"] = t
    if atyp and "atypique" not in bien:
        bien["atypique"] = True
    return bien
