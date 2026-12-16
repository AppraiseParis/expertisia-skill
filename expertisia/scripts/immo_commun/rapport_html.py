"""Rapport en HTML au thème du site, puis PDF par un moteur HTML.

Le rapport reprend l'habillage des rapports que les applications exportent : Expertisia pour le
skill expertisia, Renta pour renta et pour l'avis de valeur (avm). Le thème est choisi d'après le
skill qui l'appelle : aucune option à passer. La marque de l'utilisateur (couleurs, police, logo,
mentions, feuille de style supplémentaire) s'applique par-dessus.

Moteurs, dans cet ordre : WeasyPrint, puis Chrome ou Chromium sans interface. Si aucun n'est
disponible, rapport.py revient à la mise en page reportlab, plus sobre.
"""
import datetime as dt
import html as _html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ICI = Path(__file__).resolve().parent
THEMES_DIR = ICI / "themes"

# Feuilles de style de chaque thème, et sa disposition (page de garde, sommaire, rubriques).
THEMES = {
    "expertisia": {"css": ["expertisia.css"], "disposition": "expertisia", "polices": True},
    "renta": {"css": ["renta.css"], "disposition": "renta", "polices": False},
    "avm": {"css": ["renta.css", "avm.css"], "disposition": "renta", "polices": False},
}
POLICES = [("Fraunces", "fraunces-latin.woff2", "600 700"), ("Fraunces", "fraunces-latin-ext.woff2", "600 700"),
           ("Instrument Sans", "instrument-sans-latin.woff2", "400 700"),
           ("Instrument Sans", "instrument-sans-latin-ext.woff2", "400 700")]


def theme_par_defaut():
    """Le skill qui embarque ce socle : …/<skill>/scripts/immo_commun/rapport_html.py."""
    nom = ICI.parent.parent.name
    return nom if nom in THEMES else "expertisia"


# ── texte ───────────────────────────────────────────────────────────────────
_BALISES = re.compile(r"&lt;(/?)(b|i|u|em|strong|sup|sub)&gt;|&lt;br\s*/?&gt;")


def texte(t):
    """Échappe le texte, puis rend les quelques balises de mise en forme que les scripts utilisent."""
    s = _html.escape(str(t), quote=False)
    s = _BALISES.sub(lambda m: "<br>" if m.group(2) is None else f"<{m.group(1)}{m.group(2)}>", s)
    return s.replace("\n", "<br>")


def attr(t):
    return _html.escape(str(t), quote=True)


def uri(chemin):
    return Path(chemin).resolve().as_uri()


def _css_chaine(t):
    return '"' + str(t).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


_NUM = re.compile(r"^[−+\-]?\s?[\d  .,]+\s?(€|%|€/m²|m²|ans?|€/mois|€/an)?(\s?/\s?[\d  .,]+)?$")


def _nombre(cellule):
    t = str(cellule).strip()
    return bool(t) and t != "—" and bool(_NUM.match(t))


_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})$")


def _colonnes_dates(lignes, n):
    return [any(_DATE.match(str(l[j]).strip()) for l in lignes if j < len(l)) for j in range(n)]


def _colonnes_num(lignes, n):
    """Une colonne de nombres s'aligne à droite, en-tête compris."""
    return [any(_nombre(l[j]) for l in lignes if j < len(l))
            and all(_nombre(l[j]) or str(l[j]).strip() in ("", "—") for l in lignes if j < len(l))
            for j in range(n)]


# ── blocs ───────────────────────────────────────────────────────────────────
def _tableau(b, cles=False):
    cols = b.get("colonnes") or []
    lignes = b.get("paires") if cles else b.get("lignes")
    if not lignes and not cols:
        return ""
    n = max([len(cols)] + [len(l) for l in lignes or []])
    classes = ["data"] + (["cles"] if cles else []) + (["dense"] if n > 6 else []) + (["fixe"] if b.get("largeurs") else [])
    h = [f'<table class="{" ".join(classes)}">']
    if b.get("largeurs"):
        larg = list(b["largeurs"])
        # Une date tient sur une ligne : sa colonne est élargie aux dépens de la plus large.
        for j, d in enumerate(_colonnes_dates(lignes or [], len(larg))):
            if d and larg[j] < 0.13:
                k = max(range(len(larg)), key=lambda i: larg[i])
                larg[k] -= 0.13 - larg[j]
                larg[j] = 0.13
        h.append("<colgroup>" + "".join(f'<col style="width:{x * 100:.1f}%">' for x in larg) + "</colgroup>")
    num = [] if cles else _colonnes_num(lignes or [], n)
    dates = [] if cles else _colonnes_dates(lignes or [], n)
    cl = lambda j: (' class="num"' if j < len(num) and num[j]  # noqa: E731
                    else ' class="date"' if j < len(dates) and dates[j] else "")
    if cols:
        h.append("<thead><tr>" + "".join(f"<th{cl(j)}>{texte(c)}</th>" for j, c in enumerate(cols)) + "</tr></thead>")
    h.append("<tbody>")
    for l in lignes or []:
        if cles:
            k, v = (list(l) + ["", ""])[:2]
            h.append(f"<tr><th>{texte(k)}</th><td>{texte(v)}</td></tr>")
        else:
            h.append("<tr>" + "".join(f"<td{cl(j)}>{texte(x)}</td>" for j, x in enumerate(l)) + "</tr>")
    h.append("</tbody></table>")
    return "".join(h)


