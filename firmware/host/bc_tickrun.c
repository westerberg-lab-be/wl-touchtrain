/*
 * bc_tickrun.c: one policy-v4.json scenario through bc_tick, for the
 * sanitizer run in tests/test_c_core.py. Input on stdin, one record a line:
 *
 *   N <ticks> <tick_us>
 *   I <i> <reset 0|1> <witness -1|0|1> <barcode 0|1> <drdy 0|1>
 *     <closed 0|1> <refused 0|1> <frame_hex|->
 *
 * (`witness` -1 leaves the level as it was.) Output is the scenario's
 * run-length "outputs" list, one JSON record a line, emitted when a tick's
 * outputs differ from the last tick's. Each frame is copied into a buffer of
 * exactly its length, so AddressSanitizer catches a read past it.
 */
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "bridge_core.h"

static const char *const reasons[] = {"", "BAD_VERSION", "NOT_OPEN", "NOT_ARMED",
                                      "K_RANGE", "", "BAD_ARG", "JUICER_NOT_READY", "",
                                      "CODE_REFUSED", "BUSY", "MINUTE_LIMIT", "REPEATED",
                                      "WRONG_REWARD"};
static const char *const ends[] = {"NONE", "DONE", "NOT_CONFIRMED", "WENT_DARK", "CLOSED",
                                   "NO_HEARTBEAT", "PORT_CLOSED", "STOPPED"};
static const char *const lights[] = {"OFF", "GREEN_SLOW", "AMBER_IDLE", "RED_FAST"};

#define B(x) ((x) ? "true" : "false")

static int msg_json(char *p, size_t cap, const bc_msg_t *m)
{
    const bc_payload_t *u = &m->u;
    switch (m->type) {
    case BC_T_ACK:
        return snprintf(p, cap, "{\"type\":\"Ack\",\"seq\":%u,\"t_mcu_us\":%" PRIu64 "}",
                        u->ack.seq, u->ack.t_mcu_us);
    case BC_T_NACK:
        return snprintf(p, cap, "{\"type\":\"Nack\",\"seq\":%u,\"reason\":\"%s\"}",
                        u->nack.seq, reasons[u->nack.reason]);
    case BC_T_HELLO_ACK:
        return snprintf(p, cap,
                        "{\"type\":\"HelloAck\",\"proto\":%u,\"fw\":%" PRIu32
                        ",\"board_rev\":%u,\"most_doses\":%u,\"most_a_minute\":%u,"
                        "\"boot\":%" PRIu32 "}",
                        u->hello_ack.proto, u->hello_ack.fw, u->hello_ack.board_rev,
                        u->hello_ack.most_doses, u->hello_ack.most_a_minute, u->hello_ack.boot);
    case BC_T_REWARD:
        return snprintf(p, cap,
                        "{\"type\":\"Reward\",\"boot\":%" PRIu32 ",\"reward\":%" PRIu32
                        ",\"asked\":%u,\"sent\":%u,\"confirmed\":%u,\"end\":\"%s\","
                        "\"odd_darks\":%u,\"odd_lights\":%u,\"ready\":%s,"
                        "\"first_sent_us\":%" PRIu64 ",\"last_confirmed_us\":%" PRIu64 "}",
                        u->reward.boot, u->reward.reward, u->reward.asked, u->reward.sent,
                        u->reward.confirmed, ends[u->reward.end], u->reward.odd_darks,
                        u->reward.odd_lights, B(u->reward.ready), u->reward.first_sent_us,
                        u->reward.last_confirmed_us);
    case BC_T_STATE:
        return snprintf(p, cap,
                        "{\"type\":\"State\",\"armed\":%s,\"session\":%s,\"hb_ok\":%s,"
                        "\"recorder_ok\":%s,\"witness_fault\":%s,\"juicer_ready\":%s,"
                        "\"witness_anomaly\":%s,\"light\":\"%s\",\"owed\":%u,\"unsent\":%u,"
                        "\"witnessed\":%" PRIu32 ",\"unwitnessed\":%u,"
                        "\"last_witness_us\":%" PRIu64 "}",
                        B(u->state.armed), B(u->state.session), B(u->state.hb_ok),
                        B(u->state.recorder_ok), B(u->state.witness_fault),
                        B(u->state.juicer_ready), B(u->state.witness_anomaly),
                        lights[u->state.light], u->state.owed, u->state.unsent, u->state.witnessed,
                        u->state.unwitnessed, u->state.last_witness_us);
    default:
        return snprintf(p, cap, "{\"type\":\"?%u\"}", m->type);
    }
}

