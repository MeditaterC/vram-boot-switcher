<img src="assets/uma-boot-switch.svg" align="right" width="56" height="56" alt="">

# VRAM & Boot Switcher

English · [简体中文](README.zh-CN.md) · [Download v1.5.1](https://github.com/MeditaterC/vram-boot-switcher/releases/tag/v1.5.1) · [Checksums](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/SHA256SUMS)

**For gfx1151 devices. Choose a UEFI boot entry and reserved VRAM together, then restart or shut down.** For example, reserve 64 GiB when booting Windows for a GPU workload and 512 MiB when returning to Linux. The app remembers each destination’s settings. You can also change VRAM for the current system or select a boot entry on its own.

| Windows · WinForms | Linux · GTK 4 |
| --- | --- |
| ![Windows Boot Manager, 64 GiB and Restart in WinForms](docs/windows-en.png) | ![Windows Boot Manager, 64 GiB and Restart in GTK](docs/linux-en.png) |

Both windows use example entries. The Windows preview was rendered with Mono. The app displays Simplified Chinese on Simplified Chinese desktops and English everywhere else. Firmware entry names keep their original spelling.

## New in 1.5.1 · ASUS WMI edition

- **Build, sign and submit the key in one terminal.** Select a WMI size and click **Set up…**. If setup stops after signing but before the MOK request is submitted, click **Resume…**.
- **Boot Linux once for enrollment.** After verifying a new request, the app tries to set `BootNext` to the current Linux shim entry. Wait for the result, restart manually and choose **Enroll MOK**. The default boot order stays unchanged. If another one-time boot is pending or the entry cannot be verified, follow the prompt to select Linux manually.

Valid signatures and enrolled keys from 1.5.0 carry over on the same kernel. If a request is already pending, boot Linux manually without resubmitting it. [MOK enrollment steps and screenshots](https://github.com/MeditaterC/vram-boot-switcher/blob/v1.5.1/ASUS-WMI.md)

## Choose a download

| Platform | File | VRAM control |
| --- | --- | --- |
| Windows | [UMA-Boot-Switch.exe](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/UMA-Boot-Switch.exe) | ASUS ATKACPI devices that report a compatible size table |
| Debian / Ubuntu | [uma-boot-switch_1.5.1-1_all.deb](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/uma-boot-switch_1.5.1-1_all.deb) | Sizes reported by the amdgpu UMA driver |
| Ubuntu amd64 with Secure Boot | [uma-boot-switch-asus_1.5.1-1_amd64.deb](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/uma-boot-switch-asus_1.5.1-1_amd64.deb) | Native sizes plus an optional ASUS WMI module for 96 GiB · [Setup guide](https://github.com/MeditaterC/vram-boot-switcher/blob/v1.5.1/ASUS-WMI.md) |

> [!WARNING]
> **The Linux extension uses an ASUS-specific WMI interface to switch to or from 96 GiB when amdgpu omits that size.** Hardware testing of this path was limited to the ASUS ProArt PX13 HN7306EA, BIOS 314 (`HN7306EA.314`), Ryzen AI Max+ 395, Radeon 8060S and 128 GiB of unified memory. **Use on other devices or configurations at your own risk.** There is no model or BIOS allowlist. A WMI option in the picker is a candidate. After authorization, the module checks the actual firmware table and stops if either size is missing or the table changes.

All editions require UEFI boot variables. Boot selection works without a compatible VRAM interface. Compare your download with the [SHA-256 checksums](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/SHA256SUMS) from this release.

- **Windows** requires .NET Framework 4.7.2 or later. Run the unsigned, single-file EXE from a trusted folder and approve UAC. No installer, Python or PowerShell is required.
- **Generic Linux** requires Python 3.10+, GTK 4, libadwaita 1.4+, systemd and polkit. Run the command below in the download directory, then open **VRAM & Boot Switcher** from the app menu. No kernel module or MOK enrollment is needed.
- **ASUS WMI** requires the running kernel’s headers. Install only one Linux edition. The extension includes source and locally builds and signs the module on request. When upgrading from 1.4.x, [prepare the module and enroll its new public key](https://github.com/MeditaterC/vram-boot-switcher/blob/v1.5.1/ASUS-WMI.md). Keep Secure Boot enabled.

```bash
sudo apt install ./uma-boot-switch_1.5.1-1_all.deb
```

## Switch systems

1. Choose **Next boot**. The current entry is marked **Current**. Boot numbers distinguish entries with identical names. On first use, select a target manually if the current entry cannot be identified.
2. Choose **Reserved VRAM** or leave **Keep current** selected. This is the default for a new destination. Changing the target restores its last saved size and power action.
3. Choose **Restart** or **Shut down**. Shutdown still schedules the selected entry for the next power-on. Keep the target disk connected.
4. **Save your work before clicking Restart now or Shut down now.** Linux requests administrator authorization at this point. Windows requests it when the app opens. After validation, the action runs immediately without a second prompt. Canceling the picker discards your edits.

### What changes

- The app sets [UEFI BootNext](https://uefi.org/specs/UEFI/2.10/03_Boot_Manager.html) for one boot, even for the current entry. It checks the selected record, the disk for GPT entries and the boot order. It leaves `BootOrder` unchanged and stops if another one-time boot is pending.
- Systems sharing a GRUB, systemd-boot or Windows Boot Manager entry still share its boot menu. Firmware may skip the hotkey menu or fall back to its default order if the selected entry cannot load.
- **VRAM can persist across boots.** ASUS firmware can acknowledge a change while reporting the previous size until the next boot. Verify VRAM after boot. If a write, readback or power request fails, the app attempts to roll back its changes. Check VRAM and `BootNext` before retrying. A blocked shutdown or a delayed firmware update can prevent a complete rollback.

### Where preferences are stored

| Edition | Current user’s settings | Contents |
| --- | --- | --- |
| Windows EXE | `HKEY_CURRENT_USER\Software\UmaBootSwitch` | `Last-…` stores the last destination per source. `Target-…` stores the size in MiB and power action for that destination. |
| Both Linux editions | `~/.config/uma-boot-switch/preferences.json` or `$XDG_CONFIG_HOME/uma-boot-switch/preferences.json` when set | `last` stores destinations by source. `profiles` stores `mib` and `poweroff` per destination. |

Only the submitted destination is saved. The boot number and a digest of the entry distinguish duplicate names and reused numbers. A missing size reverts to **Keep current**. Windows stores no settings beside the EXE. Windows and Linux keep separate per-user preferences. Opening the app does not trigger a switch. Clearing preferences does not undo firmware settings or revoke keys.

## Check and build from source

The following Linux commands are read-only. Use your actual boot number in place of `0001`. The CLI writes only with both `--boot` and `--apply` and does not save GUI preferences.

```bash
python3 -I -S -B switch.py
python3 -I -S -B switch.py --status
python3 -I -S -B switch.py --boot 0001 --target-mib 512 --poweroff
```

Run builds and tests as a regular user from the repository root. The Windows build uses Mono, mcs, .NET 4.7.2 reference assemblies, Python 3, Pillow, rsvg-convert, cpp and x86_64-w64-mingw32-windres.

| Task | Command |
| --- | --- |
| Build the generic Linux DEB | `python3 -I -B build_ubuntu.py` |
| Build both Linux DEBs | `python3 -I -B build_ubuntu.py --with-wmi` |
| Build the standalone Windows EXE | `bash windows/build.sh` |
| Run Python and packaging tests | `python3 -B -m unittest -q` |
| Test GTK with PyGObject and gtk4-broadwayd | `python3 -I -B wmi/tests/headless.py` |
| Test Windows logic with Mono | `python3 -I -B windows/test.py` |
| Test WinForms with Xvfb, xauth and libgdiplus | `xvfb-run -a python3 -I -B windows/test.py --gui` |

Automated checks use simulated devices. WinForms layout tests cover 100%–400% scaling, small screens and repeated DPI changes. Scaling was also checked on Windows with the 1.5.0 preview. The final build’s UAC, monitor changes, firmware writes and power actions have not been retested on native Windows.

## Licenses

- The application and files outside `wmi/` use [MITNC-1.0 (MIT + NO CLAUDE)](https://github.com/MeditaterC/vram-boot-switcher/blob/v1.5.1/LICENSE). Section 2 excludes specific parties including Anthropic. Other licensees may use, modify and sell the software subject to the license and redistribution terms.
- The [kernel module, build helpers and tests under wmi/](https://github.com/MeditaterC/vram-boot-switcher/tree/v1.5.1/wmi) use [GPL-2.0-only](https://github.com/MeditaterC/vram-boot-switcher/blob/v1.5.1/wmi/COPYING). MITNC-1.0 restrictions do not apply to that directory.
