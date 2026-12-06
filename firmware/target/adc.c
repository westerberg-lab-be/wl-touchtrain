/*
 * adc -- drive the ADS131M02 (ch1) and the ADS1220 (ch0) on SPI0. See adc.h.
 *
 * Every command, register and timing below is from the two datasheets as
 * cited; part choices and settings are hardware/part-selection.md §4.
 */
#include "adc.h"

#include <string.h>

#include "hardware/gpio.h"
#include "hardware/irq.h"
#include "hardware/pwm.h"
#include "hardware/spi.h"
#include "hardware/sync.h"
#include "pico/time.h"

#include "pins.h"
#include "plat_rx.h"

#define ADC_SPI spi0

/* SPI clocks, set per chip select (part-selection §4.2: both chips are SPI
 * mode 1, CPOL 0 / CPHA 1, and tri-state DOUT while deselected).
 *
 * Ruling R31: the fastest rate the PL022 reaches from clk_peri = clk_sys =
 * 150 MHz (runtime_init_clocks.c; rates are 150 MHz / 2n) that leaves >= 30 %
 * margin on every setup, hold, pulse width and period in the datasheet table.
 * Mode 1: the RP2350 launches MOSI and the ADC launches DOUT on SCLK rising;
 * both sides sample on SCLK falling, T/2 later. Assumed (no carrier layout
 * yet, no series resistors on SPI0): the MISO path -- SCLK pad out, traces both
 * ways, DOUT back into the RP2350 pad -- is <= 10 ns; the PL022 may sample one
 * clk_peri (6.67 ns) early, since the RP2350 datasheet publishes no SPI input
 * setup; MOSI-to-SCLK skew at the ADC <= 2 ns.
 *
 * ADS131M02, SBAS853A §6.6 Timing Requirements and §6.7 Switching
 * Characteristics, DVDD 2.7-3.6 V: tc(SC) >= 40, tw(SCL/SCH) >= 20,
 * tsu(DI) >= 5, th(DI) >= 8, tp(SCDO) <= 20 ns. The binding term is MISO setup:
 * T/2 >= 1.3 x (20 + 10 + 6.67) = 47.7 ns.
 *   25 MHz    (/6):  T/2 = 20.0 ns  -> -45 %   (fails)
 *   12.5 MHz  (/12): T/2 = 40.0 ns  ->  +9 %   (fails 30 %)
 *   10.71 MHz (/14): T/2 = 46.7 ns  -> +27 %   (fails 30 %)
 *   9.375 MHz (/16): T/2 = 53.3 ns  -> +45 %; tsu(DI) 51.3 vs 5, th(DI) 51.3
 *                    vs 8, tw 53.3 vs 20, tc 106.7 vs 40: all >= +30 %.
 * A 250 SPS frame is 12 bytes, ~10 us at this rate. */
#define M02_SPI_HZ 9375000u     /* clk_peri / 16 */

/* ADS1220, SBAS501D §6.6 SPI Timing Requirements and §6.7 SPI Switching
 * Characteristics: tc(SC) >= 150, tw(SCH/SCL) >= 60, tsu(DI) >= 50,
 * th(DI) >= 25, tp(SCDO) <= 50 ns. spi_set_baudrate() rounds 4 MHz down to
 * clk_peri / 38 = 3.947 MHz: T = 253.3, T/2 = 126.7 ns. Margins: tc +69 %,
 * tw +111 %, tsu(DI) 124.7 vs 50 = +149 %, th(DI) 124.7 vs 25 = +399 %,
 * MISO setup 126.7 vs (50 + 10 + 6.67) = +90 %. Same assumptions as above. */
#define LC_SPI_HZ 4000000u      /* requested; runs at clk_peri / 38 */

/* The arithmetic above assumes clk_peri = clk_sys = 150 MHz. */
_Static_assert(SYS_CLK_HZ == 150000000u, "R31 SPI margins assume clk_peri = 150 MHz");
_Static_assert(SYS_CLK_HZ % (2u * M02_SPI_HZ) == 0u, "M02_SPI_HZ must be clk_peri / 2n");

/* ---- ADS131M02 (SBAS853A) ------------------------------------------------------ */

