"""Shared boot discovery, preferences and authorization-time revalidation."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unicodedata
import uuid

import switch as core
from switch import Stop, require


def digest(*fields):
    return hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode("ascii")).hexdigest()


def clean(text, limit=56):
    # Firmware labels and loader paths are untrusted data, never markup or shell input.
    text = "".join(" " if unicodedata.category(c).startswith("C") else c for c in text)
    text = " ".join(text.split())
    return text[:limit-1] + "…" if len(text) > limit else text


@dataclass(frozen=True)
class Entry:
    label: str
    loader: str
    part: str = ""
    number: int = 0
    start: int = 0
    length: int = 0


def parse_entry(data):
    """Only active boot-category EFI_LOAD_OPTIONs with a complete device path."""
    if not data or not 10 <= len(data) <= 65536:
        return None
    flags, plen = struct.unpack_from("<IH", data)
    if not flags & 1 or flags & 0x1F00:
        return None
    try:
        stop = next(i for i in range(6, len(data)-1, 2) if data[i:i+2] == b"\0\0")
        label = clean(data[6:stop].decode("utf-16-le")) or "未命名启动项"
        pos, end = stop + 2, stop + 2 + plen
        if end > len(data):
            return None
        hd, paths, node = None, [], False
        while pos + 4 <= end:
            kind, sub, n = struct.unpack_from("<BBH", data, pos)
            if n < 4 or pos + n > end:
                return None
            val = data[pos+4:pos+n]
            pos += n
            if kind == 0x7F:
                if not node or n != 4 or sub != 0xFF or pos != end:
                    return None
                return Entry(label, clean("".join(paths), 100), *(hd or ()))
            if kind not in range(1, 7):
                return None
            node = True
            if (kind, sub) == (4, 1):
                if hd is not None or paths or n != 42:
                    return None
                geometry = struct.unpack_from("<IQQ", val)
                if not all(geometry):
                    return None
                if val[36:38] == b"\x02\x02":
                    guid = uuid.UUID(bytes_le=val[20:36])
                    if not guid.int:
                        return None
                    hd = (str(guid), *geometry)
                elif val[36:38] in (b"\x01\x01", b"\x01\x00"):
                    hd = ("", *geometry)  # MBR paths have no GPT identity.
                else:
                    return None
            elif (kind, sub) == (4, 4):
                if not val.endswith(b"\0\0"):
                    return None
                path = val[:-2].decode("utf-16-le")
                if "\0" in path or not path:
                    return None
                paths.append(path)
    except (ValueError, StopIteration, struct.error):
        pass
    return None


def partitions():
    """Return GPT GUID, partition number, starting LBA and length in logical blocks."""
    if sys.platform == "win32":
        for disk in core.powershell(core.INVENTORY)["disks"]:
            sector = int(disk.get("sector") or 0)
            for part in disk.get("parts") or ():
                if part.get("guid") and sector > 0:
                    yield (core.guid(part["guid"]), int(part["n"]), int(part["start"]) // sector,
                           int(part["size"]) // sector)
    else:
        data = subprocess.check_output([core.binary("lsblk"), "-bJl", "-o",
                                        "TYPE,PARTN,PARTUUID,START,SIZE,LOG-SEC"], timeout=15)
        for part in json.loads(data)["blockdevices"]:
            if part["type"] != "part" or not part.get("partuuid"):
                continue
            sector = int(part.get("log-sec") or 0)
            if sector and part.get("start") is not None and part.get("partn"):
                # Linux sysfs exports partition start in 512-byte sectors.
                yield (core.guid(part["partuuid"]), int(part["partn"]),
                       int(part["start"]) * 512 // sector, int(part["size"]) // sector)


def online(item, parts):
    if not item.part:
        return True
    return [p for p in parts if p[0] == item.part] == [
        (item.part, item.number, item.start, item.length)]


@dataclass(frozen=True)
class Destination:
    plan: core.Plan
    entry: Entry
    current: bool

    @property
    def key(self):
        return core.bootkey(self.plan.index) + "-" + hashlib.sha256(self.plan.record).hexdigest()

    @property
    def title(self):
        return self.entry.label + "  ·  " + core.bootkey(self.plan.index) + ("  ·  当前" if self.current else "")

    @property
    def detail(self):
        items = []
        if self.entry.part:
            items.append("分区 " + self.entry.part[:8])
        if self.entry.loader:
            items.append(self.entry.loader)
        return "   ".join(items) or "固件启动项"


def destinations(fw):
    current = fw.get("BootCurrent")
    current = core.u16(current) if current is not None else None
    rows = []
    for i in core.boot_ids(fw):
        try:
            record = fw.get(core.bootkey(i))
        except OSError:
            continue
        item = parse_entry(record)
        if item:
            rows.append(Destination(core.Plan(i, record), item, current == i))
    if any(row.entry.part for row in rows):
        try:
            parts = list(partitions())
        except (OSError, ValueError, KeyError, TypeError, Stop, subprocess.SubprocessError) as exc:
            if all(row.entry.part for row in rows):
                raise Stop("无法核对启动分区。请检查磁盘和分区查询工具。") from exc
            parts = []
        rows = [row for row in rows if online(row.entry, parts)]
    require(rows, "没有找到可用的 UEFI 启动项。请确认磁盘已连接、启动项已启用且系统以 UEFI 模式启动。")
    return rows


@dataclass(frozen=True)
class Memory:
    current: int | None = None
    choices: tuple = ()
    backend: str = ""
    wmi: object = None
    reason: str = ""

    @property
    def values(self):
        return (0, *self.choices)

    def via_wmi(self, size):
        return bool(self.wmi and size and size != self.current and core.WMI_SIZE in (size, self.current))

    def allowed(self, size):
        return size in self.values and (not self.via_wmi(size) or self.wmi.ready)

    @property
    def labels(self):
        return ["保持不变"] + [core.capacity(n) + (" · WMI" if self.via_wmi(n) else "") for n in self.choices]

    @property
    def subtitle(self):
        if self.current is None:
            return self.reason or "未检测到兼容接口，可单独选择启动项"
        return "当前档位为 " + core.capacity(self.current)


def detect_memory():
    try:
        if sys.platform == "win32":
            device = core.AsusMemory()
            idx, table = device.probe()
            require(idx in table, "当前显存档位未知。")
            return Memory(table[idx], tuple(core.targets(table)), "atk"), device
        device = core.LinuxMemory()
        state = core.px13_wmi.capability()
        # The signed extension is restricted to its validated adapter even on multi-GPU hosts.
        if state.candidate and core.read_text(device.device / "device").lower() != "0x1586":
            state = core.px13_wmi.Capability(False, False, "当前设备不匹配扩展模块。")
        info = core.linux_options(device, state)
        return Memory(info.current, tuple(info.choices), "amd:" + str(device.device),
                      state if info.wmi else None), device
    except (OSError, ValueError, Stop, subprocess.SubprocessError) as exc:
        reason = str(exc) if isinstance(exc, Stop) else "未检测到兼容的显存接口"
        return Memory(reason=reason.rstrip("。") + "，仅切换启动项"), None


@dataclass(frozen=True)
class Request:
    index: int
    size: int
    off: bool
    stamp: str

    def __post_init__(self):
        require(type(self.index) is int and 0 <= self.index <= 65535 and
                type(self.size) is int and 0 <= self.size < 2**32 and type(self.off) is bool and
                type(self.stamp) is str and re.fullmatch("[0-9a-f]{64}", self.stamp), "启动参数无效。")

    def args(self):
        return [f"{self.index:04X}", str(self.size), "poweroff" if self.off else "reboot", self.stamp]

    @classmethod
    def decode(cls, args):
        require(len(args) == 4 and re.fullmatch("[0-9A-F]{4}", args[0]) and
                re.fullmatch("0|[1-9][0-9]{0,9}", args[1]) and args[2] in ("poweroff", "reboot"),
                "启动参数格式错误。")
        return cls(int(args[0], 16), int(args[1]), args[2] == "poweroff", args[3])


@dataclass(frozen=True)
class Menu:
    rows: list[Destination]
    memory: Memory
    order: tuple
    pending: int | None = None

    def destination(self, index):
        return core.exactly((r for r in self.rows if r.plan.index == index),
                            "所选启动项已失效。请重新打开程序并检查磁盘。")

    def request(self, index, size, off):
        target = self.destination(index)
        if self.pending is not None:
            raise Stop(f"已有一次性启动计划 {core.bootkey(self.pending)}，不会覆盖。")
        require(self.memory.allowed(size), "显存档位不可用，请重新选择或保持不变。")
        gpu = (self.memory.backend, self.memory.current, self.memory.choices,
               self.memory.via_wmi(size)) if size else ()
        stamp = digest(self.order, target.key, target.current, gpu, size, off)
        return Request(index, size, off, stamp)


def scan():
    fw = core.WinFirmware() if sys.platform == "win32" else core.LinuxFirmware()
    order = tuple(core.order(fw))
    rows = destinations(fw)
    memory, device = detect_memory()
    return Menu(rows, memory, order, core.bootnext(fw)), fw, device


def settings_path():
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "uma-boot-switch" / "preferences.json"


def read_settings(path):
    try:
        with path.open("rb") as handle:
            data = json.loads(handle.read(1024 * 1024 + 1))
        if (isinstance(data, dict) and data.get("version") == 1
                and all(isinstance(data.get(key), dict) for key in ("last", "profiles"))):
            return data
    except (OSError, ValueError, RecursionError):
        pass
    return {"version": 1, "last": {}, "profiles": {}}


def save_settings(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    out = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    try:
        with out:
            json.dump(data, out, indent=2, allow_nan=False)
            out.flush()
            os.fsync(out.fileno())
        os.replace(out.name, path)
    finally:
        Path(out.name).unlink(missing_ok=True)


class Preferences:
    """The departure system remembers a destination, each destination remembers its settings."""
    def __init__(self, menu, path=None):
        self.menu = menu
        self.path = path or settings_path()
        self.source = next((r.key for r in menu.rows if r.current), sys.platform)
        data = read_settings(self.path)
        last = data["last"].get(self.source)
        current = next((i for i, r in enumerate(menu.rows) if r.current), None)
        self.default = next((i for i, r in enumerate(menu.rows) if r.key == last), current)
        self.options = []
        for row in menu.rows:
            saved = data["profiles"].get(row.key)
            size, off = 0, False
            if isinstance(saved, dict):
                value = saved.get("mib")
                if type(value) is int and menu.memory.allowed(value):
                    size = value
                off = saved.get("poweroff") is True
            self.options.append((menu.memory.values.index(size), off))

    def choose(self, pos, capacity, off):
        require(type(pos) is int and 0 <= pos < len(self.menu.rows)
                and type(capacity) is int and 0 <= capacity < len(self.menu.memory.values)
                and type(off) is bool, "请选择有效的启动项、容量和电源操作。")
        return self.menu.request(self.menu.rows[pos].plan.index, self.menu.memory.values[capacity], off)

    def remember(self, request):
        row = self.menu.destination(request.index)
        require(request == self.menu.request(request.index, request.size, request.off), "选择已失效。")
        data = read_settings(self.path)
        data["last"][self.source] = row.key
        data["profiles"][row.key] = {"mib": request.size, "poweroff": request.off}
        save_settings(self.path, data)
        return data


class KeepMemory:
    """An explicit boot-only transaction. No hardware setter is available here."""
    def current(self):
        return 0


def power(off):
    if sys.platform == "win32":
        core.reboot_windows(off)
    else:
        subprocess.run([core.binary("systemctl"), "poweroff" if off else "reboot"], check=True)


def execute(request, *, before_power=None, allow_pending=False):
    """Only invoked after explicit submission. Recreate all state with the authorized process."""
    menu, fw, device = scan()
    require(request == menu.request(request.index, request.size, request.off),
            "启动顺序、启动项或显存配置已变化。请重新选择。")
    row = menu.destination(request.index)
    core.guard_entry(fw, row.plan)
    with ExitStack() as stack:
        if request.size and request.size != menu.memory.current:
            if menu.memory.via_wmi(request.size):
                stack.enter_context(core.px13_wmi.loaded())
                device = core.LinuxWmiMemory(menu.memory.current)
            old, table = device.probe()
            goal = core.memory_goal(old, table, request.size)
            require(table[old] == menu.memory.current, "显存接口报告的当前容量不同，未提交设置。")
        else:
            device, old, goal, table = KeepMemory(), 0, 0, None

        def recheck():
            require(tuple(core.order(fw)) == menu.order and fw.get(core.bootkey(request.index)) == row.plan.record,
                    "启动顺序或所选启动项发生变化。")
            if row.entry.part:
                require(online(row.entry, list(partitions())), "目标分区已断开或发生变化。")

        def finish():
            recheck()
            require(core.bootnext(fw) == request.index, "一次性启动项已变化。")
            if before_power:
                before_power()
            power(request.off)

        recheck()
        core.switch(fw, device, row.plan, old, goal, finish, allow_pending=allow_pending,
                    approved_mib=request.size, expected_sizes=table)


def cli():
    parser = argparse.ArgumentParser(description="列出 UEFI 入口和显存档位。默认只读。", allow_abbrev=False)
    parser.add_argument("--boot", metavar="HHHH", help="指定四位十六进制启动编号，含当前系统")
    parser.add_argument("--apply", action="store_true", help="立即执行所选设置并请求重启或关机")
    parser.add_argument("--poweroff", action="store_true", help="执行后关机")
    parser.add_argument("--target-mib", type=int, default=None, help="目标显存 MiB，省略保持不变")
    parser.add_argument("--allow-pending", action="store_true", help="允许华硕接口成功后在下次开机核实容量")
    parser.add_argument("--status", action="store_true", help="只读 Linux 当前显存")
    parser.add_argument("--check-wmi", action="store_true", help="仅查询受支持的已签名 WMI 扩展")
    args = parser.parse_args()
    try:
        if args.status or args.check_wmi:
            require(len(sys.argv) == 2 and sys.platform.startswith("linux"), "只读检查需单独在 Linux 下运行。")
            if args.status:
                print(core.linux_status())
            else:
                core.check_wmi()
            return 0
        require(args.boot is not None or not (args.apply or args.poweroff or args.allow_pending
                or args.target_mib is not None), "请用 --boot 明确指定启动目标。")
        menu = scan()[0]
        for row in menu.rows:
            print(row.title, "  ", row.detail)
        print(menu.memory.subtitle)
        print("预留显存   " + "、".join(menu.memory.labels))
        if menu.memory.wmi:
            print("WMI   " + menu.memory.wmi.message)
        if menu.pending is not None:
            print("已有一次性启动计划", core.bootkey(menu.pending))
        if args.boot is not None:
            require(re.fullmatch("[A-Fa-f0-9]{4}", args.boot), "启动编号必须为四位十六进制。")
            req = menu.request(int(args.boot, 16), args.target_mib or 0, args.poweroff)
            print("所选", menu.destination(req.index).title, core.capacity(req.size) if req.size else "保持不变",
                  "关机" if req.off else "重启")
            if args.apply:
                execute(req, allow_pending=args.allow_pending)
                return 0
        print("只读预览，未提交任何设置。")
        return 0
    except (Stop, ValueError, OSError, subprocess.SubprocessError) as exc:
        print("未完成。", exc, file=sys.stderr)
        return 2
