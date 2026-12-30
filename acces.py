"""Identités git, clés SSH et serveurs de ~/.ssh/config.

Le contenu d'une clé privée n'est jamais lu : seulement son nom et ses droits.
"""
import base64, hashlib, os, pwd, re, shlex, shutil, subprocess, tempfile, threading, time
from pathlib import Path

import projets

HOME = Path.home()
SSH = HOME / ".ssh"
CONFIG = SSH / "config"
SAUVEGARDES = SSH / "settinger-sauvegardes"
FORGES = {"github.com": "GitHub", "gitlab.com": "GitLab", "bitbucket.org": "Bitbucket", "codeberg.org": "Codeberg"}
verrou = threading.Lock()


class Refus(Exception):
    """Message destiné à l'utilisateur."""


# ---------- dépôts git ----------
def depots(roots):
    """Dossiers contenant un dépôt git, y compris les dépôts imbriqués."""
    out = []

    def visit(folder, depth):
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return
        if any(e.name == ".git" for e in entries):
            out.append(str(folder))
        for e in entries:
            if not e.name.startswith(".") and e.name not in ("node_modules", "venv", "vendor") and depth < projets.PROFONDEUR:
                if e.is_dir(follow_symlinks=False):
                    visit(e.path, depth + 1)

    for r in roots:
        visit(str(r), 0)
    return sorted(set(out))


def adresse(url):
    """Décompose l'adresse d'un dépôt distant, sans jamais garder un mot de passe qu'elle contiendrait."""
    if m := re.fullmatch(r"(?:ssh://)?(?:([\w.-]+)@)?([\w.-]+)(?::(\d+)/|:/?|/)(.+?)(?:\.git)?/?", url or ""):
        if url.startswith("ssh://") or "://" not in url and ":" in url:
            host, path, ssh = m.group(2), m.group(4), True
            return {"host": host, "path": path, "owner": path.split("/")[0] if "/" in path else "", "ssh": ssh}
    if m := re.fullmatch(r"https?://(?:[^@/]*@)?([\w.-]+(?::\d+)?)/(.+?)(?:\.git)?/?", url or ""):
        return {"host": m.group(1), "path": m.group(2), "owner": m.group(2).split("/")[0] if "/" in m.group(2) else "", "ssh": False}
    return None


def lire_depot(folder):
    """Nom et e-mail utilisés dans un dépôt, et où il est envoyé."""
    r = projets.git(folder, "config", "--show-scope", "--list", "-z")
    out = {"path": str(folder), "name": "", "email": "", "local": False, "remote": None}
    parts = r.stdout.split("\0")
    for scope, item in zip(parts[::2], parts[1::2]):
        key, _, value = item.partition("\n")
        if key == "user.name":
            out["name"] = value
        elif key == "user.email":
            out["email"], out["local"] = value, scope == "local"
        elif key == "remote.origin.url" and not out["remote"]:
            out["remote"] = adresse(value)
    return out


def juger(repo, identities, hosts):
    """Ajoute l'identité reconnue, celle attendue d'après le compte du dépôt, et l'écart éventuel."""
    remote = repo["remote"] or {}
    owner = remote.get("owner", "").lower()
    current = next((i for i in identities if i["email"].lower() == repo["email"].lower()), None)
    expected = next((i for i in identities if owner and owner in (o.lower() for o in i["owners"])), None)
    warning = None
    if not repo["email"]:
        warning = "Aucune adresse e-mail : git refusera d'enregistrer un commit."
    elif expected and expected is not current:
        warning = f"Ce dépôt appartient à {remote['owner']}, mais les commits sont signés {repo['email']}."
    elif expected and expected["host"] and remote.get("ssh") and expected["host"] != remote["host"] and reel(expected["host"], hosts) == reel(remote["host"], hosts):
        warning = f"L'envoi passe par « {remote['host']} », pas par « {expected['host']} » : il peut utiliser le mauvais compte."
    return {**repo, "identity": current and current["id"], "expected": expected["id"] if warning and expected else None, "warning": warning}


def reel(alias, hosts):
    return next((h["hostname"] or alias for h in hosts if h["alias"] == alias), alias)


