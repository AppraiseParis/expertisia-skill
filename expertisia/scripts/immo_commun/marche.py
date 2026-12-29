"""Étude de marché sourcée : une note sur le secteur du bien, chaque chiffre avec sa source.

Deux façons de la produire :

1. Dans Claude ou ChatGPT, avec la recherche web de l'hôte : l'assistant suit `consigne()`
   et écrit lui-même `marche.json`.
2. En ligne de commande : `python -m immo_commun.marche --skill avm --commune "Paris 11e"
   --sortie marche.json` appelle le modèle configuré (IMMO_LLM_API_KEY, IMMO_LLM_URL,
   IMMO_LLM_MODELE). Les paramètres propres à un fournisseur (recherche web, politique de
   conservation des données…) se passent dans IMMO_LLM_OPTIONS, un objet JSON fusionné dans
   le corps de la requête ; IMMO_LLM_OPTIONS_MARCHE, s'il est posé, le remplace pour l'étude de
   marché seule (pour y ajouter la recherche web). Sans clé, le script ne fait rien et le dit.

Format de `marche.json` : {"texte": "… [1] …", "sources": [{"titre", "url", "date"}]}.
Règles, vérifiées par `valider()` : chaque source porte un titre, une URL et une date ; tout
paragraphe qui contient un chiffre renvoie à une source par [n] ; aucune valeur du bien.
Le modèle décrit le marché ; il n'estime jamais le bien, ni sa valeur, ni son loyer.

Sources prioritaires : `marche/sources.yaml` à la racine du skill (et `~/.config/immo-skills/mes-sources.yaml`, fusionné
par-dessus), filtré sur le skill, le type de bien et le département. La consigne les donne au modèle
dans l'ordre de priorité ; ce qu'il trouve ailleurs doit être signalé dans la note.
Vérifier le fichier : `python -m immo_commun.marche verifier`.
"""
import argparse
import json
import os
import re
import sys
import urllib.request

import yaml

from . import extraction as X

RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
THEMES = {"prix", "delais_negociation", "taux_credit", "loyers", "demographie", "projets_urbains",
          "immobilier_entreprise", "rural"}
SKILLS = {"expertisia", "avm", "renta"}
CHAMPS = ("nom", "url", "themes", "portee", "skills", "types", "priorite", "fraicheur_mois", "consigne")

COMMUN = (
    "Tu rédiges une note de marché immobilier, en français, à partir de sources publiques que tu as consultées. "
    "Règles : chaque chiffre est suivi du renvoi [n] à sa source ; chaque source a un titre, une URL et une date "
    "(AAAA-MM ou AAAA-MM-JJ) ; pas de chiffre sans source ; si une donnée manque, dis-le. "
    "Interdits : estimer la valeur, le prix ou le loyer du bien étudié ; conseiller d'acheter ou de vendre. "
    "Réponds en JSON strict, sans texte autour : "
    '{"texte": "paragraphes séparés par une ligne vide", "sources": [{"titre": "…", "url": "https://…", "date": "AAAA-MM"}]}'
)

CONSIGNES = {
    "expertisia": ("Analyse du marché", "Note d'expert, sobre et factuelle, sur la commune ou le quartier du bien : "
                   "tendance des prix, délais de vente, tension locative, projets urbains qui pèsent sur la demande. "
                   "300 à 450 mots."),
    "avm": ("Le marché local", "Note courte destinée au vendeur, sur un ton d'agence immobilière : tendance des prix du "
            "secteur, délais de vente, niveau de négociation constaté. 150 à 250 mots."),
    "renta": ("Marché locatif et immobilier", "Note pour un investisseur locatif : tension locative, évolution des loyers "
              "et des prix, vacance, projets qui pèsent sur la demande. Ne propose aucun loyer pour le bien : le loyer "
              "reste celui de l'utilisateur. 250 à 350 mots."),
}

INTERDITS = re.compile(r"(valeur|prix|loyer)\s+(estim\w*|probable|du bien|de ce bien|de l'appartement|de la maison)"
                       r"|le bien (vaut|vaudrait|se loue|se louerait)", re.I)


def fichier_perso(dossier):
    """mes-sources.yaml : ~/.config/immo-skills/ (survit aux mises à jour), à défaut à côté de sources.yaml."""
    for d in (os.path.join(os.path.expanduser("~"), ".config", "immo-skills"), dossier):
        p = os.path.join(d, "mes-sources.yaml")
        if os.path.exists(p):
            return p
    return None


def charger_sources(dossier=None):
    """sources.yaml du skill, puis mes-sources.yaml s'il existe : même nom = remplacée, `retirer: true` = écartée."""
    dossier = dossier or os.path.join(RACINE, "marche")
    with open(os.path.join(dossier, "sources.yaml"), encoding="utf-8") as f:
        liste = (yaml.safe_load(f) or {}).get("sources") or []
    perso = fichier_perso(dossier)
    if perso:
        with open(perso, encoding="utf-8") as f:
            ajout = (yaml.safe_load(f) or {}).get("sources") or []
        noms = {a.get("nom") for a in ajout}
        liste = [s_ for s_ in liste if s_.get("nom") not in noms] + [a for a in ajout if not a.get("retirer")]
    return liste


