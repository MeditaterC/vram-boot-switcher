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
if sys.platform.startswith("linux"):
    if Path(__file__).resolve().with_name("px13_wmi.py").is_file():
        import px13_wmi
    else:
        from types import SimpleNamespace
        px13_wmi = SimpleNamespace(capability=lambda *args: SimpleNamespace(
            candidate=False, ready=False, can_enroll=False, message="未安装可选的 WMI 扩展。"))

EFI_GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
WMI_SIZE = 96 * 1024


class Stop(RuntimeError):
    pass


def require(ok, why):
    if not ok:
        raise Stop(why)


def capacity(mib):
    if not mib:
        return "自动"
    return f"{mib // 1024} GiB" if mib % 1024 == 0 else f"{mib} MiB"


def targets(sizes):
    """Offer only unambiguous, positive capacities from the detected device."""
    values = list(sizes.values())
    result = sorted(v for v in set(values) if v > 0 and values.count(v) == 1)
    require(result, "没有可明确识别的显存档位，请先查看当前显存。")
    return result


def guid(s):
    return str(s or "").lower().strip("{}")


def u16(b):
    require(b is not None and len(b) == 2, "UEFI 索引长度异常。")
    return struct.unpack("<H", b)[0]


def bootkey(num):
    return f"Boot{num:04X}"


def order(fw):
    raw = fw.get("BootOrder")
    require(raw and len(raw) % 2 == 0 and len(raw) < 2048, "无法确认现有 BootOrder。")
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
        require(n not in result, "内核的 UMA 索引重复。")
        result[n] = int(value) * (1024 if unit.upper() == "G" else 1)
    return result


def parse_asus(buf):
    require(len(buf) >= 8, "ASUS ACPI 返回长度不足。")
    status, current = struct.unpack_from("<II", buf)
    count = status & 0xFFFF
    require(status & 0x10000 and not status & 0x80000 and 2 <= count <= (len(buf)-6)//2,
            "固件没有提供兼容的 VRAM 容量表。")
    unit = 512 if status & 0x20000 else 1
    codes = [struct.unpack_from("<H", buf, 6 + 2*i)[0] for i in range(1, count)]
    require(all(codes) and len(codes) == len(set(codes)), "VRAM 选项无效。")
    return current, {0: 0, **{v: v * unit for v in codes}}


def memory_goal(cur, sizes, mb):
    require(cur in sizes, "当前 UMA 档位不明，无法保证可回退。")
    choices = targets(sizes)
    require(mb in choices, f"本机未列出唯一的 {capacity(mb)} 档位。可选 " +
            "、".join(map(capacity, choices)) + "。请重新选择。")
    return next(n for n, size in sizes.items() if size == mb)


def guard_entry(fw, plan):
    next_id = bootnext(fw)
    if next_id is not None:
        raise Stop(f"已存在一次性启动计划 {bootkey(next_id)}，不会覆盖。")
    require(fw.get(bootkey(plan.index)) == plan.record,
            "启动项在预览后发生了变化。")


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
            "华硕写入响应或写入前档位不匹配")
    provider = ((sys.platform == "win32" and isinstance(mem, AsusMemory)) or
                (sys.platform.startswith("linux") and isinstance(mem, LinuxWmiMemory)
                 and WMI_SIZE in (old, new)))
    can_defer = (provider and old in receipt.sizes and approved_mib in targets(receipt.sizes)
              and receipt.sizes.get(new) == approved_mib)
    for attempt in range(5):
        if attempt:
            time.sleep(0.25)
        observed, sizes = mem.probe()
        require(sizes == receipt.sizes, "华硕显存档位表在写入后发生变化")
        if observed == new:
            return False
        require(observed == old, f"意外的华硕显存读数 {observed}，原档位 {old}，目标 {new}")
    if can_defer and allow_pending:
        return True
    hint = "。请在下次开机后核实" if can_defer else ""
    raise Stop(f"华硕接口已返回成功，但仍读到 {receipt.sizes[old]} MiB，目标 {receipt.sizes[new]} MiB{hint}")


