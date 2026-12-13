"""Generator for hardware/carrier/sheets/scales.kicad_sch (plan Task 11): the two ADCs on SPI0
(ruling R18), the mass-module input (ch1) and the drip-catch load cell (ch0).

House idiom (carrier_sheet.py): a global label at every pin, no wires. pi_mcu already labels
ADC_SCLK, ADC_MOSI, ADC_MISO, ADC_CS_N, ADC_DRDY, ADC_SYNC_RST_N, LC_CS_N and LC_DRDY at the
MCU's pads (GPIO34, 35, 32, 33, 21, 22, 23, 24) and ADC_DRDY at Pi GPIO25; this sheet labels the
same names at its own parts, and the nets join. firmware/target/pins.h and adc.c use the same
GPIOs. Every value is read from hardware/datasheet-params.toml; the key is named beside it.

SPI0 (ruling R18; R31: 9.375 MHz). SCLK, MOSI and MISO are shared by both ADCs. Each ADC has its
own chip select: ADC_CS_N (GPIO33) the ADS131M02's, LC_CS_N (GPIO23) the ADS1220's. Both DOUTs
are high impedance while their CS is high (SBAS853A s8.5.1.1; SBAS501D s8.5.1.5), so both
symbols type DOUT tri_state (hardware/gen/gen_touchtrain_lib.py) and ERC checks the shared line.
No series resistors: part-selection does not call for them (R31). The MISO path's flight time
(<= 10 ns) is Task 13's.
  - CS pull-ups [call]: 4.7 kOhm from +3V3 on ADC_CS_N and on LC_CS_N
    (design.adc_cs_pullup_kohm). An RP2350 pad resets as an input with a pull-down
    (36-113 kOhm, rp2350.pulldown_min_kohm). Unpulled, a resetting or unflashed MCU would
    select both ADCs, and both DOUTs would drive MISO. 4.7 kOhm against 36 kOhm leaves
    0.885 DVDD, above the ADS131M02's VIH 0.8 DVDD (ads131m02.vih_frac_dvdd) and the
    ADS1220's 0.7 DVDD (ads1220.vih_frac_dvdd). 10 kOhm would leave 0.78: too little.
  - ADC_SYNC_RST_N: 10 kOhm to GND (ruling R33; design.adc_sync_pulldown_kohm). A floating
    MCU pad holds the ADS131M02 in reset, so nothing free-runs onto ADC_DRDY.

ch1, THE MASS MODULE: TI ADS131M02IPWR (SBAS853A), TSSOP-20 (ads131m02.pins_tssop).
  - Input: SMA jack J12 (Wurth 60312002114503, ruling R76; a short cable to the
    box's BNC, the "BNC" below) centre MASS_BNC -> 100 Ohm (design.ch1_series_ohm) ->
    MASS_R -> 82.5 kOhm -> MASS_DIV -> 22.1 kOhm -> GND (design.ch1_divider_top_kohm,
    ch1_divider_bottom_kohm), all 0.1 % (part-selection s4.1). Ratio ~4.98
    (design.ch1_divider_ratio_nominal), measured per board; >= 100 kOhm to the module.
  - NO CLAMP TO AGND (part-selection s4.1, superseding the brief's "100 Ohm + clamp"): the
    ADS131M02's input diodes "cannot be used to clamp excessive negative input voltages"
    (s8.3.1), and the module's -5 to -0.5 V band means alive but not valid.
  - WHAT THE INPUT SURVIVES (ruling R42). SBAS853A s6.1 bounds the pin to AGND - 1.6 V ..
    AVDD + 0.3 V as well as to +-10 mA, and s8.3.1 says a negative excursion is clamped only
    at the AVDD diode's reverse breakdown, which is not given. With nothing conducting, the
    pin is the BNC over the divider: ratio (82.5k + 100 + 20.7k) / 20.7k = 4.98, where
    20.7k = 22.1k || (330k + 2k). The pin window alone would allow -1.6 V x 4.98 = -7.97 V
    to (3.25 V + 0.3 V) x 4.98 = +17.7 V (AVDD at the AP2112's -1.5 %,
    ap2112k_3v3.vout_tol_pct; design.ch1_protect_min_v, ch1_pin_window_max_v). The BNC's TVS
    (below) narrows the top: VWM 8 V, VBR 8.5 V min, rated for 8/20 us pulses only, so a
    source held above 8 V would hold it in breakdown. The sustained window is -7.97 V to
    +8 V (design.ch1_protect_max_v = cdsod323_t08lc.vwm_v; its -8 V lies just outside the
    pin's -7.97 V). A 24 V source is outside it: NOT a protected case. The intended source is wl-juicer's mass
    module: battery-powered (its plan, docs/superpowers/plans/2026-09-19-wl-juicer-mass-
    module.md, line 5), -5.0 to +5.0 V at its BNC (Task M7 step 1), with its own series
    resistance, clamps and choke at that BNC (Task M7 step 3); read at wl-juicer 4f3ed4a.
    A sustained fault outside -7.97 .. +8 V is out of scope.
  - Carrier off, module on (fix round 2): AVDD near 0 V, +5 V at the BNC forward-biases the
    AIN1P-to-AVDD diode through ~1.05 V behind ~18.4 kOhm: about 0.45 V and 33 uA, 1/300 of
    SBAS853A s6.1's +-10 mA continuous input current (ads131m02.input_current_abs_max_ma).
    Low risk on that current; not a rated condition (the pin is above AVDD + 0.3 V).
  - The TVS's leakage (<= 2 uA at 8 V, cdsod323_t08lc.id_max_ua_vwm) shunts the BNC, upstream
    of the divider: the ratio, measured from a stiff source, never sees it. In use the error
    is I_leak x the module's source resistance: <= 0.2 mV at 100 Ohm (part-selection s16.4).
  - ESD on the panel BNC (R42): Bourns CDSOD323-T08LC, bidirectional, centre to shell
    ([cdsod323_t08lc]): VWM 8 V, so off across the module's +-5 V; IEC 61000-4-2 contact
    +-8 kV (min). The divider alone does not survive a contact discharge: in
    hardware/spice/ch1_esd.cir at 8 kV without the TVS the pin goes to +4.2 V with 85 mA in
    the AVDD diode, or to -96 V, and the 82.5k sees 7.8 kV. With it the BNC is held to
    +-21.5 V, the pins stay within +-0.24 V (the 2 x 1k / 10 nF filter integrates the
    short clamp interval) and the 82.5k sees 21 V (tests/test_spice_ch1_esd.py).
  - Antialiasing: SBAS853A s9.1.2 ("an analog low-pass filter is required"), Figure 9-1:
    MASS_DIV -> 1 kOhm -> AIN1P, GND -> 1 kOhm -> AIN1N, 10 nF C0G across them
    (ads131m02.aaf_r_ohm, aaf_c_nf; s11.1: C0G on the analog inputs). Not in part-selection
    s4.1; added from the datasheet (s16). The 2 kOhm in series with the 330 kOhm input
    (ads131m02.zin_kohm_eq4) moves the ratio by 0.01 %.
  - ch0 is unused: AIN0P and AIN0N to AGND (s9.1.1). Pins 7-10 are NC (ads131m02.nc_pins_tssop).
  - Supplies: AVDD and DVDD on +3V3, each 1 uF (ads131m02.avdd_cap_uf, dvdd_cap_uf; s10.3).
    CAP: 220 nF to DGND (ads131m02.cap_pin_nf; s10.1, DVDD > 2.7 V). AGND and DGND on GND.
  - Clock: TI CDC6CE008192ADLER, 8.192 MHz, VSON-4 3.2 x 2.5 mm (SNAS843D;
    cdc6c_8m192.pins: 1 OE, 2 GND, 3 CLK, 4 VDD). CLK -> ADC_CLK -> CLKIN only. OE tied to +3V3
    ("E" option: active high; Table 8-1). 1 uF bypass (cdc6c_8m192.bypass_uf; s9.3). No series
    termination: the output is 50 Ohm (cdc6c_8m192.rout_ohm) and Figure 8-1 shows none; keep
    the trace short (Task 13). Footprint: wl-touchtrain:TI_DLE0004A_VSON-4_2.5x3.2mm, TI's
    own land pattern (SNAS843D p.56), which replaced the Abracon ASE stand-in at Task 13 (K4).

ch0, THE LOAD CELL: TI ADS1220IPWR (SBAS501D), TSSOP-16 (ads1220.pins_tssop), ratiometric
(part-selection s4.2): gain 128, 20 SPS.
  - Connector [call]: MC 1,5/5-G-3,81 (design.loadcell_pins): 1 EXC+ (+3V3; Tedea 1004 green),
    2 EXC- (GND; black), 3 SIG+ (red), 4 SIG- (white), 5 the cable's spiral shield to GND
    (tedea_1004.wiring). Five poles, so it cannot be mistaken for the 4-pole light connector.
  - Reference: REFP0 on LC_REFP, REFN0 on LC_REFN, AVDD on +3V3. Task 13 (Kelvin, K3):
    LC_REFP and LC_REFN are their own nets, tied to +3V3 (= EXC+) and GND (= EXC-) by net ties
    that the board places on J13's EXC pads. 100 nF across REFP0-REFN0 (CDIF2 of Figure 9-11, which gives no value; design.lc_cref_uf [call]). The
    two must be routed from the connector's EXC pins (Task 13).
  - Signal: SIG+ -> 1 kOhm -> AIN1, SIG- -> 1 kOhm -> AIN2 (RF1, RF2; design.lc_rf_ohm; s9.2.1.2:
    "Limit the filter resistor values to below 1kOhm, if possible"). CDIF1 across AIN1-AIN2 is
    two 0.47 uF C0G 1206 in parallel, 0.94 uF (ruling R56; design.lc_cdif_uf,
    lc_cdif_part_uf; Murata GRM31C5C1E474JE01L). 100 nF C0G from each to GND (CCM1, CCM2;
    design.lc_ccm_nf). Differential corner 1/(2 pi 2 kOhm 0.99 uF) = 80 Hz: inside s9.1.2's
    "the output data rate or 10 times higher" (20-200 Hz). CDIF/CCM = 9.4, just under
    s9.2.1.2's "at least an order of magnitude (10 times)"; accepted by R56. AIN1/AIN2 is what firmware/target/adc.c's
    LC_REG0 0x3E selects (MUX 0011b: AINP = AIN1, AINN = AIN2).
  - Unused: AIN0/REFP1 and AIN3/REFN1 float (s9.1.5: "leave AIN3/REFN1 floating").
  - CLK to GND: the internal oscillator (s9.1.5). DRDY -> LC_DRDY (GPIO24).
  - Supplies: AVDD and DVDD on +3V3, each 100 nF (ads1220.bypass_uf; s9.3.3). AVSS, DGND on GND.

Run: `python3 hardware/gen/gen_carrier_scales.py`, after every other child sheet (SEED_FROM).
"""
from __future__ import annotations

