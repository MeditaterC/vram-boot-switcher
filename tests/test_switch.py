"""Off-device exercise. All boot targets, firmware, GPU state and restart calls are fakes."""
import contextlib
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
import uuid

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(Path(__file__).resolve().parent), str(ROOT), str(ROOT / "linux")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from ui_language import CHINESE
import switch as m
import bootmenu as b

G = (1, 2048, 2201600)
PART_A, PART_B = str(uuid.UUID(int=1)), str(uuid.UUID(int=2))
LOADER_A, LOADER_B = r"\EFI\first\boot.efi", r"\EFI\second\grub.efi"
WIN_G = (1, 2048, 921600)


def record(part=PART_A, path=LOADER_A, geom=WIN_G, active=1, label="Windows Boot Manager"):
    hd = b"\4\1\x2a\0" + struct.pack("<IQQ", *geom) + uuid.UUID(part).bytes_le + b"\2\2"
    fp = (path + "\0").encode("utf-16le")
    nodes = hd + (b"\4\4" + struct.pack("<H", len(fp)+4) + fp if path else b"") + b"\x7f\xff\4\0"
    return struct.pack("<IH", active, len(nodes)) + (label+"\0").encode("utf-16le") + nodes + b"WINDOWS"


PARTS = [(PART_A, *WIN_G), (PART_B, *G)]


class Firmware:
    def __init__(self):
        self.values = {"BootCurrent": b"\2\0", "BootOrder": b"\1\0\2\0", "Boot0001": record(),
                       "Boot0002": record(PART_B, LOADER_B, G, label="ubuntu")}
        self.events = []

    def get(self, key):
        return self.values.get(key)

    def next(self, num):
        self.events.append(("boot", num))
        self.values["BootNext"] = struct.pack("<H", num)

    def clear(self):
        del self.values["BootNext"]


class Memory:
    def __init__(self, old=192):
        self.v = old
        self.events = []

    def current(self):
        return self.v

    def select(self, new):
        self.events.append(new)
        self.v = new


class FakeAsus(m.AsusMemory):
    """Simulate DEVS and DSTS, never open or call the real ACPI device."""
    def __init__(self, reads=(), ack=1):
        self.v = 192
        self.reads = list(reads)
        self.ack = ack
        self.events = []
        self.codes = [1, 2, 4, 8, 16, 32, 64, 128, 192]

    def _request(self, value=None):
        if value is not None:
            self.events.append(value)
            if len(self.events) > 1:
                self.v = value
                self.reads.clear()
                return struct.pack("<i", 1)
            return struct.pack("<i", self.ack) if self.ack is not None else b""
        if self.events and self.reads:
            self.v = self.reads.pop(0)
        return struct.pack("<II9H", 0x3000a, self.v, *self.codes)


