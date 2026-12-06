/*
 * dose -- drive DOSE_MCU and DOSE_OE, and hold both low from the first
 * instruction after any reset. See dose.h.
 *
 * RESET SAFETY. The carrier pulls DOSE_OE down (74AHCT1G126, OE active high,
 * ruling R19; part-selection §5), and every Bank 0 GPIO resets with its
 * output buffer high-impedance and its pull-down on (RP2350 datasheet §9.3).
 * A watchdog reset resets the RESETS block and so PADS_BANK0, which "returns
 * non-isolated pads to their reset state" (§9.7): a pulse HIGH at the reset
 * is cut there, by the pull-downs (note §4: that one dose is ambiguous). The
 * firmware then takes the two pins as outputs driven LOW before anything else
 * runs, so the hardware pull and the firmware agree:
 *
 *   - at PICO_RUNTIME_INIT_EARLIEST ("00001"), the first runtime step after
 *     crt0 copies .data, before the clocks, USB or main;
 *   - again right after the SDK's early resets ("00100"), which reset
 *     IO_BANK0 and PADS_BANK0 and so undo the first. Between the two the pads
 *     are in their reset state, pulled down.
 *
 * Each time: the output latch LOW first, then the output enable, then the
 * pad's function, and only then the pad's isolation (ISO) bit cleared, so at
 * no step can a pin go HIGH.
 *
 * THE ISOLATION LATCHES (§9.7). While the switched core power domain is
 * powered down, every pad holds "the output state [it] held immediately
 * before the power down", and the ISO bits come back set after power-up, so
 * that state holds until software clears them. Powered down with DOSE_MCU and
 * DOSE_OE HIGH, the line would stay HIGH. This firmware never enters a
 * core power-down or dormant state: it calls no sleep, dormant or POWMAN
 * function, and links none (tests/test_target_boundary.py). The ISO bits are
 * not reset by a watchdog or PADS block reset, only by POWMAN around a power
 * down, which is why the hooks clear them for these two pins themselves.
 */
#include "dose.h"

#include "hardware/address_mapped.h"
#include "hardware/gpio.h"
#include "hardware/resets.h"
#include "hardware/structs/io_bank0.h"
#include "hardware/structs/pads_bank0.h"
#include "hardware/structs/sio.h"
#include "pico/runtime_init.h"

#include "pins.h"

#define DOSE_MASK ((1u << PIN_DOSE_MCU) | (1u << PIN_DOSE_OE))

static void dose_pin_low(uint pin)
{
    io_bank0_hw->io[pin].ctrl = (uint32_t)GPIO_FUNC_SIO << IO_BANK0_GPIO0_CTRL_FUNCSEL_LSB;
    /* Pull-down on (it agrees with the board), input enabled, output not
     * disabled; then the isolation latch released, last. */
    hw_write_masked(&pads_bank0_hw->io[pin],
                    PADS_BANK0_GPIO0_PDE_BITS | PADS_BANK0_GPIO0_IE_BITS,
                    PADS_BANK0_GPIO0_PDE_BITS | PADS_BANK0_GPIO0_PUE_BITS |
                        PADS_BANK0_GPIO0_IE_BITS | PADS_BANK0_GPIO0_OD_BITS);
    hw_clear_bits(&pads_bank0_hw->io[pin], PADS_BANK0_GPIO0_ISO_BITS);
}

static void dose_hold_low(void)
{
    sio_hw->gpio_clr = DOSE_MASK;
    sio_hw->gpio_oe_set = DOSE_MASK;
    dose_pin_low(PIN_DOSE_OE);
    dose_pin_low(PIN_DOSE_MCU);
}

static void dose_safe_earliest(void)
{
    /* IO_BANK0 and PADS_BANK0 may still be held in reset here. */
    unreset_block_mask_wait_blocking((1u << RESET_IO_BANK0) | (1u << RESET_PADS_BANK0));
    dose_hold_low();
}
PICO_RUNTIME_INIT_FUNC_HW(dose_safe_earliest, PICO_RUNTIME_INIT_EARLIEST);

static void dose_safe_after_resets(void)
{
    dose_hold_low();
}
/* "00101": the first slot after PICO_RUNTIME_INIT_EARLY_RESETS ("00100"). */
PICO_RUNTIME_INIT_FUNC_HW(dose_safe_after_resets, "00101");

void dose_apply(bool dose_mcu, bool dose_oe)
{
    uint32_t v = ((uint32_t)dose_mcu << PIN_DOSE_MCU) | ((uint32_t)dose_oe << PIN_DOSE_OE);
    /* One write to the toggle alias: both pins change together, and no other
     * pin is touched. Only the tick writes these two bits. */
    sio_hw->gpio_togl = (sio_hw->gpio_out ^ v) & DOSE_MASK;
}
