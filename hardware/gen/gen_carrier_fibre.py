"""Generator for hardware/carrier/sheets/fibre.kicad_sch (carrier-fibre Task 3): wl-juicer's
links on fibre (rulings R77, R81, R82; carrier-fibre spec s2.1, s2.2, s2.4; wl-juicer's contract,
docs/fiber-interface-draft.md at 9e935a2), and the status path (R79, spec s2.3): an HFBR-2412TZ,
its pull-up, an MCP2221A and the MCP2221A's own USB-C.

House idiom (carrier_sheet.py; wl-juicer's gen_juicer_interface.py): a global label at every
pin, no wires. The sheet is generated last, after scales, and seeds its reference numbers past
all five sheets before it, so no existing part renumbers.

+5V_FIB (spec s2.4, R82). The board's +5V is the CM5's input rail, as low as 4.5 V at our
parts; the receivers are characterised only at 4.75-5.25 V (hfbr_2412tz.vcc_min_v, vcc_max_v)
and the transmitter's 60 mA needs a stiff 5 V. So a TI TPS7B8150QDRVRQ1 (5.0 V +-1.5 %,
150 mA, WSON-6 DRV) makes +5V_FIB from +12V, after J4's fuse and the series Schottky. Pins
from tps7b8150.pins_drv (SBVS370F Table 4-1): IN 1 and EN 2 on +12V ("tie to IN"), GND 3 and 4,
the thermal pad (the symbol's pin 7) on GND, DNC 5 left open, OUT 6. The symbol is
wl-touchtrain:TPS7B8150DRV (ruling R83): KiCad's stock Regulator_Linear:TPS7B8150DRV with pin 1
(IN) typed passive, because +12V has no on-board power_out and the house allows no PWR_FLAG. 10 uF on the input
(tps7b8150.cin_uf, s7.2.2.1) and 10 uF ceramic on the output (cout_uf, stable 1-200 uF). Both
are the 1210 50 V X7R part the board already carries for +12V. The load is about 105 mA at most,
0.80 W from 12.6 V: TJ 124 C at the 66 C bound (tests/test_fibre_budget.py).

THE REWARD TRANSMITTER (spec s2.1; contract s2.1). An HFBR-1414TZ: anodes (2, 6, 7) through
43 Ohm 1 % (RC2512FK-0743RL, 1 W, design.fib_led_ohm) from +5V_FIB; cathode (3) to an AO3400A's
drain, source to GND. Its gate is DOSE_5V, the reward sheet's dose buffer output (U4 Y), with
R32 47 kOhm to GND there (R81) and the RWD_CMD tap (U5). Lit is a command; with the buffer
released the gate sits at <= 0.36 V, under VGS(th) min 0.65 V, so the LED stays dark through
every power edge. 10 uF + 100 nF from +5V_FIB to GND at the resistor (design.fib_tx_bulk_uf,
fib_tx_hf_nf). The LED runs 65.2-84.4 mA (part-selection s17.2).

THE WITNESS RECEIVER (spec s2.2; contract s2.2). An HFBR-2412TZ: VCC (2) on +5V_FIB with 100 nF
to GND (design.fib_rx_bypass_nf; "pin 2 to pin 3, leads <= 20 mm", which placement keeps),
COMMON (3, 7) on GND. DATA (6) is open-collector: 680 Ohm 1 % to +3V3
(design.fib_witness_pullup_ohm; part-selection s17.3: <= 1.386 kOhm, >= 419 Ohm), then
WITNESS_IN, the reward sheet's SN74LVC1G17 (U6) -> WITNESS. Dark, unpowered or pulled reads
HIGH, a fault.

THE STATUS PATH (spec s2.3; contract s2.2, s10.5). A second HFBR-2412TZ, wired as the witness
receiver is (VCC on +5V_FIB with 100 nF, COMMON on GND). DATA is 1.8 kOhm 1 % to +3V3
(design.fib_status_pullup_ohm; part-selection s17.4) straight into URx of an MCP2221A: no
inverter, because mark (idle) is dark (contract s10.5). URx is a Schmitt input with VIH = 0.8 x
VDD (DS20005565C p.58, D041), and the pull-up and VDD share +3V3. The chip runs self-powered at
3.3 V (s1.6.2.3, p.18, Figure 1-5): VDD (1) and VUSB (11) both on +3V3, VSS on GND. VUSB has its
own 0.47 uF ceramic, placed at pin 11 (the VUSB bypass is "between 0.22 and 0.47 uF", s1.6.2.1,
p.17; the top of the range keeps 0.22 uF after X7R derating), and VDD a 100 nF X7R at pin 1 ("locally
bypassed with a high-quality ceramic capacitor", s1.6, p.16, which gives no value: the board's
100 nF part, [call]). Until the final review one 0.47 uF sat at VDD and served both. Pins,
DS20005565C Table 1-1 (p.3):
  - URx (5) STATUS_RX; D+ (13) and D- (12) USB_STAT_DP and USB_STAT_DM.
  - ~RST (4): 10 kOhm to +3V3 (s1.11.2, p.21: "tie the RST pin to VDD through a resistor
    (1 - 10 k)").
  - SDA (9) and SCL (10): 10 kOhm to +3V3 each; the I2C bus goes nowhere and a floating open-drain
    pin is the one risk (the chip is a master and may sense the idle bus).
  - UTx (6): an output, unused: no-connect.
  - GP0-GP3 (2, 3, 7, 8): the factory default is an output on every one (GPSETTING0-3, Registers
    1-12 to 1-15, pp.12-15: GPIODIR = 0; designations LED_URX, LED_UTX, USBCFG, LED_I2C), so none
    needs a pull-down, and all four are no-connects. [mcp2221a].gp_factory_default_dir records it.
The USB-C is J2's (gen_carrier_pi_mcu.SYM_USB, FP_USB) with the same Rd 5.1 kOhm on each CC and
J2's ESD part (SYM_ESD, FP_ESD_USB) on D+ and D-. Self-powered, so every receptacle VBUS pin
is a no-connect: the host's 5 V reaches nothing (contract s10.5; wl-sync's arrangement).

The HFBR parts' pins 1, 4, 5 and 8 are the data sheet's NC pins (connected to each other inside
the part): no-connect flags. The footprints are gen_touchtrain_footprints.build_hfbr_st's.

GENERATION ORDER. gen_touchtrain_lib.py, gen_touchtrain_footprints.py; then gen_carrier.py,
which must already name the fibre sheet, because child_sch() reads this sheet's instance path
from the committed root (it keeps the existing sheets' ids, so running it is safe, but it is run
only when the set of sheets changes); then gen_carrier_pi_mcu, _power_light, _reward, _sensors,
_scales and this one, in that order (SEED_FROM); then check_carrier_netlist.py.

Run: `python3 hardware/gen/gen_carrier_fibre.py`, after gen_carrier_scales.py (SEED_FROM).
"""
from __future__ import annotations

