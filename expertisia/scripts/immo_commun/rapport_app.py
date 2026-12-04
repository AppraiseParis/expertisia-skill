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


def bloc_expert(marque):
    """Bloc expert de la page de garde (_coverCharte de l'appli) : la marque tient lieu de « Paramètres ›
    Votre cabinet ». Sans profil, l'appli imprime un repère à compléter ; le skill fait de même."""
    sig = marque.get("signataire") or {}
    nom = sig.get("nom") or "[Nom de l'expert — profil de marque, signataire]"
    return {"logo": data_uri(marque.get("logo")), "cabinet": marque.get("nom"), "nom": nom, "signataire": sig.get("nom"),
            "qualifications": sig.get("titre"), "adresse": marque.get("adresse"),
            "mentions": marque.get("mentions") or marque.get("email") or "", "marque": marque.get("nom")}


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
