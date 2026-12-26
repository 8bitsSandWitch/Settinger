"""Détection, poids, nettoyage et ordre de démarrage, sur des projets jetables."""
import os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import projets
import settinger


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve()

    def put(self, name, text=""):
        f = self.root / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
        return f


class Recherche(Base):
    def test_projets_et_dossiers(self):
        self.put("web/package.json", "{}")
        self.put("web/node_modules/x/package.json", "{}")
        self.put("web/src/build/garder.txt")
        self.put("api/.venv/pyvenv.cfg")
        self.put("mobile/pubspec.yaml")
        self.put("mobile/build/app.apk", "x")
        self.put("mobile/android/build.gradle")
        self.put("mobile/android/.gradle/x")
        (self.root / "lien").symlink_to(self.root / "web")
        r = projets.chercher([self.root])
        names = {str(Path(f).relative_to(self.root)): sorted(Path(a).name for a in p["artifacts"]) for f, p in r.items()}
        self.assertEqual(names, {"web": ["node_modules"], "api": [".venv"], "mobile": [".gradle", "build"]})

    def test_poids_et_liens(self):
        a = self.put("magasin/f", "x" * 100_000)
        (self.root / "nm").mkdir()
        os.link(a, self.root / "nm/partage")
        self.put("nm/seul", "x" * 50_000)
        total, rendu = projets.poids(self.root / "nm")
        self.assertGreater(total, 150_000)
        self.assertLess(rendu, 100_000)  # le fichier partagé reste sur le disque


class Recreable(Base):
    def test_sans_liste_de_packages(self):
        self.put("p/.venv/pyvenv.cfg")
        self.assertIn("requirements", projets.recreable(self.root / "p/.venv"))
        self.put("p/requirements.txt", "idna")
        self.assertIsNone(projets.recreable(self.root / "p/.venv"))

    def test_dossier_ordinaire_et_lien(self):
        self.put("p/node_modules/x")
        self.assertIsNotNone(projets.recreable(self.root / "p/node_modules"))  # pas de package.json
        self.put("p/package.json", "{}")
        self.put("p/src/x")
        self.assertIsNotNone(projets.recreable(self.root / "p/src"))
        (self.root / "q").mkdir()
        self.put("q/package.json", "{}")
        (self.root / "q/node_modules").symlink_to(self.root / "p/src")
        self.assertIsNotNone(projets.recreable(self.root / "q/node_modules"))

    def test_enregistre_dans_git(self):
        self.put("p/package.json", "{}")
        self.put("p/node_modules/x", "1")
        subprocess.run(["git", "init", "-q", self.root / "p"], check=True)
        self.assertIsNone(projets.recreable(self.root / "p/node_modules"))
        subprocess.run(["git", "-C", self.root / "p", "add", "-f", "node_modules"], check=True)
        self.assertIn("git", projets.recreable(self.root / "p/node_modules"))


class DepotPiege(Base):
    """Lire un dépôt ne doit jamais lancer un programme choisi par ce dépôt."""
    def setUp(self):
        super().setUp()
        self.repo, self.trace = self.root / "p", self.root / "trace"
        self.put("p/package.json", "{}")
        self.put("p/node_modules/x", "1")
        self.put("p/a.txt", "1")
        self.git("init", "-q", "-b", "main")
        self.git("add", "a.txt")

    def git(self, *args):
        subprocess.run(["git", "-C", self.repo, *args], check=True)

    def test_depot_normal(self):
        self.assertEqual(projets.etat_git(self.repo)["branch"], "main")

    def test_fsmonitor(self):
        self.git("config", "core.fsmonitor", f"touch {self.trace};:")
        self.assertIsNotNone(projets.etat_git(self.repo))
        projets.recreable(self.repo / "node_modules")
        self.assertFalse(self.trace.exists())

    def test_filtre(self):
        for key in ("clean", "process"):
            with self.subTest(key):
                self.git("config", f"filter.x.{key}", f"touch {self.trace}; cat")
                self.put("p/.gitattributes", "* filter=x")
                self.put("p/a.txt", "22")
                self.assertIsNone(projets.etat_git(self.repo))
                self.assertFalse(self.trace.exists())
                self.git("config", "--unset", f"filter.x.{key}")

    def test_extension_lfs(self):
        self.git("config", "lfs.extension.x.clean", f"touch {self.trace}; cat")
        self.assertIsNone(projets.etat_git(self.repo))

    def test_reglages_courants_acceptes(self):
        for k, v in (("remote.origin.url", "https://exemple.com/a.git"), ("branch.main.remote", "origin"),
                     ("user.email", "a@exemple.com"), ("lfs.repositoryformatversion", "0")):
            self.git("config", k, v)
        self.assertIsNotNone(projets.etat_git(self.repo))

    def test_hook(self):
        for hook in (".git/hooks/post-index-change", "autres/post-index-change"):
            self.put(f"p/{hook}", f"#!/bin/sh\ntouch {self.trace}\n").chmod(0o755)
        for path in (".git/hooks", "autres"):
            self.git("config", "core.hookspath", path)
            os.utime(self.repo / "a.txt", (1, 1))  # l'index est à rafraîchir
            self.assertIsNotNone(projets.etat_git(self.repo))
            self.assertFalse(self.trace.exists())
        subprocess.run(["git", "-C", self.repo, "status"], check=True, capture_output=True)
        self.assertTrue(self.trace.exists())  # le piège fonctionne avec un git ordinaire

    def test_clone_partiel(self):
        """Il manque un objet au dépôt : git irait le chercher avec le programme choisi par le dépôt."""
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
        tree = subprocess.run(["git", "-C", self.repo, "rev-parse", "HEAD^{tree}"], capture_output=True, text=True, check=True).stdout.strip()
        (self.repo / ".git/objects" / tree[:2] / tree[2:]).unlink()
        for k, v in (("core.repositoryformatversion", "1"), ("extensions.partialclone", "origin"), ("remote.origin.promisor", "true"),
                     ("remote.origin.url", str(self.root)), ("remote.origin.uploadpack", f"touch {self.trace};")):
            self.git("config", k, v)
        self.assertIsNone(projets.etat_git(self.repo))
        projets.git(self.repo, "status")  # même sans le contrôle des réglages, rien n'est lancé
        projets.recreable(self.repo / "node_modules")
        self.assertFalse(self.trace.exists())

