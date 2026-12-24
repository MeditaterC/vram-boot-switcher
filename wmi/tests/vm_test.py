# SPDX-License-Identifier: GPL-2.0-only
"""Boot the compiled .ko with a synthetic ASUS WMI device. No host module operations."""
import argparse
import gzip
import os
from pathlib import Path
import platform
import selectors
import stat
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from vm_deps import CACHE, PROJECT, verified_files

PROFILES = {
    "normal": ("314", 0),
    "truncated": ("314", 1),
    "integer": ("314", 2),
    "duplicate": ("314", 3),
    "rejected": ("314", 4),
    "badack": ("314", 5),
    "deferred": ("314", 6),
    "changed": ("314", 7),
    "missing96": ("314", 8),
    "auto": ("314", 9),
    "reverse": ("314", 10),
    "stale": ("314", 11),
    "other": ("TEST.REV", 0),
    "wronguid": ("TEST.REV", 12),
    "subset": ("TEST.REV", 13),
    "swap": ("TEST.REV", 14),
}


def initramfs(release, module, package):
    """Create newc records in memory, including the guest-only console device."""
    archive = bytearray()
    ino = 0

    def add(name, mode, data=b"", major=0, minor=0):
        nonlocal ino
        ino += 1
        path = name.encode("ascii") + b"\0"
        fields = (ino, mode, 0, 0, 1, 0, len(data), 0, 0, major, minor, len(path), 0)
        archive.extend(b"070701" + b"".join(f"{v:08x}".encode() for v in fields))
        archive.extend(path)
        archive.extend(b"\0" * (-len(archive) % 4))
        archive.extend(data)
        archive.extend(b"\0" * (-len(archive) % 4))

    busybox = Path("/usr/bin/busybox")
    if b"/ld-linux" in busybox.read_bytes():
        raise ValueError("虚拟机需要静态链接的 BusyBox")
    subprocess.run([busybox, "sh", "-n", HERE / "guest-init.sh"], check=True)
    driver = Path(subprocess.check_output(["modinfo", "-k", release, "-n", "wmi"], text=True).strip())
    if driver.name != "wmi.ko.zst" or not driver.is_file():
        raise ValueError("预期 Ubuntu 提供压缩的 wmi.ko.zst")
    for name in ("bin", "dev", "proc", "sys"):
        add(name, stat.S_IFDIR | 0o755)
    add("dev/console", stat.S_IFCHR | 0o600, major=5, minor=1)
    add("dev/null", stat.S_IFCHR | 0o666, major=1, minor=3)
    add("bin/busybox", stat.S_IFREG | 0o755, busybox.read_bytes())
    for name in ("sh", "mount", "cat", "insmod", "rmmod", "stat", "uname", "sleep", "dmesg", "grep", "["):
        add("bin/" + name, stat.S_IFLNK | 0o777, b"busybox")
    add("px13-guest-release", stat.S_IFREG | 0o444, release.encode("ascii"))
    add("init", stat.S_IFREG | 0o755, (HERE / "guest-init.sh").read_bytes())
    add("wmi.ko", stat.S_IFREG | 0o444, subprocess.check_output(["zstd", "-dc", driver]))
    if package:
        from package_guest import guest_files
        guest_files(add, package)
    payload = module.read_bytes()
    add("px13_wmi_uma.ko", stat.S_IFREG | 0o444, payload)
    add("TRAILER!!!", 0)
    archive.extend(b"\0" * (-len(archive) % 512))
    return archive


def guest_args(root, scratch, release, profile):
    bios, fault = PROFILES[profile]
    other = bios == "TEST.REV"
    vendor = "Example" if other else "ASUS"
    version = bios if other else "HN7306EA." + bios
    product = "Example notebook" if other else "ProArt PX13 HN7306EA"
    board = "Example board" if other else "HN7306EA"
    return [
        root / "usr/bin/qemu-system-x86_64",
        "-no-user-config", "-nodefaults", "-machine", "pc,accel=tcg", "-cpu", "max",
        "-smp", "1", "-m", "512M", "-display", "none", "-monitor", "none",
        "-nic", "none", "-no-reboot", "-serial", "stdio",
        "-L", root / "usr/share/qemu", "-bios", root / "usr/share/seabios/bios-256k.bin",
        "-smbios", f"type=0,vendor=TEST,version={version}",
        "-smbios", f"type=1,manufacturer={vendor},product={product},version=PX13-TEST,sku={profile}",
        "-smbios", f"type=2,manufacturer={vendor},product={board}",
        "-acpitable", "file=" + str(scratch / f"px13_mock_{fault}.aml"),
        "-kernel", root / ("boot/vmlinuz-" + release),
        "-initrd", scratch / "guest.cpio.gz",
        "-append", "console=ttyS0,115200 rdinit=/init loglevel=4 panic=0",
    ]


