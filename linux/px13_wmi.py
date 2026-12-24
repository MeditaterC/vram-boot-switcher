"""Ubuntu Secure Boot preflight and lifetime of the local ASUS WMI module."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import platform
import stat
import struct
import subprocess
import sys
import uuid

from ui_language import tr
_HERE = Path(__file__).resolve().parent
if not (_HERE / "wmi").is_dir() and (_HERE.parent / "wmi").is_dir():
    sys.path.append(str(_HERE.parent))
from wmi import identity

KERNEL = identity.KERNEL
MODULE = identity.MODULE
INSTALL = identity.INSTALL
FILES = identity.slot(KERNEL)
SYS = Path("/sys")
CONTROL = SYS / "kernel" / MODULE
GUID = "97845ED0-4E6D-11DE-8A39-0800200C9A66"
SHIM = "605dab50-e046-4300-abb6-3dd810dd8b23"
EFI = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
X509 = uuid.UUID("a5c059a1-94e4-4aa7-87b5-ab155c2bf072").bytes_le
# Preview choices when the AMD driver hides its table at 96 GiB.
# Every transition also needs the real table returned by ASUS WMI.
SIZES = (512, 1024, 2048, 4096, 8192, 16384, 32768, 65536, 98304)


@dataclass(frozen=True)
class Capability:
    candidate: bool
    ready: bool
    message: str
    can_enroll: bool = False
    can_prepare: bool = False
    pending_mok: bool = False


def manifest():
    try:
        meta = identity.metadata(FILES)
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError(tr("WMI module or certificate verification failed.")) from exc
    require(meta.get("source") == identity.source_id() and meta["kernel"] == platform.release(),
            tr("The local WMI build does not match this kernel or driver."))
    return meta


def pending_marker(variables):
    # Public receipt for the current boot. Never read MokAuth or store a password.
    info = (variables / ("MokNew-" + SHIM)).stat()
    return f"{manifest()['certificate']} {info.st_ino} {info.st_mtime_ns} {info.st_size}\n"


RECEIPT = Path("/run/px13-uma-switch-mok.pending")


def pending_verified(variables):
    try:
        info = RECEIPT.lstat()
        return (stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022
                and (variables / ("MokAuth-" + SHIM)).exists()
                and RECEIPT.read_text(encoding="ascii") == pending_marker(variables))
    except (OSError, ValueError):
        return False


def require(ok, message):
    if not ok:
        raise ValueError(message)


def enrolled(data, der):
    """Compare the full public certificate in the EFI_SIGNATURE_LIST records."""
    matches = 0
    while data:
        require(len(data) >= 28, tr("Incomplete MOK list."))
        kind, size, header, entry = struct.unpack_from("<16sIII", data)
        first = 28 + header
        require(first <= size <= len(data) and entry > 16 and (size - first) % entry == 0,
                tr("Invalid MOK list format."))
        if kind == X509:
            matches += sum(data[i+16:i+entry] == der for i in range(first, size, entry))
        data = data[size:]
    return matches == 1


def checked(path, digest):
    require(not path.is_symlink() and path.is_file(), tr("The WMI module or certificate is missing."))
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest, tr("WMI module or certificate verification failed."))
    return data


def check_device(sysdir):
    # Detect the management interface independently of product and BIOS names.
    wmi = sysdir / "bus/wmi/devices" / GUID
    require(wmi.is_dir() and (wmi / "object_id").read_text().strip() == "NB"
            and (wmi / "instance_count").read_text().strip() == "1"
            and (wmi.resolve().parents[2] / "firmware_node/uid").read_text().strip() == "ATK",
            tr("No matching ASUS ATK WMI device found."))


def capability(sysdir=SYS):
    """The unprivileged picker and --status never load a kernel module."""
    try:
        check_device(sysdir)
    except (OSError, ValueError) as exc:
        return Capability(False, False, str(exc))
    try:
        variables = sysdir / "firmware/efi/efivars"
        require((variables / ("SecureBoot-" + EFI)).read_bytes()[4:] == b"\x01"
                and (variables / ("SetupMode-" + EFI)).read_bytes()[4:] == b"\x00",
                tr("Could not confirm that Secure Boot is enabled."))
        modes = (sysdir / "kernel/security/lockdown").read_text()
        require("[integrity]" in modes or "[confidentiality]" in modes, tr("Could not verify kernel lockdown."))
        require(not (variables / ("MokSBStateRT-" + SHIM)).exists(), tr("Check the shim validation status."))
        require(not any((variables / (name + "-" + SHIM)).exists()
                        for name in ("MokDel", "MokDelAuth", "MokSBState")),
                tr("Other MOK changes are pending. Review them first."))
        if not os.path.lexists(FILES):
            require(not any((variables / (name + "-" + SHIM)).exists() for name in ("MokNew", "MokAuth")),
                    tr("Other MOK changes are pending. Review them first."))
            return Capability(True, False, tr("Set up ASUS WMI and submit its MOK public key in one terminal."),
                              can_prepare=True)
        trusted_install()
        meta = manifest()
        der = checked(FILES / identity.CERT, meta["certificate"])
        checked(FILES / identity.NAME, meta["module"])
        if not enrolled((variables / ("MokListRT-" + SHIM)).read_bytes()[4:], der):
            if any((variables / (name + "-" + SHIM)).exists() for name in ("MokNew", "MokAuth")):
                if pending_verified(variables):
                    return Capability(True, False, tr("Public key submitted. Restart into Linux when ready and confirm Enroll MOK."),
                                      pending_mok=True)
                raise ValueError(tr("A MOK request is pending. Check the list before submitting another request."))
            return Capability(True, False, tr("Enroll the signed module’s public key to finish setup."), True)
    except (OSError, ValueError) as exc:
        return Capability(True, False, str(exc))
    return Capability(True, True, tr("Certificate enrolled. Live VRAM options will be checked after authorization."))


def trusted_install():
    require(Path(__file__).resolve().parent == INSTALL and FILES == identity.slot(KERNEL),
            tr("Install the package first. Launch it from the application menu or installation directory."))
    for path in (INSTALL, INSTALL / "wmi", identity.STATE, FILES, FILES / "release.json",
                 FILES / identity.CERT, FILES / identity.NAME):
        info = path.lstat()
        require(not stat.S_ISLNK(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
                tr("Unexpected owner or permissions on installed files. Module loading canceled."))


def kmod(*args):
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, errors="replace", cwd="/",
                          env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})


@contextmanager
def loaded():
    """Only own a fresh, verified instance. Never unload someone else's module."""
    require(os.geteuid() == 0, tr("Administrator access is required to check live WMI settings."))
    state = capability()
    require(state.ready, tr("Could not enable ASUS WMI. ") + state.message)
    trusted_install()
    location = SYS / "module" / MODULE
    require(not location.exists() and not CONTROL.exists(), tr("The settings module is already loaded. Check for other operations first."))
    result = kmod("/usr/sbin/insmod", str(FILES / (MODULE + ".ko")))
    require(result.returncode == 0, tr("Could not load the signed module. Check the kernel, certificate and firmware options.\n") + result.stderr.strip())
    try:
        require((location / "version").read_text().strip() == identity.VERSION and
                (CONTROL / "status").is_file() and (CONTROL / "request").is_file(),
                tr("The WMI module interface is incomplete."))
        yield
    finally:
        result = kmod("/usr/sbin/rmmod", MODULE)
        if result.returncode != 0 or location.exists() or CONTROL.exists():
            # Do not hide an earlier failure or claim a committed request was undone.
            import sys
            cause = sys.exc_info()[1]
            prefix = f"{cause}\n" if cause is not None else ""
            raise ValueError(prefix + tr("Could not confirm module removal. Check its status before trying again.\n") + result.stderr.strip())


def read_status():
    raw = (CONTROL / "status").read_text(encoding="ascii").split()
    # DSTS has a six-byte header and at most 29 words, including Auto.
    # The module prints the current size followed by explicit sizes only.
    require(3 <= len(raw) <= (64 - 6) // 2 and all(x.isdecimal() for x in raw),
            tr("Invalid ASUS WMI state."))
    active, *options = map(int, raw)
    require(options == sorted(set(options)) and options[-1] == 96 * 1024
            and all(n > 0 and n % 512 == 0 for n in options) and active in options,
            tr("The ASUS WMI size table did not match. Switch canceled."))
    return active, {v: v for v in options}


def send(command):
    data = (command + "\n").encode("ascii")
    fd = os.open(CONTROL / "request", os.O_WRONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        require(os.write(fd, data) == len(data), tr("The WMI request was incomplete."))
    except OSError as exc:
        raise ValueError(tr("WMI rejected or did not confirm the setting. Verify VRAM before attempting another write. ") + str(exc)) from exc
    finally:
        os.close(fd)
