cmake_minimum_required(VERSION 3.20)

project(mspm0_icm45686 LANGUAGES C)

add_library(mspm0_icm45686 STATIC
  src/icm45686_mspm0.c
  third_party/tdk_icm45686/src/imu/inv_imu_driver.c
  third_party/tdk_icm45686/src/imu/inv_imu_transport.c
)

target_include_directories(mspm0_icm45686 PUBLIC
  "${CMAKE_CURRENT_SOURCE_DIR}/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/third_party/tdk_icm45686/src"
)

target_link_libraries(mspm0_icm45686 PUBLIC m)

option(MSPM0_ICM45686_BUILD_MSPM0G3507_TEST
  "Build the MSPM0G3507 ICM45686 SPI1 PB7/PB8/PB9/PB6 test firmware"
  OFF)

if(MSPM0_ICM45686_BUILD_MSPM0G3507_TEST)
  enable_language(ASM)
  add_subdirectory(examples/mspm0g3507_i2c1_pa10_pa11)
endif()
