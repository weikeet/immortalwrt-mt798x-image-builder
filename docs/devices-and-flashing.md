# 设备定制与刷机指南

本文档汇总 **MeekuWrt 25.12**（`HEAD`：`93364a2`，基于 `chasey-dev/immortalwrt-mt798x-rebase` `25.12` 分支）所支持的 4 款 MT798x 路由器的硬件规格、分区/U-Boot 布局、源码级定制细节、刷机防砖要点、实机核对命令及首批成功构建验证记录。

> 默认登录与无线参数（全机型统一，详见 [../scripts/patch-source.py](../scripts/patch-source.py) 与 [../files/etc/uci-defaults/99-meekuwrt-defaults](../files/etc/uci-defaults/99-meekuwrt-defaults)）：LAN 地址 `192.168.6.1`，主机名 `MeekuWrt`，默认空密码，默认主题 `luci-theme-vantage`，中文界面；默认 WiFi `MeekuWrt`（2.4G）/ `MeekuWrt-5G`（5G），默认**不加密**（`AuthMode=OPEN` / `EncrypType=NONE`）。

---

## 一、4 款设备规格、Profile 与布局总览

| 设备标识 | 型号与硬件规格 | 上游 Profile / 基础 defconfig | 功能分层 / `initramfs` / `rootfs` | U-Boot 与分区布局 | 主要固件与辅助产物 |
| --- | --- | --- | --- | --- | --- |
| `cudy-tr3000-112m` | **Cudy TR3000 v1**<br>MT7981B / 512MB RAM / 128MB SPI-NAND | `cudy_tr3000-v1-mtkuboot`<br>`defconfig/mt7981-ax3000.config` | 精简版（仅 `honk` + USB 4G/5G + `luci-app-fm350`）<br>禁用独立 `initramfs` | 三分区 DHCP U-Boot 112M（NMBM） | `*cudy_tr3000-v1-mtkuboot-squashfs-sysupgrade.bin` |
| `rax3000m-emmc` | **CMCC RAX3000M eMMC**<br>MT7981B / 512MB RAM / **64GB eMMC** | `cmcc_rax3000m`<br>`defconfig/mt7981-ax3000.config` | 全功能版（[../configs/full-features.config](../configs/full-features.config)）<br>独立 `initramfs` / `ROOTFS_PARTSIZE=512` | 官方 ImmortalWrt 25.12 统一布局（`.itb` + GPT） | `*cmcc_rax3000m-squashfs-sysupgrade.itb`<br>`*initramfs-recovery.itb`<br>`*emmc-gpt.bin` / `*emmc-preloader.bin` / `*emmc-bl31-uboot.fip` |
| `netcore-n60-pro-512m` | **磊科 N60 Pro（硬改）**<br>MT7986A / **2GB RAM / 512MB SPI-NAND** | `netcore_n60-pro-512m`（定制）<br>`defconfig/mt7986-ax6000.config` | 全功能版（[../configs/full-features.config](../configs/full-features.config)）<br>独立 `initramfs`（`-recovery.itb`） | 无 NMBM 布局（推荐 `U-Boot2025-WildEdition` 移除 NMBM）+ 506.5MB 全量 UBI | `*netcore_n60-pro-512m-squashfs-sysupgrade.itb`<br>`*initramfs-recovery.itb`<br>`*preloader.bin` / `*bl31-uboot.fip` |
| `clx-s20p` | **超级路由 CLX-S20P**<br>MT7986A / 2GB RAM / 128GB eMMC | `clx_s20p`<br>`defconfig/mt7986-ax6000.config` | 全功能版（[../configs/full-features.config](../configs/full-features.config)）<br>独立 `initramfs` / `ROOTFS_PARTSIZE=512` | CLX-S20P eMMC 布局（兼容 `supergateway,s20p`） | `*clx_s20p-squashfs-sysupgrade.bin`<br>`*initramfs-kernel.bin` |

> 说明：由于 MTK 闭源 `kmod-mt_wifi` / `kmod-warp` 在编译期绑定芯片型号，MT7981 与 MT7986 必须分别基于 `mt7981-ax3000.config` 与 `mt7986-ax6000.config` 独立生成配置并编译。`rax3000m` 曾在早期需求沟通中误写为 `8GB eMMC`，后已确认为 **64GB eMMC**。

---

## 二、各设备定制细节与刷机防砖要点

### 1. `netcore-n60-pro-512m`（磊科 N60 Pro 硬改 2G/512M）

