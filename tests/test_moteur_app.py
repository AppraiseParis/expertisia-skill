"""Parité à l'euro avec le moteur de l'application Expertisia.

Trois bancs, tous figés (horloge comprise) :
- les 30 dossiers du banc de l'application (`tests/moteur-reference.json` du dépôt de l'appli,
  témoin 541 935) : entrées et sorties du moteur JavaScript, relues ici ;
- le dossier du 10 rue Oberkampf, tel que l'application l'a calculé : moteur, curseurs de
  décote, valeur retenue finale ;
- le choix des ventes sur les lignes DVF de ce même secteur : la route de la base interne, puis
  le filtre et le plafond de l'écran, comparés à la sortie du code JavaScript sur les mêmes lignes.
"""
import datetime as dt
import time
import json
import os
import sys
import unittest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(ICI), "expertisia", "scripts"))

from moteur_app import calculer_expertise  # noqa: E402
from moteur_app import selection as S  # noqa: E402
from moteur_app import pont as PONT  # noqa: E402
from moteur_app.decotes import appliquer_grille  # noqa: E402
from moteur_app.js import date_parse  # noqa: E402

BANC = os.path.join(ICI, "moteur_app")
CHAMPS = ["valeurRetenue", "fourchetteBas", "fourchetteHaut", "comparaison", "capitalisation", "crn",
          "decoteOccupation", "decoteJuridique", "coefFinalite", "surfaceUtilePonderee", "poidsDetail"]
DETAILS = ["detailComp", "detailCap", "detailCRN", "impacts", "fiabiliteDetails", "scores", "valeurLibreTheorique",
           "annexesBrutes", "annexesDetail", "deductions", "profilPonderation", "methodes", "scoreFiabilite", "dvfMed"]


def _charger(nom):
    with open(os.path.join(BANC, nom), encoding="utf-8") as f:
        return json.load(f)


