"""Run only the checked release, reached through a private Unix socket."""

import http.client
import os
import re
import socketserver
import sys
import threading
import tempfile
import shutil
import signal
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def runtime_view(core):
    # The simulator runs as nobody. Expose only its imports and static page assets,
    # never the installation seed, chat database, or the writable runtime directory.
    with tempfile.TemporaryDirectory(prefix="zx-view-") as tmp:
        view = Path(tmp)
        for name in (
            "engine.py",
            "rules.py",
            "policy.py",
            "standards.py",
            "ui.html",
            "zhixin.png",
            "license.html",
            "license.css",
            "license.js",
            "support.svg",
        ):
            dst = view / name
            shutil.copyfile(Path(core) / name, dst)
            dst.chmod(0o644 if name.endswith(".py") else 0o600)
        view.chmod(0o711)
        yield view


def main():
    core, address, port, digest = sys.argv[1:]
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from launcher import verify

    verify(Path(core), digest)
    sys.path.insert(0, core)
    import serve

    # Use the bundled verifier instead of resolving a different installation by DNS.
    serve.policy.feed_connection = lambda timeout: http.client.HTTPConnection(
        "127.0.0.1", int(port), timeout=timeout
    )
    serve.CLI = "/opt/cli/bin/codex"
    if serve.policy.CHANNEL != "stable" or serve.installation()["state"] != "active":
        raise SystemExit(1)

    class PrivatePage(serve.Page):
        def uid(self):
            # Only root can connect. The ingress listener has checked HA's peer and forwarded the user.
            uid = self.headers.get("X-Remote-User-Id", "")
            return uid if re.fullmatch("[a-zA-Z0-9_-]{1,80}", uid) else None

        def do_GET(self):
            if self.path == "/health":
                self.send_response(204)
                self.end_headers()
                return
            super().do_GET()

    class Server(socketserver.ThreadingUnixStreamServer):
        daemon_threads = True

    os.umask(0o077)

    def terminate(*args):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, terminate)
    with runtime_view(core) as view:
        serve.ROOT = view
        threading.Thread(target=serve.sweep, daemon=True).start()
        with Server(address, PrivatePage) as httpd:
            httpd.serve_forever()


if __name__ == "__main__":
    main()