- **设备配置文件**：[../configs/devices/netcore-n60-pro-512m.config](../configs/devices/netcore-n60-pro-512m.config)（启用 `CONFIG_TARGET_ROOTFS_INITRAMFS=y` 与 `CONFIG_TARGET_ROOTFS_INITRAMFS_SEPARATE=y`）。
- **定制 DTS 精确数值**：[../dts/mt7986a-netcore-n60-pro-512m.dts](../dts/mt7986a-netcore-n60-pro-512m.dts)（由 `patch_n60_pro_512m()` 复制到上游树 `target/linux/mediatek/dts-ext/mt7986a-netcore-n60-pro-512m.dts`）：
  - 基于 `#include "../dts/mt7986a-netcore-n60-pro.dts"` 覆盖，保留原厂其余节点与 `ubi_rootdisk` 引用。
  - `model = "Netcore N60 Pro (2G/512M)"`
  - `compatible = "netcore,n60-pro-512m", "netcore,n60-pro", "mediatek,mt7986a"`
  - 内存节点 `memory@40000000`：`reg = <0 0x40000000 0 0x80000000>;`（扩展为 **2GB**；上游原厂为 `0x20000000` / 512MB）。
  - 闪存分区 `&spi0 -> flash@0 -> partitions -> partition@580000`：`reg = <0x0580000 0x1fa80000>;`（扩展为 **506.5MB 无 NMBM 全量 UBI**；上游为 `0x7a80000` / 122.5MB 官方 `.itb` 或 `0x7280000` / 114.5MB `mtkuboot` + NMBM）。
