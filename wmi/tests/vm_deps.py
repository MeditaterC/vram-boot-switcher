# SPDX-License-Identifier: GPL-2.0-only
"""Fetch or verify Ubuntu binaries for the unprivileged QEMU test only."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import re
import shlex
import subprocess
import sys

PROJECT = Path(__file__).resolve().parents[1]
CACHE = PROJECT / "build" / "vm-debs"
PACKAGES = [
    "qemu-system-x86", "qemu-system-data", "qemu-system-common", "seabios",
    "acpica-tools", "libaio1t64", "libfdt1", "libpmem1", "librdmacm1t64",
    "libslirp0", "libdaxctl1", "libndctl6",
]


def manifest(release):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-[0-9]+-generic", release):
        raise ValueError("仅支持 Ubuntu generic 内核")
    packages = PACKAGES + ["linux-image-" + release]
    output = subprocess.check_output(["apt-get", "--print-uris", "download", *packages],
                                     env={**os.environ, "LC_ALL": "C"}, text=True)
    files = {}
    for line in output.splitlines():
        if not line.startswith("'"):
            continue
        _, filename, length, checksum = shlex.split(line)
        package = filename.split("_")[0]
        algo, digest = checksum.lower().split(":", 1)
        if (package not in packages or package in files or Path(filename).name != filename
                or algo not in ("sha256", "sha512")
                or len(digest) != hashlib.new(algo).digest_size * 2):
            raise ValueError("无效的 APT 校验信息")
        files[package] = (filename, int(length), algo, digest)
    if set(files) != set(packages):
        raise ValueError("本地 APT 目录缺少验证所需的软件包信息")
    return files


def verified_files(release, folder=CACHE, download=False):
    files = manifest(release)
    missing = [pkg for pkg, row in files.items() if not (folder / row[0]).is_file()]
    if missing and download:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        subprocess.run(["apt-get", "download", *missing], cwd=folder, check=True)
    elif missing:
        raise FileNotFoundError("缺少测试包 " + " ".join(missing) + "。可用 make vm-deps 单独下载。")
    paths = []
    for filename, size, algo, expected in files.values():
        path = folder / filename
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
            raise ValueError(f"{filename} 文件类型或大小异常")
        with path.open("rb") as data:
            if hashlib.file_digest(data, algo).hexdigest() != expected:
                raise ValueError(f"{filename} 校验失败")
        paths.append(path)
    return paths


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", default=platform.release())
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    if os.geteuid() == 0:
        sys.exit("请用普通用户运行，不要使用 sudo。")
    if args.list:
        entries = manifest(args.release)
        print(f"{len(entries)} packages / {sum(i[1] for i in entries.values()):,} bytes")
        for filename, size, *_ in entries.values():
            print(f"{size:10,d}  {filename}")
        return
    paths = verified_files(args.release, download=args.download)
    print(f"已核对 {len(paths)} 个测试包，未安装任何软件。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