def appliquer(folder, identity, hosts):
    """Règle le nom et l'e-mail du dépôt, et la clé d'envoi si l'identité a son propre serveur SSH."""
    def ecrire(*args):
        r = projets.git(folder, *args)
        if r.returncode:
            raise Refus(r.stderr.strip() or "git a refusé le changement.")

    url = projets.git(folder, "config", "--local", "--get", "remote.origin.url").stdout.strip()
    ecrire("config", "--local", "user.name", identity["name"])
    ecrire("config", "--local", "user.email", identity["email"])
    remote, host = adresse(url), identity.get("host")
    if host and remote and remote["ssh"] and remote["host"] != host and reel(remote["host"], hosts) == reel(host, hosts):
        # seul le nom du serveur change : utilisateur, port et chemin restent
        new = re.sub(rf"^((?:ssh://)?(?:[\w.-]+@)?){re.escape(remote['host'])}(?=[:/])", lambda m: m.group(1) + host, url)
        ecrire("config", "--local", "remote.origin.url", new)


# ---------- ~/.ssh/config ----------
CHAMPS = {"hostname": "HostName", "user": "User", "port": "Port", "identityfile": "IdentityFile"}


def valeur(text):
    text = re.sub(r"\s+#.*$", "", text).strip()
    return text[1:-1] if len(text) > 1 and text[0] == text[-1] == '"' else text


def blocs(text):
    """Découpe le fichier : [{"kind", "names", "start", "end", "opts": {clé: [(ligne, valeur)]}}]."""
    out, lines = [], text.splitlines()
    for n, l in enumerate(lines):
        m = re.match(r"\s*(\w+)(?:\s*=\s*|\s+)(.*)$", l)
        if not m:
            continue
        key, val = m.group(1).lower(), valeur(m.group(2))
        if key in ("host", "match"):
            out.append({"kind": key, "names": val.split() if key == "host" else [val], "start": n, "opts": {}})
        elif out:
            out[-1]["opts"].setdefault(key, []).append((n, val))
    for i, b in enumerate(out):
        end = out[i + 1]["start"] if i + 1 < len(out) else len(lines)
        while end > b["start"] + 1 and re.fullmatch(r"\s*(#.*)?", lines[end - 1]):
            end -= 1  # un commentaire juste avant un bloc appartient au bloc suivant
        b["end"] = end
    return out


def lire_config():
    try:
        return CONFIG.read_text()
    except FileNotFoundError:
        return ""


def serveurs(text):
    out = []
    for b in blocs(text):
        if b["kind"] != "host" or any(c in n for n in b["names"] for c in "*?!"):
            continue
        first = {k: b["opts"][k][0][1] if k in b["opts"] else "" for k in CHAMPS}
        simple = len(b["names"]) == 1 and all(len(b["opts"].get(k, [])) < 2 for k in CHAMPS)
        for alias in b["names"]:
            if all(h["alias"] != alias for h in out):
                out.append({"alias": alias, **first, "editable": simple, "forge": FORGES.get((first["hostname"] or alias).lower())})
    return out


ALIAS = re.compile(r"[A-Za-z0-9][\w.-]{0,80}")


def verifier(d):
    """Contrôle les champs d'un serveur : rien ne doit pouvoir ajouter une ligne au fichier."""
    v = {k: str(d.get(k) or "").strip() for k in ("alias", *CHAMPS)}
    if not ALIAS.fullmatch(v["alias"]):
        raise Refus("Nom invalide : lettres, chiffres, points et tirets seulement.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*|[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]+", v["hostname"]):
        raise Refus("Adresse invalide. Exemple : 192.168.1.20 ou serveur.exemple.com")
    if v["user"] and not re.fullmatch(r"[A-Za-z0-9_][\w.@-]*", v["user"]):
        raise Refus("Utilisateur invalide.")
    if v["port"] and not (v["port"].isascii() and v["port"].isdigit() and 1 <= int(v["port"]) <= 65535):
        raise Refus("Le port doit être compris entre 1 et 65535.")
    if v["identityfile"] and not re.fullmatch(r"[\w./~ @+-]+", v["identityfile"]):
        raise Refus("Chemin de clé invalide.")
    return v


