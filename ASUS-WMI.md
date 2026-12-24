# ASUS WMI edition for Ubuntu

**Hardware testing is limited to the ASUS ProArt PX13 HN7306EA with BIOS 314 (`HN7306EA.314`) and 128 GiB of memory.** This edition uses an ASUS proprietary WMI firmware interface. The hardware tests covered the 96 GiB transition on this configuration. The new local build and signing workflow has been tested offline and in simulation. Other models, BIOS versions, memory layouts and kernel versions have not been validated on hardware.

Use this edition if the AMD driver omits the 96 GiB option. A supported firmware table and a matching local module are required to enter or leave that size. The app checks the system model, board, BIOS and ATK interface. The kernel module also validates the complete live table before accepting a request. An unsupported device cannot use this WMI path. Choose the generic edition for ordinary boot selection and driver-provided UMA sizes.

## Install one edition

[Download the ASUS WMI DEB](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.4.1/uma-boot-switch-asus_1.4.1-1_amd64.deb) and compare it with `SHA256SUMS` in the release. The package is for Ubuntu amd64 with Secure Boot, shim and kernel lockdown enabled. It conflicts with the generic and previous private editions. Review the proposed package removals before confirming. If a private signed build already works, you can keep it. Its enrolled certificate will not authorize a new local build.

```bash
sudo apt install "linux-headers-$(uname -r)" ./uma-boot-switch-asus_1.4.1-1_amd64.deb
```

The DEB contains source and build tools for the app. It does not include a prebuilt driver, a machine certificate, a private key or a MOK password. There is no package installation hook to enroll keys, load modules, change VRAM, set a boot target or restart the system.

## Prepare and enroll

1. In the application menu, open **Prepare ASUS WMI or enroll MOK** from the launcher’s actions. Alternatively, select a VRAM transition marked **WMI** in the app and click **Prepare…**. This action builds and signs the driver on this machine using the running kernel’s headers.
2. Note the SHA-256 fingerprint printed by the local builder. Reopen the app and choose **Enroll…**. Check the fingerprint against the one you recorded before submitting the public key. A new one-time signing key is generated locally. Only the signed driver, public certificate and integrity manifest are retained.
3. Authenticate locally, then enter the same temporary MOK password twice when prompted by mokutil. Restart manually into Linux when ready. In the firmware enrollment screen, select **Enroll MOK**, verify the certificate and confirm with the temporary password. If enrollment is pending, do not import it again.
4. Reopen the app and verify the status. Save your work before authorizing a switch. There is no second switch confirmation. Always check VRAM on the next boot. The firmware may acknowledge a change while still reporting the old size.

To start the same setup from a regular user terminal, run the first command below. The other two commands only inspect VRAM and verify the prepared module.

```bash
python3 -I -S -B /usr/lib/uma-boot-switch-asus/launcher.py --enroll-mok
python3 -I -S -B /usr/lib/uma-boot-switch-asus/switch.py --status
python3 -I -B /usr/lib/uma-boot-switch-asus/wmi/verify.py
```

## Kernel changes and recovery

The app selects a root-owned directory under `/var/lib/uma-boot-switch-asus/` by kernel release and driver source digest. Only matching, verified files may be used. The kernel or module sources changing requires preparing a new build and enrolling its new key. There is no automatic rebuild. A missing header package or an incompatible kernel API can prevent the build. Retain a known working kernel and use boot-only mode if the extension is unavailable.

Removing the package does not revoke an enrolled key or erase local builds. Do not share these files or enroll a certificate supplied by someone else. See [Ubuntu Secure Boot](https://documentation.ubuntu.com/security/docs/security-features/platform-protections/secure-boot/) and [Linux kernel module signing](https://docs.kernel.org/admin-guide/module-signing.html).

The user-space app uses MITNC-1.0. The WMI kernel module and its support files use GPL-2.0-only. Both license texts are installed under `/usr/share/doc/uma-boot-switch-asus/`.

## Saved choices

Both Linux editions use `~/.config/uma-boot-switch/preferences.json` or `$XDG_CONFIG_HOME/uma-boot-switch/preferences.json` when set. Windows uses `HKEY_CURRENT_USER\Software\UmaBootSwitch`. Preferences are separate per user and operating system. The app remembers the last destination per source and the VRAM and power choices per destination.
