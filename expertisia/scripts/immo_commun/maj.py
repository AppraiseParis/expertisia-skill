"""Vérifie s'il existe une version plus récente du skill et dit comment l'installer.

    python scripts/immo_commun/maj.py           # depuis le dossier du skill
    python -m immo_commun.maj                    # depuis scripts/

N'affiche RIEN quand le skill est à jour ou quand la vérification est impossible : l'assistant
recopie la sortie telle quelle en tête de sa réponse, donc tout ce qui s'affiche ici est lu par
l'utilisateur. Ne lève jamais d'erreur et rend toujours 0.

La version installée est la première ligne de <skill>/VERSION (la deuxième : sa date). La
dernière version est celle de la dernière release GitHub du dépôt, à défaut le fichier VERSION
de la branche principale. Le résultat est gardé 24 h dans ~/.cache/immo-skills/ pour ne pas
interroger GitHub à chaque conversation.

La commande proposée dépend de la façon dont le skill a été installé :
- plugin Claude Code (marketplace immo-skills) : la mise à jour automatique à activer une fois, ou
  `claude plugin update <skill>@immo-skills` ;
- plugin ajouté dans Claude (web, bureau, Cowork) : « Check for updates » sur la page des plugins ;
- commande d'installation (~/.claude/skills/) : la même commande, relancée ;
- clone du dépôt : `git pull` ;
- zip importé dans Claude ou ChatGPT : le lien du nouveau zip, à réimporter.

Sans réseau (ChatGPT, certains bacs à sable), une copie de plus de 60 jours affiche seulement le
lien des versions publiées : on ne peut pas savoir s'il y en a une nouvelle, mais c'est probable.

Variable d'environnement : IMMO_SKILLS_SANS_MAJ=1 coupe la vérification.
"""
import datetime as _dt
import json
import os
import re
import sys
import time
import urllib.request

ORG = "AppraiseParis"
DELAI = 3            # secondes, par requête
CACHE_DUREE = 86400  # 24 h
VIEILLE_COPIE = 60   # jours sans réseau avant de suggérer de vérifier
INSTALLEUR = "https://raw.githubusercontent.com/AppraiseParis/immo-skills/main/installer"

ICI = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.normpath(os.path.join(ICI, "..", ".."))


def _nom_skill(skill_dir=SKILL_DIR):
    """Le nom déclaré dans SKILL.md (le dossier peut avoir été renommé à l'import)."""
    try:
        with open(os.path.join(skill_dir, "SKILL.md"), encoding="utf-8") as f:
            for ligne in f.read(2000).splitlines():
                m = re.match(r"name:\s*([a-z0-9-]+)", ligne.strip())
                if m:
                    return m.group(1)
    except OSError:
        pass
    return os.path.basename(skill_dir)


def version_locale(skill_dir=SKILL_DIR):
    """(version, date) lues dans <skill>/VERSION ; (None, None) si absent."""
    try:
        with open(os.path.join(skill_dir, "VERSION"), encoding="utf-8") as f:
            lignes = [l.strip() for l in f if l.strip()]
    except OSError:
        return None, None
    v = lignes[0] if lignes else None
    d = None
    if len(lignes) > 1:
        try:
            d = _dt.date.fromisoformat(lignes[1])
        except ValueError:
            d = None
    return v, d


def _tuple(v):
    try:
        return tuple(int(x) for x in str(v).lstrip("vV").split("."))
    except ValueError:
        return None


def plus_recente(distante, locale):
    a, b = _tuple(distante), _tuple(locale)
    return bool(a and b and a > b)


def mode_installation(skill_dir=SKILL_DIR, environ=os.environ):
    """plugin, plugin-claude, installeur, git ou zip."""
    chemin = os.path.realpath(skill_dir).replace("\\", "/")
    if "/plugins/synced/" in chemin:
        return "plugin-claude"  # ajouté sur claude.ai, recopié par Claude Code
    if "/.claude/plugins/" in chemin or "/plugins/cache/immo-skills/" in chemin:
        return "plugin"
    if os.path.isdir(os.path.join(skill_dir, "..", ".git")):
        return "git"
    # Le zip importé ne contient que le dossier du skill ; un plugin garde son manifeste à côté.
    if os.path.isfile(os.path.join(skill_dir, "..", ".claude-plugin", "plugin.json")):
        return "plugin-claude"
    accueil = os.path.expanduser("~")
    dossiers = [environ.get("IMMO_SKILLS_DIR"), os.path.join(accueil, ".claude", "skills")]
    for d in dossiers:
        if d and chemin.startswith(os.path.realpath(d).replace("\\", "/") + "/"):
            return "installeur"
    return "zip"