def _bloc(b):
    ty = b.get("type", "texte")
    if ty == "texte":
        return f"<p>{texte(b.get('texte', ''))}</p>"
    if ty == "liste":
        return "<ul>" + "".join(f"<li>{texte(x)}</li>" for x in b.get("elements", [])) + "</ul>"
    if ty == "cles":
        return _tableau(b, cles=True)
    if ty == "tableau":
        return _tableau(b) + (f'<p class="note">{texte(b["note"])}</p>' if b.get("note") else "")
    if ty == "image" and os.path.exists(b.get("chemin") or ""):
        hmax = b.get("hauteur_max_mm") or 240
        return (f'<figure><img src="{uri(b["chemin"])}" alt="" style="max-height:{hmax}mm">'
                + (f'<p class="legende">{texte(b["legende"])}</p>' if b.get("legende") else "") + "</figure>")
    if ty == "extrait":
        h = [f'<div class="extrait"><p><strong>{texte(b.get("titre", ""))}</strong></p>']
        if b.get("sous_titre"):
            h.append(f'<p class="note">{texte(b["sous_titre"])}</p>')
        if b.get("citation"):
            h.append(f'<p class="citation">« {texte(b["citation"])} »</p>')
        if b.get("chemin") and os.path.exists(b["chemin"]):
            hmax = b.get("hauteur_max_mm") or 75
            h.append(f'<img src="{uri(b["chemin"])}" alt="" style="max-height:{hmax}mm">')
        else:
            h.append('<p class="note">Vignette non disponible : la pièce n\'a pas pu être lue.</p>')
        return "".join(h) + "</div>"
    if ty == "saut":
        return '<div class="saut"></div>'
    return ""


# ── marque ──────────────────────────────────────────────────────────────────
def coordonnees(marque):
    """Coordonnées et mentions, une par ligne : adresse, contacts, numéros, assurance."""
    m = marque
    lignes = [m.get("adresse"), m.get("telephone"), m.get("email"), m.get("site")]
    num = [x for x in (m.get("siret") and f"SIRET {m['siret']}",
                       m.get("carte_professionnelle") and f"Carte professionnelle {m['carte_professionnelle']}",
                       m.get("numero_rsac") and f"RSAC {m['numero_rsac']}",
                       m.get("qualification")) if x]
    lignes += num
    a = m.get("assurance") or {}
    if a.get("compagnie") or a.get("numero_police"):
        rcp = "Assurance RCP" + (f" : {a['compagnie']}" if a.get("compagnie") else "")
        rcp += f", police n° {a['numero_police']}" if a.get("numero_police") else ""
        rcp += f" ({a['garantie']})" if a.get("garantie") else ""
        lignes.append(rcp)
    lignes.append(m.get("mentions_legales"))
    return [str(x) for x in lignes if x]


def _logo_assurance(marque):
    lg = (marque.get("assurance") or {}).get("logo")
    return f'<img class="logo-assurance" src="{uri(lg)}" alt="" style="max-height:12mm;margin-top:6pt">' \
        if lg and os.path.exists(lg) else ""


