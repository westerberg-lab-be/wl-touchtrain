/*
 * main -- the bridge MCU's platform loop on the RP2350B (plan Task 6).
 *
 * THE BOUNDARY. Every decision about whether a dose or a code may happen is
 * bridge_core.c's. This file samples the inputs, calls bc_tick every 100 us
 * and applies what it returns; firmware/README.md states the rule and
 * tests/test_target_boundary.py checks it.
 *
 * TWO CONTEXTS.
 *   The tick: a 100 us repeating timer, at the highest interrupt priority
 *     used here. It alone calls bc_tick, drives the dose pins, hands code
 *     words to the PIO and drives the light; while the core's adc_run is
 *     false it holds the ch1 ADC in reset and its edge counter off (R32).
 *   The main loop: USB in and out, the ADC start sequence, pairing samples
 *     with their indices, and the watchdog.
 *   The GPIO bank interrupt (ADC reads, barcode edges) runs below the tick.
 * They meet only in single-producer, single-consumer rings and in words
 * written by one side.
 *
 * THE WATCHDOG. 50 ms, fed from the main loop only, and only after it has
 * seen a new tick: a hung main loop and a hung or stopped tick both reset
 * the MCU. A reset releases DOSE_OE to its pull-down (dose.c).
 */
#include <string.h>

#include "hardware/gpio.h"
#include "hardware/irq.h"
#include "hardware/sync.h"
#include "hardware/timer.h"
#include "hardware/watchdog.h"
#include "pico/rand.h"
#include "pico/stdlib.h"

#include "adc.h"
#include "bridge_core.h"
#include "code_out.h"
#include "dose.h"
#include "hang.h"
#include "light.h"
#include "pins.h"
#include "plat_adc.h"
#include "plat_light.h"
#include "plat_rx.h"
#include "plat_tx.h"
#include "usb.h"

#define WATCHDOG_MS 50u
#define TT_FAULT_NO_TICK 0x7474F001u    /* in watchdog scratch[0]: the tick's timer failed */
#define CODE_PIO pio0
#define CODE_SM 0u

/* Interrupt priorities (lower is more urgent). The tick preempts the GPIO
 * bank's SPI reads; USB stays at the SDK default between them. */
#define PRIO_TICK 0x40u
#define PRIO_GPIO 0xC0u

/* ---- Shared state ----------------------------------------------------------------- */

static bc_state_t core;                 /* the tick's alone */
static plat_rx_ring_t rx_ring;          /* main -> tick */
static plat_txq_t txq;                  /* tick -> main */
static plat_index_ring_t index_ring;    /* tick -> main */
static plat_light_t light;              /* the tick's alone */

static volatile uint32_t tick_count;    /* ticks run; the watchdog's proof of life */
static volatile uint32_t adc_run_word;  /* plat_adc_run_word, from the tick */
static volatile uint16_t tick_tag;      /* the newest ADC_DRDY edge the tick has passed */
static volatile uint32_t barcode_edges; /* from the GPIO bank interrupt */

static uint32_t barcode_seen;           /* the tick's */
static uint16_t drdy_seen;              /* the tick's */
static bool code_refused;               /* the tick's: the PIO refused the last tick's word */

/* Counters for the bench (firmware/README.md): read over SWD. */
volatile bool tt_code_fault;            /* latched: a code word was refused by the PIO */
volatile bool tt_tick_fault;            /* latched: the tick's timer could not be added */
volatile uint32_t tt_code_refusals;
volatile uint32_t tt_drdy_multi;        /* ticks that saw more than one ADC_DRDY edge */
#if TT_TICK_TIMING
volatile uint32_t tt_tick_max_us;       /* the longest tick, Debug builds */
#endif

/* ---- The tick --------------------------------------------------------------------- */

static bool tick(repeating_timer_t *rt)
{
    (void)rt;
#if TT_TICK_TIMING
    uint32_t t_start = timer_hw->timerawl;
#endif
    bc_inputs_t in;
    memset(&in, 0, sizeof in);
    in.now_us = time_us_64();

    bool closed;
    const plat_frame_t *f = plat_rx_ring_next(&rx_ring, &closed);
    in.port_closed = closed;
    in.code_refused = code_refused;
    in.rx_frame = f != NULL ? f->bytes : NULL;
    in.rx_len = f != NULL ? f->len : 0u;

    in.witness_high = gpio_get(PIN_WITNESS);

    uint32_t bc = barcode_edges;
    in.barcode_edge = bc != barcode_seen;
    barcode_seen = bc;

    uint16_t e = adc_drdy_count();
    in.adc_drdy = e != drdy_seen;
    tt_drdy_multi += (uint16_t)(e - drdy_seen) > 1u;
    drdy_seen = e;

    bc_outputs_t out;
    bc_tick(&core, &in, &out);
    if (f != NULL) {
        plat_rx_ring_pop(&rx_ring);     /* the frame just handed, not one put since */
    }

    /* Apply the core's outputs, as it gave them. */
    dose_apply(out.dose_mcu, out.dose_oe);
    TT_HANG_IN_TICK();
    adc_tick_apply(out.adc_run);        /* before adc_run_word says so */
    code_refused = false;
    if (out.has_code_word) {
        bool put = code_out_try_put(out.code_word);
        code_refused = !put;            /* the core answers it on the next tick */
        tt_code_refusals += !put;
        tt_code_fault = tt_code_fault || !put;
    }
    for (unsigned i = 0; i < out.n_tx; i++) {
        plat_txq_put(&txq, &out.tx[i]);
    }
    if (out.has_scale_index) {
        plat_index_ring_put(&index_ring, e, out.scale_index);
    }
    /* The index goes into its ring before the edge's tag is published
     * (plat_pair_next relies on it). */
    __dmb();
    tick_tag = e;
    adc_run_word = plat_adc_run_word(adc_run_word, out.adc_run);

    /* The light: the core's pattern, or RED_FAST while a platform fault is
     * latched. */
    uint8_t pattern = tt_code_fault ? (uint8_t)BC_LIGHT_RED_FAST : out.light;
    light_apply(plat_light_step(&light, pattern));

    tick_count++;
#if TT_TICK_TIMING
    uint32_t took = timer_hw->timerawl - t_start;
    if (took > tt_tick_max_us) {
        tt_tick_max_us = took;
    }
#endif
    return TT_TICK_AGAIN();
}

