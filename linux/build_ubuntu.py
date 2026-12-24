"""Build a small reproducible Debian package without maintainer scripts. No install step."""
from __future__ import annotations

import argparse
import gzip
from io import BytesIO
from pathlib import Path, PurePosixPath
import tarfile

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "uma-boot-switch-asus_1.5.1-1_amd64.deb"
GENERIC = ROOT / "uma-boot-switch_1.5.1-1_all.deb"
EPOCH = 1767225600
COMMON = ("bootmenu.py", "launcher.py", "switch.py", "picker.py", "ui_language.py")
# Explicit list: never package a local module, signing identity, log or build directory.
WMI_APP = ("px13_wmi.py", "mok_enroll.py")
WMI_MOD = ("wmi/identity.py", "wmi/verify.py", "wmi/sign_once.py",
           "wmi/px13_uma.h", "wmi/px13_wmi_uma.c", "wmi/Kbuild")
DATA = {"usr/lib/uma-boot-switch-asus/" + name: "linux/" + name for name in COMMON + WMI_APP}
DATA.update({"usr/lib/uma-boot-switch-asus/" + name: name for name in WMI_MOD})
DATA.update({
    "usr/share/doc/uma-boot-switch-asus/copyright": "LICENSE",
    "usr/share/doc/uma-boot-switch-asus/WMI-COPYING": "wmi/COPYING",
    "usr/share/doc/uma-boot-switch-asus/ASUS-WMI.md": "ASUS-WMI.md",
    "usr/share/doc/uma-boot-switch-asus/安装与验证.md": "安装与验证.md",
    "usr/share/applications/uma-boot-switch-asus.desktop": "linux/显存与系统切换-扩展.desktop",
})
for shot in ("wmi-prepare.png", "wmi-prepare-en.png", "wmi-enroll.png", "wmi-enroll-en.png"):
    DATA["usr/share/doc/uma-boot-switch-asus/docs/" + shot] = "docs/" + shot
CONTROL = b"""Package: uma-boot-switch-asus
Version: 1.5.1-1
Architecture: amd64
Section: utils
Priority: optional
Maintainer: VRAM Boot Switcher <149754760+MeditaterC@users.noreply.github.com>
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.4), zenity, pkexec, efibootmgr, util-linux, systemd, kmod, mokutil, openssl (>= 3), ptyxis, sudo | sudo-rs, build-essential
Conflicts: px13-uma-switch, uma-boot-switch
Description: VRAM and Boot Switcher with ASUS-specific WMI support
 ASUS proprietary WMI firmware interface. Hardware tested only on ASUS
 ProArt PX13 HN7306EA, BIOS HN7306EA.314, with 128 GiB of memory.
 Use on other devices at your own risk. No model or BIOS allowlist.
 Includes source. Prepare the module with matching Linux headers locally.
 No automatic build, key enrollment, module loading or firmware changes.
"""


GENERIC_DATA = {
    "usr/lib/uma-boot-switch/" + name: "linux/" + name for name in COMMON
}
GENERIC_DATA["usr/share/applications/uma-boot-switch.desktop"] = "linux/显存与系统切换.desktop"
GENERIC_DATA["usr/share/doc/uma-boot-switch/copyright"] = "LICENSE"
GENERIC_DATA.update({
    "usr/share/doc/uma-boot-switch/" + name: name
    for name in ("README.md", "README.zh-CN.md", "assets/uma-boot-switch.svg",
                 "docs/linux.png", "docs/linux-en.png", "docs/windows.png", "docs/windows-en.png")
})
for files in (DATA, GENERIC_DATA):
    files["usr/share/icons/hicolor/scalable/apps/uma-boot-switch.svg"] = "assets/uma-boot-switch.svg"

GENERIC_CONTROL = b"""Package: uma-boot-switch
Version: 1.5.1-1
Architecture: all
Section: utils
Priority: optional
Maintainer: VRAM Boot Switcher <149754760+MeditaterC@users.noreply.github.com>
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.4), zenity, pkexec, efibootmgr, util-linux, systemd
Conflicts: px13-uma-switch, uma-boot-switch-asus
Description: One-time UEFI boot selector with optional VRAM settings
 Select an active firmware boot target and optional AMD UMA size.
 No kernel modules, automatic enrollment or firmware changes during install.
"""


def archive(contents):
    raw = BytesIO()
    # gzip.compress(mtime=0) uses the host OS byte on Python 3.11 and 3.12.
    with (gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0) as compressed,
          tarfile.open(fileobj=compressed, mode="w", format=tarfile.GNU_FORMAT) as tar):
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
    return raw.getvalue()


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
    return assemble({dest: (ROOT / src).read_bytes() for dest, src in DATA.items()}, CONTROL)


def main():
    parser = argparse.ArgumentParser(description="Build reproducible DEBs without installing or loading drivers.")
    parser.add_argument("--with-wmi", action="store_true",
                        help="Also build the ASUS WMI edition with driver source and no prebuilt module or keys")
    opts = parser.parse_args()
    artifacts = [(GENERIC, generic_package())]
    if opts.with_wmi:
        artifacts.append((DEST, package()))
    for path, data in artifacts:
        path.write_bytes(data)
        print(path.name, path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
