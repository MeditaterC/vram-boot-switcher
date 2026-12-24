# SPDX-License-Identifier: GPL-2.0-only
"""Supply the test guest with Ubuntu Python and only the expected application files."""
import io
from pathlib import Path
import stat
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent


def guest_files(add, package):
    dirs = set()

    def provide(name, data, mode=0o644):
        for d in reversed(Path(name).parents):
            if d != Path(".") and d not in dirs:
                add(str(d), stat.S_IFDIR | 0o755)
                dirs.add(d)
        add(name, stat.S_IFREG | mode, data)

    with tarfile.open(fileobj=io.BytesIO(subprocess.check_output(["dpkg-deb", "--fsys-tarfile", package]))) as tar:
        for name in ["switch.py", "px13_wmi.py", "ui_language.py", "wmi/identity.py",
                     "wmi/Kbuild", "wmi/px13_wmi_uma.c", "wmi/px13_uma.h"]:
            path = "usr/lib/uma-boot-switch-asus/" + name
            data = tar.extractfile("./" + path).read()
            src = HERE.parents[1] / (name if name.startswith("wmi/") else "linux/" + name)
            if data != src.read_bytes():
                raise ValueError("包内文件与当前版本不符 " + name)
            provide(path, data)

    provide("guest-app.py", (HERE / "guest-app.py").read_bytes())
    # Fixed Ubuntu 26.04 amd64 runtime. No user configuration or third-party modules.
    provide("usr/bin/python3", Path("/usr/bin/python3.14").read_bytes(), 0o755)
    provide("lib64/ld-linux-x86-64.so.2", Path("/lib64/ld-linux-x86-64.so.2").read_bytes(), 0o755)
    libs = Path("/usr/lib/x86_64-linux-gnu")
    for lib in ("libm.so.6", "libz.so.1", "libexpat.so.1", "libc.so.6", "libffi.so.8",
                "libcrypto.so.3", "libzstd.so.1", "libuuid.so.1"):
        provide("usr/lib/x86_64-linux-gnu/" + lib, (libs / lib).read_bytes(), 0o755)
    std = Path("/usr/lib/python3.14")
    for path in sorted(std.rglob("*")):
        if path.suffix == ".py" or (path.suffix == ".so" and path.name.split(".")[0] in
                                    {"_ctypes", "_hashlib", "_uuid"}):
            provide(str(path.relative_to("/")), path.read_bytes())
