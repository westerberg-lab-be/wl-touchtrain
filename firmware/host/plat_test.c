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
#include "plat_port.h"
#include "plat_rx.h"
#include "plat_tx.h"
#include "plat_vbus.h"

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
    bc_reset(&s, 0);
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
                CHECK(n > pay && n <= sizeof frame, "crafted frame is %zu bytes", n);
                if (n <= pay || n > sizeof frame) {
                    return;     /* also tells gcc 16 that frame[n - 2] is inside the frame */
                }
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

/* Protocol 3 (R114): a message the ring had no room for takes its number with
 * it, so the frames around it show how many are missing, and where. */
static void test_a_drop_shows_in_the_seq(void)
{
    static plat_txq_t q;
    plat_txq_init(&q);
    plat_seq_t s;
    plat_seq_init(&s);
    s.next = 0xFFF0u;                   /* and across the wrap */
    bc_msg_t m, out;
    memset(&m, 0, sizeof m);
    m.type = BC_T_ACK;
    uint16_t made = s.next;             /* the number each message is due */
    uint32_t sent = 0, dropped = 0;
    for (unsigned round = 0; round < 40; round++) {
        for (unsigned i = 0; i < PLAT_TXQ_LEN / 2 + round % 7; i++) {
            m.u.ack.seq = made++;
            dropped += !plat_txq_put(&q, &m);
        }
        for (unsigned i = 0; i < PLAT_TXQ_LEN / 2 && plat_txq_get(&q, &out); i++) {
            plat_seq_skip(&s, q.lost);
            uint8_t buf[BC_FRAME_MAX];
            size_t n = plat_tx_frame(&s, &out, buf, sizeof buf);
            bc_frame_t f;
            CHECK(bc_decode_frame(buf, n, &f) == BC_OK && f.seq == out.u.ack.seq,
                  "the message due %u went out as %u", out.u.ack.seq, f.seq);
            sent++;
        }
    }
    CHECK(dropped > 20 && sent > 500, "%u dropped, %u sent", dropped, sent);
    CHECK(q.drops == dropped, "drops are counted as before");
}

/* Protocol 3 (R112): what usb.c makes of the port at each poll. */
static void test_the_port_opens_and_closes(void)
{
    plat_port_t p;
    plat_port_init(&p);
    CHECK(plat_port_step(&p, false) == 0, "closed from the start");
    plat_port_fell(&p);
    CHECK(plat_port_step(&p, false) == 0, "a fall while closed is nothing");
    CHECK(plat_port_step(&p, true) == PLAT_PORT_OPENED, "opened");
    CHECK(plat_port_step(&p, true) == 0, "stays open");
    plat_port_fell(&p);
    CHECK(plat_port_step(&p, true) == (PLAT_PORT_CLOSED | PLAT_PORT_OPENED), "closed and opened again between two polls");
    CHECK(plat_port_step(&p, true) == 0, "told once");
    CHECK(plat_port_step(&p, false) == PLAT_PORT_CLOSED, "closed, though no fall was told (VBUS)");
    CHECK(plat_port_step(&p, false) == 0, "told once");
    CHECK(plat_port_step(&p, true) == PLAT_PORT_OPENED, "opened later");
    plat_port_fell(&p);
    CHECK(plat_port_step(&p, false) == PLAT_PORT_CLOSED, "closed");
    plat_port_fell(&p);
    CHECK(plat_port_step(&p, true) == PLAT_PORT_OPENED, "opened after a fall while closed: no second closing");
}

/* Protocol 3 (R112): nothing that came before the port closed reaches the
 * tick after it, and the tick hears of each closing. */
