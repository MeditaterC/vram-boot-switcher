"""Build if requested, then submit the verified local public certificate. No module loading, VRAM changes or power operations."""
from __future__ import annotations

import fcntl
import hashlib
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))
import bootmenu as menu
import switch as core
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

SETUP = ["/usr/bin/ptyxis", "--standalone", tr("--title=Set up ASUS WMI and MOK"), "--",
         *PYTHON, str(APP), "--setup-terminal"]


def expected(der):
    # mokutil displays a short SHA-1 label. Trust is based on the full DER and SHA-256.
    prefix = hashlib.sha1(der, usedforsecurity=False).hexdigest()[:10]
    return prefix + " " + wmi.manifest()["signer"]


def build_for_enrollment():
    """Caller holds the setup lock. Never replace an existing signed build."""
    state = wmi.capability()
    wmi.require(state.can_prepare, state.message)
    headers = Path("/lib/modules") / wmi.KERNEL / "build"
    wmi.require((headers / "scripts/sign-file").is_file(),
                tr("Install the matching kernel headers first. Run sudo apt install linux-headers-{}").format(wmi.KERNEL))
    print(tr("Building and signing the ASUS WMI module…"), flush=True)
    try:
        subprocess.run([*PYTHON, str(HERE / "wmi/sign_once.py")], env=ENV, cwd="/",
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       check=True, text=True, errors="replace")
    except subprocess.CalledProcessError as exc:
        if exc.stdout:
            print(exc.stdout, file=sys.stderr)
        raise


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


BOOT_ERRORS = (core.Stop, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError)


def current_shim(fw):
    """Use only the active GPT shim entry that started this Linux session."""
    index = core.u16(fw.get("BootCurrent"))
    order = core.order(fw)
    record = fw.get(core.bootkey(index))
    item = menu.parse_entry(record)
    wmi.require(item and item.part and index in order
                and re.fullmatch(r"\\EFI\\(?:[^\\/:]+\\)*shim(?:x64)?\.efi", item.loader, re.I)
                and not any(part in (".", "..") for part in item.loader.split("\\"))
                and menu.online(item, list(menu.partitions())),
                tr("Could not verify the current Linux shim entry and its partition."))
    return core.Plan(index, record), order


def boot_preview():
    # Snapshot before mokutil asks for the password. An unsupported boot layout
    # must not prevent enrollment or cause us to guess from a display name.
    try:
        fw = core.LinuxFirmware()
        plan, order = current_shim(fw)
        if core.bootnext(fw) not in (None, plan.index):
            raise core.Stop(tr("Another BootNext request was detected."))
        return fw, plan, order
    except BOOT_ERRORS as exc:
        print(tr("Cannot schedule Linux automatically. {}").format(exc))
        return None


def schedule_linux(preview, marker):
    """After a verified import, request one boot only. Never invoke a power action."""
    fw, plan, order = preview

    def recheck():
        wmi.require(current_shim(fw) == (plan, order), tr("The boot order or selected entry changed."))
        wmi.require(wmi.pending_marker(VARS) == marker and (VARS / ("MokAuth-" + wmi.SHIM)).exists(),
                    tr("The pending MOK request changed."))

    # Serialize the write with the GUI switch worker, without holding its
    # lock during signing or while the user enters the temporary password.
    with (HERE / "launcher.py").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        recheck()
        queued = False
        try:
            if core.bootnext(fw) != plan.index:
                core.guard_entry(fw, plan)
                fw.next(plan.index)
                queued = True
            recheck()
            wmi.require(core.bootnext(fw) == plan.index, tr("BootNext readback failed."))
        except BaseException:
            if queued and core.bootnext(fw) == plan.index:
                fw.clear()
                wmi.require(core.bootnext(fw) is None, tr("Could not confirm BootNext rollback."))
            raise
    return core.bootkey(plan.index)


