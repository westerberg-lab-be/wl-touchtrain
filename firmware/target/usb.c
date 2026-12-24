/*
 * usb -- CDC-ACM with the note's descriptors (docs/wl-xcon-interface-note.md
 * §1 and "The contract"):
 *
 *   VID:PID         1209:0001 (pid.codes test PID, prototype only)
 *   product         "wl-xarcade bridge" (the udev rule matches it)
 *   serial number   the board's serial: the RP2350's unique chip ID, as hex
 *   speed           full speed; line coding is ignored
 *
 * The udev rule gives /dev/wl-xarcade-bridge. Only wl-xcon opens it.
 *
 * THE D+ PULL-UP FOLLOWS VBUS (ruling R34). The bridge is self-powered, so
 * USB 2.0 §7.1.5.1 forbids pulling D+ up while the host does not power
 * VBUS. VBUS_SENSE (GPIO25, VBUS_HOST through 47k/68k) is polled here,
 * debounced 10 ms (plat_vbus.c), and drives tud_connect/tud_disconnect.
 * Not the RP2350's own VBUS DET input (GPIO25 has it, function F10 in the
 * datasheet's §9.4 Table 677): TinyUSB forces the controller's VBUS
 * detect on (dcd_rp2040.c: FORCE_VBUS_DETECT 1, "won't work if change to
 * 0"), which overrides that input, and its dcd_connect sets the pull-up
 * whatever VBUS is. tud_init itself pulls D+ up (dcd_init calls
 * dcd_connect), so usb_init releases it at once, microseconds later, far
 * inside a host's 100 ms attach debounce.
 */
#include "usb.h"

#include <string.h>

#include "hardware/gpio.h"
#include "hardware/timer.h"
#include "pico/unique_id.h"
#include "tusb.h"

#include "pins.h"
#include "plat_port.h"
#include "plat_vbus.h"

#define USB_VID 0x1209u
#define USB_PID 0x0001u

/* Counters for the bench (firmware/README.md): read over SWD. */
volatile uint32_t tt_usb_tx_drops;      /* frames not sent: port closed or TX full */
volatile uint32_t tt_usb_vbus_changes;  /* debounced VBUS_SENSE changes, each acted on */

static plat_vbus_t vbus;
static plat_port_t host_port;           /* as the host has it: open or closed */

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
    "wl-xarcade bridge",     /* 2: product: the note's, exactly */
    serial,                     /* 3: serial */
    "wl-xarcade bridge CDC", /* 4: CDC interface */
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

    /* VBUS_SENSE: an input with no pulls. The pad's reset pull-down (36k
     * min) against the 47k/68k divider would pull a 4.40 V VBUS from
     * 2.58 V down to 1.47 V, below VIH. */
    gpio_init(PIN_VBUS_SENSE);
    gpio_set_dir(PIN_VBUS_SENSE, GPIO_IN);
    gpio_disable_pulls(PIN_VBUS_SENSE);
    plat_vbus_init(&vbus, time_us_32());
    plat_port_init(&host_port);

    tud_init(0);
    tud_disconnect();                   /* until VBUS has held 10 ms */
}

/* TinyUSB's callbacks, from tud_task. A host that closes the port drops DTR;
 * what comes and goes between two polls is not missed. */
void tud_cdc_line_state_cb(uint8_t itf, bool dtr, bool rts)
{
    (void)itf;
    (void)rts;
    if (!dtr) {
        plat_port_fell(&host_port);
    }
}

void tud_umount_cb(void)
{
    plat_port_fell(&host_port);
}

void tud_suspend_cb(bool remote_wakeup_en)
{
    (void)remote_wakeup_en;
    plat_port_fell(&host_port);
}

bool usb_poll(plat_splitter_t *sp, plat_rx_ring_t *ring)
{
    tud_task();

    int v = plat_vbus_step(&vbus, gpio_get(PIN_VBUS_SENSE), time_us_32());
    if (v == PLAT_VBUS_CONNECT) {
        tud_connect();
        tt_usb_vbus_changes++;
    } else if (v == PLAT_VBUS_DISCONNECT) {
        tud_disconnect();
        tt_usb_vbus_changes++;
    }

    /* The port is open while DTR is up, the bus is awake and VBUS is there
     * (with VBUS gone the stack never hears the unplug: usb_send). Every
     * closing goes to the tick, which ends the session (ruling R112), also one
     * that was followed by an opening within this poll. */
    int port = plat_port_step(&host_port, vbus.on && tud_cdc_connected());
    if (port & PLAT_PORT_CLOSED) {
        plat_rx_ring_close(ring);
    }
    /* A host opening the port starts clean: nothing it did not ask for is
     * waiting in TX, nothing sent before the open is waiting in RX, and no
     * half frame from before is in the splitter. One packet that the
     * endpoint already has cannot be taken back: the host drops what comes
     * before its HelloAck (note §1). */
    if (port != 0) {
        tud_cdc_write_clear();
        tud_cdc_read_flush();
        plat_splitter_init(sp);
        return (port & PLAT_PORT_OPENED) != 0;
    }
    if (!host_port.open) {
        return false;
    }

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
    return false;
}

bool usb_send(const uint8_t *frame, size_t n)
{
    /* With VBUS gone the stack never hears the unplug (VBUS detect is
     * forced on), so its DTR state can be stale: check VBUS too. */
    if (!vbus.on || !tud_cdc_connected() || tud_cdc_write_available() < n) {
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
