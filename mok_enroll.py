"""Submit the one installed public certificate. No switch, module or power operations."""
from __future__ import annotations

import fcntl
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))
import px13_wmi as wmi
from ui_language import UI_OPTION, tr

APP = wmi.INSTALL / "mok_enroll.py"
CERT = wmi.FILES / "PX13-UMA.der"
VARS = wmi.SYS / "firmware/efi/efivars"
TOOL = "/usr/bin/mokutil"
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}
PYTHON = ["/usr/bin/python3", "-I", "-S", "-B", "-X", "utf8", "-X", UI_OPTION]
TERMINAL = ["/usr/bin/ptyxis", "--standalone", tr("--title=Enroll MOK certificate"), "--",
            *PYTHON, str(APP), "--terminal"]

PREPARE = ["/usr/bin/ptyxis", "--standalone", tr("--title=Prepare ASUS WMI module"), "--",
           *PYTHON, str(APP), "--prepare-terminal"]


def expected(der):
    # mokutil displays a short SHA-1 label. Trust is based on the full DER and SHA-256.
    prefix = hashlib.sha1(der, usedforsecurity=False).hexdigest()[:10]
    return prefix + " " + wmi.manifest()["signer"]


def prepare():
    wmi.require(Path(__file__).resolve() == APP and os.geteuid() == 0 and sys.stdin.isatty(),
                tr("Start enrollment from the installed application."))
    with APP.open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = wmi.capability()
        wmi.require(state.can_prepare, state.message)
        headers = Path("/lib/modules") / wmi.KERNEL / "build"
        wmi.require((headers / "scripts/sign-file").is_file(),
                    tr("Install the matching kernel headers first. Run sudo apt install linux-headers-{}").format(wmi.KERNEL))
        subprocess.run([*PYTHON, str(HERE / "wmi/sign_once.py")], env=ENV, cwd="/", check=True)
        wmi.trusted_install()
        print(tr("The ASUS WMI module is built and signed. Reopen the app and verify the certificate fingerprint before enrollment."))
        print("SHA-256 ", wmi.manifest()["certificate"], flush=True)


def listing(option):
    result = subprocess.run([TOOL, option, "--short"], env=ENV, cwd="/", stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=15, check=True)
    wmi.require(not result.stderr.strip(), tr("Could not verify the MOK list safely. Check the system status."))
    return [" ".join(line.split()) for line in result.stdout.splitlines() if line.strip()]


def check_install():
    wmi.require(Path(__file__).resolve() == APP, tr("Start enrollment from the installed application."))
    wmi.trusted_install()
    state = wmi.capability()
    wmi.require(state.can_enroll, state.message)
    return wmi.checked(CERT, wmi.manifest()["certificate"])


def check_pending(der):
    # Compare the complete EFI signature list, not just mokutil's short label.
    var = VARS / ("MokNew-" + wmi.SHIM)
    before = wmi.pending_marker(VARS)
    pending = var.read_bytes()[4:]
    wmi.require(wmi.enrolled(pending, der) and len(pending) == 44 + len(der)
                and (VARS / ("MokAuth-" + wmi.SHIM)).exists()
                and listing("--list-new") == [expected(der)] and not listing("--list-delete")
                and wmi.pending_marker(VARS) == before,
                tr("The pending list differs from the expected list. Review it before importing again."))
    return before


def publish(marker):
    # An informational, root-written receipt on tmpfs, never a source of authority.
    with tempfile.NamedTemporaryFile(mode="w", dir=wmi.RECEIPT.parent, delete=False) as tmp:
        tmp.write(marker)
        tmp.flush()
        os.fchmod(tmp.fileno(), 0o644)
    os.replace(tmp.name, wmi.RECEIPT)


def submit():
    wmi.require(os.geteuid() == 0 and sys.stdin.isatty() and sys.stdout.isatty(),
                tr("Authenticate and enter the temporary password in a local terminal."))
    with APP.open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(tr("Another MOK enrollment is in progress."))
        check_install()
        subprocess.run([*PYTHON, str(HERE / "wmi/verify.py")], cwd="/", env=ENV,
                       stdin=subprocess.DEVNULL, check=True, timeout=20)
        wmi.require(not listing("--list-new") and not listing("--list-delete"),
                    tr("Another MOK request is pending. Enrollment stopped."))
        der = check_install()
        print(tr("\nAt the next two prompts, enter the same temporary MOK password twice.\nUse 8 to 16 letters and digits. Input is hidden. You will need this password again after restarting."), flush=True)
        # Inherit a real terminal. Neither Python nor the GUI handles the secret.
        result = subprocess.run([TOOL, "--import", str(CERT)], env=ENV, cwd="/")
        wmi.require(result.returncode == 0, tr("mokutil did not report success. Check the pending list before importing again."))
        try:
            marker = check_pending(der)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise ValueError(tr("Could not verify a single pending certificate. Run sudo mokutil --list-new --short before submitting again.")) from exc
        print(tr("\nPublic key submitted and verified. Confirmation after restart is pending.\n") + expected(der).split()[0], flush=True)
        try:
            publish(marker)
        except OSError:
            print(tr("Could not save the status message for this session. The enrollment request is unaffected."))
        print(tr("Restart when ready, choose Linux, then select Enroll MOK and verify the certificate.\nSecure Boot remains enabled. No module was loaded and no VRAM, boot or power changes were requested."))


def terminal():
    wmi.require(os.geteuid() != 0 and sys.stdin.isatty(), tr("Open a local terminal as a regular user."))
    der = check_install()
    print(tr("Enroll the VRAM module’s public key\nOnly the certificate below will be submitted. VRAM and Secure Boot will stay unchanged. No automatic restart.\n")
          + expected(der).split()[0] + "\nSHA-256  " + wmi.manifest()["certificate"] +
          tr("\n\nIf sudo asks, enter your system login password first. Then mokutil will ask you to set a temporary password."), flush=True)
    return subprocess.run(["/usr/bin/sudo", "--", *PYTHON, str(APP), "--submit"], cwd="/").returncode


def main(args):
    try:
        if args == ["--prepare-terminal"]:
            wmi.require(os.geteuid() != 0 and sys.stdin.isatty() and Path(__file__).resolve() == APP,
                        tr("Open a local terminal as a regular user."))
            return subprocess.run(["/usr/bin/sudo", "--", *PYTHON, str(APP), "--prepare"], cwd="/").returncode
        if args == ["--prepare"]:
            prepare()
            return 0
        if args == ["--submit"]:
            submit()
            return 0
        if args == ["--terminal"]:
            return terminal()
        raise ValueError(tr("Use Enroll MOK certificate in the application."))
    except (OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt) as exc:
        print(tr("Stopped."), str(exc) or tr("Canceled."), file=sys.stderr)
        return 2
    finally:
        if args in (["--terminal"], ["--prepare-terminal"]) and sys.stdin.isatty():
            try:
                input(tr("\nPress Enter to close this window."))
            except (KeyboardInterrupt, EOFError):
                pass


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
