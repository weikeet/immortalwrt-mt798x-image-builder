# 架构设计、CI 流水线与决策演进说明

本文档记录 MeekuWrt（ImmortalWrt 25.12 MT798x 云编译项目）的技术选型、CI 流水线与缓存架构、历史踩坑排障与工程约束、从历史会话（`a6e1504`）到当前 `HEAD`（`93364a2`）的演进对照，以及明确延后与不做事项。

> 设备硬件规格、DTS 定制数值与刷机注意事项见 [devices-and-flashing.md](devices-and-flashing.md)；主题调研与切换方式见 [themes.md](themes.md)；参考仓库横向对比见 [reference-repos-analysis.md](reference-repos-analysis.md)。

---

## 一、项目定位与核心技术选型

### 1. 为什么选择源码云编译而非官方 ImageBuilder

官方 `25.12.2` `mediatek/filogic` ImageBuilder 无法满足本项目的定制需求：

- 不包含 `clx_s20p` 目标定义；
- 无法修改 DTS 分区表（如 N60 Pro 512MB 无 NMBM 全量 UBI、RAX3000M eMMC 统一布局、Cudy TR3000 112M 三分区布局）；
- 无法在编译期开启内核 BTF / eBPF / FTRACE 支持或集成闭源 `mt_wifi` 驱动。

因此项目统一采用 **GitHub Actions 源码云编译**，按设备矩阵构建并发布 GitHub Release。

### 2. 源码基底与驱动路线

- **上游仓库**：`chasey-dev/immortalwrt-mt798x-rebase`，固定分支 `25.12`（Linux 6.12 + **APK** 包管理 + MTK 闭源 `mt_wifi` / HNAT / WARP 驱动）。
- **分 SoC 独立配置**：闭源无线驱动在编译期绑定 SoC，因此在 [scripts/generate-config.sh](../scripts/generate-config.sh) 中区分基底：
  - MT7981（`cudy-tr3000-112m`、`rax3000m-emmc`）→ `defconfig/mt7981-ax3000.config`
  - MT7986（`netcore-n60-pro-512m`、`clx-s20p`）→ `defconfig/mt7986-ax6000.config`
- **分层精简配置（Seed Config）**：通过 `基础 defconfig` → [configs/common.config](../configs/common.config) →（高容量机型）[configs/full-features.config](../configs/full-features.config) → `configs/devices/<device>.config` 叠加后执行 `make defconfig`，避免维护臃肿的完整 `.config`。

### 3. 软件包矩阵与禁用项取舍

| 层级 / 配置文件 | 纳入的核心组件 | 关键说明 |
| --- | --- | --- |
| **通用层**<br>[configs/common.config](../configs/common.config) | `CONFIG_USE_APK=y`、`CONFIG_BPF_TOOLCHAIN_HOST=y`、`honk` + `luci-app-honk`（Doona UI）、`v2ray-geoip`/`v2ray-geosite`、相关 `kmod-*`、`default-settings-chn`、`luci-ssl-openssl`、`luci-app-firewall`、`luci-app-mtwifi-cfg`、`luci-app-turboacc-mtk`、`luci-app-ttyd`、`luci-app-upnp`（`miniupnpd`）、`luci-theme-vantage`、`ca-bundle`、`curl`、`unzip`、`ip-full`、`kmod-tun`、`kmod-inet-diag` | 大包直接编入固件，不采用“底包 + 独立 `.apk` 解耦”方案；内核启用 BTF、`CGROUP_BPF`、`NAMESPACES`、`NET_NS`、`FTRACE` / `FUNCTION_TRACER` / `DYNAMIC_FTRACE` |
| **高容量扩展层**<br>[configs/full-features.config](../configs/full-features.config) | `luci-app-openclash`（`dev` 分支，内置 Mihomo 核心 `CONFIG_LUCI_APP_OPENCLASH_INCLUDE_CORE=y`）、`tailscale` + `luci-app-tailscale-community`、`bandix` + `luci-app-bandix`、`lucky` + `luci-app-lucky` | 仅对 `rax3000m-emmc`、`netcore-n60-pro-512m`、`clx-s20p` 启用；OpenClash 使用 Firewall4 / nftables，替换 `dnsmasq` 为 `dnsmasq-full`（启用 `nftset`），搭配 `bash`、`luci-compat`、`kmod-nft-tproxy`、`kmod-nft-socket`、`ruby`、`ruby-yaml` |
| **128MB 专用层**<br>[configs/devices/cudy-tr3000-112m.config](../configs/devices/cudy-tr3000-112m.config) | `luci-app-fm350` 及 USB 4G/5G 驱动与拨号协议栈 | 关闭 `CONFIG_TARGET_ROOTFS_INITRAMFS` 与 OpenClash / Tailscale / Bandix / Lucky，保留 Honk + FM350-GL；详情见 [devices-and-flashing.md](devices-and-flashing.md) |
| **明确禁用项**<br>[configs/common.config](../configs/common.config) | `CONFIG_CCACHE`、`CONFIG_RUBY_ENABLE_YJIT`、`luci-theme-argon` / `bootstrap` / `bootstrap-mod`、`luci-app-eqos-mtk`、`docker` / `dockerd` / `luci-app-dockerman`、`samba4` / `autosamba` / `luci-app-samba4`、`ksmbd` / `autoksmbd` / `luci-app-ksmbd` / `kmod-fs-ksmbd`、`nano`、`tcpdump`、`htop` | `luci-app-fm350` 在通用层禁用，仅 `cudy-tr3000-112m` 覆盖启用 |

