#!/usr/bin/env python3
"""UEFI BootNext and optional UMA providers. No arguments = read-only inventory."""
from __future__ import annotations

import ctypes as ct
import errno
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
from dataclasses import dataclass

sys.path.append(str(Path(__file__).resolve().parent))  # isolated launchers
from ui_language import tr
if sys.platform.startswith("linux"):
    if Path(__file__).resolve().with_name("px13_wmi.py").is_file():
        import px13_wmi
    else:
        from types import SimpleNamespace
        px13_wmi = SimpleNamespace(capability=lambda *args: SimpleNamespace(
            candidate=False, ready=False, can_enroll=False, can_prepare=False, message=tr("The optional WMI extension is not installed.")))

EFI_GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
WMI_SIZE = 96 * 1024


class Stop(RuntimeError):
    pass


def require(ok, why):
    if not ok:
        raise Stop(why)


def capacity(mib):
    if not mib:
        return tr("Auto")
    return f"{mib // 1024} GiB" if mib % 1024 == 0 else f"{mib} MiB"


def targets(sizes):
    """Offer only unambiguous, positive capacities from the detected device."""
    values = list(sizes.values())
    result = sorted(v for v in set(values) if v > 0 and values.count(v) == 1)
    require(result, tr("No VRAM sizes could be identified. Check the current VRAM first."))
    return result


def guid(s):
    return str(s or "").lower().strip("{}")


def u16(b):
    require(b is not None and len(b) == 2, tr("Invalid UEFI index length."))
    return struct.unpack("<H", b)[0]


def bootkey(num):
    return f"Boot{num:04X}"


def order(fw):
    raw = fw.get("BootOrder")
    require(raw and len(raw) % 2 == 0 and len(raw) < 2048, tr("Could not verify BootOrder."))
    return list(struct.unpack(f"<{len(raw)//2}H", raw))


def bootnext(fw):
    data = fw.get("BootNext")
    return None if data is None else u16(data)


def boot_ids(fw):
    entries = list(dict.fromkeys(order(fw)))
    current = fw.get("BootCurrent")
    if current is not None and u16(current) not in entries:
        entries.append(u16(current))
    return entries


@dataclass(frozen=True)
class Plan:
    index: int
    record: bytes


def size_table(text):
    result = {}
    for line in text.splitlines():
        m = re.fullmatch(r"\s*(\d+)\s*:\s*[^()]*\(\s*(\d+)\s*([MG])i?B\s*\)\s*", line, re.I)
        if not m:
            continue
        index, value, unit = m.groups()
        n = int(index)
        require(n not in result, tr("The kernel reported duplicate UMA indices."))
        result[n] = int(value) * (1024 if unit.upper() == "G" else 1)
    return result


def parse_asus(buf):
    require(len(buf) >= 8, tr("The ASUS ACPI response is too short."))
    status, current = struct.unpack_from("<II", buf)
    count = status & 0xFFFF
    require(status & 0x10000 and not status & 0x80000 and 2 <= count <= (len(buf)-6)//2,
            tr("The firmware did not provide a compatible VRAM size table."))
    unit = 512 if status & 0x20000 else 1
    codes = [struct.unpack_from("<H", buf, 6 + 2*i)[0] for i in range(1, count)]
    require(all(codes) and len(codes) == len(set(codes)), tr("Invalid VRAM option."))
    return current, {0: 0, **{v: v * unit for v in codes}}


def memory_goal(cur, sizes, mb):
    require(cur in sizes, tr("Unknown UMA setting. Rollback cannot be guaranteed."))
    choices = targets(sizes)
    require(mb in choices, tr("No unique {} option was found. Available sizes  ").format(capacity(mb)) +
            tr(", ").join(map(capacity, choices)) + tr(". Select another size."))
    return next(n for n, size in sizes.items() if size == mb)


def guard_entry(fw, plan):
    next_id = bootnext(fw)
    if next_id is not None:
        raise Stop(tr("A one-time boot to {} is already scheduled and will be preserved.").format(bootkey(next_id)))
    require(fw.get(bootkey(plan.index)) == plan.record,
            tr("The boot entry changed after the preview."))