import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_carrier_pi_mcu import FP_ESD_USB, FP_USB, R_RD, SYM_ESD, SYM_USB  # noqa: E402
from carrier_sheet import Sheet, child_sch, label_names, note_block, sheet_path, write_sheet  # noqa: E402

NAME = "fibre"
SEED_FROM = ["pi_mcu", "power_light", "reward", "sensors", "scales"]   # generated last
PARAMS = tomllib.load(open(Path(__file__).resolve().parents[1] / "datasheet-params.toml", "rb"))

# This sheet owns +5V_FIB. DOSE_5V and WITNESS_IN are the reward sheet's (U4 Y, U6 A), shared
# with the transmitter's gate and the receiver's DATA here.
CONTRACT_NETS = {"+5V_FIB"}
CONSUMED_NETS = {"+12V", "+3V3", "GND", "DOSE_5V", "WITNESS_IN"}
LOCAL_NETS = {"FIB_LED_A", "FIB_LED_K", "STATUS_RX", "USB_STAT_DP", "USB_STAT_DM",
              "USB_STAT_CC1", "USB_STAT_CC2", "USBSER_RST", "USBSER_SDA", "USBSER_SCL"}

D = PARAMS["design"]
REG = PARAMS["tps7b8150"]
TX_PINS = PARAMS["hfbr_1414tz"]["pins"]
RX_PINS = PARAMS["hfbr_2412tz"]["pins"]
MCP = PARAMS["mcp2221a"]
MP = {k: str(v) for k, v in MCP["pins_sl"].items()}
TP = {k: str(v) for k, v in PARAMS["tpd2e2u06"]["pins_drl"].items()}
QP = {k: str(v) for k, v in PARAMS["ao3400a"]["pins"].items()}


