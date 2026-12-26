#!/usr/bin/python3
"""Settinger : gérer ses apps locales, ses services et les packages des TP.

Bibliothèque standard uniquement. N'écoute que sur 127.0.0.1.
"""
import json, os, re, shutil, signal, subprocess, threading, time, tomllib, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import metadata
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from mesures import Mesures, programme

HOME = Path.home()
PORT = int(os.environ.get("SETTINGER_PORT", 7070))
CONFIG = Path(os.environ.get("SETTINGER_CONFIG", HOME / ".config/settinger/config.json"))
PREFIX = os.environ.get("SETTINGER_PREFIX", "settinger-app-")
DIST = Path(__file__).resolve().parent / "dist"
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
         ".woff2": "font/woff2", ".woff": "font/woff"}
TICKS = os.sysconf("SC_CLK_TCK")
UID = os.getuid()
config_lock = threading.Lock()


class Erreur(Exception):
    """Message destiné à l'utilisateur."""


def run(*args, timeout=30, **kw):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        raise Erreur(f"Pas de réponse après {timeout} s : {' '.join(args[:3])}")
    except FileNotFoundError:
        raise Erreur(f"Programme introuvable : {args[0]}")


def login_path():
    """PATH du terminal (contient nvm/pnpm), absent de l'environnement systemd."""
    try:
        out = subprocess.run(["bash", "-lic", 'printf "\\n@@%s@@\\n" "$PATH"'], capture_output=True,
                             text=True, timeout=15, stdin=subprocess.DEVNULL, start_new_session=True).stdout
        return re.search(r"@@(.*)@@", out).group(1)
    except (subprocess.TimeoutExpired, AttributeError):
        return os.environ.get("PATH", "/usr/bin:/bin")


# ---------- configuration ----------
def load():
    try:
        return json.loads(CONFIG.read_text())
    except FileNotFoundError:  # premier lancement : le fichier est créé au premier ajout
        return {"packages_project": None, "services": ["mysql", "postgresql", "redis-server", "docker"], "apps": []}


def save(cfg):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
    tmp.replace(CONFIG)


def get_app(app_id):
    for a in load()["apps"]:
        if a["id"] == app_id:
            return a
    raise Erreur("Cette app n'existe plus. Recharge la page.")


def category_name(value):
    """None : catégorie automatique, d'après le dossier."""
    name = " ".join(str(value or "").split())
    if len(name) > 40:
        raise Erreur("Le nom de la catégorie est limité à 40 caractères.")
    return name or None


def category_action(d):
    act = d.get("action")
    with config_lock:
        cfg = load()
        if act == "move":
            name = category_name(d.get("name"))
            app = next((a for a in cfg["apps"] if a["id"] == d.get("id")), None)
            if not app:
                raise Erreur("Cette app n'existe plus. Recharge la page.")
            app["category"] = name
        elif act == "rename":
            old, new = d.get("from"), category_name(d.get("name"))
            if not new:
                raise Erreur("Donne un nom à la catégorie.")
            for a in cfg["apps"]:
                if group_of(a) == old:
                    a["category"] = new
            cfg["categories"] = list(dict.fromkeys(new if c == old else c for c in cfg.get("categories", [])))
        elif act == "order":
            names = d.get("names")
            if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                raise Erreur("Ordre illisible.")
            cfg["categories"] = list(dict.fromkeys(names))
        else:
            raise Erreur("Action inconnue.")
        save(cfg)


def save_app(d):
    name, cwd, cmd = (str(d.get(k) or "").strip() for k in ("name", "cwd", "cmd"))
    if not name or not cmd:
        raise Erreur("Le nom et la commande sont obligatoires.")
    folder = Path(cwd).expanduser()
    if not cwd or not folder.is_dir():
        raise Erreur(f"Dossier introuvable : {cwd or '(vide)'}")
    port = d.get("port") or None
    if port is not None:
        try:
            port = int(port)
        except (TypeError, ValueError):
            raise Erreur("Le port doit être un nombre.")
        if not 1 <= port <= 65535:
            raise Erreur("Le port doit être compris entre 1 et 65535.")
    app = {"id": d.get("id") or uuid.uuid4().hex[:8], "name": name,
           "cwd": str(folder.resolve()), "cmd": cmd, "port": port, "category": category_name(d.get("category"))}
    with config_lock:
        cfg = load()
        ids = [a["id"] for a in cfg["apps"]]
        if app["id"] in ids:
            cfg["apps"][ids.index(app["id"])] = app
        elif d.get("id"):
            raise Erreur("Cette app n'existe plus. Recharge la page.")
        else:
            cfg["apps"].append(app)
        save(cfg)


