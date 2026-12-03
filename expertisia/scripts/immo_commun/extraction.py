"""Lecture des pièces (titre, diagnostics, bail, PV d'AG, annonce…) : préparation et contrôle.

Deux façons de lire, selon l'endroit où tourne le skill :

1. Dans Claude ou ChatGPT : le modèle de l'abonnement lit lui-même les pièces, en suivant
   `consigne()` (même liste de champs, même règle de citation). Rien à configurer.
2. En ligne de commande : `python -m immo_commun.extraction pieces/*.pdf --fiche fiche.yaml`
   appelle le modèle de votre choix par une API compatible « chat completions ». Trois variables
   d'environnement, à poser vous-même : IMMO_LLM_API_KEY (la clé), IMMO_LLM_URL (l'adresse de
   l'API) et IMMO_LLM_MODELE (le modèle). Aucune valeur par défaut : sans clé, la commande
   prépare seulement le texte ; avec une clé mais sans adresse ou sans modèle, elle s'arrête
   avec un message et n'appelle rien. IMMO_LLM_OPTIONS (objet JSON, facultatif) ajoute au corps
   de la requête les paramètres propres au fournisseur choisi.

Règle commune, non négociable : le modèle COLLECTE et CITE. Il ne donne jamais de valeur,
de loyer ou de coût de travaux estimés ; les nombres de l'avis sortent du calcul.
Chaque valeur lue porte {doc, page, citation} et la citation est recherchée dans le texte :
introuvable, elle est marquée « non vérifiée », jamais effacée.
"""
import argparse
import base64
import json
import os
import re
import sys
import unicodedata
import urllib.request

VARIABLES = ("IMMO_LLM_API_KEY", "IMMO_LLM_URL", "IMMO_LLM_MODELE")


def texte_pdf(chemin):
    """Texte d'un PDF page par page, avec le marqueur [[page N]] (None si le PDF est un scan)."""
    try:
        from pypdf import PdfReader
    except ImportError:
        sys.exit("Le module pypdf manque : pip install pypdf")
    pages = []
    for i, p in enumerate(PdfReader(chemin).pages, 1):
        pages.append(f"[[page {i}]]\n{(p.extract_text() or '').strip()}")
    txt = "\n\n".join(pages)
    return txt if len(re.sub(r"\[\[page \d+\]\]|\s", "", txt)) > 200 else None


def charger_pieces(chemins):
    pieces = []
    for c in chemins:
        nom = os.path.basename(c)
        ext = c.lower().rsplit(".", 1)[-1]
        if ext == "pdf":
            t = texte_pdf(c)
            pieces.append({"doc": nom, "texte": t} if t else {"doc": nom, "scan": True, "chemin": c})
        elif ext in ("txt", "md", "html", "eml"):
            with open(c, encoding="utf-8", errors="replace") as f:
                pieces.append({"doc": nom, "texte": "[[page 1]]\n" + f.read()})
        elif ext in ("png", "jpg", "jpeg", "webp"):
            pieces.append({"doc": nom, "image": True, "chemin": c})
        else:
            print(f"[extraction] {nom} : format non lu, ignoré", file=sys.stderr)
    return pieces


def consigne(fiche):
    """Consigne de lecture générée depuis la fiche des champs (jamais écrite à la main)."""
    lignes = []
    for cle, d in fiche["champs"].items():
        t = d.get("type", "texte")
        opts = f" — valeurs possibles : {', '.join(d['options'])}" if d.get("options") else ""
        aide = f" ({d['consigne']})" if d.get("consigne") else ""
        lignes.append(f'- "{cle}" ({t}) : {d["libelle"]}{aide}{opts}')
    return (
        "Tu lis des pièces d'un dossier immobilier français. Tu relèves UNIQUEMENT ce qui y est écrit.\n"
        "Interdits : estimer une valeur vénale, un prix, un loyer de marché ou un coût de travaux ; "
        "compléter un champ par déduction ou par habitude ; donner un avis sur la valeur.\n"
        "Pour chaque champ trouvé, recopie mot pour mot un court passage qui le prouve.\n"
        "Réponds en JSON strict, sans texte autour :\n"
        '{"valeurs": {cle: valeur}, "_sources": {cle: {"doc": nom du fichier, "page": n, "citation": "…", '
        '"zone": [x0, y0, x1, y1]}}, "manquants": [cles non trouvées], '
        '"alertes": ["incohérence entre pièces, servitude, procédure…"]}\n'
        "La « zone » n'est demandée que pour une photo ou un scan sans texte : le rectangle qui contient "
        "l'information, en fractions de la page (0 à 1, origine en haut à gauche). Elle sert à la vignette "
        "de l'extrait en annexe du rapport.\n"
        "Champs à relever :\n" + "\n".join(lignes)
    )


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def verifier_citations(resultat, pieces):
    """Retrouve chaque citation dans le texte des pièces ; c'est la page retrouvée qui fait foi."""
    textes = {p["doc"]: p.get("texte") for p in pieces}
    for cle, src in (resultat.get("_sources") or {}).items():
        t = textes.get(src.get("doc"))
        cit = _norm(src.get("citation", ""))
        src["verifiee"] = False
        if not t or len(cit) < 4:
            src["statut"] = "zone indiquée par la lecture visuelle" if t is None else "non vérifiée"
            continue
        morceaux = re.split(r"\[\[page (\d+)\]\]", t)
        for i in range(1, len(morceaux) - 1, 2):
            if cit in _norm(morceaux[i + 1]):
                src.update(verifiee=True, page=int(morceaux[i]), statut="vérifiée")
                break
        else:
            src["statut"] = "non vérifiée"
    return resultat


