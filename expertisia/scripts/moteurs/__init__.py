"""Moteurs propres aux biens qui ne s'évaluent pas comme un logement (immeuble, terrain, murs…).

Chaque module expose `calculer(dossier, bien, ctx)` et rend un dictionnaire commun : valeur, fourchette,
méthodes (avec leur poids), détail par méthode, désignation, situation locative, réserves, fiabilité.
Port fidèle des fonctions de l'application Expertisia (mêmes formules, mêmes références à la Charte).
Toutes les hypothèses sont saisies par l'expert : un champ manquant lève `Manque`, le script s'arrête
et dit lequel.
"""
import math


class Manque(ValueError):
    pass


def arrondi(x):
    """Math.round de JavaScript (demi vers le haut)."""
    return int(math.floor(x + 0.5))


def f2(v):
    """Nombre à deux décimales au plus, virgule décimale (comme l'application)."""
    x = arrondi(v * 100) / 100
    return (str(int(x)) if x == int(x) else str(x)).replace(".", ",")


def fmt(v):
    return f"{arrondi(v):,}".replace(",", " ")


def pct_ecart(e):
    return ("+" if e >= 0 else "") + f"{e * 100:.1f}".replace(".", ",") + " %"


def val(h, cle, defaut=0.0):
    v = (h or {}).get(cle)
    return defaut if v is None or v == "" else float(v)


def exiger(h, cles, prefixe):
    """Arrête le calcul si une saisie de l'expert manque : `cles` = {clé: libellé}."""
    manque = [lib for k, lib in cles.items() if (h or {}).get(k) in (None, "")]
    if manque:
        raise Manque(f"{prefixe} : renseignez {', '.join(manque)}")


def bail_construction(V, revenu, taux_pct, travaux, detail, droit):
    """Droits du preneur d'un bail à construction : les constructions reviennent au bailleur du terrain à
    l'échéance ; leur valeur est celle des revenus qu'elles procurent jusque-là, redevance déduite,
    actualisés : V = R × (1 − (1 + i)^−n) / i. Port de `_bailConstruction`."""
    if (droit or {}).get("type") != "bail_construction":
        return V, False
    n = val(droit, "duree_restante")
    red = max(0.0, val(droit, "redevance"))
    t_pct = val(droit, "taux") if val(droit, "taux") > 0 else taux_pct
    if not n > 0:
        raise Manque("Bail à construction : renseignez le nombre d'années restant à courir jusqu'à l'échéance du bail (droit.duree_restante)")
    R, i = revenu - red, t_pct / 100
    if not R > 0:
        raise Manque("Bail à construction : la redevance absorbe le revenu ; vérifiez les montants")
    a = (1 - (1 + i) ** -n) / i
    Vb = R * a - (travaux if travaux > 0 else 0)
    detail.append(f"Bail à construction, droits du preneur : les constructions reviennent au bailleur du terrain dans {f2(n)} an(s). "
                  f"Revenu {fmt(revenu)} €/an" + (f" − redevance {fmt(red)} €/an" if red > 0 else "") + f" = {fmt(R)} €/an, "
                  f"actualisé à {f2(t_pct)} % sur {f2(n)} an(s) (coefficient {f2(a)})" + (", travaux déduits" if travaux > 0 else "")
                  + f" = {fmt(Vb)} € ; valeur en pleine propriété, pour mémoire : {fmt(V)} €")
    return Vb, True


def sans_bail_construction(dos, nature):
    """Les moteurs qui ne savent pas évaluer les droits d'un preneur à bail à construction le refusent
    plutôt que de rendre une valeur en pleine propriété sous ce nom."""
    if ((dos or {}).get("droit") or {}).get("type") == "bail_construction":
        raise Manque(f"{nature} : le bail à construction n'est pas pris en charge pour ce type de bien ; évaluez la pleine "
                     "propriété et traitez les droits du preneur à part")


def niveau(score):
    return "élevée" if score >= 80 else "correcte" if score >= 60 else "moyenne" if score >= 40 else "indicatif"