# ---------- processus ----------
def processes():
    procs = {}
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        try:
            if p.stat().st_uid != UID:
                continue
            fields = (p / "stat").read_text().rsplit(")", 1)[1].split()
            argv = (p / "cmdline").read_bytes().rstrip(b"\0").decode(errors="replace").split("\0")
            procs[int(p.name)] = {"ppid": int(fields[1]), "start": fields[19], "argv": argv,
                                  "cwd": os.readlink(p / "cwd"), "cgroup": (p / "cgroup").read_text()}
        except (OSError, IndexError):
            continue
    return procs


def listeners():
    """{port: {"pids": set, "public": bool}}"""
    ports = {}
    for line in run("ss", "-ltnpH").stdout.splitlines():
        col = line.split()
        addr, _, port = col[3].rpartition(":")
        e = ports.setdefault(int(port), {"pids": set(), "public": False})
        e["pids"].update(int(x) for x in re.findall(r"pid=(\d+)", line))
        if addr in ("*", "0.0.0.0", "[::]"):
            e["public"] = True
    return ports


def inside(path, folder):
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def root_of(pid, procs, folder):
    """Remonte au script de lancement, sans jamais toucher au terminal."""
    while True:
        parent = procs[pid]["ppid"]
        p = procs.get(parent)
        if not p or not inside(p["cwd"], folder):
            return pid
        shell = Path(p["argv"][0].lstrip("-")).name in ("bash", "zsh", "sh", "fish", "dash")
        if shell and all(a.startswith("-") and a != "-c" for a in p["argv"][1:]):
            return pid
        pid = parent


def tree(roots, procs):
    found, todo = set(), list(roots)
    while todo:
        pid = todo.pop()
        if pid in procs and pid not in found:
            found.add(pid)
            todo += [c for c, p in procs.items() if p["ppid"] == pid]
    return found


def alive(pid, start):
    try:
        f = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return f[19] == start and f[0] != "Z"
    except OSError:
        return False


def uptime(pids, procs):
    if not pids:
        return None
    now = float(Path("/proc/uptime").read_text().split()[0])
    return int(now - min(int(procs[p]["start"]) for p in pids) / TICKS)


def group_of(app):
    """Catégorie choisie, sinon ~/Documents/GitHub/<catégorie>/..., sinon le dossier qui contient le projet."""
    if app.get("category"):
        return app["category"]
    path, base = Path(app["cwd"]), HOME / "Documents/GitHub"
    parts = path.relative_to(base).parts if path.is_relative_to(base) else ()
    return parts[0] if len(parts) > 1 else path.parent.name or path.name


def machine():
    m = dict(re.findall(r"^(\w+):\s+(\d+)", Path("/proc/meminfo").read_text(), re.M))
    disk = shutil.disk_usage(HOME)
    return {"mem_total": int(m["MemTotal"]) * 1024, "mem_free": int(m["MemAvailable"]) * 1024,
            "cpu": mesures.cpu, "gpus": mesures.gpus(), "cores": os.cpu_count(),
            "disk_total": disk.total, "disk_free": disk.free}


def kill_tree(roots, procs):
    targets = {p: procs[p]["start"] for p in tree(roots, procs)}
    if os.getpid() in targets:
        raise Erreur("Settinger ne peut pas s'arrêter elle-même ainsi.")
    for sig, wait in ((signal.SIGTERM, 8), (signal.SIGKILL, 2)):
        for pid, start in targets.items():
            if alive(pid, start):
                try:
                    os.kill(pid, sig)
                except ProcessLookupError:
                    pass
        end = time.time() + wait
        while time.time() < end:
            if not any(alive(p, s) for p, s in targets.items()):
                return
            time.sleep(0.2)
    raise Erreur("Certains processus refusent de s'arrêter.")


# ---------- apps ----------
def unit(app_id):
    return f"{PREFIX}{app_id}.service"


def install_unit(app_id):
    return f"{PREFIX}{app_id}-install.service"


