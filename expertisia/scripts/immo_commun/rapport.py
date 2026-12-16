"""Mise en forme d'un rapport : PDF et Excel (openpyxl).

Le PDF reprend le thème des rapports que les applications exportent (voir rapport_html.py) et
passe par un moteur HTML (WeasyPrint, sinon Chrome ou Chromium). Sans moteur, une mise en page
reportlab plus sobre prend le relais.

Trois fichiers entrent en jeu, et c'est voulu :
  rapport.json  le CONTENU, produit par le script de calcul (chiffres, tableaux, textes)
  modele.yaml   la STRUCTURE : ordre et titres des rubriques, textes fixes, réserves, mentions.
                Un professionnel peut décrire ici la trame de son propre rapport.
  marque.yaml   l'IDENTITÉ : nom, coordonnées, logo, couleurs, signataire.

Usage : python -m immo_commun.rapport rapport.json --modele modele.yaml [--marque marque.yaml] \
            --pdf avis.pdf --xlsx avis.xlsx

Le fichier de marque est cherché dans cet ordre : --marque, la variable IMMO_MARQUE, puis le profil
enregistré ~/.config/immo-skills/marque.yaml (partagé par les trois skills).
"""
from pathlib import Path
import argparse
import datetime as dt
import json
import os
import re
import sys

PROFIL = Path.home() / ".config" / "immo-skills" / "marque.yaml"

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


# ── formats français ────────────────────────────────────────────────────────
def nombre(x, dec=0):
    if x is None or x == "":
        return "—"
    s = f"{x:,.{dec}f}".replace(",", " ").replace(".", ",")
    return s


def euros(x, dec=0):
    return "—" if x is None else f"{nombre(x, dec)} €"


def pct(x, dec=1, signe=True):
    if x is None:
        return "—"
    s = f"{x * 100:+.{dec}f}" if signe else f"{x * 100:.{dec}f}"
    return s.replace(".", ",") + " %"


def _yaml(chemin):
    if not chemin:
        return {}
    if yaml is None:
        sys.exit("Le module PyYAML manque : pip install pyyaml")
    with open(chemin, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def ordonner(rapport, modele):
    """Applique le modèle : ordre, titres, textes fixes. Les rubriques du rapport absentes du
    modèle sont ajoutées à la fin, pour ne jamais perdre un chiffre en silence."""
    secs = rapport.get("sections", {})
    out, vus = [], set()
    for m in modele.get("sections") or []:
        sid = m.get("id")
        s = dict(secs.get(sid, {})) if sid in secs else {"titre": m.get("titre", sid), "blocs": []}
        if m.get("masquer"):
            vus.add(sid)
            continue
        if m.get("titre"):
            s["titre"] = m["titre"]
        blocs = []
        for t in _liste(m.get("texte_avant")):
            blocs.append({"type": "texte", "texte": t})
        blocs.extend(s.get("blocs", []))
        for t in _liste(m.get("texte_apres")) + _liste(m.get("fixe")):
            blocs.append({"type": "texte", "texte": t})
        if blocs or not m.get("si_vide_masquer", True):
            out.append({"id": sid, "titre": s.get("titre", sid), "blocs": blocs})
        vus.add(sid)
    for sid, s in secs.items():
        if sid not in vus:
            out.append({"id": sid, "titre": s.get("titre", sid), "blocs": s.get("blocs", [])})
    return out


ROMAINS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI",
           "XVII", "XVIII", "XIX", "XX"]


def numeroter(sections, modele):
    """Numérotation en chiffres romains (modèle : `numeroter: true`). Les annexes ne sont pas numérotées."""
    if not modele.get("numeroter"):
        return sections
    n = 0
    for s in sections:
        if s["id"].startswith("annexe") or s["id"] == "sources" or s["titre"].lower().startswith("annexe"):
            continue
        s["titre"] = f"{ROMAINS[n] if n < len(ROMAINS) else n + 1}. {s['titre']}"
        n += 1
    return sections


