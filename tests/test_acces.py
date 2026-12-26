"""Identités git, clés et serveurs SSH, dans un faux dossier personnel."""
import stat, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import acces

CONFIG = """# mes serveurs
Host github.com
  HostName github.com
  IdentityFile ~/.ssh/perso  # clé perso

# le client
Host github-client
    HostName github.com
    IdentityFile ~/.ssh/client
    ServerAliveInterval 30

Host a b
    HostName 10.0.0.1

Host *
    AddKeysToAgent yes
"""


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = Path(t.name).resolve()
        ssh = self.home / ".ssh"
        ssh.mkdir(mode=0o700)
        self.config = ssh / "config"
        self.config.write_text(CONFIG)
        p = mock.patch.multiple(acces, HOME=self.home, SSH=ssh, CONFIG=self.config, SAUVEGARDES=ssh / "settinger-sauvegardes")
        p.start()
        self.addCleanup(p.stop)

    def host(self, alias):
        return next((h for h in acces.serveurs(self.config.read_text()) if h["alias"] == alias), None)

    def save(self, **d):
        acces.enregistrer_serveur({"hostname": "10.0.0.9", **d})


class Serveurs(Base):
    def test_lecture(self):
        self.assertEqual([h["alias"] for h in acces.serveurs(CONFIG)], ["github.com", "github-client", "a", "b"])
        self.assertEqual(self.host("github.com")["identityfile"], "~/.ssh/perso")
        self.assertFalse(self.host("a")["editable"])

    def test_ajout_avant_le_reglage_general(self):
        self.save(alias="maison", user="moi", port="2222", identityfile="~/.ssh/perso")
        text = self.config.read_text()
        self.assertLess(text.index("Host maison"), text.index("Host *"))
        self.assertEqual(text.replace("Host maison\n    HostName 10.0.0.9\n    User moi\n    Port 2222\n    IdentityFile ~/.ssh/perso\n    IdentitiesOnly yes\n\n", ""), CONFIG)

    def test_modifier_ne_touche_que_ce_qui_change(self):
        self.save(old="github-client", alias="github-client", hostname="github.com", identityfile="~/.ssh/client", port="443")
        self.assertEqual(self.config.read_text(), CONFIG.replace("Host github-client\n", "Host github-client\n    Port 443\n"))
        self.save(old="github-client", alias="gh2", hostname="github.com", identityfile="~/.ssh/client")
        self.assertEqual(self.config.read_text(), CONFIG.replace("Host github-client", "Host gh2"))

    def test_retirer(self):
        acces.retirer_serveur("github-client")
        self.assertIsNone(self.host("github-client"))
        self.assertIn("ServerAliveInterval", CONFIG)
        self.assertNotIn("ServerAliveInterval", self.config.read_text())
        self.assertIsNotNone(self.host("a"))
        with self.assertRaises(acces.Refus):
            acces.retirer_serveur("a")

    def test_sauvegarde_et_droits(self):
        self.save(alias="x")
        copies = list(acces.SAUVEGARDES.iterdir())
        self.assertEqual([c.read_text() for c in copies], [CONFIG])
        for f in (copies[0], self.config):
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)

    def test_premier_serveur_sans_fichier(self):
        self.config.unlink()
        self.save(alias="x")
        self.assertEqual(self.config.read_text(), "Host x\n    HostName 10.0.0.9\n")

    def test_injection_refusee(self):
        for bad in ({"alias": "x\nProxyCommand touch /tmp/a"}, {"alias": "-oProxyCommand=x"}, {"alias": "*"}, {"alias": "x", "hostname": "a\n  ProxyCommand b"},
                    {"alias": "x", "hostname": "-x"}, {"alias": "x", "user": "a b"}, {"alias": "x", "port": "22\nX y"}, {"alias": "x", "port": "0"},
                    {"alias": "x", "identityfile": 'a"\nProxyCommand b'}, {"alias": "github.com"}):
            with self.subTest(bad), self.assertRaises(acces.Refus):
                self.save(**bad)
        self.assertEqual(self.config.read_text(), CONFIG)

    def test_config_refusee_par_ssh(self):
        self.config.write_text(CONFIG + "\nReglageInconnu oui\n")
        with self.assertRaisesRegex(acces.Refus, "rien n'a été changé"):
            self.save(alias="x")
        self.assertIsNone(self.host("x"))
        self.assertEqual([f.name for f in acces.SSH.iterdir()], ["config"])


