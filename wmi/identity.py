# SPDX-License-Identifier: GPL-2.0-only
"""Local module storage. Only the public distribution inputs are versioned."""
import hashlib
import json
from pathlib import Path
import platform
import re

HERE = Path(__file__).resolve().parent
INSTALL = Path("/usr/lib/uma-boot-switch-asus")
STATE = Path("/var/lib/uma-boot-switch-asus")
SOURCES = ("Kbuild", "px13_uma.h", "px13_wmi_uma.c")
KERNEL = platform.release()
MODULE = "px13_wmi_uma"
VERSION = "1.5.0"
CERT = "PX13-UMA.der"
NAME = MODULE + ".ko"


def source_id():
    hasher = hashlib.sha256()
    for filename in SOURCES:
        hasher.update(hashlib.sha256((HERE / filename).read_bytes()).digest())
    return hasher.hexdigest()


def slot(kernel):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+_~-]{0,127}", kernel):
        raise ValueError("Invalid kernel release")
    return STATE / (kernel + "-" + source_id())


def metadata(folder):
    path = folder / "release.json"
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
        raise ValueError("Missing or invalid local WMI manifest")
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or any(not isinstance(data.get(k), str) for k in
                                        ("module", "certificate", "original", "kernel", "signer")):
        raise ValueError("Malformed local WMI manifest")
    if not all(re.fullmatch("[a-f0-9]{64}", data[k]) for k in ("module", "certificate", "original")):
        raise ValueError("Invalid WMI file digest")
    if not re.fullmatch(r"[a-zA-Z0-9 ._-]{1,64}", data["signer"]):
        raise ValueError("Invalid WMI signer")
    return data
