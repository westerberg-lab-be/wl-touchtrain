/*
 * usb -- the CDC-ACM port to the kiosk host (note §1). Main loop only.
 */
#ifndef USB_H
#define USB_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "plat_rx.h"

/* Descriptors and the TinyUSB device stack. */
void usb_init(void);

/* Run the USB stack, then move received bytes through `sp` into `ring`,
 * reading only while the ring has room (the host is held off by USB flow
 * control, never dropped). */
void usb_poll(plat_splitter_t *sp, plat_rx_ring_t *ring);

/* Send one frame whole, or not at all: false (and a drop counted) when no
 * host has the port open or the TX buffer cannot take all of it. */
bool usb_send(const uint8_t *frame, size_t n);

/* Push buffered TX to the host. */
void usb_flush(void);

#endif /* USB_H */