def _liste(x):
    if not x:
        return []
    return x if isinstance(x, list) else [x]


def _remplir(texte, ctx):
    """Remplace {cle} par sa valeur (marque, rapport). Une clé de marque absente est retirée (avec le
    séparateur qui la précédait en fin de texte) ; les autres clés inconnues restent intactes."""
    def val(m):
        v = _chemin(ctx, m.group(1), None)
        if v is None:  # une mention absente de la marque disparaît au lieu de s'afficher entre accolades
            return "" if m.group(1).startswith("marque.") else m.group(0)
        return str(v)
    t = re.sub(r"\{([a-z_\.]+)\}", val, str(texte))
    return re.sub(r"(\s[—·|-])+\s*$", "", t).strip()


def _chemin(d, chemin, defaut):
    for p in chemin.split("."):
        if isinstance(d, dict) and p in d:
            d = d[p]
        else:
            return defaut
    return d


def chemin_marque(chemin=None):
    """Le fichier de marque à utiliser : --marque, puis IMMO_MARQUE, puis le profil enregistré."""
    for c in (chemin, os.environ.get("IMMO_MARQUE"), str(PROFIL)):
        if c and os.path.exists(os.path.expanduser(c)):
            return os.path.expanduser(c)
        if c and c in (chemin, os.environ.get("IMMO_MARQUE")):
            sys.exit(f"Fichier de marque introuvable : {c}")
    return None


def charger_marque(chemin=None):
    """Lit la marque et rend absolus les chemins qu'elle contient (logos, signature, feuille de style),
    relatifs au dossier du fichier de marque."""
    c = chemin_marque(chemin)
    marque = _yaml(c) if c else {}
    base = os.path.dirname(os.path.abspath(c)) if c else os.getcwd()

    def absolu(d, k):
        if isinstance(d, dict) and d.get(k) and not os.path.isabs(os.path.expanduser(str(d[k]))):
            d[k] = os.path.join(base, str(d[k]))
        elif isinstance(d, dict) and d.get(k):
            d[k] = os.path.expanduser(str(d[k]))

    for k in ("logo", "css"):
        absolu(marque, k)
    absolu(marque.get("signataire"), "image")
    absolu(marque.get("assurance"), "logo")
    return marque


# ── PDF ─────────────────────────────────────────────────────────────────────
def mise_en_page_appli(rapport, chemin_modele):
    """Le rapport sort au format de l'export de l'application (même document, mêmes rubriques) dès que
    le script de calcul l'a préparé (clé "app") et qu'aucun modèle personnel n'est demandé. Un modèle
    personnel (trame d'un professionnel) garde la mise en page générique, qui suit ce modèle."""
    return bool(rapport.get("app")) and (not chemin_modele or os.path.basename(chemin_modele).startswith("modele-defaut"))


def pdf(rapport, modele, marque, sortie, html=None, appli=False):
    """PDF au format de l'appli (appli=True), sinon au thème du site par un moteur HTML ; à défaut,
    mise en page reportlab."""
    if appli:
        from immo_commun import rapport_app
        moteur = rapport_app.pdf(rapport["app"], marque, sortie, html_sortie=html)
        if moteur:
            return sortie, moteur
        print("Aucun moteur HTML vers PDF (Chrome, Chromium ou WeasyPrint) : mise en page simplifiée (reportlab).",
              file=sys.stderr)
        return pdf_reportlab(rapport, modele, marque, sortie), "reportlab"
    from immo_commun import rapport_html
    moteur = rapport_html.pdf(rapport, modele, marque, sortie, html_sortie=html)
    if moteur:
        return sortie, moteur
    print("Aucun moteur HTML vers PDF (WeasyPrint, Chrome ou Chromium) : mise en page simplifiée (reportlab).",
          file=sys.stderr)
    return pdf_reportlab(rapport, modele, marque, sortie), "reportlab"


