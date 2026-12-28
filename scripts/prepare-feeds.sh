#!/usr/bin/env bash
set -euo pipefail

OPENWRT_DIR="${1:-$(pwd)}"
DEVICE="${2:-all}"

if [ ! -d "$OPENWRT_DIR" ]; then
  echo "ERROR: OPENWRT_DIR does not exist: $OPENWRT_DIR" >&2
  exit 1
fi

case "$DEVICE" in
  all)
    NEED_FULL=1
    NEED_FM350=1
    ;;
  cudy-tr3000-112m)
    NEED_FULL=0
    NEED_FM350=1
    ;;
  rax3000m-emmc|netcore-n60-pro-512m|clx-s20p)
    NEED_FULL=1
    NEED_FM350=0
    ;;
  *)
    echo "ERROR: unsupported device '$DEVICE'" >&2
    exit 1
    ;;
esac

clone_repo() {
  local url="$1"
  local branch="$2"
  local dest="$3"
  local pin_sha="${4:-}"

  if [ -n "$pin_sha" ]; then
    echo "    Cloning ${url} @ ${pin_sha:0:12} -> ${dest}"
    git init -q "$dest"
    git -C "$dest" remote add origin "$url"
    git -C "$dest" fetch --depth 1 origin "$pin_sha"
    git -C "$dest" checkout -q FETCH_HEAD
  else
    echo "    Cloning ${url} (${branch}) -> ${dest}"
    git clone --depth=1 -b "$branch" "$url" "$dest"
  fi
}

cd "$OPENWRT_DIR"

echo ">>> Updating upstream feeds..."
./scripts/feeds update -a

echo ">>> Cleaning conflicting feed packages and custom directory..."
rm -rf \
  feeds/luci/themes/luci-theme-vantage \
  feeds/luci/applications/luci-app-vantage \
  feeds/luci/applications/luci-app-vantage-aps \
  feeds/luci/applications/luci-app-vantage-traffic \
  feeds/luci/applications/luci-app-openclash \
  feeds/luci/applications/luci-app-honk \
  feeds/packages/net/honk \
  feeds/luci/applications/luci-app-fm350 \
  feeds/luci/applications/luci-app-bandix \
  feeds/packages/net/bandix \
  feeds/packages/net/openwrt-bandix \
  feeds/luci/applications/luci-app-lucky \
  feeds/packages/net/lucky \
  package/custom

echo ">>> Rebuilding feed indexes after conflict cleanup..."
./scripts/feeds update -i

mkdir -p package/custom

echo ">>> Cloning common custom packages (device=${DEVICE})..."
clone_repo "https://github.com/anothaDev/luci-theme-vantage.git" "main" \
  "package/custom/luci-theme-vantage" "${VANTAGE_SHA:-}"
clone_repo "https://github.com/kenzok8/openwrt-honk.git" "main" \
  "package/custom/openwrt-honk" "${HONK_SHA:-}"

if [ "$NEED_FULL" -eq 1 ]; then
  echo ">>> Cloning full-feature packages (OpenClash, Bandix, Lucky)..."
  OPENCLASH_TMP="$(mktemp -d)"
  trap 'rm -rf "$OPENCLASH_TMP"' EXIT
  clone_repo "https://github.com/vernesong/OpenClash.git" "dev" \
    "$OPENCLASH_TMP" "${OPENCLASH_SHA:-}"
  cp -a "$OPENCLASH_TMP/luci-app-openclash" package/custom/luci-app-openclash

  clone_repo "https://github.com/timsaya/openwrt-bandix.git" "main" \
    "package/custom/openwrt-bandix" "${BANDIX_SHA:-}"
  clone_repo "https://github.com/timsaya/luci-app-bandix.git" "main" \
    "package/custom/luci-app-bandix" "${LUCI_BANDIX_SHA:-}"
  clone_repo "https://github.com/gdy666/luci-app-lucky.git" "main" \
    "package/custom/luci-app-lucky" "${LUCKY_SHA:-}"
else
  echo ">>> Skipping full-feature packages (OpenClash, Bandix, Lucky) for ${DEVICE}."
fi

if [ "$NEED_FM350" -eq 1 ]; then
  echo ">>> Cloning luci-app-fm350..."
  clone_repo "https://github.com/LianXia233/luci-app-fm350.git" "main" \
    "package/custom/luci-app-fm350" "${FM350_SHA:-}"
  # 移除非 OpenWrt 标准包目录，避免干扰包索引扫描
  rm -rf package/custom/luci-app-fm350/f22-atproxy
else
  echo ">>> Skipping luci-app-fm350 for ${DEVICE}."
fi

echo ">>> Installing feeds..."
./scripts/feeds install -a

echo ">>> Feeds and custom packages prepared successfully for ${DEVICE}."
