/*
 * bridge_core.h: the bridge MCU's frame codec and policy tick, in C.
 *
 * This is the C form of the Python oracle in wl_touchtrain/bridge/
 * (protocol.py, policy.py, light.py). It is held to that oracle by
 * docs/bridge-vectors/protocol-v1.json and policy-v1.json
 * (tests/test_c_core.py). Where this file and the oracle differ, the
 * oracle is right and this file has a bug.
 *
 * The core is pure: no clock, no I/O, no malloc, no floats, no recursion.
 * The platform layer (firmware/target/) calls bc_tick every BC_TICK_US with
 * the inputs it has sampled and applies the outputs. No decision about
 * whether a dose or a code may happen is made outside this core.
 *
 * Time is uint64_t microseconds since the MCU's last reset, everywhere: a
 * u32 would wrap in 71.6 minutes and break the age checks.
 *
 * Optional values (Python's None) are a `bool has_x` beside the value; the
 * value is meaningful only while its flag is true.
 */
#ifndef BRIDGE_CORE_H
#define BRIDGE_CORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ---- Protocol (interface note §2) ----------------------------------------- */

#define BC_PROTOCOL_VERSION 1u

/* Message types: the wire's type byte. */
enum {
    BC_T_HELLO = 0x01,
    BC_T_SESSION = 0x02,
    BC_T_HEARTBEAT = 0x03,
    BC_T_CODE = 0x04,
    BC_T_DOSE = 0x05,
    BC_T_ACK = 0x80,
    BC_T_HELLO_ACK = 0x81,
    BC_T_SCALE = 0x82,
    BC_T_STATE = 0x83,
    BC_T_NACK = 0x8F
};

/* NackReason. */
enum {
    BC_NACK_BAD_VERSION = 1,
    BC_NACK_NOT_OPEN = 2,
    BC_NACK_NOT_ARMED = 3,
    BC_NACK_K_RANGE = 4,
    BC_NACK_QUEUE_FULL = 5,
    BC_NACK_BAD_ARG = 6
};

/* LightPattern. */
enum {
    BC_LIGHT_OFF = 0,
    BC_LIGHT_GREEN_SLOW = 1,
    BC_LIGHT_AMBER_IDLE = 2,
    BC_LIGHT_RED_FAST = 3
};

/* Decode errors, in the order the checks run (protocol.py's
 * DECODE_ERROR_KINDS). Up to BC_E_CRC the header is not trusted. */
enum {
    BC_OK = 0,
    BC_E_COBS = -1,
    BC_E_SHORT = -2,
    BC_E_CRC = -3,
    BC_E_BAD_VERSION = -4,
    BC_E_UNKNOWN_TYPE = -5,
    BC_E_BAD_LENGTH = -6,
    BC_E_BAD_ARG = -7
};

/* The largest inner frame (Scale: 4 header + 13 payload + 2 CRC) and the
 * largest frame on the wire (COBS adds one byte, plus the 0x00). */
#define BC_INNER_MAX 19u
#define BC_FRAME_MAX 21u

/* Payloads. Hello and Heartbeat have none. */
typedef struct { bool open; } bc_session_t;
typedef struct { uint16_t word; } bc_code_t;
typedef struct { uint8_t k; } bc_dose_t;                 /* 1..15 */
typedef struct { uint8_t proto; uint32_t fw; uint8_t board_rev; } bc_hello_ack_t;
typedef struct { uint16_t seq; uint64_t t_mcu_us; } bc_ack_t;
typedef struct { uint16_t seq; uint8_t reason; } bc_nack_t;      /* BC_NACK_* */
typedef struct { uint32_t index; int32_t ch0; int32_t ch1; uint8_t status; } bc_scale_t;

/* State. `armed` means the bridge is accepting Doses (ruling R27; note §2
 * "State.flags"). It is not the DOSE_OE line: for up to 10 ms after a
 * heartbeat loss or a close, armed is false while DOSE_OE stays up to finish
 * a pulse already started (ruling R24). */
typedef struct {
    bool armed;
    bool session;
    bool hb_ok;
    bool recorder_ok;
    bool witness_fault;
    uint8_t light;                                        /* BC_LIGHT_* */
} bc_state_msg_t;

typedef union {
    bc_session_t session;
    bc_code_t code;
    bc_dose_t dose;
    bc_hello_ack_t hello_ack;
    bc_ack_t ack;
    bc_nack_t nack;
    bc_scale_t scale;
    bc_state_msg_t state;
} bc_payload_t;

/* One message: `type` (BC_T_*) selects the member of `u`. */
typedef struct {
    uint8_t type;
    bc_payload_t u;
} bc_msg_t;

/* One decoded frame, the C form of decode_frame()'s result. */
typedef struct {
    bool has_header;    /* the CRC passed: seq and type are the header's.
                           False on BC_E_COBS, BC_E_SHORT and BC_E_CRC. */
    uint16_t seq;
    uint8_t type;
    bc_msg_t msg;       /* valid only when the decode returned BC_OK;
                           all zero on any error */
} bc_frame_t;

/* Decode one frame: COBS bytes ending in its 0x00 terminator. Returns BC_OK
 * or a BC_E_*; never reads past frame[n-1], whatever the bytes. */
int bc_decode_frame(const uint8_t *frame, size_t n, bc_frame_t *out);

/* bc_decode_frame without the header: the C form of decode(). On any
 * error *out is all zero. */
int bc_decode(const uint8_t *frame, size_t n, bc_msg_t *out);

/* Frame `m` with header seq `seq` into out[0..cap). Returns the frame's
 * length, terminator included, or 0 if `m` has a field outside its wire
 * range (an unknown type, Dose k outside 1..15, an unknown NackReason or
 * LightPattern) or the frame does not fit in `cap`. BC_FRAME_MAX always
 * fits. On 0, out[0..cap) may hold a partial frame; nothing past cap is
 * written. */
