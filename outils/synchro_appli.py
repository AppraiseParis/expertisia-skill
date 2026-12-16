#!/usr/bin/env python3
"""Garde le moteur du skill aligné sur celui de l'application Expertisia.

Le moteur du skill (`<skill>/scripts/moteur_app/`) est porté à la main, fonction par fonction, depuis
le JavaScript de l'application. Chaque fonction Python nomme en commentaire la fonction JavaScript
dont elle vient (« JS : nomDeLaFonction »). Cet outil s'appuie sur ces renvois :

1. Empreintes : il retrouve chaque fonction ou constante citée dans `app.html` (et dans les
   endpoints de `functions/api/`), en calcule l'empreinte et la compare à celle relevée au dernier
   portage (`moteur_app/SOURCE.json`). Une empreinte qui bouge = une fonction de l'appli modifiée
   depuis le portage, à reporter dans le skill.
2. Parité : il exécute le moteur serveur de l'application (`functions/api/expertise.js`, avec node)
   sur tous les dossiers figés de `tests/moteur_app/`, puis le moteur Python sur les mêmes entrées, et
   compare les deux résultats en entier. Il signale aussi les dossiers dont la valeur figée n'est
   plus celle que rend l'application aujourd'hui.

  python outils/synchro_appli.py --appli ../appraise-paris            # contrôle, code 1 si écart
  python outils/synchro_appli.py --appli ../appraise-paris --maj      # après portage : refige

`--maj` réécrit SOURCE.json (version et empreintes) et les sorties attendues des dossiers figés à
partir du moteur de l'application. À ne lancer qu'une fois le portage fait et la parité verte :
sinon on fige l'écart au lieu de le corriger.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = next(d for d in ("expertisia", "avm") if os.path.isdir(os.path.join(RACINE, d, "scripts", "moteur_app")))
SCRIPTS = os.path.join(RACINE, SKILL, "scripts")
MOTEUR = os.path.join(SCRIPTS, "moteur_app")
BANCS = os.path.join(RACINE, "tests", "moteur_app")
SOURCE = os.path.join(MOTEUR, "SOURCE.json")

# Dossiers figés rejoués sur les deux moteurs : fichier → (horloge par défaut, clé du résultat attendu).
FIGES = {
    "banc-30-dossiers.json": "sortie",
    "autres_biens.json": "resultat",
    "exemples.json": "resultat",
}

DEF = re.compile(r"^(?:export\s+)?(?:async\s+function\*?|function\*?|const|let|var|class)\s+([A-Za-z_$][\w$]*)", re.M)
DEBUT_BLOC = re.compile(r"^(?:export\s+)?(?:async\s+function|function|const|let|var|class)\b|^//|^/\*")
RENVOI = re.compile(r"JS\s*:\s*([^\n]*)")
IDENT = re.compile(r"[A-Za-z_$][\w$]*")


# ── 1. empreintes ─────────────────────────────────────────────────────────────
def renvois_js():
    """Noms cités après « JS : » dans le moteur Python."""
    noms = set()
    for nom in sorted(os.listdir(MOTEUR)):
        if nom.endswith(".py"):
            with open(os.path.join(MOTEUR, nom), encoding="utf-8") as f:
                for ligne in RENVOI.findall(f.read()):
                    noms.update(IDENT.findall(ligne))
    return noms


def definitions(texte):
    """Définitions de premier niveau (colonne 0) : nom → texte, jusqu'à la définition suivante."""
    lignes = texte.split("\n")
    debuts = [i for i, l in enumerate(lignes) if DEBUT_BLOC.match(l)]
    out = {}
    for n, i in enumerate(debuts):
        m = DEF.match(lignes[i])
        if not m:
            continue
        fin = debuts[n + 1] if n + 1 < len(debuts) else len(lignes)
        bloc = "\n".join(l.rstrip() for l in lignes[i:fin]).strip()
        out.setdefault(m.group(1), bloc)   # première définition : celle que le navigateur lit en dernier est rare
    return out


def sources_appli(appli):
    """Fonctions de l'appli : app.html (script principal) puis les endpoints cités par le portage."""
    defs = {}
    with open(os.path.join(appli, "app.html"), encoding="utf-8") as f:
        defs.update(definitions(f.read()))
    api = os.path.join(appli, "functions", "api")
    for nom in ("dvf-comparables.js",):
        p = os.path.join(api, nom)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                for k, v in definitions(f.read()).items():
                    defs.setdefault(k, v)
    return defs


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()[:16]


