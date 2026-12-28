# 设备刷机与防砖指南

本文面向实际刷机与升级操作，涵盖 4 款支持设备的分区布局要求、防砖要点与刷机前核对方法。项目概览见 [README.md](../README.md)，架构与编译细节见 [development.md](development.md)。

## 一、设备分区布局与产物对照

| 机型代号 | 型号与硬件 | U-Boot 与分区布局 | `rootfs` / `initramfs` | 主要固件与底层产物 |
| --- | --- | --- | --- | --- |
| `cudy-tr3000-112m` | **Cudy TR3000 v1**<br>MT7981B · 512MB / 128MB SPI-NAND | 三分区 DHCP U-Boot 112M（NMBM） | 默认 / 禁用独立 `initramfs` | `*cudy_tr3000-v1-mtkuboot-squashfs-sysupgrade.bin` |
| `rax3000m-emmc` | **CMCC RAX3000M eMMC**<br>MT7981B · 512MB / 64GB eMMC | 官方 ImmortalWrt 25.12 统一布局（`.itb` + 新 GPT） | `512M` / 独立 `initramfs` | `*cmcc_rax3000m-squashfs-sysupgrade.itb`<br>`*initramfs-recovery.itb` / `*emmc-gpt.bin`<br>`*emmc-preloader.bin` / `*emmc-bl31-uboot.fip` |
| `netcore-n60-pro-512m` | **磊科 N60 Pro（硬改）**<br>MT7986A · 2GB / 512MB SPI-NAND | 无 NMBM 布局（推荐 `U-Boot2025-WildEdition`）+ 506.5MB 全量 UBI | UBI / 独立 `-recovery.itb` | `*netcore_n60-pro-512m-squashfs-sysupgrade.itb`<br>`*initramfs-recovery.itb`<br>`*preloader.bin` / `*bl31-uboot.fip` |
| `clx-s20p` | **超级路由 CLX-S20P**<br>MT7986A · 2GB / 128GB eMMC | CLX-S20P eMMC GPT 布局（兼容 `supergateway,s20p`） | `512M` / 独立 `initramfs` | `*clx_s20p-squashfs-sysupgrade.bin`<br>`*clx_s20p-initramfs-kernel.bin` |

> 每次构建除上表固件与引导文件外，均附带 `*.manifest`、`profiles.json`、`build.config` 与 `SHA256SUMS`。

## 二、各机型刷机与防砖要点

### 1. CMCC RAX3000M eMMC（`rax3000m-emmc`）

- **严禁跨布局混刷**：本固件采用**官方 25.12 统一布局**（新 GPT + `.itb` + `production` 分区），与旧版 Kwrt / hanwckf 传统 eMMC 布局（独立 `kernel` + `rootfs` 分区、`.bin` 格式）完全不兼容，**直接硬刷必砖**。
- **避免误刷 NAND 镜像**：CI 产物收集已过滤 `*-nand-*` 文件，请仅使用本仓库 Release 产物。
- **从旧布局切换到官方 25.12 统一布局的标准步骤**：
  1. 在现有系统或恢复环境中备份 `factory` / EEPROM 等关键分区。
  2. 依次更新新版底层文件：`*emmc-gpt.bin`、`*emmc-preloader.bin`、`*emmc-bl31-uboot.fip`（按当前 U-Boot 支持的写入方式或 `dd` 对应目标分区操作）。
  3. 重启进入新版 U-Boot，通过 TFTP/Web **引导** `*initramfs-recovery.itb` 进入临时恢复系统。
  4. 在临时恢复系统中刷入 `*cmcc_rax3000m-squashfs-sysupgrade.itb`（跨布局首次刷入不要保留旧配置），重启完成切换。
- **存储说明**：仅预装常用磁盘/分区工具，不自动挂载 `/opt`。

### 2. 磊科 N60 Pro 硬改版（`netcore-n60-pro-512m`）

- **仅适用于 2GB RAM / 512MB SPI-NAND 硬改机**：刷机前务必备份原机 `factory` 分区。
- **U-Boot 与分区要求**：参考恩山论坛硬改方案，推荐刷入 `U-Boot2025-WildEdition` 并在 U-Boot 中选择 **“移除 NMBM”** 与最大 UBI 分区（对应本固件 DTS 中 `ubi` 偏移 `0x0580000`、大小 `0x1fa80000` 即 506.5MB 全量 UBI）。**请勿与带 NMBM 布局的固件混刷**，也不要将该固件刷入未扩容的 128MB 原厂机。
- **4K+256 大页闪存防砖警告**：若硬改换用了 4K+256 大页闪存颗粒（如凯侠 `TC58CVG2S0HRAIG/J`），**切勿刷入 Release 附带的 `*preloader.bin`（其为 2K+128 专版）**，必须使用对应颗粒的 4K+256 专版 BL2；本固件产出的 `.itb` FIT-in-UBI 系统镜像本身可同时兼容 2K+128 与 4K+256 颗粒。