def manager(app):
    """Gestionnaire de packages du projet : celui de la commande, sinon celui du fichier lock."""
    folder = Path(app["cwd"])
    if not (folder / "package.json").exists():
        return None
    first = app["cmd"].split()[0] if app["cmd"].split() else ""
    if first in ("pnpm", "npm", "yarn", "bun"):
        return first
    locks = {"pnpm-lock.yaml": "pnpm", "yarn.lock": "yarn", "bun.lock": "bun", "bun.lockb": "bun"}
    return next((m for f, m in locks.items() if (folder / f).exists()), "npm")


def units(names, user=True):
    if not names:
        return {}
    out = run("systemctl", *(["--user"] if user else []), "show", "-p",
              "Id,LoadState,ActiveState,SubState,Description", "--", *names).stdout
    blocks = [dict(l.split("=", 1) for l in b.splitlines() if "=" in l) for b in out.strip().split("\n\n")]
    return dict(zip(names, blocks))


def external(app, ports, procs):
    """Racines d'une app lancée hors de Settinger (dans un terminal, par exemple)."""
    e = ports.get(app["port"]) if app["port"] else None
    if not e:
        return set()
    return {root_of(p, procs, app["cwd"]) for p in e["pids"]
            if p in procs and inside(procs[p]["cwd"], app["cwd"]) and PREFIX not in procs[p]["cgroup"]}


recent = {"at": 0.0, "data": None}
recent_lock = threading.Lock()
names = {}


def snapshot():
    """Partage une même lecture entre les pages ouvertes ; une action la rend caduque."""
    mesures.read()
    with recent_lock:
        if recent["data"] is None or time.monotonic() - recent["at"] > 2:
            recent.update(data=scan(), at=time.monotonic())
        return recent["data"]


def name_of(pid):
    """Nom du programme, gardé en mémoire tant que le processus vit."""
    key = (pid, os.stat(f"/proc/{pid}").st_ctime_ns)
    if key not in names:
        if len(names) > 3000:
            names.clear()
        names[key] = programme(pid)
    return names[key]


def scan():
    """État complet, et les processus de chaque app."""
    cfg, procs, ports = load(), processes(), listeners()
    states = units([f(a["id"]) for a in cfg["apps"] for f in (unit, install_unit)])
    owned, apps, pids = {}, [], {}
    for a in cfg["apps"]:
        u = unit(a["id"])
        s = states.get(u, {}).get("ActiveState", "inactive")
        mine = {p for p, i in procs.items() if u in i["cgroup"]}
        ext = set() if mine else tree(external(a, ports, procs), procs)
        pids[a["id"]] = mine | ext
        opened = sorted(n for n, e in ports.items() if e["pids"] & (mine | ext))
        for n in opened:
            owned[n] = a["name"]
        inst = states.get(install_unit(a["id"]), {}).get("ActiveState", "inactive")
        if inst in ("active", "activating", "deactivating"):
            state = "installing"
        elif s in ("active", "activating", "deactivating"):
            state = "running" if not a["port"] or a["port"] in opened else "starting"
        elif ext:
            state = "external"
        else:
            state = "failed" if s == "failed" else "stopped"
        pm = manager(a)
        install = bool(pm) and not (Path(a["cwd"]) / "node_modules").exists()
        apps.append({**a, "state": state, "ports": opened, "count": len(mine | ext), "group": group_of(a),
                     **mesures.of(mine | ext), "uptime": uptime(mine | ext, procs), "install": install, "manager": pm, "install_failed": inst == "failed",
                     "taken": state in ("stopped", "failed") and a["port"] in ports})
    others = []
    for n, e in sorted(ports.items()):
        mine = sorted(e["pids"] & procs.keys())
        if n not in owned and n != PORT and mine:
            p = procs[mine[0]]
            others.append({"port": n, "cmd": " ".join(p["argv"])[:300], "cwd": p["cwd"], "public": e["public"]})
    names = cfg.get("services", [])
    services = [{"name": n, "active": s.get("ActiveState") == "active", "desc": s.get("Description", "")}
                for n, s in units([f"{x}.service" for x in names], user=False).items() if s.get("LoadState") == "loaded"]
    return {"apps": apps, "categories": cfg.get("categories", []), "others": others, "services": services, "machine": machine()}, pids


