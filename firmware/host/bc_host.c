/*
 * bc_host.c: host-only facts about bridge_core, for tests/test_c_core.py.
 * Linked into the host library, never into the target firmware.
 *
 * bc_host_facts() lists every struct's size, every field's offset and every
 * constant, so the ctypes mirrors in the test can be checked against the
 * compiler's layout instead of trusted.
 */
#include <stddef.h>
#include <stdint.h>

#include "bridge_core.h"

typedef struct {
    const char *name;
    uint64_t value;
} bc_fact_t;

#define SZ(t) {"sizeof " #t, sizeof(t)}
#define OF(t, f) {#t "." #f, offsetof(t, f)}
#define K(c) {#c, (c)}

static const bc_fact_t facts[] = {
    SZ(bc_session_t), OF(bc_session_t, open), OF(bc_session_t, revs),
    SZ(bc_code_t), OF(bc_code_t, word),
    SZ(bc_dose_t), OF(bc_dose_t, k),
    SZ(bc_hello_ack_t), OF(bc_hello_ack_t, proto), OF(bc_hello_ack_t, fw),
    OF(bc_hello_ack_t, board_rev),
    SZ(bc_ack_t), OF(bc_ack_t, seq), OF(bc_ack_t, t_mcu_us),
    SZ(bc_nack_t), OF(bc_nack_t, seq), OF(bc_nack_t, reason),
    SZ(bc_scale_t), OF(bc_scale_t, index), OF(bc_scale_t, ch0), OF(bc_scale_t, ch1),
    OF(bc_scale_t, status),
    SZ(bc_state_msg_t), OF(bc_state_msg_t, armed), OF(bc_state_msg_t, session),
    OF(bc_state_msg_t, hb_ok), OF(bc_state_msg_t, recorder_ok),
    OF(bc_state_msg_t, witness_fault), OF(bc_state_msg_t, juicer_ready),
    OF(bc_state_msg_t, witness_anomaly), OF(bc_state_msg_t, light), OF(bc_state_msg_t, owed),
    OF(bc_state_msg_t, witnessed), OF(bc_state_msg_t, unwitnessed),
    OF(bc_state_msg_t, last_witness_us),
    SZ(bc_payload_t), OF(bc_payload_t, session), OF(bc_payload_t, code),
    OF(bc_payload_t, dose), OF(bc_payload_t, hello_ack), OF(bc_payload_t, ack),
    OF(bc_payload_t, nack), OF(bc_payload_t, scale), OF(bc_payload_t, state),
    SZ(bc_msg_t), OF(bc_msg_t, type), OF(bc_msg_t, u),
    SZ(bc_frame_t), OF(bc_frame_t, has_header), OF(bc_frame_t, seq), OF(bc_frame_t, type),
    OF(bc_frame_t, msg),
    SZ(bc_witness_t), OF(bc_witness_t, dark), OF(bc_witness_t, dark_start_us),
    OF(bc_witness_t, has_lit_start), OF(bc_witness_t, lit_start_us),
    OF(bc_witness_t, prev_lit_long), OF(bc_witness_t, glitched),
    SZ(bc_witness_event_t), OF(bc_witness_event_t, kind), OF(bc_witness_event_t, start_us),
    OF(bc_witness_event_t, end_us),
    SZ(bc_state_t), OF(bc_state_t, fw), OF(bc_state_t, board_rev), OF(bc_state_t, session),
    OF(bc_state_t, armed), OF(bc_state_t, hb_lost), OF(bc_state_t, opened_us),
    OF(bc_state_t, has_last_hb), OF(bc_state_t, last_hb_us),
    OF(bc_state_t, has_last_barcode), OF(bc_state_t, last_barcode_us),
    OF(bc_state_t, wit), OF(bc_state_t, revs), OF(bc_state_t, owed),
    OF(bc_state_t, owed_unknown), OF(bc_state_t, has_owed_floor), OF(bc_state_t, owed_floor),
    OF(bc_state_t, has_last_send), OF(bc_state_t, last_send_us), OF(bc_state_t, resync_done),
    OF(bc_state_t, witnessed), OF(bc_state_t, unwitnessed), OF(bc_state_t, last_witness_us),
    OF(bc_state_t, anomaly),
    OF(bc_state_t, queued), OF(bc_state_t, pulse_high), OF(bc_state_t, rise_us),
    OF(bc_state_t, fall_us), OF(bc_state_t, sample_index), OF(bc_state_t, has_code_ack),
    OF(bc_state_t, code_ack_seq), OF(bc_state_t, has_last_state),
    OF(bc_state_t, last_state), OF(bc_state_t, last_state_us),
    SZ(bc_inputs_t), OF(bc_inputs_t, now_us), OF(bc_inputs_t, rx_frame),
    OF(bc_inputs_t, rx_len), OF(bc_inputs_t, witness_high), OF(bc_inputs_t, barcode_edge),
    OF(bc_inputs_t, adc_drdy), OF(bc_inputs_t, port_closed), OF(bc_inputs_t, code_refused),
    SZ(bc_outputs_t), OF(bc_outputs_t, n_tx), OF(bc_outputs_t, tx),
    OF(bc_outputs_t, has_code_word), OF(bc_outputs_t, code_word), OF(bc_outputs_t, strobe),
    OF(bc_outputs_t, dose_mcu), OF(bc_outputs_t, dose_oe), OF(bc_outputs_t, adc_run),
    OF(bc_outputs_t, light), OF(bc_outputs_t, has_scale_index),
    OF(bc_outputs_t, scale_index),
    K(BC_PROTOCOL_VERSION), K(BC_INNER_MAX), K(BC_FRAME_MAX), K(BC_TX_MAX),
    K(BC_TICK_US), K(BC_HEARTBEAT_TIMEOUT_US), K(BC_DOSE_HIGH_US), K(BC_DOSE_LOW_MIN_US),
    K(BC_DOSE_QUEUE), K(BC_RECORDER_TIMEOUT_US), K(BC_WITNESS_FAULT_US),
    K(BC_STATE_PERIOD_US), K(BC_FW_VERSION), K(BC_BOARD_REV),
    K(BC_GLITCH_LIT_MAX_US), K(BC_READY_LIT_US), K(BC_RESYNC_LIT_US),
    K(BC_REVS_MIN), K(BC_REVS_MAX), K(BC_UNWITNESSED_MAX), K(BC_WITNESSED_MAX),
    {"BC_MIN_DOSE_US[1]", BC_MIN_DOSE_US_1}, {"BC_MIN_DOSE_US[2]", BC_MIN_DOSE_US_2},
    {"BC_MIN_DOSE_US[3]", BC_MIN_DOSE_US_3}, {"BC_MIN_DOSE_US[4]", BC_MIN_DOSE_US_4},
    {"BC_T_FAULT_US[1]", BC_T_FAULT_US_1}, {"BC_T_FAULT_US[2]", BC_T_FAULT_US_2},
    {"BC_T_FAULT_US[3]", BC_T_FAULT_US_3}, {"BC_T_FAULT_US[4]", BC_T_FAULT_US_4},
    K(BC_NACK_BAD_VERSION), K(BC_NACK_NOT_OPEN), K(BC_NACK_NOT_ARMED), K(BC_NACK_K_RANGE),
    K(BC_NACK_QUEUE_FULL), K(BC_NACK_BAD_ARG), K(BC_NACK_JUICER_NOT_READY),
    K(BC_NACK_REVS_UNKNOWN), K(BC_NACK_CODE_REFUSED),
    K(BC_WIT_NONE), K(BC_WIT_DOSE), K(BC_WIT_DARK_EXPLAINS), K(BC_WIT_DARK_OTHER),
};

const bc_fact_t *bc_host_facts(size_t *n);

const bc_fact_t *bc_host_facts(size_t *n)
{
    *n = sizeof facts / sizeof facts[0];
    return facts;
}
