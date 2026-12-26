"""Projets du disque : détection, poids des dépendances et état git. Lecture seule."""
import json, os, re, subprocess, tomllib
from importlib import metadata
from pathlib import Path

HOME = Path.home()
PROFONDEUR = 8
MANIFESTES = {"package.json": "node", "pubspec.yaml": "flutter", "pyproject.toml": "python", "requirements.txt": "python"}
LOCKS = {"pnpm-lock.yaml": "pnpm", "yarn.lock": "yarn", "bun.lock": "bun", "bun.lockb": "bun"}


def lire(path, limite=200_000):
    try:
        with open(path, errors="replace") as f:
            return f.read(limite)
    except OSError:
        return ""


def lire_json(path):
    try:
        d = json.loads(lire(path, 5_000_000))
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def lire_toml(path):
    try:
        return tomllib.loads(lire(path, 5_000_000))
    except tomllib.TOMLDecodeError:
        return {}


# Réglages qu'un dépôt peut contenir sans pouvoir lancer un programme pendant « git status ».
# Liste fermée : un réglage inconnu (filtre, extension LFS, clone partiel...) empêche la lecture.
REGLAGES_SURS = re.compile(
    r"core\.(repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|precomposeunicode|symlinks|autocrlf|eol|safecrlf"
    r"|quotepath|longpaths|fsmonitor|untrackedcache|hookspath|sshcommand|editor|excludesfile|attributesfile|worktree|sparsecheckout(cone)?)"
    r"|extensions\.(objectformat|refstorage|worktreeconfig)|index\..*|status\..*|init\..*|include\.path|includeif\..*\.path"
    r"|remote\..*\.(url|pushurl|fetch|push|gh-resolved|tagopt|prune|mirror|skipdefaultupdate)|remote\.pushdefault|branch\..*|user\..*|author\..*"
    r"|committer\..*|submodule\..*|pull\..*|push\..*|fetch\..*|merge\..*|rebase\..*|commit\..*|gc\..*|maintenance\..*|color\..*"
    r"|credential\..*|http\..*|url\..*|gui\..*|alias\..*|lfs\.repositoryformatversion|lfs\..*\.(access|locksverify)", re.I)


def git(folder, *args):
    """Lit un dépôt sans verrou, sans son programme fsmonitor et sans rien télécharger."""
    env = {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "", "GIT_TERMINAL_PROMPT": "0"}
    return subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(folder), *args],
                          capture_output=True, text=True, errors="replace", timeout=20, env=env)


def reglages_surs(folder):
    """Vrai si les réglages propres au dépôt sont tous sans danger. Ceux de l'utilisateur sont de confiance."""
    r = git(folder, "config", "--show-scope", "--name-only", "--list", "-z")
    parts = r.stdout.split("\0")
    return r.returncode == 0 and all(REGLAGES_SURS.fullmatch(name) for scope, name in zip(parts[::2], parts[1::2])
                                     if scope not in ("system", "global", "command"))


# ---------- dossiers qu'on peut recréer ----------
def nature(d):
    """Ce que contient un dossier supprimable, ou None si ce n'en est pas un."""
    d = Path(d)
    if d.is_symlink() or not d.is_dir():
        return None
    p, n = d.parent, d.name
    if n == "node_modules":
        return "Dépendances" if (p / "package.json").exists() else None
    if n in (".venv", "venv", "env"):
        return "Dépendances" if (d / "pyvenv.cfg").exists() else None
    if n in (".next", ".nuxt"):
        return "Compilation" if (p / "package.json").exists() else None
    if n == ".dart_tool":
        return "Compilation" if (p / "pubspec.yaml").exists() else None
    if n in ("build", ".gradle"):
        gradle = any((p / f).exists() for f in ("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts"))
        return "Compilation" if gradle or n == "build" and (p / "pubspec.yaml").exists() else None
    return None


NOMS = {"node_modules", ".venv", "venv", "env", ".next", ".nuxt", ".dart_tool", "build", ".gradle"}


def recreable(d):
    """None si le dossier peut être recréé, sinon la raison de ne pas le supprimer."""
    d = Path(d)
    if not nature(d):
        return "ce dossier n'est pas un dossier de dépendances"
    if (d / "pyvenv.cfg").exists() and not (list(d.parent.glob("requirements*.txt")) or (d.parent / "pyproject.toml").exists()):
        return "aucun requirements.txt ni pyproject.toml ne permet de le recréer"
    try:
        r = git(d.parent, "ls-files", "--", d.name)
    except (OSError, subprocess.TimeoutExpired):
        return "git ne répond pas"
    if r.stdout.strip():
        return "il est enregistré dans git"
    return None


