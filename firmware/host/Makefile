# Host build of the bridge core, for tests/test_c_core.py (ctypes).
#
#   make lib        build/libbridge_core.dylib (macOS) or .so (elsewhere)
#   make sanitize   build/bc_fuzz_san and build/bc_tick_san, with
#                   -fsanitize=address,undefined
#   make cross      build/bridge_core.m33.o: the core alone for the RP2350's
#                   Cortex-M33 with arm-none-eabi-gcc, soft float, so a float
#                   operation or an allocator shows as an undefined symbol;
#                   its call graph and stack frames go to build/bridge_core.m33.ci
#   make clean
#
# The core is C11 and must build warning-free under the flags below; the
# target firmware (firmware/target/) compiles the same bridge_core.c.

CC      ?= cc
CROSS_CC ?= arm-none-eabi-gcc
CORE    := ../core
BUILD   := build
SRC     := $(CORE)/bridge_core.c
HDR     := $(CORE)/bridge_core.h

WARN    := -Wall -Wextra -Werror -pedantic -Wvla -Wshadow -Wconversion \
           -Wsign-conversion -Wstrict-prototypes -Wmissing-prototypes
CFLAGS  := -std=c11 $(WARN) -O2 -I$(CORE)
SANFLAGS := -std=c11 $(WARN) -O1 -g -fno-omit-frame-pointer \
            -fsanitize=address,undefined -fno-sanitize-recover=all -I$(CORE)

ifeq ($(shell uname -s),Darwin)
  SO      := dylib
  SOFLAGS := -dynamiclib
else
  SO      := so
  SOFLAGS := -shared
endif

LIB := $(BUILD)/libbridge_core.$(SO)

.PHONY: lib sanitize cross clean
lib: $(LIB) $(BUILD)/bridge_core.o

sanitize: $(BUILD)/bc_fuzz_san $(BUILD)/bc_tick_san

$(BUILD):
	mkdir -p $(BUILD)

# The core alone, as the firmware will compile it: tests read its undefined
# symbols to show it calls no allocator and no libc beyond mem*.
$(BUILD)/bridge_core.o: $(SRC) $(HDR) Makefile | $(BUILD)
	$(CC) $(CFLAGS) -c -o $@ $(SRC)

$(BUILD)/bridge_core.m33.o: $(SRC) $(HDR) Makefile | $(BUILD)
	$(CROSS_CC) -mcpu=cortex-m33 -mthumb -mfloat-abi=soft -ffreestanding \
	  -std=c11 $(WARN) -Os -I$(CORE) -fcallgraph-info=su -c -o $@ $(SRC)

cross: $(BUILD)/bridge_core.m33.o

$(LIB): $(SRC) $(HDR) Makefile bc_host.c | $(BUILD)
	$(CC) $(CFLAGS) -fPIC $(SOFLAGS) -o $@ $(SRC) bc_host.c

$(BUILD)/bc_fuzz_san: $(SRC) $(HDR) Makefile bc_fuzz.c | $(BUILD)
	$(CC) $(SANFLAGS) -o $@ $(SRC) bc_fuzz.c

$(BUILD)/bc_tick_san: $(SRC) $(HDR) Makefile bc_tickrun.c | $(BUILD)
	$(CC) $(SANFLAGS) -o $@ $(SRC) bc_tickrun.c

clean:
	rm -rf $(BUILD)
