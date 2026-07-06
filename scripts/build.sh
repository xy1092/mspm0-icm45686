#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/env.sh"

configure_only=0
force_syscfg=0

for arg in "$@"; do
  case "$arg" in
    --configure-only)
      configure_only=1
      ;;
    --generate-syscfg)
      force_syscfg=1
      ;;
    *)
      echo "Unknown argument: $arg"
      exit 2
      ;;
  esac
done

need_tool() {
  local path="$1"
  local label="$2"
  if [[ -z "$path" || ! -x "$path" ]]; then
    echo "Missing tool: $label"
    exit 2
  fi
}

need_tool "$CMAKE_BIN" "cmake"
need_tool "$NINJA_BIN" "ninja"
need_tool "$ARM_GCC_BIN" "arm-none-eabi-gcc"
need_tool "$ARM_OBJCOPY_BIN" "arm-none-eabi-objcopy"
need_tool "$ARM_SIZE_BIN" "arm-none-eabi-size"

if [[ -z "${MSPM0_SDK_ROOT:-}" || ! -f "$MSPM0_SDK_ROOT/.metadata/product.json" ]]; then
  echo "MSPM0 SDK not found. Set MSPM0_SDK_ROOT to your MSPM0 SDK root."
  exit 2
fi

generate_syscfg_if_needed() {
  need_tool "${SYSCFG_CLI:-}" "SysConfig CLI"

  local needs_generate="$force_syscfg"
  local generated
  for generated in \
    "$EXAMPLE_DIR/ti_msp_dl_config.c" \
    "$EXAMPLE_DIR/ti_msp_dl_config.h" \
    "$EXAMPLE_DIR/device_linker.lds" \
    "$EXAMPLE_DIR/device.opt" \
    "$EXAMPLE_DIR/device.lds.genlibs" \
    "$EXAMPLE_DIR/Event.dot"
  do
    if [[ ! -f "$generated" || "$SYSCFG_SCRIPT" -nt "$generated" ]]; then
      needs_generate=1
      break
    fi
  done

  if [[ "$needs_generate" -eq 0 ]]; then
    echo "SysConfig outputs are up to date."
    return
  fi

  echo "Generating SysConfig outputs..."
  "$SYSCFG_CLI" \
    --product "$MSPM0_SDK_ROOT/.metadata/product.json" \
    --compiler gcc \
    --script "$SYSCFG_SCRIPT" \
    --output "$EXAMPLE_DIR"
}

mkdir -p "$BUILD_DIR/tmp"
export TMPDIR="${TMPDIR:-$BUILD_DIR/tmp}"

generate_syscfg_if_needed

"$CMAKE_BIN" \
  -S "$PROJECT_DIR" \
  -B "$BUILD_DIR" \
  -G Ninja \
  -DCMAKE_BUILD_TYPE=Debug \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
  -DCMAKE_TOOLCHAIN_FILE="$CMAKE_TOOLCHAIN_FILE" \
  -DMSPM0_SDK_ROOT="$MSPM0_SDK_ROOT" \
  -DMSPM0_ICM45686_BUILD_MSPM0G3507_TEST=ON

if [[ "$configure_only" -eq 1 ]]; then
  exit 0
fi

exec "$CMAKE_BIN" --build "$BUILD_DIR" --target "$MSPM0_TARGET_NAME"
