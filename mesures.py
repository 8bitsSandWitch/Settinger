"""Mesure du processeur, du GPU et de la mémoire, par processus, via /proc.

Les pourcentages sont rapportés à toute la machine : 100 % = tous les cœurs occupés.
GPU Intel et AMD : activité lue dans fdinfo, pour ses propres processus seulement.
GPU NVIDIA : activité lue avec nvidia-smi, si le pilote NVIDIA est chargé.
"""
import os, re, subprocess, threading, time
from pathlib import Path

UID = os.getuid()
PERIODE = 2.5
REPOS = 12  # s sans lecture avant de mettre les mesures en pause


def _stat(pid):
    """(date de départ, temps processeur consommé, mémoire propre en octets)"""
    f = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    m = Path(f"/proc/{pid}/statm").read_text().split()
    return f[19], int(f[11]) + int(f[12]), (int(m[1]) - int(m[2])) * os.sysconf("SC_PAGE_SIZE")


def _pss(pid):
    m = re.search(r"^Pss:\s+(\d+)", Path(f"/proc/{pid}/smaps_rollup").read_text(), re.M)
    return int(m.group(1)) * 1024 if m else 0


def _gpu(pid):
    """{(carte, client, moteur): nanosecondes d'activité}, ou None si le processus n'utilise pas de GPU."""
    out, seen = {}, False
    for fd in os.listdir(f"/proc/{pid}/fd"):
        try:
            if not os.readlink(f"/proc/{pid}/fd/{fd}").startswith("/dev/dri/"):
                continue
            seen = True
            d = dict(re.findall(r"^(drm-[\w-]+):\s*(\S+)", Path(f"/proc/{pid}/fdinfo/{fd}").read_text(), re.M))
        except OSError:
            continue
        for k, v in d.items():
            if k.startswith("drm-engine-") and "capacity" not in k:
                out[d.get("drm-pdev"), d.get("drm-client-id"), k[11:]] = int(v)
    return out if seen else None


MARQUES = {"0x8086": "Intel", "0x10de": "NVIDIA", "0x1002": "AMD"}


def cartes():
    """Les cartes graphiques du PC, chacune identifiée par son adresse PCI."""
    out = []
    for dev in sorted(Path("/sys/bus/pci/devices").iterdir()):
        try:
            if not (dev / "class").read_text().startswith("0x03"):
                continue
            vendor = (dev / "vendor").read_text().strip()
        except OSError:
            continue
        brand = MARQUES.get(vendor, "Autre")
        try:
            line = subprocess.run(["lspci", "-Dmms", dev.name], capture_output=True, text=True, timeout=5).stdout
            model = re.findall(r'"([^"]*)"', line)[2]
            model = (re.search(r"\[(.+)\]", model) or [None, model])[1]  # GM108M [GeForce 930MX]
        except (OSError, IndexError, subprocess.TimeoutExpired):
            model = dev.name
        out.append({"id": dev.name, "brand": brand, "name": f"{brand} {model}"})
    # plusieurs cartes de même marque : numérotées dans l'ordre PCI, comme dans nvidia-smi
    brands, seen = [c["brand"] for c in out], {}
    for c in out:
        n = seen[c["brand"]] = seen.get(c["brand"], 0) + 1
        c["short"] = c["brand"] if brands.count(c["brand"]) == 1 else f"{c['brand']} {n}"
    return out


def pilote(card):
    try:
        return os.path.basename(os.readlink(f"/sys/bus/pci/devices/{card}/driver"))
    except OSError:
        return None


def en_veille(card):
    try:
        return Path(f"/sys/bus/pci/devices/{card}/power/runtime_status").read_text().strip() == "suspended"
    except OSError:
        return False