def poids(root):
    """(taille sur le disque, place réellement rendue si on le supprime), en octets.

    pnpm et uv partagent leurs fichiers par des liens : un fichier encore utilisé ailleurs ne rend rien.
    """
    total = rendu = 0
    liens, todo = {}, [root]
    while todo:
        try:
            entries = list(os.scandir(todo.pop()))
        except OSError:
            continue
        for e in entries:
            try:
                s = e.stat(follow_symlinks=False)
                if e.is_dir(follow_symlinks=False):
                    todo.append(e.path)
            except OSError:
                continue
            size = s.st_blocks * 512
            if s.st_nlink > 1 and not e.is_dir(follow_symlinks=False):
                seen = liens.setdefault((s.st_dev, s.st_ino), [0, s.st_nlink, size])
                seen[0] += 1
                if seen[0] > 1:
                    continue
            else:
                rendu += size
            total += size
    return total, rendu + sum(size for n, wanted, size in liens.values() if n >= wanted)


def chercher(roots):
    """{dossier: {"kinds", "artifacts": [chemins], "modified"}} pour chaque projet trouvé."""
    out = {}

    def visit(folder, project, depth):
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return
        kinds = {MANIFESTES[e.name] for e in entries if e.name in MANIFESTES}
        if any(e.name in (".venv", "venv", "env") and nature(e.path) for e in entries):
            kinds.add("python")
        if kinds:
            project = out.setdefault(folder, {"kinds": sorted(kinds), "artifacts": [], "modified": 0})
        for e in entries:
            try:
                if e.is_symlink():
                    continue
                if not e.is_dir():
                    if project:
                        project["modified"] = max(project["modified"], e.stat().st_mtime)
                elif project and e.name in NOMS and nature(e.path):
                    if e.path not in project["artifacts"]:
                        project["artifacts"].append(e.path)
                elif not e.name.startswith(".") and e.name not in ("node_modules", "__pycache__") and depth < PROFONDEUR:
                    visit(e.path, project, depth + 1)
            except OSError:
                continue

    for r in roots:
        if str(r) not in out:
            visit(str(r), None, 0)
    return out


# ---------- packages d'un projet ----------
def norm(req):
    m = re.match(r"[A-Za-z0-9._-]+", req)
    return re.sub(r"[-_.]+", "-", m.group()).lower() if m else ""


def gestionnaire(folder):
    return next((m for f, m in LOCKS.items() if (Path(folder) / f).exists()), "npm")


def venv(folder):
    return next((Path(folder) / n for n in (".venv", "venv", "env") if (Path(folder) / n / "pyvenv.cfg").exists()), None)


def packages_node(folder):
    conf, mods, out = lire_json(folder / "package.json"), folder / "node_modules", []
    for key, dev in (("dependencies", False), ("devDependencies", True)):
        deps = conf.get(key)
        for name in deps if isinstance(deps, dict) else ():
            real = Path(os.path.realpath(mods / name))
            there = real.is_dir()
            out.append({"name": name, "version": lire_json(real / "package.json").get("version") if there else None,
                        "size": poids(real)[0] if there else 0, "direct": True, "dev": dev})
    return out


def distributions(site):
    """{nom: {"version", "size"}} des packages Python installés."""
    found = {}
    for d in metadata.distributions(path=[str(site)]):
        size = 0
        for f in d.files or []:
            try:
                size += os.stat(d.locate_file(f)).st_size
            except OSError:
                pass
        if name := d.metadata["Name"]:
            found[norm(name)] = {"version": d.version, "size": size}
    return found


def packages_python(folder):
    env = venv(folder)
    site = env and next(iter((env / "lib").glob("python3*/site-packages")), None)
    conf = lire_toml(folder / "pyproject.toml")
    reqs = [r for r in conf.get("project", {}).get("dependencies", []) if isinstance(r, str)]
    for g in conf.get("dependency-groups", {}).values():
        reqs += [r for r in g if isinstance(r, str)]
    for f in folder.glob("requirements*.txt"):
        reqs += [l.strip() for l in lire(f).splitlines() if re.match(r"\s*[A-Za-z0-9]", l)]
    direct, installed = {norm(r) for r in reqs}, distributions(site) if site else {}
    return [{"name": n, **i, "direct": n in direct, "dev": False} for n, i in installed.items()] + \
        [{"name": n, "version": None, "size": 0, "direct": True, "dev": False} for n in sorted(direct - installed.keys())]


def packages_flutter(folder):
    versions, name = {}, None
    for l in lire(folder / "pubspec.lock", 2_000_000).splitlines():
        if m := re.fullmatch(r"  (\w+):", l):
            name = m.group(1)
        elif name and (m := re.fullmatch(r'    version: "?([^"]+)"?', l)):
            versions[name] = m.group(1)
    cache = Path(os.environ.get("PUB_CACHE", HOME / ".pub-cache")) / "hosted/pub.dev"
    declared, section = {}, None
    for l in lire(folder / "pubspec.yaml").splitlines():
        if m := re.match(r"(\w+):", l):
            section = m.group(1)
        elif section in ("dependencies", "dev_dependencies") and (m := re.match(r"  (\w+):", l)):
            declared[m.group(1)] = section == "dev_dependencies"
    out = []
    for n in [*declared, *(v for v in versions if v not in declared)]:
        d = cache / f"{n}-{versions.get(n)}"
        out.append({"name": n, "version": versions.get(n), "size": poids(d)[0] if d.is_dir() else 0,
                    "direct": n in declared, "dev": declared.get(n, False)})
    return out


