/*
 * plat_test: host tests for the platform's pure C (firmware/target/plat_*.c),
 * run by tests/test_plat.py (make plat; also under ASan and UBSan).
 *
 * Exit status 0 when every check passes. Each failure prints one line.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "bridge_core.h"
#include "plat_adc.h"
#include "plat_light.h"
#include "plat_rx.h"
#include "plat_tx.h"

static unsigned failures;
static unsigned checks;

#define CHECK(cond, ...)                                                    \
    do {                                                                    \
        checks++;                                                           \
        if (!(cond)) {                                                      \
            failures++;                                                     \
            printf("FAIL %s:%d: ", __FILE__, __LINE__);                     \
            printf(__VA_ARGS__);                                            \
            printf("\n");                                                   \
        }                                                                   \
    } while (0)

/* xorshift32, fixed seed: the same frames every run. */
static uint32_t rng = 0x2545F491u;
static uint32_t rnd(void)
{
    rng ^= rng << 13;
    rng ^= rng >> 17;
    rng ^= rng << 5;
    return rng;
}

/* ---- Helpers --------------------------------------------------------------- */

/* COBS-encode inner[0..n) into out, with the 0x00 terminator. */
static size_t cobs(const uint8_t *inner, size_t n, uint8_t *out)
{
    size_t o = 1, code_at = 0;
    uint8_t code = 1;
    for (size_t i = 0; i < n; i++) {
        if (inner[i] == 0) {
            out[code_at] = code;
            code_at = o++;
            code = 1;
        } else {
            out[o++] = inner[i];
            code++;
            if (code == 0xFF) {
                out[code_at] = code;
                code_at = o++;
                code = 1;
            }
        }
    }
    out[code_at] = code;
    out[o++] = 0;
    return o;
}

/* Feed a whole frame (ending in 0x00) through a fresh splitter. */
static bool split_one(const uint8_t *f, size_t n, plat_frame_t *out)
{
    plat_splitter_t sp;
    plat_splitter_init(&sp);
    bool done = false;
    for (size_t i = 0; i < n; i++) {
        bool got = plat_splitter_push(&sp, f[i], out);
        if (got) {
            done = (i == n - 1);
        }
    }
    return done;
}

static void same_verdict(const uint8_t *whole, size_t n, const plat_frame_t *f,
                         const char *what)
{
    bc_frame_t a, b;
    int ra = bc_decode_frame(whole, n, &a);
    int rb = bc_decode_frame(f->bytes, f->len, &b);
    CHECK(ra == rb, "%s: verdict %d for the whole %zu-byte frame, %d for the stand-in",
          what, ra, n, rb);
    CHECK(a.has_header == b.has_header, "%s: has_header differs", what);
    if (a.has_header && b.has_header) {
        CHECK(a.seq == b.seq, "%s: seq %u vs %u", what, a.seq, b.seq);
        CHECK(a.type == b.type, "%s: type %u vs %u", what, a.type, b.type);
    }
    CHECK(f->len <= PLAT_RX_FRAME_CAP, "%s: stand-in is %u bytes", what, f->len);
}

/* The tick's answer to a frame, from a fixed state, as encoded bytes. */
static size_t tick_answer(const uint8_t *frame, size_t n, uint8_t *out, size_t cap)
{
    bc_state_t s;
    bc_reset(&s);
    bc_inputs_t in;
    memset(&in, 0, sizeof in);
    in.now_us = 5000000u;
    in.rx_frame = frame;
    in.rx_len = n;
    bc_outputs_t o;
    bc_tick(&s, &in, &o);
    size_t w = 0;
    for (unsigned i = 0; i < o.n_tx; i++) {
        w += bc_encode(&o.tx[i], 0, out + w, cap - w);
    }
    out[w++] = o.has_code_word;
    out[w++] = o.dose_mcu;
    out[w++] = o.dose_oe;
    return w;
}

static void same_tick(const uint8_t *whole, size_t n, const plat_frame_t *f, const char *what)
{
    uint8_t a[128], b[128];
    size_t na = tick_answer(whole, n, a, sizeof a);
    size_t nb = tick_answer(f->bytes, f->len, b, sizeof b);
    CHECK(na == nb && memcmp(a, b, na) == 0, "%s: the tick answers differently", what);
}

