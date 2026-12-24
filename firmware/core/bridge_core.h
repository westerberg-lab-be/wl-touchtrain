/*
 * bridge_core.h: the bridge MCU's frame codec and policy tick, in C.
 *
 * This is the C form of the Python oracle in wl_xarcade/bridge/
 * (protocol.py, witness.py, policy.py, light.py), protocol 4. It is held to
 * that oracle by docs/bridge-vectors/protocol-v4.json and policy-v4.json,
 * and the decoder by a seeded differential run against witness.py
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

#define BC_PROTOCOL_VERSION 4u

/* Message types: the wire's type byte. */
enum {
    BC_T_HELLO = 0x01,
    BC_T_SESSION = 0x02,
    BC_T_HEARTBEAT = 0x03,
    BC_T_CODE = 0x04,
    BC_T_DOSE = 0x05,
    BC_T_STOP = 0x06,
    BC_T_CLEAR_ANOMALY = 0x07,
    BC_T_ACK = 0x80,
    BC_T_HELLO_ACK = 0x81,
    BC_T_SCALE = 0x82,
    BC_T_STATE = 0x83,
    BC_T_REWARD = 0x84,
    BC_T_NACK = 0x8F
};

/* NackReason. 5 and 8 were earlier versions'; they are never used again. */
enum {
    BC_NACK_BAD_VERSION = 1,
    BC_NACK_NOT_OPEN = 2,
    BC_NACK_NOT_ARMED = 3,
    BC_NACK_K_RANGE = 4,
    BC_NACK_BAD_ARG = 6,
    BC_NACK_JUICER_NOT_READY = 7,
    BC_NACK_CODE_REFUSED = 9,       /* the output stage did not take it (R113) */
    BC_NACK_BUSY = 10,              /* a reward is running */
    BC_NACK_MINUTE_LIMIT = 11,
    BC_NACK_REPEATED = 12,          /* this reward's number was used before */
    BC_NACK_WRONG_REWARD = 13       /* not the reward that latched the anomaly */
};

