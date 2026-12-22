# SPDX-License-Identifier: GPL-2.0-only
"""Build a local module-only signing identity. This never enrolls keys or loads modules."""
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
KERNEL = "7.0.0-48-generic"
NAME = "px13_wmi_uma.ko"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sign():
    if os.getuid() == 0 or platform.release() != KERNEL:
        raise SystemExit("请使用匹配版本的普通用户环境。")
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    original = HERE / "build" / NAME
    identity = "PX13 UMA 1.2 7.0.0-48 " + digest(original)[:8]
    directory = HERE / "signed"
    if directory.exists():
        raise SystemExit("已有签名文件，禁止覆盖。")
    with tempfile.TemporaryDirectory(dir=HERE / "build") as temp:
        work = Path(temp)
        profile = Path("/usr/lib/shim/mok/openssl.cnf").read_text()
        config = work / "module.cnf"
        config.write_text(profile[profile.index("[ req ]"):])
        if "1.3.6.1.4.1.2312.16.1.2" not in config.read_text():
            raise SystemExit("未找到 Ubuntu 模块签名专用配置。")
        out = work / "signed"
        out.mkdir()
        cert, module = out / "PX13-UMA.der", out / NAME
        fd = os.memfd_create("px13-uma-one-time-key", os.MFD_CLOEXEC)
        key = f"/proc/self/fd/{fd}"
        try:
            subprocess.run(["/usr/bin/openssl", "req", "-config", config, "-new", "-x509",
                            "-sha512", "-newkey", "rsa:3072", "-noenc", "-days", "3650",
                            "-subj", "/CN=" + identity, "-addext", "keyUsage=critical,digitalSignature",
                            "-keyout", key, "-outform", "DER", "-out", cert], pass_fds=(fd,),
                           check=True, stderr=subprocess.PIPE)
            subprocess.run([f"/lib/modules/{KERNEL}/build/scripts/sign-file", "sha512",
                            key, cert, original, module], pass_fds=(fd,), check=True)
        finally:
            os.ftruncate(fd, 0)
            os.close(fd)
        details = dict(kernel=KERNEL, signer=identity, module=digest(module),
                       original=digest(original), certificate=digest(cert))
        (out / "release.json").write_text(json.dumps(details, indent=2) + "\n")
        out.rename(directory)
        print(identity)


if __name__ == "__main__":
    sign()
