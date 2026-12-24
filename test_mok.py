"""No real sudo, mokutil, kernel, EFI writes, desktop windows or power actions."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ui_language import CHINESE
import launcher
import mok_enroll as mok
import px13_wmi as wmi
import ui_language as language
from test_wmi import signature_list, mock_identity


class EnrollmentTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.der = mock_identity(self.stack, self.root)
        self.p(mok, "CERT", wmi.FILES / "PX13-UMA.der")
        self.var = self.root / ("MokNew-" + wmi.SHIM)
        self.auth = self.root / ("MokAuth-" + wmi.SHIM)
        self.p(mok, "VARS", self.root)
        self.p(mok, "APP", Path(mok.__file__))
        self.p(wmi, "RECEIPT", self.root / "receipt")
        self.p(wmi, "trusted_install", Mock())
        self.p(mok.os, "geteuid", Mock(return_value=0))
        self.p(mok.sys, "stdin", Mock(isatty=Mock(return_value=True)))
        self.p(mok.sys, "stdout", Mock(isatty=Mock(return_value=True)))
        self.p(wmi, "capability", Mock(return_value=wmi.Capability(True, False, "not yet", True)))
        self.p(wmi, "loaded", Mock(side_effect=AssertionError))
        self.p(wmi, "send", Mock(side_effect=AssertionError))
        self.p(launcher.menu, "execute", Mock(side_effect=AssertionError))
        self.p(mok.subprocess, "Popen", Mock(side_effect=AssertionError))
        self.p(mok.subprocess, "run", Mock(side_effect=self.run_tool))
        self.imported = []
        self.listed = ""
        self.deleted = ""
        self.payload = self.der

    def p(self, obj, name, value):
        self.stack.enter_context(patch.object(obj, name, value))

    def run_tool(self, args, **kwargs):
        if args == [mok.TOOL, "--list-new", "--short"]:
            return Mock(stdout=self.listed, stderr="")
        if args == [mok.TOOL, "--list-delete", "--short"]:
            return Mock(stdout=self.deleted, stderr="")
        if args == [*mok.PYTHON, str(mok.HERE / "wmi/verify.py")]:
            return Mock(returncode=0)
        if args == [mok.TOOL, "--import", str(mok.CERT)]:
            self.assertEqual(set(kwargs), {"env", "cwd"})
            self.imported.append(args)
            self.listed = mok.expected(self.der) + "\n"
            self.var.write_bytes(bytes(4) + signature_list(self.payload))
            self.auth.touch()
            return Mock(returncode=0)
        raise AssertionError(args)

    def test_full_public_receipt_and_replay(self):
        mok.submit()
        self.assertEqual(wmi.RECEIPT.read_text(), wmi.pending_marker(self.root))
        with self.assertRaises(ValueError):
            mok.submit()
        self.assertEqual(len(self.imported), 1)

    def test_pending_unrelated_or_deletion_stops(self):
        self.listed = "someone else"
        with self.assertRaises(ValueError):
            mok.submit()
        self.listed = ""
        self.deleted = "other"
        with self.assertRaises(ValueError):
            mok.submit()
        self.assertFalse(self.imported)

    def test_mismatched_full_key_even_if_short_matches(self):
        self.payload = bytes(len(self.der))
        with self.assertRaisesRegex(ValueError, "未能核实" if CHINESE else "Could not verify a single pending certificate"):
            mok.submit()
        self.assertFalse(wmi.RECEIPT.exists())

    def test_blocked_or_ready_cannot_enroll(self):
        for state in [wmi.Capability(True, True, "已登记"), wmi.Capability(True, False, "内核不符")]:
            wmi.capability.return_value = state
            with self.assertRaises(ValueError):
                mok.submit()
        self.assertFalse(self.imported)

    def test_real_terminal_required(self):
        mok.sys.stdin.isatty.return_value = False
        with self.assertRaises(ValueError):
            mok.submit()
        mok.subprocess.run.assert_not_called()

    def test_gui_stops_on_cancel_and_never_switches(self):
        mok.os.geteuid.return_value = 1000
        self.p(launcher, "LINUX_APP", str(Path(launcher.__file__).resolve()))
        self.p(launcher.menu, "scan", Mock(return_value=(Mock(rows=[]),)))
        self.p(launcher.picker, "linux", Mock(return_value=launcher.picker.ENROLL_MOK))
        self.p(launcher, "zenity", Mock(return_value=False))
        launcher.linux_desktop()
        mok.subprocess.run.assert_not_called()
        launcher.zenity.return_value = True
        mok.subprocess.run.side_effect = None
        launcher.linux_desktop()
        mok.subprocess.run.assert_called_once_with(mok.TERMINAL, cwd="/", check=True)
        launcher.menu.execute.assert_not_called()

    def test_no_terminal_after_request(self):
        mok.os.geteuid.return_value = 1000
        self.p(launcher, "LINUX_APP", str(Path(launcher.__file__).resolve()))
        self.p(launcher, "zenity", Mock(return_value=True))
        wmi.capability.return_value = wmi.Capability(True, False, "待确认")
        self.assertEqual(launcher.main(["--enroll-mok"]), 0)
        launcher.zenity.assert_called_once_with("待确认", info=True)
        mok.subprocess.run.assert_not_called()

    def test_prepare_action_cannot_submit_mok_or_switch(self):
        mok.os.geteuid.return_value = 1000
        self.p(launcher, "LINUX_APP", str(Path(launcher.__file__).resolve()))
        self.p(launcher, "zenity", Mock(return_value=False))
        wmi.capability.return_value = wmi.Capability(True, False, "build", can_prepare=True)
        launcher.linux_enroll()
        mok.subprocess.run.assert_not_called()
        launcher.zenity.return_value = True
        mok.subprocess.run.side_effect = None
        launcher.linux_enroll()
        mok.subprocess.run.assert_called_once_with(mok.PREPARE, cwd="/", check=True)
        self.assertIn("HN7306EA", launcher.zenity.call_args.args[0])
        self.assertIn("314", launcher.zenity.call_args.args[0])
        launcher.menu.execute.assert_not_called()

    def test_prepare_prompt_matches_in_both_languages(self):
        mok.os.geteuid.return_value = 1000
        self.p(launcher, "LINUX_APP", str(Path(launcher.__file__).resolve()))
        self.p(launcher, "zenity", Mock(return_value=False))
        wmi.capability.return_value = wmi.Capability(True, False, "build", can_prepare=True)
        for zh, terms in (
            (False, ("Build and sign the ASUS WMI module", "on this computer", "running kernel",
                     "ASUS-specific", "at your own risk", "will not enroll", "load the module",
                     "VRAM or boot settings", "restart")),
            (True, ("在本机", "当前内核", "编译并签名华硕 WMI 模块", "华硕专属", "自行承担风险",
                    "不会登记", "加载模块", "显存或启动设置", "重启")),
        ):
            with patch.object(language, "CHINESE", zh):
                launcher.linux_enroll()
            message = launcher.zenity.call_args.args[0]
            for term in (*terms, "96 GiB", "HN7306EA", "314", "128 GiB"):
                self.assertIn(term, message)
        mok.subprocess.run.assert_not_called()
        launcher.menu.execute.assert_not_called()

    def test_prepare_rechecks_state_and_only_builds(self):
        mok.subprocess.run.side_effect = None
        with self.assertRaises(ValueError):
            mok.prepare()
        mok.subprocess.run.assert_not_called()
        wmi.capability.return_value = wmi.Capability(True, False, "prepare", can_prepare=True)
        with patch.object(Path, "is_file", return_value=True):
            mok.prepare()
        mok.subprocess.run.assert_called_once_with(
            [*mok.PYTHON, str(mok.HERE / "wmi/sign_once.py")], env=mok.ENV, cwd="/", check=True)
        wmi.loaded.assert_not_called()
        self.assertFalse(self.imported)

    def test_prepare_requires_matching_headers(self):
        wmi.capability.return_value = wmi.Capability(True, False, "prepare", can_prepare=True)
        with patch.object(Path, "is_file", return_value=False), self.assertRaisesRegex(ValueError, "linux-headers"):
            mok.prepare()
        mok.subprocess.run.assert_not_called()

    def test_terminal_never_handles_password(self):
        mok.os.geteuid.return_value = 1000
        mok.subprocess.run.side_effect = None
        mok.terminal()
        mok.subprocess.run.assert_called_once_with(
            ["/usr/bin/sudo", "--", *mok.PYTHON, str(mok.APP), "--submit"], cwd="/")


if __name__ == "__main__":
    unittest.main()
