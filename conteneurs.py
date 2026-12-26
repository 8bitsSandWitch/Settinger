"""Docker : conteneurs, images et place utilisée, avec la commande « docker ».

Les variables d'environnement des conteneurs contiennent souvent des mots de passe : elles ne sont jamais demandées.
"""
import json, re, shutil, subprocess

from acces import Refus

UNITES = {"B": 1, "kB": 1e3, "KB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12}
CHAMPS = ('{"id":{{json .Id}},"name":{{json .Name}},"image":{{json .Config.Image}},"state":{{json .State}},'
          '"labels":{{json .Config.Labels}},"ports":{{json .HostConfig.PortBindings}},"live":{{json .NetworkSettings.Ports}}}')


def docker(*args, timeout=30):
    try:
        r = subprocess.run(["docker", *args], capture_output=True, text=True, errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise Refus("Docker n'est pas installé.")
    except subprocess.TimeoutExpired:
        raise Refus(f"Docker n'a pas répondu après {timeout} s.")
    if r.returncode:
        said = r.stderr.strip()
        if "permission denied" in said.lower():
            raise Refus("Ton compte n'a pas accès à Docker.")
        raise Refus(said.removeprefix("Error response from daemon: ")[:400] or "Docker a refusé.")
    return r


def absence():
    """Pourquoi Docker n'est pas utilisable, ou None. Évite de le réveiller : son socket le relancerait."""
    if not shutil.which("docker"):
        return "Docker n'est pas installé sur ce PC."
    r = subprocess.run(["systemctl", "show", "docker.service", "snap.docker.dockerd.service", "-p", "LoadState,ActiveState"],
                       capture_output=True, text=True, timeout=10)
    states = [dict(l.split("=", 1) for l in b.splitlines() if "=" in l) for b in r.stdout.split("\n\n")]
    here = [s for s in states if s.get("LoadState") == "loaded"]
    if here and all(s.get("ActiveState") not in ("active", "activating", "reloading") for s in here):
        return "Docker est arrêté. Démarre-le depuis la page Services."
    return None


def octets(text):
    m = re.match(r"([\d.]+)\s*([kKMGT]?B)", text or "")
    return int(float(m.group(1)) * UNITES[m.group(2)]) if m else 0


def lignes(text):
    return [json.loads(l) for l in text.splitlines() if l.strip()]


def etat(state):
    """(état, explication) en mots simples."""
    s, code = state.get("Status", ""), state.get("ExitCode", 0)
    health = (state.get("Health") or {}).get("Status")
    if s == "running":
        return "running", {"unhealthy": "En marche, mais son contrôle de santé échoue", "starting": "Démarrage"}.get(health, "En marche")
    if s == "restarting":
        return "failed", "Redémarre en boucle"
    if s == "paused":
        return "paused", "En pause"
    if s == "created":
        return "stopped", "Jamais démarré"
    if state.get("OOMKilled"):
        return "failed", "Arrêté : mémoire insuffisante"
    # 137 et 143 : arrêt demandé, pas une erreur
    return ("failed", f"Arrêté sur une erreur, code {code}") if code not in (0, 137, 143) else ("stopped", "Arrêté")


def conteneurs():
    ids = docker("ps", "-aq", "--no-trunc").stdout.split()
    if not ids:
        return []
    try:
        found = lignes(docker("inspect", "--type", "container", "--format", CHAMPS, *ids).stdout)
    except Refus as e:
        if "no such container" not in str(e).lower():
            raise
        return []  # retiré entre les deux commandes : la prochaine lecture sera juste
    out = []
    for c in found:
        labels = c["labels"] or {}
        state, text = etat(c["state"])
        ports = {int(b["HostPort"]) for p in ((c["live"] if state == "running" else c["ports"]) or {}).values() for b in p or [] if b.get("HostPort", "").isdigit()}
        out.append({"id": c["id"], "name": c["name"].lstrip("/"), "image": c["image"], "state": state, "text": text, "ports": sorted(ports),
                    "since": c["state"].get("StartedAt") if state == "running" else None,
                    "project": labels.get("com.docker.compose.project", ""), "service": labels.get("com.docker.compose.service", "")})
    return sorted(out, key=lambda c: (c["project"] == "", c["project"], c["name"]))


def place():
    """Images, volumes et cache, avec leur poids."""
    d = json.loads(docker("system", "df", "-v", "--format", "{{json .}}", timeout=90).stdout)
    images = []
    for i in d.get("Images") or []:
        tag = f"{i['Repository']}:{i['Tag']}" if "<none>" not in (i["Repository"], i["Tag"]) else None
        images.append({"id": i["ID"], "tag": tag, "size": octets(i["Size"]), "unique": octets(i.get("UniqueSize")), "created": i["CreatedAt"][:10],
                       "used": i.get("Containers", "0") not in ("0", "N/A")})
    volumes = [{"name": v["Name"], "size": octets(v["Size"]), "used": v.get("Links", "0") not in ("0", "N/A")} for v in d.get("Volumes") or []]
    total = next((octets(t["Size"]) for t in lignes(docker("system", "df", "--format", "{{json .}}", timeout=90).stdout) if t["Type"] == "Images"), 0)
    return {"images": sorted(images, key=lambda i: -i["size"]), "volumes": sorted(volumes, key=lambda v: -v["size"]), "total": total,
            "cache": sum(octets(c["Size"]) for c in d.get("BuildCache") or [])}


def journal(cid):
    trouver(cid)
    r = docker("logs", "--tail", "400", cid)
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", r.stdout + r.stderr)[-60000:]


def trouver(cid):
    """Seuls les conteneurs que Docker vient de lister sont acceptés."""
    c = next((c for c in conteneurs() if c["id"] == cid), None)
    if not c:
        raise Refus("Ce conteneur n'existe plus.")
    return c


def agir(d):
    act = d.get("action")
    if act in ("start", "stop", "restart"):
        ids = d.get("ids")
        known = {c["id"] for c in conteneurs()}
        if not isinstance(ids, list) or not ids or not set(map(str, ids)) <= known:
            raise Refus("Ce conteneur n'existe plus.")
        docker(act, *ids, timeout=30 + 15 * len(ids))
    elif act == "remove":
        c = trouver(d.get("id"))
        if c["state"] in ("running", "paused") or c["text"] == "Redémarre en boucle":
            raise Refus("Arrête le conteneur avant de le supprimer.")
        docker("rm", c["id"])
    elif act == "image":
        i = next((i for i in place()["images"] if (i["id"], i["tag"]) == (d.get("id"), d.get("tag"))), None)
        if not i:
            raise Refus("Cette image n'existe plus.")
        if i["used"]:
            raise Refus("Un conteneur utilise cette image. Supprime d'abord le conteneur.")
        docker("image", "rm", i["tag"] or i["id"], timeout=120)
    elif act == "cache":
        docker("builder", "prune", "--all", "--force", timeout=300)
    else:
        raise Refus("Action inconnue.")
