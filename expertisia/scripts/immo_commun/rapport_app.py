"""Rapport au format de l'export des applications (Expertisia, Renta).

Le PDF est le même document que celui que l'application exporte : mêmes rubriques dans le même ordre,
mêmes titres et numérotation, même page de garde, mêmes tableaux et encadrés, même feuille de style.
Les gabarits Jinja2 de gabarits/<appli>/ recopient le HTML de l'appli rubrique par rubrique ; chaque
gabarit cite en commentaire la fonction d'app.html qu'il reprend.

Le script de calcul range dans rapport.json, clé "app", les données de chaque rubrique déjà mises en
forme (montants, dates, libellés) ; ce module ne calcule rien, il met en page.

Comme l'appli, qui imprime le document par le navigateur, le PDF passe d'abord par Chrome ou Chromium
(sans en-tête ni pied de navigateur), puis par WeasyPrint à défaut.
"""
from pathlib import Path
import base64
import mimetypes
import os
import sys
import tempfile

ICI = Path(__file__).resolve().parent
GABARITS = ICI / "gabarits"
POLICES = ICI / "themes" / "polices"


def data_uri(chemin):
    """Image ou police embarquée dans le document, comme les cartes de l'appli (data-URL) : le HTML
    se suffit à lui-même et s'ouvre n'importe où."""
    if not chemin or not os.path.exists(chemin):
        return None
    mime = mimetypes.guess_type(str(chemin))[0] or ("font/woff2" if str(chemin).endswith(".woff2") else "application/octet-stream")
    return f"data:{mime};base64," + base64.b64encode(Path(chemin).read_bytes()).decode("ascii")


def _env():
    try:
        import jinja2
    except ImportError:  # pragma: no cover
        sys.exit("Le module Jinja2 manque : pip install jinja2")
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(GABARITS)), autoescape=True,
                             trim_blocks=False, lstrip_blocks=False, keep_trailing_newline=True)
    env.filters["uri"] = data_uri  # chemin d'image → data-URL embarquée
    return env


def charte(marque):
    """La marque de l'utilisateur joue le rôle de la charte du cabinet dans l'appli (Paramètres ›
    Votre cabinet) : couleur des titres, police, taille, feuille de style complémentaire."""
    css = ""
    if marque.get("css") and os.path.exists(marque["css"]):
        css = Path(marque["css"]).read_text(encoding="utf-8")
    return {"couleur_titres": marque.get("couleur_principale"), "police": marque.get("police"),
            "taille_pt": marque.get("taille_pt"), "css": css}


def _txt(v):
    return str(v).strip() if v not in (None, "") else ""


def bloc_expert(marque):
    """Bloc expert de la page de garde (_coverCharte de l'appli). La marque tient lieu du profil du
    cabinet (Paramètres › Votre cabinet, state.profilCabinet) et se lit comme lui :
    cabinet = raison sociale ; nom de l'expert ; qualité ; qualifications = assurance RC professionnelle
    puis agrément ou certification, séparés par « · » ; adresse ; mentions (à défaut : SIRET, téléphone,
    e-mail). Sans nom d'expert (profil refusé ou non renseigné), la page de garde n'imprime pas de repère
    entre crochets : l'attestation porte « à compléter », comme la visite."""
    sig = marque.get("signataire") or {}
    a = marque.get("assurance") or {}
    if isinstance(a, dict):
        rc = ", ".join(x for x in (_txt(a.get("compagnie")), f"contrat n° {a['numero_police']}" if a.get("numero_police") else "",
                                    _txt(a.get("garantie"))) if x)
        rc = f"Assurance RC professionnelle : {rc}" if rc else ""
    else:
        rc = _txt(a)
    agrement = " · ".join(x for x in (_txt(marque.get("qualification")), _txt(marque.get("numero_rsac"))) if x)
    qualifs = " · ".join(x for x in (rc, agrement) if x)
    mentions = _txt(marque.get("mentions_legales") or marque.get("mentions"))
    if not mentions:
        mentions = " · ".join(x for x in (f"SIRET {marque['siret']}" if marque.get("siret") else "", _txt(marque.get("telephone")),
                                          _txt(marque.get("email")), _txt(marque.get("site"))) if x)
    nom = _txt(sig.get("nom"))
    profil = bool(nom)
    return {"logo": data_uri(marque.get("logo")), "cabinet": _txt(marque.get("nom")) or None,
            "nom": nom or None, "signataire": nom or None,
            "qualite": (_txt(sig.get("titre")) if profil else "") or "Expert en évaluation immobilière",
            "qualifications": qualifs if profil else "", "adresse": _txt(marque.get("adresse")) if profil else "",
            "mentions": mentions if profil else "", "profil": profil, "marque": _txt(marque.get("nom")) or None}


def document(app, marque):
    """Le HTML complet. `app` est la clé "app" de rapport.json."""
    env = _env()
    gab = app.get("gabarit", "expertisia")
    # Polices embarquées (licence SIL OFL, voir themes/polices/OFL.txt) : le CSS de l'appli les nomme
    # « {polices}/fichier.woff2 » ; on remplace chaque adresse par le fichier lui-même.
    css = env.get_template(f"{gab}/style.css.j2").render(polices="__POLICES__", charte=charte(marque))
    for f in POLICES.glob("*.woff2"):
        css = css.replace(f"__POLICES__/{f.name}", data_uri(f))
    tpl = env.get_template(f"{gab}/document.html.j2")
    html = tpl.render(css=css, expert=bloc_expert(marque), **app)
    return html


def ecrire_pdf(html, sortie, html_sortie=None):
    """Écrit le PDF ; renvoie le nom du moteur, ou None. Chrome d'abord, comme l'appli."""
    from immo_commun import rapport_html as RH
    with tempfile.TemporaryDirectory() as tmp:
        h = Path(html_sortie) if html_sortie else Path(tmp) / "rapport.html"
        h.write_text(html, encoding="utf-8")
        choix = os.environ.get("IMMO_PDF_MOTEUR")
        ordre = [choix] if choix in RH.MOTEURS else ["chromium", "weasyprint"]
        for nom in ordre:
            try:
                if RH.MOTEURS[nom](h, sortie):
                    return nom
            except Exception as e:  # un moteur qui échoue laisse la place au suivant
                print(f"Moteur {nom} indisponible : {e}", file=sys.stderr)
    return None


def pdf(app, marque, sortie, html_sortie=None):
    return ecrire_pdf(document(app, marque), sortie, html_sortie)
