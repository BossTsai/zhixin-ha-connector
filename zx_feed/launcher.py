"""One HA ingress, an authenticated loopback Git transport and a pinned runtime."""

import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import time

from aiohttp import web, ClientSession, ClientTimeout, UnixConnector
import paired

BASE = Path(__file__).resolve().parent
RELEASE = "0.23.0"
DIGEST = "e940f0d81b8f920299111e41f3327cdae3218ee553249b0aa09ef0083b1a7564"
DATA = Path("/data")
LOCAL = "127.0.0.1"
ENV = dict(
    PATH=os.environ["PATH"],
    LANG="C",
    GIT_CONFIG_NOSYSTEM="1",
    GIT_CONFIG_GLOBAL=os.devnull,
    GIT_TERMINAL_PROMPT="0",
    GIT_ALLOW_PROTOCOL="http",
)


def verify(folder, digest):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("missing")
    files = sorted(folder.iterdir())
    if len(files) != 24 or sum(p.lstat().st_size for p in files) > 1500000:
        raise ValueError("size")
    h = hashlib.sha256()
    for p in files:
        if (
            not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", p.name)
            or p.is_symlink()
            or not p.is_file()
        ):
            raise ValueError("entry")
        h.update(p.name.encode() + hashlib.sha256(p.read_bytes()).digest())
    if not secrets.compare_digest(h.hexdigest(), digest):
        raise ValueError("unapproved")
    for p in files:
        if p.suffix == ".py":
            compile(p.read_bytes(), p.name, "exec")


def fetch(root, port, digest):
    # No hooks, Git checkout, Dockerfile execution or shell from the downloaded tree.
    with tempfile.TemporaryDirectory(dir=root) as tmp:

        def git(*args):
            return subprocess.run(
                [
                    "git",
                    "-c",
                    "http.followRedirects=false",
                    "-c",
                    "fetch.fsckObjects=true",
                    *args,
                ],
                cwd=tmp,
                env=ENV,
                capture_output=True,
                check=True,
                timeout=80,
            ).stdout

        git(
            "clone",
            "--no-checkout",
            "--single-branch",
            "--branch",
            "main",
            "--no-tags",
            f"http://{LOCAL}:{port}/stable.git",
            ".",
        )
        target = Path(tmp) / "verified"
        target.mkdir(mode=0o700)
        tree = git("ls-tree", "-rz", "HEAD").rstrip(b"\0").split(b"\0")
        if len(tree) != 25:
            raise ValueError("unexpected tree")
        for entry in tree:
            meta, name = entry.split(b"\t", 1)
            if name == b"repository.yaml":
                continue
            if not re.fullmatch(rb"100644 blob [0-9a-f]{40}", meta) or not re.fullmatch(
                rb"[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]{1,64}", name
            ):
                raise ValueError("invalid entry")
            leaf = name.decode().split("/")[1]
            if leaf.startswith("."):
                raise ValueError("hidden")
            with (target / leaf).open("xb") as f:
                f.write(git("cat-file", "blob", meta.split()[-1].decode()))
        verify(target, digest)
        # New versions have their own directory. Retain any failed copy for diagnosis.
        dest = root / digest
        if dest.exists() or dest.is_symlink():
            dest.rename(root / ("invalid-" + secrets.token_hex(8)))
        target.rename(dest)


