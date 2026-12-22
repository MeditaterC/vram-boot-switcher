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

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))  # The launchers use isolated Python with no site packages.
import switch as core
import picker
import bootmenu as menu

TITLE = "显存与系统切换"
LINUX_APP = ("/usr/lib/uma-boot-switch/launcher.py" if HERE == Path("/usr/lib/uma-boot-switch")
             else "/usr/lib/px13-uma-switch/launcher.py")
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
        raise core.Stop(f"未取得管理员权限，已停止。Windows 返回 {code}。")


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
        core.require(err != 183, "已有切换窗口，请先处理该窗口。")
        yield
    finally:
        kernel.CloseHandle(lock)


def windows(args, shell):
    core.require(args in ([], ["--elevated"]), "双击入口不接受其他参数。")
    if not shell.IsUserAnAdmin():
        core.require(not args, "管理员授权未生效。")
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
        args += ["--default-cancel", "--ok-label=打开登记终端", "--cancel-label=取消",
                 f"--timeout={LIMIT}"]
    # Zenity allows environment overrides for its Cancel/Timeout exit statuses.
    clean = {k: v for k, v in os.environ.items() if not k.startswith("ZENITY_")}
    code = subprocess.run(args, stdin=subprocess.DEVNULL, env=clean).returncode
    if ask and code not in (0, 1, 5):
        raise core.Stop("无法显示确认窗口，已取消切换。")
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
    core.require(select.select([source], [], [], 10)[0] and
                 source.readline(80) == "saved " + ticket + "\n", "未能保存本次选择，取消电源操作。")


def linux_worker(source, output, args):
    # pkexec strips the display environment. The desktop UI stays unprivileged.
    def send(event):
        print(json.dumps(event, ensure_ascii=True), file=output, flush=True)

    try:
        import fcntl
        core.require(os.geteuid() == 0 and os.environ.get("PKEXEC_UID", "").isdecimal(),
                     "未通过系统认证。")
        core.require(str(Path(__file__).resolve()) == LINUX_APP, "请运行已安装的 Linux 版本。")
        request = menu.Request.decode(args)
        with open(__file__, "rb") as lock, contextlib.redirect_stdout(io.StringIO()):
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise core.Stop("已有切换窗口，请先处理该窗口。")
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
        raise core.Stop(f"无法获取系统权限或启动检查（{status}）。请检查 polkit 和桌面认证代理。")
    event = json.loads(line)
    if event.get("kind") == "error":
        raise core.Stop(event["text"])
    core.require(event.get("kind") == "save" and event.get("args") == request.args(),
                 "执行请求与界面选择不一致。")
    ticket = event.get("ticket", "")
    core.require(isinstance(ticket, str) and len(ticket) == 32 and
                 all(c in "0123456789abcdef" for c in ticket), "保存请求格式异常。")
    with saved_choice(prefs, request) as save:
        save()
        proc.stdin.write("saved " + ticket + "\n")
        proc.stdin.flush()
        proc.stdin.close()
        reply = proc.stdout.readline(16384)
        if not reply:
            raise core.Stop("切换程序连接已断开，请检查当前设置。")
        end = json.loads(reply)
        if end.get("kind") == "error":
            raise core.Stop(end["text"])
        core.require(end.get("kind") == "done" and proc.wait() == 0, "未收到执行结果，请核对当前设置。")


def linux_enroll():
    core.require(os.geteuid() != 0 and str(Path(__file__).resolve()) == LINUX_APP,
                 "请用普通用户从已安装的程序发起登记。")
    state = core.px13_wmi.capability()
    if not state.can_enroll:
        zenity(state.message, info=True)
        return
    import mok_enroll
    text = ("登记显存设置模块的公钥？" +
            "\n\nSHA-256\n" + core.px13_wmi.CERT_SHA256 +
            "\n\n请在终端中按提示授权，并设置一次性 MOK 密码。"
            "手动重启进入 Linux 时，仍需在 Enroll MOK 页面确认。"
            "\n\n本次操作不会加载模块、修改显存或重启。")
    if zenity(text, ask=True) is True:
        subprocess.run(mok_enroll.TERMINAL, cwd="/", check=True)


def linux_desktop():
    core.require(os.geteuid() != 0, "请用普通用户打开桌面图标。程序会自动请求管理员权限。")
    core.require(Path(LINUX_APP).is_file(), "请先安装 Linux 软件包。")
    prefs = menu.Preferences(menu.scan()[0])
    selection = picker.linux(prefs)
    if selection is picker.ENROLL_MOK:
        return linux_enroll()
    if selection is None:
        return
    cmd = ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/python3",
           "-I", "-S", "-B", "-u", "-X", "utf8", LINUX_APP, "--linux-worker", *selection.args()]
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
            win_dialog("切换未完成。\n\n" + str(exc)[:2000])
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
            core.require(not args, "桌面入口不接受其他参数。")
            linux_desktop()
        except Exception as exc:
            zenity("切换未完成。\n\n" + str(exc)[:2000])
            return 2
    else:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
