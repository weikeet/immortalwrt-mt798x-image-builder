# 参考仓库分析与方案取舍

> **说明**：`references/` 目录已被 `.gitignore` 忽略，仅用于本地只读对照参考，不随本仓库提交。本文中涉及 `references/` 下文件的路径均以纯文本行内代码展示（不作 Markdown 链接），仅对本仓库受跟踪文件使用相对路径链接。

---

## 一、四个参考仓库总览

在项目立项调研阶段，本地 `references/` 目录克隆了 4 个面向 MediaTek MT798x（MT7981 / MT7986）平台的 GitHub Actions 自动编译仓库（目录名格式为 `项目名-作者名称`）：

| 本地参考目录 | 上游仓库 | 目标机型 | 上游源码与分支 | 包格式 | 核心定位 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `references/ActionsOpenWrtMT798X-Groupguanfang` | `Groupguanfang/ActionsOpenWrtMT798X` | CLX / Super Gateway S20L、S20M、S20P（MT7986A） | `chasey-dev/immortalwrt-mt798x-rebase`（`25.12`，Linux 6.12 + 闭源驱动） | APK（25.12） | Docker nftables 改造、eMMC `p6 -> /opt` 挂载、Toolchain 双级缓存、Honk/eBPF 适配、Ruby YJIT 屏蔽 |
| `references/immortalwrt-mt7981-cudy-tr3000-weekdaycare` | `weekdaycare/immortalwrt-mt7981-cudy-tr3000` | Cudy TR3000 v1（`256M` / `128M` / `128M-Ubootmod`，MT7981） | `padavanonly/immortalwrt-mt798x-6.6`（`openwrt-24.10-6.6`，Linux 6.6 + 闭源驱动） | opkg | 单工作流多机型循环编译、Upterm SSH 在线 `menuconfig` 回推、独立 DHCP U-Boot 编译、月度上游检测 |
| `references/immortalwrt-mt798x-cudy-tr3000-6.6-bnaand` | `bnaand/immortalwrt-mt798x-cudy-tr3000-6.6` | Cudy TR3000 v1-ubootmod（MT7981） | `padavanonly/immortalwrt-mt798x-6.6`（`openwrt-24.10-6.6`，Linux 6.6 + 闭源驱动） | opkg | 极简单体 `diy.sh`（Passwall2 + Go 27.x + Argon + Tailscale）、每 5 天上游检测、带徽章 Release |
| `references/immortalwrt-rax3000m-emmc-apk-Groupguanfang` | `Groupguanfang/immortalwrt-rax3000m-emmc-apk` | CMCC RAX3000M eMMC 旧分区版（MT7981） | 官方 `immortalwrt/immortalwrt`（`v25.12.2`，开源 `mt7915e`） | APK（25.12.2） | 官方源码打补丁还原旧版 Kwrt eMMC GPT（`sysupgrade.bin`）、底包与 `.apk` 解耦、双阶段解包校验 |

---

## 二、各参考仓库编译流程与核心文件职责

### 1. `ActionsOpenWrtMT798X-Groupguanfang`

面向 **CLX S20L / S20M / S20P**，包含两条构建路线：**主力 Docker / 常规系列（4 个工作流）**与 **S20L Honk APK 专用系列（1 个工作流）**。

