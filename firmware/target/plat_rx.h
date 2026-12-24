/*
 * plat_rx -- the host -> MCU byte stream, split into frames for the tick.
 *
 * Pure C: no SDK, no hardware. Built into the firmware and, for the tests,
 * on the host (firmware/host/Makefile, `make plat`).
 *
 * The CDC stream is split on 0x00. A frame of at most PLAT_RX_FRAME_CAP
 * bytes, terminator included, reaches the tick byte for byte. A longer frame
 * is not stored: its bytes are run through a streaming copy of the core's
 * COBS and CRC checks as they arrive, and at its 0x00 the tick is handed a
 * short stand-in frame that bc_decode_frame gives the same verdict as the
 * whole frame. The same error kind, and on an error after the CRC the same
 * header seq and type, so the tick answers it exactly as the oracle answers
 * the original (silence, or the same Nack). The core's decode cost grows
 * with the frame's length; this keeps every tick's frame short.
 *
 * Frames wait for the tick in a bounded single-producer, single-consumer
 * ring: the main loop puts, the tick takes at most one frame per tick.
 *
 * A closing of the port goes through the same ring (protocol 3, ruling R112):
 * the tick is told of it once, and never gets a frame that came before it.
 */
#ifndef PLAT_RX_H
#define PLAT_RX_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* The longest frame handed to the tick, terminator included. The longest
 * valid frame is BC_FRAME_MAX (25) bytes. */
#define PLAT_RX_FRAME_CAP 64u

/* Frames that may wait between ticks. */
#define PLAT_RX_RING_LEN 8u

typedef struct {
    uint8_t len;                        /* 1..PLAT_RX_FRAME_CAP, terminator included */
    uint8_t bytes[PLAT_RX_FRAME_CAP];
    uint32_t opening;                   /* the ring's: the closings before it came */
} plat_frame_t;

/* The streaming verdict of an over-long frame: the core's decode, one COBS
 * byte at a time, in fixed memory. */
typedef struct {
    bool cobs_err;          /* the COBS layer already failed */
    uint8_t code;           /* the current block's code byte */
    uint8_t left;           /* data bytes still due in the current block */
    bool zero_due;          /* the last block ended short: a 0x00 follows it
                               if another block starts */
    uint32_t len;           /* inner bytes so far (saturates) */
    uint16_t crc;           /* CRC over inner[0 .. len-2) */
    uint8_t tail[2];        /* inner[len-2], inner[len-1] */
    uint8_t head[4];        /* the inner header: ver, type, seq */
} plat_cobs_stream_t;

typedef struct {
    uint8_t buf[PLAT_RX_FRAME_CAP];
    size_t n;                   /* bytes held, terminator not yet seen */
    bool overlong;              /* past the cap: bytes go to `st` only */
    plat_cobs_stream_t st;
    uint32_t overlong_frames;   /* frames replaced by a stand-in */
} plat_splitter_t;

void plat_splitter_init(plat_splitter_t *sp);

/* Feed one byte. Returns true when `b` ended a frame (b == 0x00); *out then
 * holds the frame to hand the tick. */
bool plat_splitter_push(plat_splitter_t *sp, uint8_t b, plat_frame_t *out);

/* The stand-in for an over-long frame whose bytes went through `st`, written
 * to *out. Exposed for the tests. */
void plat_cobs_stream_init(plat_cobs_stream_t *st);
void plat_cobs_stream_byte(plat_cobs_stream_t *st, uint8_t b);
void plat_cobs_stream_standin(const plat_cobs_stream_t *st, plat_frame_t *out);

/* CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF): the frame CRC, and the
 * ADS131M02's output CRC in its default CCITT setting. */
uint16_t plat_crc16(const uint8_t *p, size_t n);

/* ---- The frame ring: main loop -> tick ---------------------------------- */

typedef struct {
    plat_frame_t slot[PLAT_RX_RING_LEN];
    volatile uint32_t put;      /* written by the producer only */
    volatile uint32_t take;     /* written by the consumer only */
    volatile uint32_t drops;    /* frames refused because the ring was full */
    volatile uint32_t closings; /* of the port; written by the producer only */
    uint32_t told;              /* the closings the consumer knows of */
} plat_rx_ring_t;

void plat_rx_ring_init(plat_rx_ring_t *r);
bool plat_rx_ring_full(const plat_rx_ring_t *r);
/* Copy *f in. False, and one more drop counted, when the ring is full. */
bool plat_rx_ring_put(plat_rx_ring_t *r, const plat_frame_t *f);
/* The oldest frame, or NULL. It stays valid until plat_rx_ring_pop. */
const plat_frame_t *plat_rx_ring_peek(const plat_rx_ring_t *r);
void plat_rx_ring_pop(plat_rx_ring_t *r);
/* The producer: the port closed. Frames put from now on are of its next opening. */
void plat_rx_ring_close(plat_rx_ring_t *r);
/* The tick's peek: *closed says whether the port closed since the last call.
 * Frames from before the last closing are thrown away, not returned. */
const plat_frame_t *plat_rx_ring_next(plat_rx_ring_t *r, bool *closed);

#endif /* PLAT_RX_H */
