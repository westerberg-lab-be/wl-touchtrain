# The touch-timing rig's firmware (../README.md says how to build and load it).
cmake_minimum_required(VERSION 3.13)
set(PICO_BOARD pico2)
include($ENV{PICO_SDK_PATH}/external/pico_sdk_import.cmake)
project(phase0_rig C CXX ASM)
set(CMAKE_C_STANDARD 11)
pico_sdk_init()

add_executable(phase0_rig main.c tap.c)
set_source_files_properties(main.c tap.c PROPERTIES COMPILE_OPTIONS "-Wall;-Wextra;-Werror;-Wshadow")
target_link_libraries(phase0_rig pico_stdlib hardware_adc hardware_watchdog)
pico_enable_stdio_uart(phase0_rig 0)
pico_enable_stdio_usb(phase0_rig 1)
pico_add_extra_outputs(phase0_rig)
