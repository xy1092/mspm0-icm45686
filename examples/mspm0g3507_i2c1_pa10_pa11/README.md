# MSPM0G3507 ICM45686 I2C1 Test

This example tests ICM45686 on MSPM0G3507 with the wiring below.

| ICM45686 | Connect to MSPM0G3507 |
| --- | --- |
| VCC | 3V3 |
| GND | GND |
| AD0/MISO | GND |
| SDA/MOSI | PA10 / A10, I2C1-SDA |
| SCL/SCLK | PA11 / A11, I2C1-SCL |
| CS | 3V3 |
| INT1 | optional PA13 / A13 GPIO input |

AD0 tied to GND selects I2C address `0x68`. CS tied to 3V3 selects I2C mode.

Debug UART is optional:

| Signal | Pin |
| --- | --- |
| UART1 TX | PA8 |
| UART1 RX | PA9 |
| Baud | 115200 |

If UART is not connected, inspect `g_icm45686_test` in the debugger.

## Build

Generate SysConfig output first:

```bash
SYSCFG=/home/xy/ti/ccs2050/ccs/utils/sysconfig_1.27.0/sysconfig_cli.sh
SDK=/home/xy/ti/mspm0_sdk_2_10_00_04/mspm0_sdk_2_10_00_04

$SYSCFG --product "$SDK/.metadata/product.json" \
  --compiler gcc \
  --script test_icm45686.syscfg \
  --output .
```

Build with CMake:

```bash
cmake -S . -B build -G Ninja \
  -DCMAKE_C_COMPILER=arm-none-eabi-gcc \
  -DCMAKE_ASM_COMPILER=arm-none-eabi-gcc \
  -DMSPM0_SDK_ROOT="$SDK"
cmake --build build
```

Outputs:

```text
build/icm45686_test.out
build/icm45686_test.hex
build/icm45686_test.bin
```

Expected first UART lines:

```text
ICM45686 MSPM0G3507 I2C1 PA10/PA11 test
WHO_AM_I=0xE9 expected=0xE9 status=0
ICM45686 init OK
```

