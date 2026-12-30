#!/usr/bin/python3
"""Settinger : gérer ses apps locales, ses services et les packages des TP.

Bibliothèque standard uniquement. N'écoute que sur 127.0.0.1.
"""
import ipaddress, json, os, re, secrets, shutil, signal, socket, ssl, subprocess, sys, threading, time, tomllib, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import acces
import bases
import conteneurs
import projets
import variables
from mesures import Mesures, programme
from projets import distributions, norm

HOME = Path.home()
PORT = int(os.environ.get("SETTINGER_PORT", 7070))
CONFIG = Path(os.environ.get("SETTINGER_CONFIG", HOME / ".config/settinger/config.json"))
PREFIX = os.environ.get("SETTINGER_PREFIX", "settinger-app-")
ICI = Path(__file__).resolve().parent
DIST = ICI / "dist"
MARQUES = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "settinger"  # arrêts demandés : voir alerte.sh
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
         ".woff2": "font/woff2", ".woff": "font/woff"}
TICKS = os.sysconf("SC_CLK_TCK")
UID = os.getuid()
config_lock = threading.Lock()


Erreur = acces.Refus  # message destiné à l'utilisateur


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
        path = re.search(r"@@(.*)@@", out).group(1)
    except (subprocess.TimeoutExpired, AttributeError):
        path = os.environ.get("PATH", "/usr/bin:/bin")
    return ":".join([path, *(b for b in node_bins() if b not in path.split(":"))])


def node_bins():
    """Autres versions de Node installées par nvm, la plus récente d'abord. En fin de PATH, elles ne servent
    qu'à trouver un outil global absent de la version active, comme pnpm après une mise à jour de Node."""
    found = (HOME / ".nvm/versions/node").glob("v*/bin")
    return [str(b) for b in sorted(found, key=lambda b: [int(n) for n in re.findall(r"\d+", b.parent.name)], reverse=True)]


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


def check_needs(app, needs, cfg):
    """Ce qui doit tourner avant l'app : ["app:<id>", "service:<nom>"]."""
    needs = list(dict.fromkeys(needs)) if isinstance(needs, list) and all(isinstance(n, str) for n in needs) else []
    others = {f"app:{a['id']}": a for a in cfg["apps"] if a["id"] != app["id"]}
    services = {f"service:{s}" for s in cfg.get("services", [])}
    needs = [n for n in needs if n in others or n in services]
    todo, seen = list(needs), set()
    while todo:
        n = todo.pop()
        if n == f"app:{app['id']}":
            raise Erreur("Ces apps s'attendraient l'une l'autre. Décoche une des apps à démarrer avant.")
        if n not in seen:
            seen.add(n)
            todo += others.get(n, {}).get("needs", [])
    return needs


def category_action(d):
    act = d.get("action")
    if act in ("start", "stop"):
        ids = [a["id"] for a in load()["apps"] if group_of(a) == d.get("name")]
        if not ids:
            raise Erreur("Cette catégorie est vide.")
        return start_series(act, ids, f"{'Démarrage' if act == 'start' else 'Arrêt'} de {d['name']}")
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
        app["needs"] = check_needs(app, d.get("needs"), cfg)
        ids = [a["id"] for a in cfg["apps"]]
        if any(a["id"] == app["id"] and a.get("tunnel") for a in cfg["apps"]):
            raise Erreur("C'est un tunnel : modifie-le dans la page Git et SSH.")
        if app["id"] in ids:
            cfg["apps"][ids.index(app["id"])] = app
        elif d.get("id"):
            raise Erreur("Cette app n'existe plus. Recharge la page.")
        else:
            cfg["apps"].append(app)
        save(cfg)


def ours(p):
    """Programme lancé depuis le dossier de Settinger, ou qui en exécute un fichier."""
    words = [w for a in p["argv"] for w in (a, a.partition("=")[2]) if w]  # aussi --option=fichier
    return any((Path(p["cwd"]) / w).resolve().is_relative_to(ICI) for w in (".", *words))


def shared_app(tunnel, apps):
    """App visée par un tunnel inversé. Settinger et les tunnels ne doivent jamais devenir joignables depuis un serveur."""
    app = next((a for a in apps if a["id"] == tunnel["app"]), None)
    if not app:
        raise Erreur("Choisis l'app à rendre visible.")
    if app.get("tunnel"):
        raise Erreur("Un tunnel ne se partage pas : il mène à un serveur privé.")
    if tunnel["local"] == PORT or Path(app["cwd"]).expanduser().resolve().is_relative_to(ICI):
        raise Erreur("Settinger ne se partage pas : elle peut lancer des commandes sur ce PC.")
    return app


def check_target(app, port, ports, procs):
    """Le port annoncé ne suffit pas : c'est bien cette app, lancée ici, qui doit répondre."""
    e = ports.get(port)
    if not e:
        raise Erreur(f"Rien ne répond sur le port {port}. Démarre d'abord {app['name']}.")
    if e["hidden"] or not all(p in procs and unit(app["id"]) in procs[p]["cgroup"] for p in e["pids"]):
        raise Erreur(f"Le port {port} est utilisé par un autre programme que {app['name']}, ou l'app a été lancée depuis un terminal. Relance-la ici.")
    if any(ours(p) for p in procs.values() if unit(app["id"]) in p["cgroup"]):
        raise Erreur("Settinger ne se partage pas : elle peut lancer des commandes sur ce PC.")


