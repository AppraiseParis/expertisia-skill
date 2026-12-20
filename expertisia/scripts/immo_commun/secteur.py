"""Note de secteur renta.immo : les critères de secteur de la notation de renta.immo (sur 100),
calculés sur les données publiques de la commune (donnees.py). Mêmes règles que l'appli
renta.immo (computeNotation) et que le skill Renta.

Elle décrit le secteur, ligne par ligne. Elle n'entre JAMAIS dans la valeur du bien : dans AVM et
Expertisia, l'expert choisit de l'afficher (clé `note_secteur: true` du dossier) et de s'en servir
ou non dans l'étude de marché.

Règles (points de la notation renta.immo) :
  population sur 5 ans     ≥ +3 % → 3 · ≥ 0 → 2 · > −3 % → 0 · sinon −2
  vieillissement           65 ans et plus pour 100 moins de 20 ans : < 100 → 0 · ≥ 100 → −1
                           (−2 si la population baisse) · ≥ 130 → −2          (malus seul)
  chômage déclaré (RP)     ≤ 9 % → 2 · ≤ 13 % → 1 · ≤ 16 % → 0 · au-delà −1 · inconnu → 1
  logements sociaux (HLM)  ≤ 25 % → 2 · ≤ 40 % → 1 · sinon 0
  logements vacants (RP)   < 10 % → 0 · ≥ 10 % → −1 · ≥ 13 % → −2              (malus seul)
"""

TITRE = "Note de secteur renta.immo"
SOURCE = "renta.immo, critères de secteur de la notation, sur données publiques INSEE"
MENTION = ("Extrait de la notation de renta.immo : les critères qui décrivent le secteur, calculés sur les données "
           "publiques de la commune (INSEE). Cette note décrit le secteur ; elle n'entre pas dans la valeur du bien.")


def note_population(t):
    """t : évolution sur 5 ans en fraction (0,031 = +3,1 %)."""
    return 0 if t is None else 3 if t >= 0.03 else 2 if t >= 0 else 0 if t > -0.03 else -2


def note_age(iv, verdict=None):
    return 0 if iv is None else -2 if iv >= 130 else (-2 if verdict == "fragile" else -1) if iv >= 100 else 0


def note_chomage(c):
    """c : chômage déclaré au recensement, en fraction."""
    return 1 if c is None else 2 if c <= 0.09 else 1 if c <= 0.13 else 0 if c <= 0.16 else -1


def note_hlm(h):
    return 2 if h is None or h <= 0.25 else 1 if h <= 0.40 else 0


def note_vacance(v):
    return 0 if v is None else -2 if v >= 0.13 else -1 if v >= 0.10 else 0


def _d(pub, k):
    r = (pub or {}).get(k) or {}
    return (r.get("detail") or {}) if r.get("etat") == "ok" else {}, r.get("valeur") if r.get("etat") == "ok" else None


def _pc(x, d=1):
    return "n.c." if x is None else f"{x:.{d}f}".replace(".", ",") + " %"


def note(pub):
    """Note de secteur à partir des données publiques collectées. None si rien n'est connu."""
    pop, _ = _d(pub, "population")
    demo, verdict = _d(pub, "demographie")
    por, _ = _d(pub, "portrait")
    if not (pop or demo or por):
        return None
    p5 = pop.get("evolution_5_ans_pct")
    t5 = p5 / 100 if p5 is not None else None
    iv = demo.get("indice_vieillissement")
    ch = por.get("chomage_pct")
    hl = por.get("locataires_hlm_pct")
    va = por.get("vacance_pct")
    lignes = [
        ["Population de la commune sur 5 ans", "n.c." if p5 is None else f"{p5:+.1f} %".replace(".", ","),
         note_population(t5), 3, "≥ +3 % → 3, ≥ 0 → 2, > −3 % → 0, sinon −2"],
        ["Vieillissement (65 ans et plus pour 100 moins de 20 ans)",
         "n.c." if iv is None else f"{iv}" + (f" · {verdict}" if verdict and verdict != "inconnue" else ""),
         note_age(iv, verdict), 0, "< 100 → 0, ≥ 100 → −1 (−2 si la population baisse), ≥ 130 → −2 (France 91)"],
        ["Chômage déclaré au recensement", _pc(ch), note_chomage(ch / 100 if ch is not None else None), 2,
         "≤ 9 % → 2, ≤ 13 % → 1, ≤ 16 % → 0, au-delà −1 (France 11,4 %)"],
        ["Logements sociaux (HLM, part des résidences principales)", _pc(hl),
         note_hlm(hl / 100 if hl is not None else None), 2, "≤ 25 % → 2, ≤ 40 % → 1, sinon 0"],
        ["Logements vacants (recensement)", _pc(va), note_vacance(va / 100 if va is not None else None), 0,
         "< 10 % → 0, ≥ 10 % → −1, ≥ 13 % → −2 (France 7,9 %)"],
    ]
    total = sum(l[2] for l in lignes)
    maxi = sum(l[3] for l in lignes)
    return {"titre": TITRE, "total": total, "max": maxi, "lignes": lignes, "source": SOURCE, "mention": MENTION,
            "millesime": ((pub or {}).get("portrait") or {}).get("millesime")}


def _signe(n):
    return f"+{n}" if n > 0 else str(n).replace("-", "−")


def rubrique(n):
    """Rubrique du rapport (format générique des modèles)."""
    lignes = [[l[0], l[1], f"{_signe(l[2])} / {l[3]}", l[4]] for l in n["lignes"]]
    return {"titre": n["titre"], "blocs": [
        {"type": "texte", "texte": f"<b>{_signe(n['total'])} point(s) sur {n['max']}</b> pour les critères de secteur."},
        {"type": "tableau", "colonnes": ["Critère", "Valeur", "Points", "Règle"], "lignes": lignes,
         "largeurs": [0.32, 0.18, 0.12, 0.38], "note": n["mention"]}]}


def html(n):
    """Bloc HTML pour les rapports au format de l'appli (rubrique « Marché local »)."""
    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    tr = "".join(f"<tr><td>{esc(l[0])}</td><td>{esc(l[1])}</td><td>{esc(_signe(l[2]))} / {l[3]}</td>"
                 f"<td style=\"color:#5b6068;\">{esc(l[4])}</td></tr>" for l in n["lignes"])
    return (f"<h3>{esc(n['titre'])} <span style=\"font-weight:400;color:#5b6068;\">({_signe(n['total'])} point(s) sur {n['max']})</span></h3>"
            f"<table class=\"data\"><thead><tr><th>Critère</th><th>Valeur</th><th>Points</th><th>Règle</th></tr></thead>"
            f"<tbody>{tr}</tbody></table><p class=\"reserves\" style=\"font-size:9pt;\">{esc(n['mention'])}</p>")


def contexte(n):
    """Lignes à donner à l'étude de marché, si l'expert le demande : des faits, sources comprises."""
    return ("\n\nDonnées de secteur déjà établies (" + n["source"] + (f", {n['millesime']}" if n.get("millesime") else "")
            + "), à citer comme telles et à ne pas recalculer :\n"
            + "\n".join(f"- {l[0]} : {l[1]}" for l in n["lignes"] if l[1] != "n.c."))
