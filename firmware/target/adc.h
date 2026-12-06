/*
 * adc -- the two scale ADCs on SPI0 (ruling R18; note §7; part-selection §4).
 *
 *   ch1  TI ADS131M02 (SBAS853A): CS on ADC_CS_N, DRDY on ADC_DRDY, reset and
 *        sync on ADC_SYNC_RST_N. Gain 1, OSR 16384, high-resolution mode:
 *        250 SPS at its 8.192 MHz CLKIN. Its DRDY edges are the scale's
 *        sample clock: the core counts them, the recorder sees them.
 *   ch0  TI ADS1220 (SBAS501D): CS on LC_CS_N, DRDY on LC_DRDY. Gain 128,
 *        20 SPS normal mode, continuous, external reference on REFP0/REFN0
 *        (ratiometric). Its latest conversion is held into every sample.
 *
 * Each DRDY falling edge is read in the GPIO interrupt, which runs below the
 * tick's priority, so a read never delays a tick. ADC_DRDY's falling edges
 * are also counted in hardware (PWM slice 2, channel B, as an edge counter):
 * that count is the edge's tag, and the tick's edge input.
 */
#ifndef ADC_H
#define ADC_H

#include <stdint.h>

#include "plat_adc.h"

/* The ch1 ADC's samples, tagged, for the main loop (plat_pair_next). */
extern plat_sample_ring_t adc_samples;

/* Reset and configure both ADCs, leave both stopped, and start the edge
 * counter and the DRDY interrupts. Call once from main, before the tick. */
void adc_init(void);

/* ADC_DRDY falling edges since adc_init, mod 2^16. Safe from any context. */
uint16_t adc_drdy_count(void);

/* ch0 conversions read since adc_init. */
uint32_t adc_ch0_count(void);

/* Carry out plat_adc_step's actions (PLAT_ADC_ACT_*), in order. Main loop
 * only. START_CH0 also empties the pairing rings via `flush`. */
void adc_act(uint32_t actions, plat_adc_seq_t *seq, plat_pair_t *pair,
             plat_index_ring_t *index_ring);

#endif /* ADC_H */
