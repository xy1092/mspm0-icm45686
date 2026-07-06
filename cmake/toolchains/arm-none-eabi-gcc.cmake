set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR arm)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)

find_program(ARM_NONE_EABI_GCC arm-none-eabi-gcc REQUIRED)
find_program(ARM_NONE_EABI_GXX arm-none-eabi-g++ REQUIRED)
find_program(ARM_NONE_EABI_AS arm-none-eabi-gcc REQUIRED)
find_program(ARM_NONE_EABI_OBJCOPY arm-none-eabi-objcopy REQUIRED)
find_program(ARM_NONE_EABI_SIZE arm-none-eabi-size REQUIRED)

set(CMAKE_C_COMPILER "${ARM_NONE_EABI_GCC}")
set(CMAKE_CXX_COMPILER "${ARM_NONE_EABI_GXX}")
set(CMAKE_ASM_COMPILER "${ARM_NONE_EABI_AS}")
set(CMAKE_OBJCOPY "${ARM_NONE_EABI_OBJCOPY}" CACHE FILEPATH "objcopy tool")
set(CMAKE_SIZE "${ARM_NONE_EABI_SIZE}" CACHE FILEPATH "size tool")

if(DEFINED ENV{MSPM0_SDK_ROOT} AND NOT "$ENV{MSPM0_SDK_ROOT}" STREQUAL "")
  set(MSPM0_SDK_ROOT "$ENV{MSPM0_SDK_ROOT}" CACHE PATH "Path to the MSPM0 SDK root")
else()
  set(MSPM0_SDK_ROOT "" CACHE PATH "Path to the MSPM0 SDK root")
endif()

if(NOT MSPM0_SDK_ROOT)
  foreach(candidate IN ITEMS
    "$ENV{HOME}/ti/mspm0_sdk_2_10_00_04/mspm0_sdk_2_10_00_04"
    "$ENV{HOME}/ti/mspm0_sdk_2_10_00_04"
    "$ENV{HOME}/ti/mspm0_sdk_2_07_00_05/mspm0_sdk_2_07_00_05"
    "$ENV{HOME}/ti/mspm0_sdk_2_07_00_05"
    "$ENV{HOME}/ti/mspm0_sdk"
    "/opt/ti/mspm0_sdk"
  )
    if(EXISTS "${candidate}/.metadata/product.json")
      set(MSPM0_SDK_ROOT "${candidate}" CACHE PATH "Path to the MSPM0 SDK root" FORCE)
      break()
    endif()
  endforeach()
endif()

if(NOT MSPM0_SDK_ROOT OR NOT EXISTS "${MSPM0_SDK_ROOT}/.metadata/product.json")
  message(FATAL_ERROR "MSPM0 SDK not found. Install TI MSPM0 SDK and set MSPM0_SDK_ROOT.")
endif()
