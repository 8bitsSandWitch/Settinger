"""Passerelle web : rend une app de ce PC accessible à une seule adresse du réseau, avec un code.

Lancée par Settinger dans sa propre unité systemd : python3 partage.py <réglages.json>
L'app croit parler à localhost, sa configuration ne change pas.
"""
import asyncio, html, json, re, ssl, sys, time
from hmac import compare_digest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ESSAIS = 10  # mauvais codes acceptés en tout, avant de couper le partage
TETE = 65536
ICI = "/__settinger__/"
NOM = re.compile(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
SAUTS = {"connection", "keep-alive", "proxy-connection", "proxy-authenticate", "proxy-authorization", "te", "upgrade"}
PAGE = """<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Accès protégé</title>
<style>body{font:18px system-ui;background:#0b0a0c;color:#f4f1f6;display:grid;place-content:center;min-height:90vh;margin:0;padding:24px}
input,button{font:inherit;padding:12px;border-radius:8px;border:1px solid #55505c;background:#17151a;color:inherit;width:100%%;box-sizing:border-box;margin-top:12px}
input{letter-spacing:.3em;text-align:center}button{background:#e2bc4a;color:#17151a;border:0;font-weight:600}p{max-width:34ch}</style>
<h1>%s</h1><p>%s</p>%s</html>"""
FORMULAIRE = '<form method="post" action="' + ICI + 'code"><label>Code<input name="code" inputmode="numeric" autocomplete="off" maxlength="6" required autofocus></label><button>Ouvrir</button></form>'


class Invalide(Exception):
    pass


async def lire_tete(reader):
    """(première ligne, [(nom, valeur)]). Lecture stricte : deux programmes ne doivent pas la comprendre autrement."""
    raw = await reader.readuntil(b"\r\n\r\n")
    first, *lines = raw[:-4].split(b"\r\n")
    if b"\n" in raw.replace(b"\r\n", b"") or b"\r" in raw.replace(b"\r\n", b"") or b"\0" in raw:
        raise Invalide
    heads = []
    for l in lines:
        name, sep, value = l.partition(b":")
        if not sep or not NOM.fullmatch(name):
            raise Invalide
        heads.append((name.decode(), value.strip(b" \t").decode("latin-1")))
    return first.decode("latin-1"), heads


def tous(heads, name):
    return [v for n, v in heads if n.lower() == name]


def corps(heads):
    """Taille du corps : un nombre, "chunked", ou None si elle n'est pas dite."""
    te, cl = tous(heads, "transfer-encoding"), tous(heads, "content-length")
    if te:
        if cl or len(te) > 1 or te[0].lower() != "chunked":
            raise Invalide
        return "chunked"
    if cl:
        if len(cl) > 1 or not re.fullmatch(r"[0-9]{1,18}", cl[0]):
            raise Invalide
        return int(cl[0])
    return None


async def copier(reader, writer, size=None):
    """Copie exactement un corps ; sans taille, jusqu'à la fermeture."""
    if size == "chunked":
        while True:
            line = await reader.readuntil(b"\r\n")
            m = re.fullmatch(rb"([0-9A-Fa-f]{1,15})[ \t]*(;[^\r\n]*)?\r\n", line)
            if not m:
                raise Invalide
            n = int(m.group(1), 16)
            writer.write(m.group(1) + b"\r\n")
            if n == 0:
                while await reader.readuntil(b"\r\n") != b"\r\n":
                    pass  # les en-têtes de fin sont ignorés
                writer.write(b"\r\n")
                return await writer.drain()
            await copier(reader, writer, n)
            if await reader.readexactly(2) != b"\r\n":
                raise Invalide
            writer.write(b"\r\n")
    while size is None or size > 0:
        data = await reader.read(65536 if size is None else min(size, 65536))
        if not data:
            if size:
                raise Invalide
            return
        writer.write(data)
        await writer.drain()
        if size is not None:
            size -= len(data)


class Passerelle:
    def __init__(self, r):
        self.r, self.erreurs, self.fin = r, 0, asyncio.Event()
        self.hote = f"{r['ip']}:{r['port']}"
        self.public = f"http://{self.hote}"
        self.local = f"{r['schema']}://localhost:{r['cible']}"
        self.cookie = f"settinger_partage_{r['port']}"
        self.places = asyncio.Semaphore(200)

    # ---------- réponses de la passerelle ----------
    def page(self, code, title, text, form="", extra=()):
        body = (PAGE % (html.escape(title), html.escape(text), form)).encode()
        heads = [("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                 ("X-Frame-Options", "DENY"), ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"), ("Connection", "close"), *extra]
        return tete(f"HTTP/1.1 {code} Settinger", heads) + body

    def entrer(self):
        cookie = f"{self.cookie}={self.r['session']}; Path=/; HttpOnly; SameSite=Lax"
        return self.page(303, "Accès accordé", "", extra=[("Location", "/"), ("Set-Cookie", cookie)])

    def essayer(self, code):
        if self.erreurs < ESSAIS and compare_digest(code.encode(), self.r["code"].encode()):
            return self.entrer()
        self.erreurs += 1
        if self.erreurs >= ESSAIS:
            self.fin.set()
            return self.page(403, "Partage coupé", "Trop de mauvais codes. Relance le partage depuis Settinger.")
        return self.page(401, "Mauvais code", "Vérifie le code affiché dans Settinger.", FORMULAIRE)

    # ---------- requêtes ----------
    def autorise(self, heads):
        return any(compare_digest(v.encode(), self.r["session"].encode()) for c in tous(heads, "cookie") for k, _, v in [p.strip().partition("=") for p in c.split(";")] if k == self.cookie)

    def vers_app(self, first, heads, upgrade, size):
        out = [("Host", f"localhost:{self.r['cible']}")]
        named = {t.strip().lower() for v in tous(heads, "connection") for t in v.split(",")}
        for n, v in heads:
            low = n.lower()
            if low in SAUTS or low in named or low in ("host", "expect", "forwarded", "content-length", "transfer-encoding", "trailer") or low.startswith("x-forwarded-"):
                continue
            if low == "cookie":
                v = "; ".join(p.strip() for p in v.split(";") if p.strip().partition("=")[0] != self.cookie)
                if not v:
                    continue
            elif low in ("origin", "referer") and (v == self.public or v.startswith(self.public + "/")):
                v = self.local + v[len(self.public):]
            out.append((n, v))
        # la taille est réécrite : l'app doit lire exactement le corps que la passerelle a compris
        if size is not None:
            out.append(("Transfer-Encoding", "chunked") if size == "chunked" else ("Content-Length", str(size)))
        out += [("Connection", "Upgrade"), ("Upgrade", "websocket")] if upgrade else [("Connection", "close")]
        return tete(first, out)

    def vers_client(self, first, heads, upgrade):
        out = []
        for n, v in heads:
            low = n.lower()
            if low in SAUTS or low == "strict-transport-security":
                continue
            if low in ("location", "access-control-allow-origin"):
                v = re.sub(rf"^https?://(localhost|127\.0\.0\.1|\[::1\]):{self.r['cible']}(?=[/?#]|$)", self.public, v)
            elif low == "set-cookie":  # la page est servie en http, à une autre adresse
                v = re.sub(r";\s*(secure|domain=[^;]*)(?=;|$)", "", v, flags=re.I)
                v = re.sub(r"(;\s*samesite=)none", r"\1Lax", v, flags=re.I)
            out.append((n, v))
        out += [("Connection", "Upgrade"), ("Upgrade", "websocket")] if upgrade else [("Connection", "close")]
        return tete(first, out)

    async def app(self):
        ctx = None
        if self.r["schema"] == "https":
            ctx = ssl.create_default_context()
            ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE  # certificat local, sur ce PC
        for host in ("127.0.0.1", "::1"):
            try:
                return await asyncio.wait_for(asyncio.open_connection(host, self.r["cible"], ssl=ctx, limit=TETE), 5)
            except (OSError, asyncio.TimeoutError):
                continue
        return None

    async def repondre(self, reader, writer):
        first, heads = await asyncio.wait_for(lire_tete(reader), 15)
        if time.time() >= self.r["fin"]:
            self.fin.set()
            return writer.write(self.page(403, "Partage terminé", "Relance le partage depuis Settinger."))
        m = re.fullmatch(r"([A-Z]{1,20}) (/[^\s]*) HTTP/1\.1", first)
        if not m:
            raise Invalide
        method, target = m.groups()
        size = corps(heads)
        if tous(heads, "host") != [self.hote]:  # empêche un site web de se faire passer pour cette adresse
            return writer.write(self.page(421, "Adresse refusée", "Utilise l'adresse affichée dans Settinger."))
        url = urlsplit(target)
        if url.path == ICI + "ouvrir" and method == "GET":
            key = parse_qs(url.query).get("cle", [""])[0]
            ok = compare_digest(key.encode(), self.r["cle"].encode())
            return writer.write(self.entrer() if ok else self.page(401, "Lien expiré", "Entre le code affiché dans Settinger.", FORMULAIRE))
        if url.path == ICI + "code" and method == "POST":
            if not isinstance(size, int) or size > 200:
                raise Invalide
            data = await asyncio.wait_for(reader.readexactly(size), 15)
            return writer.write(self.essayer(parse_qs(data.decode("latin-1")).get("code", [""])[0].strip()))
        if not self.autorise(heads):
            return writer.write(self.page(401, "Accès protégé", "Entre le code affiché dans Settinger.", FORMULAIRE))

        upgrade = [v.lower() for v in tous(heads, "upgrade")] == ["websocket"] and method == "GET" and not size
        link = await self.app()
        if not link:
            return writer.write(self.page(502, "L'app ne répond pas", "Vérifie dans Settinger qu'elle est en marche."))
        up_reader, up_writer = link
        sending = None
        try:
            up_writer.write(self.vers_app(first, heads, upgrade, size))
            await up_writer.drain()
            if size:
                sending = asyncio.create_task(copier(reader, up_writer, size))
            while True:
                r_first, r_heads = await lire_tete(up_reader)
                s = re.fullmatch(r"HTTP/1\.[01] ([1-5]\d\d)( .*)?", r_first)
                if not s:
                    raise Invalide
                status = int(s.group(1))
                if status >= 200 or status == 101:
                    break
            if status == 101:
                if not upgrade:
                    raise Invalide
                writer.write(self.vers_client(r_first, r_heads, True))
                await tuyau(reader, writer, up_reader, up_writer)
                return
            body = corps(r_heads)
            writer.write(self.vers_client("HTTP/1.1" + r_first[8:], r_heads, False))
            await writer.drain()
            if method != "HEAD" and status not in (204, 304):
                await copier(up_reader, writer, body)
        finally:
            if sending:
                sending.cancel()
                await asyncio.gather(sending, return_exceptions=True)
            up_writer.close()

    async def client(self, reader, writer):
        try:
            async with self.places:
                try:
                    await self.repondre(reader, writer)
                except (Invalide, asyncio.LimitOverrunError, UnicodeError, ValueError):
                    writer.write(self.page(400, "Requête refusée", "La requête est mal formée."))
                await writer.drain()
        except (OSError, asyncio.IncompleteReadError, asyncio.TimeoutError):
            pass
        finally:
            writer.close()


def tete(first, heads):
    return (first + "\r\n" + "".join(f"{n}: {v}\r\n" for n, v in heads) + "\r\n").encode("latin-1", "replace")


async def tuyau(a_reader, a_writer, b_reader, b_writer):
    """WebSocket : tout passe dans les deux sens, jusqu'à ce qu'un côté ferme."""
    tasks = [asyncio.create_task(copier(a_reader, b_writer)), asyncio.create_task(copier(b_reader, a_writer))]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def servir(r):
    """0 à l'heure prévue, 3 après trop de mauvais codes."""
    p = Passerelle(r)
    server = await asyncio.start_server(p.client, r["ip"], r["port"], limit=TETE)
    try:
        # l'heure réelle est relue souvent : une minuterie s'arrête pendant la mise en veille du PC
        while (left := r["fin"] - time.time()) > 0 and not p.fin.is_set():
            try:
                await asyncio.wait_for(p.fin.wait(), min(left, 10))
            except asyncio.TimeoutError:
                pass
        await asyncio.sleep(0.5)  # le temps d'envoyer la dernière page
        return 3 if p.erreurs >= ESSAIS else 0
    finally:
        server.close()


if __name__ == "__main__":
    # os._exit : les connexions encore ouvertes ne doivent pas prolonger le partage
    import os
    os._exit(asyncio.run(servir(json.loads(Path(sys.argv[1]).read_text()))))
