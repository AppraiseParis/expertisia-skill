"""Extraits justificatifs : la zone de la pièce d'où vient chaque donnée, en vignette surlignée.

Chaque valeur lue dans une pièce porte {doc, page, citation}. Ce module retrouve la citation
sur la page et en tire une image :
  - PDF avec couche texte : la citation est cherchée dans le texte de la page ; les mots
    trouvés sont surlignés et la vignette garde quelques lignes de contexte. C'est
    l'« emplacement vérifié sur la couche texte » ;
  - scan ou photo : le lecteur indique la zone (`zone`: [x0, y0, x1, y1] en fractions de la
    page, origine en haut à gauche). La vignette l'encadre : « zone désignée par la lecture
    visuelle » ;
  - sinon, le haut de la page annoncée est reproduit et l'extrait reste « non vérifié ».

Rien n'est effacé : une citation introuvable produit quand même son extrait, avec son statut.

Usage : python -m immo_commun.extraits dossier.json --pieces pieces/ --sortie sortie/extraits/
"""
import argparse
import json
import os
import re
import sys
import unicodedata

ECHELLE = 2.2          # rendu des pages (≈ 160 dpi)
LARGEUR_MAX = 1500     # px d'une vignette
CONTEXTE = 70          # points PDF de contexte au-dessus et au-dessous de la zone
JAUNE = (255, 229, 138)
ROUGE = (185, 28, 28)
IMAGES = (".png", ".jpg", ".jpeg", ".webp")

ETATS = {
    "exact": "emplacement vérifié sur la couche texte",
    "approche": "emplacement approché (correspondance partielle de la citation)",
    "visuel": "zone désignée par la lecture visuelle (document sans couche texte)",
    "page": "page annoncée, emplacement non vérifié",
    "absent": "pièce introuvable dans le dossier",
}


def _variantes(cit):
    c = re.sub(r"\s+", " ", str(cit or "")).strip().strip("«»\"' ")
    vs = [c, c.replace("’", "'"), c.replace("'", "’")]
    return [v for i, v in enumerate(vs) if v and v not in vs[:i]]


def _morceaux(cit, n=4):
    mots = re.sub(r"\s+", " ", str(cit or "")).strip().split(" ")
    if len(mots) <= n:
        return []
    return [" ".join(mots[i:i + n]) for i in range(0, len(mots) - n + 1, 2)]


def _rects(textpage, texte):
    s = textpage.search(texte, match_case=False, match_whole_word=False)
    occ = s.get_next()
    if not occ:
        return []
    i, n = occ
    return [textpage.get_rect(k) for k in range(textpage.count_rects(i, n))]


