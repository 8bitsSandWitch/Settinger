"""Explorer : téléchargement vérifié et accès réservé au bouton de Settinger."""
import http.client, json, os, shutil, socket, stat, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bases
from acces import Refus


class Telechargement(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)

    def test_fichier_modifie_refuse(self):
        with mock.patch.object(bases, "DOSSIER", self.d), mock.patch.object(bases.urllib.request, "urlopen") as o:
            o.return_value.__enter__.return_value.read.return_value = b"<?php piege();"
            with self.assertRaisesRegex(Refus, "pas celui attendu"):
                bases.telecharger()
        self.assertEqual(list(self.d.iterdir()), [])

    def test_reglages_prives(self):
        bases.ecrire(self.d / "x.json", {"cle": "a"})
        self.assertEqual(stat.S_IMODE((self.d / "x.json").stat().st_mode), 0o600)


@unittest.skipUnless(shutil.which("php"), "PHP absent")
class Acces(unittest.TestCase):
    def test_reserve_au_bouton(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "adminer.php").write_text("<?php namespace Adminer; class Adminer {} header(\"Content-Security-Policy: connect-src 'self' https://www.adminer.org\"); echo 'BASE ' . $_GET['pgsql'];")
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            host = f"settinger.localhost:{port}"
            (t / "r.json").write_text(json.dumps({"hote": host, "cle": "CLE"}))
            (t / "r.ticket").write_text(json.dumps("TICKET"))
            env = {**os.environ, "SETTINGER_BASES": str(t / "r.json"), "SETTINGER_ADMINER": str(t / "adminer.php")}
            p = subprocess.Popen(["php", "-S", f"127.0.0.1:{port}", str(bases.ICI / "bases.php")], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                for _ in range(50):
                    if bases.repond("127.0.0.1", port):
                        break
                    time.sleep(0.1)

                def get(path, **heads):
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    c.request("GET", path, headers={"Host": host, **heads})
                    r = c.getresponse()
                    return r.status, dict(r.getheaders()), r.read().decode()

                self.assertEqual(get("/?pgsql=x")[0], 403)
                self.assertEqual(get("/?pgsql=x&ticket=faux")[0], 403)
                self.assertEqual(get("/?pgsql=x&ticket[]=TICKET")[0], 403)
                self.assertEqual(get("/?pgsql=x&ticket=TICKET", Host="site-piege.example")[0], 403)
                self.assertEqual(get("/?pgsql=x&cle=CLE")[0], 403)
                code, heads, _ = get("/?pgsql=x&ticket=TICKET")
                self.assertEqual((code, heads["Location"]), (303, "/?pgsql=x"))
                self.assertIn("HttpOnly", heads["Set-Cookie"])
                self.assertEqual(get("/?pgsql=x&ticket=TICKET")[0], 403)  # déjà utilisé
                code, heads, body = get("/?pgsql=x", Cookie="settinger_bases=CLE")
                self.assertEqual((code, body), (200, "BASE x"))
                self.assertNotIn("adminer.org", heads["Content-Security-Policy"])
            finally:
                p.terminate()
                p.wait()


if __name__ == "__main__":
    unittest.main()
