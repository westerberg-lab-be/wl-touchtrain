/*
 * adc -- the scale's ADC on SPI0 (note §7; part-selection §4).
 *
 *   ch1  TI ADS131M02 (SBAS853A): CS on ADC_CS_N, DRDY on ADC_DRDY, reset and
 *        sync on ADC_SYNC_RST_N. Gain 1, OSR 16384, high-resolution mode:
 *        250 SPS at its 8.192 MHz CLKIN. Its DRDY edges are the scale's
 *        sample clock: the core counts them, the recorder sees them.
 *   ch0  was the load cell's ADS1220, which left with the carrier's revision
 *        2 (R123). Every sample still carries a ch0: 0, not clipped.
 *
 * Each DRDY falling edge is read in the GPIO interrupt, which runs below the
 * tick's priority, so a read never delays a tick. ADC_DRDY's falling edges
 * are also counted in hardware (PWM slice 2, channel B, as an edge counter):
 * that count is the edge's tag, and the tick's edge input.
 */
#ifndef ADC_H
#define ADC_H

#include <stdbool.h>
#include <stdint.h>

#include "plat_adc.h"

/* The ch1 ADC's samples, tagged, for the main loop (plat_pair_next). */
extern plat_sample_ring_t adc_samples;

/* Hold ch1 in reset; set up the edge counter (off until a run) and the DRDY
 * interrupt. Call once from main, before the tick. */
void adc_init(void);

/* ADC_DRDY falling edges since adc_init, mod 2^16. Safe from any context. */
uint16_t adc_drdy_count(void);

/* Carry out plat_adc_step's actions (PLAT_ADC_ACT_*), in order. Main loop
 * only. `run_word` is the tick's live plat_adc_run_word: a ch1 start goes on
 * only while it is still the word the step acted on. */
void adc_act(uint32_t actions, const plat_adc_seq_t *seq, const volatile uint32_t *run_word);

/* The tick, after bc_tick, with the core's `adc_run`: while it is false, ch1
 * is held in reset and its edges are not counted (ruling R32). Stopping ch1
 * here rather than in the main loop puts the stop within one tick of the
 * close. */
void adc_tick_apply(bool run);

#endif /* ADC_H */