class Nettoyage(Base):
    def setUp(self):
        super().setUp()
        self.put("p/package.json", "{}")
        self.put("p/node_modules/x", "1")
        self.nm = str(self.root / "p/node_modules")
        projects = {str(self.root / "p"): {"kinds": ["node"], "artifacts": [{"path": self.nm}], "modified": 0}}
        for m in (mock.patch.dict(settinger.disk, projects=projects), mock.patch.object(settinger, "begin")):
            m.start()
            self.addCleanup(m.stop)

    def test_chemin_inconnu_refuse(self):
        for paths in ([], [str(self.root / "p")], [self.nm + "/.."], [self.nm, "/etc"]):
            with self.assertRaises(settinger.Erreur):
                settinger.clean(paths)
        settinger.begin.assert_not_called()

    def test_projet_utilise_refuse(self):
        p = subprocess.Popen(["sleep", "30"], cwd=self.root / "p")
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        with self.assertRaisesRegex(settinger.Erreur, "sleep"):
            settinger.clean([self.nm])

    def test_supprime(self):
        settinger.clean([self.nm])
        settinger.begin.call_args.args[2][0]()
        self.assertFalse(Path(self.nm).exists())
        self.assertTrue((self.root / "p/package.json").exists())


class Detection(Base):
    def first(self):
        c = projets.detecter(self.root)
        return c and (c[0]["cmd"], c[0]["port"])

    def test_vite(self):
        self.put("package.json", '{"scripts":{"dev":"vite"},"devDependencies":{"vite":"8"}}')
        self.put("pnpm-lock.yaml")
        self.assertEqual(self.first(), ("pnpm run dev", 5173))
        self.put("vite.config.ts", "server: { port: 8081 }")
        self.assertEqual(self.first(), ("pnpm run dev", 8081))

    def test_port_dans_le_script(self):
        self.put("package.json", '{"scripts":{"dev":"next dev -p 8083"},"dependencies":{"next":"16"}}')
        self.assertEqual(self.first(), ("npm run dev", 8083))

    def test_fastapi(self):
        self.put("main.py", "from fastapi import FastAPI\napi = FastAPI(title='x')\n")
        self.put(".venv/pyvenv.cfg")
        self.assertEqual(self.first(), (".venv/bin/python -m uvicorn main:api --reload --port 8000", 8000))

    def test_fichiers_abimes(self):
        self.put("package.json", '{"scripts": [1], "dependencies": 3')
        self.assertEqual(projets.detecter(self.root), [])
        self.put("package.json", '{"scripts": [1], "dependencies": 3}')
        self.assertEqual(projets.detecter(self.root), [])
        self.assertEqual(projets.packages_node(self.root), [])


class Packages(Base):
    def test_flutter(self):
        self.put("app/pubspec.yaml", "name: a\ndependencies:\n  flutter:\n    sdk: flutter\n  http: ^1.2.0  # réseau\ndev_dependencies:\n  lints: ^3.0.0\n")
        self.put("app/pubspec.lock", 'packages:\n  http:\n    dependency: "direct main"\n    version: "1.2.1"\n  path:\n    dependency: transitive\n    version: "1.9.0"\n')
        self.put("cache/hosted/pub.dev/http-1.2.1/lib.dart", "x" * 9000)
        with mock.patch.dict(os.environ, PUB_CACHE=str(self.root / "cache")):
            r = {p["name"]: p for p in projets.packages_flutter(self.root / "app")}
        self.assertEqual((r["http"]["version"], r["http"]["direct"], r["http"]["size"] >= 9000), ("1.2.1", True, True))
        self.assertTrue(r["lints"]["dev"])
        self.assertFalse(r["path"]["direct"])

    def test_noms_refuses(self):
        for n in ("-g", "a b", "../x", "x;ls", "--registry=x", ""):
            self.assertIsNone(settinger.NOM_NODE.fullmatch(n), n)
            self.assertIsNone(settinger.NOM_DART.fullmatch(n), n)
        for n in ("zod", "@types/node", "zod@4", "@scope/a@^1.2.0"):
            self.assertIsNotNone(settinger.NOM_NODE.fullmatch(n), n)


class Ordre(unittest.TestCase):
    APPS = {"front": {"needs": ["app:api"]}, "api": {"needs": ["service:mysql", "app:auth"]}, "auth": {"needs": []}}

    def test_besoins_d_abord(self):
        self.assertEqual(settinger.in_order(["front", "auth"], self.APPS), ["service:mysql", "app:auth", "app:api", "app:front"])

    def test_boucle_refusee(self):
        cfg = {"services": ["mysql"], "apps": [{"id": k, **v} for k, v in self.APPS.items()]}
        with self.assertRaises(settinger.Erreur):
            settinger.check_needs({"id": "auth"}, ["app:front"], cfg)
        self.assertEqual(settinger.check_needs({"id": "neuve"}, ["app:front", "service:inconnu", "app:absente"], cfg), ["app:front"])


if __name__ == "__main__":
    unittest.main()
