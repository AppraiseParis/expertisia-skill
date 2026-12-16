"""Formats et libellés communs aux rapports au format de l'appli (Expertisia, avis de valeur).

Recopiés d'app.html : séparateur de milliers, dates longues, nombre en lettres, score de fiabilité,
méthode retenue, valeurs selon la situation, ordre et numérotation des rubriques (MANIF.charte_fr).
"""
import datetime as dt
import html
import os
import re
import statistics


# Ordre des rubriques : MANIF.charte_fr (app.html).
MANIF = ["cover", "sommaire", "mission", "scope", "bases_valeur", "pieces", "identification", "environnement",
         "description", "situation_locative", "marche_local", "methodes", "appreciation", "conclusion",
         "hypotheses_reserves", "attestation_independance", "annexes", "footer"]
NUMEROTEES = {"mission", "bases_valeur", "pieces", "identification", "environnement", "description",
              "situation_locative", "marche_local", "methodes", "appreciation", "conclusion"}
FORME_AVIS = {"environnement", "description", "situation_locative", "marche_local", "methodes", "appreciation",
              "annexes", "pieces", "sommaire", "scope"}
SOMMAIRE = {"mission": "MISSION", "scope": "Cadre de la mission", "bases_valeur": "Référentiel, définition de valeur et conformité",
            "pieces": "PIÈCES ET DOCUMENTS", "identification": "IDENTIFICATION DU BIEN", "environnement": "ENVIRONNEMENT",
            "description": "DESCRIPTION DU BIEN & OBSERVATIONS VISUELLES", "situation_locative": "SITUATION LOCATIVE",
            "marche_local": "MARCHÉ LOCAL", "methodes": "ESTIMATION", "appreciation": "Appréciation générale",
            "conclusion": "CONCLUSION"}
ROMAINS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV"]

# Libellés de l'appli (dictionnaire T de genererRapportHTML).
FIN = {"vente": "Vente", "achat": "Contrôle prix d'achat", "succession": "Succession / Donation", "donation": "Succession / Donation",
       "divorce": "Divorce / Partage", "partage": "Divorce / Partage", "banque": "Garantie bancaire", "ifi": "Fiscalité (IFI)"}
VIS = {"complete": "interieure", "interieure": "interieure", "partielle": "partielle", "exterieure": "exterieure",
       "sans": "dossier", "dossier": "dossier"}
VIS_LIB = {"interieure": "Visite intérieure complète", "partielle": "Visite intérieure partielle",
           "exterieure": "Visite extérieure seulement", "dossier": "Sur dossier (sans visite)"}
NIV = {"avis": "Avis de valeur", "synthese": "Rapport synthétique", "expertise": "Expertise complète"}
TYPES_DOC = {"pieces": "Rapport d'expertise sur pièces", "avis_prealable": "Avis de valeur préalable",
             "pre_expertise": "Pré-expertise", "dossier": "Rapport sur dossier"}
DROIT = {"pleine_propriete": "Pleine propriété", "nue_propriete": "Nue-propriété", "usufruit": "Usufruit",
         "indivision": "Quote-part indivise", "droit_usage_habitation": "Droit d'usage et d'habitation"}
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
MOIS_COURT = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


# ── formats de l'appli ──────────────────────────────────────────────────────
def fmt(x):
    """Nombre entier à la française, séparateur de milliers espace fine insécable (toLocaleString fr)."""
    return "—" if x is None else f"{round(x):,}".replace(",", " ")


def fmtE(x):
    return "—" if x is None else f"{fmt(x)} €"


def virgule(x, dec=1):
    return f"{x:.{dec}f}".replace(".", ",")


def brut(x):
    """Nombre tel que l'appli l'écrit sans mise en forme (62.4) : point décimal, zéros inutiles ôtés."""
    return f"{x:g}" if isinstance(x, float) else str(x)


def date_longue(iso):
    d = dt.date.fromisoformat(str(iso)[:10])
    return f"{d.day} {MOIS[d.month - 1]} {d.year}"


