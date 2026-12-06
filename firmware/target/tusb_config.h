/*
 * tusb_config.h -- TinyUSB, device only, one CDC-ACM interface (note §1).
 * CFG_TUSB_MCU comes from pico-sdk's TinyUSB integration.
 */
#ifndef TUSB_CONFIG_H
#define TUSB_CONFIG_H

#ifndef CFG_TUSB_OS
#define CFG_TUSB_OS OPT_OS_PICO
#endif
/* The SDK sets 1 in Debug builds. Off in every build: there is no stdio to
 * log to, and a Debug build exists to time the tick as it runs in Release. */
#undef CFG_TUSB_DEBUG
#define CFG_TUSB_DEBUG 0

#define CFG_TUD_ENABLED 1
#define CFG_TUD_MAX_SPEED OPT_MODE_FULL_SPEED   /* the note: full speed */
#define CFG_TUD_ENDPOINT0_SIZE 64

#define CFG_TUD_CDC 1
#define CFG_TUD_MSC 0
#define CFG_TUD_HID 0
#define CFG_TUD_MIDI 0
#define CFG_TUD_VENDOR 0

/* RX: host frames are 21 bytes at most. TX: 250 Scale frames a second plus
 * answers and State, 21 bytes each, with room for a few ms of host latency. */
#define CFG_TUD_CDC_RX_BUFSIZE 256
#define CFG_TUD_CDC_TX_BUFSIZE 1024
#define CFG_TUD_CDC_EP_BUFSIZE 64

#endif /* TUSB_CONFIG_H */