def _surcharges(marque, theme):
    """Variables du thème remplacées par la marque."""
    v = []
    if re.match(r"^#[0-9a-fA-F]{6}$", str(marque.get("couleur_principale") or "")):
        v.append(f"--accent: {marque['couleur_principale']};")
    if re.match(r"^#[0-9a-fA-F]{6}$", str(marque.get("couleur_secondaire") or "")):
        v += [f"--fond: {marque['couleur_secondaire']};"] + (
            [f"--fond-entete: {marque['couleur_secondaire']};", f"--accent-2: {marque['couleur_secondaire']};"]
            if THEMES[theme]["disposition"] == "renta" else [])
    if marque.get("police"):
        pol = _css_chaine(str(marque["police"]).replace('"', ""))
        base = '"Instrument Sans", "Helvetica Neue", Arial, sans-serif' if theme == "expertisia" \
            else '"Helvetica Neue", Helvetica, Arial, sans-serif'
        v += [f"--corps: {pol}, {base};", f"--titres: {pol}, {base};"]
    return (":root { " + " ".join(v) + " }") if v else ""


MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


def date_longue(d):
    """« 04/12/2026 » devient « 4 décembre 2026 », comme sur la page de garde de l'application."""
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", str(d).strip())
    return f"{int(m.group(1))} {MOIS[int(m.group(2)) - 1]} {m.group(3)}" if m and 1 <= int(m.group(2)) <= 12 else str(d)


