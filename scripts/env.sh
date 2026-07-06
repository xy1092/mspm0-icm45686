#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EXAMPLE_DIR="$PROJECT_DIR/examples/mspm0g3507_i2c1_pa10_pa11"

export PROJECT_DIR
export EXAMPLE_DIR
export MSPM0_TARGET_NAME="${MSPM0_TARGET_NAME:-icm45686_test}"
export BUILD_DIR="${BUILD_DIR:-$EXAMPLE_DIR/build-vscode}"
export ELF_FILE="${ELF_FILE:-$BUILD_DIR/$MSPM0_TARGET_NAME.out}"
export BIN_FILE="${BIN_FILE:-$BUILD_DIR/$MSPM0_TARGET_NAME.bin}"
export HEX_FILE="${HEX_FILE:-$BUILD_DIR/$MSPM0_TARGET_NAME.hex}"
export CMAKE_TOOLCHAIN_FILE="${CMAKE_TOOLCHAIN_FILE:-$PROJECT_DIR/cmake/toolchains/arm-none-eabi-gcc.cmake}"
export SYSCFG_SCRIPT="${SYSCFG_SCRIPT:-$EXAMPLE_DIR/test_icm45686.syscfg}"

export CMAKE_BIN="${CMAKE_BIN:-$(command -v cmake || true)}"
export NINJA_BIN="${NINJA_BIN:-$(command -v ninja || true)}"
export ARM_GCC_BIN="${ARM_GCC_BIN:-$(command -v arm-none-eabi-gcc || true)}"
export ARM_GDB_BIN="${ARM_GDB_BIN:-$(command -v arm-none-eabi-gdb || true)}"
export ARM_OBJCOPY_BIN="${ARM_OBJCOPY_BIN:-$(command -v arm-none-eabi-objcopy || true)}"
export ARM_SIZE_BIN="${ARM_SIZE_BIN:-$(command -v arm-none-eabi-size || true)}"
export JLINK_EXE="${JLINK_EXE:-$(command -v JLinkExe || true)}"
export JLINK_GDB_SERVER="${JLINK_GDB_SERVER:-$(command -v JLinkGDBServerCLExe || true)}"

if [[ -z "${MSPM0_SDK_ROOT:-}" ]]; then
  for sdk_dir in \
    "$HOME/ti/mspm0_sdk_2_10_00_04/mspm0_sdk_2_10_00_04" \
    "$HOME/ti/mspm0_sdk_2_10_00_04" \
    "$HOME/ti/mspm0_sdk_2_07_00_05/mspm0_sdk_2_07_00_05" \
    "$HOME/ti/mspm0_sdk_2_07_00_05" \
    "$HOME/ti/mspm0_sdk" \
    "/opt/ti/mspm0_sdk"
  do
    if [[ -f "$sdk_dir/.metadata/product.json" ]]; then
      export MSPM0_SDK_ROOT="$sdk_dir"
      break
    fi
  done
fi

if [[ -z "${SYSCFG_CLI:-}" ]]; then
  for syscfg_cli in \
    "$HOME/ti/ccs2050/ccs/utils/sysconfig_1.27.0/sysconfig_cli.sh" \
    "$HOME"/ti/ccs*/ccs/utils/sysconfig_*/sysconfig_cli.sh \
    "$HOME"/ti/sysconfig_*/sysconfig_cli.sh \
    "/opt/ti/sysconfig/sysconfig_cli.sh"
  do
    if [[ -x "$syscfg_cli" ]]; then
      export SYSCFG_CLI="$syscfg_cli"
      break
    fi
  done
fi

if [[ -z "${JLINK_EXE:-}" ]]; then
  for jlink_dir in \
    "$HOME/Downloads/JLink_Linux_V938_x86_64" \
    "$HOME/下载/JLink_Linux_V938_x86_64" \
    "$HOME/JLink_Linux_V938_x86_64" \
    "/opt/SEGGER/JLink"
  do
    if [[ -x "$jlink_dir/JLinkExe" ]]; then
      export JLINK_EXE="$jlink_dir/JLinkExe"
      break
    fi
  done
fi

if [[ -z "${JLINK_GDB_SERVER:-}" && -n "${JLINK_EXE:-}" ]]; then
  jlink_dir="$(cd "$(dirname "$JLINK_EXE")" && pwd)"
  for gdb_server in \
    "$jlink_dir/JLinkGDBServerCLExe" \
    "$jlink_dir/JLinkGDBServerExe" \
    "$jlink_dir/JLinkGDBServer"
  do
    if [[ -x "$gdb_server" ]]; then
      export JLINK_GDB_SERVER="$gdb_server"
      break
    fi
  done
fi

export JLINK_DEVICE="${JLINK_DEVICE:-MSPM0G3507}"
export JLINK_SPEED_KHZ="${JLINK_SPEED_KHZ:-1000}"
export JLINK_IF="${JLINK_IF:-SWD}"
export JLINK_FLASH_ADDR="${JLINK_FLASH_ADDR:-0x00000000}"
export MSPM0_SVD_FILE="${MSPM0_SVD_FILE:-$HOME/.vscode/extensions/ti-development-tools.cortex-debug-dp-mspm0-1.0.2/data/MSPM0G350X.svd}"
