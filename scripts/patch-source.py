#!/usr/bin/env python3
"""Apply idempotent MeekuWrt source patches to ImmortalWrt MT798x tree."""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path


# 保留 SUPPORTED_DEVICES += netcore,n60-pro 以兼容从以 netcore,n60-pro 为 board_name 的固件升级；
# 注意：仅适用于 2G/512M 硬改无 NMBM 设备，原厂 128M N60 Pro 切勿混刷。
N60_PRO_512M_IMAGE_DEF = """
define Device/netcore_n60-pro-512m
  DEVICE_VENDOR := Netcore
  DEVICE_MODEL := N60 Pro
  DEVICE_VARIANT := 512M
  DEVICE_DTS := mt7986a-netcore-n60-pro-512m
  DEVICE_DTS_DIR := ../dts-ext
  SUPPORTED_DEVICES += netcore,n60-pro
  UBINIZE_OPTS := -E 5
  BLOCKSIZE := 128k
  PAGESIZE := 2048
  KERNEL_IN_UBI := 1
  UBOOTENV_IN_UBI := 1
  IMAGES := sysupgrade.itb
  KERNEL_INITRAMFS_SUFFIX := -recovery.itb
  KERNEL := kernel-bin | gzip
  KERNEL_INITRAMFS := kernel-bin | lzma | \\
\tfit lzma $$(KDIR)/image-$$(firstword $$(DEVICE_DTS)).dtb with-initrd | pad-to 64k
  IMAGE/sysupgrade.itb := append-kernel | \\
\tfit gzip $$(KDIR)/image-$$(firstword $$(DEVICE_DTS)).dtb external-static-with-rootfs | append-metadata
  DEVICE_PACKAGES := kmod-usb3 automount kmod-usb-ledtrig-usbport
  ARTIFACTS := preloader.bin bl31-uboot.fip
  ARTIFACT/preloader.bin := mt7986-bl2 spim-nand-ddr4
  ARTIFACT/bl31-uboot.fip := mt7986-bl31-uboot netcore_n60-pro
endef
TARGET_DEVICES += netcore_n60-pro-512m
"""


def require_file(path: Path) -> str:
    if not path.is_file():
        raise SystemExit(f"ERROR: expected file not found: {path}")
    return path.read_text(encoding="utf-8")


def write_if_changed(path: Path, original: str, updated: str, label: str) -> bool:
    if updated == original:
        print(f"[SKIP] {label}: already up to date ({path})")
        return False
    path.write_text(updated, encoding="utf-8")
    print(f"[APPLIED] {label}: updated ({path})")
    return True


def insert_after_board_case(path: Path, existing_board: str, new_board: str, min_matches: int) -> None:
    text = require_file(path)
    if re.search(rf"^[ \t]*{re.escape(new_board)}(?:\|\\|\))", text, flags=re.MULTILINE):
        print(f"[SKIP] board case {new_board}: already present ({path})")
        return

    pattern = re.compile(rf"^([ \t]*){re.escape(existing_board)}(\|\\|\))", re.MULTILINE)
    matches = list(pattern.finditer(text))
    if len(matches) < min_matches:
        raise SystemExit(
            f"ERROR: expected at least {min_matches} '{existing_board}' case match(es) in {path}, found {len(matches)}"
        )

    def _replace(match: re.Match[str]) -> str:
        indent, suffix = match.group(1), match.group(2)
        if suffix == "|\\":
            return f"{indent}{existing_board}|\\\n{indent}{new_board}|\\"
        return f"{indent}{existing_board}|\\\n{indent}{new_board})"

    updated = pattern.sub(_replace, text)
    write_if_changed(path, text, updated, f"board case {new_board}")


def verify_upstream_n60_pro_dts(openwrt: Path) -> None:
    upstream_dts = openwrt / "target/linux/mediatek/dts/mt7986a-netcore-n60-pro.dts"
    if not upstream_dts.is_file():
        raise RuntimeError(f"Upstream N60 Pro DTS not found: {upstream_dts}")
    dts_text = upstream_dts.read_text(encoding="utf-8")
    if "memory@40000000" not in dts_text:
        raise RuntimeError(f"Upstream DTS missing expected 'memory@40000000' node: {upstream_dts}")
    if "partition@580000" not in dts_text:
        raise RuntimeError(f"Upstream DTS missing expected 'partition@580000' node: {upstream_dts}")
    if "mediatek,nmbm" in dts_text:
        raise RuntimeError(f"Upstream DTS unexpectedly contains 'mediatek,nmbm': {upstream_dts}")
    print(f"[OK] verified upstream DTS anchors ({upstream_dts})")