- **`filogic-ext.mk` 与板级文件注入**（[../scripts/patch-source.py](../scripts/patch-source.py) 中 `patch_n60_pro_512m()`）：
  - 在 `target/linux/mediatek/image/filogic-ext.mk` 追加 `define Device/netcore_n60-pro-512m` 与 `TARGET_DEVICES += netcore_n60-pro-512m`：
    - `DEVICE_DTS := mt7986a-netcore-n60-pro-512m`、`DEVICE_DTS_DIR := ../dts-ext`
    - `SUPPORTED_DEVICES += netcore,n60-pro`
    - `UBINIZE_OPTS := -E 5`、`BLOCKSIZE := 128k`、`PAGESIZE := 2048`
    - `KERNEL_IN_UBI := 1`、`UBOOTENV_IN_UBI := 1`
    - `IMAGES := sysupgrade.itb`、`KERNEL_INITRAMFS_SUFFIX := -recovery.itb`
    - `KERNEL := kernel-bin | gzip`、`KERNEL_INITRAMFS` 与 `IMAGE/sysupgrade.itb` 均打包 FIT 镜像
    - `DEVICE_PACKAGES := kmod-usb3 automount kmod-usb-ledtrig-usbport`
    - `ARTIFACTS := preloader.bin bl31-uboot.fip`（`mt7986-bl2 spim-nand-ddr4` 与 `mt7986-bl31-uboot netcore_n60-pro`）
  - 同步在 `target/linux/mediatek/filogic/base-files/` 下追加 `netcore,n60-pro-512m|\` 分支到 `etc/board.d/02_network`、`lib/upgrade/platform.sh`（至少 2 处）、`etc/board.d/01_leds`，以及可选的 `etc/hotplug.d/net/09-fix-mtwifi-mac`。
- **`BUILD_DEVICES` 绑定修复（提交 `a6e1504`）**：
  - 上游 `package/boot/uboot-mediatek/Makefile` 中 `U-Boot/mt7986_netcore_n60-pro`（`HIDDEN:=1`）原本仅写 `BUILD_DEVICES:=netcore_n60-pro`，会导致派生机型缺失 `mt7986-spim-nand-ddr4-bl2.img`。
  - `patch_n60_pro_512m()` 现将其扩展为 `BUILD_DEVICES:=netcore_n60-pro netcore_n60-pro-512m`。
  - [../scripts/generate-config.sh](../scripts/generate-config.sh) 增加强断言：`CONFIG_PACKAGE_u-boot-mt7986_netcore_n60-pro=y` 与 `CONFIG_PACKAGE_trusted-firmware-a-mt7986-spim-nand-ddr4=y`。
- **刷机防砖与大页闪存 BL2 提醒**：
  - 参考恩山硬改方案（`thread-8429618` / `thread-8457733`），推荐刷入 `U-Boot2025-WildEdition` 并在 U-Boot 中选择 **“移除 NMBM”** 与最大 UBI 分区（对应 `0x1fa80000` / 506.5MB 全量 UBI）。**请勿与带 NMBM 布局的固件混刷**；硬改后首次刷机前务必核对机内 U-Boot 分区偏移是否为 `0x0580000`。
  - **4K+256 大页闪存提醒**：若硬改换用的是 4K+256 大页颗粒（例如凯侠 `TC58CVG2S0HRAIG/J`），烧录到闪存芯片的 **BL2** 必须使用对应的 4K+256 专版；本固件产出的 `.itb` FIT-in-UBI 系统镜像本身可同时兼容 2K+128 与 4K+256 颗粒。

### 2. `clx-s20p`（超级路由 CLX-S20P）

- **设备配置文件**：[../configs/devices/clx-s20p.config](../configs/devices/clx-s20p.config)（`CONFIG_TARGET_ROOTFS_INITRAMFS=y`、`CONFIG_TARGET_ROOTFS_INITRAMFS_SEPARATE=y`、`CONFIG_TARGET_ROOTFS_PARTSIZE=512`）。
- **兼容性标识补丁**：[../scripts/patch-source.py](../scripts/patch-source.py) 中 `patch_clx_s20p()` 在 `target/linux/mediatek/image/filogic-ext.mk` 的 `define Device/clx_s20p` 块内幂等追加：
  ```makefile
  SUPPORTED_DEVICES += supergateway,s20p
  ```
  同时兼容社区源码的 `clx,s20p` 与厂商固件常见的 `supergateway,s20p` 两种 `board_name`。
- **磁盘工具集与 `/opt` 说明**：
  - 预装 `kmod-mmc`、`mmc-utils`、**`kmod-nvme`**、`e2fsprogs`、`f2fsck`、`mkf2fs`、`cfdisk`、`gdisk`、`lsblk`、`losetup`。
  - 与部分社区 Docker 固件不同，MeekuWrt 明确禁用 Docker / Samba / KSMBD，因此**不包含 `mmcblk0p6 -> /opt` 自动挂载脚本**；如需利用剩余 128GB eMMC 空间，可在刷机后自行按需分区挂载。
- **刷机提示**：使用 `*sysupgrade.bin` 升级；首次上机前请先确认原厂/现有固件的 `board_name` 与 eMMC 分区表。

### 3. `cudy-tr3000-112m`（Cudy TR3000 v1）

- **设备配置文件**：[../configs/devices/cudy-tr3000-112m.config](../configs/devices/cudy-tr3000-112m.config)（`cudy_tr3000-v1-mtkuboot`，关闭 `CONFIG_TARGET_ROOTFS_INITRAMFS` 以控制 128MB SPI-NAND 体积）。
- **软件包裁剪边界**：仅保留通用层 `honk`（`kenzok8/openwrt-honk`）+ USB 4G/5G + `luci-app-fm350`；明确禁用 `luci-app-openclash`、`tailscale` / `luci-app-tailscale-community`、`bandix` / `luci-app-bandix`、`lucky` / `luci-app-lucky`。
- **`LianXia233/luci-app-fm350` 集成细节**（仅此设备启用，[../configs/common.config](../configs/common.config) 默认禁用）：
  - **源码拉取与冲突清理**（[../scripts/prepare-feeds.sh](../scripts/prepare-feeds.sh)）：克隆 `LianXia233/luci-app-fm350`（`main`）至 `package/custom/luci-app-fm350`，并立即执行 `rm -rf package/custom/luci-app-fm350/f22-atproxy`（避免非 OpenWrt `Makefile` 干扰包扫描）。
  - **使用入口与默认串口**：LuCI 路径 `网络 -> Mobile Network -> FM350-GL`；默认 AT 串口 `/dev/ttyUSB1`，首次开机自动创建 `fm350` / `fm350v6` 接口。
  - **中文翻译说明**：插件界面内置简体中文，没有独立的 `luci-i18n-*-zh-cn` 包，因此无需加入 [../scripts/generate-config.sh](../scripts/generate-config.sh) 的 `KEEP_I18N_REQUIRED` 白名单。
  - **CI 专用 Rust 工具链与缓存**（[../.github/workflows/build.yml](../.github/workflows/build.yml)）：守护进程 `fm350d` 由 Rust 编写，CI 仅在 `matrix.device == 'cudy-tr3000-112m'` 时执行 `Setup Rust toolchain for luci-app-fm350`（安装 `stable` 并执行 `rustup target add aarch64-unknown-linux-musl`），并按 `package/custom/luci-app-fm350/rust/Cargo.lock` 的 sha256 前 16 位缓存 `~/.cargo/registry` 与 `~/.cargo/git`。
- **完整 USB 4G/5G 驱动与拨号协议包列表**：
  - 管理插件：`luci-app-fm350`
  - 内核驱动：`kmod-usb3`、`kmod-usb-wdm`、`kmod-usb-net`、`kmod-usb-net-rndis`、`kmod-usb-net-cdc-ether`、`kmod-usb-net-cdc-ncm`、`kmod-usb-net-huawei-cdc-ncm`、`kmod-usb-net-cdc-mbim`、`kmod-usb-net-qmi-wwan`、`kmod-usb-serial`、`kmod-usb-serial-option`、`kmod-usb-serial-wwan`、`kmod-usb-acm`
  - 工具与协议：`usb-modeswitch`、`usbutils`、`uqmi`、`umbim`、`comgt-ncm`、`wwan`、`luci-proto-qmi`、`luci-proto-ncm`、`luci-proto-mbim`、`luci-proto-3g`
- **布局区分与防砖提醒**：
  - Cudy TR3000 v1 存在 **3 种互不兼容的分区布局**：① 原厂 64M（`cudy_tr3000-v1` `.bin`）、② 官方 `ubootmod` 122M（`.itb`）、③ 国内三分区 DHCP U-Boot（`mtkuboot` 带 NMBM，112M 或 122M `.bin`）。**本固件仅适用于 112M 三分区 DHCP U-Boot（`*sysupgrade.bin`）**，混刷会变砖或无法扩容。
  - **新批次 NAND 提醒**：2025 年底起部分新批次 Cudy TR3000 更换了 SPI-NAND 颗粒，刷机前请确认你的设备批次与 U-Boot 对该颗粒的兼容性。

### 4. `rax3000m-emmc`（CMCC RAX3000M eMMC，64GB）

- **设备配置文件**：[../configs/devices/rax3000m-emmc.config](../configs/devices/rax3000m-emmc.config)（`cmcc_rax3000m`，`CONFIG_TARGET_ROOTFS_INITRAMFS=y`、`CONFIG_TARGET_ROOTFS_INITRAMFS_SEPARATE=y`、`CONFIG_TARGET_ROOTFS_PARTSIZE=512`）。
- **产物收集过滤**：上游 `cmcc_rax3000m` 会同时输出 NAND/eMMC 相关文件，[../.github/workflows/build.yml](../.github/workflows/build.yml) 的 `Collect build artifacts` 步骤对 `rax3000m-emmc` 显式跳过文件名含 `*-nand-*` 的产物，避免误刷 NAND 镜像。
- **磁盘工具集**：预装 `kmod-mmc`、`mmc-utils`、`e2fsprogs`、`f2fsck`、`mkf2fs`、`cfdisk`、`gdisk`、`lsblk`、`losetup`（不含 Docker、不自动挂载 `/opt`）。
- **严重防砖警告（官方 `.itb` vs 旧版 Kwrt `.bin`）**：
  - 本固件采用**官方 ImmortalWrt 25.12 统一布局**（新 GPT + `.itb` + `production` 分区）。
  - **与旧版 Kwrt / hanwckf 传统 eMMC 布局（独立 `kernel` + `rootfs` 分区、`.bin` 格式）完全不兼容，直接混刷必砖！**
  - 本仓库**未**合入传统布局还原补丁（见 [reference-repos-analysis.md](reference-repos-analysis.md)）；若机器当前仍是旧版 Kwrt/hanwckf 布局，请按下方标准跨布局切换步骤操作。
- **从旧布局切换到官方 25.12 统一布局的标准步骤**：
  1. 先通过原系统或 U-Boot/恢复环境备份关键分区（如 factory/EEPROM/原厂数据）。
  2. 依次刷入本 Release 附带的底层引导与分区表文件：`*emmc-gpt.bin`、`*emmc-preloader.bin`、`*emmc-bl31-uboot.fip`（具体烧录方式视当前 U-Boot 支持的写入界面或 `dd` 命令确认目标为 `/dev/mmcblk0` / boot0 分区）。
  3. 重启进入新版 U-Boot，通过 TFTP/Web 引导 `*initramfs-recovery.itb` 进入临时恢复系统。
  4. 在恢复系统中刷入 `*cmcc_rax3000m-squashfs-sysupgrade.itb`（跨布局首次刷入不要保留旧配置），重启完成切换。

---

## 三、刷机前实机状态核对命令与清单

在首次刷机（尤其是 **RAX3000M eMMC**、硬改 **N60 Pro 512M** 与尚未到手核实的 **CLX-S20P**）前，建议 SSH 登录现有系统执行以下命令留档：

```sh
# 1. 核对板级型号标识（board_name / model / release）
ubus call system board