/* A long inner frame with a good CRC: header, `pay` payload bytes. */
static size_t long_valid(uint8_t ver, uint8_t type, uint16_t seq, size_t pay, int zeros,
                         uint8_t *out)
{
    uint8_t inner[2048];
    inner[0] = ver;
    inner[1] = type;
    inner[2] = (uint8_t)seq;
    inner[3] = (uint8_t)(seq >> 8);
    for (size_t i = 0; i < pay; i++) {
        inner[4 + i] = zeros ? (uint8_t)(rnd() % 3) : (uint8_t)(1 + rnd() % 255);
    }
    uint16_t c = plat_crc16(inner, 4 + pay);
    inner[4 + pay] = (uint8_t)c;
    inner[5 + pay] = (uint8_t)(c >> 8);
    return cobs(inner, 6 + pay, out);
}

/* ---- RX -------------------------------------------------------------------- */

static void test_crc(void)
{
    const uint8_t v[] = "123456789";
    CHECK(plat_crc16(v, 9) == 0x29B1, "CRC-16/CCITT-FALSE check value is 0x%04X",
          plat_crc16(v, 9));
}

static void test_short_frames_pass_verbatim(void)
{
    bc_msg_t m;
    memset(&m, 0, sizeof m);
    uint8_t buf[64];
    const uint8_t types[] = {BC_T_HELLO, BC_T_HEARTBEAT, BC_T_SESSION, BC_T_CODE, BC_T_DOSE,
                             BC_T_SCALE, BC_T_STATE};
    for (unsigned t = 0; t < sizeof types; t++) {
        memset(&m, 0, sizeof m);
        m.type = types[t];
        if (m.type == BC_T_DOSE) {
            m.u.dose.k = 3;
        } else if (m.type == BC_T_SCALE) {
            m.u.scale.index = 0xFFFFFFFFu;
            m.u.scale.ch1 = -1;
        } else if (m.type == BC_T_CODE) {
            m.u.code.word = 0x0100;
        }
        size_t n = bc_encode(&m, 0xFFFF, buf, sizeof buf);
        CHECK(n > 0, "encode type %u", m.type);
        plat_frame_t f;
        CHECK(split_one(buf, n, &f), "type %u: one frame", m.type);
        CHECK(f.len == n && memcmp(f.bytes, buf, n) == 0, "type %u: passed verbatim", m.type);
    }

    /* A lone 0x00 is a frame of one byte (the core calls it short). */
    plat_frame_t f;
    const uint8_t z = 0;
    CHECK(split_one(&z, 1, &f) && f.len == 1 && f.bytes[0] == 0, "lone 0x00");
}

static void test_cap_boundary(void)
{
    uint8_t buf[PLAT_RX_FRAME_CAP + 2];
    /* Exactly the cap, terminator included: verbatim. */
    for (unsigned i = 0; i < PLAT_RX_FRAME_CAP - 1; i++) {
        buf[i] = (uint8_t)(1 + rnd() % 255);
    }
    buf[PLAT_RX_FRAME_CAP - 1] = 0;
    plat_frame_t f;
    CHECK(split_one(buf, PLAT_RX_FRAME_CAP, &f), "cap frame splits");
    CHECK(f.len == PLAT_RX_FRAME_CAP && memcmp(f.bytes, buf, PLAT_RX_FRAME_CAP) == 0,
          "a frame of exactly %u bytes passes verbatim", PLAT_RX_FRAME_CAP);

    /* One byte more: a stand-in, with the same verdict. */
    for (unsigned i = 0; i < PLAT_RX_FRAME_CAP; i++) {
        buf[i] = (uint8_t)(1 + rnd() % 255);
    }
    buf[PLAT_RX_FRAME_CAP] = 0;
    CHECK(split_one(buf, PLAT_RX_FRAME_CAP + 1, &f), "cap+1 frame splits");
    CHECK(f.len < PLAT_RX_FRAME_CAP + 1, "cap+1 frame is replaced");
    same_verdict(buf, PLAT_RX_FRAME_CAP + 1, &f, "cap+1 random");
}

/* The streaming decode agrees with the core on every length, short ones
 * included: the stand-in of any frame has the frame's verdict. */
