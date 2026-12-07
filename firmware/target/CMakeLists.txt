# The bridge firmware for the RP2350B on the Pimoroni PGA2350 (plan Task 6).
#
#   cmake -S firmware/target -B firmware/target/build -G Ninja -DPICO_BOARD=pimoroni_pga2350
#   cmake --build firmware/target/build
#
# PICO_SDK_PATH must name a pico-sdk 2.x checkout (2.3.1 here). The policy is
# firmware/core/bridge_core.c, compiled unchanged; everything in this
# directory is platform. See firmware/README.md.

cmake_minimum_required(VERSION 3.13)

if (NOT DEFINED PICO_BOARD)
    set(PICO_BOARD pimoroni_pga2350)
endif ()

include($ENV{PICO_SDK_PATH}/external/pico_sdk_import.cmake)

project(touchtrain_bridge C CXX ASM)
set(CMAKE_C_STANDARD 11)

pico_sdk_init()

set(CORE_DIR ${CMAKE_CURRENT_LIST_DIR}/../core)

add_executable(touchtrain_bridge)

pico_generate_pio_header(touchtrain_bridge ${CMAKE_CURRENT_LIST_DIR}/code_out.pio)

target_include_directories(touchtrain_bridge PRIVATE
    ${CMAKE_CURRENT_LIST_DIR}
    ${CORE_DIR}
)

# The core's own warning set (firmware/host/Makefile) holds for every file in
# this project, and only for them: the SDK's sources do not build under it.
# -Wconversion stays off because the SDK's inline headers do not build under it.
set(TT_SOURCES
    main.c dose.c light.c adc.c usb.c code_out.c
    plat_rx.c plat_tx.c plat_adc.c plat_light.c plat_vbus.c
    ${CORE_DIR}/bridge_core.c
)
target_sources(touchtrain_bridge PRIVATE ${TT_SOURCES})
set_source_files_properties(${TT_SOURCES} PROPERTIES COMPILE_OPTIONS
    "-Wall;-Wextra;-Werror;-Wvla;-Wshadow;-Wstrict-prototypes;-Wmissing-prototypes"
)

# The firmware's version number, reported as HelloAck.fw (interface note §1: logged,
# no protocol meaning). Set it per build with -DBC_FW_VERSION=<n>, a u32. The default,
# 1, is this firmware's first version; 0 stays the host build's and the oracle's
# (bridge_core.h, policy.py), so a default build never reports what the fake bridge does.
set(BC_FW_VERSION 1 CACHE STRING "HelloAck.fw: the firmware's version number, a u32")
# No leading zero: C would read 010u as octal.
if (NOT BC_FW_VERSION MATCHES "^(0|[1-9][0-9]*)$" OR BC_FW_VERSION GREATER 4294967295)
    message(FATAL_ERROR "BC_FW_VERSION must be a decimal u32, not '${BC_FW_VERSION}'")
endif ()

# A Debug build keeps the worst-case tick duration in tt_tick_max_us
# (firmware/README.md, bench day). Release builds leave it out.
target_compile_definitions(touchtrain_bridge PRIVATE
    BC_FW_VERSION=${BC_FW_VERSION}u
    $<$<CONFIG:Debug>:TT_TICK_TIMING=1>
)

target_link_libraries(touchtrain_bridge
    pico_stdlib
    pico_unique_id
    hardware_pio
    hardware_spi
    hardware_pwm
    hardware_watchdog
    hardware_timer
    tinyusb_device
)

# No SDK stdio: GPIO0 and 1, the board's default UART pins, are CODE0 and
# CODE1, and the CDC port carries only the bridge protocol.
pico_enable_stdio_uart(touchtrain_bridge 0)
pico_enable_stdio_usb(touchtrain_bridge 0)

pico_add_extra_outputs(touchtrain_bridge)
