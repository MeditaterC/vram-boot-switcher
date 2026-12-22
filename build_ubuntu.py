"""Build a small reproducible Debian package without maintainer scripts. No install step."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from io import BytesIO
from pathlib import Path, PurePosixPath
import tarfile

ROOT = Path(__file__).resolve().parent
DEST = ROOT / "px13-uma-switch_1.4.0-1_amd64.deb"
GENERIC = ROOT / "uma-boot-switch_1.4.0-1_all.deb"
EPOCH = 1767225600
DATA = {
    "usr/share/doc/px13-uma-switch/copyright": "LICENSE",
    "usr/share/doc/px13-uma-switch/WMI-COPYING": "wmi/COPYING",
    "usr/lib/px13-uma-switch/ui_language.py": "ui_language.py",
    "usr/lib/px13-uma-switch/launcher.py": "launcher.py",
    "usr/lib/px13-uma-switch/bootmenu.py": "bootmenu.py",
    "usr/lib/px13-uma-switch/switch.py": "switch.py",
    "usr/lib/px13-uma-switch/picker.py": "picker.py",
    "usr/lib/px13-uma-switch/px13_wmi.py": "px13_wmi.py",
    "usr/lib/px13-uma-switch/mok_enroll.py": "mok_enroll.py",
    "usr/lib/px13-uma-switch/wmi/verify.py": "wmi/verify.py",
    "usr/lib/px13-uma-switch/wmi/signed/PX13-UMA.der": "wmi/signed/PX13-UMA.der",
    "usr/lib/px13-uma-switch/wmi/signed/px13_wmi_uma.ko": "wmi/signed/px13_wmi_uma.ko",
    "usr/lib/px13-uma-switch/wmi/signed/release.json": "wmi/signed/release.json",
    "usr/share/doc/px13-uma-switch/secure-boot.md": "安装与验证.md",
    "usr/share/applications/px13-uma-switch.desktop": "显存与系统切换-扩展.desktop",
}
CONTROL = b"""Package: px13-uma-switch
Version: 1.4.0-1
Architecture: amd64
Section: utils
Priority: optional
Maintainer: Local user <uma-switch@localhost.invalid>
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.4), zenity, pkexec, efibootmgr, util-linux, systemd, kmod, mokutil, openssl, ptyxis, sudo | sudo-rs
Description: One-time UEFI boot selector with optional VRAM settings
 Select a registered boot target and optional UMA size for the next start.
 Includes an optional signed WMI module for BIOS 314 and 7.0.0-48-generic.
 No module loading, automatic enrollment or firmware changes during install.
"""


GENERIC_DATA = {
    "usr/lib/uma-boot-switch/" + name: name for name in ("bootmenu.py", "launcher.py", "switch.py", "picker.py", "ui_language.py")
}
GENERIC_DATA["usr/share/applications/uma-boot-switch.desktop"] = "显存与系统切换.desktop"
GENERIC_DATA["usr/share/doc/uma-boot-switch/copyright"] = "LICENSE"
GENERIC_DATA.update({
    "usr/share/doc/uma-boot-switch/" + name: name
    for name in ("README.md", "README.zh-CN.md", "docs/linux.png", "docs/linux-en.png")
})
GENERIC_CONTROL = b"""Package: uma-boot-switch
Version: 1.4.0-1
Architecture: all
Section: utils
Priority: optional
Maintainer: Local user <uma-switch@localhost.invalid>
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.4), zenity, pkexec, efibootmgr, util-linux, systemd
Conflicts: px13-uma-switch
Description: One-time UEFI boot selector with optional VRAM settings
 Select an active firmware boot target and optional AMD UMA size.
 No kernel modules, automatic enrollment or firmware changes during install.
"""


def archive(contents):
    raw = BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.GNU_FORMAT) as tar:
        dirs = sorted({p.as_posix() for name in contents for p in PurePosixPath(name).parents})
        for name in dirs + list(contents):
            folder = name in dirs
            member = tarfile.TarInfo("./" if name == "." else "./" + name + ("/" if folder else ""))
            member.uid = member.gid = 0
            member.uname = member.gname = "root"
            member.mtime = EPOCH
            member.mode = 0o755 if folder else 0o644
            if folder:
                member.type = tarfile.DIRTYPE
                tar.addfile(member)
            else:
                member.size = len(contents[name])
                tar.addfile(member, BytesIO(contents[name]))
    return gzip.compress(raw.getvalue(), compresslevel=9, mtime=0)


def member(name, data):
    header = f"{name:<16}{EPOCH:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}" + chr(96) + "\n"
    assert len(header) == 60
    return header.encode("ascii") + data + (b"\n" if len(data) % 2 else b"")


def assemble(files, control):
    return (b"!<arch>\n" + member("debian-binary", b"2.0\n") +
            member("control.tar.gz", archive({"control": control})) +
            member("data.tar.gz", archive(files)))


def generic_package():
    return assemble({dest: (ROOT / src).read_bytes() for dest, src in GENERIC_DATA.items()}, GENERIC_CONTROL)


def package():
    files = {dest: (ROOT / src).read_bytes() for dest, src in DATA.items()}
    base = "usr/lib/px13-uma-switch/"
    signed = base + "wmi/signed/"
    meta = json.loads(files[signed + "release.json"])
    for name, key in [("PX13-UMA.der", "certificate"), ("px13_wmi_uma.ko", "module")]:
        digest = hashlib.sha256(files[signed + name]).hexdigest()
        if digest != meta[key] or digest.encode() not in files[base + "px13_wmi.py"]:
            raise ValueError(f"签名发布文件与应用校验值不同 {name}")
    return assemble(files, CONTROL)


def main():
    parser = argparse.ArgumentParser(description="构建通用 Linux 安装包，不安装或加载任何模块。")
    parser.add_argument("--with-wmi", action="store_true",
                        help="同时构建本机扩展包，要求 wmi/signed 下的签名文件与源码固定摘要一致")
    opts = parser.parse_args()
    artifacts = [(GENERIC, generic_package())]
    if opts.with_wmi:
        try:
            artifacts.append((DEST, package()))
        except FileNotFoundError as exc:
            parser.error(f"扩展包缺少 {Path(exc.filename).name}，请参阅 wmi/README.md。")
    for path, data in artifacts:
        path.write_bytes(data)
        print(path.name, path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
