import time, os, asyncio, json, re, secrets
from pathlib import Path
from aiohttp import web, ClientSession, ClientTimeout
import license_core as lc
from device_id import identity

BASE = Path(__file__).resolve().parent
READ = "/stable.git/info/refs?service=git-upload-pack"
FETCH = "/stable.git/git-upload-pack"
ACT = "/v1/activate"
CHECK = "/v1/check"


# Only public connection details. Explicit installer settings take precedence as a pair.
SERVICE_ORIGIN = "https://zhixin-update.duckdns.org:28443"
SERVICE_ISSUER = "5ScZVdWliu4ipji6ZPY8xKzH25tV1w8HlckMqUa25QE"

class Install:
    def __init__(self, root, opt, serial, context=True):
        self.ticket = root / "ticket"
        self.boot = secrets.token_hex(16)
        self.latest = root / "accepted.version"
        self.last_error = ""
        self.last_attempt = 0
        self.retry_after = 0
        self.acknowledged = False
        origin = (opt.get("origin") or "").strip()
        self.origin = origin.rstrip("/")
        self.issuer = (opt.get("issuer") or "").strip()
        if not origin and not self.issuer:
            self.origin, self.issuer = SERVICE_ORIGIN, SERVICE_ISSUER
        self.context = context
        self.serial = serial
        self.nonce = secrets.token_hex(24)
        self.key = (
            lc.device_key(lc.key_file(root / "install.seed"), serial)
            if serial
            else None
        )
        self.pk = lc.pub(self.key) if self.key else None
        self.busy = False

    def configured(self):
        return bool(
            re.fullmatch(r"https://[A-Za-z0-9.-]+(:[0-9]{1,5})?", self.origin)
            and re.fullmatch("[A-Za-z0-9_-]{43}", self.issuer)
        )

    def install_url(self):
        g = self.claims()
        if not (
            self.configured()
            and g
            and lc.usable(g)
            and g["status"] == "active"
            and (not g["expires"] or g["expires"] > time.time())
        ):
            return ""
        return "http://fce2fc54-zx-feed:8181/stable.git"

    def check(self, ticket):
        return self.pk and lc.validate(self.issuer, ticket, self.serial) == self.pk

    def valid(self):
        try:
            ticket = self.ticket.read_text()
            if self.check(ticket):
                return ticket
        except Exception:
            pass
        return None

    async def upstream(self, method, path, data, protocol=None):
        if not self.key or not self.configured():
            raise web.HTTPForbidden()
        headers = {
            "X-ZX-Proof": lc.request(self.key, method + " " + path, data),
            "Accept-Encoding": "identity",
        }
        if protocol == "version=2":
            headers["Git-Protocol"] = protocol
        if method == "POST":
            headers["Content-Type"] = (
                "application/json"
                if path in (ACT, CHECK)
                else "application/x-git-upload-pack-request"
            )
        async with ClientSession(
            timeout=ClientTimeout(total=30), auto_decompress=False
        ) as http:
            async with http.request(
                method,
                self.origin + path,
                data=data or None,
                headers=headers,
                ssl=self.context,
                allow_redirects=False,
            ) as r:
                if r.status == 403:
                    raise web.HTTPForbidden()
                if r.status == 404:
                    raise web.HTTPNotFound()
                if r.status == 429:
                    raise web.HTTPTooManyRequests()
                expected = (
                    "application/json"
                    if path in (ACT, CHECK)
                    else "application/x-git-upload-pack-"
                    + ("result" if method == "POST" else "advertisement")
                )
                if r.status != 200 or r.content_type != expected:
                    raise web.HTTPBadGateway()
                buf = bytearray()
                async for chunk in r.content.iter_chunked(65536):
                    buf.extend(chunk)
                    if len(buf) > (4096 if path in (ACT, CHECK) else 16 * 1024 * 1024):
                        raise web.HTTPBadGateway()
                if path in (READ, FETCH):
                    try:
                        v = lc.verify_download(
                            self.issuer,
                            r.headers.get("X-ZX-Release", ""),
                            headers["X-ZX-Proof"],
                            buf,
                        )
                        if self.latest.exists() and v < tuple(
                            map(int, self.latest.read_text().split("."))
                        ):
                            raise ValueError()
                        version = ".".join(map(str, v))
                        if (
                            not self.latest.exists()
                            or self.latest.read_text() != version
                        ):
                            tmp = self.latest.with_suffix(".tmp")
                            tmp.write_text(version)
                            tmp.replace(self.latest)
                    except Exception:
                        raise web.HTTPBadGateway() from None
                return bytes(buf), expected

    async def activate(self, code):
        code = re.sub(r"[\s-]", "", str(code)).upper()
        if not re.fullmatch("[A-Z2-7]{24}", code) or self.busy or not self.pk:
            raise web.HTTPBadRequest()
        self.busy = True
        try:
            raw = json.dumps(
                dict(
                    code=code, hardware=lc.hwid(self.pk, self.serial), session=self.boot
                )
            ).encode()
            obj = json.loads((await self.upstream("POST", ACT, raw))[0])
            grant = lc.grant(self.issuer, obj["ticket"], self.serial)
            if not lc.usable(grant) or abs(time.time() - grant["checked"]) > 90:
                raise ValueError()
            self.save(obj)
            self.acknowledged = False
            self.retry_after = 0
        finally:
            self.busy = False

    def save(self, obj):
        if obj["issuer"] != self.issuer or not self.check(obj["ticket"]):
            raise ValueError()
        tmp = self.ticket.with_suffix(".new")
        tmp.write_text(obj["ticket"])
        tmp.replace(self.ticket)
        self.last_error = ""

    def claims(self):
        ticket = self.valid()
        return lc.grant(self.issuer, ticket, self.serial) if ticket else None

    def status(self):
        g = self.claims()
        if not g:
            return {}
        ts = int(time.time())
        check = g["checked"]
        return dict(
            plan=g["plan"],
            expires=g["expires"],
            checked=check,
            usable=lc.usable(g),
            due=lc.due_at(g),
            cutoff=lc.cutoff(g),
            revoked_at=g.get("revoked_at"),
            status=g["status"],
            overdue=ts >= check + lc.GRACE,
            remaining=max(0, (check + lc.GRACE - ts + 86399) // 86400),
            error=self.last_error,
        )

    async def query(self, g, ack=False):
        data = json.dumps(
            dict(
                session=self.boot,
                hardware=g["hardware"],
                generation=g["generation"],
                ack=ack,
            )
        ).encode()
        obj = json.loads((await self.upstream("POST", CHECK, data))[0])
        new = lc.grant(self.issuer, obj["ticket"], self.serial)
        if (
            new["pk"] != self.pk
            or new["generation"] != g["generation"]
            or new["hardware"] != g["hardware"]
            or (
                new["plan"] != g["plan"]
                and not (
                    g["plan"] == "trial" and g["status"] != "revoked"
                    and new["plan"] == "permanent" and new["end"] == 0
                    and new["status"] in ("active", "expired", "paused", "revoked")
                )
            )
            or (ack and new["status"] != "revoked")
            or obj["issuer"] != self.issuer
        ):
            raise ValueError()
        if new["status"] != "revoked" and (
            ack
            or new["checked"] < g["checked"]
            or abs(new["checked"] - time.time()) > 90
        ):
            raise ValueError()
        return obj, new

    async def refresh(self):
        g = self.claims()
        if not g or self.busy:
            return False
        self.busy = True
        self.last_attempt = time.monotonic()
        self.retry_after = self.last_attempt + 3600 + secrets.randbelow(300)
        try:
            if g["status"] != "revoked":
                obj, g = await self.query(g)
                # Persist the signed decision before reporting it to the center.
                self.save(obj)
            if g["status"] == "revoked":
                obj, g = await self.query(g, ack=True)
                self.save(obj)
                self.acknowledged = True
            self.retry_after = 0
            self.last_error = ""
            return True
        except web.HTTPForbidden:
            self.last_error = "中心拒絕驗證，請核對裝置與授權。"
        except Exception:
            self.last_error = "無法完成連線或簽章驗證，保留上次狀態。"
        finally:
            self.busy = False
        return False

    def due(self, now):
        g = self.claims()
        if not g or self.busy:
            return False
        if g["status"] == "revoked" and self.acknowledged:
            return False
        if self.retry_after:
            return time.monotonic() >= self.retry_after
        return g["status"] == "revoked" or now >= lc.due_at(g)

    async def schedule(self):
        # A reboot is an opportunity to pick up a retirement immediately.
        if self.valid():
            await self.refresh()
        while True:
            if self.due(int(time.time())):
                await self.refresh()
            await asyncio.sleep(60)


def apps(inst, peer="172.30.32.2"):
    @web.middleware
    async def protect(req, handler):
        if req.remote != peer or not req.headers.get("X-Remote-User-Id"):
            raise web.HTTPForbidden()
        r = await handler(req)
        r.headers.update(
            {
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'",
            }
        )
        return r

    ui = web.Application(middlewares=[protect], client_max_size=1024)
    git = web.Application(client_max_size=1024**2)

    async def view(req):
        if req.path == "/status":
            return web.json_response(
                dict(
                    nonce=inst.nonce,
                    device=lc.fp(inst.pk) if inst.pk else "",
                    configured=inst.configured(),
                    paired=bool(inst.valid()),
                    license=inst.status(),
                    repository=inst.install_url(),
                )
            )
        return web.FileResponse(
            BASE
            / {
                "/": "activate.html",
                "/activate.js": "activate.js",
                "/icon.png": "icon.png",
            }[req.path]
        )

    async def activate(req):
        if (
            req.content_type != "application/json"
            or req.headers.get("X-ZX-Nonce") != inst.nonce
            or req.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
        ):
            raise web.HTTPForbidden()
        try:
            if req.path == "/refresh":
                if inst.last_attempt and time.monotonic() - inst.last_attempt < 30:
                    raise web.HTTPTooManyRequests()
                return web.json_response({"ok": await inst.refresh()})
            if not inst.configured():
                raise web.HTTPServiceUnavailable()
            try:
                await inst.activate((await req.json())["code"])
            except web.HTTPForbidden:
                return web.json_response({"error": "code_rejected"}, status=403)
            return web.json_response({"ok": True})
        except web.HTTPException:
            raise
        except Exception:
            raise web.HTTPBadGateway() from None

    async def relay(req):
        # A status signature never substitutes for a local access proof.
        match = re.fullmatch("/(state|recheck)/([a-f0-9]{48})", req.raw_path)
        if match:
            operation, nonce = match.groups()
            force = operation == "recheck"
            if (
                req.method != ("POST" if force else "GET")
                or req.headers.get("X-ZX-Local") != "1"
            ):
                raise web.HTTPForbidden()
            result = "local"
            if force:
                if inst.busy or (
                    inst.last_attempt and time.monotonic() - inst.last_attempt < 30
                ):
                    result = "wait"
                else:
                    result = "verified" if await inst.refresh() else "failed"
            ticket = inst.valid()
            if not ticket:
                raise web.HTTPConflict()
            proof = lc.request(
                inst.key, "STATE " + nonce + " " + result, ticket.encode()
            )
            return web.json_response(
                dict(ticket=ticket, proof=proof, result=result),
                headers={"Cache-Control": "no-store"},
            )
        ticket = inst.valid()
        if not ticket or not lc.usable(lc.grant(inst.issuer, ticket, inst.serial)):
            raise web.HTTPForbidden()
        # Only sign local challenges in a separate namespace, never arbitrary data.
        if req.method == "GET" and re.fullmatch("/proof/[a-f0-9]{48}", req.raw_path):
            return web.json_response(
                dict(
                    ticket=ticket,
                    proof=lc.request(inst.key, "LOCAL " + req.raw_path[7:], b""),
                ),
                headers={"Cache-Control": "no-store"},
            )
        if req.remote != peer or (req.method, req.raw_path) not in (
            ("GET", READ),
            ("POST", FETCH),
        ):
            raise web.HTTPForbidden()
        try:
            raw, mime = await inst.upstream(
                req.method,
                req.raw_path,
                await req.read(),
                req.headers.get("Git-Protocol"),
            )
            return web.Response(
                body=raw, content_type=mime, headers={"Cache-Control": "no-store"}
            )
        except web.HTTPException:
            raise
        except Exception:
            raise web.HTTPServiceUnavailable() from None

    for path in ("/", "/activate.js", "/icon.png", "/status"):
        ui.router.add_get(path, view)
    ui.router.add_post("/activate", activate)
    ui.router.add_post("/refresh", activate)
    git.router.add_route("*", "/{path:.*}", relay)
    return ui, git


async def main():
    os.umask(0o077)
    root = Path("/data")
    try:
        serial = identity()
    except (OSError, ValueError):
        serial = None
    inst = Install(root, json.loads((root / "options.json").read_bytes()), serial)
    for app, port in zip(apps(inst), (8099, 8181)):
        r = web.AppRunner(app, access_log=None)
        await r.setup()
        await web.TCPSite(r, "0.0.0.0", port).start()
    await inst.schedule()


if __name__ == "__main__":
    asyncio.run(main())