def verifier_sources(liste):
    err, vus = [], set()
    for i, s_ in enumerate(liste, 1):
        n = s_.get("nom") or f"source {i}"
        manque = [k for k in CHAMPS if s_.get(k) in (None, "", [])]
        if manque:
            err.append(f"{n} : champ(s) manquant(s) {', '.join(manque)}")
            continue
        if n in vus:
            err.append(f"{n} : nom en double")
        vus.add(n)
        if not str(s_["url"]).startswith("https://"):
            err.append(f"{n} : URL non https")
        if set(s_["themes"]) - THEMES:
            err.append(f"{n} : thème inconnu {sorted(set(s_['themes']) - THEMES)}")
        if set(s_["skills"]) - SKILLS:
            err.append(f"{n} : skill inconnu {sorted(set(s_['skills']) - SKILLS)}")
        p = s_["portee"]
        if p != "national" and not (isinstance(p, dict) and (p.get("departements") or p.get("communes"))):
            err.append(f"{n} : portée attendue « national », {{departements: [...]}} ou {{communes: [...]}}")
        if not (isinstance(s_["priorite"], int) and 1 <= s_["priorite"] <= 3):
            err.append(f"{n} : priorité entre 1 et 3")
        if not (isinstance(s_["fraicheur_mois"], int) and s_["fraicheur_mois"] > 0):
            err.append(f"{n} : fraîcheur en mois, entier positif")
    return err


def _dep(insee):
    c = str(insee or "")
    return c[:3] if c.startswith("97") else c[:2]


def filtrer(liste, skill, type_bien=None, insee=None):
    """Sources utiles pour ce bien, de la priorité 1 à 3."""
    out = []
    for s_ in liste:
        if skill not in s_.get("skills", []):
            continue
        if type_bien and "tous" not in s_.get("types", []) and type_bien not in s_.get("types", []):
            continue
        p = s_.get("portee")
        if isinstance(p, dict) and insee:
            if str(insee) not in [str(c) for c in p.get("communes") or []] and _dep(insee) not in [str(d) for d in p.get("departements") or []]:
                continue
        elif isinstance(p, dict) and not insee:
            continue  # source locale, emplacement inconnu
        out.append(s_)
    return sorted(out, key=lambda x: (x["priorite"], x["nom"]))


def bloc_sources(liste):
    if not liste:
        return ""
    lignes = [f"{i}. [{s_['priorite']}] {s_['nom']} — {s_['url']} (pas plus de {s_['fraicheur_mois']} mois) : {s_['consigne']}"
              for i, s_ in enumerate(liste, 1)]
    return ("\n\nSources à consulter d'abord, dans cet ordre (priorité entre crochets) :\n" + "\n".join(lignes)
            + "\nSi tu complètes par une recherche libre, dis-le dans la note. Ne recopie pas les contenus : cite-les.")


def consigne(skill, secteur, bien=None, sources=None, contexte=""):
    titre, propre = CONSIGNES[skill]
    b = bien or {}
    desc = ", ".join(str(x) for x in (b.get("type"), f"{b['surface']} m²" if b.get("surface") else None) if x)
    if sources is None:
        try:
            sources = filtrer(charger_sources(), skill, b.get("type"), b.get("code_commune"))
        except FileNotFoundError:
            sources = []
    return (f"{COMMUN}\n\nSujet : {propre}\nSecteur : {secteur}" + (f"\nType de bien (contexte seulement) : {desc}" if desc else "")
            + bloc_sources(sources) + (contexte or ""))


def valider(m):
    """Liste des erreurs (vide si la note est recevable)."""
    err = []
    if not isinstance(m, dict) or not str(m.get("texte", "")).strip():
        return ["note vide"]
    srcs = m.get("sources") or []
    if not srcs:
        err.append("aucune source")
    for i, s in enumerate(srcs, 1):
        manque = [k for k in ("titre", "url", "date") if not str((s or {}).get(k, "")).strip()]
        if manque:
            err.append(f"source [{i}] : {', '.join(manque)} manquant(s)")
        elif not str(s["url"]).startswith(("http://", "https://")):
            err.append(f"source [{i}] : URL invalide")
    for p in [p for p in re.split(r"\n\s*\n", m["texte"]) if p.strip()]:
        if re.search(r"\d", re.sub(r"\[\d+\]", "", p)) and not re.search(r"\[\d+\]", p):
            err.append(f"chiffre sans renvoi à une source : « {p.strip()[:70]}… »")
        for n in re.findall(r"\[(\d+)\]", p):
            if not 1 <= int(n) <= len(srcs):
                err.append(f"renvoi [{n}] sans source correspondante")
    if INTERDITS.search(m["texte"]):
        err.append("la note estime le bien lui-même : interdit")
    return err