---

## 二、CI 构建、缓存与 Release 架构（`HEAD: 93364a2`）

工作流定义位于 [.github/workflows/build.yml](../.github/workflows/build.yml)，当前包含 3 个 Job：`resolve-matrix` → `prepare-toolchain` → `build`（按设备矩阵并行）。

```mermaid
flowchart LR
    A["resolve-matrix<br/>解析设备矩阵与 source_sha"] --> B["prepare-toolchain<br/>BTF 工具链双级缓存"]
    B --> C["build (matrix.device)<br/>补丁 / 配置断言 / 编译 / 校验"]
    C --> D["Artifact (7 天)<br/>+ GitHub Release (每设备留 5 版)"]
```

### 1. 触发与环境基线

- **触发方式**：仅 `workflow_dispatch` 手动触发，参数为 `device`（`all` 或单台设备）与 `publish_release`（默认 `true`）。
- **运行环境**：`ubuntu-24.04`、`TZ: Asia/Shanghai`、`FORCE_JAVASCRIPT_ACTIONS_TO_NODE24: true`。
- **源码锁定**：`resolve-matrix` 通过 `git ls-remote` 获取 `25.12` 分支最新 `source_sha`，后续 `prepare-toolchain` 与所有 `build` 矩阵均拉取该同一提交，避免并行编译期间上游更新导致版本漂移。
- **构建资源**：`build` Job 清理预装冗余软件与 Docker 镜像，配置 `12G` swapfile，安装 `clang`、`llvm`、`dwarves`、`zstd`、`dos2unix` 及 ImmortalWrt 官方构建依赖脚本。

### 2. 工具链双级缓存（BTF 版）

在 `prepare-toolchain` 中实现 `actions/cache` + GitHub Release 双保险缓存，覆盖 `staging_dir/host*` 与 `staging_dir/tool*`：

1. **缓存键设计**：对 `tools` 与 `toolchain` 目录下所有 `Makefile` 和 `*.mk` 计算哈希，生成 `toolchain-mediatek-filogic-btf-${TOOLS_HASH:0:16}`（`-btf-` 前缀用于与历史无 BTF 缓存隔离）。
2. **恢复优先级**：先尝试 `actions/cache/restore@v5`；未命中时回退至固定 Release `toolchain-cache` 下载同名 `.tzst`（`tar -I unzstd -xf`）。
3. **未命中构建与强校验**：在 `defconfig/mt7981-ax3000.config` 上追加 `CONFIG_KERNEL_DEBUG_INFO=y`、`# CONFIG_KERNEL_DEBUG_INFO_REDUCED is not set`、`CONFIG_KERNEL_DEBUG_INFO_BTF=y`，执行 `make defconfig` 后断言 `grep -qx 'CONFIG_DWARVES=y' .config`，编译 `make tools/install` 后执行 `staging_dir/host/bin/pahole --version` 确保缓存自带 `pahole`，再执行 `make toolchain/install`。
4. **回写与安全备份**：写入 `actions/cache/save@v5`；在 `Backup toolchain to Release` 中（条件 `built == 'true' || cache-hit == 'true'`）用 `zstdmt` 打包为 `.tzst`，**先执行 `gh release upload --clobber` 并删临时包，再清理旧哈希前缀资产**，避免上传失败时误删既有备份。
5. **跳过重复编译**：`build` Job 恢复工具链后执行 `sed -i 's/ $(tool.*\/stamp-compile)//' Makefile`，直接复用缓存。

