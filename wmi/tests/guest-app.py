# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the packaged Python transaction and real sysfs inside our diskless VM."""
from pathlib import Path
import sys

dmi = Path("/sys/class/dmi/id")
if (not Path("/px13-guest-release").is_file() or
        (dmi / "product_version").read_text().strip() != "PX13-TEST" or
        (dmi / "bios_vendor").read_text().strip() != "TEST"):
    sys.exit(125)
profile = (dmi / "product_sku").read_text().strip()
if profile not in ("app", "approllback", "appreject", "apppending"):
    sys.exit(125)

sys.path.append("/usr/lib/uma-boot-switch-asus")
import switch as core

seen = []


def simulated_power():
    seen.append(mem.current())
    if profile == "approllback":
        raise OSError("deliberate guest failure")


mem = core.LinuxWmiMemory(512)
old, sizes = mem.probe()
assert old == 512 and core.memory_goal(old, sizes, 98304) == 98304
try:
    core.switch(None, mem, None, old, 98304, simulated_power, approved_mib=98304,
                expected_sizes=sizes, allow_pending=profile == "apppending")
except core.Stop as exc:
    if profile == "approllback":
        assert "deliberate guest failure" in str(exc) and seen == [98304]
    elif profile == "appreject":
        assert "WMI" in str(exc) and not seen
    else:
        raise
    assert mem.current() == 512
else:
    assert profile in ("app", "apppending")
    assert seen == [98304 if profile == "app" else 512]
print("PX13-VM packaged application, simulated power", profile, seen, "last", mem.current())
