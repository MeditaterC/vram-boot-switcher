"""Desktop submission, polkit worker and Windows UAC entry point."""
from __future__ import annotations

import contextlib
import ctypes as ct
import io
import json
import os
from pathlib import Path
import secrets
import select
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))  # The launchers use isolated Python with no site packages.
import switch as core
import picker
import bootmenu as menu
from ui_language import UI_OPTION, tr

TITLE = picker.TITLE
LINUX_APP = ("/usr/lib/uma-boot-switch/launcher.py" if HERE == Path("/usr/lib/uma-boot-switch")
             else "/usr/lib/uma-boot-switch-asus/launcher.py")
ZENITY = "/usr/bin/zenity"
LIMIT = 180


def win_dialog(text):
    user = ct.WinDLL("user32", use_last_error=True)
    box = user.MessageBoxW
    box.argtypes = [ct.c_void_p, ct.c_wchar_p, ct.c_wchar_p, ct.c_uint]
    box.restype = ct.c_int
    box(None, text, TITLE, 0x10000 | 0x40000 | 0x10)


def elevate_windows(shell):
    run = shell.ShellExecuteW
    run.argtypes = [ct.c_void_p, ct.c_wchar_p, ct.c_wchar_p, ct.c_wchar_p, ct.c_wchar_p, ct.c_int]
    run.restype = ct.c_void_p
    params = subprocess.list2cmdline(["-I", "-S", "-B", "-X", "utf8", str(HERE / "launcher.py"), "--elevated"])
    ct.set_last_error(0)
    code = run(None, "runas", sys.executable, params, str(HERE), 1) or 0
    if code <= 32 and ct.get_last_error() != 1223:  # ERROR_CANCELLED
        raise core.Stop(tr("Could not obtain administrator privileges. Windows returned {}.").format(code))


@contextlib.contextmanager
def win_lock():
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [ct.c_void_p, ct.c_int, ct.c_wchar_p]
    kernel.CreateMutexW.restype = ct.c_void_p
    kernel.CloseHandle.argtypes = [ct.c_void_p]
    ct.set_last_error(0)
    lock = kernel.CreateMutexW(None, False, r"Local\UMA-Boot-Switch")
    err = ct.get_last_error()
    if not lock:
        raise ct.WinError(err)
    try:
        core.require(err != 183, tr("Another switch window is open. Finish there first."))
        yield
    finally:
        kernel.CloseHandle(lock)


def windows(args, shell):
    core.require(args in ([], ["--elevated"]), tr("This shortcut does not accept additional arguments."))
    if not shell.IsUserAnAdmin():
        core.require(not args, tr("Administrator access was not granted."))
        elevate_windows(shell)
        return
    with win_lock(), contextlib.redirect_stdout(io.StringIO()):
        prefs = menu.Preferences(menu.scan()[0])
        request = picker.windows(prefs)
        if request is not None:
            with saved_choice(prefs, request) as save:
                menu.execute(request, before_power=save, allow_pending=True)


def zenity(text, ask=False, *, info=False):
    kind = "--question" if ask else ("--info" if info else "--error")
    args = [ZENITY, kind, "--no-markup",
            "--title=" + TITLE, "--width=520", "--text=" + text]
    if ask:
        args += ["--default-cancel", tr("--ok-label=Open terminal"), tr("--cancel-label=Cancel"),
                 f"--timeout={LIMIT}"]
    else:
        args.append(tr("--ok-label=OK"))
    # Zenity allows environment overrides for its Cancel/Timeout exit statuses.
    clean = {k: v for k, v in os.environ.items() if not k.startswith("ZENITY_")}
    code = subprocess.run(args, stdin=subprocess.DEVNULL, env=clean).returncode
    if ask and code not in (0, 1, 5):
        raise core.Stop(tr("Could not display the prompt. The operation was canceled."))
    return code == 0


@contextlib.contextmanager
def saved_choice(prefs, request):
    # Persist before the power call can terminate this session. Undo on a reported failure.
    previous = written = None
    def save():
        nonlocal previous, written
        previous = menu.read_settings(prefs.path)
        written = prefs.remember(request)
    try:
        yield save
    except Exception:
        if written is not None and menu.read_settings(prefs.path) == written:
            menu.save_settings(prefs.path, previous)
        raise


def sync_preferences(request, send, source):
    # Automatic acknowledgement from the ordinary user's process. No second dialog,
    # no root access to the user's configuration, and no power call if the client left.
    ticket = secrets.token_hex(16)
    send({"kind": "save", "args": request.args(), "ticket": ticket})
    # A readable pipe need only contain one byte. Bound the entire exchange
    # so a partial acknowledgement cannot strand a pending boot operation.
    expected = ("saved " + ticket + "\n").encode("ascii")
    deadline = time.monotonic() + 10
    reply = b""
    while len(reply) < len(expected):
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([source], [], [], remaining)[0]:
            break
        chunk = os.read(source.fileno(), len(expected) - len(reply))
        if not chunk:
            break
        reply += chunk
        if not expected.startswith(reply):
            break
    core.require(reply == expected, tr("Could not save your selection. The power action was canceled."))


