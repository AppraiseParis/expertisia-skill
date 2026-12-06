"""Moteur résidentiel de l'application, porté ligne pour ligne (appartement, maison).

Source : `calculerExpertise` et ses dépendances dans le bloc moteur d'`app.html` (Expertisia),
que l'application extrait vers `functions/api/expertise.js` et exécute côté serveur à partir d'un
payload `{f, st, docsCount, comparables, compMeta}`. Ce module prend le même payload et rend le
même objet résultat, aux mêmes euros : chaque fonction Python nomme en tête la fonction
JavaScript dont elle vient, et suit son ordre d'opérations (l'arithmétique flottante en dépend).

  f            champs du formulaire d'expertise (ids `exp…`, valeurs texte comme dans le DOM)
  st           état du dossier : dvf (médianes communales), dpe, geo, tension, tlv, loyerm2,
               terrainsDvf, capRateDefault, ponderationDefault, usufruitAge…
  comparables  ventes déjà sélectionnées (`_selected`), voir selection.py
  compMeta     total avant plafond, rayon retenu, quartier IRIS du bien, taux annuel du secteur

Hors périmètre de ce port : murs de commerce, bureaux, hôtel, exploitation, terrain, immeuble,
bien d'exception, rural, récupération foncière. Ils ont leurs moteurs dans `moteurs/`.
"""
import math

from . import bareme as BA
from .js import (NAN, arrondi, date_locale, date_parse, est_fini, fmt, fmt_e, js_str, mediane,
                 parse_float, parse_int, to_fixed, vrai)

MS_AN = 365.25 * 24 * 3600 * 1000
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


class Ctx:
    """JS : `_ctx` du moteur serveur (`computeExpertise`)."""

    def __init__(self, entree, maintenant_ms):
        entree = entree or {}
        self.f = entree.get("f") or {}
        self.st = entree.get("st") or {}
        self.docs_count = entree.get("docsCount") or 0
        self.comparables = entree.get("comparables") or []
        self.comp_meta = entree.get("compMeta") or {}
        self.now = maintenant_ms

    # JS : getExpVal
    def val(self, i):
        v = self.f.get(i)
        if v == "" or v is None:
            return 0.0
        x = parse_float(v)
        return x if vrai(x) else 0.0

    # JS : getExpSel
    def sel(self, i):
        v = self.f.get(i)
        return "" if v is None else (v if isinstance(v, str) else js_str(v))

    # JS : $(id) → { value } si le champ est transmis
    def dom(self, i):
        if i not in self.f:
            return None
        v = self.f[i]
        return "null" if v is None else (v if isinstance(v, str) else js_str(v))

    def geo(self, cle):
        g = self.st.get("geo") or {}
        return g.get(cle) if isinstance(g, dict) else None


def _num(x):
    return 0 if x is None else x


# JS : dpeCoefBien — coefficient DPE d'un bien, référence D = 1 (zone mesurée → région → national)
def dpe_coef_bien(etiquette, citycode, maison):
    if not etiquette:
        return {"coef": 1, "zone": None}
    dep = str(citycode or "")[:2]
    z = (not maison) and (BA.EXPERTISE_COEFS["dpe_zones"] or {}).get(dep)
    if z and z.get(etiquette):
        return {"coef": z[etiquette], "zone": "Paris (mesuré)" if dep == "75" else dep}
    R = BA.EXPERTISE_COEFS["dpe_regions"]
    if R:
        reg = None
        for g in str(R["departements"]).split("|"):
            ds, r = g.split(":")
            if dep in ds.split(","):
                reg = r
        t = reg and (R["maison" if maison else "appartement"] or {}).get(reg)
        if t:
            if etiquette == "D":
                return {"coef": 1, "zone": R["libelles"][reg], "ecart": 0}
            idx = {"A": 0, "B": 0, "C": 1, "E": 2, "F": 3, "G": 4}.get(etiquette)
            v = t[idx] if idx is not None else None
            if v is not None:
                return {"coef": 1 + v / 100, "zone": R["libelles"][reg], "ecart": v}
    g = (maison and BA.EXPERTISE_COEFS["dpe_maison"]) or BA.EXPERTISE_COEFS["dpe"]
    return {"coef": g.get(etiquette) or 1, "zone": None}


# JS : coefSurfacePieces — prix au m² selon la surface par pièce
def coef_surface_pieces(surface, nb_pieces):
    if not vrai(surface) or not vrai(nb_pieces) or nb_pieces < 1:
        return 1.0
    ref_m2 = BA.SURFACE_PAR_PIECE_REF.get(min(nb_pieces, 5)) or 20
    ref_surface = ref_m2 * nb_pieces
    ratio = surface / ref_surface
    if ratio > 1.50:
        return 1 - (ratio - 1.50) * 0.06
    elif ratio < 0.65:
        return 1 - (0.65 - ratio) * 0.15
    return 1.0


# JS : expertiseCoefEtat
def coef_etat(etat):
    return BA.EXPERTISE_COEFS["etat"].get(etat) or 1.0


# JS : expertiseCoefEtage — barème étage / ascenseur, abattement familial sans ascenseur
def coef_etage(etage, etage_total, ascenseur, pieces):
    C = BA.EXPERTISE_COEFS
    if etage == 0:
        return C["etage_avec_asc"][0]
    if not vrai(ascenseur) and etage >= 3 and (pieces or 0) >= 3:
        A = C["etage_avec_asc"]
        avec = A["dernier"] if (etage >= etage_total and etage_total > 0) else (A.get(min(etage, 5)) or 1.0)
        fam = C["sans_asc_familial"].get(min(etage, 5), NAN)
        return arrondi(avec * (1 - fam) * 1000) / 1000
    grille = C["etage_avec_asc"] if vrai(ascenseur) else C["etage_sans_asc"]
    if etage >= etage_total and etage_total > 0:
        return grille["dernier"]
    return grille.get(min(etage, 5)) or 1.0


# JS : expertiseCoefDpe
def coef_dpe(ctx, etiquette):
    return dpe_coef_bien(etiquette, ctx.geo("citycode"), ctx.sel("expBienType") == "maison")["coef"]


# JS : expertiseVetuste — vétusté pondérée par lots, second œuvre à l'âge apparent de l'état
def vetuste(ctx, annee_construction, annee_renov, etat):
    now = date_locale(ctx.now).year
    age_effectif = (now - annee_renov) if vrai(annee_renov) else (now - annee_construction)
    apparent = BA.AGE_APPARENT_ETAT.get(etat)
    if apparent is not None and age_effectif > apparent:
        age_effectif = apparent
    ov = ctx.st.get("vetustoOverride") or ctx.st.get("vetustoDefault") or None
    poids = (ov and ov.get("poids")) or BA.VETUSTOMETRE
    duree = (ov and ov.get("duree")) or BA.DUREE_VIE_LOTS
    total = 0
    for lot, p in poids.items():
        d = duree.get(lot) or BA.DUREE_VIE_LOTS.get(lot) or 30
        age_reel = (now - annee_construction) if lot == "gros_oeuvre" else age_effectif
        total += p * min(1, age_reel / d)
    return min(0.85, total)


# JS : expertiseZoneCout — tension du marché (tendu / moyen / détendu)
def zone_cout(ctx):
    tlv = ctx.st.get("tlv")
    tension = ctx.st.get("tension") or "Moyenne"
    if vrai(tlv) or tension == "Élevée":
        return "tendu"
    if tension == "Moyenne":
        return "moyen"
    return "detendu"


# JS : expertiseTauxCapitalisationLocal — taux de référence par tension, corrigé du DPE
def taux_cap_local(ctx):
    tlv = ctx.st.get("tlv")
    tension = ctx.st.get("tension") or "Moyenne"
    if vrai(tlv) or tension == "Élevée":
        taux = 0.035
    elif tension == "Moyenne":
        taux = 0.045
    else:
        taux = 0.06
    dpe = ((ctx.st.get("dpe") or {}).get("etiquette")) or ""
    if dpe in ("F", "G"):
        taux += 0.008
    elif dpe in ("A", "B"):
        taux -= 0.003
    return taux


# JS : _viagerSurvie
def _viager_survie(sexe, age, t):
    tab = BA.VIAGER_TABLE["F" if sexe == "F" else "H"]
    i0 = age - BA.VIAGER_TABLE["age0"]
    if not (0 <= i0 < len(tab)) or i0 != int(i0) or not (tab[int(i0)] > 0):
        return None
    i0 = int(i0)
    j = i0 + t
    return 0 if j >= len(tab) else tab[j] / tab[i0]


# JS : _viagerAnnuite — annuité viagère (une ou deux têtes), paiements mensuels (Woolhouse)
def _viager_annuite(tetes, i):
    T = [x for x in tetes if x and x.get("age", 0) > 0]
    if not T:
        return None
    a = e = 0
    for t in range(1, 71):
        p = [_viager_survie(x["sexe"], x["age"], t) for x in T]
        if any(v is None for v in p):
            return None
        p_d = p[0] if len(p) == 1 else p[0] + p[1] - p[0] * p[1]
        a += p_d / math.pow(1 + i, t)
        e += p_d
        if p_d < 1e-6:
            break
    return {"annuel": a, "mensuel": a + 11 / 24, "esperance": e + 0.5}


def _bareme669(age):
    return (0.90 if age < 21 else 0.80 if age < 31 else 0.70 if age < 41 else 0.60 if age < 51 else
            0.50 if age < 61 else 0.40 if age < 71 else 0.30 if age < 81 else 0.20 if age < 91 else 0.10)


def _pct1(c):
    return to_fixed((c - 1) * 100, 1)


def _virg(x):
    return js_str(x).replace(".", ",", 1)