import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from carrier_sheet import Sheet, child_sch, label_names, note_block, sheet_path, write_sheet  # noqa: E402
from gen_carrier_sensors import farad, ohm  # noqa: E402

NAME = "scales"
SEED_FROM = ["pi_mcu", "power_light", "reward", "sensors"]   # scales is generated last
PARAMS = tomllib.load(open(Path(__file__).resolve().parents[1] / "datasheet-params.toml", "rb"))

CONTRACT_NETS = {"ADC_DRDY", "ADC_SCLK", "ADC_MOSI", "ADC_MISO", "ADC_CS_N", "ADC_SYNC_RST_N",
                 "LC_CS_N", "LC_DRDY"}
CONSUMED_NETS = {"+3V3", "GND"}
LOCAL_NETS = {"ADC_CLK", "ADC_CAP", "MASS_BNC", "MASS_R", "MASS_DIV", "MASS_AINP", "MASS_AINN",
              "LC_SIG_P", "LC_SIG_N", "LC_AINP", "LC_AINN", "LC_REFP", "LC_REFN"}

D = PARAMS["design"]
A = PARAMS["ads131m02"]
L = PARAMS["ads1220"]
M02 = {k: str(v) for k, v in A["pins_tssop"].items()}
LC = {k: str(v) for k, v in L["pins_tssop"].items()}
OSC = {k: str(v) for k, v in PARAMS["cdc6c_8m192"]["pins"].items()}
LCJ = {k: str(v) for k, v in D["loadcell_pins"].items()}