def save_tunnel(d):
    """Un tunnel est une app dont la commande est écrite par Settinger."""
    name = " ".join(str(d.get("name") or "").split())
    if not name or len(name) > 80:
        raise Erreur("Donne un nom au tunnel.")
    hosts = acces.serveurs(acces.lire_config())
    tunnel, local = acces.verifier_tunnel(d, hosts)
    if tunnel.get("reverse"):
        shared_app(tunnel, load()["apps"])
    elif local == PORT:
        raise Erreur(f"Le port {local} est celui de Settinger.")
    new = {"name": name, "cwd": str(HOME), "cmd": acces.commande_tunnel(tunnel, local, hosts), "port": local, "tunnel": tunnel}
    with config_lock:
        cfg = load()
        old = next((a for a in cfg["apps"] if a["id"] == d.get("id") and a.get("tunnel")), None)
        if old:
            if units([unit(old["id"])])[unit(old["id"])].get("ActiveState") in ("active", "activating"):
                raise Erreur("Arrête le tunnel avant de le modifier.")
            old.update(new)
        elif d.get("id"):
            raise Erreur("Ce tunnel n'existe plus. Recharge la page.")
        else:
            cfg["apps"].append({"id": uuid.uuid4().hex[:8], **new, "category": None, "needs": []})
        save(cfg)


reasons = {}  # tunnel en échec -> explication, lue une seule fois dans le journal


def tunnel_info(app, state, ports=()):
    if not app.get("tunnel"):
        return None
    if state != "failed":
        reasons.pop(app["id"], None)
    elif app["id"] not in reasons:
        reasons[app["id"]] = acces.expliquer(logs(app["id"])["text"].rpartition("\nStarted ")[2]) or "La connexion a échoué. Le journal dit pourquoi."
    t = app["tunnel"]
    here = not t.get("reverse")
    why = reasons.get(app["id"])
    if not here and state == "running" and t["local"] not in ports:
        why = f"L'app ne répond plus sur le port {t['local']}. Relance-la, puis redémarre le tunnel."
    return {"reverse": False, "local": app["port"], **t, "web": here and t["remote"] not in acces.SANS_PAGE, "explore": here and t["remote"] in bases.BASES, "why": why}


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
    """{port: {"pids": set, "public": bool, "hidden": bool, "v4": bool}}. hidden : une écoute vient d'un programme d'un autre compte."""
    ports = {}
    for line in run("ss", "-ltnpH").stdout.splitlines():
        col = line.split()
        addr, _, port = col[3].rpartition(":")
        e = ports.setdefault(int(port), {"pids": set(), "public": False, "hidden": False, "v4": False})
        pids = {int(x) for x in re.findall(r"pid=(\d+)", line)}
        e["pids"] |= pids
        e["hidden"] |= not pids
        e["v4"] |= addr in ("*", "0.0.0.0", "127.0.0.1")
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
    if app.get("tunnel"):
        return "Tunnels SSH"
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
    if app.get("tunnel") or not (folder / "package.json").exists():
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
    # le dossier d'un tunnel est le dossier personnel : tout programme y ressemblerait
    e = ports.get(app["port"]) if app["port"] and not app.get("tunnel") else None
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


# ---------- http ou https ----------
schemes = {}  # (port, processus) -> "http", "https", ou "" si localhost ne répond pas


def probe(port):
    """Tente une ouverture TLS : c'est la seule façon de savoir quelle adresse donner au navigateur."""
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE  # rien n'est envoyé, un certificat local suffit
    for host in ("127.0.0.1", "::1"):
        try:
            s = socket.create_connection((host, port), timeout=1.5)
        except OSError:
            continue
        with s:
            try:
                with ctx.wrap_socket(s):
                    return "https"
            except ssl.SSLError as e:
                return "https" if "ALERT" in (e.reason or "") else "http"  # une alerte TLS vient d'un serveur TLS
            except OSError:
                return "http"
    return ""


def scheme(port, ports):
    """Réponse gardée tant que le même programme tient le port. « http » en attendant le premier essai."""
    key = (port, frozenset(ports[port]["pids"]))
    if key not in schemes:
        for old in [k for k in list(schemes) if k[0] == port or k[0] not in ports]:
            schemes.pop(old, None)
        schemes[key] = "http"
        threading.Thread(target=lambda: schemes.update({key: probe(port)}), daemon=True).start()
    return schemes.get(key, "http")


# port habituel d'un service, et s'il s'ouvre dans un navigateur
SERVICES = {"apache2": (80, True), "nginx": (80, True), "caddy": (80, True), "jenkins": (8080, True), "grafana-server": (3000, True),
            "mysql": (3306, False), "mariadb": (3306, False), "postgresql": (5432, False), "redis-server": (6379, False),
            "mongod": (27017, False), "memcached": (11211, False), "rabbitmq-server": (5672, False)}


def service_port(name, ports):
    """Le port n'est donné que s'il est ouvert : un service peut être réglé autrement."""
    port, web = SERVICES.get(name.removesuffix(".service"), (None, False))
    if port not in ports:
        return {"port": None, "web": web, "scheme": ""}
    return {"port": port, "web": web, "scheme": scheme(port, ports) if web else ""}


def scan():
    """État complet, et les processus de chaque app."""
    cfg, procs, ports = load(), processes(), listeners()
    states = units([f(a["id"]) for a in cfg["apps"] for f in (unit, install_unit, share_unit)])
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
        apps.append({**a, "needs": a.get("needs", []), "git": None if a.get("tunnel") else git_of(a["cwd"]), "share": share_of(a, states.get(share_unit(a["id"]), {}).get("ActiveState")),
                     "exposed": [n for n in opened if ports[n]["public"]], "tunnel": (tunnel := tunnel_info(a, state, ports)), "state": state, "ports": opened, "schemes": {n: "" if tunnel and not tunnel["web"] else scheme(n, ports) for n in opened}, "count": len(mine | ext), "group": group_of(a),
                     **mesures.of(mine | ext), "uptime": uptime(mine | ext, procs), "install": install, "manager": pm, "install_failed": inst == "failed",
                     "taken": state in ("stopped", "failed") and a["port"] in ports})
    others = []
    for n, e in sorted(ports.items()):
        mine = sorted(e["pids"] & procs.keys())
        if n not in owned and n != PORT and mine and not any(f"{PREFIX}{x}" in procs[mine[0]]["cgroup"] for x in ("partage-", "bases")):
            p = procs[mine[0]]
            others.append({"port": n, "cmd": " ".join(p["argv"])[:300], "cwd": p["cwd"], "public": e["public"], "scheme": scheme(n, ports)})
    names = cfg.get("services", [])
    services = [{"name": n, "active": s.get("ActiveState") == "active", "desc": s.get("Description", ""), **(where := service_port(n, ports)), "explore": where["port"] in bases.BASES}
                for n, s in units([f"{x}.service" for x in names], user=False).items() if s.get("LoadState") == "loaded"]
    return {"apps": apps, "categories": cfg.get("categories", []), "others": others, "services": services, "machine": machine(),
            "series": {k: series[k] for k in ("id", "running", "title", "step", "errors")}}, pids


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


