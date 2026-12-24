"""Select the UI language without changing formats or the locale of system commands."""
from __future__ import annotations

import os
import sys


def is_simplified(tag: str) -> bool:
    locale, _, modifier = tag.strip().lower().partition("@")
    parts = locale.partition(".")[0].replace("_", "-").split("-")
    if len(parts) < 2 or parts[0] != "zh" or modifier in ("hant", "traditional"):
        return False
    return parts[1] in ("cn", "sg", "hans", "chs")


def linux_language(env) -> str:
    locale = env.get("LC_ALL") or env.get("LC_MESSAGES") or env.get("LANG") or ""
    # The first language is the desktop preference. A Chinese fallback alone
    # must not turn a French or Traditional Chinese desktop into Chinese.
    if locale.partition(".")[0].lower() in ("c", "posix"):
        return locale
    return env.get("LANGUAGE", "").partition(":")[0] or locale


def display_language() -> str:
    # Only a language code crosses pkexec/sudo. Do not forward arbitrary locale data.
    override = sys._xoptions.get("uma_ui")
    if override in ("zh_CN", "en"):
        return override
    if sys.platform == "win32":
        import ctypes
        import locale
        return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
    return linux_language(os.environ)


CHINESE = is_simplified(display_language())
UI_OPTION = "uma_ui=" + ("zh_CN" if CHINESE else "en")


def tr(message: str) -> str:
    return ZH_CN.get(message, message) if CHINESE else message


