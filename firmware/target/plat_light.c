/*
 * plat_light -- the core's light pattern as tier levels. See plat_light.h.
 */
#include "plat_light.h"

#include "bridge_core.h"

#define TICKS(ms) ((uint32_t)(ms) * 1000u / BC_TICK_US)

void plat_light_init(plat_light_t *l)
{
    l->pattern = BC_LIGHT_OFF;
    l->phase = 0;
}

uint8_t plat_light_step(plat_light_t *l, uint8_t pattern)
{
    if (pattern != l->pattern) {
        l->pattern = pattern;
        l->phase = 0;
    }
    uint32_t t = l->phase;
    uint8_t v;
    uint32_t period;
    switch (pattern) {
    case BC_LIGHT_OFF:
        v = 0;
        period = 1;
        break;
    case BC_LIGHT_GREEN_SLOW:
        period = TICKS(PLAT_LIGHT_GREEN_PERIOD_MS);
        v = t < TICKS(PLAT_LIGHT_GREEN_ON_MS) ? PLAT_LIGHT_G : 0;
        break;
    case BC_LIGHT_AMBER_IDLE:
        period = TICKS(PLAT_LIGHT_AMBER_PERIOD_MS);
        v = t < period - TICKS(PLAT_LIGHT_AMBER_DARK_MS) ? PLAT_LIGHT_A : 0;
        break;
    default:    /* BC_LIGHT_RED_FAST, and any value the core never gives */
        period = TICKS(PLAT_LIGHT_RED_PERIOD_MS);
        v = t < TICKS(PLAT_LIGHT_RED_ON_MS) ? PLAT_LIGHT_R : 0;
        break;
    }
    l->phase = (t + 1u) % period;
    return v;
}
