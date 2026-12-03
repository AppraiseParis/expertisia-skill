"""Barème de plus-values et moins-values, tenu dans un fichier YAML séparé du code.

Chaque critère (état, étage, vue, DPE…) propose des options. Chaque option porte :
  coef           valeur par défaut (1 = neutre, 1,05 = +5 %, 0,90 = −10 %)
  plage          [min, max] dans laquelle l'utilisateur peut l'ajuster
  justification  pourquoi ce coefficient (une phrase lisible par un client)
  source         d'où il vient (étude, doctrine, mesure)

Les paramètres scalaires (forfaits parking, taux de capitalisation…) suivent la même
forme sous `parametres:` avec `valeur` au lieu de `coef`.

Vérifier un barème modifié :  python -m immo_commun.bareme verifier bareme.yaml
"""
import sys

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("Le module PyYAML manque : pip install pyyaml")


class HorsPlage(ValueError):
    pass


def charger(chemin):
    with open(chemin, encoding="utf-8") as f:
        b = yaml.safe_load(f)
    erreurs = verifier(b)
    if erreurs:
        raise ValueError(f"Barème {chemin} invalide :\n- " + "\n- ".join(erreurs))
    return b


def fusionner(base, surcharge):
    """Fusion récursive : un barème personnel ne réécrit que ce qu'il contient."""
    if not isinstance(base, dict) or not isinstance(surcharge, dict):
        return surcharge
    out = dict(base)
    for k, v in surcharge.items():
        out[k] = fusionner(base.get(k), v) if k in base else v
    return out


def _feuilles(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from _feuilles(x)
    elif isinstance(v, list):
        for x in v:
            yield from _feuilles(x)
    elif isinstance(v, (int, float)) and not isinstance(v, bool):
        yield v


def _verifier_entree(nom, e, cle, erreurs):
    v = e.get(cle)
    p = e.get("plage")
    if isinstance(v, (dict, list)):
        if p is None:
            if not str(e.get("source", "")).strip():
                erreurs.append(f"{nom} : source absente")
            return
        for x in _feuilles(v):
            if not (p[0] <= x <= p[1]):
                erreurs.append(f"{nom} : valeur {x} hors de sa plage {p}")
        if not str(e.get("justification", "")).strip():
            erreurs.append(f"{nom} : justification absente")
        return
    if not isinstance(v, (int, float)):
        erreurs.append(f"{nom} : `{cle}` manquant ou non numérique")
        return
    if not (isinstance(p, list) and len(p) == 2 and p[0] <= p[1]):
        erreurs.append(f"{nom} : `plage` doit être [min, max]")
    elif not (p[0] <= v <= p[1]):
        erreurs.append(f"{nom} : {cle} {v} hors de sa plage {p}")
    if not str(e.get("justification", "")).strip():
        erreurs.append(f"{nom} : justification absente")
    if not str(e.get("source", "")).strip():
        erreurs.append(f"{nom} : source absente")


def verifier(b):
    erreurs = []
    if not isinstance(b, dict):
        return ["le fichier ne contient pas un dictionnaire YAML"]
    for c, crit in (b.get("criteres") or {}).items():
        opts = crit.get("options") or {}
        if not opts:
            erreurs.append(f"critère {c} : aucune option")
        if crit.get("defaut") not in opts:
            erreurs.append(f"critère {c} : l'option par défaut `{crit.get('defaut')}` n'existe pas")
        for o, e in opts.items():
            _verifier_entree(f"{c}.{o}", e, "coef", erreurs)
    for p, e in (b.get("parametres") or {}).items():
        if isinstance(e, dict) and "valeur" in e:
            _verifier_entree(f"parametres.{p}", e, "valeur", erreurs)
    if b.get("selection"):
        from . import selection as S
        erreurs += S.verifier(S.config(b))
    return erreurs


def parametre(b, nom, cle=None):
    e = b["parametres"][nom]
    v = e["valeur"]
    if isinstance(v, dict) and cle is not None:
        return v[cle]
    return v


def appliquer(b, selections, ajustements=None, criteres=None):
    """Calcule les coefficients retenus.

    selections  {critère: option}  — options absentes : option par défaut du barème
    ajustements {critère: coef ou {"coef": x, "justification": "..."}}
                un coef hors de la plage de l'option exige une justification, sinon HorsPlage.
    Renvoie (produit, lignes) ; chaque ligne est traçable (option, coef, plage, justification, source).
    """
    ajustements = ajustements or {}
    lignes, produit = [], 1.0
    for c, crit in b["criteres"].items():
        if criteres is not None and c not in criteres:
            continue
        o = selections.get(c) or crit["defaut"]
        if o not in crit["options"]:
            raise KeyError(f"{c} : option `{o}` inconnue (possibles : {', '.join(crit['options'])})")
        e = crit["options"][o]
        coef, ajuste, motif = e["coef"], False, None
        if c in ajustements and ajustements[c] is not None:
            a = ajustements[c]
            nouveau = a["coef"] if isinstance(a, dict) else a
            motif = a.get("justification") if isinstance(a, dict) else None
            lo, hi = e["plage"]
            if not (lo <= nouveau <= hi) and not motif:
                raise HorsPlage(f"{c} : {nouveau} hors de la plage [{lo} ; {hi}] — ajoutez une justification")
            coef, ajuste = float(nouveau), nouveau != e["coef"]
        produit *= coef
        lignes.append({
            "critere": c, "libelle": crit.get("libelle", c), "option": o,
            "option_libelle": e.get("libelle", o), "coef": round(coef, 4),
            "coef_defaut": e["coef"], "plage": e["plage"], "ajuste": ajuste,
            "justification": motif or e["justification"], "source": e["source"],
            "impact_pct": round((coef - 1) * 100, 1),
        })
    return round(produit, 4), lignes


def questions(b):
    """Liste des questions à poser pour les critères que les pièces n'ont pas renseignés."""
    return [{"critere": c, "question": crit.get("question", crit.get("libelle", c)),
             "options": {o: e.get("libelle", o) for o, e in crit["options"].items()},
             "defaut": crit["defaut"]} for c, crit in b["criteres"].items()]


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "verifier":
        sys.exit("Usage : python -m immo_commun.bareme verifier bareme.yaml")
    with open(sys.argv[2], encoding="utf-8") as f:
        errs = verifier(yaml.safe_load(f))
    if errs:
        print("Barème invalide :\n- " + "\n- ".join(errs))
        sys.exit(1)
    print("Barème valide.")
