# 架构与维护说明

本文面向仓库维护与后续迭代，说明项目结构、CI 流水线、防退化工程约束与主题维护方式。项目概览见 [README.md](../README.md)，刷机操作见 [flashing.md](flashing.md)。

## 一、目录结构与分层配置

因需支持 `clx_s20p`、定制 DTS 分区、内核 BTF/eBPF 与闭源 `mt_wifi` 驱动，项目采用源码云编译而非官方 ImageBuilder。

| 路径 | 职责 |
| --- | --- |
| [.github/workflows/build.yml](../.github/workflows/build.yml) | 4-Job 最小权限构建、工具链缓存与 Release 发布工作流 |
| [scripts/prepare-feeds.sh](../scripts/prepare-feeds.sh) | 按设备按需拉取锁定 SHA 的第三方插件，清理冲突包并重建 feeds 索引 |
| [scripts/patch-source.py](../scripts/patch-source.py) | 幂等源码补丁（默认 IP/WiFi/主题、N60 Pro 512M DTS/U-Boot、`supergateway,s20p`、编译加固） |
| [scripts/generate-config.sh](../scripts/generate-config.sh) | 分层叠加 Seed Config、中文语言包白名单裁剪与关键开关强断言 |
| [scripts/release-cleanup.sh](../scripts/release-cleanup.sh) | 按精确标签正则清理旧 Release，每设备保留最新 5 版 |
| [configs/](../configs/) | 分层精简配置：`common.config`、`full-features.config`、`devices/*.config` |
| [dts/mt7986a-netcore-n60-pro-512m.dts](../dts/mt7986a-netcore-n60-pro-512m.dts) | N60 Pro 2GB RAM / 506.5MB 无 NMBM 全量 UBI 覆盖 DTS |
| [files/etc/uci-defaults/zzz-99-meekuwrt-defaults](../files/etc/uci-defaults/zzz-99-meekuwrt-defaults) | 首次启动与升级回退的默认语言/主题保护脚本 |

**配置叠加顺序**：`上游 SoC defconfig` → [configs/common.config](../configs/common.config) →（3 款高容量机型）[configs/full-features.config](../configs/full-features.config) → `configs/devices/<device>.config` → `make defconfig`。由于 MTK 闭源 `mt_wifi` / `warp` 驱动在编译期绑定 SoC，MT7981（`cudy-tr3000-112m`、`rax3000m-emmc`）与 MT7986（`netcore-n60-pro-512m`、`clx-s20p`）分别基于 `defconfig/mt7981-ax3000.config` 与 `defconfig/mt7986-ax6000.config` 独立编译。

## 二、4-Job 最小权限 CI 架构

```mermaid
flowchart LR
    A["resolve-matrix<br/>设备矩阵 · 源码/插件 SHA · 时间戳"] --> B["prepare-toolchain<br/>BTF 工具链双级缓存<br/>(contents: write)"]
    B --> C["build (matrix.device)<br/>按需插件 · 补丁 · 断言 · 编译<br/>(contents: read)"]
    C --> D["publish-release<br/>下载 Artifact 发布与留 5 版清理<br/>(contents: write)"]
```

1. **`resolve-matrix`**：解析目标设备矩阵，通过 `git ls-remote` 统一锁定主源码（`25.12`）与 7 个第三方插件的当次构建 SHA，并生成精确到秒的时间戳（`%Y%m%d-%H%M%S`），保证同轮并发构建版本一致且不撞标签。
2. **`prepare-toolchain`**（仅此 Job 与 `publish-release` 持有 `contents: write`）：基于 `tools/`、`toolchain/` 及 `include/toolchain-build.mk` 生成 `-btf-` 工具链缓存键，优先恢复 `actions/cache`，未命中回退 `toolchain-cache` Release `.tzst`；未命中构建时显式断言 `CONFIG_USE_APK=y`、禁用 `CONFIG_CCACHE`、`CONFIG_DWARVES=y` 与 `pahole --version`，备份采用**先上传再删旧资产**防止断链丢备份。
3. **`build`**（`contents: read` + `persist-credentials: false`）：按设备按需拉取插件（`cudy-tr3000-112m` 跳过 OpenClash/Bandix/Lucky，高容量机型跳过 FM350；仅 `cudy-tr3000-112m` 安装 Rust `aarch64-unknown-linux-musl` 与 Cargo 缓存，并在热修完成后通过 `rust-lld` 独立预编译 `fm350d`、校验静态 `aarch64` ELF 后以 `FM350_PREBUILT_BIN` 传入 OpenWrt 打包）；严格校验后跳过工具链重编，缓存 `dl` 目录并清理残缺包后复跑补齐；编译失败自动降级 `-j4 V=s` → `-j1 V=s`；强制校验 `*sysupgrade*` 存在（`rax3000m-emmc` 另校验 `*emmc-gpt.bin` 并过滤 `*-nand-*`），上传保留 7 天的 Artifact（含 `*.manifest`、`profiles.json`、`build.config`、`SHA256SUMS`）。
4. **`publish-release`**（`contents: write`）：独立下载各设备 Artifact 发布 `<device>-<YYYYMMDD-HHMMSS>` Release（正文写于 `/tmp`，包含 N60 Pro 4K+256 BL2 警告），再由 [scripts/release-cleanup.sh](../scripts/release-cleanup.sh) 每设备保留最新 5 版（保护 `toolchain-cache`）。

