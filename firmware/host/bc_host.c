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
    SZ(bc_session_t), OF(bc_session_t, open), SZ(bc_code_t), OF(bc_code_t, word), SZ(bc_dose_t),
    OF(bc_dose_t, reward), OF(bc_dose_t, k), SZ(bc_clear_anomaly_t),
    OF(bc_clear_anomaly_t, reward), SZ(bc_hello_ack_t), OF(bc_hello_ack_t, proto),
    OF(bc_hello_ack_t, fw), OF(bc_hello_ack_t, board_rev), OF(bc_hello_ack_t, most_doses),
    OF(bc_hello_ack_t, most_a_minute), OF(bc_hello_ack_t, boot), SZ(bc_ack_t),
    OF(bc_ack_t, seq), OF(bc_ack_t, t_mcu_us), SZ(bc_nack_t), OF(bc_nack_t, seq),
    OF(bc_nack_t, reason), SZ(bc_scale_t), OF(bc_scale_t, index), OF(bc_scale_t, ch0),
    OF(bc_scale_t, ch1), OF(bc_scale_t, status), SZ(bc_reward_t), OF(bc_reward_t, boot),
    OF(bc_reward_t, reward), OF(bc_reward_t, asked), OF(bc_reward_t, sent),
    OF(bc_reward_t, confirmed), OF(bc_reward_t, end), OF(bc_reward_t, odd_darks),
    OF(bc_reward_t, odd_lights), OF(bc_reward_t, ready), OF(bc_reward_t, first_sent_us),
    OF(bc_reward_t, last_confirmed_us), SZ(bc_state_msg_t), OF(bc_state_msg_t, armed),
    OF(bc_state_msg_t, session), OF(bc_state_msg_t, hb_ok), OF(bc_state_msg_t, recorder_ok),
    OF(bc_state_msg_t, witness_fault), OF(bc_state_msg_t, juicer_ready),
    OF(bc_state_msg_t, witness_anomaly), OF(bc_state_msg_t, light), OF(bc_state_msg_t, owed),
    OF(bc_state_msg_t, unsent), OF(bc_state_msg_t, witnessed), OF(bc_state_msg_t, unwitnessed),
    OF(bc_state_msg_t, last_witness_us), SZ(bc_payload_t), OF(bc_payload_t, session),
    OF(bc_payload_t, code), OF(bc_payload_t, dose), OF(bc_payload_t, clear_anomaly),
    OF(bc_payload_t, hello_ack), OF(bc_payload_t, ack), OF(bc_payload_t, nack),
    OF(bc_payload_t, scale), OF(bc_payload_t, state), OF(bc_payload_t, reward), SZ(bc_msg_t),
    OF(bc_msg_t, type), OF(bc_msg_t, u), SZ(bc_frame_t), OF(bc_frame_t, has_header),
    OF(bc_frame_t, seq), OF(bc_frame_t, type), OF(bc_frame_t, msg), SZ(bc_light_t),
    OF(bc_light_t, dark), OF(bc_light_t, since_us), OF(bc_light_t, lit_before_us),
    OF(bc_light_t, has_rise), OF(bc_light_t, rise_us), SZ(bc_edge_t), OF(bc_edge_t, kind),
    OF(bc_edge_t, dark_us), OF(bc_edge_t, lit_before_us), OF(bc_edge_t, dark_from_us),
    OF(bc_edge_t, rise_us), SZ(bc_state_t), OF(bc_state_t, fw), OF(bc_state_t, board_rev),
    OF(bc_state_t, boot), OF(bc_state_t, session), OF(bc_state_t, armed),
    OF(bc_state_t, hb_lost), OF(bc_state_t, opened_us), OF(bc_state_t, has_last_hb),
    OF(bc_state_t, last_hb_us), OF(bc_state_t, has_last_barcode),
    OF(bc_state_t, last_barcode_us), OF(bc_state_t, wit), OF(bc_state_t, owed),
    OF(bc_state_t, sends), OF(bc_state_t, unsent), OF(bc_state_t, reward),
    OF(bc_state_t, asked), OF(bc_state_t, sent), OF(bc_state_t, confirmed),
    OF(bc_state_t, odd_darks), OF(bc_state_t, odd_lights), OF(bc_state_t, first_sent_us),
    OF(bc_state_t, last_confirmed_us), OF(bc_state_t, stop), OF(bc_state_t, last_number),
    OF(bc_state_t, last_result), OF(bc_state_t, anomaly_reward), OF(bc_state_t, has_turned),
    OF(bc_state_t, turned_us), OF(bc_state_t, rest), OF(bc_state_t, second),
    OF(bc_state_t, second_us), OF(bc_state_t, minute_s), OF(bc_state_t, minute_n),
    OF(bc_state_t, witnessed), OF(bc_state_t, unwitnessed), OF(bc_state_t, last_witness_us),
    OF(bc_state_t, pulse_high), OF(bc_state_t, rise_us), OF(bc_state_t, fall_us),
    OF(bc_state_t, sample_index), OF(bc_state_t, has_code_ack), OF(bc_state_t, code_ack_seq),
    OF(bc_state_t, has_last_state), OF(bc_state_t, last_state), OF(bc_state_t, last_state_us),
    SZ(bc_inputs_t), OF(bc_inputs_t, now_us), OF(bc_inputs_t, rx_frame),
    OF(bc_inputs_t, rx_len), OF(bc_inputs_t, witness_high), OF(bc_inputs_t, barcode_edge),
    OF(bc_inputs_t, adc_drdy), OF(bc_inputs_t, port_closed), OF(bc_inputs_t, code_refused),
    SZ(bc_outputs_t), OF(bc_outputs_t, n_tx), OF(bc_outputs_t, tx),
    OF(bc_outputs_t, has_code_word), OF(bc_outputs_t, code_word), OF(bc_outputs_t, strobe),
    OF(bc_outputs_t, dose_mcu), OF(bc_outputs_t, dose_oe), OF(bc_outputs_t, adc_run),
    OF(bc_outputs_t, light), OF(bc_outputs_t, has_scale_index), OF(bc_outputs_t, scale_index),
    K(BC_PROTOCOL_VERSION), K(BC_INNER_MAX), K(BC_FRAME_MAX), K(BC_TICK_US),
    K(BC_HEARTBEAT_TIMEOUT_US), K(BC_DOSE_HIGH_US), K(BC_DOSE_LOW_MIN_US), K(BC_MOST_DOSES),
    K(BC_MOST_A_MINUTE), K(BC_MINUTE_S), K(BC_OUTSTANDING_MAX), K(BC_READY_LIT_US),
    K(BC_AFTER_RESET_US), K(BC_STALL_US), K(BC_WENT_DARK_US), K(BC_RECORDER_TIMEOUT_US),
    K(BC_STATE_PERIOD_US), K(BC_LIT_US), K(BC_DARK_MIN_US), K(BC_DARK_MIN_LATE_US),
    K(BC_DARK_MIN_LONG_LIT_US), K(BC_LONG_LIT_US), K(BC_DARK_MIN_REST_US), K(BC_DARK_MAX_US),
    K(BC_FAULT_DARK_US), K(BC_REST_AFTER), K(BC_STILL_MAYBE_US), K(BC_STILL_SURE_US),
    K(BC_UNWITNESSED_MAX), K(BC_WITNESSED_MAX), K(BC_FW_VERSION), K(BC_BOARD_REV), K(BC_TX_MAX),
    K(BC_T_HELLO), K(BC_T_SESSION), K(BC_T_HEARTBEAT), K(BC_T_CODE), K(BC_T_DOSE), K(BC_T_STOP),
    K(BC_T_CLEAR_ANOMALY), K(BC_T_ACK), K(BC_T_HELLO_ACK), K(BC_T_SCALE), K(BC_T_STATE),
    K(BC_T_REWARD), K(BC_T_NACK), K(BC_NACK_BAD_VERSION), K(BC_NACK_NOT_OPEN),
    K(BC_NACK_NOT_ARMED), K(BC_NACK_K_RANGE), K(BC_NACK_BAD_ARG), K(BC_NACK_JUICER_NOT_READY),
    K(BC_NACK_CODE_REFUSED), K(BC_NACK_BUSY), K(BC_NACK_MINUTE_LIMIT), K(BC_NACK_REPEATED),
    K(BC_NACK_WRONG_REWARD), K(BC_END_NONE), K(BC_END_DONE), K(BC_END_NOT_CONFIRMED),
    K(BC_END_WENT_DARK), K(BC_END_CLOSED), K(BC_END_NO_HEARTBEAT), K(BC_END_PORT_CLOSED),
    K(BC_END_STOPPED), K(BC_LIGHT_OFF), K(BC_LIGHT_GREEN_SLOW), K(BC_LIGHT_AMBER_IDLE),
    K(BC_LIGHT_RED_FAST), K(BC_EDGE_NONE), K(BC_EDGE_RISE), K(BC_EDGE_SHORT_LIGHT),
};

const bc_fact_t *bc_host_facts(size_t *n);

const bc_fact_t *bc_host_facts(size_t *n)
{
    *n = sizeof facts / sizeof facts[0];
    return facts;
}
