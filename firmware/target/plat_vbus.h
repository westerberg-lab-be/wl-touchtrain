/*
 * plat_vbus -- debounce VBUS_SENSE, which says whether the host's USB port is
 * powered (ruling R34). The bridge is self-powered: its D+ pull-up must be
 * off while the host is not powering VBUS (USB 2.0 §7.1.5.1).
 *
 * Pure C: no SDK, no hardware. Built into the firmware and on the host.
 *
 * USB plumbing only. When VBUS goes, the host is gone; its heartbeat stops
 * and the core latches the loss through its own timeout. Nothing here
 * touches a dose or a code.
 */
#ifndef PLAT_VBUS_H
#define PLAT_VBUS_H

#include <stdbool.h>
#include <stdint.h>

/* A level must hold this long before it counts. */
#define PLAT_VBUS_DEBOUNCE_US 10000u

enum {
    PLAT_VBUS_NONE = 0,
    PLAT_VBUS_CONNECT = 1,      /* VBUS has come: pull D+ up */
    PLAT_VBUS_DISCONNECT = 2    /* VBUS has gone: release D+ */
};

typedef struct {
    bool on;                    /* the debounced level; false from reset */
    bool raw;                   /* the level last sampled */
    uint32_t since_us;          /* when `raw` last changed */
} plat_vbus_t;

/* From reset: VBUS off, so D+ stays released until VBUS has held 10 ms. */
void plat_vbus_init(plat_vbus_t *v, uint32_t t_us);

/* One sample of VBUS_SENSE at `t_us` (a free-running 32-bit microsecond
 * count; it may wrap). Returns PLAT_VBUS_CONNECT or _DISCONNECT once, when
 * the debounced level changes, else PLAT_VBUS_NONE. */
int plat_vbus_step(plat_vbus_t *v, bool level, uint32_t t_us);

#endif /* PLAT_VBUS_H */
