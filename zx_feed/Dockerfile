FROM ghcr.io/home-assistant/raspberrypi5-64-homeassistant:2026.12.3 AS fetch
WORKDIR /zx
RUN python3 -c "import urllib.request,hashlib,tarfile; urllib.request.urlretrieve('https://registry.npmjs.org/@openai/codex/-/codex-0.180.0-linux-arm64.tgz','cli.tgz'); assert hashlib.file_digest(open('cli.tgz','rb'),'sha256').hexdigest()=='c023b0091a4ecbd300f3dccdda38c65b325149569afd3b23878a151ee6372c12'; t=tarfile.open('cli.tgz'); t.extractall(members=[m for m in t if m.name.startswith('package/vendor/aarch64-unknown-linux-musl/') and '/voice/' not in m.name],filter='data')"
FROM ghcr.io/home-assistant/raspberrypi5-64-homeassistant:2026.12.3
WORKDIR /opt/feed
COPY --from=fetch /zx/package/vendor/aarch64-unknown-linux-musl/ /opt/cli/
RUN apk add --no-cache git ca-certificates
COPY paired.py device_id.py license_core.py launcher.py worker.py activate.html activate.js icon.png ./
RUN chmod 755 /opt/cli/bin/codex && /opt/cli/bin/codex --version && python3 -B -c "import homeassistant,yaml,launcher,worker" && git --version
ENTRYPOINT ["python3","-B","/opt/feed/launcher.py"]
CMD []
