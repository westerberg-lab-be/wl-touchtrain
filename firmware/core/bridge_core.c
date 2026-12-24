/*
 * bridge_core.c: see bridge_core.h. The C form of wl_xarcade/bridge/
 * protocol.py, witness.py, policy.py and light.py (protocol 4), held to
 * them by the vector files.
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
    case BC_T_DOSE: return 5;
    case BC_T_STOP: return 0;
    case BC_T_CLEAR_ANOMALY: return 4;
    case BC_T_ACK: return 10;
    case BC_T_HELLO_ACK: return 13;
    case BC_T_SCALE: return 13;
    case BC_T_STATE: return 18;
    case BC_T_REWARD: return 31;
    case BC_T_NACK: return 3;
    default: return -1;
    }
}

static bool nack_known(uint8_t r)
{
    return r >= BC_NACK_BAD_VERSION && r <= BC_NACK_WRONG_REWARD && r != 5 && r != 8;
}

/* Fill m->u from a payload of the right length. BC_OK or BC_E_BAD_ARG. */
static int build(uint8_t type, const uint8_t *p, bc_msg_t *m)
{
    m->type = type;
    switch (type) {
    case BC_T_HELLO:
    case BC_T_HEARTBEAT:
    case BC_T_STOP:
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
        if (p[4] == 0) {
            return BC_E_BAD_ARG;
        }
        m->u.dose.reward = get_u32(p);
        m->u.dose.k = p[4];
        return BC_OK;
    case BC_T_CLEAR_ANOMALY:
        m->u.clear_anomaly.reward = get_u32(p);
        return BC_OK;
    case BC_T_ACK:
        m->u.ack.seq = get_u16(p);
        m->u.ack.t_mcu_us = get_u64(p + 2);
        return BC_OK;
    case BC_T_HELLO_ACK:
        m->u.hello_ack.proto = p[0];
        m->u.hello_ack.fw = get_u32(p + 1);
        m->u.hello_ack.board_rev = p[5];
        m->u.hello_ack.most_doses = p[6];
        m->u.hello_ack.most_a_minute = get_u16(p + 7);
        m->u.hello_ack.boot = get_u32(p + 9);
        return BC_OK;
    case BC_T_SCALE:
        m->u.scale.index = get_u32(p);
        m->u.scale.ch0 = get_i32(p + 4);
        m->u.scale.ch1 = get_i32(p + 8);
        m->u.scale.status = p[12];
        return BC_OK;
    case BC_T_STATE:
        if (p[0] & ~0x7Fu) {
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
        m->u.state.juicer_ready = (p[0] >> 5) & 1u;
        m->u.state.witness_anomaly = (p[0] >> 6) & 1u;
        m->u.state.light = p[1];
        m->u.state.owed = p[2];
        m->u.state.unsent = p[3];
        m->u.state.witnessed = get_u32(p + 4);
        m->u.state.unwitnessed = get_u16(p + 8);
        m->u.state.last_witness_us = get_u64(p + 10);
        return BC_OK;
    case BC_T_REWARD:
        if (p[11] > BC_END_STOPPED || p[14] > 1) {
            return BC_E_BAD_ARG;
        }
        m->u.reward.boot = get_u32(p);
        m->u.reward.reward = get_u32(p + 4);
        m->u.reward.asked = p[8];
        m->u.reward.sent = p[9];
        m->u.reward.confirmed = p[10];
        m->u.reward.end = p[11];
        m->u.reward.odd_darks = p[12];
        m->u.reward.odd_lights = p[13];
        m->u.reward.ready = p[14] == 1;
        m->u.reward.first_sent_us = get_u64(p + 15);
        m->u.reward.last_confirmed_us = get_u64(p + 23);
        return BC_OK;
    case BC_T_NACK:
        if (!nack_known(p[2])) {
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
    case BC_T_STOP:
        return p;
    case BC_T_SESSION:
        *p++ = m->u.session.open ? 1u : 0u;
        return p;
    case BC_T_CODE:
        return put_u16(p, m->u.code.word);
    case BC_T_DOSE:
        if (m->u.dose.k == 0) {
            return NULL;
        }
        p = put_u32(p, m->u.dose.reward);
        *p++ = m->u.dose.k;
        return p;
    case BC_T_CLEAR_ANOMALY:
        return put_u32(p, m->u.clear_anomaly.reward);
    case BC_T_HELLO_ACK:
        *p++ = m->u.hello_ack.proto;
        p = put_u32(p, m->u.hello_ack.fw);
        *p++ = m->u.hello_ack.board_rev;
        *p++ = m->u.hello_ack.most_doses;
        p = put_u16(p, m->u.hello_ack.most_a_minute);
        return put_u32(p, m->u.hello_ack.boot);
    case BC_T_ACK:
        p = put_u16(p, m->u.ack.seq);
        return put_u64(p, m->u.ack.t_mcu_us);
    case BC_T_NACK:
        if (!nack_known(m->u.nack.reason)) {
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
                         (m->u.state.witness_fault ? 0x10u : 0u) |
                         (m->u.state.juicer_ready ? 0x20u : 0u) |
                         (m->u.state.witness_anomaly ? 0x40u : 0u));
        *p++ = m->u.state.light;
        *p++ = m->u.state.owed;
        *p++ = m->u.state.unsent;
        p = put_u32(p, m->u.state.witnessed);
        p = put_u16(p, m->u.state.unwitnessed);
        return put_u64(p, m->u.state.last_witness_us);
    case BC_T_REWARD:
        if (m->u.reward.end > BC_END_STOPPED) {
            return NULL;
        }
        p = put_u32(p, m->u.reward.boot);
        p = put_u32(p, m->u.reward.reward);
        *p++ = m->u.reward.asked;
        *p++ = m->u.reward.sent;
        *p++ = m->u.reward.confirmed;
        *p++ = m->u.reward.end;
        *p++ = m->u.reward.odd_darks;
        *p++ = m->u.reward.odd_lights;
        *p++ = m->u.reward.ready ? 1u : 0u;
        p = put_u64(p, m->u.reward.first_sent_us);
        return put_u64(p, m->u.reward.last_confirmed_us);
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


/* ---- Time --------------------------------------------------------------------- */

/* The oracle's ints are unbounded and its clock is monotonic. These compare
 * a span without wrapping: a `since` in the future is no time at all. */

/* `now - since >= span`. */
static bool elapsed(uint64_t now, uint64_t since, uint64_t span)
{
    return now >= since && now - since >= span;
}

/* `now - since`, 0 if `since` is in the future. */
static uint64_t span_since(uint64_t now, uint64_t since)
{
    return now >= since ? now - since : 0u;
}

/* ---- The light (witness.py) ------------------------------------------------------ */

static void start(bc_light_t *w, bool dark, uint64_t since, uint64_t lit_before)
{
    memset(w, 0, sizeof *w);
    w->dark = dark;
    w->since_us = since;
    w->lit_before_us = lit_before;
}

void bc_light_reset(bc_light_t *w, uint64_t now_us)
{
    start(w, true, now_us, 0);
}

bool bc_light_step(bc_light_t *w, uint64_t now_us, bool dark, bc_edge_t *ev)
{
    memset(ev, 0, sizeof *ev);
    if (!w->dark) {
        if (dark) {
            start(w, true, now_us, span_since(now_us, w->since_us));
        }
        return false;
    }
    if (dark) {
        if (!w->has_rise) {
            return false;
        }
        w->has_rise = false;
        w->rise_us = 0;
        ev->kind = BC_EDGE_SHORT_LIGHT;
        return true;
    }
    if (!w->has_rise) {
        w->has_rise = true;
        w->rise_us = now_us;
    }
    if (!elapsed(now_us, w->rise_us, BC_LIT_US)) {
        return false;
    }
    ev->kind = BC_EDGE_RISE;
    ev->dark_us = span_since(w->rise_us, w->since_us);
    ev->lit_before_us = w->lit_before_us;
    ev->dark_from_us = w->since_us;
    ev->rise_us = w->rise_us;
    start(w, false, ev->rise_us, 0);
    return true;
}

uint64_t bc_light_lit_for(const bc_light_t *w, uint64_t now_us)
{
    return w->dark ? 0u : span_since(now_us, w->since_us);
}

uint64_t bc_light_dark_for(const bc_light_t *w, uint64_t now_us)
{
    return w->dark ? span_since(w->has_rise ? w->rise_us : now_us, w->since_us) : 0u;
}

/* ---- Policy ------------------------------------------------------------------- */

uint8_t bc_light_for(bool session, bool hb_ok, bool recorder_ok, bool witness_fault,
                     bool armed, bool hb_lost, bool witness_anomaly)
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
    if (session && witness_anomaly) {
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

void bc_reset(bc_state_t *s, uint32_t boot)
{
    memset(s, 0, sizeof *s);
    s->fw = BC_FW_VERSION;
    s->board_rev = BC_BOARD_REV;
    s->boot = boot;
    s->last_result.boot = boot;
    s->rest = 1u;
    bc_light_reset(&s->wit, 0);
}

/* policy.juicer_ready. */
static bool juicer_ready(const bc_state_t *s, uint64_t now)
{
    return bc_light_lit_for(&s->wit, now) > BC_READY_LIT_US && now >= BC_AFTER_RESET_US &&
           s->reward == 0 && s->anomaly_reward == 0;
}

/* policy.after_dose: the set of possible counts, one dose later. */
static uint32_t after_dose(uint32_t rest)
{
    uint32_t more = rest << 1;
    return (more & ((2u << BC_REST_AFTER) - 1u)) | ((more >> (BC_REST_AFTER + 1u)) << 1);
}

/* policy._is_dose. */
static bool is_dose(const bc_state_t *s, const bc_edge_t *ev)
{
    if (s->owed == 0 || ev->dark_from_us < s->sends[0]) {
        return false;                           /* not ours, or dark before our pulse */
    }
    uint64_t last_rise = span_since(ev->dark_from_us, ev->lit_before_us);
    uint32_t least = BC_DARK_MIN_US;
    if (s->sends[0] > last_rise) {
        least = BC_DARK_MIN_LATE_US;
    }
    if (ev->lit_before_us > BC_LONG_LIT_US) {
        least = BC_DARK_MIN_LONG_LIT_US;
    }
    if (s->rest == 1u << BC_REST_AFTER) {       /* the pump surely rests first */
        least = BC_DARK_MIN_REST_US;
    }
    return ev->dark_us >= least && ev->dark_us <= BC_DARK_MAX_US;
}

static void bump(uint8_t *n)
{
    if (*n < 0xFFu) {
        (*n)++;
    }
}

/* Step 1's light (policy._count). */
static void count(bc_state_t *s, uint64_t now, bool dark)
{
    bc_edge_t ev;
    if (!bc_light_step(&s->wit, now, dark, &ev)) {
        return;
    }
    if (ev.kind == BC_EDGE_RISE && is_dose(s, &ev)) {
        s->owed--;
        s->sends[0] = s->sends[1];
        s->sends[1] = 0;
        s->rest = after_dose(s->rest);
        s->confirmed++;
        if (s->witnessed < BC_WITNESSED_MAX) {
            s->witnessed++;
        }
        s->has_turned = true;
        s->turned_us = ev.rise_us;
        s->last_confirmed_us = ev.rise_us;
        s->last_witness_us = ev.rise_us;
    } else if (s->reward != 0) {
        bump(ev.kind == BC_EDGE_RISE ? &s->odd_darks : &s->odd_lights);
    }
}

/* Drop what is not sent. A pulse already HIGH is never cut (ruling R24). */
static void stop(bc_state_t *s, uint8_t why)
{
    if (s->reward != 0 && s->stop == BC_END_NONE) {
        s->unsent = 0;
        s->stop = why;
    }
}

/* End the session, by the host's close or its port's. The counts stay. */
static void close_session(bc_state_t *s, uint8_t why)
{
    if (s->session) {
        s->session = false;
        s->hb_lost = false;
        s->armed = false;
        stop(s, why);
    }
}

/* Append to out->tx. At most BC_TX_MAX per tick by construction; the bound
 * check keeps a bug from writing past the array. */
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

/* The State as it stands (policy.py's _status): step 7's, and ruling N's
 * before a reset. `witness_fault` is step 3's. */
static void status(const bc_state_t *s, uint64_t now, bool witness_fault, bc_state_msg_t *st)
{
    memset(st, 0, sizeof *st);
    st->armed = s->armed;
    st->session = s->session;
    st->hb_ok = s->has_last_hb && !elapsed(now, s->last_hb_us, BC_HEARTBEAT_TIMEOUT_US);
    st->recorder_ok =
        s->has_last_barcode && !elapsed(now, s->last_barcode_us, BC_RECORDER_TIMEOUT_US);
    st->witness_fault = witness_fault;
    st->juicer_ready = juicer_ready(s, now);
    st->witness_anomaly = s->anomaly_reward != 0;
    st->light = bc_light_for(st->session, st->hb_ok, st->recorder_ok, witness_fault, s->armed,
                             s->hb_lost, st->witness_anomaly);
    st->owed = s->owed;
    st->unsent = s->unsent;
    st->witnessed = s->witnessed;
    st->unwitnessed = s->unwitnessed;
    st->last_witness_us = s->last_witness_us;
}

static bool state_msg_eq(const bc_state_msg_t *a, const bc_state_msg_t *b)
{
    return a->armed == b->armed && a->session == b->session && a->hb_ok == b->hb_ok &&
           a->recorder_ok == b->recorder_ok && a->witness_fault == b->witness_fault &&
           a->juicer_ready == b->juicer_ready && a->witness_anomaly == b->witness_anomaly &&
           a->light == b->light && a->owed == b->owed && a->unsent == b->unsent &&
           a->witnessed == b->witnessed &&
           a->unwitnessed == b->unwitnessed && a->last_witness_us == b->last_witness_us;
}

/* Send `st` as State and record it as the last one sent (_send_state). */
static void send_state(bc_state_t *s, const bc_state_msg_t *st, uint64_t now, bc_outputs_t *out)
{
    bc_msg_t *m = tx(out, BC_T_STATE);
    if (m != NULL) {
        m->u.state = *st;
    }
    s->has_last_state = true;
    s->last_state = *st;
    s->last_state_us = now;
}

/* Ruling N (_report_before_reset): before an open resets the session's counts,
 * the State as it stands goes out if one of them differs from the last sent. */
static void report_before_reset(bc_state_t *s, uint64_t now, bool witness_fault,
                                bc_outputs_t *out)
{
    bc_state_msg_t st;
    bc_state_msg_t shown;
    status(s, now, witness_fault, &st);
    if (s->has_last_state) {
        shown = s->last_state;
    } else {
        memset(&shown, 0, sizeof shown);
    }
    if (st.witnessed != shown.witnessed || st.unwitnessed != shown.unwitnessed ||
        st.last_witness_us != shown.last_witness_us) {
        send_state(s, &st, now, out);
    }
}

static void send_result(const bc_state_t *s, bc_outputs_t *out)
{
    bc_msg_t *m = tx(out, BC_T_REWARD);
    if (m != NULL) {
        m->u.reward = s->last_result;
    }
}

/* Step 6 (policy._finish): the running reward's end, if this is it. */
static void finish(bc_state_t *s, uint64_t now, bc_outputs_t *out)
{
    if (s->reward == 0) {
        return;
    }
    uint8_t end;
    if (s->confirmed == s->asked) {
        end = BC_END_DONE;
    } else if (s->owed == 0) {
        if (s->stop == BC_END_NONE) {
            return;
        }
        end = s->stop;
    } else {
        uint64_t since = s->sends[0];
        if (s->has_turned && s->turned_us > since) {
            since = s->turned_us;
        }
        if (!elapsed(now, since, BC_STALL_US)) {
            return;
        }
        end = BC_END_WENT_DARK;
        if (bc_light_dark_for(&s->wit, now) < BC_WENT_DARK_US) {
            end = BC_END_NOT_CONFIRMED;         /* unexplained: no more until told */
            s->anomaly_reward = s->reward;
        }
        if (s->stop != BC_END_NONE) {
            end = s->stop;
        }
        uint32_t u = (uint32_t)s->unwitnessed + s->owed;
        s->unwitnessed = (uint16_t)(u > BC_UNWITNESSED_MAX ? BC_UNWITNESSED_MAX : u);
        s->owed = 0;
        s->sends[0] = 0;
        s->sends[1] = 0;
        s->unsent = 0;
    }
    bc_reward_t *r = &s->last_result;
    r->boot = s->boot;
    r->reward = s->reward;
    r->asked = s->asked;
    r->sent = s->sent;
    r->confirmed = s->confirmed;
    r->end = end;
    r->odd_darks = s->odd_darks;
    r->odd_lights = s->odd_lights;
    r->ready = !s->wit.dark && s->anomaly_reward == 0;
    r->first_sent_us = s->first_sent_us;
    r->last_confirmed_us = s->last_confirmed_us;
    s->reward = 0;
    s->stop = BC_END_NONE;
    send_result(s, out);
}

/* policy._refusal: why a Dose is not accepted, or 0. */
static uint8_t refusal(const bc_state_t *s, const bc_dose_t *d, uint64_t now)
{
    if (d->k < 1 || d->k > BC_MOST_DOSES) {
        return BC_NACK_K_RANGE;
    }
    if (!s->session) {
        return BC_NACK_NOT_OPEN;
    }
    if (!s->armed) {
        return BC_NACK_NOT_ARMED;
    }
    if (d->reward <= s->last_number) {
        return BC_NACK_REPEATED;
    }
    if (s->reward != 0) {
        return BC_NACK_BUSY;
    }
    if (!juicer_ready(s, now)) {
        return BC_NACK_JUICER_NOT_READY;
    }
    /* Whole seconds, the one 60 s ago included: never less than any 60 s. */
    uint32_t second = s->second;
    uint32_t recent = d->k;
    for (size_t i = 0; i <= BC_MINUTE_S; i++) {
        if (s->minute_s[i] + BC_MINUTE_S >= second) {
            recent += s->minute_n[i];
        }
    }
    return recent > BC_MOST_A_MINUTE ? BC_NACK_MINUTE_LIMIT : 0u;
}

/* Step 7's rising edge (policy._send_pulse). */
static void send_pulse(bc_state_t *s, uint64_t now)
{
    if (s->owed == 0) {                         /* it starts a motor that stands */
        uint64_t still = s->has_turned ? span_since(now, s->turned_us) : BC_STILL_SURE_US;
        if (still >= BC_STILL_SURE_US) {
            s->rest = 1u;
        } else if (still >= BC_STILL_MAYBE_US) {
            s->rest |= 1u;
        }
    }
    s->pulse_high = true;
    s->rise_us = now;
    s->sends[s->owed++] = now;
    s->unsent--;
    s->sent++;
    if (s->first_sent_us == 0) {
        s->first_sent_us = now;
    }
    uint32_t second = s->second;
    size_t i = second % (BC_MINUTE_S + 1u);
    if (s->minute_s[i] != second) {
        s->minute_s[i] = second;
        s->minute_n[i] = 0;
    }
    s->minute_n[i]++;
}

/* Answer one host frame (policy.py's _answer). Sets out's code word when
 * the frame is a Code. `witness_fault` is step 3's, for ruling N's State. */
static void answer(bc_state_t *s, const uint8_t *frame, size_t n, uint64_t now,
                   bool witness_fault, bc_outputs_t *out)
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
            m->u.hello_ack.most_doses = BC_MOST_DOSES;
            m->u.hello_ack.most_a_minute = BC_MOST_A_MINUTE;
            m->u.hello_ack.boot = s->boot;
        }
        send_result(s, out);
        break;
    }
    case BC_T_SESSION:
        if (msg->u.session.open) {
            if (s->session) {                   /* never restart the ADC silently */
                send_nack(out, seq, BC_NACK_BAD_ARG);
            } else {
                /* Ruling N: the closing session's counts as they stand go
                 * out before the reset below. */
                report_before_reset(s, now, witness_fault, out);
                s->session = true;
                s->armed = false;
                s->hb_lost = false;
                s->opened_us = now;
                s->sample_index = 0;
                s->witnessed = 0;
                s->unwitnessed = 0;
                s->last_witness_us = 0;
                send_ack(out, seq, now);
            }
        } else {                                /* a close */
            close_session(s, BC_END_CLOSED);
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
        uint8_t reason = refusal(s, &msg->u.dose, now);
        if (reason != 0) {
            send_nack(out, seq, reason);
            break;
        }
        s->reward = msg->u.dose.reward;
        s->last_number = msg->u.dose.reward;
        s->asked = msg->u.dose.k;
        s->unsent = msg->u.dose.k;
        s->sent = 0;
        s->confirmed = 0;
        s->odd_darks = 0;
        s->odd_lights = 0;
        s->first_sent_us = 0;
        s->last_confirmed_us = 0;
        send_ack(out, seq, now);
        break;
    }
    case BC_T_STOP:
        stop(s, BC_END_STOPPED);
        send_ack(out, seq, now);
        break;
    case BC_T_CLEAR_ANOMALY:
        if (s->anomaly_reward != 0 && msg->u.clear_anomaly.reward == s->anomaly_reward) {
            s->anomaly_reward = 0;
            send_ack(out, seq, now);
        } else {
            send_nack(out, seq, BC_NACK_WRONG_REWARD);
        }
        break;
    default:                                    /* an MCU -> host type */
        send_nack(out, seq, BC_NACK_BAD_ARG);
        break;
    }
}

void bc_tick(bc_state_t *s, const bc_inputs_t *in, bc_outputs_t *out)
{
    const uint64_t now = in->now_us;
    memset(out, 0, sizeof *out);

    /* Whole seconds since the reset, counted up: no 64-bit division on the
     * chip. One a tick is enough, since a tick is far shorter. */
    if (elapsed(now, s->second_us, 1000000u)) {
        s->second_us += 1000000u;
        s->second++;
    }

    /* 1. Barcode; the light, and the dose it may show. */
    if (in->barcode_edge) {
        s->has_last_barcode = true;
        s->last_barcode_us = now;
    }
    count(s, now, in->witness_high);

    /* 2. An ADC_DRDY edge counts only if the ADC ran before this tick. */
    if (s->session && in->adc_drdy) {
        out->has_scale_index = true;
        out->scale_index = s->sample_index;
        s->sample_index++;                      /* wraps at 2^32: outside the contract */
    }

    /* 3. A closed port ends the session, and nobody is left to be told what
     *    became of a Code (R112). It comes before this tick's frame, which
     *    is of the port's next opening. */
    if (in->port_closed) {
        close_session(s, BC_END_PORT_CLOSED);
        s->has_code_ack = false;
        s->code_ack_seq = 0;
    }
    /*    The heartbeat deadline, from the last heartbeat; only before any
     *    heartbeat since reset does an open get 1 s from itself. */
    if (s->session && !s->hb_lost) {
        uint64_t since = s->has_last_hb ? s->last_hb_us : s->opened_us;
        if (elapsed(now, since, BC_HEARTBEAT_TIMEOUT_US)) {
            s->hb_lost = true;
            s->armed = false;
            stop(s, BC_END_NO_HEARTBEAT);
        }
    }
    const bool witness_fault = bc_light_dark_for(&s->wit, now) >= BC_FAULT_DARK_US;

    /* 4. The Ack for the Code handed last tick: its strobe has fallen. Or the
     *    output stage refused it, and it is not on the record (R113). */
    if (s->has_code_ack) {
        if (in->code_refused) {
            send_nack(out, s->code_ack_seq, BC_NACK_CODE_REFUSED);
        } else {
            send_ack(out, s->code_ack_seq, now);
        }
        s->has_code_ack = false;
        s->code_ack_seq = 0;
    }

    /* 5. This tick's host frame. */
    if (in->rx_frame != NULL) {
        answer(s, in->rx_frame, in->rx_len, now, witness_fault, out);
    }
    out->strobe = out->has_code_word;

    /* 6. The end of a reward, if this is it. */
    finish(s, now, out);

    /* 7. The dose pulse generator. A rising edge is an outstanding dose. */
    if (s->pulse_high && elapsed(now, s->rise_us, BC_DOSE_HIGH_US)) {
        s->pulse_high = false;
        s->fall_us = now;
    }
    if (!s->pulse_high && s->unsent > 0 && s->owed < BC_OUTSTANDING_MAX &&
        elapsed(now, s->fall_us, BC_DOSE_LOW_MIN_US)) {
        send_pulse(s, now);
    }

    /* 8. State, on change, after BC_STATE_PERIOD_US, or after a HelloAck: the
     *    host that opens the port reads what the last one left (R112). */
    bool hello = false;
    for (unsigned i = 0; i < out->n_tx; i++) {
        hello = hello || out->tx[i].type == BC_T_HELLO_ACK;
    }
    bc_state_msg_t st;
    status(s, now, witness_fault, &st);
    if (hello || !s->has_last_state || !state_msg_eq(&st, &s->last_state) ||
        elapsed(now, s->last_state_us, BC_STATE_PERIOD_US)) {
        send_state(s, &st, now, out);
    }

    out->dose_mcu = s->pulse_high;
    out->dose_oe = s->armed || s->pulse_high;
    out->adc_run = s->session;
    out->light = st.light;
}