def patch_n60_pro_512m(openwrt: Path, repo: Path) -> None:
    verify_upstream_n60_pro_dts(openwrt)

    src_dts = repo / "dts" / "mt7986a-netcore-n60-pro-512m.dts"
    if not src_dts.is_file():
        raise SystemExit(f"ERROR: source DTS missing: {src_dts}")
    dst_dts = openwrt / "target/linux/mediatek/dts-ext/mt7986a-netcore-n60-pro-512m.dts"
    dst_dts.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_dts, dst_dts)
    print(f"[APPLIED] copied custom DTS ({dst_dts})")

    filogic_ext = openwrt / "target/linux/mediatek/image/filogic-ext.mk"
    mk_text = require_file(filogic_ext)
    if "define Device/netcore_n60-pro-512m" not in mk_text:
        updated_mk = mk_text + ("" if mk_text.endswith("\n") else "\n") + N60_PRO_512M_IMAGE_DEF
        write_if_changed(filogic_ext, mk_text, updated_mk, "Device/netcore_n60-pro-512m")
    else:
        print(f"[SKIP] Device/netcore_n60-pro-512m: already present ({filogic_ext})")

    insert_after_board_case(
        openwrt / "target/linux/mediatek/filogic/base-files/etc/board.d/02_network",
        "netcore,n60-pro",
        "netcore,n60-pro-512m",
        min_matches=1,
    )
    insert_after_board_case(
        openwrt / "target/linux/mediatek/filogic/base-files/lib/upgrade/platform.sh",
        "netcore,n60-pro",
        "netcore,n60-pro-512m",
        min_matches=2,
    )
    insert_after_board_case(
        openwrt / "target/linux/mediatek/filogic/base-files/etc/board.d/01_leds",
        "netcore,n60-pro",
        "netcore,n60-pro-512m",
        min_matches=1,
    )

    fix_mac = openwrt / "target/linux/mediatek/filogic/base-files/etc/hotplug.d/net/09-fix-mtwifi-mac"
    if fix_mac.is_file():
        fix_text = fix_mac.read_text(encoding="utf-8")
        if re.search(r"^[ \t]*netcore,n60-pro(?:\|\\|\))", fix_text, flags=re.MULTILINE):
            insert_after_board_case(fix_mac, "netcore,n60-pro", "netcore,n60-pro-512m", min_matches=1)
        else:
            print(f"[SKIP] 09-fix-mtwifi-mac: no netcore,n60-pro branch ({fix_mac})")
    else:
        print(f"[SKIP] 09-fix-mtwifi-mac: optional file not present ({fix_mac})")

    uboot_mk = openwrt / "package/boot/uboot-mediatek/Makefile"
    uboot_text = require_file(uboot_mk)
    # 兼容上游 define U-Boot/mt7986_netcore_n60-pro 与 define Package/u-boot-mt7986_netcore_n60-pro 两种块头
    uboot_block_re = re.compile(
        r"(define[ \t]+(?:U-Boot/|Package/u-boot-)mt7986_netcore_n60-pro\b[^\n]*\n)(.*?)(^endef\b)",
        re.MULTILINE | re.DOTALL,
    )
    block_match = uboot_block_re.search(uboot_text)
    if not block_match:
        raise SystemExit(
            f"ERROR: U-Boot/Package block for mt7986_netcore_n60-pro not found in {uboot_mk}"
        )
    body = block_match.group(2)
    bdev_re = re.compile(r"^([ \t]*BUILD_DEVICES[ \t]*:?=[ \t]*)(.*)$", re.MULTILINE)
    bdev_match = bdev_re.search(body)
    if not bdev_match:
        raise SystemExit(
            f"ERROR: BUILD_DEVICES not found inside mt7986_netcore_n60-pro block in {uboot_mk}"
        )
    devices = bdev_match.group(2).split()
    if "netcore_n60-pro-512m" in devices:
        print(f"[SKIP] uboot BUILD_DEVICES: netcore_n60-pro-512m already present ({uboot_mk})")
    else:
        new_body = (
            body[: bdev_match.start()]
            + f"{bdev_match.group(1)}{bdev_match.group(2).rstrip()} netcore_n60-pro-512m"
            + body[bdev_match.end() :]
        )
        updated_uboot = (
            uboot_text[: block_match.start(2)] + new_body + uboot_text[block_match.end(2) :]
        )
        write_if_changed(uboot_mk, uboot_text, updated_uboot, "uboot BUILD_DEVICES")


