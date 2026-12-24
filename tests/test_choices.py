"""End-to-end coverage with in-memory firmware, GPU and power controls."""
from __future__ import annotations

import contextlib
import tempfile
import struct
import base64
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(Path(__file__).resolve().parent), str(ROOT), str(ROOT / "linux")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from ui_language import CHINESE
import switch as core
import bootmenu as bm
import px13_wmi as wmi
import picker
from test_switch import Memory, Firmware, FakeAsus, PARTS, record, PART_A, PART_B, WIN_G, G

OPTIONS = """0: Minimum (512 MB)
1:  (1 GB)
2:  (2 GB)
3:  (4 GB)
4:  (8 GB)
5:  (16 GB)
6: Medium (32 GB)
7: High (64 GB)"""
VALUES = [512, 1024, 2048, 4096, 8192, 16384, 32768, 65536]


class Amd(Memory):
    device = Path("/fake/card1")
    knob = "/fake/uma/carveout"

    def __init__(self):
        super().__init__(0)
        self.table = core.size_table(OPTIONS)

    def probe(self):
        return self.v, self.table.copy()

    def active_bytes(self):
        return 512 * 2**20


def extra(label="FreeBSD"):
    nodes = b"\x03\x0b\x06\x00\x01\x02\x7f\xff\x04\x00"
    return struct.pack("<IH", 1, len(nodes)) + (label+"\0").encode("utf-16le") + nodes