def submit(*, build=False):
    wmi.require(Path(__file__).resolve() == APP, tr("Start enrollment from the installed application."))
    wmi.require(os.geteuid() == 0 and sys.stdin.isatty() and sys.stdout.isatty(),
                tr("Authenticate and enter the temporary password in a local terminal."))
    with APP.open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(tr("Another MOK enrollment is in progress."))
        if build:
            build_for_enrollment()
        der = check_install()
        fingerprint = wmi.manifest()["certificate"]
        subprocess.run([*PYTHON, str(HERE / "wmi/verify.py")], cwd="/", env=ENV,
                       stdin=subprocess.DEVNULL, check=True, timeout=20)
        wmi.require(not listing("--list-new") and not listing("--list-delete"),
                    tr("Another MOK request is pending. Enrollment stopped."))
        wmi.require(check_install() == der and wmi.manifest()["certificate"] == fingerprint,
                    tr("The certificate changed. Start setup again."))
        preview = boot_preview()
        print(tr("Keep the certificate fingerprint above for the Enroll MOK screen."))
        print(tr("\nAt the next two prompts, enter the same temporary MOK password twice.\nUse 8 to 16 letters and digits. Input is hidden. You will need this password again after restarting."), flush=True)
        # Inherit a real terminal. Neither Python nor the GUI handles the secret.
        result = subprocess.run([TOOL, "--import", str(CERT)], env=ENV, cwd="/")
        wmi.require(result.returncode == 0, tr("mokutil did not report success. Check the pending list before importing again."))
        try:
            marker = check_pending(der)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise ValueError(tr("Could not verify a single pending certificate. Run sudo mokutil --list-new --short before submitting again.")) from exc
        try:
            publish(marker)
        except OSError:
            print(tr("Could not save the status message for this session. The enrollment request is unaffected."))
        target = None
        if preview is not None:
            try:
                target = schedule_linux(preview, marker)
            except BOOT_ERRORS as exc:
                print(tr("Cannot schedule Linux automatically. {}").format(exc))
        print(tr("\nPublic key submitted and verified. Confirmation after restart is pending.\n") + expected(der).split()[0], flush=True)
        if target is not None:
            print(tr("Next boot only: Linux ({}). BootOrder is unchanged. Restart manually and select Enroll MOK.").format(target))
        else:
            print(tr("The key request is pending. Check BootNext and manually select Linux at restart, then choose Enroll MOK. Do not submit the key again."))


def terminal(*, build=False):
    wmi.require(os.geteuid() != 0 and sys.stdin.isatty(), tr("Open a local terminal as a regular user."))
    wmi.require(Path(__file__).resolve() == APP, tr("Start enrollment from the installed application."))
    if build:
        state = wmi.capability()
        wmi.require(state.can_prepare, state.message)
        print(tr("ASUS WMI setup will build and sign the module, then submit its public key."))
    else:
        der = check_install()
        print(tr("Enroll the VRAM module’s public key\nOnly the certificate below will be submitted. VRAM and Secure Boot will stay unchanged. No automatic restart.\n")
              + expected(der).split()[0] + "\nSHA-256  " + wmi.manifest()["certificate"])
    print(tr("\n\nIf sudo asks, enter your system login password first. Then mokutil will ask you to set a temporary password."), flush=True)
    print(tr("After verification, setup will request the current Linux entry for the next boot only. No automatic restart."), flush=True)
    action = "--setup" if build else "--submit"
    return subprocess.run(["/usr/bin/sudo", "--", *PYTHON, str(APP), action], cwd="/").returncode


def main(args):
    try:
        if args in (["--setup"], ["--submit"]):
            submit(build=args == ["--setup"])
            return 0
        if args in (["--setup-terminal"], ["--terminal"]):
            return terminal(build=args == ["--setup-terminal"])
        raise ValueError(tr("Use Set up ASUS WMI and MOK in the application."))
    except (OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt) as exc:
        print(tr("Stopped."), str(exc) or tr("Canceled."), file=sys.stderr)
        return 2
    finally:
        if args in (["--terminal"], ["--setup-terminal"]) and sys.stdin.isatty():
            try:
                input(tr("\nPress Enter to close this window."))
            except (KeyboardInterrupt, EOFError):
                pass


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
