#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Verify the local ASUS WMI module signature. Read-only."""
import hashlib
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import identity as ident

ENV = {"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"}


def tr(english, chinese):
    return chinese if sys._xoptions.get("uma_ui") == "zh_CN" else english


def check(ok, reason):
    if not ok:
        raise SystemExit(reason)


def run(*args, data=None):
    return subprocess.check_output(args, env=ENV, input=data).decode("utf-8", errors="replace").strip()


def verify(signed):
    meta = ident.metadata(signed)
    CERT, MODULE = signed / ident.CERT, signed / ident.NAME
    DER_SHA256, SIGNED_SHA256 = meta["certificate"], meta["module"]
    RELEASE, ORIGINAL_SHA256, CN = meta["kernel"], meta["original"], meta["signer"]
    check(RELEASE == platform.release(), "Kernel release mismatch")
    if HERE == ident.INSTALL / "wmi" or "source" in meta:
        check(meta.get("source") == ident.source_id(), "WMI source mismatch")
    check(not CERT.is_symlink() and not MODULE.is_symlink(), tr("Symbolic links are not allowed", "拒绝符号链接"))
    der = CERT.read_bytes()
    ko = MODULE.read_bytes()
    check(hashlib.sha256(der).hexdigest() == DER_SHA256, tr("Certificate checksum mismatch", "证书摘要不符"))
    check(hashlib.sha256(ko).hexdigest() == SIGNED_SHA256, tr("Signed module checksum mismatch", "已签名模块摘要不符"))
    magic = b"~Module signature appended~\n"
    check(ko.endswith(magic), tr("Missing module signature", "未找到模块签名"))
    trailer = ko[-len(magic)-12:-len(magic)]
    check(trailer[:8] == b"\0\0\2" + b"\0"*5, tr("Invalid signature format", "签名格式异常"))
    length = int.from_bytes(trailer[8:], "big")
    end = len(ko) - len(magic) - 12
    original = ko[:end-length]
    check(hashlib.sha256(original).hexdigest() == ORIGINAL_SHA256, tr("Module differs from the verified original", "模块内容与已验证的原件不同"))
    check(run("modinfo", "-F", "name", MODULE) == ident.MODULE, "Module name mismatch")
    check(run("modinfo", "-F", "version", MODULE) == ident.VERSION, "Module version mismatch")
    check(run("modinfo", "-F", "vermagic", MODULE).split()[0] == RELEASE, tr("Module kernel version mismatch", "模块内核版本不符"))
    check(run("modinfo", "-F", "signer", MODULE) == CN, tr("Unexpected signer", "签名人不符"))
    check(run("modinfo", "-F", "sig_hashalgo", MODULE) == "sha512", tr("Unexpected module signature algorithm", "模块签名算法不符"))
    with tempfile.TemporaryDirectory(prefix="px13-verify-") as td:
        pem = Path(td) / "cert.pem"
        body = Path(td) / "module.bin"
        body.write_bytes(original)
        run("openssl", "x509", "-inform", "DER", "-in", CERT, "-out", pem)
        text = run("openssl", "x509", "-in", pem, "-noout", "-text")
        check("CA:FALSE" in text and "1.3.6.1.4.1.2312.16.1.2" in text, tr("Unexpected certificate purpose", "证书用途异常"))
        run("openssl", "verify", "-check_ss_sig", "-CAfile", pem, "-no-CApath", "-no-CAstore", pem)
        run("openssl", "cms", "-verify", "-binary", "-nointern", "-inform", "DER",
            "-content", body, "-certfile", pem, "-CAfile", pem, "-no-CApath", "-no-CAstore",
            "-purpose", "any", "-out", "/dev/null", data=ko[end-length:end])
    print(tr("Signature, certificate purpose and module verified.", "验签通过，证书用途和模块内容均匹配。"), CN)
    print(tr("Certificate SHA-256", "证书 SHA-256"), DER_SHA256)
    print(run("openssl", "x509", "-inform", "DER", "-in", CERT, "-noout", "-fingerprint", "-sha1"))
    print(tr("Required kernel", "所需内核"), RELEASE, tr("Running kernel", "当前内核"), platform.release())


if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit(2)
    verify(ident.slot(ident.KERNEL) if HERE == ident.INSTALL / "wmi" else HERE / "signed")