size_t bc_encode(const bc_msg_t *m, uint16_t seq, uint8_t *out, size_t cap);

/* ---- Policy (interface note §3-§5, §7) -------------------------------------- */

#define BC_TICK_US 100u
#define BC_HEARTBEAT_TIMEOUT_US 1000000u
#define BC_DOSE_HIGH_US 10000u
#define BC_DOSE_LOW_MIN_US 50000u
#define BC_DOSE_QUEUE 15u
#define BC_RECORDER_TIMEOUT_US 2500000u
/* wl-juicer's own bound on its largest legal T_fault plus 50 ms (wl-juicer
 * spec §2.2.1): 4 revolutions at its 300 ms fallback (ruling R13). */
#define BC_WITNESS_FAULT_US 1450000u
#define BC_STATE_PERIOD_US 1000000u

#ifndef BC_FW_VERSION
#define BC_FW_VERSION 0u
#endif
#ifndef BC_BOARD_REV
#define BC_BOARD_REV 1u
#endif

/* The most frames one tick sends: the Ack of the Code handed last tick, the
 * answer to this tick's frame, and State. */
#define BC_TX_MAX 3u

/* The bridge's state: policy.py's BridgeState, field for field. */
typedef struct {
    uint32_t fw;                /* HelloAck.fw */
    uint8_t board_rev;          /* HelloAck.board_rev */
    bool session;               /* a session is open */
    bool armed;                 /* accepting Doses (ruling R27). Not the dose
                                   enable: see bc_state_msg_t and dose_oe */
    bool hb_lost;               /* this session's heartbeat deadline passed */
    uint64_t opened_us;         /* when the open session was opened */
    bool has_last_hb;           /* a Heartbeat has arrived since reset */
    uint64_t last_hb_us;        /*   when the last one arrived */
    bool has_last_barcode;      /* a barcode_out edge has arrived since reset */
    uint64_t last_barcode_us;   /*   when the last one arrived */
    bool has_witness_since;     /* the witness is HIGH (false while LOW) */
    uint64_t witness_since_us;  /*   since when */
    uint8_t queued;             /* pulses queued, not yet started (0..15) */
    bool pulse_high;            /* the dose line is HIGH */
    uint64_t rise_us;           /* when the HIGH pulse rose */
    uint64_t fall_us;           /* when the line last fell (reset counts) */
    uint32_t sample_index;      /* the next ADC_DRDY edge's index. Wraps at
                                   2^32, which the note puts outside the
                                   contract */
    bool has_code_ack;          /* a Code was handed last tick */
    uint16_t code_ack_seq;      /*   its seq, Acked this tick */
    bool has_last_state;        /* a State has been sent since reset */
    bc_state_msg_t last_state;  /*   the State last sent */
    uint64_t last_state_us;     /* when it was sent */
} bc_state_t;

/* One tick's inputs: policy.py's Inputs. */
typedef struct {
    uint64_t now_us;            /* the MCU's microsecond counter */
    const uint8_t *rx_frame;    /* the host frame received this tick, as
                                   wire bytes ending in its 0x00, or NULL.
                                   At most one frame per tick */
    size_t rx_len;              /* its length, terminator included */
    bool witness_high;          /* wl-juicer's witness line, level */
    bool barcode_edge;          /* a barcode_out edge since the last tick */
    bool adc_drdy;              /* an ADC_DRDY edge since the last tick */
} bc_inputs_t;

/* One tick's outputs: policy.py's Outputs. bc_tick zeroes the whole struct
 * before filling it. */
typedef struct {
    uint8_t n_tx;               /* frames to the host, 0..BC_TX_MAX */
    bc_msg_t tx[BC_TX_MAX];     /*   in order. The platform frames each with
                                   bc_encode and its own header seq */
    bool has_code_word;         /* a word to hand to the code PIO */
    uint16_t code_word;
    bool strobe;                /* == has_code_word */
    bool dose_mcu;              /* the dose line, before the buffer */
    bool dose_oe;               /* the dose buffer's enable: armed, or a
                                   started pulse still finishing (R24) */
    bool adc_run;               /* the scale ADC runs */
    uint8_t light;              /* BC_LIGHT_* */
    bool has_scale_index;       /* this tick counted an ADC_DRDY edge */
    uint32_t scale_index;       /*   the index of that sample: send
                                   Scale(scale_index, ...) for it */
} bc_outputs_t;

/* Power-up and MCU reset: closed, disarmed, queue empty, ADC stopped, dose
 * line LOW. The reset counts as the line's last fall, so the first pulse
 * after it still waits BC_DOSE_LOW_MIN_US. */
void bc_reset(bc_state_t *s);

/* One tick: policy.tick(). Steps, in the oracle's order:
 *   1. the barcode and witness inputs are recorded;
 *   2. an ADC_DRDY edge is counted, if the ADC was running before this tick;
 *   3. the heartbeat deadline is checked;
 *   4. the Ack for a Code handed on the previous tick goes out;
 *   5. the tick's host frame, if any, is decoded and answered;
 *   6. the dose pulse generator steps;
 *   7. State goes out if it changed or 1 s has passed since the last one.
 * So a Dose is answered before a pulse that falls on the same tick is
 * dropped from the count. */
void bc_tick(bc_state_t *s, const bc_inputs_t *in, bc_outputs_t *out);

/* The status light's rule (light.py; note §5). Never BC_LIGHT_OFF. */
uint8_t bc_light_for(bool session, bool hb_ok, bool recorder_ok, bool witness_fault,
                     bool armed, bool hb_lost);

#ifdef __cplusplus
}
#endif

#endif /* BRIDGE_CORE_H */
