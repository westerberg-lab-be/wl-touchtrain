/*
 * board_sim -- the bridge MCU in real time on this computer, for a rehearsal (wl_xarcade/rehearse.py).
 *
 *   board_sim PORT
 *
 * bridge_core.c decides, as in the firmware, and plat_rx.c and plat_tx.c split and number the frames. Simulated here: the USB port, a
 * pseudo-terminal that the link PORT leads to; wl-xreward's fast pump, as wl_xarcade/bridge/fast_pump.py models it from wl-xreward's own table
 * of times, none of them measured; the recorder's barcode, an edge a second. There is no scale, light, watchdog or code output: codes are only told.
 *
 * It says on stdout, a line each, `<monotonic ns> <board's us> <what> [<argument>]`:
 *   plug, unplug, reset; open, close (the port, by the host)
 *   rise N, fall (the dose line; N counts from 1 and never starts again), code 0xWWWW, refused 0xWWWW
 *   pumping N, delivered N, cut N, dropped N (what became of pulse N at the pump)
 *   late MS (this computer held it up so long; the ticks missed were run at once)
 * On stdin it takes: unplug, plug, reset (the USB goes too, for 200 ms), pump stuck (dark at once, and after `pump ok` until 5 s have
 * passed; the real one waits longer each time, up to 60 s, which is not simulated), pump ok, barcode off, barcode on,
 * line cut, line ok (the pump no longer gets the pulses; its light stays on), code refuse (the next code's word is not taken; it says `refusing`), lose N (messages for the host), garble (the next one). It ends with stdin.
 */
#define _DARWIN_C_SOURCE
#define _DEFAULT_SOURCE
#define _XOPEN_SOURCE 700
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#include "bridge_core.h"
#include "plat_rx.h"
#include "plat_tx.h"

#define PUMP_QUEUE 16u          /* far more than ever wait: the board sends no third pulse */
#define PUMP_REST_AFTER 16u
#define PUMP_FAULT_US 5000000u
#define READ_US 1000u                   /* the port is looked at so often: at each tick it costs more time than the ticks do */
#define LATE_US 50000u
#define REBOOT_US 200000u

static const char *port;
static int usb = -1;            /* the pseudo-terminal's end here, or -1: unplugged */
static bool host_open;
static bc_state_t core;
static plat_splitter_t splitter;
static plat_rx_ring_t rx;
static plat_seq_t seq;
static uint64_t booted_ns, ran_us, plug_at_ns;
static bool dose_high, barcode = true, refuse_code, code_refused;
static unsigned lose;
static bool garble;

/* The pump has its own clock, which a reset of the board does not change. Times are when its light changes. */
static struct {
    struct { unsigned n; uint64_t came; } queue[PUMP_QUEUE];     /* the pulses waiting */
    unsigned waiting;
    unsigned now;                       /* the one being pumped, or 0 */
    bool decided, on, rest;             /* of it: whether the next dose follows without a stop, or the rest */
    uint64_t dark_at, full, late;       /* of it: dark, and light again if another follows, or if none does */
    bool turned;                        /* it has given a dose: */
    uint64_t last;                      /*   when the last one was confirmed */
    uint64_t still;                     /* since when the motor stands still */
    unsigned since_still;               /* doses since it last did for 45 ms */
    uint64_t dark_until;                /* after a jam */
    bool stuck, cut;
} pump;
static unsigned pulses;

static uint64_t now_ns(void)
{
    struct timespec t;
#ifdef __APPLE__
    clock_gettime(CLOCK_UPTIME_RAW, &t);        /* the one Python and the camera program read */
#else
    clock_gettime(CLOCK_MONOTONIC, &t);
#endif
    return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
}

static void say(const char *what)
{
    printf("%" PRIu64 " %" PRIu64 " %s\n", now_ns(), ran_us, what);
}

static void say_n(const char *what, unsigned n)
{
    printf("%" PRIu64 " %" PRIu64 " %s %u\n", now_ns(), ran_us, what, n);
}

static void raw(int fd)
{
    struct termios t;
    if (tcgetattr(fd, &t) == 0) {
        cfmakeraw(&t);
        tcsetattr(fd, TCSANOW, &t);
    }
}

static void plug(void)
{
    if (usb >= 0) {
        return;
    }
    usb = posix_openpt(O_RDWR | O_NOCTTY);
    const char *name = usb >= 0 && grantpt(usb) == 0 && unlockpt(usb) == 0 ? ptsname(usb) : NULL;
    int other = name != NULL ? open(name, O_RDWR | O_NOCTTY | O_NONBLOCK) : -1;
    if (other < 0) {
        perror("board_sim: no pseudo-terminal");
        exit(1);
    }
    raw(other);
    close(other);                       /* so that the host's opening and closing show */
    fcntl(usb, F_SETFL, O_NONBLOCK);
    fcntl(usb, F_SETFD, FD_CLOEXEC);
    unlink(port);
    if (symlink(name, port) != 0) {
        perror(port);
        exit(1);
    }
    host_open = false;
    say("plug");
}