def ecrire_config(text, alias=None):
    """Sauvegarde l'ancien fichier, fait relire le nouveau par ssh, puis remplace d'un coup."""
    SSH.mkdir(mode=0o700, exist_ok=True)
    target = Path(os.path.realpath(CONFIG))
    fd, tmp = tempfile.mkstemp(prefix=".config-", dir=target.parent)  # créé en 0600
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        r = subprocess.run(["ssh", "-G", "-F", tmp, alias or "localhost"], capture_output=True, text=True, timeout=10)
        if r.returncode:
            raise Refus("ssh refuse ce réglage, rien n'a été changé : " + r.stderr.strip().replace(tmp, "config"))
        if target.exists():
            SAUVEGARDES.mkdir(mode=0o700, exist_ok=True)
            copy = SAUVEGARDES / time.strftime(f"config-%Y%m%d-%H%M%S-{time.time_ns() % 1000:03d}")
            copy.touch(mode=0o600)
            copy.write_bytes(target.read_bytes())
            for old in sorted(SAUVEGARDES.glob("config-*"))[:-20]:
                old.unlink()
        os.replace(tmp, target)
    finally:
        Path(tmp).unlink(missing_ok=True)


def citer(v):
    return f'"{v}"' if " " in v else v


def enregistrer_serveur(d):
    v, old = verifier(d), str(d.get("old") or "")
    with verrou:
        text = lire_config()
        lines, bs = text.splitlines(), blocs(text)
        known = {h["alias"]: h for h in serveurs(text)}
        if v["alias"] != old and v["alias"] in known:
            raise Refus(f"« {v['alias']} » existe déjà.")
        if old:
            if not known.get(old, {}).get("editable"):
                raise Refus("Ce serveur a un réglage particulier. Modifie-le dans ~/.ssh/config.")
            b = next(b for b in bs if b["kind"] == "host" and b["names"] == [old])
            new, drop = [], set()
            for k, label in CHAMPS.items():
                line = b["opts"].get(k, [(None, "")])[0]
                if line[1] == v[k]:
                    continue
                if line[0] is None:
                    new.append(f"    {label} {citer(v[k])}")
                elif v[k]:
                    lines[line[0]] = re.match(r"\s*", lines[line[0]]).group() + f"{label} {citer(v[k])}"
                else:
                    drop.add(line[0])
            if v["alias"] != old:
                lines[b["start"]] = f"Host {v['alias']}"
            lines = [l for n, l in enumerate(lines[:b["start"] + 1]) if n not in drop] + new + \
                [l for n, l in enumerate(lines) if n > b["start"] and n not in drop]
        else:
            block = [f"Host {v['alias']}"] + [f"    {label} {citer(v[k])}" for k, label in CHAMPS.items() if v[k]]
            if v["identityfile"]:
                block.append("    IdentitiesOnly yes")
            # ssh garde la première valeur trouvée : un serveur précis passe avant « Host * »
            i = next((n for n, b in enumerate(bs) if b["kind"] == "match" or any(c in x for x in b["names"] for c in "*?!")), None)
            at = len(lines) if i is None else bs[i - 1]["end"] if i else bs[0]["start"]
            lines[at:at] = ([""] if at and lines[at - 1].strip() else []) + block + ([""] if at < len(lines) and lines[at].strip() else [])
        ecrire_config("\n".join(lines) + "\n", v["alias"])


def retirer_serveur(alias):
    with verrou:
        text = lire_config()
        if not any(h["alias"] == alias and h["editable"] for h in serveurs(text)):
            raise Refus("Ce serveur a un réglage particulier. Retire-le dans ~/.ssh/config.")
        b = next(b for b in blocs(text) if b["kind"] == "host" and b["names"] == [alias])
        lines = text.splitlines()
        end = b["end"]
        while end < len(lines) and not lines[end].strip():
            end += 1
        del lines[b["start"]:end]
        ecrire_config("\n".join(lines) + "\n")