# ── document ────────────────────────────────────────────────────────────────
def document(rapport, modele, marque, theme=None):
    """Le rapport en HTML autonome (styles intégrés, images en chemins absolus)."""
    from immo_commun.rapport import _liste, _remplir, euros, nombre, numeroter, ordonner

    theme = theme or modele.get("theme") or theme_par_defaut()
    if theme not in THEMES:
        raise SystemExit(f"Thème inconnu : {theme} (thèmes : {', '.join(THEMES)})")
    T = THEMES[theme]
    ctx = {"marque": marque, "rapport": rapport}
    date = rapport.get("date") or dt.date.today().strftime("%d/%m/%Y")
    cv = modele.get("couverture", {})
    titre = cv.get("titre") or rapport.get("titre", "Rapport")

    # Styles : polices, thème, marque, pied de page, feuille de l'utilisateur.
    css = []
    if T["polices"]:
        for fam, fich, w in POLICES:
            p = THEMES_DIR / "polices" / fich
            if p.exists():
                css.append(f"@font-face {{ font-family: '{fam}'; font-style: normal; font-weight: {w}; "
                           f"src: url('{p.as_uri()}') format('woff2'); }}")
    for f in T["css"]:
        css.append((THEMES_DIR / f).read_text(encoding="utf-8"))
    css.append(_surcharges(marque, theme))
    pied = _remplir(modele.get("pied_de_page") or "{marque.nom}", ctx)
    pied = re.sub(r"\{marque\.[a-z_.]+\}", "", pied).strip(" —-·|")
    num = str(modele.get("numerotation") or "{page} / {total}")
    morceaux = re.split(r"(\{page\}|\{total\})", num)
    contenu = " ".join({"{page}": "counter(page)", "{total}": "counter(pages)"}.get(x) or _css_chaine(x)
                       for x in morceaux if x)
    police_pied = '"Instrument Sans", Arial, sans-serif' if theme == "expertisia" else '"Helvetica Neue", Arial, sans-serif'
    css.append(f"@page {{ @bottom-left {{ content: {_css_chaine(pied)}; font-family: {police_pied}; font-size: 7.5pt; "
               f"color: #64748b; }} @bottom-right {{ content: {contenu}; font-family: {police_pied}; "
               f"font-size: 7.5pt; color: #64748b; }} }}\n"
               "@page couverture { @bottom-left { content: none; } @bottom-right { content: none; } }")
    if marque.get("css") and os.path.exists(marque["css"]):
        css.append(Path(marque["css"]).read_text(encoding="utf-8"))

    # Valeur
    v = rapport.get("valeur")
    valeur = ""
    if v:
        valeur = (f'<div class="valeur-box"><div class="libelle">{texte(v.get("libelle", "Valeur"))}</div>'
                  f'<div class="montant">{euros(v.get("retenue"))}</div>')
        if v.get("bas") and v.get("haut"):
            valeur += (f'<div class="fourchette">Fourchette : {euros(v["bas"])} à {euros(v["haut"])}'
                       + (f" · {nombre(v['prix_m2'])} €/m²" if v.get("prix_m2") else "") + "</div>")
        if v.get("mention"):
            valeur += f'<div class="mention">{texte(v["mention"])}</div>'
        valeur += "</div>"
    mentions_cv = "".join(f'<p class="note">{texte(_remplir(m, ctx))}</p>' for m in _liste(cv.get("mentions")))
    infos = "".join(f"<p><strong>{k}</strong> : {texte(x)}</p>" for k, x in
                    (("Référence", rapport.get("reference")), ("Date", date)) if x)
    coord = "<br>".join(texte(x) for x in coordonnees(marque))
    logo = marque.get("logo")
    logo_html = f'<img src="{uri(logo)}" alt="">' if logo and os.path.exists(logo) else ""
    sig = marque.get("signataire") or {}

    sections = numeroter(ordonner(rapport, modele), modele)
    for i, s in enumerate(sections):
        s["ancre"] = f"s{i}"

    signe = []

    def signature():
        if signe or not sig or not modele.get("signature", True):
            return ""
        signe.append(True)
        h = (f'<div class="signature"><p>Fait le {texte(date)}' + (f", à {texte(sig['lieu'])}" if sig.get("lieu") else "")
             + f'</p><p><strong>{texte(sig.get("nom", ""))}</strong>'
             + (f"<br>{texte(sig['titre'])}" if sig.get("titre") else "") + "</p>")
        if sig.get("image") and os.path.exists(sig["image"]):
            h += f'<img src="{uri(sig["image"])}" alt="">'
        return h + "</div>"

    corps = []
    if T["disposition"] == "expertisia":
        nom = marque.get("nom", "")
        corps.append(
            '<div class="cover"><div class="expert">' + (logo_html + "<br>" if logo_html else "")
            + (f"<strong>{texte(nom)}</strong><br>" if nom else "")
            + (f"{texte(sig['nom'])}" + (f", {texte(sig['titre'])}" if sig.get("titre") else "") + "<br>" if sig.get("nom") else "")
            + coord + _logo_assurance(marque) + "</div>"
            + f"<h1>{texte(titre)}" + (f"<br>{texte(rapport['sous_titre'])}" if rapport.get("sous_titre") else "") + "</h1>"
            + f'<div class="infos">{infos}{valeur}{mentions_cv}</div>'
            + f'<div class="date">{(texte(sig["lieu"]) + ", le ") if sig.get("lieu") else ""}{texte(date)}</div></div>')
        if modele.get("sommaire"):
            corps.append('<div class="sommaire"><h2>Sommaire</h2><table>' + "".join(
                f'<tr><td><a href="#{s["ancre"]}">{texte(s["titre"])}</a></td>'
                f'<td class="page"><a class="renvoi" href="#{s["ancre"]}"></a></td></tr>' for s in sections)
                + "</table></div>")
        for s in sections:
            annexe = s["id"].startswith("annexe") or s["id"] == "sources"
            if annexe:
                corps.append(signature())
            cls = ' class="annexe"' if s["id"].startswith("annexe") and modele.get("annexes_nouvelle_page", True) else ""
            corps.append(f'<section{cls} id="{s["ancre"]}"><h2>{texte(s["titre"])}</h2>'
                         + "".join(_bloc(b) for b in s["blocs"]) + "</section>")
        corps.append(signature())
        corps.append(f'<div class="footer">Rapport établi le {texte(date)}'
                     + (f" · {texte(nom)}" if nom else "") + "</div>")
    else:  # disposition renta : marque en tête, titre du document en bas de page, une rubrique par page
        nom = str(marque.get("nom") or "")
        if "." in nom:
            a, b = nom.split(".", 1)
            h1 = f'{texte(a)}<span class="accent">.{texte(b)}</span>'
        elif " " in nom.strip():
            a, b = nom.strip().rsplit(" ", 1)
            h1 = f'{texte(a)} <span class="accent">{texte(b)}</span>'
        else:
            h1 = texte(nom)
        sous = str(rapport.get("sous_titre") or "")
        corps.append(
            '<div class="cover"><div class="brand">' + (logo_html or '<span class="logo"></span>')
            + (f"<h1>{h1}</h1>" if nom else "") + "</div>"
            + (f'<div class="coordonnees">{coord}{_logo_assurance(marque)}</div>' if coord else "")
            + '<div class="vide"></div><div>'
            + f'<div class="doc-title">{texte(titre)}</div>'
            + (f'<div class="doc-addr">{texte(sous)}</div>' if sous else "")
            + (f'<div class="doc-sub">Référence {texte(rapport["reference"])}</div>' if rapport.get("reference") else "")
            + valeur + mentions_cv + "</div>"
            + f'<div class="date">{texte(date_longue(date))}</div></div>')
        if modele.get("sommaire", theme == "renta"):
            corps.append('<section class="sec toc"><h2>Sommaire</h2><ol class="toc-l">'
                         + "".join(f'<li>{texte(s["titre"])}</li>' for s in sections) + "</ol></section>")
        for s in sections:
            if s["id"].startswith("annexe") or s["id"] == "sources":
                corps.append(signature())
            corps.append(f'<section class="sec" id="{s["ancre"]}"><h2>{texte(s["titre"])}</h2>'
                         + "".join(_bloc(b) for b in s["blocs"]) + "</section>")
        corps.append(signature())
        corps.append(f'<div class="footer">Rapport établi le {texte(date)}' + (f" — {texte(nom)}" if nom else "") + "</div>")

    renvoi = "a.renvoi::after { content: target-counter(attr(href), page); } .sommaire td.page { text-align: right; color: var(--sec); width: 3em; } .sommaire a { color: inherit; text-decoration: none; }"
    return ("<!DOCTYPE html>\n<html lang=\"fr\"><head><meta charset=\"UTF-8\">"
            f"<title>{texte(titre)}{(' — ' + texte(rapport['sous_titre'])) if rapport.get('sous_titre') else ''}</title>"
            f"<meta name=\"author\" content=\"{attr(marque.get('nom', ''))}\">"
            "<style>\n" + "\n".join(c for c in css if c) + "\n" + renvoi + "\n</style></head><body>\n"
            + "\n".join(c for c in corps if c) + "\n</body></html>\n")