/* Commands (Table 8-11). */
#define M02_NULL 0x0000u
#define M02_STANDBY 0x0022u
#define M02_WAKEUP 0x0033u
#define M02_RREG(a) (0xA000u | ((uint16_t)(a) << 7))   /* 101a aaaa annn nnnn, one register */
#define M02_WREG(a) (0x6000u | ((uint16_t)(a) << 7))   /* 011a aaaa annn nnnn, one register */

/* Registers (Table 8-12) and the values written. */
#define M02_REG_MODE 0x02u
#define M02_REG_CLOCK 0x03u
#define M02_REG_GAIN 0x04u
/* MODE (Table 8-16): RESET flag cleared; WLENGTH 01b, 24-bit words (the
 * default); TIMEOUT on; DRDY_SEL 00b; DRDY_HiZ 0, push-pull; DRDY_FMT 0, a
 * level that falls when data are ready and rises when they are read
 * (§8.5.1.5). Output CRC CCITT (CRC_TYPE 0), always on. */
#define M02_MODE_VALUE 0x0110u
/* CLOCK (Table 8-17): CH1_EN and CH0_EN; OSR[2:0] 111b; PWR 10b, high
 * resolution. OSR 16384 at 8.192 MHz is 250 SPS (Table 8-2). Channel 0 is
 * unused (its inputs to AGND, §9.1.1) but stays enabled so the frame and the
 * DRDY timing stay the datasheet's default shape. */
#define M02_CLOCK_VALUE 0x031Eu
/* GAIN (Table 8-12): PGAGAIN1 = PGAGAIN0 = 000b, gain 1. */
#define M02_GAIN_VALUE 0x0000u

/* Frames: four 24-bit words (§8.5.1.7). Out: the previous command's
 * response, channel 0, channel 1, CRC. */
#define M02_WORD 3u
#define M02_FRAME (4u * M02_WORD)

/* SYNC/RESET low >= 2048 tCLKIN resets (§6.6: 250 us at 8.192 MHz), and the
 * part "maintains a reset state until SYNC/RESET is returned high" (§8.4.1.2):
 * no conversions, registers back to their defaults. Registers are ready
 * tREGACQ (5 us) after it rises (§6.7). Then it converts at once at its
 * default OSR 1024, its first DRDY falling edge tSETTLE1 = 0.323 ms after the
 * rise (Table 8-8): a wrong-rate edge the recorder would see, unless STANDBY
 * is in first. */
#define M02_RESET_LOW_US 1000u
#define M02_REGACQ_US 10u

/* ---- ADS1220 (SBAS501D) --------------------------------------------------------- */

/* Commands (Table 8-7). */
#define LC_RESET 0x06u
#define LC_START 0x08u
#define LC_POWERDOWN 0x02u
#define LC_WREG_ALL 0x43u       /* 0100 rrnn: from register 0, four bytes */
/* After RESET, wait 50 us + 32 tCLK (§8.5.3.1). */
#define LC_RESET_WAIT_US 100u
/* Register 0 (Table 8-10): MUX 0011b, AINP = AIN1, AINN = AIN2; GAIN 111b,
 * 128; PGA enabled. The load cell's signal pair must reach AIN1 (+) and
 * AIN2 (-): plan Task 11 wires it, and this value must match. */
#define LC_REG0 0x3Eu
/* Register 1 (Table 8-11): DR 000b, 20 SPS; MODE 00b, normal; CM 1,
 * continuous conversion; TS 0; BCS 0. */
#define LC_REG1 0x04u
/* Register 2 (Table 8-13): VREF 01b, external on REFP0/REFN0 (ratiometric,
 * part-selection §4.2); 50/60 00b, no FIR rejection (not chosen in part
 * selection); PSW 0; IDAC off. */
#define LC_REG2 0x40u
/* Register 3 (Table 8-14): no IDAC routing; DRDYM 0, DRDY on its own pin. */
#define LC_REG3 0x00u

/* ---- State ------------------------------------------------------------------------ */

plat_sample_ring_t adc_samples;

static uint drdy_slice;
static uint32_t spi_hz;                 /* the rate SPI0 is set to now */

/* Written by the GPIO interrupt. */
static volatile int32_t ch0_latest;
static volatile uint32_t ch0_count;
static volatile uint16_t m02_last_tag;  /* the tag of the last ch1 read */

