cmake_minimum_required(VERSION 3.20)

set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)

project(icm45686_mspm0g3507_test LANGUAGES C ASM)

set(CMAKE_EXECUTABLE_SUFFIX ".out")

if(DEFINED ENV{MSPM0_SDK_ROOT} AND NOT "$ENV{MSPM0_SDK_ROOT}" STREQUAL "")
  set(MSPM0_SDK_ROOT "$ENV{MSPM0_SDK_ROOT}" CACHE PATH "Path to MSPM0 SDK")
else()
  set(MSPM0_SDK_ROOT "$ENV{HOME}/ti/mspm0_sdk_2_10_00_04/mspm0_sdk_2_10_00_04" CACHE PATH "Path to MSPM0 SDK")
endif()

if(NOT EXISTS "${MSPM0_SDK_ROOT}/.metadata/product.json")
  message(FATAL_ERROR "Set MSPM0_SDK_ROOT to your MSPM0 SDK directory")
endif()

set(REPO_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../..")
set(SYSCFG_GENERATED_C "${CMAKE_CURRENT_SOURCE_DIR}/ti_msp_dl_config.c")
set(MSPM0_LINKER_SCRIPT "${CMAKE_CURRENT_SOURCE_DIR}/device_linker.lds")
set(MSPM0_STARTUP_FILE
  "${MSPM0_SDK_ROOT}/source/ti/devices/msp/m0p/startup_system_files/gcc/startup_mspm0g350x_gcc.c")
set(MSPM0_DRIVERLIB_A
  "${MSPM0_SDK_ROOT}/source/ti/driverlib/lib/gcc/m0p/mspm0g1x0x_g3x0x/driverlib.a")

foreach(required IN ITEMS
  "${SYSCFG_GENERATED_C}"
  "${MSPM0_LINKER_SCRIPT}"
  "${MSPM0_STARTUP_FILE}"
  "${MSPM0_DRIVERLIB_A}"
)
  if(NOT EXISTS "${required}")
    message(FATAL_ERROR "Missing required file: ${required}")
  endif()
endforeach()

if(NOT TARGET mspm0_icm45686)
  add_subdirectory("${REPO_ROOT}" "${CMAKE_BINARY_DIR}/mspm0_icm45686")
endif()
target_include_directories(mspm0_icm45686 PUBLIC
  "${MSPM0_SDK_ROOT}/source"
  "${MSPM0_SDK_ROOT}/source/third_party/CMSIS/Core/Include"
)
target_compile_definitions(mspm0_icm45686 PUBLIC
  __MSPM0G3507__
)
target_compile_options(mspm0_icm45686 PRIVATE
  -mcpu=cortex-m0plus
  -mthumb
  -ffunction-sections
  -fdata-sections
  -fno-common
  -Wall
  -Wextra
  -Wno-unused-parameter
  -Og
  -g2
  -gdwarf-4
)

add_executable(icm45686_test
  main.c
  ${SYSCFG_GENERATED_C}
  ${MSPM0_STARTUP_FILE}
)

set_target_properties(icm45686_test PROPERTIES
  RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}"
)

target_include_directories(icm45686_test PRIVATE
  "${CMAKE_CURRENT_SOURCE_DIR}"
  "${REPO_ROOT}/include"
  "${MSPM0_SDK_ROOT}/source"
  "${MSPM0_SDK_ROOT}/source/third_party/CMSIS/Core/Include"
)

target_compile_definitions(icm45686_test PRIVATE
  __MSPM0G3507__
)

target_compile_options(icm45686_test PRIVATE
  -mcpu=cortex-m0plus
  -mthumb
  -ffunction-sections
  -fdata-sections
  -fno-common
  -Wall
  -Wextra
  -Wno-unused-parameter
  -Og
  -g2
  -gdwarf-4
)

target_link_options(icm45686_test PRIVATE
  -mcpu=cortex-m0plus
  -mthumb
  -nostartfiles
  -T${MSPM0_LINKER_SCRIPT}
  -Wl,-e,Reset_Handler
  -Wl,--gc-sections
  -Wl,-Map=${CMAKE_BINARY_DIR}/icm45686_test.map
  --specs=nano.specs
  --specs=nosys.specs
)

target_link_libraries(icm45686_test PRIVATE
  mspm0_icm45686
  "${MSPM0_DRIVERLIB_A}"
  m
)

find_program(ARM_SIZE arm-none-eabi-size REQUIRED)
find_program(ARM_OBJCOPY arm-none-eabi-objcopy REQUIRED)

add_custom_command(TARGET icm45686_test POST_BUILD
  COMMAND "${ARM_SIZE}" "$<TARGET_FILE:icm45686_test>"
  COMMAND "${ARM_OBJCOPY}" -O ihex "$<TARGET_FILE:icm45686_test>" "${CMAKE_BINARY_DIR}/icm45686_test.hex"
  COMMAND "${ARM_OBJCOPY}" -O binary "$<TARGET_FILE:icm45686_test>" "${CMAKE_BINARY_DIR}/icm45686_test.bin"
  VERBATIM
)
