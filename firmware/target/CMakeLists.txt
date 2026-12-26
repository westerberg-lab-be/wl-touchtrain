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

project(xarcade_bridge C CXX ASM)
set(CMAKE_C_STANDARD 11)

pico_sdk_init()

set(CORE_DIR ${CMAKE_CURRENT_LIST_DIR}/../core)

add_executable(xarcade_bridge)

pico_generate_pio_header(xarcade_bridge ${CMAKE_CURRENT_LIST_DIR}/code_out.pio)

target_include_directories(xarcade_bridge PRIVATE
    ${CMAKE_CURRENT_LIST_DIR}
    ${CORE_DIR}
)

# The core's own warning set (firmware/host/Makefile) holds for every file in
# this project, and only for them: the SDK's sources do not build under it.
# -Wconversion stays off because the SDK's inline headers do not build under it.
set(TT_SOURCES
    main.c dose.c light.c adc.c usb.c code_out.c
    plat_rx.c plat_tx.c plat_adc.c plat_light.c plat_vbus.c plat_port.c
    ${CORE_DIR}/bridge_core.c
)
target_sources(xarcade_bridge PRIVATE ${TT_SOURCES})
set_source_files_properties(${TT_SOURCES} PROPERTIES COMPILE_OPTIONS
    "-Wall;-Wextra;-Werror;-Wvla;-Wshadow;-Wstrict-prototypes;-Wmissing-prototypes"
)

# The firmware's number, reported as HelloAck.fw. wl-xcon keeps its weighing of the doses under it (interface note §4), so it belongs to
# the code: raise it here when tests/test_protocol_4.py asks for it. It can't be set for one build. 0 stays the host build's and the oracle's
# (bridge_core.h, policy.py), and that of the builds that hang.
get_property(TT_FW_WAS_SET CACHE BC_FW_VERSION PROPERTY TYPE SET)
if (TT_FW_WAS_SET)
    message(FATAL_ERROR "BC_FW_VERSION can't be set for a build. It came from -D or from an old build folder: run this again with -U BC_FW_VERSION")
endif ()
set(BC_FW_VERSION 1)

# For the bench's watchdog step only (hang.h, docs/bench-day.md step 11): what stops at the first dose pulse.
set(TT_HANG "" CACHE STRING "empty; or loop, tick_hangs or tick_stops, for the watchdog step: never for a kiosk")
set(TT_HANGS loop tick_hangs tick_stops)
if (TT_HANG STREQUAL "")
    set(TT_FW ${BC_FW_VERSION})
else ()
    set(TT_FW 0)
    list(FIND TT_HANGS "${TT_HANG}" TT_HANG_AT)
    if (TT_HANG_AT EQUAL -1)
        message(FATAL_ERROR "TT_HANG is empty, loop, tick_hangs or tick_stops, not '${TT_HANG}'")
    endif ()
    math(EXPR TT_HANG_AT "${TT_HANG_AT} + 1")
    target_compile_definitions(xarcade_bridge PRIVATE TT_HANG=${TT_HANG_AT})
    set_target_properties(xarcade_bridge PROPERTIES OUTPUT_NAME xarcade_bridge_HANGS_${TT_HANG})
endif ()

# A Debug build keeps the worst-case tick duration in tt_tick_max_us
# (firmware/README.md, bench day). Release builds leave it out.
target_compile_definitions(xarcade_bridge PRIVATE
    BC_FW_VERSION=${TT_FW}u
    $<$<CONFIG:Debug>:TT_TICK_TIMING=1>
)

target_link_libraries(xarcade_bridge
    pico_stdlib
    pico_rand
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
pico_enable_stdio_uart(xarcade_bridge 0)
pico_enable_stdio_usb(xarcade_bridge 0)

pico_add_extra_outputs(xarcade_bridge)