def patch_clx_s20p(openwrt: Path) -> None:
    filogic_ext = openwrt / "target/linux/mediatek/image/filogic-ext.mk"
    mk_text = require_file(filogic_ext)
    block_re = re.compile(r"(define Device/clx_s20p\n)(.*?)(^endef)", re.MULTILINE | re.DOTALL)
    match = block_re.search(mk_text)
    if not match:
        raise SystemExit(f"ERROR: Device/clx_s20p block not found in {filogic_ext}")
    body = match.group(2)
    if "supergateway,s20p" in body:
        print(f"[SKIP] Device/clx_s20p SUPPORTED_DEVICES: already present ({filogic_ext})")
        return
    replacement = (
        match.group(1)
        + body.rstrip("\n")
        + "\n  SUPPORTED_DEVICES += supergateway,s20p\n"
        + match.group(3)
    )
    updated = mk_text[: match.start()] + replacement + mk_text[match.end() :]
    write_if_changed(filogic_ext, mk_text, updated, "Device/clx_s20p SUPPORTED_DEVICES")


def patch_config_generate(openwrt: Path) -> None:
    cfg = openwrt / "package/base-files/files/bin/config_generate"
    original = require_file(cfg)
    text = original

    ip_re = re.compile(r"""(lan\)\s+ipad=\$\{ipaddr:-)(["'])192\.168\.1\.1\2(\}\s+;;)""")
    if re.search(r"""lan\)\s+ipad=\$\{ipaddr:-["']192\.168\.6\.1["']\}\s+;;""", text):
        pass
    elif ip_re.search(text):
        text = ip_re.sub(r"\g<1>\g<2>192.168.6.1\g<2>\g<3>", text, count=1)
    else:
        raise SystemExit(f"ERROR: default LAN IP anchor not found in {cfg}")

    host_re = re.compile(r"""(hostname=)(["'])(?:ImmortalWrt|OpenWrt)\2""")
    if re.search(r"""hostname=["']MeekuWrt["']""", text):
        pass
    elif host_re.search(text):
        text = host_re.sub(r"\g<1>\g<2>MeekuWrt\g<2>", text)
    else:
        raise SystemExit(f"ERROR: default hostname anchor not found in {cfg}")

    write_if_changed(cfg, original, text, "config_generate defaults (IP & hostname)")


def patch_wifi_defaults(openwrt: Path) -> None:
    mtwifi_uc = openwrt / "package/mtk/applications/mtwifi-cfg-ucode/files/lib/wifi/mtwifi.uc"
    original_uc = require_file(mtwifi_uc)
    uc_text = original_uc

    if '"encryption": "none"' not in uc_text and "'encryption': 'none'" not in uc_text:
        raise SystemExit(f"ERROR: expected unencrypted default in {mtwifi_uc}")

    replacements = [
        ('ssid: "ImmortalWrt-2.4G"', 'ssid: "MeekuWrt"'),
        ('ssid: "ImmortalWrt-5G"', 'ssid: "MeekuWrt-5G"'),
        ('ssid: "ImmortalWrt-6G"', 'ssid: "MeekuWrt-6G"'),
    ]
    for old, new in replacements:
        if new not in uc_text:
            if old not in uc_text:
                raise SystemExit(f"ERROR: WiFi SSID anchor '{old}' not found in {mtwifi_uc}")
            uc_text = uc_text.replace(old, new)
    write_if_changed(mtwifi_uc, original_uc, uc_text, "mtwifi.uc default SSIDs")

    profile_root = openwrt / "package/mtk/drivers/wifi-profile/files"
    if not profile_root.is_dir():
        raise SystemExit(f"ERROR: wifi-profile directory missing: {profile_root}")

    dat_files = sorted(
        list(profile_root.glob("mt7981/*.dat")) + list(profile_root.glob("mt7986*/*.dat"))
    )
    updated_b0 = 0
    updated_b1 = 0
    for dat in dat_files:
        name = dat.name
        if name.endswith(".b0.dat"):
            ssid = "MeekuWrt"
            updated_b0 += 1
        elif name.endswith(".b1.dat"):
            ssid = "MeekuWrt-5G"
            updated_b1 += 1
        else:
            continue

        original_dat = dat.read_text(encoding="utf-8")
        content = original_dat
        content, ssid_subs = re.subn(r"^([ \t]*)SSID1=.*$", rf"\1SSID1={ssid}", content, flags=re.MULTILINE)
        if ssid_subs == 0:
            raise SystemExit(f"ERROR: SSID1= not found in {dat}")
        content, auth_subs = re.subn(r"^([ \t]*)AuthMode=.*$", r"\1AuthMode=OPEN", content, flags=re.MULTILINE)
        content, enc_subs = re.subn(r"^([ \t]*)EncrypType=.*$", r"\1EncrypType=NONE", content, flags=re.MULTILINE)
        if auth_subs == 0 or enc_subs == 0:
            raise SystemExit(f"ERROR: AuthMode/EncrypType not found in {dat}")
        write_if_changed(dat, original_dat, content, f"wifi-profile {dat.name}")

    # 预期至少覆盖 mt7981 与 mt7986 各一份 2.4G (.b0.dat) 与 5G (.b1.dat)
    if updated_b0 < 2 or updated_b1 < 2:
        raise SystemExit(
            f"ERROR: expected >=2 b0 and >=2 b1 dat files updated, got b0={updated_b0}, b1={updated_b1}"
        )


