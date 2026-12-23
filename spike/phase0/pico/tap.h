/* The rig's tap: when the coil is on, and which sample is the impact. No hardware here, so it is
 * tested on the host (../test_tap.py). Times are the Pico's time_us_64(). */
#ifndef TAP_H
#define TAP_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define TAP_COIL_US 40000u     /* the coil's on time; an impact counts only within it */
#define TAP_LISTEN_US 100000u  /* how long the piezo is sampled */
#define TAP_ENV 1000           /* the waveform: the largest swing in each 100 us */

typedef struct {
    char op; /* P ping, T tap, W the last tap's waveform, V version */
    uint32_t n;
    uint32_t threshold; /* ADC counts away from the baseline, 1 to 2048 */
    uint32_t blank_us;  /* ignore the coil's own click for this long */
} tap_cmd_t;

typedef struct {
    uint64_t fire_us;
    uint64_t last_us;
    int64_t impact_us; /* -1: none */
    uint32_t blank_us;
    uint32_t max_gap_us; /* the longest wait between samples: the impact's error */
    uint16_t baseline;
    uint16_t threshold;
    uint16_t peak; /* largest swing while an impact can count */
    uint16_t env[TAP_ENV];
} tap_t;

bool tap_parse(const char *line, tap_cmd_t *cmd);
void tap_begin(tap_t *t, uint64_t fire_us, uint16_t baseline, uint16_t threshold, uint32_t blank_us);
/* Takes one sample; false once the listening time is over. */
bool tap_sample(tap_t *t, uint64_t now_us, uint16_t adc);
bool tap_coil_on(const tap_t *t, uint64_t now_us);
size_t tap_size(void);

#endif
