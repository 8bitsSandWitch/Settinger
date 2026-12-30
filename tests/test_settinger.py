"""Protections du serveur et lecture des GPU. Ne démarre ni n'arrête aucune app."""
import http.client, http.server, json, os, socket, ssl, subprocess, sys, tempfile, threading, time, unittest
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


class Tunnel(unittest.TestCase):
    APP = {"id": "t", "cwd": str(Path.home()), "cmd": "exec ssh", "port": 5433, "tunnel": {"alias": "a", "host": "localhost", "remote": 5432}}

    def test_ne_prend_pas_un_autre_programme(self):
        me = os.getpid()
        procs = {me: {"ppid": 1, "cwd": str(Path.home()), "argv": ["x"], "cgroup": ""}}
        self.assertEqual(settinger.external(self.APP, {5433: {"pids": {me}}}, procs), set())
        self.assertIsNone(settinger.manager(self.APP))
        self.assertEqual(settinger.group_of(self.APP), "Tunnels SSH")

    def test_explication_lue_une_fois(self):
        text = "Started a.\nPermission denied\nx\nStarted b.\nHost key verification failed.\n"
        with mock.patch.object(settinger, "logs", return_value={"text": text}) as logs, mock.patch.object(settinger, "reasons", {}):
            for _ in range(3):
                info = settinger.tunnel_info(self.APP, "failed")
            self.assertEqual(logs.call_count, 1)
            self.assertIn("jamais vu", info["why"])
            self.assertFalse(info["web"])
            self.assertIsNone(settinger.tunnel_info(self.APP, "running")["why"])


class TunnelInverse(unittest.TestCase):
    APP = {"id": "t", "cwd": str(Path.home()), "port": None, "tunnel": {"alias": "a", "host": "localhost", "remote": 3306, "reverse": True, "local": 3000}}

    def test_info(self):
        info = settinger.tunnel_info(self.APP, "running", {3000: {}})
        self.assertEqual((info["web"], info["explore"], info["why"]), (False, False, None))
        self.assertIn("port 3000", settinger.tunnel_info(self.APP, "running", {})["why"])
        self.assertIsNone(settinger.tunnel_info(self.APP, "stopped", {})["why"])

    def test_app_visee(self):
        t = {**self.APP["tunnel"], "app": "b"}
        app = {"id": "b", "name": "B", "cwd": "/tmp", "port": 3000}
        self.assertEqual(settinger.shared_app(t, [app]), app)
        for bad, apps in (({}, []), ({"local": settinger.PORT}, [app]), ({}, [{**app, "tunnel": {"alias": "a"}}]), ({}, [{**app, "cwd": str(settinger.ICI / "ui")}])):
            with self.subTest(bad=bad, apps=apps), self.assertRaises(settinger.Erreur):
                settinger.shared_app({**t, **bad}, apps)

    def test_ecoute_d_un_autre_compte(self):
        out = 'LISTEN 0 5 127.0.0.1:3000 0.0.0.0:* users:(("a",pid=7,fd=3))\nLISTEN 0 5 [::1]:3000 [::]:*\nLISTEN 0 5 [::1]:3001 [::]:* users:(("a",pid=7,fd=4))\n'
        with mock.patch.object(settinger, "run", return_value=mock.Mock(stdout=out)):
            p = settinger.listeners()
        self.assertEqual([(p[n]["hidden"], p[n]["v4"]) for n in (3000, 3001)], [(True, True), (False, False)])

    def test_programme_qui_repond_vraiment(self):
        app = {"id": "b", "name": "B"}
        mine = {"cwd": "/tmp", "argv": ["python3", "-m", "http.server"], "cgroup": settinger.unit("b")}
        ports = {3000: {"pids": {1}, "hidden": False}}
        settinger.check_target(app, 3000, ports, {1: mine})
        for p, procs in (({}, {1: mine}), (ports, {}), (ports, {1: {**mine, "cgroup": settinger.unit("autre")}}),  # rien, autre compte, autre app
                         (ports, {1: {**mine, "cwd": str(settinger.ICI / "ui")}}), (ports, {1: {**mine, "argv": ["python3", str(settinger.ICI / "settinger.py")]}}),
                         (ports, {1: {**mine, "cwd": str(settinger.ICI.parent), "argv": ["python3", f"{settinger.ICI.name}/settinger.py"]}}),
                         (ports, {1: {**mine, "argv": ["vite", f"--config={settinger.ICI}/ui/vite.config.ts"]}}),
                         ({3000: {"pids": {1}, "hidden": True}}, {1: mine}),  # un autre compte écoute aussi
                         (ports, {1: mine, 2: {**mine, "cwd": str(settinger.ICI)}})):
            with self.subTest(procs), self.assertRaises(settinger.Erreur):
                settinger.check_target(app, 3000, p, procs)