/* ---- The barcode input ------------------------------------------------------------ */

static void barcode_irq(void)
{
    uint32_t ev = gpio_get_irq_event_mask(PIN_BARCODE) & (GPIO_IRQ_EDGE_RISE | GPIO_IRQ_EDGE_FALL);
    if (ev != 0) {
        gpio_acknowledge_irq(PIN_BARCODE, ev);
        barcode_edges++;
    }
}

static void input_init(uint pin)
{
    gpio_init(pin);
    gpio_set_dir(pin, GPIO_IN);
    gpio_disable_pulls(pin);    /* both are driven by buffers on the carrier */
}

/* ---- The main loop ---------------------------------------------------------------- */

static void send(plat_seq_t *seq, const bc_msg_t *m)
{
    uint8_t frame[BC_FRAME_MAX];
    size_t n = plat_tx_frame(seq, m, frame, sizeof frame);
    if (n > 0) {
        usb_send(frame, n);
    }
}

int main(void)
{
    /* DOSE_MCU and DOSE_OE are already outputs, LOW (dose.c's runtime
     * hooks). Everything else starts from here. */
    light_init();
    input_init(PIN_WITNESS);
    input_init(PIN_BARCODE);
    code_out_init(CODE_PIO, CODE_SM, PIN_CODE0);

    plat_rx_ring_init(&rx_ring);
    plat_txq_init(&txq);
    plat_index_ring_init(&index_ring);
    plat_light_init(&light);
    bc_reset(&core, get_rand_32());     /* the start's number: tells the host of a reset */

    adc_init();
    gpio_add_raw_irq_handler_masked(1u << PIN_BARCODE, barcode_irq);
    gpio_set_irq_enabled(PIN_BARCODE, GPIO_IRQ_EDGE_RISE | GPIO_IRQ_EDGE_FALL, true);
    irq_set_priority(IO_IRQ_BANK0, PRIO_GPIO);
    irq_set_enabled(IO_IRQ_BANK0, true);

    usb_init();

    static repeating_timer_t timer;
    alarm_pool_t *pool = alarm_pool_get_default();
    irq_set_priority(hardware_alarm_get_irq_num(alarm_pool_timer_alarm_num(pool)), PRIO_TICK);
    /* Negative: every BC_TICK_US from the last start, not from the last end. */
    if (!add_repeating_timer_us(-(int64_t)BC_TICK_US, tick, NULL, &timer)) {
        /* No tick, so nothing drives the dose line (held LOW by dose.c's
         * hooks) and nothing would feed the watchdog. Latch the fault, show
         * it, and let the watchdog reboot: RED for the 50 ms, at every boot
         * where it recurs. watchdog_hw->scratch[0] keeps it across the reboot. */
        tt_tick_fault = true;
        watchdog_hw->scratch[0] = TT_FAULT_NO_TICK;
        light_apply(PLAT_LIGHT_R);      /* steady RED: no tick to blink it */
        watchdog_enable(WATCHDOG_MS, true);
        for (;;) {
            tight_loop_contents();
        }
    }

    watchdog_enable(WATCHDOG_MS, true);

    static plat_splitter_t splitter;
    plat_splitter_init(&splitter);
    plat_seq_t seq;
    plat_seq_init(&seq);
    plat_adc_seq_t adc_seq;
    plat_adc_seq_init(&adc_seq);
    plat_pair_t pair;
    plat_pair_init(&pair);
    uint32_t fed_at = tick_count;

    for (;;) {
        TT_HANG_IN_LOOP();
        bc_msg_t m;
        if (usb_poll(&splitter, &rx_ring)) {
            /* A new host: what waits was for the one before it, and keeps its
             * numbers. No frame of the new one has been read yet. */
            while (plat_txq_get(&txq, &m)) {
                plat_seq_skip(&seq, txq.lost + 1u);
            }
        }

        uint32_t actions = plat_adc_step(&adc_seq, adc_run_word, adc_ch0_count());
        adc_act(actions, &adc_seq, &adc_run_word);

        /* Scales before the tick's messages: a closed run's Scales paired in
         * this pass go out ahead of what the tick put out since, such as
         * the Ack of a following open. */
        uint16_t tag = tick_tag;
        __dmb();
        memset(&m, 0, sizeof m);
        m.type = BC_T_SCALE;
        while (plat_pair_next(&pair, &index_ring, &adc_samples, tag, &m.u.scale.index,
                              &m.u.scale.ch0, &m.u.scale.ch1, &m.u.scale.status)) {
            send(&seq, &m);
        }

        while (plat_txq_get(&txq, &m)) {
            plat_seq_skip(&seq, txq.lost);
            send(&seq, &m);
        }
        usb_flush();

        uint32_t t = tick_count;
        if (t != fed_at) {
            watchdog_update();
            fed_at = t;
        }
    }
}