/* Counters for the bench (firmware/README.md): read over SWD. */
volatile uint32_t tt_adc_crc_errors;     /* ch1 frames whose output CRC failed */
volatile uint32_t tt_adc_double_reads;   /* ch1 reads that found an edge missed */
volatile uint16_t tt_adc_clock_readback; /* the ADS131M02 CLOCK register at the last start */
volatile uint32_t tt_adc_uncounted;      /* ADC_DRDY falls not counted: strays, not read */
volatile uint32_t tt_adc_start_aborts;   /* ch1 starts abandoned: a close came mid-start */
volatile uint32_t tt_adc_drdy_low_at_start; /* ch1 starts that found ADC_DRDY low */

static void spi_rate(uint32_t hz)
{
    if (hz != spi_hz) {
        spi_set_baudrate(ADC_SPI, hz);
        spi_hz = hz;
    }
}

/* One ADS131M02 frame: command word, one data word, two zero words. */
static void m02_frame(uint16_t cmd, uint16_t data, uint8_t *rx)
{
    uint8_t tx[M02_FRAME];
    memset(tx, 0, sizeof tx);
    tx[0] = (uint8_t)(cmd >> 8);
    tx[1] = (uint8_t)cmd;
    tx[3] = (uint8_t)(data >> 8);
    tx[4] = (uint8_t)data;
    spi_rate(M02_SPI_HZ);
    gpio_put(PIN_ADC_CS_N, false);
    spi_write_read_blocking(ADC_SPI, tx, rx, M02_FRAME);
    gpio_put(PIN_ADC_CS_N, true);
}

static void lc_bytes(const uint8_t *tx, uint8_t *rx, size_t n)
{
    spi_rate(LC_SPI_HZ);
    gpio_put(PIN_LC_CS_N, false);
    if (rx != NULL) {
        spi_write_read_blocking(ADC_SPI, tx, rx, n);
    } else {
        spi_write_blocking(ADC_SPI, tx, n);
    }
    gpio_put(PIN_LC_CS_N, true);
}

static void lc_command(uint8_t cmd)
{
    lc_bytes(&cmd, NULL, 1);
}

/* ---- The DRDY interrupts (IO_IRQ_BANK0, below the tick's priority) ---------------- */

/* ch1: a conversion is ready. Read it, tagged with the hardware edge count. */
static void m02_read(void)
{
    uint16_t tag = adc_drdy_count();
    unsigned reads = plat_m02_reads(tag, m02_last_tag);
    if (reads == 0u) {
        /* Not counted: an edge outside a counted run (a stray at a close,
         * or ch1 entering reset). No index can come; the part may be in
         * reset; leave it. */
        tt_adc_uncounted++;
        return;
    }
    uint8_t rx[M02_FRAME];
    m02_frame(M02_NULL, 0, rx);
    if (reads == 2u) {
        /* The pairing marks the gap (status bit 0). */
        m02_frame(M02_NULL, 0, rx);
        tt_adc_double_reads++;
    }
    m02_last_tag = tag;
    uint16_t crc = (uint16_t)((rx[9] << 8) | rx[10]);
    if (plat_crc16(rx, 9) != crc) {
        tt_adc_crc_errors++;    /* the sample still goes out: its index must */
    }
    plat_sample_ring_put(&adc_samples, tag, ch0_latest, plat_s24(&rx[2u * M02_WORD]));
}

/* ch0: a conversion is ready (§8.5.4: three bytes, MSB first, no command). */
static void lc_read(void)
{
    const uint8_t tx[3] = {0, 0, 0};
    uint8_t rx[3];
    lc_bytes(tx, rx, 3);
    ch0_latest = plat_s24(rx);
    ch0_count++;
}

static void adc_gpio_irq(void)
{
    if (gpio_get_irq_event_mask(PIN_ADC_DRDY) & GPIO_IRQ_EDGE_FALL) {
        gpio_acknowledge_irq(PIN_ADC_DRDY, GPIO_IRQ_EDGE_FALL);
        m02_read();
    }
    if (gpio_get_irq_event_mask(PIN_LC_DRDY) & GPIO_IRQ_EDGE_FALL) {
        gpio_acknowledge_irq(PIN_LC_DRDY, GPIO_IRQ_EDGE_FALL);
        lc_read();
    }
}

