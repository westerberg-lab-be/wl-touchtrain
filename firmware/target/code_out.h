/*
 * code_out -- the event-code output: a 16-bit word on base..base+15 and a strobe on
 * base+16, timed by the PIO program in code_out.pio to wl-xsync's strobe contract.
 *
 * The program is `code_out_program`, from the header pico-sdk's pioasm generates
 * (code_out.pio.h, via pico_generate_pio_header in CMakeLists.txt).
 *
 * Timing at the 2 MHz PIO clock set here (tests/test_code_out_pio.py): setup 1.5 us,
 * strobe high 3.5 us, at least 10.5 us between rises; the word is held until the next
 * one, at least 9 us after its rise. With nothing to send, the pins keep the last word
 * and the strobe stays low.
 */
#ifndef CODE_OUT_H
#define CODE_OUT_H

#include <stdbool.h>
#include <stdint.h>

#include "hardware/pio.h"

/* One PIO cycle is 0.5 us. code_out.pio's delays are counted in these cycles. */
#define CODE_OUT_PIO_HZ 2000000u

/* 16 data lines and the strobe, contiguous from base_pin. */
#define CODE_OUT_PIN_COUNT 17u

/* Load the program into `pio`, configure state machine `sm` for pins
 * base_pin..base_pin+16, drive them all low and start it. Call once. */
void code_out_init(PIO pio, uint sm, uint base_pin);

/* Hand one word to the PIO without waiting (ruling R29). Call it only from the tick.
 * Returns false, and puts nothing, if code_out_init has not run or the TX FIFO is not
 * empty. The core hands at most one word per 100 us tick and the PIO is done with a
 * word 5 us after the put, so the FIFO is always empty here: a false return is a
 * platform fault, never expected (firmware/README.md). There is no blocking put. */
bool code_out_try_put(uint16_t word);

#endif /* CODE_OUT_H */