static void test_stream_matches_core(void)
{
    uint8_t frame[700];
    for (unsigned iter = 0; iter < 200000; iter++) {
        size_t m = rnd() % 300;
        int style = (int)(rnd() % 4);
        for (size_t i = 0; i < m; i++) {
            uint32_t r = rnd();
            if (style == 0) {
                frame[i] = (uint8_t)(1 + r % 255);
            } else if (style == 1) {
                frame[i] = (uint8_t)(1 + r % 8);            /* short blocks */
            } else if (style == 2) {
                frame[i] = (r % 16 == 0) ? 0xFF : (uint8_t)(1 + r % 255);
            } else {
                frame[i] = (uint8_t)(1 + r % 30);
            }
        }
        frame[m] = 0;
        plat_cobs_stream_t st;
        plat_cobs_stream_init(&st);
        for (size_t i = 0; i < m; i++) {
            plat_cobs_stream_byte(&st, frame[i]);
        }
        plat_frame_t f;
        plat_cobs_stream_standin(&st, &f);
        bc_frame_t a, b;
        int ra = bc_decode_frame(frame, m + 1, &a);
        int rb = bc_decode_frame(f.bytes, f.len, &b);
        /* A short frame that decodes OK has no stand-in equivalent: the
         * stand-in keeps only the verdict class. Only error verdicts and
         * over-long frames go through the stand-in in the firmware. */
        if (ra == BC_OK) {
            CHECK(rb == BC_E_BAD_LENGTH || rb == BC_E_UNKNOWN_TYPE,
                  "a valid frame's stand-in is %d", rb);
            continue;
        }
        if (ra == BC_E_BAD_VERSION) {
            CHECK(rb == ra && a.seq == b.seq && a.type == b.type, "bad_version kept");
            continue;
        }
        if (ra == BC_E_BAD_LENGTH || ra == BC_E_BAD_ARG || ra == BC_E_UNKNOWN_TYPE) {
            /* bad_arg needs the payload, which the stand-in drops; over the
             * cap, a frame is never bad_arg (its length is wrong first). */
            CHECK(a.has_header && b.has_header && a.seq == b.seq && a.type == b.type,
                  "header kept for verdict %d", ra);
            continue;
        }
        CHECK(ra == rb, "stream verdict %d, core %d, length %zu", rb, ra, m + 1);
        if (failures > 20) {
            return;
        }
    }
}

static void test_overlong_random(void)
{
    uint8_t frame[1200];
    for (unsigned iter = 0; iter < 50000; iter++) {
        size_t m = PLAT_RX_FRAME_CAP + rnd() % 1000;
        int style = (int)(rnd() % 3);
        for (size_t i = 0; i < m; i++) {
            uint32_t r = rnd();
            frame[i] = style == 0   ? (uint8_t)(1 + r % 255)
                       : style == 1 ? ((r % 8 == 0) ? 0xFF : (uint8_t)(1 + r % 255))
                                    : (uint8_t)(1 + r % 40);
        }
        frame[m] = 0;
        plat_frame_t f;
        CHECK(split_one(frame, m + 1, &f), "random over-long splits");
        same_verdict(frame, m + 1, &f, "random over-long");
        if (iter % 50 == 0) {
            same_tick(frame, m + 1, &f, "random over-long");
        }
        if (failures > 20) {
            return;
        }
    }
}