ZH_CN = {
    ", ": "、",
    ". ": "。",
    # picker.py
    "Applies immediately after authorization.": "授权后立即执行。",
    "Power": "电源操作",
    "Current": "当前",
    "Unavailable": "不可用",
    "VRAM & Boot Switcher": "显存与系统切换",
    "Next boot": "下次启动",
    "Choose a boot entry": "请选择启动项",
    "Reserved VRAM": "预留显存",
    "Enroll MOK certificate": "登记 MOK 公钥证书",
    "Enroll…": "登记…",
    "Restart": "重启",
    "Shut down": "关机",
    "Cancel": "取消",
    "Restart now": "立即重启",
    "Shut down now": "立即关机",
    "Already scheduled to boot {}": "已有一次性启动计划 {}",
    "The window did not return a valid selection.": "未收到有效的界面选择。",
    # launcher.py
    "--ok-label=OK": "--ok-label=确定",
    "Could not obtain administrator privileges. Windows returned {}.": "未取得管理员权限，已停止。Windows 返回 {}。",
    "Another switch window is open. Finish there first.": "已有切换窗口，请先处理该窗口。",
    "This shortcut does not accept additional arguments.": "双击入口不接受其他参数。",
    "Administrator access was not granted.": "管理员授权未生效。",
    "--ok-label=Open terminal": "--ok-label=打开终端",
    "--cancel-label=Cancel": "--cancel-label=取消",
    "Could not display the prompt. The operation was canceled.": "无法显示确认窗口，已取消切换。",
    "Could not save your selection. The power action was canceled.": "未能保存本次选择，取消电源操作。",
    "System authentication failed.": "未通过系统认证。",
    "Run the installed Linux application.": "请运行已安装的 Linux 版本。",
    "Authorization or startup failed ({}). Check polkit and your desktop authentication agent.": "无法获取系统权限或启动检查（{}）。请检查 polkit 和桌面认证代理。",
    "The request does not match the selection in the window.": "执行请求与界面选择不一致。",
    "The save request is invalid.": "保存请求格式异常。",
    "Lost connection to the helper. Check your current settings.": "切换程序连接已断开，请检查当前设置。",
    "No result received. Check your current settings.": "未收到执行结果，请核对当前设置。",
    "Start enrollment from the installed app as a regular user.": "请用普通用户从已安装的程序发起登记。",
    "Enroll the VRAM module’s public key?": "登记显存设置模块的公钥？",
    "\n\nAuthenticate in the terminal and set a temporary MOK password. The next time you restart into Linux, confirm the certificate on the Enroll MOK screen.\n\nThis step will not load the module, adjust VRAM or restart your computer.": "\n\n请在终端中按提示授权，并设置一次性 MOK 密码。手动重启进入 Linux 时，仍需在 Enroll MOK 页面确认。\n\n本次操作不会加载模块、修改显存或重启。",
    "Open the app as a regular user. It will request administrator access when needed.": "请用普通用户打开桌面图标。程序会自动请求管理员权限。",
    "Install the Linux package first.": "请先安装 Linux 软件包。",
    "Could not complete the switch.\n\n": "切换未完成。\n\n",
    "This desktop launcher does not accept additional arguments.": "桌面入口不接受其他参数。",
    # bootmenu.py
    "Unnamed boot entry": "未命名启动项",
    "  ·  Current": "  ·  当前",
    "Partition ": "分区 ",
    "Firmware boot entry": "固件启动项",
    "Could not verify the boot partition. Check the disk and partition tools.": "无法核对启动分区。请检查磁盘和分区查询工具。",
    "No usable UEFI boot entries found. Check that the disk is connected, its boot entry is enabled and the system booted in UEFI mode.": "没有找到可用的 UEFI 启动项。请确认磁盘已连接、启动项已启用且系统以 UEFI 模式启动。",
    "Keep current": "保持不变",
    "VRAM control unavailable. You can still choose a boot entry.": "未检测到兼容接口，可单独选择启动项",
    "Currently ": "当前档位为 ",
    "The current VRAM setting is unknown.": "当前显存档位未知。",
    "No compatible VRAM interface found": "未检测到兼容的显存接口",
    ". Boot selection only.": "，仅切换启动项",
    "Invalid boot arguments.": "启动参数无效。",
    "Invalid format for boot arguments.": "启动参数格式错误。",
    "This boot entry is no longer available. Check the disk and reopen the app.": "所选启动项已失效。请重新打开程序并检查磁盘。",
    "A one-time boot to {} is already scheduled. It will not be replaced.": "已有一次性启动计划 {}，不会覆盖。",
    "The selected VRAM size is unavailable. Select another size or keep the current setting.": "显存档位不可用，请重新选择或保持不变。",
    "Choose a valid boot entry, VRAM size and power action.": "请选择有效的启动项、容量和电源操作。",
    "This selection is no longer valid.": "选择已失效。",
    "The boot order, boot entry or VRAM settings changed. Choose again.": "启动顺序、启动项或显存配置已变化。请重新选择。",
    "VRAM interfaces disagree on the current size. No settings were submitted.": "显存接口报告的当前容量不同，未提交设置。",
    "The boot order or selected entry changed.": "启动顺序或所选启动项发生变化。",
    "The target partition changed or was disconnected.": "目标分区已断开或发生变化。",
    "The one-time boot entry changed.": "一次性启动项已变化。",
    "List UEFI boot entries and VRAM sizes. Read-only by default.": "列出 UEFI 入口和显存档位。默认只读。",
    "Four-digit hexadecimal boot number, including the current system": "指定四位十六进制启动编号，含当前系统",
    "Apply the selection and request a restart or shutdown immediately": "立即执行所选设置并请求重启或关机",
    "Shut down after applying": "执行后关机",
    "Target VRAM in MiB. Omit to keep the current setting": "目标显存 MiB，省略保持不变",
    "Allow verification at the next boot after a successful ASUS request": "允许华硕接口成功后在下次开机核实容量",
    "Show current VRAM on Linux without making changes": "只读 Linux 当前显存",
    "Query only the supported signed WMI extension": "仅查询受支持的已签名 WMI 扩展",
    "Run the read-only check separately on Linux.": "只读检查需单独在 Linux 下运行。",
    "Specify the target explicitly with --boot.": "请用 --boot 明确指定启动目标。",
    "Reserved VRAM   ": "预留显存   ",
    "One-time boot already scheduled": "已有一次性启动计划",
    "The boot number must be four hexadecimal digits.": "启动编号必须为四位十六进制。",
    "Selected": "所选",
    "Read-only preview. No changes were submitted.": "只读预览，未提交任何设置。",
    "Operation incomplete.": "未完成。",
    # switch.py
    "The optional WMI extension is not installed.": "未安装可选的 WMI 扩展。",
    "Auto": "自动",
    "No VRAM sizes could be identified. Check the current VRAM first.": "没有可明确识别的显存档位，请先查看当前显存。",
    "Invalid UEFI index length.": "UEFI 索引长度异常。",
    "Could not verify BootOrder.": "无法确认现有 BootOrder。",
    "The kernel reported duplicate UMA indices.": "内核的 UMA 索引重复。",
    "The ASUS ACPI response is too short.": "ASUS ACPI 返回长度不足。",
    "The firmware did not provide a compatible VRAM size table.": "固件没有提供兼容的 VRAM 容量表。",
    "Invalid VRAM option.": "VRAM 选项无效。",
    "Unknown UMA setting. Rollback cannot be guaranteed.": "当前 UMA 档位不明，无法保证可回退。",
    "No unique {} option was found. Available sizes  ": "本机未列出唯一的 {} 档位。可选 ",
    ". Select another size.": "。请重新选择。",
    "A one-time boot to {} is already scheduled and will be preserved.": "已存在一次性启动计划 {}，不会覆盖。",
    "The boot entry changed after the preview.": "启动项在预览后发生了变化。",
    "The ASUS write response or previous VRAM setting did not match": "华硕写入响应或写入前档位不匹配",
    "The ASUS VRAM size table changed after the write": "华硕显存档位表在写入后发生变化",
    "Unexpected ASUS VRAM reading {} (previous {}, requested {})": "意外的华硕显存读数 {}，原档位 {}，目标 {}",
    ". Check VRAM after the next boot": "。请在下次开机后核实",
    "ASUS reported success but still reads {} MiB, requested {} MiB{}": "华硕接口已返回成功，但仍读到 {} MiB，目标 {} MiB{}",
    "Incomplete boot plan.": "启动计划不完整。",
    "Could not verify the original boot order.": "无法确认原有的启动顺序。",
    "The target is no longer in the boot list.": "目标已不在启动列表中。",
    "Another program changed the VRAM setting.": "显存设置已被其他程序更改。",
    "Boot entry readback mismatch.": "启动项回读不一致。",
    "Another BootNext request was detected.": "出现了其他 BootNext 请求。",
    "BootNext readback failed.": "BootNext 回读失败。",
    "The boot order changed.": "检测到启动顺序发生变化。",
    "The VRAM setting or size table changed before the write.": "显存设置或档位表在写入前发生了变化。",
    "UMA readback mismatch.": "UMA 回读值不匹配。",
    "The VRAM size table changed before submission": "提交前显存档位表发生变化",
    "VRAM mismatch before submission (read setting {}, requested {})": "提交前显存设置不匹配，读到档位 {}，目标 {}",
    "The boot target changed before submission.": "提交前检测到启动目标变化。",
    "ASUS reported success. Verify that {} took effect after the next boot.": "华硕接口返回成功，请在下次开机后核实 {} 是否生效。",
    "Settings verified. Submitting the power request.": "设置已回读，正在提交电源请求。",
    "Another process changed the VRAM setting.": "显存档位已被其他程序修改。",
    "The size table changed. Cannot roll back safely.": "档位表已改变，无法安全回退。",
    "Could not confirm VRAM rollback.": "显存回退未确认。",
    "VRAM rollback failed. {}": "显存回退异常 {}",
    "Could not confirm BootNext rollback.": "BootNext 回退未确认。",
    "BootNext rollback failed. {}": "BootNext 回退异常 {}",
    "Rollback was checked. Review the preview before trying again.": "已检查回退，请在再次尝试前核对预览。",
    "The VRAM write was not confirmed. Check the current setting first.": "未收到显存写入确认，请先核实当前设置。",
    " The ASUS interface cannot independently verify the reservation for the next boot.": " 华硕接口无法单独核实下次开机的预留值。",
    "Switch stopped. {}. {}": "切换中止。{}。{}",
    "The firmware does not offer this VRAM size.": "固件没有提供该显存档位。",
    "ASUS returned an incomplete status code for the VRAM write.": "华硕显存写入未返回完整状态码。",
    "ASUS firmware rejected the VRAM request with code {}.": "华硕固件没有接受显存请求，返回码 {}。",
    "The Windows operation failed.": "Windows 操作失败。",
    "Writing this UEFI variable is not allowed.": "不允许写这个 UEFI 变量。",
    "A competing BootNext request was detected.": "出现其他 BootNext 请求。",
    "{} was not found. Install the required component first.": "没有找到 {}，请先安装相应组件。",
    "Could not identify a single device with adjustable VRAM.": "未找到唯一可调节预留显存的设备。",
    "The driver reported an invalid VRAM total.": "驱动返回的显存总量无效。",
    "Current boot": "本次启动",
    "Dedicated VRAM reported by the driver    {:,.1f} MiB": "驱动报告的专用显存总量    {:,.1f} MiB",
    "The AMD setting does not match the actual 96 GiB total. Check with ASUS WMI.": "AMD 档位与 96 GiB 实际总量不符，请通过华硕 WMI 核实。",
    "Reported UMA setting    {:,} MiB": "驱动报告的 UMA 档位    {:,} MiB",
    "Available sizes (AMD)    ": "驱动可选档位（AMD）    ",
    "No UMA setting reported. Use the VRAM total for this boot shown above.": "未取得 UMA 档位。请以上方本次启动的显存总量为准。",
    "ASUS WMI    ": "华硕 WMI    ",
    "Read-only check. No module was loaded and no settings were changed.": "只读检查，未加载设置模块，未修改设置。",
    "The kernel or firmware does not expose the amdgpu UMA interface.": "内核或固件未开放 amdgpu UMA 接口。",
    "The selected UMA size is no longer available.": "目标 UMA 档位已失效。",
    "The UMA write was incomplete.": "未完整写入 UMA 档位。",
    "The driver or firmware rejected the selected VRAM size. Check the current setting.": "驱动或固件拒绝了所选显存档位。请检查当前显存。",
    "This boot uses 96 GiB. The AMD interface cannot restore it.": "本次显存为 96 GiB，无法通过 AMD 档位回退。",
    "Could not verify the current VRAM size. Check VRAM before trying again. No changes were submitted.": "无法确认当前显存档位。请先检查显存，未提交更改。",
    "Reported VRAM exceeds the size table. Could not verify the current size.": "驱动显存总量超出档位表，无法确认当前容量。",
    "The ASUS VRAM state changed. Write canceled.": "华硕显存状态已改变，拒绝写入。",
    "The EFI variable filesystem is unavailable.": "当前没有 EFI 变量文件系统。",
    "The EFI variable is too short.": "EFI 变量内容过短。",
    "Check WMI from a native Ubuntu session.": "请在原生 Ubuntu 下检查 WMI。",
    "No matching WMI extension detected.": "未检测到匹配的 WMI 扩展。",
    "Current ASUS WMI setting": "华硕 WMI 当前档位",
    "Live sizes": "实时档位",
    "Module unloaded. No VRAM, boot or power request was submitted.": "已卸载设置模块。未提交显存、启动项或电源请求。",
    # px13_wmi.py
    "Incomplete MOK list.": "MOK 列表不完整。",
    "Invalid MOK list format.": "MOK 列表格式无效。",
    "The WMI module or certificate is missing.": "缺少 WMI 模块或公钥文件。",
    "WMI module or certificate verification failed.": "WMI 模块或公钥校验未通过。",
    "No matching ASUS ATK WMI device found.": "未找到匹配的华硕 ATK WMI 设备。",
    "The local WMI build does not match this kernel or driver.": "本机 WMI 模块与当前内核或驱动源码不匹配。",
    "Prepare the ASUS WMI module for the running kernel before enrolling its public key.": "请先为当前内核准备华硕 WMI 模块，再登记公钥。",
    "Prepare ASUS WMI module": "准备华硕 WMI 模块",
    "--title=Prepare ASUS WMI module": "--title=准备华硕 WMI 模块",
    "Prepare…": "准备…",
    "Install the matching kernel headers first. Run sudo apt install linux-headers-{}": "请先安装匹配的内核头文件。运行 sudo apt install linux-headers-{}",
    "The ASUS WMI module is built and signed. Reopen the app and verify the certificate fingerprint before enrollment.": "华硕 WMI 模块已编译并签名。请重新打开应用，核对证书指纹后再登记。",
    "Build and sign the ASUS WMI module on this computer for the running kernel?\n\nSwitching to or from 96 GiB uses an ASUS-specific interface. Tested only on HN7306EA with BIOS 314 and 128 GiB of RAM. Use on other devices at your own risk.\n\nThis step will not enroll a key, load the module, change VRAM or boot settings, or restart the computer.": "在本机为当前内核编译并签名华硕 WMI 模块？\n\n切入或离开 96 GiB 档位使用华硕专属接口。仅在 HN7306EA（BIOS 314，128 GiB 内存）上实测过。其他设备请自行承担风险。\n\n这一步不会登记公钥、加载模块、修改显存或启动设置，也不会重启电脑。",
    "Could not confirm that Secure Boot is enabled.": "未确认 Secure Boot 开启。",
    "Could not verify kernel lockdown.": "未确认内核锁定状态。",
    "Check the shim validation status.": "请检查 shim 验证状态。",
    "Other MOK changes are pending. Review them first.": "有其他 MOK 管理操作待确认，请先核对。",
    "Public key submitted. Restart into Linux when ready and confirm Enroll MOK.": "新公钥已提交，等待手动重启进入 Linux 确认 Enroll MOK。",
    "A MOK request is pending. Check the list before submitting another request.": "存在待确认的 MOK 请求，请先核对名单，避免重复登记。",
    "Enroll the VRAM module’s public key first.": "需登记显存设置模块的公钥。",
    "Certificate enrolled. Live VRAM options will be checked after authorization.": "证书已登记，授权后将核对实时档位。",
    "Install the package first. Launch it from the application menu or installation directory.": "请先安装软件包，再从应用菜单或安装目录运行。",
    "Unexpected owner or permissions on installed files. Module loading canceled.": "安装文件的所有者或权限异常，停止加载。",
    "Administrator access is required to check live WMI settings.": "需要管理员权限才能核对实时 WMI 档位。",
    "Could not enable ASUS WMI. ": "无法启用华硕 WMI。 ",
    "The settings module is already loaded. Check for other operations first.": "设置模块已加载，请先核对其他操作。",
    "Could not load the signed module. Check the kernel, certificate and firmware options.\n": "未能加载已签名模块，请检查内核、证书和固件档位。\n",
    "The WMI module interface is incomplete.": "WMI 设置模块接口不完整。",
    "Could not confirm module removal. Check its status before trying again.\n": "设置模块未确认卸载。请核对当前状态，勿重复执行。\n",
    "Invalid ASUS WMI state.": "华硕 WMI 状态无效。",
    "The ASUS WMI size table did not match. Switch canceled.": "华硕 WMI 档位表不匹配，停止切换。",
    "The WMI request was incomplete.": "WMI 请求未完整提交。",
    "WMI rejected or did not confirm the setting. Verify VRAM before attempting another write. ": "WMI 拒绝或未确认此次设置，请核实显存，勿反复写入。 ",
    # mok_enroll.py
    "--title=Enroll MOK certificate": "--title=登记 MOK 公钥",
    "Could not verify the MOK list safely. Check the system status.": "无法安全核对 MOK 名单，请检查系统状态。",
    "Start enrollment from the installed application.": "请从系统安装的程序发起登记。",
    "The pending list differs from the expected list. Review it before importing again.": "待办名单与预期不符。请先核对，勿重复导入。",
    "Authenticate and enter the temporary password in a local terminal.": "请在本机终端中授权并输入临时密码。",
    "Another MOK enrollment is in progress.": "已有 MOK 登记窗口正在操作。",
    "Another MOK request is pending. Enrollment stopped.": "已有其他 MOK 请求，停止登记。",
    "\nAt the next two prompts, enter the same temporary MOK password twice.\nUse 8 to 16 letters and digits. Input is hidden. You will need this password again after restarting.": "\n请在接下来的两个提示中，输入两次相同的临时 MOK 密码。\n建议使用 8 至 16 位英文字母和数字。输入时不显示字符，重启后需再输入一次。",
    "mokutil did not report success. Check the pending list before importing again.": "mokutil 未报告成功。请核对待办名单，勿重复导入。",
    "Could not verify a single pending certificate. Run sudo mokutil --list-new --short before submitting again.": "提交后未能核实唯一的待登记证书。请勿重复提交，请核对 sudo mokutil --list-new --short。",
    "\nPublic key submitted and verified. Confirmation after restart is pending.\n": "\n已提交并核对完整公钥，等待重启确认。\n",
    "Could not save the status message for this session. The enrollment request is unaffected.": "未能保存本次启动的提示信息，不影响待登记请求。",
    "Restart when ready, choose Linux, then select Enroll MOK and verify the certificate.\nSecure Boot remains enabled. No module was loaded and no VRAM, boot or power changes were requested.": "请自行决定重启时间，选择 Linux，再选择 Enroll MOK 并核对证书。\nSecure Boot 保持开启，未加载设置模块或提交显存、引导、电源操作。",
    "Open a local terminal as a regular user.": "请用普通用户打开本机终端。",
    "Enroll the VRAM module’s public key\nOnly the certificate below will be submitted. VRAM and Secure Boot will stay unchanged. No automatic restart.\n": "登记显存设置模块的 MOK 公钥\n仅提交下方证书。不会修改显存、关闭 Secure Boot 或自动重启。\n",
    "\n\nIf sudo asks, enter your system login password first. Then mokutil will ask you to set a temporary password.": "\n\n若出现 sudo 提示，请先输入 系统登录密码。随后由 mokutil 要求设置临时密码。",
    "Use Enroll MOK certificate in the application.": "请使用应用内的「登记 MOK 公钥」入口。",
    "Stopped.": "已停止。",
    "Canceled.": "已取消操作。",
    "\nPress Enter to close this window.": "\n按回车键关闭此窗口。",
}
