/*
 * bridge_core.c: see bridge_core.h. The C form of wl_touchtrain/bridge/
 * protocol.py, policy.py and light.py, held to them by the vector files.
 *
 * COBS and CRC-16/CCITT-FALSE are written here, not vendored.
 */
#include "bridge_core.h"

#include <string.h>

/* ---- CRC-16/CCITT-FALSE: poly 0x1021, init 0xFFFF, no reflection, no xorout */

static uint16_t crc_byte(uint16_t crc, uint8_t b)
{
    uint32_t c = crc ^ ((uint32_t)b << 8);
    for (int i = 0; i < 8; i++) {
        c = (c & 0x8000u) ? ((c << 1) ^ 0x1021u) : (c << 1);
    }
    return (uint16_t)c;
}

static uint16_t crc16(const uint8_t *p, size_t n)
{
    uint16_t crc = 0xFFFFu;
    for (size_t i = 0; i < n; i++) {
        crc = crc_byte(crc, p[i]);
    }
    return crc;
}

/* ---- Little-endian fields ------------------------------------------------------ */

static uint16_t get_u16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }

static uint32_t get_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) |
           ((uint32_t)p[3] << 24);
}

static uint64_t get_u64(const uint8_t *p)
{
    return (uint64_t)get_u32(p) | ((uint64_t)get_u32(p + 4) << 32);
}

/* Two's complement without an implementation-defined conversion. */
static int32_t get_i32(const uint8_t *p)
{
    uint32_t v = get_u32(p);
    return v <= 0x7FFFFFFFu ? (int32_t)v : -(int32_t)(~v) - 1;
}

static uint8_t *put_u16(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    return p + 2;
}

static uint8_t *put_u32(uint8_t *p, uint32_t v)
{
    p = put_u16(p, (uint16_t)v);
    return put_u16(p, (uint16_t)(v >> 16));
}

static uint8_t *put_u64(uint8_t *p, uint64_t v)
{
    p = put_u32(p, (uint32_t)v);
    return put_u32(p, (uint32_t)(v >> 32));
}

/* ---- Decode ------------------------------------------------------------------- */

/* The inner frame, accumulated one byte at a time as COBS decodes it, so a
 * frame of any length decodes in fixed memory with the oracle's verdict:
 * the first BC_INNER_MAX bytes are kept (a longer inner frame can only be
 * bad_length, and the header is in the first four), and the CRC runs over
 * every byte but the last two, which a two-byte delay line holds. */
typedef struct {
    uint8_t head[BC_INNER_MAX];
    size_t len;
    uint16_t crc;       /* over inner[0 .. len-2) */
    uint8_t tail[2];    /* inner[len-2], inner[len-1] */
} inner_t;

static void inner_push(inner_t *a, uint8_t b)
{
    if (a->len >= 2) {
        a->crc = crc_byte(a->crc, a->tail[0]);
    }
    a->tail[0] = a->tail[1];
    a->tail[1] = b;
    if (a->len < BC_INNER_MAX) {
        a->head[a->len] = b;
    }
    a->len++;
}

/* Payload size by type; -1 for an unassigned type. */
static int payload_size(uint8_t type)
{
    switch (type) {
    case BC_T_HELLO: return 0;
    case BC_T_SESSION: return 1;
    case BC_T_HEARTBEAT: return 0;
    case BC_T_CODE: return 2;
    case BC_T_DOSE: return 1;
    case BC_T_ACK: return 10;
    case BC_T_HELLO_ACK: return 6;
    case BC_T_SCALE: return 13;
    case BC_T_STATE: return 2;
    case BC_T_NACK: return 3;
    default: return -1;
    }
}