class TestSwitch(unittest.TestCase):
    def setUp(self):
        self.fw, self.mem, self.reboot = Firmware(), Memory(), Mock()
        self.before = self.fw.values.copy()
        self.plan = m.Plan(2, self.fw.get("Boot0002"))
        self.output_capture = contextlib.redirect_stdout(io.StringIO())
        self.output_capture.__enter__()
        self.addCleanup(self.output_capture.__exit__, None, None, None)

    def run_switch(self, plan=None):
        m.switch(self.fw, self.mem, plan or self.plan, 192, 1, self.reboot)

    def test_asus_realistic_table(self):
        buf = struct.pack("<II9H", 0x3000a, 192, 1, 2, 4, 8, 16, 32, 64, 128, 192)
        cur, table = m.parse_asus(buf)
        self.assertEqual(table[cur], 98304)
        self.assertEqual(m.memory_goal(cur, table, 512), 1)
        for bad in [buf[:14], bytes(64), b""]:
            with self.assertRaises(m.Stop):
                m.parse_asus(bad)

    def test_kernel_indices_are_not_windows_codes(self):
        sizes = m.size_table("2: Minimum (512 MB)\n8: Medium (16 GB)\n13: Max (96 GB)\n")
        self.assertEqual(m.memory_goal(2, sizes, 98304), 13)
        for bad in [{2:512, 7:65536}, {2:512, 8:98304, 9:98304}, {}]:
            with self.assertRaises(m.Stop):
                m.memory_goal(2, bad, 98304)

    def test_media_checks(self):
        item = b.parse_entry(self.plan.record)
        self.assertTrue(b.online(item, PARTS))
        for parts in [[], PARTS[:1], PARTS * 2, [(PART_B, 2, 3, 4)]]:
            self.assertFalse(b.online(item, parts))

    def test_load_option(self):
        entry = b.parse_entry(self.plan.record)
        self.assertEqual((entry.part, entry.loader), (PART_B, LOADER_B))
        for invalid in [record(active=0), record(active=0x101), b"", record()[:40], record()[:5],
                        record(geom=(0, 0, 0)), record(path="bad\0EFI"), record(part=str(uuid.UUID(int=0))),
                        record().replace(b"\x7f\xff\x04\x00", b"\x7f\xff\x03\x00"), None]:
            self.assertIsNone(b.parse_entry(invalid))

    def test_both_directions(self):
        self.run_switch()
        self.assertEqual((self.mem.v, m.bootnext(self.fw)), (1, 2))
        self.assertEqual(self.fw.get("BootOrder"), self.before["BootOrder"])
        self.reboot.assert_called_once_with()
        self.fw.clear()
        mem = Memory(2)
        m.switch(self.fw, mem, m.Plan(1, self.fw.get("Boot0001")), 2, 13, self.reboot)
        self.assertEqual((mem.v, m.bootnext(self.fw)), (13, 1))
        self.assertEqual(self.reboot.call_count, 2)

    def test_already_set(self):
        self.mem.v = 1
        m.switch(self.fw,self.mem,self.plan,1,1,self.reboot)
        self.assertEqual(self.mem.events, [])
        self.reboot.assert_called_once()

    def test_mismatched_target(self):
        old = self.fw.values.pop("Boot0002")
        self.fw.values["Boot7306"] = old
        with self.assertRaises(m.Stop):
            self.run_switch(m.Plan(0x7306, old))
        self.reboot.assert_not_called()

    def test_pending_next_guard(self):
        self.fw.next(9)
        with self.assertRaises(m.Stop): self.run_switch()
        self.assertEqual((m.bootnext(self.fw), self.mem.events), (9, []))
        self.reboot.assert_not_called()

    def test_entry_change_guard(self):
        self.fw.values["Boot0002"] = b"changed"
        with self.assertRaises(m.Stop): self.run_switch()
        self.assertIsNone(m.bootnext(self.fw))
        self.assertEqual(self.mem.events, [])

    def test_reboot_failure(self):
        self.reboot.side_effect = OSError("denied")
        with self.assertRaises(m.Stop): self.run_switch()
        self.assertEqual(self.before, self.fw.values)
        self.assertEqual(self.mem.events, [1, 192])

    def test_rejected_uma(self):
        self.mem.select = Mock(side_effect=[OSError("unsupported"), None])
        with self.assertRaises(m.Stop): self.run_switch()
        self.assertEqual(self.before, self.fw.values)
        self.reboot.assert_not_called()

    def test_no_readback(self):
        self.mem.select = Mock()
        with self.assertRaises(m.Stop): self.run_switch()
        self.assertEqual(self.before, self.fw.values)
        self.reboot.assert_not_called()

    def asus_switch(self, *, permit=True, plan=None, platform="win32"):
        with patch.object(sys, "platform", platform), patch.object(m.time, "sleep") as wait:
            m.switch(self.fw, self.mem, plan or self.plan, 192, 1, self.reboot, allow_pending=permit, approved_mib=512)
        return wait.call_count

    def test_asus_staged_write_strict_mode_reproduces_failure(self):
        self.mem = FakeAsus()
        with self.assertRaisesRegex(m.Stop, "仍读到 98304 MiB" if CHINESE else "still reads 98304 MiB"):
            self.asus_switch(permit=False)
        self.assertEqual(self.mem.events, [1, 192])
        self.assertEqual(self.fw.values, self.before)
        self.reboot.assert_not_called()

    def test_asus_immediate_and_delayed_and_unchanged(self):
        for reads, waits in [([1], 0), ([192, 192, 1], 2), ([], 4), ([192]*5 + [1], 4)]:
            self.fw, self.reboot, self.mem = Firmware(), Mock(), FakeAsus(reads)
            self.assertEqual(self.asus_switch(), waits)
            self.assertEqual(self.mem.events, [1])
            self.assertEqual(m.bootnext(self.fw), self.plan.index)
            self.assertEqual(m.order(self.fw), [1, 2])
            self.reboot.assert_called_once_with()

    def test_asus_bad_ack_never_allows_deferred(self):
        for ack in [None, 0, -1, 2]:
            self.mem = FakeAsus(ack=ack)
            with self.assertRaises(m.Stop):
                self.asus_switch()
            self.assertEqual(self.fw.values, self.before)
            self.reboot.assert_not_called()

    def test_asus_unexpected_or_reverted_reading(self):
        for readings in [[0], [128], [192, 16], [1, 192], [192]*5 + [64]]:
            self.mem = FakeAsus(readings)
            with self.assertRaises(m.Stop):
                self.asus_switch()
            self.assertEqual(self.fw.values, self.before)
            self.reboot.assert_not_called()

    def test_asus_size_table_changes_during_wait(self):
        self.mem = FakeAsus()
        def change(_):
            self.mem.codes[3] = 9
        with patch.object(sys, "platform", "win32"), patch.object(m.time, "sleep", side_effect=change):
            with self.assertRaisesRegex(m.Stop, "档位表" if CHINESE else "size table"):
                m.switch(self.fw, self.mem, self.plan, 192, 1, self.reboot, allow_pending=True, approved_mib=512)
        self.assertEqual(self.fw.values, self.before)
        self.reboot.assert_not_called()

    def test_deferred_not_allowed_for_other_platform_or_size(self):
        self.mem = FakeAsus()
        with self.assertRaises(m.Stop):
            self.asus_switch(platform="linux")
        self.mem = FakeAsus()
        with patch.object(sys, "platform", "win32"), patch.object(m.time, "sleep"):
            with self.assertRaises(m.Stop):
                m.switch(self.fw, self.mem, self.plan, 192, 2, self.reboot, allow_pending=True, approved_mib=512)
        self.assertEqual(self.fw.values, self.before)
        self.reboot.assert_not_called()

    def test_asus_staged_reboot_error_restores_all(self):
        before = self.fw.values.copy()
        target = m.Plan(2, self.fw.get("Boot0002"))
        self.mem = FakeAsus()
        self.reboot.side_effect = OSError("refused")
        with self.assertRaisesRegex(m.Stop, "refused"):
            self.asus_switch(plan=target)
        self.assertEqual(self.mem.events, [1, 192])
        self.assertEqual(self.fw.values, before)

    def test_asus_boot_target_change_while_waiting(self):
        self.mem = FakeAsus()
        def change(_):
            self.fw.next(8)
        with patch.object(sys, "platform", "win32"), patch.object(m.time, "sleep", side_effect=change):
            with self.assertRaisesRegex(m.Stop, "启动目标变化" if CHINESE else "boot target changed"):
                m.switch(self.fw, self.mem, self.plan, 192, 1, self.reboot, allow_pending=True, approved_mib=512)
        self.assertEqual(m.bootnext(self.fw), 8)
        self.assertEqual(self.mem.events, [1, 192])
        self.reboot.assert_not_called()

    def test_uefi_refuses_next(self):
        self.fw.next = Mock(side_effect=OSError("denied"))
        with self.assertRaises(m.Stop): self.run_switch()
        self.assertEqual(self.before, self.fw.values)
        self.assertEqual(self.mem.events, [])
        self.reboot.assert_not_called()

    def test_same_target_collision_is_not_ours_to_clear(self):
        # Another program wins the race between the preflight and the
        # provider's last check. Its target happens to be the same one.
        def collision(index):
            self.fw.values["BootNext"] = struct.pack("<H", index)
            m.LinuxFirmware.next(self.fw, index)

        self.fw.next = collision
        with self.assertRaises(m.Stop):
            self.run_switch()
        self.assertEqual(m.bootnext(self.fw), self.plan.index)
        self.assertFalse(self.mem.events)
        self.reboot.assert_not_called()

    def test_deferred_same_os(self):
        self.mem = FakeAsus()
        self.asus_switch(plan=m.Plan(1, self.fw.get("Boot0001")))
        self.assertEqual(m.bootnext(self.fw), 1)
        self.reboot.assert_called_once()

    def test_linux_real_parsers_on_synthetic_sysfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dev = root / "class/drm/card2/device"
            (dev / "uma").mkdir(parents=True)
            (dev / "vendor").write_text("0x1002\n")
            (dev / "device").write_text("0x1586\n")
            (dev / "mem_info_vram_total").write_text(str(512 * 2**20))
            self.assertIn("512.0 MiB", m.linux_status(root))
            self.assertIn("未取得 UMA" if CHINESE else "No UMA setting", m.linux_status(root))
            with self.assertRaises(m.Stop):
                m.LinuxMemory(root)
            (dev / "uma/carveout_options").write_text("0: Minimum (512 MB)\n1:  (1 GB)\n2: High (96 GB)\n")
            (dev / "uma/carveout").write_text("0\n")
            gpu = m.LinuxMemory(root)
            self.assertIn("UMA 档位    512 MiB" if CHINESE else "UMA setting    512 MiB", m.linux_status(root))
            (dev / "mem_info_vram_total").write_text(str(96 * 2**30))
            self.assertIn("98,304.0 MiB", m.linux_status(root))
            self.assertIn("驱动可选档位" if CHINESE else "Available sizes", m.linux_status(root))
            self.assertEqual(m.memory_goal(*gpu.probe(), 98304), 2)
            with self.assertRaises(m.Stop):
                gpu.select(192)
            self.assertEqual(gpu.current(), 0)
            (dev / "device").write_text("0x9999\n")
            self.assertEqual(m.LinuxMemory(root).current(), 0)
            (dev / "vendor").write_text("0x1234\n")
            with self.assertRaises(m.Stop):
                m.LinuxMemory(root)

    def test_reverse_96_without_pci_model_filter(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m.px13_wmi, "capability", return_value=Mock(candidate=True)):
            root = Path(tmp)
            dev = root / "class/drm/card1/device"
            dev.mkdir(parents=True)
            (dev / "vendor").write_text("0x1002")
            (dev / "device").write_text("0x9999")
            (dev / "mem_info_vram_total").write_text(str(96 * 2**30))
            self.assertEqual(m.find_amd(root, status=True), dev)
            try:
                gpu = m.LinuxMemory(root)
            except m.Stop as exc:
                self.fail(str(exc))
            self.assertEqual(m.linux_options(gpu).current, 98304)
            other = root / "class/drm/card3/device"
            other.mkdir(parents=True)
            (other / "vendor").write_text("0x1002")
            (other / "device").write_text("0x9999")
            (other / "mem_info_vram_total").write_text(str(96 * 2**30))
            with self.assertRaises(m.Stop):
                m.find_amd(root)

    def test_linux_firmware_and_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            fw = m.LinuxFirmware.__new__(m.LinuxFirmware)
            fw.dir, fw.tool = Path(tmp), "/fake/efibootmgr"
            for key, data in self.fw.values.items():
                (fw.dir / f"{key}-{m.EFI_GLOBAL}").write_bytes(struct.pack("<I", 7) + data)
            self.assertEqual(m.boot_ids(fw), [1, 2])
            with patch.object(m.subprocess, "run") as recorder:
                fw.next(1)
                self.assertEqual(recorder.call_args.args[0], [fw.tool, "-n", "0001"])
                (fw.dir / f"BootNext-{m.EFI_GLOBAL}").write_bytes(struct.pack("<IH", 7, 3))
                with self.assertRaises(m.Stop):
                    fw.next(1)
                self.assertEqual(recorder.call_count, 1)

    def test_order_changed_during_memory_write(self):
        delegate = self.mem.select
        def race(idx):
            self.fw.values["BootOrder"] = b"\2\0\1\0"
            delegate(idx)
        self.mem.select = race
        with self.assertRaises(m.Stop):
            self.run_switch()
        self.assertEqual(self.mem.current(), 192)
        self.assertIsNone(m.bootnext(self.fw))
        self.assertEqual(m.order(self.fw), [2, 1])
        self.reboot.assert_not_called()

    def test_no_shortcut_to_apply(self):
        with patch.object(sys, "argv", ["switch.py", "--ap"]), patch.object(b, "execute") as fn:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                m.main()
            fn.assert_not_called()

    def test_linux_status_never_applies(self):
        with patch.object(sys, "platform", "linux"), patch.object(b, "execute") as fn, \
                patch.object(m, "linux_status", return_value="ok") as status, \
                contextlib.redirect_stderr(io.StringIO()):
            with patch.object(sys, "argv", ["switch.py", "--status"]):
                self.assertEqual(m.main(), 0)
            with patch.object(sys, "argv", ["switch.py", "--status", "--apply"]):
                self.assertEqual(m.main(), 2)
            status.assert_called_once_with()
            fn.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
