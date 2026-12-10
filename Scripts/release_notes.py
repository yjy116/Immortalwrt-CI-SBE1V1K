"""Render visible firmware links and build information for a release."""
import json
from pathlib import Path
from urllib.parse import quote

BYTES_PER_MIB = 1024 * 1024


def download_url(args, filename):
    return f"https://github.com/{args.repository}/releases/download/{quote(args.tag, safe='')}/{quote(filename, safe='')}"


def firmware_links(args, plan):
    labels = (("sysupgrade", "系统升级固件"), ("factory", "Factory 镜像"),
              ("initramfs", "Initramfs 恢复镜像"))
    links = []
    for marker, label in labels:
        image = next(item for item in plan["firmware"] if marker in item["original"])
        links.append(f"- [{label}（{image['size'] / BYTES_PER_MIB:.1f} MiB）]({download_url(args, image['name'])})")
    return "\n".join(links)


def package_info(directory):
    manifest = next(Path(directory).glob("*.manifest"))
    entries = dict(line.split(" - ", 1) for line in manifest.read_text().splitlines())
    plugins = sorted(name for name in entries if name.startswith(("luci-app-", "luci-theme-")))
    return entries["kernel"].split("~", 1)[0], " ".join(plugins)


def layout_notes(plan):
    report = plan.get("firmware_layout")
    if not report:
        return "**缺少分区兼容性报告；刷写前必须核对实际分区和镜像大小。**"
    layouts = report["compatible_layouts"]
    if layouts == ["large"]:
        heading = "**本镜像需要 large 大分区布局；不能刷入 mainline 的 7 MiB / 122 MiB 分区。**"
    else:
        heading = f"**镜像格式与容量匹配的布局：{' / '.join(layouts)}。**"
    sizes = (f"内核 {report['kernel_bytes'] / BYTES_PER_MIB:.2f} MiB；"
             f"rootfs {report['rootfs_bytes'] / BYTES_PER_MIB:.2f} MiB。")
    runtime = ("本构建已核验 sysupgrade 中的分区升级保护脚本；运行本固件后发起的升级，会识别实际布局并在写入前检查容量。"
               if plan.get("storage_guard") else
               "此旧构建没有分区升级保护记录；容量匹配不能据此确认 large 布局下的系统内升级安全。")
    return (f"{heading}\n\n{sizes} {runtime}\n\n"
            "首次安装由当前正在运行的旧系统执行，待刷入镜像中的新保护尚未生效。"
            "旧系统若仍硬编码 0:HLOS，不能用它在 large 布局下升级；应先备份，"
            "通过支持实际布局的 HTTP Recovery 安装，并核对页面目标分区和本报告。\n\n"
            "布局迁移会改写分区表与启动环境，必须先备份并准备串口恢复；本固件不会自动迁移。"
            "HTTP Recovery 使用 sysupgrade.bin；不要上传 rootfs-only 的 factory.bin 或 initramfs.itb。"
            "较新版恢复页面若要求声明镜像布局，按本报告和设备实际布局选择；下拉选择不会转换镜像。")


def defaults_notes(artifacts, wifi):
    """Describe the artifact's recorded defaults, never today's defaults for old builds."""
    path = Path(artifacts) / "ci-device-defaults.json"
    if not path.exists():
        wireless = ("WiFi 名称：SBE1V1K；初始禁用，启用前设置实际国家和加密口令。"
                    if wifi == "yes" else "无线功能：此版本不含 WiFi 驱动和固件。")
        return "登录密码：无；首次登录请设置 root 密码。\n" + wireless
    record = json.loads(path.read_text(encoding="utf-8"))
    public = record.get("public_defaults")
    if not isinstance(public, dict):
        return "该构建未附公开默认值说明；登录与无线设置请查原构建对应的设备说明。"
    required = ("root_password", "qbittorrent_password", "qbittorrent_username", "qbittorrent_download_dir",
                "minimum_recommended_free_mib", "wifi_password", "wifi_country", "wifi_ssids")
    if record.get("schema") != 1 or any(key not in public for key in required):
        raise ValueError("Incomplete device defaults release record")
    if (not isinstance(public["wifi_ssids"], list) or len(public["wifi_ssids"]) != 3
            or not all(isinstance(value, str) and value for value in public["wifi_ssids"])
            or type(public["minimum_recommended_free_mib"]) is not int
            or public["minimum_recommended_free_mib"] <= 0):
        raise ValueError("Invalid device defaults release record")
    wireless = (f"无线：默认启用；国家/地区 {public['wifi_country']}；SSID：{' / '.join(public['wifi_ssids'])}；"
                f"密码：{public['wifi_password']}。"
                if wifi == "yes" else "无线功能：此版本不含 WiFi 驱动和固件。")
    reserve = public["minimum_recommended_free_mib"] / 1024
    return (f"登录用户：root；初始密码：{public['root_password']}。仅首次启动的空密码字段填入，已有密码或锁定状态保留。\n"
            f"{wireless}\n"
            f"qBittorrent 保留：WebUI {public['qbittorrent_username']} / {public['qbittorrent_password']}；"
            f"内置下载目录 {public['qbittorrent_download_dir']}，与系统共享 overlay，建议至少保留 {reserve:g} GiB。"
            "已有 qBittorrent profile 或自定义配置目录保留。\n"
            "新默认配置关闭匿名分区挂载并保留自动挂载；没有执行布局迁移。")


def render_notes(args, plan):
    kernel, plugins = package_info(args.artifacts)
    source = plan["source"]
    version = "WiFi 版" if plan["wifi"] == "yes" else "无 WiFi 版"
    defaults = defaults_notes(args.artifacts, plan["wifi"])
    identity = plan.get("build_identity")
    build_time_origin = "同次构建共享时间" if identity else "原构建任务创建时间"
    identity_line = f"\nLuCI 编译标识：{identity['display_tag']}" if identity else ""
    ttyd_line = ("\nttyd：构建记录包含已核对版本的 libuv 事件循环兼容补丁。"
                 if (Path(args.artifacts) / "ci-ttyd-integration.json").exists() else "")
    fan = ("\n风扇控制：系统 → 风扇控制；支持四档温度阈值，默认原生自动温控。"
           if "luci-app-sbe1v1k-fan" in plugins.split() else "")
    config = next(item for item in plan["assets"] if item["original"] == "config.txt")
    return f"""## 固件下载 · {version}

{firmware_links(args, plan)}

[SHA256 校验表]({download_url(args, plan['checksum_file'])}) · [编译配置]({download_url(args, config['name'])})

{layout_notes(plan)}

源码：{source['repository']}
分支：{source['branch']}
提交：{source['commit']}

配置：SBE1V1K-WIFI-{plan['wifi'].upper()}（{version}）
平台：qualcommbe / ipq95xx
构建时间：{plan['build_time']}（北京时间，{build_time_origin}）{identity_line}
内核版本：{kernel}

登录地址：192.168.70.1
{defaults}{fan}{ttyd_line}

插件列表：{plugins}

构建记录归档保留原始配置、来源、校验值和 profiles.json；release-files.json 提供原文件名到本页文件名的对应关系。固件只重命名，内容不变。
CI 提交：{plan['ci_commit']}
原构建：https://github.com/{args.repository}/actions/runs/{plan['run_id']}

factory.bin 不是原厂 Web 直刷包；首次安装请阅读 [设备说明](https://github.com/{args.repository}/blob/main/docs/DEVICE.md)。
本发布证明编译和产物校验通过，不代表实机验证。
"""