#### 编译流程
- **主力系列**（`25.12-clx-s20l-docker.yml`、`25.12-clx-s20m-docker.yml`、`25.12-clx-s20p.yml`、`25.12-clx-s20p-p.yml`）：
  1. **环境准备**：`ubuntu-24.04` 清理预装大型组件（`dotnet` / `android` / `ghc` / `CodeQL` / `jvm`）、配置 **12GB Swap**，安装 `clang`、`llvm`、`dwarves`、ImmortalWrt 官方构建依赖及全局 `pnpm`（`daed` 前端用）。
  2. **源码与 Feeds**：浅克隆 `chasey-dev/immortalwrt-mt798x-rebase`（`25.12` 分支）至 `/workdir/openwrt`，执行 `./scripts/feeds update -a && install -a`。
  3. **三段 DIY 注入**：
     - `25.12/diy-part1.sh`：拉取 `openwrt-gecoosac`、`OpenClash`（dev）、`honk`（修复 `PKG_*HASH` 的 `SKIP` 为小写 `skip`）、`easytier`、替换 `jerrykuku/luci-theme-argon` 为默认主题，并重跑 `feeds update/install`。
     - 拷贝 `.config` 后执行 `25.12/diy-part2.sh`（或 `25.12/diy-part2p.sh`）：修复 `libxcrypt`（`--disable-werror`、`-fcommon`）、调整部分 LuCI 菜单分类、设 Rust `download-ci-llvm=false`、生成 `files/etc/sysctl.d/99-mt7986a-optimize.conf`、改默认 IP 与主机名（`ZtbWrt`）、移除诊断菜单。
     - `diy-partX.sh`：关闭 `CONFIG_RUBY_ENABLE_YJIT` 并修改 Ruby Makefile 默认值，阻止 OpenClash 拖入漫长的 `rust/host` 编译。
  4. **Docker 与存储在线生成**：剥离 `dockerd` Makefile 中的 legacy `iptables` / `ip6tables` / `kmod-ipt-*` 依赖；生成 `files/etc/docker/daemon.json`（禁用 iptables、`data-root` 指向 `/opt/docker`）、`99-dockerd-nftables`（fw4 `docker` zone）、`98-fix-fstab`、`99-mount-opt`（将 `/dev/mmcblk0p6` 挂至 `/opt`；`s20m` 另有 U 盘热插拔挂 `/opt/usb/*` 并禁用 `blockd`），并修改 `dockerd.init` 等待 `/opt` 就绪。
  5. **裁剪与工具链双级缓存**：按 `disable_packages` 禁用指定包并跑 `make defconfig`；按 `tools/` 与 `toolchain/` Makefile MD5 计算缓存 Key，优先从 `actions/cache` 恢复 `staging_dir/host*` 与 `tool*`，未命中回退本仓库 `toolchain-cache` Release `.tzst`，全未命中则编译 `tools/install` 与 `toolchain/install` 后双写缓存，并改顶层 `Makefile` 跳过工具链重编检查。
  6. **i18n 裁剪、下载与编译**：在 `s20l` / `s20p` / `s20p-p` 中强制关闭除 `KEEP_I18N` 白名单外的中文包；`make download` 并清理小于 1024B 的坏包，随后 `make -j$(nproc)`（失败回退 `-j1` / `-j1 V=s`）。
  7. **归档与清理**：上传 `bin` 与固件 Artifact，发布 GitHub Release，并清理旧 runs 与旧 Release（保留最近 10 个，保护 `toolchain-cache`）。
- **S20L Honk APK 专用路线**（`s20l-apk-honk.yml`）：
  - 不走 `diy-part1/2/X.sh` 与 Docker 注入；更新 feeds 后直接运行 `25.12/s20l-honk-apk-patch.sh`（兼容 `supergateway,s20l` 与 `clx,s20l`），套用 `25.12/s20l-apk-honk.config` 并 `make defconfig`。
  - 增加强校验：检查 `CONFIG_USE_APK=y`、BTF / eBPF / veth / vhost / NFQUEUE / legacy iptables（供 Honk 与 UA3F）及 DTS 中的 `supergateway,s20l`。
  - 支持回退使用上游公开仓库 `jameslau-tech/ActionsOpenWrtMT798X` 的 `toolchain-cache`，并缓存 `dl` 目录。
  - 构建后收集 `sysupgrade`、`initramfs`、`manifest`、`profiles.json`、`kernel.config`、`SHA256SUMS`、`BUILD-INFO.txt`，解包校验 `CONTROL` 中的 `BOARD=supergateway,s20l` 后发 Release。

