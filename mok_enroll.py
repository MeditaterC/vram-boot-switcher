"""Submit the one installed public certificate. No switch, module or power operations."""
from __future__ import annotations

import fcntl
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))
import px13_wmi as wmi

APP = wmi.INSTALL / "mok_enroll.py"
CERT = wmi.FILES / "PX13-UMA.der"
VARS = wmi.SYS / "firmware/efi/efivars"
TOOL = "/usr/bin/mokutil"
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}
EXPECTED = "e0c2779cd6 PX13 UMA 1.2 7.0.0-48 e06079de"
PYTHON = ["/usr/bin/python3", "-I", "-S", "-B", "-X", "utf8"]
TERMINAL = ["/usr/bin/ptyxis", "--standalone", "--title=登记 MOK 公钥", "--",
            *PYTHON, str(APP), "--terminal"]


def listing(option):
    result = subprocess.run([TOOL, option, "--short"], env=ENV, cwd="/", stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=15, check=True)
    wmi.require(not result.stderr.strip(), "无法安全核对 MOK 名单，请检查系统状态。")
    return [" ".join(line.split()) for line in result.stdout.splitlines() if line.strip()]


def check_install():
    wmi.require(Path(__file__).resolve() == APP, "请从系统安装的程序发起登记。")
    wmi.trusted_install()
    state = wmi.capability()
    wmi.require(state.can_enroll, state.message)
    return wmi.checked(CERT, wmi.CERT_SHA256)


def check_pending(der):
    # Compare the complete EFI signature list, not just mokutil's short label.
    var = VARS / ("MokNew-" + wmi.SHIM)
    before = wmi.pending_marker(VARS)
    pending = var.read_bytes()[4:]
    wmi.require(wmi.enrolled(pending, der) and len(pending) == 44 + len(der)
                and (VARS / ("MokAuth-" + wmi.SHIM)).exists()
                and listing("--list-new") == [EXPECTED] and not listing("--list-delete")
                and wmi.pending_marker(VARS) == before,
                "待办名单与预期不符。请先核对，勿重复导入。")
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
                "请在本机终端中授权并输入临时密码。")
    with APP.open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("已有 MOK 登记窗口正在操作。")
        check_install()
        subprocess.run([*PYTHON, str(HERE / "wmi/verify.py")], cwd="/", env=ENV,
                       stdin=subprocess.DEVNULL, check=True, timeout=20)
        wmi.require(not listing("--list-new") and not listing("--list-delete"),
                    "已有其他 MOK 请求，停止登记。")
        der = check_install()
        print("\n请在接下来的两个提示中，输入两次相同的临时 MOK 密码。"
              "\n建议使用 8 至 16 位英文字母和数字。输入时不显示字符，重启后需再输入一次。", flush=True)
        # Inherit a real terminal. Neither Python nor the GUI handles the secret.
        result = subprocess.run([TOOL, "--import", str(CERT)], env=ENV, cwd="/")
        wmi.require(result.returncode == 0, "mokutil 未报告成功。请核对待办名单，勿重复导入。")
        try:
            marker = check_pending(der)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise ValueError("提交后未能核实唯一的待登记证书。请勿重复提交，请核对 sudo mokutil --list-new --short。") from exc
        print("\n已提交并核对完整公钥，等待重启确认。\n" + EXPECTED.split()[0], flush=True)
        try:
            publish(marker)
        except OSError:
            print("未能保存本次启动的提示信息，不影响待登记请求。")
        print("请自行决定重启时间，选择 Linux，再选择 Enroll MOK 并核对证书。"
              "\nSecure Boot 保持开启，未加载设置模块或提交显存、引导、电源操作。")


def terminal():
    wmi.require(os.geteuid() != 0 and sys.stdin.isatty(), "请用普通用户打开本机终端。")
    check_install()
    print("登记显存设置模块的 MOK 公钥\n"
          "仅提交下方证书。不会修改显存、关闭 Secure Boot 或自动重启。\n"
          + EXPECTED.split()[0] + "\nSHA-256  " + wmi.CERT_SHA256 +
          "\n\n若出现 sudo 提示，请先输入 系统登录密码。随后由 mokutil 要求设置临时密码。", flush=True)
    return subprocess.run(["/usr/bin/sudo", "--", *PYTHON, str(APP), "--submit"], cwd="/").returncode


def main(args):
    try:
        if args == ["--submit"]:
            submit()
            return 0
        if args == ["--terminal"]:
            return terminal()
        raise ValueError("请使用应用内的「登记 MOK 公钥」入口。")
    except (OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt) as exc:
        print("已停止。", str(exc) or "已取消操作。", file=sys.stderr)
        return 2
    finally:
        if args == ["--terminal"] and sys.stdin.isatty():
            try:
                input("\n按回车键关闭此窗口。")
            except (KeyboardInterrupt, EOFError):
                pass


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
