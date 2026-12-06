/*
 * pins.h -- the MCU (RP2350B on the PGA2350) pin map.
 *
 * This is the plan's pin-map contract (docs/superpowers/plans/
 * 2026-12-06-carrier-and-bridge.md, "Pin maps (contract)"). hardware/gen/
 * gen_carrier_pi_mcu.py carries the same table, and plan Task 12 parses both
 * and checks them against the netlist. Change one, change both.
 *
 * | MCU GPIO | Net                                   |
 * |----------|---------------------------------------|
 * | 0-15     | CODE0-CODE15                          |
 * | 16       | STROBE                                |
 * | 17       | DOSE_MCU                              |
 * | 18       | DOSE_OE (active high, pulled down)    |
 * | 19       | WITNESS (buffered copy, input)        |
 * | 20       | BARCODE (input)                       |
 * | 21       | ADC_DRDY                              |
 * | 22       | ADC_SYNC_RST_N                        |
 * | 23       | LC_CS_N (ADS1220)                     |
 * | 24       | LC_DRDY (ADS1220)                     |
 * | 25       | VBUS_SENSE (divided VBUS_HOST, R34)   |
 * | 32-35    | ADC_MISO, ADC_CS_N, ADC_SCLK, ADC_MOSI |
 * | 36-38    | LIGHT_R, LIGHT_G, LIGHT_A             |
 */
#ifndef PINS_H
#define PINS_H

#define PIN_CODE0 0u            /* CODE0..CODE15 on 0..15 */
#define PIN_STROBE 16u          /* = PIN_CODE0 + 16: code_out.pio's side-set pin */
#define PIN_DOSE_MCU 17u
#define PIN_DOSE_OE 18u         /* 74AHCT1G126 OE, active high (ruling R19) */
#define PIN_WITNESS 19u
#define PIN_BARCODE 20u
#define PIN_ADC_DRDY 21u        /* ADS131M02 DRDY; also PWM slice 2, channel B */
#define PIN_ADC_SYNC_RST_N 22u
#define PIN_LC_CS_N 23u         /* ADS1220 CS (ruling R18) */
#define PIN_LC_DRDY 24u         /* ADS1220 DRDY (ruling R18) */
#define PIN_VBUS_SENSE 25u      /* VBUS_HOST through 47k/68k (ruling R34) */
#define PIN_ADC_MISO 32u        /* SPI0 RX */
#define PIN_ADC_CS_N 33u        /* ADS131M02 CS, driven as a GPIO */
#define PIN_ADC_SCLK 34u        /* SPI0 SCK */
#define PIN_ADC_MOSI 35u        /* SPI0 TX */
#define PIN_LIGHT_R 36u
#define PIN_LIGHT_G 37u
#define PIN_LIGHT_A 38u

#endif /* PINS_H */
