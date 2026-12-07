/*
 * light -- the room-facing signal light's three low-side MOSFET gates
 * (LIGHT_R/G/A, AO3400A; part-selection §10). Each gate has a pull-down on
 * the carrier, so the light is dark from reset until light_init.
 */
#ifndef LIGHT_H
#define LIGHT_H

#include <stdint.h>

void light_init(void);

/* Light the tiers in `levels` (PLAT_LIGHT_R/G/A bits), dark the others. */
void light_apply(uint8_t levels);

#endif /* LIGHT_H */