def patch_default_theme(openwrt: Path) -> None:
    luci_light = openwrt / "feeds/luci/collections/luci-light/Makefile"
    original = require_file(luci_light)
    if "+luci-theme-vantage" in original:
        print(f"[SKIP] luci-light default theme: already vantage ({luci_light})")
        return
    if "+luci-theme-bootstrap" not in original:
        raise SystemExit(f"ERROR: +luci-theme-bootstrap not found in {luci_light}")
    updated = original.replace("+luci-theme-bootstrap", "+luci-theme-vantage")
    updated = updated.replace("default Bootstrap theme", "Vantage theme")
    write_if_changed(luci_light, original, updated, "luci-light default theme")


def patch_ruby_yjit(openwrt: Path) -> None:
    ruby_mk = openwrt / "feeds/packages/lang/ruby/Makefile"
    original = require_file(ruby_mk)
    block_re = re.compile(
        r"(config RUBY_ENABLE_YJIT\b.*?)(^\s*(?:help|config|menu|endmenu|endef|endif)\b)",
        re.MULTILINE | re.DOTALL,
    )
    match = block_re.search(original)
    if not match:
        raise SystemExit(f"ERROR: config RUBY_ENABLE_YJIT block not found in {ruby_mk}")
    block = match.group(1)
    patched_block = re.sub(r"^([ \t]*)default[ \t]+y\b.*$", r"\1default n", block, flags=re.MULTILINE)
    if re.search(r"^[ \t]*default[ \t]+y\b", patched_block, flags=re.MULTILINE):
        raise SystemExit(f"ERROR: failed to disable default y in RUBY_ENABLE_YJIT block of {ruby_mk}")
    updated = original[: match.start(1)] + patched_block + original[match.end(1) :]
    write_if_changed(ruby_mk, original, updated, "ruby disable YJIT default")


def patch_build_hardening(openwrt: Path) -> None:
    xcrypt_mk = openwrt / "feeds/packages/libs/libxcrypt/Makefile"
    if not xcrypt_mk.is_file():
        print(f"[WARN] libxcrypt Makefile not found, skipping hardening ({xcrypt_mk})")
    else:
        original = xcrypt_mk.read_text(encoding="utf-8")
        additions: list[str] = []
        if "--disable-werror" not in original:
            additions.append("CONFIGURE_ARGS += --disable-werror")
        if "-fcommon" not in original:
            additions.append("TARGET_CFLAGS += -fcommon")
        if not additions:
            print(f"[SKIP] libxcrypt hardening: already applied ({xcrypt_mk})")
        else:
            snippet = "\n".join(additions) + "\n"
            pkg_inc_re = re.compile(r"^[ \t]*include[ \t]+\$\(INCLUDE_DIR\)/package\.mk\b", re.MULTILINE)
            inc_match = pkg_inc_re.search(original)
            if inc_match:
                updated = original[: inc_match.start()] + snippet + "\n" + original[inc_match.start() :]
            else:
                updated = original + ("" if original.endswith("\n") else "\n") + snippet
            write_if_changed(xcrypt_mk, original, updated, "libxcrypt hardening")

    rust_mk = openwrt / "feeds/packages/lang/rust/Makefile"
    if not rust_mk.is_file():
        print(f"[WARN] rust Makefile not found, skipping download-ci-llvm patch ({rust_mk})")
    else:
        original = rust_mk.read_text(encoding="utf-8")
        updated = original.replace("download-ci-llvm=true", "download-ci-llvm=false")
        write_if_changed(rust_mk, original, updated, "rust disable download-ci-llvm")


