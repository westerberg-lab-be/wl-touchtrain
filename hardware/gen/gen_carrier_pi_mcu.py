"""Generator for hardware/carrier/sheets/pi_mcu.kicad_sch (plan Task 9): the PGA2350 (an
RP2350B module), the Raspberry Pi 5's 40-pin header, the 16-bit code bus and strobe between
them, and the host's USB-C port.

House idiom (carrier_sheet.py; wl-xreward's gen_juicer_interface.py): a global label at every
pin, no wires. This sheet places the MCU and the Pi header, so every MCU and Pi pin that
belongs to another sheet's circuit also gets its global label here (CONSUMED_NETS); the
other sheet labels the same name at its own part, and the two join.

THE PIN TABLE. MCU_GPIO_NETS and PI_GPIO_NETS below are the plan's "Pin maps (contract)"
table, and firmware/target/pins.h carries the same MCU half. Task 12 parses all three and
the netlist. One rule it must know: for GPIO 0-16 the net in the table (CODE0-CODE15,
STROBE) is the Pi side of a 33 Ohm series resistor; the MCU pad itself sits on
"<net>_MCU" (CODE_SERIES below). Every other GPIO's pad is on its table net directly.

THE CODE BUS. MCU GPIOn -> <net>_MCU -> 33 Ohm -> <net> -> Pi GPIOn, for n = 0..16, and
nothing else on either net, except one 10 kOhm pull-down on STROBE at the Pi side of its
33 Ohm (ruling R30): a resetting or unflashed MCU then cannot strobe a code into the record.
The RP2350's own reset pull-down (rp2350.reset_pull) is 36-113 kOhm and sits on the MCU side.

POWER. The module's VB pad (named VBUS in Pimoroni's schematic, 3.0-5.5 V,
pga2350.vb_min_v/vb_max_v) is fed from the Pi's +5V (rpi_header.pins_5v). The module's own
3V3 output and the Pi's 3V3 pins are left unconnected: both are regulator outputs, and the
carrier's +3V3 has its own LDO (power_light). The module's 3V3_EN has a 100 kOhm pull-up to
VB on the module (pga2350.module_3v3_en_pullup_kohm), so it is left open.

USB. USB_DP/USB_DM go straight from the module's pads to the USB-C receptacle (GCT
USB4105-GF-A, part-selection s11). The RP2350 needs 27 Ohm series resistors on each line
(RP2350 datasheet Table 1678); the module already carries them (pga2350.module_usb_series_ohm,
R1/R2 on Pimoroni's sheet 1), so none are fitted here. CC1 and CC2 each get Rd = 5.1 kOhm to
GND (usb_typec.rd_kohm, Type-C R2.0 Table 4-25; 1 %, inside the +-10 % row that lets a sink
read the source's current). VBUS_HOST lands on the receptacle's four VBUS pins, its clamp
D14 (below) and the top of the VBUS_SENSE divider, nothing else: never joined to +5V, so the host's 5 V cannot
back-feed the Pi and the Pi cannot drive the host's VBUS. The shield joins GND [call].

USB ESD (ruling R46, superseding part-selection's "none"). TI TPD2E2U06DRLR (tpd2e2u06;
SLLSEG9C) on USB_DP and USB_DM at the receptacle: 2 channels to GND, 1.5 pF typical, 1.9 pF
max (cl_*), VRWM 5.5 V, 10 nA at 2.5 V, IEC 61000-4-2 +-25 kV contact. 1.9 pF is nothing to
a 12 Mb/s full-speed line. Pins (DRL): 1, 2 NC, 3 IO1, 4 GND, 5 IO2.

VBUS ESD (ruling R75, the user's decision, replacing UC-002's "47 kOhm alone"). Bourns
CDSOD323-T08LC (D14, cdsod323_t08lc; the part already on FM_5V, also a 5 V line) from
VBUS_HOST to GND at the receptacle: VWM 8 V, so off at the 5.25 V a host may give; VBR 8.5 V
min; 13.4 V max at 1 A, 18.3 V typical at 15 A (8/20 us); <= 2 uA at 8 V, drawn from the
host, not from the divider; IEC 61000-4-2 +-8 kV contact. TI's ESD321, the other clamp on the
board, does not fit: its VRWM is 3.6 V (esd321.vrwm_v), below VBUS. A strike now meets the
clamp at the connector before 47 kOhm, and R21 (the 47 kOhm) sits at the receptacle too
(gen_carrier_pcb), so the long run to GPIO25 is VBUS_SENSE behind 47 kOhm, not VBUS_HOST.

VBUS_SENSE (ruling R34). The carrier is a self-powered device, and TinyUSB forces VBUS
detect, so without a sense line the D+ pull-up stays on while the host is off (USB 2.0
s7.1.5.1). VBUS_HOST -> 47 kOhm -> VBUS_SENSE -> 68 kOhm -> GND, to MCU GPIO25
(design.vbus_sense_*; 1 %). Ratio 68/115 = 0.591:
  - 5.25 V VBUS -> 3.13 V worst case (1 %): <= 3.3 V, and <= 3.63 V, the FT limit with the
    MCU unpowered (rp2350.vpin_ft_max_v_iovdd_0v, RP2350 datasheet Table 1680);
  - 4.40 V VBUS -> 2.58 V worst case: >= VIH 2.0 V (rp2350.vih_min_v, Table 1683);
  - 115 kOhm total, 46 uA from the host at 5.25 V.
  GPIO25 is FT (rp2350.ft_gpio_first..last). Its reset pull-down (36-113 kOhm,
  rp2350.pulldown_*) must be disabled by firmware: 36 kOhm in parallel with 68 kOhm would
  put 4.4 V at 1.47 V, under VIH.

DEBUG. firmware/README.md flashes by holding BOOTSEL at power-up and reads globals over SWD.
The module has no button, so this sheet adds a BOOTSEL button and a RUN (reset) button, both
to GND, and a 3-pin SWD header (SWCLK, GND, SWDIO) [call]. RUN's on-chip pull-up is
~50 kOhm (RP2350 datasheet, pin description), which a spike on the button's trace can beat: a
reset in the middle of a session. So RUN has 10 kOhm to the module's own 3.3 V (pad 3V3, net
MCU_3V3, which feeds only that and WITNESS's pull-up (R134) and never meets +3V3) and 100 nF to GND, both at the module
(design.run_pullup_kohm, run_cap_nf; ruling R128). The button still pulls it to GND.

Run: `python3 hardware/gen/gen_carrier_pi_mcu.py`. Needs hardware/carrier/carrier.kicad_sch.
"""
from __future__ import annotations

