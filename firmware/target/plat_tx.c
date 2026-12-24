/*
 * plat_tx -- the tick's messages on their way to USB, and the MCU's header
 * seq. See plat_tx.h.
 */
#include "plat_tx.h"

#include <string.h>

#define PLAT_FENCE() __atomic_thread_fence(__ATOMIC_SEQ_CST)

void plat_seq_init(plat_seq_t *s)
{
    s->next = 0;
}

size_t plat_tx_frame(plat_seq_t *s, const bc_msg_t *m, uint8_t *out, size_t cap)
{
    size_t n = bc_encode(m, s->next, out, cap);
    if (n > 0) {
        s->next = (uint16_t)(s->next + 1u);     /* wraps at 2^16 */
    }
    return n;
}

void plat_seq_skip(plat_seq_t *s, uint32_t n)
{
    s->next = (uint16_t)(s->next + n);
}

void plat_txq_init(plat_txq_t *q)
{
    memset(q, 0, sizeof *q);
}

bool plat_txq_put(plat_txq_t *q, const bc_msg_t *m)
{
    if (q->put - q->take >= PLAT_TXQ_LEN) {
        q->drops++;
        return false;
    }
    q->slot[q->put % PLAT_TXQ_LEN] = *m;
    q->lost_before[q->put % PLAT_TXQ_LEN] = q->drops - q->drops_told;
    q->drops_told = q->drops;
    PLAT_FENCE();
    q->put++;
    return true;
}

bool plat_txq_get(plat_txq_t *q, bc_msg_t *m)
{
    if (q->put == q->take) {
        return false;
    }
    PLAT_FENCE();
    *m = q->slot[q->take % PLAT_TXQ_LEN];
    q->lost = q->lost_before[q->take % PLAT_TXQ_LEN];
    PLAT_FENCE();
    q->take++;
    return true;
}
