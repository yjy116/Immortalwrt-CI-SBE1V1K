# SBE1V1K 设备与构建说明

核验日期：2026-11-04。设备别名为 Askey SBE1V1K、Spectrum SBE1V1K、Askey RTQ7300T。

## 源码依据

本仓库直接跟随 **[yjy116/immortalwrt](https://github.com/yjy116/immortalwrt) 的 `owrt` 分支最新提交**，其来源为 [VIKINGYFY/immortalwrt](https://github.com/VIKINGYFY/immortalwrt/tree/owrt)，不固定主源码提交。本文硬件核验样本为 [`a8d4a44c8ede4c703e8866fbf709b34dd1506294`](https://github.com/yjy116/immortalwrt/commit/a8d4a44c8ede4c703e8866fbf709b34dd1506294)，与当时 VIKINGYFY 的 `owrt` 一致；下方固定链接用于保留核验依据，不控制后续构建版本。实际源码 SHA 以每次运行产物为准。

VIKINGYFY 的 `owrt` 与 `main` 均包含 SBE1V1K，但无线固件、target 默认包、设备树和 PPE 实现有差异。**`main` 不能作为 `owrt` 的同义替换。** 本仓库的配置和验证以 `owrt` 为依据；分支更新后若设备或软件包接口改变，构建检查会明确报告不兼容项。

| 编译项 | 值 |
| --- | --- |
| Target / Subtarget | `qualcommbe/ipq95xx` |
| Device profile | `askey_sbe1v1k` |
| 软件包架构 | `aarch64_cortex-a53` |
| 核验样本的内核系列 | Linux 6.18 |
| Device tree | `ipq9570-sbe1v1k.dts`，包含 `ipq9574-common.dtsi` 与 `ipq9574-common-wifi-pci.dtsi` |

对应配置符号为 `CONFIG_TARGET_qualcommbe`、`CONFIG_TARGET_qualcommbe_ipq95xx` 和 `CONFIG_TARGET_qualcommbe_ipq95xx_DEVICE_askey_sbe1v1k`。

来源：[owrt 设备镜像定义](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/target/linux/qualcommbe/image/ipq95xx.mk)、[owrt target 定义](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/target/linux/qualcommbe/Makefile)、[核验时的 main 设备定义](https://github.com/VIKINGYFY/immortalwrt/blob/f9b0ce7650fdcc7f4793256a3ae43c1132e2bc49/target/linux/qualcommbe/image/ipq95xx.mk)。

## 硬件与原生配置

| 项目 | 设备定义 |
| --- | --- |
| SoC | Qualcomm IPQ9570 |
| 内存 / 存储 | 2 GB RAM / 8 GB eMMC |
| WAN | `wan`：10GbE，RTL8261BE |
| LAN | `lan1`：2.5GbE，QCA8081；`lan2`、`lan3`：1GbE，QCA8075 |
| 无线 | 2.4 / 5 / 6 GHz，ath12k / QCN9274 固件与 WSI 多射频支持 |
| 散热 | PWM 风扇与设备树温控策略 |
| USB | 无外露 USB 接口 |

风扇的 LuCI 界面使用本仓库专用插件，保留内核原生温控并允许设置四档 active 温度阈值，见 [风扇控制](FAN.md)。该功能在 WiFi / 无 WiFi 两版均保留，与 CR1000A 无风扇的硬件情况分别处理。

[OpenWrt 首次支持提交](https://github.com/openwrt/openwrt/commit/31c49dd07660a8c9a3b8a34f6fb66ec37244c948)明确列出 USB ports 为 none。[Askey RTQ7300T 官方规格](https://www.askey.com/products-detail/349/)和 [Spectrum WiFi 7 手册](https://d15yx0mnc9teae.cloudfront.net/sites/default/files/2024-10/WiFi%207%20User%20Guide%20v13.pdf)列出的接口为以太网、电源和复位。未据此推断板上不存在测试焊盘；没有外露接口也不意味着必须剔除所有 USB 内核模块。

2026-11-04 核对 VIKINGYFY/OpenWRT-CI 的 [IPQ53XX 发布](https://github.com/VIKINGYFY/OpenWRT-CI/releases/tag/IPQ53XX-VIKINGYFY-owrt-26.11.04-09.31.12)和 [IPQ807X 无 WiFi 发布](https://github.com/VIKINGYFY/OpenWRT-CI/releases/tag/IPQ807X-WIFI-NO-VIKINGYFY-owrt-26.11.04-09.30.53)，实际 manifest 均包含 `kmod-usb-core`、`kmod-usb3`、DWC3、高通控制器、USB 存储/网卡驱动及 `automount`。这些是其他目标的通用发布，不构成 SBE1V1K 实机验证。

本仓库保留 `owrt` 为本目标选择的 USB 驱动与 `automount` 默认，取消强制“零 USB 驱动”配置和产物限制，也不修改 USB 源码或设备树；只不选择打印、手机互联等无实际接口可用的应用。未使用模块仍会增加固件体积，加载时也可能占用内存，不能称为零成本；目前没有证据要求为了本设备删改上游驱动。

原生 LAN bridge 包含 `lan1 lan2 lan3`。设备树负责网口、MAC、PCIe、风扇等硬件描述；板级校准脚本从本机 `0:ART` 读取射频校准数据。构建仓库保留这些实现，不替换设备校准数据，不采用 CR1000A 的 ath11k、Q6、NAND 或网口修补。

带无线版本采用 `owrt` 选择的 **`ath12k-firmware-qcn9274-ddwrt`**、`ipq-wifi-askey_sbe1v1k` 和 `kmod-ath12k`。该固件包与官方 `ath12k-firmware-qcn9274` 不是同一个配置选项，不能同时照搬。设备依赖还包括 `kmod-hwmon-pwmfan`、`kmod-phy-realtek` 和 `rtl826x-firmware`；target 默认包含 `kmod-qcom-ppe`、`kmod-fs-f2fs` 和 `f2fs-tools`，后者依赖 `mkf2fs`、`f2fsck`。无无线版本移除无线包，保留有线网络、eMMC 和风扇依赖。

`owrt` 为 qualcommbe 的 ath12k 编译启用 `ATH12K_PPE_DS_SUPPORT`，采用该分支的原生 PPE 路径。`kmod-nss-wifi-drv` 的目标限制为 qualcommax 的 IPQ807x / IPQ60xx，不能将 CR1000A 的 NSS 无线配置用于 SBE1V1K。设备树另为 SBE1V1K 指定 `cma=256M`；构建保留该上游硬件设置，不用删驱动代替设备树评估。

来源：[设备树](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/target/linux/qualcommbe/dts/ipq9570-sbe1v1k.dts)、[网口与无线初始化](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/target/linux/qualcommbe/ipq95xx/base-files/etc/board.d/02_network)、[无线固件](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/package/firmware/ath12k-firmware/Makefile)、[ath12k 编译定义](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/package/kernel/mac80211/ath.mk)、[NSS 目标限制](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/package/qca-nss/nss-wifi-drv/Makefile)。

## 无线初始设置

`owrt` 原始无线生成脚本会默认启用无线，并填入预设国家、SSID 和通用口令；因此不能描述为“上游初始禁用”。本编译仓库将新生成配置的初始策略调整为无线禁用、SSID 为 `SBE1V1K`、不提供国家兜底值或通用口令，并保留按频段计算的原生加密默认值。启用前由使用者设置实际国家/地区、安全模式和口令；已有无线配置与 provision 数据不被覆盖。该调整属于构建仓库的明确定制，设备树与射频校准数据仍采用 `owrt` 原生实现。

来源：[owrt 无线配置生成脚本](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/package/network/config/wifi-scripts/files/lib/wifi/mac80211.uc)。

## 镜像与安装边界

上游设备采用 `Device/FitImage` 与 `Device/EmmcImage`，生成 initramfs、sysupgrade 和 factory 镜像。`factory.bin` 的构建流程只包含 rootfs 追加与对齐，它不是原厂 Web 刷机格式的承诺。

原生升级逻辑使用 eMMC 分区 `0:HLOS`、`rootfs` 和 `rootfs_data`。这些名称不代表可以在未知安装状态下直接手动写入；升级必须符合该设备的安装状态与官方流程。

### HTTP Recovery 布局与升级保护

2026-12-10 检查到一份 WiFi 固件的 sysupgrade tar 内核为 8,111,796 字节（约 7.74 MiB），rootfs 为 217,710,592 字节（约 207.63 MiB）。设备恢复页面显示原厂兼容 `mainline`，内核上限 7 MiB、rootfs 上限 122 MiB；两项均超限。总 eMMC 为 8 GB 并不意味着现有 rootfs 分区能使用全部空间。

[HTTP U-Boot 的 large 布局](https://github.com/YYH2913/http-uboot/blob/sbe1v1k/README.md#supported-partition-layouts)使用 32 MiB 的 `kernel`、1 GiB 的 `rootfs` 和剩余 `rootfs_data`。迁移会更改 GPT、chainloader 位置与原厂启动环境。容量可容纳镜像，不等同于实机启动已经验证；不应在未备份和未准备串口恢复时直接点击迁移。

本仓库对新构建做以下处理，不删除插件，不修改设备树：

- `Scripts/integrate_storage.py` 为 Askey 单独集成 `/lib/upgrade/sbe1v1k.sh`。按实际 GPT 标签及几何识别 mainline/large，拒绝未知布局；Askey 从原来的 Arista 共用升级分支拆出，其他设备继续原行为。
- 在 `platform_check_image` 和实际升级入口再次校验 sysupgrade 结构及目标容量。large 写 `kernel`，mainline 写 `0:HLOS`，均使用 `rootfs`、`rootfs_data`。失败发生在任何系统分区写入之前，不通过 `sysupgrade -F` 绕过该保护。
- `Scripts/firmware_layout.py` 解析未压缩 tar 的 CONTROL、kernel、root，检查 FIT 默认内核配置及数据哈希、SquashFS 头、重复/缺失/截断成员及容量。mainline/large 的容量结果写入 `ci-firmware-layout.json`，包含 tar 开销后的上传总量也受限制。运行时预检负责布局、容量与归档基础检查，不重做 CI 的完整 FIT 内容校验，也不能证明任意外部固件可启动。
- 产物校验用构建工具链的 `unsquashfs` 实读 factory 和实际 sysupgrade root 内的升级 helper、platform 脚本并核对 SHA256；`ci-storage-integration.json` 保存源码集成记录，`ci-storage-verification.json` 将成品脚本哈希绑定到 sysupgrade 哈希。发布阶段复核镜像与记录一致；旧构建只有源码记录也不能声称保护已打入镜像。补发的 `release-files.json` 保存重新计算的容量报告和保护验证状态。

HTTP Recovery 的 Firmware 页面应使用匹配布局的 `squashfs-sysupgrade.bin`。较新的恢复界面可能要求为没有布局标记的通用 tar 显式选择 mainline 或 large；按产物报告和设备实际布局选择，此选择不会改造固件。`factory.bin` 只有 rootfs，开头为 `hsqs`；它不是恢复页面要求的“FIT 内核加指定边界处 SquashFS”raw recovery 镜像。initramfs 用于 RAM 启动，也不应上传到 Firmware 作为永久系统镜像。

已下载、已安装的旧版固件不会因 CI 仓库更新而获得这些升级检查。新固件需要重新构建；首次装入时使用与实际布局匹配的恢复路径。此改动不提供自动分区、不写 boot0/boot1、不执行设备刷写。

首次支持提交给出的安装流程需要串口和 eMMC glitch，并明确要求完整备份 eMMC。该操作可能损坏或覆盖 bootloader。尤其在 glitch 后 eMMC 访问异常时，从 U-Boot 保存环境可能写错闪存位置；上游要求持久环境修改在 Linux 中进行。原厂系统再次完整启动还可能恢复默认 U-Boot 环境。

本仓库仅制作固件，不执行设备刷写，不提供危险的通用写盘或 U-Boot 命令。首次安装、已有系统升级和恢复应分别参照设备官方文档，确认适用的硬件与安装状态。

来源：[owrt 镜像构建实现](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/target/linux/qualcommbe/image/Makefile)、[owrt eMMC 升级实现](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/target/linux/qualcommbe/ipq95xx/base-files/lib/upgrade/platform.sh)、[官方设备页](https://openwrt.org/toh/askey/sbe1v1k)、[官方支持提交内的安装说明](https://github.com/openwrt/openwrt/commit/31c49dd07660a8c9a3b8a34f6fb66ec37244c948)。此次直接读取 Wiki 被 Anubis 拒绝；以上安装事实以官方源码提交为核验依据。

## 支持与验证限制

- `owrt` 使用定制无线固件和内核补丁；官方 OpenWrt 或其他分支的成功报告、已知问题和修复状态不能直接代表本版本。需要针对产物记录实际源码提交和实机表现。
- 包含 PPE 驱动及 ath12k direct-switch 支持，不能替代吞吐、稳定性或流量实际卸载的测试；本仓库不据软件包选择声称已经达到硬件转发性能。
- 静态检查只验证仓库规则、脚本和工作流结构；配置检查只验证所选目标与软件包能否解析；完整编译成功证明产物生成。以上均不等同于实机启动、四网口、三频无线、温控、恢复或升级验证。
- 本文不声称本仓库固件已经完成实机验证。下载后应核对 `sha256sums`，并结合本次运行日志、源码提交与构建记录判断具体版本。

OpenWrt 于 2026-08-23 合入 [SBE1V1K 支持提交](https://github.com/openwrt/openwrt/commit/31c49dd07660a8c9a3b8a34f6fb66ec37244c948)，其官方 snapshot 也已有对应镜像；本仓库实际使用的是源自 VIKINGYFY 的 `yjy116/immortalwrt:owrt`，仍需独立完成构建与设备验证。