class Services(unittest.TestCase):
    def test_port_seulement_s_il_est_ouvert(self):
        with mock.patch.object(settinger, "scheme", return_value="http"):
            self.assertEqual(settinger.service_port("mysql.service", {3306: {}}), {"port": 3306, "web": False, "scheme": ""})
            self.assertEqual(settinger.service_port("apache2.service", {80: {}}), {"port": 80, "web": True, "scheme": "http"})
        self.assertEqual(settinger.service_port("apache2.service", {3306: {}}), {"port": None, "web": True, "scheme": ""})
        self.assertEqual(settinger.service_port("docker.service", {}), {"port": None, "web": False, "scheme": ""})


class Adresses(unittest.TestCase):
    def serve(self, tls):
        server = http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
        server.handle_error = lambda *a: None
        if tls:
            with tempfile.TemporaryDirectory() as d:
                subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "1", "-subj", "/CN=localhost",
                                "-keyout", f"{d}/k", "-out", f"{d}/c"], check=True, capture_output=True)
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.load_cert_chain(f"{d}/c", f"{d}/k")
            server.socket = ctx.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_port

    def test_http_https_ou_rien(self):
        with mock.patch.object(http.server.BaseHTTPRequestHandler, "log_message"):
            self.assertEqual(settinger.probe(self.serve(False)), "http")
            self.assertEqual(settinger.probe(self.serve(True)), "https")
        with socket.socket() as s:  # réservé, mais personne n'écoute
            s.bind(("127.0.0.1", 0))
            self.assertEqual(settinger.probe(s.getsockname()[1]), "")

    def test_un_seul_essai_par_programme(self):
        with mock.patch.object(settinger, "schemes", {}), mock.patch.object(settinger, "probe", return_value="https") as probe:
            for pids in ({1}, {1}, {2}):
                settinger.scheme(9, {9: {"pids": pids}})
                time.sleep(0.05)
            self.assertEqual(probe.call_count, 2)
            self.assertEqual(settinger.scheme(9, {9: {"pids": {2}}}), "https")


class Commandes(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = Path(t.name).resolve()
        p = mock.patch.multiple(settinger, create=True, HOME=self.home, LOGIN_PATH="/usr/bin:/bin")
        p.start()
        self.addCleanup(p.stop)

    def tool(self, version, name):
        f = self.home / f".nvm/versions/node/{version}/bin/{name}"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("#!/bin/sh\n")
        f.chmod(0o755)
        return str(f.parent)

    def check(self, cmd):
        settinger.check_command({"cwd": str(self.home), "cmd": cmd})

    def test_outil_d_une_autre_version_de_node(self):
        old, new, last = self.tool("v9.1.0", "pnpm"), self.tool("v24.14.1", "pnpm"), self.tool("v24.23.0", "node")
        with mock.patch.object(settinger.subprocess, "run", return_value=mock.Mock(stdout=f"\n@@{last}:/usr/bin@@\n")):
            self.assertEqual(settinger.login_path(), f"{last}:/usr/bin:{new}:{old}")

    def test_commande_absente(self):
        with self.assertRaisesRegex(settinger.Erreur, "npm install -g pnpm"):
            self.check("pnpm run dev")
        with self.assertRaisesRegex(settinger.Erreur, "introuvable"):
            self.check("PORT=3 ./absent.sh")

    def test_projet_absent(self):
        with mock.patch.object(settinger, "LOGIN_PATH", self.tool("v1.0.0", "pnpm") + ":/usr/bin:/bin"):
            with self.assertRaisesRegex(settinger.Erreur, "package.json"):
                self.check("pnpm run dev")
            (self.home / "package.json").write_text("{}")
            self.check("pnpm run dev")

    def test_commandes_acceptees(self):
        (self.home / "start.sh").write_text("#!/bin/sh\n")
        (self.home / "start.sh").chmod(0o755)
        for cmd in ("./start.sh", "cd . && ls", "A=1 B=2 bash x.sh", "(ls)", "$HOME/x", "~/x", "source x"):
            with self.subTest(cmd):
                self.check(cmd)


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