import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from carrier_sheet import GRID, Sheet, child_sch, label_names, note_block, sheet_path, write_sheet  # noqa: E402

NAME = "pi_mcu"
SEED_FROM: list[str] = []   # first sheet in generation order (carrier_sheet.child_sch)
PARAMS = tomllib.load(open(Path(__file__).resolve().parents[1] / "datasheet-params.toml", "rb"))

# ---------------------------------------------------------------------------
# THE PIN TABLE (plan "Pin maps (contract)"; firmware/target/pins.h). Task 12 parses these.
# ---------------------------------------------------------------------------
MCU_GPIO_NETS: dict[int, str] = {
    **{n: f"CODE{n}" for n in range(16)},
    16: "STROBE",
    17: "DOSE_MCU",
    18: "DOSE_OE",
    19: "WITNESS",
    20: "BARCODE",
    21: "ADC_DRDY",
    22: "ADC_SYNC_RST_N",
    23: "LICK_MOD",
    25: "VBUS_SENSE",
    32: "ADC_MISO",
    33: "ADC_CS_N",
    34: "ADC_SCLK",
    35: "ADC_MOSI",
    36: "LIGHT_R",
    37: "LIGHT_G",
    38: "LIGHT_A",
}
PI_GPIO_NETS: dict[int, str] = {
    **{n: f"CODE{n}" for n in range(16)},
    16: "STROBE",
    17: "BARCODE",
    20: "PD_COMP",
    22: "RWD_CMD",
    23: "WITNESS",
    24: "LICK",
    25: "ADC_DRDY",
    27: "CAM_FRAME",
}
# GPIO 0-16: MCU pad on "<net>_MCU", 33 Ohm to <net>. Task 12's netlist check needs this.
CODE_SERIES = {n: (f"{MCU_GPIO_NETS[n]}_MCU", MCU_GPIO_NETS[n]) for n in range(17)}
# Every GPIO behind a series resistor, with its value: the code bus, and GPIO23's flicker (R129).
_D = PARAMS["design"]
SERIES_OHM = {**{n: f'{_D["code_series_ohm"]:g}' for n in CODE_SERIES}, 23: f'{_D["lick_mod_series_ohm"]:g}'}
SERIES_NETS = {n: (f"{MCU_GPIO_NETS[n]}_MCU", MCU_GPIO_NETS[n]) for n in SERIES_OHM}

