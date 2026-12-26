"""Compare les fichiers .env d'un projet.

Les valeurs ne sortent jamais de ce module : seulement le nom des variables et leur état.
"""
import os, re
from pathlib import Path

import projets
from acces import Refus

FICHIER = re.compile(r"\.env(\.[\w.-]+)?|env\.(example|sample|template)")
MODELE = re.compile(r"[._-](example|exemple|sample|template|dist)$")
LIGNE = re.compile(r"[ \t]*(?:export[ \t]+)?([A-Za-z_][\w.-]*)[ \t]*=[ \t]*")


def lire(path):
    """{nom: valeur} sans rien exécuter ni remplacer."""
    text, out, pos = projets.lire(path, 1_000_000).removeprefix("\ufeff").replace("\r\n", "\n"), {}, 0
    while pos < len(text):
        m = LIGNE.match(text, pos)
        end = text.find("\n", pos)
        end = len(text) if end < 0 else end
        if m:
            start, quote = m.end(), text[m.end():m.end() + 1]
            close = re.compile(r"(?:\\.|[^\\%s])*%s" % (quote, quote), re.S).match(text, start + 1) if quote and quote in "\"'`" else None
            if close:  # entre guillemets, la valeur peut tenir sur plusieurs lignes
                out[m.group(1)] = text[start + 1:close.end() - 1]
                end = text.find("\n", close.end())
                end = len(text) if end < 0 else end
            else:
                out[m.group(1)] = re.sub(r"(^|\s)#.*$", "", text[start:end]).strip()
        pos = end + 1
    return out


def est_modele(name):
    return bool(MODELE.search(name)) or name.startswith("env.")


def modele_de(name, names):
    """Le modèle qui correspond à un fichier : .env.local.example pour .env.local, sinon .env.example."""
    models = [n for n in names if est_modele(n)]
    return next((n for n in models if MODELE.sub("", n) == name), None) or \
        next((n for n in models if MODELE.sub("", n) in (".env", "env")), None) or (models[0] if len(models) == 1 else None)


def fichiers(folder):
    try:
        return sorted(e.name for e in os.scandir(folder) if FICHIER.fullmatch(e.name) and e.is_file())
    except OSError:
        return []


def dossiers(roots):
    """{dossier: [fichiers .env]}"""
    out = {}

    def visit(folder, depth):
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return
        names = sorted(e.name for e in entries if FICHIER.fullmatch(e.name) and e.is_file())
        if names:
            out[str(folder)] = names
        for e in entries:
            if not e.name.startswith(".") and e.name not in ("node_modules", "venv", "env", "vendor", "__pycache__") and depth < projets.PROFONDEUR:
                if e.is_dir(follow_symlinks=False):
                    visit(e.path, depth + 1)

    for r in roots:
        visit(str(r), 0)
    return out


def comparer(folder, a, b):
    """État de chaque variable dans le fichier `a`, par rapport au fichier `b`."""
    left, right = lire(Path(folder) / a), lire(Path(folder) / b)
    rows = []
    for key in [*right, *(k for k in left if k not in right)]:
        if key not in left:
            state = "missing"
        elif key not in right:
            state = "extra"
        elif not left[key]:
            state = "empty" if right[key] or est_modele(b) else "same"
        else:
            state = "same" if left[key] == right[key] else "different"
        rows.append({"key": key, "state": state})
    return rows


def resume(folder, names):
    """Fichiers d'un dossier, chacun avec son modèle et ce qui lui manque."""
    tracked = set()
    real = [n for n in names if not est_modele(n)]
    if real:
        r = projets.git(folder, "ls-files", "-z", "--", *real)
        tracked = set(r.stdout.split("\0")) if not r.returncode else set()
    files = []
    for n in names:
        model = None if est_modele(n) else modele_de(n, names)
        rows = comparer(folder, n, model) if model else []
        files.append({"name": n, "template": est_modele(n), "model": model, "count": len(lire(Path(folder) / n)), "tracked": n in tracked,
                      "missing": sum(r["state"] == "missing" for r in rows), "empty": sum(r["state"] == "empty" for r in rows)})
    return {"path": folder, "files": files}


def detail(found, folder, a, b):
    if folder not in found or a not in found[folder] or b not in found[folder]:
        raise Refus("Fichier introuvable. Recharge la page.")
    return {"rows": comparer(folder, a, b)}