def linux_worker(source, output, args):
    # pkexec strips the display environment. The desktop UI stays unprivileged.
    def send(event):
        print(json.dumps(event, ensure_ascii=True), file=output, flush=True)

    try:
        import fcntl
        core.require(os.geteuid() == 0 and os.environ.get("PKEXEC_UID", "").isdecimal(),
                     tr("System authentication failed."))
        core.require(str(Path(__file__).resolve()) == LINUX_APP, tr("Run the installed Linux application."))
        request = menu.Request.decode(args)
        with open(__file__, "rb") as lock, contextlib.redirect_stdout(io.StringIO()):
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise core.Stop(tr("Another switch window is open. Finish there first."))
            menu.execute(request, allow_pending=True,
                         before_power=lambda: sync_preferences(request, send, source))
        send({"kind": "done"})
        return 0
    except (BrokenPipeError, EOFError):
        return 2
    except Exception as exc:
        send({"kind": "error", "text": str(exc)})
        return 2


def linux_session(proc, prefs, request):
    line = proc.stdout.readline(16384)
    if not line:
        status = proc.wait()
        if status == 126:  # polkit authentication dismissed
            return
        raise core.Stop(tr("Authorization or startup failed ({}). Check polkit and your desktop authentication agent.").format(status))
    event = json.loads(line)
    if event.get("kind") == "error":
        raise core.Stop(event["text"])
    core.require(event.get("kind") == "save" and event.get("args") == request.args(),
                 tr("The request does not match the selection in the window."))
    ticket = event.get("ticket", "")
    core.require(isinstance(ticket, str) and len(ticket) == 32 and
                 all(c in "0123456789abcdef" for c in ticket), tr("The save request is invalid."))
    with saved_choice(prefs, request) as save:
        save()
        proc.stdin.write("saved " + ticket + "\n")
        proc.stdin.flush()
        proc.stdin.close()
        reply = proc.stdout.readline(16384)
        if not reply:
            raise core.Stop(tr("Lost connection to the helper. Check your current settings."))
        end = json.loads(reply)
        if end.get("kind") == "error":
            raise core.Stop(end["text"])
        core.require(end.get("kind") == "done" and proc.wait() == 0, tr("No result received. Check your current settings."))


def linux_enroll():
    core.require(os.geteuid() != 0 and str(Path(__file__).resolve()) == LINUX_APP,
                 tr("Start enrollment from the installed app as a regular user."))
    state = core.px13_wmi.capability()
    if state.can_prepare:
        import mok_enroll
        text = tr("Build and sign the ASUS WMI module on this computer for the running kernel, then submit its public key?\n\nIn the same terminal, set a temporary MOK password. Confirm Enroll MOK at your next Linux boot.\n\nSwitching to or from 96 GiB uses an ASUS-specific interface. Tested only on HN7306EA with BIOS 314 and 128 GiB of RAM. Use on other devices at your own risk.\n\nAfter verification, setup will request the current Linux entry for the next boot only. It will not load the module, change VRAM or restart the computer.")
        if zenity(text, ask=True) is True:
            subprocess.run(mok_enroll.SETUP, cwd="/", check=True)
        return
    if not state.can_enroll:
        zenity(state.message, info=True)
        return
    import mok_enroll
    text = (tr("Enroll the VRAM module’s public key?") +
            "\n\nSHA-256\n" + core.px13_wmi.manifest()["certificate"] +
            tr("\n\nAuthenticate in the terminal and set a temporary MOK password. The next time you restart into Linux, confirm the certificate on the Enroll MOK screen.\n\nAfter verification, setup will request the current Linux entry for the next boot only. It will not load the module, change VRAM or restart the computer."))
    if zenity(text, ask=True) is True:
        subprocess.run(mok_enroll.TERMINAL, cwd="/", check=True)


def linux_desktop():
    core.require(os.geteuid() != 0, tr("Open the app as a regular user. It will request administrator access when needed."))
    core.require(Path(LINUX_APP).is_file(), tr("Install the Linux package first."))
    prefs = menu.Preferences(menu.scan()[0])
    selection = picker.linux(prefs)
    if selection is picker.ENROLL_MOK:
        return linux_enroll()
    if selection is None:
        return
    cmd = ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/python3",
           "-I", "-S", "-B", "-u", "-X", "utf8", "-X", UI_OPTION, LINUX_APP, "--linux-worker", *selection.args()]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, encoding="utf-8", cwd="/") as proc:
        try:
            linux_session(proc, prefs, selection)
        finally:
            # If GUI setup fails the helper receives EOF, never a positive reply.
            if not proc.stdin.closed:
                proc.stdin.close()


def main(args):
    if sys.platform == "win32":
        try:
            windows(args, ct.WinDLL("shell32", use_last_error=True))
        except Exception as exc:
            win_dialog(tr("Could not complete the switch.\n\n") + str(exc)[:2000])
            return 2
    elif sys.platform.startswith("linux"):
        if args[:1] == ["--linux-worker"]:
            return linux_worker(sys.stdin, sys.stdout, args[1:])
        try:
            if args == ["--enroll-mok"]:
                linux_enroll()
                return 0
            if args == ["--status"]:
                zenity(core.linux_status(), info=True)
                return 0
            core.require(not args, tr("This desktop launcher does not accept additional arguments."))
            linux_desktop()
        except Exception as exc:
            zenity(tr("Could not complete the switch.\n\n") + str(exc)[:2000])
            return 2
    else:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