# ── moteurs ─────────────────────────────────────────────────────────────────
_WEASY = ("import sys, weasyprint; "
          "weasyprint.HTML(filename=sys.argv[1]).write_pdf(sys.argv[2])")


def _weasyprint(html_path, sortie):
    import contextlib
    import io
    try:
        with contextlib.redirect_stdout(io.StringIO()):  # WeasyPrint imprime ses propres consignes en cas d'échec
            import weasyprint  # noqa: F401
    except ImportError:
        return False
    except OSError:
        # macOS : les bibliothèques de Homebrew (pango) ne sont trouvées que si le chemin est connu
        # au lancement du processus ; on relance la conversion dans un processus qui le connaît.
        env = dict(os.environ)
        libs = [d for d in ("/opt/homebrew/lib", "/usr/local/lib") if os.path.isdir(d)]
        if sys.platform != "darwin" or not libs or env.get("DYLD_FALLBACK_LIBRARY_PATH"):
            return False
        env["DYLD_FALLBACK_LIBRARY_PATH"] = ":".join(libs)
        r = subprocess.run([sys.executable, "-c", _WEASY, str(html_path), str(sortie)], env=env,
                           capture_output=True, text=True)
        return r.returncode == 0 and os.path.exists(sortie)
    weasyprint.HTML(filename=str(html_path)).write_pdf(str(sortie))
    return True


def chrome():
    for c in (os.environ.get("IMMO_CHROME"), "chromium", "chromium-browser", "google-chrome", "google-chrome-stable",
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Chromium.app/Contents/MacOS/Chromium", "/opt/pw-browsers/chromium"):
        if c and (shutil.which(c) or (os.path.isfile(c) and os.access(c, os.X_OK))):
            return shutil.which(c) or c
    return None


def _chromium(html_path, sortie):
    exe = chrome()
    if not exe:
        return False
    with tempfile.TemporaryDirectory() as profil:
        r = subprocess.run([exe, "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                            "--allow-file-access-from-files", f"--user-data-dir={profil}",
                            f"--print-to-pdf={os.path.abspath(sortie)}", Path(html_path).resolve().as_uri()],
                           capture_output=True, text=True, timeout=180)
    return r.returncode == 0 and os.path.exists(sortie)


MOTEURS = {"weasyprint": _weasyprint, "chromium": _chromium}


def pdf(rapport, modele, marque, sortie, theme=None, html_sortie=None):
    """Écrit le PDF au thème. Renvoie le nom du moteur utilisé, ou None si aucun n'est disponible."""
    doc = document(rapport, modele, marque, theme)
    with tempfile.TemporaryDirectory() as tmp:
        h = Path(html_sortie) if html_sortie else Path(tmp) / "rapport.html"
        h.write_text(doc, encoding="utf-8")
        choix = os.environ.get("IMMO_PDF_MOTEUR")
        ordre = [choix] if choix in MOTEURS else list(MOTEURS)
        for nom in ordre:
            try:
                if MOTEURS[nom](h, sortie):
                    return nom
            except Exception as e:  # un moteur qui échoue laisse la place au suivant
                print(f"Moteur {nom} indisponible : {e}", file=sys.stderr)
    return None
