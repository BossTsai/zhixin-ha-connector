"""Use one stable hardware source per architecture. Never fall back to a NIC."""

import platform, re, uuid
from pathlib import Path


def identity(root=Path("/"), machine=None):
    cpu = (machine or platform.machine()).lower()
    if cpu in ("amd64", "x86_64"):
        u = uuid.UUID((root / "sys/class/dmi/id/product_uuid").read_text().strip())
        if len(set(u.hex)) < 4 or u.hex in {
            "03000200040005000006000700080009",
            "00020003000400050006000700080009",
            "0123456789abcdef0123456789abcdef",
        }:
            raise ValueError()
        return "dmi:" + u.hex
    if cpu not in ("arm64", "aarch64"):
        raise ValueError()
    # Use a common, normalized value across both views of the same board.
    cpuinfo = (root / "proc/cpuinfo").read_text()
    values = re.findall(
        r"^Serial[ \t]*:[ \t]*([a-fA-F0-9]{8,32})[ \t]*$", cpuinfo, re.M
    )
    if not values:
        values = [
            (root / "sys/firmware/devicetree/base/serial-number")
            .read_text()
            .strip("\0\r\n ")
        ]
    val = values[0].lower()
    if (
        len(values) != 1
        or not re.fullmatch("[0-9a-f]{8,32}", val)
        or len(set(val)) < 2
        or val in {"0123456789abcdef", "12345678", "0000000012345678"}
    ):
        raise ValueError()
    return "arm:" + format(int(val, 16), "x")
