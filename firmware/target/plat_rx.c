/*
 * plat_rx -- split the CDC byte stream into frames for the tick. See plat_rx.h.
 */
#include "plat_rx.h"

#include <string.h>

#include "bridge_core.h"

/* Producer and consumer run in different contexts (main loop, timer IRQ):
 * order the slot's bytes against the index that publishes them. */
#define PLAT_FENCE() __atomic_thread_fence(__ATOMIC_SEQ_CST)

/* ---- CRC-16/CCITT-FALSE ------------------------------------------------------ */

static uint16_t crc_byte(uint16_t crc, uint8_t b)
{
    uint32_t c = crc ^ ((uint32_t)b << 8);
    for (int k = 0; k < 8; k++) {
        c = (c & 0x8000u) ? ((c << 1) ^ 0x1021u) : (c << 1);
    }
    return (uint16_t)c;
}

uint16_t plat_crc16(const uint8_t *p, size_t n)
{
    uint16_t crc = 0xFFFFu;
    for (size_t i = 0; i < n; i++) {
        crc = crc_byte(crc, p[i]);
    }
    return crc;
}

/* ---- The streaming verdict ---------------------------------------------------- */

void plat_cobs_stream_init(plat_cobs_stream_t *st)
{
    memset(st, 0, sizeof *st);
    st->crc = 0xFFFFu;
}

/* One inner byte, as the core's inner_push: the CRC runs two bytes behind. */
static void inner_byte(plat_cobs_stream_t *st, uint8_t b)
{
    if (st->len >= 2) {
        st->crc = crc_byte(st->crc, st->tail[0]);
    }
    st->tail[0] = st->tail[1];
    st->tail[1] = b;
    if (st->len < sizeof st->head) {
        st->head[st->len] = b;
    }
    if (st->len < UINT32_MAX) {
        st->len++;
    }
}

/* One COBS byte (never 0x00: that ends the frame). The core's loop, one byte
 * at a time: a code byte opens a block of code-1 data bytes; a block shorter
 * than 0xFF is followed by a 0x00 in the inner frame, but only if another
 * block follows it. */
void plat_cobs_stream_byte(plat_cobs_stream_t *st, uint8_t b)
{
    if (st->cobs_err) {
        return;
    }
    if (b == 0) {
        st->cobs_err = true;    /* not reached through the splitter */
        return;
    }
    if (st->left == 0) {
        if (st->zero_due) {
            inner_byte(st, 0);
            st->zero_due = false;
        }
        st->code = b;
        st->left = (uint8_t)(b - 1u);
    } else {
        inner_byte(st, b);
        st->left--;
    }
    if (st->left == 0) {
        st->zero_due = st->code != 0xFFu;
    }
}

/* COBS-encode inner[0..n) into out->bytes, with its terminator. */
static void standin_encode(const uint8_t *inner, size_t n, plat_frame_t *out)
{
    size_t o = 1, code_at = 0;
    uint8_t code = 1;
    for (size_t i = 0; i < n; i++) {
        if (inner[i] == 0) {
            out->bytes[code_at] = code;
            code_at = o++;
            code = 1;
        } else {
            out->bytes[o++] = inner[i];
            code++;
        }
    }
    out->bytes[code_at] = code;
    out->bytes[o++] = 0;
    out->len = (uint8_t)o;
}

/* The verdict classes, in the core's order (bc_decode_frame):
 *   COBS    the COBS layer failed, or the frame ended inside a block;
 *   SHORT   fewer than 6 inner bytes;
 *   CRC     the CRC failed;
 *   HEADER  the CRC passed. The core then checks the version, the type and
 *           the length, all from the header and the inner length. Over the
 *           cap the inner frame is longer than BC_INNER_MAX, which no type
 *           allows, so the stand-in keeps the header and has an inner
 *           length of BC_INNER_MAX + 1: the same bad_version, unknown_type
 *           or bad_length, with the same seq and type. */