def _smi(*args):
    try:
        r = subprocess.run(["nvidia-smi", *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def nvidia():
    """({carte: %}, {pid: {carte: %}}) ; le second vaut None si la carte ne détaille pas par programme."""
    usage, index = {}, {}
    for line in (_smi("--query-gpu=index,pci.bus_id,utilization.gpu", "--format=csv,noheader,nounits") or "").splitlines():
        try:
            i, bus, pct = (x.strip() for x in line.split(","))
        except ValueError:
            continue
        index[i] = card = bus.lower()[-12:]  # 00000000:01:00.0 -> 0000:01:00.0
        if pct.isdigit():  # sinon « [N/A] » : carte trop ancienne
            usage[card] = int(pct)
    text = _smi("pmon", "-c", "1", "-s", "u") if usage else None
    cols, procs = None, {}
    for line in (text or "").splitlines():
        f = line.lstrip("# ").split()
        if line.startswith("#"):
            cols = cols or ([x.lower() for x in f] if "pid" in f else None)
        elif cols:
            row = dict(zip(cols, f))
            if row.get("pid", "").isdigit() and row.get("gpu") in index:
                pct = max([int(row[k]) for k in ("sm", "enc", "dec") if row.get(k, "").isdigit()], default=0)
                p, card = procs.setdefault(int(row["pid"]), {}), index[row["gpu"]]
                p[card] = max(p.get(card, 0), pct)
    return usage, procs if cols else None


def par_carte(moteurs):
    """Usage d'une carte = celui de son moteur le plus occupé (3D, vidéo, copie...)."""
    out = {}
    for (card, _), pct in moteurs.items():
        out[card] = max(out.get(card, 0), pct)
    return out


class Mesures:
    def __init__(self):
        self.wake, self.asked = threading.Event(), 0.0
        self.cpu, self.gpu = None, {}  # pourcentages globaux ; GPU : {carte: %}
        self.procs = {}  # pid -> {"cpu", "gpu": {carte: %}, "memory"}
        self.cards = cartes()
        self.nv, self.nv_procs = None, {}  # None : pas encore mesuré
        self._reset()
        threading.Thread(target=self._loop, daemon=True).start()
        if any(c["brand"] == "NVIDIA" for c in self.cards):
            threading.Thread(target=self._loop_nvidia, daemon=True).start()

    def _reset(self):
        self.prev, self.total, self.clients, self.when = {}, None, {}, 0.0
        self.pss, self.gpu_pids, self.tick = {}, set(), 0

    def read(self):
        """À appeler avant chaque lecture : relance les mesures si elles dormaient."""
        self.asked = time.monotonic()
        self.wake.set()
        return self.procs

    def gpus(self):
        """Chaque carte avec son usage, ou la raison pour laquelle il n'est pas mesuré."""
        out = []
        for c in self.cards:
            driver = pilote(c["id"])
            usage, apps = self.gpu.get(c["id"], 0), True
            ok = driver in ("i915", "amdgpu")
            if driver == "nvidia":
                usage = (self.nv or {}).get(c["id"])
                ok, apps = self.nv is None or usage is not None, self.nv_procs is not None
            note = None if ok else "Inactive : aucun pilote chargé" if not driver else \
                "Non mesurée : nvidia-smi ne donne pas son usage" if driver == "nvidia" else f"Non mesurée avec le pilote {driver}"
            out.append({"id": c["id"], "name": c["name"], "short": c["short"], "measured": ok, "per_app": ok and apps, "note": note,
                        "usage": round(min(100, usage), 1) if ok and usage is not None and self.cpu is not None else None})
        return out

    def of(self, pids):
        p = [self.procs[x] for x in pids if x in self.procs]
        if self.cpu is None:
            return {"cpu": None, "gpu": {}, "memory": sum(x["memory"] for x in p)}
        gpu, nv = {}, self.nv_procs or {}
        for g in [x["gpu"] for x in p] + [nv[x] for x in pids if x in nv]:
            for card, pct in g.items():
                gpu[card] = gpu.get(card, 0) + pct
        return {"cpu": round(sum(x["cpu"] for x in p), 1), "gpu": {c: round(min(100, v), 1) for c, v in gpu.items()},
                "memory": sum(x["memory"] for x in p)}

    def _loop(self):
        while True:
            self.wake.wait()
            if time.monotonic() - self.asked > REPOS:
                self.wake.clear()
                self.cpu, self.gpu = None, {}
                self._reset()
                continue
            first = self.total is None
            try:
                self._sample()
            except Exception as e:
                print("mesures :", e, flush=True)
            time.sleep(0.8 if first else PERIODE)

    def _loop_nvidia(self):
        """À part : nvidia-smi prend plus d'une seconde et retarderait les autres mesures."""
        while True:
            self.wake.wait()
            on = [c["id"] for c in self.cards if c["brand"] == "NVIDIA" and pilote(c["id"]) == "nvidia"]
            asleep = [c for c in on if en_veille(c)]
            if on and len(asleep) == len(on):  # nvidia-smi réveillerait les cartes pour rien
                self.nv, self.nv_procs = dict.fromkeys(on, 0), {}
            elif on:
                try:
                    self.nv, self.nv_procs = nvidia()
                except Exception as e:
                    print("nvidia-smi :", e, flush=True)
            time.sleep(PERIODE)
            if not self.wake.is_set():
                self.nv, self.nv_procs = None, {}

    def _sample(self):
        # 1. compteurs du processeur, lus d'un trait pour que les pourcentages soient justes
        t = [int(x) for x in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:9]]
        total, idle = sum(t), t[3] + t[4]
        dt_cpu = total - self.total[0] if self.total else 0
        cur, mem, mine = {}, {}, []
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            try:
                start, ticks, size = _stat(int(name))
                key = (int(name), start)
                if os.stat(f"/proc/{name}").st_uid == UID:
                    mine.append(key)
            except (OSError, IndexError):
                continue
            cur[key], mem[key] = ticks, max(0, size)

        # 2. GPU ; la recherche de nouveaux clients et la mémoire partagée, coûteuses, sont espacées
        full = self.tick % 8 == 0
        self.tick += 1
        now = time.monotonic()
        dt = now - self.when
        clients, gpu, gpu_pids, engines = {}, {}, set(), {}
        for key in mine if full else [k for k in mine if k in self.gpu_pids]:
            try:
                g = _gpu(key[0])
            except OSError:
                continue
            if g is None:
                continue
            gpu_pids.add(key)
            busy = {}
            for k, ns in g.items():
                # un même client peut être partagé par plusieurs processus : compté une fois
                if k in clients:
                    continue
                clients[k] = ns
                if k in self.clients and dt > 0:
                    e = (k[0], k[2])
                    busy[e] = busy.get(e, 0) + max(0, ns - self.clients[k]) / (dt * 1e7)
            for e, pct in busy.items():
                engines[e] = engines.get(e, 0) + pct
            gpu[key] = par_carte(busy)

        # 3. mémoire
        pss = {k: v for k, v in self.pss.items() if k in cur}
        if full:
            for key in mine:
                try:
                    pss[key] = _pss(key[0])
                except OSError:
                    pass
        out = {k[0]: {"cpu": 100 * (v - self.prev.get(k, v)) / dt_cpu if dt_cpu else 0,
                      "gpu": gpu.get(k, {}), "memory": pss.get(k, mem[k])} for k, v in cur.items()}
        if dt_cpu:
            self.cpu = round(100 * (1 - (idle - self.total[1]) / dt_cpu), 1)
            self.gpu = par_carte(engines)
        self.procs = out
        self.prev, self.total, self.clients, self.when = cur, (total, idle), clients, now
        self.pss, self.gpu_pids = pss, gpu_pids


NOMS = {"com.google.Chrome": "Google Chrome", "google-chrome": "Google Chrome", "org.gnome.Shell@wayland": "Bureau GNOME",
        "org.gnome.Shell@x11": "Bureau GNOME", "code": "VS Code", "firefox": "Firefox", "org.gnome.Nautilus": "Fichiers",
        "gnome-terminal-server": "Terminal", "settinger": "Settinger", "claude": "Claude Code", "snapd": "Snap (mises à jour)"}


def programme(pid):
    """(nom lisible, True si c'est un programme du système) à partir du groupe systemd."""
    p = Path(f"/proc/{pid}")
    comm = (p / "comm").read_text().strip()
    mine = p.stat().st_uid == UID
    if not (p / "cmdline").read_bytes():
        return ("Noyau Linux", True) if not mine else (comm, False)
    leaf = (p / "cgroup").read_text().strip().rsplit("/", 1)[-1]
    leaf = re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m.group(1), 16)), leaf)
    name = comm
    if m := re.fullmatch(r"app-(?:gnome-)?(.+?)(?:-\d+)?\.scope", leaf):
        name = m.group(1)
        if name == "settinger":  # l'icône de Settinger ouvre le navigateur : c'est lui qui tourne dans ce groupe
            name = "google-chrome" if comm.startswith("chrome") else comm
    elif m := re.fullmatch(r"snap\.([\w-]+)\..*\.(?:scope|service)", leaf):
        name = m.group(1)
    elif m := re.fullmatch(r"(.+)\.service", leaf):
        name = m.group(1)
    name = re.sub(r"@[\w-]*$", "", name) if name not in NOMS else name
    return NOMS.get(name, name), not mine