/* Fill m->u from a payload of the right length. BC_OK or BC_E_BAD_ARG. */
static int build(uint8_t type, const uint8_t *p, bc_msg_t *m)
{
    m->type = type;
    switch (type) {
    case BC_T_HELLO:
    case BC_T_HEARTBEAT:
        return BC_OK;
    case BC_T_SESSION:
        if (p[0] > 1) {
            return BC_E_BAD_ARG;
        }
        m->u.session.open = p[0] == 1;
        return BC_OK;
    case BC_T_CODE:
        m->u.code.word = get_u16(p);
        return BC_OK;
    case BC_T_DOSE:
        if (p[0] < 1 || p[0] > BC_DOSE_QUEUE) {
            return BC_E_BAD_ARG;
        }
        m->u.dose.k = p[0];
        return BC_OK;
    case BC_T_ACK:
        m->u.ack.seq = get_u16(p);
        m->u.ack.t_mcu_us = get_u64(p + 2);
        return BC_OK;
    case BC_T_HELLO_ACK:
        m->u.hello_ack.proto = p[0];
        m->u.hello_ack.fw = get_u32(p + 1);
        m->u.hello_ack.board_rev = p[5];
        return BC_OK;
    case BC_T_SCALE:
        m->u.scale.index = get_u32(p);
        m->u.scale.ch0 = get_i32(p + 4);
        m->u.scale.ch1 = get_i32(p + 8);
        m->u.scale.status = p[12];
        return BC_OK;
    case BC_T_STATE:
        if (p[0] & ~0x1Fu) {
            return BC_E_BAD_ARG;
        }
        if (p[1] > BC_LIGHT_RED_FAST) {
            return BC_E_BAD_ARG;
        }
        m->u.state.armed = (p[0] >> 0) & 1u;
        m->u.state.session = (p[0] >> 1) & 1u;
        m->u.state.hb_ok = (p[0] >> 2) & 1u;
        m->u.state.recorder_ok = (p[0] >> 3) & 1u;
        m->u.state.witness_fault = (p[0] >> 4) & 1u;
        m->u.state.light = p[1];
        return BC_OK;
    case BC_T_NACK:
        if (p[2] < BC_NACK_BAD_VERSION || p[2] > BC_NACK_BAD_ARG) {
            return BC_E_BAD_ARG;
        }
        m->u.nack.seq = get_u16(p);
        m->u.nack.reason = p[2];
        return BC_OK;
    default:
        return BC_E_UNKNOWN_TYPE;   /* unreachable: payload_size checked it */
    }
}

int bc_decode_frame(const uint8_t *frame, size_t n, bc_frame_t *out)
{
    memset(out, 0, sizeof *out);

    /* No terminator, or a 0x00 before it. */
    if (n == 0 || frame[n - 1] != 0) {
        return BC_E_COBS;
    }
    size_t m = n - 1;   /* the COBS bytes */
    for (size_t i = 0; i < m; i++) {
        if (frame[i] == 0) {
            return BC_E_COBS;
        }
    }

    inner_t a;
    memset(&a, 0, sizeof a);
    a.crc = 0xFFFFu;
    size_t i = 0;
    while (i < m) {
        size_t code = frame[i];
        if (code == 0 || code > m - i) {        /* the block runs past the end */
            return BC_E_COBS;
        }
        for (size_t j = 1; j < code; j++) {
            inner_push(&a, frame[i + j]);
        }
        i += code;
        if (code != 0xFF && i < m) {
            inner_push(&a, 0);
        }
    }

    if (a.len < 6) {                            /* 4 header + 2 CRC */
        return BC_E_SHORT;
    }
    if (a.crc != get_u16(a.tail)) {
        return BC_E_CRC;
    }

    out->has_header = true;
    out->type = a.head[1];
    out->seq = get_u16(a.head + 2);
    if (a.head[0] != BC_PROTOCOL_VERSION) {
        return BC_E_BAD_VERSION;
    }
    int size = payload_size(out->type);
    if (size < 0) {
        return BC_E_UNKNOWN_TYPE;
    }
    if (a.len - 6 != (size_t)size) {
        return BC_E_BAD_LENGTH;
    }
    int rc = build(out->type, a.head + 4, &out->msg);
    if (rc != BC_OK) {
        memset(&out->msg, 0, sizeof out->msg);  /* msg is all zero on any error */
    }
    return rc;
}

int bc_decode(const uint8_t *frame, size_t n, bc_msg_t *out)
{
    bc_frame_t f;
    int rc = bc_decode_frame(frame, n, &f);
    *out = f.msg;
    return rc;
}

/* ---- Encode ------------------------------------------------------------------- */

