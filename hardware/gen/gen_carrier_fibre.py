"""Generator for hardware/carrier/sheets/fibre.kicad_sch (carrier-fibre Task 3): wl-xreward's
links on fibre (rulings R77, R81, R82; carrier-fibre spec s2.1, s2.2, s2.4; wl-xreward's contract,
docs/fiber-interface-draft.md at 9e935a2), the pump's status (R79) and the light that stops and
unlocks the pump, both on the kiosk PC's own USB (R124, R125).

House idiom (carrier_sheet.py; wl-xreward's gen_juicer_interface.py): a global label at every
pin, no wires. The sheet is generated last, after scales, and seeds its reference numbers past
all five sheets before it, so no existing part renumbers.

+5V_FIB (spec s2.4, R82). The board's +5V is the CM5's input rail, as low as 4.5 V at our
parts; the receivers are characterised only at 4.75-5.25 V (hfbr_2412tz.vcc_min_v, vcc_max_v)
and the transmitter's 60 mA needs a stiff 5 V. So a TI TPS7B8150QDRVRQ1 (5.0 V +-1.5 %,
150 mA, WSON-6 DRV) makes +5V_FIB from +12V, after J4's fuse and the series Schottky. Pins
from tps7b8150.pins_drv (SBVS370F Table 4-1): IN 1 and EN 2 on +12V ("tie to IN"), GND 3 and 4,
the thermal pad (the symbol's pin 7) on GND, DNC 5 left open, OUT 6. The symbol is
wl-xarcade:TPS7B8150DRV (ruling R83): KiCad's stock Regulator_Linear:TPS7B8150DRV with pin 1
(IN) typed passive, because +12V has no on-board power_out and the house allows no PWR_FLAG. 10 uF on the input
(tps7b8150.cin_uf, s7.2.2.1) and 10 uF ceramic on the output (cout_uf, stable 1-200 uF). Both
are the 1210 50 V X7R part the board already carries for +12V. The load is about 105 mA at most,
0.80 W from 12.6 V: TJ 124 C at the 66 C bound (tests/test_fibre_budget.py).

THE REWARD TRANSMITTER (spec s2.1; contract s2.1). An HFBR-1414TZ: anodes (2, 6, 7) through
43 Ohm 1 % (RC2512FK-0743RL, 1 W, design.fib_led_ohm) from +5V_FIB; cathode (3) to an AO3400A's
drain, source to GND. Its gate is DOSE_5V, the reward sheet's dose buffer output (U4 Y), with
R32 4.7 kOhm to GND there (R126) and the RWD_CMD tap (U5). Lit is a command; with the buffer
released the gate sits at <= 36 mV, under VGS(th) min 0.65 V, so the LED stays dark through
every power edge. 10 uF + 100 nF from +5V_FIB to GND at the resistor (design.fib_tx_bulk_uf,
fib_tx_hf_nf). The LED runs 65.2-84.4 mA (part-selection s17.2).

THE WITNESS RECEIVER (spec s2.2; contract s2.2). An HFBR-2412TZ: VCC (2) on +5V_FIB with 100 nF
to GND (design.fib_rx_bypass_nf; "pin 2 to pin 3, leads <= 20 mm", which placement keeps),
COMMON (3, 7) on GND. DATA (6) is open-collector: 680 Ohm 1 % to +3V3
(design.fib_witness_pullup_ohm; part-selection s17.3: <= 1.386 kOhm, >= 419 Ohm), then
WITNESS_IN, the reward sheet's SN74LVC1G17 (U6) -> WITNESS. Dark, unpowered or pulled reads
HIGH, a fault.

THE USB PORT TO THE KIOSK PC, J14 (board revision 2: rulings R124, R125). One chip, U19, a Silicon
Labs CP2105 (data sheet Rev. 1.2), gives the PC two serial ports:

  - the ENHANCED port (ECI) SENDS the stop and unlock light: TXD_ECI -> STOP_TXD. It is the one
    port that Linux's cp210x driver can hold in a line break, and light held for 3 s is the stop;
  - the STANDARD port (SCI) READS the pump's status: STATUS_RXD -> RXD_SCI.

  RXD_ECI is tied to VIO, the idle level, so the sending port hears nothing. TXD_SCI and every
  other modem and GPIO pin is open ("Pins can be left unconnected when not used", Table 7).

Its power is the PC's, never the board's. J14's four VBUS pads (USB_STAT_VBUS, with the clamp J2's
VBUS has, R75) -> a resettable fuse F3 (MF-MSMF050/24X, J4's part) -> +5V_USB, the light's; and from
there 15 Ohm (the part R75; ruling R133) -> USBSER_5V: REGIN with 1 uF, and VBUS. Plugged into a live
port the light's 4.7 uF rings to 6.6 V with the cable; behind 15 Ohm and 1 uF U19's pins stay at 5.3 V
(5.8 V at most; hardware/spice/usb_hotplug.cir). The chip's regulator makes 3.45 V from it, +3V45_USB = VDD = VIO: 2 x 1 uF + 100 nF at the
chip (Figure 8: 1 to 5 uF and 0.1 uF), and the supply of the two buffers and the status pull-up. No
other net of the board reaches the chip, and none of its supplies reaches the board: with the PC off
everything here is dead and dark, and with the board off the port still answers. RST has 4.7 kOhm to
VIO (Figure 8, note 2). The USB-C is J2's (gen_carrier_pi_mcu.SYM_USB, FP_USB) with the same Rd
5.1 kOhm on each CC and J2's ESD part (SYM_ESD, FP_ESD_USB) on D+ and D-.

THE STOP LIGHT (R125; the pump's contract: 9600 8N1, dark at rest, light = 0 bit, light >= 3 s =
stop). The reward sender again: HFBR-1414TZ, 43 Ohm 1 % 1 W, AO3400A, gate held down by 4.7 kOhm. An
SN74LVC1G97 (U21; ruling R132) drives the gate HIGH only with TXD LOW and SUSPEND HIGH: C = TXD, 10 kOhm
up; B = SUSPEND_ECI, 10 kOhm down; A = GND (Table 7-1: C LOW gives B, C HIGH gives A). U19's SUSPEND is
LOW while the PC sleeps, and after a reset until the PC has set the chip up. Dark therefore holds, each
by its own cause:
  - PC asleep, or chip not set up yet: SUSPEND is LOW, whatever TXD does;
  - chip in reset: TXD floats HIGH and SUSPEND LOW;
  - chip dead or missing: there is no 3.45 V, U21 lets go, 4.7 kOhm holds the gate;
  - no VBUS: the LED has no supply.
51 to 94 mA over VBUS 4.4 to 5.5 V. The bulk at the resistor is 4.7 uF, not the reward sender's 10:
USB lets a device put 10 uF on VBUS when it is plugged in, and all of it here is 8.1 uF.

THE STATUS RECEIVER. A second HFBR-2412TZ, wired as the witness receiver is (VCC on +5V_FIB with
100 nF: it is characterised only from 4.75 V, which USB does not promise). DATA is open-collector:
1.5 kOhm 1 % to +3V45_USB (design.fib_status_pullup_ohm), then an SN74LVC1G17 (U23) on the same
supply, as the witness has U6, because U19 reads LOW only up to 0.6 V and the receiver's LOW may be
0.5 V. No inversion: mark (idle) is dark (contract s10.5).

TEST PADS (R130). Bare copper: DOSE_5V, +5V_FIB, WITNESS_IN and GND here, PD_TIA on the sensors
sheet. The three fiducials are board-only footprints, as the spark gaps are (R50): the layout
places Fiducial:Fiducial_1mm_Mask2mm, and no symbol stands for them.

The HFBR parts' pins 1, 4, 5 and 8 are the data sheet's NC pins (connected to each other inside
the part): no-connect flags. The footprints are gen_xarcade_footprints.build_hfbr_st's.

GENERATION ORDER. gen_xarcade_lib.py, gen_xarcade_footprints.py; then gen_carrier.py,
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
LOCAL_NETS = {"FIB_LED_A", "FIB_LED_K", "STATUS_RX", "STATUS_RXD", "USB_STAT_DP", "USB_STAT_DM",
              "USB_STAT_CC1", "USB_STAT_CC2", "USB_STAT_VBUS", "+5V_USB", "+3V45_USB", "USBSER_RST",
              "STOP_TXD", "STOP_AWAKE", "STOP_GATE", "STOP_LED_A", "STOP_LED_K", "USBSER_5V"}

D = PARAMS["design"]
REG = PARAMS["tps7b8150"]
TX_PINS = PARAMS["hfbr_1414tz"]["pins"]
RX_PINS = PARAMS["hfbr_2412tz"]["pins"]
CP = PARAMS["cp2105"]
UP = {k: str(v) for k, v in CP["pins_qfn24"].items()}
G97 = {k: str(v) for k, v in PARAMS["sn74lvc1g97"]["pins_dbv"].items()}
BUF = {k: str(v) for k, v in PARAMS["sn74lvc1g17"]["pins_dbv"].items()}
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
R_STOP_LED = f'{ohm(D["stop_led_ohm"])} {D["fib_led_r_tol_pct"]:g}% 1W'       # the reward sender's part
R_STOP_PD = ohm(D["stop_gate_pulldown_kohm"] * 1e3)
R_STOP_PU = ohm(D["stop_txd_pullup_kohm"] * 1e3)
R_AWAKE_PD = ohm(D["stop_awake_pulldown_kohm"] * 1e3)
R_CHIP = ohm(D["usb_chip_series_ohm"])
R_RST = ohm(CP["rst_pullup_kohm"] * 1e3)
C_1U = f'{CP["regin_cap_uf"]:g}uF X7R'                         # REGIN's, and VDD's two
C_100N = f'{CP["vdd_cap_hf_uf"] * 1e3:g}nF X7R'
C_STOP_BULK = f'{D["stop_bulk_uf"]:g}uF 25V X7R'
assert PARAMS["sn74lvc1g97"]["bypass_uf"] == CP["vdd_cap_hf_uf"] == 0.1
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
FP_SOT23_5 = "Package_TO_SOT_SMD:SOT-23-5"
FP_SOT23_6 = "Package_TO_SOT_SMD:SOT-23-6"
FP_QFN = "Package_DFN_QFN:QFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm"
FP_C0805 = "Capacitor_SMD:C_0805_2012Metric"
FP_FUSE = "Fuse:Fuse_1812_4532Metric"
FP_SOD323 = "Diode_SMD:D_SOD-323"
FP_TP = "TestPoint:TestPoint_Pad_D1.5mm"
FP_TX = "wl-xarcade:HFBR_ST_Tx"
FP_RX = "wl-xarcade:HFBR_ST_Rx"

Y_REG, Y_TX, Y_RX = 63.5, 139.7, 228.6
Y_STAT = 330.2
X_U, Y_U = 200.66, 304.8
X_USB, Y_USB = 330.2, 330.2
X_STOP, Y_STOP = 325.12, 180.34
Y_TP = 251.46
X_NOTE, Y_NOTE = 254.0, 30.48


def hfbr(s: Sheet, sym: str, x: float, y: float, fp: str, nets: dict[str, str]) -> str:
    """An HFBR part: `nets` maps each data-sheet pin group to its net; NC pins get flags."""
    ref, p = s.place("wl-xarcade", sym, "U", sym, x, y, fp)
    table = TX_PINS if sym == "HFBR-1414TZ" else RX_PINS
    wiring: dict[str, str | None] = {n: None for n in pins(table["nc"])}
    for group, net in nets.items():
        wiring.update({n: net for n in pins(table[group])})
    assert set(wiring) == set(p), (sym, sorted(set(p) ^ set(wiring)))
    s.wire(ref, x, y, p, wiring)
    return ref


def gate(s: Sheet, sym: str, value: str, table: dict[str, str], x: float, y: float,
         a: str, out: str) -> str:
    """A single gate in SOT-23-5 on +3V45_USB."""
    ref, p = s.place("74xGxx", sym, "U", value, x, y, FP_SOT23_5)
    wiring = {table["NC"]: None, table["A"]: a, table["GND"]: "GND", table["Y"]: out,
              table["VCC"]: "+3V45_USB"}
    assert set(wiring) == set(p)
    s.wire(ref, x, y, p, wiring)
    return ref


def build() -> tuple[Sheet, dict]:
    s = Sheet(child_sch(NAME, SEED_FROM))
    refs: dict = {}

    # -- +5V_FIB: TPS7B8150 from +12V ------------------------------------------------------
    pd = REG["pins_drv"]
    u, p = s.place("wl-xarcade", "TPS7B8150DRV", "U", "TPS7B8150QDRVRQ1", 76.2, Y_REG,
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
    q, p = s.place("wl-xarcade", "AO3400A", "Q", "AO3400A", 76.2, Y_TX + 25.4, FP_SOT23)
    s.wire(q, 76.2, Y_TX + 25.4, p, {QP["G"]: "DOSE_5V", QP["D"]: "FIB_LED_K", QP["S"]: "GND"})
    refs["TX_Q"] = q

    # -- the witness receiver --------------------------------------------------------------
    refs["WIT_RX"] = hfbr(s, "HFBR-2412TZ", 116.84, Y_RX, FP_RX,
                          {"vcc": "+5V_FIB", "common": "GND", "data": "WITNESS_IN"})
    refs["WIT_RX_C"] = s.two_pin("Device", "C", "C", C_HF, 76.2, Y_RX - 20.32,
                                 "+5V_FIB", "GND", FP_C)
    refs["WIT_RX_PU"] = s.two_pin("Device", "R", "R", R_WIT_PU, 76.2, Y_RX + 20.32,
                                  "+3V3", "WITNESS_IN", FP_R)

    # -- the status receiver: DATA -> 1.5k to U19's own 3.45 V -> U23 (below) ------------------
    refs["STAT_RX"] = hfbr(s, "HFBR-2412TZ", 116.84, Y_STAT, FP_RX,
                           {"vcc": "+5V_FIB", "common": "GND", "data": "STATUS_RX"})
    refs["STAT_RX_C"] = s.two_pin("Device", "C", "C", C_HF, 76.2, Y_STAT - 20.32,
                                  "+5V_FIB", "GND", FP_C)
    refs["STAT_RX_PU"] = s.two_pin("Device", "R", "R", R_STAT_PU, 76.2, Y_STAT + 20.32,
                                   "+3V45_USB", "STATUS_RX", FP_R)

    # -- U19, the CP2105, powered by J14 alone (R124) --------------------------------------------
    u, p = s.place("wl-xarcade", "CP2105", "U", "CP2105-F01-GM", X_U, Y_U, FP_QFN)
    wiring = {UP[k]: None for k in CP["nc_ok"]}
    wiring.update({UP["REGIN"]: "USBSER_5V", UP["VBUS"]: "USBSER_5V", UP["VDD"]: "+3V45_USB",
                   UP["VIO"]: "+3V45_USB", UP["GND"]: "GND", UP["EP"]: "GND", UP["RST"]: "USBSER_RST",
                   UP["D_P"]: "USB_STAT_DP", UP["D_N"]: "USB_STAT_DM",
                   UP["TXD_ECI"]: "STOP_TXD", UP["SUSPEND_ECI"]: "STOP_AWAKE", UP["RXD_ECI"]: "+3V45_USB",
                   UP["RXD_SCI"]: "STATUS_RXD"})
    assert set(wiring) == set(p) and len(p) == 25
    s.wire(u, X_U, Y_U, p, wiring)
    refs["USBSER"] = u
    x_pu = X_U + 25.4
    s.retire("C33")                                    # the MCP2221A's 470 nF
    refs["USBSER_C_VDD"] = s.two_pin("Device", "C", "C", C_100N, x_pu + 60.96, Y_STAT - 12.7,
                                     "+3V45_USB", "GND", FP_C)
    refs["USBSER_RST_PU"] = s.two_pin("Device", "R", "R", R_RST, x_pu + 15.24, Y_STAT - 12.7,
                                      "+3V45_USB", "USBSER_RST", FP_R)
    s.retire("R64")                                    # the MCP2221A's SDA and SCL pull-ups
    s.retire("R65")

    # -- J14: Rd on each CC, ESD on D+/D-, VBUS clamped and fused --------------------------------
    j, p = s.place(SYM_USB[0], SYM_USB[1], "J", SYM_USB[2], X_USB, Y_USB, FP_USB)
    refs["JUSB_STAT"] = j
    s.wire(j, X_USB, Y_USB, p, {
        **{n: "USB_STAT_VBUS" for n in ("A4", "A9", "B4", "B9")},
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
    refs["USB_STAT_TVS"] = s.two_pin("Device", "D_TVS", "D", "CDSOD323-T08LC", X_USB - 30.48, Y_USB + 45.72,
                                     "USB_STAT_VBUS", "GND", FP_SOD323)
    refs["USB_STAT_FUSE"] = s.two_pin("Device", "Polyfuse", "F", "MF-MSMF050/24X", X_USB + 15.24,
                                      Y_USB + 45.72, "USB_STAT_VBUS", "+5V_USB", FP_FUSE)
    refs["USBSER_C_REGIN"] = s.two_pin("Device", "C", "C", C_1U, X_USB + 30.48, Y_USB + 45.72,
                                       "USBSER_5V", "GND", FP_C)
    refs["USBSER_C_BULK"] = [s.two_pin("Device", "C", "C", C_1U, X_USB + dx, Y_USB + 45.72,
                                       "+3V45_USB", "GND", FP_C) for dx in (45.72, 60.96)]

    # -- the stop light: TXD_ECI and SUSPEND_ECI -> U21 -> gate; LED from J14's 5 V (R125, R132) -------------------
    refs["STOP_R"] = s.two_pin("Device", "R", "R", R_STOP_LED, X_STOP, Y_STOP - 25.4,
                               "+5V_USB", "STOP_LED_A", FP_R2512)
    refs["STOP_C_BULK"] = s.two_pin("Device", "C", "C", C_STOP_BULK, X_STOP - 35.56, Y_STOP - 25.4,
                                    "+5V_USB", "GND", FP_C0805)
    refs["STOP_C_HF"] = s.two_pin("Device", "C", "C", C_TX_HF, X_STOP - 20.32, Y_STOP - 25.4,
                                  "+5V_USB", "GND", FP_C)
    x, y = X_STOP - 50.8, Y_STOP + 25.4
    u21, p = s.place("74xGxx", "74LVC1G97", "U", "SN74LVC1G97DBVR", x, y, FP_SOT23_6)
    wiring = {G97["C"]: "STOP_TXD", G97["B"]: "STOP_AWAKE", G97["A"]: "GND", G97["GND"]: "GND",
              G97["Y"]: "STOP_GATE", G97["VCC"]: "+3V45_USB"}
    assert set(wiring) == set(p)
    s.wire(u21, x, y, p, wiring)
    refs["STOP_AND"] = u21
    refs["STOP_TX"] = hfbr(s, "HFBR-1414TZ", X_STOP + 40.64, Y_STOP, FP_TX,
                           {"anode": "STOP_LED_A", "cathode": "STOP_LED_K"})
    q, p = s.place("wl-xarcade", "AO3400A", "Q", "AO3400A", X_STOP, Y_STOP + 25.4, FP_SOT23)
    s.wire(q, X_STOP, Y_STOP + 25.4, p, {QP["G"]: "STOP_GATE", QP["D"]: "STOP_LED_K", QP["S"]: "GND"})
    refs["STOP_Q"] = q
    refs["STOP_GATE_PD"] = s.two_pin("Device", "R", "R", R_STOP_PD, X_STOP - 20.32, Y_STOP + 25.4,
                                     "STOP_GATE", "GND", FP_R)
    refs["STOP_TXD_PU"] = s.two_pin("Device", "R", "R", R_STOP_PU, X_STOP - 81.28, Y_STOP + 25.4,
                                    "+3V45_USB", "STOP_TXD", FP_R)
    refs["STOP_AND_C"] = s.two_pin("Device", "C", "C", C_100N, X_STOP - 96.52, Y_STOP + 25.4,
                                   "+3V45_USB", "GND", FP_C)

    # -- the status buffer, on U19's supply (R124) -------------------------------------------------
    refs["STAT_BUF"] = gate(s, "74LVC1G17", "SN74LVC1G17DBVR", BUF, 76.2, Y_STAT + 50.8,
                            "STATUS_RX", "STATUS_RXD")
    refs["STAT_BUF_C"] = s.two_pin("Device", "C", "C", C_100N, 111.76, Y_STAT + 50.8,
                                   "+3V45_USB", "GND", FP_C)

    # -- board revision 2's review: U19's own 5 V (R133), and SUSPEND's pull-down (R132) --------------
    refs["USBSER_R"] = s.two_pin("Device", "R", "R", R_CHIP, X_USB + 76.2, Y_USB + 45.72,
                                 "+5V_USB", "USBSER_5V", FP_R)
    refs["STOP_AWAKE_PD"] = s.two_pin("Device", "R", "R", R_AWAKE_PD, X_STOP - 111.76, Y_STOP + 25.4,
                                      "STOP_AWAKE", "GND", FP_R)

    # -- test pads (R130) --------------------------------------------------------------
    for i, net in enumerate(("DOSE_5V", "+5V_FIB", "WITNESS_IN", "GND")):
        t, p = s.place("Connector", "TestPoint", "TP", net, X_STOP + 15.24 * i, Y_TP, FP_TP)
        s.wire(t, X_STOP + 15.24 * i, Y_TP, p, {"1": net})
        refs[f"TP_{net}"] = t

    s.check_all_wired()
    note_block(s.sch, [
        "fibre (carrier-fibre Task 3; R77, R81, R82). Values and their sources: gen_carrier_fibre.py docstring.",
        "+5V_FIB: TPS7B8150 (5.0 V +-1.5 %, 150 mA) from +12V, EN tied to IN, pad on GND; 10 uF in and out (R82).",
        "Reward Tx: HFBR-1414TZ, +5V_FIB -> 43R 1 % 2512 -> anode; cathode -> AO3400A drain; 10 uF + 100 nF at the resistor.",
        "Gate = DOSE_5V: the reward sheet's AHCT buffer (U4), R32 4.7k down (R126), the RWD_CMD tap (U5). Lit = command.",
        "Witness Rx: HFBR-2412TZ on +5V_FIB, 100 nF pin 2 to pin 3 (leads <= 20 mm); DATA 680R 1 % to +3V3 -> WITNESS_IN -> U6.",
        "Dark, unpowered or pulled reads HIGH at WITNESS: a fault. No 12 V: LED dark, receiver off (HIGH).",
        "Status (R79, R124): HFBR-2412TZ DATA -> 1.5k 1 % to +3V45_USB -> SN74LVC1G17 (U23) -> CP2105 RXD_SCI, the Standard port; mark = dark.",
        "Stop and unlock (R125, R132): CP2105 TXD_ECI, the Enhanced port, LOW and SUSPEND_ECI HIGH -> SN74LVC1G97 (U21) -> AO3400A gate, 4.7k down -> HFBR-1414TZ.",
        "Both live on J14, the kiosk PC's USB: VBUS -> PTC -> +5V_USB -> 15R -> USBSER_5V, the chip's (R133: plugging in rings to 6.6 V); +3V45_USB is the CP2105's own regulator. Neither joins a rail of the board.",
        "Capacitance on J14's 5 V: 8.1 uF in all, USB allows 10. Do not raise the 4.7 uF.",
        "TP1-TP4: test pads (R130), copper only.",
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