def mois_court(iso):
    d = dt.date.fromisoformat(str(iso)[:10])
    return f"{MOIS_COURT[d.month - 1]} {d.year}"


def esc(t):
    return html.escape(str(t), quote=False)


def nombre_en_lettres(n):
    """nombreEnLettres() d'app.html, recopiée telle quelle (y compris ses accords)."""
    n = round(abs(n or 0))
    if n == 0:
        return "zéro"
    u = ["", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze", "treize",
         "quatorze", "quinze", "seize", "dix-sept", "dix-huit", "dix-neuf"]
    dz = ["", "", "vingt", "trente", "quarante", "cinquante", "soixante", "soixante", "quatre-vingt", "quatre-vingt"]

    def cent(x):
        s = ""
        c, r = x // 100, x % 100
        if c:
            s += (u[c] + " cent" if c > 1 else "cent") + ("s" if r == 0 and c > 1 else "")
        if r:
            if s:
                s += " "
            if r < 20:
                s += u[r]
            else:
                d, un = r // 10, r % 10
                if d in (7, 9):
                    s += dz[d] + (" et " if un == 1 and d == 7 else "-") + u[10 + un]
                else:
                    s += dz[d]
                    if un:
                        s += " et un" if un == 1 and d != 8 else "-" + u[un]
                    elif d == 8:
                        s += "s"
        return s

    s = ""
    md, n = divmod(n, 10 ** 9)
    mi, n = divmod(n, 10 ** 6)
    ml, n = divmod(n, 1000)
    if md:
        s += (cent(md) + " milliards" if md > 1 else "un milliard") + " "
    if mi:
        s += (cent(mi) + " millions" if mi > 1 else "un million") + " "
    if ml:
        s += (cent(ml) + " mille" if ml > 1 else "mille") + " "
    if n:
        s += cent(n)
    return s.strip()


def fiabilite_niveau(score):
    niv = "élevée" if score >= 80 else "correcte" if score >= 60 else "indicatif"
    fond = "#dcfce7" if score >= 80 else "#fef9c3" if score >= 60 else "#fee2e2"
    return niv, fond


def ville_cp(adresse):
    m = re.search(r"\b(\d{5})\s+([^,\d][^,]*)$", adresse.strip())
    return (m.group(2).strip(), m.group(1)) if m else (adresse, "")


def numeroter(cles, forme):
    effectives = [k for k in MANIF if k in cles and not (forme == "avis" and k in FORME_AVIS)]
    num = [k for k in effectives if k in NUMEROTEES]
    return effectives, {k: f"{ROMAINS[i]}) " for i, k in enumerate(num)}