def commande_maj(nom, mode, zip_url, releases_url, windows=(os.name == "nt")):
    if mode == "plugin":
        return (f"dans un terminal : `claude plugin update {nom}@immo-skills`, "
                "puis `/reload-plugins` dans Claude Code (ou ouvrez une nouvelle session). "
                "Pour ne plus avoir à le faire : `/plugin`, onglet Marketplaces, immo-skills, "
                "activez la mise à jour automatique")
    if mode == "plugin-claude":
        return ("ouvrez https://claude.ai/customize/plugins, menu de la marketplace immo-skills, "
                "« Check for updates », puis une nouvelle conversation")
    if mode == "installeur":
        if windows:
            return f"dans PowerShell : `irm {INSTALLEUR}.ps1 | iex` (vos fichiers personnels sont conservés)"
        return (f"dans un terminal : `curl -fsSL {INSTALLEUR}.sh | bash -s -- {nom}` "
                "(vos fichiers personnels sont conservés)")
    if mode == "git":
        return "dans le dossier du dépôt : `git pull`"
    lien = zip_url or releases_url
    return (f"téléchargez le nouveau zip ({lien}) et réimportez-le à la place de l'ancien "
            "(Claude : Réglages › Capacités › Skills ; ChatGPT : vos GPT ou projets)")


def _get_json(url):
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "immo-skills-maj"})
    with urllib.request.urlopen(req, timeout=DELAI) as r:
        return json.loads(r.read().decode("utf-8"))


def _get_texte(url):
    req = urllib.request.Request(url, headers={"User-Agent": "immo-skills-maj"})
    with urllib.request.urlopen(req, timeout=DELAI) as r:
        return r.read().decode("utf-8")


def derniere_version(nom):
    """{"version", "url", "zip"} de la dernière release ; None si GitHub ne répond pas."""
    depot = f"{ORG}/{nom}-skill"
    try:
        rel = _get_json(f"https://api.github.com/repos/{depot}/releases/latest")
        zip_url = next((a.get("browser_download_url") for a in rel.get("assets", [])
                        if str(a.get("name", "")).endswith(".zip")), None)
        return {"version": rel["tag_name"].lstrip("vV"), "url": rel.get("html_url"), "zip": zip_url}
    except Exception:
        pass
    try:  # limite de l'API atteinte : le fichier VERSION de la branche principale
        txt = _get_texte(f"https://raw.githubusercontent.com/{depot}/main/{nom}/VERSION")
        v = txt.strip().splitlines()[0].strip()
        if _tuple(v):
            return {"version": v, "url": f"https://github.com/{depot}/releases/latest", "zip": None}
    except Exception:
        pass
    return None


def _cache_chemin(nom):
    return os.path.join(os.path.expanduser("~"), ".cache", "immo-skills", f"maj-{nom}.json")


def _lire_cache(nom, maintenant):
    try:
        with open(_cache_chemin(nom), encoding="utf-8") as f:
            c = json.load(f)
        if maintenant - c.get("verifie_le", 0) < CACHE_DUREE:
            return c.get("derniere")
    except Exception:
        pass
    return None


def _ecrire_cache(nom, derniere, maintenant):
    try:
        p = _cache_chemin(nom)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"verifie_le": maintenant, "derniere": derniere}, f)
    except Exception:
        pass


def message(skill_dir=SKILL_DIR, derniere=None, aujourdhui=None, sonder=True, environ=os.environ):
    """Le texte à afficher, ou "" s'il n'y a rien à dire."""
    if environ.get("IMMO_SKILLS_SANS_MAJ"):
        return ""
    nom = _nom_skill(skill_dir)
    locale, date_locale = version_locale(skill_dir)
    if not locale:
        return ""
    releases = f"https://github.com/{ORG}/{nom}-skill/releases/latest"
    if derniere is None and sonder:
        maintenant = time.time()
        derniere = _lire_cache(nom, maintenant)
        if derniere is None:
            derniere = derniere_version(nom)
            if derniere is not None:
                _ecrire_cache(nom, derniere, maintenant)
    mode = mode_installation(skill_dir, environ)
    if derniere is None:
        aujourdhui = aujourdhui or _dt.date.today()
        if mode == "zip" and date_locale and (aujourdhui - date_locale).days > VIEILLE_COPIE:
            return (f"> **{nom} {locale}, version du {date_locale.strftime('%d/%m/%Y')}.** "
                    f"Une version plus récente existe peut-être : {releases}")
        return ""
    if not plus_recente(derniere["version"], locale):
        return ""
    quoi = commande_maj(nom, mode, derniere.get("zip"), derniere.get("url") or releases)
    nouveautes = derniere.get("url") or releases
    return (f"> **Mise à jour disponible : {nom} {derniere['version']}** (installée : {locale}).\n"
            f"> Pour l'installer, {quoi}.\n"
            f"> Nouveautés : {nouveautes}")


def main(argv=None):
    try:
        texte = message()
    except Exception:
        texte = ""
    if texte:
        print(texte)
    return 0


if __name__ == "__main__":
    sys.exit(main())