#### 核心文件与职责
- **工作流**（`.github/workflows/`）：`25.12-clx-s20l-docker.yml`、`25.12-clx-s20m-docker.yml`、`25.12-clx-s20p.yml`、`25.12-clx-s20p-p.yml`、`s20l-apk-honk.yml`。
- **脚本**：`25.12/diy-part1.sh`、`25.12/diy-part2.sh`（默认 IP `192.168.2.1`）、`25.12/diy-part2p.sh`（默认 IP `192.168.2.2`）、`diy-partX.sh`、`25.12/s20l-honk-apk-patch.sh`。
- **预设软件源**：`25.12/files/etc/apk/repositories.d/daeuniverse.list` 与 `25.12/files/etc/apk/keys/daeuniverse.pem`（预置 DaeUniverse APK 源与公钥）。
- **配置文件**（`25.12/`）：激活中为 `25.12-clx-s20l.config`、`s20mc.config`、`mt7986-clx-s20p.config`、`clx-s20p-p.config`、`s20l-apk-honk.config`；历史未启用为 `mt7986-clx-s20l-docker_old.config`、`mt7986-clx-s20mdocker.config`、`s20pc.config`。
- **未参与构建的辅助文件**：`README.md`、`URLNotes.sh`、`others/clash/config/ACL4SSR_Online_MultiCountry.ini`。

---

### 2. `immortalwrt-mt7981-cudy-tr3000-weekdaycare`

面向 **Cudy TR3000 v1** 三个闪存/分区变体（`256M`、`128M`、`128M-Ubootmod`），基于经典 P3TERX Actions 结构扩展了多机型循环编译、交互式 `menuconfig` 与独立 U-Boot 编译。

#### 编译流程
1. **自动更新检测**（`update-checker.yml`）：每月 1 号（或手动）查询 `padavanonly/immortalwrt-mt798x-6.6`（`openwrt-24.10-6.6`）最新 commit，变化时通过 `repository_dispatch` 触发全量构建。
2. **主固件构建**（`openwrt-builder.yml`）：
   - **可选 `menuconfig` Job**：单设备且 `ssh=true` 时，在 `ubuntu-22.04` 准备好源码/feeds/`.config` 后启动 `action-upterm` 会话供人工调整；创建 `continue` 信号文件后自动 `git push` 回仓库分支。
   - **`build` Job**：释放空间并恢复 `ccache`（2G）与 `dl` 缓存 → `diy-part1.sh` → `feeds update/install` → `diy-part2.sh` → 在同一源码与工具链下循环拷贝 `256m.config`、`128m.config`、`128muboot.config` 依次执行 `defconfig`、`download`、`make -j$(nproc) CC="ccache gcc" CXX="ccache g++"` → 上传 `*sysupgrade.bin` Artifact 与 Release（支持 `prerelease`）并清理旧 runs。
3. **U-Boot 构建**（`uboot-builder.yml`）：克隆 `weekdaycare/bl-mt798x-dhcpd`，调用 `./build.sh` 分别编译 `cudy_tr3000-v1-256mb`（单分区）和 `cudy_tr3000-v1`（`MULTI_LAYOUT=1` 128M 三分区）DHCP U-Boot 并发布 Release。

#### 核心文件与职责
- **工作流**：`.github/workflows/openwrt-builder.yml`、`uboot-builder.yml`、`update-checker.yml`。
- **脚本**：`diy-part1.sh`（注入本地 `luci-compat-keep`，克隆 `luci-theme-aurora`、`luci-app-aurora-config`、`luci-app-bandix`、`openwrt-bandix`）、`diy-part2.sh`（Rust `ci-llvm=false`、`IMG_PREFIX` 加日期、预留 122M UBI DTS 注释开关）。
- **自定义包**：`package/luci-compat-keep/Makefile`（空壳元包，`DEPENDS:=+luci-compat`，防止升级时误删 OpenClash 依赖）。
- **配置**：`config/128m.config`、`config/128muboot.config`、`config/256m.config`（完整 `.config`，约 9107 行，含 OpenClash、Bandix、Aurora、TurboACC-MTK、mtwifi-cfg、ttyd、upnp）。
- **说明与配图**：`README.md`、`LICENSE`、`tr3000.png`、`uboot.png`。

