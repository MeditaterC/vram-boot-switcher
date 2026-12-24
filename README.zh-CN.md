<img src="assets/uma-boot-switch.svg" align="right" width="56" height="56" alt="">

# VRAM & Boot Switcher

[English](README.md) · 简体中文 · [下载 v1.5.1](https://github.com/MeditaterC/vram-boot-switcher/releases/tag/v1.5.1) · [校验值](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/SHA256SUMS)

**为gfx1151设备一次选好下次启动的系统和预留显存，随后重启或关机。** 例如，进入 Windows 做 GPU 运算时预留 64 GiB，回到 Linux 时改为 512 MiB。程序会分别记住各启动项的设置。也可以留在当前系统调整显存，或只切换启动项。

| Windows · WinForms | Linux · GTK 4 |
| --- | --- |
| ![Windows 窗口选择 Windows Boot Manager、64 GiB、重启](docs/windows.png) | ![Linux 窗口选择 Windows Boot Manager、64 GiB、重启](docs/linux.png) |

截图使用模拟启动项，Windows 窗口由 Mono 渲染。系统显示语言为简体中文时使用中文，其他语言（含繁体中文）使用英文。启动项名称保留固件原文。

## 1.5.1 更新 · 华硕 WMI 扩展版

- **一次完成模块准备和公钥提交。** 选择 WMI 档位，点击「设置…」，在同一终端完成编译、签名和提交 MOK 公钥。若签名后中断且尚未提交，可点「继续…」。
- **下次启动进入 Linux。** 程序核实新请求后，会尝试通过 `BootNext` 安排一次启动到当前 Linux 的 shim 入口。等终端显示结果后再手动重启，选择 **Enroll MOK** 完成登记。默认启动顺序不变。若已有其他一次性启动计划或无法核实入口，请按提示手动选择 Linux。

从 1.5.0 升级且内核未变时，原有有效签名和登记继续生效。已有待确认请求的用户请手动进入 Linux，无需再次提交。[查看 MOK 登记步骤和截图](https://github.com/MeditaterC/vram-boot-switcher/blob/v1.5.1/安装与验证.md)

## 选择下载版本

| 平台 | 文件 | 显存功能 |
| --- | --- | --- |
| Windows | [UMA-Boot-Switch.exe](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/UMA-Boot-Switch.exe) | 支持通过华硕 ATKACPI 返回兼容档位表的设备 |
| Debian / Ubuntu | [uma-boot-switch_1.5.1-1_all.deb](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/uma-boot-switch_1.5.1-1_all.deb) | 使用 amdgpu 提供的 UMA 档位 |
| 开启 Secure Boot 的 Ubuntu amd64 | [uma-boot-switch-asus_1.5.1-1_amd64.deb](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/uma-boot-switch-asus_1.5.1-1_amd64.deb) | 原生档位及可选的 96 GiB 华硕 WMI 模块 · [安装指南](https://github.com/MeditaterC/vram-boot-switcher/blob/v1.5.1/安装与验证.md) |

> [!WARNING]
> **当 amdgpu 没有提供 96 GiB 档位时，Linux 扩展版通过华硕专属 WMI 接口切入或离开这一档位。** 该路径仅在 ASUS ProArt PX13 HN7306EA、BIOS 314（`HN7306EA.314`）、Ryzen AI Max+ 395、Radeon 8060S、128 GiB 统一内存的组合上做过真机测试。**其他设备或配置的使用者请自行承担风险。** 程序不再按型号或 BIOS 版本设白名单。窗口显示的是 WMI 候选档位，授权后模块会读取实时档位表。若当前档位或目标档位缺失，或操作中档位表发生变化，程序会停止。

所有版本都需要访问 UEFI 启动变量。没有兼容的显存接口时，仍可单独选择启动项。下载后请核对本版的 [SHA-256 校验值](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.5.1/SHA256SUMS)。

- **Windows** 需要 .NET Framework 4.7.2 或更高版本。从可信目录运行未签名的单文件 EXE，通过 UAC 授权即可。无需安装程序、Python 或 PowerShell。
- **Linux 通用版** 需要 Python 3.10+、GTK 4、libadwaita 1.4+、systemd 和 polkit。在下载目录运行下方命令，然后从应用菜单打开「显存与系统切换」。无需内核模块或 MOK 登记。
- **华硕 WMI 扩展版** 需要当前内核的头文件。Linux 两个版本只装一个。扩展包提供源码，点击「设置…」并授权后才会在本机编译签名。从 1.4.x 升级后，需要[重新准备模块并登记新公钥](https://github.com/MeditaterC/vram-boot-switcher/blob/v1.5.1/安装与验证.md)。请保持 Secure Boot 开启。

```bash
sudo apt install ./uma-boot-switch_1.5.1-1_all.deb
```

## 使用方法

1. 选择「下次启动」。当前入口带「当前」标记，同名入口用 Boot 编号区分。首次打开时，如果程序无法识别当前启动项，请手动选择。
2. 选择「预留显存」。新目标默认「保持不变」。切换目标时，会恢复该目标上次保存的显存和电源选项。
3. 选择「重启」或「关机」。关机也会设置下次开机的目标。使用移动硬盘上的系统时请保持连接。
4. **点击「立即重启」或「立即关机」前，请先保存工作。** Linux 在点击后请求管理员授权，Windows 在打开程序时请求授权。校验完成后立即执行，无二次确认。取消或关闭选择窗口会放弃本次编辑。

### 哪些设置会保留

- 程序使用 [UEFI BootNext](https://uefi.org/specs/UEFI/2.10/03_Boot_Manager.html) 指定下一次启动项，选择当前系统也一样。程序会核对所选记录、GPT 所在分区和启动顺序，保持 `BootOrder` 不变。若已有其他一次性启动计划，程序会停止。
- 多个系统如果共用一个 GRUB、systemd-boot 或 Windows Boot Manager 入口，仍需在对应的启动管理器内选择。固件可能跳过快捷键菜单，也可能在目标无法加载时按原顺序启动。
- **显存设置可能持续到下一次修改。** 华硕固件接受请求后，有时直到下次开机才报告新值。请在启动后复核显存。若写入、回读或电源请求报告失败，程序会尝试回退本次变更。系统关机被阻止或固件延迟生效时，回退可能不完整，请先核实显存和 `BootNext` 再重试。

### 设置记忆位置

| 版本 | 当前用户的配置位置 | 记录内容 |
| --- | --- | --- |
| Windows 单文件 EXE | 注册表 `HKEY_CURRENT_USER\Software\UmaBootSwitch` | `Last-…` 按来源保存上次目标，`Target-…` 按目标保存显存容量（MiB）和电源操作。 |
| Linux 通用版和扩展版 | 默认 `~/.config/uma-boot-switch/preferences.json`。设置了 `XDG_CONFIG_HOME` 时使用 `$XDG_CONFIG_HOME/uma-boot-switch/preferences.json`。 | `last` 按来源保存目标，`profiles` 按目标保存 `mib` 和 `poweroff`。 |

只保存本次提交的目标。程序通过启动编号和启动项内容摘要区分同名入口与复用的编号。已消失的档位回到「保持不变」。EXE 旁没有配置文件。Windows 和 Linux 按用户分别记忆，不自动同步。打开程序不会自动执行。清除偏好不会撤销固件设置或已登记的公钥。

## 只读检查和源码构建

以下 Linux 命令均为只读，示例中的 `0001` 请换成实际启动编号。命令行只有同时指定 `--boot` 和 `--apply` 才会写入，不保存图形界面偏好。

```bash
python3 -I -S -B switch.py
python3 -I -S -B switch.py --status
python3 -I -S -B switch.py --boot 0001 --target-mib 512 --poweroff
```

在仓库根目录以普通用户运行。构建 Windows 单文件需要 Mono、mcs、.NET Framework 4.7.2 引用程序集、Python 3、Pillow、rsvg-convert、cpp 和 x86_64-w64-mingw32-windres。

| 任务 | 命令 |
| --- | --- |
| 构建 Linux 通用包 | `python3 -I -B build_ubuntu.py` |
| 构建两个 Linux 安装包 | `python3 -I -B build_ubuntu.py --with-wmi` |
| 构建 Windows 单文件 | `bash windows/build.sh` |
| 测试 Python 逻辑和安装包 | `python3 -B -m unittest -q` |
| 使用 PyGObject 和 gtk4-broadwayd 测试 GTK | `python3 -I -B wmi/tests/headless.py` |
| 使用 Mono 测试 Windows 逻辑 | `python3 -I -B windows/test.py` |
| 使用 Xvfb、xauth 和 libgdiplus 测试 WinForms | `xvfb-run -a python3 -I -B windows/test.py --gui` |

自动化测试使用模拟设备。WinForms 测试覆盖 100% 至 400% 的缩放、小屏幕和反复切换 DPI。1.5.0 试用版也已在原生 Windows 上验证缩放。最终构建的 UAC、跨屏切换、固件写入和电源操作尚未在原生 Windows 上复测。

## 许可

- 用户态应用及 `wmi/` 以外的项目文件采用 [MITNC-1.0（MIT + NO CLAUDE）](https://github.com/MeditaterC/vram-boot-switcher/blob/v1.5.1/LICENSE)。第 2 节限制 Anthropic 等指定主体。其他符合条款的使用者可以商用、修改和分发，须遵守许可声明及再分发条件。
- [wmi/ 中的内核模块、构建工具和测试代码](https://github.com/MeditaterC/vram-boot-switcher/tree/v1.5.1/wmi) 单独采用 [GPL-2.0-only](https://github.com/MeditaterC/vram-boot-switcher/blob/v1.5.1/wmi/COPYING)。MITNC-1.0 的限制不适用于该目录。