def launch(app, u, title, cmd, alert=False, extra=()):
    run("systemctl", "--user", "reset-failed", u)
    # même étiquette pour l'app et son installation : un seul journal
    r = run("systemd-run", "--user", f"--unit={u}", f"--description={title}",
            f"--working-directory={app['cwd']}", "-p", "TimeoutStopSec=10", "-p", "Type=exec",
            "-p", f"SyslogIdentifier={unit(app['id'])}", "-E", f"PATH={LOGIN_PATH}",
            "-E", "PYTHONUNBUFFERED=1", *extra,
            *(["-p", f"ExecStopPost={ICI / 'alerte.sh'}", "-E", f"SETTINGER_ID={PREFIX}{app['id']}",
               "-E", f"SETTINGER_NOM={app['name']}"] if alert else []),
            "--", "/bin/bash", "-c", cmd)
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
        raise Erreur(f"{pm} est introuvable dans un nouveau terminal. Installe-le, puis réessaie.")
    u = unit(app["id"])
    if busy_installing(app):
        raise Erreur("L'installation est déjà en cours.")
    if units([u])[u].get("ActiveState") in ("active", "activating") or external(app, listeners(), processes()):
        raise Erreur("Arrête l'app avant d'installer ses dépendances.")
    if shutil.disk_usage(app["cwd"]).free < 1e9:
        raise Erreur("Moins de 1 Go libre sur le disque. Libère de la place avant d'installer.")
    launch(app, install_unit(app["id"]), f"Settinger : dépendances de {app['name']}", f"{pm} install")


def mark(app):
    return MARQUES / f"{PREFIX}{app['id']}.arret"


def check_command(app):
    """Dit clairement ce qui manque, au lieu d'un échec expliqué seulement dans le journal."""
    word = re.match(r"\s*(?:\w+=\S*\s+)*([\w./~+-]+)(?=\s|$)", app["cmd"])
    if not word or word.group(1).startswith("~"):
        return  # forme plus complexe : bash s'en charge
    word = word.group(1)
    r = subprocess.run(["/bin/bash", "-c", 'type -- "$1"', "bash", word], cwd=app["cwd"], env={**os.environ, "PATH": LOGIN_PATH},
                       capture_output=True, timeout=10)
    if r.returncode:
        help = f" Pour l'installer : npm install -g {word}" if word in ("pnpm", "yarn", "bun") else ""
        raise Erreur(f"« {word} » est introuvable.{help or ' Installe-le ou corrige la commande.'}")
    folder = Path(app["cwd"])
    if word in ("npm", "pnpm", "yarn", "bun") and re.search(r"\s(run|start|dev)\b", app["cmd"]) and not re.search(r"\s(-C|--dir|--prefix|--cwd)\b", app["cmd"]):
        if not any((p / "package.json").is_file() for p in (folder, *folder.parents)):
            raise Erreur(f"Aucun package.json dans {app['cwd']} : ce dossier ne contient pas de projet à lancer.")


def start(app):
    if busy_installing(app):
        raise Erreur("Attends la fin de l'installation des dépendances.")
    if app["port"] and app["port"] in listeners():
        raise Erreur(f"Le port {app['port']} est déjà occupé. Arrête d'abord ce qui l'utilise.")
    if not Path(app["cwd"]).is_dir():
        raise Erreur(f"Dossier introuvable : {app['cwd']}")
    bound, here = (), "localhost"
    if app.get("tunnel"):  # réécrite à chaque fois : le serveur a pu être retiré ou renommé
        if app["tunnel"].get("reverse"):
            target = shared_app(app["tunnel"], load()["apps"])
            ports = listeners()
            check_target(target, app["tunnel"]["local"], ports, processes())
            here = "127.0.0.1" if ports[app["tunnel"]["local"]]["v4"] else "[::1]"  # l'adresse vérifiée, pas « localhost »
            # si l'app s'arrête, le tunnel aussi : un autre programme pourrait reprendre son port.
            # SIGKILL : ssh sort en erreur sur SIGTERM, l'arrêt passerait pour une panne.
            bound = ("-p", f"BindsTo={unit(target['id'])}", "-p", f"After={unit(target['id'])}", "-p", "KillSignal=SIGKILL", "-p", "SuccessExitStatus=SIGKILL")
        app = {**app, "cmd": acces.commande_tunnel(app["tunnel"], app["port"], acces.serveurs(acces.lire_config()), here)}
        reasons.pop(app["id"], None)
    check_command(app)
    run("systemctl", "--user", "reset-failed", install_unit(app["id"]))
    mark(app).unlink(missing_ok=True)
    launch(app, unit(app["id"]), f"Settinger : {app['name']}", app["cmd"], alert=load().get("alerts", True), extra=bound)


def stop(app):
    if busy_installing(app):
        run("systemctl", "--user", "stop", install_unit(app["id"]))
        run("systemctl", "--user", "reset-failed", install_unit(app["id"]))
        return
    u = unit(app["id"])
    if units([u])[u].get("ActiveState") in ("active", "activating", "deactivating"):
        MARQUES.mkdir(parents=True, exist_ok=True)
        mark(app).touch()  # arrêt voulu : pas d'alerte
        r = run("systemctl", "--user", "stop", u)
        if r.returncode:
            raise Erreur(r.stderr.strip())
    else:
        procs = processes()
        roots = external(app, listeners(), procs)
        if roots:
            kill_tree(roots, procs)
    run("systemctl", "--user", "reset-failed", u)


