/*
 * plat_adc -- the scale ADCs' start sequence and sample pairing. See
 * plat_adc.h.
 */
#include "plat_adc.h"

#include <string.h>

#define PLAT_FENCE() __atomic_thread_fence(__ATOMIC_SEQ_CST)

/* ---- The sequence ------------------------------------------------------------ */

uint32_t plat_adc_run_word(uint32_t prev_word, bool run)
{
    if ((prev_word & 1u) == (run ? 1u : 0u)) {
        return prev_word;
    }
    return (((prev_word >> 1) + 1u) << 1) | (run ? 1u : 0u);
}

void plat_adc_seq_init(plat_adc_seq_t *s)
{
    memset(s, 0, sizeof *s);
    s->phase = PLAT_ADC_IDLE;
}

uint32_t plat_adc_step(plat_adc_seq_t *s, uint32_t run_word, uint32_t ch0_count)
{
    uint32_t act = 0;
    uint32_t gen = run_word >> 1;
    bool run = (run_word & 1u) != 0;

    /* Any change since the last pass ends whatever was running: a close, or
     * a close and an open, each start from both stopped. */
    if (gen != s->run_gen) {
        s->run_gen = gen;
        if (s->phase != PLAT_ADC_IDLE) {
            act |= PLAT_ADC_ACT_STOP;
            s->phase = PLAT_ADC_IDLE;
        }
    }
    if (!run && s->phase != PLAT_ADC_IDLE) {
        act |= PLAT_ADC_ACT_STOP;
        s->phase = PLAT_ADC_IDLE;
    }

    if (run && s->phase == PLAT_ADC_IDLE) {
        act |= PLAT_ADC_ACT_START_CH0;
        s->phase = PLAT_ADC_WAIT_CH0;
        s->ch0_mark = ch0_count;
    } else if (s->phase == PLAT_ADC_WAIT_CH0 && ch0_count != s->ch0_mark) {
        act |= PLAT_ADC_ACT_START_CH1;
        s->phase = PLAT_ADC_RUN;
    }
    return act;
}

void plat_adc_ch0_started(plat_adc_seq_t *s, uint32_t ch0_count)
{
    s->ch0_mark = ch0_count;
}

bool plat_adc_start_valid(const plat_adc_seq_t *s, uint32_t live_word)
{
    return live_word == ((s->run_gen << 1) | 1u);
}

unsigned plat_m02_reads(uint16_t tag, uint16_t last_tag)
{
    uint16_t d = (uint16_t)(tag - last_tag);
    return d == 0u ? 0u : d == 1u ? 1u : 2u;
}

/* ---- The rings ------------------------------------------------------------------ */

void plat_index_ring_init(plat_index_ring_t *r)
{
    memset(r, 0, sizeof *r);
}

bool plat_index_ring_put(plat_index_ring_t *r, uint16_t tag, uint32_t index)
{
    if (r->put - r->take >= PLAT_SCALE_RING_LEN) {
        r->drops++;
        return false;
    }
    plat_index_t *e = &r->slot[r->put % PLAT_SCALE_RING_LEN];
    e->tag = tag;
    e->index = index;
    PLAT_FENCE();
    r->put++;
    return true;
}

void plat_sample_ring_init(plat_sample_ring_t *r)
{
    memset(r, 0, sizeof *r);
}

bool plat_sample_ring_put(plat_sample_ring_t *r, uint16_t tag, int32_t ch0, int32_t ch1)
{
    if (r->put - r->take >= PLAT_SCALE_RING_LEN) {
        r->drops++;
        return false;
    }
    plat_sample_t *e = &r->slot[r->put % PLAT_SCALE_RING_LEN];
    e->tag = tag;
    e->ch0 = ch0;
    e->ch1 = ch1;
    PLAT_FENCE();
    r->put++;
    return true;
}

/* ---- The pairing ------------------------------------------------------------------ */

void plat_pair_init(plat_pair_t *p)
{
    memset(p, 0, sizeof *p);
}

/* (int16_t)(a - b): positive when tag a is newer than tag b. Tags are 16-bit
 * edge counts and wrap; the rings hold far fewer than 2^15 edges. */
static int tag_diff(uint16_t a, uint16_t b)
{
    uint16_t d = (uint16_t)(a - b);
    return d < 0x8000u ? (int)d : (int)d - 0x10000;
}

bool plat_pair_next(plat_pair_t *p, plat_index_ring_t *ix, plat_sample_ring_t *sm,
                    uint16_t tick_tag, uint32_t *index, int32_t *ch0, int32_t *ch1,
                    uint8_t *status)
{
    for (;;) {
        if (sm->put == sm->take) {
            return false;   /* an index alone waits for its sample */
        }
        PLAT_FENCE();
        const plat_sample_t *s = &sm->slot[sm->take % PLAT_SCALE_RING_LEN];

        if (ix->put != ix->take) {
            PLAT_FENCE();
            const plat_index_t *i = &ix->slot[ix->take % PLAT_SCALE_RING_LEN];
            int d = tag_diff(s->tag, i->tag);
            if (d == 0) {
                *index = i->index;
                *ch0 = s->ch0;
                *ch1 = s->ch1;
                /* Index 0 begins a run: nothing before it in its run was
                 * skipped, whatever the last run left. */
                *status = plat_scale_status(s->ch0, s->ch1, p->skipped && i->index != 0u);
                p->skipped = false;
                PLAT_FENCE();
                ix->take++;
                sm->take++;
                return true;
            }
            if (d > 0) {
                /* A newer sample came first: this index's was never read. */
                ix->take++;
                p->skipped = true;
                p->skipped_total++;
                continue;
            }
            /* The sample is older than every index still due: none is coming. */
            sm->take++;
            p->unindexed_total++;
            continue;
        }

        /* A sample with no index yet. The tick pushes an edge's index before
         * it publishes the edge's tag, and the caller read tick_tag before
         * this call looked at the rings: if the tick has passed this edge,
         * no index is coming. */
        if (tag_diff(tick_tag, s->tag) >= 0) {
            sm->take++;
            p->unindexed_total++;
            continue;
        }
        return false;
    }
}

/* ---- Codes ------------------------------------------------------------------ */

int32_t plat_s24(const uint8_t *p)
{
    uint32_t u = ((uint32_t)p[0] << 16) | ((uint32_t)p[1] << 8) | (uint32_t)p[2];
    return (int32_t)(u ^ 0x800000u) - 0x800000;
}

static bool clipped(int32_t code)
{
    return code == 0x7FFFFF || code == -0x800000;
}

uint8_t plat_scale_status(int32_t ch0, int32_t ch1, bool overrun)
{
    uint8_t st = 0;
    if (overrun) {
        st |= PLAT_SCALE_OVERRUN;
    }
    if (clipped(ch0)) {
        st |= PLAT_SCALE_CH0_CLIP;
    }
    if (clipped(ch1)) {
        st |= PLAT_SCALE_CH1_CLIP;
    }
    return st;
}