FP_R = "Resistor_SMD:R_0603_1608Metric"
FP_C = "Capacitor_SMD:C_0603_1608Metric"
FP_C1206 = "Capacitor_SMD:C_1206_3216Metric"
FP_M02 = "Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm"
FP_LC = "Package_SO:TSSOP-16_4.4x5mm_P0.65mm"
FP_OSC = "wl-touchtrain:TI_DLE0004A_VSON-4_2.5x3.2mm"   # SNAS843D land pattern (Task 13, K4)
FP_NETTIE = "NetTie:NetTie-2_SMD_Pad0.5mm"
FP_SOD323 = "Diode_SMD:D_SOD-323"              # Bourns CDSOD323-T08LC
FP_SMA = "Connector_Coaxial:SMA_Wurth_60312002114503_Vertical"   # ruling R76
FP_LCJ = "Connector_Phoenix_MC:PhoenixContact_MC_1,5_5-G-3.81_1x05_P3.81mm_Horizontal"

Y_M02, Y_LC = 101.6, 266.7
X_NOTE, Y_NOTE = 355.6, 30.48


def r(s: Sheet, value: float, x: float, y: float, a: str, b: str, suffix: str = "") -> str:
    return s.two_pin("Device", "R", "R", ohm(value) + suffix, x, y, a, b, FP_R)