def pins(v) -> list[str]:
    return [str(v)] if isinstance(v, int) else [str(n) for n in v]


def ohm(v: float) -> str:
    """Value spelling: 100 -> '100', 10000 -> '10k'."""
    return f"{v / 1e3:g}k" if v >= 1e3 else f"{v:g}"


R_LED = f'{ohm(D["fib_led_ohm"])} {D["fib_led_r_tol_pct"]:g}% 1W'            # "43 1% 1W"
R_WIT_PU = f'{ohm(D["fib_witness_pullup_ohm"])} 1%'                           # "680 1%"
R_STAT_PU = f'{ohm(D["fib_status_pullup_ohm"])} 1%'                          # "1.8k 1%"
R_10K = "10k"
C_USBSER = "470nF X7R"                                                        # VUSB bypass, 0.22-0.47 uF
C_USBSER_VDD = "100nF X7R"                                  # VDD's local bypass (s1.6, p.16), [call]
assert MCP["vusb_bypass_uf_min"] <= 0.47 <= MCP["vusb_bypass_uf_max"]
C_BULK_50V = "{:g}uF 50V X7R"                                                 # the 1210 part
C_HF = f'{D["fib_rx_bypass_nf"]:g}nF X7R'                     # the receivers' bypass
C_TX_HF = f'{D["fib_tx_hf_nf"]:g}nF X7R'                       # the 100 nF at the LED resistor
assert REG["cin_uf"] == REG["cout_uf"] == D["fib_tx_bulk_uf"] == 10.0          # one 10 uF part

FP_R = "Resistor_SMD:R_0603_1608Metric"
FP_R2512 = "Resistor_SMD:R_2512_6332Metric"       # RC2512, 1 W (contract s2.1)
FP_C = "Capacitor_SMD:C_0603_1608Metric"
FP_C10U = "Capacitor_SMD:C_1210_3225Metric"       # CL32B106KBJNNNE, as power_light's +12V bulk
FP_REG = "Package_SON:WSON-6-1EP_2x2mm_P0.65mm_EP1x1.6mm"   # the symbol's (and KiCad's) default
FP_SOT23 = "Package_TO_SOT_SMD:SOT-23"
FP_SOIC14 = "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm"
FP_TX = "wl-touchtrain:HFBR_ST_Tx"
FP_RX = "wl-touchtrain:HFBR_ST_Rx"

Y_REG, Y_TX, Y_RX = 63.5, 139.7, 228.6
Y_STAT = 330.2
X_U, Y_U = 200.66, 304.8
X_USB, Y_USB = 330.2, 330.2
X_NOTE, Y_NOTE = 254.0, 30.48


def hfbr(s: Sheet, sym: str, x: float, y: float, fp: str, nets: dict[str, str]) -> str:
    """An HFBR part: `nets` maps each data-sheet pin group to its net; NC pins get flags."""
    ref, p = s.place("wl-touchtrain", sym, "U", sym, x, y, fp)
    table = TX_PINS if sym == "HFBR-1414TZ" else RX_PINS
    wiring: dict[str, str | None] = {n: None for n in pins(table["nc"])}
    for group, net in nets.items():
        wiring.update({n: net for n in pins(table[group])})
    assert set(wiring) == set(p), (sym, sorted(set(p) ^ set(wiring)))
    s.wire(ref, x, y, p, wiring)
    return ref


