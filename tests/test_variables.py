"""Comparaison des fichiers .env, sur des projets inventés."""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import acces, settinger, variables


class Env(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name).resolve() / "app"
        self.d.mkdir()

    def put(self, name, text):
        (self.d / name).write_text(text)
        return self.d / name

    def test_lecture(self):
        f = self.put(".env", "\ufeff# titre\nA=1\r\nexport B = deux # note\nC=\"x # y\"\nD='l1\nFAUX=1\nl3'\nE=\nF=a#b\nG=# vide\npas une variable\nH=\"non fermé\nI=fin")
        self.assertEqual(variables.lire(f), {"A": "1", "B": "deux", "C": "x # y", "D": "l1\nFAUX=1\nl3", "E": "", "F": "a#b", "G": "", "H": '"non fermé', "I": "fin"})

    def test_etats_sans_aucune_valeur(self):
        self.put(".env", "URL=meme\nSECRET=motdepasse\nVIDE=\nPLUS=1\n")
        self.put(".env.example", "URL=meme\nSECRET=a-remplir\nVIDE=\nABSENTE=x\n")
        found = variables.dossiers([self.d.parent])
        rows = variables.detail(found, str(self.d), ".env", ".env.example")["rows"]
        self.assertEqual({r["key"]: r["state"] for r in rows}, {"URL": "same", "SECRET": "different", "VIDE": "empty", "ABSENTE": "missing", "PLUS": "extra"})
        said = json.dumps([rows, variables.resume(str(self.d), found[str(self.d)])])
        for secret in ("motdepasse", "a-remplir", "meme"):
            self.assertNotIn(secret, said)

    def test_modele(self):
        names = [".env", ".env.local", ".env.example", ".env.local.exemple", ".env.production"]
        self.assertEqual([variables.modele_de(n, names) for n in (".env", ".env.local", ".env.production")], [".env.example", ".env.local.exemple", ".env.example"])
        self.assertIsNone(variables.modele_de(".env", [".env", ".env.local"]))

    def test_fichier_hors_liste_refuse(self):
        self.put(".env", "A=1")
        self.put("secret.txt", "B=1")
        found = variables.dossiers([self.d.parent])
        for folder, a, b in ((str(self.d), "secret.txt", ".env"), (str(self.d), ".env", "../x"), ("/etc", ".env", ".env")):
            with self.assertRaises(acces.Refus):
                variables.detail(found, folder, a, b)

    def test_env_suivi_par_git(self):
        self.put(".env", "A=1")
        self.put(".env.local", "A=1")
        subprocess.run(["git", "init", "-q", self.d], check=True)
        subprocess.run(["git", "-C", self.d, "add", ".env"], check=True)
        r = variables.resume(str(self.d), [".env", ".env.local"])
        self.assertEqual([f["tracked"] for f in r["files"]], [True, False])

    def test_fiche_d_une_app(self):
        """Le dossier de l'app est lu même hors des dossiers analysés, et lui seul."""
        self.put(".env", "A=1")
        cfg = {"apps": [{"cwd": str(self.d)}, {"cwd": "/etc", "tunnel": {}}], "scan_roots": [str(self.d / "ailleurs")]}
        with mock.patch.object(settinger, "load", return_value=cfg):
            self.assertEqual([p["path"] for p in settinger.env_status({"path": [str(self.d)]})["projects"]], [str(self.d)])
            self.assertEqual(settinger.env_status({"path": ["/etc"]})["projects"], [])


if __name__ == "__main__":
    unittest.main()