### 3. 其他缓存、编译回退与产物归档

- **源码下载缓存**：`dl-${{ matrix.device }}-${{ hashFiles('configs/**', 'scripts/**') }}`（带 `dl-${{ matrix.device }}-`、`dl-` `restore-keys` 降级）；执行 `make download -j8 || make download -j1 V=s` 后清除小于 `1024c` 的残缺文件。
- **Rust / Cargo 缓存（仅 `cudy-tr3000-112m`）**：安装 Rust `stable` 与 `aarch64-unknown-linux-musl` target，按 `package/custom/luci-app-fm350/rust/Cargo.lock` 的 sha256 前 16 位缓存 `~/.cargo/registry` 与 `~/.cargo/git`。
- **编译回退**：`make -j"$(nproc)"` → 失败降级 `make -j4 V=s` → 再失败降级 `make -j1 V=s`。
- **产物收集与校验**：归集目标固件、`*.manifest`、`profiles.json`、`build.config`（即 `.config`）及 `SHA256SUMS`；其中 `rax3000m-emmc` 显式过滤 `*-nand-*` 文件；确保目录内至少存在 `*sysupgrade*` / `*.itb` / `*.bin`。
- **归档与自动清理**：Workflow Artifact 保留 `7` 天；当 `publish_release == 'true'` 时创建 `<device>-<YYYYMMDD-HHMM>` Release，随后调用 [scripts/release-cleanup.sh](../scripts/release-cleanup.sh) 按 `<device>-` 前缀与 `createdAt` 倒序**每设备保留最新 5 版**，并使用 `--cleanup-tag` 同步删除旧 tag（不会误删 `toolchain-cache`）。

---

## 三、历史会话（`a6e1504`）到当前 `HEAD`（`93364a2`）的关键演进

历史会话 `03`/`04` 结束于提交 `a6e1504`，此后合入了 `87c4065` 与 `93364a2` 两次重要演进：

| 维度 | 历史状态（截至 `a6e1504`） | 当前状态（`HEAD: 93364a2`） | 涉及提交 |
| --- | --- | --- | --- |
| **Honk 源码与 UI** | 拉取 `QiuSimons/luci-app-honk` | 切换为 `kenzok8/openwrt-honk`（`main` 分支，含 `honk` + 内置 Doona UI 的 `luci-app-honk`） | `87c4065` |
| **CI Job 结构** | 含独立 `Prepare honk-core (aarch64)` Job，预编译并注入 `honk-core.bin` | 移除 `prepare-honk` Job 与 `HONK_CORE_BIN`，统一在 [scripts/prepare-feeds.sh](../scripts/prepare-feeds.sh) 克隆参与构建 | `87c4065` |
| **工具链缓存键与校验** | `toolchain-mediatek-filogic-<16位>`，未在工具链阶段开启 BTF | 升级为 `toolchain-mediatek-filogic-btf-<16位>`；工具链阶段开启 `CONFIG_KERNEL_DEBUG_INFO_BTF=y`（触发 OpenWrt `select DWARVES`），并新增 `grep -qx 'CONFIG_DWARVES=y' .config` 与 `staging_dir/host/bin/pahole --version` 校验（宿主机 `apt` `dwarves` 依赖自初始提交 `4310028` 起已存在） | `87c4065`、`93364a2` |
| **Release 备份删旧顺序** | 先删 `OLD_ASSETS` 再上传新 `.tzst` | **先 `gh release upload --clobber` 再删 `OLD_ASSETS`**，消除上传失败丢失旧备份风险 | `93364a2` |
| **内核与 Honk 配置断言** | 显式写 `BPF`/`BPF_SYSCALL`/`BPF_JIT`/`BPF_JIT_ALWAYS_ON` 及 `CONFIG_HONK_USE_KERNEL_BTF`；`KEEP_I18N_REQUIRED` 含 `honk` | **`configs/common.config`**：移除已由 Linux 6.12 默认开启的冗余 BPF 项与 `CONFIG_HONK_USE_KERNEL_BTF`，新增 `CONFIG_KERNEL_NAMESPACES`、`CONFIG_KERNEL_FTRACE`、`CONFIG_KERNEL_FUNCTION_TRACER`、`CONFIG_KERNEL_DYNAMIC_FTRACE`。<br>**`scripts/generate-config.sh`**：移除 `KEEP_I18N_REQUIRED` 中的 `honk`，补齐原有包（`kmod-sched-core`/`kmod-sched-bpf`/`kmod-veth`/`kmod-nft-queue`/`kmod-nfnetlink-queue`/`v2ray-geoip`/`v2ray-geosite`）及内核开关（`CONFIG_KERNEL_CGROUPS`、`CONFIG_KERNEL_CGROUP_BPF`、`CONFIG_KERNEL_NET_NS`、`CONFIG_KERNEL_FTRACE`、`CONFIG_KERNEL_FUNCTION_TRACER`、`CONFIG_KERNEL_DYNAMIC_FTRACE`）的 `require_enabled` 断言（注：`CONFIG_KERNEL_NAMESPACES` 当前仅写入配置，脚本尚无对应断言） | `87c4065`、`93364a2` |

