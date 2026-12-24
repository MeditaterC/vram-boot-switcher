# ASUS WMI Edition · Ubuntu

English · [简体中文](安装与验证.md) · Ubuntu amd64 · 1.5.1-1

> [!WARNING]
> **Uses an ASUS-specific WMI interface to switch to or from 96 GiB when `amdgpu` omits it.** Hardware testing was limited to an ASUS ProArt PX13 HN7306EA (BIOS `HN7306EA.314`, Ryzen AI Max+ 395, Radeon 8060S, 128 GiB unified memory). **Use on other devices at your own risk.** There is no model or BIOS allowlist; after authorization, the module verifies the live firmware table and stops if a size is missing or the table changes.

If you only need boot selection or native `amdgpu` VRAM sizes, use the generic edition instead.

## Install

Requires Ubuntu amd64 with [Secure Boot](https://documentation.ubuntu.com/security/security-features/platform-protections/secure-boot/), shim validation, and kernel lockdown enabled. Verify `SHA256SUMS` before installing. Only one Linux edition can be installed at a time.

```bash
sudo apt install "linux-headers-$(uname -r)" ./uma-boot-switch-asus_1.5.1-1_amd64.deb
```

Installation only unpacks source and setup tools—it does not build or load a module, enroll a key, change VRAM/boot settings, or restart the computer.

## Set Up ASUS WMI & MOK

Select a **WMI** VRAM size and click **Set up…**, or launch **Set up ASUS WMI and MOK** from the app menu.

| First setup | Resume after interruption |
| --- | --- |
| ![Build, sign, and submit MOK key](docs/wmi-prepare-en.png) | ![Resume key enrollment for signed module](docs/wmi-enroll-en.png) |

1. **Build, sign, and submit in the same terminal.** Enter your login password if prompted. Record the printed certificate fingerprint, then enter the same temporary MOK password (8–16 letters/digits) twice for `mokutil`.
2. **Wait for results and restart manually.** After verifying the key request, the tool tries to set one-time `BootNext` to the current Linux shim without changing `BootOrder` (and without touching VRAM or auto-restarting). If it reports **Next boot only: Linux**, restart normally; otherwise (or if another one-time boot is pending), select Linux manually at boot. Do not resubmit the key.
3. **Confirm in MOK Manager.** Choose **Enroll MOK**, verify the certificate fingerprint matches your record (abort if it differs), then choose **Continue → Yes**, enter the temporary MOK password, and select **Reboot**.
4. **Verify back in Linux.** Reopen the app or run the commands below to confirm enrollment. Setup does not apply VRAM or power actions—save your work before switching, and verify VRAM after reboot.

```bash
python3 -I -S -B /usr/lib/uma-boot-switch-asus/launcher.py --enroll-mok   # Run setup from terminal
python3 -I -S -B /usr/lib/uma-boot-switch-asus/switch.py --status         # Read-only VRAM check
python3 -I -B /usr/lib/uma-boot-switch-asus/wmi/verify.py                 # Verify local signed module
```

## Updates, Recovery & Notes

- **Interrupted after signing:** If no request is pending, select a WMI size and click **Resume…** to reuse the signed module.
- **Request already pending:** Inspect with `sudo mokutil --list-new --short` and boot Linux manually to finish enrollment; do not resubmit.
- **Upgrades & kernel updates:** Upgrading from 1.5.0 on the same kernel needs no rebuild or re-enrollment. Upgrading from 1.4.x, or changing the kernel or module source, requires running setup again (no auto-rebuild; local builds live under `/var/lib/uma-boot-switch-asus/`). Keep a working kernel available.
- **Uninstall & security:** Uninstalling does not revoke enrolled keys or delete `/var/lib/uma-boot-switch-asus/`. Keep local build files private and only enroll certificates you generated and verified locally (see [Linux kernel module signing](https://docs.kernel.org/admin-guide/module-signing.html)).
- **Licenses:** App uses `MITNC-1.0`; WMI module and helpers use `GPL-2.0-only` (copies installed in `/usr/share/doc/uma-boot-switch-asus/`).
