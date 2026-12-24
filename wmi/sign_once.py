# SPDX-License-Identifier: GPL-2.0-only
"""Build the shipped driver and sign it locally. No import, module load or EFI writes."""
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import identity as ident
from verify import verify

ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "HOME": "/",
       "KBUILD_BUILD_USER": "local", "KBUILD_BUILD_HOST": "localhost"}
PROFILE = """[req]
distinguished_name = dn
x509_extensions = module_key
[dn]
[module_key]
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always,issuer
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature
extendedKeyUsage = codeSigning,1.3.6.1.4.1.2312.16.1.2
"""


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(destination):
    """Use a fresh private directory. Publish only after verifying the signed output."""
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    headers = Path("/lib/modules") / ident.KERNEL / "build"
    sign_file = headers / "scripts/sign-file"
    if not sign_file.is_file() or not (headers / "Makefile").is_file():
        raise FileNotFoundError("Install linux-headers-" + ident.KERNEL)
    with tempfile.TemporaryDirectory(prefix=".build-", dir=destination.parent) as td:
        work = Path(td)
        for name in ident.SOURCES:
            shutil.copyfile(HERE / name, work / name)
        subprocess.run(["/usr/bin/make", "-C", str(headers), "M=" + str(work),
                        "CC=x86_64-linux-gnu-gcc", "W=1", "modules"], cwd=work, env=ENV, check=True)
        original = work / ident.NAME
        signer = "ASUS UMA " + digest(original)[:12]
        config = work / "module.cnf"
        config.write_text(PROFILE, encoding="ascii")
        out = work / "verified"
        out.mkdir()
        cert, module = out / ident.CERT, out / ident.NAME
        fd = os.memfd_create("asus-uma-one-time-key", os.MFD_CLOEXEC)
        key = f"/proc/self/fd/{fd}"
        try:
            subprocess.run(["/usr/bin/openssl", "req", "-config", config, "-new", "-x509",
                            "-sha512", "-newkey", "rsa:3072", "-noenc", "-days", "3650",
                            "-subj", "/CN=" + signer, "-keyout", key, "-outform", "DER",
                            "-out", cert], pass_fds=(fd,), cwd=work, env=ENV, check=True,
                           stderr=subprocess.PIPE)
            subprocess.run([sign_file, "sha512", key, cert, original, module],
                           pass_fds=(fd,), cwd=work, env=ENV, check=True)
        finally:
            try:
                os.ftruncate(fd, 0)
            finally:
                os.close(fd)
        details = dict(kernel=ident.KERNEL, signer=signer, module=digest(module),
                       original=digest(original), certificate=digest(cert), source=ident.source_id())
        (out / "release.json").write_text(json.dumps(details, indent=2) + "\n", encoding="ascii")
        verify(out)
        for name in (ident.NAME, ident.CERT, "release.json"):
            (out / name).chmod(0o644)
        out.chmod(0o755)
        if os.path.lexists(destination):
            raise FileExistsError(destination)
        out.rename(destination)


def main():
    # Only the installed program may create the machine-wide identity. Never sign a
    # caller-supplied file or use paths, flags or a kernel version from the command line.
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.argv[1:] or os.geteuid() or HERE != ident.INSTALL / "wmi":
        raise SystemExit("Use the installed ASUS WMI setup action.")
    ident.STATE.mkdir(mode=0o755, exist_ok=True)
    for path in (ident.INSTALL, HERE, ident.STATE, *(HERE / n for n in ident.SOURCES)):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise SystemExit("Untrusted WMI installation")
    ident.STATE.chmod(0o755)
    build(ident.slot(ident.KERNEL))


if __name__ == "__main__":
    main()
