/*
 * plat_vbus -- VBUS_SENSE debounce. See plat_vbus.h.
 */
#include "plat_vbus.h"

void plat_vbus_init(plat_vbus_t *v, uint32_t t_us)
{
    v->on = false;
    v->raw = false;
    v->since_us = t_us;
}

int plat_vbus_step(plat_vbus_t *v, bool level, uint32_t t_us)
{
    if (level != v->raw) {
        v->raw = level;
        v->since_us = t_us;
        return PLAT_VBUS_NONE;
    }
    if (level == v->on || (uint32_t)(t_us - v->since_us) < PLAT_VBUS_DEBOUNCE_US) {
        return PLAT_VBUS_NONE;
    }
    v->on = level;
    return level ? PLAT_VBUS_CONNECT : PLAT_VBUS_DISCONNECT;
}
