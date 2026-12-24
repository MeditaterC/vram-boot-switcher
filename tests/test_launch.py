"""No real GUI, privilege requests, firmware reads/writes or restart calls."""
from __future__ import annotations

import configparser
import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(Path(__file__).resolve().parent), str(ROOT), str(ROOT / "linux")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import build_ubuntu as deb
import launcher as ui
import switch as m
import bootmenu as bm


class TestClick(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.path = self.root / 'prefs.json'
        self.mock = lambda *args, **kw: stack.enter_context(patch.object(*args, **kw))
        self.mock(ui, "LINUX_APP", str(Path(ui.__file__).resolve()))
        self.mock(bm, "settings_path", return_value=self.path)
        self.mock(os, "geteuid", return_value=1000)
        self.mock(ui, "zenity", side_effect=AssertionError("unexpected confirmation"))
        self.mock(ui, "win_dialog", side_effect=AssertionError("unexpected confirmation"))
        self.popen = self.mock(ui.subprocess, "Popen")
        self.run = self.mock(bm, "execute")
        self.menu = bm.Menu([bm.Destination(m.Plan(4,b"mock"),bm.Entry("test",""),True)],
                            bm.Memory(512, (512, 8192), "test"), (4,))
        self.mock(bm, "scan", return_value=(self.menu, None, None))
        self.prefs = bm.Preferences(self.menu)
        self.req = self.prefs.choose(0, 2, True)
        self.ticket = "a" * 32
        self.event = {"kind":"save", "args":self.req.args(), "ticket":self.ticket}
        self.mock(ui.secrets, "token_hex", return_value=self.ticket)

    def no_change(self):
        self.assertFalse(self.path.exists())
        self.run.assert_not_called()

    def process(self, events, rc=0):
        proc = self.popen.return_value.__enter__.return_value
        proc.stdout = io.StringIO("".join(json.dumps(e)+"\n" for e in events))
        proc.wait.return_value = rc
        return proc

    def test_one_action_no_post_auth_dialog(self):
        proc = self.process([self.event, {"kind":"done"}])
        with patch.object(ui.picker, "linux", return_value=self.req):
            ui.linux_desktop()
        cmd = self.popen.call_args.args[0]
        self.assertEqual(cmd[:3], ["/usr/bin/pkexec","--disable-internal-agent","/usr/bin/python3"])
        self.assertIn("-I",cmd)
        self.assertIn(ui.UI_OPTION, cmd)
        self.assertEqual(cmd[-5:], ["--linux-worker", *self.req.args()])
        proc.stdin.write.assert_called_once_with("saved "+self.ticket+"\n")
        self.assertEqual(bm.Preferences(self.menu).options, [(2, True)])
        ui.zenity.assert_not_called()

    def test_worker_success(self):
        ui.os.geteuid.return_value = 0
        self.run.side_effect = lambda req, **kw: kw["before_power"]()
        output = io.StringIO()
        with patch.dict(os.environ, PKEXEC_UID="1000"), self.reply("saved "+self.ticket+"\n") as stream:
            self.assertEqual(ui.linux_worker(stream, output, self.req.args()),0)
        first, last = map(json.loads, output.getvalue().splitlines())
        self.assertEqual(first,self.event)
        self.assertEqual(last,{"kind":"done"})
        self.assertEqual(self.run.call_args.args[0], self.req)
        self.assertTrue(self.run.call_args.kwargs["allow_pending"])

    def test_unprivileged_worker(self):
        out = io.StringIO()
        self.assertEqual(ui.linux_worker(io.StringIO(), out, self.req.args()), 2)
        self.assertEqual(json.loads(out.getvalue())["kind"], "error")
        self.no_change()

    @contextlib.contextmanager
    def reply(self, text):
        reader, writer = os.pipe()
        with os.fdopen(reader, "r") as stream:
            with os.fdopen(writer, "w") as output:
                output.write(text)
            yield stream

    def test_partial_save_cannot_extend_deadline(self):
        # A client writes the beginning of a valid reply, then stalls. Use a
        # short select interval and a delayed tail so a regression won't hang.
        reader, writer = os.pipe()
        wait = ui.select.select
        def short_wait(r, w, x, seconds):
            return wait(r, w, x, min(seconds, 0.02))
        with os.fdopen(reader, "r") as stream, os.fdopen(writer, "wb", buffering=0) as output:
            output.write(b"saved ")
            tail = threading.Timer(0.20, output.write, args=[(self.ticket+"\n").encode("ascii")])
            tail.start()
            try:
                with patch.object(ui.select, "select", short_wait), self.assertRaises(m.Stop):
                    ui.sync_preferences(self.req, Mock(), stream)
            finally:
                tail.join()

    def test_bad_ticket_or_disconnect(self):
        for reply in ["saved wrong\n", "", "confirm "+self.ticket+"\n"]:
            with self.reply(reply) as stream, self.assertRaises(m.Stop):
                ui.sync_preferences(self.req, Mock(), stream)
        with self.reply("") as stream, patch.object(ui.select,"select",return_value=([],[],[])), self.assertRaises(m.Stop):
            ui.sync_preferences(self.req, Mock(), stream)
        self.no_change()

    def test_reject_unexpected_request(self):
        for event in [dict(self.event, ticket="x"),dict(self.event, args=["different"]), {"kind":"ask"}]:
            proc = self.process([event])
            with self.assertRaises(m.Stop):
                ui.linux_session(proc,self.prefs,self.req)
        self.no_change()

    def test_rollback_preferences(self):
        self.prefs.remember(self.prefs.choose(0,1,False))
        proc = self.process([self.event, {"kind":"error","text":"power rejected"}],2)
        with self.assertRaisesRegex(m.Stop,"power rejected"):
            ui.linux_session(proc,self.prefs,self.req)
        self.assertEqual(bm.Preferences(self.menu).options,[(1,False)])

    def test_polkit_cancel(self):
        ui.linux_session(self.process([],126),self.prefs,self.req)
        with self.assertRaises(m.Stop):
            ui.linux_session(self.process([],127),self.prefs,self.req)
        self.no_change()

    def test_cancel_before_auth(self):
        with patch.object(ui.picker,"linux",return_value=None):
            ui.linux_desktop()
        self.popen.assert_not_called()
        self.no_change()

    def test_windows_one_click(self):
        self.mock(ui,"win_lock",side_effect=contextlib.nullcontext)
        self.run.side_effect = lambda req, **kw: kw["before_power"]()
        with patch.object(ui.picker,"windows",return_value=self.req):
            ui.windows(["--elevated"],Mock())
        self.run.assert_called_once()
        self.assertEqual(bm.Preferences(self.menu).options,[(2,True)])
        ui.win_dialog.assert_not_called()

    def test_windows_cancel(self):
        self.mock(ui,"win_lock",side_effect=contextlib.nullcontext)
        with patch.object(ui.picker,"windows",return_value=None):
            ui.windows(["--elevated"],Mock())
        self.no_change()

    def test_no_apply_flag_accepted(self):
        with self.assertRaises(m.Stop):
            ui.windows(["--apply"], Mock())
        self.no_change()

    def test_uac_cancelled(self):
        shell = Mock()
        shell.IsUserAnAdmin.return_value = False
        shell.ShellExecuteW.return_value = 5
        with patch.object(ui.ct, "get_last_error", return_value=1223, create=True), \
             patch.object(ui.ct, "set_last_error", create=True), patch.object(bm, "execute") as exe:
            ui.windows([], shell)
            exe.assert_not_called()
        call = shell.ShellExecuteW.call_args.args
        self.assertEqual(call[1], "runas")
        self.assertIn("--elevated", call[3])
        self.assertNotIn("--apply", call[3])

    def test_no_uac_loop(self):
        shell = Mock()
        shell.IsUserAnAdmin.return_value = False
        with self.assertRaises(m.Stop):
            ui.windows(["--elevated"], shell)
        shell.ShellExecuteW.assert_not_called()
        self.no_change()

    def test_win_duplicate_window(self):
        kernel = Mock()
        kernel.CreateMutexW.return_value = 555
        with patch.object(ui.ct, "get_last_error", return_value=183, create=True), \
             patch.object(ui.ct, "set_last_error", create=True), \
             patch.object(ui.ct, "WinDLL", return_value=kernel, create=True), patch.object(bm, "execute") as exe:
            with self.assertRaises(m.Stop):
                ui.windows(["--elevated"], Mock())
            exe.assert_not_called()
            kernel.CloseHandle.assert_called_once_with(555)


class TestArtifacts(unittest.TestCase):
    def test_isolated_entry_points(self):
        # Exercise imports without the test runner's sys.path, Mono or firmware access.
        with tempfile.TemporaryDirectory() as cwd:
            for script, option in (("linux/switch.py", "--status"), ("windows/test.py", "--gui")):
                with self.subTest(script=script):
                    result = subprocess.run([sys.executable, "-I", "-S", "-B", ROOT / script, "--help"],
                                            cwd=cwd, capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(option, result.stdout)

    def test_launchers(self):
        ini = configparser.ConfigParser(interpolation=None)
        ini.read(deb.ROOT / "linux/显存与系统切换-扩展.desktop", encoding="utf-8")
        command = shlex.split(ini["Desktop Entry"]["Exec"])
        self.assertEqual(shlex.split(ini["Desktop Action CheckMemory"]["Exec"]), command + ["--status"])
        self.assertEqual(command[-1], ui.LINUX_APP)
        self.assertIn("-I", command)
        self.assertNotIn("--apply", command)
        self.assertIn("Window.cs", (deb.ROOT / "windows/build.sh").read_text())
        exe_path = deb.ROOT / "UMA-Boot-Switch.exe"
        if exe_path.is_file():
            exe = exe_path.read_bytes()
            self.assertEqual(exe[:2], b"MZ")
            self.assertIn(b"System.Windows.Forms", exe)
            self.assertNotIn(b"python", exe.lower())

    def test_shared_app_icon(self):
        icon = "assets/uma-boot-switch.svg"
        name = "usr/share/icons/hicolor/scalable/apps/uma-boot-switch.svg"
        for files in (deb.DATA, deb.GENERIC_DATA):
            self.assertEqual(files[name], icon)
            desktop = next(src for dest, src in files.items() if dest.endswith(".desktop"))
            self.assertIn("Icon=uma-boot-switch\n", (deb.ROOT/desktop).read_text())
        self.assertIn(icon, (deb.ROOT/"windows/icon.py").read_text())
        exe = deb.ROOT/"UMA-Boot-Switch.exe"
        if exe.exists():
            self.assertIn((deb.ROOT/"windows/app.manifest").read_bytes(), exe.read_bytes())
            self.assertIn(b"PerMonitorV2", exe.read_bytes())

    def test_generic_package(self):
        generic = deb.generic_package()
        if deb.GENERIC.exists():
            self.assertEqual(deb.GENERIC.read_bytes(), generic)
        self.assertTrue(all("px13" not in path.lower() for path in deb.GENERIC_DATA))
        self.assertFalse(any(path.endswith((".ko", ".der")) for path in deb.GENERIC_DATA))

    def test_asus_setup_guides_are_complete_in_both_languages(self):
        for locale, guide, label, risk in (
                ("-en", "ASUS-WMI.md", "Set up ASUS WMI and MOK", "at your own risk"),
                ("", "安装与验证.md", "设置华硕 WMI 与 MOK", "自行承担风险")):
            body = (deb.ROOT / guide).read_text(encoding="utf-8")
            self.assertIn(label, body)
            self.assertIn("same terminal" if locale else "同一终端", body)
            self.assertIn("Resume…" if locale else "继续…", body)
            self.assertIn("1.5.1-1", body)
            self.assertIn("BootNext", body)
            self.assertIn("BootOrder", body)
            self.assertIn(risk, body)
            for step in ("prepare", "enroll"):
                image = f"docs/wmi-{step}{locale}.png"
                self.assertIn("(" + image + ")", body)
                self.assertEqual(deb.DATA.get("usr/share/doc/uma-boot-switch-asus/" + image), image)
                self.assertTrue((deb.ROOT / image).read_bytes().startswith(b"\x89PNG"))

    def test_release_guides_describe_scope_and_risk(self):
        for filename, warning in (("README.md", "at your own risk"), ("README.zh-CN.md", "自行承担风险")):
            guide = (deb.ROOT / filename).read_text(encoding="utf-8")
            for text in (warning, "HN7306EA.314", "128 GiB", "96 GiB", "WMI", "v1.5.1"):
                self.assertIn(text, guide)
            self.assertNotIn("1.4.1", guide)
            for artifact in (deb.DEST.name, deb.GENERIC.name, "UMA-Boot-Switch.exe", "SHA256SUMS"):
                self.assertIn("/releases/download/v1.5.1/" + artifact + ")", guide)
            self.assertIn("BootNext", guide)
            self.assertIn("Enroll MOK", guide)
            self.assertNotIn("1.5.0-", guide)

    def test_package_contents(self):
        self.check_archive(deb.generic_package(), deb.GENERIC_CONTROL, deb.GENERIC_DATA)
        extended = deb.package()
        self.check_archive(extended, deb.CONTROL, deb.DATA)
        if deb.DEST.exists():
            self.assertEqual(deb.DEST.read_bytes(), extended)

    def check_archive(self, data, control, sources):
        raw = io.BytesIO(data)
        self.assertEqual(raw.read(8), b"!<arch>\n")
        parts = {}
        while hdr := raw.read(60):
            self.assertEqual(hdr[58:], bytes([96, 10]))
            size = int(hdr[48:58])
            parts[hdr[:16].strip().decode()] = raw.read(size)
            raw.read(size % 2)
        self.assertEqual(list(parts), ["debian-binary", "control.tar.gz", "data.tar.gz"])
        self.assertEqual(parts["debian-binary"], b"2.0\n")
        for key in ["control.tar.gz", "data.tar.gz"]:
            # RFC 1952 OS byte must be independent of the build interpreter.
            self.assertEqual(parts[key][9], 255)
            with tarfile.open(fileobj=io.BytesIO(parts[key]), mode="r:gz") as tar:
                payload = {}
                for member in tar:
                    self.assertEqual((member.uid, member.gid), (0, 0))
                    self.assertIn(member.mode, (0o644, 0o755))
                    self.assertTrue(member.isfile() or member.isdir())
                    if member.isfile():
                        payload[member.name.removeprefix("./")] = tar.extractfile(member).read()
                if key.startswith("control"):
                    self.assertEqual(payload, {"control": control})
                else:
                    self.assertEqual(payload, {k:(deb.ROOT / v).read_bytes() for k,v in sources.items()})


if __name__ == "__main__":
    unittest.main(verbosity=2)
