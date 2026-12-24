"""No real sudo, mokutil, kernel, EFI writes, desktop windows or power actions."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(Path(__file__).resolve().parent), str(ROOT), str(ROOT / "linux")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from ui_language import CHINESE
import launcher
import mok_enroll as mok
import px13_wmi as wmi
import ui_language as language
from test_switch import Firmware, PART_B, PARTS, G, record
from test_wmi import signature_list, mock_identity


class EnrollmentTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.errors = self.stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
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
        self.fw = Firmware()
        self.fw.values["Boot0002"] = record(PART_B, r"\EFI\fedora\shimx64.efi", G, label="Work")
        self.order = self.fw.values["BootOrder"]
        self.p(launcher.core, "LinuxFirmware", Mock(return_value=self.fw))
        self.p(launcher.menu, "partitions", Mock(return_value=PARTS))
        self.p(launcher.menu, "power", Mock(side_effect=AssertionError))
        self.p(launcher.core, "switch", Mock(side_effect=AssertionError))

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
        self.assertFalse(self.fw.events)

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

    def test_setup_opens_one_terminal_only_after_consent(self):
        mok.os.geteuid.return_value = 1000
        self.p(launcher, "LINUX_APP", str(Path(launcher.__file__).resolve()))
        self.p(launcher, "zenity", Mock(return_value=False))
        wmi.capability.return_value = wmi.Capability(True, False, "build", can_prepare=True)
        launcher.linux_enroll()
        mok.subprocess.run.assert_not_called()
        launcher.zenity.return_value = True
        mok.subprocess.run.side_effect = None
        launcher.linux_enroll()
        args = mok.subprocess.run.call_args.args[0]
        self.assertEqual(args[-1], "--setup-terminal")
        mok.subprocess.run.assert_called_once_with(args, cwd="/", check=True)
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
                     "ASUS-specific", "at your own risk", "temporary MOK password", "Enroll MOK", "load the module",
                     "VRAM", "next boot", "Linux", "restart")),
            (True, ("在本机", "当前内核", "编译并签名华硕 WMI 模块", "华硕专属", "自行承担风险",
                    "临时 MOK 密码", "Enroll MOK", "加载模块", "显存", "下次启动", "Linux", "重启")),
        ):
            with patch.object(language, "CHINESE", zh):
                launcher.linux_enroll()
            message = launcher.zenity.call_args.args[0]
            for term in (*terms, "96 GiB", "HN7306EA", "314", "128 GiB"):
                self.assertIn(term, message)
        mok.subprocess.run.assert_not_called()
        launcher.menu.execute.assert_not_called()

    def fresh(self):
        wmi.capability.return_value = wmi.Capability(True, False, "build", can_prepare=True)
        self.p(Path, "is_file", Mock(return_value=True))
        self.built = False
        self.checked = False

        def tool(args, **kwargs):
            if args == [*mok.PYTHON, str(mok.HERE / "wmi/sign_once.py")]:
                self.assertFalse(self.built)
                self.assertTrue(kwargs["check"])
                self.built = True
                wmi.capability.return_value = wmi.Capability(True, False, "enroll", can_enroll=True)
                return Mock(returncode=0)
            if args[-1].endswith("verify.py"):
                self.assertTrue(self.built)
                self.assertTrue(kwargs["check"])
                self.checked = True
            if "--import" in args:
                self.assertTrue(self.checked)
            return self.run_tool(args, **kwargs)

        mok.subprocess.run.side_effect = tool

    def test_single_action_builds_verifies_imports_and_receipts(self):
        self.fresh()
        self.assertEqual(mok.main(["--setup"]), 0)
        self.assertTrue(self.built and self.checked)
        self.assertEqual(self.fw.events, [("boot", 2)])
        self.assertEqual(len(self.imported), 1)
        self.assertEqual(wmi.RECEIPT.read_text(), wmi.pending_marker(self.root))
        self.assertNotEqual(mok.main(["--setup"]), 0)
        self.assertEqual(len(self.imported), 1)
        wmi.loaded.assert_not_called()
        launcher.menu.execute.assert_not_called()

    def test_one_sudo_for_first_setup(self):
        self.fresh()
        mok.os.geteuid.return_value = 1000
        mok.subprocess.run.side_effect = None
        mok.subprocess.run.return_value.returncode = 0
        with patch("builtins.input", return_value=""):
            self.assertEqual(mok.main(["--setup-terminal"]), 0)
        mok.subprocess.run.assert_called_once_with(
            ["/usr/bin/sudo", "--", *mok.PYTHON, str(mok.APP), "--setup"], cwd="/")

    def test_setup_abort_before_or_after_build(self):
        for fail in ("sign_once.py", "verify.py"):
            with self.subTest(fail=fail):
                self.fresh()
                real = mok.subprocess.run.side_effect
                def fail_tool(args, **kwargs):
                    if args[-1].endswith(fail):
                        raise mok.subprocess.CalledProcessError(1, args)
                    return real(args, **kwargs)
                mok.subprocess.run.side_effect = fail_tool
                self.assertEqual(mok.main(["--setup"]), 2)
                self.assertEqual(self.built, fail == "verify.py")
                self.assertFalse(self.imported or wmi.RECEIPT.exists())

    def test_pending_during_build_blocks_import(self):
        self.fresh()
        original = mok.subprocess.run.side_effect
        def race(args, **kwargs):
            response = original(args, **kwargs)
            if self.built:
                self.listed = "another request"
            return response
        mok.subprocess.run.side_effect = race
        self.assertEqual(mok.main(["--setup"]), 2)
        self.assertTrue(self.built)
        self.assertFalse(self.imported)

    def test_resume_after_interruption_uses_existing_key(self):
        self.fresh()
        original = mok.subprocess.run.side_effect
        def cancel(args, **kwargs):
            if "--import" in args:
                return Mock(returncode=1)
            return original(args, **kwargs)
        mok.subprocess.run.side_effect = cancel
        self.assertEqual(mok.main(["--setup"]), 2)
        self.assertTrue(self.checked)
        self.assertFalse(wmi.RECEIPT.exists())
        self.assertFalse(self.fw.events)
        mok.subprocess.run.side_effect = original
        self.assertEqual(mok.main(["--submit"]), 0)
        self.assertEqual(len(self.imported), 1)

    def test_setup_rejects_changed_state_and_missing_headers(self):
        self.assertEqual(mok.main(["--setup"]), 2)
        mok.subprocess.run.assert_not_called()
        self.fresh()
        with patch.object(Path, "is_file", return_value=False):
            self.assertEqual(mok.main(["--setup"]), 2)
        self.assertFalse(self.built or self.imported)
        self.assertIn("linux-headers", self.errors.getvalue())

    def test_setup_does_not_import_a_replaced_certificate(self):
        self.fresh()
        with patch.object(mok, "check_install", side_effect=[self.der, b"replaced"]):
            self.assertEqual(mok.main(["--setup"]), 2)
        self.assertTrue(self.checked)
        self.assertFalse(self.imported)

    def test_setup_lock_covers_submission(self):
        self.fresh()
        with mok.APP.open("rb") as lock:
            mok.fcntl.flock(lock, mok.fcntl.LOCK_EX | mok.fcntl.LOCK_NB)
            self.assertEqual(mok.main(["--setup"]), 2)
        self.assertFalse(self.built or self.imported)
        self.assertIn("MOK", self.errors.getvalue())

    def output(self):
        return "\n".join(str(c.args[0]) for c in mok.sys.stdout.write.call_args_list if c.args)

    def test_mok_uses_current_shim_after_verification_only(self):
        self.fw.values["BootCurrent"] = b"\x1a\x00"
        self.fw.values["BootOrder"] = self.order + b"\x1a\x00"
        self.fw.values["Boot001A"] = record(PART_B, r"\EFI\custom\SHIMX64.EFI", G, label="Linux B")
        before = self.fw.values.copy()
        def queue(index):
            self.assertEqual(self.listed.strip(), mok.expected(self.der))
            self.assertTrue(self.auth.exists())
            self.assertNotIn("已提交并核对完整公钥" if CHINESE else "Public key submitted and verified", self.output())
            Firmware.next(self.fw, index)
        self.fw.next = queue
        mok.submit()
        self.assertEqual(self.fw.values, dict(before, BootNext=b"\x1a\x00"))
        self.assertIn("Boot001A", self.output())
        launcher.menu.power.assert_not_called()
        launcher.core.switch.assert_not_called()
        wmi.loaded.assert_not_called()

    def test_existing_same_linux_request_is_reused(self):
        self.fw.values["BootNext"] = b"\x02\x00"
        mok.submit()
        self.assertFalse(self.fw.events)
        self.assertIn("Boot0002", self.output())

    def assert_manual(self):
        self.assertEqual(len(self.imported), 1)
        self.assertTrue(wmi.RECEIPT.is_file())
        self.assertIn("手动选择" if CHINESE else "manually select", self.output())

    def test_other_boot_is_never_overwritten(self):
        self.fw.values["BootNext"] = b"\x01\x00"
        mok.submit()
        self.assert_manual()
        self.assertFalse(self.fw.events)
        self.assertEqual(self.fw.values["BootNext"], b"\x01\x00")

    def test_no_guess_if_current_missing(self):
        del self.fw.values["BootCurrent"]
        mok.submit()
        self.assert_manual()
        self.assertFalse(self.fw.events)

    def test_no_guess_from_linux_label(self):
        self.fw.values["Boot0002"] = record(PART_B, r"\EFI\Microsoft\Boot\bootmgfw.efi", G, label="Ubuntu")
        mok.submit()
        self.assert_manual()
        self.assertFalse(self.fw.events)

    def test_disk_removed_while_typing_password(self):
        def removed(marker):
            launcher.menu.partitions.return_value = []
        with patch.object(mok, "publish", side_effect=removed):
            mok.submit()
        self.assertFalse(self.fw.events)
        self.assertIn("手动选择" if CHINESE else "manually select", self.output())

    def test_record_replaced_during_import(self):
        def run(args, **kwargs):
            result = self.run_tool(args, **kwargs)
            if "--import" in args:
                self.fw.values["Boot0002"] = record(PART_B, r"\EFI\other\shim.efi", G)
            return result
        mok.subprocess.run.side_effect = run
        mok.submit()
        self.assert_manual()
        self.assertFalse(self.fw.events)

    def test_competing_boot_during_readback_survives(self):
        def replace(index):
            self.fw.values["BootNext"] = b"\x01\x00"
        self.fw.next = replace
        mok.submit()
        self.assert_manual()
        self.assertEqual(self.fw.values.get("BootNext"), b"\x01\x00")

    def test_only_roll_back_our_completed_write(self):
        def changed(index):
            Firmware.next(self.fw, index)
            self.fw.values["BootOrder"] = self.order[::-1]
        self.fw.next = changed
        mok.submit()
        self.assert_manual()
        self.assertEqual(self.fw.events, [("boot", 2)])
        self.assertNotIn("BootNext", self.fw.values)
        self.assertEqual(self.fw.values["BootOrder"], self.order[::-1])

    def test_failed_write_does_not_delete_identical_competitor(self):
        def rejected(index):
            self.fw.values["BootNext"] = b"\x02\x00"
            raise OSError("rejected")
        self.fw.next = rejected
        mok.submit()
        self.assert_manual()
        self.assertEqual(self.fw.values.get("BootNext"), b"\x02\x00")

    def test_resume_consent_describes_one_time_boot(self):
        mok.os.geteuid.return_value = 1000
        self.p(launcher, "LINUX_APP", str(Path(launcher.__file__).resolve()))
        self.p(launcher, "zenity", Mock(return_value=False))
        for zh in (False, True):
            with patch.object(language, "CHINESE", zh):
                launcher.linux_enroll()
            text = launcher.zenity.call_args.args[0]
            self.assertIn("下次启动" if zh else "next boot", text)
            self.assertIn("Linux", text)
        mok.subprocess.run.assert_not_called()

    def test_boot_write_fails_if_request_replaced(self):
        publish = mok.publish
        def replace(marker):
            publish(marker)
            self.var.write_bytes(b"changed")
        with patch.object(mok, "publish", side_effect=replace):
            mok.submit()
        self.assert_manual()
        self.assertFalse(self.fw.events)

    def test_no_boot_on_unverified_key(self):
        self.payload = b"wrong key"
        with self.assertRaises(ValueError):
            mok.submit()
        self.assertEqual(self.fw.events, [])
        self.assertNotIn("BootNext", self.fw.values)

    def test_busy_switch_does_not_break_enrollment(self):
        with (mok.HERE / "launcher.py").open("rb") as lock:
            mok.fcntl.flock(lock, mok.fcntl.LOCK_EX | mok.fcntl.LOCK_NB)
            mok.submit()
        self.assert_manual()
        self.assertFalse(self.fw.events)

    def test_terminal_never_handles_password(self):
        mok.os.geteuid.return_value = 1000
        mok.subprocess.run.side_effect = None
        mok.terminal()
        mok.subprocess.run.assert_called_once_with(
            ["/usr/bin/sudo", "--", *mok.PYTHON, str(mok.APP), "--submit"], cwd="/")


if __name__ == "__main__":
    unittest.main()
