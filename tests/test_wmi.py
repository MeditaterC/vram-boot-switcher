"""Simulated Linux worker, no real module, graphics, EFI or power operations."""
from contextlib import ExitStack, contextmanager, redirect_stdout, redirect_stderr
import hashlib
import json
import io
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(Path(__file__).resolve().parent), str(ROOT), str(ROOT / "linux")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from ui_language import CHINESE
import build_ubuntu as deb
import bootmenu as bm
import picker
import px13_wmi as wmi
import switch as core
from test_choices import Amd, VALUES
from test_switch import Firmware, PARTS


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(redirect_stdout(io.StringIO()))
        self.stack.enter_context(redirect_stderr(io.StringIO()))
        self.gpu = Amd()
        self.fw = Firmware()
        self.fw.dir = Path("/fake/firmware")
        self.before = self.fw.values.copy()
        self.active = self.start = 512
        self.events = []
        self.deferred = False
        self.options = {k:k for k in wmi.SIZES}

        @contextmanager
        def loaded():
            self.events.append("load")
            try:
                yield
            finally:
                self.events.append("unload")

        self.patch(sys, "platform", new="linux")
        self.patch(core, "read_text", return_value="0x1586")
        self.patch(core, "find_amd", return_value=Path("/fake/gpu"))
        self.patch(bm, "partitions", return_value=PARTS)
        self.patch(core, "LinuxMemory", return_value=self.gpu)
        self.firmware = self.patch(core, "LinuxFirmware", return_value=self.fw)
        self.patch(core, "binary", return_value="/fake/systemctl")
        self.patch(core.os, "geteuid", return_value=0)
        self.patch(core.os, "access", return_value=True)
        self.patch(Path, "is_block_device", return_value=True)
        self.patch(Path, "is_file", return_value=True)
        self.patch(core.time, "sleep")
        self.power = self.patch(core.subprocess, "run")
        self.state = self.patch(wmi, "capability", return_value=wmi.Capability(True, True, "已登记"))
        self.patch(wmi, "kmod", side_effect=AssertionError("real module access"))
        self.load = self.patch(wmi, "loaded", side_effect=loaded)
        self.read = self.patch(wmi, "read_status", side_effect=lambda:(self.active, self.options.copy()))
        self.send = self.patch(wmi, "send", side_effect=self.write)

    def patch(self, obj, key, **opts):
        return self.stack.enter_context(patch.object(obj, key, **opts))

    def write(self, message):
        self.events.append(message)
        if message == "restore":
            self.active = self.start
            return
        old, goal = map(int, message.split())
        self.assertEqual(old, self.active)
        if not self.deferred:
            self.active = goal

    def no_change(self):
        self.power.assert_not_called()
        self.assertEqual(self.before, self.fw.values)
        self.assertFalse(self.gpu.events)
        self.send.assert_not_called()

    def run_ui(self, target=98304, off=False, index=1, pending=True, save=None):
        request = bm.scan()[0].request(index, target, off)
        bm.execute(request, allow_pending=pending, before_power=save)
        return True

    def test_default_and_preview_do_not_load(self):
        for ready in (False, True):
            self.state.return_value = wmi.Capability(True, ready, "证书状态")
            menu = bm.scan()[0]
            self.assertEqual(menu.memory.choices, tuple(VALUES + [98304]))
            self.assertEqual(menu.memory.allowed(98304), ready)
            with patch.object(sys, "argv", ["switch.py"]):
                self.assertEqual(core.main(), 0)
            self.load.assert_not_called()
            self.read.assert_not_called()
            self.no_change()

    def test_reboot_to_windows(self):
        self.assertTrue(self.run_ui())
        self.assertEqual(self.events, ["load", "512 98304", "unload"])
        self.assertEqual(self.active, 98304)
        self.assertEqual(core.bootnext(self.fw), 1)
        self.assertEqual(self.fw.values["BootOrder"], self.before["BootOrder"])
        self.assertFalse(self.gpu.events)
        self.power.assert_called_once_with(["/fake/systemctl", "reboot"], check=True)

    def test_poweroff_current_entry(self):
        self.deferred = True
        self.assertTrue(self.run_ui(off=True, index=2))
        self.assertEqual(self.events, ["load", "512 98304", "unload"])
        self.assertEqual(core.bootnext(self.fw), 2)
        self.power.assert_called_once_with(["/fake/systemctl", "poweroff"], check=True)

    def test_pending_wmi_boot_changed_during_save(self):
        self.deferred = True
        with self.assertRaises(core.Stop):
            self.run_ui(save=lambda: self.fw.next(2))
        self.power.assert_not_called()
        self.assertEqual(core.bootnext(self.fw), 2)
        self.assertEqual(self.events, ["load", "512 98304", "restore", "unload"])

    def test_cancel_before_auth(self):
        with patch.object(picker, "linux", return_value=None):
            self.assertIsNone(picker.linux(bm.Preferences(bm.scan()[0])))
        self.no_change()

    def test_module_denied_before_bootnext(self):
        self.load.side_effect = ValueError("MOK")
        with self.assertRaisesRegex(ValueError, "MOK"):
            self.run_ui()
        self.no_change()

    def test_inconsistent_active(self):
        self.active = 1024
        with self.assertRaisesRegex(core.Stop, "当前容量不同" if CHINESE else "disagree on the current size"):
            self.run_ui()
        self.no_change()
        self.assertEqual(self.events, ["load", "unload"])

    def test_changed_before_commit(self):
        self.read.side_effect = [(512, self.options), (1024, self.options)]
        with self.assertRaisesRegex(core.Stop, "其他程序更改" if CHINESE else "Another program changed"):
            self.run_ui()
        self.no_change()

    def test_refusal_never_issues_another_write(self):
        self.send.side_effect = ValueError("stale")
        with self.assertRaisesRegex(core.Stop, "stale"):
            self.run_ui()
        self.send.assert_called_once_with("512 98304")
        self.assertEqual(self.fw.values, self.before)
        self.power.assert_not_called()

    def test_rollback_after_power_failure(self):
        self.power.side_effect = OSError("power request rejected")
        with self.assertRaisesRegex(core.Stop, "power request rejected"):
            self.run_ui(off=True)
        self.assertEqual(self.events, ["load", "512 98304", "restore", "unload"])
        self.assertEqual(self.active, 512)
        self.assertEqual(self.fw.values, self.before)

    def test_deferred_requires_consent(self):
        self.deferred = True
        with self.assertRaisesRegex(core.Stop, "仍读到" if CHINESE else "still reads"):
            self.run_ui(pending=False)
        self.assertEqual(self.events, ["load", "512 98304", "restore", "unload"])
        self.power.assert_not_called()
        self.assertEqual(self.fw.values, self.before)

    def test_explicit_pending(self):
        self.deferred = True
        self.assertTrue(self.run_ui())
        self.assertEqual(self.events, ["load", "512 98304", "unload"])
        self.power.assert_called_once()

    def test_unrelated_value_after_accepted(self):
        def third_value(command):
            self.active = 32768
        self.send.side_effect = third_value
        with self.assertRaisesRegex(core.Stop, "意外" if CHINESE else "Unexpected"):
            self.run_ui()
        self.send.assert_called_once()
        self.power.assert_not_called()
        self.assertEqual(self.fw.values, self.before)

    def test_no_op_on_96(self):
        self.gpu.active_bytes = lambda:98304 * 2**20
        self.start = self.active = 98304
        self.assertTrue(self.run_ui())
        self.send.assert_not_called()
        self.power.assert_called_once()

    def test_96_unsupported_current_index(self):
        self.gpu.active_bytes = lambda:98304 * 2**20
        self.gpu.v = 99
        self.start = self.active = 98304
        self.assertEqual(bm.scan()[0].memory.current, 98304)
        self.assertTrue(self.run_ui(target=512))
        self.assertEqual(self.events, ["load", "98304 512", "unload"])
        self.assertFalse(self.gpu.events)

    def test_reverse_when_amd_hides_carveout(self):
        self.gpu.active_bytes = lambda:98304 * 2**20
        self.gpu.probe = Mock(side_effect=FileNotFoundError("no AMD control"))
        self.start = self.active = 98304
        self.assertEqual(bm.scan()[0].memory.choices, wmi.SIZES)
        self.assertTrue(self.run_ui(target=65536))
        self.assertEqual(self.events, ["load", "98304 65536", "unload"])

    def test_untrusted_96_cannot_fall_back_to_amd(self):
        self.state.return_value = wmi.Capability(False, False, "missing ATK")
        self.gpu.active_bytes = lambda:98304 * 2**20
        with self.assertRaisesRegex(core.Stop, "显存档位不可用" if CHINESE else "VRAM size is unavailable"):
            self.run_ui(target=512)
        self.no_change()

    def test_existing_bootnext_stays_intact(self):
        self.fw.next(11)
        self.before = self.fw.values.copy()
        with self.assertRaisesRegex(core.Stop, "一次性启动计划" if CHINESE else "one-time boot"):
            self.run_ui()
        self.assertEqual(self.events, [])
        self.no_change()

    def test_amd_native_96_stays_native(self):
        self.gpu.table[10] = 98304
        self.assertIsNone(bm.scan()[0].memory.wmi)
        self.assertTrue(self.run_ui())
        self.assertEqual(self.gpu.events, [10])
        self.load.assert_not_called()
        self.send.assert_not_called()

    def test_only_check_mode(self):
        for flag in ("--apply", "--allow-pending", "--poweroff", "--boot=0002", "--status", "--target-mib=98304"):
            with patch.object(sys, "argv", ["switch.py","--check-wmi",flag]):
                self.assertEqual(core.main(), 2)
        self.load.assert_not_called()
        with patch.object(sys, "argv", ["switch.py","--check-wmi"]):
            self.assertEqual(core.main(), 0)
        self.read.assert_called_once()
        self.assertEqual(self.events, ["load", "unload"])
        self.no_change()
        self.firmware.assert_not_called()


