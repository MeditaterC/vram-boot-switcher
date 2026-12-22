"""Ubuntu Secure Boot preflight and lifetime of the paired PX13 UMA module."""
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
import uuid

KERNEL = "7.0.0-48-generic"
BIOS = "HN7306EA.314"
MODULE = "px13_wmi_uma"
CERT_SHA256 = "aa5e9fc36b47d0ac77684ccc27f73c1c30fb989fa02fd18b724a175173b82407"
MODULE_SHA256 = "4ce240dc290096f8a744907f0d5e06d1417bce6dc15843d42503a9a52fa1ecfb"
INSTALL = Path("/usr/lib/px13-uma-switch")
FILES = Path(__file__).resolve().parent / "wmi/signed"
SYS = Path("/sys")
CONTROL = SYS / "kernel" / MODULE
GUID = "97845ED0-4E6D-11DE-8A39-0800200C9A66"
SHIM = "605dab50-e046-4300-abb6-3dd810dd8b23"
EFI = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
X509 = uuid.UUID("a5c059a1-94e4-4aa7-87b5-ab155c2bf072").bytes_le
# Exact UMA4 layout seen on the 128 GiB HN7306EA.314. This is only a gate.
# No transition uses the table without another live DSTS inside the module.
SIZES = (512, 1024, 2048, 4096, 8192, 16384, 32768, 65536, 98304)


@dataclass(frozen=True)
class Capability:
    candidate: bool
    ready: bool
    message: str
    can_enroll: bool = False


def pending_marker(variables):
    # Public receipt for the current boot. Never read MokAuth or store a password.
    info = (variables / ("MokNew-" + SHIM)).stat()
    return f"{CERT_SHA256} {info.st_ino} {info.st_mtime_ns} {info.st_size}\n"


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
        require(len(data) >= 28, "MOK 列表不完整。")
        kind, size, header, entry = struct.unpack_from("<16sIII", data)
        first = 28 + header
        require(first <= size <= len(data) and entry > 16 and (size - first) % entry == 0,
                "MOK 列表格式无效。")
        if kind == X509:
            matches += sum(data[i+16:i+entry] == der for i in range(first, size, entry))
        data = data[size:]
    return matches == 1


def checked(path, digest):
    require(not path.is_symlink() and path.is_file(), "缺少 WMI 模块或公钥文件。")
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest, "WMI 模块或公钥校验未通过。")
    return data


def check_device(sysdir):
    dmi = sysdir / "class/dmi/id"
    for name, value in [("sys_vendor", "ASUS"), ("product_name", "ProArt PX13 HN7306EA"),
                        ("board_name", "HN7306EA"), ("bios_version", BIOS)]:
        require((dmi / name).read_text().strip() == value, "当前设备或固件版本不匹配此 WMI 扩展。")
    wmi = sysdir / "bus/wmi/devices" / GUID
    require(wmi.is_dir() and (wmi / "object_id").read_text().strip() == "NB"
            and (wmi / "instance_count").read_text().strip() == "1"
            and (wmi.resolve().parents[2] / "firmware_node/uid").read_text().strip() == "ATK",
            "未找到匹配的华硕 ATK WMI 设备。")


