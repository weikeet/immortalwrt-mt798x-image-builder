# MeekuWrt — ImmortalWrt 25.12 MT798x 云编译

基于 GitHub Actions 的 MediaTek MT798x（Filogic）路由器 **ImmortalWrt 25.12** 自动编译仓库，源码采用 [chasey-dev/immortalwrt-mt798x-rebase](https://github.com/chasey-dev/immortalwrt-mt798x-rebase) `25.12` 分支（Linux 6.12 + `apk` 包管理 + MTK 闭源 `mt_wifi` 驱动与 HNAT 硬件加速）。

- 刷机与防砖指南：[docs/flashing.md](docs/flashing.md)
- 架构与维护说明：[docs/development.md](docs/development.md)

## 默认系统信息

| 项目 | 默认值 |
| --- | --- |
| 管理地址 | `192.168.6.1` |
| 主机名 | `MeekuWrt` |
| Root 密码 | 空（直接登录，建议首次登录后设置） |
| 默认 WiFi | 2.4G：`MeekuWrt` / 5G：`MeekuWrt-5G`（开放不加密） |
| 默认主题与语言 | Vantage（`luci-theme-vantage`）+ 简体中文 |
| 包管理器 | `apk`（本地未签名包使用 `apk add --allow-untrusted <pkg>.apk`） |

## 支持设备

| 机型代号 | 设备与硬件 | U-Boot 与分区要求 | 核心产物文件 |
| --- | --- | --- | --- |
| `cudy-tr3000-112m` | **Cudy TR3000 v1**<br>MT7981B · 512MB / 128MB SPI-NAND | 三分区 DHCP U-Boot 112M（NMBM，无独立 `initramfs`） | `*cudy_tr3000-v1-mtkuboot-squashfs-sysupgrade.bin` |
| `rax3000m-emmc` | **CMCC RAX3000M eMMC**<br>MT7981B · 512MB / 64GB eMMC | 官方 25.12 统一布局（`.itb` + `rootfs=512M`） | `*cmcc_rax3000m-squashfs-sysupgrade.itb`<br>`*initramfs-recovery.itb` / `*emmc-gpt.bin`<br>`*emmc-preloader.bin` / `*emmc-bl31-uboot.fip` |
| `netcore-n60-pro-512m` | **磊科 N60 Pro（硬改）**<br>MT7986A · 2GB / 512MB SPI-NAND | 无 NMBM（推荐 `U-Boot2025-WildEdition`）+ 506.5MB 全量 UBI | `*netcore_n60-pro-512m-squashfs-sysupgrade.itb`<br>`*initramfs-recovery.itb`<br>`*preloader.bin` / `*bl31-uboot.fip` |
| `clx-s20p` | **超级路由 CLX-S20P**<br>MT7986A · 2GB / 128GB eMMC | eMMC GPT 布局（`rootfs=512M`，兼容 `supergateway,s20p`） | `*clx_s20p-squashfs-sysupgrade.bin`<br>`*clx_s20p-initramfs-kernel.bin` |

> **刷机前必读**：跨分区布局刷机（如 RAX3000M 从旧版 Kwrt `.bin` 切换为官方 `.itb`）以及 **4K+256 大页闪存硬改 N60 Pro**（切勿刷入附带的 2K+128 `*preloader.bin`）均有变砖风险，请务必先查阅 [docs/flashing.md](docs/flashing.md)。

## 内置功能

| 功能类别 | `cudy-tr3000-112m` | `rax3000m-emmc` / `netcore-n60-pro-512m` / `clx-s20p` |
| --- | :---: | :---: |
| **Honk**（内置 Doona 面板 + 内核 BTF/eBPF） | ✅ | ✅ |
| **OpenClash**（内置 Mihomo 核心） | ❌ | ✅ |
| **MTK WiFi 管理 & Turbo ACC（HNAT）** | ✅ | ✅ |
| **TTYD 网页终端 & UPnP** | ✅ | ✅ |
| **Tailscale / Bandix 流量监控 / Lucky** | ❌ | ✅ |
| **FM350-GL 5G 模组管理（含 modexec / SSH 转发）** | ✅ | ❌ |
| **Docker / Samba / KSMBD** | ❌ | ❌（eMMC 机型仅预装常用磁盘工具，不自动挂载 `/opt`） |

完整包配置见 [configs/](configs/)。注意事项：
- 高容量机型同时预装 **Honk** 与 **OpenClash**，运行时**请只启用其一**，避免 DNS 与透明代理规则冲突。
- 若 eBPF/TPROXY 透明代理与硬件加速冲突，可在 **网络 → Turbo ACC** 中按需调整或关闭 MTK HNAT。

## 云编译方法

1. 打开仓库 **Actions → Build MeekuWrt 25.12 MT798x → Run workflow**。
2. 选择参数：`device`（`all` 并行编译全部 4 台，或指定单台设备）与 `publish_release`（默认开启）。
3. 构建完成后：
   - **Workflow Artifact** 保留 **7 天**；
   - **GitHub Release** 按 `<device>-<YYYYMMDD-HHMMSS>` 发布，每台设备自动保留最新 **5** 个版本；
   - 每次产出均附带 `*.manifest`、`profiles.json`、`build.config` 与 `SHA256SUMS`。

## 致谢

- 上游源码：[chasey-dev/immortalwrt-mt798x-rebase](https://github.com/chasey-dev/immortalwrt-mt798x-rebase)
- 参考仓库：[Groupguanfang/ActionsOpenWrtMT798X](https://github.com/Groupguanfang/ActionsOpenWrtMT798X)、[Groupguanfang/immortalwrt-rax3000m-emmc-apk](https://github.com/Groupguanfang/immortalwrt-rax3000m-emmc-apk)、[weekdaycare/immortalwrt-mt7981-cudy-tr3000](https://github.com/weekdaycare/immortalwrt-mt7981-cudy-tr3000)、[bnaand/immortalwrt-mt798x-cudy-tr3000-6.6](https://github.com/bnaand/immortalwrt-mt798x-cudy-tr3000-6.6)