def localiser_pdf(pdf, page, citation):
    """(index de page, rectangles en points PDF, 'exact' | 'approche') ou (page annoncée, [], None)."""
    ordre = list(range(len(pdf)))
    if page and 1 <= page <= len(pdf):
        ordre.remove(page - 1)
        ordre.insert(0, page - 1)
    for i in ordre:
        tp = pdf[i].get_textpage()
        for v in _variantes(citation):
            r = _rects(tp, v)
            if r:
                return i, r, "exact"
    for i in ordre:
        tp = pdf[i].get_textpage()
        trouves = []
        morceaux = _morceaux(citation)
        for m in morceaux:
            trouves += _rects(tp, m)
        if morceaux and trouves and len(trouves) >= max(1, len(morceaux) // 3):
            return i, trouves, "approche"
    return (page - 1 if page and 1 <= page <= len(pdf) else 0), [], None


def _surligner(img, boites, couleur=JAUNE):
    from PIL import Image, ImageDraw
    calque = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(calque)
    for b in boites:
        d.rectangle(b, fill=couleur + (110,))
    return Image.alpha_composite(img.convert("RGBA"), calque).convert("RGB")


def _encadrer(img, boite, epaisseur=4):
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = boite
    for k in range(epaisseur):
        d.rectangle([x0 - 4 - k, y0 - 4 - k, x1 + 4 + k, y1 + 4 + k], outline=ROUGE)
    return img


def _rogner(img, boite, marge_v, marge_h=None):
    x0, y0, x1, y1 = boite
    W, H = img.size
    marge_h = marge_v if marge_h is None else marge_h
    c = (max(0, int(x0 - marge_h)), max(0, int(y0 - marge_v)), min(W, int(x1 + marge_h)), min(H, int(y1 + marge_v)))
    out = img.crop(c)
    if out.width > LARGEUR_MAX:
        r = LARGEUR_MAX / out.width
        out = out.resize((LARGEUR_MAX, int(out.height * r)))
    return out


def vignette_pdf(chemin, page, citation, zone, sortie):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(chemin)
    try:
        if zone:
            i = page - 1 if page and 1 <= page <= len(pdf) else 0
            rects, etat = [], "visuel"
        else:
            i, rects, etat = localiser_pdf(pdf, page, citation)
            etat = etat or "page"
        p = pdf[i]
        w, h = p.get_size()
        img = p.render(scale=ECHELLE).to_pil().convert("RGB")
    finally:
        pdf.close()
    if rects:
        boites = [((l * ECHELLE), (h - t) * ECHELLE, (r * ECHELLE), (h - b) * ECHELLE) for (l, b, r, t) in rects]
        img = _surligner(img, boites)
        u = (min(b[0] for b in boites), min(b[1] for b in boites), max(b[2] for b in boites), max(b[3] for b in boites))
        # toute la largeur utile de la page : la ligne se lit dans son contexte
        u = (min(u[0], 40 * ECHELLE), u[1], max(u[2], (w - 40) * ECHELLE), u[3])
        img = _rogner(img, u, CONTEXTE * ECHELLE, 0)
    elif zone:
        W, H = img.size
        b = (zone[0] * W, zone[1] * H, zone[2] * W, zone[3] * H)
        img = _rogner(_encadrer(_surligner(img, [b]), b), b, 0.06 * H, 0.04 * W)
    else:
        img = img.crop((0, 0, img.width, int(img.height * 0.4)))
        if img.width > LARGEUR_MAX:
            img = img.resize((LARGEUR_MAX, int(img.height * LARGEUR_MAX / img.width)))
    img.save(sortie, "PNG", optimize=True)
    return i + 1, etat


def vignette_image(chemin, zone, sortie):
    from PIL import Image
    img = Image.open(chemin).convert("RGB")
    if zone:
        W, H = img.size
        b = (zone[0] * W, zone[1] * H, zone[2] * W, zone[3] * H)
        img = _rogner(_encadrer(_surligner(img, [b]), b), b, 0.08 * H, 0.06 * W)
        etat = "visuel"
    else:
        etat = "page"
    if img.width > LARGEUR_MAX:
        img = img.resize((LARGEUR_MAX, int(img.height * LARGEUR_MAX / img.width)))
    img.save(sortie, "PNG", optimize=True)
    return 1, etat


def _nom_fichier(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()[:40] or "piece"


def trouver_piece(doc, dossier_pieces):
    if not doc:
        return None
    for c in (doc, os.path.join(dossier_pieces or "", doc), os.path.join(dossier_pieces or "", os.path.basename(doc))):
        if c and os.path.isfile(c):
            return c
    return None


def produire(sources, dossier_pieces, sortie):
    """Une vignette par (pièce, page, citation). Renvoie la liste des extraits, dans l'ordre des sources."""
    os.makedirs(sortie, exist_ok=True)
    groupes = {}
    for champ, s in (sources or {}).items():
        cle = (s.get("doc"), s.get("page"), re.sub(r"\s+", " ", str(s.get("citation") or "")).strip(),
               tuple(s.get("zone") or ()))
        groupes.setdefault(cle, []).append(champ)
    extraits = []
    for n, ((doc, page, citation, zone), champs) in enumerate(groupes.items(), 1):
        e = {"n": n, "doc": doc, "page": page, "citation": citation, "champs": champs, "img": None}
        chemin = trouver_piece(doc, dossier_pieces)
        if not chemin:
            e["etat"] = "absent"
        else:
            png = os.path.join(sortie, f"extrait-{n:02d}-{_nom_fichier(os.path.basename(doc))}.png")
            try:
                if chemin.lower().endswith(".pdf"):
                    page_reelle, etat = vignette_pdf(chemin, page, citation, list(zone) or None, png)
                elif chemin.lower().endswith(IMAGES):
                    page_reelle, etat = vignette_image(chemin, list(zone) or None, png)
                else:
                    page_reelle, etat = page, "page"
                    png = None
                e.update(img=png, page=page_reelle, etat=etat)
                if page and page_reelle != page:
                    e["page_annoncee"] = page
            except Exception as ex:  # une pièce illisible ne bloque pas le rapport
                print(f"[extraits] {doc} : {ex}", file=sys.stderr)
                e["etat"] = "page"
        e["statut"] = ETATS[e["etat"]]
        extraits.append(e)
    return extraits


def main(argv=None):
    ap = argparse.ArgumentParser(description="Vignettes des extraits justificatifs")
    ap.add_argument("dossier")
    ap.add_argument("--pieces", default=None)
    ap.add_argument("--sortie", default="sortie/extraits")
    a = ap.parse_args(argv)
    with open(a.dossier, encoding="utf-8") as f:
        dos = json.load(f)
    pieces = a.pieces or os.path.join(os.path.dirname(os.path.abspath(a.dossier)), dos.get("pieces", "pieces"))
    ex = produire(dos.get("sources"), pieces, a.sortie)
    for e in ex:
        print(f"{e['n']:>2}. {e['doc']} p. {e['page']} — {e['statut']} ({', '.join(e['champs'])})")


if __name__ == "__main__":
    main()