def status():
    return snapshot()[0]


def resources():
    """Consommation par programme : les apps de Settinger d'abord, puis tout le reste."""
    st, pids = snapshot()
    owner = {p: a for a in st["apps"] for p in pids[a["id"]]}
    groups = {}
    for pid in list(mesures.procs):
        try:
            a = owner.get(pid)
            key = ("app", a["name"]) if a else ("system" if (x := name_of(pid))[1] else "program", x[0])
        except OSError:
            continue
        groups.setdefault(key, set()).add(pid)
    rows = [{"name": n, "kind": k, "count": len(p), **mesures.of(p)} for (k, n), p in groups.items()]
    return {"machine": st["machine"], "programs": rows}


def launch(app, u, title, cmd):
    run("systemctl", "--user", "reset-failed", u)
    # même étiquette pour l'app et son installation : un seul journal
    r = run("systemd-run", "--user", f"--unit={u}", f"--description={title}",
            f"--working-directory={app['cwd']}", "-p", "TimeoutStopSec=10", "-p", "Type=exec",
            "-p", f"SyslogIdentifier={unit(app['id'])}", "-E", f"PATH={LOGIN_PATH}",
            "-E", "PYTHONUNBUFFERED=1", "--", "/bin/bash", "-c", cmd)
    if r.returncode:
        raise Erreur(r.stderr.strip() or "Le démarrage a échoué.")


def busy_installing(app):
    u = install_unit(app["id"])
    return units([u])[u].get("ActiveState") in ("active", "activating", "deactivating")


def install(app):
    pm = manager(app)
    if not pm:
        raise Erreur("Ce projet n'a pas de package.json.")
    if not shutil.which(pm, path=LOGIN_PATH):
        raise Erreur(f"{pm} n'est pas installé sur ce PC.")
    u = unit(app["id"])
    if busy_installing(app):
        raise Erreur("L'installation est déjà en cours.")
    if units([u])[u].get("ActiveState") in ("active", "activating") or external(app, listeners(), processes()):
        raise Erreur("Arrête l'app avant d'installer ses dépendances.")
    if shutil.disk_usage(app["cwd"]).free < 1e9:
        raise Erreur("Moins de 1 Go libre sur le disque. Libère de la place avant d'installer.")
    launch(app, install_unit(app["id"]), f"Settinger : dépendances de {app['name']}", f"{pm} install")


def start(app):
    if busy_installing(app):
        raise Erreur("Attends la fin de l'installation des dépendances.")
    if app["port"] and app["port"] in listeners():
        raise Erreur(f"Le port {app['port']} est déjà occupé. Arrête d'abord ce qui l'utilise.")
    if not Path(app["cwd"]).is_dir():
        raise Erreur(f"Dossier introuvable : {app['cwd']}")
    run("systemctl", "--user", "reset-failed", install_unit(app["id"]))
    launch(app, unit(app["id"]), f"Settinger : {app['name']}", app["cmd"])


def stop(app):
    if busy_installing(app):
        run("systemctl", "--user", "stop", install_unit(app["id"]))
        run("systemctl", "--user", "reset-failed", install_unit(app["id"]))
        return
    u = unit(app["id"])
    if units([u])[u].get("ActiveState") in ("active", "activating", "deactivating"):
        r = run("systemctl", "--user", "stop", u)
        if r.returncode:
            raise Erreur(r.stderr.strip())
    else:
        procs = processes()
        roots = external(app, listeners(), procs)
        if roots:
            kill_tree(roots, procs)
    run("systemctl", "--user", "reset-failed", u)


def app_action(d):
    app, act = get_app(d.get("id")), d.get("action")
    if act == "start":
        start(app)
    elif act == "stop":
        stop(app)
    elif act == "restart":
        stop(app)
        start(app)
    elif act == "install":
        install(app)
    elif act == "delete":
        if busy_installing(app):
            raise Erreur("Annule l'installation avant de retirer l'app.")
        stop_state = units([unit(app["id"])])[unit(app["id"])].get("ActiveState")
        if stop_state in ("active", "activating"):
            raise Erreur("Arrête l'app avant de la retirer de la liste.")
        with config_lock:
            cfg = load()
            cfg["apps"] = [a for a in cfg["apps"] if a["id"] != app["id"]]
            save(cfg)
    else:
        raise Erreur("Action inconnue.")