def switch(fw, mem, plan, old, new, power_action, *, allow_pending=False,
           approved_mib=None, expected_sizes=None):
    """Apply the already checked plan. Roll back only values belonging to this transaction."""
    require((plan is None) == (fw is None), "启动计划不完整。")
    if plan:
        guard_entry(fw, plan)
        old_order = fw.get("BootOrder")
        require(old_order, "无法确认原有的启动顺序。")
        require(plan.index in boot_ids(fw), "目标已不在启动列表中。")
    require(mem.current() == old, "显存设置已被其他程序更改。")
    queued = changed = pending = False
    receipt = None
    try:
        if plan:
            require(fw.get(bootkey(plan.index)) == plan.record, "启动项回读不一致。")
            require(bootnext(fw) is None, "出现了其他 BootNext 请求。")
            queued = True
            fw.next(plan.index)
            require(bootnext(fw) == plan.index, "BootNext 回读失败。")
            require(fw.get("BootOrder") == old_order, "检测到启动顺序发生变化。")
        if expected_sizes is not None:
            require(mem.probe() == (old, expected_sizes) and
                    memory_goal(old, expected_sizes, approved_mib) == new,
                    "显存设置或档位表在写入前发生了变化。")
        if old != new:
            # The Linux module accepts restore only after a successful DEVS.
            # In particular, a failed compare-before-set must never cause a write.
            changed = not isinstance(mem, LinuxWmiMemory)
            receipt = mem.select(new)
            changed = True
            if isinstance(mem, (AsusMemory, LinuxWmiMemory)):
                pending = check_asus_write(mem, receipt, old, new, allow_pending, approved_mib)
            else:
                require(mem.current() == new, "UMA 回读值不匹配。")
        if expected_sizes is not None or isinstance(receipt, AsusWrite):
            last, sizes = mem.probe()
            require(sizes == (expected_sizes if expected_sizes is not None else receipt.sizes),
                    "提交前显存档位表发生变化")
        else:
            last = mem.current()
        require(last == new or (pending and last == old),
                f"提交前显存设置不匹配，读到档位 {last}，目标 {new}")
        if plan:
            require(bootnext(fw) == plan.index and fw.get(bootkey(plan.index)) == plan.record
                    and fw.get("BootOrder") == old_order,
                    "提交前检测到启动目标变化。")
        if pending and last == old:
            print(f"华硕接口返回成功，请在下次开机后核实 {capacity(approved_mib)} 是否生效。", flush=True)
        else:
            print("设置已回读，正在提交电源请求。", flush=True)
        power_action()
    except BaseException as exc:
        errors = []
        if changed:
            try:
                observed = mem.current()
                require(observed in (old, new), "显存档位已被其他程序修改。")
                # Even if the setter failed on readback it may have staged a pending value.
                if expected_sizes is not None:
                    require(mem.probe()[1] == expected_sizes, "档位表已改变，无法安全回退。")
                if isinstance(mem, LinuxWmiMemory):
                    mem.restore()
                elif observed != old or isinstance(mem, AsusMemory):
                    mem.select(old)
                require(mem.current() == old, "显存回退未确认。")
            except Exception as err:
                errors.append(f"显存回退异常 {err}")
        if queued:
            try:
                if bootnext(fw) == plan.index:
                    fw.clear()
                    require(bootnext(fw) is None, "BootNext 回退未确认。")
            except Exception as err:
                errors.append(f"BootNext 回退异常 {err}")
        detail = "。".join(errors) if errors else "已检查回退，请在再次尝试前核对预览。"
        if isinstance(mem, LinuxWmiMemory) and not changed:
            detail = " ".join(errors) or "未收到显存写入确认，请先核实当前设置。"
        if changed and isinstance(mem, (AsusMemory, LinuxWmiMemory)):
            detail += " 华硕接口无法单独核实下次开机的预留值。"
        raise Stop(f"切换中止。{str(exc).rstrip('。')}。{detail}") from exc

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
        require(value in sizes, "固件没有提供该显存档位。")
        reply = self._request(value)
        require(len(reply) >= 4, "华硕显存写入未返回完整状态码。")
        result = struct.unpack_from("<i", reply)[0]
        require(result == 1, f"华硕固件没有接受显存请求，返回码 {result}。")
        return AsusWrite(before, value, sizes, result)


def win_system():
    return Path(os.environ["SystemRoot"]) / "System32"