LISTES = {"node": packages_node, "python": packages_python, "flutter": packages_flutter}


# ---------- proposer comment lancer un projet ----------
def port_de(text):
    m = re.search(r"(?:--port[ =]|(?<![\w-])-p[ =]?|\bPORT=)(\d{2,5})\b", text)
    return int(m.group(1)) if m else None


def detecter(folder):
    """[{"cmd", "port"}], la proposition la plus probable en premier."""
    folder, out = Path(folder), []

    def add(cmd, port=None):
        if all(x["cmd"] != cmd for x in out):
            out.append({"cmd": cmd, "port": port})

    env = venv(folder)
    py = f"{env.name}/bin/python" if env else "python3"
    if (folder / "artisan").exists():
        add("php artisan serve", 8000)
    if (folder / "manage.py").exists():
        add(f"{py} manage.py runserver 8000", 8000)
    for f in ("main.py", "app.py", "server.py", "app/main.py", "src/main.py"):
        code, module = lire(folder / f), f[:-3].replace("/", ".")
        if m := re.search(r"^(\w+)\s*(?::\s*\w+)?=\s*FastAPI\(", code, re.M):
            add(f"{py} -m uvicorn {module}:{m.group(1)} --reload --port 8000", 8000)
        elif re.search(r"^\w+\s*=\s*Flask\(", code, re.M):
            add(f"{py} -m flask --app {module} run --port 5000", 5000)
        elif re.search(r"^(import|from) streamlit\b", code, re.M):
            add(f"{py} -m streamlit run {f} --server.headless true", 8501)
    conf = lire_json(folder / "package.json")
    if conf:
        pm = gestionnaire(folder)
        deps = {k for s in ("dependencies", "devDependencies") if isinstance(conf.get(s), dict) for k in conf[s]}
        default = next((p for d, p in (("next", 3000), ("nuxt", 3000), ("astro", 4321), ("@angular/core", 4200),
                                       ("react-scripts", 3000), ("vite", 5173), ("@nestjs/core", 3000)) if d in deps), None)
        if default == 5173:
            code = next((c for c in (lire(folder / f"vite.config.{x}") for x in ("ts", "js", "mjs")) if c), "")
            default = int(m.group(1)) if (m := re.search(r"\bport:\s*(\d{2,5})", code)) else default
        scripts = conf.get("scripts") if isinstance(conf.get("scripts"), dict) else {}
        for s in ("dev", "start:dev", "start", "serve"):
            if isinstance(scripts.get(s), str):
                add(f"{pm} run {s}", port_de(scripts[s]) or default)
    if (folder / "pubspec.yaml").exists():
        add("flutter run -d web-server --web-hostname 127.0.0.1 --web-port 8080", 8080)
    for f in ("run_dev.sh", "start.sh", "dev.sh", "run.sh"):
        if (folder / f).is_file():
            add(f"./{f}" if os.access(folder / f, os.X_OK) else f"bash {f}", port_de(lire(folder / f)))
    for f in ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"):
        if (folder / f).is_file():
            m = re.search(r"-\s*[\"']?(?:127\.0\.0\.1:)?(\d{2,5}):\d+", lire(folder / f))
            add("docker compose up", int(m.group(1)) if m else None)
            break
    if not out and (folder / "index.html").exists():
        add("python3 -m http.server 8080 --bind 127.0.0.1", 8080)
    return out


# ---------- git ----------
def etat_git(folder):
    """{"branch", "changes", "ahead", "behind"}, ou None hors d'un dépôt."""
    try:
        # « git status » peut lancer des programmes choisis par le dépôt lui-même : dans le doute, on ne le lit pas
        if not reglages_surs(folder):
            return None
        r = git(folder, "status", "--porcelain=v2", "--branch", "--ignore-submodules=dirty", "--", ".")
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode:
        return None
    out = {"branch": "", "changes": 0, "ahead": 0, "behind": 0}
    for l in r.stdout.splitlines():
        if l.startswith("# branch.head "):
            out["branch"] = l[14:].replace("(detached)", "sans branche")
        elif m := re.match(r"# branch\.ab \+(\d+) -(\d+)", l):
            out["ahead"], out["behind"] = int(m.group(1)), int(m.group(2))
        elif not l.startswith("#"):
            out["changes"] += 1
    return out