# ---------------------------------------------------------------------------
# Nets. CONTRACT_NETS: the plan net-table classes this sheet owns (code bus, USB).
# CONSUMED_NETS: plan nets owned by another sheet and labelled here at an MCU or Pi pin.
# VBUS_SENSE (ruling R34) is in the USB class, so it is this sheet's, not consumed.
# LOCAL_NETS: this sheet's own, named nowhere else.
# ---------------------------------------------------------------------------
CONTRACT_NETS = ({f"CODE{n}" for n in range(16)}
                 | {"STROBE", "USB_DP", "USB_DM", "VBUS_HOST", "VBUS_SENSE", "LICK_MOD", "MCU_3V3"})
CONSUMED_NETS = ({MCU_GPIO_NETS[n] for n in MCU_GPIO_NETS if n > 16} - CONTRACT_NETS
                 | {PI_GPIO_NETS[n] for n in PI_GPIO_NETS if n > 16}
                 | {"+5V", "GND"})
LOCAL_NETS = ({mcu for mcu, _ in SERIES_NETS.values()}
              | {"USB_CC1", "USB_CC2", "MCU_BOOTSEL", "MCU_RUN", "MCU_SWCLK", "MCU_SWDIO"})
assert len(CONTRACT_NETS) == 23 and not (CONTRACT_NETS & CONSUMED_NETS)

D = PARAMS["design"]
R_CODE = f'{D["code_series_ohm"]:g}'                   # "33"
R_STROBE_PD = f'{D["strobe_pulldown_kohm"]:g}k'        # "10k"
R_RD = f'{PARAMS["usb_typec"]["rd_kohm"]:g}k'          # "5.1k"
R_VS_TOP = f'{D["vbus_sense_top_kohm"]:g}k'            # "47k"  (ruling R34)
R_VS_BOT = f'{D["vbus_sense_bottom_kohm"]:g}k'         # "68k"

FP_R = "Resistor_SMD:R_0603_1608Metric"
FP_C = "Capacitor_SMD:C_0603_1608Metric"
FP_PI = "Connector_PinSocket_2.54mm:PinSocket_2x20_P2.54mm_Vertical"
SYM_USB = ("Connector", "USB_C_Receptacle_USB2.0_16P", "USB4105-GF-A")   # J2; the status port reuses it
SYM_ESD = ("Power_Protection", "TPD2E2U06DRL", "TPD2E2U06DRLR")          # U2; and the status port's
FP_USB = "Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal"
FP_SW = "Button_Switch_SMD:SW_SPST_PTS645Sx43SMTR92"
FP_SWD = "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical"
FP_ESD_USB = "Package_TO_SOT_SMD:SOT-553"   # TI DRL (SOT-5X3)
FP_SOD323 = "Diode_SMD:D_SOD-323"           # Bourns CDSOD323-T08LC (VBUS_HOST, R75)
FP_PGA2350 = "wl-xarcade:PGA2350"  # Task 13: gen_xarcade_footprints.py (pads A1..J10 = pin numbers)

# Layout (mm, top-left origin; every value a multiple of 1.27 after GRID()).
X_U, Y_U = 60.96, 101.6
X_PI, Y_PI = 254.0, 101.6
Y_RS, X_RS0, DX_RS = 177.8, 101.6, 15.24
X_RPD = X_RS0 + 17 * DX_RS + 10.16
X_USB, Y_USB = 60.96, 228.6
X_CC = (111.76, 124.46)
X_VS = (137.16, 149.86)
Y_BTN = 292.1
X_NOTE, Y_NOTE = 330.2, 30.48