# ---------- démarrage dans l'ordre ----------
series = {"id": 0, "running": False, "title": "", "step": "", "errors": [], "cancel": False}
series_lock = threading.Lock()


def in_order(ids, apps):
    """Les apps demandées et tout ce dont elles ont besoin, chaque besoin avant celle qui l'attend."""
    out = []

    def visit(key):
        if key in out or key.startswith("app:") and key[4:] not in apps:
            return
        if key.startswith("app:"):
            for n in apps[key[4:]].get("needs", []):
                visit(n)
        out.append(key)

    for i in ids:
        visit(f"app:{i}")
    return out


def wait_ready(app):
    u, end = unit(app["id"]), time.time() + 90
    while time.time() < end:
        if series["cancel"]:
            raise Erreur("annulé")
        state = units([u])[u].get("ActiveState")
        if state not in ("active", "activating"):
            raise Erreur("s'est arrêtée au démarrage, voir son journal")
        if app["port"] in listeners() if app["port"] else state == "active":
            if app["port"]:
                return
            time.sleep(1.5)  # sans port, on vérifie seulement qu'elle ne s'arrête pas aussitôt
            if units([u])[u].get("ActiveState") == "active":
                return
        time.sleep(0.5)
    raise Erreur(f"n'a pas ouvert son port {app['port']} en 90 s")


def start_series(act, ids, title):
    apps = {a["id"]: a for a in load()["apps"]}
    with series_lock:
        if series["running"]:
            raise Erreur(f"{series['title']} est déjà en cours.")
        series.update(id=series["id"] + 1, running=True, title=title, step="", errors=[], cancel=False)
    keys = in_order(ids, apps)
    if act == "stop":
        keys = [k for k in reversed(keys) if k.startswith("app:") and k[4:] in ids]
    threading.Thread(target=run_series, args=(act, keys, apps), daemon=True).start()


def run_series(act, keys, apps):
    failed = set()
    try:
        for n, key in enumerate(keys, 1):
            if series["cancel"]:
                break
            kind, _, ref = key.partition(":")
            app = apps.get(ref) if kind == "app" else None
            name = app["name"] if app else ref
            series["step"] = f"{name} ({n} sur {len(keys)})"
            try:
                if kind == "service":
                    s = units([f"{ref}.service"], user=False)[f"{ref}.service"].get("ActiveState")
                    if s != "active":
                        service_action({"name": ref, "action": "start"})
                    continue
                now = next(a for a in scan()[0]["apps"] if a["id"] == ref)
                on = now["state"] in ("running", "external", "starting")
                if act == "stop":
                    if on:
                        stop(app)
                    continue
                if blocked := [b for b in app.get("needs", []) if b in failed]:
                    names = ", ".join(apps[b[4:]]["name"] if b.startswith("app:") else b[8:] for b in blocked)
                    raise Erreur(f"pas démarrée, elle attend {names}")
                if not on:
                    if now["install"]:
                        raise Erreur("ses dépendances ne sont pas installées")
                    start(app)
                if now["state"] != "external":
                    wait_ready(app)
            except Erreur as e:
                failed.add(key)
                if not series["cancel"]:
                    series["errors"].append(f"{name} : {e}")
            except Exception as e:
                failed.add(key)
                series["errors"].append(f"{name} : erreur interne, {e}")
            finally:
                recent["at"] = 0.0
    finally:
        series.update(running=False, step="")


def cancel_series(d):
    series["cancel"] = True


# ---------- git ----------
git_cache, git_lock = {}, threading.Lock()


def git_of(cwd):
    """Dernier état connu ; il est relu en arrière-plan au plus toutes les 20 s."""
    old = git_cache.get(cwd)
    if (not old or time.monotonic() - old["at"] > 20) and not (old and old["busy"]):
        entry = git_cache[cwd] = {"at": time.monotonic(), "busy": True, "state": old and old["state"]}

        def read():
            with git_lock:  # un seul git à la fois
                try:
                    entry["state"] = projets.etat_git(cwd)
                finally:
                    entry.update(busy=False, at=time.monotonic())
        threading.Thread(target=read, daemon=True).start()
    return git_cache[cwd]["state"]


def detect(q):
    path = q.get("path", [""])[0].strip()
    folder = Path(path).expanduser() if path else None
    if not folder or not folder.is_absolute() or not folder.is_dir():
        return {"exists": False, "name": "", "choices": []}
    return {"exists": True, "name": folder.name, "choices": projets.detecter(folder)}


def app_action(d):
    app, act = get_app(d.get("id")), d.get("action")
    if act == "start":
        if app.get("needs"):
            return start_series("start", [app["id"]], f"Démarrage de {app['name']}")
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
            for a in cfg["apps"]:
                a["needs"] = [n for n in a.get("needs", []) if n != f"app:{app['id']}"]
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
        found = re.findall(rf"https?://(?:127\.0\.0\.1|localhost):{app['port']}/\S*token=\w+", text)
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
packages_cache = {}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9._,-]+\])?((==|>=|<=|~=|<|>)[A-Za-z0-9.*]+)?")


def project(path=None):
    path = str(known_project(path)) if path else load().get("packages_project")
    if not path:
        raise Erreur(f"Aucun projet de packages choisi. Indique son dossier dans « packages_project », dans {CONFIG}")
    p = Path(path).expanduser()
    if not (p / "pyproject.toml").exists():
        raise Erreur(f"Pas de pyproject.toml dans {p}")
    return p


def packages(path=None):
    root = project(path)
    conf = tomllib.loads((root / "pyproject.toml").read_text())
    site = next(iter((root / ".venv/lib").glob("python3*/site-packages")), None)
    installed = {}
    if site:
        key = (str(site), site.stat().st_mtime_ns)
        if key not in size_cache:
            size_cache.clear()
            size_cache[key] = distributions(site)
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
    root, act = project(d.get("path")), d.get("action")
    state = packages(d.get("path"))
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
    begin(title, root, steps)


