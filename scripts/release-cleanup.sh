#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 1 ] || [ -z "${1:-}" ]; then
  echo "Usage: $0 <device_prefix> [keep_count]" >&2
  exit 1
fi

DEVICE_PREFIX="$1"
KEEP_COUNT="${2:-5}"

if ! [[ "$KEEP_COUNT" =~ ^[0-9]+$ ]] || [ "$KEEP_COUNT" -lt 1 ]; then
  echo "ERROR: keep_count must be a positive integer, got: $KEEP_COUNT" >&2
  exit 1
fi

if [ -z "${GITHUB_REPOSITORY:-}" ]; then
  echo "ERROR: GITHUB_REPOSITORY is not set" >&2
  exit 1
fi

RELEASES_JSON="$(gh release list --repo "$GITHUB_REPOSITORY" --limit 200 --json tagName,createdAt,isDraft)"

TAGS_TO_DELETE="$(printf '%s\n' "$RELEASES_JSON" | DEVICE_PREFIX="$DEVICE_PREFIX" KEEP_COUNT="$KEEP_COUNT" python3 -c '
import json
import os
import re
import sys

releases = json.load(sys.stdin)
device = os.environ["DEVICE_PREFIX"]
keep = int(os.environ["KEEP_COUNT"])
pattern = re.compile(rf"^{re.escape(device)}-\d{{8}}-\d{{4}}(?:\d{{2}})?$")

matched = [
    r for r in releases
    if not r.get("isDraft", False) and pattern.match(r.get("tagName", ""))
]
matched.sort(key=lambda r: r.get("createdAt", ""), reverse=True)

for item in matched[keep:]:
    print(item["tagName"])
')"

if [ -z "$TAGS_TO_DELETE" ]; then
  echo "No old releases to delete for device '${DEVICE_PREFIX}' (keep=${KEEP_COUNT})."
  exit 0
fi

while IFS= read -r tag; do
  [ -n "$tag" ] || continue
  echo "Deleting old release and tag: $tag"
  if ! gh release delete "$tag" --repo "$GITHUB_REPOSITORY" --cleanup-tag --yes; then
    echo "WARNING: failed to delete old release '$tag', continuing..." >&2
  fi
done <<< "$TAGS_TO_DELETE"