static void test_overlong_crafted(void)
{
    uint8_t frame[2400];
    const uint8_t types[] = {BC_T_HELLO, BC_T_SESSION, BC_T_HEARTBEAT, BC_T_CODE, BC_T_DOSE,
                             BC_T_ACK, BC_T_HELLO_ACK, BC_T_SCALE, BC_T_STATE, BC_T_NACK,
                             0x00, 0x06, 0x7F, 0xFF};
    const uint8_t vers[] = {1, 0, 2, 0xFF};
    unsigned n_header = 0;
    for (unsigned v = 0; v < sizeof vers; v++) {
        for (unsigned t = 0; t < sizeof types; t++) {
            for (int zeros = 0; zeros < 2; zeros++) {
                size_t pay = 60 + rnd() % 1500;
                uint16_t seq = (uint16_t)rnd();
                size_t n = long_valid(vers[v], types[t], seq, pay, zeros, frame);
                plat_frame_t f;
                CHECK(split_one(frame, n, &f), "crafted splits");
                bc_frame_t a;
                int ra = bc_decode_frame(frame, n, &a);
                CHECK(a.has_header, "crafted frame passes its CRC (verdict %d)", ra);
                n_header += a.has_header;
                same_verdict(frame, n, &f, "crafted good-CRC");
                same_tick(frame, n, &f, "crafted good-CRC");

                /* The same frame with its CRC broken: silence, both ways. */
                size_t k = 1 + rnd() % (n - 2);
                uint8_t keep = frame[k];
                frame[k] = (uint8_t)(keep == 0x01 ? 0x02 : 0x01);
                if (split_one(frame, n, &f)) {
                    same_verdict(frame, n, &f, "crafted corrupted");
                    same_tick(frame, n, &f, "crafted corrupted");
                }
                frame[k] = keep;

                /* Truncated mid-block: a COBS error at the very end. */
                frame[n - 2] = 0xFE;    /* a block that runs past the end */
                CHECK(split_one(frame, n, &f), "truncated splits");
                same_verdict(frame, n, &f, "crafted truncated");
            }
        }
    }
    CHECK(n_header == 2 * sizeof vers * sizeof types, "all crafted frames had headers");
}

static void test_splitter_resets_between_frames(void)
{
    uint8_t stream[600];
    size_t w = 0;
    for (unsigned i = 0; i < 200; i++) {
        stream[w++] = (uint8_t)(1 + rnd() % 255);
    }
    stream[w++] = 0;
    bc_msg_t hb;
    memset(&hb, 0, sizeof hb);
    hb.type = BC_T_HEARTBEAT;
    size_t hn = bc_encode(&hb, 7, stream + w, sizeof stream - w);
    const uint8_t *hbf = stream + w;
    w += hn;

    plat_splitter_t sp;
    plat_splitter_init(&sp);
    plat_frame_t f;
    unsigned frames = 0;
    for (size_t i = 0; i < w; i++) {
        if (plat_splitter_push(&sp, stream[i], &f)) {
            frames++;
            if (frames == 2) {
                CHECK(f.len == hn && memcmp(f.bytes, hbf, hn) == 0,
                      "the frame after an over-long one passes verbatim");
            }
        }
    }
    CHECK(frames == 2, "two frames, got %u", frames);
    CHECK(sp.overlong_frames == 1, "one over-long frame counted, got %u", sp.overlong_frames);
}

static void test_rx_ring(void)
{
    static plat_rx_ring_t r;
    plat_rx_ring_init(&r);
    plat_frame_t f;
    memset(&f, 0, sizeof f);
    CHECK(plat_rx_ring_peek(&r) == NULL, "empty ring");
    for (unsigned i = 0; i < PLAT_RX_RING_LEN; i++) {
        f.len = (uint8_t)(i + 1);
        CHECK(plat_rx_ring_put(&r, &f), "put %u", i);
    }
    CHECK(plat_rx_ring_full(&r), "full after %u", PLAT_RX_RING_LEN);
    f.len = 99;
    CHECK(!plat_rx_ring_put(&r, &f), "put into a full ring fails");
    CHECK(r.drops == 1, "one drop counted");
    for (unsigned i = 0; i < PLAT_RX_RING_LEN; i++) {
        const plat_frame_t *p = plat_rx_ring_peek(&r);
        CHECK(p != NULL && p->len == i + 1, "frames come out in order");
        plat_rx_ring_pop(&r);
    }
    CHECK(plat_rx_ring_peek(&r) == NULL, "empty again");
    /* Many laps around the ring. */
    for (unsigned i = 0; i < 1000; i++) {
        f.len = (uint8_t)(i % 200 + 1);
        CHECK(plat_rx_ring_put(&r, &f), "lap put");
        const plat_frame_t *p = plat_rx_ring_peek(&r);
        CHECK(p != NULL && p->len == f.len, "lap order");
        plat_rx_ring_pop(&r);
    }
    plat_rx_ring_pop(&r);   /* popping an empty ring is harmless */
    CHECK(plat_rx_ring_peek(&r) == NULL && r.drops == 1, "pop on empty");
}

/* ---- TX -------------------------------------------------------------------- */