def begin(title, root, steps):
    """Lance des étapes (commandes ou fonctions) l'une après l'autre, avec un seul journal."""
    with job_lock:
        if job["running"]:
            raise Erreur("Une autre opération est en cours. Attends qu'elle se termine.")
        job.update(running=True, title=title, log="", ok=None)
    threading.Thread(target=work, args=(root, steps), daemon=True).start()


def say(text):
    job["log"] = (job["log"] + text)[-40000:]


FICHIERS = ("pyproject.toml", "uv.lock", "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock",
            "bun.lockb", "pubspec.yaml", "pubspec.lock")


def work(root, steps):
    ok = False
    try:
        backup = {root / f: (root / f).read_bytes() for f in FICHIERS if (root / f).exists()}
        for s in steps:
            if callable(s):
                s()
                continue
            say("$ " + " ".join([Path(s[0]).name, *s[1:]]) + "\n")
            p = subprocess.Popen(s, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                                 stdin=subprocess.DEVNULL, env={**os.environ, "PATH": LOGIN_PATH, "NO_COLOR": "1", "CI": "1"})
            for line in p.stdout:
                say(line)
            if p.wait():
                for f, data in backup.items():
                    if f.read_bytes() != data:
                        f.write_bytes(data)
                say("\nÉchec. La liste des packages a été remise comme avant.\n")
                break
        else:
            ok = True
    except Exception as e:
        say(f"\n{e}\n")
    finally:
        size_cache.clear()
        packages_cache.pop(str(root), None)
        weigh(force=str(root))
        job.update(running=False, ok=ok)


# ---------- projets du disque ----------
disk = {"scanning": False, "at": 0.0, "projects": {}, "caches": []}
disk_lock = threading.Lock()
weights = {}  # dossier -> (date de modification, (taille, place rendue))
CACHES = [  # (id, nom, dossier, commande qui le vide ; None : on efface le dossier ; False : à ne pas vider ici)
    ("npm", "npm", ".npm/_cacache", None), ("pnpm", "pnpm, index", ".cache/pnpm", None),
    ("pnpm-store", "pnpm, fichiers partagés", ".local/share/pnpm/store", ["pnpm", "store", "prune"]),
    ("yarn", "Yarn", ".cache/yarn", None), ("pip", "pip", ".cache/pip", None), ("uv", "uv", ".cache/uv", ["uv", "cache", "clean"]),
    ("pub", "Flutter et Dart", ".pub-cache/hosted", False), ("gradle", "Gradle", ".gradle/caches", False)]


def scan_roots(cfg):
    roots = [Path(x).expanduser() for x in cfg.get("scan_roots") or ["~/Documents/GitHub"]]
    extra = [Path(a["cwd"]) for a in cfg["apps"]] + ([Path(cfg["packages_project"]).expanduser()] if cfg.get("packages_project") else [])
    roots += [e for e in extra if not any(e.is_relative_to(x) for x in roots)]
    return [x for x in dict.fromkeys(roots) if x.is_dir()]


def weigh(force=None):
    """Cherche les projets et pèse leurs dépendances. `force` : dossier à repeser, "" pour tous."""
    with disk_lock:
        disk["scanning"] = True
        try:
            found = projets.chercher(scan_roots(load()))
            for p in found.values():
                items = []
                for a in p["artifacts"]:
                    try:
                        stamp = os.stat(a).st_mtime_ns
                    except OSError:
                        continue
                    if a not in weights or weights[a][0] != stamp or force is not None and a.startswith(force):
                        weights[a] = (stamp, projets.poids(a))
                    items.append({"path": a, "what": projets.nature(a), "size": weights[a][1][0], "free": weights[a][1][1]})
                p["artifacts"] = items
            caches = [{"id": i, "name": n, "path": str(HOME / d), "size": projets.poids(HOME / d)[0], "clean": c is not False}
                      for i, n, d, c in CACHES if (HOME / d).is_dir()]
            disk.update(projects=found, caches=caches, at=time.time())
        finally:
            disk["scanning"] = False


def disk_status(q):
    if not disk["scanning"] and not job["running"] and time.time() - disk["at"] > 600:
        disk["scanning"] = True
        threading.Thread(target=weigh, daemon=True).start()
    cfg = load()
    rows = [{"path": f, "name": Path(f).name, "kinds": p["kinds"], "artifacts": p["artifacts"], "modified": p["modified"],
             "size": sum(a["size"] for a in p["artifacts"]), "free": sum(a["free"] for a in p["artifacts"])}
            for f, p in disk["projects"].items()]
    return {"scanning": disk["scanning"], "at": disk["at"], "projects": rows, "caches": disk["caches"],
            "roots": cfg.get("scan_roots") or ["~/Documents/GitHub"], "free": shutil.disk_usage(HOME).free, "job": dict(job)}


def disk_action(d):
    act = d.get("action")
    if act == "scan":
        if not disk["scanning"]:
            disk["scanning"] = True
            threading.Thread(target=weigh, args=("",), daemon=True).start()
    elif act == "roots":
        roots = [str(x).strip() for x in d.get("roots") or [] if str(x).strip()]
        for x in roots:
            if not Path(x).expanduser().is_absolute() or not Path(x).expanduser().is_dir():
                raise Erreur(f"Dossier introuvable : {x}")
        with config_lock:
            cfg = load()
            cfg["scan_roots"] = roots
            save(cfg)
        disk["at"] = 0.0
    elif act == "clean":
        clean(d.get("paths") or [])
    elif act == "cache":
        cache = next((c for c in CACHES if c[0] == d.get("id") and c[3] is not False), None)
        if not cache:
            raise Erreur("Ce cache ne peut pas être vidé ici.")
        _, name, folder, cmd = cache
        if cmd and not shutil.which(cmd[0], path=LOGIN_PATH):
            raise Erreur(f"{cmd[0]} est introuvable dans un nouveau terminal. Installe-le, puis réessaie.")
        begin(f"Vidage du cache {name}", HOME, [[shutil.which(cmd[0], path=LOGIN_PATH), *cmd[1:]] if cmd else lambda: erase([HOME / folder])])
    else:
        raise Erreur("Action inconnue.")