---

## 四、踩坑排障与工程约束清单

以下条目均为项目实际遇到或从一开始内置防退化的关键问题与修复记录：

| 问题 / 约束 | 根因 | 修复方案与位置 | 关联 Run / 提交 SHA |
| --- | --- | --- | --- |
| **`gh` CLI 无法触发工作流** | 初始 token 缺少 `workflow` scope | 执行 `gh auth refresh -s workflow` 补全权限（无代码改动） | 会话 03 |
| **空 Release 备份 `grep` 触发 `pipefail`** | `toolchain-cache` 刚创建无资产时，`gh release view ... \| grep ...` 返回退出码 `1`，在 `set -euo pipefail` 下直接中止，导致 `.tzst` 未上传 | [.github/workflows/build.yml](../.github/workflows/build.yml)：条件扩展为 `built == 'true' \|\| cache-hit == 'true'`（命中 cache 缺备份自动补传）；`OLD_ASSETS` 查询加 `\|\| true`；缺失 `zstdmt` 时自动安装 `zstd`；首次补传产物 `toolchain-mediatek-filogic-1da4b9cee7c71ba3.tzst`（约 `185.5 MB` / `176.9 MiB`） | Run `45421780841`<br>提交 `2f5a336` |
| **`CONFIG_CCACHE=y` 复用缓存工具链报错** | 缓存的无 `ccache` 工具链不含 `staging_dir/host/bin/ccache`，导致 CMake/Ninja 调用失败 | [configs/common.config](../configs/common.config) 置为 `# CONFIG_CCACHE is not set`；[scripts/generate-config.sh](../scripts/generate-config.sh) 增加 `require_disabled CONFIG_CCACHE` | Run `45430679252`<br>提交 `2dd8f39` |
| **OpenClash `dev` `$$CORE_ARCH` 二次展开 404** | `vernesong/OpenClash` (`dev`) 的 `Makefile` 中 `Build/Compile` 在 `Build/DefaultTargets` 内被二次展开，`$$CORE_ARCH` 变成 `ORE_ARCH`，请求 `clash-ORE_ARCH.tar.gz` 返回 404 | [scripts/patch-source.py](../scripts/patch-source.py) 新增 `patch_openclash_core_makefile()`，幂等将 `$$CORE_ARCH` 替换为 `$$$$CORE_ARCH` | Run `45452001558`<br>提交 `a749355` |
| **N60 Pro 512M 缺失 U-Boot / ATF `bl2` 产物** | `package/boot/uboot-mediatek/Makefile` 中 `U-Boot/mt7986_netcore_n60-pro`（`HIDDEN:=1`）仅写 `BUILD_DEVICES:=netcore_n60-pro`，未包含 `netcore_n60-pro-512m`，打包报 `mt7986-spim-nand-ddr4-bl2.img: No such file or directory` | [scripts/patch-source.py](../scripts/patch-source.py) 的 `patch_n60_pro_512m()` 扩展为 `BUILD_DEVICES:=netcore_n60-pro netcore_n60-pro-512m`；[scripts/generate-config.sh](../scripts/generate-config.sh) 断言 `CONFIG_PACKAGE_u-boot-mt7986_netcore_n60-pro` 与 `CONFIG_PACKAGE_trusted-firmware-a-mt7986-spim-nand-ddr4` | Run `45465662711`<br>（Job `138700085860`）<br>提交 `a6e1504` |
| **Ruby YJIT 拉起 `rust/host` 与编译加固** | 启用 `RUBY_ENABLE_YJIT` 会导致 OpenClash 编译拖入耗时的 `rust/host`；`libxcrypt` 易触发 Werror / 多重定义；Rust 默认尝试拉取 CI LLVM | [scripts/patch-source.py](../scripts/patch-source.py)：`patch_ruby_yjit()` 将 `config RUBY_ENABLE_YJIT` 块 `default y` 改为 `default n`，同时 [configs/common.config](../configs/common.config) 显式禁用并在 [scripts/generate-config.sh](../scripts/generate-config.sh) 断言 `require_disabled CONFIG_RUBY_ENABLE_YJIT`；`patch_build_hardening()` 为 `libxcrypt` 加 `--disable-werror` 与 `-fcommon`，将 Rust `Makefile` 的 `download-ci-llvm=true` 改为 `download-ci-llvm=false` | 提交 `4310028`（初始内置） |
| **中文语言包裁剪白名单防膨胀** | 开启全局 `CONFIG_LUCI_LANG_zh_Hans` 会拖入未选用或无关插件的大量中文语言包 | [scripts/generate-config.sh](../scripts/generate-config.sh)：关闭 `CONFIG_LUCI_LANG_zh_Hans`，先批量禁用全部 `CONFIG_PACKAGE_luci-i18n-*-zh-cn`，再按白名单放行：`KEEP_I18N_REQUIRED`（基础 `base firewall package-manager ttyd upnp mtwifi-cfg turboacc-mtk vantage-theme`；`USE_FULL=1` 追加 `tailscale-community bandix lucky`）与 `KEEP_I18N_OPTIONAL`（`vantage vantage-aps vantage-traffic`）；二次 `make defconfig` 后用 `BAD_I18N` 正则反向拦截非白名单项 | 提交 `4310028`、`418c40c`、`87c4065` |
| **`luci-app-fm350` 附带非 OpenWrt 子目录** | 上游仓库内 `f22-atproxy` 非 OpenWrt 标准包，易干扰源码扫描；且需 Rust `musl` 交叉编译目标 | [scripts/prepare-feeds.sh](../scripts/prepare-feeds.sh) 克隆后立即 `rm -rf package/custom/luci-app-fm350/f22-atproxy`；CI 仅对 TR3000 安装 Rust `aarch64-unknown-linux-musl` 并缓存 Cargo（详情见 [devices-and-flashing.md](devices-and-flashing.md)） | 提交 `4310028` |