class Runtime:
    def __init__(self, inst, root, port=8181, digest=DIGEST):
        self.inst, self.root, self.port, self.digest = inst, root, port, digest
        self.sock = root / "private.sock"
        self.child = self.job = None
        self.phase = "waiting"
        self.retry_at = 0

    def usable(self):
        return bool(self.inst.status().get("usable"))

    def ready(self):
        return (
            self.phase == "ready"
            and self.child is not None
            and self.child.returncode is None
            and self.usable()
        )

    def start(self):
        if self.ready() or (self.job and not self.job.done()) or not self.usable():
            return
        self.phase = "checking"
        self.job = asyncio.create_task(self.install())

    async def stop(self):
        child = self.child
        self.child = None
        if child and child.returncode is None:
            try:
                os.killpg(child.pid, signal.SIGTERM)
                await asyncio.wait_for(child.wait(), 6)
            except asyncio.TimeoutError:
                os.killpg(child.pid, signal.SIGKILL)
                await child.wait()
            except ProcessLookupError:
                pass

    async def install(self):
        core = self.root / self.digest
        try:
            await self.stop()
            try:
                await asyncio.to_thread(verify, core, self.digest)
            except (ValueError, OSError, SyntaxError):
                if not self.inst.install_url():
                    self.phase = "ineligible"
                    return
                self.phase = "downloading"
                await asyncio.to_thread(fetch, self.root, self.port, self.digest)
            await asyncio.to_thread(verify, core, self.digest)
            if not self.usable():
                self.phase = "waiting"
                return
            self.phase = "starting"
            self.sock.unlink(missing_ok=True)
            self.child = await asyncio.create_subprocess_exec(
                sys.executable,
                "-IB",
                str(BASE / "worker.py"),
                str(core),
                str(self.sock),
                str(self.port),
                self.digest,
                start_new_session=True,
                cwd=core,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            for _ in range(180):
                if self.child.returncode is not None:
                    break
                if self.sock.is_socket():
                    async with ClientSession(
                        connector=UnixConnector(path=str(self.sock)),
                        timeout=ClientTimeout(total=6),
                    ) as client:
                        async with client.get("http://localhost/health") as r:
                            if r.status == 204 and self.usable():
                                self.phase = "ready"
                                return
                            break
                await asyncio.sleep(0.25)
            raise RuntimeError()
        except Exception:
            self.retry_at = time.monotonic() + 300
            self.phase = "failed"
            await self.stop()

    async def supervise(self):
        # Recheck on boot before serving a cached core. Signed offline grace still applies.
        if self.inst.valid():
            await self.inst.refresh()
        while True:
            if self.inst.due(int(time.time())):
                await self.inst.refresh()
            if not self.usable():
                if self.child and (not self.job or self.job.done()):
                    await self.stop()
                    self.phase = "waiting"
            elif time.monotonic() >= self.retry_at:
                self.start()
            await asyncio.sleep(10)


def app(rt, peer="172.30.32.2"):
    inst = rt.inst

    @web.middleware
    async def guard(req, handler):
        uid = req.headers.get("X-Remote-User-Id", "")
        if req.remote != peer or not re.fullmatch("[a-zA-Z0-9_-]{1,80}", uid):
            raise web.HTTPForbidden()
        if req.method == "POST" and (
            req.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
            or req.content_type != "application/json"
        ):
            raise web.HTTPForbidden()
        response = await handler(req)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            }
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'unsafe-inline'; object-src 'none'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'",
        )
        return response

    async def handle(req):
        path = req.path
        if req.method == "GET":
            if path == "/status":
                return web.json_response(
                    dict(
                        nonce=inst.nonce,
                        device=paired.lc.fp(inst.pk) if inst.pk else "",
                        paired=bool(inst.valid()),
                        configured=inst.configured(),
                        license=inst.status(),
                        phase=rt.phase,
                        ready=rt.ready(),
                        release=RELEASE,
                    )
                )
            if path == "/manage" or (path == "/" and not rt.ready()):
                return web.FileResponse(BASE / "activate.html")
            if path in ("/activate.js", "/icon.png"):
                return web.FileResponse(BASE / path[1:])
        elif req.method == "POST" and path in ("/activate", "/refresh", "/retry"):
            if not inst.configured() or req.headers.get("X-ZX-Nonce") != inst.nonce:
                raise web.HTTPForbidden()
            raw = await req.read()
            if len(raw) > 1024:
                raise web.HTTPBadRequest()
            try:
                if path == "/activate":
                    if rt.usable():
                        raise web.HTTPConflict()
                    await inst.activate(json.loads(raw)["code"])
                elif path == "/refresh":
                    if inst.last_attempt and time.monotonic() - inst.last_attempt < 30:
                        raise web.HTTPTooManyRequests()
                    if not await inst.refresh():
                        raise web.HTTPBadGateway()
                rt.start()
                return web.json_response({"ok": True})
            except web.HTTPException:
                raise
            except (KeyError, json.JSONDecodeError, TypeError):
                raise web.HTTPBadRequest() from None
            except Exception:
                raise web.HTTPBadGateway() from None
        if not rt.ready():
            return web.json_response({"locked": True}, status=423)
        if req.method not in ("GET", "POST") or not re.fullmatch(
            r"/[a-zA-Z0-9_.-]*", path
        ):
            raise web.HTTPForbidden()
        headers = {
            k: req.headers[k]
            for k in (
                "Content-Type",
                "X-ZX-Window",
                "X-Remote-User-Id",
                "Sec-Fetch-Site",
            )
            if k in req.headers
        }
        async with ClientSession(
            connector=UnixConnector(path=str(rt.sock)), timeout=ClientTimeout(total=95)
        ) as client:
            async with client.request(
                req.method,
                "http://localhost" + path,
                headers=headers,
                data=await req.read(),
                allow_redirects=False,
            ) as r:
                return web.Response(
                    status=r.status,
                    body=await r.read(),
                    headers={
                        k: r.headers[k]
                        for k in ("Content-Type", "Content-Security-Policy")
                        if k in r.headers
                    },
                )

    ui = web.Application(middlewares=[guard], client_max_size=112000)
    ui.router.add_route("*", "/{path:.*}", handle)
    return ui


async def main():
    os.umask(0o077)
    root = DATA / "runtime"
    root.mkdir(mode=0o700, exist_ok=True)
    try:
        serial = paired.identity()
    except (OSError, ValueError):
        serial = None
    inst = paired.Install(
        DATA, json.loads((DATA / "options.json").read_bytes()), serial
    )
    if (inst.origin, inst.issuer) != (paired.SERVICE_ORIGIN, paired.SERVICE_ISSUER):
        raise SystemExit("請使用智新 AI 管家的預設站台與公開驗證碼。")
    rt = Runtime(inst, root)
    _, relay = paired.apps(inst, LOCAL)
    for service, host, port in [(relay, LOCAL, rt.port), (app(rt), "0.0.0.0", 8099)]:
        runner = web.AppRunner(service, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, host, port).start()
    try:
        await rt.supervise()
    finally:
        await rt.stop()


if __name__ == "__main__":
    asyncio.run(main())