# JS : calculerExpertise (chemin résidentiel : appartement, maison)
def calculer_expertise(entree, maintenant_ms=None):
    """Rend l'objet résultat du moteur de l'application pour le payload `entree`.

    `maintenant_ms` : l'horloge (ms depuis 1970). L'indexation des ventes sans date de valeur et la
    vétusté en dépendent ; le banc de parité la fige, comme le test de l'application."""
    import time
    ctx = Ctx(entree, maintenant_ms if maintenant_ms is not None else time.time() * 1000)
    val, sel, st = ctx.val, ctx.sel, ctx.st
    type_ = sel("expBienType")
    if type_ in ("commerce", "bureaux", "hotel", "exploitation", "terrain", "immeuble", "exception", "rural") or \
            (type_ == "maison" and sel("expRecupFonciere") == "oui"):
        return {"error": "hors_perimetre", "message": f"Type « {type_} » : moteur dédié (moteurs/), hors du port résidentiel."}
    surface = val("expSurface")
    if surface <= 0:
        return {"error": "surface", "message": "Surface habitable manquante."}

    terrain = val("expTerrain")
    annee = val("expAnnee") or 1980
    etage = val("expEtage")
    etage_total = val("expEtageTotal") or 5
    etat = sel("expEtat")
    renov_annee = val("expRenovAnnee") or 0
    travaux = val("expTravaux")
    parking = _int0(sel("expParking"))
    cave = _int0(sel("expCave"))
    piscine = _int0(sel("expPiscine"))
    ascenseur = _int0(sel("expAscenseur"))
    vue = sel("expVue")
    occupation = sel("expOccupation")
    loyer_actuel = val("expLoyer")
    charges = val("expCharges")
    finalite = sel("expFinalite")

    zone = zone_cout(ctx)
    S = BA.REFERENTIEL["charte_fr"]["surfaces"]
    dpe_etiq = sel("expDPE") or ((st.get("dpe") or {}).get("etiquette")) or ""
    is_appart = type_ == "appartement"

    bornes = S["coefBornes"] if (S.get("coefBornes") and isinstance(S["coefBornes"].get("min"), (int, float))) else {"min": 0, "max": 1}

    def clamp_coef(c):
        return max(bornes["min"], min(bornes["max"], c))

    # JS : _valoAnnexes (locale à calculerExpertise) — surface utile pondérée des annexes
    def valo_annexes(prix_m2):
        ids = (["expAxTerrasse", "expAxMansarde", "expAxJardin", "expAxCave", "expAxMezzanine"] if is_appart
               else ["expMxNiveaux", "expMxSousSol", "expMxCombles", "expMxGarage", "expMxTerrasse", "expMxJardin"])
        eur = 0
        surf_pond = 0
        parts = []
        terrasse_cat = jardin_cat = False
        for i in ids:
            cat = sel(i + "Cat")
            surf = val(i + "Surf")
            if not cat or surf <= 0:
                continue
            ho = (S.get("ratioUtileHorsOeuvre") or 1) if (not is_appart and i in (S.get("annexesHorsOeuvre") or [])) else 1
            coef = arrondi(clamp_coef(val(i + "Coef")) * ho * 1000) / 1000
            if i in ("expAxTerrasse", "expMxTerrasse"):
                terrasse_cat = True
            if i in ("expAxJardin", "expMxJardin"):
                jardin_cat = True
            v = surf * coef * prix_m2
            eur += v
            surf_pond += surf * coef
            parts.append({"id": i, "label": BA.ANNEXES_LABEL.get(i) or i, "surf": surf, "coef": coef, "eur": v})
        if not terrasse_cat:
            t_hist = val("expTerrasse")
            if t_hist > 0:
                v = t_hist * prix_m2 * S["terrasse_ratio"]
                eur += v
                surf_pond += t_hist * S["terrasse_ratio"]
                parts.append({"id": "expTerrasse", "label": "Terrasse / balcon", "surf": t_hist, "coef": S["terrasse_ratio"],
                              "eur": v, "_legacy": True})
        if not jardin_cat:
            j_hist = val("expJardin")
            if j_hist > 0:
                v = j_hist * S["jardin_m2"][zone]
                eur += v
                parts.append({"id": "expJardin", "label": "Jardin", "surf": j_hist, "coef": None, "eur": v,
                              "_legacy": True, "_forfait": True})
        return {"eur": eur, "surfPond": surf_pond, "parts": parts}

    # --- COMPARABLES : fournis par le payload (sélection faite en amont, voir selection.py) ---
    meta = ctx.comp_meta or {}
    comparables_all = list(ctx.comparables) if isinstance(ctx.comparables, list) else []
    comparables = [c for c in comparables_all if c.get("_selected") is not False]
    used_radius = meta.get("usedRadius")
    comp_total = meta.get("total") or len(comparables_all)
    iris_sujet = meta.get("irisSujet") or None

    t_dv = date_parse(sel("expDateValeur")) if sel("expDateValeur") else NAN
    fin_fiscale = sel("expFinalite") in ("succession", "ifi")

    def est_posterieure(c):
        if not est_fini(t_dv) or not c or not c.get("datemut"):
            return False
        tm = date_parse(c["datemut"])
        return est_fini(tm) and tm > t_dv

    n_post = len([c for c in comparables if est_posterieure(c)])
    if fin_fiscale and n_post:
        comparables = [c for c in comparables if not est_posterieure(c)]

    exposition = sel("expExposition")
    luminosite = sel("expLuminosite")
    bruit = sel("expBruit")
    standing = sel("expStanding")
    hauteur = sel("expHauteur")
    parties_comm = sel("expPartiesComm")
    copro_fragile = _int0(sel("expCoproFragile"))
    loc_protege = _int0(sel("expLocProtege"))
    impayes = _int0(sel("expImpayes"))
    duree_bail = sel("expDureeBail")

    c_etat = coef_etat(etat)
    etage_connu = sel("expEtage").strip() != ""
    c_etage = coef_etage(etage, etage_total, ascenseur, val("expPieces")) if (is_appart and etage_connu) else 1.0
    c_vue = BA.EXPERTISE_COEFS["vue"].get(vue) or 1.0
    c_dpe = coef_dpe(ctx, dpe_etiq)

    c_expo = {"nord": 0.97, "est": 0.99, "sud": 1.03, "traversant": 1.05}.get(exposition) or 1.0
    if is_appart and sel("expEtage") == "0" and c_expo > 1:
        c_expo = 1.0
    c_lumi = {"faible": 0.93, "moyenne": 0.98, "bonne": 1.0, "excellente": 1.04}.get(luminosite) or 1.0
    c_bruit = {"calme": 1.0, "modere": 0.96, "fort": 0.88}.get(bruit) or 1.0
    c_standing = {"faible": 0.92, "standard": 1.0, "bon": 1.06, "luxe": 1.15}.get(standing) or 1.0
    c_hauteur = {"bas": 0.96, "standard": 1.0, "haut": 1.04, "treshaut": 1.08}.get(hauteur) or 1.0
    c_pc = {"degrade": 0.92, "moyen": 0.97, "bon": 1.0, "excellent": 1.04}.get(parties_comm) or 1.0
    c_copro = 0.88 if copro_fragile else 1.0

    visavis = sel("expVisAVis")
    cote = sel("expCote")
    c_visavis = BA.EXPERTISE_COEFS["visavis"].get(visavis) or 1.0
    c_cote = BA.EXPERTISE_COEFS["cote"].get(cote) or 1.0
    c_rdc_visavis = 1.0

    pieces_sp = _int0(js_str(val("expPieces"))) or 2
    c_sp = coef_surface_pieces(surface, pieces_sp)

    adresse_prime = sel("expAdressePrime")
    qualite_rue = sel("expQualiteRue")
    transport = sel("expTransport")
    commerces = sel("expCommerces")
    securite = sel("expSecurite")
    environnement = sel("expEnvironnement")

    c_adr = 1.05 if adresse_prime == "oui" else 1.0
    c_rue = {"devalorisee": 0.92, "standard": 1.0, "recherchee": 1.06}.get(qualite_rue) or 1.0
    c_transport = {"eloigne": 0.97, "correcte": 1.0, "proche": 1.03}.get(transport) or 1.0
    c_commerces = {"faible": 0.97, "standard": 1.0, "tresbon": 1.03}.get(commerces) or 1.0
    c_securite = {"faible": 0.93, "moyenne": 1.0, "bonne": 1.05}.get(securite) or 1.0
    c_env = {"voie_ferree": 0.88, "boulevard": 0.94, "rue_calme": 1.0, "cour_jardin": 1.05}.get(environnement) or 1.0

    # E51 : rue, transports, commerces et sécurité sont déjà dans le prix des ventes du secteur
    r_loc = used_radius if vrai(used_radius) else 1
    loc_neutralisee = len(comparables) >= 3 and r_loc != "commune" and parse_float(r_loc) <= 1.5
    micro_loc = 0 if loc_neutralisee else (c_rue - 1) + (c_transport - 1) + (c_commerces - 1) + (c_securite - 1)
    loc_sum = (c_adr - 1) + micro_loc + (c_env - 1)
    c_loc = 1 + max(-0.12, min(0.12, loc_sum))

    c_total = (c_etat * c_etage * c_vue * c_dpe * c_expo * c_lumi * c_bruit * c_standing * c_hauteur * c_pc * c_copro
               * c_visavis * c_cote * c_rdc_visavis * c_sp * c_loc)

    # Décote d'occupation (calibrage de marché, ventes occupées)
    decote_occupation = 0
    if occupation.startswith("loue"):
        decote_occupation = 0.10
        if duree_bail == "long":
            decote_occupation += 0.05
        if loc_protege:
            decote_occupation += 0.20
        if impayes:
            decote_occupation += 0.10
        loyer_marche = val("expLoyerMarche")
        if loyer_actuel > 0 and loyer_marche > 0 and loyer_actuel < loyer_marche * 0.75:
            decote_occupation += 0.10
        if sel("expLoueMethode") == "revenu" and (val("expLoueTaux") > 0 or val("expTauxCapOverride") > 0) and loyer_actuel > 0:
            decote_occupation = 0
    if occupation == "loi1948":
        decote_occupation = 0.45
    if occupation == "sans_titre":
        decote_occupation = 0.15
    decote_occupation = min(0.50, decote_occupation)

    impacts = []
    ec = BA.EXPERTISE_COEFS
    impacts.append({"carac": "État général", "valeur": ec["etat_label"].get(etat) or etat, "coef": c_etat, "impact_pct": _pct1(c_etat)})
    if is_appart:
        impacts.append({"carac": "Étage", "valeur": (f"{js_str(etage)}/{js_str(etage_total)} {'(asc.)' if ascenseur else '(sans asc.)'}"
                                                    if etage_connu else "non renseigné — sans effet sur la valeur, à renseigner"),
                        "coef": c_etage, "impact_pct": _pct1(c_etage)})
    impacts.append({"carac": "Vue", "valeur": ec["vue_label"].get(vue) or vue, "coef": c_vue, "impact_pct": _pct1(c_vue)})
    if dpe_etiq:
        impacts.append({"carac": "DPE", "valeur": dpe_etiq, "coef": c_dpe, "impact_pct": _pct1(c_dpe)})
    for c, carac, v in ((c_expo, "Exposition", exposition), (c_lumi, "Luminosité", luminosite), (c_bruit, "Bruit", bruit),
                        (c_standing, "Standing immeuble", standing), (c_hauteur, "Hauteur sous plafond", hauteur),
                        (c_pc, "Parties communes", parties_comm)):
        if c != 1.0:
            impacts.append({"carac": carac, "valeur": v, "coef": c, "impact_pct": _pct1(c)})
    if c_copro != 1.0:
        impacts.append({"carac": "Copropriété fragile", "valeur": "Oui", "coef": c_copro, "impact_pct": _pct1(c_copro)})
    if c_visavis != 1.0:
        impacts.append({"carac": "Vis-à-vis", "valeur": ec["visavis_label"].get(visavis) or visavis, "coef": c_visavis, "impact_pct": _pct1(c_visavis)})
    if c_cote != 1.0:
        impacts.append({"carac": "Côté cour/rue", "valeur": ec["cote_label"].get(cote) or cote, "coef": c_cote, "impact_pct": _pct1(c_cote)})
    if c_sp != 1.0:
        impacts.append({"carac": "Ratio surface/pièces", "valeur": f"{js_str(surface)}m² pour {js_str(pieces_sp)}p", "coef": c_sp, "impact_pct": _pct1(c_sp)})
    if c_adr != 1.0:
        impacts.append({"carac": "Adresse prime", "valeur": "Oui", "coef": c_adr, "impact_pct": _pct1(c_adr)})
    for c, carac, v in ((c_rue, "Qualité rue", qualite_rue), (c_transport, "Proximité transports", transport),
                        (c_commerces, "Commerces/Écoles", commerces), (c_securite, "Sécurité quartier", securite)):
        if c != 1.0:
            impacts.append({"carac": carac, "valeur": v + " — déjà dans le prix des ventes du secteur", "coef": 1, "impact_pct": "0.0"}
                           if loc_neutralisee else {"carac": carac, "valeur": v, "coef": c, "impact_pct": _pct1(c)})
    if c_env != 1.0:
        impacts.append({"carac": "Environnement immédiat", "valeur": environnement.replace("_", " ", 1), "coef": c_env, "impact_pct": _pct1(c_env)})

    pk_saisi = val("expParkingPrix") > 0
    cv_saisi = val("expCavePrix") > 0
    pk_unit = val("expParkingPrix") if pk_saisi else S["parking"][zone]
    cv_unit = val("expCavePrix") if cv_saisi else S["cave"][zone]
    val_parking = parking * pk_unit
    val_cave = cave * cv_unit
    ch_surf, ch_prix = val("expChSerSurf"), val("expChSerPrix")
    val_chser = ch_surf * ch_prix if (is_appart and ch_surf > 0 and ch_prix > 0) else 0
    val_piscine = piscine * S["piscine"]
    if parking:
        impacts.append({"carac": "Parking", "valeur": f"{js_str(parking)} place(s) — {'prix du marché local saisi par l' + chr(39) + 'expert' if pk_saisi else 'repère forfaitaire de zone'}",
                        "coef": None, "impact_pct": None, "impact_eur": val_parking})
    if cave:
        impacts.append({"carac": "Cave", "valeur": "Oui — prix du marché local saisi par l'expert" if cv_saisi else "Oui — repère forfaitaire de zone",
                        "coef": None, "impact_pct": None, "impact_eur": val_cave})
    if val_chser:
        impacts.append({"carac": "Chambre de service", "valeur": f"{js_str(ch_surf)} m² × {fmt(ch_prix)} €/m² (petites surfaces)",
                        "coef": None, "impact_pct": None, "impact_eur": val_chser})
    if piscine:
        impacts.append({"carac": "Piscine", "valeur": "Oui", "coef": None, "impact_pct": None, "impact_eur": val_piscine})
    if decote_occupation > 0:
        impacts.append({"carac": "Occupation", "valeur": occupation, "coef": (1 - decote_occupation), "impact_pct": to_fixed(-decote_occupation * 100, 1)})

    # --- MÉTHODE 1 : COMPARAISON DIRECTE ---
    val_comp = None
    valeur_libre_theorique = None
    annexes_brutes_terrain = 0
    annexes_brutes = 0
    annexes_detail = None
    surface_utile_ponderee = surface
    detail_comp = []
    periode_comps = ""
    if n_post > 0:
        detail_comp.append(f"{n_post} vente(s) postérieure(s) à la date de valeur écartée(s) : en matière fiscale, seules les ventes antérieures à l'événement sont admises (Cass. com. 29/11/1994 et 18/12/2007)"
                           if fin_fiscale else
                           f"{n_post} vente(s) retenue(s) postérieure(s) à la date de valeur — à justifier, ou à décocher si la valeur doit être opposable à cette date")

    web = st.get("expWebComps") or None
    web_med = web.get("prixM2Median") if web else None

    if len(comparables) >= 3:
        # Indexation temporelle des ventes à la date de valeur (Charte §2.1), bornée à ±25 %
        taux_idx = 0
        tm_ = parse_float(meta.get("tauxAnnuelSecteur")) if meta else NAN
        if est_fini(tm_):
            taux_idx = max(-0.05, min(0.05, tm_))   # JS 2.26.1 : borne ±5 %/an sur compMeta.tauxAnnuelSecteur
        d_val = date_parse(sel("expDateValeur")) if sel("expDateValeur") else NAN
        date_val = d_val if est_fini(d_val) else ctx.now
        prix_m2s = []
        for c in comparables:
            brut = _div(parse_float(c.get("valeurfonc")), parse_float(c.get("sbati")))
            c["_pm2Brut"] = brut
            coef = 1
            tm = date_parse(c["datemut"]) if c.get("datemut") else NAN
            if vrai(taux_idx) and est_fini(tm) and est_fini(brut):
                d_years = (date_val - tm) / MS_AN
                if 0 < d_years < 12:
                    coef = math.pow(1 + taux_idx, d_years)
                    coef = max(0.75, min(1.25, coef))
            c["_coefTemps"] = coef
            c["_pm2Indexed"] = brut * coef
            prix_m2s.append(c["_pm2Indexed"])
        mediane_dvf = mediane(prix_m2s)

        # Segmentation du panel par annexes (manuel d'expertise, fiche 2.07)
        n = len(comparables)
        avec_park = [c for c in comparables if (_int0(c.get("nbparmut"))) >= 1]
        avec_lot2 = [c for c in comparables if (_int_ou(c.get("nblocmut"), 1)) >= 2]

        def med_of(arr):
            return mediane([c["_pm2Indexed"] for c in arr if est_fini(c["_pm2Indexed"]) and c["_pm2Indexed"] > 0])
        seg = {"n": n, "nPark": len(avec_park), "nLot2": len(avec_lot2), "partPark": len(avec_park) / n, "partLot2": len(avec_lot2) / n,
               "medPark": med_of(avec_park), "medSansPark": med_of([c for c in comparables if _int0(c.get("nbparmut")) == 0])}
        seg["parkInclus"] = seg["partPark"] >= 0.5
        seg["caveInclus"] = seg["partLot2"] >= 0.5
        park_deja = bool(seg["parkInclus"] and parking > 0)
        cave_deja = bool(seg["caveInclus"] and cave > 0)
        val_parking_net = max(0, val_parking - pk_unit) if park_deja else val_parking
        val_cave_net = 0 if cave_deja else val_cave
        moyenne = 0
        for v in prix_m2s:
            moyenne += v
        moyenne = moyenne / len(prix_m2s)
        med = mediane_dvf
        blend_note = None
        if vrai(web_med) and web_med > 0:
            w = max(0, min(1, st["expBaseWeightWeb"] if st.get("expBaseWeightWeb") is not None else 0.10))
            med = (1 - w) * mediane_dvf + w * web_med
            blend_note = (f"Pondération comparaison — DVF {fmt(arrondi(mediane_dvf))} €/m² ({arrondi((1 - w) * 100)}%) + annonces en vente web "
                          f"{fmt(arrondi(web_med))} €/m² ({arrondi(w * 100)}%) → base {fmt(arrondi(med))} €/m²")
        base = med
        base_raw = med
        used_r = used_radius if vrai(used_radius) else 1
        r_label = "commune entière" if used_r == "commune" else f"rayon {js_str(used_r)} km"
        total_comp = comp_total or len(comparables)
        ret_label = f"{len(comparables)} retenues sur {js_str(total_comp)}" if len(comparables) < total_comp else f"{len(comparables)}"
        ts = [t for t in (date_parse(c["datemut"]) if c.get("datemut") else NAN for c in comparables) if not math.isnan(t)]

        def m_an(t):
            d = date_locale(t)
            return MOIS[d.month - 1] + " " + str(d.year)
        periode_comps = f"ventes de {m_an(min(ts))} à {m_an(max(ts))}" if ts else "dernier millésime DVF publié"
        detail_comp.append(f"{ret_label} ventes similaires ({periode_comps}, {r_label}, surface ±30%)")
        if iris_sujet:
            nq = len([c for c in comparables if c.get("_iris") and c["_iris"].get("rel") == "meme"])
            nv = len([c for c in comparables if c.get("_iris") and c["_iris"].get("rel") == "voisin"])
            detail_comp.append(f"Quartier du bien : {iris_sujet} (IRIS) — {nq} vente{'s' if nq > 1 else ''} retenue{'s' if nq > 1 else ''} dans le quartier, "
                               f"{nv} dans un quartier limitrophe ; le quartier pèse plus que la distance dans le tri.")
        detail_comp.append(f"Médiane prix/m² comparables DVF : {fmt(arrondi(mediane_dvf))} €/m² (moy. {fmt(arrondi(moyenne))} €/m²)")
        if blend_note:
            detail_comp.append(blend_note)

        base *= c_etat
        if c_etat != 1.0:
            detail_comp.append(f'Ajust. état "{etat}" : ×{to_fixed(c_etat, 2)} → {fmt(arrondi(base))} €/m²')
        if is_appart and c_etage != 1.0:
            base *= c_etage
            detail_comp.append(f"Ajust. étage {js_str(etage)}/{js_str(etage_total)} {'(asc.)' if ascenseur else ''}: ×{to_fixed(c_etage, 2)} → {fmt(arrondi(base))} €/m²")
        if c_vue != 1.0:
            base *= c_vue
            detail_comp.append(f'Ajust. vue "{vue}" : ×{to_fixed(c_vue, 2)} → {fmt(arrondi(base))} €/m²')
        if c_dpe != 1.0:
            base *= c_dpe
            detail_comp.append(f'Ajust. DPE "{dpe_etiq}" : ×{to_fixed(c_dpe, 2)} → {fmt(arrondi(base))} €/m²')
        if c_loc != 1.0:
            base *= c_loc
            detail_comp.append(f"Ajust. localisation : ×{to_fixed(c_loc, 3)} → {fmt(arrondi(base))} €/m²")

        base_surf = sel("expBaseSurface") or "ponderee"
        carrez = base_surf == "carrez"
        annx = valo_annexes(base)
        surface_utile_ponderee = surface if carrez else (surface + annx["surfPond"])
        val_comp = base * surface_utile_ponderee
        detail_comp.append("Assiette retenue : superficie Carrez seule (manuel d'expertise, fiche 2.07) — les annexes sont valorisées à part." if carrez else
                           "Assiette retenue : surface utile pondérée (Charte de l'expertise, 6ᵉ éd., p. 93) — les annexes sont intégrées à la surface.")
        detail_comp.append(f"Surface habitable : {js_str(surface)} m²")
        if not carrez:
            for p in annx["parts"]:
                if not p or not (p["surf"] > 0):
                    continue
                src = (" — ratio de référence de la Charte (6ᵉ éd., surfaces annexes)" if (p["coef"] is not None and abs(p["coef"] - 0.20) < 0.001)
                       else ("" if p.get("_legacy") else " — coefficient de la catégorie retenue"))
                detail_comp.append(f"Surface pondérée — {p['label']} : {js_str(p['surf'])} m² × {_virg(p['coef'])} = "
                                   f"{_virg(arrondi(p['surf'] * _num(p['coef']) * 100) / 100)} m² pondérés{src}")
        if not carrez and annx["surfPond"] > 0:
            detail_comp.append(f"Surface pondérée retenue : {js_str(surface)} + {_virg(arrondi(annx['surfPond'] * 100) / 100)} = "
                               f"<strong>{_virg(arrondi(surface_utile_ponderee * 100) / 100)} m²</strong>")
        detail_comp.append(f"Valeur : {fmt(arrondi(base))} €/m² × {_virg(arrondi(surface_utile_ponderee * 100) / 100)} m²"
                           f"{' Carrez' if carrez else ' pondérés'} = {fmt(arrondi(val_comp))} €")
        if carrez and annx["eur"] > 0:
            val_comp += annx["eur"]
            detail_comp.append(f"Annexes valorisées à part (hors surface Carrez) : +{fmt(arrondi(annx['eur']))} € — "
                               + ", ".join(f"{p['label']} {js_str(p['surf'])} m² × {_virg(p['coef'])}" for p in annx["parts"] if p and p["surf"] > 0))
        if seg["nPark"] > 0 or seg["nLot2"] > 0:
            detail_comp.append(f"Segmentation du panel — {seg['nPark']}/{seg['n']} vente(s) avec parking, {seg['nLot2']}/{seg['n']} en lots multiples (lot + annexe)"
                               + (f" — médiane avec parking {fmt(arrondi(seg['medPark']))} €/m² contre {fmt(arrondi(seg['medSansPark']))} €/m² sans"
                                  if (seg["medPark"] > 0 and seg["medSansPark"] > 0) else ""))
        if park_deja:
            detail_comp.append(f"Parking : {arrondi(seg['partPark'] * 100)} % des ventes du panel comportent une place — la valeur unitaire la porte déjà. Le forfait n'est pas ajouté une seconde fois.")
        if cave_deja:
            detail_comp.append(f"Cave : {arrondi(seg['partLot2'] * 100)} % des ventes du panel sont des lots multiples (lot + annexe) — la valeur unitaire la porte déjà. Le forfait n'est pas ajouté.")

        # Terrain d'une maison différent de celui des références
        terr_ajust = 0
        if not is_appart and terrain > 0:
            t_refs = [t for t in (parse_float(c.get("sterr")) for c in comparables) if t > 0]
            t_ref = mediane(t_refs) if len(t_refs) >= 3 else 0
            jardin_saisi = bool(sel("expMxJardinCat")) and val("expMxJardinSurf") > 0
            if t_ref > 0 and (terrain > 1.5 * t_ref or terrain < t_ref / 1.5):
                ecart = terrain - t_ref
                tdv = st.get("terrainsDvf")
                p_tab = tdv["prixM2"] if (tdv and (tdv.get("n") or 0) >= 3 and (tdv.get("prixM2") or 0) > 0) else 0
                divisible = sel("expTerrainDivisible") == "oui" and ecart > 0
                coef_agr = max(0.2, min(1, val("expTerrainExcCoef") or 0.40))
                if jardin_saisi:
                    detail_comp.append(f"Terrain : {fmt(terrain)} m² contre {fmt(arrondi(t_ref))} m² en médiane des références — écart déjà valorisé par le jardin saisi en annexe")
                elif p_tab > 0:
                    p_u = p_tab if divisible else arrondi(p_tab * coef_agr)
                    terr_ajust = ecart * p_u
                    s_ = "+" if ecart > 0 else "−"
                    detail_comp.append(f"Terrain {'excédentaire' if ecart > 0 else 'inférieur aux références'} : {fmt(terrain)} m² contre {fmt(arrondi(t_ref))} m² en médiane des "
                                       f"{len(t_refs)} références → {s_}{fmt(arrondi(abs(ecart)))} m² × {fmt(p_u)} €/m² = {s_}{fmt(arrondi(abs(terr_ajust)))} € "
                                       f"({'surplus divisible, au prix d' + chr(39) + 'un terrain à bâtir' if divisible else 'terrain d' + chr(39) + 'agrément, ' + str(arrondi(coef_agr * 100)) + ' % du prix des terrains à bâtir du secteur'})")
                else:
                    detail_comp.append(f"Terrain : {fmt(terrain)} m² contre {fmt(arrondi(t_ref))} m² en médiane des références — écart non valorisé, faute de ventes de terrains dans le secteur (à apprécier par l'expert)")
        forfaits = val_parking_net + val_cave_net + val_piscine + val_chser + terr_ajust
        if vrai(terr_ajust):
            annexes_brutes_terrain = terr_ajust
        if forfaits - terr_ajust > 0 or vrai(terr_ajust):
            val_comp += forfaits
            parts = []
            if vrai(val_parking_net):
                parts.append(f"parking {fmt(val_parking_net)} € ({'prix du marché local des parkings, saisi par l' + chr(39) + 'expert' if pk_saisi else 'repère forfaitaire de zone — à remplacer par des ventes de parkings du secteur'}"
                             f"{', place supplémentaire seule' if park_deja else ''})")
            if vrai(val_cave_net):
                parts.append(f"cave {fmt(val_cave_net)} € ({'prix du marché local, saisi par l' + chr(39) + 'expert' if cv_saisi else 'repère forfaitaire de zone'})")
            if vrai(val_chser):
                parts.append(f"chambre de service {fmt(arrondi(val_chser))} € ({js_str(ch_surf)} m² × {fmt(ch_prix)} €/m², marché des petites surfaces)")
            if vrai(val_piscine):
                parts.append(f"piscine {fmt(val_piscine)} € (forfait)")
            if parts:
                detail_comp.append(f"Annexes forfaitaires, hors surface pondérée : +{fmt(arrondi(forfaits - terr_ajust))} € — " + ", ".join(parts))

        av_anx_raw = valo_annexes(base_raw)
        annexes_brutes = (val_parking_net + val_cave_net + val_piscine + val_chser + annexes_brutes_terrain
                          + ((av_anx_raw["eur"] or 0) if carrez else 0))
        annexes_detail = {
            "parking": arrondi(val_parking_net or 0), "cave": arrondi(val_cave_net or 0), "surfaciques": arrondi(av_anx_raw["eur"] or 0),
            "piscine": arrondi(val_piscine or 0), "chambreService": arrondi(val_chser or 0),
            "segAnnexes": seg, "integreesSurfacePonderee": not carrez, "baseSurface": base_surf,
            "prixM2": arrondi(base_raw or 0), "surfPond": arrondi((av_anx_raw["surfPond"] or 0) * 100) / 100,
            "parts": [{"label": p["label"], "surf": p["surf"], "coef": p["coef"], "eur": arrondi(p["eur"] or 0), "forfait": bool(p.get("_forfait"))}
                      for p in av_anx_raw["parts"]],
        }
        valeur_libre_theorique = base_raw * (surface if carrez else (surface + (av_anx_raw["surfPond"] or 0)))

        if travaux > 0:
            val_comp -= travaux
            detail_comp.append(f"Travaux à déduire : −{fmt(travaux)} €")
        if decote_occupation > 0:
            val_comp *= (1 - decote_occupation)
            detail_comp.append(f"Décote occupation ({occupation}) : −{to_fixed(decote_occupation * 100, 0)}% (pratique de marché — ventes occupées)")
    else:
        # Repli : médiane DVF communale et/ou annonces
        dvf = st.get("dvf") or {}
        dvf_med = (dvf.get("med_app") or dvf.get("med_mai")) if is_appart else (dvf.get("med_mai") or dvf.get("med_app"))
        base = None
        base_src_note = None
        if vrai(dvf_med) and vrai(web_med) and web_med > 0:
            w = max(0, min(1, st["expBaseWeightWeb"] if st.get("expBaseWeightWeb") is not None else 0.10))
            base = (1 - w) * dvf_med + w * web_med
            base_src_note = (f"Base = médiane DVF commune {fmt(arrondi(dvf_med))} €/m² ({arrondi((1 - w) * 100)}%) + annonces en vente web "
                             f"{fmt(arrondi(web_med))} €/m² ({arrondi(w * 100)}%) = {fmt(arrondi(base))} €/m²")
        elif vrai(web_med) and web_med > 0:
            base = web_med
            nego = web.get("negoPct") if web.get("negoPct") is not None else 0.054
            base_src_note = (f"Base annonces en vente web ({len(web.get('annonces') or [])} annonce(s), prix affichés −{to_fixed(nego * 100, 1).replace('.', ',', 1)} % négo) : "
                             f"{fmt(arrondi(base))} €/m²")
        elif vrai(dvf_med):
            base = dvf_med
            base_src_note = f"Fallback : médiane DVF commune (stats agrégées) : {fmt(arrondi(base))} €/m²"
        if vrai(base):
            base_raw0 = base
            detail_comp.append(base_src_note)
            base *= c_total
            detail_comp.append(f"Coef ajustement global (état×étage×vue×DPE×localisation…) : ×{to_fixed(c_total, 3)}")
            val_comp = base * surface
            detail_comp.append(f"Valeur brute : {fmt(arrondi(base))} × {js_str(surface)} = {fmt(arrondi(val_comp))} €")
            annx_f = valo_annexes(base)
            surface_utile_ponderee = surface + annx_f["surfPond"]
            val_comp = base * surface_utile_ponderee
            if annx_f["surfPond"] > 0:
                detail_comp.append(f"Surface pondérée retenue : {js_str(surface)} + {_virg(arrondi(annx_f['surfPond'] * 100) / 100)} = "
                                   f"{_virg(arrondi(surface_utile_ponderee * 100) / 100)} m²")
            forfaits_f = val_parking + val_cave + val_piscine + val_chser
            if forfaits_f > 0:
                val_comp += forfaits_f
                detail_comp.append(f"Annexes forfaitaires, hors surface pondérée : +{fmt(arrondi(forfaits_f))} €")
            if not vrai(valeur_libre_theorique):
                av_surf = valo_annexes(base_raw0)
                annexes_brutes = val_parking + val_cave + val_piscine + val_chser
                annexes_detail = {
                    "parking": arrondi(val_parking or 0), "cave": arrondi(val_cave or 0), "surfaciques": arrondi(av_surf["eur"] or 0),
                    "piscine": arrondi(val_piscine or 0), "chambreService": arrondi(val_chser or 0),
                    "integreesSurfacePonderee": True,
                    "prixM2": arrondi(base_raw0 or 0), "surfPond": arrondi((av_surf["surfPond"] or 0) * 100) / 100,
                    "parts": [{"label": p["label"], "surf": p["surf"], "coef": p["coef"], "eur": arrondi(p["eur"] or 0), "forfait": bool(p.get("_forfait"))}
                              for p in av_surf["parts"]],
                }
                valeur_libre_theorique = base_raw0 * (surface + (av_surf["surfPond"] or 0))
            if travaux > 0:
                val_comp -= travaux
                detail_comp.append(f"Travaux : −{fmt(travaux)} €")
            if decote_occupation > 0:
                val_comp *= (1 - decote_occupation)
                detail_comp.append(f"Décote occupation : −{to_fixed(decote_occupation * 100, 0)}%")

    # --- MÉTHODE 2 : CAPITALISATION DU REVENU ---
    val_cap = None
    detail_cap = []
    loyer_m2 = ((st.get("loyerm2") or {}).get("loypredm2")) or 0
    taux_cap_ov = val("expTauxCapOverride")
    cap_rate_def = parse_float(st.get("capRateDefault"))
    cap_rate_def = cap_rate_def if vrai(cap_rate_def) else 0
    taux_cap_pct = taux_cap_ov if taux_cap_ov > 0 else cap_rate_def
    taux_cap = taux_cap_pct / 100 if taux_cap_pct > 0 else taux_cap_local(ctx)
    taux_cap_expert = taux_cap_ov > 0
    taux_cap_cabinet = taux_cap_ov <= 0 and cap_rate_def > 0

    loyer_annuel_net = 0
    if occupation.startswith("loue") and loyer_actuel > 0:
        loyer_annuel_net = loyer_actuel * 12 - charges
        detail_cap.append(f"Loyer réel constaté : {fmt(loyer_actuel)} €/mois × 12 − charges {fmt(charges)} = {fmt(loyer_annuel_net)} €/an net")
    elif loyer_m2 > 0:
        loyer_brut = loyer_m2 * surface * 12
        loyer_brut *= c_etat
        loyer_annuel_net = loyer_brut * 0.85
        detail_cap.append(f"Loyer DHUP estimé : {to_fixed(loyer_m2, 2)} €/m² × {js_str(surface)} m² × 12 × état {to_fixed(c_etat, 2)} = {fmt(arrondi(loyer_brut))} €/an brut")
        detail_cap.append(f"Net (−15% vacance/charges non récup.) : {fmt(arrondi(loyer_annuel_net))} €/an")

    if loyer_annuel_net > 0:
        val_cap = loyer_annuel_net / taux_cap
        taux_src = ("saisi par l'expert" if taux_cap_expert else ("défaut cabinet (Paramètres)" if taux_cap_cabinet else
                    ("calculé local (DVF/DHUP quartier)" if len(comparables) >= 3 else
                     f"estimé zone {'TLV' if vrai(st.get('tlv')) else (st.get('tension') or 'moy.')}")))
        detail_cap.append(f"Taux de capitalisation (côté vendeur → valeur hors droits) : {to_fixed(taux_cap * 100, 2)}% — {taux_src}")
        if len(comparables) >= 3:
            prix_m2_med = mediane([parse_float(c.get("valeurfonc")) / parse_float(c.get("sbati")) for c in comparables])
            detail_cap.append(f"   → Prix médian quartier {fmt(arrondi(prix_m2_med))} €/m² ÷ loyer net {to_fixed(loyer_m2 * 12 * 0.85, 0)} €/m²/an")
        if dpe_etiq and dpe_etiq in ("F", "G"):
            detail_cap.append(f"Nota : DPE {dpe_etiq} → intègre risque locatif (interdiction location progressive)")
        detail_cap.append(f"Valeur hors droits (HD, net vendeur) = {fmt(arrondi(loyer_annuel_net))} € / {to_fixed(taux_cap * 100, 2)}% = {fmt(arrondi(val_cap))} €")
        droits = 0.075
        detail_cap.append(f"Soit ≈ {fmt(arrondi(val_cap * (1 + droits)))} € acte en mains (droits ~7,5 %) — taux de rendement acquéreur {to_fixed(taux_cap / (1 + droits) * 100, 2)} %")

    # E43 : logement loué, abattement d'occupation ou méthode du revenu (choix de l'expert)
    loue_methode = None
    if occupation.startswith("loue"):
        loue_methode = "revenu" if sel("expLoueMethode") == "revenu" else "abattement"
        if loue_methode == "revenu":
            t_occ = val("expLoueTaux") if val("expLoueTaux") > 0 else taux_cap_ov
            la = loyer_actuel * 12 - charges if loyer_actuel > 0 else 0
            if not (t_occ > 0) or not (la > 0):
                manque = "aucun taux tiré de ventes de biens occupés n'est saisi" if not (t_occ > 0) else "le loyer en place n'est pas renseigné"
                detail_cap.append(f"⚠ Méthode du revenu choisie, mais {manque} : la valeur reste à la valeur libre moins l'abattement d'occupation.")
                loue_methode = "abattement"
            else:
                t = t_occ / 100
                lm_m = val("expLoyerMarche")
                lm = lm_m * 12 - charges if lm_m > 0 else la
                n_ = max(0, val("expLoueAnnees"))
                ecart = la - lm
                ann = 0
                for i in range(1, int(math.floor(n_)) + 1):
                    ann += 1 / math.pow(1 + t, i)
                if math.fmod(n_, 1):
                    ann += math.fmod(n_, 1) / math.pow(1 + t, math.ceil(n_))
                v_ec = ecart * ann
                V = lm / t + v_ec
                detail_cap.clear()
                detail_cap.append(f"Méthode du revenu (choix de l'expert) : loyer de marché {'' if lm_m > 0 else '(non saisi : loyer en place) '}"
                                  f"{fmt(arrondi(lm_m * 12 if lm_m > 0 else loyer_actuel * 12))} €/an − charges {fmt(charges)} = {fmt(arrondi(lm))} €/an net")
                detail_cap.append(f"Taux tiré de ventes de biens occupés : {to_fixed(t_occ, 2).replace('.', ',', 1)} % (saisi par l'expert, valeur hors droits) — l'occupation est dans le taux : le curseur d'occupation n'a pas à s'y ajouter")
                detail_cap.append(f"Valeur au loyer de marché = {fmt(arrondi(lm))} € / {to_fixed(t_occ, 2).replace('.', ',', 1)} % = {fmt(arrondi(lm / t))} €")
                if abs(ecart) >= 1:
                    if n_ > 0:
                        detail_cap.append(f"Écart entre loyer en place ({fmt(arrondi(la))} €/an net) et loyer de marché : {'+' if ecart >= 0 else '−'}{fmt(arrondi(abs(ecart)))} €/an pendant "
                                          f"{_virg(n_)} an(s), actualisé au même taux : {'+' if v_ec >= 0 else '−'}{fmt(arrondi(abs(v_ec)))} €")
                    else:
                        detail_cap.append(f"⚠ Durée restante du bail non renseignée : l'écart de {fmt(arrondi(abs(ecart)))} €/an entre loyer en place et loyer de marché n'est pas valorisé")
                detail_cap.append(f"Valeur occupée par le revenu = {fmt(arrondi(V))} €")
                val_cap = V

    # --- MÉTHODE 3 : COÛT DE REMPLACEMENT NET (maisons) ---
    val_crn = None
    detail_crn = []
    crn_terrain_forfait = False
    if not is_appart:
        cout_expert = val("expCoutNeufM2") or 0
        cout_m2 = cout_expert if cout_expert > 0 else BA.COUT_CONSTRUCTION_M2[zone]
        cout_construction = cout_m2 * surface
        detail_crn.append(f"Coût construction neuve : {fmt(cout_m2)} €/m² × {js_str(surface)} = {fmt(cout_construction)} € "
                          f"({'saisie de l' + chr(39) + 'expert' if cout_expert > 0 else 'barème, zone ' + zone})")
        vet_expert = val("expVetustePct") or 0
        vet = min(vet_expert, 90) / 100 if vet_expert > 0 else vetuste(ctx, annee, renov_annee, etat)
        age_app = BA.AGE_APPARENT_ETAT.get(etat)
        detail_crn.append(f"Vétusté retenue par l'expert : {to_fixed(vet * 100, 1)}% (appréciée sur l'espérance de vie du bâti)" if vet_expert > 0 else
                          f"Vétusté pondérée (vétustomètre, repère par l'âge des lots) : {to_fixed(vet * 100, 1)}% (construction {js_str(annee)}"
                          f"{', rénov. ' + js_str(renov_annee) if vrai(renov_annee) else ''}"
                          f"{' ; second œuvre à l' + chr(39) + 'âge apparent de ' + str(age_app) + ' ans au plus, état « ' + (ec['etat_label'].get(etat) or etat) + ' »' if age_app is not None else ''})")
        obs = min(val("expObsolescencePct") or 0, 60) / 100
        inad = min(val("expInadaptationPct") or 0, 60) / 100
        construction_nette = cout_construction * max(0, 1 - vet - obs - inad)
        detail_crn.append(f"Construction nette : {fmt(cout_construction)} × (1 − {to_fixed(vet * 100, 1)}%"
                          f"{' − ' + str(arrondi(obs * 100)) + ' % d' + chr(39) + 'obsolescence' if obs > 0 else ''}"
                          f"{' − ' + str(arrondi(inad * 100)) + ' % d' + chr(39) + 'inadaptation au marché' if inad > 0 else ''}) = {fmt(arrondi(construction_nette))} €")
        val_terrain = 0
        if terrain > 0:
            tdv = st.get("terrainsDvf")
            prix_saisi = val("expTerrainPrixM2") or 0
            enc = min(max(val("expTerrainEncombrement") or 0, 0), 80) / 100
            enc_txt = f" × (1 − {arrondi(enc * 100)} % d'encombrement)" if enc > 0 else ""
            tdv_ok = bool(tdv and (tdv.get("n") or 0) >= 3 and (tdv.get("prixM2") or 0) > 0)
            crn_terrain_forfait = not (prix_saisi > 0) and not tdv_ok
            if prix_saisi > 0:
                val_terrain = terrain * prix_saisi * (1 - enc)
                detail_crn.append(f"Terrain : {js_str(terrain)} m² × {fmt(prix_saisi)} €/m²{enc_txt} = {fmt(arrondi(val_terrain))} € — prix de terrain nu retenu par l'expert")
            elif tdv_ok:
                val_terrain = terrain * tdv["prixM2"] * (1 - enc)
                detail_crn.append(f"Terrain : {js_str(terrain)} m² × {fmt(tdv['prixM2'])} €/m²{enc_txt} = {fmt(arrondi(val_terrain))} € — médiane de {js_str(tdv['n'])} ventes de terrains à bâtir "
                                  f"({tdv.get('perimetre') or 'secteur'}, {tdv.get('periode') or 'DVF'})")
            else:
                prix_t = 400 if zone == "tendu" else 150 if zone == "moyen" else 60
                val_terrain = terrain * prix_t * (1 - enc)
                detail_crn.append(f"Terrain : {js_str(terrain)} m² × {prix_t} €/m²{enc_txt} = {fmt(arrondi(val_terrain))} € — forfait de zone {zone}, faute de ventes de terrains à bâtir comparables (à justifier)")
        val_crn = val_terrain + construction_nette
        if vrai(val_parking):
            val_crn += val_parking
            detail_crn.append(f"Parking : +{fmt(val_parking)} €")
        if vrai(val_piscine):
            val_crn += val_piscine
            detail_crn.append(f"Piscine : +{fmt(val_piscine)} €")
        detail_crn.append(f"Total CRN = {fmt(arrondi(val_crn))} €")
    else:
        detail_crn.append("Méthode non applicable pour un appartement en copropriété (impossible d'isoler le coût de reconstruction d'un lot).")

    # --- DÉDUCTIONS DIRECTES ---
    travaux_copro = val("expTravauxCopro") or 0
    gros_travaux_prev = _int0(sel("expGrosTravauxPrev"))
    travaux_privatifs = val("expTravaux") or 0
    deductions = travaux_copro + travaux_privatifs
    if gros_travaux_prev:
        deductions += surface * 150
    if deductions > 0:
        impacts.append({"carac": "Déduction travaux", "valeur": f"{fmt(deductions)} €", "coef": None, "impact_pct": None, "impact_eur": -deductions})

    # --- SYNTHÈSE PONDÉRÉE (poids du référentiel) ---
    pond = BA.REFERENTIEL["charte_fr"]["ponderation"]
    poids_comp = poids_cap = None
    profil = None

    def profil_loue(ecart_loyer):
        A = pond["appartement"]
        if ecart_loyer < (pond["seuilTresSousMarche"] if pond.get("seuilTresSousMarche") is not None else 0.75):
            return A["loue_tres_sousmarche"]
        if ecart_loyer < (pond["seuilSousMarche"] if pond.get("seuilSousMarche") is not None else 0.90):
            return A["loue_sousmarche"]
        return A["loue_marche"]

    if is_appart:
        loyer_marche = val("expLoyerMarche")
        ecart_loyer = (loyer_actuel / loyer_marche) if (loyer_actuel > 0 and loyer_marche > 0) else 1
        A = pond["appartement"]
        if occupation in ("vacant", "proprio", ""):
            w, profil = A["libre"], "libre"
        elif ecart_loyer < (pond["seuilTresSousMarche"] if pond.get("seuilTresSousMarche") is not None else 0.75):
            w, profil = A["loue_tres_sousmarche"], "loué très sous le marché"
        elif ecart_loyer < (pond["seuilSousMarche"] if pond.get("seuilSousMarche") is not None else 0.90):
            w, profil = A["loue_sousmarche"], "loué sous le marché"
        elif occupation.startswith("loue"):
            w, profil = A["loue_marche"], "loué au marché"
        else:
            w, profil = A["defaut"], "standard"
        poids_comp, poids_cap = w["comparaison"], w["capitalisation"]
        if loue_methode == "abattement":
            poids_comp, poids_cap = 1, 0
            profil = "loué — valeur libre moins abattement d'occupation (méthode choisie par l'expert) ; capitalisation en contrôle"
        elif loue_methode == "revenu":
            poids_comp, poids_cap = 0, 1
            profil = "loué — capitalisation du revenu au taux de ventes occupées (méthode choisie par l'expert) ; comparaison en contrôle"
    poids_crn = 0
    if not is_appart:
        M = pond["maison"]
        n_ventes = len([c for c in comparables if c and c.get("_selected") is not False])
        loue = bool(occupation) and occupation != "vacant" and occupation != "proprio"
        if n_ventes < (M["seuilVentes"] if M.get("seuilVentes") is not None else 3):
            poids_comp, poids_cap, poids_crn = M["peu_de_ventes"]["comparaison"], M["peu_de_ventes"]["capitalisation"], M["peu_de_ventes"]["cout"]
            profil = f"maison — {n_ventes} vente(s) comparable(s) : coût de remplacement en contrôle"
        elif loue:
            loyer_marche = val("expLoyerMarche")
            ecart_loyer = (loyer_actuel / loyer_marche) if (loyer_actuel > 0 and loyer_marche > 0) else 1
            w = profil_loue(ecart_loyer)
            poids_comp, poids_cap = w["comparaison"], w["capitalisation"]
            profil = "maison louée"
            if loue_methode == "abattement":
                poids_comp, poids_cap = 1, 0
                profil = "maison louée — valeur libre moins abattement d'occupation (méthode choisie par l'expert)"
            elif loue_methode == "revenu":
                poids_comp, poids_cap = 0, 1
                profil = "maison louée — capitalisation du revenu au taux de ventes occupées (méthode choisie par l'expert)"
        else:
            poids_comp, poids_cap, poids_crn = M["libre"]["comparaison"], M["libre"]["capitalisation"], M["libre"]["cout"]
            profil = "maison libre — comparaison seule"

    pg = st.get("ponderationDefault")
    if pg and ((pg.get("comp") or 0) + (pg.get("cap") or 0) + (pg.get("crn") or 0)) > 0:
        poids_comp, poids_cap = pg.get("comp") or 0, pg.get("cap") or 0
        if not is_appart:
            poids_crn = pg.get("crn") or 0
        profil = "pondération par défaut (Paramètres)"

    def _poids(i):
        d = ctx.dom(i)
        x = parse_float((d or "").replace(",", ".", 1))
        return x if vrai(x) else 0
    w_c, w_k, w_r = _poids("expPoidsComp"), _poids("expPoidsCap"), _poids("expPoidsCRN")
    if w_c + w_k + w_r > 0:
        poids_comp, poids_cap = w_c, w_k
        if not is_appart:
            poids_crn = w_r
        profil = "pondération expert"

    if not is_appart and vrai(val_crn) and not (poids_crn > 0):
        if vrai(val_comp):
            e_c = (val_crn - val_comp) / val_comp
            fragile = []
            if not etat:
                fragile.append("état non renseigné (vétusté calculée sans aucune rénovation)")
            if crn_terrain_forfait:
                fragile.append("terrain au forfait, faute de ventes de terrains")
            signe = "+" if e_c >= 0 else ""
            if fragile:
                detail_crn.append(f"Méthode de contrôle, sans poids — peu significative en l'état : {' ; '.join(fragile)}. Écart de {signe}{to_fixed(e_c * 100, 1).replace('.', ',', 1)} % avec la comparaison, "
                                  f"non interprétable ; renseignez l'état du bien{' ou un prix de terrain' if crn_terrain_forfait else ''} pour que le contrôle porte")
            else:
                detail_crn.append(f"Méthode de contrôle, sans poids : écart de {signe}{to_fixed(e_c * 100, 1).replace('.', ',', 1)} % avec la comparaison"
                                  f"{' — écart important, à commenter (vétusté, terrain, qualité de la construction)' if abs(e_c) > 0.20 else ''}")
        else:
            poids_crn = 1
            detail_crn.append("Aucune comparaison disponible : le coût de remplacement fait la valeur, à titre indicatif")
    if vrai(val_cap) and not (_num(poids_cap) > 0) and vrai(val_comp) and occupation in ("vacant", "proprio", ""):
        e_k = (val_cap - val_comp) / val_comp
        detail_cap.append(f"Méthode de contrôle, sans poids : bien libre, la valeur ne se fonde pas sur un loyer qu'il ne perçoit pas. Écart de "
                          f"{'+' if e_k >= 0 else ''}{to_fixed(e_k * 100, 1).replace('.', ',', 1)} % avec la comparaison")
    methodes = []
    if vrai(val_comp):
        methodes.append({"nom": "Comparaison", "val": val_comp, "poids": poids_comp})
    if vrai(val_cap):
        methodes.append({"nom": "Capitalisation", "val": val_cap, "poids": poids_cap})
    if vrai(val_crn) and not is_appart:
        methodes.append({"nom": "Coût remplacement", "val": val_crn, "poids": poids_crn})
    if any(_gt0(m["poids"]) for m in methodes):
        methodes = [m for m in methodes if _gt0(m["poids"])]

    divergence = None
    if vrai(val_comp) and vrai(val_cap) and pond.get("divergence"):
        ecart_m = abs(val_comp - val_cap) / val_comp
        if ecart_m > (pond["divergence"]["seuil"] if pond["divergence"].get("seuil") is not None else 0.20):
            divergence = (f"Écart inter-méthodes {arrondi(ecart_m * 100)} % (comparaison {fmt_e(arrondi(val_comp))} vs capitalisation "
                          f"{fmt_e(arrondi(val_cap))}). {pond['divergence']['message']}")

    if not methodes:
        return {"error": "no_data", "message": "Aucune donnée de prix disponible (DVF ou loyer)."}

    total_poids = 0
    for m in methodes:
        total_poids += _num(m["poids"])
    for m in methodes:
        m["poids"] = _num(m["poids"]) / total_poids if total_poids else NAN

    valeur_retenue = 0
    for m in methodes:
        valeur_retenue += m["val"] * m["poids"]
    w_comp_ded = next((m["poids"] for m in methodes if m["nom"] == "Comparaison"), None) or 0
    valeur_retenue -= deductions - (travaux_privatifs * w_comp_ded if vrai(val_comp) else 0)

    # --- DÉCOTE JURIDIQUE ---
    droit = sel("expDroit") or "pp"
    decote_juridique = 0
    note_juridique = ""
    if droit == "indivision":
        decote_juridique = 0.15
        note_juridique = "Décote indivision −15% (illiquidité, absence de maîtrise, jurisprudence Cass.)"
    elif droit in ("np", "usufruit"):
        age = parse_int(st.get("usufruitAge"))
        usu = _bareme669(age) if (age >= 0 and age <= 130) else None
        if droit == "np":
            decote_juridique = usu if usu is not None else 0.40
            note_juridique = (f"Nue-propriété : {arrondi((1 - usu) * 100)} % de la pleine propriété — barème de l'art. 669 du CGI, usufruitier âgé de {js_str(age)} ans (pour une vente, une approche économique peut s'en écarter)"
                              if usu is not None else "Nue-propriété : décote ~40% (barème économique, âge usufruitier non renseigné — à ajuster si connu)")
        else:
            decote_juridique = 1 - usu if usu is not None else 0.60
            note_juridique = (f"Usufruit viager : {arrondi(usu * 100)} % de la pleine propriété — barème de l'art. 669 du CGI, usufruitier âgé de {js_str(age)} ans"
                              if usu is not None else "Usufruit : ~40% de la valeur (barème économique, âge non renseigné)")
    elif droit in ("usufruit_temp", "np_temp"):
        d = val("expUsufDuree")
        if d > 0:
            per = math.ceil(d / 10)
            ut = min(1, 0.23 * per)
            decote_juridique = 1 - ut if droit == "usufruit_temp" else ut
            note_juridique = (f"{'Usufruit temporaire' if droit == 'usufruit_temp' else 'Nue-propriété grevée d' + chr(39) + 'un usufruit temporaire'} de {js_str(d)} ans : "
                              f"{per} période(s) de dix ans × 23 % = usufruit {arrondi(ut * 100)} % — art. 669 II du CGI")
        else:
            note_juridique = "Usufruit temporaire : durée non renseignée — aucun barème appliqué"
    elif droit == "duh":
        a = parse_int(st.get("usufruitAge"))
        u = _bareme669(a) if (a >= 0 and a <= 130) else None
        if u is not None:
            decote_juridique = 1 - 0.6 * u
            note_juridique = (f"Droit d'usage et d'habitation : 60 % de l'usufruit ({arrondi(u * 100)} % à {js_str(a)} ans, art. 669) = "
                              f"{arrondi(0.6 * u * 100)} % de la pleine propriété — art. 762 II du CGI")
        else:
            note_juridique = "Droit d'usage et d'habitation : âge du titulaire non renseigné — aucun barème appliqué"
    elif droit == "bac":
        note_juridique = ("Bail à construction : la valeur des droits du preneur s'obtient par l'actualisation des revenus nets jusqu'à l'échéance — "
                          "calcul disponible pour les murs de commerce, les bureaux et les immeubles de rapport ; ici, aucun abattement n'est appliqué")

    # VIAGER : valeur libre → valeur occupée → bouquet + rente
    viager = None
    via = sel("expViager")
    if via in ("occupe", "libre") and droit == "pp":
        tetes = [{"sexe": sel("expViaSexe1") or "F", "age": val("expViaAge1")}]
        if sel("expViaSexe2") and val("expViaAge2") > 0:
            tetes.append({"sexe": sel("expViaSexe2"), "age": val("expViaAge2")})
        i_t = val("expViaTaux") / 100
        ann = _viager_annuite(tetes, i_t) if (tetes[0]["age"] > 0 and val("expViaTaux") > 0) else None
        if not ann:
            viager = {"erreur": "Viager : renseignez l'âge (40 à 104 ans) et le sexe du ou des crédirentiers, et le taux technique."}
        else:
            libre = valeur_retenue
            duh = 0
            if via == "occupe":
                lm = val("expViaLoyer")
                if lm > 0:
                    duh = lm * 12 * ann["mensuel"]
                else:
                    viager = {"erreur": "Viager occupé : renseignez le loyer de marché du bien, qui fonde la valeur du droit d'usage et d'habitation."}
            if not viager:
                occ = libre - duh
                bq = min(val("expViaBouquet"), occ)
                cap = occ - bq
                rente_an = cap / ann["mensuel"]
                jeune = min(tetes, key=lambda x: x["age"])["age"]
                u = _bareme669(jeune)
                viager = {"mode": via, "tetes": tetes, "taux": i_t * 100, "esperance": arrondi(ann["esperance"] * 10) / 10,
                          "facteur": arrondi(ann["mensuel"] * 1000) / 1000, "valeurLibre": arrondi(libre), "duh": arrondi(duh),
                          "valeurOccupee": arrondi(occ), "bouquet": arrondi(bq), "capital": arrondi(cap), "renteAnnuelle": arrondi(rente_an),
                          "renteMensuelle": arrondi(rente_an / 12), "duhFiscal": arrondi(libre * 0.6 * u) if via == "occupe" else 0,
                          "source": BA.VIAGER_TABLE["source"]}
                if duh > 0:
                    valeur_retenue = occ
                    impacts.append({"carac": "Viager occupé — droit d'usage et d'habitation réservé",
                                    "valeur": f"{fmt(arrondi(duh))} € (loyer {fmt(val('expViaLoyer'))} €/mois × {_virg(viager['facteur'])} années de rente)",
                                    "coef": occ / libre, "impact_pct": to_fixed((occ / libre - 1) * 100, 1)})
    if droit in ("np", "usufruit", "usufruit_temp", "np_temp", "duh"):
        ov_pct = val("expDemembrementPct")
        lib_droit = {"np": "Nue-propriété", "usufruit": "Usufruit", "usufruit_temp": "Usufruit temporaire",
                     "np_temp": "Nue-propriété grevée d'un usufruit temporaire", "duh": "Droit d'usage et d'habitation"}[droit]
        if 0 < ov_pct < 100:
            decote_juridique = 1 - ov_pct / 100
            note_juridique = f"{lib_droit} : {arrondi(ov_pct)} % de la pleine propriété — fraction retenue par l'expert"
        elif decote_juridique > 0 and sel("expFinalite") not in ("succession", "ifi"):
            note_juridique += ". Barème fiscal retenu à défaut d'approche économique : pour une finalité non fiscale, le marché peut s'en écarter"
    if decote_juridique > 0:
        valeur_retenue *= (1 - decote_juridique)
        impacts.append({"carac": "Décote juridique (" + droit + ")", "valeur": note_juridique, "coef": (1 - decote_juridique),
                        "impact_pct": to_fixed(-decote_juridique * 100, 1)})
    ratio_droit = (1 - decote_juridique) if (droit in ("np", "usufruit", "usufruit_temp", "np_temp", "duh") and decote_juridique > 0) else 1
    ratio_viager = (viager["valeurOccupee"] / viager["valeurLibre"]) if (viager and (viager.get("duh") or 0) > 0 and (viager.get("valeurLibre") or 0) > 0) else 1

    atypique = sel("expAtypique") == "oui"
    spread = 0.15 if atypique else 0.08
    fourchette_bas = valeur_retenue * (1 - spread)
    fourchette_haut = valeur_retenue * (1 + spread)

    # Finalité (Charte §1.15, art. 973 et 764 bis CGI ; fiche A 7.03)
    coef_finalite = 1.0
    note_finalite = ""
    proprio = occupation == "proprio"
    if finalite == "banque":
        coef_finalite = 0.85
        note_finalite = "Valeur hypothécaire : décote prudentielle −15% (garantie bancaire, Charte §1.15). La banque retient systématiquement une valeur en-dessous de la valeur vénale pour couvrir le risque de vente forcée."
    elif finalite == "ifi":
        if proprio:
            coef_finalite = 0.70
            note_finalite = "IFI — Résidence principale : abattement légal de 30% (art. 973 I CGI). La valeur retenue est 70% de la valeur vénale. Il ne s'applique pas à une résidence secondaire."
        else:
            note_finalite = "IFI — Bien locatif : valeur vénale à date, pas d'abattement légal (sauf décote d'occupation si loué)."
        if droit in ("usufruit", "usufruit_temp", "duh"):
            note_finalite += " Démembrement : pour l'IFI, l'usufruitier déclare la valeur en pleine propriété (art. 968 CGI), soit la valeur avant l'étape « Droit évalué » ; la valeur de l'usufruit ci-dessous n'est pas l'assiette imposable."
        elif droit in ("np", "np_temp"):
            note_finalite += " Démembrement : pour l'IFI, le nu-propriétaire ne déclare en principe rien, le bien étant déclaré en pleine propriété par l'usufruitier (art. 968 CGI, sauf exceptions)."
    elif finalite == "succession":
        occ_deces = sel("expOccupeDeces")
        if proprio and occ_deces == "oui":
            coef_finalite = 0.80
            note_finalite = "Succession — Résidence principale du défunt occupée au jour du décès par le conjoint, le partenaire ou un enfant mineur ou protégé : abattement de 20% (art. 764 bis CGI)."
        elif proprio:
            note_finalite = ("Succession / donation — Valeur vénale à la date de l'événement. Pas d'abattement de 20 % : il suppose qu'au jour du décès le logement soit occupé par le conjoint, le partenaire ou un enfant mineur ou protégé (art. 764 bis CGI), et ne vaut pas pour une donation."
                             if occ_deces == "non" else
                             "Succession / donation — Valeur vénale à la date de l'événement, sans abattement : l'abattement de 20 % (art. 764 bis CGI) exige d'établir qu'au jour du décès le logement était occupé par le conjoint, le partenaire ou un enfant mineur ou protégé — à préciser.")
        else:
            note_finalite = "Succession — Valeur vénale à la date du décès. Les décotes techniques (occupation, état) s'appliquent normalement."
    elif finalite == "divorce":
        note_finalite = "Divorce / partage : valeur vénale, sans décote automatique. Une contrainte particulière (vente forcée, absence de mise en concurrence) ne s'applique que justifiée par l'expert, au curseur « Liquidité »."
    elif finalite == "achat":
        note_finalite = "Contrôle prix d'achat : valeur vénale libre comparée au prix demandé. Pas de décote spécifique."

    # --- SCORE DE FIABILITÉ ---
    visite = sel("expVisite") or ""
    score = 0
    fiab = []
    if visite == "interieure":
        score += 20; fiab.append("+20 : Visite intérieure réalisée")
    elif visite == "partielle":
        score += 10; fiab.append("+10 : Visite intérieure partielle")
    elif visite == "exterieure":
        score += 5; fiab.append("+5 : Visite extérieure seule")
    elif visite == "dossier":
        score -= 30; fiab.append("−30 : Absence de visite")
    else:
        fiab.append("+0 : visite non renseignée")
    if surface > 0:
        score += 10; fiab.append("+10 : Surface renseignée")
    else:
        score -= 15; fiab.append("−15 : Surface non renseignée")
    n_docs = ctx.docs_count or 0
    if n_docs >= 3:
        score += 10; fiab.append("+10 : 3+ documents fournis")
    elif n_docs >= 1:
        score += 5; fiab.append("+5 : 1-2 documents fournis")
    if len(comparables) >= 5:
        score += 20; fiab.append("+20 : 5+ comparables fiables")
    elif len(comparables) >= 3:
        score += 10; fiab.append("+10 : 3-4 comparables")
    else:
        score -= 10; fiab.append("−10 : <3 comparables directs")
    if dpe_etiq:
        score += 10; fiab.append("+10 : DPE renseigné")
    if occupation.startswith("loue") and loyer_actuel > 0:
        score += 10; fiab.append("+10 : Loyer réel constaté (bail)")
    elif occupation.startswith("loue"):
        score -= 20; fiab.append("−20 : Loué mais pas de loyer réel")
    if vrai(val_comp) and vrai(val_cap):
        ecart_meth = abs(val_comp - val_cap) / val_comp
        if ecart_meth < 0.15:
            score += 10; fiab.append("+10 : Convergence méthodes (<15%)")
        elif ecart_meth > 0.30:
            score -= 10; fiab.append("−10 : Divergence méthodes (>30%)")
    if travaux_copro > 0 or copro_fragile:
        score += 5; fiab.append("+5 : Info copropriété renseignée")
    score = max(0, min(100, score + 30))
    niveau = "indicatif"
    if score >= 80:
        niveau = "élevée"
    elif score >= 60:
        niveau = "correcte"
    elif score >= 40:
        niveau = "moyenne"

    # --- SCORES : liquidité, ESG, qualité des données, comparabilité ---
    dvf_vol = (st.get("dvf") or {}).get("nb_total") or 0
    pieces_score = _int0(js_str(val("expPieces"))) or 3
    liq = 50
    if dvf_vol >= 200:
        liq += 25
    elif dvf_vol >= 80:
        liq += 15
    elif dvf_vol >= 30:
        liq += 5
    elif dvf_vol > 0:
        liq -= 8
    else:
        liq -= 5
    liq += 10 if is_appart else -5
    if pieces_score <= 2:
        liq += 8
    elif pieces_score >= 5:
        liq -= 8
    if zone == "tendu":
        liq += 7
    elif zone == "detendu":
        liq -= 7
    liq = max(0, min(100, liq))
    esg_map = {"A": 95, "B": 85, "C": 72, "D": 60, "E": 45, "F": 30, "G": 15}
    esg = esg_map[dpe_etiq] if (dpe_etiq and dpe_etiq in esg_map) else 50
    g_level = st.get("georisqueLevel") or None
    if g_level == "Fort":
        esg -= 20
    elif g_level == "Modéré":
        esg -= 8
    esg = max(0, min(100, esg))
    sd = 0
    if ctx.geo("lat"):
        sd += 15
    if st.get("dpeAuto") and st.get("dpe") and (st["dpe"].get("etiquette")):
        sd += 15
    elif dpe_etiq:
        sd += 5
    sd += min(20, n_docs * 5)
    if len(comparables) >= 5:
        sd += 25
    elif len(comparables) >= 3:
        sd += 15
    elif len(comparables) > 0:
        sd += 5
    if dvf_vol >= 30:
        sd += 10
    elif dvf_vol > 0:
        sd += 4
    if surface > 0:
        sd += 5
    if ctx.dom("expEtage") is not None and ctx.dom("expEtage") != "":
        sd += 3
    sd = max(0, min(100, sd))
    for c in comparables:
        c["_compScore"] = c.get("_compScore") or 50
    comp_score_moyen = arrondi(sum((c.get("_compScore") or 0) for c in comparables) / len(comparables)) if comparables else None

    # E49 : ventilation terrain / construction
    ventilation = None
    if sel("expVentilation") == "oui":
        tdv_v = st.get("terrainsDvf")
        p_saisi_v = val("expTerrainPrixM2") or 0
        p_v = p_saisi_v if p_saisi_v > 0 else (tdv_v["prixM2"] if (tdv_v and (tdv_v.get("n") or 0) >= 3 and (tdv_v.get("prixM2") or 0) > 0) else 0)
        cn_v, vt_v = val("expCoutNeufM2"), val("expVetustePct")
        enc_v = min(max(val("expTerrainEncombrement") or 0, 0), 80) / 100
        if not is_appart and terrain > 0 and p_v > 0:
            T = terrain * p_v * (1 - enc_v)
            ventilation = {"methode": "terrain", "terrain": arrondi(T), "lignes": [
                f"Terrain par comparaison avec des terrains nus : {fmt(terrain)} m² × {fmt(p_v)} €/m²{' × (1 − ' + str(arrondi(enc_v * 100)) + ' % d' + chr(39) + 'encombrement)' if enc_v > 0 else ''} = {fmt(arrondi(T))} € — "
                f"{'prix retenu par l' + chr(39) + 'expert' if p_saisi_v > 0 else 'médiane de ' + js_str(tdv_v['n']) + ' ventes de terrains à bâtir'}",
                "Construction par différence avec la valeur retenue"]}
        elif cn_v > 0 and vt_v > 0:
            Cc = cn_v * surface * (1 - vt_v / 100)
            ventilation = {"methode": "construction", "construction": arrondi(Cc), "lignes": [
                f"Construction au coût de reconstitution diminué de la vétusté : {fmt(cn_v)} €/m² × {fmt(surface)} m² × (1 − {js_str(vt_v)} %) = {fmt(arrondi(Cc))} €",
                "Quote-part de terrain par différence avec la valeur retenue" if is_appart else "Terrain par différence avec la valeur retenue"]}
        else:
            ventilation = {"manque": "renseignez le coût de reconstruction à neuf et la vétusté retenue : pour un lot de copropriété, la quote-part de terrain se déduit par différence"
                           if is_appart else
                           "renseignez le terrain et son prix de terrain nu (ou des ventes de terrains à bâtir dans le secteur), ou le coût de reconstruction à neuf et la vétusté retenue"}

    dvf = st.get("dvf") or {}
    return {
        "comparaison": arrondi(val_comp) if vrai(val_comp) else None,
        "capitalisation": arrondi(val_cap) if vrai(val_cap) else None,
        "crn": arrondi(val_crn) if vrai(val_crn) else None,
        "valeurRetenue": arrondi(valeur_retenue * coef_finalite),
        "fourchetteBas": arrondi(fourchette_bas * coef_finalite),
        "fourchetteHaut": arrondi(fourchette_haut * coef_finalite),
        "atypique": atypique,
        "methodes": methodes, "comparables": comparables, "divergenceMethodes": divergence, "profilPonderation": profil,
        "detailComp": detail_comp, "detailCap": detail_cap, "detailCRN": detail_crn, "impacts": impacts, "periodeComps": periode_comps,
        "coefFinalite": coef_finalite, "noteFinalite": note_finalite, "finalite": finalite,
        "decoteJuridique": decote_juridique, "noteJuridique": note_juridique, "droit": droit,
        "decoteOccupation": decote_occupation, "occupation": occupation, "loueMethode": loue_methode, "ventilation": ventilation,
        "viager": viager, "ratioDroit": ratio_droit, "ratioViager": ratio_viager, "locNeutralisee": loc_neutralisee,
        "deductions": deductions, "poidsDetail": " / ".join(f"{m['nom']}: {to_fixed(m['poids'] * 100, 0)}%" for m in methodes),
        "surface": surface, "type": type_, "isAppart": is_appart, "zone": zone, "tauxCap": taux_cap,
        "surfaceUtilePonderee": arrondi(surface_utile_ponderee * 100) / 100,
        "dvfMed": dvf.get("med_app") if is_appart else dvf.get("med_mai"),
        "scoreFiabilite": score, "niveauFiabilite": niveau, "fiabiliteDetails": fiab, "visite": visite,
        "scoreLiquidite": liq, "scoreESG": esg, "scoreData": sd, "compScoreMoyen": comp_score_moyen,
        "valeurLibreTheorique": arrondi(valeur_libre_theorique) if vrai(valeur_libre_theorique) else None,
        "annexesBrutes": arrondi(annexes_brutes or 0),
        "annexesDetail": annexes_detail,
        "_indicatif": False,
    }


def _int0(v):
    """`parseInt(v) || 0`."""
    x = parse_int(v)
    return int(x) if vrai(x) else 0


def _int_ou(v, defaut):
    """`parseInt(v) || defaut`."""
    x = parse_int(v)
    return int(x) if vrai(x) else defaut


def _gt0(x):
    return x is not None and not (isinstance(x, float) and math.isnan(x)) and x > 0


def _div(a, b):
    if b == 0:
        if a == 0 or math.isnan(a):
            return NAN
        return math.inf if a > 0 else -math.inf
    return a / b