SHELLS = ("bash", "zsh", "sh", "fish", "dash")


def check_unused(folder, procs):
    """Refuse de toucher aux dépendances d'un projet dont un programme tourne."""
    for pid, p in procs.items():
        name = Path(p["argv"][0].lstrip("-")).name
        if name in SHELLS and len(p["argv"]) == 1:
            continue
        if inside(p["cwd"], str(folder)) or p["argv"][0].startswith(f"{folder}/"):
            raise Erreur(f"{Path(folder).name} est en cours d'utilisation ({name}). Arrête-le d'abord.")


def clean(paths):
    known = {a["path"]: f for f, p in disk["projects"].items() for a in p["artifacts"]}
    if not paths or any(p not in known for p in paths):
        raise Erreur("La liste a changé. Relance l'analyse.")
    procs = processes()
    for p in paths:
        check_unused(known[p], procs)
        if why := projets.recreable(p):
            raise Erreur(f"{p} n'a pas été supprimé : {why}.")
    n = len({known[p] for p in paths})
    begin(f"Nettoyage de {n} projet{'s' if n > 1 else ''}", Path(known[paths[0]]), [lambda: erase(map(Path, paths))])


def erase(folders):
    for f in folders:
        before = shutil.disk_usage(HOME).free
        say(f"Suppression de {f}\n")
        shutil.rmtree(f)
        say(f"  {max(0, shutil.disk_usage(HOME).free - before) / 1e6:.0f} Mo libérés\n")


def known_project(path):
    if path not in disk["projects"]:
        if not disk["at"]:
            weigh()
        if path not in disk["projects"]:
            raise Erreur("Projet introuvable. Relance l'analyse depuis la page Packages.")
    return Path(path)


def tool(folder, kind):
    """(nom de l'outil, commande de base ou None s'il manque)"""
    if kind == "python":
        if (folder / "uv.lock").exists():
            return "uv", shutil.which("uv", path=LOGIN_PATH)
        return "pip", shutil.which("python3", path=LOGIN_PATH)
    name = projets.gestionnaire(folder) if kind == "node" else "flutter"
    return name, shutil.which(name, path=LOGIN_PATH)


def weigh_packages(folder, kind):
    """Liste gardée en mémoire tant que rien n'a changé : la page la redemande toutes les 2 s."""
    env = projets.venv(folder)
    watched = [folder / f for f in (*FICHIERS, "requirements.txt", "node_modules", "node_modules/.package-lock.json", "node_modules/.modules.yaml")]
    watched += (env / "lib").glob("python3*/site-packages") if env else []
    key = (kind, tuple((str(f), f.stat().st_mtime_ns) for f in watched if f.exists()))
    if packages_cache.get(str(folder), {}).get(kind, (None,))[0] != key:
        packages_cache.setdefault(str(folder), {})[kind] = (key, projets.LISTES[kind](folder))
    return packages_cache[str(folder)][kind][1]


def project_detail(q):
    folder = known_project(q.get("path", [""])[0])
    p = disk["projects"][str(folder)]
    sections = []
    for kind in p["kinds"]:
        name, exe = tool(folder, kind)
        items = weigh_packages(folder, kind)
        sections.append({"kind": kind, "tool": name, "available": bool(exe), "packages": sorted(items, key=lambda x: -x["size"])})
    groups = "python" in p["kinds"] and (folder / "uv.lock").exists() and bool(projets.lire_toml(folder / "pyproject.toml").get("dependency-groups"))
    return {"path": str(folder), "name": folder.name, "sections": sections, "artifacts": p["artifacts"], "groups": groups,
            "free": shutil.disk_usage(folder).free, "job": dict(job)}


NOM_NODE = re.compile(r"(@[a-z0-9][\w.-]*/)?[a-z0-9][\w.-]*(@[\w.^~*-]+)?", re.I)
NOM_DART = re.compile(r"[a-z_][a-z0-9_]*(:\^?[\w.+-]+)?")


def project_action(d):
    folder, kind, act = known_project(d.get("path")), d.get("kind"), d.get("action")
    if kind not in disk["projects"][str(folder)]["kinds"]:
        raise Erreur("Ce projet n'utilise pas cet outil.")
    name, exe = tool(folder, kind)
    if not exe:
        raise Erreur(f"{name} est introuvable dans un nouveau terminal. Installe-le, puis réessaie.")
    if act != "remove" and shutil.disk_usage(folder).free < 1e9:
        raise Erreur("Moins de 1 Go libre sur le disque. Libère de la place avant d'installer.")
    pack, dev = str(d.get("name") or "").strip(), bool(d.get("dev"))
    if act in ("add", "remove"):
        if not {"node": NOM_NODE, "python": NAME, "flutter": NOM_DART}[kind].fullmatch(pack):
            raise Erreur("Nom de package invalide.")
        title = f"{'Ajout' if act == 'add' else 'Retrait'} de {pack} dans {folder.name}"
    elif act == "install":
        title = f"Installation des dépendances de {folder.name}"
    else:
        raise Erreur("Action inconnue.")
    add, steps = act == "add", []
    if kind == "node":
        if act == "install":
            args = ["install"]
        else:
            args = [("install" if name == "npm" else "add") if add else ("uninstall" if name == "npm" else "remove")]
            args += (["-D"] if add and dev else []) + (["-w"] if name == "pnpm" and (folder / "pnpm-workspace.yaml").exists() else []) + [pack]
        steps = [[exe, *args]]
    elif kind == "flutter":
        steps = [[exe, "pub", *(["get"] if act == "install" else [act, f"dev:{pack}" if add and dev else pack])]]
    elif name == "uv":
        steps = [[exe, *(["sync"] if act == "install" else [act, pack])]]
    else:
        env = projets.venv(folder)
        if not env:
            if act == "remove":
                raise Erreur("Ce projet n'a pas d'environnement Python.")
            env = folder / ".venv"
            steps.append([exe, "-m", "venv", ".venv"])
        py = [str(env / "bin/python"), "-m", "pip"]
        if act == "install":
            files = [f for f in ("requirements.txt",) if (folder / f).exists()]
            steps.append([*py, "install", *(["-r", files[0]] if files else ["-e", "."])])
        else:
            steps.append([*py, "install", pack] if add else [*py, "uninstall", "-y", pack])
    if act != "add":
        check_unused(folder, processes())
    begin(title, folder, steps)


