"""Actualisation des flux (DCF), module commun aux biens de rapport.

Revenu net année par année : loyer en place (indexé) jusqu'à l'échéance du bail, puis loyer de
renouvellement ou de marché (indexé), moins la vacance éventuelle l'année de la relocation et la
provision pour travaux ; revente en fin de période = revenu de l'année suivante ÷ taux de sortie,
frais de cession déduits ; le tout actualisé au taux exigé par l'investisseur.

En recoupement par défaut, sans poids : la valeur de revente y pèse lourd, et la capitalisation reste
la méthode principale (Charte de l'expertise, III-2.3). L'expert peut en faire la méthode principale.
Horizon recommandé de 6 à 10 ans ; au-delà, le rapport signale des hypothèses fragiles.

Toutes les hypothèses sont saisies par l'expert : un champ manquant arrête le calcul et le dit.
Port fidèle de `_dcfFlux` du moteur Expertisia.
"""
import math

MODES = ("recoupement", "principal")
# Champ du dossier → libellé dans le message d'erreur. Saisis en pour cent, comme dans l'application.
OBLIGATOIRES = {
    "duree": "durée de détention (années)",
    "taux_actualisation": "taux d'actualisation (%)",
    "taux_sortie": "taux de sortie (%)",
    "croissance": "croissance annuelle des loyers (%)",
    "frais_cession": "frais de cession à la revente (%)",
    "provision_travaux": "provision pour travaux (% du revenu)",
}
HORIZON_MAX = 10


class HypotheseManquante(ValueError):
    pass


def _arrondi(x):
    """Math.round de JavaScript (demi vers le haut), pour rester à l'euro près du moteur de l'application."""
    return int(math.floor(x + 0.5))


def _f2(v):
    return str(_arrondi(v * 100) / 100).rstrip("0").rstrip(".").replace(".", ",") if v != int(v) else str(int(v))


def _fmt(v):
    return f"{_arrondi(v):,}".replace(",", " ")


def verifier(h):
    """Rend le mode, ou None si l'expert n'a pas demandé de DCF. Lève HypotheseManquante sinon."""
    if not h or h.get("mode") in (None, "", "non"):
        return None
    if h["mode"] not in MODES:
        raise HypotheseManquante(f"mode « {h['mode']} » inconnu (recoupement ou principal)")
    manque = [lib for k, lib in OBLIGATOIRES.items() if h.get(k) is None or h.get(k) == ""]
    if manque:
        raise HypotheseManquante("renseignez " + ", ".join(manque))
    if not float(h["taux_actualisation"]) > 0 or not float(h["taux_sortie"]) > 0:
        raise HypotheseManquante("le taux d'actualisation et le taux de sortie doivent être positifs")
    return h["mode"]


def flux(h, loyer_actuel, loyer_renouvellement=None, annees=0, charges=0.0, vacance_initiale_mois=0, reference=None,
         libelle_reference="la capitalisation"):
    """Valeur actualisée et lignes de détail pour le rapport. `h` : hypothèses de l'expert (dossier, clé "dcf").
    `loyer_actuel` : loyer annuel en place (ou de marché pour un bien libre) ; `loyer_renouvellement` : loyer
    après l'échéance ; `annees` : durée restant à courir du bail ; `charges` : charges annuelles non
    récupérables ; `reference` : valeur de la méthode principale, pour l'écart affiché."""
    mode = verifier(h)
    if not mode:
        return None
    n = max(1, _arrondi(float(h["duree"])))
    r, ex = float(h["taux_actualisation"]) / 100, float(h["taux_sortie"]) / 100
    g, fc, cx = float(h["croissance"]) / 100, float(h["frais_cession"]) / 100, float(h["provision_travaux"]) / 100
    vac_m = float(h.get("vacance_relocation_mois") or 0)
    ech, lc = max(0.0, float(annees or 0)), float(loyer_actuel)
    lr = float(loyer_renouvellement) if loyer_renouvellement is not None else lc
    chg = float(charges or 0)

    def revenu(t):  # revenu brut de l'année t (1 = première année)
        lo = (lc if t <= ech else lr) * (1 + g) ** (t - 1)
        v = lo
        if vacance_initiale_mois and t == 1:
            v -= lo * min(12, vacance_initiale_mois) / 12
        if ech > 0 and vac_m > 0 and t == math.floor(ech) + 1:
            v -= lo * min(12, vac_m) / 12
        return v

    def net(t):
        b = revenu(t)
        return b - b * cx - chg * (1 + g) ** (t - 1)

    annuel = [{"annee": t, "revenu_brut": revenu(t), "revenu_net": net(t), "actualise": net(t) / (1 + r) ** t}
              for t in range(1, n + 1)]
    pv = sum(a["actualise"] for a in annuel)
    revente = (lr * (1 + g) ** n * (1 - cx) - chg * (1 + g) ** n) / ex * (1 - fc)
    pv_rev = revente / (1 + r) ** n
    valeur = pv + pv_rev
    e = (valeur - reference) / reference if reference and reference > 0 else None
    loyer_txt = (f"en place {_fmt(lc)} €/an jusqu'à l'échéance ({_f2(ech)} an(s)), puis {_fmt(lr)} €/an" if ech > 0
                 else f"{_fmt(lr)} €/an")
    lignes = [
        f"Actualisation des flux sur {n} ans au taux de {_f2(r * 100)} % : revenus nets actualisés {_fmt(pv)} € "
        f"(loyer {loyer_txt}, croissance {_f2(g * 100)} %/an, provision pour travaux {_f2(cx * 100)} %"
        + (f", {_f2(vac_m)} mois de vacance à la relocation" if vac_m > 0 and ech > 0 else "")
        + (f", charges {_fmt(chg)} €/an" if chg > 0 else "") + ")",
        f"Revente en année {n} : revenu de l'année suivante / {_f2(ex * 100)} %, frais de cession {_f2(fc * 100)} % = "
        f"{_fmt(revente)} €, actualisée {_fmt(pv_rev)} € ({_arrondi(pv_rev / valeur * 100)} % de la valeur)",
        f"Valeur par actualisation des flux : {_fmt(valeur)} €"
        + (f" ({'+' if e >= 0 else ''}{f'{e * 100:.1f}'.replace('.', ',')} % par rapport à {libelle_reference})" if e is not None else "")
        + ("; méthode principale retenue par l'expert" if mode == "principal" else "; recoupement, sans poids"),
    ]
    alerte = None
    if n > HORIZON_MAX:
        alerte = (f"Horizon de {n} ans : au-delà de {HORIZON_MAX} ans, les hypothèses de projection deviennent fragiles "
                  f"(6 à 10 ans recommandés) ; à justifier.")
        lignes.append(alerte)
    return {"valeur": valeur, "principal": mode == "principal", "mode": mode, "duree": n, "revenus_actualises": pv,
            "revente": revente, "revente_actualisee": pv_rev, "part_revente": pv_rev / valeur if valeur else None,
            "ecart_reference": e, "annuel": annuel, "lignes": lignes, "alerte_horizon": alerte}
