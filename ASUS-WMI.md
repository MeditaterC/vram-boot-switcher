# ASUS WMI edition for Ubuntu

English · [简体中文](https://github.com/MeditaterC/vram-boot-switcher/blob/v1.5.0/安装与验证.md) · [Download v1.5.0](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.0/uma-boot-switch-asus_1.5.0-1_amd64.deb)

> [!WARNING]
> **Switching to or from 96 GiB uses an ASUS-specific WMI interface when amdgpu omits that size.** The only hardware tested was an ASUS ProArt PX13 HN7306EA with BIOS 314 (`HN7306EA.314`), Ryzen AI Max+ 395, Radeon 8060S and 128 GiB of unified memory. **Use on other devices or configurations at your own risk.** Earlier hardware testing confirmed 96 GiB after reboot. The new module and local signing workflow in 1.5.0 were tested with simulated firmware.

Choose the generic edition for boot selection or native amdgpu sizes. The extension does not filter computers by product, board, BIOS version or GPU model. It needs the ASUS ATK WMI interface. The picker shows possible WMI choices before authorization. The module checks the actual firmware table, current setting and target after authorization. If a size is missing or the table changes, the operation stops.

## Install one Linux edition

Use Ubuntu amd64 with Secure Boot, shim validation and kernel lockdown enabled. Compare the download against [SHA256SUMS](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.0/SHA256SUMS). Review any removals proposed by APT. Only one edition can be installed at a time.

```bash
sudo apt install "linux-headers-$(uname -r)" ./uma-boot-switch-asus_1.5.0-1_amd64.deb
```

The package contains source and setup tools. Installation does not build or load a module, enroll a key, change VRAM or boot settings, or restart the computer. No prebuilt module, machine certificate, private key or MOK password is included.

## Prepare ASUS WMI module

| 1. Build and sign locally | 2. Enroll the public key |
| --- | --- |
| ![The Prepare ASUS WMI module row appears with the WMI size selected](docs/wmi-prepare-en.png) | ![The Enroll MOK certificate row appears after a local build](docs/wmi-enroll-en.png) |

The screenshots use simulated states. The power action stays disabled until the selected WMI path is ready.

1. **Prepare…** Select a size marked **WMI** in the app or choose **Prepare ASUS WMI module or enroll MOK certificate** from the app launcher’s actions. Confirm the local build and authenticate in the terminal. The tool builds and signs the ASUS WMI module on this computer for the running kernel. **This step will not enroll a key, load the module, change VRAM or boot settings, or restart the computer.**
2. **Enroll…** Record the SHA-256 certificate fingerprint printed after the build. Reopen the app, select the WMI size again and compare the fingerprint before submitting the public key. Each build uses a new one-time signing key. Only the signed module, public certificate and integrity manifest are retained.
3. **Enroll MOK** Authenticate locally. When mokutil asks, enter the same temporary MOK password twice. Restart into Linux manually when ready. Confirm the certificate on the firmware enrollment screen using that password. If enrollment is already pending, do not submit it again.
4. **Verify** Reopen the app and check the status. Save your work before authorizing a switch. There is no second confirmation for a switch. The firmware may still report the old size immediately after accepting a request. Verify the actual size after boot.

The first command opens the same setup from a regular user terminal. The other two commands read the driver’s current VRAM report and verify the local module.

```bash
python3 -I -S -B /usr/lib/uma-boot-switch-asus/launcher.py --enroll-mok
python3 -I -S -B /usr/lib/uma-boot-switch-asus/switch.py --status
python3 -I -B /usr/lib/uma-boot-switch-asus/wmi/verify.py
```

## Updates and recovery

**Upgrading to 1.5.0 requires a new local build and MOK enrollment.** The module source changed. Builds are stored under `/var/lib/uma-boot-switch-asus/` by kernel release and source digest. Repeat preparation and enrollment whenever either changes. Builds do not run automatically. Missing headers or incompatible kernel APIs may prevent a build. Keep a working kernel available. You can still select a boot entry with **Keep current**.

Uninstalling does not revoke enrolled keys or delete local builds. Keep those files private and enroll only the certificate you generated and verified locally. See [Ubuntu Secure Boot](https://documentation.ubuntu.com/security/security-features/platform-protections/secure-boot/) and [Linux kernel module signing](https://docs.kernel.org/admin-guide/module-signing.html).

Both Linux editions use `~/.config/uma-boot-switch/preferences.json` or `$XDG_CONFIG_HOME/uma-boot-switch/preferences.json` when set. Windows uses `HKEY_CURRENT_USER\Software\UmaBootSwitch`. Each OS remembers the last destination for each source and the VRAM and power choices for each destination.

The app uses MITNC-1.0. The WMI kernel module and its support files use GPL-2.0-only. Both licenses are installed in `/usr/share/doc/uma-boot-switch-asus/`.