/* The payload into p; returns its end, or NULL for a field off the wire. */
static uint8_t *pack(const bc_msg_t *m, uint8_t *p)
{
    switch (m->type) {
    case BC_T_HELLO:
    case BC_T_HEARTBEAT:
        return p;
    case BC_T_SESSION:
        *p++ = m->u.session.open ? 1u : 0u;
        return p;
    case BC_T_CODE:
        return put_u16(p, m->u.code.word);
    case BC_T_DOSE:
        if (m->u.dose.k < 1 || m->u.dose.k > BC_DOSE_QUEUE) {
            return NULL;
        }
        *p++ = m->u.dose.k;
        return p;
    case BC_T_HELLO_ACK:
        *p++ = m->u.hello_ack.proto;
        p = put_u32(p, m->u.hello_ack.fw);
        *p++ = m->u.hello_ack.board_rev;
        return p;
    case BC_T_ACK:
        p = put_u16(p, m->u.ack.seq);
        return put_u64(p, m->u.ack.t_mcu_us);
    case BC_T_NACK:
        if (m->u.nack.reason < BC_NACK_BAD_VERSION || m->u.nack.reason > BC_NACK_BAD_ARG) {
            return NULL;
        }
        p = put_u16(p, m->u.nack.seq);
        *p++ = m->u.nack.reason;
        return p;
    case BC_T_SCALE:
        p = put_u32(p, m->u.scale.index);
        p = put_u32(p, (uint32_t)m->u.scale.ch0);   /* modular: well defined */
        p = put_u32(p, (uint32_t)m->u.scale.ch1);
        *p++ = m->u.scale.status;
        return p;
    case BC_T_STATE:
        if (m->u.state.light > BC_LIGHT_RED_FAST) {
            return NULL;
        }
        *p++ = (uint8_t)((m->u.state.armed ? 0x01u : 0u) | (m->u.state.session ? 0x02u : 0u) |
                         (m->u.state.hb_ok ? 0x04u : 0u) |
                         (m->u.state.recorder_ok ? 0x08u : 0u) |
                         (m->u.state.witness_fault ? 0x10u : 0u));
        *p++ = m->u.state.light;
        return p;
    default:
        return NULL;
    }
}

size_t bc_encode(const bc_msg_t *m, uint16_t seq, uint8_t *out, size_t cap)
{
    uint8_t inner[BC_INNER_MAX];
    inner[0] = BC_PROTOCOL_VERSION;
    inner[1] = m->type;
    put_u16(inner + 2, seq);
    uint8_t *end = pack(m, inner + 4);
    if (end == NULL) {
        return 0;
    }
    size_t body = (size_t)(end - inner);
    put_u16(end, crc16(inner, body));
    size_t len = body + 2;

    /* COBS, as protocol.py's _cobs_encode: a block closes at a zero byte or
     * at 254 data bytes (code 0xFF), and the last block always closes. */
    size_t o = 0;           /* next byte of out */
    size_t code_at = 0;     /* where the open block's code byte goes */
    uint8_t code = 1;
    if (cap < 1) {
        return 0;
    }
    o = 1;
    for (size_t i = 0; i < len; i++) {
        if (inner[i] == 0) {
            out[code_at] = code;
            if (o >= cap) {
                return 0;
            }
            code_at = o++;
            code = 1;
        } else {
            if (o >= cap) {
                return 0;
            }
            out[o++] = inner[i];
            code++;
            if (code == 0xFF) {
                out[code_at] = code;
                if (o >= cap) {
                    return 0;
                }
                code_at = o++;
                code = 1;
            }
        }
    }
    out[code_at] = code;
    if (o >= cap) {
        return 0;
    }
    out[o++] = 0;
    return o;
}

/* ---- Policy ------------------------------------------------------------------- */

/* `now - since >= span`, as the oracle's unbounded ints compute it: false
 * if `since` is in the future, instead of wrapping. */
static bool elapsed(uint64_t now, uint64_t since, uint64_t span)
{
    return now >= since && now - since >= span;
}

uint8_t bc_light_for(bool session, bool hb_ok, bool recorder_ok, bool witness_fault,
                     bool armed, bool hb_lost)
{
    if (!hb_ok) {
        return BC_LIGHT_RED_FAST;
    }
    if (!recorder_ok) {
        return BC_LIGHT_RED_FAST;
    }
    if (session && witness_fault) {
        return BC_LIGHT_RED_FAST;
    }
    if (session && hb_lost) {
        return BC_LIGHT_RED_FAST;
    }
    if (session && armed) {
        return BC_LIGHT_GREEN_SLOW;
    }
    return BC_LIGHT_AMBER_IDLE;
}