static void test_seq(void)
{
    plat_seq_t s;
    plat_seq_init(&s);
    bc_msg_t m;
    memset(&m, 0, sizeof m);
    m.type = BC_T_STATE;
    m.u.state.light = BC_LIGHT_AMBER_IDLE;
    uint8_t buf[BC_FRAME_MAX];
    for (uint32_t i = 0; i < 70000u; i++) {
        size_t n = plat_tx_frame(&s, &m, buf, sizeof buf);
        bc_frame_t f;
        int rc = bc_decode_frame(buf, n, &f);
        CHECK(rc == BC_OK && f.seq == (uint16_t)i, "frame %u has seq %u", i, f.seq);
        if (failures > 20) {
            return;
        }
    }
    CHECK(s.next == (uint16_t)70000u, "the counter wrapped at 2^16");

    /* A message bc_encode refuses takes no seq. */
    uint16_t before = s.next;
    bc_msg_t bad;
    memset(&bad, 0, sizeof bad);
    bad.type = 0x42;
    CHECK(plat_tx_frame(&s, &bad, buf, sizeof buf) == 0, "unknown type refused");
    CHECK(s.next == before, "a refused message takes no seq");
}

static void test_txq(void)
{
    static plat_txq_t q;
    plat_txq_init(&q);
    bc_msg_t m, out;
    memset(&m, 0, sizeof m);
    m.type = BC_T_ACK;
    for (unsigned i = 0; i < PLAT_TXQ_LEN; i++) {
        m.u.ack.seq = (uint16_t)i;
        CHECK(plat_txq_put(&q, &m), "txq put %u", i);
    }
    CHECK(!plat_txq_put(&q, &m) && q.drops == 1, "txq full: drop counted");
    for (unsigned i = 0; i < PLAT_TXQ_LEN; i++) {
        CHECK(plat_txq_get(&q, &out) && out.u.ack.seq == i, "txq order %u", i);
    }
    CHECK(!plat_txq_get(&q, &out), "txq empty");
}

/* ---- ADC sequence ---------------------------------------------------------- */

static void test_run_word(void)
{
    uint32_t w = 0;
    CHECK(plat_adc_run_word(w, false) == 0, "no change, no new word");
    w = plat_adc_run_word(w, true);
    CHECK((w & 1u) == 1 && (w >> 1) == 1, "first rise: gen 1, level 1");
    CHECK(plat_adc_run_word(w, true) == w, "steady");
    w = plat_adc_run_word(w, false);
    CHECK((w & 1u) == 0 && (w >> 1) == 2, "fall: gen 2");
}

static void test_sequence(void)
{
    plat_adc_seq_t s;
    plat_adc_seq_init(&s);
    uint32_t w = 0;
    CHECK(plat_adc_step(&s, w, 0) == 0 && s.phase == PLAT_ADC_IDLE, "idle stays idle");

    w = plat_adc_run_word(w, true);                    /* open */
    CHECK(plat_adc_step(&s, w, 3) == PLAT_ADC_ACT_START_CH0, "open: ch0 first");
    CHECK(s.phase == PLAT_ADC_WAIT_CH0, "waiting for ch0");
    plat_adc_ch0_started(&s, 3);
    CHECK(plat_adc_step(&s, w, 3) == 0, "ch1 waits for ch0's first conversion");
    CHECK(plat_adc_step(&s, w, 3) == 0, "still waiting");
    CHECK(plat_adc_step(&s, w, 4) == PLAT_ADC_ACT_START_CH1, "ch0 converted: ch1 starts");
    CHECK(s.phase == PLAT_ADC_RUN, "running");
    CHECK(plat_adc_step(&s, w, 9) == 0, "running steady");

    w = plat_adc_run_word(w, false);                   /* close */
    CHECK(plat_adc_step(&s, w, 9) == PLAT_ADC_ACT_STOP && s.phase == PLAT_ADC_IDLE, "close");
    CHECK(plat_adc_step(&s, w, 9) == 0, "closed stays closed");

    /* A close and an open between two passes: stop, then start again. */
    w = plat_adc_run_word(w, true);
    CHECK(plat_adc_step(&s, w, 9) == PLAT_ADC_ACT_START_CH0, "reopen");
    plat_adc_ch0_started(&s, 9);
    CHECK(plat_adc_step(&s, w, 10) == PLAT_ADC_ACT_START_CH1, "reopen: ch1");
    w = plat_adc_run_word(w, false);
    w = plat_adc_run_word(w, true);
    CHECK(plat_adc_step(&s, w, 10) == (PLAT_ADC_ACT_STOP | PLAT_ADC_ACT_START_CH0),
          "close and open in one gap: stop, then ch0 first again");
    plat_adc_ch0_started(&s, 10);
    CHECK(plat_adc_step(&s, w, 10) == 0, "the old ch0 count does not start ch1");

    /* A close while waiting for ch0. */
    w = plat_adc_run_word(w, false);
    CHECK(plat_adc_step(&s, w, 10) == PLAT_ADC_ACT_STOP && s.phase == PLAT_ADC_IDLE,
          "close before ch1 started");

    /* An open and a close between two passes, from idle: nothing to do. */
    w = plat_adc_run_word(w, true);
    w = plat_adc_run_word(w, false);
    CHECK(plat_adc_step(&s, w, 10) == 0 && s.phase == PLAT_ADC_IDLE, "open+close unseen");

    /* The ch0 count wraps. */
    w = plat_adc_run_word(w, true);
    CHECK(plat_adc_step(&s, w, 0xFFFFFFFFu) == PLAT_ADC_ACT_START_CH0, "open near wrap");
    plat_adc_ch0_started(&s, 0xFFFFFFFFu);
    CHECK(plat_adc_step(&s, w, 0) == PLAT_ADC_ACT_START_CH1, "ch0 count wraps");
}