# ---------- git et SSH ----------
repos_cache = {"at": 0.0, "roots": None, "paths": []}


def repos():
    roots = scan_roots(load())
    if repos_cache["roots"] != roots or time.monotonic() - repos_cache["at"] > 60:
        repos_cache.update(roots=roots, paths=acces.depots(roots), at=time.monotonic())
    return repos_cache["paths"]


def access(q):
    hosts, identities = acces.serveurs(acces.lire_config()), load().get("identities", [])
    found = [acces.juger(acces.lire_depot(p), identities, hosts) for p in repos()]
    base = acces.lire_depot(HOME)  # réglage général
    return {"identities": identities, "repos": found, "default": {"name": base["name"], "email": base["email"]},
            "keys": acces.cles(hosts), "hosts": hosts, "terminal": bool(acces.terminal())}


def save_identity(d):
    v = {k: " ".join(str(d.get(k) or "").split()) for k in ("label", "name", "email", "host")}
    if not v["label"] or not v["name"]:
        raise Erreur("Le titre et le nom sont obligatoires.")
    if any(len(x) > 120 for x in v.values()) or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+", v["email"]):
        raise Erreur("Adresse e-mail invalide.")
    if v["host"] and v["host"] not in [h["alias"] for h in acces.serveurs(acces.lire_config())]:
        raise Erreur("Ce serveur SSH n'existe plus.")
    owners = list(dict.fromkeys(re.findall(r"[\w.-]+", str(d.get("owners") or ""))))
    with config_lock:
        cfg = load()
        known = cfg.setdefault("identities", [])
        for i in known:
            if i["id"] != d.get("id"):
                if i["email"].lower() == v["email"].lower():
                    raise Erreur(f"Cette adresse est déjà celle de « {i['label']} ».")
                if both := {o.lower() for o in owners} & {o.lower() for o in i["owners"]}:
                    raise Erreur(f"Le compte {both.pop()} est déjà rattaché à « {i['label']} ».")
        new = {"id": d.get("id") or uuid.uuid4().hex[:8], **v, "owners": owners}
        if any(i["id"] == new["id"] for i in known):
            cfg["identities"] = [new if i["id"] == new["id"] else i for i in known]
        elif d.get("id"):
            raise Erreur("Cette identité n'existe plus.")
        else:
            known.append(new)
        save(cfg)


def access_action(d):
    act, alias = d.get("action"), str(d.get("alias") or "")
    if act == "identity":
        save_identity(d)
    elif act == "identity-delete":
        with config_lock:
            cfg = load()
            cfg["identities"] = [i for i in cfg.get("identities", []) if i["id"] != d.get("id")]
            save(cfg)
    elif act == "apply":
        identity = next((i for i in load().get("identities", []) if i["id"] == d.get("id")), None)
        if not identity or d.get("path") not in repos():
            raise Erreur("Projet ou identité introuvable. Recharge la page.")
        acces.appliquer(d["path"], identity, acces.serveurs(acces.lire_config()))
    elif act == "key":
        acces.creer_cle(d)
    elif act == "host":
        acces.enregistrer_serveur(d)
    elif act == "host-delete":
        acces.retirer_serveur(alias)
    elif act == "tunnel":
        save_tunnel(d)
    elif act == "test":
        return acces.tester(alias, acces.serveurs(acces.lire_config()))
    elif act == "terminal":
        acces.ouvrir(alias, acces.serveurs(acces.lire_config()))
    else:
        raise Erreur("Action inconnue.")


# ---------- explorer une base, partager une app ----------
def explore(d):
    st = snapshot()[0]
    if d.get("service"):
        s = next((s for s in st["services"] if s["name"] == d["service"] and s["explore"]), None)
        if s:
            return {"url": bases.ouvrir(s["port"], s["port"], f"{PREFIX}bases", MARQUES)}
    else:
        a = next((a for a in st["apps"] if a["id"] == d.get("id") and a["tunnel"] and a["tunnel"]["explore"]), None)
        if a and a["state"] == "running":
            return {"url": bases.ouvrir(a["tunnel"]["remote"], a["port"], f"{PREFIX}bases", MARQUES)}
    raise Erreur("Cette base n'est pas en marche.")


PORTS_PARTAGE = range(7100, 7200)  # plage fixe : une seule règle de pare-feu suffit


def share_unit(app_id):
    return f"{PREFIX}partage-{app_id}.service"


def share_file(app_id):
    return MARQUES / f"{PREFIX}partage-{app_id}.json"


def share_of(app, active):
    """Partage en cours, sans son code."""
    if active not in ("active", "failed"):
        return None
    if active == "failed":
        return {"locked": True}
    try:
        r = json.loads(share_file(app["id"]).read_text())
    except (OSError, ValueError):
        return None
    return {"locked": False, "url": f"http://{r['ip']}:{r['port']}", "until": r["fin"]}


def networks():
    """Adresses de ce PC visibles par d'autres appareils, hors réseaux de Docker et de machines virtuelles."""
    out = []
    for i in json.loads(run("ip", "-j", "-4", "addr").stdout or "[]"):
        name = i.get("ifname", "")
        if i.get("operstate") == "DOWN" or re.match(r"lo$|docker|br-|veth|virbr|lxc|lxd", name):
            continue
        for a in i.get("addr_info", []):
            if a.get("scope") == "global":
                tail = name.startswith("tailscale")
                net = str(ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}").network)
                out.append({"ip": a["local"], "tailscale": tail, "rule": f"in on {name}" if tail else f"from {net}"})
    return out


