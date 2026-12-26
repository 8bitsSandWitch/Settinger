"""« Explorer » : télécharge Adminer une fois, et l'ouvre sur une base de ce PC ou d'un tunnel."""
import hashlib, json, os, secrets, shutil, socket, subprocess, time, urllib.request
from pathlib import Path
from urllib.parse import urlencode

from acces import Refus

VERSION = "6.3.4"
EMPREINTE = "97c850d110c9b3207ccdea5f83c6314f2e4faacff2607e9d9d143ac89a826b70"
ADRESSE = f"https://github.com/vrana/adminer/releases/download/v{VERSION}/adminer-{VERSION}.php"
DOSSIER = Path.home() / ".local/share/settinger"
ICI = Path(__file__).resolve().parent
FORMAT = 2  # à augmenter si les réglages ou la commande de PHP changent
HOTE = "settinger.localhost"  # nom à part : ses cookies ne sont pas envoyés aux apps de localhost
# port habituel -> (paramètre d'Adminer, compte proposé, extension PHP, paquet Ubuntu)
BASES = {3306: ("server", "root", "mysqli", "php-mysql"), 5432: ("pgsql", "postgres", "pgsql", "php-pgsql")}


def telecharger():
    """Le fichier n'est gardé que si son empreinte est celle attendue."""
    f = DOSSIER / f"adminer-{VERSION}.php"
    if f.exists() and hashlib.sha256(f.read_bytes()).hexdigest() == EMPREINTE:
        return f
    try:
        with urllib.request.urlopen(ADRESSE, timeout=30) as r:
            data = r.read(5_000_000)
    except OSError:
        raise Refus("Le téléchargement d'Adminer a échoué. Vérifie ta connexion, puis réessaie.")
    if hashlib.sha256(data).hexdigest() != EMPREINTE:
        raise Refus("Le fichier d'Adminer reçu n'est pas celui attendu. Rien n'a été installé.")
    DOSSIER.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, f)
    return f


def repond(host, port):
    try:
        socket.create_connection((host, port), 0.5).close()
        return True
    except OSError:
        return False


def ouvrir(kind, port, unit, folder):
    """Adresse à ouvrir pour la base de type `kind` (port habituel) qui écoute sur `port`."""
    param, user, module, package = BASES[kind]
    php = shutil.which("php")
    if not php:
        raise Refus(f"PHP est nécessaire. Dans un terminal : sudo apt install php-cli {package}")
    if module not in subprocess.run([php, "-m"], capture_output=True, text=True, timeout=10).stdout.lower().split():
        raise Refus(f"Il manque une extension PHP. Dans un terminal : sudo apt install {package}")
    state = folder / f"{unit}.json"
    active = subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit], timeout=10).returncode == 0
    try:
        r = json.loads(state.read_text()) if active else None
    except (OSError, ValueError):
        r = None
    if not r or r.get("format") != FORMAT or not repond("127.0.0.1", r["port"]):
        r = demarrer(php, telecharger(), unit, state)
    ticket = secrets.token_urlsafe(32)
    ecrire(state.with_suffix(".ticket"), ticket)  # une seule utilisation : l'adresse reste dans l'historique du navigateur
    return f"http://{r['hote']}/?" + urlencode({"ticket": ticket, param: f"127.0.0.1:{port}", "username": user})


def demarrer(php, adminer, unit, state):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    r = {"format": FORMAT, "port": port, "hote": f"{HOTE}:{port}", "cle": secrets.token_urlsafe(32)}
    sessions = state.with_suffix(".sessions")
    sessions.mkdir(parents=True, exist_ok=True, mode=0o700)
    ecrire(state, r)
    subprocess.run(["systemctl", "--user", "stop", unit], capture_output=True, timeout=20)
    subprocess.run(["systemctl", "--user", "reset-failed", unit], capture_output=True, timeout=10)
    p = subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={unit}", "--description=Settinger : bases de données", "-p", "RuntimeMaxSec=8h",
                        "-E", f"SETTINGER_BASES={state}", "-E", f"SETTINGER_ADMINER={adminer}", "-E", "PHP_CLI_SERVER_WORKERS=4", "--",
                        php, "-q", "-d", f"session.save_path={sessions}", "-d", "expose_php=0", "-d", "display_errors=0", "-S", f"127.0.0.1:{port}", str(ICI / "bases.php")],
                       capture_output=True, text=True, timeout=20)
    for _ in range(40):
        if repond("127.0.0.1", port):
            return r
        time.sleep(0.1)
    raise Refus(p.stderr.strip() or "Adminer ne démarre pas.")


def ecrire(path, data):
    """Fichier lisible par toi seul, dès sa création."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(data, f)