/* ---- Pairing --------------------------------------------------------------- */

static void test_pairing(void)
{
    static plat_index_ring_t ix;
    static plat_sample_ring_t sm;
    plat_pair_t p;
    plat_index_ring_init(&ix);
    plat_sample_ring_init(&sm);
    plat_pair_init(&p);
    uint32_t index;
    int32_t ch0, ch1;
    uint8_t st;

    CHECK(!plat_pair_next(&p, &ix, &sm, 0, &index, &ch0, &ch1, &st), "nothing to pair");

    /* The sample first (the read beats the tick), then its index. */
    plat_sample_ring_put(&sm, 1, 10, 20);
    CHECK(!plat_pair_next(&p, &ix, &sm, 0, &index, &ch0, &ch1, &st),
          "a sample the tick has not reached waits");
    plat_index_ring_put(&ix, 1, 0);
    CHECK(plat_pair_next(&p, &ix, &sm, 1, &index, &ch0, &ch1, &st), "pairs");
    CHECK(index == 0 && ch0 == 10 && ch1 == 20 && st == 0, "Scale(0, 10, 20, 0)");

    /* The index first, then the sample. */
    plat_index_ring_put(&ix, 2, 1);
    CHECK(!plat_pair_next(&p, &ix, &sm, 2, &index, &ch0, &ch1, &st), "index waits");
    plat_sample_ring_put(&sm, 2, 11, 21);
    CHECK(plat_pair_next(&p, &ix, &sm, 2, &index, &ch0, &ch1, &st) && index == 1 && st == 0,
          "Scale(1)");

    /* A sample never read: its index is skipped, the next Scale says so. */
    plat_index_ring_put(&ix, 3, 2);
    plat_index_ring_put(&ix, 4, 3);
    plat_sample_ring_put(&sm, 4, 12, 22);
    CHECK(plat_pair_next(&p, &ix, &sm, 4, &index, &ch0, &ch1, &st), "pairs after a skip");
    CHECK(index == 3 && st == PLAT_SCALE_OVERRUN, "index 3 with overrun, got %u st %u",
          index, st);
    CHECK(p.skipped_total == 1, "one skipped index");
    plat_index_ring_put(&ix, 5, 4);
    plat_sample_ring_put(&sm, 5, 13, 23);
    CHECK(plat_pair_next(&p, &ix, &sm, 5, &index, &ch0, &ch1, &st) && st == 0,
          "overrun clears after one Scale");

    /* A sample with no index, the tick past it: no session, dropped. */
    plat_sample_ring_put(&sm, 6, 14, 24);
    CHECK(!plat_pair_next(&p, &ix, &sm, 6, &index, &ch0, &ch1, &st), "unindexed sample");
    CHECK(p.unindexed_total == 1, "dropped and counted");
    CHECK(!plat_pair_next(&p, &ix, &sm, 6, &index, &ch0, &ch1, &st), "rings empty");

    /* An unindexed sample in front of an indexed one. */
    plat_sample_ring_put(&sm, 7, 0, 0);
    plat_sample_ring_put(&sm, 8, 15, 25);
    plat_index_ring_put(&ix, 8, 5);
    CHECK(plat_pair_next(&p, &ix, &sm, 8, &index, &ch0, &ch1, &st) && index == 5 &&
              ch0 == 15 && st == 0,
          "the older unindexed sample is dropped, the next pairs");

    /* Tags wrap at 2^16. */
    plat_index_ring_put(&ix, 0xFFFF, 6);
    plat_sample_ring_put(&sm, 0xFFFF, 16, 26);
    CHECK(plat_pair_next(&p, &ix, &sm, 0xFFFF, &index, &ch0, &ch1, &st) && index == 6,
          "tag 0xFFFF");
    plat_sample_ring_put(&sm, 0x0000, 17, 27);
    CHECK(!plat_pair_next(&p, &ix, &sm, 0xFFFF, &index, &ch0, &ch1, &st),
          "tag 0 is newer than 0xFFFF: waits");
    plat_index_ring_put(&ix, 0x0000, 7);
    CHECK(plat_pair_next(&p, &ix, &sm, 0x0000, &index, &ch0, &ch1, &st) && index == 7,
          "tag 0 after the wrap");

    /* Clipped codes. */
    plat_index_ring_put(&ix, 1, 8);
    plat_sample_ring_put(&sm, 1, 0x7FFFFF, -0x800000);
    CHECK(plat_pair_next(&p, &ix, &sm, 1, &index, &ch0, &ch1, &st) &&
              st == (PLAT_SCALE_CH0_CLIP | PLAT_SCALE_CH1_CLIP),
          "both clipped, st %u", st);

    /* Flush: a skipped flag left from the last run does not reach the next. */
    plat_index_ring_put(&ix, 2, 9);
    plat_index_ring_put(&ix, 3, 10);
    plat_sample_ring_put(&sm, 3, 1, 1);
    p.skipped = true;
    plat_pair_flush(&p, &ix, &sm);
    CHECK(!p.skipped, "flush clears overrun");
    CHECK(!plat_pair_next(&p, &ix, &sm, 3, &index, &ch0, &ch1, &st), "flush empties");
    plat_index_ring_put(&ix, 4, 0);
    plat_sample_ring_put(&sm, 4, 1, 1);
    CHECK(plat_pair_next(&p, &ix, &sm, 4, &index, &ch0, &ch1, &st) && index == 0 && st == 0,
          "a new run starts clean");

    /* Ring overflow is counted. */
    for (unsigned i = 0; i < PLAT_SCALE_RING_LEN; i++) {
        CHECK(plat_index_ring_put(&ix, (uint16_t)i, i), "fill");
    }
    CHECK(!plat_index_ring_put(&ix, 0, 0) && ix.drops == 1, "index ring drop counted");
}

