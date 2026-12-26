"""Protections du serveur et lecture des GPU. Ne démarre ni n'arrête aucune app."""
import http.client, json, os, socket, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mesures
import settinger


class Serveur(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            cls.port = s.getsockname()[1]
        cls.tmp = tempfile.TemporaryDirectory()
        cls.config = Path(cls.tmp.name) / "config.json"
        env = {**os.environ, "SETTINGER_PORT": str(cls.port), "SETTINGER_CONFIG": str(cls.config),
               "SETTINGER_PREFIX": "settinger-test-"}
        cls.server = subprocess.Popen([sys.executable, "-B", str(ROOT / "settinger.py")], env=env, stdout=subprocess.DEVNULL)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", cls.port), 1).close()
                return
            except OSError:
                time.sleep(0.2)
        cls.tearDownClass()
        raise RuntimeError("le serveur ne démarre pas")

    @classmethod
    def tearDownClass(cls):
        cls.server.kill()
        cls.server.wait()
        cls.tmp.cleanup()

    def ask(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        c.request(method, path, json.dumps(body) if body is not None else None, headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_page(self):
        code, data = self.ask("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b"Settinger", data)

    def test_autre_hote_refuse(self):
        self.assertEqual(self.ask("GET", "/", Host="exemple.com")[0], 403)

    def test_action_sans_entete_refusee(self):
        self.assertEqual(self.ask("POST", "/api/app/save", {})[0], 403)

    def test_action_depuis_un_autre_site_refusee(self):
        self.assertEqual(self.ask("POST", "/api/app/save", {}, X_Settinger="1", Origin="https://exemple.com")[0], 403)

    def test_fichiers_hors_interface_introuvables(self):
        self.assertEqual(self.ask("GET", "/../settinger.py")[0], 404)

    def test_service_hors_liste_refuse(self):
        self.assertEqual(self.ask("POST", "/api/service", {"name": "ssh", "action": "stop"}, X_Settinger="1")[0], 400)

    def test_ajout_d_une_app(self):
        app = {"name": "essai", "cwd": self.tmp.name, "cmd": "true", "port": 70000}
        self.assertEqual(self.ask("POST", "/api/app/save", app, X_Settinger="1")[0], 400)
        self.assertEqual(self.ask("POST", "/api/app/save", {**app, "port": 3000}, X_Settinger="1")[0], 200)
        self.assertEqual(json.loads(self.config.read_text())["apps"][0]["name"], "essai")


    def test_categories(self):
        def ask(url, **d):
            return self.ask("POST", url, d, X_Settinger="1")[0]
        self.assertEqual(ask("/api/app/save", name="rangée", cwd=self.tmp.name, cmd="true", category="  Perso  "), 200)
        app = next(a for a in json.loads(self.config.read_text())["apps"] if a["name"] == "rangée")
        self.assertEqual(app["category"], "Perso")
        self.assertEqual(ask("/api/category", action="order", names=["Perso", "Autre"]), 200)
        self.assertEqual(ask("/api/category", action="rename", **{"from": "Perso"}, name="Client"), 200)
        cfg = json.loads(self.config.read_text())
        self.assertEqual(cfg["categories"], ["Client", "Autre"])
        self.assertEqual(next(a for a in cfg["apps"] if a["id"] == app["id"])["category"], "Client")
        self.assertEqual(ask("/api/category", action="move", id=app["id"], name=""), 200)
        self.assertIsNone(next(a for a in json.loads(self.config.read_text())["apps"] if a["id"] == app["id"])["category"])
        self.assertEqual(ask("/api/category", action="rename", **{"from": "x"}, name=" "), 400)
        self.assertEqual(ask("/api/category", action="move", id="absente", name="x"), 400)


class Categorie(unittest.TestCase):
    def test_automatique(self):
        base = settinger.HOME / "Documents/GitHub"
        for cwd, attendu in ((base / "Client/projet/api", "Client"), (base / "Client/projet", "Client"),
                             (base / "projet", "GitHub"), (Path("/srv/sites/blog"), "sites")):
            self.assertEqual(settinger.group_of({"cwd": str(cwd)}), attendu)

    def test_choisie(self):
        self.assertEqual(settinger.group_of({"cwd": "/srv/x", "category": "Perso"}), "Perso")


class Services(unittest.TestCase):
    def test_port_seulement_s_il_est_ouvert(self):
        self.assertEqual(settinger.service_port("mysql.service", {3306: {}}), {"port": 3306, "web": False})
        self.assertEqual(settinger.service_port("apache2.service", {3306: {}}), {"port": None, "web": True})
        self.assertEqual(settinger.service_port("docker.service", {}), {"port": None, "web": False})


class Gpu(unittest.TestCase):
    CARTES = "0, 00000000:01:00.0, 42\n1, 00000000:02:00.0, [N/A]\n"
    PMON = ("# gpu         pid   type     sm    mem    enc    dec    command\n"
            "# Idx           #    C/G      %      %      %      %    name\n"
            "    0       1234     C     40     10      -     55    python3\n"
            "    1          -     -      -      -      -      -    -\n")

    def test_moteur_le_plus_occupe(self):
        self.assertEqual(mesures.par_carte({("a", "render"): 40, ("a", "video"): 10, ("b", "render"): 70}), {"a": 40, "b": 70})

    def test_nvidia(self):
        with mock.patch.object(mesures, "_smi", side_effect=[self.CARTES, self.PMON]):
            self.assertEqual(mesures.nvidia(), ({"0000:01:00.0": 42}, {1234: {"0000:01:00.0": 55}}))

    def test_nvidia_sans_detail_par_programme(self):
        with mock.patch.object(mesures, "_smi", side_effect=[self.CARTES, None]):
            self.assertEqual(mesures.nvidia(), ({"0000:01:00.0": 42}, None))


if __name__ == "__main__":
    unittest.main()
