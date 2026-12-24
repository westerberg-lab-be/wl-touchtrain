/*
 * bridge_core.h: the bridge MCU's frame codec and policy tick, in C.
 *
 * This is the C form of the Python oracle in wl_xarcade/bridge/
 * (protocol.py, witness.py, policy.py, light.py), protocol 3. It is held to
 * that oracle by docs/bridge-vectors/protocol-v3.json and policy-v3.json,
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

#define BC_PROTOCOL_VERSION 3u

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
    BC_NACK_BAD_ARG = 6,
    BC_NACK_JUICER_NOT_READY = 7,   /* Dose: the juicer is not ready (R78, R106) */
    BC_NACK_REVS_UNKNOWN = 8,       /* Session open: revs outside 1..4 */
    BC_NACK_CODE_REFUSED = 9        /* Code: the output stage did not take it (R113) */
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

/* The largest inner frame (State: 4 header + 17 payload + 2 CRC) and the
 * largest frame on the wire (COBS adds one byte, plus the 0x00). */
#define BC_INNER_MAX 23u
#define BC_FRAME_MAX 25u

/* Payloads. Hello and Heartbeat have none. */
/* Session, <BB>: `revs` is the open's revolutions per dose. Any value
 * decodes; an open answers REVS_UNKNOWN unless it is 1..4, and a close
 * carries it and ignores it. */
typedef struct { bool open; uint8_t revs; } bc_session_t;
typedef struct { uint16_t word; } bc_code_t;
typedef struct { uint8_t k; } bc_dose_t;                 /* 1..15 */
typedef struct { uint8_t proto; uint32_t fw; uint8_t board_rev; } bc_hello_ack_t;
typedef struct { uint16_t seq; uint64_t t_mcu_us; } bc_ack_t;
typedef struct { uint16_t seq; uint8_t reason; } bc_nack_t;      /* BC_NACK_* */
typedef struct { uint32_t index; int32_t ch0; int32_t ch1; uint8_t status; } bc_scale_t;

/* State v2, <BBBIHQ> (17 bytes): flags, light, owed, witnessed,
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
    bool juicer_ready;          /* a Dose would pass the readiness gate (R78, R106) */
    bool witness_anomaly;       /* latched until a new open */
    uint8_t light;                                        /* BC_LIGHT_* */
    uint8_t owed;               /* pulses sent less doses witnessed, 0..15 */
    uint32_t witnessed;         /* doses witnessed since the open (saturates) */
    uint16_t unwitnessed;       /* owed written off since the open (saturates) */
    uint64_t last_witness_us;   /* lit edge of the last dose witnessed, or 0 */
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
 * spec §2.2.1): 4 revolutions at its 300 ms fallback (ruling R13). The
 * fault threshold while no revs is known (after a reset, before the first
 * open). */
#define BC_WITNESS_FAULT_US 1450000u
#define BC_STATE_PERIOD_US 1000000u

/* The witness decoder's timing (witness.py). A lit run ends a dark interval
 * only if it lasts more than BC_GLITCH_LIT_MAX_US; the juicer is ready once
 * lit for more than BC_READY_LIT_US; rule 4's resync runs once lit for more
 * than BC_RESYNC_LIT_US since the dark and the last pulse. */
#define BC_GLITCH_LIT_MAX_US 35000u
#define BC_READY_LIT_US 60000u
#define BC_RESYNC_LIT_US 350000u

/* Session(open).revs, revolutions per dose; 0 in bc_state_t.revs means
 * unknown (the oracle's None). */
#define BC_REVS_MIN 1u
#define BC_REVS_MAX 4u

/* The dose windows by revs (µs): a dark of length in [MIN_DOSE, T_FAULT)
 * after a long lit run, with no glitch inside, is a dose; one of T_FAULT or
 * more is a fault. bridge_core.c holds them as static const tables indexed
 * by revs - 1; the macros are their values, for the tables and for
 * bc_host.c. */
#define BC_MIN_DOSE_US_1 152600u
#define BC_MIN_DOSE_US_2 448900u
#define BC_MIN_DOSE_US_3 745200u
#define BC_MIN_DOSE_US_4 1041500u
#define BC_T_FAULT_US_1 500000u
#define BC_T_FAULT_US_2 800000u
#define BC_T_FAULT_US_3 1100000u
#define BC_T_FAULT_US_4 1400000u

/* State.unwitnessed is a u16 and State.witnessed a u32: both saturate. */
#define BC_UNWITNESSED_MAX 0xFFFFu
#define BC_WITNESSED_MAX 0xFFFFFFFFu

#ifndef BC_FW_VERSION
#define BC_FW_VERSION 0u
#endif
#ifndef BC_BOARD_REV
#define BC_BOARD_REV 1u
#endif

/* The most frames one tick sends: the Ack of the Code handed last tick,
 * ruling N's State before an open resets the counters, the answer to this
 * tick's frame, and step 7's State. */
#define BC_TX_MAX 4u

/* ---- The witness decoder (witness.py) --------------------------------------- */