def logs(app_id):
    app = get_app(app_id)
    text = run("journalctl", f"SYSLOG_IDENTIFIER={unit(app_id)}", "+", f"USER_UNIT={unit(app_id)}",
               "+", f"USER_UNIT={install_unit(app_id)}", "-o", "cat", "-n", "400", "--no-pager").stdout
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    url = None
    if app["port"]:
        found = re.findall(rf"http://(?:127\.0\.0\.1|localhost):{app['port']}/\S*token=\w+", text)
        url = found[-1] if found else None
    return {"text": text, "url": url}


def stop_port(d):
    port, procs = int(d.get("port", 0)), processes()
    if port == PORT:
        raise Erreur("C'est le port de Settinger.")
    pids = listeners().get(port, {"pids": set()})["pids"] & procs.keys()
    if not pids:
        raise Erreur(f"Rien à arrêter sur le port {port}.")
    kill_tree(pids, procs)


def service_action(d):
    name, act = str(d.get("name", "")), d.get("action")
    if name.removesuffix(".service") not in load().get("services", []) or act not in ("start", "stop", "restart"):
        raise Erreur("Service ou action non autorisé.")
    # systemd ouvre lui-même la fenêtre de mot de passe du bureau
    r = run("systemctl", act, name, timeout=120, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise Erreur(r.stderr.strip() or "L'action a échoué.")


# ---------- packages ----------
job = {"running": False, "title": "", "log": "", "ok": None}
job_lock = threading.Lock()
size_cache = {}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9._,-]+\])?((==|>=|<=|~=|<|>)[A-Za-z0-9.*]+)?")


def norm(req):
    return re.sub(r"[-_.]+", "-", re.match(r"[A-Za-z0-9._-]+", req).group()).lower()


def project():
    path = load().get("packages_project")
    if not path:
        raise Erreur(f"Aucun projet de packages choisi. Indique son dossier dans « packages_project », dans {CONFIG}")
    p = Path(path).expanduser()
    if not (p / "pyproject.toml").exists():
        raise Erreur(f"Pas de pyproject.toml dans {p}")
    return p


def packages():
    root = project()
    conf = tomllib.loads((root / "pyproject.toml").read_text())
    site = next(iter((root / ".venv/lib").glob("python3*/site-packages")), None)
    installed = {}
    if site:
        key = (str(site), site.stat().st_mtime_ns)
        if key not in size_cache:
            found = {}
            for d in metadata.distributions(path=[str(site)]):
                size = 0
                for f in d.files or []:
                    try:
                        size += os.stat(d.locate_file(f)).st_size
                    except OSError:
                        pass
                found[norm(d.metadata["Name"])] = {"version": d.version, "size": size}
            size_cache.clear()
            size_cache[key] = found
        installed = size_cache[key]

    def info(reqs):
        return [{"name": norm(r), **installed.get(norm(r), {"version": None, "size": 0})}
                for r in reqs if isinstance(r, str)]

    groups = []
    for name, reqs in conf.get("dependency-groups", {}).items():
        items = info(reqs)
        groups.append({"name": name, "packages": items, "installed": bool(items) and all(i["version"] for i in items),
                       "includes": [r["include-group"] for r in reqs if isinstance(r, dict)]})
    disk = shutil.disk_usage(root)
    return {"project": str(root), "base": info(conf["project"].get("dependencies", [])), "groups": groups,
            "total": len(installed), "size": sum(i["size"] for i in installed.values()),
            "free": disk.free, "job": dict(job)}


