/*
 * usb -- CDC-ACM with the note's descriptors (docs/wl-xcon-interface-note.md
 * §1 and "The contract"):
 *
 *   VID:PID         1209:0001 (pid.codes test PID, prototype only)
 *   product         "wl-touchtrain bridge" (the udev rule matches it)
 *   serial number   the board's serial: the RP2350's unique chip ID, as hex
 *   speed           full speed; line coding is ignored
 *
 * The udev rule gives /dev/wl-touchtrain-bridge. Only wl-xcon opens it.
 */
#include "usb.h"

#include <string.h>

#include "pico/unique_id.h"
#include "tusb.h"

#define USB_VID 0x1209u
#define USB_PID 0x0001u

/* Counters for the bench (firmware/README.md): read over SWD. */
volatile uint32_t tt_usb_tx_drops;      /* frames not sent: port closed or TX full */

enum { ITF_NUM_CDC = 0, ITF_NUM_CDC_DATA, ITF_NUM_TOTAL };

#define EPNUM_CDC_NOTIF 0x81
#define EPNUM_CDC_OUT 0x02
#define EPNUM_CDC_IN 0x82
#define CONFIG_TOTAL_LEN (TUD_CONFIG_DESC_LEN + TUD_CDC_DESC_LEN)

static const tusb_desc_device_t desc_device = {
    .bLength = sizeof(tusb_desc_device_t),
    .bDescriptorType = TUSB_DESC_DEVICE,
    .bcdUSB = 0x0200,
    /* CDC with an interface association descriptor (IAD). */
    .bDeviceClass = TUSB_CLASS_MISC,
    .bDeviceSubClass = MISC_SUBCLASS_COMMON,
    .bDeviceProtocol = MISC_PROTOCOL_IAD,
    .bMaxPacketSize0 = CFG_TUD_ENDPOINT0_SIZE,
    .idVendor = USB_VID,
    .idProduct = USB_PID,
    .bcdDevice = 0x0100,
    .iManufacturer = 0x01,
    .iProduct = 0x02,
    .iSerialNumber = 0x03,
    .bNumConfigurations = 0x01,
};

static const uint8_t desc_configuration[] = {
    TUD_CONFIG_DESCRIPTOR(1, ITF_NUM_TOTAL, 0, CONFIG_TOTAL_LEN, 0x00, 100),
    TUD_CDC_DESCRIPTOR(ITF_NUM_CDC, 4, EPNUM_CDC_NOTIF, 8, EPNUM_CDC_OUT, EPNUM_CDC_IN, 64),
};

/* 2 * PICO_UNIQUE_BOARD_ID_SIZE_BYTES hex digits and a NUL. */
static char serial[2 * PICO_UNIQUE_BOARD_ID_SIZE_BYTES + 1];

static const char *const strings[] = {
    NULL,                       /* 0: language, below */
    "Westerberg Lab",           /* 1: manufacturer */
    "wl-touchtrain bridge",     /* 2: product: the note's, exactly */
    serial,                     /* 3: serial */
    "wl-touchtrain bridge CDC", /* 4: CDC interface */
};

static uint16_t desc_str[33];

const uint8_t *tud_descriptor_device_cb(void)
{
    return (const uint8_t *)&desc_device;
}

const uint8_t *tud_descriptor_configuration_cb(uint8_t index)
{
    (void)index;
    return desc_configuration;
}

const uint16_t *tud_descriptor_string_cb(uint8_t index, uint16_t langid)
{
    (void)langid;
    size_t n;
    if (index == 0) {
        desc_str[1] = 0x0409;   /* English (US) */
        n = 1;
    } else {
        if (index >= sizeof strings / sizeof strings[0]) {
            return NULL;
        }
        const char *s = strings[index];
        n = strlen(s);
        if (n > 32) {
            n = 32;
        }
        for (size_t i = 0; i < n; i++) {
            desc_str[1 + i] = (uint8_t)s[i];
        }
    }
    desc_str[0] = (uint16_t)((TUSB_DESC_STRING << 8) | (2 * n + 2));
    return desc_str;
}

void usb_init(void)
{
    pico_get_unique_board_id_string(serial, sizeof serial);
    tud_init(0);
}

static bool was_connected;

void usb_poll(plat_splitter_t *sp, plat_rx_ring_t *ring)
{
    tud_task();

    /* A host opening the port (DTR up) starts clean: nothing it did not ask
     * for is waiting in TX, nothing sent before the open is waiting in RX,
     * and no half frame from before is in the splitter. */
    bool connected = tud_cdc_connected();
    if (connected && !was_connected) {
        tud_cdc_write_clear();
        tud_cdc_read_flush();           /* bytes from before the open */
        plat_splitter_init(sp);
    }
    was_connected = connected;

    plat_frame_t f;
    while (!plat_rx_ring_full(ring) && tud_cdc_available() > 0) {
        uint8_t b;
        if (tud_cdc_read(&b, 1) != 1) {
            break;
        }
        if (plat_splitter_push(sp, b, &f)) {
            plat_rx_ring_put(ring, &f);
        }
    }
}

bool usb_send(const uint8_t *frame, size_t n)
{
    if (!tud_cdc_connected() || tud_cdc_write_available() < n) {
        tt_usb_tx_drops++;
        return false;
    }
    tud_cdc_write(frame, (uint32_t)n);
    return true;
}

void usb_flush(void)
{
    tud_cdc_write_flush();
}
