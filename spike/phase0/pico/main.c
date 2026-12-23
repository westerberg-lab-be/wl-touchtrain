/* Phase 0's touch-timing rig, on a Raspberry Pi Pico 2. One line in, one line out, over USB serial:
 *
 *   V                          -> v phase0-rig 1
 *   P<n>                       -> p<n> <t_us>
 *   T<n> <threshold> <blank>   -> t<n> <fire_us> <impact_us or -1> <baseline> <peak> <max_gap_us>
 *   W                          -> w<n> <1000 numbers>, the last tap's waveform, one per 100 us
 *   anything else              -> e
 *   a tap within 0.5 s of the last -> e<n>
 *
 * The piezo is on the ADC, not a digital pin: the RP2350's erratum E9 can hold a digital input high
 * against a pull-down as weak as the piezo's. */
#include <stdio.h>

#include "hardware/adc.h"
#include "hardware/gpio.h"
#include "hardware/watchdog.h"
#include "pico/stdlib.h"

#include "tap.h"

#define COIL_PIN 15u
#define PIEZO_PIN 26u /* ADC0 */
#define COOLDOWN_US 500000u

static tap_t tap;
static uint32_t tap_n;
static uint64_t next_tap_us;

static uint16_t baseline(void) {
    uint32_t sum = 0;
    for (int i = 0; i < 256; i++) sum += adc_read();
    return (uint16_t)(sum / 256);
}

static void do_tap(const tap_cmd_t *cmd) {
    if (time_us_64() < next_tap_us) {
        printf("e%lu\n", (unsigned long)cmd->n);
        return;
    }
    uint16_t base = baseline();
    uint64_t now = time_us_64();
    gpio_put(COIL_PIN, 1);
    tap_begin(&tap, now, base, (uint16_t)cmd->threshold, cmd->blank_us);
    do {
        uint16_t v = adc_read();
        now = time_us_64();
        gpio_put(COIL_PIN, tap_coil_on(&tap, now));
        watchdog_update();
        if (!tap_sample(&tap, now, v)) break;
    } while (true);
    gpio_put(COIL_PIN, 0);
    tap_n = cmd->n;
    next_tap_us = tap.fire_us + COOLDOWN_US;
    printf("t%lu %llu %lld %u %u %lu\n", (unsigned long)cmd->n, (unsigned long long)tap.fire_us,
           (long long)tap.impact_us, tap.baseline, tap.peak, (unsigned long)tap.max_gap_us);
}

static void answer(const char *line, uint64_t received_us) {
    tap_cmd_t cmd;
    if (!tap_parse(line, &cmd)) {
        printf("e\n");
        return;
    }
    switch (cmd.op) {
    case 'P':
        printf("p%lu %llu\n", (unsigned long)cmd.n, (unsigned long long)received_us);
        break;
    case 'T':
        do_tap(&cmd);
        break;
    case 'W':
        printf("w%lu", (unsigned long)tap_n);
        for (int i = 0; i < TAP_ENV; i++) {
            printf(" %u", tap.env[i]);
            watchdog_update();
        }
        printf("\n");
        break;
    default:
        printf("v phase0-rig 1\n");
    }
}

int main(void) {
    gpio_init(COIL_PIN);
    gpio_put(COIL_PIN, 0);
    gpio_set_dir(COIL_PIN, GPIO_OUT);
    adc_init();
    adc_gpio_init(PIEZO_PIN);
    adc_select_input(0);
    stdio_init_all();
    stdio_set_translate_crlf(&stdio_usb, false);
    /* If the program ever stops with the coil on, the chip restarts and its pins let go. */
    watchdog_enable(1000, true);

    static char line[64];
    size_t len = 0;
    while (true) {
        watchdog_update();
        int c = getchar_timeout_us(100);
        if (c < 0) continue;
        if (c != '\n') {
            if (len < sizeof line - 1) line[len] = (char)c;
            if (len < sizeof line) len++;
            continue;
        }
        uint64_t now = time_us_64();
        if (len == sizeof line) len = 0; /* too long: answered as an empty line, "e" */
        line[len] = '\0';
        len = 0;
        answer(line, now);
    }
}