def build() -> tuple[Sheet, dict]:
    s = Sheet(child_sch(NAME, SEED_FROM))
    refs: dict = {}
    pga = PARAMS["pga2350"]
    hdr = PARAMS["rpi_header"]

    # -- the MCU module ---------------------------------------------------------
    u, pins = s.place("wl-xarcade", "PGA2350", "U", "PGA2350", X_U, Y_U, FP_PGA2350)
    refs["MCU"] = u
    nets: dict[str, str | None] = {}
    for gpio, p in pga["gpio_pads"].items():
        n = int(gpio)
        nets[p] = SERIES_NETS[n][0] if n in SERIES_NETS else MCU_GPIO_NETS.get(n)
    named = pga["pads"]
    nets.update({named["VBUS"]: "+5V", named["3V3"]: "MCU_3V3", named["3V3_EN"]: None,
                 named["ADC_VREF"]: None, named["RUN"]: "MCU_RUN",
                 named["BOOTSEL"]: "MCU_BOOTSEL", named["SWCLK"]: "MCU_SWCLK",
                 named["SWDIO"]: "MCU_SWDIO", named["USB_DP"]: "USB_DP",
                 named["USB_DM"]: "USB_DM"})
    nets.update({p: "GND" for p in pga["gnd_pads"]})
    s.wire(u, X_U, Y_U, pins, nets)

    # -- the Pi 5 header ----------------------------------------------------------
    j, pins = s.place("Connector", "Raspberry_Pi_4", "J", "RPi5_GPIO_2x20", X_PI, Y_PI, FP_PI)
    refs["PI"] = j
    nets = {str(pin): PI_GPIO_NETS.get(int(gpio)) for gpio, pin in hdr["gpio_pins"].items()}
    nets.update({str(p): "+5V" for p in hdr["pins_5v"]})
    nets.update({str(p): None for p in hdr["pins_3v3"]})
    nets.update({str(p): "GND" for p in hdr["pins_gnd"]})
    assert sorted(nets, key=int) == [str(i) for i in range(1, 41)]
    s.wire(j, X_PI, Y_PI, pins, nets)

    # -- the code bus: 33 Ohm per line, and the STROBE pull-down (R30) ----------------
    refs["CODE_R"] = {}
    for n, (mcu_net, net) in CODE_SERIES.items():
        refs["CODE_R"][n] = s.two_pin("Device", "R", "R", R_CODE, X_RS0 + n * DX_RS, Y_RS,
                                      mcu_net, net, FP_R)
    refs["STROBE_PD"] = s.two_pin("Device", "R", "R", R_STROBE_PD, X_RPD, Y_RS,
                                  "STROBE", "GND", FP_R)

    # -- the lick sensor's flicker: GPIO23 -> 330 Ohm -> LICK_MOD, for the sensors sheet's J10 (R129)
    refs["LICK_MOD_R"] = s.two_pin("Device", "R", "R", SERIES_OHM[23], X_RPD + DX_RS, Y_RS,
                                   *SERIES_NETS[23], FP_R, ref="R69")

    # -- USB-C: data to the module, Rd on each CC, VBUS to nothing -------------------
    jusb, pins = s.place(SYM_USB[0], SYM_USB[1], "J", SYM_USB[2],
                         X_USB, Y_USB, FP_USB)
    refs["USB"] = jusb
    s.wire(jusb, X_USB, Y_USB, pins, {
        "A4": "VBUS_HOST", "A9": "VBUS_HOST", "B4": "VBUS_HOST", "B9": "VBUS_HOST",
        "A5": "USB_CC1", "B5": "USB_CC2",
        "A6": "USB_DP", "B6": "USB_DP", "A7": "USB_DM", "B7": "USB_DM",
        "A8": None, "B8": None,
        "A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "SH": "GND",
    })
    # USB ESD at the receptacle (R46).
    tp = {k: str(v) for k, v in PARAMS["tpd2e2u06"]["pins_drl"].items()}
    esd, pins = s.place(SYM_ESD[0], SYM_ESD[1], "U", SYM_ESD[2],
                        162.56, Y_USB, FP_ESD_USB)
    s.wire(esd, 162.56, Y_USB, pins, {tp["IO1"]: "USB_DP", tp["IO2"]: "USB_DM",
                                      tp["GND"]: "GND", tp["NC1"]: None, tp["NC2"]: None})
    refs["USB_ESD"] = esd
    # VBUS_HOST's clamp at the receptacle (ruling R75): the T08LC already on FM_5V, a 5 V line.
    refs["VBUS_TVS"] = s.two_pin("Device", "D_TVS", "D", "CDSOD323-T08LC", 175.26, Y_USB,
                                 "VBUS_HOST", "GND", FP_SOD323, ref="D14")
    refs["RD"] = [s.two_pin("Device", "R", "R", R_RD, x, Y_USB, cc, "GND", FP_R)
                  for x, cc in zip(X_CC, ("USB_CC1", "USB_CC2"))]
    # VBUS_SENSE divider (ruling R34): VBUS_HOST -> 47k -> VBUS_SENSE -> 68k -> GND, GPIO25.
    refs["VBUS_SENSE"] = [
        s.two_pin("Device", "R", "R", R_VS_TOP, X_VS[0], Y_USB, "VBUS_HOST", "VBUS_SENSE", FP_R),
        s.two_pin("Device", "R", "R", R_VS_BOT, X_VS[1], Y_USB, "VBUS_SENSE", "GND", FP_R),
    ]

    # -- BOOTSEL and RUN buttons, SWD header ---------------------------------------
    for x, net, value in ((101.6, "MCU_BOOTSEL", "BOOTSEL"), (127.0, "MCU_RUN", "RUN")):
        sw, pins = s.place("Switch", "SW_Push", "SW", value, x, Y_BTN, FP_SW)
        s.wire(sw, x, Y_BTN, pins, {"1": net, "2": "GND"})
        refs[value] = sw
    jswd, pins = s.place("Connector_Generic", "Conn_01x03", "J", "SWD", 160.02, Y_BTN, FP_SWD)
    s.wire(jswd, 160.02, Y_BTN, pins, {"1": "MCU_SWCLK", "2": "GND", "3": "MCU_SWDIO"})
    refs["SWD"] = jswd

    # RUN's pull-up and capacitor, at the module (R128)
    refs["RUN_PU"] = s.two_pin("Device", "R", "R", f'{D["run_pullup_kohm"]:g}k', 180.34, Y_BTN,
                               "MCU_3V3", "MCU_RUN", FP_R, ref="R68")
    refs["RUN_C"] = s.two_pin("Device", "C", "C", f'{D["run_cap_nf"]:g}nF X7R', 193.04, Y_BTN,
                              "MCU_RUN", "GND", FP_C, ref="C35")

    s.check_all_wired()
    note_block(s.sch, [
        "pi_mcu: PGA2350 (RP2350B) and the Raspberry Pi 5 40-pin header (plan Task 9).",
        "Code bus: MCU GPIOn -> <net>_MCU -> 33R -> <net> -> Pi GPIOn, n = 0..16 (CODE0-15, STROBE).",
        "STROBE: 10k pull-down at the Pi side of its 33R (ruling R30), so a resetting MCU cannot strobe a code.",
        "LICK_MOD (R129): GPIO23 -> 330R -> J10 pin 4 (sensors), for a lick sensor that hears only 38 kHz. The firmware leaves it an input.",
        "Pi header numbering: Raspberry Pi docs, GPIO-Pinout-Diagram-2 (datasheet-params.toml [rpi_header]).",
        "Module powered from the Pi's +5V on VB. Pi 3V3 left open; the module's 3V3 feeds RUN's 10k and WITNESS's 47k alone (R128, R134).",
        "USB: module pads straight to USB-C (27.4R series is on the module). Rd 5.1k on CC1, CC2 (Type-C Table 4-25).",
        "VBUS_HOST: receptacle and the 47k/68k VBUS_SENSE divider to GPIO25 (R34) only; never +5V, no back-feed.",
        "USB ESD (R46): TPD2E2U06 on USB_DP, USB_DM at the receptacle (1.5 pF, +-25 kV contact).",
        "VBUS ESD (R75): CDSOD323-T08LC (D14) VBUS_HOST to GND at the receptacle; VWM 8 V, 13.4 V at 1 A.",
        "PGA2350 GND pads A1 A10 B2 B9 J1 J10 from Pimoroni's pinout diagram; bench: check continuity first.",
    ], X_NOTE, Y_NOTE)
    return s, refs


def render() -> str:
    return build()[0].sch.render(paper="A2")


def self_check(rendered: str) -> None:
    labels = label_names(rendered)
    assert labels == CONTRACT_NETS | CONSUMED_NETS | LOCAL_NETS, (
        sorted(labels ^ (CONTRACT_NETS | CONSUMED_NETS | LOCAL_NETS)))


def main() -> None:
    s, refs = build()
    rendered = s.sch.render(paper="A2")
    self_check(rendered)
    out = sheet_path(NAME)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_sheet(out, rendered)
    print(f"wrote {out} ({len(rendered)} bytes); reference counters: {s.sch.ref_counters}")


if __name__ == "__main__":
    main()
