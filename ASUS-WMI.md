# ASUS WMI edition for Ubuntu

English · [简体中文](安装与验证.md) · Ubuntu amd64 · 1.5.1-1

> [!WARNING]
> **Switching to or from 96 GiB uses an ASUS-specific WMI interface when amdgpu omits that size.** The only hardware tested was an ASUS ProArt PX13 HN7306EA with BIOS 314 (`HN7306EA.314`), Ryzen AI Max+ 395, Radeon 8060S and 128 GiB of unified memory. **Use on other devices or configurations at your own risk.** Earlier hardware testing confirmed 96 GiB after reboot. Local signing and MOK enrollment were verified on hardware. The new one-time boot write in 1.5.1 was tested on isolated copies of boot entries.

Choose the generic edition for boot selection or native amdgpu sizes. The extension does not filter computers by product, board, BIOS version or GPU model. It needs the ASUS ATK WMI interface. The picker shows possible WMI choices before authorization. The module checks the actual firmware table, current setting and target after authorization. If a size is missing or the table changes, the operation stops.

## Install one Linux edition

Use Ubuntu amd64 with Secure Boot, shim validation and kernel lockdown enabled. Compare the download against the accompanying SHA256SUMS file. Review any removals proposed by APT. Only one edition can be installed at a time.

```bash
sudo apt install "linux-headers-$(uname -r)" ./uma-boot-switch-asus_1.5.1-1_amd64.deb
```

The package contains source and setup tools. Installation does not build or load a module, enroll a key, change VRAM or boot settings, or restart the computer. No prebuilt module, machine certificate, private key or MOK password is included.

## Set up ASUS WMI and MOK

Select a VRAM size marked **WMI** and click **Set up…**, or choose **Set up ASUS WMI and MOK** from the app launcher. Setup opens one terminal. After verifying a new request, it tries to schedule the current Linux entry for one boot. It does not load the module, change VRAM or restart the computer.

| First setup | Resume after an interruption, if needed |
| --- | --- |
| ![Set up builds and signs the module and requests key enrollment](docs/wmi-prepare-en.png) | ![Resume uses the signed module to request key enrollment](docs/wmi-enroll-en.png) |

The screenshots use simulated states. The power action stays disabled until the selected WMI path is ready.

1. **Complete setup in the same terminal.** Enter your system login password if prompted. The app builds the module for the running kernel, signs it with a one-time key and verifies the signature. Check and record the certificate fingerprints. When mokutil prompts you, enter the same temporary MOK password twice. Use 8 to 16 letters and digits. You will need this password after restarting.
2. **Wait for both the key and boot results.** “Public key submitted and verified” means the request is pending. The app identifies the current Linux shim entry from `BootCurrent`, independently of your saved boot choice. It reads back `BootNext` and checks that `BootOrder` is unchanged.
3. **Save your work and restart manually.** If you see “Next boot only: Linux”, restart normally, even if Windows is the default. The tool preserves any other pending one-time boot. If prompted to select Linux manually, check the output of `efibootmgr` and use the firmware menu to start the same Linux entry. This also applies if the shim entry, GPT partition or write could not be verified. Do not submit the key again.
4. **Finish enrollment at startup.** Follow the prompt to open MOK Manager. Choose **Enroll MOK**, view the certificate and compare its fingerprint with your local record. If it matches, choose **Continue → Yes**, enter the temporary MOK password and select **Reboot**. Stop if the fingerprint differs.
5. **Check the status back in Linux.** Reopen the app or run the second command below to confirm enrollment. Setup leaves your VRAM and power choices unapplied. Save your work before authorizing a switch. After validation there is no second confirmation. Check the actual VRAM size after boot.

The first command opens the same setup from a regular user terminal. The other two commands read the driver’s current VRAM report and verify the local module.

```bash
python3 -I -S -B /usr/lib/uma-boot-switch-asus/launcher.py --enroll-mok
python3 -I -S -B /usr/lib/uma-boot-switch-asus/switch.py --status
python3 -I -B /usr/lib/uma-boot-switch-asus/wmi/verify.py
```

## Updates and recovery

- **Interrupted after signing** — If no request is pending, select a WMI size again and click **Resume…** to reuse the signed module.
- **Already pending** — Check the list with `sudo mokutil --list-new --short`. Do not resubmit the request. An upgrade does not schedule a boot for an existing request. Start Linux manually to finish enrollment.
- **Upgrading from 1.5.0** — The kernel module source is unchanged in 1.5.1. A valid signed build on the same kernel needs no rebuild or repeat enrollment. When upgrading from 1.4.x, run setup and enroll the new key.

Builds are stored under `/var/lib/uma-boot-switch-asus/` by kernel release and source digest. Repeat preparation and enrollment whenever either changes. Builds do not run automatically. Missing headers or incompatible kernel APIs may prevent a build. Keep a working kernel available. You can still select a boot entry with **Keep current**.

Uninstalling does not revoke enrolled keys or delete local builds. Keep those files private and enroll only the certificate you generated and verified locally. See [Ubuntu Secure Boot](https://documentation.ubuntu.com/security/security-features/platform-protections/secure-boot/) and [Linux kernel module signing](https://docs.kernel.org/admin-guide/module-signing.html).

Both Linux editions use `~/.config/uma-boot-switch/preferences.json` or `$XDG_CONFIG_HOME/uma-boot-switch/preferences.json` when set. Windows uses `HKEY_CURRENT_USER\Software\UmaBootSwitch`. Each OS remembers the last destination for each source and the VRAM and power choices for each destination.

The app uses MITNC-1.0. The WMI kernel module and its support files use GPL-2.0-only. Both licenses are installed in `/usr/share/doc/uma-boot-switch-asus/`.