---

### 3. `immortalwrt-mt798x-cudy-tr3000-6.6-bnaand`

同样基于 `padavanonly/immortalwrt-mt798x-6.6`（`openwrt-24.10-6.6`），结构极简，仅面向 **Cudy TR3000 v1-ubootmod** 单机型，定制逻辑全部收敛在单个 `diy.sh`。

#### 编译流程
1. **自动更新检测**（`Update Checker.yml`）：每 5 天通过 `gh api` 查询上游最新 SHA 并与 `actions/cache` 中的 `.upstream-hash` 对比，有变化则通过 `gh workflow run` 触发主构建。
2. **主固件构建**（`Build Cudy TR3000 ImmortalWrt 24.10-6.6.yml`）：在 `ubuntu-22.04` 清理预装软件 → 浅克隆源码并 `feeds update/install` → 拷 `cudy-tr3000.config` 为 `.config` → 执行 `diy.sh` → `make defconfig`、`make download -j8`（清 `<1024c`）、`make -j$(nproc)`（无编译缓存）→ 自动提取 `DEVICE_NAME`，删除 `packages/` 后上传 Artifact，拼装 Shields.io 徽章写入 `cudy-tr3000.md` 发布 Release。

#### 核心文件与职责
- **工作流**：`.github/workflows/Build Cudy TR3000 ImmortalWrt 24.10-6.6.yml`、`Update Checker.yml`。
- **脚本**：`diy.sh`（替换 Argon 主题/配置、`golang` feed 换为 `sbwml/packages_lang_golang` `27.x`、替换为 `openwrt-passwall2` 及其依赖、克隆 `asvow/luci-app-tailscale`、`IMG_PREFIX` 加 `日期-24.10-6.6-` 前缀、默认 LAN IP 改 `192.168.10.1`）。
- **配置与模板**：`cudy-tr3000.config`（9047 行完整 `.config`；根目录 `.config` 仅为空占位）、`cudy-tr3000.md`（Release 正文模板）、`README.md`、`LICENSE`。

---

### 4. `immortalwrt-rax3000m-emmc-apk-Groupguanfang`

工程化与可验证性最高：直接基于 **官方 ImmortalWrt `v25.12.2`**，通过单个板级补丁为 **CMCC RAX3000M eMMC** 还原旧版 Kwrt 的 GPT 分区布局（`kernel` 64M + `rootfs` 600M，传统 `sysupgrade.bin`），采用「超精简 Seed Config + 底包/`.apk` 解耦 + 双阶段产物质检」。

#### 编译流程
1. **构建阶段**（`.github/workflows/build.yml`）：
   - `ubuntu-24.04` 安装轻量依赖（含 `clang`、`llvm`、`dtc`、`jq`）。
   - 拉取官方 `immortalwrt/immortalwrt` `v25.12.2` 与锁定 commit（`e553e82e...`）的 `OpenClash v0.48.002`（拷入 `package/`）。
   - 打入 `patches/0001-rax3000m-emmc-legacy-layout.patch`，拷贝 `files/99-rax3000m-emmc-network` 与 `configs/rax3000m-emmc.config`。
   - 恢复 `dl` 与 `.ccache` 缓存 → `feeds update/install` + `make defconfig` → 断言 `cmcc_rax3000m-emmc=y`、`luci-app-openclash=m`、`CONFIG_KERNEL_DEBUG_INFO_BTF=y`。
   - 从 GitHub Release 直接下载预编译 `ua3f-3.7.0-r1-aarch64_cortex-a53.apk`（避免现场编 Go），`make download` 后执行 `make -j$(nproc) V=s | tee build.log`。
   - **构建后即时校验**：`dtc` 反编译 DTB 核验 `bootargs` 为 `root=PARTLABEL=rootfs rootwait` 且无 `bootargs-override`；`fwtool` 核验 `supported_devices` 含 `cmcc,rax3000m-emmc`；核验 `sysupgrade.bin` tar 结构（`CONTROL/kernel/root`）与 `luci-app-openclash-*.apk` 产物；生成 `.sha256` 与 `.metadata.json`。
   - 将固件、校验文件、`build.config` 及独立 `.apk` 打包上传为单一 Artifact（不自动创建 Release）。
