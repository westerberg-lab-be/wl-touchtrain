/*
 * plat_port -- when the host opens and closes the port, from what usb.c sees
 * of it at each poll (protocol 3, ruling R112).
 *
 * Pure C: no SDK, no hardware. Built into the firmware and on the host.
 */
#ifndef PLAT_PORT_H
#define PLAT_PORT_H

#include <stdbool.h>

/* Flags: a port may close and open again between two polls. */
enum {
    PLAT_PORT_CLOSED = 1,
    PLAT_PORT_OPENED = 2
};

typedef struct {
    bool open;                  /* at the last poll */
    bool fell;                  /* it closed, if only for a moment, since then */
} plat_port_t;

void plat_port_init(plat_port_t *p);
/* From a USB callback: DTR fell, or the bus was suspended or unmounted. */
void plat_port_fell(plat_port_t *p);
/* One poll. `open`: DTR up, the bus awake and VBUS there, now. */
int plat_port_step(plat_port_t *p, bool open);

#endif /* PLAT_PORT_H */