class Cles(Base):
    def opens(self, name, phrase):
        return subprocess.run(["ssh-keygen", "-y", "-P", phrase, "-f", acces.SSH / name], capture_output=True).returncode == 0

    def test_creation_protegee(self):
        with mock.patch.dict("os.environ", DISPLAY=":0", SSH_ASKPASS="/bin/false"):
            acces.creer_cle({"name": "perso", "comment": "moi", "passphrase": "phrase secrète"})
        self.assertFalse(self.opens("perso", ""))
        self.assertTrue(self.opens("perso", "phrase secrète"))
        k = acces.cles(acces.serveurs(CONFIG))[0]
        self.assertEqual((k["name"], k["kind"], k["comment"], k["private"], k["exposed"], k["hosts"]), ("perso", "ED25519", "moi", True, False, ["github.com"]))
        said = subprocess.run(["ssh-keygen", "-lf", acces.SSH / "perso.pub"], capture_output=True, text=True).stdout
        self.assertIn(k["fingerprint"], said)
        self.assertNotIn("PRIVATE", str(k))

    def test_sans_phrase_et_doublon(self):
        acces.creer_cle({"name": "k"})
        self.assertTrue(self.opens("k", ""))
        before = (acces.SSH / "k").read_bytes()
        with self.assertRaises(acces.Refus):
            acces.creer_cle({"name": "k"})
        self.assertEqual((acces.SSH / "k").read_bytes(), before)

    def test_refus(self):
        for bad in ({"name": "../x"}, {"name": "config"}, {"name": "-x"}, {"name": "x.pub"}, {"name": "x", "passphrase": "court"}, {"name": "x", "comment": "a\nb"}):
            with self.subTest(bad), self.assertRaises(acces.Refus):
                acces.creer_cle(bad)

    def test_droits_trop_ouverts(self):
        acces.creer_cle({"name": "k"})
        (acces.SSH / "k").chmod(0o644)
        self.assertTrue(acces.cles([])[0]["exposed"])