def c(s: Sheet, f: float, diel: str, x: float, y: float, a: str, b: str, fp: str = FP_C) -> str:
    return s.two_pin("Device", "C", "C", farad(f, diel), x, y, a, b, fp)


def round_nano(x: float) -> float:
    """Round to 1e-9, so a sum of parts compares equal to its total."""
    return round(x, 9)


def build() -> tuple[Sheet, dict]:
    s = Sheet(child_sch(NAME, SEED_FROM))
    refs: dict = {"BYPASS": {}}

    # -- ch1: the ADS131M02 -----------------------------------------------------------------
    x, y = 152.4, Y_M02
    u, pins = s.place("wl-touchtrain", "ADS131M02", "U", "ADS131M02IPWR", x, y, FP_M02)
    nets: dict[str, str | None] = {
        "AVDD": "+3V3", "DVDD": "+3V3", "AGND": "GND", "DGND": "GND", "CAP": "ADC_CAP",
        "AIN0P": "GND", "AIN0N": "GND", "AIN1P": "MASS_AINP", "AIN1N": "MASS_AINN",
        "SYNC_RESET": "ADC_SYNC_RST_N", "CS": "ADC_CS_N", "DRDY": "ADC_DRDY",
        "SCLK": "ADC_SCLK", "DOUT": "ADC_MISO", "DIN": "ADC_MOSI", "CLKIN": "ADC_CLK"}
    wiring = {M02[k]: n for k, n in nets.items()}
    wiring.update({str(n): None for n in A["nc_pins_tssop"]})
    s.wire(u, x, y, pins, wiring)
    refs["M02"] = u
    refs["BYPASS"]["M02_AVDD"] = c(s, A["avdd_cap_uf"] * 1e-6, "X7R", 203.2, Y_M02 - 50.8,
                                   "+3V3", "GND")
    refs["BYPASS"]["M02_DVDD"] = c(s, A["dvdd_cap_uf"] * 1e-6, "X7R", 215.9, Y_M02 - 50.8,
                                   "+3V3", "GND")
    refs["M02_CAP"] = c(s, A["cap_pin_nf"] * 1e-9, "X7R", 228.6, Y_M02 - 50.8, "ADC_CAP", "GND")
    refs["SYNC_PD"] = r(s, D["adc_sync_pulldown_kohm"] * 1e3, 203.2, Y_M02 + 50.8,
                        "ADC_SYNC_RST_N", "GND")
    refs["ADC_CS_PU"] = r(s, D["adc_cs_pullup_kohm"] * 1e3, 215.9, Y_M02 + 50.8,
                          "+3V3", "ADC_CS_N")
    refs["LC_CS_PU"] = r(s, D["adc_cs_pullup_kohm"] * 1e3, 228.6, Y_M02 + 50.8,
                         "+3V3", "LC_CS_N")

    # -- the 8.192 MHz clock -------------------------------------------------------------
    x, y = 254.0, Y_M02
    o, pins = s.place("wl-touchtrain", "CDC6CE008192", "X", "CDC6CE008192ADLER", x, y, FP_OSC)
    s.wire(o, x, y, pins, {OSC["OE"]: "+3V3", OSC["GND"]: "GND", OSC["CLK"]: "ADC_CLK",
                           OSC["VDD"]: "+3V3"})
    refs["OSC"] = o
    refs["BYPASS"]["OSC"] = c(s, PARAMS["cdc6c_8m192"]["bypass_uf"] * 1e-6, "X7R",
                              254.0, Y_M02 - 38.1, "+3V3", "GND")

    # -- ch1 input: BNC, 100 Ohm, divider, antialiasing --------------------------------------
    j, pins = s.place("Connector", "Conn_Coaxial", "J", "MASS IN SMA Wurth 60312002114503",
                      25.4, Y_M02, FP_SMA)
    s.wire(j, 25.4, Y_M02, pins, {"1": "MASS_BNC", "2": "GND"})   # 2 = shell
    refs["MASS_BNC"] = j
    refs["MASS_TVS"] = s.two_pin("Device", "D_TVS", "D", "CDSOD323-T08LC", 33.02, Y_M02 + 25.4,
                                 "MASS_BNC", "GND", FP_SOD323)
    refs["MASS_SER"] = r(s, D["ch1_series_ohm"], 45.72, Y_M02, "MASS_BNC", "MASS_R", " 0.1%")
    refs["MASS_TOP"] = r(s, D["ch1_divider_top_kohm"] * 1e3, 58.42, Y_M02, "MASS_R",
                         "MASS_DIV", " 0.1%")
    refs["MASS_BOT"] = r(s, D["ch1_divider_bottom_kohm"] * 1e3, 71.12, Y_M02 + 25.4,
                         "MASS_DIV", "GND", " 0.1%")
    refs["MASS_AAF_P"] = r(s, A["aaf_r_ohm"], 83.82, Y_M02, "MASS_DIV", "MASS_AINP")
    refs["MASS_AAF_N"] = r(s, A["aaf_r_ohm"], 96.52, Y_M02 + 25.4, "GND", "MASS_AINN")
    refs["MASS_AAF_C"] = c(s, A["aaf_c_nf"] * 1e-9, "C0G", 109.22, Y_M02, "MASS_AINP",
                           "MASS_AINN")

    # -- ch0: the ADS1220 and the load cell --------------------------------------------------
    x, y = 152.4, Y_LC
    u, pins = s.place("wl-touchtrain", "ADS1220", "U", "ADS1220IPWR", x, y, FP_LC)
    nets = {"SCLK": "ADC_SCLK", "CS": "LC_CS_N", "CLK": "GND", "DGND": "GND", "AVSS": "GND",
            "AIN3_REFN1": None, "AIN2": "LC_AINN", "REFN0": "LC_REFN", "REFP0": "LC_REFP",
            "AIN1": "LC_AINP", "AIN0_REFP1": None, "AVDD": "+3V3", "DVDD": "+3V3",
            "DRDY": "LC_DRDY", "DOUT_DRDY": "ADC_MISO", "DIN": "ADC_MOSI"}
    s.wire(u, x, y, pins, {LC[k]: n for k, n in nets.items()})
    refs["LC"] = u
    refs["BYPASS"]["LC_AVDD"] = c(s, L["bypass_uf"] * 1e-6, "X7R", 203.2, Y_LC - 38.1,
                                  "+3V3", "GND")
    refs["BYPASS"]["LC_DVDD"] = c(s, L["bypass_uf"] * 1e-6, "X7R", 215.9, Y_LC - 38.1,
                                  "+3V3", "GND")
    refs["LC_CREF"] = c(s, D["lc_cref_uf"] * 1e-6, "X7R", 228.6, Y_LC - 38.1, "LC_REFP",
                        "LC_REFN")
    # Kelvin (Task 13, review K3): the reference nets meet +3V3 and GND only at these ties,
    # which the board places on J13's EXC pads.
    refs["LC_NT_P"] = s.two_pin("Device", "NetTie_2", "NT", "NetTie_2", 241.3, Y_LC - 38.1,
                                "+3V3", "LC_REFP", FP_NETTIE)
    refs["LC_NT_N"] = s.two_pin("Device", "NetTie_2", "NT", "NetTie_2", 254.0, Y_LC - 38.1,
                                "GND", "LC_REFN", FP_NETTIE)

    j, pins = s.place("Connector_Generic", "Conn_01x05", "J", "LOAD CELL (Tedea 1004)",
                      25.4, Y_LC, FP_LCJ)
    s.wire(j, 25.4, Y_LC, pins, {LCJ["EXC_P"]: "+3V3", LCJ["EXC_N"]: "GND",
                                 LCJ["SIG_P"]: "LC_SIG_P", LCJ["SIG_N"]: "LC_SIG_N",
                                 LCJ["SHIELD"]: "GND"})
    refs["LC_J"] = j
    refs["LC_RF_P"] = r(s, D["lc_rf_ohm"], 58.42, Y_LC - 12.7, "LC_SIG_P", "LC_AINP")
    refs["LC_RF_N"] = r(s, D["lc_rf_ohm"], 58.42, Y_LC + 25.4, "LC_SIG_N", "LC_AINN")
    # CDIF1 is two 0.47 uF C0G in parallel (ruling R56): 0.94 uF.
    n_cdif = round(D["lc_cdif_uf"] / D["lc_cdif_part_uf"])
    assert round_nano(n_cdif * D["lc_cdif_part_uf"]) == round_nano(D["lc_cdif_uf"])
    refs["LC_CDIF"] = [c(s, D["lc_cdif_part_uf"] * 1e-6, "C0G", 83.82 + 12.7 * k, Y_LC,
                         "LC_AINP", "LC_AINN", FP_C1206) for k in range(n_cdif)]
    refs["LC_CCM_P"] = c(s, D["lc_ccm_nf"] * 1e-9, "C0G", 96.52, Y_LC - 25.4, "LC_AINP", "GND",
                         FP_C1206)
    refs["LC_CCM_N"] = c(s, D["lc_ccm_nf"] * 1e-9, "C0G", 96.52, Y_LC + 25.4, "LC_AINN", "GND",
                         FP_C1206)

    s.check_all_wired()
    note_block(s.sch, [
        "scales (plan Task 11). Values and their sources: gen_carrier_scales.py docstring; part-selection s4, s16.",
        "SPI0 (R18, R31 9.375 MHz): SCLK GPIO34, MOSI GPIO35, MISO GPIO32 shared. CS: ADC_CS_N GPIO33, LC_CS_N GPIO23.",
        "Both DOUTs Hi-Z while CS high (tri_state). Both CS pulled up 4.7k: a resetting MCU selects neither ADC.",
        "ADS131M02 (ch1, mass): DRDY -> MCU GPIO21 + Pi GPIO25. SYNC/RESET 10k to GND (R33). CLKIN from CDC6C 8.192 MHz.",
        "ch1: BNC -> 100R -> 82.5k / 22.1k (0.1 %, ratio ~4.98, measured per board) -> 1k/1k + 10nF C0G -> AIN1. NO clamp at the ADC (s4.1).",
        "ch1 sustained: -7.97 V (SBAS853A s6.1 pin window / 4.98) .. +8 V (the TVS's VWM) at the BNC; outside that is out of scope (R42).",
        "ch1 BNC: CDSOD323-T08LC bidirectional TVS to the shell (VWM 8 V): +-8 kV contact keeps the pins within +-0.24 V.",
        "ADS131M02: AVDD, DVDD 1 uF each; CAP 220 nF; ch0 inputs to AGND; pins 7-10 NC.",
        "ADS1220 (ch0, load cell, ratiometric): REFP0 = LC_REFP = EXC+, REFN0 = LC_REFN = EXC-, AIN1/AIN2 (adc.c LC_REG0 MUX 0011b).",
        "Kelvin (Task 13): LC_REFP/LC_REFN join +3V3/GND only at net ties NT on J13's EXC pins; route them from there.",
        "Load cell filter (SBAS501D Fig 9-11): 1k + 1k, 2 x 0.47 uF C0G across (0.94 uF, R56), 100 nF C0G each to GND: 80 Hz differential.",
        "ADS1220: CLK to DGND (internal oscillator); AIN0, AIN3 float; AVDD, DVDD 100 nF each; 100 nF across LC_REFP-LC_REFN.",
        "Layout (Task 13): REFP0/REFN0 from the connector's EXC pins (Kelvin); MISO <= 10 ns; clock trace short.",
    ], X_NOTE, Y_NOTE)
    return s, refs


def render() -> str:
    return build()[0].sch.render(paper="A2")


def self_check(rendered: str) -> None:
    labels = label_names(rendered)
    assert labels == CONTRACT_NETS | CONSUMED_NETS | LOCAL_NETS, (
        sorted(labels ^ (CONTRACT_NETS | CONSUMED_NETS | LOCAL_NETS)))


def main() -> None:
    s, _ = build()
    rendered = s.sch.render(paper="A2")
    self_check(rendered)
    out = sheet_path(NAME)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_sheet(out, rendered)
    print(f"wrote {out} ({len(rendered)} bytes); reference counters: {s.sch.ref_counters}")


if __name__ == "__main__":
    main()
