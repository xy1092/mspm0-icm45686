#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/env.sh"

status=0

check_file() {
  local path="$1"
  local label="$2"
  if [[ -n "$path" && -e "$path" ]]; then
    printf '[OK]   %s: %s\n' "$label" "$path"
  else
    printf '[MISS] %s\n' "$label"
    status=1
  fi
}

check_executable() {
  local path="$1"
  local label="$2"
  if [[ -n "$path" && -x "$path" ]]; then
    printf '[OK]   %s: %s\n' "$label" "$path"
  else
    printf '[MISS] %s\n' "$label"
    status=1
  fi
}

echo "[tools]"
check_executable "$CMAKE_BIN" "cmake"
check_executable "$NINJA_BIN" "ninja"
check_executable "$ARM_GCC_BIN" "arm-none-eabi-gcc"
check_executable "$ARM_GDB_BIN" "arm-none-eabi-gdb"
check_executable "$ARM_OBJCOPY_BIN" "arm-none-eabi-objcopy"
check_executable "$ARM_SIZE_BIN" "arm-none-eabi-size"
check_executable "${SYSCFG_CLI:-}" "SysConfig CLI"
check_executable "$JLINK_EXE" "JLinkExe"
check_executable "$JLINK_GDB_SERVER" "JLinkGDBServerCLExe"

echo
echo "[sdk]"
if [[ -n "${MSPM0_SDK_ROOT:-}" ]]; then
  check_file "$MSPM0_SDK_ROOT/.metadata/product.json" "MSPM0 SDK product.json"
  check_file "$MSPM0_SDK_ROOT/source/ti/driverlib/dl_common.h" "MSPM0 DriverLib headers"
else
  echo "[MISS] MSPM0 SDK root. Set MSPM0_SDK_ROOT."
  status=1
fi

echo
echo "[project]"
check_file "$PROJECT_DIR/CMakeLists.txt" "root CMakeLists.txt"
check_file "$EXAMPLE_DIR/CMakeLists.txt" "test CMakeLists.txt"
check_file "$SYSCFG_SCRIPT" "SysConfig script"
check_file "$CMAKE_TOOLCHAIN_FILE" "CMake toolchain"
check_file "$MSPM0_SVD_FILE" "MSPM0G350X SVD"
if [[ -f "$ELF_FILE" || -f "$BIN_FILE" || -f "$HEX_FILE" ]]; then
  echo "[OK]   build outputs exist in $BUILD_DIR"
else
  echo "[INFO] build outputs not found yet"
fi

echo
echo "[probe]"
ls -l /dev/ttyACM* /dev/ttyUSB* 2>/dev/null || echo "No ttyACM/ttyUSB device found"
lsusb 2>/dev/null | grep -Ei 'segger|j-link|texas instruments|xds110|mspm0|ti ' || echo "No common debug probe detected by lsusb"

exit "$status"
