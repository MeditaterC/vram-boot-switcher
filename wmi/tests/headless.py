"""Private GTK4 Broadway backend using Unix sockets only. No desktop or HTTP listener."""
from pathlib import Path
import os
import subprocess
import tempfile
import time

root = Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory(prefix="px13-gtk-") as tmp:
    sock = Path(tmp) / "http.sock"
    env = dict(PATH="/usr/bin:/bin", HOME=tmp, XDG_RUNTIME_DIR=tmp, XDG_CACHE_HOME=tmp,
               LANG="C.UTF-8", GTK_A11Y="none", GSETTINGS_BACKEND="memory",
               GDK_BACKEND="broadway", BROADWAY_DISPLAY=":73", GSK_RENDERER="cairo")
    with subprocess.Popen(["/usr/bin/gtk4-broadwayd", "--unixsocket", str(sock), ":73"], env=env) as server:
        try:
            for i in range(100):
                if server.poll() is not None:
                    raise RuntimeError("测试显示服务未启动")
                if sock.exists():
                    break
                time.sleep(0.02)
            for lang, preferred in (("C.UTF-8", ""), ("zh_CN.UTF-8", ""), ("zh_CN.UTF-8", "zh_TW:zh_CN")):
                subprocess.run(["/usr/bin/python3", "-I", "-S", "-B", str(root / "tests" / "check_gtk.py")],
                               cwd=tmp, env=dict(env, LANG=lang, LANGUAGE=preferred), timeout=15, check=True)
        finally:
            server.terminate()
            server.wait(timeout=3)