2. **独立后置验证**（`.github/workflows/post-build.yml`）：
   - 由 `workflow_run` 自动触发：下载 Artifact、复核 SHA-256 与 metadata，用 `unsquashfs` 解包 `sysupgrade.bin` 中的 `root` 文件系统，实测检查 `/usr/bin/apk`、`99-rax3000m-emmc-network`（LAN IP `10.0.0.1`）以及 `/lib/upgrade/platform.sh` 中的 `cmcc,rax3000m-emmc` eMMC 升级与 `ustar` 校验分支，输出 `verification-report.md`。

#### 核心文件与职责
- **工作流**：`.github/workflows/build.yml`、`post-build.yml`。
- **配置**：`configs/rax3000m-emmc.config`（44 行 Seed Config；含 Honk 所需 BTF/eBPF、UA3F 所需 iptables/ipset/NFQUEUE/TPROXY、`dnsmasq-full`、中文 LuCI；`luci-app-openclash` 设为 `=m`）。
- **补丁与默认配置**：`patches/0001-rax3000m-emmc-legacy-layout.patch`（新增 `mt7981b-cmcc-rax3000m-emmc.dts` 并注册 `02_network`/`11-mt76-caldata`/`platform.sh`/`filogic.mk`）、`files/99-rax3000m-emmc-network`、`README.md`。

---

## 三、三款目标设备在参考仓库间的关键构建差异

聚焦 **CLX-S20P (2GB / 128GB eMMC)**、**Cudy TR3000 v1 (128MB SPI-NAND)**、**CMCC RAX3000M (512MB / 64GB eMMC)**：