def build() -> tuple[Sheet, dict]:
    s = Sheet(child_sch(NAME, SEED_FROM))
    refs: dict = {}

    # -- +5V_FIB: TPS7B8150 from +12V ------------------------------------------------------
    pd = REG["pins_drv"]
    u, p = s.place("wl-touchtrain", "TPS7B8150DRV", "U", "TPS7B8150QDRVRQ1", 76.2, Y_REG,
                   FP_REG)
    wiring = {str(pd["IN"]): "+12V", str(pd["EN"]): "+12V", str(pd["OUT"]): "+5V_FIB",
              str(pd["DNC"]): None, **{n: "GND" for n in pins(pd["GND"])}}
    assert pd["thermal_pad"] == "GND"
    wiring.update({n: "GND" for n in p if n not in wiring})   # the PAD pin (7): thermal pad
    assert set(wiring) == set(p) and len(p) == 7
    s.wire(u, 76.2, Y_REG, p, wiring)
    refs["REG5"] = u
    refs["REG5_CIN"] = s.two_pin("Device", "C", "C", C_BULK_50V.format(REG["cin_uf"]),
                                 50.8, Y_REG, "+12V", "GND", FP_C10U)
    refs["REG5_COUT"] = s.two_pin("Device", "C", "C", C_BULK_50V.format(REG["cout_uf"]),
                                  106.68, Y_REG, "+5V_FIB", "GND", FP_C10U)

    # -- the reward transmitter ------------------------------------------------------------
    refs["TX_R"] = s.two_pin("Device", "R", "R", R_LED, 76.2, Y_TX - 25.4,
                             "+5V_FIB", "FIB_LED_A", FP_R2512)
    refs["TX_C_BULK"] = s.two_pin("Device", "C", "C", C_BULK_50V.format(D["fib_tx_bulk_uf"]),
                                  40.64, Y_TX - 25.4, "+5V_FIB", "GND", FP_C10U)
    refs["TX_C_HF"] = s.two_pin("Device", "C", "C", C_TX_HF, 55.88, Y_TX - 25.4,
                                "+5V_FIB", "GND", FP_C)
    refs["TX"] = hfbr(s, "HFBR-1414TZ", 116.84, Y_TX, FP_TX,
                      {"anode": "FIB_LED_A", "cathode": "FIB_LED_K"})
    q, p = s.place("wl-touchtrain", "AO3400A", "Q", "AO3400A", 76.2, Y_TX + 25.4, FP_SOT23)
    s.wire(q, 76.2, Y_TX + 25.4, p, {QP["G"]: "DOSE_5V", QP["D"]: "FIB_LED_K", QP["S"]: "GND"})
    refs["TX_Q"] = q

    # -- the witness receiver --------------------------------------------------------------
    refs["WIT_RX"] = hfbr(s, "HFBR-2412TZ", 116.84, Y_RX, FP_RX,
                          {"vcc": "+5V_FIB", "common": "GND", "data": "WITNESS_IN"})
    refs["WIT_RX_C"] = s.two_pin("Device", "C", "C", C_HF, 76.2, Y_RX - 20.32,
                                 "+5V_FIB", "GND", FP_C)
    refs["WIT_RX_PU"] = s.two_pin("Device", "R", "R", R_WIT_PU, 76.2, Y_RX + 20.32,
                                  "+3V3", "WITNESS_IN", FP_R)

    # -- the status path: receiver -> 1.8k -> URx; MCP2221A self-powered at 3.3 V -----------
    refs["STAT_RX"] = hfbr(s, "HFBR-2412TZ", 116.84, Y_STAT, FP_RX,
                           {"vcc": "+5V_FIB", "common": "GND", "data": "STATUS_RX"})
    refs["STAT_RX_C"] = s.two_pin("Device", "C", "C", C_HF, 76.2, Y_STAT - 20.32,
                                  "+5V_FIB", "GND", FP_C)
    refs["STAT_RX_PU"] = s.two_pin("Device", "R", "R", R_STAT_PU, 76.2, Y_STAT + 20.32,
                                   "+3V3", "STATUS_RX", FP_R)
    u, p = s.place("Interface_USB", "MCP2221AxSL", "U", "MCP2221A-I/SL", X_U, Y_U, FP_SOIC14)
    gp_dir = MCP["gp_factory_default_dir"]
    assert set(gp_dir.values()) == {"output"}        # an input default would need 10k to GND
    wiring = {MP["VDD"]: "+3V3", MP["VUSB"]: "+3V3", MP["VSS"]: "GND",
              MP["URX"]: "STATUS_RX", MP["UTX"]: None, MP["RST"]: "USBSER_RST",
              MP["SDA"]: "USBSER_SDA", MP["SCL"]: "USBSER_SCL",
              MP["D_P"]: "USB_STAT_DP", MP["D_N"]: "USB_STAT_DM",
              **{MP[g]: None for g in gp_dir}}
    assert set(wiring) == set(p) and len(p) == 14
    s.wire(u, X_U, Y_U, p, wiring)
    refs["USBSER"] = u
    x_pu = X_U + 25.4
    refs["USBSER_C"] = s.two_pin("Device", "C", "C", C_USBSER, x_pu, Y_STAT - 12.7, "+3V3", "GND", FP_C)
    # the final review: VDD's own 100 nF (placed at pin 1; the 470 nF at VUSB, pin 11)
    refs["USBSER_C_VDD"] = s.two_pin("Device", "C", "C", C_USBSER_VDD, x_pu + 60.96, Y_STAT - 12.7,
                                     "+3V3", "GND", FP_C)
    refs["USBSER_RST_PU"] = s.two_pin("Device", "R", "R", R_10K, x_pu + 15.24, Y_STAT - 12.7,
                                      "+3V3", "USBSER_RST", FP_R)
    refs["USBSER_I2C_PU"] = s.two_pin("Device", "R", "R", R_10K, x_pu + 30.48, Y_STAT - 12.7,
                                      "+3V3", "USBSER_SDA", FP_R)
    refs["USBSER_SCL_PU"] = s.two_pin("Device", "R", "R", R_10K, x_pu + 45.72, Y_STAT - 12.7,
                                      "+3V3", "USBSER_SCL", FP_R)

    # -- its USB-C, as J2 has: Rd on each CC, ESD on D+/D-, VBUS to nothing -------------------
    j, p = s.place(SYM_USB[0], SYM_USB[1], "J", SYM_USB[2], X_USB, Y_USB, FP_USB)
    refs["JUSB_STAT"] = j
    s.wire(j, X_USB, Y_USB, p, {
        "A4": None, "A9": None, "B4": None, "B9": None,
        "A5": "USB_STAT_CC1", "B5": "USB_STAT_CC2",
        "A6": "USB_STAT_DP", "B6": "USB_STAT_DP", "A7": "USB_STAT_DM", "B7": "USB_STAT_DM",
        "A8": None, "B8": None,
        "A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "SH": "GND",
    })
    esd, p = s.place(SYM_ESD[0], SYM_ESD[1], "U", SYM_ESD[2], X_USB + 50.8, Y_USB, FP_ESD_USB)
    s.wire(esd, X_USB + 50.8, Y_USB, p, {TP["IO1"]: "USB_STAT_DP", TP["IO2"]: "USB_STAT_DM",
                                         TP["GND"]: "GND", TP["NC1"]: None, TP["NC2"]: None})
    refs["USB_STAT_ESD"] = esd
    refs["JUSB_STAT_RD"] = s.two_pin("Device", "R", "R", R_RD, X_USB + 76.2, Y_USB,
                                     "USB_STAT_CC1", "GND", FP_R)
    refs["JUSB_STAT_RD_CC2"] = s.two_pin("Device", "R", "R", R_RD, X_USB + 91.44, Y_USB,
                                         "USB_STAT_CC2", "GND", FP_R)

    s.check_all_wired()
    note_block(s.sch, [
        "fibre (carrier-fibre Task 3; R77, R81, R82). Values and their sources: gen_carrier_fibre.py docstring.",
        "+5V_FIB: TPS7B8150 (5.0 V +-1.5 %, 150 mA) from +12V, EN tied to IN, pad on GND; 10 uF in and out (R82).",
        "Reward Tx: HFBR-1414TZ, +5V_FIB -> 43R 1 % 2512 -> anode; cathode -> AO3400A drain; 10 uF + 100 nF at the resistor.",
        "Gate = DOSE_5V: the reward sheet's AHCT buffer (U4), R32 47k down (R81), the RWD_CMD tap (U5). Lit = command.",
        "Witness Rx: HFBR-2412TZ on +5V_FIB, 100 nF pin 2 to pin 3 (leads <= 20 mm); DATA 680R 1 % to +3V3 -> WITNESS_IN -> U6.",
        "Dark, unpowered or pulled reads HIGH at WITNESS: a fault. No 12 V: LED dark, receiver off (HIGH).",
        "Status (R79): HFBR-2412TZ DATA -> 1.8k 1 % to +3V3 -> MCP2221A URx, no inverter (mark = dark).",
        "MCP2221A self-powered at 3.3 V: VDD and VUSB on +3V3, 0.47 uF at VUSB, 100 nF at VDD; RST, SDA, SCL 10k to +3V3; UTx, GP0-3 no-connect.",
        "Its USB-C is J2's: Rd 5.1k on CC1, CC2, TPD2E2U06 on D+/D-, VBUS pins no-connect (DS20005565C s1.6.2.3).",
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