static void test_codes(void)
{
    const uint8_t pos[] = {0x7F, 0xFF, 0xFF};
    const uint8_t neg[] = {0x80, 0x00, 0x00};
    const uint8_t m1[] = {0xFF, 0xFF, 0xFF};
    const uint8_t one[] = {0x00, 0x00, 0x01};
    CHECK(plat_s24(pos) == 0x7FFFFF, "7FFFFFh");
    CHECK(plat_s24(neg) == -0x800000, "800000h");
    CHECK(plat_s24(m1) == -1, "FFFFFFh");
    CHECK(plat_s24(one) == 1, "000001h");
    CHECK(plat_scale_status(0, 0, false) == 0, "no flags");
    CHECK(plat_scale_status(0x7FFFFE, -0x7FFFFF, false) == 0, "near full scale is not clip");
    CHECK(plat_scale_status(-0x800000, 0, true) == (PLAT_SCALE_CH0_CLIP | PLAT_SCALE_OVERRUN),
          "ch0 clip + overrun");
    CHECK(plat_scale_status(0, 0x7FFFFF, false) == PLAT_SCALE_CH1_CLIP, "ch1 clip");
}

/* ---- Light ----------------------------------------------------------------- */

#define TPM (1000u / BC_TICK_US) /* ticks per ms */