| 对比维度 | CLX-S20P (`ActionsOpenWrtMT798X`) | TR3000 128MB (`weekdaycare`) | TR3000 128MB (`bnaand`) | RAX3000M eMMC (`rax3000m-emmc-apk`) |
| :--- | :--- | :--- | :--- | :--- |
| **宿主环境** | `ubuntu-24.04` + 12GB Swap + `pnpm` + `clang`/`llvm`/`dwarves` | `ubuntu-22.04` + `free-disk-space` | `ubuntu-22.04` + 清理预装软件 | `ubuntu-24.04` + 轻量 apt（`clang`/`llvm`/`dtc`/`jq`） |
| **源码基底** | `chasey-dev` `25.12`（Linux 6.12，闭源驱动，APK） | `padavanonly` `24.10-6.6`（Linux 6.6，闭源，`opkg`） | 同左（`24.10-6.6`，`opkg`） | 官方 `immortalwrt v25.12.2`（开源 `mt7915e`，APK） |
| **硬件/分区适配** | 沿用源码 `clx_s20p`；内联脚本将 `mmcblk0p6` 挂至 `/opt` 供 Docker | 可切换 `128M` 原厂与 `128M-Ubootmod`（可选 122M）；另编 DHCP U-Boot | 仅编 `ubootmod`（需三分区 DHCP U-Boot） | Patch 还原旧 Kwrt GPT（`PARTLABEL=rootfs`，`sysupgrade.bin`） |
| **配置形式** | 精简 Seed Config（约 586 行，`s20p` / `s20p-p` 双分支） | 完整 `.config`（约 9107 行，支持 SSH `menuconfig` 回推） | 完整 `.config`（9047 行） | 超精简 Seed Config（44 行） |
| **Feeds / DIY 时机** | 先 `feeds` → `diy-part1.sh` → 重跑 `feeds` → 拷 `.config` → `diy-part2(p).sh` → `diy-partX.sh` → 内联 Docker/i18n | `diy-part1.sh` → `feeds` → `diy-part2.sh` → 循环拷 `.config` | 先 `feeds` → 拷 `.config` → 单体 `diy.sh` | 先拉锁定 OpenClash + 打 patch + 放文件与 `.config` → `feeds` → `defconfig` |
| **缓存策略** | 最重：工具链双级缓存（`actions/cache` + Release `.tzst`），改 `Makefile` 跳重编 | `ccache`（2G）+ `dl` 缓存（利于同 runner 多机型复用） | 无缓存（每次全量重编） | `ccache` + `dl` 缓存 |
| **大包处理** | 直接内置（Docker/OpenClash 等）；`diy-partX.sh` 禁 Ruby YJIT 避开 `rust/host` | 直接内置（OpenClash/Bandix/Aurora）；改 Rust `ci-llvm=false`；`luci-compat-keep` 保依赖 | 直接内置（Passwall2/Xray 等）；手升 Go `27.x` | **底包与 `.apk` 解耦**：OpenClash `=m` + 下载预编译 UA3F `.apk` |
| **构建校验** | 仅校验 `disable_packages` 与 `KEEP_I18N` | 无产物内容校验 | 无产物内容校验 | **双阶段深度校验**：`dtc`/`fwtool`/`tar` + `post-build` `unsquashfs` |
| **触发与发布** | 手动 / `repository_dispatch`；Artifact + Release（留 10 版） | 手动 / 每月检测；Artifact + Release | 手动 / 每 5 天检测；Artifact + 徽章 Release | `push` / 手动；仅 Artifact（不发 Release） |

### 设备侧关键观察
- **CLX-S20P**：`25.12-clx-s20p.yml`（默认 IP `192.168.2.1`，含 OpenClash、BTF/cgroup v2、ACME/DDNS-Go）与 `25.12-clx-s20p-p.yml`（默认 IP `192.168.2.2`，去掉上述组件）均开启 `AX6000` SKU，并写入 `99-mt7986a-optimize.conf` 针对 2GB RAM 调优 TCP 缓冲与 `conntrack`（`262144`）。
- **Cudy TR3000 v1 128MB**：`weekdaycare` 偏多分区可控维护与 U-Boot 自建，`bnaand` 偏极简追更生态；两者均仍停留在 24.10-6.6 与 `opkg`。
- **CMCC RAX3000M eMMC**：参考仓库以最小 patch 兼容历史 Kwrt 旧布局，通过解耦 `.apk` 与解包校验降低 512MB RAM / 跨布局刷砖风险。

---

## 四、MeekuWrt 的借鉴与取舍总结

以下对照基于本仓库当前状态（`HEAD: 93364a2`）。更多架构演进与踩坑细节见 [architecture-and-decisions.md](architecture-and-decisions.md)，设备与刷机细节见 [devices-and-flashing.md](devices-and-flashing.md)。