class ChoiceTests(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.mock = lambda *args, **kw: stack.enter_context(patch.object(*args, **kw))
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.path = self.root / "new/prefs.json"
        self.gpu = Amd()
        self.fw = Firmware()
        self.fw.values.update({"BootOrder": struct.pack("<4H", 1, 2, 5, 10), "Boot0005": record(),
                               "Boot000A": extra()})
        self.before = self.fw.values.copy()
        self.mock(sys, "platform", "linux")
        self.mock(core, "LinuxMemory", return_value=self.gpu)
        self.mock(core, "LinuxFirmware", return_value=self.fw)
        self.mock(core, "WinFirmware", return_value=self.fw)
        self.mock(core, "read_text", return_value="0x9999")
        self.mock(core.time, "sleep")
        self.state = self.mock(wmi, "capability", return_value=wmi.Capability(False, False, "unsupported"))
        self.mock(wmi, "loaded", side_effect=AssertionError("No real WMI"))
        self.media = self.mock(bm, "partitions", return_value=PARTS)
        self.power = self.mock(bm, "power")
        self.mock(core.subprocess, "run", side_effect=AssertionError("No real process"))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        stack.enter_context(contextlib.redirect_stderr(io.StringIO()))

    def menu(self):
        return bm.scan()[0]

    def prefs(self):
        return bm.Preferences(self.menu(), self.path)

    def test_detect_duplicates_and_third_party(self):
        entries = self.menu().rows
        self.assertEqual([r.plan.index for r in entries], [1, 2, 5, 10])
        self.assertNotEqual(entries[0].key, entries[2].key)
        self.assertNotEqual(entries[0].title, entries[2].title)
        self.assertIn("FreeBSD", entries[3].title)
        self.assertIn("当前" if CHINESE else "Current", entries[1].title)

    def test_first_run_targets_current_without_changing_memory(self):
        prefs = self.prefs()
        self.assertEqual(prefs.default, 1)
        req = prefs.choose(prefs.default, *prefs.options[prefs.default])
        bm.execute(req)
        self.assertEqual(core.bootnext(self.fw), 2)
        self.assertEqual(self.fw.get("BootOrder"), self.before["BootOrder"])
        self.assertFalse(self.gpu.events)
        self.power.assert_called_once_with(False)

    def test_missing_current_does_not_pick_first(self):
        self.fw.values.pop("BootCurrent")
        self.assertIsNone(self.prefs().default)

    def test_active_current_outside_order(self):
        self.fw.values["BootCurrent"] = b"\x33\0"
        self.fw.values["Boot0033"] = extra("Other")
        self.assertEqual(self.prefs().default, 4)
        bm.execute(self.menu().request(51, 0, False))
        self.assertEqual(core.bootnext(self.fw), 51)

    def test_disconnected_ignored(self):
        self.media.return_value = PARTS[:1]
        self.assertEqual([r.plan.index for r in self.menu().rows], [1, 5, 10])

    def test_inactive_corrupt_missing_filtered(self):
        self.fw.values["Boot0001"] = record(active=0)
        self.fw.values["Boot0005"] = b"bad"
        del self.fw.values["Boot000A"]
        self.assertEqual([r.plan.index for r in self.menu().rows], [2])

    def test_no_active_entry(self):
        self.fw.values["BootOrder"] = b"\x55\0"
        self.fw.values.pop("BootCurrent")
        with self.assertRaises(core.Stop):
            self.menu()
        self.power.assert_not_called()

    def test_linux_every_supported_size_and_power(self):
        for size in VALUES:
            for off in [True, False]:
                self.fw.values = self.before.copy()
                self.gpu.v = 0
                bm.execute(self.menu().request(10, size, off))
                self.assertEqual(core.bootnext(self.fw), 10)
                self.assertEqual(self.gpu.v, VALUES.index(size))
                self.power.assert_called_with(off)

    def test_more_than_96_and_different_table(self):
        self.gpu.table = {0:512, 20:131072, 2:2048, 4:2048}
        self.assertEqual(self.menu().memory.values, (0, 512, 131072))
        bm.execute(self.menu().request(5, 131072, False))
        self.assertEqual(self.gpu.events, [20])

    def test_no_memory_driver(self):
        core.LinuxMemory.side_effect = core.Stop("missing")
        self.assertEqual(self.menu().memory.values, (0,))
        with self.assertRaises(core.Stop):
            self.menu().request(1, 512, False)
        bm.execute(self.menu().request(5, 0, True))
        self.assertEqual(core.bootnext(self.fw), 5)
        self.power.assert_called_once_with(True)

    def test_wmi_uses_capability_instead_of_gpu_model(self):
        self.state.return_value = wmi.Capability(True, True, "ready")
        self.assertIn(98304, self.menu().memory.values)
        self.assertTrue(self.menu().memory.via_wmi(98304))
        self.assertFalse(self.menu().memory.via_wmi(8192))

    def test_wmi_preview_with_other_amd_table(self):
        self.state.return_value = wmi.Capability(True, True, "ready")
        core.read_text.return_value = "0x1586"
        self.gpu.table = {0: 24576, 1: 49152}
        self.assertTrue(self.menu().memory.via_wmi(98304))
        self.gpu.active_bytes = lambda: 96 * 2**30
        self.assertIn(49152, self.menu().memory.choices)

    def test_no_guessed_capacity(self):
        with self.assertRaises(core.Stop):
            self.menu().request(1, 98304, False)
        self.assertFalse(self.fw.events)
        self.power.assert_not_called()

    def test_selection_round_trip(self):
        req = self.menu().request(10, 32768, True)
        self.assertEqual(bm.Request.decode(req.args()), req)
        for args in [[], ["000A", "512", "keep", req.stamp], ["12345", "512", "reboot", req.stamp],
                     ["000A", "-1", "reboot", req.stamp], ["000A", "0", "poweroff", "x"*64]]:
            with self.assertRaises(core.Stop):
                bm.Request.decode(args)

    def test_efi_record_replaced(self):
        req = self.menu().request(5, 65536, False)
        self.fw.values["Boot0005"] += b"changed"
        with self.assertRaises(core.Stop):
            bm.execute(req)
        self.assertFalse(self.fw.events)
        self.power.assert_not_called()

    def test_changed_order(self):
        req = self.menu().request(1, 0, False)
        self.fw.values["BootOrder"] = b"\1\0\2\0"
        with self.assertRaises(core.Stop):
            bm.execute(req)
        self.assertFalse(self.fw.events)

    def test_disconnected_during_auth(self):
        req = self.menu().request(2, 16384, True)
        self.media.return_value = PARTS[:1]
        with self.assertRaises(core.Stop):
            bm.execute(req)
        self.assertFalse(self.fw.events)
        self.power.assert_not_called()

    def test_disconnected_before_power(self):
        req = self.menu().request(2, 16384, True)
        self.media.side_effect = [PARTS, PARTS, PARTS[:1]]
        with self.assertRaises(core.Stop):
            bm.execute(req)
        self.assertEqual(self.fw.values, self.before)
        self.assertEqual(self.gpu.v, 0)
        self.power.assert_not_called()

    def test_stale_capacity(self):
        req = self.menu().request(2, 2048, False)
        self.gpu.v = 1
        with self.assertRaises(core.Stop):
            bm.execute(req)
        self.assertFalse(self.fw.events)

    def test_explicit_current_capacity_changed(self):
        req = self.menu().request(2, 512, False)
        with self.assertRaises(core.Stop):
            bm.execute(req, before_power=lambda: setattr(self.gpu, "v", 3))
        self.assertEqual(self.gpu.v, 3)
        self.assertFalse(self.gpu.events)
        self.assertEqual(self.fw.values, self.before)
        self.power.assert_not_called()

    def test_explicit_current_capacity_lost_interface(self):
        req = self.menu().request(2, 512, False)
        with self.assertRaises(core.Stop):
            bm.execute(req, before_power=lambda: self.gpu.table.clear())
        self.assertFalse(self.gpu.events)
        self.assertEqual(self.fw.values, self.before)
        self.power.assert_not_called()

    def test_existing_bootnext_never_overwritten(self):
        req = self.menu().request(1, 0, False)
        self.fw.next(12)
        with self.assertRaises(core.Stop):
            bm.execute(req)
        self.assertEqual(core.bootnext(self.fw), 12)
        self.power.assert_not_called()

    def test_other_boot_during_save(self):
        req = self.menu().request(1, 8192, False)
        with self.assertRaises(core.Stop):
            bm.execute(req, before_power=lambda: self.fw.next(2))
        self.power.assert_not_called()
        self.assertEqual(core.bootnext(self.fw), 2)
        self.assertEqual(self.gpu.events, [4, 0])

    def test_partition_removed_during_save(self):
        req = self.menu().request(2, 0, True)
        with self.assertRaises(core.Stop):
            bm.execute(req, before_power=lambda: setattr(self.media, "return_value", PARTS[:1]))
        self.power.assert_not_called()
        self.assertEqual(self.fw.values, self.before)
        self.assertFalse(self.gpu.events)

    def test_other_vram_during_save(self):
        req = self.menu().request(1, 8192, True)
        with self.assertRaises(core.Stop):
            bm.execute(req, before_power=lambda: setattr(self.gpu, "v", 3))
        self.power.assert_not_called()
        self.assertEqual(self.fw.values, self.before)
        self.assertEqual(self.gpu.events, [4])
        self.assertEqual(self.gpu.v, 3)

    def test_failed_poweroff(self):
        self.power.side_effect = OSError("power failed")
        with self.assertRaises(core.Stop):
            bm.execute(self.menu().request(5, 32768, True))
        self.assertEqual(self.fw.values, self.before)
        self.assertEqual(self.gpu.v, 0)

    def test_per_target_restoration(self):
        p = self.prefs()
        p.remember(p.choose(0, 8, True))
        p.remember(p.choose(1, 1, False))
        p.remember(p.choose(3, 3, True))
        p = self.prefs()
        self.assertEqual(p.default, 3)
        self.assertEqual(p.options, [(8, True), (1, False), (0, False), (3, True)])
        self.fw.values["BootCurrent"] = b"\1\0"
        self.assertEqual(self.prefs().default, 0)

    def test_config_reordered(self):
        p = self.prefs()
        p.remember(p.choose(0, 5, True))
        self.fw.values["BootOrder"] = b"\2\0\1\0"
        self.assertEqual(self.prefs().default, 1)
        self.assertEqual(self.prefs().options, [(0, False), (5, True)])

    def test_no_stale_record_reuse(self):
        p = self.prefs()
        p.remember(p.choose(0, 8, True))
        self.fw.values["Boot0001"] += b"new"
        self.assertEqual(self.prefs().default, 1)
        self.assertEqual(self.prefs().options[0], (0, False))

    def test_unavailable_saved_size(self):
        p = self.prefs()
        p.remember(p.choose(0, 8, True))
        self.gpu.table.pop(7)
        self.assertEqual(self.prefs().options[0], (0, True))

    def test_corrupt_settings(self):
        self.path.parent.mkdir()
        for text in ["no json", "[]", '{"version":1,"last":{},"profiles":42}']:
            self.path.write_text(text)
            self.assertEqual(self.prefs().default, 1)
            self.assertEqual(self.prefs().options[0], (0, False))

    def test_cli_read_only(self):
        for opts, rc in [([], 0), (["--boot", "000A", "--target-mib", "65536"], 0),
                         (["--apply"], 2), (["--boot", "0001", "--target-mib", "73"], 2)]:
            with patch.object(sys, "argv", ["switch.py", *opts]):
                self.assertEqual(bm.cli(), rc)
        self.power.assert_not_called()
        self.assertFalse(self.fw.events)

    def test_cli_explicit_apply(self):
        with patch.object(sys, "argv", ["switch.py", "--boot", "0002", "--apply", "--poweroff"]):
            self.assertEqual(bm.cli(), 0)
        self.assertEqual(core.bootnext(self.fw), 2)
        self.power.assert_called_once_with(True)

    def test_windows_no_supported_acpi(self):
        self.mock(sys, "platform", "win32")
        self.mock(core, "AsusMemory", side_effect=OSError())
        bm.execute(self.menu().request(10, 0, False))
        self.assertEqual(core.bootnext(self.fw), 10)
        self.power.assert_called_once_with(False)

    def test_windows_any_destination(self):
        self.mock(sys, "platform", "win32")
        for destination in [1, 2, 5, 10]:
            self.fw.values = self.before.copy()
            mem = FakeAsus()
            with patch.object(core, "winapi", side_effect=AssertionError), \
                    patch.object(bm, "detect_memory", return_value=(bm.Memory(98304, (512, 98304), "atk"), mem)):
                bm.execute(self.menu().request(destination, 512, True), allow_pending=True)
            self.assertEqual(core.bootnext(self.fw), destination)
            self.assertEqual(mem.events, [1])

    def test_ps_data_is_not_executable(self):
        self.fw.values["Boot000A"] = extra("bad';& $evil(cmd)\u202e\n")
        with patch.object(core, "powershell", return_value={"entry":3, "size":1, "off":True}) as ps:
            req = picker.windows(self.prefs())
            self.assertEqual(req, self.menu().request(10, 512, True))
            self.assertNotIn("$evil", ps.call_args.args[0])
            data = json.loads(base64.b64decode(ps.call_args.kwargs["data"]))
            self.assertIn("$evil", data["entries"][3]["title"])
            self.assertNotIn("\u202e", data["entries"][3]["title"])
            self.assertEqual(data["default"], 1)
            self.assertEqual(len(data["sizes"]), 9)

    def test_windows_picker_validation(self):
        for a in (False, {}, {"entry":True,"size":0,"off":False}, {"entry":0,"size":1,"off":0},
                  {"entry":0,"size":10,"off":True}, {"entry":4,"size":0,"off":True}):
            with patch.object(core, "powershell", return_value=a), self.assertRaises(core.Stop):
                picker.windows(self.prefs())
        with patch.object(core, "powershell", return_value=None):
            self.assertIsNone(picker.windows(self.prefs()))

    def test_disk_geometry(self):
        disk = {"sector":4096, "parts":[dict(guid="{"+PART_A+"}", n=1, start=4096, size=8192)]}
        with patch.object(sys, "platform", "win32"), patch.object(core, "powershell", return_value={"disks":[disk]}):
            self.assertEqual(list(read_partitions()), [(PART_A,1,1,2)])
        part = {"log-sec":4096, "partuuid":PART_B, "type":"part", "partn":2, "start":8, "size":8192}
        with patch.object(core.subprocess, "check_output", return_value=json.dumps({"blockdevices":[part]})):
            self.assertEqual(list(read_partitions()), [(PART_B,2,1,2)])


read_partitions = bm.partitions

if __name__ == "__main__":
    unittest.main()