static uint8_t light_at(uint8_t pattern, uint32_t ticks)
{
    plat_light_t l;
    plat_light_init(&l);
    uint8_t v = 0;
    for (uint32_t i = 0; i <= ticks; i++) {
        v = plat_light_step(&l, pattern);
    }
    return v;
}

static void test_light(void)
{
    CHECK(light_at(BC_LIGHT_OFF, 0) == 0 && light_at(BC_LIGHT_OFF, 12345) == 0, "OFF is dark");

    CHECK(light_at(BC_LIGHT_GREEN_SLOW, 0) == PLAT_LIGHT_G, "green on at 0");
    CHECK(light_at(BC_LIGHT_GREEN_SLOW, 1000 * TPM - 1) == PLAT_LIGHT_G, "green on to 1 s");
    CHECK(light_at(BC_LIGHT_GREEN_SLOW, 1000 * TPM) == 0, "green off at 1 s");
    CHECK(light_at(BC_LIGHT_GREEN_SLOW, 2000 * TPM - 1) == 0, "green off to 2 s");
    CHECK(light_at(BC_LIGHT_GREEN_SLOW, 2000 * TPM) == PLAT_LIGHT_G, "green on at 2 s");

    CHECK(light_at(BC_LIGHT_AMBER_IDLE, 0) == PLAT_LIGHT_A, "amber on at 0");
    CHECK(light_at(BC_LIGHT_AMBER_IDLE, 1900 * TPM - 1) == PLAT_LIGHT_A, "amber on to 1.9 s");
    CHECK(light_at(BC_LIGHT_AMBER_IDLE, 1900 * TPM) == 0, "amber heartbeat blink at 1.9 s");
    CHECK(light_at(BC_LIGHT_AMBER_IDLE, 2000 * TPM - 1) == 0, "dark to 2 s");
    CHECK(light_at(BC_LIGHT_AMBER_IDLE, 2000 * TPM) == PLAT_LIGHT_A, "amber again at 2 s");

    CHECK(light_at(BC_LIGHT_RED_FAST, 0) == PLAT_LIGHT_R, "red on at 0");
    CHECK(light_at(BC_LIGHT_RED_FAST, 125 * TPM - 1) == PLAT_LIGHT_R, "red on to 125 ms");
    CHECK(light_at(BC_LIGHT_RED_FAST, 125 * TPM) == 0, "red off at 125 ms");
    CHECK(light_at(BC_LIGHT_RED_FAST, 250 * TPM) == PLAT_LIGHT_R, "red on at 250 ms");
    CHECK(light_at(7, 0) == PLAT_LIGHT_R && light_at(7, 125 * TPM) == 0,
          "an unknown pattern shows as RED_FAST");

    /* A change of pattern starts the new one at its on phase. */
    plat_light_t l;
    plat_light_init(&l);
    for (uint32_t i = 0; i < 1500 * TPM; i++) {
        plat_light_step(&l, BC_LIGHT_GREEN_SLOW);
    }
    CHECK(plat_light_step(&l, BC_LIGHT_RED_FAST) == PLAT_LIGHT_R, "red starts on");
    CHECK(plat_light_step(&l, BC_LIGHT_GREEN_SLOW) == PLAT_LIGHT_G, "green starts on");

    /* Never more than one tier, never a dark OK state. */
    for (uint8_t pat = BC_LIGHT_GREEN_SLOW; pat <= BC_LIGHT_RED_FAST; pat++) {
        plat_light_init(&l);
        uint32_t lit = 0;
        for (uint32_t i = 0; i < 4000 * TPM; i++) {
            uint8_t v = plat_light_step(&l, pat);
            CHECK(v == 0 || v == PLAT_LIGHT_R || v == PLAT_LIGHT_G || v == PLAT_LIGHT_A,
                  "one tier at a time");
            lit += v != 0;
        }
        CHECK(lit > 0, "pattern %u lights", pat);
    }
}

int main(void)
{
    test_crc();
    test_short_frames_pass_verbatim();
    test_cap_boundary();
    test_stream_matches_core();
    test_overlong_random();
    test_overlong_crafted();
    test_splitter_resets_between_frames();
    test_rx_ring();
    test_seq();
    test_txq();
    test_run_word();
    test_sequence();
    test_pairing();
    test_codes();
    test_light();
    printf("%u checks, %u failures\n", checks, failures);
    return failures == 0 ? 0 : 1;
}