/* ---- Interface -------------------------------------------------------------------- */

uint16_t adc_drdy_count(void)
{
    return (uint16_t)pwm_get_counter(drdy_slice);
}

/* ch1 stopped and held: the edge counter off first, then SYNC/RESET low.
 * Low, the pin restarts the ADC's filter at once and resets the part after
 * 2048 tCLKIN (§8.5.2, §8.4.1.2); it stays in reset until a start. Atomic
 * register aliases, so the tick and the main loop may both call it. */
static void m02_hold(void)
{
    hw_clear_bits(&pwm_hw->slice[drdy_slice].csr, PWM_CH0_CSR_EN_BITS);
    gpio_put(PIN_ADC_SYNC_RST_N, false);
}

void adc_tick_apply(bool run)
{
    if (!run) {
        m02_hold();
    }
}

uint32_t adc_ch0_count(void)
{
    return ch0_count;
}

static void out_high(uint pin)
{
    gpio_init(pin);
    gpio_put(pin, true);
    gpio_set_dir(pin, GPIO_OUT);
}

void adc_init(void)
{
    plat_sample_ring_init(&adc_samples);

    /* Chip selects idle high; SYNC/RESET held low: the ADS131M02 in reset. */
    out_high(PIN_ADC_CS_N);
    out_high(PIN_LC_CS_N);
    gpio_init(PIN_ADC_SYNC_RST_N);
    gpio_put(PIN_ADC_SYNC_RST_N, false);
    gpio_set_dir(PIN_ADC_SYNC_RST_N, GPIO_OUT);

    spi_init(ADC_SPI, LC_SPI_HZ);
    spi_hz = LC_SPI_HZ;
    spi_set_format(ADC_SPI, 8, SPI_CPOL_0, SPI_CPHA_1, SPI_MSB_FIRST);
    gpio_set_function(PIN_ADC_MISO, GPIO_FUNC_SPI);
    gpio_set_function(PIN_ADC_SCLK, GPIO_FUNC_SPI);
    gpio_set_function(PIN_ADC_MOSI, GPIO_FUNC_SPI);

    gpio_init(PIN_LC_DRDY);
    gpio_set_dir(PIN_LC_DRDY, GPIO_IN);

    /* ch1 stays in reset (SYNC/RESET low, above) until a session's start:
     * it is configured afresh at each start (adc_act), never at boot. */

    /* ch0: reset, configure, power down until a session (§8.5.3). */
    lc_command(LC_RESET);
    busy_wait_us_32(LC_RESET_WAIT_US);
    const uint8_t wreg[5] = {LC_WREG_ALL, LC_REG0, LC_REG1, LC_REG2, LC_REG3};
    lc_bytes(wreg, NULL, sizeof wreg);
    lc_command(LC_POWERDOWN);

    /* ADC_DRDY falling edges counted in hardware: PWM slice 2 with channel
     * B as its clock input (RP2350 datasheet §12.5: in any mode but
     * free-running, the B pin is an input). The slice is configured before
     * the pin is handed to it, so the pin is never a PWM output. */
    drdy_slice = pwm_gpio_to_slice_num(PIN_ADC_DRDY);
    pwm_config c = pwm_get_default_config();
    pwm_config_set_clkdiv_mode(&c, PWM_DIV_B_FALLING);
    pwm_config_set_clkdiv_int(&c, 1);
    pwm_config_set_wrap(&c, 0xFFFFu);
    pwm_init(drdy_slice, &c, false);    /* counts only during a run: adc_act */
    gpio_set_function(PIN_ADC_DRDY, GPIO_FUNC_PWM);
    m02_last_tag = adc_drdy_count();

    /* The DRDY interrupts share IO_IRQ_BANK0 with the barcode input
     * (main.c); main sets the bank's priority below the tick's. */
    gpio_add_raw_irq_handler_masked((1u << PIN_ADC_DRDY) | (1u << PIN_LC_DRDY), adc_gpio_irq);
    gpio_set_irq_enabled(PIN_ADC_DRDY, GPIO_IRQ_EDGE_FALL, true);
    gpio_set_irq_enabled(PIN_LC_DRDY, GPIO_IRQ_EDGE_FALL, true);
}