# 2. 核对 SPI-NAND 分区偏移与大小（Cudy TR3000 / N60 Pro）
cat /proc/mtd

# 3. 核对 eMMC GPT 分区表与总容量（RAX3000M eMMC / CLX-S20P）
gdisk -l /dev/mmcblk0
```

**逐项核对清单**：
- [ ] **`cudy-tr3000-112m`**：`cat /proc/mtd` 确认已是三分区 DHCP U-Boot 112M 布局（非原厂 64M / 非官方 `ubootmod` 122M），并核对是否为 2025 年底后新批次 NAND 颗粒。
- [ ] **`rax3000m-emmc`**：`gdisk -l /dev/mmcblk0` 确认是 64GB eMMC，并分辨当前是否为官方 25.12 统一 `.itb` GPT 布局（存在 `production` / `.itb` 体系）还是旧版 Kwrt/hanwckf 布局（独立 `kernel` + `rootfs`）；如为旧布局，必须走跨布局切换步骤。
- [ ] **`netcore-n60-pro-512m`**：`ubus call system board` 确认原机型号为 `netcore,n60-pro`；`cat /proc/mtd` 确认已移除 NMBM 且 `ubi` 起始偏移为 `0x0580000`、总大小为 `0x1fa80000`（506.5MB）；如为 4K+256 闪存，确认芯片内 BL2 为 4K+256 专版。
- [ ] **`clx-s20p`**：`ubus call system board` 确认 `board_name` 为 `clx,s20p` 或 `supergateway,s20p`；`gdisk -l /dev/mmcblk0` 确认 128GB eMMC 是否存在需保留的数据分区。
- [ ] **校验文件完整性**：刷机前用 Release 附带的 `SHA256SUMS` 执行 `sha256sum -c SHA256SUMS` 确认下载镜像完整。

---

## 四、4 台设备首批成功构建验证记录

以下为历史会话已核实的 GitHub Actions 构建与 Release 发布记录（注：当前仓库 `HEAD` 已演进至 `93364a2`，切换为 `kenzok8/openwrt-honk` 与 BTF 工具链缓存；下列首批发布均处于早期 `a6e1504` 及之前阶段）：

| 阶段 | 设备 | 成功 Run ID | Release 标签 | 核心固件产物 | 备注 / 产物大小 |
| --- | --- | --- | --- | --- | --- |
| Argon 期（会话 03） | `cudy-tr3000-112m` | `45436286336` | `cudy-tr3000-112m-20261125-0056` | `*cudy_tr3000-v1-mtkuboot-squashfs-sysupgrade.bin` | `36,536,616` 字节（约 `34.84 MiB`）；`manifest` `9,640` 字节、`build.config` `363,543` 字节 |
| Vantage 期（会话 04） | `cudy-tr3000-112m` | `45452001558` / `45465662711` | `cudy-tr3000-112m-20261125-0247` / `cudy-tr3000-112m-20261125-0335` | `*cudy_tr3000-v1-mtkuboot-squashfs-sysupgrade.bin` | `45465662711` 耗时约 34m27s；会话 04 未记录字节数 |
| Vantage 期（会话 04） | `clx-s20p` | `45465662711` | `clx-s20p-20261125-0345` | `*squashfs-sysupgrade.bin`、`*initramfs-kernel.bin` | 经 `a749355` 修复 OpenClash 后通过；会话 04 未记录字节数 |
| Vantage 期（会话 04） | `rax3000m-emmc` | `45465662711` | `rax3000m-emmc-20261125-0407` | `*squashfs-sysupgrade.itb`、`*initramfs-recovery.itb`、`*emmc-gpt.bin`、`*emmc-preloader.bin`、`*emmc-bl31-uboot.fip` | 经 `a749355` 修复 OpenClash 后通过；会话 04 未记录字节数 |
| Vantage 期（会话 04） | `netcore-n60-pro-512m` | `45506023758` | `netcore-n60-pro-512m-20261125-0743` | `*squashfs-sysupgrade.itb`、`*initramfs-recovery.itb`、`*preloader.bin`、`*bl31-uboot.fip` | 经 `a6e1504` 修复 `BUILD_DEVICES` 后单独重跑成功，耗时约 43m；会话 04 未记录字节数 |