void plat_cobs_stream_standin(const plat_cobs_stream_t *st, plat_frame_t *out)
{
    memset(out, 0, sizeof *out);
    if (st->cobs_err || st->left != 0) {
        /* A code byte promising one data byte, then the end. */
        out->bytes[0] = 0x02;
        out->bytes[1] = 0x00;
        out->len = 2;
        return;
    }
    if (st->len < 6) {
        /* One empty block: no inner bytes. */
        out->bytes[0] = 0x01;
        out->bytes[1] = 0x00;
        out->len = 2;
        return;
    }
    uint8_t inner[BC_INNER_MAX + 1u];
    memset(inner, 0, sizeof inner);
    if ((uint16_t)(st->tail[0] | (st->tail[1] << 8)) != st->crc) {
        /* Six inner bytes whose CRC is wrong. */
        uint16_t bad = (uint16_t)~plat_crc16(inner, 4);
        inner[4] = (uint8_t)bad;
        inner[5] = (uint8_t)(bad >> 8);
        standin_encode(inner, 6, out);
        return;
    }
    memcpy(inner, st->head, sizeof st->head);
    size_t body = sizeof inner - 2u;
    uint16_t good = plat_crc16(inner, body);
    inner[body] = (uint8_t)good;
    inner[body + 1u] = (uint8_t)(good >> 8);
    standin_encode(inner, sizeof inner, out);
}

/* ---- The splitter ------------------------------------------------------------ */

void plat_splitter_init(plat_splitter_t *sp)
{
    memset(sp, 0, sizeof *sp);
    plat_cobs_stream_init(&sp->st);
}

bool plat_splitter_push(plat_splitter_t *sp, uint8_t b, plat_frame_t *out)
{
    if (b == 0) {
        if (sp->overlong) {
            plat_cobs_stream_standin(&sp->st, out);
            sp->overlong_frames++;
        } else {
            memcpy(out->bytes, sp->buf, sp->n);
            out->bytes[sp->n] = 0;
            out->len = (uint8_t)(sp->n + 1u);
        }
        sp->n = 0;
        sp->overlong = false;
        plat_cobs_stream_init(&sp->st);
        return true;
    }
    if (sp->overlong) {
        plat_cobs_stream_byte(&sp->st, b);
    } else if (sp->n < PLAT_RX_FRAME_CAP - 1u) {
        sp->buf[sp->n++] = b;
    } else {
        /* Past the cap: run what is held, and the rest as it comes, through
         * the streaming verdict. */
        sp->overlong = true;
        for (size_t i = 0; i < sp->n; i++) {
            plat_cobs_stream_byte(&sp->st, sp->buf[i]);
        }
        plat_cobs_stream_byte(&sp->st, b);
    }
    return false;
}

/* ---- The frame ring ------------------------------------------------------------ */

void plat_rx_ring_init(plat_rx_ring_t *r)
{
    memset(r, 0, sizeof *r);
}

bool plat_rx_ring_full(const plat_rx_ring_t *r)
{
    return r->put - r->take >= PLAT_RX_RING_LEN;
}

bool plat_rx_ring_put(plat_rx_ring_t *r, const plat_frame_t *f)
{
    if (plat_rx_ring_full(r)) {
        r->drops++;
        return false;
    }
    plat_frame_t *slot = &r->slot[r->put % PLAT_RX_RING_LEN];
    *slot = *f;
    slot->opening = r->closings;
    PLAT_FENCE();
    r->put++;
    return true;
}

const plat_frame_t *plat_rx_ring_peek(const plat_rx_ring_t *r)
{
    if (r->put == r->take) {
        return NULL;
    }
    PLAT_FENCE();
    return &r->slot[r->take % PLAT_RX_RING_LEN];
}

void plat_rx_ring_pop(plat_rx_ring_t *r)
{
    if (r->put == r->take) {
        return;
    }
    PLAT_FENCE();
    r->take++;
}

void plat_rx_ring_close(plat_rx_ring_t *r)
{
    PLAT_FENCE();
    r->closings++;
    PLAT_FENCE();
}

const plat_frame_t *plat_rx_ring_next(plat_rx_ring_t *r, bool *closed)
{
    uint32_t now = r->closings;
    *closed = now != r->told;
    r->told = now;
    PLAT_FENCE();
    const plat_frame_t *f = plat_rx_ring_peek(r);
    while (f != NULL && f->opening != now) {
        plat_rx_ring_pop(r);
        f = plat_rx_ring_peek(r);
    }
    return f;
}