static void unplug(void)
{
    if (usb < 0) {
        return;
    }
    unlink(port);
    close(usb);
    usb = -1;
    if (host_open) {
        plat_rx_ring_close(&rx);        /* as usb.c when VBUS goes */
    }
    host_open = false;
    say("unplug");
}

static void boot(void)
{
    booted_ns = now_ns();
    bc_reset(&core, (uint32_t)(booted_ns ^ (booted_ns >> 32) ^ (uint64_t)getpid() << 16));
    plat_splitter_init(&splitter);
    plat_rx_ring_init(&rx);
    plat_seq_init(&seq);
    ran_us = 0;
    dose_high = code_refused = false;
}

static uint64_t between(uint32_t low, uint32_t high)
{
    static uint32_t x = 2463534242u;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return low + x % (high - low + 1u);
}

static uint64_t later(uint64_t a, uint64_t b) { return a > b ? a : b; }

static void pump_next(void)
{
    pump.now = pump.queue[0].n;
    memmove(pump.queue, pump.queue + 1, --pump.waiting * sizeof pump.queue[0]);
    pump.decided = false;
    say_n("pumping", pump.now);
}

/* A dose from a motor that stands still, or is slowing down. */
static void pump_start(void)
{
    uint64_t came = pump.queue[0].came;
    uint64_t begin = came + between(3000, 5000);
    if (!pump.turned || begin >= pump.still + 45000u) {
        pump.since_still = 0;
    }
    pump_next();
    pump.dark_at = pump.turned ? later(begin, pump.last + 22500u) : begin;
    if (pump.dark_at > begin) {
        pump.full = pump.late = later(came + 77000u, pump.dark_at + between(46000, 51000));
    } else {
        pump.full = pump.dark_at + between(69000, 72000);
        pump.late = pump.dark_at + between(79000, 84000);
    }
}

static void pump_jam(uint64_t t)
{
    if (pump.now != 0) {
        say_n("cut", pump.now);
    }
    for (unsigned i = 0; i < pump.waiting; i++) {
        say_n("dropped", pump.queue[i].n);
    }
    pump.now = pump.waiting = 0;
    pump.stuck = true;
    pump.dark_until = t + PUMP_FAULT_US;
}

static void pump_pulse(uint64_t t, unsigned n)
{
    if (pump.cut || pump.stuck || t < pump.dark_until || pump.waiting == PUMP_QUEUE) {
        say_n("dropped", n);
        return;
    }
    pump.queue[pump.waiting].n = n;
    pump.queue[pump.waiting++].came = t;
}

/* Whether its light is dark at `t`. */
static bool pump_step(uint64_t t)
{
    if (pump.stuck || t < pump.dark_until) {
        pump.still = t;
        return true;
    }
    if (pump.now != 0) {
        if (!pump.decided && t + 10000u >= pump.full) {         /* early enough to go on without a stop */
            pump.rest = pump.since_still + 1u == PUMP_REST_AFTER;
            pump.on = pump.waiting > 0 && !pump.rest;
            pump.decided = true;
        }
        if (pump.decided && t >= (pump.on ? pump.full : pump.late)) {
            say_n("delivered", pump.now);
            pump.now = 0;
            pump.turned = true;
            pump.last = pump.still = t;
            pump.since_still++;
            if (pump.on) {
                pump_next();
                pump.dark_at = t + 22500u;
                pump.full = t + between(59000, 61000);
                pump.late = pump.dark_at + between(46000, 51000);
            }
        }
    } else if (pump.waiting > 0) {
        if (pump.since_still == PUMP_REST_AFTER && t < pump.last + 50000u) {
            /* The rest: dark, and the 17th dose is the first again. */
            pump_next();
            pump.since_still = 0;
            pump.dark_at = later(t, pump.last + 22500u);
            pump.full = pump.late = pump.dark_at + between(94000, 99000);
        } else {
            pump_start();
        }
    }
    return pump.now != 0 && t >= pump.dark_at;
}

static void send(const bc_msg_t *m)
{
    if (lose > 0) {                     /* as a full plat_txq_t: it takes its number with it */
        plat_seq_skip(&seq, 1);
        lose--;
        return;
    }
    uint8_t frame[BC_FRAME_MAX];
    size_t n = plat_tx_frame(&seq, m, frame, sizeof frame);
    if (garble && n > 0) {
        garble = false;
        frame[n / 2] = frame[n / 2] == 1 ? 3 : (uint8_t)(frame[n / 2] ^ 1u);
    }
    if (n > 0 && usb >= 0 && host_open && write(usb, frame, n) < 0) {
        /* The host does not read: dropped, as usb.c does. */
    }
}

