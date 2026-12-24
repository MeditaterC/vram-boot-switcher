<img src="assets/uma-boot-switch.svg" align="right" width="56" height="56" alt="">

# VRAM & Boot Switcher

English · [简体中文](README.zh-CN.md) · [Releases (v1.5.1)](https://github.com/MeditaterC/vram-boot-switcher/releases/tag/v1.5.1) · [SHA256SUMS](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/SHA256SUMS)

**Pick your next UEFI boot entry and reserved VRAM in one step, then restart or shut down.** Built for AMD Strix Halo (`gfx1151`) and compatible UEFI devices—for example, allocate 64 GiB when booting into Windows and 512 MiB when returning to Linux. Remembers settings per boot target, and also supports changing VRAM or boot entry independently.

| Windows · WinForms | Linux · GTK 4 |
| --- | --- |
| ![Windows preview](docs/windows-en.png) | ![Linux preview](docs/linux-en.png) |

## Download & Install

All editions require UEFI boot variables (boot switching works even without a compatible VRAM interface). Verify downloads against [SHA256SUMS](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/SHA256SUMS).

| Platform | Download | VRAM Support | Requirements |
| --- | --- | --- | --- |
| Windows | [UMA-Boot-Switch.exe](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/UMA-Boot-Switch.exe) | ASUS ATKACPI size table | .NET Framework 4.7.2+, UAC (standalone EXE) |
| Debian / Ubuntu | [uma-boot-switch_1.5.1-1_all.deb](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/uma-boot-switch_1.5.1-1_all.deb) | Native `amdgpu` UMA sizes | Python 3.10+, GTK 4, libadwaita 1.4+, systemd, polkit |
| Ubuntu amd64 (Secure Boot) | [uma-boot-switch-asus_1.5.1-1_amd64.deb](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/uma-boot-switch-asus_1.5.1-1_amd64.deb) | Native sizes + optional ASUS WMI for 96 GiB ([Setup Guide](https://github.com/MeditaterC/vram-boot-switcher/blob/main/ASUS-WMI.md)) | Above + matching `linux-headers` & Secure Boot |

```bash
# Generic Linux edition (install only one Linux edition)
sudo apt install ./uma-boot-switch_1.5.1-1_all.deb
```

> [!WARNING]
> **The Ubuntu ASUS WMI edition uses an ASUS-specific WMI interface to switch to or from 96 GiB when `amdgpu` omits it.** Hardware testing was limited to an ASUS ProArt PX13 HN7306EA (`HN7306EA.314`, Ryzen AI Max+ 395, 128 GiB). **Use on other devices at your own risk.** See [ASUS-WMI.md](https://github.com/MeditaterC/vram-boot-switcher/blob/main/ASUS-WMI.md) for local module signing and **Enroll MOK** steps.

## Usage

1. Choose **Next boot**, **Reserved VRAM** (or **Keep current**), and **Restart** or **Shut down**.
2. Save your work, then click **Restart now** / **Shut down now**. Once authorized and validated, the action runs immediately with no second prompt.

**Notes:**
- Uses one-time `UEFI BootNext` without modifying `BootOrder`; stops if another one-time boot is already pending.
- VRAM changes can persist across boots, and ASUS firmware may report the new size only after reboot—verify after boot.
- Per-user preferences are stored separately in `HKCU\Software\UmaBootSwitch` (Windows) and `~/.config/uma-boot-switch/preferences.json` or `$XDG_CONFIG_HOME` (Linux). UI uses Simplified Chinese on Simplified Chinese desktops and English elsewhere.

## CLI & Build from Source

```bash
# Read-only Linux checks (writes require both --boot and --apply)
python3 -I -S -B linux/switch.py
python3 -I -S -B linux/switch.py --status

# Build packages & run tests (as a regular user from repo root)
python3 -I -B linux/build_ubuntu.py        # Generic .deb (add --with-wmi for both)
bash windows/build.sh                      # Standalone Windows EXE (requires Mono, Pillow, rsvg-convert, mingw-w64 windres)
python3 -B -m unittest -q                  # Python & packaging tests
python3 -I -B windows/test.py              # Windows logic tests (add --gui under xvfb-run for WinForms)
```

## Licenses

- Application & files outside `wmi/`: [MITNC-1.0 (MIT + NO CLAUDE)](https://github.com/MeditaterC/vram-boot-switcher/blob/main/LICENSE) (Section 2 excludes Anthropic and its affiliates).
- Kernel module, helpers & tests in [`wmi/`](https://github.com/MeditaterC/vram-boot-switcher/tree/main/wmi): [GPL-2.0-only](https://github.com/MeditaterC/vram-boot-switcher/blob/main/wmi/COPYING) (MITNC-1.0 does not apply).