/* Start ch1 for the run plat_adc_step just started (see adc.h). Every step
 * that lets ch1 out of reset or counts its edges runs with interrupts
 * masked and only if the tick's run word is still the one the step acted
 * on, so it cannot undo a hold the tick made for a close. plat_test.c's
 * board model mirrors this order. */
static void m02_start(const plat_adc_seq_t *seq, const volatile uint32_t *run_word)
{
    uint8_t rx[M02_FRAME];

    /* 1. Held in reset since the last close (or boot); make sure of
     *    >= tw(RSL) whatever came before. The tick may run. */
    m02_hold();
    busy_wait_us_32(M02_RESET_LOW_US);

    irq_set_enabled(IO_IRQ_BANK0, false);   /* SPI0 is the main loop's now */

    /* 2. Out of reset and into standby before its first default-rate
     *    conversion (0.323 ms; above): masked, so nothing stretches it. */
    uint32_t irq = save_and_disable_interrupts();
    bool go = plat_adc_start_valid(seq, *run_word);
    if (go) {
        gpio_put(PIN_ADC_SYNC_RST_N, true);
        busy_wait_us_32(M02_REGACQ_US);
        m02_frame(M02_STANDBY, 0, rx);
    }
    restore_interrupts(irq);

    /* 3. Configure in standby, which keeps registers (§8.4.5). A close now
     *    resets the part again; step 4 then sees it. */
    if (go) {
        m02_frame(M02_WREG(M02_REG_MODE), M02_MODE_VALUE, rx);
        m02_frame(M02_WREG(M02_REG_CLOCK), M02_CLOCK_VALUE, rx);
        m02_frame(M02_WREG(M02_REG_GAIN), M02_GAIN_VALUE, rx);
        m02_frame(M02_RREG(M02_REG_CLOCK), 0, rx);
        m02_frame(M02_NULL, 0, rx);     /* carries the RREG's answer */
        tt_adc_clock_readback = (uint16_t)((rx[0] << 8) | rx[1]);
    }

    /* 4. Count from here, then wake: the first conversion, >= 8 tMOD plus
     *    a data period away (§8.4.5), is the run's first counted edge. No
     *    sync pulse: after a reset the FIFO is empty and the filter starts
     *    fresh. */
    irq = save_and_disable_interrupts();
    go = go && plat_adc_start_valid(seq, *run_word);
    if (go) {
        tt_adc_drdy_low_at_start += !gpio_get(PIN_ADC_DRDY);
        gpio_acknowledge_irq(PIN_ADC_DRDY, GPIO_IRQ_EDGE_FALL);
        m02_last_tag = adc_drdy_count();
        hw_set_bits(&pwm_hw->slice[drdy_slice].csr, PWM_CH0_CSR_EN_BITS);
        m02_frame(M02_WAKEUP, 0, rx);
    }
    restore_interrupts(irq);
    tt_adc_start_aborts += !go;

    irq_set_enabled(IO_IRQ_BANK0, true);
}

void adc_act(uint32_t actions, plat_adc_seq_t *seq, const volatile uint32_t *run_word)
{
    if (actions & (PLAT_ADC_ACT_STOP | PLAT_ADC_ACT_START_CH0)) {
        /* The main loop's SPI traffic must not interleave with the
         * interrupt's: hold off the GPIO bank (not the tick) for the few
         * microseconds. */
        irq_set_enabled(IO_IRQ_BANK0, false);
        if (actions & PLAT_ADC_ACT_STOP) {
            m02_hold();                 /* the tick did it at the close; again */
            lc_command(LC_POWERDOWN);
        }
        if (actions & PLAT_ADC_ACT_START_CH0) {
            /* A ch0 edge latched before the start is not this run's. */
            gpio_acknowledge_irq(PIN_LC_DRDY, GPIO_IRQ_EDGE_FALL);
            lc_command(LC_START);
            plat_adc_ch0_started(seq, adc_ch0_count());
        }
        irq_set_enabled(IO_IRQ_BANK0, true);
    }
    if (actions & PLAT_ADC_ACT_START_CH1) {
        m02_start(seq, run_word);
    }
}