static void tick(uint64_t boot_us)
{
    bc_inputs_t in;
    memset(&in, 0, sizeof in);
    in.now_us = ran_us;
    bool closed;
    const plat_frame_t *f = plat_rx_ring_next(&rx, &closed);
    in.port_closed = closed;
    in.code_refused = code_refused;
    code_refused = false;
    in.rx_frame = f != NULL ? f->bytes : NULL;
    in.rx_len = f != NULL ? f->len : 0u;
    in.witness_high = pump_step(boot_us + ran_us);
    in.barcode_edge = barcode && ran_us % 1000000u == 0;
    bc_outputs_t out;
    bc_tick(&core, &in, &out);
    if (f != NULL) {
        plat_rx_ring_pop(&rx);
    }
    bool high = out.dose_mcu && out.dose_oe;
    if (high && !dose_high) {
        say_n("rise", ++pulses);
        pump_pulse(boot_us + ran_us, pulses);
    } else if (!high && dose_high) {
        say("fall");
    }
    dose_high = high;
    if (out.has_code_word) {
        code_refused = refuse_code;
        refuse_code = false;
        printf("%" PRIu64 " %" PRIu64 " %s 0x%04x\n", now_ns(), ran_us, code_refused ? "refused" : "code", out.code_word);
    }
    for (unsigned i = 0; i < out.n_tx; i++) {
        send(&out.tx[i]);
    }
}

static void read_usb(void)
{
    if (usb < 0) {
        return;
    }
    struct pollfd p = {usb, POLLIN, 0};
    poll(&p, 1, 0);
    bool open_now = (p.revents & POLLHUP) == 0;
    if (open_now != host_open) {
        host_open = open_now;
        say(open_now ? "open" : "close");
        if (!open_now) {                /* as usb.c: the session ends, and what was sent just before is not read */
            plat_rx_ring_close(&rx);
            uint8_t old[256];
            while (read(usb, old, sizeof old) > 0) {
            }
            plat_splitter_init(&splitter);
        }
        if (open_now) {                 /* as usb.c: it starts clean */
            const char *name = ptsname(usb);
            int other = name != NULL ? open(name, O_RDWR | O_NOCTTY | O_NONBLOCK) : -1;
            if (other >= 0) {
                raw(other);
                tcflush(other, TCIFLUSH);
                close(other);
            }
            plat_splitter_init(&splitter);
        }
    }
    if (!host_open) {
        return;
    }
    uint8_t b;
    plat_frame_t f;
    while (!plat_rx_ring_full(&rx) && read(usb, &b, 1) == 1) {
        if (plat_splitter_push(&splitter, b, &f)) {
            plat_rx_ring_put(&rx, &f);
        }
    }
}

static void told(const char *line)
{
    if (strcmp(line, "unplug") == 0) {
        plug_at_ns = 0;
        unplug();
    } else if (strcmp(line, "plug") == 0) {
        plug();
    } else if (strcmp(line, "reset") == 0) {
        unplug();
        say("reset");
        boot();
        plug_at_ns = now_ns() + REBOOT_US * 1000u;
    } else if (strcmp(line, "pump stuck") == 0) {
        pump_jam(booted_ns / 1000u + ran_us);
    } else if (strcmp(line, "pump ok") == 0) {
        pump.stuck = false;
    } else if (strcmp(line, "line cut") == 0) {
        pump.cut = true;
    } else if (strcmp(line, "line ok") == 0) {
        pump.cut = false;
    } else if (strcmp(line, "code refuse") == 0) {
        refuse_code = true;
        say("refusing");
    } else if (sscanf(line, "lose %u", &lose) == 1) {
    } else if (strcmp(line, "garble") == 0) {
        garble = true;
    } else if (strcmp(line, "barcode off") == 0) {
        barcode = false;
    } else if (strcmp(line, "barcode on") == 0) {
        barcode = true;
    } else {
        fprintf(stderr, "board_sim: what is \"%s\"?\n", line);
    }
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "board_sim PORT\n");
        return 2;
    }
    port = argv[1];
    setvbuf(stdout, NULL, _IOLBF, 0);
    boot();
    plug();
    char line[64];
    size_t n = 0;
    for (;;) {
        struct pollfd p[2] = {{STDIN_FILENO, POLLIN, 0}, {usb, POLLIN, 0}};
        poll(p, usb >= 0 && host_open ? 2 : 1, 1);
        if (p[0].revents != 0) {
            char some[256];                 /* all that is there: a pass can be long on a busy computer */
            ssize_t got = read(STDIN_FILENO, some, sizeof some);
            if (got <= 0) {
                break;
            }
            for (ssize_t i = 0; i < got; i++) {
                if (some[i] == '\n') {
                    line[n] = 0;
                    n = 0;
                    told(line);
                } else if (n < sizeof line - 1) {
                    line[n++] = some[i];
                }
            }
        }
        if (plug_at_ns != 0 && now_ns() >= plug_at_ns) {
            plug_at_ns = 0;
            plug();
        }
        read_usb();
        uint64_t until = (now_ns() - booted_ns) / 1000u;
        if (until > ran_us + LATE_US) {
            say_n("late", (unsigned)((until - ran_us) / 1000u));
        }
        for (; ran_us + BC_TICK_US <= until; ran_us += BC_TICK_US) {
            tick(booted_ns / 1000u);
            if (ran_us % READ_US == 0 && plat_rx_ring_peek(&rx) == NULL) {
                read_usb();
            }
        }
    }
    unplug();
    return 0;
}
