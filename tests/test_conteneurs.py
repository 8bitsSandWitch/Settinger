"""Docker, avec une fausse commande : aucun vrai conteneur n'est touché."""
import json, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import conteneurs
from acces import Refus


def box(i, status="running", code=0, project="", live=None, **state):
    return json.dumps({"id": i, "name": f"/{i}", "image": "img", "state": {"Status": status, "ExitCode": code, "StartedAt": "2026-01-01T00:00:00Z", **state},
                       "labels": {"com.docker.compose.project": project} if project else None, "ports": {"80/tcp": [{"HostIp": "", "HostPort": "8080"}]}, "live": live or {}})


IMAGES = [{"ID": "sha256:a", "Repository": "web", "Tag": "1", "Size": "1.5GB", "UniqueSize": "1.5GB", "CreatedAt": "2026-01-02 10:00", "Containers": "1"},
          {"ID": "sha256:b", "Repository": "<none>", "Tag": "<none>", "Size": "20kB", "UniqueSize": "20kB", "CreatedAt": "2026-01-02 10:00", "Containers": "0"}]


class Docker(unittest.TestCase):
    def setUp(self):
        self.boxes, self.calls = [], []

        def run(cmd, **kw):
            a, out = cmd[1:], ""
            self.calls.append(a)
            if a[0] == "ps":
                out = "\n".join(json.loads(b)["id"] for b in self.boxes)
            elif a[0] == "inspect":
                out = "\n".join(self.boxes)
            elif a[:3] == ["system", "df", "-v"]:
                out = json.dumps({"Images": IMAGES, "Volumes": [{"Name": "v", "Size": "2MB", "Links": "0"}], "BuildCache": [{"Size": "3MB"}]})
            elif a[:2] == ["system", "df"]:
                out = json.dumps({"Type": "Images", "Size": "1.4GB"})
            return mock.Mock(returncode=0, stdout=out, stderr="")

        p = mock.patch.object(conteneurs.subprocess, "run", side_effect=run)
        p.start()
        self.addCleanup(p.stop)

    def did(self, *cmd):
        return list(cmd) in self.calls

    def test_etats_ports_et_ordre(self):
        self.boxes = [box("seul", "exited", 1), box("db", project="site", live={"80/tcp": [{"HostPort": "49153"}], "9/tcp": None}), box("vieux", "exited", 143),
                      box("boucle", "restarting"), box("malade", Health={"Status": "unhealthy"})]
        got = {c["name"]: c for c in conteneurs.conteneurs()}
        self.assertEqual(next(iter(got)), "db")
        self.assertEqual({n: c["state"] for n, c in got.items()}, {"db": "running", "seul": "failed", "vieux": "stopped", "boucle": "failed", "malade": "running"})
        self.assertEqual((got["db"]["ports"], got["seul"]["ports"]), ([49153], [8080]))
        self.assertIn("santé", got["malade"]["text"])
        self.assertNotIn(".Config.Env", conteneurs.CHAMPS)

    def test_place(self):
        d = conteneurs.place()
        self.assertEqual([(i["tag"], i["size"], i["used"]) for i in d["images"]], [("web:1", 1_500_000_000, True), (None, 20_000, False)])
        self.assertEqual((d["total"], d["cache"], d["volumes"][0]["size"]), (1_400_000_000, 3_000_000, 2_000_000))

    def test_actions(self):
        self.boxes = [box("un"), box("deux", "exited")]
        conteneurs.agir({"action": "stop", "ids": ["un"]})
        self.assertTrue(self.did("stop", "un"))
        conteneurs.agir({"action": "remove", "id": "deux"})
        self.assertTrue(self.did("rm", "deux"))
        conteneurs.agir({"action": "image", "id": "sha256:b", "tag": None})
        self.assertTrue(self.did("image", "rm", "sha256:b"))

    def test_refus(self):
        self.boxes = [box("un"), box("boucle", "restarting")]
        for d in ({"action": "stop", "ids": ["--all"]}, {"action": "stop", "ids": []}, {"action": "start", "ids": "un"}, {"action": "remove", "id": "un"}, {"action": "remove", "id": "boucle"},
                  {"action": "remove", "id": "-f"}, {"action": "image", "id": "sha256:a", "tag": "web:1"}, {"action": "image", "id": "x"}, {"action": "prune"}):
            with self.subTest(d), self.assertRaises(Refus):
                conteneurs.agir(d)
        self.assertFalse([c for c in self.calls if c[0] in ("rm", "stop", "start", "builder") or c[:2] == ["image", "rm"]])


class Absence(unittest.TestCase):
    def ask(self, *states):
        out = "\n\n".join(f"LoadState={l}\nActiveState={a}" for l, a in states)
        with mock.patch.object(conteneurs.shutil, "which", return_value="/usr/bin/docker"), \
             mock.patch.object(conteneurs.subprocess, "run", return_value=mock.Mock(stdout=out)):
            return conteneurs.absence()

    def test_ne_reveille_pas_docker(self):
        self.assertIn("arrêté", self.ask(("loaded", "inactive"), ("not-found", "inactive")))
        self.assertIsNone(self.ask(("loaded", "inactive"), ("loaded", "active")))
        self.assertIsNone(self.ask(("not-found", "inactive"), ("not-found", "inactive")))  # Docker Desktop ou sans droits root


if __name__ == "__main__":
    unittest.main()