void bc_reset(bc_state_t *s)
{
    memset(s, 0, sizeof *s);
    s->fw = BC_FW_VERSION;
    s->board_rev = BC_BOARD_REV;
    /* Everything else is zero: closed, disarmed, no heartbeat, no barcode,
     * witness LOW, queue empty, line LOW with its last fall at 0 (the
     * reset), sample index 0, no Code to Ack, no State sent. */
}

/* Disarm: discard pulses not started. A pulse already HIGH is never cut
 * (ruling R24): it runs its full BC_DOSE_HIGH_US and DOSE_OE stays up until
 * it falls. Only an MCU reset cuts it, through the hardware pull-down. */
static void disarm(bc_state_t *s)
{
    s->armed = false;
    s->queued = 0;
}

/* Append to out->tx. At most BC_TX_MAX per tick by construction (one Code
 * Ack, one answer, one State); the bound check keeps a bug from writing past
 * the array, and tests/test_c_core.py checks n_tx on every tick. */
static bc_msg_t *tx(bc_outputs_t *out, uint8_t type)
{
    if (out->n_tx >= BC_TX_MAX) {
        return NULL;
    }
    bc_msg_t *m = &out->tx[out->n_tx++];
    m->type = type;
    return m;
}

static void send_ack(bc_outputs_t *out, uint16_t seq, uint64_t now)
{
    bc_msg_t *m = tx(out, BC_T_ACK);
    if (m != NULL) {
        m->u.ack.seq = seq;
        m->u.ack.t_mcu_us = now;
    }
}

static void send_nack(bc_outputs_t *out, uint16_t seq, uint8_t reason)
{
    bc_msg_t *m = tx(out, BC_T_NACK);
    if (m != NULL) {
        m->u.nack.seq = seq;
        m->u.nack.reason = reason;
    }
}

/* Answer one host frame (policy.py's _answer). Sets out's code word when
 * the frame is a Code. */
static void answer(bc_state_t *s, const uint8_t *frame, size_t n, uint64_t now,
                   bc_outputs_t *out)
{
    bc_frame_t f;
    int rc = bc_decode_frame(frame, n, &f);
    if (rc != BC_OK) {
        /* Note §3: errors before the CRC passed get no answer. */
        if (!f.has_header) {
            return;
        }
        uint8_t reason = BC_NACK_BAD_ARG;
        if (rc == BC_E_BAD_VERSION) {
            reason = BC_NACK_BAD_VERSION;
        } else if (rc == BC_E_BAD_ARG && f.type == BC_T_DOSE) {
            reason = BC_NACK_K_RANGE;
        }
        send_nack(out, f.seq, reason);
        return;
    }

    uint16_t seq = f.seq;
    const bc_msg_t *msg = &f.msg;
    switch (msg->type) {
    case BC_T_HELLO: {
        bc_msg_t *m = tx(out, BC_T_HELLO_ACK);
        if (m != NULL) {
            m->u.hello_ack.proto = BC_PROTOCOL_VERSION;
            m->u.hello_ack.fw = s->fw;
            m->u.hello_ack.board_rev = s->board_rev;
        }
        break;
    }
    case BC_T_SESSION:
        if (msg->u.session.open) {
            if (s->session) {                   /* never restart the ADC silently */
                send_nack(out, seq, BC_NACK_BAD_ARG);
            } else {
                s->session = true;
                s->armed = false;
                s->hb_lost = false;
                s->opened_us = now;
                s->sample_index = 0;
                send_ack(out, seq, now);
            }
        } else {
            if (s->session) {
                s->session = false;
                s->hb_lost = false;
                disarm(s);
            }
            send_ack(out, seq, now);
        }
        break;
    case BC_T_HEARTBEAT:
        s->has_last_hb = true;
        s->last_hb_us = now;
        if (s->session && !s->hb_lost) {
            s->armed = true;
        }
        send_ack(out, seq, now);
        break;
    case BC_T_CODE:
        s->has_code_ack = true;                 /* Acked next tick, after the strobe */
        s->code_ack_seq = seq;
        out->has_code_word = true;
        out->code_word = msg->u.code.word;
        break;
    case BC_T_DOSE: {
        unsigned k = msg->u.dose.k;
        unsigned in_queue = (unsigned)s->queued + (s->pulse_high ? 1u : 0u);
        if (k < 1 || k > BC_DOSE_QUEUE) {
            send_nack(out, seq, BC_NACK_K_RANGE);
        } else if (!s->session) {
            send_nack(out, seq, BC_NACK_NOT_OPEN);
        } else if (!s->armed) {
            send_nack(out, seq, BC_NACK_NOT_ARMED);
        } else if (in_queue + k > BC_DOSE_QUEUE) {
            send_nack(out, seq, BC_NACK_QUEUE_FULL);
        } else {
            s->queued = (uint8_t)(s->queued + k);
            send_ack(out, seq, now);
        }
        break;
    }
    default:                                    /* an MCU -> host type */
        send_nack(out, seq, BC_NACK_BAD_ARG);
        break;
    }
}

