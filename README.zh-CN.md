# VRAM & Boot Switcher

[English](README.md) · 简体中文 · [下载最新版](https://github.com/MeditaterC/vram-boot-switcher/releases/latest)

在 Linux 和 Windows 上一次选好预留显存和下一次启动的系统，随后重启或关机。适合在 AMD Strix Halo 等统一内存设备上，为不同工作负载切换显存分配。没有兼容的显存接口时，仍可单独选择 UEFI 启动项。

例如，从 Linux 重启到 Windows 时预留 64 GiB 显存，下次回 Linux 时改为 512 MiB。也可以留在当前系统，只改变显存容量。

![Linux 选择窗口示例，同时指定 Windows 和 64 GiB 预留显存](docs/linux.png)

## 支持范围

| 功能 | Linux | Windows |
| --- | --- | --- |
| 选择下一次启动入口 | 读取 UEFI 变量，使用 efibootmgr | Windows 固件变量接口 |
| 可选的显存调整 | amdgpu UMA 档位 | 支持容量查询的华硕 ATKACPI 设备 |
| 设置记忆 | 当前用户的配置文件 | 当前用户的注册表 |
| 安装形式 | 通用 DEB 包 | 单文件 EXE |

**启动项仅对下一次开机生效。** 显存设置可能保留到下一次修改。实际容量取决于驱动和固件。系统界面语言为简体中文时显示中文，其他语言（含繁体中文）显示英文。固件里的启动项名称保留原文。截图使用模拟数据。

## 开始使用

1. 在「下次启动」中选目标。固件名称相同的项目用 Boot 编号区分。当前入口带有「当前」标记。第一次打开优先选择当前启动项。如果无法识别当前入口，需要手动选择。
2. 选择「预留显存」。首次使用默认「保持不变」。没有兼容显存接口的电脑也可以只切换启动项。列表只显示驱动或兼容扩展提供的档位。
3. 选择「重启」或「关机」。关机时也会安排下次开机的目标。使用移动硬盘上的系统时请保持连接。
4. 先保存工作。Linux 点「授权并重启」或「授权并关机」，通过系统认证并核对设备后直接执行。Windows 需要先通过 UAC 才能读取固件入口，点「立即重启」或「立即关机」就执行。没有额外的确认框。取消或关闭选择窗口不会提交变更。

## 设置记忆位置

| 版本 | 当前用户的配置位置 | 记录内容 |
| --- | --- | --- |
| Windows 单文件 EXE | 注册表 `HKEY_CURRENT_USER\Software\UmaBootSwitch` | `Last-…` 按来源入口记录上次目标，`Target-…` 按目标入口记录显存容量（MiB）及重启或关机。 |
| Linux 通用版和华硕 WMI 扩展版 | 默认 `~/.config/uma-boot-switch/preferences.json`。设置了 `XDG_CONFIG_HOME` 时使用 `$XDG_CONFIG_HOME/uma-boot-switch/preferences.json`。 | `last` 保存各来源上次选择的目标，`profiles` 按目标保存 `mib` 和 `poweroff`。 |

Windows 程序旁边没有配置文件。两种 Linux 版本共用同一份用户配置，Windows 和 Linux 之间不自动同步。取消窗口不保存修改。清除偏好不会撤销已生效的显存设置、引导计划或已登记的证书。

### 记忆规则

- 每个来源启动项记住上次的目标，每个目标分别记住容量和电源操作。窗口中切换目标会暂存本次编辑，只有提交的目标会保存到磁盘。
- 记录使用启动编号和完整启动项内容的摘要，重排顺序不会串用设置。同名入口、复用旧编号的新入口分别处理。已消失的档位回到「保持不变」。
- 首次升级没有旧版历史记录。程序不会根据系统名称猜测容量。保存的选择只预填界面，打开程序不会自动执行。

## 工作范围

读取固件 BootOrder 和 BootCurrent，列出能解析的、已启用的引导入口。核对 GPT 启动分区的标识和几何信息。没有 GPT 分区的条目按固件设备路径识别。不会遍历磁盘创建入口或修改启动文件。共用一个 GRUB、systemd-boot 或 Windows Boot Manager 入口的多个系统仍由该启动管理器内部选择。

选当前系统也显式指定它的 [BootNext](https://manpages.ubuntu.com/manpages/noble/man8/efibootmgr.8.html)。每次只请求引导一次，执行前后核对 BootOrder 保持不变。若已存在其他一次性计划、磁盘在授权期间断开或配置变化则停止。固件实际能否加载目标、是否显示快捷键菜单取决于设备。外设断开、启动文件损坏或固件忽略请求时，系统可能按原顺序启动。

Linux 原生显存支持来自 amdgpu 的 UMA 接口。Windows 探测兼容的华硕 ACPI 容量表。通用安装包不带内核模块。不同厂商或驱动开放的功能各有不同。未查到唯一可用的接口时保留显存。更改显存可能持续至再次设置。若华硕接口接受请求后仍显示原值，程序会在档位表稳定且多次核实读数后继续，开机后请核对实际容量。

若写入、回读或电源请求报告失败，程序会尝试撤销本次操作。已由系统接受的电源请求又被其他程序阻止、断电或固件延迟应用时，无法保证回退。此时先检查显存和 BootNext，再决定是否重试。

## 安装

**[华硕 WMI 扩展版](https://github.com/MeditaterC/vram-boot-switcher/releases/download/v1.4.1/uma-boot-switch-asus_1.4.1-1_amd64.deb) 使用华硕专属 WMI 固件接口，仅在 ASUS ProArt PX13 HN7306EA、BIOS 314（`HN7306EA.314`）、128 GiB 内存组合上实测过。** 它支持切入或离开 96 GiB 档位，其他机型和固件版本会被拦截。请先阅读[本地编译、签名及登记说明](安装与验证.md)。

两种公开 Linux 版本和原有私有签名版互斥。已经能正常使用私有版的用户可保留原包。改用公开扩展版需在自己的电脑上准备模块并登记新的公钥。

**Linux 通用包**适用于有 systemd、efibootmgr、lsblk、polkit、GTK 4、libadwaita 1.4+ 和 Python 3.10+ 的 Debian 系发行版。在包所在目录运行以下命令，然后从应用菜单打开「显存与系统切换」。通用包不包含签名模块，也不要求登记 MOK。有关特定设备的 96 GiB 扩展，请参阅 [WMI 模块说明](wmi/README.md)。

```bash
sudo apt install ./uma-boot-switch_1.4.1-1_all.deb
```

**Windows 单文件版**只需要 `UMA-Boot-Switch.exe`。可单独复制到可信目录，双击后通过 UAC，程序读取启动列表并显示选择窗口。需要 .NET Framework 4.7.2 或以上。无需 Python、PowerShell、额外 DLL 或解压安装。只要关闭选择窗口，就不会提交设置。

本版使用 [Windows 固件变量读取接口](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getfirmwareenvironmentvariableexw) 和 [系统存储管理接口](https://learn.microsoft.com/en-us/windows-hardware/drivers/storage/msft-partition) 核对启动项和分区，提交时只会写一次性启动变量。程序未做 Authenticode 代码签名。请从可信位置获取并核对校验值。

## 只读检查

在 Linux 源代码目录或已安装的程序目录运行。先查看实际编号，再按需要预览。以下命令都不会写入或请求电源操作。

```bash
python3 -I -S -B switch.py
python3 -I -S -B switch.py --boot 0001
python3 -I -S -B switch.py --boot 0001 --target-mib 512 --poweroff
```

Linux 查看本次启动显存可用 `python3 -I -S -B switch.py --status`。命令行只有显式指定 `--boot` 和 `--apply` 才会执行，无交互确认。命令行不修改图形界面的偏好。


## 从源码构建

在仓库根目录使用普通用户执行。打包和测试不会申请重启、写入显存或登记密钥。

| 任务 | 命令 | 环境 |
| --- | --- | --- |
| 构建 Linux 通用包 | `python3 -I -B build_ubuntu.py` | Python 3.10+，标准库 |
| 同时构建两个 Linux 包 | `python3 -I -B build_ubuntu.py --with-wmi` | 无需提供已签名模块或公钥 |
| 构建 Windows 单文件 | `bash windows/build.sh` | Mono 开发工具、mcs、.NET Framework 4.7.2 引用程序集 |
| 测试 Python 逻辑和打包 | `python3 -B -m unittest -q` | Linux，Python 3.10+ |
| 测试 Linux 窗口 | `python3 -I -B wmi/tests/headless.py` | GTK 4、gtk4-broadwayd、PyGObject、libadwaita |
| 测试 Windows 逻辑 | `python3 -I -B windows/test.py` | Linux、Python 3、Mono |
| 测试 Windows 窗口 | `xvfb-run -a python3 -I -B windows/test.py --gui` | 另需 Xvfb、xauth 和 libgdiplus |

两个安装文件输出到仓库根目录。Windows 单文件的源代码在 [windows](windows/) 中。C# 测试使用模拟设备、模拟偏好和测试用 EFI 数据，不调用 Windows 真实固件。当前版本通过了 Mono 离屏测试，仍需在原生 Windows 上验证实际引导行为。

## 可选扩展和许可

[华硕 WMI 扩展](wmi/)仅支持已校验的特定配置。公开扩展包提供驱动源码和本地准备工具，不附带已签名模块、密钥或硬件日志。通用构建无需该扩展。

- 用户态主体、Windows 单文件程序及根目录文档采用 [MITNC-1.0](LICENSE)（MIT + NO CLAUDE）。该许可对 Anthropic 等指定主体设有限制。其他符合条款的使用者可以商用、修改和分发，分发时须保留许可声明和第 2 节的限制。
- [wmi/](wmi/) 中的内核模块、构建工具和测试代码单独采用 [GPL-2.0-only](wmi/COPYING)。MITNC-1.0 的限制不适用于该目录。