def version_appli(appli):
    with open(os.path.join(appli, "CHANGELOG.md"), encoding="utf-8") as f:
        m = re.search(r"^## \[([\d.]+)\]", f.read(), re.M)
    try:
        commit = subprocess.run(["git", "-C", appli, "rev-parse", "--short=9", "HEAD"], capture_output=True,
                                text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = ""
    return (m.group(1) if m else "?"), commit


def empreintes_actuelles(appli):
    defs = sources_appli(appli)
    cites = renvois_js()
    fonctions = {n: empreinte(defs[n]) for n in sorted(cites) if n in defs}
    with open(os.path.join(appli, "functions", "api", "expertise.js"), encoding="utf-8") as f:
        fonctions["(functions/api/expertise.js entier)"] = empreinte(f.read())
    return fonctions, defs


# ── 2. parité ─────────────────────────────────────────────────────────────────
HARNAIS = r"""
import { readFileSync, copyFileSync } from "node:fs";
import { join } from "node:path";
const [moteur, entrees, dossier] = process.argv.slice(2);
const DateReelle = Date;
let MAINTENANT = 0;
class DateFigee extends DateReelle {
  constructor(...a) { super(...(a.length ? a : [MAINTENANT])); }
  static now() { return MAINTENANT; }
}
globalThis.Date = DateFigee;
copyFileSync(moteur, join(dossier, "e.mjs"));
const { computeExpertise } = await import(join(dossier, "e.mjs"));
const out = [];
for (const c of JSON.parse(readFileSync(entrees, "utf8"))) {
  MAINTENANT = c.maintenant;
  try { out.push(await computeExpertise(JSON.parse(JSON.stringify(c.entree)))); }
  catch (e) { out.push({ __exception: String(e && e.message || e) }); }
}
process.stdout.write(JSON.stringify(out));
"""


def charger_cas():
    """Tous les dossiers figés : liste de (fichier, nom, entrée, horloge ms, attendu)."""
    sys.path.insert(0, SCRIPTS)
    from moteur_app.js import date_parse
    cas = []
    for fichier, cle in FIGES.items():
        p = os.path.join(BANCS, fichier)
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        now = date_parse(d["horloge"]) if d.get("horloge") else 0
        items = d["cas"].items() if isinstance(d["cas"], dict) else ((c["nom"], c) for c in d["cas"])
        for nom, c in items:
            cas.append((fichier, nom, c["entree"], now, c.get(cle)))
    return cas


def moteur_js(appli, cas):
    with tempfile.TemporaryDirectory() as tmp:
        harnais = os.path.join(tmp, "harnais.mjs")
        entrees = os.path.join(tmp, "entrees.json")
        with open(harnais, "w", encoding="utf-8") as f:
            f.write(HARNAIS)
        with open(entrees, "w", encoding="utf-8") as f:
            json.dump([{"entree": e, "maintenant": now} for _, _, e, now, _ in cas], f)
        r = subprocess.run(["node", harnais, os.path.join(appli, "functions", "api", "expertise.js"), entrees, tmp],
                           capture_output=True, text=True)
        if r.returncode:
            sys.exit(f"node a échoué :\n{r.stderr}")
        return json.loads(r.stdout)


def ecarts(a, b, chemin=""):
    """Même règle que tests/test_moteur_app.py : tout à l'identique, sauf le dernier bit d'un flottant."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f"{chemin}.{k} absent d'un côté" for k in sorted(set(a) ^ set(b))]
        for k in sorted(set(a) & set(b)):
            out += ecarts(a[k], b[k], f"{chemin}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{chemin} : {len(a)} éléments contre {len(b)}"]
        return [e for i, (x, y) in enumerate(zip(a, b)) for e in ecarts(x, y, f"{chemin}[{i}]")]
    if isinstance(a, bool) or isinstance(b, bool):
        return [] if a is b else [f"{chemin} : {a!r} ≠ {b!r}"]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return [] if a == b or abs(a - b) <= 1e-12 * max(abs(a), abs(b)) else [f"{chemin} : {a!r} ≠ {b!r}"]
    return [] if a == b else [f"{chemin} : {a!r} ≠ {b!r}"]


def sous_ensemble(attendu, obtenu):
    """Les sorties du banc des 30 ne gardent qu'une partie des clés : on compare celles-là."""
    if isinstance(attendu, dict) and isinstance(obtenu, dict):
        return {k: obtenu.get(k) for k in attendu}
    return obtenu


def parite(appli):
    sys.path.insert(0, SCRIPTS)
    from moteur_app import calculer_expertise
    cas = charger_cas()
    js = moteur_js(appli, cas)
    ecart_py, ecart_fige = [], []
    for (fichier, nom, entree, now, attendu), r_js in zip(cas, js):
        r_py = json.loads(json.dumps(calculer_expertise(json.loads(json.dumps(entree)), now)))
        e = ecarts(r_py, r_js)
        if e:
            ecart_py.append((fichier, nom, e))
        e = ecarts(sous_ensemble(attendu, r_js), attendu) if attendu is not None else []
        if e:
            ecart_fige.append((fichier, nom, e))
    return cas, js, ecart_py, ecart_fige


def refiger(cas, js, fichiers, version):
    par_fichier = {}
    for (fichier, nom, *_), r in zip(cas, js):
        par_fichier.setdefault(fichier, {})[nom] = r
    for fichier, cle in FIGES.items():
        if fichier not in par_fichier or fichier not in fichiers:
            continue
        p = os.path.join(BANCS, fichier)
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        items = d["cas"].items() if isinstance(d["cas"], dict) else ((c["nom"], c) for c in d["cas"])
        for nom, c in items:
            r = par_fichier[fichier][nom]
            c[cle] = sous_ensemble(c[cle], r) if isinstance(c.get(cle), dict) and fichier == "banc-30-dossiers.json" else r
        if "source" in d:
            d["source"] = f"functions/api/expertise.js, application {version}"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, separators=(",", ":") if fichier == "banc-30-dossiers.json" else None,
                      indent=None if fichier == "banc-30-dossiers.json" else 1)