### 明确借鉴并升级的做法
1. **借鉴 `ActionsOpenWrtMT798X-Groupguanfang`（主力底座与 CI 加速）**：
   - 统一选用 `chasey-dev/immortalwrt-mt798x-rebase`（`25.12` 分支，Linux 6.12 + APK + MTK 闭源 `mt_wifi`/HNAT）。
   - 复用 `ubuntu-24.04` 清理预装 + **12GB Swap** + `init_build_environment.sh` + `clang`/`llvm`/`dwarves` 环境（见 [../.github/workflows/build.yml](../.github/workflows/build.yml)）。
   - 复用**工具链双级缓存**（`actions/cache` + `toolchain-cache` Release `.tzst` + 顶层 `Makefile` 跳过 `tool.*/stamp-compile`），并升级为 `-btf-` 缓存键且强制断言 `CONFIG_DWARVES=y` 与 `pahole --version`。
   - 复用 **禁用 `CONFIG_RUBY_ENABLE_YJIT`**（配置 + Ruby Makefile 双禁，避免 OpenClash 触发 `rust/host`）、`libxcrypt`（`--disable-werror`/`-fcommon`）与 Rust `download-ci-llvm=false`（见 [../scripts/patch-source.py](../scripts/patch-source.py)）。
   - 复用 **中文语言包白名单裁剪**（[../scripts/generate-config.sh](../scripts/generate-config.sh) 中 `KEEP_I18N_REQUIRED` / `KEEP_I18N_OPTIONAL` 及反向正则校验）。
   - 复用 **Release 自动清理**（收敛为每设备保留最新 5 版，保护 `toolchain-cache`，见 [../scripts/release-cleanup.sh](../scripts/release-cleanup.sh)）与 `supergateway,s20p` 兼容标识。
2. **借鉴 `immortalwrt-rax3000m-emmc-apk-Groupguanfang`（工程化配置与校验）**：
   - 采用**分层精简 Seed Config**：[../configs/common.config](../configs/common.config) + [../configs/full-features.config](../configs/full-features.config) + `configs/devices/*.config`，由 `make defconfig` 展开，替代难以维护的 9000 行全量 `.config`。
   - 借鉴**幂等补丁化**（[../scripts/patch-source.py](../scripts/patch-source.py)）与**构建前强断言**（[../scripts/generate-config.sh](../scripts/generate-config.sh) 的 `require_enabled` / `require_disabled`）。
   - 借鉴产物同时归档 `SHA256SUMS`、`build.config`、`profiles.json`。
3. **借鉴 `weekdaycare` / `bnaand`（设备生态）**：
   - 延续对 Cudy TR3000 v1 128MB **三分区 DHCP U-Boot 112M 布局**（`cudy_tr3000-v1-mtkuboot`）及 `mtwifi-cfg`、`turboacc-mtk`、`luci-app-bandix` 生态的选择，统一迁移至 25.12 APK。

### 主动舍弃或不同路线
- **不采用 `padavanonly` 24.10-6.6（`opkg`）与官方上游开源无线驱动**：统一走 `chasey-dev` 25.12 闭源驱动 + APK。
- **RAX3000M eMMC 不还原旧 Kwrt 分区补丁**：直接采用**官方 25.12 统一布局**（`.itb` + `rootfs=512M` + `emmc-gpt.bin` / `emmc-preloader.bin` / `emmc-bl31-uboot.fip`），避免长期维护跨版本板级 patch。
- **不启用 `ccache`**：[../configs/common.config](../configs/common.config) 显式禁用 `CONFIG_CCACHE`，避免与无 `ccache` 缓存工具链冲突；改用 `prepare-toolchain`（BTF 版）+ `dl` 缓存 +（仅 `cudy-tr3000-112m` 的）Cargo 缓存。
- **不采用底包与 `.apk` 解耦**：3 台高容量设备直接内置 OpenClash（含 Mihomo 核心）、`kenzok8/openwrt-honk`（`honk` + 内置 Doona 面板的 `luci-app-honk`，见 [../scripts/prepare-feeds.sh](../scripts/prepare-feeds.sh)）、Tailscale、Bandix、Lucky；128MB TR3000 精简为仅内置 Honk + `luci-app-fm350`。
- **暂未纳入 / 明确不做**：不集成 Docker、Samba、KSMBD 及 `/opt` 自动挂载；不提供独立 U-Boot 编译流、上游定时检测 cron 或 SSH 交互式 `menuconfig`；`post-build` 解包校验与 `sysctl` 网络调优属于历史讨论中明确延后评估项。