def share_info(q):
    app = get_app(q.get("id", [""])[0])
    state = units([share_unit(app["id"])])[share_unit(app["id"])].get("ActiveState")
    out = {"networks": networks(), "share": share_of(app, state), "code": None, "link": None, "firewall": None}
    if state == "active" and out["share"]:
        r = json.loads(share_file(app["id"]).read_text())
        out.update(code=r["code"], link=f"{out['share']['url']}/__settinger__/ouvrir?cle={r['cle']}")
    try:
        out["firewall"] = bool(re.search(r"^ENABLED=yes", Path("/etc/ufw/ufw.conf").read_text(), re.M))
    except OSError:
        pass
    return out


def stop_share(app_id):
    run("systemctl", "--user", "stop", share_unit(app_id))
    run("systemctl", "--user", "reset-failed", share_unit(app_id))
    share_file(app_id).unlink(missing_ok=True)


def share_action(d):
    app = get_app(d.get("id"))
    if d.get("action") == "stop":
        return stop_share(app["id"])
    if d.get("action") != "start":
        raise Erreur("Action inconnue.")
    if app.get("tunnel"):
        raise Erreur("Un tunnel ne se partage pas : il mène à un serveur privé.")
    if Path(app["cwd"]).expanduser().resolve().is_relative_to(ICI):
        raise Erreur("Settinger ne se partage pas : elle peut lancer des commandes sur ce PC.")
    now = next(a for a in snapshot()[0]["apps"] if a["id"] == app["id"])
    if now["state"] == "external":
        raise Erreur("Cette app a été lancée depuis un terminal. Relance-la ici pour la partager.")
    port = app["port"] if app["port"] in now["ports"] else next(iter(now["ports"]), None)
    if now["state"] != "running" or not port:
        raise Erreur("Démarre l'app avant de la partager.")
    check_target(app, port, listeners(), processes())
    kind = probe(port)
    if not kind:
        raise Erreur("L'app ne répond pas sur localhost.")
    if d.get("ip") not in [n["ip"] for n in networks()]:
        raise Erreur("Cette adresse n'existe plus sur ce PC. Choisis-en une autre.")
    if d.get("hours") not in (1, 4, 8):
        raise Erreur("Durée invalide.")
    stop_share(app["id"])
    used = listeners()
    public = next((p for p in PORTS_PARTAGE if p not in used), None)
    if not public:
        raise Erreur("Aucun port libre pour le partage.")
    end = d["hours"] * 3600
    bases.ecrire(share_file(app["id"]), {"ip": d["ip"], "port": public, "cible": port, "schema": kind, "code": f"{secrets.randbelow(10**6):06}",
                                         "cle": secrets.token_urlsafe(32), "session": secrets.token_urlsafe(32), "fin": time.time() + end})
    # BindsTo : si l'app s'arrête, le partage aussi. Un autre programme pourrait reprendre son port.
    r = run("systemd-run", "--user", f"--unit={share_unit(app['id'])}", f"--description=Settinger : partage de {app['name']}", "-p", f"BindsTo={unit(app['id'])}",
            "-p", f"After={unit(app['id'])}", "-p", f"RuntimeMaxSec={end + 60}", "--", sys.executable, "-B", str(ICI / "partage.py"), str(share_file(app["id"])))
    for _ in range(40):
        if r.returncode or bases.repond(d["ip"], public):
            break
        time.sleep(0.1)
    else:
        r.returncode = 1
    if r.returncode:
        stop_share(app["id"])
        raise Erreur(r.stderr.strip() or "Le partage n'a pas démarré.")


# ---------- Docker et .env ----------
def docker_status(q):
    if why := conteneurs.absence():
        return {"off": why, "containers": []}
    ports = listeners()
    return {"off": None, "containers": [{**c, "schemes": {n: scheme(n, ports) for n in c["ports"] if n in ports}} for c in conteneurs.conteneurs()]}


def docker_usage(q):
    return None if conteneurs.absence() else {**conteneurs.place(), "free": shutil.disk_usage(HOME).free}


env_cache = {"at": 0.0, "roots": None, "found": {}}


def env_files():
    cfg = load()
    roots = scan_roots(cfg)
    if env_cache["roots"] != roots or time.monotonic() - env_cache["at"] > 30:
        env_cache.update(roots=roots, found=variables.dossiers(roots), at=time.monotonic())
    # le dossier d'une app compte aussi s'il est ailleurs
    apps = {a["cwd"]: names for a in cfg["apps"] if not a.get("tunnel") and (names := variables.fichiers(a["cwd"]))}
    return {**env_cache["found"], **apps}


def env_status(q):
    """Tous les dossiers, ou seulement celui demandé par la fiche d'une app."""
    only = q.get("path", [None])[0]
    return {"projects": [variables.resume(f, names) for f, names in sorted(env_files().items()) if only in (None, f)]}


def env_compare(q):
    return variables.detail(env_files(), *(q.get(k, [""])[0] for k in ("path", "a", "b")))


# ---------- HTTP ----------
GET = {"/api/status": lambda q: status(), "/api/resources": lambda q: resources(), "/api/packages": lambda q: packages(q.get("path", [None])[0]),
       "/api/disk": disk_status, "/api/project": project_detail, "/api/detect": detect, "/api/access": access, "/api/env": env_status, "/api/share": share_info, "/api/env/compare": env_compare,
       "/api/docker": docker_status, "/api/docker/usage": docker_usage, "/api/docker/logs": lambda q: {"text": conteneurs.journal(q.get("id", [""])[0])},
       "/api/logs": lambda q: logs(q.get("id", [""])[0])}
POST = {"/api/app": app_action, "/api/app/save": save_app, "/api/category": category_action, "/api/port/stop": stop_port,
        "/api/service": service_action, "/api/packages": package_job, "/api/disk": disk_action, "/api/project": project_action,
        "/api/series/cancel": cancel_series, "/api/access": access_action, "/api/docker": conteneurs.agir, "/api/explore": explore, "/api/share": share_action}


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