@dataclass(frozen=True)
class AsusWrite:
    before: int
    requested: int
    sizes: dict[int, int]
    result: int


def check_asus_write(mem, receipt, old, new, allow_pending, approved_mib):
    """Return True only when the approved transition still needs a post-boot check."""
    require(isinstance(receipt, AsusWrite) and receipt.result == 1 and
            receipt.before == old and receipt.requested == new,
            tr("The ASUS write response or previous VRAM setting did not match"))
    provider = ((sys.platform == "win32" and isinstance(mem, AsusMemory)) or
                (sys.platform.startswith("linux") and isinstance(mem, LinuxWmiMemory)
                 and WMI_SIZE in (old, new)))
    can_defer = (provider and old in receipt.sizes and approved_mib in targets(receipt.sizes)
              and receipt.sizes.get(new) == approved_mib)
    for attempt in range(5):
        if attempt:
            time.sleep(0.25)
        observed, sizes = mem.probe()
        require(sizes == receipt.sizes, tr("The ASUS VRAM size table changed after the write"))
        if observed == new:
            return False
        require(observed == old, tr("Unexpected ASUS VRAM reading {} (previous {}, requested {})").format(observed, old, new))
    if can_defer and allow_pending:
        return True
    hint = tr(". Check VRAM after the next boot") if can_defer else ""
    raise Stop(tr("ASUS reported success but still reads {} MiB, requested {} MiB{}").format(receipt.sizes[old], receipt.sizes[new], hint))


def switch(fw, mem, plan, old, new, power_action, *, allow_pending=False,
           approved_mib=None, expected_sizes=None, before_power=None):
    """Apply the already checked plan. Roll back only values belonging to this transaction."""
    require((plan is None) == (fw is None), tr("Incomplete boot plan."))
    if plan:
        guard_entry(fw, plan)
        old_order = fw.get("BootOrder")
        require(old_order, tr("Could not verify the original boot order."))
        require(plan.index in boot_ids(fw), tr("The target is no longer in the boot list."))
    require(mem.current() == old, tr("Another program changed the VRAM setting."))
    queued = changed = pending = False
    receipt = None
    try:
        if plan:
            require(fw.get(bootkey(plan.index)) == plan.record, tr("Boot entry readback mismatch."))
            require(bootnext(fw) is None, tr("Another BootNext request was detected."))
            fw.next(plan.index)
            # A failed provider preflight may have found another caller's
            # identical BootNext. Only undo a write that we completed.
            queued = True
            require(bootnext(fw) == plan.index, tr("BootNext readback failed."))
            require(fw.get("BootOrder") == old_order, tr("The boot order changed."))
        if expected_sizes is not None:
            require(mem.probe() == (old, expected_sizes) and
                    memory_goal(old, expected_sizes, approved_mib) == new,
                    tr("The VRAM setting or size table changed before the write."))
        if old != new:
            # The Linux module accepts restore only after a successful DEVS.
            # In particular, a failed compare-before-set must never cause a write.
            changed = not isinstance(mem, LinuxWmiMemory)
            receipt = mem.select(new)
            changed = True
            if isinstance(mem, (AsusMemory, LinuxWmiMemory)):
                pending = check_asus_write(mem, receipt, old, new, allow_pending, approved_mib)
            else:
                require(mem.current() == new, tr("UMA readback mismatch."))
        # The desktop's preferences acknowledgement can take several seconds.
        # Perform the final VRAM and UEFI checks after that wait, including on
        # the deferred ASUS path. A failed check still rolls back the request.
        if before_power:
            before_power()
        if expected_sizes is not None or isinstance(receipt, AsusWrite):
            last, sizes = mem.probe()
            require(sizes == (expected_sizes if expected_sizes is not None else receipt.sizes),
                    tr("The VRAM size table changed before submission"))
        else:
            last = mem.current()
        require(last == new or (pending and last == old),
                tr("VRAM mismatch before submission (read setting {}, requested {})").format(last, new))
        if plan:
            require(bootnext(fw) == plan.index and fw.get(bootkey(plan.index)) == plan.record
                    and fw.get("BootOrder") == old_order,
                    tr("The boot target changed before submission."))
        if pending and last == old:
            print(tr("ASUS reported success. Verify that {} took effect after the next boot.").format(capacity(approved_mib)), flush=True)
        else:
            print(tr("Settings verified. Submitting the power request."), flush=True)
        power_action()
    except BaseException as exc:
        errors = []
        if changed:
            try:
                observed = mem.current()
                require(observed in (old, new), tr("Another process changed the VRAM setting."))
                # Even if the setter failed on readback it may have staged a pending value.
                if expected_sizes is not None:
                    require(mem.probe()[1] == expected_sizes, tr("The size table changed. Cannot roll back safely."))
                if isinstance(mem, LinuxWmiMemory):
                    mem.restore()
                elif observed != old or isinstance(mem, AsusMemory):
                    mem.select(old)
                require(mem.current() == old, tr("Could not confirm VRAM rollback."))
            except Exception as err:
                errors.append(tr("VRAM rollback failed. {}").format(err))
        if queued:
            try:
                if bootnext(fw) == plan.index:
                    fw.clear()
                    require(bootnext(fw) is None, tr("Could not confirm BootNext rollback."))
            except Exception as err:
                errors.append(tr("BootNext rollback failed. {}").format(err))
        detail = tr(". ").join(errors) if errors else tr("Rollback was checked. Review the preview before trying again.")
        if isinstance(mem, LinuxWmiMemory) and not changed:
            detail = " ".join(errors) or tr("The VRAM write was not confirmed. Check the current setting first.")
        if changed and isinstance(mem, (AsusMemory, LinuxWmiMemory)):
            detail += tr(" The ASUS interface cannot independently verify the reservation for the next boot.")
        raise Stop(tr("Switch stopped. {}. {}").format(str(exc).rstrip('。.'), detail)) from exc

