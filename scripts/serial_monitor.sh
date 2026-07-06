#!/usr/bin/env bash
set -euo pipefail

DEV="${1:-/dev/ttyACM0}"
BAUD="${2:-115200}"

if [[ ! -e "$DEV" ]]; then
  echo "Serial device does not exist: $DEV"
  exit 1
fi

if command -v picocom >/dev/null 2>&1; then
  exec picocom -b "$BAUD" "$DEV"
fi

if command -v minicom >/dev/null 2>&1; then
  exec minicom -D "$DEV" -b "$BAUD"
fi

echo "Install picocom or minicom to use the serial monitor task."
exit 2
