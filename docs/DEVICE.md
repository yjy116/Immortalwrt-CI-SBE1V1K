# SBE1V1K 设备与构建说明

硬件依据核验日期：2026-11-04；构建默认策略更新：2026-12-10。设备别名为 Askey SBE1V1K、Spectrum SBE1V1K、Askey RTQ7300T。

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

WiFi 版按使用者指定的美国室内部署设置新生成无线配置，三个 radio 默认启用，国家/地区为 `US`，口令均为 `77915558`。

| 频段 | SSID | 信道 / 带宽 | 加密 |
| --- | --- | --- | --- |
| 2.4 GHz | `SBE1V1K-2G` | 1 / EHT20 | WPA2/WPA3 混合、CCMP |
| 5 GHz | `SBE1V1K-5G` | 36 / EHT80 | WPA2/WPA3 混合、CCMP |
| 6 GHz | `SBE1V1K-6G` | 5 / EHT80 | WPA3-SAE、CCMP、强制 PMF；室内低功率模式 |

这些值只应用于新生成的接口；上游已有配置检测逻辑保留，不覆盖已经保存的无线设置。无 WiFi 版继续不包含无线驱动和固件。设备树与射频校准数据仍采用 `owrt` 原生实现。

来源：[owrt 无线配置生成脚本](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/package/network/config/wifi-scripts/files/lib/wifi/mac80211.uc)。

## 首次启动账号、下载目录与挂载

首启脚本仅用于 `askey,sbe1v1k`。管理地址默认 `192.168.70.1`；root 初始密码为 `77915558`，仅在 `/etc/shadow` 中唯一 root 记录的密码字段为空时写入 SHA-512 hash。已有 hash 或锁定标记原样保留。公开口令说明及实际认证 hash 存于 `Config/device-defaults.json`，不会将明文密码写进 shadow。

保留 qBittorrent。没有现存 profile、且没有自定义 profile 目录时，新建 `/etc/qbittorrent/qBittorrent/config/qBittorrent.conf` 并启用默认配置；WebUI 端口 8080、用户 `admin`、初始口令 `77915558`，认证使用 PBKDF2。已有 profile 或自定义目录保留。配置开启 CSRF / 点击劫持保护，关闭私网免认证白名单与 WebUI UPnP，未增加 WAN 放行规则。

下载目录为 `/srv/downloads`，未完成目录为 `/srv/downloads/.incomplete`，均使用持久 overlay。large 布局的 overlay 约 6 GiB，与系统配置和其他插件数据共享；建议始终保留至少 1 GiB 空闲，这不是自动配额。默认下载/上传各 1 个、总活动任务 2 个、总连接 100、单任务连接 40，关闭预分配。它不会为了下载格式化分区，也不会把 profile 目录误当作下载目录。

挂载策略为 `anon_mount=0`、`auto_mount=1`，关闭未显式配置分区的匿名挂载，保留自动挂载和已有挂载条目。LuCI 中 `/rom` 是只读固件镜像，接近满额属于正常现象；实际可写空间看 `/overlay`，不要因只读镜像使用率而格式化分区。

ttyd 通过 `Scripts/integrate_ttyd.py` 对已核对的 1.7.7 配方回移上游 libuv 事件循环修复。脚本校验源码归档与既有补丁摘要，未知配方或补丁变化会让构建停止以便复核。此修改保留终端功能；源码集成记录不代表所有部署的浏览器终端均已实测。

## 编译时间与来源记录

准备构建 matrix 时只采集一次真实 UTC 时刻，转换为 `Asia/Shanghai` 后，在 LuCI 固件版本行追加 `yjy116-%y.%m.%d-%H.%M.%S`。两种固件共用同次时间，variant 单独记录；新产物的发布标题和文件名使用同一标识。固件来源 revision、LuCI revision、内核信息和 `SOURCE_DATE_EPOCH` 均保留，不将源码提交时间伪装为当前编译时间。

`ci-build-identity.json` 保存时间、来源及修改前后文件摘要；`ci-device-defaults.json` 保存首启公开默认值与文件摘要；`ci-ttyd-integration.json` 保存配方和补丁证据。旧产物没有这些记录时，发布仍使用原任务创建时间与原默认说明，不补写新策略。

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
- 产物校验优先使用构建工具链的 `unsquashfs4`（上游安装名称），兼容旧的 `unsquashfs` 名称；先确认支持 `-cat`，不可用时回退到构建环境安装的 Ubuntu `squashfs-tools`。两种工具均实读 factory 和实际 sysupgrade root 内的升级 helper、platform 脚本并核对 SHA256，无法读取或哈希不符即停止收集。CHECK 用真实 `mksquashfs` 生成 XZ 小镜像，验证读取及篡改拒绝行为。`ci-storage-integration.json` 保存源码集成记录，`ci-storage-verification.json` 将成品脚本哈希绑定到 sysupgrade 哈希。发布阶段复核镜像与记录一致；旧构建只有源码记录也不能声称保护已打入镜像。补发的 `release-files.json` 保存重新计算的容量报告和保护验证状态。

