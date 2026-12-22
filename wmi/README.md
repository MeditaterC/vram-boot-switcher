# PX13 的华硕 WMI 显存模块

仅适用于 ProArt PX13 HN7306EA、BIOS 314、128 GiB 和 Ubuntu `7.0.0-48-generic`。通用 Linux 安装包不加载此模块，其他设备仍然可以使用启动项选择和驱动原生档位。

[扩展包安装说明](../安装与验证.md)针对已拥有匹配签名包的设备。文中提到的本地升级脚本、已签名二进制文件和证书不随源码发布。仅查询模块的证书不能代替设置模块的证书。

## 协议依据

在本机 Windows 驱动目录的 `HN7306EA.314` 镜像中提取并反编译 DSDT。镜像 SHA-256 为 `27c0d271c5363a8c5f780c53b593314c4f4afc28f76c4545b61865d0cd99c33a`，DSDT SHA-256 为 `7b9bd43c4a62b09a98e4071b24473e6beca1b5f9c2c1af151637d64a89deaaaf`。

- 设备为单实例 ATK，方法 WMNB。Arg2 包含五个小端 DWORD，IIA0 固定为 `0x000600C4`。DSTS 查询返回容量表、状态标志和当前值。已验证设备的查询结果为 512 MiB，完整 UMA4 表中有且仅有一个 96 GiB。
- 固件 DEVS 分支将 IIA1 交给 SUBS，执行 `ISMI(0xA7)`，再依据 ALPR 返回整数 0 或 1。结合 DSTS 的单位和 Windows 端现有写入实现，96 GiB 对应 `98304 / 512 = 192`，即 `0xC0`。固件可能延迟应用设置，返回成功后仍需在下次开机核实实际容量。
- [内核源码](px13_wmi_uma.c)仅允许完整 UMA4 档位表、明确的当前值、涉及 96 GiB 的转换。拒绝自动档、重复、未知、表变更、过时的原值、同值请求及重复提交。每次加载只接受一个设置事务，成功后可尝试恢复一次原档位。两个 sysfs 文件 `status` 和 `request` 权限分别为 0400 和 0200，均检查管理员能力。加载、状态读取和卸载不发出 DEVS。
- [应用端](../px13_wmi.py)只加载系统安装目录里摘要匹配的签名文件。检查 Secure Boot、内核锁定、MOK 完整公钥及文件权限。每次操作单独加载，退出时卸载自己加载的实例。无自动启动、内核命令行参数或通用 WMI 透传接口。
- [切换流程](../switch.py)在用户点击执行并完成系统认证后，或通过明确的命令行参数提交。成功需 ACPI 整数 1。回读若持续为原值，只有明确授权时才继续电源操作。出现其他值则停止。电源请求失败时尝试恢复本次写入，并清除本次设置的 BootNext。回读原值无法证明固件中排队的设置一定已取消，遇到异常务必核对下次实际容量。

## 测试和构建

在本目录以普通用户运行。编译需要匹配的内核头文件、Kbuild、GCC 和 Make。第一条命令只编译并运行内存中的解析测试。虚拟机测试使用模拟 ACPI 设备和临时根文件系统，不连接主机磁盘或网络。

```bash
make check
make vm-deps
make vm-test
```

`make vm-deps` 使用 Ubuntu APT 索引，将当前 generic 内核和 QEMU 测试依赖下载到 `build/vm-debs/` 并校验摘要。它不安装软件。运行测试还需要 Python 3.11+、busybox-static、cpio、kmod 和 zstd。已有缓存时可以直接运行 `make vm-test DEBS=/path/to/cache`。测试覆盖正向和反向切换、延迟生效、请求拒绝、异常返回、档位变化及 BIOS 不匹配。

## 签名与打包

通用包和基础测试无需签名文件。扩展包只接受与对应应用版本匹配的签名发布材料，保存在被 Git 忽略的 `signed/`。当三个文件 `PX13-UMA.der`、`px13_wmi_uma.ko` 和 `release.json` 均已准备好时，可在本目录执行以下命令。安装包联调还需要 Ubuntu 26.04 的 Python 3.14 运行环境。

```bash
python3 -I -B verify.py
make vm-signed
python3 -I -B ../build_ubuntu.py --with-wmi
make vm-package
```

- `make vm-signed` 覆盖已签名模块的模拟设备测试。虚拟机无法证明本机的 Secure Boot 信任链会接受该模块。
- `make vm-package` 从扩展包中提取事务代码和模块，在虚拟机里验证写入成功、延迟生效、写入拒绝和电源请求失败回退。
- `sign_once.py` 是独立开发工具。它不会登记密钥或加载模块，也不会覆盖已有签名目录。自行签名后生成的证书和模块摘要与原版不同。发布新版本前应独立校验签名、内核和设备范围，更新 `px13_wmi.py` 中的固定摘要、`mok_enroll.py` 中的证书标识及对应文档，重新执行测试。不要将签名私钥、签名二进制或本机测试记录提交到 Git。

带有 `GPL-2.0-only` 标识的文件参见 [COPYING](COPYING)。