---

## 五、默认系统与基础补丁约束

除了上述编译修复外，[scripts/patch-source.py](../scripts/patch-source.py) 与 [files/etc/uci-defaults/99-meekuwrt-defaults](../files/etc/uci-defaults/99-meekuwrt-defaults) 还统一固化了以下默认行为：

- `patch_config_generate()`：默认管理 IP 设为 `192.168.6.1`，主机名设为 `MeekuWrt`。
- `patch_wifi_defaults()`：将 `mtwifi.uc` 与 `mt7981`/`mt7986*` 下的 `.b0.dat` / `.b1.dat` 默认 SSID 设为 `MeekuWrt` / `MeekuWrt-5G`（`6G` 为 `MeekuWrt-6G`），默认开放不加密（`OPEN`/`NONE`）。
- `patch_default_theme()`：将 `feeds/luci/collections/luci-light/Makefile` 中的 `+luci-theme-bootstrap` 替换为 `+luci-theme-vantage`（描述文案 `default Bootstrap theme` → `Vantage theme`）；[files/etc/uci-defaults/99-meekuwrt-defaults](../files/etc/uci-defaults/99-meekuwrt-defaults) 在首次启动时写入 `luci.main.lang='zh_cn'` 与 `luci.main.mediaurlbase='/luci-static/vantage'`。