def charger(chemin):
    """La note si le fichier existe ; None s'il est absent ; arrêt si elle est irrecevable."""
    if not chemin or not os.path.exists(chemin):
        return None
    with open(chemin, encoding="utf-8") as f:
        m = json.load(f)
    err = valider(m)
    if err:
        raise ValueError(f"{chemin} refusé :\n- " + "\n- ".join(err))
    return m


def rubrique(m, skill):
    """Rubrique du rapport : la note, puis ses sources numérotées."""
    blocs = [{"type": "texte", "texte": p.strip()} for p in re.split(r"\n\s*\n", m["texte"]) if p.strip()]
    blocs.append({"type": "texte", "texte": "<b>Sources</b>"})
    blocs.append({"type": "liste", "elements": [f"[{i}] {s['titre']}, {s['date']} — {s['url']}"
                                                for i, s in enumerate(m["sources"], 1)]})
    blocs.append({"type": "texte", "texte": "Note de contexte rédigée à partir des sources citées. Elle n'entre pas "
                                            "dans le calcul : les chiffres du bien viennent du moteur."})
    return {"titre": CONSIGNES[skill][0], "blocs": blocs}


def demander(skill, secteur, bien=None, timeout=240, contexte=""):
    cle, url, modele = X.configuration()
    corps = {"model": modele, "temperature": 0, "response_format": {"type": "json_object"},
             "messages": [{"role": "user", "content": consigne(skill, secteur, bien, contexte=contexte)}],
             **(X.options("IMMO_LLM_OPTIONS_MARCHE") if os.environ.get("IMMO_LLM_OPTIONS_MARCHE") else X.options())}
    req = urllib.request.Request(url, data=json.dumps(corps).encode(),
                                 headers={"Authorization": f"Bearer {cle}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        rep = json.load(r)
    txt = rep["choices"][0]["message"]["content"]
    mt = re.search(r"\{.*\}", txt, re.S)
    m = json.loads(mt.group(0) if mt else txt)
    err = valider(m)
    if err:
        raise ValueError("note refusée :\n- " + "\n- ".join(err))
    return m


def chemin(dossier_json, sortie, cle=None):
    """marche.json : chemin donné dans le dossier, sinon à côté du dossier, sinon dans la sortie."""
    base = os.path.dirname(os.path.abspath(dossier_json))
    for c in ([os.path.join(base, cle)] if cle else []) + [os.path.join(base, "marche.json"), os.path.join(sortie, "marche.json")]:
        if os.path.exists(c):
            return c
    return None


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["verifier"]:
        liste = charger_sources(argv[1] if len(argv) > 1 else None)
        err = verifier_sources(liste)
        if err:
            sys.exit("sources.yaml refusé :\n- " + "\n- ".join(err))
        print(f"sources.yaml valide : {len(liste)} source(s)")
        return
    ap = argparse.ArgumentParser(description="Étude de marché sourcée (modèle configuré par l'utilisateur)")
    ap.add_argument("--skill", choices=list(CONSIGNES), required=True)
    ap.add_argument("--commune", required=True, help="commune ou quartier du bien")
    ap.add_argument("--type", help="type de bien, pour le contexte")
    ap.add_argument("--surface", type=float)
    ap.add_argument("--insee", help="code INSEE de la commune, pour retenir les sources locales")
    ap.add_argument("--sortie", default="marche.json")
    ap.add_argument("--consigne-seule", action="store_true")
    ap.add_argument("--note-secteur", metavar="DONNEES_PUBLIQUES_JSON",
                    help="sortie/donnees_publiques.json : donne au modèle la note de secteur renta.immo (au choix de l'expert)")
    a = ap.parse_args(argv)
    bien = {"type": a.type, "surface": a.surface, "code_commune": a.insee}
    ctx = ""
    if a.note_secteur:
        from . import secteur as SE
        with open(a.note_secteur, encoding="utf-8") as f:
            n = SE.note(json.load(f))
        ctx = SE.contexte(n) if n else ""
    if a.consigne_seule or not os.environ.get("IMMO_LLM_API_KEY"):
        if not a.consigne_seule:
            print("Aucune clé (IMMO_LLM_API_KEY) : rien n'est demandé. Voici la consigne, à suivre dans Claude ou "
                  "ChatGPT avec la recherche web.\n")
        print(consigne(a.skill, a.commune, bien, contexte=ctx))
        return
    try:
        m = demander(a.skill, a.commune, bien, contexte=ctx)
    except (X.ConfigurationManquante, ValueError) as e:
        sys.exit(str(e))
    with open(a.sortie, "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)
    print(f"Note de marché : {len(m['sources'])} source(s) → {a.sortie}")


if __name__ == "__main__":
    main()
