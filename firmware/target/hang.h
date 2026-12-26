/*
 * hang -- nothing, in every firmware that goes on a kiosk. In the three builds
 * for the bench's watchdog step (docs/bench-day.md step 11, -DTT_HANG=...) a
 * part of the program stops on purpose, at the first dose pulse after a start,
 * with the dose line HIGH. The watchdog has to end it.
 */
#ifndef HANG_H
#define HANG_H

#if !TT_HANG

#define TT_HANG_IN_TICK() ((void)0)
#define TT_HANG_IN_LOOP() ((void)0)
#define TT_TICK_AGAIN() true

#else

#include "hardware/gpio.h"
#include "pico/stdlib.h"

#include "pins.h"

#define TT_HANG_LOOP 1          /* the main loop hangs; the tick goes on */
#define TT_HANG_TICK_HANGS 2    /* the tick never returns */
#define TT_HANG_TICK_STOPS 3    /* the tick isn't called again; the main loop goes on */

static inline void tt_hang_if(int which)
{
    if (TT_HANG == which && gpio_get_out_level(PIN_DOSE_MCU)) {
        for (;;) {
            tight_loop_contents();
        }
    }
}

#define TT_HANG_IN_TICK() tt_hang_if(TT_HANG_TICK_HANGS)
#define TT_HANG_IN_LOOP() tt_hang_if(TT_HANG_LOOP)
#define TT_TICK_AGAIN() (!(TT_HANG == TT_HANG_TICK_STOPS && gpio_get_out_level(PIN_DOSE_MCU)))

#endif

#endif /* HANG_H */
