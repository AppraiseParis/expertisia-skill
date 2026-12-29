import datetime as dt
import json
import os
import sys
import tempfile
import unittest

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.environ.get("IMMO_SCRIPTS", os.path.join(ICI, ".."))
sys.path.insert(0, SCRIPTS)

from immo_commun import maj as M  # noqa: E402

SKILL = os.path.dirname(os.path.abspath(SCRIPTS))
RACINE = os.path.dirname(SKILL)


def faux_skill(base, version="1.0.0\n2026-01-01\n", nom="expertisia"):
    d = os.path.join(base, nom)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "SKILL.md"), "w") as f:
        f.write(f"---\nname: {nom}\ndescription: x\n---\n")
    with open(os.path.join(d, "VERSION"), "w") as f:
        f.write(version)
    return d


class TestVersionDuDepot(unittest.TestCase):
    def test_version_egale_plugin_json(self):
        v, d = M.version_locale(SKILL)
        self.assertTrue(M._tuple(v), "VERSION absent ou illisible")
        self.assertIsNotNone(d, "deuxième ligne de VERSION : date AAAA-MM-JJ")
        p = os.path.join(RACINE, ".claude-plugin", "plugin.json")
        if os.path.exists(p):
            with open(p) as f:
                self.assertEqual(json.load(f)["version"], v,
                                 "plugin.json et VERSION doivent porter le même numéro")

    def test_consigne_dans_skill_md(self):
        with open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8") as f:
            self.assertIn("immo_commun/maj.py", f.read())


class TestMessage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = {}

    def test_a_jour_rien(self):
        d = faux_skill(self.tmp, "1.2.0\n2026-12-01\n")
        self.assertEqual(M.message(d, {"version": "1.2.0", "url": "u", "zip": None}, environ=self.env), "")

    def test_plus_recente_zip(self):
        d = faux_skill(self.tmp)
        t = M.message(d, {"version": "1.1.0", "url": "https://r", "zip": "https://z.zip"}, environ=self.env)
        self.assertIn("Mise à jour disponible : expertisia 1.1.0", t)
        self.assertIn("https://z.zip", t)
        self.assertIn("réimportez", t)

    def test_comparaison_numerique(self):
        self.assertTrue(M.plus_recente("1.10.0", "1.9.3"))
        self.assertFalse(M.plus_recente("v1.0.0", "1.0.0"))
        self.assertFalse(M.plus_recente("abc", "1.0.0"))

    def test_hors_ligne_copie_recente_silence(self):
        d = faux_skill(self.tmp, "1.0.0\n2026-12-01\n")
        self.assertEqual(M.message(d, None, aujourdhui=dt.date(2026, 12, 20), sonder=False, environ=self.env), "")

    def test_hors_ligne_vieille_copie_lien(self):
        d = faux_skill(self.tmp, "1.0.0\n2026-01-01\n")
        t = M.message(d, None, aujourdhui=dt.date(2026, 12, 20), sonder=False, environ=self.env)
        self.assertIn("releases/latest", t)

    def test_coupure(self):
        d = faux_skill(self.tmp)
        self.assertEqual(M.message(d, {"version": "9.0.0"}, environ={"IMMO_SKILLS_SANS_MAJ": "1"}), "")

    def test_modes(self):
        p = faux_skill(os.path.join(self.tmp, ".claude", "plugins", "cache", "x"))
        self.assertEqual(M.mode_installation(p, {}), "plugin")
        p = faux_skill(os.path.join(self.tmp, ".claude", "plugins", "synced", "x"))
        self.assertEqual(M.mode_installation(p, {}), "plugin-claude")
        q = os.path.join(self.tmp, "ailleurs")
        os.makedirs(os.path.join(q, ".claude-plugin"))
        open(os.path.join(q, ".claude-plugin", "plugin.json"), "w").close()
        self.assertEqual(M.mode_installation(faux_skill(q), {}), "plugin-claude")
        s = faux_skill(os.path.join(self.tmp, "skills"))
        self.assertEqual(M.mode_installation(s, {"IMMO_SKILLS_DIR": os.path.join(self.tmp, "skills")}), "installeur")
        g = os.path.join(self.tmp, "depot")
        os.makedirs(os.path.join(g, ".git"))
        self.assertEqual(M.mode_installation(faux_skill(g), {}), "git")
        self.assertEqual(M.mode_installation(faux_skill(os.path.join(self.tmp, "zip")), {}), "zip")

    def test_commandes(self):
        self.assertIn("claude plugin update avm@immo-skills", M.commande_maj("avm", "plugin", None, "r"))
        self.assertIn("Check for updates", M.commande_maj("avm", "plugin-claude", None, "r"))
        self.assertIn("bash -s -- avm", M.commande_maj("avm", "installeur", None, "r", windows=False))
        self.assertIn("installer.ps1", M.commande_maj("avm", "installeur", None, "r", windows=True))


if __name__ == "__main__":
    unittest.main()