def powershell(script, *, timeout=50, data=None):
    ps = win_system() / "WindowsPowerShell/v1.0/powershell.exe"
    cp = subprocess.run([str(ps), "-NoLogo", "-NonInteractive", "-NoProfile", "-STA", "-Command",
                         "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);" + script],
                        input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    require(not cp.returncode, "Windows 操作失败。"+cp.stderr.decode("utf8", "replace")[:300])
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
        require(key == "BootNext", "不允许写这个 UEFI 变量。")
        if not self.k.SetFirmwareEnvironmentVariableExW(key, self.guid, data or None, len(data), 7):
            raise winerr()

    def next(self, idx):
        require(bootnext(self) is None, "出现其他 BootNext 请求。")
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
    raise Stop(f"没有找到 {name}，请先安装相应组件。")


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
        eligible = [d for d in devices if read_text(d / "device").lower() == "0x1586"
                    and int(read_text(d / "mem_info_vram_total")) == WMI_SIZE * 2**20]
    return exactly(eligible or (devices if status else []), "未找到唯一可调节预留显存的设备。")


def linux_status(sysdir=Path("/sys")):
    """This diagnostic never opens a write interface or loads a driver."""
    dev = find_amd(sysdir, status=True)
    total = int(read_text(dev / "mem_info_vram_total"))
    require(total > 0, "驱动返回的显存总量无效。")
    lines = ["本次启动", f"驱动报告的专用显存总量    {total / 2**20:,.1f} MiB"]
    try:
        sizes = size_table(read_text(dev / "uma/carveout_options"))
        index = int(read_text(dev / "uma/carveout"))
        if total == WMI_SIZE * 2**20 and sizes.get(index) != WMI_SIZE:
            lines.append("AMD 档位与 96 GiB 实际总量不符，请通过华硕 WMI 核实。")
        elif sizes.get(index):
            lines.append(f"驱动报告的 UMA 档位    {sizes[index]:,} MiB")
        lines.append("驱动可选档位（AMD）    " + "、".join(map(capacity, targets(sizes))))
    except (OSError, ValueError, Stop):
        lines.append("未取得 UMA 档位。请以上方本次启动的显存总量为准。")
    state = px13_wmi.capability(sysdir)
    if state.candidate:
        lines.append("华硕 WMI    " + state.message)
    lines.append("只读检查，未加载设置模块，未修改设置。")
    return "\n".join(lines)


class LinuxMemory:
    def __init__(self, sysdir=Path("/sys")):
        dev = find_amd(sysdir)
        self.device = dev.resolve()
        self.vram = dev / "mem_info_vram_total"
        self.options = dev / "uma/carveout_options"
        self.knob = dev / "uma/carveout"
        require((self.knob.is_file() and self.options.is_file()) or self.active_bytes() == WMI_SIZE * 2**20,
                "内核或固件未开放 amdgpu UMA 接口。")

    def current(self):
        return int(read_text(self.knob))

    def active_bytes(self):
        return int(read_text(self.vram))

    def probe(self):
        raw = read_text(self.options)
        return self.current(), size_table(raw)

    def select(self, idx):
        require(idx in size_table(read_text(self.options)), "目标 UMA 档位已失效。")
        value = f"{idx}\n".encode("ascii")
        fd = os.open(self.knob, os.O_WRONLY | os.O_CLOEXEC)
        try:
            require(os.write(fd, value) == len(value), "未完整写入 UMA 档位。")
        except OSError as exc:
            if exc.errno in (errno.EINVAL, errno.EOPNOTSUPP):
                raise Stop("驱动或固件拒绝了所选显存档位。请检查当前显存。") from exc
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
    require(active > 0, "驱动返回的显存总量无效。")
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
        require(wmi, "本次显存为 96 GiB，无法通过 AMD 档位回退。" + state.message)
        current = WMI_SIZE
    else:
        current = table.get(idx)
        require(current in native, "无法确认当前显存档位。请先检查显存，未提交更改。")
        require(active <= max(native) * 2**20, "驱动显存总量超出档位表，无法确认当前容量。")
    wmi = wmi and current in px13_wmi.SIZES
    choices = sorted(set(native + [WMI_SIZE])) if wmi else native
    if wmi and at_96:
        choices = [n for n in choices if n in px13_wmi.SIZES]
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
                and WMI_SIZE in (current, target), "华硕显存状态已改变，拒绝写入。")
        px13_wmi.send(f"{self.before} {target}")
        # A complete write means the module received ACPI integer 1.
        return AsusWrite(current, target, sizes, 1)

    def restore(self):
        px13_wmi.send("restore")


class LinuxFirmware:
    def __init__(self):
        self.dir = Path("/sys/firmware/efi/efivars")
        require(self.dir.is_dir(), "当前没有 EFI 变量文件系统。")
        self.tool = binary("efibootmgr")

    def get(self, name):
        try:
            data = (self.dir / f"{name}-{EFI_GLOBAL}").read_bytes()
        except FileNotFoundError:
            return None
        require(len(data) > 4, "EFI 变量内容过短。")
        return data[4:]  # efivarfs prefixes the EFI data with its 4-byte attribute mask.

    def next(self, idx):
        require(bootnext(self) is None, "出现了其他 BootNext 请求。")
        subprocess.run([self.tool, "-n", f"{idx:04X}"], check=True, stdout=subprocess.DEVNULL)

    def clear(self):
        subprocess.run([self.tool, "-N"], check=True, stdout=subprocess.DEVNULL)


def check_wmi():
    require(sys.platform.startswith("linux"), "请在原生 Ubuntu 下检查 WMI。")
    require(px13_wmi.capability().candidate, "未检测到匹配的 WMI 扩展。")
    find_amd(Path("/sys"))
    with px13_wmi.loaded():
        current, table = px13_wmi.read_status()
        print("华硕 WMI 当前档位", capacity(current))
        print("实时档位", "、".join(map(capacity, targets(table))))
    print("已卸载设置模块。未提交显存、启动项或电源请求。")


def main():
    import bootmenu
    return bootmenu.cli()


if __name__ == "__main__":
    sys.modules["switch"] = sys.modules[__name__]
    sys.exit(main())
