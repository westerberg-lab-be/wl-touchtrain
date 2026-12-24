/*
 * plat_tx -- the MCU -> host side: the messages the tick emits, waiting for
 * the main loop, and the MCU's own outgoing header seq.
 *
 * Pure C: no SDK, no hardware. Built into the firmware and on the host.
 *
 * The core builds each message; the platform frames it with bc_encode and a
 * header seq of its own (bridge_core.h: "The platform frames each with
 * bc_encode and its own header seq"). That seq is a u16 counter from 0 at
 * reset, wrapping at 2^16. It counts every message made for the host, in the
 * order of sending, whether or not it got there (protocol 3, ruling R114): a
 * message that the ring below or the USB buffer had no room for takes its
 * number with it, so the host sees a jump. No answer is matched by it:
 * answers carry the host's seq in their payload.
 */
#ifndef PLAT_TX_H
#define PLAT_TX_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "bridge_core.h"

/* ---- The MCU's header seq ---------------------------------------------- */

typedef struct {
    uint16_t next;
} plat_seq_t;

void plat_seq_init(plat_seq_t *s);

/* Frame `m` into out[0..cap) with the next seq. Returns the frame's length,
 * terminator included, or 0 if bc_encode refused it; a refused message
 * takes no seq. */
size_t plat_tx_frame(plat_seq_t *s, const bc_msg_t *m, uint8_t *out, size_t cap);

/* Pass over the numbers of `n` lost messages. */
void plat_seq_skip(plat_seq_t *s, uint32_t n);

/* ---- The message ring: tick -> main loop ------------------------------- */

#define PLAT_TXQ_LEN 32u

typedef struct {
    bc_msg_t slot[PLAT_TXQ_LEN];
    volatile uint32_t put;
    volatile uint32_t take;
    uint32_t lost_before[PLAT_TXQ_LEN]; /* messages dropped just before each */
    volatile uint32_t drops;
    uint32_t drops_told;                /* the producer's: those a slot holds */
    uint32_t lost;                      /* the consumer's: before the message it got last */
} plat_txq_t;

void plat_txq_init(plat_txq_t *q);
/* False, and one more drop counted, when the ring is full. */
bool plat_txq_put(plat_txq_t *q, const bc_msg_t *m);
/* The oldest message into *m; false when empty. q->lost then says how many
 * were dropped before it: hand that to plat_seq_skip first. */
bool plat_txq_get(plat_txq_t *q, bc_msg_t *m);

#endif /* PLAT_TX_H */