static void test_the_ring_across_a_closing(void)
{
    static plat_rx_ring_t r;
    plat_rx_ring_init(&r);
    plat_frame_t f = {.len = 1};
    bool closed = true;
    CHECK(plat_rx_ring_next(&r, &closed) == NULL && !closed, "nothing yet");
    for (uint8_t i = 0; i < 3; i++) {
        f.bytes[0] = i;
        plat_rx_ring_put(&r, &f);
    }
    const plat_frame_t *p = plat_rx_ring_next(&r, &closed);
    CHECK(p != NULL && p->bytes[0] == 0 && !closed, "open: the oldest");
    plat_rx_ring_pop(&r);
    plat_rx_ring_close(&r);
    CHECK(plat_rx_ring_next(&r, &closed) == NULL && closed, "closed: the two that waited are gone");
    CHECK(plat_rx_ring_next(&r, &closed) == NULL && !closed, "it is told once");
    f.bytes[0] = 7;
    plat_rx_ring_put(&r, &f);
    plat_rx_ring_close(&r);
    plat_rx_ring_close(&r);
    f.bytes[0] = 8;
    plat_rx_ring_put(&r, &f);
    p = plat_rx_ring_next(&r, &closed);
    CHECK(p != NULL && p->bytes[0] == 8 && closed, "closed and open again between two ticks");
    plat_rx_ring_pop(&r);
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

/* Revision 2 of the carrier (R123): no ADS1220, so nothing to wait for but the
 * clock. The wait stays, because note §7's offline rule counts on it. */
static void test_sequence(void)
{
    const uint32_t W = PLAT_ADC_START_WAIT_US;
    CHECK(W >= 49000u && W <= 51000u, "note §7: index 0 comes at least 49 ms after the open");
    plat_adc_seq_t s;
    plat_adc_seq_init(&s);
    uint32_t w = 0;
    CHECK(plat_adc_step(&s, w, 0) == 0 && s.phase == PLAT_ADC_IDLE, "idle stays idle");

    w = plat_adc_run_word(w, true);                    /* open */
    CHECK(plat_adc_step(&s, w, 700) == 0, "open: nothing starts yet");
    CHECK(s.phase == PLAT_ADC_WAIT, "waiting");
    CHECK(plat_adc_step(&s, w, 700) == 0, "no time has passed");
    CHECK(plat_adc_step(&s, w, 700 + W - 1) == 0, "one microsecond short");
    CHECK(plat_adc_step(&s, w, 700 + W) == PLAT_ADC_ACT_START_CH1, "the wait is over: ch1 starts");
    CHECK(s.phase == PLAT_ADC_RUN, "running");
    CHECK(plat_adc_step(&s, w, 700 + 3 * W) == 0, "running steady");

    uint32_t t = 1000000;
    w = plat_adc_run_word(w, false);                   /* close */
    CHECK(plat_adc_step(&s, w, t) == PLAT_ADC_ACT_STOP && s.phase == PLAT_ADC_IDLE, "close");
    CHECK(plat_adc_step(&s, w, t + 2 * W) == 0, "closed stays closed");

    /* A close and an open between two passes: stop, then the whole wait again. */
    t = 2000000;
    w = plat_adc_run_word(w, true);
    CHECK(plat_adc_step(&s, w, t) == 0, "reopen");
    CHECK(plat_adc_step(&s, w, t + W + 5) == PLAT_ADC_ACT_START_CH1, "reopen: ch1");
    w = plat_adc_run_word(w, false);
    w = plat_adc_run_word(w, true);
    t = 3000000;
    CHECK(plat_adc_step(&s, w, t) == PLAT_ADC_ACT_STOP && s.phase == PLAT_ADC_WAIT,
          "close and open in one gap: stop, then wait");
    CHECK(plat_adc_step(&s, w, t + W - 1) == 0, "the old run's wait does not count");

    /* The same while still waiting: the wait begins again. */
    w = plat_adc_run_word(w, false);
    w = plat_adc_run_word(w, true);
    CHECK(plat_adc_step(&s, w, t + W) == PLAT_ADC_ACT_STOP && s.phase == PLAT_ADC_WAIT,
          "reopened while waiting");
    CHECK(plat_adc_step(&s, w, t + 2 * W - 1) == 0, "a new wait");
    CHECK(plat_adc_step(&s, w, t + 2 * W) == PLAT_ADC_ACT_START_CH1, "a new wait, over");

    /* A close while waiting. */
    w = plat_adc_run_word(w, false);
    plat_adc_step(&s, w, t);
    w = plat_adc_run_word(w, true);
    plat_adc_step(&s, w, t);
    w = plat_adc_run_word(w, false);
    CHECK(plat_adc_step(&s, w, t + 10) == PLAT_ADC_ACT_STOP && s.phase == PLAT_ADC_IDLE,
          "close before ch1 started");

    /* An open and a close between two passes, from idle: nothing to do. */
    w = plat_adc_run_word(w, true);
    w = plat_adc_run_word(w, false);
    CHECK(plat_adc_step(&s, w, t + 10) == 0 && s.phase == PLAT_ADC_IDLE, "open+close unseen");

    /* The microsecond clock wraps during the wait. */
    w = plat_adc_run_word(w, true);
    CHECK(plat_adc_step(&s, w, 0xFFFFFF00u) == 0, "open near the wrap");
    CHECK(plat_adc_step(&s, w, 0u) == 0, "wrapped: 256 us have passed");
    CHECK(plat_adc_step(&s, w, W - 0x100u) == PLAT_ADC_ACT_START_CH1, "the clock wraps");
}

/* ---- Pairing --------------------------------------------------------------- */

static void test_start_valid_and_reads(void)
{
    plat_adc_seq_t s;
    plat_adc_seq_init(&s);
    uint32_t w = plat_adc_run_word(0, true);
    plat_adc_step(&s, w, 0);
    CHECK(plat_adc_step(&s, w, PLAT_ADC_START_WAIT_US) == PLAT_ADC_ACT_START_CH1, "start ch1");
    CHECK(plat_adc_start_valid(&s, w), "the word the step acted on");
    uint32_t closed = plat_adc_run_word(w, false);
    CHECK(!plat_adc_start_valid(&s, closed), "a close since: abandon");
    CHECK(!plat_adc_start_valid(&s, plat_adc_run_word(closed, true)),
          "a close and an open since: abandon");

    CHECK(plat_m02_reads(5, 5) == 0, "an uncounted edge is not read");
    CHECK(plat_m02_reads(6, 5) == 1, "one counted edge, one read");
    CHECK(plat_m02_reads(7, 5) == 2, "an edge missed: read twice");
    CHECK(plat_m02_reads(0, 0xFFFF) == 1, "across the wrap");
    CHECK(plat_m02_reads(1, 0xFFFF) == 2, "missed, across the wrap");
}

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

    /* A new run: tags run on, index 0 begins it. An overrun flag left by
     * the old run's last index (never read) does not reach index 0. */
    uint32_t skipped0 = p.skipped_total, unindexed0 = p.unindexed_total;
    plat_index_ring_put(&ix, 2, 9);
    plat_index_ring_put(&ix, 3, 10);    /* the old run's last: never read */
    plat_sample_ring_put(&sm, 2, 1, 1);
    CHECK(plat_pair_next(&p, &ix, &sm, 3, &index, &ch0, &ch1, &st) && index == 9 && st == 0,
          "old run's index 9");
    CHECK(!plat_pair_next(&p, &ix, &sm, 3, &index, &ch0, &ch1, &st), "index 10 waits");
    plat_sample_ring_put(&sm, 4, 0, 0);     /* a stray's sample: tag 4, no index */
    plat_index_ring_put(&ix, 5, 0);         /* the new run's index 0 */
    plat_sample_ring_put(&sm, 5, 2, 2);
    CHECK(plat_pair_next(&p, &ix, &sm, 5, &index, &ch0, &ch1, &st) && index == 0 && ch0 == 2,
          "the new run's index 0 pairs with its own edge");
    CHECK(st == 0, "index 0 carries no overrun from the old run, st %u", st);
    CHECK(p.skipped_total == skipped0 + 1 && p.unindexed_total == unindexed0 + 1,
          "the old index skipped, the stray's sample dropped");
    plat_index_ring_init(&ix);
    plat_sample_ring_init(&sm);
    plat_index_ring_put(&ix, 6, 0);         /* a run whose index 0 is never read */
    plat_index_ring_put(&ix, 7, 1);
    plat_sample_ring_put(&sm, 7, 3, 3);
    CHECK(plat_pair_next(&p, &ix, &sm, 7, &index, &ch0, &ch1, &st) && index == 1 &&
              st == PLAT_SCALE_OVERRUN,
          "index 1 after a lost index 0 still says overrun");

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

/* ---- Ruling R32: ch1's runs, end to end -------------------------------------------
 *
 * A board model, stepped every microsecond: the real core (bc_tick), the
 * real plat_adc_step, plat_adc_start_valid, plat_m02_reads and pairing, and
 * a model of what main.c and adc.c do with them, in their order (the tick;
 * adc_tick_apply; adc_act and m02_start; the DRDY interrupt; the loop). The
 * ADS131M02 follows SBAS853A as adc.c cites it: 4 ms conversions once woken
 * configured; SYNC/RESET low restarts the filter and, after 250 us, resets
 * the part, which then holds DRDY low; out of reset it converts at the
 * default rate 323 us later unless put in standby. What the datasheet does
 * not say, the model takes at its worst: DRDY falls when SYNC/RESET falls,
 * or when the reset begins (a mode per scenario).
 *
 * Every falling edge the recorder would see is logged with what made it.
 * The checks apply note §7's offline rule to that log and to the Scales the
 * loop sent: every Scale must land on the edge of the conversion whose data
 * it carries, every other edge must be a stray within 1 ms after a close,
 * at most two per close, and no edge may be at the wrong rate.
 */

#define BM_TICK 100u
#define BM_DELTA 6u             /* the tick, from its counter read to the hold */
#define BM_PASS 40u             /* a main-loop pass */
#define BM_PERIOD 4000u         /* ch1, 250 SPS */
#define BM_TRSL 250u            /* SYNC/RESET low this long resets (2048 tCLKIN) */
#define BM_SETTLE_DEFAULT 323u  /* out of reset: first default-rate DRDY */
#define BM_PERIOD_DEFAULT 250u  /* OSR 1024 */
#define BM_MAX 8192u

enum { BM_CONV, BM_STRAY, BM_WRONG };
enum { BM_OFF, BM_DEFAULT, BM_STANDBY, BM_RUN };

typedef struct {
    uint64_t t;
    uint8_t kind;
    uint32_t conv;
} bm_edge_t;

typedef struct {
    uint64_t t;
    bool open;
    bool nudge;                 /* close on the tick a ch1 conversion follows by
                                   BM_DELTA / 2: inside the close's window */
} bm_frame_t;

typedef struct {
    uint64_t now;
    /* the ADS131M02 */
    bool sync_high, in_reset, configured, drdy_high;
    uint64_t sync_fell_at, next_conv, wake_jitter;
    int mode, stray_mode;
    bool align;                 /* conversions 3 us after a tick: windows can hit */
    uint32_t conv_seq, latest;
    /* the edge counter and the DRDY interrupt */
    bool count_on, irq;
    uint16_t count, last_tag;
    /* the tick and the core */
    bc_state_t core;
    bc_outputs_t out;
    bool in_tick;
    uint64_t tick_end;
    uint16_t e, drdy_seen, tick_tag;
    uint32_t run_word;
    uint16_t seq_no;
    unsigned session;
    uint64_t open_at[64], close_at[64];
    /* the loop */
    plat_adc_seq_t seq;
    plat_index_ring_t ix;
    plat_sample_ring_t sm;
    plat_pair_t pair;
    uint64_t main_next, stall_from, stall_to;
    int start_step;
    uint64_t start_at;
    bool start_go, bank_off;
    /* the script */
    bm_frame_t frames[64];
    unsigned nframes, next_frame;
    /* what happened */
    bm_edge_t edges[BM_MAX];
    unsigned nedges;
    struct { uint32_t index; unsigned session; } assigns[BM_MAX];
    unsigned nassigns;
    struct { uint32_t index, conv; uint8_t status; } scales[BM_MAX];
    unsigned nscales;
    unsigned wrong, aborts;
    unsigned window_hits;       /* edges counted between a closing tick's read
                                   and its hold */
} board_t;

static void bm_init(board_t *b, int stray_mode)
{
    memset(b, 0, sizeof *b);
    bc_reset(&b->core, 0);
    plat_adc_seq_init(&b->seq);
    plat_index_ring_init(&b->ix);
    plat_sample_ring_init(&b->sm);
    plat_pair_init(&b->pair);
    b->in_reset = true;         /* adc_init: held in reset from boot */
    b->mode = BM_OFF;
    b->stray_mode = stray_mode;
    b->stall_from = b->stall_to = 0;
}

static void bm_fall(board_t *b, uint8_t kind, uint32_t conv)
{
    if (b->nedges < BM_MAX) {
        b->edges[b->nedges++] = (bm_edge_t){b->now, kind, conv};
    }
    b->wrong += kind == BM_WRONG;
    if (b->count_on) {
        b->count++;
    }
    b->irq = true;
    b->drdy_high = false;
}

/* adc.c's m02_hold: the counter off, then SYNC/RESET low. */
static void bm_hold(board_t *b)
{
    b->count_on = false;
    if (b->sync_high) {
        b->sync_high = false;
        b->sync_fell_at = b->now;
        if (b->stray_mode == 1 && b->drdy_high && !b->in_reset) {
            bm_fall(b, BM_STRAY, 0);
        }
    }
}

static void bm_adc(board_t *b)
{
    if (!b->sync_high && !b->in_reset && b->now - b->sync_fell_at >= BM_TRSL) {
        b->in_reset = true;
        b->mode = BM_OFF;
        b->configured = false;
        if (b->drdy_high) {
            bm_fall(b, BM_STRAY, 0);
        }
    }
    if (b->sync_high && (b->mode == BM_RUN || b->mode == BM_DEFAULT) &&
        b->now >= b->next_conv) {
        bool right = b->mode == BM_RUN && b->configured;
        b->latest = ++b->conv_seq;
        bm_fall(b, right ? BM_CONV : BM_WRONG, b->latest);
        b->next_conv += right ? BM_PERIOD : BM_PERIOD_DEFAULT;
    }
}

static void bm_tick_begin(board_t *b)
{
    bc_inputs_t in;
    memset(&in, 0, sizeof in);
    in.now_us = b->now;
    b->e = b->count;
    in.adc_drdy = b->e != b->drdy_seen;
    b->drdy_seen = b->e;
    uint8_t frame[BC_FRAME_MAX];
    const bm_frame_t *due = b->next_frame < b->nframes ? &b->frames[b->next_frame] : NULL;
    if (due != NULL && due->t <= b->now && due->nudge && b->mode == BM_RUN && b->align &&
        b->next_conv != b->now + BM_DELTA / 2) {
        due = NULL;             /* wait for the tick a conversion follows */
    }
    if (due != NULL && due->t <= b->now) {
        const bm_frame_t *f = &b->frames[b->next_frame++];
        bc_msg_t m;
        memset(&m, 0, sizeof m);
        m.type = BC_T_SESSION;
        m.u.session.open = f->open;
        in.rx_len = bc_encode(&m, b->seq_no++, frame, sizeof frame);
        in.rx_frame = frame;
    }
    bool was = b->core.session;
    bc_tick(&b->core, &in, &b->out);
    if (!was && b->core.session && b->session + 1 < 64) {
        b->open_at[++b->session] = b->now;
    }
    if (was && !b->core.session) {
        b->close_at[b->session] = b->now;
    }
    b->in_tick = true;
    b->tick_end = b->now + BM_DELTA;
}

static void bm_tick_end(board_t *b)
{
    b->window_hits += !b->out.adc_run && b->count_on && b->count != b->e;
    if (!b->out.adc_run) {
        bm_hold(b);             /* adc_tick_apply */
    }
    if (b->out.has_scale_index) {
        plat_index_ring_put(&b->ix, b->e, b->out.scale_index);
        if (b->nassigns < BM_MAX) {
            b->assigns[b->nassigns].index = b->out.scale_index;
            b->assigns[b->nassigns++].session = b->session;
        }
    }
    b->tick_tag = b->e;
    b->run_word = plat_adc_run_word(b->run_word, b->out.adc_run);
    b->in_tick = false;
}

static void bm_isr(board_t *b)
{
    b->irq = false;
    uint16_t tag = b->count;
    unsigned reads = plat_m02_reads(tag, b->last_tag);
    if (reads == 0) {
        return;
    }
    uint32_t data = b->in_reset ? 0xFFFFFFu : b->latest;
    if (!b->in_reset) {
        b->drdy_high = true;
    }
    plat_sample_ring_put(&b->sm, tag, 0, (int32_t)data);
    b->last_tag = tag;
}

static void bm_pair(board_t *b)
{
    uint32_t index;
    int32_t ch0, ch1;
    uint8_t st;
    while (plat_pair_next(&b->pair, &b->ix, &b->sm, b->tick_tag, &index, &ch0, &ch1, &st)) {
        if (b->nscales < BM_MAX) {
            b->scales[b->nscales].index = index;
            b->scales[b->nscales].conv = (uint32_t)ch1;
            b->scales[b->nscales++].status = st;
        }
    }
}

/* adc.c's m02_start, a step at a time: the tick runs between the steps. */
static void bm_start_step(board_t *b)
{
    switch (b->start_step) {
    case 1:     /* hold, then wait tw(RSL) with margin */
        bm_hold(b);
        b->start_at = b->now + 1000u;
        b->start_step = 2;
        break;
    case 2:     /* masked: out of reset, into standby */
        b->bank_off = true;
        b->start_go = plat_adc_start_valid(&b->seq, b->run_word);
        if (b->start_go) {
            if (b->in_reset) {
                b->in_reset = false;
                b->mode = BM_DEFAULT;
                b->drdy_high = true;
                b->next_conv = b->now + BM_SETTLE_DEFAULT;
            } else {
                b->next_conv = b->now + BM_PERIOD;      /* a sync, not a reset */
            }
            b->sync_high = true;
            b->mode = BM_STANDBY;
        }
        b->start_at = b->now + 25u;
        b->start_step = 3;
        break;
    case 3:     /* configure; a close may come meanwhile */
        if (b->start_go && b->sync_high && !b->in_reset) {
            b->configured = true;
        }
        b->start_at = b->now + 70u;
        b->start_step = 4;
        break;
    case 4:     /* masked: count, then wake */
        b->start_go = b->start_go && plat_adc_start_valid(&b->seq, b->run_word);
        if (b->start_go) {
            b->irq = false;
            b->last_tag = b->count;
            b->count_on = true;
            if (b->mode == BM_STANDBY && b->sync_high) {
                b->mode = BM_RUN;
                b->next_conv = b->now + BM_PERIOD + b->wake_jitter;
                if (b->align) {
                    b->next_conv += (BM_TICK + BM_DELTA / 2 - b->next_conv % BM_TICK) % BM_TICK;
                }
            }
        }
        b->aborts += !b->start_go;
        b->bank_off = false;
        b->start_step = 0;
        b->main_next = b->now + BM_PASS;
        break;
    }
}

static void bm_main(board_t *b)
{
    if (b->start_step != 0) {
        if (b->now >= b->start_at) {
            bm_start_step(b);
        }
        return;
    }
    if (b->now < b->main_next || (b->now >= b->stall_from && b->now < b->stall_to)) {
        return;
    }
    uint32_t act = plat_adc_step(&b->seq, b->run_word, (uint32_t)b->now);
    if (act & PLAT_ADC_ACT_STOP) {
        bm_hold(b);
    }
    if (act & PLAT_ADC_ACT_START_CH1) {
        b->start_step = 1;
        b->start_at = b->now;
        return;
    }
    bm_pair(b);
    b->main_next = b->now + BM_PASS;
}

static void bm_run(board_t *b, uint64_t until)
{
    for (; b->now < until; b->now++) {
        bm_adc(b);
        if (b->in_tick && b->now >= b->tick_end) {
            bm_tick_end(b);
        }
        if (!b->in_tick && b->now % BM_TICK == 0) {
            bm_tick_begin(b);
        }
        if (b->irq && !b->in_tick && !b->bank_off) {
            bm_isr(b);
        }
        if (!b->in_tick) {
            bm_main(b);
        }
    }
}

static void bm_frame(board_t *b, uint64_t t, bool open, bool nudge)
{
    if (b->nframes < 64) {
        b->frames[b->nframes++] = (bm_frame_t){t, open, nudge};
    }
}

/* The first edge at or after t, or nedges. */
static unsigned bm_first_edge(const board_t *b, uint64_t t)
{
    unsigned i = 0;
    while (i < b->nedges && b->edges[i].t < t) {
        i++;
    }
    return i;
}

/* Note §7's rule, then everything R32 asks of it. */
static void bm_check(board_t *b, const char *name)
{
    CHECK(b->nedges < BM_MAX && b->nassigns < BM_MAX && b->nscales < BM_MAX,
          "%s: logs overflowed", name);
    CHECK(b->wrong == 0, "%s: %u wrong-rate edges", name, b->wrong);
    CHECK(b->nscales == b->nassigns, "%s: %u Scales for %u indices", name, b->nscales,
          b->nassigns);

    static bool paired[BM_MAX];
    memset(paired, 0, sizeof paired);
    unsigned first[64];
    for (unsigned s = 1; s <= b->session; s++) {
        /* The session's first ch1 edge: the first edge >= 30 ms after the
         * open's send instant, which is 0..20 ms before the bridge acted on
         * it: the same edge for either end. */
        unsigned f = bm_first_edge(b, b->open_at[s] + 10000u);
        CHECK(f == bm_first_edge(b, b->open_at[s] + 30000u),
              "%s: session %u: an edge between 10 and 30 ms after its open", name, s);
        first[s] = f;
    }

    uint32_t prev_index = 0;
    for (unsigned k = 0; k < b->nscales && k < b->nassigns; k++) {
        unsigned s = b->assigns[k].session;
        uint32_t i = b->scales[k].index;
        CHECK(i == b->assigns[k].index, "%s: Scale %u has index %u, the core gave %u", name, k,
              i, b->assigns[k].index);
        CHECK(i == 0 || i == prev_index + 1, "%s: session %u: index %u after %u", name, s, i,
              prev_index);
        prev_index = i;
        CHECK(b->scales[k].status == 0, "%s: session %u index %u: status %u", name, s, i,
              b->scales[k].status);
        unsigned at = first[s] + i;
        bool ok = at < b->nedges && b->edges[at].kind == BM_CONV &&
                  b->edges[at].conv == b->scales[k].conv;
        CHECK(ok, "%s: session %u index %u (conversion %u) is not on edge %u", name, s, i,
              b->scales[k].conv, at);
        if (ok) {
            paired[at] = true;
            CHECK(b->close_at[s] == 0 || b->edges[at].t <= b->close_at[s],
                  "%s: session %u index %u after its close", name, s, i);
            if (i == 0) {
                CHECK(b->edges[at].t >= b->open_at[s] + 49000u,
                      "%s: session %u: index 0 %llu us after its open", name, s,
                      (unsigned long long)(b->edges[at].t - b->open_at[s]));
                CHECK(at == 0 || b->edges[at].t - b->edges[at - 1].t >= 40000u,
                      "%s: session %u: index 0 without 40 ms of silence before it", name, s);
            }
        }
    }

    /* Every other edge: a stray, within 1 ms after a close, two per close
     * at most. */
    unsigned per_close[64] = {0};
    for (unsigned j = 0; j < b->nedges; j++) {
        if (paired[j]) {
            continue;
        }
        unsigned c = 0;
        for (unsigned s = 1; s <= b->session; s++) {
            if (b->close_at[s] != 0 && b->close_at[s] <= b->edges[j].t) {
                c = s;
            }
        }
        CHECK(c != 0 && b->edges[j].t - b->close_at[c] <= 1000u,
              "%s: edge %u at %llu us, kind %u: not a Scale's, not a close's stray", name, j,
              (unsigned long long)b->edges[j].t, b->edges[j].kind);
        if (c != 0) {
            per_close[c]++;
        }
    }
    for (unsigned s = 1; s <= b->session; s++) {
        CHECK(per_close[s] <= 2, "%s: session %u's close left %u strays", name, s,
              per_close[s]);
    }
}

/* Close any open session, let the loop drain, check. */
static void bm_finish(board_t *b, const char *name)
{
    uint64_t t = b->now + 1000u;
    if (b->core.session) {
        bm_frame(b, t, false, false);
    }
    bm_run(b, t + 300000u);
    bm_check(b, name);
}

static void bm_open_run_close(board_t *b, uint64_t open, uint64_t close, bool nudge)
{
    bm_frame(b, open, true, false);
    bm_frame(b, close, false, nudge);
}

static void test_r32(void)
{
    static board_t b;
    for (int mode = 0; mode < 2; mode++) {
        /* Two plain runs. */
        bm_init(&b, mode);
        bm_open_run_close(&b, 1000, 300000, false);
        bm_open_run_close(&b, 400000, 700000, false);
        bm_run(&b, 800000);
        bm_check(&b, "two runs");
        CHECK(b.nscales > 100, "two runs: %u Scales", b.nscales);

        /* A close with a conversion between the tick's counter read and its
         * hold: counted, unindexed, a stray. */
        bm_init(&b, mode);
        b.align = true;
        bm_open_run_close(&b, 1000, 200000, true);
        bm_open_run_close(&b, 300000, 500000, false);
        bm_run(&b, 600000);
        bm_check(&b, "edge in the close window");
        CHECK(b.window_hits == 1, "edge in the close window: %u hits", b.window_hits);

        /* A close and an open on consecutive ticks, the loop stalled across
         * both (and the old run's last Scales): one pass sees all of it.
         * Then the same with the edge in the
         * window, and with the open after the reset began (its stray after
         * the open). */
        static const uint64_t gaps[] = {100, 300, 1000};
        for (unsigned g = 0; g < 3; g++) {
            for (int nudge = 0; nudge < 2; nudge++) {
                bm_init(&b, mode);
                b.align = true;
                bm_frame(&b, 1000, true, false);
                bm_frame(&b, 200000, false, nudge);
                bm_frame(&b, 200000 + gaps[g], true, false);
                b.stall_from = 190000;  /* the old run's last Scales pending too */
                b.stall_to = 200000 + BM_PERIOD + gaps[g] + 2000;
                bm_run(&b, 400000);
                bm_finish(&b, "close+open in one pass");
                CHECK(b.window_hits == (unsigned)nudge, "close+open: %u window hits",
                      b.window_hits);
                CHECK(b.close_at[1] + gaps[g] >= b.open_at[2] || nudge,
                      "close+open: the open came %llu us after the close",
                      (unsigned long long)(b.open_at[2] - b.close_at[1]));
                CHECK(b.session == 2 && b.nscales > 50, "close+open: %u sessions, %u Scales",
                      b.session, b.nscales);
            }
        }

        /* A close mid-start, between the release and the wake: the start is
         * abandoned and the next one goes from reset. */
        for (int step = 2; step <= 4; step++) {
            bm_init(&b, mode);
            bm_frame(&b, 1000, true, false);
            while (b.start_step != step && b.now < 200000) {
                bm_run(&b, b.now + 1);
            }
            uint64_t t = (b.now / BM_TICK + 1) * BM_TICK;
            bm_frame(&b, t, false, false);
            bm_frame(&b, t + BM_TICK, true, false);
            bm_run(&b, t + 200000);
            bm_finish(&b, "close mid-start");
            CHECK(step == 2 || b.aborts == 1, "close mid-start: %u aborts", b.aborts);
        }

        /* A close after the wake, before the first conversion: a session
         * with no Scale, its reset's stray after a long silence; then an
         * open on the next tick. */
        bm_init(&b, mode);
        bm_frame(&b, 1000, true, false);
        while (!b.count_on && b.now < 200000) {
            bm_run(&b, b.now + 1);
        }
        uint64_t t = (b.now / BM_TICK + 1) * BM_TICK;
        bm_frame(&b, t, false, false);
        bm_frame(&b, t + BM_TICK, true, false);
        bm_run(&b, t + 200000);
        bm_finish(&b, "close before the first edge");
    }

    /* Random scripts: opens and closes at short, mid-start and long gaps,
     * loop stalls, edges in close windows, both stray modes. */
    for (unsigned n = 0; n < 60; n++) {
        bm_init(&b, (int)(rnd() & 1u));
        b.wake_jitter = rnd() % 200u;
        b.align = (rnd() & 1u) != 0;
        uint64_t t = 1000;
        bool open = false;
        for (unsigned k = 0; k < 8; k++) {
            uint32_t r = rnd() % 3u;
            uint64_t gap = r == 0 ? 100u + rnd() % 900u
                         : r == 1 ? 40000u + rnd() % 20000u
                                  : 60000u + rnd() % 150000u;
            t += gap - gap % BM_TICK;
            bm_frame(&b, t, !open, open && (rnd() & 1u));
            if (rnd() % 4u == 0) {
                b.stall_from = t - 50u - rnd() % 8000u;
                b.stall_to = t + 100u + rnd() % 3000u;
            }
            open = !open;
            bm_run(&b, t + 50);
        }
        bm_run(&b, t + 1000);
        bm_finish(&b, "random");
    }
}

/* ---- Ruling R34: VBUS_SENSE gates the D+ pull-up ------------------------------ */

static void test_vbus(void)
{
    plat_vbus_t v;
    const uint32_t D = PLAT_VBUS_DEBOUNCE_US;

    /* From reset: off, and staying off while VBUS is absent. */
    plat_vbus_init(&v, 1000);
    CHECK(!v.on, "off from reset");
    for (uint32_t t = 1000; t < 1000 + 3 * D; t += 37) {
        CHECK(plat_vbus_step(&v, false, t) == PLAT_VBUS_NONE, "no host: no connect");
    }

    /* VBUS comes: connect once, exactly when it has held D. */
    uint32_t t0 = 100000;
    CHECK(plat_vbus_step(&v, true, t0) == PLAT_VBUS_NONE, "first high sample");
    CHECK(plat_vbus_step(&v, true, t0 + D - 1) == PLAT_VBUS_NONE, "held D - 1 us: not yet");
    CHECK(plat_vbus_step(&v, true, t0 + D) == PLAT_VBUS_CONNECT && v.on, "held D: connect");
    CHECK(plat_vbus_step(&v, true, t0 + 2 * D) == PLAT_VBUS_NONE, "connect is reported once");

    /* Glitches shorter than D change nothing, either way. */
    uint32_t t = t0 + 3 * D;
    CHECK(plat_vbus_step(&v, false, t) == PLAT_VBUS_NONE, "dip starts");
    CHECK(plat_vbus_step(&v, false, t + D - 1) == PLAT_VBUS_NONE, "dip of D - 1 us");
    CHECK(plat_vbus_step(&v, true, t + D - 1 + 1) == PLAT_VBUS_NONE && v.on, "dip ignored");
    CHECK(plat_vbus_step(&v, true, t + 3 * D) == PLAT_VBUS_NONE && v.on, "still on");

    /* Chatter restarts the clock: a level counts only after D unbroken. */
    t += 4 * D;
    for (unsigned k = 0; k < 21; k++) {     /* low and high in turn, ending high */
        CHECK(plat_vbus_step(&v, (k & 1u) != 0 ? false : true, t + k * (D / 4)) ==
                  PLAT_VBUS_NONE,
              "chatter %u", k);
    }
    CHECK(v.on, "chatter: unchanged");

    /* VBUS goes: disconnect once, after D. */
    t += 40 * D;
    CHECK(plat_vbus_step(&v, false, t) == PLAT_VBUS_NONE, "VBUS falls");
    CHECK(plat_vbus_step(&v, false, t + D) == PLAT_VBUS_DISCONNECT && !v.on, "disconnect");
    CHECK(plat_vbus_step(&v, false, t + 5 * D) == PLAT_VBUS_NONE, "disconnect once");

    /* Across the 32-bit microsecond wrap. */
    plat_vbus_init(&v, 0xFFFFF000u);
    CHECK(plat_vbus_step(&v, true, 0xFFFFF000u) == PLAT_VBUS_NONE, "high before the wrap");
    CHECK(plat_vbus_step(&v, true, 0xFFFFF000u + D - 1) == PLAT_VBUS_NONE, "wrap: not yet");
    CHECK(plat_vbus_step(&v, true, 0xFFFFF000u + D) == PLAT_VBUS_CONNECT, "wrap: connect");

    /* Randomised: the debounced level is the last level that held D unbroken,
     * and each change is reported exactly once. */
    plat_vbus_init(&v, 0);
    bool level = false, model_on = false;
    uint32_t since = 0;
    t = 0;
    for (unsigned k = 0; k < 200000; k++) {
        t += 1u + rnd() % 3000u;
        if (rnd() % 8u == 0) {
            level = !level;
        }
        bool was_raw = v.raw;
        int a = plat_vbus_step(&v, level, t);
        if (level != was_raw) {
            since = t;
        }
        int want = PLAT_VBUS_NONE;
        if (level == was_raw && level != model_on && t - since >= D) {
            model_on = level;
            want = level ? PLAT_VBUS_CONNECT : PLAT_VBUS_DISCONNECT;
        }
        if (a != want || v.on != model_on) {
            CHECK(false, "random step %u: got %d want %d", k, a, want);
            break;
        }
    }
    CHECK(true, "random debounce");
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
    test_a_drop_shows_in_the_seq();
    test_the_ring_across_a_closing();
    test_the_port_opens_and_closes();
    test_run_word();
    test_sequence();
    test_start_valid_and_reads();
    test_pairing();
    test_r32();
    test_vbus();
    test_codes();
    test_light();
    printf("%u checks, %u failures\n", checks, failures);
    return failures == 0 ? 0 : 1;
}
