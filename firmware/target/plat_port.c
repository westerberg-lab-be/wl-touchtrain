/*
 * plat_port -- the port's openings and closings. See plat_port.h.
 */
#include "plat_port.h"

void plat_port_init(plat_port_t *p)
{
    p->open = false;
    p->fell = false;
}

void plat_port_fell(plat_port_t *p)
{
    p->fell = true;
}

int plat_port_step(plat_port_t *p, bool open)
{
    int what = 0;
    if (p->open && (p->fell || !open)) {
        what |= PLAT_PORT_CLOSED;
    }
    if (open && (p->fell || !p->open)) {
        what |= PLAT_PORT_OPENED;
    }
    p->open = open;
    p->fell = false;
    return what;
}
