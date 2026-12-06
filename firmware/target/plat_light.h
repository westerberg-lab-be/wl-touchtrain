/*
 * plat_light -- the core's light pattern as levels on the three tiers.
 *
 * Pure C: no SDK, no hardware. Built into the firmware and on the host.
 *
 * The pattern is the core's (bc_light_for; note §5). How each pattern
 * blinks is the firmware's: the note says "Blink timings belong to the
 * firmware and are not part of this protocol", and the design spec §10 asks
 * for a slow green blink, steady amber with a heartbeat blink so that dark
 * is never an OK state, and fast red. The values, all at BC_TICK_US ticks:
 *
 *   GREEN_SLOW  green 1000 ms on, 1000 ms off (0.5 Hz)
 *   AMBER_IDLE  amber on, dark for 100 ms once every 2000 ms
 *   RED_FAST    red 125 ms on, 125 ms off (4 Hz)
 *   OFF         all dark
 *
 * Any other value shows as RED_FAST. A change of pattern restarts its cycle
 * from the start of its on phase.
 */
#ifndef PLAT_LIGHT_H
#define PLAT_LIGHT_H

#include <stdint.h>

#define PLAT_LIGHT_R 0x1u
#define PLAT_LIGHT_G 0x2u
#define PLAT_LIGHT_A 0x4u

#define PLAT_LIGHT_GREEN_PERIOD_MS 2000u
#define PLAT_LIGHT_GREEN_ON_MS 1000u
#define PLAT_LIGHT_AMBER_PERIOD_MS 2000u
#define PLAT_LIGHT_AMBER_DARK_MS 100u
#define PLAT_LIGHT_RED_PERIOD_MS 250u
#define PLAT_LIGHT_RED_ON_MS 125u

typedef struct {
    uint8_t pattern;
    uint32_t phase;     /* ticks into the pattern's period */
} plat_light_t;

void plat_light_init(plat_light_t *l);

/* One tick: the tiers to light (PLAT_LIGHT_* bits) for `pattern`. */
uint8_t plat_light_step(plat_light_t *l, uint8_t pattern);

#endif /* PLAT_LIGHT_H */
