<img src="assets/uma-boot-switch.svg" align="right" width="56" height="56" alt="">

# VRAM & Boot Switcher

[English](README.md) · 简体中文 · [下载 v1.5.1](https://github.com/MeditaterC/vram-boot-switcher/releases/tag/v1.5.1) · [SHA256 校验值](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/SHA256SUMS)

**一次选好下次启动的 UEFI 系统与预留显存，随后直接重启或关机。** 面向 AMD Strix Halo（`gfx1151`）及兼容 UEFI 设备——例如进入 Windows 时分配 64 GiB 显存，切回 Linux 时改回 512 MiB。程序按启动目标分别记忆配置，也支持单独调整显存或仅切换启动项。

| Windows · WinForms | Linux · GTK 4 |
| --- | --- |
| ![Windows 窗口预览](docs/windows.png) | ![Linux 窗口预览](docs/linux.png) |

## 下载与安装

所有版本均需 UEFI 启动变量支持（即使没有兼容的显存接口，仍可单独切换启动项）。下载后请对照 [SHA256SUMS](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/SHA256SUMS) 校验文件。

| 平台 | 下载文件 | 显存支持 | 环境要求 |
| --- | --- | --- | --- |
| Windows | [UMA-Boot-Switch.exe](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/UMA-Boot-Switch.exe) | 华硕 ATKACPI 档位表 | .NET Framework 4.7.2+，单文件免安装，需 UAC 授权 |
| Debian / Ubuntu | [uma-boot-switch_1.5.1-1_all.deb](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/uma-boot-switch_1.5.1-1_all.deb) | `amdgpu` 原生 UMA 档位 | Python 3.10+、GTK 4、libadwaita 1.4+、systemd、polkit |
| Ubuntu amd64（开启 Secure Boot） | [uma-boot-switch-asus_1.5.1-1_amd64.deb](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/uma-boot-switch-asus_1.5.1-1_amd64.deb) | 原生档位 + 可选 96 GiB 华硕 WMI 模块（[安装指南](https://github.com/MeditaterC/vram-boot-switcher/blob/main/%E5%AE%89%E8%A3%85%E4%B8%8E%E9%AA%8C%E8%AF%81.md)） | 同上，另需当前内核头文件并保持 Secure Boot 开启 |

```bash
# 安装 Linux 通用版（两个 Linux 版本互斥，仅安装一个）
sudo apt install ./uma-boot-switch_1.5.1-1_all.deb
```

> [!WARNING]
> **当 `amdgpu` 未提供 96 GiB 档位时，Ubuntu 华硕 WMI 扩展版会通过华硕专属 WMI 接口切入或离开该档位。** 该路径仅在 ASUS ProArt PX13 HN7306EA（BIOS `HN7306EA.314`、Ryzen AI Max+ 395、128 GiB 内存）上做过真机验证，**其他设备请自行承担风险。** 本地编译签名与 **Enroll MOK** 步骤详见 [安装与验证.md](https://github.com/MeditaterC/vram-boot-switcher/blob/main/%E5%AE%89%E8%A3%85%E4%B8%8E%E9%AA%8C%E8%AF%81.md)。

## 使用方法

1. 选择 **下次启动**、**预留显存**（或 **保持不变**）以及 **重启** / **关机**。
2. 先保存当前工作，再点击 **立即重启** 或 **立即关机**；授权和校验通过后会立即执行，无二次确认。

**说明：**
- 通过一次性 `UEFI BootNext` 指定下次启动项，不修改 `BootOrder`；若已有其他一次性启动计划则会停止。
- 显存修改可能持续生效，华硕固件有时会在重启后才反映新值，建议开机后复核。
- 配置按用户分别保存在 `HKCU\Software\UmaBootSwitch`（Windows）与 `~/.config/uma-boot-switch/preferences.json` 或 `$XDG_CONFIG_HOME`（Linux）。简体中文桌面显示中文，其余语言显示英文。

## 命令行与源码构建

```bash
# Linux 只读检查（写入操作需同时指定 --boot 与 --apply）
python3 -I -S -B linux/switch.py
python3 -I -S -B linux/switch.py --status

# 在仓库根目录以普通用户构建与测试
python3 -I -B linux/build_ubuntu.py        # 构建通用 DEB（加 --with-wmi 同时构建扩展版）
bash windows/build.sh                      # 构建 Windows 单文件 EXE（需 Mono、Pillow、rsvg-convert、mingw-w64 windres）
python3 -B -m unittest -q                  # 运行 Python 与打包测试
python3 -I -B windows/test.py              # 运行 Windows 逻辑测试（加 --gui 并配合 xvfb-run 可测 WinForms）
```

## 许可

- 用户态应用及 `wmi/` 以外的文件采用 [MITNC-1.0（MIT + NO CLAUDE）](https://github.com/MeditaterC/vram-boot-switcher/blob/main/LICENSE)（第 2 节排除 Anthropic 及其关联主体）。
- [`wmi/`](https://github.com/MeditaterC/vram-boot-switcher/tree/main/wmi) 目录中的内核模块、构建工具与测试代码单独采用 [GPL-2.0-only](https://github.com/MeditaterC/vram-boot-switcher/blob/main/wmi/COPYING)，不受 MITNC-1.0 限制。