static bool state_msg_eq(const bc_state_msg_t *a, const bc_state_msg_t *b)
{
    return a->armed == b->armed && a->session == b->session && a->hb_ok == b->hb_ok &&
           a->recorder_ok == b->recorder_ok && a->witness_fault == b->witness_fault &&
           a->light == b->light;
}

void bc_tick(bc_state_t *s, const bc_inputs_t *in, bc_outputs_t *out)
{
    const uint64_t now = in->now_us;
    memset(out, 0, sizeof *out);

    /* 1. Barcode and witness. */
    if (in->barcode_edge) {
        s->has_last_barcode = true;
        s->last_barcode_us = now;
    }
    if (!in->witness_high) {
        s->has_witness_since = false;
        s->witness_since_us = 0;
    } else if (!s->has_witness_since) {
        s->has_witness_since = true;
        s->witness_since_us = now;
    }

    /* 2. An ADC_DRDY edge counts only if the ADC ran before this tick. */
    if (s->session && in->adc_drdy) {
        out->has_scale_index = true;
        out->scale_index = s->sample_index;
        s->sample_index++;                      /* wraps at 2^32: outside the contract */
    }

    /* 3. The heartbeat deadline, from the last heartbeat; only before any
     *    heartbeat since reset does an open get 1 s from itself. */
    if (s->session && !s->hb_lost) {
        uint64_t since = s->has_last_hb ? s->last_hb_us : s->opened_us;
        if (elapsed(now, since, BC_HEARTBEAT_TIMEOUT_US)) {
            s->hb_lost = true;
            disarm(s);
        }
    }

    /* 4. The Ack for the Code handed last tick: its strobe has fallen. */
    if (s->has_code_ack) {
        send_ack(out, s->code_ack_seq, now);
        s->has_code_ack = false;
        s->code_ack_seq = 0;
    }

    /* 5. This tick's host frame. */
    if (in->rx_frame != NULL) {
        answer(s, in->rx_frame, in->rx_len, now, out);
    }
    out->strobe = out->has_code_word;

    /* 6. The dose pulse generator. */
    if (s->pulse_high && elapsed(now, s->rise_us, BC_DOSE_HIGH_US)) {
        s->pulse_high = false;
        s->fall_us = now;
    }
    if (!s->pulse_high && s->armed && s->queued > 0 &&
        elapsed(now, s->fall_us, BC_DOSE_LOW_MIN_US)) {
        s->pulse_high = true;
        s->rise_us = now;
        s->queued--;
    }

    /* 7. State, on change or after BC_STATE_PERIOD_US. */
    bc_state_msg_t st;
    st.armed = s->armed;
    st.session = s->session;
    st.hb_ok = s->has_last_hb && !elapsed(now, s->last_hb_us, BC_HEARTBEAT_TIMEOUT_US);
    st.recorder_ok =
        s->has_last_barcode && !elapsed(now, s->last_barcode_us, BC_RECORDER_TIMEOUT_US);
    st.witness_fault =
        s->has_witness_since && elapsed(now, s->witness_since_us, BC_WITNESS_FAULT_US);
    st.light = bc_light_for(st.session, st.hb_ok, st.recorder_ok, st.witness_fault, s->armed,
                            s->hb_lost);
    if (!s->has_last_state || !state_msg_eq(&st, &s->last_state) ||
        elapsed(now, s->last_state_us, BC_STATE_PERIOD_US)) {
        bc_msg_t *m = tx(out, BC_T_STATE);
        if (m != NULL) {
            m->u.state = st;
        }
        s->has_last_state = true;
        s->last_state = st;
        s->last_state_us = now;
    }

    out->dose_mcu = s->pulse_high;
    out->dose_oe = s->armed || s->pulse_high;
    out->adc_run = s->session;
    out->light = st.light;
}