def pdf_reportlab(rapport, modele, marque, sortie):
    from immo_commun.rapport_html import coordonnees
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                    Spacer, Table, TableStyle)

    police, gras = "Helvetica", "Helvetica-Bold"
    for d in ("/usr/share/fonts/truetype/dejavu", "/Library/Fonts", os.path.expanduser("~/Library/Fonts")):
        n, b = os.path.join(d, "DejaVuSans.ttf"), os.path.join(d, "DejaVuSans-Bold.ttf")
        if os.path.exists(n) and os.path.exists(b):
            pdfmetrics.registerFont(TTFont("DejaVu", n))
            pdfmetrics.registerFont(TTFont("DejaVu-Bold", b))
            police, gras = "DejaVu", "DejaVu-Bold"
            break

    def propre(t):
        t = str(t)
        if police == "Helvetica":  # police de base : pas de caractères hors Latin-1
            t = (t.replace("−", "-").replace("ᵉ", "e").replace(" ", " ").replace("≥", ">=")
                  .replace("≤", "<=").replace("→", "->").replace("×", "x").replace("’", "'"))
        return t

    ctx = {"marque": marque, "rapport": rapport}
    c1 = colors.HexColor(marque.get("couleur_principale", "#1F3A5F"))
    c2 = colors.HexColor(marque.get("couleur_secondaire", "#E8EDF3"))
    st = getSampleStyleSheet()
    S = {
        "corps": ParagraphStyle("c", parent=st["Normal"], fontName=police, fontSize=9.5, leading=13.5),
        "petit": ParagraphStyle("p", parent=st["Normal"], fontName=police, fontSize=8, leading=10.5,
                                textColor=colors.HexColor("#555555")),
        "h1": ParagraphStyle("h1", parent=st["Title"], fontName=gras, fontSize=20, leading=24, textColor=c1,
                             alignment=0),
        "h2": ParagraphStyle("h2", parent=st["Heading2"], fontName=gras, fontSize=12.5, leading=16,
                             textColor=c1, spaceBefore=10, spaceAfter=4),
        "valeur": ParagraphStyle("v", parent=st["Normal"], fontName=gras, fontSize=22, leading=26, textColor=c1),
        "droite": ParagraphStyle("d", parent=st["Normal"], fontName=police, fontSize=8.5, alignment=TA_RIGHT),
    }
    P = lambda t, s="corps": Paragraph(propre(_remplir(t, ctx)).replace("\n", "<br/>"), S[s])

    pied = modele.get("pied_de_page") or "{marque.nom}"
    numerotation = modele.get("numerotation", "Page {page} / {total}")

    class Canvas(rl_canvas.Canvas):
        """Numérote « page n / total » : un rapport tronqué doit se voir."""
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for i, p in enumerate(self._pages, 1):
                self.__dict__.update(p)
                self.setFont(police, 7.5)
                self.setFillColor(colors.HexColor("#777777"))
                num = numerotation.format(page=i, total=total)
                place = A4[0] - 36 * mm - pdfmetrics.stringWidth(num, police, 7.5) - 6 * mm
                txt = propre(_remplir(pied, ctx))
                while txt and pdfmetrics.stringWidth(txt, police, 7.5) > place:
                    txt = txt[:-2].rstrip() + "…"
                self.drawString(18 * mm, 10 * mm, txt)
                self.drawRightString(A4[0] - 18 * mm, 10 * mm, num)
                self.setStrokeColor(c1)
                self.setLineWidth(0.6)
                self.line(18 * mm, 13 * mm, A4[0] - 18 * mm, 13 * mm)
                super().showPage()
            super().save()

    marges = modele.get("page", {}).get("marges_mm", 18) * mm
    doc = SimpleDocTemplate(sortie, pagesize=A4, leftMargin=marges, rightMargin=marges, topMargin=marges,
                            bottomMargin=marges + 6 * mm, title=propre(rapport.get("titre", "Rapport")),
                            author=propre(marque.get("nom", "")))
    larg = A4[0] - 2 * marges
    E = []

    # En-tête : logo + coordonnées
    entete = []
    logo = marque.get("logo")
    if logo and os.path.exists(logo):
        img = Image(logo)
        r = min(45 * mm / img.drawWidth, 18 * mm / img.drawHeight)
        img.drawWidth, img.drawHeight = img.drawWidth * r, img.drawHeight * r
        entete.append(img)
    else:
        entete.append(P(f"<b>{marque.get('nom', '')}</b>"))
    coord = "<br/>".join(coordonnees(marque))
    entete.append(Paragraph(propre(coord), S["droite"]))
    t = Table([entete], colWidths=[larg * 0.5, larg * 0.5])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    E += [t, Spacer(1, 10 * mm)]

    cv = modele.get("couverture", {})
    E.append(P(cv.get("titre") or rapport.get("titre", "Rapport"), "h1"))
    if rapport.get("sous_titre"):
        E.append(P(rapport["sous_titre"]))
    infos = [x for x in (rapport.get("reference") and f"Référence : {rapport['reference']}",
                         f"Date : {rapport.get('date') or dt.date.today().strftime('%d/%m/%Y')}") if x]
    E += [Spacer(1, 3 * mm), P(" · ".join(infos), "petit"), Spacer(1, 6 * mm)]

    v = rapport.get("valeur")
    if v:
        lignes = [[P(f"<b>{v.get('libelle', 'Valeur')}</b>")], [P(euros(v.get("retenue")), "valeur")]]
        if v.get("bas") and v.get("haut"):
            lignes.append([P(f"Fourchette : {euros(v['bas'])} à {euros(v['haut'])}"
                             + (f" · {nombre(v['prix_m2'])} €/m²" if v.get("prix_m2") else ""))])
        if v.get("mention"):
            lignes.append([P(v["mention"], "petit")])
        tv = Table(lignes, colWidths=[larg])
        tv.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), c2), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                                ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, -1), (-1, -1), 9)]))
        E += [tv, Spacer(1, 4 * mm)]
    for m in _liste(cv.get("mentions")):
        E.append(P(m, "petit"))
    if cv.get("saut_de_page"):
        E.append(PageBreak())

    def tableau(b):
        cols = b.get("colonnes", [])
        data = ([[P(f"<b>{c}</b>", "petit") for c in cols]] if cols else []) + \
               [[P(str(x), "petit") for x in l] for l in b.get("lignes", [])]
        if not data:
            return None
        n = max(len(r) for r in data)
        w = b.get("largeurs")
        cw = [larg * x for x in w] if w else [larg / n] * n
        t = Table(data, colWidths=cw, repeatRows=1 if cols else 0)
        style = [("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#BBBBBB")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                 ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
        if cols:
            style.append(("BACKGROUND", (0, 0), (-1, 0), c2))
        t.setStyle(TableStyle(style))
        return t

    signe = []

    def signature():
        sig = marque.get("signataire")
        if signe or not sig or not modele.get("signature", True):
            return
        signe.append(True)
        bloc = [Spacer(1, 8 * mm), P(f"Fait le {rapport.get('date') or dt.date.today().strftime('%d/%m/%Y')}"
                                     + (f", à {sig['lieu']}" if sig.get("lieu") else ""))]
        bloc.append(P(f"<b>{sig.get('nom', '')}</b>" + (f"<br/>{sig['titre']}" if sig.get("titre") else "")))
        if sig.get("image") and os.path.exists(sig["image"]):
            im = Image(sig["image"])
            r = min(50 * mm / im.drawWidth, 20 * mm / im.drawHeight)
            im.drawWidth, im.drawHeight = im.drawWidth * r, im.drawHeight * r
            bloc.append(im)
        E.append(KeepTogether(bloc))

    sections = numeroter(ordonner(rapport, modele), modele)
    if modele.get("sommaire"):
        E.append(P("Sommaire", "h2"))
        for s in sections:
            E.append(P(s["titre"]))
        E.append(PageBreak())
    for s in sections:
        if s["id"].startswith("annexe") or s["id"] == "sources":
            signature()  # le rapport se signe avant ses annexes
        if s["id"].startswith("annexe") and modele.get("annexes_nouvelle_page", True):
            E.append(PageBreak())
        E.append(P(s["titre"], "h2"))
        for b in s["blocs"]:
            ty = b.get("type", "texte")
            if ty == "texte":
                E.append(P(b["texte"]))
                E.append(Spacer(1, 2 * mm))
            elif ty == "liste":
                for x in b.get("elements", []):
                    E.append(P(f"• {x}"))
                E.append(Spacer(1, 2 * mm))
            elif ty == "cles":
                t = tableau({"lignes": b.get("paires", []), "largeurs": [0.42, 0.58]})
                if t:
                    E += [t, Spacer(1, 3 * mm)]
            elif ty == "tableau":
                t = tableau(b)
                if t:
                    E += [t, Spacer(1, 1.5 * mm)]
                if b.get("note"):
                    E.append(P(b["note"], "petit"))
                E.append(Spacer(1, 3 * mm))
            elif ty == "image" and os.path.exists(b.get("chemin") or ""):
                img = Image(b["chemin"])
                r = min(1, larg / img.drawWidth, (b.get("hauteur_max_mm") or 240) * mm / img.drawHeight)
                img.drawWidth, img.drawHeight = img.drawWidth * r, img.drawHeight * r
                E += [img, Spacer(1, 2 * mm)]
                if b.get("legende"):
                    E.append(P(b["legende"], "petit"))
                E.append(Spacer(1, 3 * mm))
            elif ty == "extrait":
                bloc = [P(f"<b>{b.get('titre', '')}</b>")]
                if b.get("sous_titre"):
                    bloc.append(P(b["sous_titre"], "petit"))
                if b.get("citation"):
                    bloc.append(P(f"<i>« {b['citation']} »</i>", "petit"))
                if b.get("chemin") and os.path.exists(b["chemin"]):
                    img = Image(b["chemin"])
                    r = min(1, larg / img.drawWidth, (b.get("hauteur_max_mm") or 75) * mm / img.drawHeight)
                    img.drawWidth, img.drawHeight = img.drawWidth * r, img.drawHeight * r
                    t = Table([[img]], colWidths=[img.drawWidth + 2])
                    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#BBBBBB")),
                                           ("LEFTPADDING", (0, 0), (-1, -1), 1), ("RIGHTPADDING", (0, 0), (-1, -1), 1),
                                           ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
                    bloc += [Spacer(1, 1.5 * mm), t]
                else:
                    bloc.append(P("Vignette non disponible : la pièce n'a pas pu être lue.", "petit"))
                E.append(KeepTogether(bloc + [Spacer(1, 5 * mm)]))
            elif ty == "saut":
                E.append(PageBreak())

    signature()
    doc.build(E, canvasmaker=Canvas)
    return sortie


# ── Excel ───────────────────────────────────────────────────────────────────
def xlsx(rapport, modele, marque, sortie):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    couleur = marque.get("couleur_principale", "#1F3A5F").lstrip("#")
    wb = Workbook()
    ws = wb.active
    ws.title = "Synthèse"
    ws["A1"] = rapport.get("titre", "Rapport")
    ws["A1"].font = Font(bold=True, size=14, color=couleur)
    ws["A2"] = f"{marque.get('nom', '')} · {rapport.get('date') or dt.date.today().strftime('%d/%m/%Y')}"
    r = 4
    v = rapport.get("valeur")
    if v:
        for k, lib in (("retenue", v.get("libelle", "Valeur")), ("bas", "Fourchette basse"),
                       ("haut", "Fourchette haute"), ("prix_m2", "Prix au m²")):
            if v.get(k) is not None:
                ws.cell(r, 1, lib).font = Font(bold=True)
                c = ws.cell(r, 2, v[k])
                c.number_format = '# ##0 "€"' if k != "prix_m2" else '# ##0 "€/m²"'
                r += 1
        r += 1
    used = {"Synthèse"}
    for s in numeroter(ordonner(rapport, modele), modele):
        tabs = [b for b in s["blocs"] if b.get("type") in ("tableau", "cles")]
        textes = [b for b in s["blocs"] if b.get("type") in ("texte", "liste")]
        if not tabs:
            ws.cell(r, 1, s["titre"]).font = Font(bold=True, color=couleur)
            r += 1
            for b in textes:
                for t in ([b["texte"]] if b["type"] == "texte" else b["elements"]):
                    ws.cell(r, 1, str(t)).alignment = Alignment(wrap_text=True, vertical="top")
                    r += 1
            r += 1
            continue
        nom = re.sub(r"[\[\]\*\?/\\:]", "", s["titre"])[:28] or "Feuille"
        base, i = nom, 2
        while nom in used:
            nom, i = f"{base[:25]} {i}", i + 1
        used.add(nom)
        w = wb.create_sheet(nom)
        w["A1"] = s["titre"]
        w["A1"].font = Font(bold=True, size=12, color=couleur)
        rr = 3
        for b in s["blocs"]:
            if b["type"] == "cles":
                for k, val in b["paires"]:
                    w.cell(rr, 1, str(k)).font = Font(bold=True)
                    w.cell(rr, 2, val if isinstance(val, (int, float)) else str(val))
                    rr += 1
                rr += 1
            elif b["type"] == "tableau":
                for j, col in enumerate(b.get("colonnes", []), 1):
                    c = w.cell(rr, j, col)
                    c.font = Font(bold=True, color="FFFFFF")
                    c.fill = PatternFill("solid", fgColor=couleur)
                rr += 1
                for ligne in b.get("brut") or b.get("lignes", []):
                    for j, val in enumerate(ligne, 1):
                        w.cell(rr, j, val)
                    rr += 1
                rr += 1
            elif b["type"] == "texte":
                w.cell(rr, 1, str(b["texte"])).alignment = Alignment(wrap_text=True)
                rr += 1
        for col in w.columns:
            w.column_dimensions[col[0].column_letter].width = min(48, max(10, max(len(str(c.value or "")) for c in col) + 2))
    ws.column_dimensions["A"].width = 60
    ws.column_dimensions["B"].width = 18
    wb.save(sortie)
    return sortie


def main(argv=None):
    ap = argparse.ArgumentParser(description="PDF / Excel d'un rapport")
    ap.add_argument("rapport")
    ap.add_argument("--modele")
    ap.add_argument("--marque")
    ap.add_argument("--pdf")
    ap.add_argument("--xlsx")
    ap.add_argument("--html", help="garde aussi le rapport en HTML (s'ouvre dans un navigateur)")
    ap.add_argument("--generique", action="store_true",
                    help="mise en page générique (suit le modèle) au lieu du format de l'export de l'appli")
    a = ap.parse_args(argv)
    with open(a.rapport, encoding="utf-8") as f:
        rap = json.load(f)
    modele, marque = _yaml(a.modele), charger_marque(a.marque)
    if not a.pdf and not a.xlsx and not a.html:
        ap.error("--pdf, --xlsx et/ou --html")
    appli = mise_en_page_appli(rap, a.modele) and not a.generique
    if a.pdf:
        sortie, moteur = pdf(rap, modele, marque, a.pdf, html=a.html, appli=appli)
        print(f"PDF : {sortie} (moteur : {moteur}" + (", format de l'appli" if appli else "") + ")")
    elif a.html and appli:
        from immo_commun import rapport_app
        Path(a.html).write_text(rapport_app.document(rap["app"], marque), encoding="utf-8")
    elif a.html:
        from immo_commun import rapport_html
        Path(a.html).write_text(rapport_html.document(rap, modele, marque), encoding="utf-8")
    if a.html:
        print("HTML :", a.html)
    if a.xlsx:
        print("Excel :", xlsx(rap, modele, marque, a.xlsx))


if __name__ == "__main__":
    main()