def patch_openclash_core_makefile(openwrt: Path) -> None:
    """Fix double-expanded $$CORE_ARCH in OpenClash Build/Compile recipe."""
    oc_mk = openwrt / "package/custom/luci-app-openclash/Makefile"
    if not oc_mk.is_file():
        print(f"[SKIP] OpenClash Makefile not present (device likely skips OpenClash): {oc_mk}")
        return
    original = oc_mk.read_text(encoding="utf-8")
    compile_re = re.compile(
        r"(define[ \t]+Build/Compile\b[^\n]*\n)(.*?)(^endef\b)",
        re.MULTILINE | re.DOTALL,
    )
    match = compile_re.search(original)
    if not match:
        print(f"[SKIP] OpenClash Build/Compile block not found ({oc_mk})")
        return

    body = match.group(2)
    # Build/Compile is evaluated twice inside OpenWrt's Build/DefaultTargets,
    # so $$CORE_ARCH turns into ORE_ARCH unless escaped as $$$$CORE_ARCH.
    patched_body = re.sub(r"(?<!\$)\$\$(\{?CORE_ARCH\}?)", r"$$$$\1", body)
    updated = original[: match.start(2)] + patched_body + original[match.end(2) :]
    write_if_changed(oc_mk, original, updated, "OpenClash Build/Compile CORE_ARCH escape")


