/*
 * dose -- the dose line (DOSE_MCU) and the dose buffer's enable (DOSE_OE).
 *
 * Every rising edge on DOSE_MCU while DOSE_OE is up is a water delivery.
 * Whether a pulse happens is the core's alone (bc_outputs_t.dose_mcu,
 * .dose_oe); this file only drives what the core says.
 */
#ifndef DOSE_H
#define DOSE_H

#include <stdbool.h>

/* Drive both pins from the tick: one register write, both at once. */
void dose_apply(bool dose_mcu, bool dose_oe);

#endif /* DOSE_H */