def methode_retenue(methodes, nb_comp, loue, atypique):
    """_methodePrivilegiee() d'app.html, cas du logement."""
    ms = [m for m in methodes if m.get("poids") and m["valeur"] > 0]
    nomm = {"comparaison": "la comparaison directe", "capitalisation": "la capitalisation du revenu",
            "cout": "le coût de remplacement", "dcf": "l'actualisation des flux"}
    if any(m["id"] == "dcf" and m is max(ms, key=lambda x: x["poids"]) for m in ms):
        return ("<p><strong>Méthode retenue.</strong> L'expert a retenu l'actualisation des flux comme méthode principale : "
                "revenus nets projetés sur la durée de détention, revente à son terme, le tout actualisé. La capitalisation "
                "directe figure en recoupement au détail des calculs.</p>")
    if len(ms) < 2:
        if len(ms) == 1:
            seule = {"comparaison": "comparaison directe", "capitalisation": "capitalisation du revenu"}.get(ms[0]["id"], "le coût de remplacement")
            return (f"<p><strong>Méthode retenue.</strong> Seule la méthode par {seule} a pu être mise en œuvre : les autres "
                    "n'ont pas trouvé de base suffisante dans le dossier. La valeur en découle directement.</p>")
        return ""
    tri = sorted(ms, key=lambda m: -m["poids"])
    dom, sec = tri[0], tri[1]
    pc = lambda m: round(m["poids"] * 100)
    motifs = []
    if dom["id"] == "capitalisation":
        if loue:
            motifs.append("le bien est loué et sera cédé occupé : c'est le revenu qu'il produit qui fixe l'intérêt d'un acquéreur")
        if nb_comp and nb_comp < 5:
            motifs.append(f"le panel de comparaison est étroit ({nb_comp} mutation{'s' if nb_comp > 1 else ''})")
    elif dom["id"] == "comparaison":
        if nb_comp >= 5:
            motifs.append(f"le marché local est actif et {nb_comp} mutations pertinentes ont été relevées à proximité")
        elif nb_comp > 0:
            motifs.append(f"{nb_comp} mutation{'s' if nb_comp > 1 else ''} pertinente{'s' if nb_comp > 1 else ''} "
                          f"{'ont' if nb_comp > 1 else 'a'} été relevée{'s' if nb_comp > 1 else ''} à proximité")
        if not loue:
            motifs.append("le bien est libre d'occupation : il s'adresse au marché des acquéreurs occupants, qui se lit dans les prix pratiqués")
    else:
        motifs.append("le bien est atypique et sans terme de comparaison réellement transposable")
    if atypique:
        motifs.append("le caractère atypique du bien élargit la fourchette et impose la prudence")
    n1, n2 = nomm.get(dom["id"], dom["nom"]), nomm.get(sec["id"], sec["nom"])
    if dom["poids"] - sec["poids"] >= 0.30:
        arb = f"<strong>{n1[0].upper() + n1[1:]} est privilégiée</strong> ({pc(dom)} % contre {pc(sec)} % à {n2})"
    else:
        arb = f"<strong>Les deux méthodes sont retenues à parts voisines</strong> ({n1} {pc(dom)} %, {n2} {pc(sec)} %)"
    return f"<p style=\"margin:0 0 8pt;\">{arb}{(' : ' + ' ; '.join(motifs) + '.') if motifs else '.'}</p>"


def situations(valeur):
    """_apMultiSituationsHtml() d'app.html : valeurs dérivées de la valeur vénale, à titre indicatif."""
    return [
        ["Valeur libre / vénale (référence)", fmtE(valeur), "Valeur de marché, pleine propriété, libre d'occupation."],
        ["Assiette IFI (si résidence principale)", fmtE(round(valeur * 0.7)),
         "Résidence principale : abattement de 30 % (art. 973 I CGI). Hors RP : valeur vénale (100 %)."],
        ["Valeur en succession (si RP occupée au décès)", fmtE(round(valeur * 0.8)),
         "RP occupée au jour du décès par le conjoint, le partenaire ou un enfant mineur ou protégé : abattement de 20 % "
         "(art. 764 bis CGI) — pas si le défunt y vivait seul. Sinon : valeur vénale à la date du décès."],
        ["Valeur en nue-propriété (forfait)", fmtE(round(valeur * 0.4)),
         "Forfait indicatif (≈ usufruitier 41-50 ans, NP 40 % / usufruit 60 %). Renseignez l'âge de l'usufruitier pour le "
         "barème exact (art. 669 CGI)."],
        ["Valeur de l'usufruit (forfait)", fmtE(round(valeur * 0.6)),
         "Forfait indicatif (≈ usufruitier 41-50 ans, usufruit 60 % / NP 40 %). Renseignez l'âge de l'usufruitier pour le "
         "barème exact (art. 669 CGI)."],
        ["Valeur en vente forcée / liquidation", f"{fmtE(round(valeur * 0.8))} — {fmtE(round(valeur * 0.9))}",
         "Décote d'illiquidité (−20 % à −10 %) — commercialisation contrainte. Déjà calculée."],
        ["Valeur occupée / louée (indicatif)", fmtE(round(valeur * 0.9)),
         "Décote d'occupation indicative (−10 % par défaut) — à préciser selon le bail et le statut d'occupation."],
    ]