/* RewardEnd. */
enum {
    BC_END_NONE = 0,                /* no reward yet since the board started */
    BC_END_DONE = 1,
    BC_END_NOT_CONFIRMED = 2,       /* a dose is missing, and the light is on */
    BC_END_WENT_DARK = 3,           /* a dose is missing, and it is dark */
    BC_END_CLOSED = 4,
    BC_END_NO_HEARTBEAT = 5,
    BC_END_PORT_CLOSED = 6,
    BC_END_STOPPED = 7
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

/* The largest inner frame (Reward: 4 header + 31 payload + 2 CRC) and the
 * largest frame on the wire (COBS adds one byte, plus the 0x00). */
#define BC_INNER_MAX 37u
#define BC_FRAME_MAX 39u

/* Payloads. Hello, Heartbeat and Stop have none. */
typedef struct { bool open; } bc_session_t;
typedef struct { uint16_t word; } bc_code_t;
typedef struct { uint32_t reward; uint8_t k; } bc_dose_t;        /* k 1..255 */
typedef struct { uint32_t reward; } bc_clear_anomaly_t;
typedef struct {
    uint8_t proto;
    uint32_t fw;
    uint8_t board_rev;
    uint8_t most_doses;
    uint16_t most_a_minute;
    uint32_t boot;
} bc_hello_ack_t;
typedef struct { uint16_t seq; uint64_t t_mcu_us; } bc_ack_t;
typedef struct { uint16_t seq; uint8_t reason; } bc_nack_t;      /* BC_NACK_* */
typedef struct { uint32_t index; int32_t ch0; int32_t ch1; uint8_t status; } bc_scale_t;

/* Reward, <IIBBBBBBBQQ> (31 bytes): how a reward ended. Final. */
typedef struct {
    uint32_t boot;
    uint32_t reward;
    uint8_t asked;
    uint8_t sent;
    uint8_t confirmed;
    uint8_t end;                /* BC_END_* */
    uint8_t odd_darks;
    uint8_t odd_lights;
    bool ready;                 /* the light is on, and no anomaly latched */
    uint64_t first_sent_us;     /* 0 if none */
    uint64_t last_confirmed_us; /* 0 if none */
} bc_reward_t;

/* State, <BBBBIHQ> (18 bytes): flags, light, owed, unsent, witnessed,
 * unwitnessed, last_witness_us. The flags are bits 0..6 in field order.
 * `armed` means the bridge is accepting Doses (ruling R27; note §2
 * "State.flags"). It is not the DOSE_OE line: for up to 10 ms after a
 * heartbeat loss or a close, armed is false while DOSE_OE stays up to finish
 * a pulse already started (ruling R24). */
typedef struct {
    bool armed;
    bool session;
    bool hb_ok;
    bool recorder_ok;
    bool witness_fault;
    bool juicer_ready;          /* a Dose would pass the readiness gate */
    bool witness_anomaly;       /* latched until ClearAnomaly names the reward */
    uint8_t light;                                        /* BC_LIGHT_* */
    uint8_t owed;               /* pulses sent and not confirmed, 0..2 */
    uint8_t unsent;             /* doses of the running reward not sent yet */
    uint32_t witnessed;         /* doses confirmed since the open (saturates) */
    uint16_t unwitnessed;       /* sent and never confirmed, since it (saturates) */
    uint64_t last_witness_us;   /* the last confirmed rise since it, or 0 */
} bc_state_msg_t;

typedef union {
    bc_session_t session;
    bc_code_t code;
    bc_dose_t dose;
    bc_clear_anomaly_t clear_anomaly;
    bc_hello_ack_t hello_ack;
    bc_ack_t ack;
    bc_nack_t nack;
    bc_scale_t scale;
    bc_state_msg_t state;
    bc_reward_t reward;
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
 * range (an unknown type, Dose k of 0, an unknown NackReason,
 * RewardEnd or LightPattern) or the frame does not fit in `cap`. BC_FRAME_MAX always
 * fits. On 0, out[0..cap) may hold a partial frame; nothing past cap is
 * written. */
size_t bc_encode(const bc_msg_t *m, uint16_t seq, uint8_t *out, size_t cap);

/* ---- Policy (interface note §3-§5, §7) -------------------------------------- */

#define BC_TICK_US 100u
#define BC_HEARTBEAT_TIMEOUT_US 1000000u
#define BC_DOSE_HIGH_US 10000u
#define BC_DOSE_LOW_MIN_US 50000u
#define BC_MOST_DOSES 137u              /* in one reward: under 10 mL at 0.0725 mL */
#define BC_MOST_A_MINUTE 275u           /* pulses in any 60 s: under 20 mL */
#define BC_MINUTE_S 60u
#define BC_OUTSTANDING_MAX 2u           /* sent and not confirmed */
#define BC_READY_LIT_US 200000u         /* light before a reward is accepted */
#define BC_AFTER_RESET_US 600000u       /* a former run's doses have come by then */
#define BC_STALL_US 300000u             /* without a confirmation */
#define BC_WENT_DARK_US 200000u         /* dark for so long at a stall */
#define BC_RECORDER_TIMEOUT_US 2500000u
#define BC_STATE_PERIOD_US 1000000u

/* The fast pump's light (witness.py), all from paper until measured. */
#define BC_LIT_US 18000u
#define BC_DARK_MIN_US 30000u
#define BC_DARK_MIN_LATE_US 55000u
#define BC_DARK_MIN_LONG_LIT_US 60000u
#define BC_LONG_LIT_US 30000u
#define BC_DARK_MIN_REST_US 70000u
#define BC_DARK_MAX_US 300000u
#define BC_FAULT_DARK_US 500000u
#define BC_REST_AFTER 16u
#define BC_STILL_MAYBE_US 35000u
#define BC_STILL_SURE_US 50000u

/* State.unwitnessed is a u16 and State.witnessed a u32: both saturate. */
#define BC_UNWITNESSED_MAX 0xFFFFu
#define BC_WITNESSED_MAX 0xFFFFFFFFu

#ifndef BC_FW_VERSION
#define BC_FW_VERSION 0u
#endif
#ifndef BC_BOARD_REV
#define BC_BOARD_REV 1u
#endif

/* The most frames one tick sends: a Code's Ack, two for a Hello or an open
 * (HelloAck and Reward; ruling N's State and the Ack), the result of a reward
 * that ends, and State. */
#define BC_TX_MAX 5u

/* ---- The light (witness.py) -------------------------------------------------- */

/* witness.py's Light, field for field. */
typedef struct {
    bool dark;                  /* no light is certain */
    uint64_t since_us;          /* since when it is dark, or lit */
    uint64_t lit_before_us;     /* how long the light before this dark lasted */
    bool has_rise;              /* dark: a light that is not certain yet */
    uint64_t rise_us;           /*   began here */
} bc_light_t;

enum { BC_EDGE_NONE = 0, BC_EDGE_RISE = 1, BC_EDGE_SHORT_LIGHT = 2 };

/* witness.py's Edge. All zero when there is none. */
typedef struct {
    uint8_t kind;               /* BC_EDGE_* */
    uint64_t dark_us;
    uint64_t lit_before_us;
    uint64_t dark_from_us;
    uint64_t rise_us;
} bc_edge_t;

void bc_light_reset(bc_light_t *w, uint64_t now_us);
bool bc_light_step(bc_light_t *w, uint64_t now_us, bool dark, bc_edge_t *ev);
uint64_t bc_light_lit_for(const bc_light_t *w, uint64_t now_us);
uint64_t bc_light_dark_for(const bc_light_t *w, uint64_t now_us);

/* ---- The bridge ---------------------------------------------------------- */

/* The bridge's state: policy.py's BridgeState, field for field. */
typedef struct {
    uint32_t fw;                /* HelloAck.fw */
    uint8_t board_rev;          /* HelloAck.board_rev */
    uint32_t boot;              /* drawn at random at each start */
    bool session;               /* a session is open */
    bool armed;                 /* accepting Doses (ruling R27). Not the dose
                                   enable: see bc_state_msg_t and dose_oe */
    bool hb_lost;               /* this session's heartbeat deadline passed */
    uint64_t opened_us;         /* when the open session was opened */
    bool has_last_hb;           /* a Heartbeat has arrived since reset */
    uint64_t last_hb_us;        /*   when the last one arrived */
    bool has_last_barcode;      /* a barcode_out edge has arrived since reset */
    uint64_t last_barcode_us;   /*   when the last one arrived */
    bc_light_t wit;             /* the light */
    uint8_t owed;               /* outstanding pulses, 0..BC_OUTSTANDING_MAX */
    uint64_t sends[BC_OUTSTANDING_MAX];     /*   when they were sent, oldest first */
    uint8_t unsent;             /* doses of the running reward not sent yet */
    uint32_t reward;            /* the running reward's number, or 0 */
    uint8_t asked;
    uint8_t sent;
    uint8_t confirmed;
    uint8_t odd_darks;
    uint8_t odd_lights;
    uint64_t first_sent_us;
    uint64_t last_confirmed_us;
    uint8_t stop;               /* why it was stopped (BC_END_*), or 0 */
    uint32_t last_number;       /* the highest number accepted since reset */
    bc_reward_t last_result;
    uint32_t anomaly_reward;    /* it stalled with the light on; 0: none did */
    bool has_turned;            /* a dose was confirmed since reset */
    uint64_t turned_us;         /*   the last one's rise */
    uint32_t rest;              /* bit n: n doses may have been given since the
                                   motor last stood still for 45 ms */
    uint32_t second;            /* whole seconds since the reset, */
    uint64_t second_us;         /*   and when this one began */
    uint32_t minute_s[BC_MINUTE_S + 1u];    /* by second % 61: the second, */
    uint16_t minute_n[BC_MINUTE_S + 1u];    /*   and the pulses sent in it */
    uint32_t witnessed;         /* doses confirmed since the open; saturates */
    uint16_t unwitnessed;       /* sent and never confirmed, since it; saturates */
    uint64_t last_witness_us;   /* the last confirmed rise since it, or 0 */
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
    bool witness_high;          /* the pump's light: HIGH is dark */
    bool barcode_edge;          /* a barcode_out edge since the last tick */
    bool adc_drdy;              /* an ADC_DRDY edge since the last tick */
    bool port_closed;           /* the host's port closed since the last tick.
                                   rx_frame is then of its next opening, never
                                   from before the closing (R112) */
    bool code_refused;          /* the output stage refused the word that the
                                   last tick handed over (R113) */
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

/* Power-up and MCU reset: closed, disarmed, nothing to send, ADC stopped,
 * dose line LOW. The reset counts as the line's last fall, and the light as
 * dark until it is certain. `boot` is a random number for this start. */
void bc_reset(bc_state_t *s, uint32_t boot);

/* One tick: policy.tick(), its steps in the order of policy.py's first lines. */
void bc_tick(bc_state_t *s, const bc_inputs_t *in, bc_outputs_t *out);

/* The status light's rule (light.py; note §5). Never BC_LIGHT_OFF. */
uint8_t bc_light_for(bool session, bool hb_ok, bool recorder_ok, bool witness_fault,
                     bool armed, bool hb_lost, bool witness_anomaly);

#ifdef __cplusplus
}
#endif

#endif /* BRIDGE_CORE_H */