class ConfigurationManquante(RuntimeError):
    pass


def options(variable="IMMO_LLM_OPTIONS"):
    """Paramètres propres au fournisseur choisi (objet JSON dans la variable), ajoutés tels quels
    au corps de la requête : recherche web, politique de conservation des données, etc."""
    if not variable.startswith("IMMO_LLM_"):
        raise ValueError("seules les variables IMMO_LLM_* sont lues")
    o = os.environ.get(variable)
    if not o:
        return {}
    try:
        d = json.loads(o)
    except ValueError as e:
        raise ConfigurationManquante(f"{variable} n'est pas un JSON valide ({e})")
    if not isinstance(d, dict):
        raise ConfigurationManquante(f"{variable} doit être un objet JSON")
    return d


def configuration(modele=None, url=None, cle=None):
    """(clé, adresse, modèle) lus des arguments puis de l'environnement ; rien n'est deviné."""
    cle = cle or os.environ.get("IMMO_LLM_API_KEY")
    if not cle:
        raise ConfigurationManquante("Aucune clé d'API (IMMO_LLM_API_KEY). Dans Claude ou ChatGPT, laissez le "
                                     "modèle de la conversation lire les pièces.")
    url = url or os.environ.get("IMMO_LLM_URL")
    modele = modele or os.environ.get("IMMO_LLM_MODELE")
    manque = [n for n, v in (("IMMO_LLM_URL", url), ("IMMO_LLM_MODELE", modele)) if not v]
    if manque:
        raise ConfigurationManquante("Clé posée mais configuration incomplète : renseignez " + " et ".join(manque)
                                     + " (adresse de l'API compatible « chat completions » et nom du modèle). "
                                       "Aucun appel n'a été fait.")
    return cle, url, modele


def appeler(messages, modele=None, url=None, cle=None, timeout=180):
    cle, url, modele = configuration(modele, url, cle)
    corps = {"model": modele, "messages": messages,
             "temperature": 0, "response_format": {"type": "json_object"}, **options()}
    req = urllib.request.Request(url,
                                 data=json.dumps(corps).encode(),
                                 headers={"Authorization": f"Bearer {cle}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        rep = json.load(r)
    txt = rep["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", txt, re.S)
    return json.loads(m.group(0) if m else txt)


def extraire(chemins, fiche, **kw):
    pieces = charger_pieces(chemins)
    contenu = [{"type": "text", "text": consigne(fiche)}]
    for p in pieces:
        if p.get("texte"):
            contenu.append({"type": "text", "text": f"=== Pièce : {p['doc']} ===\n{p['texte'][:120000]}"})
        else:
            if p.get("scan"):
                print(f"[extraction] {p['doc']} est un scan : convertissez-le en images (une par page)",
                      file=sys.stderr)
                continue
            with open(p["chemin"], "rb") as f:
                b64 = base64.b64encode(f.read()).decode()
            ext = p["chemin"].rsplit(".", 1)[-1].replace("jpg", "jpeg")
            contenu.append({"type": "text", "text": f"=== Pièce (image) : {p['doc']} ==="})
            contenu.append({"type": "image_url", "image_url": {"url": f"data:image/{ext};base64,{b64}"}})
    res = appeler([{"role": "user", "content": contenu}], **kw)
    return verifier_citations(res, pieces)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Lecture des pièces d'un dossier (CLI, clé d'API facultative)")
    ap.add_argument("pieces", nargs="+")
    ap.add_argument("--fiche", required=True, help="fiche YAML des champs à relever")
    ap.add_argument("--sortie", default="extraction.json")
    ap.add_argument("--consigne-seule", action="store_true", help="affiche la consigne et le texte, sans appel")
    a = ap.parse_args(argv)
    import yaml
    with open(a.fiche, encoding="utf-8") as f:
        fiche = yaml.safe_load(f)
    if not a.consigne_seule and os.environ.get("IMMO_LLM_API_KEY"):
        try:
            configuration()
        except ConfigurationManquante as e:
            sys.exit(str(e))
    if a.consigne_seule or not os.environ.get("IMMO_LLM_API_KEY"):
        print(consigne(fiche))
        for p in charger_pieces(a.pieces):
            print(f"\n=== {p['doc']} ===\n{(p.get('texte') or '(image ou scan)')[:3000]}")
        return
    res = extraire(a.pieces, fiche)
    with open(a.sortie, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    nv = sum(1 for s in res.get("_sources", {}).values() if not s.get("verifiee"))
    print(f"{len(res.get('valeurs', {}))} champs lus, {nv} citation(s) non vérifiée(s) → {a.sortie}")


if __name__ == "__main__":
    main()
