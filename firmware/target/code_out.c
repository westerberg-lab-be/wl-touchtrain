/*
 * code_out -- load and drive code_out.pio. See code_out.h and code_out.pio.
 *
 * Built by Task 6's CMake project (pico-sdk 2.x); not built by Task 7.
 */
#include "code_out.h"

#include "hardware/clocks.h"
#include "pico/assert.h"

#include "code_out.pio.h"

static PIO code_out_pio;
static uint code_out_sm;

void code_out_init(PIO pio, uint sm, uint base_pin) {
    /* pio_sm_set_pins_with_mask takes a 32-bit mask: pins >= 32 need the 64-bit form. */
    hard_assert(base_pin + CODE_OUT_PIN_COUNT <= 32u);
    const uint32_t mask = ((1u << CODE_OUT_PIN_COUNT) - 1u) << base_pin;

    int offset = pio_add_program(pio, &code_out_program);
    hard_assert(offset >= 0);

    /* The wrap and the side-set (1 bit, not optional, levels) come from the .pio. */
    pio_sm_config c = code_out_program_get_default_config((uint)offset);
    sm_config_set_out_pins(&c, base_pin, 16);
    sm_config_set_sideset_pins(&c, base_pin + 16u);
    /* Shift right, autopull off: `out pins, 16` takes the word's low 16 bits. */
    sm_config_set_out_shift(&c, true, false, 32);
    /* No RX use, so the TX FIFO takes all 8 entries. */
    sm_config_set_fifo_join(&c, PIO_FIFO_JOIN_TX);
    /* 75.0 at the default 150 MHz clk_sys; the program's delays assume 0.5 us a cycle. */
    sm_config_set_clkdiv(&c, (float)clock_get_hz(clk_sys) / (float)CODE_OUT_PIO_HZ);

    /* Low before they become outputs, so enabling the pins cannot raise a strobe. */
    pio_sm_set_pins_with_mask(pio, sm, 0u, mask);
    int rc = pio_sm_set_consecutive_pindirs(pio, sm, base_pin, CODE_OUT_PIN_COUNT, true);
    hard_assert(rc == PICO_OK);
    for (uint i = 0; i < CODE_OUT_PIN_COUNT; i++) {
        pio_gpio_init(pio, base_pin + i);
    }

    rc = pio_sm_init(pio, sm, (uint)offset, &c);
    hard_assert(rc == PICO_OK);
    code_out_pio = pio;
    code_out_sm = sm;
    pio_sm_set_enabled(pio, sm, true);
}

bool code_out_try_put(uint16_t word) {
    if (code_out_pio == NULL) {
        return false;
    }
    if (!pio_sm_is_tx_fifo_empty(code_out_pio, code_out_sm)) {
        return false;
    }
    pio_sm_put(code_out_pio, code_out_sm, (uint32_t)word);
    return true;
}
