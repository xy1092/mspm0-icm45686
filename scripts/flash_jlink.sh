#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/env.sh"

image_file="${1:-$BIN_FILE}"

if [[ -z "${JLINK_EXE:-}" || ! -x "$JLINK_EXE" ]]; then
  echo "JLinkExe not found. Install SEGGER J-Link Software Pack or set JLINK_EXE."
  exit 2
fi

if [[ ! -f "$image_file" ]]; then
  echo "Firmware image not found: $image_file"
  echo "Build first, or pass a .bin/.hex/.out file path as the first argument."
  exit 2
fi

mkdir -p "$BUILD_DIR/tmp"
cmd_file="$(mktemp "$BUILD_DIR/tmp/jlink_cmd.XXXXXX")"
trap 'rm -f "$cmd_file"' EXIT

case "$image_file" in
  *.bin)
    load_cmd="loadfile $image_file, $JLINK_FLASH_ADDR"
    ;;
  *)
    load_cmd="loadfile $image_file"
    ;;
esac

cat >"$cmd_file" <<EOF
r
h
$load_cmd
r
g
q
EOF

exec "$JLINK_EXE" \
  -device "$JLINK_DEVICE" \
  -if "$JLINK_IF" \
  -speed "$JLINK_SPEED_KHZ" \
  -autoconnect 1 \
  -NoGui 1 \
  -CommandFile "$cmd_file"
