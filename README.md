# ImmortalWrt CI · SBE1V1K

为 Askey / Spectrum **SBE1V1K（RTQ7300T）** 编译 ImmortalWrt 固件的 GitHub Actions 仓库。参考 [Immortalwrt-CI-CR1000A-OWRT](https://github.com/yjy116/Immortalwrt-CI-CR1000A-OWRT)，使用同一源码分支 [yjy116/immortalwrt:owrt](https://github.com/yjy116/immortalwrt/tree/owrt)，其直接上游为 [VIKINGYFY/immortalwrt:owrt](https://github.com/VIKINGYFY/immortalwrt/tree/owrt)。设备目标为 `qualcommbe/ipq95xx`。

## 实机验证

2026 年 12 月 12 日，用户确认 **WiFi 版和无 WiFi 版均已成功刷入 SBE1V1K 实机，使用正常**。两版的 LuCI 编译标识均为 `yjy116-26.12.12-08.33.03`，均需 `large` 大分区布局。

[WiFi 版下载](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/releases/tag/sbe1v1k-wifi-yes-48906570035-1) · [无 WiFi 版下载](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/releases/tag/sbe1v1k-wifi-no-48906570035-1) · [实机验证记录](docs/DEVICE.md#实机验证记录)

## 默认设置

| 项目 | 配置 |
| --- | --- |
| 管理地址 | `192.168.70.1` |
| 主机名 | `SBE1V1K` |
| 管理用户 | `root`，初始密码 `77915558`；仅在首次启动的 root 密码字段为空时填入，已有密码或锁定状态保留 |
| 无线 | WiFi 版默认启用，国家/地区 `US`；`SBE1V1K-2G` / `SBE1V1K-5G` / `SBE1V1K-6G`，密码均为 `77915558` |
| qBittorrent | 保留；新 profile 默认启用，WebUI `admin` / `77915558`，端口 `8080`，下载目录 `/srv/downloads` |
| 主题 | Vantage |
| LuCI 编译标识 | 版本行追加 `yjy116-年.月.日-时.分.秒`，例如 `yjy116-26.12.10-16.27.27`（北京时间） |
| 源码 | 每次构建跟随 `yjy116/immortalwrt:owrt` 最新提交 |

源码地址和分支记录在 [Config/source.json](Config/source.json)，不固定主源码提交。你同步 `yjy116/immortalwrt:owrt` 后，下一次运行会使用更新后的分支。一次运行先解析最新提交，再让 WiFi / 无 WiFi 两个任务使用该次解析的同一源码版本，避免构建期间分支更新造成版本不一致；实际 SHA 写入产物供追溯。

常用插件及来源已按参考仓库对齐，包括 HomeProxy、PassWall、OpenClash、Nikki、DAE / DAED、Honk / Doona、qBittorrent、AdGuard Home、DDNS-Go、Lucky、Tailscale、EasyTier、NATMapT、SQM、UPnP、ttyd、Samba4、WireGuard、ZeroTier、磁盘管理、WOLUltra 和流量统计；主题包括 Vantage、Aurora 和 Footstrap。具体来源与分支见 [插件说明](docs/PLUGINS.md)。

SBE1V1K 没有外露 USB 接口，不选择 USB 打印、手机互联等应用。USB 内核驱动、`automount` 及其依赖保留源码原生默认，不为剔除它们维护补丁或额外构建限制。保留服务于板载 eMMC 的磁盘和文件系统工具；依据见 [设备说明](docs/DEVICE.md)。

Honk 的停止操作会保存关闭状态。设备开机时按已保存的开关状态启动服务。主动启动或重启可以开启 Honk，首次启动时由上游脚本自动准备配置。Doona 由同一 Honk 服务提供。

Honk 清理共享网络资源前会检查 DAE/DAED，避免破坏仍在运行的另一后端；正常残留回收及开关行为保持不变，详见[插件说明](docs/PLUGINS.md)。

两种固件均加入 SBE1V1K 专用的 **系统 → 风扇控制** 页面。默认沿用原生自动温控，也可保存四档温度阈值并在重启后应用；关闭自定义会恢复设备树默认值。PWM 仍由内核控制，高温保护保持不变，详见 [风扇插件说明](docs/FAN.md)。

## 开始编译

1. 打开本仓库的 [Actions](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/actions)，选择 `SBE1V1K.yml` 对应的编译工作流。
2. 点击 **Run workflow**，按下表选择参数。
3. 完成后从该次运行的 **Artifacts** 下载结果；完整固件构建启用 `PUBLISH` 时也会发布到 [Releases](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/releases)。

| 参数 | 默认值 | 含义 |
| --- | --- | --- |
| `WIFI_MODE` | `both` | `both` 同时构建带无线与无无线版本；`yes` 仅带无线；`no` 仅无无线 |
| `CONFIG_ONLY` | `false` | 为 `true` 时只解析并验证配置、保存配置与来源记录，不编译固件或发布 Release |
| `PUBLISH` | `true` | 完整固件构建成功后发布 Release |

带无线版本使用 owrt 的 ath12k 驱动、`ath12k-firmware-qcn9274-ddwrt` 固件及 SBE1V1K 板级数据。两种版本均保留原生 QCOM PPE、eMMC 和风扇依赖。无无线版本用于有线路由用途。构建保存实际源码提交，便于定位结果；分支更新后，不同运行会得到不同源码。

本仓库按使用者选择设置新生成的无线默认值：国家/地区 `US`，三个频段分别使用 `SBE1V1K-2G`、`SBE1V1K-5G`、`SBE1V1K-6G`，密码 `77915558`，默认启用。2.4 / 5 GHz 使用 WPA2/WPA3 混合模式，6 GHz 使用 WPA3-SAE、强制 PMF 与室内低功率模式；信道及带宽见 [设备说明](docs/DEVICE.md#无线初始设置)。已有无线配置继续由上游检测逻辑保留。CI 仓库分支为 `main`，固件源码分支为 `owrt`，请勿混淆。

初始口令按使用者授权公开说明。系统 shadow 使用 SHA-512 hash，qBittorrent 使用 PBKDF2；hash 及对应公开说明保存在 `Config/device-defaults.json`。首启脚本只为空的 root 密码字段填值，保留已有密码及锁定状态；已有 qBittorrent profile 或自定义 profile 目录不会被默认值覆盖。

qBittorrent 下载到持久的 `/srv/downloads`，未完成文件在 `.incomplete` 子目录；其配置目录仍为 `/etc/qbittorrent`。large 布局下下载与系统共用约 6 GiB 的 overlay，建议至少预留 1 GiB；这项预留是使用建议，不是自动磁盘配额。默认下载并发 1、上传并发 1、总活动任务 2、总连接 100、单任务连接 40，关闭预分配。WebUI 使用认证，关闭私网免认证白名单及自动 UPnP 映射；固件没有为它新增 WAN 放行规则。

新固件关闭匿名分区挂载并保留自动挂载，避免将没有显式配置的固件分区作为数据卷挂载；不会格式化或扩容分区。ttyd 对已核对的 1.7.7 配方加入上游 libuv 事件循环修复，避免新 libwebsockets 环境中刚启动便退出；配方变化时要求重新核对。

无无线版本移除 ath12k 驱动及对应固件，不修改设备树或回收无线保留内存。`192.168.70.1` 是新安装或恢复默认后的地址；保留旧配置升级时，已有 LAN 地址通常继续生效。

`CHECK.yml` 在 push / pull request 时执行仓库静态验证。配置检查、完整固件编译和实机测试是不同验证阶段；不能互相替代。

## 编译缓存

完整构建使用与 CR1000A 相同范围的缓存：`.ccache`、`staging_dir/host` 和 `staging_dir/toolchain-*`。冷构建先在独立步骤编译工具与工具链，成功后立即保存预热缓存；即使后面的插件编译失败，下次仍可复用这部分。整轮产物验证成功后再保存含最新 `.ccache` 的完整缓存。

缓存兼容键包含工具/工具链/目标源码树、展开后的有效配置、构建脚本、主机系统/架构/编译器和构建路径。普通源码提交或插件版本更新不会仅因 SHA 改变而废弃缓存；涉及上述兼容条件的变化会重新预热。缓存恢复仍从当次最新源码和插件分支构建，不会把旧固件直接当成新结果。

日志沿用 CR1000A 的常规简洁输出。固件并行编译失败时，明确提示后以 `make -j1 V=s` 再编译并输出详细诊断；如果第二次仍失败，任务会失败。`build-logs-wifi-*` Artifact 保留预热、下载、首次编译和存在时的详细重试日志。

完整构建会先清理 GitHub 临时 Runner 中未使用的 Swift、GHCup、CodeQL、Miniconda、Julia、浏览器测试工具、PowerShell 和 Vcpkg 等预装 SDK，系统编译工具和其余工具缓存保留。此清理与工具链安装分别执行，不因清理脚本变化废弃兼容的编译缓存。`runner-storage.log` 记录清理前后的磁盘容量、inode 和实际清理目录大小，`ci-disk.log` 记录固件编译前后状态，均随构建日志上传。

2026-11-05 排查 [41822380302 的 WiFi 失败任务](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/actions/runs/41822380302/job/126548527295)：GitHub 的检查注释明确记录 Runner 写日志时发生 `No space left on device` 并异常退出，后续日志上传未能执行。无 WiFi 任务及其风扇插件产物校验成功，但不能据此认定两版均成功。新增 SDK 清理与空间记录用于修正这次存储耗尽问题；已丢失的 WiFi 任务日志不能用于推断具体占用目录。

修复后的 [41942365611](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/actions/runs/41942365611) 已完成双版本编译与发布：[WiFi 版](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/releases/tag/sbe1v1k-wifi-yes-41942365611-1)、[无 WiFi 版](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/releases/tag/sbe1v1k-wifi-no-41942365611-1)。两台 Runner 各额外释放约 13 GiB，编译结束分别剩余约 58 / 60 GiB；两版均实际命中约 235 MB 的工具链预热缓存，跳过重新预热，并在首次并行编译中成功。固件内风扇插件的 11 个安装文件、权限、菜单及 `S99sbe1v1k-fan` 开机链接已实读核验。该次编译 CI 为 `06882596`，实际主源码为 `ec73307670005a1f00cbeb039dc90709fa2a871e`；Linux 仓库检查 110 项通过、无跳过。

每次 Actions Summary 会显示实际恢复的缓存键，产物 `ci-cache.json` 保存兼容性依据。没有缓存的首次编译不会因此立即加速，后续命中才可省去重复的工具链工作；插件自身的 Go/Rust 等构建仍可能耗时。缓存不包含完整 `build_dir`、目标 staging、feeds、下载目录或旧固件。

2026-11-04：[完整构建](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/actions/runs/41763922900)的 WiFi / 无 WiFi 两个编译任务及产物检查均成功，均未触发详细重试。`ci-compile.log` 分别为 311 / 306 行；完整缓存分别保存约 932 / 891 MB。本轮是冷构建，尚未实测缓存恢复后的提速。

该次运行的旧发布命令遇到权限错误，已通过[独立发布工作流](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/actions/runs/41783824145)使用原 Artifact 成功发布：[WiFi 版](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/releases/tag/sbe1v1k-wifi-yes-41763922900-1)、[无 WiFi 版](https://github.com/yjy116/Immortalwrt-CI-SBE1V1K/releases/tag/sbe1v1k-wifi-no-41763922900-1)。来源为当次解析的 `owrt` 提交 `a8d4a44c8ede4c703e8866fbf709b34dd1506294`；此处仅记录验证结果，不锁定后续构建。尚无实机验证记录。

## 下载文件

发布标题使用 `SBE1V1K-WIFI-YES/NO-yjy116-owrt-日期时间`，固件文件名也包含 `wifi-yes/no` 和日期时间。新构建在 matrix 准备阶段只采集一次真实构建时间，两种固件的 LuCI 版本行、发布标题及文件名复用同一个北京时间标识，格式为 `%y.%m.%d-%H.%M.%S`。不使用 `SOURCE_DATE_EPOCH` 冒充当前时间，不覆盖固件来源 revision、LuCI revision 或内核信息。`ci-build-identity.json` 保存时间、variant、源码来源以及修改前后的 LuCI 文件 hash。

没有该记录的旧产物继续采用原 GitHub 构建任务创建时间；补发时不改成补发日期，也不会把新口令和无线默认值写到旧固件说明中。Release 标签仍使用 `sbe1v1k-wifi-<mode>-<runid>-<attempt>`，已有发布页链接保持不变；附件下载地址随文件名更新。

发布说明顶部提供三种固件的直接下载链接。每版只有 7 个上传附件：3 个固件、编译配置、软件包 manifest、SHA256 校验表和 `build-records-*.tar.gz`，加上 GitHub 自动生成的两个源码包共 9 项，无需展开隐藏列表就能看到固件。固件内容不变；新校验表对应本页的新文件名。原 `sha256sums`、`SHA256SUMS-CI`、`*.buildinfo`、`profiles.json`、来源记录及包归档完整保存在构建记录压缩包中，`release-files.json` 记录原文件名到发布文件名的对应关系。Actions Artifact 继续保留原始文件名。

启用发布时，运行开始即创建指向本次 CI 提交的标签；发布前再次校验标签，避免长时间编译期间 `main` 更新影响发布权限。`attempt` 使用准备任务输出的构建批次，因此仅重跑失败的发布任务可复用原 Artifact；重跑全部任务则建立新批次。固件先上传到草稿，全部上传成功后才正式发布；上传失败可续传该草稿，已正式发布的版本不会被替换。失败构建可能留下没有 Release 的标签。

正在构建的标签需要保留到发布完成。`41942365611` 的两个标签在创建后、发布前缺失，导致首次发布被校验拒绝；恢复为原 CI 提交后，仅重试失败的发布任务即成功，未重新编译。恢复标签时必须核对原任务的完整 CI SHA，不能把标签改指向当时的最新 `main`。

已完成编译但发布失败时，也可运行 `PUBLISH.yml`，填写原构建的 `RUN_ID`、`BUILD_ATTEMPT` 和 WiFi 版本。它会确认原构建成功、核对原 CI 标签、下载并校验原 Artifact，然后使用当前发布脚本重新发布，无需重新编译。原构建的工作流不会因仓库后来更新而改变，因此这个入口也能修复旧运行的发布问题；Artifact 必须仍在保留期内。

| 文件名中的标识 | 用途 |
| --- | --- |
| `initramfs-uImage`（`.itb`） | RAM 启动、首次安装流程与恢复所需镜像 |
| `squashfs-sysupgrade`（`.bin`） | 已按适用流程安装 OpenWrt / ImmortalWrt 后的系统升级 |
| `squashfs-factory`（`.bin`） | 上游生成的 rootfs 镜像，不能按名称推断为原厂 Web 可直接刷入的固件 |

**首次安装涉及设备专用的串口、eMMC 与启动环境操作。** 请先阅读 [设备说明](docs/DEVICE.md) 和其中的官方来源。本仓库不提供一键刷机脚本。各版本的实机使用情况见[实机验证记录](docs/DEVICE.md#实机验证记录)。

## HTTP U-Boot 分区兼容性

使用 [SBE1V1K HTTP Recovery](https://github.com/YYH2913/http-uboot/tree/sbe1v1k) 时，应选择 `squashfs-sysupgrade.bin`。`factory.bin` 是单独的 SquashFS rootfs，`initramfs-uImage.itb` 是 RAM 启动镜像，两者都不是该页面所需的系统升级包。

| 实际布局 | 内核分区 | rootfs 分区 | HTTP 总上传上限 |
| --- | --- | --- | --- |
| `mainline` 原厂兼容布局 | `0:HLOS`，7 MiB | 122 MiB | 129 MiB，包含 tar 开销 |
| `large` 大分区布局 | `kernel`，32 MiB | 1 GiB | 1 GiB，包含 tar 开销 |

CI 会解析实际 sysupgrade tar，检查设备标识、成员格式及各分区容量，并生成 `ci-firmware-layout.json`。没有任何兼容布局的镜像会使构建失败。Release 顶部显示兼容布局和实际内核/rootfs 大小；**如果显示“需要 large 大分区布局”，不能直接刷入 mainline**，也不能通过改文件名或放宽网页限制解决。报告保存在 Actions Artifact 和 Release 的构建记录归档中。

本仓库为新固件加入 SBE1V1K 专用升级检查：按实际 eMMC 标签与位置区分两种布局，在写入前检查归档与容量，large 使用 `kernel`，mainline 使用 `0:HLOS`。构建结束后从实际 sysupgrade 内的 SquashFS 读取并核验升级脚本，将脚本和镜像哈希绑定到 `ci-storage-verification.json`；源文件集成记录单独保存在 `ci-storage-integration.json`。该保护不会回补到已安装的旧固件；旧系统的 `sysupgrade` 仍可能硬编码 `0:HLOS`。运行时预检不替代 CI 中的 FIT 内容校验或实机启动验证。

保留现有插件及依赖。若要精简，须先提供插件和依赖的占用列表，再由使用者确定删除项目。布局迁移是另一个会改写 GPT 和启动环境的操作，必须先备份、准备串口恢复并核对固件；本仓库不自动迁移设备。详见 [设备说明](docs/DEVICE.md#http-recovery-布局与升级保护)。

## 修改配置

在 `Config/` 中调整编译选项，在 `Scripts/defaults.py` 中设置默认 IP、主机名、主题和新生成无线配置；`Config/device-defaults.json` 保存首次启动的账号、qBittorrent 与挂载策略。LAN 地址和主机名只修改上游生成默认值，保留配置升级时不会由本仓库脚本重置。Vantage 首次注册沿用其上游行为，可能切换已有主题。修改后运行静态检查；完整构建会先展开并验证配置，确认所需软件包没有被依赖解析取消。`CONFIG_ONLY=true` 可用于单独诊断，无需每次重复运行。

本地检查：`python3 -m unittest discover -s Tests -v`。Linux CI 安装 Lua 和 BusyBox，首启测试执行真实 BusyBox shell；还运行 shell 语法检查与 actionlint。每个显式配置选项均会在 `make defconfig` 后核对，缺包会使任务失败。

`ci-device-defaults.json` 保存首启策略、公开默认值及文件摘要；`ci-ttyd-integration.json` 保存 ttyd 源码、补丁与配方摘要；`ci-build-identity.json` 保存编译时间与版本行修改证据。三项记录在配置检查和完整构建中都会归档，并加入 `SHA256SUMS-CI`；发布说明读取原产物中的公开默认值，不从当前仓库猜测旧构建设置。

主源码跟随 `owrt`，官方 feeds 按源码提供的分支更新，实际 SHA 均记录到产物中。CI 读取源码 fork，由你负责同步 fork；同步后无需修改本仓库的提交配置。`Config/packages.json` 只指定外部插件仓库与分支，不固定其提交。每次新运行解析各插件最新提交，两种版本共享当次解析结果；实际 SHA 保存到 `ci-packages.json`。DAE / DAED、Honk / Doona 的组件版本和校验值沿用当次插件分支的配方，详见 `ci-backend-components.json`；这不表示绕过配方独立追逐内核/UI 开发分支。部分二进制下载配方并无固定内容哈希，因此不宣称完全可复现构建。

只安装选中插件及其递归依赖，外部包的官方 feed / host 依赖列在 `Config/packages.json` 的 `feed_dependencies` 中。不安装无关的软件包集合；Kconfig 输出错误时，即使命令返回零也会使配置验证失败。

请保留 SBE1V1K 的原生设备树、校准数据处理和网口定义。eMMC 写入仍使用上游实现，仅在 SBE1V1K 入口增加布局识别与镜像预检；其他机型不变。参考仓库中针对 CR1000A 的设备修补不能直接用于本机型。

## 来源

- [ImmortalWrt](https://github.com/immortalwrt/immortalwrt)
- [构建源码 yjy116/immortalwrt:owrt](https://github.com/yjy116/immortalwrt/tree/owrt)
- [直接上游 VIKINGYFY/immortalwrt:owrt](https://github.com/VIKINGYFY/immortalwrt/tree/owrt)
- [OpenWrt SBE1V1K 设备页](https://openwrt.org/toh/askey/sbe1v1k)
- [CR1000A 参考编译仓库](https://github.com/yjy116/Immortalwrt-CI-CR1000A-OWRT)
- [设备适配依据、安装与支持限制](docs/DEVICE.md)
