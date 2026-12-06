/*
 * plat_adc -- the scale ADCs' sequencing and the pairing of each sample with
 * the index the core gave its edge.
 *
 * Pure C: no SDK, no hardware. Built into the firmware and on the host.
 *
 * THE SEQUENCE (ruling R18; note §7). The core's `adc_run` output says when
 * the scale runs. At each start the ch0 ADC (ADS1220) starts first; the ch1
 * ADC (ADS131M02), whose ADC_DRDY edges the core counts, starts only after
 * the ch0 ADC's first conversion, so sample 0 already carries a ch0. At each
 * stop both stop. A stop and a start between two main-loop passes (a close
 * and an open) are both carried out, in that order.
 *
 * THE PAIRING. Each ADC_DRDY falling edge has a tag: the 16-bit hardware
 * count of falling edges after it. The tick, which counts the edge into the
 * core, records (tag, index) for each index the core assigns. The DRDY
 * interrupt, which reads the conversion, records (tag, ch0, ch1). The main
 * loop matches the two by tag, in order:
 *   - a sample and an index with the same tag make one Scale;
 *   - an index whose sample never came (a newer sample came first) is
 *     skipped, and the next Scale carries the overrun bit (note §7, status
 *     bit 0): `index` has skipped;
 *   - a sample whose edge the tick has passed without an index (no session)
 *     is dropped;
 *   - anything else waits.
 * Tags run on across runs (the counter is never cleared), so nothing from an
 * old run can pair with a new run's edge; and index 0 begins a run, so an
 * overrun flag left from the old run never reaches it.
 *
 * WHICH EDGES ARE COUNTED (ruling R32). The hardware counter counts ADC_DRDY
 * falling edges only while ch1 runs for the session that started it: it is
 * enabled at START_CH1, just before WAKEUP, and disabled by the tick at
 * every tick whose `adc_run` is false (which also holds ch1 in reset; see
 * adc.c). So the core, which indexes every counted edge while its session is
 * open, gives index 0 to the first conversion of the session's own ch1 run.
 * An edge the counter did not count gets no read (plat_m02_reads).
 * The index always comes from the core.
 */
#ifndef PLAT_ADC_H
#define PLAT_ADC_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* ---- The sequence ------------------------------------------------------- */

enum {
    PLAT_ADC_IDLE = 0,      /* both ADCs stopped */
    PLAT_ADC_WAIT_CH0 = 1,  /* the ch0 ADC started; its first conversion due */
    PLAT_ADC_RUN = 2        /* both running */
};

/* Actions for the caller, in this order when several are set. */
#define PLAT_ADC_ACT_STOP 0x1u       /* stop both ADCs */
#define PLAT_ADC_ACT_START_CH0 0x2u  /* start the ch0 ADC, then call
                                        plat_adc_ch0_started */
#define PLAT_ADC_ACT_START_CH1 0x4u  /* start the ch1 ADC */

typedef struct {
    uint8_t phase;          /* PLAT_ADC_* */
    uint32_t run_gen;       /* the run word's generation last acted on */
    uint32_t ch0_mark;      /* the ch0 conversion count when ch0 started */
} plat_adc_seq_t;

/* The tick publishes `adc_run` as one word: its level in bit 0 and, above
 * it, a count of its changes, so a main loop that samples it late still
 * sees a stop and a start that both happened in between. */
uint32_t plat_adc_run_word(uint32_t prev_word, bool run);

void plat_adc_seq_init(plat_adc_seq_t *s);

/* One main-loop step. `run_word` is the tick's latest word; `ch0_count` is
 * the number of ch0 conversions read so far. Returns PLAT_ADC_ACT_* bits. */
uint32_t plat_adc_step(plat_adc_seq_t *s, uint32_t run_word, uint32_t ch0_count);

/* After carrying out PLAT_ADC_ACT_START_CH0: the ch0 conversion count at
 * that moment. The ch1 ADC waits for a conversion after it. */
void plat_adc_ch0_started(plat_adc_seq_t *s, uint32_t ch0_count);

/* During START_CH1, with interrupts masked so the tick cannot run: true if
 * the tick's live run word is still the one plat_adc_step started from. If
 * not, a close (and maybe an open) came since: the tick has already put ch1
 * back in reset, and the start must not release it or count its edges. The
 * next plat_adc_step stops and starts again. */
bool plat_adc_start_valid(const plat_adc_seq_t *s, uint32_t live_word);

/* The DRDY interrupt: how many ch1 frames to read for an edge, from the
 * counter's value now (`tag`) and at the last read. 0: the counter did not
 * count the edge, so ch1 is not in a counted run and no index can come.
 * 1: the edge just counted. 2: an edge went unread, so the ADC's two-sample
 * FIFO holds an older conversion too; reading twice leaves the newest
 * (SBAS853A §8.5.1.9.1). */
unsigned plat_m02_reads(uint16_t tag, uint16_t last_tag);

/* ---- The pairing -------------------------------------------------------- */

#define PLAT_SCALE_RING_LEN 16u

/* Status bits (note §7). */
#define PLAT_SCALE_OVERRUN 0x01u
#define PLAT_SCALE_CH0_CLIP 0x02u
#define PLAT_SCALE_CH1_CLIP 0x04u

typedef struct {
    uint16_t tag;
    uint32_t index;
} plat_index_t;

typedef struct {
    uint16_t tag;
    int32_t ch0;
    int32_t ch1;
} plat_sample_t;

typedef struct {
    plat_index_t slot[PLAT_SCALE_RING_LEN];
    volatile uint32_t put;
    volatile uint32_t take;
    volatile uint32_t drops;
} plat_index_ring_t;

typedef struct {
    plat_sample_t slot[PLAT_SCALE_RING_LEN];
    volatile uint32_t put;
    volatile uint32_t take;
    volatile uint32_t drops;
} plat_sample_ring_t;

void plat_index_ring_init(plat_index_ring_t *r);
bool plat_index_ring_put(plat_index_ring_t *r, uint16_t tag, uint32_t index);
void plat_sample_ring_init(plat_sample_ring_t *r);
bool plat_sample_ring_put(plat_sample_ring_t *r, uint16_t tag, int32_t ch0, int32_t ch1);

typedef struct {
    bool skipped;               /* an index was skipped since the last Scale */
    uint32_t skipped_total;     /* indices that never got a sample */
    uint32_t unindexed_total;   /* samples dropped for want of an index */
} plat_pair_t;

void plat_pair_init(plat_pair_t *p);

/* One Scale, if one is ready. `tick_tag` is the tag of the newest edge the
 * tick has counted (or passed). Returns true and fills the fields. */
bool plat_pair_next(plat_pair_t *p, plat_index_ring_t *ix, plat_sample_ring_t *sm,
                    uint16_t tick_tag, uint32_t *index, int32_t *ch0, int32_t *ch1,
                    uint8_t *status);

/* ---- Codes -------------------------------------------------------------- */

/* A 24-bit two's-complement code, MSB first, sign-extended (note §7). */
int32_t plat_s24(const uint8_t *p);

/* Status bits for a sample: clip on either full-scale code (7FFFFFh,
 * 800000h; ADS1220 Table 8-6, ADS131M02 Table 8-10). */
uint8_t plat_scale_status(int32_t ch0, int32_t ch1, bool overrun);

#endif /* PLAT_ADC_H */