/* The decoder's state: witness.py's WitnessState, field for field. */
typedef struct {
    bool dark;                  /* the filtered level */
    uint64_t dark_start_us;     /* start of the current dark interval;
                                   meaningful only while `dark` (the oracle's
                                   None otherwise) */
    bool has_lit_start;         /* a raw lit run is open */
    uint64_t lit_start_us;      /*   since when */
    bool prev_lit_long;         /* the lit run before this dark was > 35 ms */
    bool glitched;              /* a lit run <= 35 ms ended back into dark
                                   inside the current dark interval */
} bc_witness_t;

/* bc_witness_event_t.kind: witness.py's Event.kind, and none. */
enum {
    BC_WIT_NONE = 0,
    BC_WIT_DOSE = 1,
    BC_WIT_DARK_EXPLAINS = 2,
    BC_WIT_DARK_OTHER = 3
};

/* One dark interval, classified when its end is proven: witness.py's Event.
 * `end_us` is the lit edge. All zero when there is no event. */
typedef struct {
    uint8_t kind;               /* BC_WIT_* */
    uint64_t start_us;
    uint64_t end_us;
} bc_witness_event_t;

/* WitnessState.reset(now_us): a dark interval starts at the reset. A line
 * already lit at reset closes it as a zero-length BC_WIT_DARK_OTHER. */
void bc_witness_reset(bc_witness_t *w, uint64_t now_us);

/* witness.step(): one sample of the line (`line_dark`: the witness input is
 * HIGH). `revs` 1..4 selects the windows; 0 (or anything outside 1..4) is
 * unknown, when no dark is a dose. Writes *ev (all zero if none) and returns
 * whether there is an event. */
bool bc_witness_step(bc_witness_t *w, uint64_t now_us, bool line_dark, uint8_t revs,
                     bc_witness_event_t *ev);

/* witness.lit_for(): the current raw lit run, 0 while there is none. */
uint64_t bc_witness_lit_for(const bc_witness_t *w, uint64_t now_us);

/* witness.dark_for(): the current dark interval's length, across glitches;
 * 0 once it has ended. */
uint64_t bc_witness_dark_for(const bc_witness_t *w, uint64_t now_us);

/* witness.fault() (ruling H): false unless dark; the dark measured to the
 * open lit edge while a lit run is pending, to now otherwise, against
 * T_fault for `revs`, or BC_WITNESS_FAULT_US while revs is unknown. */
bool bc_witness_fault(const bc_witness_t *w, uint64_t now_us, uint8_t revs);

/* ---- The bridge ---------------------------------------------------------- */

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
    bc_witness_t wit;           /* the witness decoder */
    uint8_t revs;               /* the open's revs, 1..4; kept after a close;
                                   0 (unknown) from reset until the first open */
    uint8_t owed;               /* pulses sent (leading edge) less doses
                                   witnessed; 0..BC_DOSE_QUEUE */
    bool owed_unknown;          /* owed is not known: from reset to a resync */
    bool has_owed_floor;        /* an explaining dark since the last resync */
    uint8_t owed_floor;         /*   the lowest owed since it */
    bool has_last_send;         /* a pulse has risen since reset */
    uint64_t last_send_us;      /*   the last one's leading edge */
    bool resync_done;           /* rule 4 has run since its condition last
                                   became true (cleared while it is false) */
    uint32_t witnessed;         /* doses witnessed since the open; saturates */
    uint16_t unwitnessed;       /* owed written off since the open; saturates */
    uint64_t last_witness_us;   /* lit edge of the last dose witnessed, or 0 */
    bool anomaly;               /* witness_anomaly: latched until a new open */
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

/* Power-up and MCU reset: closed, disarmed, queue empty, ADC stopped, dose
 * line LOW. The reset counts as the line's last fall, so the first pulse
 * after it still waits BC_DOSE_LOW_MIN_US. The count is unknown until a
 * resync, revs is unknown until an open, and the decoder starts dark at the
 * reset. */
void bc_reset(bc_state_t *s);

/* One tick: policy.tick(). Steps, in the oracle's order:
 *   1. the barcode input is recorded; the witness decoder steps and its
 *      event is counted; then rule 4's resync;
 *   2. an ADC_DRDY edge is counted, if the ADC was running before this tick;
 *   3. a closed port ends the session, as a close does, with no Ack (R112);
 *      the heartbeat deadline is checked; then, while the witness is in
 *      fault (with the revs before this tick's frame), the pulses not
 *      started are discarded (ruling K);
 *   4. the Ack for a Code handed on the previous tick goes out, or
 *      Nack(CODE_REFUSED) (R113);
 *   5. the tick's host frame, if any, is decoded and answered. A valid
 *      open first sends the State as it stands, if a field it resets
 *      (witnessed, unwitnessed, last_witness_us, the anomaly) differs from
 *      the last State sent (ruling N), then resets them;
 *   6. the dose pulse generator steps; a rising edge adds 1 to owed;
 *   7. State goes out if it changed, 1 s has passed since the last one, or
 *      this tick answered a Hello (R112).
 * So a Dose is answered before the pulse generator steps on the same tick. */
void bc_tick(bc_state_t *s, const bc_inputs_t *in, bc_outputs_t *out);

/* The status light's rule (light.py; note §5). Never BC_LIGHT_OFF. */
uint8_t bc_light_for(bool session, bool hb_ok, bool recorder_ok, bool witness_fault,
                     bool armed, bool hb_lost, bool witness_anomaly);

#ifdef __cplusplus
}
#endif

#endif /* BRIDGE_CORE_H */
