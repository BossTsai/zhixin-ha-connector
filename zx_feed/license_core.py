"""Device proof and validation of signed responses."""

import base64, hashlib, json, re, secrets, time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from cryptography.hazmat.primitives import hashes, serialization

def enc(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")

def dec(s):
    if not isinstance(s, str) or not re.fullmatch("[A-Za-z0-9_-]{1,1500}", s):
        raise ValueError()
    return base64.b64decode(s + "=" * (-len(s) % 4), altchars=b"-_", validate=True)

def pub(k):
    return enc(
        k.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
    )

def key_file(p):
    if not p.exists():
        with p.open("xb") as f:
            f.write(secrets.token_bytes(32))
        p.chmod(0o600)
    raw = p.read_bytes()
    if len(raw) != 32:
        raise ValueError()
    return raw

def device_key(seed, serial):
    material = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=seed, info=b"zhixin-pi-install-v1"
    ).derive(serial.encode())
    return Ed25519PrivateKey.from_private_bytes(material)

def fp(pk):
    if len(dec(pk)) != 32:
        raise ValueError()
    return base64.b32encode(hashlib.sha256(dec(pk)).digest()).decode()[:20]

def hwid(pk, serial):
    return enc(hashlib.sha256(b"zx-hw-v1" + dec(pk) + serial.encode()).digest())

def request(k, action, body):
    t = int(time.time())
    n = secrets.token_hex(16)
    return ".".join(
        (
            pub(k),
            str(t),
            n,
            enc(
                k.sign(
                    b"ZX1 "
                    + action.encode()
                    + b" "
                    + str(t).encode()
                    + b" "
                    + n.encode()
                    + b" "
                    + hashlib.sha256(body).digest()
                )
            ),
        )
    )

def validate_legacy(issuer, ticket, serial):
    payload, s = ticket.split(".")
    raw = dec(payload)
    Ed25519PublicKey.from_public_bytes(dec(issuer)).verify(
        dec(s), b"zx-license-v1 " + raw
    )
    pk, device = json.loads(raw)
    if hwid(pk, serial) != device:
        raise ValueError()
    return pk

DAY = 86400

GRACE = 30 * DAY

PERMANENT_INTERVAL = 15 * DAY

def inspect_signed(issuer, purpose, ticket):
    payload, s = ticket.split(".")
    raw = dec(payload)
    Ed25519PublicKey.from_public_bytes(dec(issuer)).verify(
        dec(s), b"zx-11/" + purpose.encode() + b" " + raw
    )
    return json.loads(raw)

def grant(issuer, ticket, serial):
    if isinstance(json.loads(dec(ticket.split(".")[0])), list):
        return dict(
            pk=validate_legacy(issuer, ticket, serial),
            plan="permanent",
            checked=0,
            end=0,
            status="legacy",
            expires=0,
        )
    g = inspect_signed(issuer, "grant", ticket)
    if g["hardware"] != hwid(g["pk"], serial) or g["plan"] not in (
        "permanent",
        "annual",
        "trial",
    ):
        raise ValueError()
    return g

def due_at(g):
    # Check at the trial boundary once. Expired tickets keep polling daily.
    if g["plan"] == "trial" and g["checked"] < g.get("end", 0):
        return min(g["checked"] + DAY, g["end"])
    return g["checked"] + (PERMANENT_INTERVAL if g["plan"] == "permanent" else DAY)

def cutoff(g):
    limit = g["checked"] + GRACE
    return limit if g["plan"] == "permanent" else min(g["end"], limit)

def usable(g, clock=None):
    t = int(time.time()) if clock is None else clock
    return (
        g["status"] in ("active", "expired", "paused")
        and g["checked"] > 0
        and g["checked"] - 90 <= t < cutoff(g)
    )

def validate(issuer, ticket, serial):
    return grant(issuer, ticket, serial)["pk"]

def verify_download(issuer, stamp, request_proof, data):
    info = inspect_signed(issuer, "download", stamp)
    if (
        info["proof"] != request_proof
        or info["sha256"] != hashlib.sha256(data).hexdigest()
        or not re.fullmatch(r"\d+\.\d+\.\d+", info["version"])
    ):
        raise ValueError()
    return tuple(int(x) for x in info["version"].split("."))