def package_job(d):
    root, act = project(), d.get("action")
    state = packages()
    known = [g["name"] for g in state["groups"]]
    wanted = [g["name"] for g in state["groups"] if g["installed"]]
    steps, uv = [], shutil.which("uv", path=LOGIN_PATH) or str(HOME / ".local/bin/uv")
    if act == "sync":
        wanted = d.get("groups")
        if not isinstance(wanted, list) or any(g not in known for g in wanted):
            raise Erreur("Groupe inconnu.")
        title = "Installation : socle" + "".join(f", {g}" for g in wanted)
    elif act in ("add", "remove"):
        name, group = str(d.get("name", "")).strip(), d.get("group") or ""
        if not NAME.fullmatch(name):
            raise Erreur("Nom de package invalide. Exemple : plotly ou plotly==6.0")
        if group and group not in known:
            raise Erreur("Groupe inconnu.")
        steps.append([uv, act, "--no-sync", *(["--group", group] if group else []), "--", name])
        if act == "add" and group and group not in wanted:
            wanted.append(group)
        title = ("Ajout de " if act == "add" else "Retrait de ") + name
    else:
        raise Erreur("Action inconnue.")
    steps.append([uv, "sync", *(x for g in wanted for x in ("--group", g))])
    with job_lock:
        if job["running"]:
            raise Erreur("Une installation est déjà en cours.")
        job.update(running=True, title=title, log="", ok=None)
    threading.Thread(target=work, args=(root, steps), daemon=True).start()


def work(root, steps):
    files = [root / "pyproject.toml", root / "uv.lock"]
    ok = False
    try:
        backup = {f: f.read_bytes() for f in files if f.exists()}
        for s in steps:
            job["log"] += "$ uv " + " ".join(s[1:]) + "\n"
            p = subprocess.Popen(s, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                 env={**os.environ, "PATH": LOGIN_PATH, "NO_COLOR": "1"})
            for line in p.stdout:
                job["log"] = (job["log"] + line)[-40000:]
            if p.wait():
                for f, data in backup.items():
                    f.write_bytes(data)
                job["log"] += "\nÉchec. La liste des packages a été remise comme avant.\n"
                break
        else:
            ok = True
    except Exception as e:
        job["log"] += f"\n{e}\n"
    finally:
        size_cache.clear()
        job.update(running=False, ok=ok)


# ---------- HTTP ----------
GET = {"/api/status": lambda q: status(), "/api/resources": lambda q: resources(), "/api/packages": lambda q: packages(),
       "/api/logs": lambda q: logs(q.get("id", [""])[0])}
POST = {"/api/app": app_action, "/api/app/save": save_app, "/api/category": category_action, "/api/port/stop": stop_port,
        "/api/service": service_action, "/api/packages": package_job}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in {"Content-Type": f"{kind}; charset=utf-8", "Content-Length": len(data), "Cache-Control": "no-store",
                     "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
                     "Referrer-Policy": "no-referrer",
                     "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                "img-src 'self' data:; frame-ancestors 'none'"}.items():
            self.send_header(k, str(v))
        self.end_headers()
        self.wfile.write(data)

    def handle_api(self, fn, arg):
        try:
            try:
                result = fn(arg) or {"ok": True}
            finally:
                if fn in POST.values():
                    recent["at"] = 0.0
            self.send(200, result)
        except Erreur as e:
            self.send(400, {"error": str(e)})
        except BrokenPipeError:
            pass
        except Exception as e:
            self.send(500, {"error": f"Erreur interne : {e}"})

    def host_ok(self):
        # bloque le « DNS rebinding » : un site web ne peut pas se faire passer pour localhost
        if self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            return True
        self.send(403, {"error": "Hôte refusé."})

    def static(self, path):
        f = (DIST / (path.lstrip("/") or "index.html")).resolve()
        if not f.is_relative_to(DIST) or not f.is_file() or f.suffix not in TYPES:
            return self.send(404, {"error": "Introuvable."})
        self.send(200, f.read_bytes(), TYPES[f.suffix])

    def do_GET(self):
        if not self.host_ok():
            return
        u = urlparse(self.path)
        if u.path in GET:
            self.handle_api(GET[u.path], parse_qs(u.query))
        else:
            self.static(u.path)

    def do_POST(self):
        if not self.host_ok():
            return
        # l'en-tête personnalisé empêche une autre page web de déclencher des actions
        origin = self.headers.get("Origin")
        if self.headers.get("X-Settinger") != "1" or origin not in (None, f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
            return self.send(403, {"error": "Requête refusée."})
        fn = POST.get(self.path)
        if not fn:
            return self.send(404, {"error": "Introuvable."})
        try:
            d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 100000)))
            assert isinstance(d, dict)
        except (ValueError, AssertionError):
            return self.send(400, {"error": "Requête illisible."})
        self.handle_api(fn, d)


if __name__ == "__main__":
    LOGIN_PATH = login_path()
    mesures = Mesures()
    print(f"Settinger : http://127.0.0.1:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
