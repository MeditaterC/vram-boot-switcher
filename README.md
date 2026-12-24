# VRAM & Boot Switcher

English · [简体中文](README.zh-CN.md) · [Download the latest release](https://github.com/MeditaterC/vram-boot-switcher/releases/latest)

**Set reserved VRAM and choose the next OS in one step.** On a multi-boot PC, you might want 64 GiB of VRAM for a Windows workload and 512 MiB when you return to Linux. The app remembers each boot entry’s settings. You can also boot the current system with a different VRAM reservation, or switch systems without changing VRAM.

![The Linux window set to start Windows Boot Manager with 64 GiB of reserved VRAM, using simulated entries](docs/linux-en.png)

## Get started

| Platform | Download | VRAM control |
| --- | --- | --- |
| Windows | [Single EXE](https://github.com/MeditaterC/vram-boot-switcher/releases/latest/download/UMA-Boot-Switch.exe) · .NET Framework 4.7.2 or later | Compatible ASUS ATKACPI devices that report a size table |
| Debian / Ubuntu | [Generic DEB](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.4.1/uma-boot-switch_1.4.1-1_all.deb) · GTK 4, libadwaita 1.4+, Python 3.10+, systemd and polkit | The UMA sizes offered by amdgpu |
| Ubuntu amd64 | [ASUS WMI DEB](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.4.1/uma-boot-switch-asus_1.4.1-1_amd64.deb) · [Setup and MOK enrollment](ASUS-WMI.md) | ASUS proprietary WMI interface for switching to or from 96 GiB |

**The ASUS WMI path has only been tested on the ASUS ProArt PX13 HN7306EA, BIOS 314 (`HN7306EA.314`), 128 GiB.** Choose one Linux edition. The ASUS DEB contains the driver source and builds and signs it on your machine when you request setup. Keep Secure Boot enabled. Other models and firmware versions are blocked.

All editions require access to UEFI boot variables. Boot selection works without a supported VRAM interface. You can check the downloaded files against `SHA256SUMS` on the [release page](https://github.com/MeditaterC/vram-boot-switcher/releases/latest).

**Windows** — Run `UMA-Boot-Switch.exe` from a trusted location. Approve UAC to read the boot entries. The executable is unsigned and needs no installer or companion files.

**Generic Linux edition** — From the download directory, run the command below, then open **VRAM & Boot Switcher** from the app menu.

```bash
sudo apt install ./uma-boot-switch_1.4.1-1_all.deb
```

The generic package needs no module or MOK enrollment. The two public Linux editions and the previous private build are mutually exclusive. You can keep a working private build. The [ASUS edition](ASUS-WMI.md) requires a new local signing identity.

## Choose a system and VRAM size

1. Select a UEFI entry under **Next boot**. The boot number distinguishes entries with the same name. The app starts with the current entry if known. If it cannot identify that entry, choose one manually.
2. Select **Reserved VRAM** or leave it at **Keep current**. The available sizes depend on the hardware, firmware and driver.
3. Choose **Restart** or **Shut down**. Shutting down also sets the target for the next power-on. Keep the target disk connected.
4. **Save your work first.** Linux applies your choices after authorization and validation. Windows applies them when you click **Restart now** or **Shut down now**. There is no second confirmation. Canceling the selection window leaves your settings unchanged.

The app uses Chinese on Simplified Chinese desktops and English for every other display language, including Traditional Chinese. Names supplied by the firmware are preserved.

## What persists

- The app sets UEFI `BootNext` once, even for the current entry. It checks that `BootOrder` stays unchanged and stops if another one-time boot is pending. Systems behind the same GRUB or other boot manager still share that entry. Firmware may fall back to its default order if it cannot load the target.
- **VRAM settings can persist across boots.** Some firmware accepts a change before reporting the new value. Check VRAM after boot. If a write, readback or power request fails, the app attempts to roll back. Verify VRAM and `BootNext` before trying again.

### Where your preferences are stored

| Edition | Current user’s settings | Values |
| --- | --- | --- |
| Windows standalone EXE | `HKEY_CURRENT_USER\Software\UmaBootSwitch` | `Last-…` remembers the destination for each source. `Target-…` stores the VRAM size in MiB and restart or shutdown choice per destination. |
| Linux, generic and ASUS WMI | `~/.config/uma-boot-switch/preferences.json` by default. If `XDG_CONFIG_HOME` is set, use `$XDG_CONFIG_HOME/uma-boot-switch/preferences.json`. | `last` maps each source to its last destination. `profiles` stores `mib` and `poweroff` for each destination. |

The app saves choices when you submit a switch. Canceling the window does not save edits. Windows and Linux keep separate preferences per user. Both Linux editions use the same file. There is no configuration file next to the EXE. Preferences only prefill the window. A missing VRAM size reverts to **Keep current**. Clearing preferences does not change firmware settings or enrolled keys.

## Build and test

Run these commands as an ordinary user from the source directory. The tests use simulated devices.

| Task | Command |
| --- | --- |
| Build the generic Linux package | `python3 -I -B build_ubuntu.py` |
| Build both Linux editions from a clean checkout | `python3 -I -B build_ubuntu.py --with-wmi` |
| Build the single Windows executable with Mono, mcs and .NET 4.7.2 reference assemblies | `bash windows/build.sh` |
| Run Python tests | `python3 -B -m unittest -q` |
| Test GTK with PyGObject and gtk4-broadwayd | `python3 -I -B wmi/tests/headless.py` |
| Test Windows logic with Mono | `python3 -I -B windows/test.py` |
| Test WinForms with Xvfb, xauth and libgdiplus | `xvfb-run -a python3 -I -B windows/test.py --gui` |

The WinForms checks run under Mono. Native Windows boot behavior still needs testing for this release.

For a read-only Linux inventory, run `python3 -I -S -B switch.py`. Add `--status` to see the driver’s current VRAM report. See the [Chinese guide](README.zh-CN.md) for more examples.

## Optional module and licenses

The optional [ASUS WMI module](wmi/) is built locally for the running kernel. See [ASUS setup](ASUS-WMI.md). The repository includes its source and tests. Signed modules, enrollment certificates and private keys are excluded.

- The user-space application and project files outside `wmi/` use [MITNC-1.0 (MIT + NO CLAUDE)](LICENSE). It excludes Anthropic and other parties defined in Section 2. Other licensees may use, modify and sell the software subject to the notice and redistribution terms.
- The kernel module, build tools and tests under `wmi/` use [GPL-2.0-only](wmi/COPYING). The MITNC-1.0 restrictions do not apply to them.