### 3. Cudy TR3000 v1（`cudy-tr3000-112m`）

- **布局区分（严禁混刷）**：Cudy TR3000 v1 存在 3 种互不兼容布局——① 原厂 64M（`.bin`）、② 官方 `ubootmod` 122M（`.itb`）、③ 三分区 DHCP U-Boot 112M/122M（`mtkuboot` + NMBM）。**本固件仅适用于三分区 DHCP U-Boot 112M 布局**，直接刷写 `*cudy_tr3000-v1-mtkuboot-squashfs-sysupgrade.bin`。
- **进入 U-Boot 操作要点**：需**提前用网线连接路由器 LAN 口与电脑**，再按住 Reset 键插电开机；三分区 DHCP U-Boot 会自动为电脑分配 IP（无需手动配置静态 IP），分区选 `mod-112m`（112M）后上传 `*sysupgrade.bin`。若先进 U-Boot 再接网线，可能无法进入 U-Boot 后台。
- **新批次闪存提醒**：2025 年底起部分新批次更换了 SPI-NAND 颗粒，刷机前请确认你的 U-Boot 支持该批次闪存。
- **FM350-GL 模组说明**：内置 [LianXia233/luci-app-fm350](https://github.com/LianXia233/luci-app-fm350)（独立顶级入口：`移动网络 → FM350-GL`）。默认 AT 串口 `/dev/ttyUSB1` 及首次开机自动创建 `fm350` / `fm350v6` 接口均来自上游 `luci-app-fm350` 默认实现，如实机端口不同请在页面调整。已内置 `coreutils-timeout`、`adb`、`socat` 支持 `modexec` 与模组 SSH 转发，并移除了其他非 FM350 4G/5G 模组驱动与拨号协议包（如 `qmi`/`mbim`/`ncm`/`usb-modeswitch`/`luci-proto-*`）。

### 4. 超级路由 CLX-S20P（`clx-s20p`）

- **兼容性**：固件同时声明支持 `clx,s20p` 与厂商标识 `supergateway,s20p`，可直接使用 `*clx_s20p-squashfs-sysupgrade.bin` 升级。
- **存储说明**：内置常用磁盘 / NVMe / 分区工具，不包含 `/opt` 自动挂载脚本；如需利用剩余 128GB eMMC 空间，刷机后自行按需分区挂载。

## 三、刷机前核对命令与清单

首次跨版本或跨布局刷机前，建议 SSH 登录现有系统执行以下命令核对并留档：

```sh
# 1. 核对板级型号标识（board_name / model）
ubus call system board

# 2. 核对 SPI-NAND 分区偏移与大小（Cudy TR3000 / N60 Pro）
cat /proc/mtd

# 3. 核对 eMMC GPT 分区表与总容量（RAX3000M eMMC / CLX-S20P）
gdisk -l /dev/mmcblk0
```

**刷机前核对清单**：
- [ ] **`cudy-tr3000-112m`**：`cat /proc/mtd` 确认为三分区 DHCP U-Boot 112M 布局，并确认新批次 NAND 兼容性。
- [ ] **`rax3000m-emmc`**：`gdisk -l /dev/mmcblk0` 确认为 64GB eMMC；若当前仍为旧版 Kwrt/hanwckf（独立 `kernel` + `rootfs`），必须按上文 4 步切换。
- [ ] **`netcore-n60-pro-512m`**：`cat /proc/mtd` 确认已移除 NMBM 且 `ubi` 偏移为 `0x0580000`、大小为 `0x1fa80000`；4K+256 闪存切勿刷入附带的 2K+128 `*preloader.bin`。
- [ ] **`clx-s20p`**：确认 `board_name` 为 `clx,s20p` 或 `supergateway,s20p`，并检查 128GB eMMC 是否有需保留的数据分区。
- [ ] **完整性校验**：下载固件后执行 `sha256sum -c SHA256SUMS` 确认文件无损。