def signature_list(der):
    return struct.pack("<16sIII", wmi.X509, 44+len(der), 0, 16+len(der)) + bytes(16) + der


def mock_identity(stack, root):
    """Use a synthetic certificate and module in a temporary directory, never on the host."""
    signed = root / "artifacts"
    signed.mkdir()
    cert = b"mock certificate for EFI list parsing"
    module = b"mock module for digest comparison"
    (signed / "PX13-UMA.der").write_bytes(cert)
    (signed / (wmi.MODULE + ".ko")).write_bytes(module)
    stack.enter_context(patch.object(wmi, "FILES", signed))
    meta = dict(kernel=wmi.KERNEL, source=wmi.identity.source_id(), signer="Synthetic WMI",
                module=hashlib.sha256(module).hexdigest(), certificate=hashlib.sha256(cert).hexdigest(),
                original="1"*64)
    (signed / "release.json").write_text(json.dumps(meta))
    return cert


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.tmp = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.der = mock_identity(self.stack, self.tmp)
        self.real_trust = wmi.trusted_install
        self.stack.enter_context(patch.object(wmi, "trusted_install"))
        self.efi = self.tmp / "firmware/efi/efivars"
        self.efi.mkdir(parents=True)
        self.secure = self.efi / ("SecureBoot-" + wmi.EFI)
        self.secure.write_bytes(bytes(4) + b"\x01")
        (self.efi / ("SetupMode-" + wmi.EFI)).write_bytes(bytes(5))
        self.keys = self.efi / ("MokListRT-" + wmi.SHIM)
        self.keys.write_bytes(bytes(4) + signature_list(self.der))
        self.lockdown = self.tmp / "kernel/security/lockdown"
        self.lockdown.parent.mkdir(parents=True)
        self.lockdown.write_text("none [integrity] confidentiality")
        self.real_check = wmi.check_device
        self.device = self.stack.enter_context(patch.object(wmi, "check_device"))
        self.kernel = self.stack.enter_context(patch.object(wmi.platform, "release", return_value=wmi.KERNEL))
        self.kmod = self.stack.enter_context(patch.object(wmi, "kmod"))
        self.kmod.return_value = Mock(returncode=0, stderr="")
        self.stack.enter_context(patch.object(wmi, "CONTROL", self.tmp / "kernel" / wmi.MODULE))
        self.stack.enter_context(patch.object(wmi, "SYS", self.tmp))

    def test_signature_lists(self):
        other = signature_list(self.der + b"X")
        data = signature_list(self.der)
        self.assertTrue(wmi.enrolled(other + data, self.der))
        self.assertFalse(wmi.enrolled(other, self.der))
        self.assertFalse(wmi.enrolled(data + data, self.der))
        for broken in [bytes(28), data[:-1], data + b"\x00", data[:20]]:
            with self.assertRaises(ValueError):
                wmi.enrolled(broken, self.der)

    def test_certificate_and_guards(self):
        self.assertTrue(wmi.capability(self.tmp).ready)
        self.keys.write_bytes(bytes(4)+signature_list(b"old query"))
        state = wmi.capability(self.tmp)
        self.assertTrue(state.candidate and not state.ready)
        self.assertIn("登记" if CHINESE else "Enroll", state.message)
        (self.efi / ("MokNew-" + wmi.SHIM)).touch()
        self.assertIn("待确认" if CHINESE else "pending", wmi.capability(self.tmp).message)
        self.secure.write_bytes(bytes(5))
        self.assertIn("Secure Boot", wmi.capability(self.tmp).message)
        self.device.side_effect = ValueError("missing ATK")
        self.assertFalse(wmi.capability(self.tmp).candidate)
        self.kmod.assert_not_called()

    def test_only_verified_pending_key_gets_boot_reminder(self):
        self.keys.write_bytes(bytes(4))
        (self.efi / ("MokNew-" + wmi.SHIM)).touch()
        for verified in (False, True):
            with patch.object(wmi, "pending_verified", return_value=verified):
                state = wmi.capability(self.tmp)
            self.assertEqual(getattr(state, "pending_mok", False), verified)
            self.assertFalse(state.ready or state.can_prepare or state.can_enroll)

    def test_bad_artifact(self):
        for name in (wmi.identity.CERT, wmi.identity.NAME, "release.json"):
            path = wmi.FILES / name
            original = path.read_bytes()
            path.write_bytes(b"tampered")
            state = wmi.capability(self.tmp)
            self.assertFalse(state.ready or state.can_enroll or state.can_prepare)
            path.write_bytes(original)
        self.kmod.assert_not_called()

    def test_first_run_and_missing_kernel_build(self):
        with patch.object(wmi, "FILES", self.tmp / "new-slot"):
            state = wmi.capability(self.tmp)
            self.assertTrue(state.can_prepare and state.candidate)
            self.assertFalse(state.ready or state.can_enroll)
            (self.efi / ("MokNew-" + wmi.SHIM)).touch()
            self.assertFalse(wmi.capability(self.tmp).can_prepare)
            self.kmod.assert_not_called()

    def test_manifest_cannot_be_retargeted_to_other_source(self):
        path = wmi.FILES / "release.json"
        meta = json.loads(path.read_bytes())
        meta["source"] = "2"*64
        path.write_text(json.dumps(meta))
        state = wmi.capability(self.tmp)
        self.assertFalse(state.can_enroll or state.ready or state.can_prepare)
        self.kmod.assert_not_called()

    def fixture_interface(self):
        bus = self.tmp / "bus/wmi/devices" / wmi.GUID
        bus.mkdir(parents=True)
        (bus / "object_id").write_text("NB")
        (bus / "instance_count").write_text("1")
        uid = bus.parents[2] / "firmware_node/uid"
        uid.parent.mkdir()
        uid.write_text("ATK")
        self.device.side_effect = self.real_check
        return bus, uid

    def test_atk_interface_without_dmi(self):
        self.fixture_interface()
        self.assertTrue(wmi.capability(self.tmp).ready)
        self.kmod.assert_not_called()

    def test_atk_interface_on_unlisted_hardware(self):
        self.fixture_interface()
        dmi = self.tmp / "class/dmi/id"
        dmi.mkdir(parents=True)
        for key in ("sys_vendor", "board_name", "product_name", "bios_version"):
            (dmi / key).write_text("Example")
        with patch.object(wmi, "FILES", self.tmp / "unprepared"):
            self.assertTrue(wmi.capability(self.tmp).can_prepare)
        self.assertTrue(wmi.capability(self.tmp).ready)
        self.kmod.assert_not_called()

    def test_invalid_atk_never_offers_setup(self):
        bus, uid = self.fixture_interface()
        for field, value in ((uid, "OTHER"), (bus / "object_id", "XX"), (bus / "instance_count", "2")):
            original = field.read_text()
            field.write_text(value)
            state = wmi.capability(self.tmp)
            self.assertFalse(state.candidate or state.ready or state.can_prepare or state.can_enroll)
            field.write_text(original)
        self.kmod.assert_not_called()

    def test_local_slots_are_kernel_specific(self):
        self.assertNotEqual(wmi.identity.slot("kernel-A"), wmi.identity.slot("kernel-B"))
        for invalid in ("", "..", "a/b", "../a", "a b"):
            with self.assertRaises(ValueError):
                wmi.identity.slot(invalid)

    def test_different_kernel_blocks_96(self):
        self.kernel.return_value = "different-kernel"
        state = wmi.capability(self.tmp)
        self.assertTrue(state.candidate)
        self.assertFalse(state.ready or state.can_enroll)
        self.kmod.assert_not_called()

    def test_runtime_file_ownership(self):
        with self.assertRaisesRegex(ValueError, "安装" if CHINESE else "Install"):
            self.real_trust()
        self.kmod.assert_not_called()

    def test_no_module_access_if_untrusted(self):
        with patch.object(wmi.os, "geteuid", return_value=0), \
             patch.object(wmi, "capability", return_value=wmi.Capability(True, False, "未登记")):
            with self.assertRaisesRegex(ValueError, "未登记"):
                with wmi.loaded():
                    self.fail()
        self.kmod.assert_not_called()

    def trust(self):
        self.stack.enter_context(patch.object(wmi.os, "geteuid", return_value=0))
        self.stack.enter_context(patch.object(wmi, "trusted_install"))
        self.stack.enter_context(patch.object(wmi, "capability", return_value=wmi.Capability(True, True, "")))
        self.module = self.tmp / "module" / wmi.MODULE

    def test_foreign_or_failed_load_never_unloads(self):
        self.trust()
        self.kmod.return_value = Mock(returncode=1, stderr="rejected")
        with self.assertRaisesRegex(ValueError, "rejected"):
            with wmi.loaded():
                self.fail()
        self.kmod.assert_called_once()
        self.module.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "已加载" if CHINESE else "already loaded"):
            with wmi.loaded():
                self.fail()
        self.kmod.assert_called_once()

    def emulate_load(self, version):
        self.trust()
        def emulate(cmd, arg):
            if cmd == "/usr/sbin/insmod":
                self.module.mkdir(parents=True)
                (self.module / "version").write_text(version+"\n")
                wmi.CONTROL.mkdir()
                (wmi.CONTROL / "status").touch()
                (wmi.CONTROL / "request").touch()
            else:
                self.assertEqual((cmd, arg), ("/usr/sbin/rmmod", wmi.MODULE))
                self.module.rename(self.tmp/"unloaded")
                wmi.CONTROL.rename(self.tmp/"removed")
            return Mock(returncode=0, stderr="")
        self.kmod.side_effect = emulate

    def test_previous_module_cannot_handle_new_requests(self):
        self.emulate_load("1.2.0")
        with self.assertRaises(ValueError):
            with wmi.loaded():
                pass
        self.assertEqual(self.kmod.call_count, 2)
        self.assertFalse(wmi.CONTROL.exists())

    def test_owned_load_always_unloads_on_exception(self):
        self.emulate_load("1.5.0")
        with self.assertRaisesRegex(ValueError, "stop"):
            with wmi.loaded():
                self.assertTrue(wmi.CONTROL.exists())
                raise ValueError("stop")
        self.assertEqual(self.kmod.call_count, 2)
        self.assertFalse(wmi.CONTROL.exists())

    def test_other_live_table_and_return_size(self):
        wmi.CONTROL.mkdir()
        (wmi.CONTROL / "status").write_text("24576 512 24576 98304\n")
        (wmi.CONTROL / "request").touch()
        try:
            receipt = core.LinuxWmiMemory(24576).select(98304)
        except ValueError as exc:
            self.fail(str(exc))
        self.assertEqual(receipt.sizes, {512:512, 24576:24576, 98304:98304})
        self.assertEqual((wmi.CONTROL / "request").read_bytes(), b"24576 98304\n")

    def test_incomplete_or_inconsistent_table_is_refused(self):
        wmi.CONTROL.mkdir()
        status = wmi.CONTROL / "status"
        for line in ("512 512 1024", "512 512 512 98304", "512 512 770 98304",
                     "512 1024 512 98304", "512 1024 98304", "0 512 98304",
                     "98304 98304", "512 0 512 98304", "512 512 98304 131072"):
            status.write_text(line)
            with self.assertRaises(ValueError):
                wmi.read_status()

    def test_sysfs_mib_protocol(self):
        wmi.CONTROL.mkdir()
        status = wmi.CONTROL / "status"
        table = " ".join(map(str, wmi.SIZES))
        for line in ["", "auto "+table, "1 "+table, "512 "+table+" 98304", "512 "+table[:-6]]:
            status.write_text(line)
            with self.assertRaises(ValueError):
                wmi.read_status()
        status.write_text("512 "+table+"\n")
        (wmi.CONTROL / "request").touch()
        receipt = core.LinuxWmiMemory(512).select(98304)
        self.assertEqual(receipt.requested, 98304)
        self.assertEqual((wmi.CONTROL / "request").read_bytes(), b"512 98304\n")

    def test_package_has_no_install_hooks_or_autoload(self):
        self.assertNotIn(b"postinst", deb.CONTROL)
        self.assertNotIn(b"preinst", deb.CONTROL)
        for path in deb.DATA:
            self.assertTrue(path.startswith(("usr/lib/uma-boot-switch-asus/", "usr/share/")))
            self.assertFalse(path.endswith((".pem", ".key", ".priv", ".service")))
        self.assertFalse(any(path.endswith((".ko", ".der", ".crt", ".json")) for path in deb.DATA))
        self.assertNotIn("wmi/signed", str(deb.DATA))
        self.assertTrue({"wmi/px13_wmi_uma.c", "wmi/identity.py", "wmi/Kbuild", "wmi/px13_uma.h",
                         "wmi/sign_once.py", "wmi/verify.py"} <= set(deb.DATA.values()))
        self.assertIn(b"HN7306EA.314", deb.CONTROL)
        self.assertIn(b"ASUS proprietary WMI", deb.CONTROL)


if __name__ == "__main__":
    unittest.main()