def capability(sysdir=SYS):
    """The unprivileged picker and --status never load a kernel module."""
    try:
        check_device(sysdir)
        der = checked(FILES / "PX13-UMA.der", CERT_SHA256)
        checked(FILES / (MODULE + ".ko"), MODULE_SHA256)
    except (OSError, ValueError) as exc:
        return Capability(False, False, str(exc))
    try:
        require(platform.release() == KERNEL, f"96 GiB 模块仅匹配内核 {KERNEL}，请使用匹配的安装包。")
        variables = sysdir / "firmware/efi/efivars"
        require((variables / ("SecureBoot-" + EFI)).read_bytes()[4:] == b"\x01"
                and (variables / ("SetupMode-" + EFI)).read_bytes()[4:] == b"\x00",
                "未确认 Secure Boot 开启。")
        modes = (sysdir / "kernel/security/lockdown").read_text()
        require("[integrity]" in modes or "[confidentiality]" in modes, "未确认内核锁定状态。")
        require(not (variables / ("MokSBStateRT-" + SHIM)).exists(), "请检查 shim 验证状态。")
        require(not any((variables / (name + "-" + SHIM)).exists()
                        for name in ("MokDel", "MokDelAuth", "MokSBState")),
                "有其他 MOK 管理操作待确认，请先核对。")
        if not enrolled((variables / ("MokListRT-" + SHIM)).read_bytes()[4:], der):
            if any((variables / (name + "-" + SHIM)).exists() for name in ("MokNew", "MokAuth")):
                if pending_verified(variables):
                    return Capability(True, False, "新公钥已提交，等待手动重启进入 Linux 确认 Enroll MOK。")
                raise ValueError("存在待确认的 MOK 请求，请先核对名单，避免重复登记。")
            return Capability(True, False, "需登记显存设置模块的公钥。", True)
    except (OSError, ValueError) as exc:
        return Capability(True, False, str(exc))
    return Capability(True, True, "证书已登记，授权后将核对实时档位。")


def trusted_install():
    require(FILES == INSTALL / "wmi/signed", "请先安装软件包，再从应用菜单或安装目录运行。")
    for path in (INSTALL, INSTALL / "wmi", FILES, FILES / "PX13-UMA.der", FILES / (MODULE + ".ko")):
        info = path.lstat()
        require(not stat.S_ISLNK(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
                "安装文件的所有者或权限异常，停止加载。")


def kmod(*args):
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, errors="replace", cwd="/",
                          env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})


@contextmanager
def loaded():
    """Only own a fresh, verified instance. Never unload someone else's module."""
    require(os.geteuid() == 0, "需要管理员权限才能核对实时 WMI 档位。")
    state = capability()
    require(state.ready, "无法启用华硕 WMI。 " + state.message)
    trusted_install()
    location = SYS / "module" / MODULE
    require(not location.exists() and not CONTROL.exists(), "设置模块已加载，请先核对其他操作。")
    result = kmod("/usr/sbin/insmod", str(FILES / (MODULE + ".ko")))
    require(result.returncode == 0, "未能加载已签名模块，请检查内核、证书和固件档位。\n" + result.stderr.strip())
    try:
        require((location / "version").read_text().strip() == "1.2.0" and
                (CONTROL / "status").is_file() and (CONTROL / "request").is_file(),
                "WMI 设置模块接口不完整。")
        yield
    finally:
        result = kmod("/usr/sbin/rmmod", MODULE)
        if result.returncode != 0 or location.exists() or CONTROL.exists():
            # Do not hide an earlier failure or claim a committed request was undone.
            import sys
            cause = sys.exc_info()[1]
            prefix = f"{cause}\n" if cause is not None else ""
            raise ValueError(prefix + "设置模块未确认卸载。请核对当前状态，勿重复执行。\n" + result.stderr.strip())


def read_status():
    raw = (CONTROL / "status").read_text(encoding="ascii").split()
    require(len(raw) == 1 + len(SIZES) and all(x.isdecimal() for x in raw), "华硕 WMI 状态无效。")
    active, *options = map(int, raw)
    require(tuple(options) == SIZES and active in options, "华硕 WMI 档位表不匹配，停止切换。")
    return active, {v: v for v in options}


def send(command):
    data = (command + "\n").encode("ascii")
    fd = os.open(CONTROL / "request", os.O_WRONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        require(os.write(fd, data) == len(data), "WMI 请求未完整提交。")
    except OSError as exc:
        raise ValueError("WMI 拒绝或未确认此次设置，请核实显存，勿反复写入。 " + str(exc)) from exc
    finally:
        os.close(fd)