# ── rapport ───────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--appli", required=True, help="dépôt de l'application Expertisia (appraise-paris)")
    ap.add_argument("--maj", action="store_true", help="après portage : refige empreintes et dossiers")
    ap.add_argument("--diff", action="store_true", help="montre le texte actuel des fonctions modifiées")
    a = ap.parse_args()

    version, commit = version_appli(a.appli)
    actuelles, defs = empreintes_actuelles(a.appli)
    precedent = {}
    if os.path.exists(SOURCE):
        with open(SOURCE, encoding="utf-8") as f:
            precedent = json.load(f)
    anciennes = precedent.get("fonctions", {})
    changees = sorted(n for n in actuelles if n in anciennes and anciennes[n] != actuelles[n])
    nouvelles = sorted(n for n in actuelles if n not in anciennes)
    disparues = sorted(n for n in anciennes if n not in actuelles)

    print(f"Application : {version} ({commit}) — portage relevé sur {precedent.get('version', 'aucun')} "
          f"({precedent.get('commit', '')})")
    print(f"Fonctions suivies : {len(actuelles) - 1}")
    if anciennes:
        for titre, liste in (("modifiées depuis le portage", changees), ("citées, sans empreinte relevée", nouvelles),
                             ("relevées, introuvables dans l'appli", disparues)):
            if liste:
                print(f"\n{len(liste)} {titre} :")
                for n in liste:
                    print(f"  - {n}")
                    if a.diff and n in defs:
                        print("    " + defs[n][:4000].replace("\n", "\n    "))

    cas, js, ecart_py, ecart_fige = parite(a.appli)
    print(f"\nParité : {len(cas)} dossiers rejoués sur les deux moteurs, {len(ecart_py)} en écart")
    for fichier, nom, e in ecart_py[:20]:
        print(f"  ✗ {fichier} › {nom} : {len(e)} écart(s), dont {e[0]}")
    if ecart_fige:
        print(f"\n{len(ecart_fige)} dossier(s) figé(s) que l'application ne rend plus à l'identique :")
        for fichier, nom, e in ecart_fige[:20]:
            print(f"  ~ {fichier} › {nom} : {e[0]}")

    if a.maj:
        if ecart_py:
            sys.exit("\n--maj refusé : le moteur Python ne rend pas encore les chiffres de l'application.")
        if ecart_fige:   # seulement les fichiers touchés : un dossier inchangé garde son texte
            refiger(cas, js, {f for f, _, _ in ecart_fige}, f"{version} ({commit})")
        with open(SOURCE, "w", encoding="utf-8") as f:
            json.dump({"_note": "Version de l'application sur laquelle le moteur est aligné, et empreinte de chaque "
                                "fonction JavaScript portée. Écrit par outils/synchro_appli.py --maj.",
                       "version": version, "commit": commit, "fonctions": actuelles}, f, ensure_ascii=False, indent=1)
            f.write("\n")
        print(f"\n✓ Aligné sur l'application {version} : SOURCE.json et dossiers figés réécrits.")
        return 0

    a_faire = ecart_py or ecart_fige or changees or disparues or not anciennes
    print("\n" + ("✗ Écart avec l'application : portage à faire." if a_faire else "✓ Skill aligné sur l'application."))
    return 1 if a_faire else 0


if __name__ == "__main__":
    sys.exit(main())