def _n(x):
    """JavaScript n'a qu'un type de nombre : 0 et 0.0 sont la même valeur."""
    if isinstance(x, float) and x.is_integer():
        return int(x)
    if isinstance(x, dict):
        return {k: _n(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_n(v) for v in x]
    return x


def _copie(x):
    return json.loads(json.dumps(x))


class BancTrenteDossiers(unittest.TestCase):
    def test_trente_dossiers_a_l_euro(self):
        banc = _charger("banc-30-dossiers.json")
        now = date_parse(banc["horloge"])
        self.assertEqual(len(banc["cas"]), 30)
        for nom, c in banc["cas"].items():
            with self.subTest(dossier=nom):
                r = calculer_expertise(_copie(c["entree"]), now)
                for k in CHAMPS:
                    self.assertEqual(_n(r.get(k)), _n(c["sortie"].get(k)), k)
                for k in DETAILS:
                    if k in c["sortie"]:
                        self.assertEqual(_n(r.get(k)), _n(c["sortie"][k]), k)

    def test_temoin_541935(self):
        banc = _charger("banc-30-dossiers.json")
        now = date_parse(banc["horloge"])
        temoins = [n for n, c in banc["cas"].items() if c["sortie"].get("valeurRetenue") == 541935]
        self.assertTrue(temoins)
        self.assertEqual(calculer_expertise(_copie(banc["cas"][temoins[0]]["entree"]), now)["valeurRetenue"], 541935)


class Oberkampf(unittest.TestCase):
    def test_moteur_grille_et_valeur_finale(self):
        d = _charger("oberkampf.json")
        now = date_parse(d["horloge"])
        r = calculer_expertise(_copie(d["entree"]), now)
        self.assertEqual(r["valeurRetenue"], d["attendu"]["valeur_moteur"])           # 723 555
        self.assertEqual(r["fourchetteBas"], d["attendu"]["fourchette_bas"])
        self.assertEqual(r["fourchetteHaut"], d["attendu"]["fourchette_haut"])
        g = appliquer_grille(d["entree"], r, now)
        self.assertEqual(g["valeurs"], d["attendu"]["decotes"])                       # curseurs de l'appli
        self.assertEqual(g["valeurFinale"], d["attendu"]["valeur_finale"])            # 595 233


class TendanceSecteur(unittest.TestCase):
    """Règles de la tendance du secteur reprises de l'application 2.26.1 (06/12/2026)."""

    def test_borne_du_moteur(self):
        """JS : test « tendance du secteur bornée à ±5 %/an » de tests/moteur.test.mjs."""
        d = _charger("oberkampf.json")
        now = date_parse(d["horloge"])

        def cas(t):
            e = _copie(d["entree"])
            e["compMeta"]["tauxAnnuelSecteur"] = t
            return calculer_expertise(e, now)["valeurRetenue"]
        self.assertEqual(cas(0.092), cas(0.05))
        self.assertGreater(cas(0.05), cas(0.03))
        self.assertEqual(cas(-0.2), cas(-0.05))

    def test_borne_de_la_tendance_retenue(self):
        self.assertEqual(S.borne_tendance(0.092), 0.05)
        self.assertEqual(S.borne_tendance(-0.2), -0.05)
        self.assertEqual(S.borne_tendance(0.014), 0.014)
        self.assertEqual(S.borne_tendance(None), 0)

    def _api(self, pages, echecs=()):
        """Faux observatoire : `pages[(perimetre, annee)]` = liste de pages de ventes."""
        import io
        import urllib.parse as up

        def urlopen(req, timeout=None):
            q = up.parse_qs(up.urlparse(req.full_url).query)
            cle = ("bbox" if "in_bbox" in q else "arr", int(q["anneemut"][0]))
            n = int(q.get("page", ["1"])[0])
            if (cle, n) in echecs:
                raise OSError("muet")
            pp = pages.get(cle) or [[]]
            nxt = None
            if n < len(pp):
                nxt = req.full_url.replace("https://", "http://").split("&page=")[0] + f"&page={n + 1}"
            corps = json.dumps({"results": pp[n - 1], "next": nxt}).encode()
            r = io.BytesIO(corps)
            r.__enter__ = lambda *a: r
            r.__exit__ = lambda *a: False
            return r
        return urlopen

    def _ventes(self, mois, n, prix):
        return [{"datemut": f"{mois}-15", "sbati": "50", "valeurfonc": str(prix * 50)} for _ in range(n)]

    def _serie(self, pages, echecs=()):
        from unittest import mock
        with mock.patch.object(S.urllib.request, "urlopen", self._api(pages, echecs)), \
                mock.patch.object(S.time, "sleep", lambda s: None):
            return S._tendance_cerema(48.86, 2.37, "75111", "appartement", date_parse("2026-12-06T12:00:00Z"))

    def test_toutes_les_pages_et_fenetre_depuis_la_derniere_vente(self):
        pages = {("bbox", 2025): [self._ventes("2025-02", 20, 10000), self._ventes("2025-05", 20, 10200)],
                 ("bbox", 2024): [self._ventes("2024-05", 20, 9900)],
                 ("bbox", 2023): [self._ventes("2023-04", 20, 9000)]}
        t = self._serie(pages)["quartier"]
        # deuxième page lue (2025-T2) ; 2023-T2 hors des 24 mois comptés depuis le 15/05/2025
        self.assertEqual([q["trimestre"] for q in t], ["2024-T2", "2025-T1", "2025-T2"])

    def test_trimestre_maigre_et_annee_incomplete_ecartes(self):
        pages = {("bbox", 2025): [self._ventes("2025-02", 20, 10000), self._ventes("2025-05", 14, 15000)],
                 ("bbox", 2024): [self._ventes("2024-05", 20, 9900), self._ventes("2024-08", 20, 9950)]}
        t = self._serie(pages)["quartier"]
        self.assertEqual([q["trimestre"] for q in t], ["2024-T2", "2024-T3", "2025-T1"])   # 14 ventes : écarté
        t = self._serie(pages, echecs={(("bbox", 2024), 2)})["quartier"]
        self.assertIsNone(t)                       # 2024 incomplète écartée : un seul trimestre reste


class PontDossier(unittest.TestCase):
    """Le dossier d'exemple du skill, passé par le pont, remplit le formulaire comme l'expert l'a fait
    dans l'application : avec l'état et les ventes figés, la valeur finale est la même, à l'euro."""

    def test_dossier_exemple_donne_la_valeur_de_l_appli(self):
        d = _charger("oberkampf.json")
        now = date_parse(d["horloge"])
        with open(os.path.join(os.path.dirname(ICI), "expertisia", "exemples", "dossier-exemple.json"), encoding="utf-8") as f:
            dos = json.load(f)
        bien = dict(dos["bien"], environnement="boulevard")   # suggéré par les nuisances relevées à l'adresse
        f_ = PONT.champs(dos, bien, dos["mission"]["date_valeur"])
        self.assertEqual({k: v for k, v in f_.items() if str(v) != str(d["entree"]["f"].get(k, ""))}, {})
        entree = dict(_copie(d["entree"]), f=f_)
        r = calculer_expertise(_copie(entree), now)
        self.assertEqual(appliquer_grille(entree, r, now)["valeurFinale"], d["attendu"]["valeur_finale"])

    def test_suggestion_environnement(self):
        self.assertEqual(PONT.environnement([{"cat": "ICPE", "severity": "medium"}]), "boulevard")
        self.assertEqual(PONT.environnement([{"cat": "Voie ferrée", "severity": "high"}]), "voie_ferree")
        self.assertEqual(PONT.environnement([{"cat": "Bars", "severity": "low"}]), "rue_calme")


class ChoixDesVentes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = _charger("selection-oberkampf.json")
        cls.now = date_parse(cls.d["horloge"])

    def test_route_base_interne(self):
        b = self.d["bien"]
        out, _ec = S.ventes_rayon(self.d["lignes_base"], b["lat"], b["lon"], b["type"], b["surface"], self.now)
        self.assertEqual(out, self.d["attendu_route"])
        self.assertEqual(out.total, self.d["attendu_ecran"]["total"])   # tout le kilomètre, pas le cercle

    def test_filtre_iris_score_plafond(self):
        b, att = self.d["bien"], self.d["attendu_ecran"]
        iris = S.iris_autour(b["lat"], b["lon"], self.d["iris"])
        self.assertEqual(iris["sujet"], att["sujet"])
        self.assertEqual(sorted(iris["voisins"]), att["voisins"])
        arr = S.Ventes(_copie(self.d["attendu_route"]))
        arr.total = att["total"]
        for i, c in enumerate(arr):
            c["_key"] = f"{c['datemut']}|{c['valeurfonc']}|{c['sbati']}|{c.get('l_adresse') or i}"
            c["_selected"] = True
        S.filtrer(arr, b["surface"], {"expBienType": b["type"]}, iris, self.now)
        out, meta = S.plafonner(arr, b["surface"], b["type"] != "maison", iris, self.now)
        self.assertEqual(meta["total"], att["total"])
        cles = ["_key", "_selected", "_compScore", "_iris", "_exclReasons", "_exclByRelevance", "_distanceM"]
        self.assertEqual([{k: c.get(k) for k in cles} for c in out],
                         [{k: c.get(k) for k in cles} for c in att["comparables"]])
        self.assertEqual(sum(1 for c in out if c["_selected"]), 12)


if __name__ == "__main__":
    unittest.main()


def _ecarts(a, b, chemin=""):
    """Différences entre deux résultats. Les nombres non arrondis (valeur avant arrondi d'une méthode)
    peuvent différer d'un bit : `Math.pow` du navigateur et `pow` de la bibliothèque C ne rendent pas
    toujours le même dernier chiffre binaire (1,045⁻¹⁰). Tolérance relative 1e-12, sans effet sur l'euro ;
    tout le reste, montants arrondis et libellés compris, est comparé à l'identique."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f"{chemin}.{k} absent d'un côté" for k in set(a) ^ set(b)]
        for k in set(a) & set(b):
            out += _ecarts(a[k], b[k], f"{chemin}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{chemin} : {len(a)} éléments contre {len(b)}"]
        return [e for i, (x, y) in enumerate(zip(a, b)) for e in _ecarts(x, y, f"{chemin}[{i}]")]
    if isinstance(a, bool) or isinstance(b, bool):
        return [] if a is b else [f"{chemin} : {a!r} ≠ {b!r}"]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return [] if a == b or abs(a - b) <= 1e-12 * max(abs(a), abs(b)) else [f"{chemin} : {a!r} ≠ {b!r}"]
    return [] if a == b else [f"{chemin} : {a!r} ≠ {b!r}"]


class AutresBiens(unittest.TestCase):
    """Murs de commerce, entrepôts, bureaux, hôtel, établissement d'exploitation, terrain à bâtir,
    immeuble de rapport, bien d'exception, bien rural, récupération foncière, actualisation des flux,
    bail à construction, droit au bail et indemnité d'éviction : 100 cas, ceux des tests de l'application
    (`tests/commerce.test.mjs`, `tests/moteur.test.mjs`) et des variantes, rejoués sur le moteur JavaScript
    de l'application (`functions/api/expertise.js`, main 2.26.1). Le résultat entier est comparé."""

    def test_parite_objet_entier(self):
        banc = _charger("autres_biens.json")
        self.assertEqual(len(banc["cas"]), 100)
        for c in banc["cas"]:
            with self.subTest(c["nom"]):
                r = json.loads(json.dumps(calculer_expertise(c["entree"], 0)))
                self.assertEqual(_ecarts(r, c["resultat"]), [])

    def test_valeurs_des_tests_de_l_application(self):
        """Quelques valeurs recalculées à la main dans les tests de l'application."""
        banc = {c["nom"]: c for c in _charger("autres_biens.json")["cas"]}
        v = lambda nom: calculer_expertise(banc[nom]["entree"], 0)
        self.assertEqual(v("commerce base")["commerce"]["valeurLocative"], 27000)
        self.assertEqual(v("terrain 1200")["valeurRetenue"], 234000)
        self.assertEqual(v("récupération foncière")["valeurRetenue"], 600 * 450 - 60000)
        self.assertEqual(v("commerce sans VL")["error"], "commerce_vl")
        self.assertEqual(v("bureaux DCF principal")["methodes"][0]["nom"], "Actualisation des flux")
        self.assertEqual(v("bureaux bail à construction")["methodes"][0]["nom"],
                         "Actualisation des revenus (bail à construction)")


class TestMemeImmeuble(unittest.TestCase):
    """Application 2.27.0 : ventes du même immeuble, puis de la même voie, en tête des comparables."""

    def test_meme_voie_suffisante(self):
        from moteur_app import selection as S
        maintenant = time.time() * 1000
        recente = dt.date.fromtimestamp(time.time() - 90 * 86400).isoformat()
        v = lambda adr, s, p, d: {"l_adresse": adr, "sbati": s, "valeurfonc": p, "_distanceM": d,
                                  "datemut": recente, "codtypbien": "121"}
        imm = [v("IMP SAINT SEBASTIEN", s, s * 9000, 20 + k) for k, s in enumerate([12, 19, 28, 50])]
        voie = v("IMP SAINT SEBASTIEN", 70, 650000, 80)
        bd = [v("BD RICHARD LENOIR", 75, 900000, 150 + k) for k in range(10)]
        tout = bd + [voie] + imm
        S.filtrer(tout, 75.2, {"expBienType": "appartement"}, None, maintenant,
                  label="8 Impasse Saint-Sébastien 75011 Paris")
        self.assertEqual(sum(1 for c in tout if c["_selected"]), 5)
        self.assertFalse(any(c["_selected"] for c in bd))

    def test_meme_immeuble_retenu_malgre_la_surface(self):
        from moteur_app import selection as S
        maintenant = time.time() * 1000
        recente = dt.date.fromtimestamp(time.time() - 90 * 86400).isoformat()
        v = lambda adr, s, p, d: {"l_adresse": adr, "sbati": s, "valeurfonc": p, "_distanceM": d,
                                  "datemut": recente, "codtypbien": "121"}
        imm = [v("IMP SAINT SEBASTIEN", 50, 499800, 25), v("IMP SAINT SEBASTIEN", 19, 167910, 25)]
        voie = v("IMP SAINT SEBASTIEN", 72, 720000, 60)
        autres = [v("BD RICHARD LENOIR", 75, 800000 + k * 10000, 62 + k) for k in range(20)]
        tout = autres + [voie] + imm
        S.filtrer(tout, 75.2, {"expBienType": "appartement"}, None, maintenant,
                  label="8 Impasse Saint-Sébastien 75011 Paris")
        self.assertTrue(all(c["_selected"] for c in imm))
        self.assertTrue(voie["_selected"])
        self.assertEqual(sum(1 for c in tout if c["_selected"]), S.F["maxKeep"])
