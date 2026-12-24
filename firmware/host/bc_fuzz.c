/*
 * bc_fuzz.c: bc_decode_frame over a stream of frames, for the sanitizer run
 * in tests/test_c_core.py. Each frame arrives as a u32 little-endian length
 * then its bytes, and is copied into a buffer of exactly that length, so
 * AddressSanitizer catches a read one byte past it. One line per frame:
 *
 *   M <seq> <Type> <fields...>       decoded (booleans 0/1, enums by name)
 *   E <kind> <seq|-> <type|->        a decode error
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include "bridge_core.h"

static const char *const kinds[] = {"", "cobs", "short", "crc", "bad_version",
                                    "unknown_type", "bad_length", "bad_arg"};
static const char *const reasons[] = {"", "BAD_VERSION", "NOT_OPEN", "NOT_ARMED",
                                      "K_RANGE", "", "BAD_ARG",
                                      "JUICER_NOT_READY", "", "CODE_REFUSED", "BUSY",
                                      "MINUTE_LIMIT", "REPEATED", "WRONG_REWARD"};
static const char *const ends[] = {"NONE", "DONE", "NOT_CONFIRMED", "WENT_DARK", "CLOSED",
                                   "NO_HEARTBEAT", "PORT_CLOSED", "STOPPED"};
static const char *const lights[] = {"OFF", "GREEN_SLOW", "AMBER_IDLE", "RED_FAST"};

static void print_msg(uint16_t seq, const bc_msg_t *m)
{
    const bc_payload_t *u = &m->u;
    switch (m->type) {
    case BC_T_HELLO: printf("M %u Hello\n", seq); break;
    case BC_T_HEARTBEAT: printf("M %u Heartbeat\n", seq); break;
    case BC_T_STOP: printf("M %u Stop\n", seq); break;
    case BC_T_SESSION: printf("M %u Session %d\n", seq, u->session.open); break;
    case BC_T_CLEAR_ANOMALY:
        printf("M %u ClearAnomaly %lu\n", seq, (unsigned long)u->clear_anomaly.reward);
        break;
    case BC_T_CODE: printf("M %u Code %u\n", seq, u->code.word); break;
    case BC_T_DOSE:
        printf("M %u Dose %lu %u\n", seq, (unsigned long)u->dose.reward, u->dose.k);
        break;
    case BC_T_HELLO_ACK:
        printf("M %u HelloAck %u %lu %u %u %u %lu\n", seq, u->hello_ack.proto,
               (unsigned long)u->hello_ack.fw, u->hello_ack.board_rev, u->hello_ack.most_doses,
               u->hello_ack.most_a_minute, (unsigned long)u->hello_ack.boot);
        break;
    case BC_T_ACK:
        printf("M %u Ack %u %llu\n", seq, u->ack.seq, (unsigned long long)u->ack.t_mcu_us);
        break;
    case BC_T_NACK: printf("M %u Nack %u %s\n", seq, u->nack.seq, reasons[u->nack.reason]); break;
    case BC_T_SCALE:
        printf("M %u Scale %lu %ld %ld %u\n", seq, (unsigned long)u->scale.index,
               (long)u->scale.ch0, (long)u->scale.ch1, u->scale.status);
        break;
    case BC_T_STATE:
        printf("M %u State %d %d %d %d %d %d %d %s %u %u %lu %u %llu\n", seq, u->state.armed,
               u->state.session, u->state.hb_ok, u->state.recorder_ok, u->state.witness_fault,
               u->state.juicer_ready, u->state.witness_anomaly, lights[u->state.light],
               u->state.owed, u->state.unsent, (unsigned long)u->state.witnessed, u->state.unwitnessed,
               (unsigned long long)u->state.last_witness_us);
        break;
    case BC_T_REWARD:
        printf("M %u Reward %lu %lu %u %u %u %s %u %u %d %llu %llu\n", seq,
               (unsigned long)u->reward.boot, (unsigned long)u->reward.reward, u->reward.asked,
               u->reward.sent, u->reward.confirmed, ends[u->reward.end], u->reward.odd_darks,
               u->reward.odd_lights, u->reward.ready, (unsigned long long)u->reward.first_sent_us,
               (unsigned long long)u->reward.last_confirmed_us);
        break;
    default: printf("M %u ?\n", seq); break;
    }
}

int main(void)
{
    unsigned char hdr[4];
    while (fread(hdr, 1, 4, stdin) == 4) {
        size_t n = (size_t)hdr[0] | ((size_t)hdr[1] << 8) | ((size_t)hdr[2] << 16) |
                   ((size_t)hdr[3] << 24);
        uint8_t *frame = malloc(n ? n : 1);     /* the driver may allocate; the core may not */
        if (frame == NULL || fread(frame, 1, n, stdin) != n) {
            free(frame);
            return 2;
        }
        bc_frame_t f;
        int rc = bc_decode_frame(frame, n, &f);
        if (rc == BC_OK) {
            print_msg(f.seq, &f.msg);
        } else if (f.has_header) {
            printf("E %s %u %u\n", kinds[-rc], f.seq, f.type);
        } else {
            printf("E %s - -\n", kinds[-rc]);
        }
        free(frame);
    }
    return 0;
}
