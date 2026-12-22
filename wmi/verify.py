#!/usr/bin/python3
"""Verify the local PX13 module signature. Read-only."""
import hashlib
from pathlib import Path
import platform
import json
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SIGNED = HERE / "signed"
CERT = SIGNED / "PX13-UMA.der"
MODULE = SIGNED / "px13_wmi_uma.ko"
META = json.loads((SIGNED / "release.json").read_text())
DER_SHA256 = META["certificate"]
SIGNED_SHA256 = META["module"]
ORIGINAL_SHA256 = META["original"]
RELEASE = META["kernel"]
CN = META["signer"]
ENV = {"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"}


def check(ok, reason):
    if not ok:
        raise SystemExit(reason)


def run(*args, data=None):
    return subprocess.check_output(args, env=ENV, input=data).decode("utf-8", errors="replace").strip()


def verify():
    check(not CERT.is_symlink() and not MODULE.is_symlink(), "拒绝符号链接")
    der = CERT.read_bytes()
    ko = MODULE.read_bytes()
    check(hashlib.sha256(der).hexdigest() == DER_SHA256, "证书摘要不符")
    check(hashlib.sha256(ko).hexdigest() == SIGNED_SHA256, "已签名模块摘要不符")
    magic = b"~Module signature appended~\n"
    check(ko.endswith(magic), "未找到模块签名")
    trailer = ko[-len(magic)-12:-len(magic)]
    check(trailer[:8] == b"\0\0\2" + b"\0"*5, "签名格式异常")
    length = int.from_bytes(trailer[8:], "big")
    end = len(ko) - len(magic) - 12
    original = ko[:end-length]
    check(hashlib.sha256(original).hexdigest() == ORIGINAL_SHA256, "模块内容与已验证的原件不同")
    check(run("modinfo", "-F", "vermagic", MODULE).split()[0] == RELEASE, "模块内核版本不符")
    check(run("modinfo", "-F", "signer", MODULE) == CN, "签名人不符")
    check(run("modinfo", "-F", "sig_hashalgo", MODULE) == "sha512", "模块签名算法不符")
    with tempfile.TemporaryDirectory(prefix="px13-verify-") as td:
        pem = Path(td) / "cert.pem"
        body = Path(td) / "module.bin"
        body.write_bytes(original)
        run("openssl", "x509", "-inform", "DER", "-in", CERT, "-out", pem)
        text = run("openssl", "x509", "-in", pem, "-noout", "-text")
        check("CA:FALSE" in text and "1.3.6.1.4.1.2312.16.1.2" in text, "证书用途异常")
        run("openssl", "verify", "-check_ss_sig", "-CAfile", pem, "-no-CApath", "-no-CAstore", pem)
        run("openssl", "cms", "-verify", "-binary", "-nointern", "-inform", "DER",
            "-content", body, "-certfile", pem, "-CAfile", pem, "-no-CApath", "-no-CAstore",
            "-purpose", "any", "-out", "/dev/null", data=ko[end-length:end])
    print("验签通过，证书用途和模块内容均匹配。", CN)
    print("证书 SHA-256", DER_SHA256)
    print(run("openssl", "x509", "-inform", "DER", "-in", CERT, "-noout", "-fingerprint", "-sha1"))
    print("所需内核", RELEASE, "当前内核", platform.release())


if __name__ == "__main__":
    verify()