HTTP Recovery 的 Firmware 页面应使用匹配布局的 `squashfs-sysupgrade.bin`。较新的恢复界面可能要求为没有布局标记的通用 tar 显式选择 mainline 或 large；按产物报告和设备实际布局选择，此选择不会改造固件。`factory.bin` 只有 rootfs，开头为 `hsqs`；它不是恢复页面要求的“FIT 内核加指定边界处 SquashFS”raw recovery 镜像。initramfs 用于 RAM 启动，也不应上传到 Firmware 作为永久系统镜像。

已下载、已安装的旧版固件不会因 CI 仓库更新而获得这些升级检查。新固件需要重新构建；首次装入时使用与实际布局匹配的恢复路径。此改动不提供自动分区、不写 boot0/boot1、不执行设备刷写。

首次支持提交给出的安装流程需要串口和 eMMC glitch，并明确要求完整备份 eMMC。该操作可能损坏或覆盖 bootloader。尤其在 glitch 后 eMMC 访问异常时，从 U-Boot 保存环境可能写错闪存位置；上游要求持久环境修改在 Linux 中进行。原厂系统再次完整启动还可能恢复默认 U-Boot 环境。

本仓库仅制作固件，不执行设备刷写，不提供危险的通用写盘或 U-Boot 命令。首次安装、已有系统升级和恢复应分别参照设备官方文档，确认适用的硬件与安装状态。

来源：[owrt 镜像构建实现](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/target/linux/qualcommbe/image/Makefile)、[owrt eMMC 升级实现](https://github.com/yjy116/immortalwrt/blob/a8d4a44c8ede4c703e8866fbf709b34dd1506294/target/linux/qualcommbe/ipq95xx/base-files/lib/upgrade/platform.sh)、[官方设备页](https://openwrt.org/toh/askey/sbe1v1k)、[官方支持提交内的安装说明](https://github.com/openwrt/openwrt/commit/31c49dd07660a8c9a3b8a34f6fb66ec37244c948)。此次直接读取 Wiki 被 Anubis 拒绝；以上安装事实以官方源码提交为核验依据。

## 实机验证记录

2026 年 12 月 12 日，用户反馈了以下两版固件在 SBE1V1K 实机上的验证结果。

| 固件版本 | 实机刷入 | 使用情况 |
| --- | --- | --- |
| [WiFi 版](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/releases/tag/sbe1v1k-wifi-yes-48906570035-1) | 成功 | 正常 |
| [无 WiFi 版](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/releases/tag/sbe1v1k-wifi-no-48906570035-1) | 成功 | 正常 |

两版来自[同一次构建](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/actions/runs/48906570035)，LuCI 编译标识均为 `yjy116-26.12.12-08.33.03`，镜像均要求 `large` 大分区布局。构建使用 [CI 提交 `9b74d88`](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/commit/9b74d887428bb1a98a1889e1d2537428cb1aa94a) 和 [`owrt` 源码提交 `60232ef`](https://github.com/yjy116/immortalwrt/commit/60232ef53207118d3b48bab1565d35d94539b630)。

## 支持与验证限制

- `owrt` 使用定制无线固件和内核补丁；官方 OpenWrt 或其他分支的成功报告、已知问题和修复状态不能直接代表本版本。需要针对产物记录实际源码提交和实机表现。
- 包含 PPE 驱动及 ath12k direct-switch 支持，不能替代吞吐、稳定性或流量实际卸载的测试；本仓库不据软件包选择声称已经达到硬件转发性能。
- CI 分别检查仓库规则、构建配置和固件产物。上述实机反馈仅覆盖表中两个版本的刷入和正常使用。四网口、三频无线、温控、恢复和升级等专项测试需要单独记录。
- 下载后请核对发布页的 SHA256 校验表，并结合运行日志、源码提交与构建记录确认具体版本。

OpenWrt 于 2026-08-23 合入 [SBE1V1K 支持提交](https://github.com/openwrt/openwrt/commit/31c49dd07660a8c9a3b8a34f6fb66ec37244c948)，其官方 snapshot 也已有对应镜像。本仓库使用源自 VIKINGYFY 的 `yjy116/immortalwrt:owrt`，后续版本的实机验证结果按构建标识分别记录。