---

## 六、明确延后待办与不做项

### 1. 历史会话明确延后、暂未实施的待办

1. **实机刷机前分区核对**：历史会话期间尚未完成实机核对（RAX3000M 待确认当前机内是官方 `.itb` 还是旧 Kwrt 布局；N60 Pro 512M 与 CLX-S20P 当时尚未到货）。核对命令见 [devices-and-flashing.md](devices-and-flashing.md)。
2. **`post-build` 自动化安全校验**：可参考 `references/immortalwrt-rax3000m-emmc-apk-Groupguanfang` 中的 `post-build.yml` 思路，在构建后增加 DTB / `bootargs` / `supported_devices` / SquashFS 解包校验（目前未接入）。
3. **`sysctl` 网络调优**：暂未预置 `99-mt7986a-optimize.conf` 等内核参数调优文件。
4. **其他候选主题切换与 CI 实测**：`7Dollar` / `Mono` / `Aeris` 目前仅完成文档调研，尚未在 CI 中验证编译兼容性（详见 [themes.md](themes.md)）。

### 2. 明确不做 / 不启用的方案

- **SSH 在线 `menuconfig` 调试入口**：已明确否决，统一通过 Git 维护 Seed 配置与 CI 断言。
- **自建 ImageBuilder 输出**：未启用 `CONFIG_IB=y`。
- **Docker / Samba / KSMBD 与 `/opt` 自动挂载**：均已明确禁用，精简路由定位。

---

## 七、4 台设备首批构建发布里程碑

| 时期 / 主题 | 设备 | 成功 Run ID | Release 标签 | 提交节点 | 关键产物 / 备注 |
| --- | --- | --- | --- | --- | --- |
| **Argon 期** | `cudy-tr3000-112m` | `45436286336` | `cudy-tr3000-112m-20261125-0056` | `2dd8f39` | `*sysupgrade.bin`（`36,536,616` B ≈ `34.84 MiB`）、`manifest`（`9,640` B）、`build.config`（`363,543` B）、`profiles.json`（`1,452` B）、`SHA256SUMS`（`438` B） |
| **Vantage 期** | `cudy-tr3000-112m` | `45452001558`（首过）<br>`45465662711`（最新） | `cudy-tr3000-112m-20261125-0247`<br>`cudy-tr3000-112m-20261125-0335` | `418c40c`<br>`a749355` | `*cudy_tr3000-v1-mtkuboot-squashfs-sysupgrade.bin`（`45465662711` 耗时约 34m27s） |
| **Vantage 期** | `clx-s20p` | `45465662711` | `clx-s20p-20261125-0345` | `a749355` | `*squashfs-sysupgrade.bin`、`*initramfs-kernel.bin`（修复 OpenClash 后通过） |
| **Vantage 期** | `rax3000m-emmc` | `45465662711` | `rax3000m-emmc-20261125-0407` | `a749355` | `*squashfs-sysupgrade.itb`、`*initramfs-recovery.itb`、`*emmc-gpt.bin`、`*emmc-preloader.bin`、`*emmc-bl31-uboot.fip`（修复 OpenClash 后通过） |
| **Vantage 期** | `netcore-n60-pro-512m` | `45506023758` | `netcore-n60-pro-512m-20261125-0743` | `a6e1504` | `*squashfs-sysupgrade.itb`、`*initramfs-recovery.itb`、`*preloader.bin`、`*bl31-uboot.fip`（修复 `BUILD_DEVICES` 后单独重跑成功，耗时约 43m） |

> 注：历史会话 04 未记录 Vantage 期 4 台设备 Release 产物的具体字节数；另外 `87c4065` 与 `93364a2` 切换 `kenzok8/openwrt-honk` 与 BTF 工具链缓存后的新一轮构建结果尚未在历史会话中归档。