class Identites(Base):
    PERSO = {"id": "p", "label": "Perso", "name": "Moi", "email": "moi@perso.fr", "host": "github.com", "owners": ["moi"]}
    CLIENT = {"id": "c", "label": "Client", "name": "Moi Pro", "email": "moi@client.fr", "host": "github-client", "owners": ["ClientSA"]}

    def repo(self, url, email="moi@perso.fr"):
        d = self.home / "GitHub/projet"
        subprocess.run(["git", "init", "-q", d], check=True)
        for k, v in (("user.email", email), ("user.name", "Moi"), ("remote.origin.url", url)):
            subprocess.run(["git", "-C", d, "config", k, v], check=True)
        return d

    def judge(self, d):
        return acces.juger(acces.lire_depot(d), [self.PERSO, self.CLIENT], acces.serveurs(CONFIG))

    def test_mauvais_compte_puis_correction(self):
        d = self.repo("git@github.com:clientsa/app.git")
        self.assertEqual(acces.depots([self.home / "GitHub"]), [str(d)])
        r = self.judge(d)
        self.assertEqual((r["identity"], r["expected"]), ("p", "c"))
        acces.appliquer(d, self.CLIENT, acces.serveurs(CONFIG))
        r = self.judge(d)
        self.assertEqual((r["identity"], r["warning"], r["name"]), ("c", None, "Moi Pro"))
        url = subprocess.run(["git", "-C", d, "config", "remote.origin.url"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(url, "git@github-client:clientsa/app.git")

    def test_bonne_adresse_mauvaise_cle(self):
        r = self.judge(self.repo("git@github.com:ClientSA/app.git", "moi@client.fr"))
        self.assertIn("mauvais compte", r["warning"])

    def test_autre_forge_inchangee(self):
        d = self.repo("git@gitlab.com:clientsa/app.git")
        acces.appliquer(d, self.CLIENT, acces.serveurs(CONFIG))
        self.assertEqual(acces.lire_depot(d)["remote"]["host"], "gitlab.com")

    def test_adresses(self):
        for url, wanted in (("git@github.com:a/b.git", ("github.com", "a/b", "a", True)), ("ssh://git@h.fr:2222/a/b.git", ("h.fr", "a/b", "a", True)),
                            ("https://jeton:secret@github.com/a/b", ("github.com", "a/b", "a", False)), ("https://github.com/a/b.git", ("github.com", "a/b", "a", False))):
            self.assertEqual(tuple(acces.adresse(url).values()), wanted)
            self.assertNotIn("secret", str(acces.adresse(url)))
        for url in ("", "/srv/depot.git", "file:///srv/x"):
            self.assertIsNone(acces.adresse(url))


class Connexion(Base):
    def ask(self, alias, code, said):
        with mock.patch.object(acces.subprocess, "run", return_value=mock.Mock(returncode=code, stdout="", stderr=said)) as run:
            return acces.tester(alias, acces.serveurs(CONFIG)), run.call_args.args[0]

    def test_reponses(self):
        r, cmd = self.ask("github-client", 1, "Hi ClientSA! You've successfully authenticated")
        self.assertEqual(r, {"ok": True, "text": "Connecté au compte ClientSA."})
        self.assertIn("StrictHostKeyChecking=yes", cmd)
        self.assertEqual(cmd[-1], "github-client")
        self.assertFalse(self.ask("a", 255, "Host key verification failed.")[0]["ok"])
        self.assertEqual(self.ask("a", 0, "")[1][-2:], ["a", "true"])

    def test_serveur_inconnu(self):
        for alias in ("ailleurs", "-oProxyCommand=x", "", None):
            with self.assertRaises(acces.Refus):
                acces.commande(alias, acces.serveurs(CONFIG))



class Tunnels(Base):
    def cmd(self, **d):
        t, local = acces.verifier_tunnel({"alias": "a", "remote": 5432, "local": 5433, **d}, acces.serveurs(CONFIG))
        return acces.commande_tunnel(t, local, acces.serveurs(CONFIG))

    def test_commande(self):
        c = self.cmd()
        self.assertTrue(c.startswith("exec ssh "))
        self.assertTrue(c.endswith("-L 127.0.0.1:5433:localhost:5432 a"))
        for o in ("BatchMode=yes", "StrictHostKeyChecking=yes", "ExitOnForwardFailure=yes"):
            self.assertIn(o, c)
        self.assertIn(":base.interne:80 ", self.cmd(host="base.interne", remote="80"))

    def test_inverse(self):
        c = self.cmd(reverse=True, remote="8080", local="80", host="ignore.moi")
        self.assertTrue(c.endswith("-R 127.0.0.1:8080:localhost:80 a"))
        self.assertNotIn(" -L ", c)
        self.assertIn("ExitOnForwardFailure=yes", c)
        for bad in ({"remote": 80}, {"local": 0}, {"alias": "inconnu"}, {"alias": "github-client"}):
            with self.subTest(bad), self.assertRaises(acces.Refus):
                self.cmd(**{"reverse": True, "remote": 8080, "local": 3000, **bad})
        self.assertIn("refusé d'ouvrir ce port", acces.expliquer("Error: remote port forwarding failed for listen port 8080"))

    def test_refus(self):
        for bad in ({"alias": "inconnu"}, {"alias": "github-client"}, {"host": "x; touch /tmp/a"}, {"host": "-x"}, {"host": "a:1"}, {"remote": 0},
                    {"remote": "5432 "}, {"local": 80}, {"local": 70000}, {"local": None}, {"local": "\u0665\u0664\u0663\u0663"}):
            with self.subTest(bad), self.assertRaises(acces.Refus):
                self.cmd(**bad)

    def test_explications(self):
        self.assertIn("occupé", acces.expliquer("bind [127.0.0.1]:5433: Address already in use"))
        self.assertIn("jamais vu", acces.expliquer("Host key verification failed."))
        self.assertIsNone(acces.expliquer("autre chose"))


if __name__ == "__main__":
    unittest.main()