# Windows. Only DSTS and DEVS for ASUS VRAM_MEM are used, never fan or power controls.
def winapi():
    return ct.WinDLL("kernel32", use_last_error=True)


def winerr(code=None):
    return ct.WinError(ct.get_last_error() if code is None else code)


class AsusMemory:
    def __init__(self):
        self.k = winapi()
        p, d = ct.c_void_p, ct.c_uint32
        self.k.CreateFileW.argtypes = [ct.c_wchar_p, d, d, p, d, d, p]
        self.k.CreateFileW.restype = p
        self.k.DeviceIoControl.argtypes = [p, d, p, d, p, d, ct.POINTER(d), p]
        self.k.CloseHandle.argtypes = [p]

    def _request(self, value=None):
        reading = value is None
        # DSTS uses a zero-access handle. Only explicit application ever uses DEVS.
        handle = self.k.CreateFileW(r"\\.\ATKACPI", 0 if reading else 0xC0000000, 3, None, 3, 0x80, None)
        if handle == ct.c_void_p(-1).value:
            raise winerr()
        try:
            if reading:
                raw = struct.pack("<5I", 0x53545344, 12, 0x000600C4, 0, 0)
            else:
                raw = struct.pack("<4I", 0x53564544, 8, 0x000600C4, value)
            buf = ct.create_string_buffer(64 if reading else 16)
            size = ct.c_uint32()
            if not self.k.DeviceIoControl(handle, 0x0022240C, raw, len(raw), buf, len(buf), ct.byref(size), None):
                raise winerr()
            return buf.raw[:size.value]
        finally:
            self.k.CloseHandle(handle)

    def probe(self):
        return parse_asus(self._request())

    def current(self):
        return self.probe()[0]

    def select(self, value):
        before, sizes = self.probe()
        require(value in sizes, tr("The firmware does not offer this VRAM size."))
        reply = self._request(value)
        require(len(reply) >= 4, tr("ASUS returned an incomplete status code for the VRAM write."))
        result = struct.unpack_from("<i", reply)[0]
        require(result == 1, tr("ASUS firmware rejected the VRAM request with code {}.").format(result))
        return AsusWrite(before, value, sizes, result)


