"""Passerelle de partage, avec une fausse app sur ce PC."""
import asyncio, sys, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import partage


class Partage(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.seen, self.reply = [], b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"
        up = await asyncio.start_server(self.app, "127.0.0.1", 0)
        self.target = up.sockets[0].getsockname()[1]
        self.p = partage.Passerelle({"ip": "127.0.0.1", "port": 1, "cible": self.target, "schema": "http", "code": "123456", "cle": "CLE", "session": "SESSION", "fin": time.time() + 60})
        server = await asyncio.start_server(self.p.client, "127.0.0.1", 0, limit=partage.TETE)
        self.port = server.sockets[0].getsockname()[1]
        self.p.hote, self.p.public = f"127.0.0.1:{self.port}", f"http://127.0.0.1:{self.port}"
        self.cookie = f"Cookie: a=1; {self.p.cookie}=SESSION; b=2"
        self.addCleanup(up.close)
        self.addCleanup(server.close)

    async def app(self, reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        entry = [head.decode(), b""]
        self.seen.append(entry)
        if b"Upgrade: websocket" in head:
            writer.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: x\r\n\r\n")
            writer.write(b"echo:" + await reader.read(100))
        else:
            if b"Content-Length: 5" in head:
                entry[1] = await reader.readexactly(5)
            elif b"chunked" in head:
                entry[1] = await reader.readuntil(b"0\r\n\r\n")
            writer.write(self.reply)
        await writer.drain()
        writer.close()

    async def ask(self, first, *heads, body=b"", host=None):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        writer.write("\r\n".join([first + " HTTP/1.1", f"Host: {host or self.p.hote}", *heads, "", ""]).encode() + body)
        await writer.drain()
        out = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        return out.decode()

    async def code(self, code):
        body = f"code={code}".encode()
        return await self.ask("POST /__settinger__/code", f"Content-Length: {len(body)}", body=body)

    async def test_rien_sans_code(self):
        for heads in ((), ("Cookie: " + self.p.cookie + "=faux",), ("Connection: Upgrade", "Upgrade: websocket")):
            self.assertIn(" 401 ", (await self.ask("GET /", *heads)).split("\r\n")[0])
        self.assertIn(" 401 ", await self.ask("GET /__settinger__/ouvrir?cle=faux"))
        self.assertEqual(self.seen, [])

    async def test_code_et_lien(self):
        for r in (await self.code("123456"), await self.ask("GET /__settinger__/ouvrir?cle=CLE")):
            self.assertIn(" 303 ", r)
            self.assertIn(f"Set-Cookie: {self.p.cookie}=SESSION; Path=/; HttpOnly; SameSite=Lax", r)

    async def test_coupe_apres_trop_d_erreurs(self):
        for _ in range(partage.ESSAIS):
            self.assertFalse(self.p.fin.is_set())
            await self.code("000000")
        self.assertTrue(self.p.fin.is_set())
        self.assertIn(" 403 ", await self.code("123456"))

    async def test_autre_nom_refuse(self):
        self.assertIn(" 421 ", await self.ask("GET /", self.cookie, host="site-piege.example"))
        self.assertEqual(self.seen, [])

    async def test_l_app_croit_etre_en_local(self):
        r = await self.ask("GET /page?x=1", self.cookie, f"Origin: {self.p.public}", f"Referer: {self.p.public}/a", "X-Forwarded-Host: piege", "Connection: keep-alive, X-Saut", "X-Saut: 1")
        self.assertTrue(r.endswith("ok"))
        head = self.seen[0][0]
        for l in (f"Host: localhost:{self.target}", f"Origin: http://localhost:{self.target}", f"Referer: http://localhost:{self.target}/a", "Cookie: a=1; b=2", "Connection: close"):
            self.assertIn(l + "\r\n", head)
        for absent in ("SESSION", "piege", "X-Saut"):
            self.assertNotIn(absent, head)
        await self.ask("GET /", self.cookie, "Origin: http://ailleurs.example")
        self.assertIn("Origin: http://ailleurs.example\r\n", self.seen[1][0])

    async def test_reponse_adaptee(self):
        self.reply = (f"HTTP/1.1 302 Found\r\nLocation: http://localhost:{self.target}/login\r\nSet-Cookie: s=1; Domain=localhost; Secure; SameSite=None; Path=/\r\n"
                      "Strict-Transport-Security: max-age=9\r\nTransfer-Encoding: chunked\r\n\r\n3;x=y\r\nabc\r\n0\r\n\r\n").encode()
        r = await self.ask("GET /", self.cookie)
        self.assertIn(f"Location: {self.p.public}/login\r\n", r)
        self.assertIn("Set-Cookie: s=1; SameSite=Lax; Path=/\r\n", r)
        self.assertNotIn("Strict-Transport", r)
        self.assertTrue(r.endswith("3\r\nabc\r\n0\r\n\r\n"))

    async def test_corps(self):
        await self.ask("POST /", self.cookie, "Content-Length: 5", body=b"abcdeGET /suite HTTP/1.1\r\n\r\n")
        await self.ask("POST /", self.cookie, "Transfer-Encoding: chunked", body=b"2\r\nab\r\n0\r\n\r\n")
        self.assertEqual([s[1] for s in self.seen], [b"abcde", b"2\r\nab\r\n0\r\n\r\n"])

    async def test_requetes_ambigues_refusees(self):
        for heads in (("Content-Length: 5", "Transfer-Encoding: chunked"), ("Content-Length: 5", "Content-Length: 6"), ("Content-Length: +5",), ("Transfer-Encoding: gzip, chunked",),
                      ("Mauvais : x",), ("X: a\nY: b",), (" suite",)):
            with self.subTest(heads):
                self.assertIn(" 400 ", await self.ask("POST /", self.cookie, *heads))
        self.assertIn(" 400 ", await self.ask("GET http://ailleurs/", self.cookie))
        self.assertEqual(self.seen, [])

    async def test_websocket(self):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        writer.write(f"GET /hmr HTTP/1.1\r\nHost: {self.p.hote}\r\n{self.cookie}\r\nConnection: keep-alive, Upgrade\r\nUpgrade: websocket\r\n\r\n".encode())
        self.assertIn(b" 101 ", await reader.readuntil(b"\r\n\r\n"))
        writer.write(b"salut")
        self.assertEqual(await asyncio.wait_for(reader.read(), 5), b"echo:salut")
        writer.close()

    async def test_taille_du_corps_toujours_transmise(self):
        await self.ask("POST /", self.cookie, "Content-Length: 5", "Connection: Content-Length, Host, Cookie", body=b"abcde")
        await self.ask("POST /", self.cookie, "Transfer-Encoding: chunked", "Connection: Transfer-Encoding", body=b"2\r\nab\r\n0\r\n\r\n")
        self.assertIn("Content-Length: 5\r\n", self.seen[0][0])
        self.assertIn(f"Host: localhost:{self.target}\r\n", self.seen[0][0])
        self.assertIn("Transfer-Encoding: chunked\r\n", self.seen[1][0])
        self.assertEqual([s[1] for s in self.seen], [b"abcde", b"2\r\nab\r\n0\r\n\r\n"])

    async def test_heure_passee(self):
        self.p.r["fin"] = time.time() - 1
        self.assertIn(" 403 ", await self.ask("GET /", self.cookie))
        self.assertTrue(self.p.fin.is_set())
        self.assertEqual(self.seen, [])

    async def test_retour_de_veille(self):
        """La minuterie n'a presque pas avancé, l'heure réelle si."""
        real, jump, waited = time.time, [0], asyncio.wait_for

        async def attente(x, t):
            jump[0] = 9999
            return await waited(x, 0.01)
        with mock.patch.object(partage.time, "time", lambda: real() + jump[0]), mock.patch.object(partage.asyncio, "wait_for", attente):
            self.assertEqual(await partage.servir({**self.p.r, "port": 0, "fin": real() + 3600}), 0)

    async def test_app_arretee(self):
        self.p.r["cible"] = 1
        self.assertIn(" 502 ", await self.ask("GET /", self.cookie))

    async def test_fin_a_l_heure(self):
        self.assertEqual(await partage.servir({**self.p.r, "port": 0, "fin": 0}), 0)


if __name__ == "__main__":
    unittest.main()