## 三、防退化工程约束

以下约束均在代码或断言中固化，后续修改配置与脚本时请勿破坏：

| 约束项 | 原因与落点 |
| --- | --- |
| **禁用 `CONFIG_CCACHE`** | 缓存工具链不含 `ccache`，启用会导致 CMake/Ninja 失败；由 `common.config` 禁用、`prepare-toolchain` 与 `generate-config.sh` 断言。 |
| **禁用 `CONFIG_RUBY_ENABLE_YJIT`** | 防止 OpenClash 拖入耗时的 `rust/host` 编译；由 `patch-source.py` 改默认值 + `common.config` 禁用 + `generate-config.sh` 断言。 |
| **OpenClash `$$CORE_ARCH` 与编译加固** | `patch-source.py` 限定在 `Build/Compile` 内修复 `$$CORE_ARCH` 二次展开 404，为 `libxcrypt` 幂等追加 `--disable-werror` / `-fcommon`，并关闭 Rust `download-ci-llvm`。 |
| **FM350 热修与独立预编译** | `patch-source.py` 幂等修复 `luci-app-fm350` 的 `postinst`/`prerm` 过度转义（补 `PKG_UPGRADE` 保护）、补 `conffiles` 与 `/lib/upgrade/keep.d/luci-app-fm350`，并修复 `rust/src/net/iface.rs` 遗留 IPv6 选项 `uci_batch` 双拼 `uci -q` Bug；`build.yml` 在编译固件前以 `rust-lld` 预编译 `fm350d` 并通过 `FM350_PREBUILT_BIN` 传入，避免编译期联网与并行抢占。 |
| **BTF 工具链与配置强断言** | `prepare-toolchain` 以 `-btf-` 缓存键隔离并校验 `pahole`；`generate-config.sh` 强制校验目标 `DEVICE_*`、`CONFIG_BPF_TOOLCHAIN_HOST`、BTF/eBPF/FTRACE/Namespaces 与关键包状态。 |
| **中文语言包白名单裁剪** | 关闭全局 `CONFIG_LUCI_LANG_zh_Hans`，先禁用全部中文包再按白名单放行并反向拦截非白名单项，避免固件膨胀。 |
| **N60 Pro 512M 基线校验与 `BUILD_DEVICES`** | `patch-source.py` 先校验上游 DTS 存在 `memory@40000000`、`partition@580000` 且无 `mediatek,nmbm`，并在 `u-boot-mt7986_netcore_n60-pro` 块内追加 `netcore_n60-pro-512m` 以产出 BL2/FIP。 |
| **RAX3000M 采用官方 25.12 统一布局** | 不引入旧版 Kwrt 分区还原补丁，降低跨版本维护与误刷风险；跨布局升级统一按 [flashing.md](flashing.md) 流程执行。 |

## 四、默认主题与切换速查

默认主题为 [anothaDev/luci-theme-vantage](https://github.com/anothaDev/luci-theme-vantage)（`luci-theme-vantage`）。如需附带实时仪表盘等扩展，可在 [configs/common.config](../configs/common.config) 按需启用 `luci-app-vantage` / `luci-app-vantage-aps` / `luci-app-vantage-traffic`（对应中文包已在可选白名单中）。

- **保留配置升级行为**：[files/etc/uci-defaults/zzz-99-meekuwrt-defaults](../files/etc/uci-defaults/zzz-99-meekuwrt-defaults) 会先确认 `/www/luci-static/vantage` 存在，且仅当 `luci.main.lang` 为空/`auto` 时写入 `zh_cn`，仅当 `luci.main.mediaurlbase` 为空或旧主题目录（`/www<mediaurlbase>`）在新固件中不存在时切换为 `/luci-static/vantage`。因此保留配置升级时，用户自选且新固件仍包含的有效主题/语言**不会被强制重置**；若旧主题已移除，则自动回退至 Vantage 避免界面白屏。
- **切换默认主题需同步修改的 4 处位置**：
  1. [scripts/prepare-feeds.sh](../scripts/prepare-feeds.sh) 与 [.github/workflows/build.yml](../.github/workflows/build.yml)：替换主题仓库、冲突清理目录及 `resolve-matrix` 锁定 SHA。
  2. [scripts/patch-source.py](../scripts/patch-source.py)：修改 `patch_default_theme()` 替换目标包名与描述文案。
  3. [configs/common.config](../configs/common.config) 与 [scripts/generate-config.sh](../scripts/generate-config.sh)：更新主题启禁用项、中文语言包白名单及 `require_enabled` / `require_disabled` 断言。
  4. [files/etc/uci-defaults/zzz-99-meekuwrt-defaults](../files/etc/uci-defaults/zzz-99-meekuwrt-defaults)：更新主题静态目录检测路径与 `luci.main.mediaurlbase`。

## 五、明确不做与后续评估项

- **明确不做**：Docker / Samba / KSMBD 及 `/opt` 自动挂载；SSH 在线 `menuconfig`；自建 ImageBuilder 输出（`CONFIG_IB=y`）。
- **后续可评估**：构建后自动化产物质检（DTB / `supported_devices` / SquashFS 解包核验）；MT7986A `sysctl` 网络参数调优；其他 ucode 主题的 CI 编译实测。