def win_system():
    return Path(os.environ["SystemRoot"]) / "System32"


def powershell(script, *, timeout=50, data=None):
    ps = win_system() / "WindowsPowerShell/v1.0/powershell.exe"
    cp = subprocess.run([str(ps), "-NoLogo", "-NonInteractive", "-NoProfile", "-STA", "-Command",
                         "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);" + script],
                        input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    require(not cp.returncode, tr("The Windows operation failed.")+cp.stderr.decode("utf8", "replace")[:300])
    return json.loads(cp.stdout.decode("utf-8-sig"))


INVENTORY = r"""
$disks = @(foreach ($disk in (Get-Disk | Where-Object { -not $_.IsOffline })) {
    $parts = @(foreach ($pt in Get-Partition -DiskNumber $disk.Number -ErrorAction SilentlyContinue) {
        [PSCustomObject]@{guid=$pt.Guid; n=$pt.PartitionNumber; start=$pt.Offset; size=$pt.Size}
    })
    [PSCustomObject]@{sector=$disk.LogicalSectorSize; parts=$parts}
})
[PSCustomObject]@{disks=$disks} | ConvertTo-Json -Compress -Depth 6
"""


def exactly(items, msg):
    items = list(items)
    require(len(items) == 1, msg)
    return items[0]


class WinFirmware:
    guid = "{" + EFI_GLOBAL + "}"

    def __init__(self):
        self.k = winapi()
        adv = ct.WinDLL("advapi32", use_last_error=True)
        p, d, ws = ct.c_void_p, ct.c_uint32, ct.c_wchar_p
        adv.OpenProcessToken.argtypes = [p, d, ct.POINTER(p)]
        adv.LookupPrivilegeValueW.argtypes = [ws, ws, p]
        adv.AdjustTokenPrivileges.argtypes = [p, ct.c_int, p, d, p, p]
        self.k.GetCurrentProcess.restype = p
        self.k.CloseHandle.argtypes = [p]
        token = p()
        if not adv.OpenProcessToken(self.k.GetCurrentProcess(), 0x28, ct.byref(token)):
            raise winerr()
        try:
            # TOKEN_PRIVILEGES with a single LUID. The scope is this process only.
            settings = (d * 4)(1, 0, 0, 2)
            if not adv.LookupPrivilegeValueW(None, "SeSystemEnvironmentPrivilege", ct.byref(settings, 4)):
                raise winerr()
            ct.set_last_error(0)
            if not adv.AdjustTokenPrivileges(token, False, settings, 0, None, None) or ct.get_last_error():
                raise winerr()
        finally:
            self.k.CloseHandle(token)
        self.k.GetFirmwareEnvironmentVariableExW.argtypes = [ws, ws, p, d, ct.POINTER(d)]
        self.k.GetFirmwareEnvironmentVariableExW.restype = d
        self.k.SetFirmwareEnvironmentVariableExW.argtypes = [ws, ws, p, d, d]

    def get(self, key):
        data = ct.create_string_buffer(65536)
        attrs = ct.c_uint32()
        sz = self.k.GetFirmwareEnvironmentVariableExW(key, self.guid, data, len(data), ct.byref(attrs))
        if sz:
            return data.raw[:sz]
        err = ct.get_last_error()
        if err == 203:  # ERROR_ENVVAR_NOT_FOUND
            return None
        raise winerr(err)

    def _put(self, key, data):
        require(key == "BootNext", tr("Writing this UEFI variable is not allowed."))
        if not self.k.SetFirmwareEnvironmentVariableExW(key, self.guid, data or None, len(data), 7):
            raise winerr()

    def next(self, idx):
        require(bootnext(self) is None, tr("A competing BootNext request was detected."))
        self._put("BootNext", struct.pack("<H", idx))

    def clear(self):
        self._put("BootNext", b"")


def reboot_windows(poweroff=False):
    # A positive timeout implies /f. Zero lets applications block a restart.
    subprocess.run([str(win_system() / "shutdown.exe"), "/s" if poweroff else "/r", "/t", "0"], check=True)

# Linux. Failing closed is essential: the AMD option indexes are firmware specific.
def read_text(p):
    return p.read_text(encoding="utf-8").strip()


def binary(name):
    for parent in ("/usr/bin", "/usr/sbin", "/bin", "/sbin"):
        p = Path(parent) / name
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    raise Stop(tr("{} was not found. Install the required component first.").format(name))


def find_amd(sysdir, *, status=False):
    devices, eligible = [], []
    for card in (sysdir / "class/drm").glob("card*"):
        dev = card / "device"
        if not re.fullmatch(r"card\d+", card.name) or not (dev / "vendor").is_file():
            continue
        if read_text(dev / "vendor").lower() != "0x1002" or not (dev / "mem_info_vram_total").is_file():
            continue
        devices.append(dev)
        if (dev / "uma/carveout_options").is_file() and (dev / "uma/carveout").is_file():
            eligible.append(dev)
    if not eligible and not status and px13_wmi.capability(sysdir).candidate:
        eligible = [d for d in devices if int(read_text(d / "mem_info_vram_total")) == WMI_SIZE * 2**20]
    return exactly(eligible or (devices if status else []), tr("Could not identify a single device with adjustable VRAM."))


def linux_status(sysdir=Path("/sys")):
    """This diagnostic never opens a write interface or loads a driver."""
    dev = find_amd(sysdir, status=True)
    total = int(read_text(dev / "mem_info_vram_total"))
    require(total > 0, tr("The driver reported an invalid VRAM total."))
    lines = [tr("Current boot"), tr("Dedicated VRAM reported by the driver    {:,.1f} MiB").format(total / 2 ** 20)]
    try:
        sizes = size_table(read_text(dev / "uma/carveout_options"))
        index = int(read_text(dev / "uma/carveout"))
        if total == WMI_SIZE * 2**20 and sizes.get(index) != WMI_SIZE:
            lines.append(tr("The AMD setting does not match the actual 96 GiB total. Check with ASUS WMI."))
        elif sizes.get(index):
            lines.append(tr("Reported UMA setting    {:,} MiB").format(sizes[index]))
        lines.append(tr("Available sizes (AMD)    ") + tr(", ").join(map(capacity, targets(sizes))))
    except (OSError, ValueError, Stop):
        lines.append(tr("No UMA setting reported. Use the VRAM total for this boot shown above."))
    state = px13_wmi.capability(sysdir)
    if state.candidate:
        lines.append(tr("ASUS WMI    ") + state.message)
    lines.append(tr("Read-only check. No module was loaded and no settings were changed."))
    return "\n".join(lines)


class LinuxMemory:
    def __init__(self, sysdir=Path("/sys")):
        dev = find_amd(sysdir)
        self.device = dev.resolve()
        self.vram = dev / "mem_info_vram_total"
        self.options = dev / "uma/carveout_options"
        self.knob = dev / "uma/carveout"
        require((self.knob.is_file() and self.options.is_file()) or self.active_bytes() == WMI_SIZE * 2**20,
                tr("The kernel or firmware does not expose the amdgpu UMA interface."))

    def current(self):
        return int(read_text(self.knob))

    def active_bytes(self):
        return int(read_text(self.vram))

    def probe(self):
        raw = read_text(self.options)
        return self.current(), size_table(raw)

    def select(self, idx):
        require(idx in size_table(read_text(self.options)), tr("The selected UMA size is no longer available."))
        value = f"{idx}\n".encode("ascii")
        fd = os.open(self.knob, os.O_WRONLY | os.O_CLOEXEC)
        try:
            require(os.write(fd, value) == len(value), tr("The UMA write was incomplete."))
        except OSError as exc:
            if exc.errno in (errno.EINVAL, errno.EOPNOTSUPP):
                raise Stop(tr("The driver or firmware rejected the selected VRAM size. Check the current setting.")) from exc
            raise
        finally:
            os.close(fd)


@dataclass(frozen=True)
class LinuxOptions:
    current: int
    native: list[int]
    choices: list[int]
    wmi: bool

    def via_wmi(self, target):
        return self.wmi and WMI_SIZE in (self.current, target)


def linux_options(mem, state=None):
    """AMDGPU may not know the active index after booting with a 96 GiB UMA."""
    active = mem.active_bytes()
    require(active > 0, tr("The driver reported an invalid VRAM total."))
    at_96 = active == WMI_SIZE * 2**20
    state = state or px13_wmi.capability()
    try:
        idx, table = mem.probe()
    except (OSError, ValueError):
        if not (at_96 and state.candidate):
            raise
        # Some kernels omit carveout when the active size exceeds their table.
        # Only show candidates. Loading the module must confirm the full table.
        return LinuxOptions(WMI_SIZE, [], list(px13_wmi.SIZES), True)
    native = targets(table)
    wmi = WMI_SIZE not in table.values() and state.candidate
    if at_96 and WMI_SIZE not in native:
        require(wmi, tr("This boot uses 96 GiB. The AMD interface cannot restore it.") + state.message)
        current = WMI_SIZE
    else:
        current = table.get(idx)
        require(current in native, tr("Could not verify the current VRAM size. Check VRAM before trying again. No changes were submitted."))
        require(active <= max(native) * 2**20, tr("Reported VRAM exceeds the size table. Could not verify the current size."))
    # Driver sizes are preview candidates. WMI must independently report
    # both endpoints, in the same units, before a request can be submitted.
    wmi = wmi and 0 < current <= WMI_SIZE and current % 512 == 0
    choices = sorted(set(native + [WMI_SIZE])) if wmi else native
    if wmi and at_96:
        choices = [n for n in choices if 0 < n <= WMI_SIZE and n % 512 == 0]
    return LinuxOptions(current, native, choices, wmi)


class LinuxWmiMemory:
    """The user-facing protocol uses MiB in both directions, never driver indices."""
    def __init__(self, before):
        self.before = before
        self.knob = px13_wmi.CONTROL / "request"

    def probe(self):
        return px13_wmi.read_status()

    def current(self):
        return self.probe()[0]

    def select(self, target):
        current, sizes = self.probe()
        require(current == self.before and target in sizes and current != target
                and WMI_SIZE in (current, target), tr("The ASUS VRAM state changed. Write canceled."))
        px13_wmi.send(f"{self.before} {target}")
        # A complete write means the module received ACPI integer 1.
        return AsusWrite(current, target, sizes, 1)

    def restore(self):
        px13_wmi.send("restore")


class LinuxFirmware:
    def __init__(self):
        self.dir = Path("/sys/firmware/efi/efivars")
        require(self.dir.is_dir(), tr("The EFI variable filesystem is unavailable."))
        self.tool = binary("efibootmgr")

    def get(self, name):
        try:
            data = (self.dir / f"{name}-{EFI_GLOBAL}").read_bytes()
        except FileNotFoundError:
            return None
        require(len(data) > 4, tr("The EFI variable is too short."))
        return data[4:]  # efivarfs prefixes the EFI data with its 4-byte attribute mask.

    def next(self, idx):
        require(bootnext(self) is None, tr("Another BootNext request was detected."))
        subprocess.run([self.tool, "-n", f"{idx:04X}"], check=True, stdout=subprocess.DEVNULL)

    def clear(self):
        subprocess.run([self.tool, "-N"], check=True, stdout=subprocess.DEVNULL)


def check_wmi():
    require(sys.platform.startswith("linux"), tr("Check WMI from a native Ubuntu session."))
    require(px13_wmi.capability().candidate, tr("No matching WMI extension detected."))
    find_amd(Path("/sys"))
    with px13_wmi.loaded():
        current, table = px13_wmi.read_status()
        print(tr("Current ASUS WMI setting"), capacity(current))
        print(tr("Live sizes"), tr(", ").join(map(capacity, targets(table))))
    print(tr("Module unloaded. No VRAM, boot or power request was submitted."))


def main():
    import bootmenu
    return bootmenu.cli()


if __name__ == "__main__":
    sys.modules["switch"] = sys.modules[__name__]
    sys.exit(main())
