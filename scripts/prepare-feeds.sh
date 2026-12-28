#!/usr/bin/env bash
set -euo pipefail

OPENWRT_DIR="${1:-$(pwd)}"

if [ ! -d "$OPENWRT_DIR" ]; then
  echo "ERROR: OPENWRT_DIR does not exist: $OPENWRT_DIR" >&2
  exit 1
fi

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

mkdir -p package/custom

echo ">>> Cloning anothaDev/luci-theme-vantage..."
git clone --depth=1 -b main https://github.com/anothaDev/luci-theme-vantage.git package/custom/luci-theme-vantage

echo ">>> Cloning kenzok8/openwrt-honk (honk + luci-app-honk with Doona)..."
git clone --depth=1 -b main https://github.com/kenzok8/openwrt-honk.git package/custom/openwrt-honk

echo ">>> Cloning vernesong/OpenClash (dev branch)..."
OPENCLASH_TMP="$(mktemp -d)"
trap 'rm -rf "$OPENCLASH_TMP"' EXIT
git clone --depth=1 -b dev https://github.com/vernesong/OpenClash.git "$OPENCLASH_TMP"
cp -a "$OPENCLASH_TMP/luci-app-openclash" package/custom/luci-app-openclash

echo ">>> Cloning Bandix, Lucky, and FM350..."
git clone --depth=1 -b main https://github.com/timsaya/openwrt-bandix.git package/custom/openwrt-bandix
git clone --depth=1 -b main https://github.com/timsaya/luci-app-bandix.git package/custom/luci-app-bandix
git clone --depth=1 -b main https://github.com/gdy666/luci-app-lucky.git package/custom/luci-app-lucky
git clone --depth=1 -b main https://github.com/LianXia233/luci-app-fm350.git package/custom/luci-app-fm350
rm -rf package/custom/luci-app-fm350/f22-atproxy

echo ">>> Installing feeds..."
./scripts/feeds install -a

echo ">>> Feeds and custom packages prepared successfully."