static void outputs_json(char *buf, size_t cap, const bc_outputs_t *o)
{
    size_t n = 0;
    n += (size_t)snprintf(buf + n, cap - n, "\"tx\":[");
    for (unsigned j = 0; j < o->n_tx; j++) {
        if (j) {
            n += (size_t)snprintf(buf + n, cap - n, ",");
        }
        n += (size_t)msg_json(buf + n, cap - n, &o->tx[j]);
    }
    n += (size_t)snprintf(buf + n, cap - n, "],\"code_word\":");
    n += (size_t)(o->has_code_word ? snprintf(buf + n, cap - n, "%u", o->code_word)
                                   : snprintf(buf + n, cap - n, "null"));
    n += (size_t)snprintf(buf + n, cap - n,
                          ",\"strobe\":%s,\"dose_mcu\":%s,\"dose_oe\":%s,\"adc_run\":%s,"
                          "\"light\":\"%s\",\"scale_index\":",
                          B(o->strobe), B(o->dose_mcu), B(o->dose_oe), B(o->adc_run),
                          lights[o->light]);
    if (o->has_scale_index) {
        snprintf(buf + n, cap - n, "%" PRIu32, o->scale_index);
    } else {
        snprintf(buf + n, cap - n, "null");
    }
}

/* A frame's hex: up to 2047 bytes of frame. A longer one is refused (exit 2),
 * never cut: a cut frame's tail would be read as the next record. */
#define HEX_MAX 4096

typedef struct {
    long i;
    int reset, witness, barcode, drdy, closed, refused;
    char hex[HEX_MAX];
} rec_t;

static int read_rec(rec_t *r)
{
    if (scanf(" I %ld %d %d %d %d %d %d %4095s", &r->i, &r->reset, &r->witness, &r->barcode,
              &r->drdy, &r->closed, &r->refused, r->hex) != 8) {
        return 0;
    }
    return strlen(r->hex) < HEX_MAX - 1 ? 1 : -1;
}

/* An argument is the board's time at the first tick, in us: a board that has been on for that long. */
int main(int argc, char **argv)
{
    uint64_t start = argc > 1 ? strtoull(argv[1], NULL, 10) : 0;
    long ticks;
    unsigned long tick_us;
    if (scanf(" N %ld %lu", &ticks, &tick_us) != 2) {
        return 2;
    }
    bc_state_t s;
    bc_inputs_t in;
    bc_outputs_t out;
    bc_reset(&s, 0);
    memset(&in, 0, sizeof in);
    static rec_t r;
    int have = read_rec(&r);
    if (have < 0) {
        return 2;
    }
    long base = 0;
    bool level = false;
    static char cur[2048], prev[2048];
    prev[0] = 0;
    for (long i = 0; i < ticks; i++) {
        uint8_t *frame = NULL;
        size_t flen = 0;
        bool barcode = false, drdy = false, closed = false, refused = false;
        if (have && r.i == i) {
            if (r.reset) {
                bc_reset(&s, 0);
                base = i;
            }
            if (r.witness >= 0) {
                level = r.witness == 1;
            }
            barcode = r.barcode != 0;
            drdy = r.drdy != 0;
            closed = r.closed != 0;
            refused = r.refused != 0;
            if (strcmp(r.hex, "-") != 0) {
                flen = strlen(r.hex) / 2;
                frame = malloc(flen ? flen : 1);
                if (frame == NULL) {
                    return 2;
                }
                for (size_t k = 0; k < flen; k++) {
                    unsigned v;
                    if (sscanf(r.hex + 2 * k, "%2x", &v) != 1) {
                        return 2;
                    }
                    frame[k] = (uint8_t)v;
                }
            }
            have = read_rec(&r);
            if (have < 0) {
                return 2;
            }
        }
        in.now_us = (base == 0 ? start : 0) + (uint64_t)(i - base) * tick_us;
        in.rx_frame = frame;
        in.rx_len = flen;
        in.witness_high = level;
        in.barcode_edge = barcode;
        in.adc_drdy = drdy;
        in.port_closed = closed;
        in.code_refused = refused;
        bc_tick(&s, &in, &out);
        free(frame);
        if (out.n_tx > BC_TX_MAX) {
            return 3;
        }
        outputs_json(cur, sizeof cur, &out);
        if (strcmp(cur, prev) != 0) {
            printf("{\"i\":%ld,%s}\n", i, cur);
            memcpy(prev, cur, sizeof cur);
        }
    }
    return 0;
}