# ---------- clés ----------
def cles(hosts):
    out = []
    for pub in sorted(SSH.glob("*.pub")):
        try:
            kind, blob, *comment = pub.read_text().split(None, 2)
            digest = hashlib.sha256(base64.b64decode(blob, validate=True)).digest()
        except (OSError, ValueError):
            continue
        private = pub.with_suffix("")
        there = private.is_file()
        out.append({"name": private.name, "path": f"~/.ssh/{private.name}", "kind": kind.removeprefix("ssh-").removeprefix("ecdsa-sha2-").upper(),
                    "comment": comment[0].strip() if comment else "", "public": pub.read_text().strip(),
                    "fingerprint": "SHA256:" + base64.b64encode(digest).decode().rstrip("="), "private": there,
                    "exposed": there and bool(private.stat().st_mode & 0o077),
                    "hosts": [h["alias"] for h in hosts if meme_cle(h["identityfile"], private)]})
    return out


def meme_cle(value, private):
    return bool(value) and Path(value.replace("~", str(HOME), 1) if value.startswith("~") else value) == private


def creer_cle(d):
    name, comment, phrase = str(d.get("name") or "").strip(), str(d.get("comment") or "").strip(), str(d.get("passphrase") or "")
    if not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,60}", name) or name.endswith(".pub") or name in ("config", "known_hosts", "authorized_keys", "environment", "rc"):
        raise Refus("Nom de fichier invalide. Exemple : id_ed25519_perso")
    if not re.fullmatch(r"[^\x00-\x1f\x7f]{0,100}", comment) or comment.startswith("-"):
        raise Refus("Commentaire invalide.")
    if phrase and (len(phrase) < 8 or re.search(r"[\x00-\x1f\x7f]", phrase)):
        raise Refus("La phrase secrète doit faire au moins 8 caractères.")
    SSH.mkdir(mode=0o700, exist_ok=True)
    f = SSH / name
    if f.exists() or f.with_name(name + ".pub").exists():
        raise Refus(f"« {name} » existe déjà.")
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "SSH_ASKPASS")}
    # Par l'entrée standard : en argument, la phrase serait visible dans la liste des processus.
    # « never » : sinon ssh-keygen cherche une fenêtre de saisie et, faute d'en trouver, crée une clé sans protection.
    r = subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-C", comment, "-f", str(f)], input=f"{phrase}\n{phrase}\n", text=True,
                       capture_output=True, timeout=30, start_new_session=True, env={**env, "SSH_ASKPASS_REQUIRE": "never"})
    if r.returncode or not f.exists():
        raise Refus("La clé n'a pas pu être créée.")
    if phrase:  # la clé qu'on vient de créer ne doit pas s'ouvrir sans la phrase
        test = subprocess.run(["ssh-keygen", "-y", "-P", "", "-f", str(f)], capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
        if test.returncode == 0:
            f.unlink()
            f.with_name(name + ".pub").unlink(missing_ok=True)
            raise Refus("La phrase secrète n'a pas été prise en compte. La clé a été supprimée.")


# ---------- connexion ----------
def commande(alias, hosts, *options):
    if not ALIAS.fullmatch(alias or "") or not (alias in FORGES or any(h["alias"] == alias for h in hosts)):
        raise Refus("Serveur inconnu.")
    # ssh lit le vrai dossier personnel, même si HOME est changé (instance de test)
    own = [] if str(HOME) == pwd.getpwuid(os.getuid()).pw_dir else ["-F", str(CONFIG)]
    forge = reel(alias, hosts).lower() in FORGES
    user = next((h["user"] for h in hosts if h["alias"] == alias), "")
    return ["ssh", *own, *options, *(["-l", "git"] if forge and not user else []), alias], forge


def tester(alias, hosts):
    """Essaie de se connecter sans rien demander et sans jamais accepter un serveur inconnu."""
    cmd, forge = commande(alias, hosts, "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "StrictHostKeyChecking=yes")
    try:
        r = subprocess.run([*cmd, *([] if forge else ["true"])], capture_output=True, text=True, errors="replace", timeout=20, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"ok": False, "text": "Pas de réponse après 20 s."}
    said = (r.stdout + r.stderr).strip()
    if m := re.search(r"Hi ([\w-]+)[!/]|Welcome to GitLab, @([\w.-]+)|logged in as ([\w.-]+)", said):
        return {"ok": True, "text": f"Connecté au compte {next(g for g in m.groups() if g)}."}
    if r.returncode == 0:
        return {"ok": True, "text": "Connexion réussie."}
    return {"ok": False, "text": expliquer(said) or (said.splitlines()[-1][:300] if said else "La connexion a échoué.")}


def expliquer(said):
    """Message de ssh en mots simples, ou None s'il n'est pas connu."""
    for motif, text in (
        ("remote port forwarding failed", "Le serveur a refusé d'ouvrir ce port : il est déjà occupé, ou l'administrateur interdit les tunnels inversés. Essaie un autre port."),
        ("(Address already in use|cannot listen to port)", "Le port de ce PC est déjà occupé. Choisis-en un autre."),
        ("REMOTE HOST IDENTIFICATION HAS CHANGED", "L'empreinte du serveur a changé. Vérifie auprès de son administrateur avant de te connecter."),
        ("Host key verification failed|No .* host key is known", "Serveur jamais vu. Ouvre un terminal une première fois pour vérifier son empreinte."),
        ("Permission denied", "Accès refusé. La clé n'est pas ajoutée sur le serveur, ou elle attend sa phrase secrète : ouvre un terminal une fois."),
        ("Could not resolve", "Adresse introuvable."), ("timed out|No route", "Le serveur ne répond pas."), ("refused", "Le serveur refuse la connexion sur ce port.")):
        if re.search(motif, said):
            return text
    return None


# ---------- tunnels ----------
# ports qui ne parlent pas http : on copie l'adresse au lieu de l'ouvrir dans le navigateur
SANS_PAGE = {22, 25, 1433, 1521, 3306, 3389, 5432, 5672, 5900, 6379, 9042, 11211, 27017, 33060}


def verifier_tunnel(d, hosts):
    """(réglage du tunnel, port ouvert sur ce PC). Un tunnel inversé ouvre son port sur le serveur, donc aucun ici."""
    alias, target = str(d.get("alias") or ""), str(d.get("host") or "").strip() or "localhost"
    commande(alias, hosts)  # refuse un serveur absent de la liste
    if reel(alias, hosts).lower() in FORGES:
        raise Refus("GitHub et GitLab n'acceptent pas de tunnel.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", target):
        raise Refus("Adresse invalide. Exemple : localhost ou base.interne")

    def port(key, low, label):
        v = str(d.get(key) or "")
        if not (v.isascii() and v.isdigit() and low <= int(v) <= 65535):
            raise Refus(f"{label} doit être compris entre {low} et 65535.")
        return int(v)

    if d.get("reverse"):
        return {"alias": alias, "host": "localhost", "remote": port("remote", 1024, "Le port du serveur"), "reverse": True, "local": port("local", 1, "Le port de l'app"), "app": str(d.get("app") or "")}, None
    remote = port("remote", 1, "Le port du serveur")
    return {"alias": alias, "host": target, "remote": remote}, port("local", 1024, "Le port de ce PC")


def commande_tunnel(tunnel, local, hosts, here="localhost"):
    """Le tunnel n'écoute que sur ce PC (inversé : que sur le serveur), ne demande jamais rien et n'accepte pas un serveur inconnu."""
    tunnel, local = verifier_tunnel(tunnel if tunnel.get("reverse") else {**tunnel, "local": local}, hosts)
    way = ["-R", f"127.0.0.1:{tunnel['remote']}:{here}:{tunnel['local']}"] if tunnel.get("reverse") else ["-L", f"127.0.0.1:{local}:{tunnel['host']}:{tunnel['remote']}"]
    cmd, _ = commande(tunnel["alias"], hosts, "-N", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ExitOnForwardFailure=yes",
                      "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=30", *way)
    return "exec " + shlex.join(cmd)


TERMINAUX = (("gnome-terminal", "--"), ("konsole", "-e"), ("x-terminal-emulator", "-e"), ("xterm", "-e"))


def terminal():
    return next((t for t in TERMINAUX if shutil.which(t[0])), None)


def ouvrir(alias, hosts):
    cmd, _ = commande(alias, hosts)
    if not terminal():
        raise Refus(f"Aucun terminal trouvé. Lance toi-même : ssh {alias}")
    # par systemd : le terminal a l'affichage de la session et survit à un redémarrage de Settinger
    r = subprocess.run(["systemd-run", "--user", "--quiet", "--collect", "--", *terminal(), *cmd], capture_output=True, text=True, timeout=15)
    if r.returncode:
        raise Refus(r.stderr.strip() or "Le terminal ne s'est pas ouvert.")