def boot(root, scratch, env, release, profile):
    args = guest_args(root, scratch, release, profile)
    target = f"PX13-VM-PASS-{profile}".encode()
    print(f"Guest {profile}, simulated BIOS {PROFILES[profile][0]}", flush=True)
    deadline = time.monotonic() + 90
    data = b""
    with subprocess.Popen(args, cwd=scratch, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as vm:
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(vm.stdout, selectors.EVENT_READ)
                while sel.select(max(0, deadline - time.monotonic())):
                    chunk = os.read(vm.stdout.fileno(), 16384)
                    if not chunk:
                        break
                    sys.stdout.buffer.write(chunk)
                    sys.stdout.buffer.flush()
                    data = (data + chunk)[-262144:]
                    if any(msg in data for msg in (b"PX13-VM-FAIL", b"Kernel panic", b"Oops:",
                                                    b"BUG: ", b"WARNING: CPU:")):
                        break
                    if target + b"\n" in data.replace(b"\r\n", b"\n"):
                        return
                    if time.monotonic() >= deadline:
                        break
            raise RuntimeError(f"QEMU 测试未通过或超时，场景为 {profile}")
        finally:
            if vm.poll() is None:
                vm.terminate()
                try:
                    vm.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    vm.kill()
                    vm.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--signed", action="store_true")
    source.add_argument("--package", type=Path, help="Test the packaged transaction against the guest module")
    parser.add_argument("--release", default=platform.release())
    parser.add_argument("--debs", type=Path, default=CACHE)
    parser.add_argument("--profile", choices=sorted(PROFILES), help="Test a single simulated device")
    parser.add_argument("--prepare-only", action="store_true",
                        help="Only verify the test archive and guest shell syntax")
    args = parser.parse_args()
    if args.profile:
        if args.package:
            parser.error("--profile tests the module only")
        selected = PROFILES[args.profile]
        PROFILES.clear()
        PROFILES[args.profile] = selected
    if os.geteuid() == 0:
        sys.exit("请用普通用户运行，不要使用 sudo。")
    if args.release != platform.release():
        sys.exit("仅支持使用与本机内核版本相同的隔离测试环境。")
    module = PROJECT / "build" / "px13_wmi_uma.ko"
    if args.package:
        PROFILES.clear()
        PROFILES.update(app=("314", 0), approllback=("314", 0), appreject=("314", 4), apppending=("314", 6))
    with tempfile.TemporaryDirectory(prefix="wmi-sign-test-") as folder:
        if args.package or args.signed:
            sys.path.insert(0, str(PROJECT))
            import sign_once
            signed = Path(folder) / "signed"
            sign_once.build(signed)
            module = signed / "px13_wmi_uma.ko"
        print("Testing", args.package or module, flush=True)
        image = initramfs(args.release, module, args.package)
    listing = subprocess.run(["cpio", "-it", "--quiet"], input=image, check=True,
                             stdout=subprocess.PIPE).stdout.splitlines()
    if not {b"init", b"dev/console", b"wmi.ko", b"px13_wmi_uma.ko"} <= set(listing):
        raise RuntimeError("测试用 initramfs 不完整")
    print(f"Guest initramfs OK ({len(image):,} bytes, {len(listing)} entries)", flush=True)
    if args.prepare_only:
        return
    packages = verified_files(args.release, args.debs.resolve())
    with tempfile.TemporaryDirectory(prefix="px13-vm-") as path:
        scratch = Path(path)
        root = scratch / "packages"
        for deb in packages:
            subprocess.run(["dpkg-deb", "--extract", deb, root], check=True)
        env = {"PATH": "/usr/bin:/usr/sbin:/bin:/sbin", "HOME": path, "LANG": "C",
               "LD_LIBRARY_PATH": str(root / "usr/lib/x86_64-linux-gnu"),
               "QEMU_MODULE_DIR": str(root / "usr/lib/x86_64-linux-gnu/qemu")}
        (scratch / "guest.cpio.gz").write_bytes(gzip.compress(image, mtime=0))
        mock = (HERE / "px13_mock.asl").read_text()
        marker = "Name (FTYP, Zero)"
        if mock.count(marker) != 1:
            raise ValueError("测试固件场景标记不匹配")
        for fault in sorted({item[1] for item in PROFILES.values()}):
            asl = scratch / f"px13_mock_{fault}.asl"
            code = mock.replace(marker, f"Name (FTYP, {fault})")
            if fault == 12:
                code = code.replace('Name (_UID, "ATK")', 'Name (_UID, "OTHER")')
            asl.write_text(code)
            subprocess.run([root / "usr/bin/iasl", asl.name], cwd=scratch, env=env, check=True)
        for profile in PROFILES:
            boot(root, scratch, env, args.release, profile)
    print("QEMU passed with synthetic firmware. No physical firmware calls.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, RuntimeError) as exc:
        sys.exit(str(exc))
