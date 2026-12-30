"""Cartes du rapport : situation du bien et ventes de comparaison, sur fond Plan IGN.

Fond : Géoplateforme de l'IGN (service public), tuiles WMTS en accès libre : ni inscription,
ni clé, ni quota à gérer. Les tuiles sont assemblées en une image PNG embarquée dans le
rapport : le PDF ne dépend d'aucun service en ligne une fois produit.

Usage : python -m immo_commun.cartes --lat 48.863 --lon 2.3685 --sortie carte.png [--zoom 16]
"""
import argparse
import io
import math
import sys
import urllib.request

WMTS = ("https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0"
        "&LAYER={couche}&STYLE=normal&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&FORMAT=image/png")
COUCHE = "GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2"
ATTRIBUTION = "Fond de carte : Plan IGN — © IGN, Géoplateforme"
AGENT = {"User-Agent": "immo-skill/0.2"}
TUILE = 256
BLEU = (31, 58, 95)
ROUGE = (185, 28, 28)


def _px(lat, lon, z):
    """Coordonnées en pixels du monde (Web Mercator) au zoom z."""
    n = TUILE * 2 ** z
    x = (lon + 180) / 360 * n
    s = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


def _tuile(x, y, z, cache):
    from PIL import Image
    k = (x, y, z)
    if k not in cache:
        url = WMTS.format(couche=COUCHE, z=z, x=x, y=y)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=20) as r:
                cache[k] = Image.open(io.BytesIO(r.read())).convert("RGB")
        except Exception as e:
            print(f"[cartes] tuile {z}/{x}/{y} indisponible ({e})", file=sys.stderr)
            cache[k] = Image.new("RGB", (TUILE, TUILE), (238, 238, 238))
    return cache[k]


def zoom_pour(centre, points, largeur, hauteur, zmax=17, zmin=11):
    if not points:
        return 16
    for z in range(zmax, zmin - 1, -1):
        cx, cy = _px(*centre, z)
        ok = all(abs(_px(la, lo, z)[0] - cx) < largeur / 2 - 30 and abs(_px(la, lo, z)[1] - cy) < hauteur / 2 - 30
                 for la, lo in points)
        if ok:
            return z
    return zmin


def _police(taille):
    from PIL import ImageFont
    for f in ("DejaVuSans-Bold.ttf", "/Library/Fonts/Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(f, taille)
        except OSError:
            continue
    return ImageFont.load_default()


def _regrouper(points, z, ecart=14):
    """Ventes au même endroit (même immeuble, même parcelle) : un seul repère qui porte tous les
    numéros. Dessinées l'une sur l'autre, la dernière cachait les autres."""
    groupes = []
    for p in points:
        if p[0] is None or p[1] is None:
            continue
        x, y = _px(p[0], p[1], z)
        num = [str(p[2])] if len(p) > 2 and p[2] is not None else []
        for g in groupes:
            if math.hypot(x - g[0], y - g[1]) < ecart:
                g[2].extend(num)
                break
        else:
            groupes.append((x, y, num))
    return groupes


def carte(centre, sortie, points=(), largeur=1400, hauteur=820, zoom=None, legende=None):
    """PNG centré sur le bien (repère rouge), avec les `points` numérotés [(lat, lon, étiquette)]."""
    from PIL import Image, ImageDraw
    pts = [(p[0], p[1]) for p in points if p[0] is not None and p[1] is not None]
    z = zoom or zoom_pour(centre, pts, largeur, hauteur)
    cx, cy = _px(*centre, z)
    x0, y0 = cx - largeur / 2, cy - hauteur / 2
    img = Image.new("RGB", (largeur, hauteur), (238, 238, 238))
    cache = {}
    for tx in range(int(x0 // TUILE), int((x0 + largeur) // TUILE) + 1):
        for ty in range(int(y0 // TUILE), int((y0 + hauteur) // TUILE) + 1):
            img.paste(_tuile(tx, ty, z, cache), (int(tx * TUILE - x0), int(ty * TUILE - y0)))
    d = ImageDraw.Draw(img, "RGBA")
    f = _police(15)
    pres, loin = [], []
    for x, y, nums in _regrouper(points, z):
        (pres if math.hypot(x - cx, y - cy) < 27 else loin).append((x, y, nums))
    if pres:   # au pied du bien : le repère rouge les couvrirait, on les écrit à côté
        nums = [n for _, _, g in pres for n in g]
        demi = max(11, d.textlength(" · ".join(nums), font=f) / 2 + 6)
        loin.append((cx + 18 + demi, cy, nums))
    for px, py, nums in loin:
        px, py = px - x0, py - y0
        t = " · ".join(nums)
        w = d.textlength(t, font=f) if t else 0
        r, dx = 11, max(11, w / 2 + 6) if len(nums) > 1 else 11
        d.rounded_rectangle([px - dx, py - r, px + dx, py + r], radius=r, fill=BLEU + (235,), outline=(255, 255, 255), width=2)
        if t:
            d.text((px - w / 2, py - 9), t, fill=(255, 255, 255), font=f)
    # le bien : repère rouge par-dessus
    bx, by = largeur / 2, hauteur / 2
    d.ellipse([bx - 16, by - 16, bx + 16, by + 16], fill=ROUGE + (240,), outline=(255, 255, 255), width=3)
    d.ellipse([bx - 5, by - 5, bx + 5, by + 5], fill=(255, 255, 255))
    # échelle
    m_px = 156543.03392 * math.cos(math.radians(centre[0])) / 2 ** z
    for m in (50, 100, 200, 250, 500, 1000, 2000):
        if m / m_px >= 90:
            break
    lx = m / m_px
    d.rectangle([14, hauteur - 44, 30 + lx + 70, hauteur - 12], fill=(255, 255, 255, 215))
    d.line([22, hauteur - 22, 22 + lx, hauteur - 22], fill=(0, 0, 0), width=4)
    d.text((30 + lx, hauteur - 36), f"{m} m" if m < 1000 else f"{m // 1000} km", fill=(0, 0, 0), font=_police(14))
    # attribution (obligatoire)
    fa = _police(12)
    t = ATTRIBUTION + (f" — {legende}" if legende else "")
    w = d.textlength(t, font=fa)
    d.rectangle([largeur - w - 22, hauteur - 26, largeur, hauteur], fill=(255, 255, 255, 215))
    d.text((largeur - w - 12, hauteur - 21), t, fill=(60, 60, 60), font=fa)
    img.save(sortie, "PNG", optimize=True)
    return {"chemin": sortie, "zoom": z}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Carte de situation (Plan IGN, sans clé)")
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--zoom", type=int, default=16)
    ap.add_argument("--sortie", default="carte.png")
    a = ap.parse_args(argv)
    print(carte((a.lat, a.lon), a.sortie, zoom=a.zoom))


if __name__ == "__main__":
    main()