def patch_fm350(openwrt: Path) -> None:
    """Apply idempotent hotfixes to luci-app-fm350 (scripts, conffiles/keep.d, uci_batch)."""
    fm350_dir = openwrt / "package/custom/luci-app-fm350"
    if not fm350_dir.is_dir():
        print(f"[SKIP] luci-app-fm350 not present (device likely skips FM350): {fm350_dir}")
        return

    fm350_mk = fm350_dir / "Makefile"
    if not fm350_mk.is_file():
        print(f"[WARN] luci-app-fm350 Makefile not found: {fm350_mk}")
    else:
        original_mk = fm350_mk.read_text(encoding="utf-8")
        text = original_mk

        # a. 修复 postinst/prerm 中 $$$${IPKG_INSTROOT} 过度转义，并为 prerm 补 PKG_UPGRADE 保护
        for script_name in ("postinst", "prerm"):
            block_re = re.compile(
                rf"(define[ \t]+Package/\$\(PKG_NAME\)/{script_name}\b[^\n]*\n)(.*?)(^endef\b)",
                re.MULTILINE | re.DOTALL,
            )
            m = block_re.search(text)
            if not m:
                print(f"[WARN] luci-app-fm350 {script_name} block not found ({fm350_mk})")
                continue
            body = m.group(2)
            if '[ -n "$$$${IPKG_INSTROOT}" ]' in body:
                new_body = body.replace('[ -n "$$$${IPKG_INSTROOT}" ]', '[ -n "$${IPKG_INSTROOT}" ]')
            elif '[ -n "$${IPKG_INSTROOT}" ]' in body:
                new_body = body
            else:
                print(f"[WARN] luci-app-fm350 {script_name} IPKG_INSTROOT anchor not found ({fm350_mk})")
                new_body = body

            if script_name == "prerm" and "PKG_UPGRADE" not in new_body:
                anchor = '[ -n "$${IPKG_INSTROOT}" ] || {\n'
                if anchor in new_body:
                    new_body = new_body.replace(
                        anchor,
                        anchor + '\t[ "$${PKG_UPGRADE}" = "1" ] && exit 0\n',
                        1,
                    )
                else:
                    print(f"[WARN] luci-app-fm350 prerm upgrade-guard anchor not found ({fm350_mk})")

            if new_body != body:
                text = text[: m.start(2)] + new_body + text[m.end(2) :]

        # b. 补齐 Package/$(PKG_NAME)/conffiles（APK 单包升级与配置保护）
        if (
            "define Package/$(PKG_NAME)/conffiles" not in text
            and "define Package/luci-app-fm350/conffiles" not in text
        ):
            install_re = re.compile(r"^define[ \t]+Package/\$\(PKG_NAME\)/install\b", re.MULTILINE)
            install_match = install_re.search(text)
            conffiles_block = (
                "define Package/$(PKG_NAME)/conffiles\n"
                "/etc/config/fm350\n"
                "/etc/fm350/\n"
                "/etc/fm350-lan-dns.bak\n"
                "endef\n\n"
            )
            if install_match:
                text = text[: install_match.start()] + conffiles_block + text[install_match.start() :]
            else:
                print(f"[WARN] luci-app-fm350 install block not found for conffiles ({fm350_mk})")

        # c. 在 install 中写入 /lib/upgrade/keep.d/luci-app-fm350（sysupgrade 保留运行期备份与密钥）
        if "/lib/upgrade/keep.d" not in text:
            install_block_re = re.compile(
                r"(define[ \t]+Package/\$\(PKG_NAME\)/install\b[^\n]*\n)(.*?)(^endef\b)",
                re.MULTILINE | re.DOTALL,
            )
            im = install_block_re.search(text)
            rust_install_line = "\t$(INSTALL_BIN) $(RUST_OUT) $(1)/usr/sbin/$(RUST_BIN)"
            if im and rust_install_line in im.group(2):
                keepd_snippet = (
                    rust_install_line
                    + "\n\n"
                    + "\t# 保留运行期生成的 IMEI 备份、SSH 密钥与 LAN DNS 回滚备份\n"
                    + "\t$(INSTALL_DIR) $(1)/lib/upgrade/keep.d\n"
                    + "\tprintf '/etc/fm350/\\n/etc/fm350-lan-dns.bak\\n' > $(1)/lib/upgrade/keep.d/$(PKG_NAME)"
                )
                new_install_body = im.group(2).replace(rust_install_line, keepd_snippet, 1)
                text = text[: im.start(2)] + new_install_body + text[im.end(2) :]
            else:
                print(f"[WARN] luci-app-fm350 install RUST_OUT anchor not found for keep.d ({fm350_mk})")

        write_if_changed(fm350_mk, original_mk, text, "luci-app-fm350 Makefile hotfix")

    # d. 修复 rust/src/net/iface.rs 中 uci_batch 双拼 `uci -q` 导致遗留 IPv6 选项永不删除的 Bug
    iface_rs = fm350_dir / "rust/src/net/iface.rs"
    if not iface_rs.is_file():
        print(f"[WARN] luci-app-fm350 iface.rs not found: {iface_rs}")
    else:
        original_rs = iface_rs.read_text(encoding="utf-8")
        stale_loop_re = re.compile(
            r'(for stale in \["reqaddress", "reqprefix", "peerdns", "extendprefix"\]\s*\{)(.*?)(\n[ \t]*\})',
            re.DOTALL,
        )
        sm = stale_loop_re.search(original_rs)
        if not sm:
            print(f"[WARN] luci-app-fm350 stale IPv6 loop anchor not found ({iface_rs})")
        else:
            loop_body = sm.group(2)
            bad_call = (
                'cmds.push(format!(\n'
                '                "uci -q delete network.{}.{} 2>/dev/null || true",'
            )
            good_call = (
                'shell_cmds.push(format!(\n'
                '                "uci -q delete network.{}.{} 2>/dev/null || true",'
            )
            if good_call in loop_body:
                print(f"[SKIP] luci-app-fm350 iface.rs stale IPv6 delete: already patched ({iface_rs})")
            elif bad_call in loop_body:
                updated_rs = (
                    original_rs[: sm.start(2)]
                    + loop_body.replace(bad_call, good_call, 1)
                    + original_rs[sm.end(2) :]
                )
                write_if_changed(
                    iface_rs, original_rs, updated_rs, "luci-app-fm350 iface.rs stale IPv6 delete"
                )
            else:
                print(f"[WARN] luci-app-fm350 stale IPv6 push anchor not found ({iface_rs})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply MeekuWrt source patches.")
    parser.add_argument("--openwrt-dir", required=True, type=Path, help="Path to OpenWrt source tree")
    parser.add_argument("--repo-dir", required=True, type=Path, help="Path to MeekuWrt builder repository")
    args = parser.parse_args()

    openwrt = args.openwrt_dir.resolve()
    repo = args.repo_dir.resolve()

    patch_n60_pro_512m(openwrt, repo)
    patch_clx_s20p(openwrt)
    patch_config_generate(openwrt)
    patch_wifi_defaults(openwrt)
    patch_default_theme(openwrt)
    patch_ruby_yjit(openwrt)
    patch_build_hardening(openwrt)
    patch_openclash_core_makefile(openwrt)
    patch_fm350(openwrt)

    print("All MeekuWrt source patches applied successfully.")


if __name__ == "__main__":
    main()
