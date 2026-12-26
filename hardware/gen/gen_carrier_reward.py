"""Generator for hardware/carrier/sheets/reward.kicad_sch (plan Task 10; carrier-fibre Task 3):
the dose drive, which is now the gate of the fibre transmitter's FET, its copy to the recorder,
the witness buffer, and the barcode output.

House idiom (carrier_sheet.py; wl-xreward's gen_juicer_interface.py): a global label at every
pin, no wires. pi_mcu already labels DOSE_MCU, DOSE_OE, WITNESS and BARCODE at the MCU's pads
and RWD_CMD, WITNESS and BARCODE at the Pi's header pins; this sheet labels the same names
at its own parts, and the nets join.

THE FIBRE REVISION (rulings R77, R81; carrier-fibre spec s2.1, s2.2). wl-xreward's links are
fibre, and their parts are on the fibre sheet (gen_carrier_fibre.py): the HFBR-1414TZ
transmitter with its 43 Ohm and AO3400A, the HFBR-2412TZ witness receiver with its 680 Ohm
pull-up, and +5V_FIB. The copper they replace is gone: J6 and J7, their 100 Ohm (R31, R33), their
ESD parts (D2, D3), the witness BAT54S (D4) and R34. Each of those references is burnt where the
part used to be placed (Sheet.retire), so every later part keeps its number. Two nets cross to
the fibre sheet: DOSE_5V, the FET's gate, and WITNESS_IN, the receiver's DATA.

THE DOSE DRIVE (spec s6.5; rulings R19, R25, R35). A dose that fires while the MCU resets,
or before it is flashed, is an unrequested reward to an animal, so the drive is off by
default, and nothing the MCU's pads do while not running firmware can turn it on.
  - Buffer: TI SN74AHCT1G126 on +5V (part-selection s5; SCLS380L). OE is active high, and
    TI's own power-up rule for the 1G126 is "OE should be tied to GND through a pulldown
    resistor" (s7.1; sn74ahct1g126.oe_default). A 1G125's OE pull-up to 5 V would put 5 V on
    an MCU pin that may be unpowered (rp2350.vpin_ft_max_v_iovdd_0v = 3.63 V).
  - DOSE_OE: 10 kOhm to GND (design.dose_oe_pulldown_kohm [call]). With the MCU pad floating,
    the worst leakage into the node (RP2350 IIN 1 uA, rp2350.iin_max_ua; the buffer's II
    1 uA, sn74ahct1g126.ii_max_ua) holds it at 20 mV, against VIL max 0.8 V (vil_max_v).
    The MCU drives it at VOH >= 2.62 V (rp2350.voh_min_v), above VIH 2.0 V (vih_min_v).
  - DOSE_MCU (buffer A): 10 kOhm to GND (design.dose_in_pulldown_kohm [call]; spec s6.5:
    "the buffer input has a pull-down").
  - Output: Y -> DOSE_5V, the gate of the reward transmitter's AO3400A on the fibre sheet. The
    FET sinks the HFBR-1414TZ's cathode; its anode is fed through 43 Ohm from +5V_FIB, so the
    LED current is set there (R82), not by this buffer's VOH. Lit is a command.
  - R32, 4.7 kOhm from DOSE_5V to GND (design.fib_gate_pulldown_kohm, ruling R126; 47 kOhm in
    board revision 1, ruling R81: the old BNC-side pull-down, re-netted to the gate). With the buffer
    Hi-Z, the worst leakage into the gate, IOZ 2.5 uA (sn74ahct1g126.ioz_max_ua) plus the
    RWD_CMD tap's II 5 uA (sn74lvc1g17.ii_max_ua) plus the FET's IGSS 0.1 uA
    (ao3400a.igss_max_na), is 7.6 uA: 36 mV, under the AO3400A's VGS(th) min 0.65 V and the
    tap's VT- min 0.89 V, so the LED stays dark and the recorder sees no command. The contract
    allows <= 100 kOhm; 100 kOhm would put the gate at 0.76 V, over the threshold
    (tests/test_fibre_budget.py::test_gate_stays_off_with_the_buffer_released).
    Why 4.7 kOhm: dirt and water between the gate and the +5V beside it (U4 pins 4 and 5). A
    film of 742 kOhm brought the gate to 0.65 V at 47 kOhm; at 4.7 kOhm it takes 35 kOhm
    (hardware/spice/gate_film.cir, tests/test_spice_gate_film.py). U4 gives it 1.2 mA of the
    8 mA at which its VOH is 3.8 V.
  - Firmware (firmware/target/dose.c) drives both pins LOW, latch first, before the clocks
    run, and again after the SDK's early resets; it never enters a core power-down, whose
    pad isolation latches would hold a HIGH (part-selection s5's caveat).

RWD_CMD (plan Global Constraints: "tapped after the dose buffer, so the recorder sees the line
as driven"). DOSE_5V -> SN74LVC1G17 on +3V3 -> RWD_CMD -> Pi GPIO22. The LVC1G17 input takes
5.5 V at any VCC (sn74lvc1g17.vi_max_v), so the 5 V gate drive goes straight in and only 3.3 V
reaches the Pi (part-selection s2's rule). A disabled enable shows LOW.

THE WITNESS (spec s6.3; carrier-fibre spec s2.2; R77). The fibre sheet's HFBR-2412TZ drives
WITNESS_IN open-collector, with 680 Ohm 1 % to +3V3 there (design.fib_witness_pullup_ohm;
part-selection s17.3: <= 1.38 kOhm for our Schmitt's VT+ 2.74 V with 260 uA of leakage,
>= 419 Ohm for its 8 mA sink). Here WITNESS_IN goes into an SN74LVC1G17 (U6) on +3V3, whose
output is WITNESS, which pi_mcu fans to Pi GPIO23 and MCU GPIO19. 47 kOhm from WITNESS to
MCU_3V3, the module's own 3.3 V (design.witness_open_pullup_kohm; rulings R127, R134), makes an open
joint at U6, or a dead +3V3, read HIGH, a fault,
while both computers' own pull-downs are off (main.c input_init; deploy/recorder/config.txt). Lit reads LOW (armed and
idle); dark, unpowered or pulled reads HIGH, a fault, as wl-xreward's decoder wants. The copper
front end's analysis, which rested on wl-xreward's old opto (R34's 0.1 % part, rulings R36,
R71 and R72, witness_in.cir), is retired with it.

THE BARCODE (spec s3.2, s6.2: "keep barcode_out on a connector as insurance"; also the MCU's
"recorder alive" input, s10). Pi GPIO17 (BARCODE) -> SN74LVC1G17 on +3V3 -> BARCODE_DRV ->
100 Ohm (design.barcode_series_ohm [call]) -> BARCODE_BNC. MCU GPIO20 sits on BARCODE itself,
3.3 V to 3.3 V, as the plan's pin table has it, so pi_mcu already joins them. A 100 kOhm
pull-down (design.barcode_pulldown_kohm [call]) holds the buffer input while GPIO17 is still
an input at boot (SCES351Y s8.4.1: "verify that inputs do not ever float").
  - Why 3.3 V and not a 5 V AHCT: a lab receiver uses the house front end, 100 Ohm -> BAT54S
    to its +3V3. A 5 V drive would push (5 - 3.3 - 0.3) V / 200 Ohm ~ 7 mA into that rail.
    3.3 V cannot, and VOH >= 2.4 V at -16 mA (voh_min_v_3v_16ma) still clears a TTL VIH of
    2.0 V. [call]
  - Its level is referenced to the jack's shell (pin 2), which is our GND.

BYPASS. 100 nF X7R on each IC's VCC (SCLS380L s8.3, SCES351Y s8.3: "0.1 uF";
sn74ahct1g126.bypass_uf, sn74lvc1g17.bypass_uf).

THE JACK (ruling R76): the board carries an SMA jack, Wurth 60312002114503 on
Connector_Coaxial:SMA_Wurth_60312002114503_Vertical, and a short cable takes it to an insulated
BNC bulkhead on the back box, where people plug in. The net keeps the name of the line it
carries, BARCODE_BNC, and "BNC" below means that line's connector at the box.

ESD AT THE BNC (ruling R46; Task 12 review). The centre gets a clamp to the shell (GND), at
the connector: TI ESD321DYAR, unidirectional snapback, SOD-523 (esd321; SLVSEN8C). VRWM 3.6 V
with <= 50 nA across temperature (ileak_max_na_vrwm_temp), above the 3.35 V the +3V3 rail can
reach (AP2112K +1.5 %); its holding voltage 5.1 V (vhold_typ_v) is above anything on the line,
so a strike cannot latch it on. Clamp 6.8 V at 16 A TLP (vclamp_typ_v_16a_tlp). Behind it the
100 Ohm limits what reaches the LVC1G17's output: (6.8 - 3.6) V / 100 Ohm = 32 mA at 16 A.
  Pin numbers: ESD321 DYA 1 GND, 2 IO (esd321.pins_dya, Table 4-2). It is drawn with KiCad's
  two-pin Device:D_TVS, whose pins are numbered, not polarised; the footprint's pad 1 against
  the ESD321's GND pin is Task 13's check.

Run: `python3 hardware/gen/gen_carrier_reward.py`, after gen_carrier_pi_mcu.py and
gen_carrier_power_light.py (SEED_FROM), and before sensors, scales and fibre, which seed past it.
"""
from __future__ import annotations

import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from carrier_sheet import Sheet, child_sch, label_names, note_block, sheet_path, write_sheet  # noqa: E402

NAME = "reward"
SEED_FROM = ["pi_mcu", "power_light"]   # generation order: pi_mcu, power_light, reward, ...
PARAMS = tomllib.load(open(Path(__file__).resolve().parents[1] / "datasheet-params.toml", "rb"))

# WITNESS_IN: U6's input here, the fibre sheet's receiver DATA and pull-up there (R77).
CONTRACT_NETS = {"DOSE_MCU", "DOSE_OE", "DOSE_5V", "RWD_CMD", "WITNESS", "BARCODE", "WITNESS_IN"}
CONSUMED_NETS = {"+5V", "+3V3", "GND", "MCU_3V3"}
LOCAL_NETS = {"BARCODE_DRV", "BARCODE_BNC"}

D = PARAMS["design"]
AHCT = {k: str(v) for k, v in PARAMS["sn74ahct1g126"]["pins_dbv"].items()}
LVC = {k: str(v) for k, v in PARAMS["sn74lvc1g17"]["pins_dbv"].items()}


def ohm(v: float) -> str:
    """Value spelling: 100 -> '100', 10000 -> '10k'."""
    return f"{v / 1e3:g}k" if v >= 1e3 else f"{v:g}"


R_DOSE_IN_PD = ohm(D["dose_in_pulldown_kohm"] * 1e3)
R_DOSE_OE_PD = ohm(D["dose_oe_pulldown_kohm"] * 1e3)
R_DOSE_GATE_PD = ohm(D["fib_gate_pulldown_kohm"] * 1e3)       # R32 (R126)
R_BAR_SER = ohm(D["barcode_series_ohm"])
R_BAR_PD = ohm(D["barcode_pulldown_kohm"] * 1e3)
C_BYPASS = f'{PARAMS["sn74lvc1g17"]["bypass_uf"] * 1e3:g}nF X7R'
assert PARAMS["sn74ahct1g126"]["bypass_uf"] == PARAMS["sn74lvc1g17"]["bypass_uf"]

FP_R = "Resistor_SMD:R_0603_1608Metric"
FP_C = "Capacitor_SMD:C_0603_1608Metric"
FP_SOT23_5 = "Package_TO_SOT_SMD:SOT-23-5"     # TI DBV
FP_SMA = "Connector_Coaxial:SMA_Wurth_60312002114503_Vertical"   # ruling R76
FP_SOD523 = "Diode_SMD:D_SOD-523"              # TI ESD321DYAR (DYA)
ESD321 = {k: str(v) for k, v in PARAMS["esd321"]["pins_dya"].items()}

Y_DOSE, Y_RWD, Y_WIT, Y_BAR = 63.5, 127.0, 190.5, 254.0
X_NOTE, Y_NOTE = 228.6, 30.48


def logic(s: Sheet, sym: str, value: str, x: float, y: float, pins_map: dict[str, str],
          nets: dict[str, str | None], cap_xy: tuple[float, float]) -> tuple[str, str]:
    """One single-gate IC and its bypass capacitor between its VCC net and GND."""
    u, pins = s.place("74xGxx", sym, "U", value, x, y, FP_SOT23_5)
    s.wire(u, x, y, pins, {pins_map[k]: n for k, n in nets.items()})
    c = s.two_pin("Device", "C", "C", C_BYPASS, *cap_xy, nets["VCC"], "GND", FP_C)
    return u, c


def jack(s: Sheet, label: str, x: float, y: float, centre: str) -> str:
    j, pins = s.place("Connector", "Conn_Coaxial", "J", f"{label} SMA Wurth 60312002114503",
                      x, y, FP_SMA)
    s.wire(j, x, y, pins, {"1": centre, "2": "GND"})   # 2 = shell: our DGND
    return j


def esd321(s: Sheet, x: float, y: float, line: str) -> str:
    """TI ESD321DYAR from `line` to GND, pins as the DYA package numbers them."""
    ref, pins = s.place("Device", "D_TVS", "D", "ESD321DYAR", x, y, FP_SOD523)
    s.wire(ref, x, y, pins, {ESD321["IO"]: line, ESD321["GND"]: "GND"})
    return ref


def build() -> tuple[Sheet, dict]:
    s = Sheet(child_sch(NAME, SEED_FROM))
    refs: dict = {"BYPASS": {}}

    # -- the dose drive: pulls, buffer, 100 Ohm, BNC-side pull-down, BNC ----------------
    refs["DOSE_IN_PD"] = s.two_pin("Device", "R", "R", R_DOSE_IN_PD, 40.64, Y_DOSE + 25.4,
                                   "DOSE_MCU", "GND", FP_R)
    refs["DOSE_OE_PD"] = s.two_pin("Device", "R", "R", R_DOSE_OE_PD, 53.34, Y_DOSE + 25.4,
                                   "DOSE_OE", "GND", FP_R)
    refs["DOSE_BUF"], refs["BYPASS"]["DOSE_BUF"] = logic(
        s, "74AHCT1G126", "SN74AHCT1G126DBVR", 88.9, Y_DOSE, AHCT,
        {"OE": "DOSE_OE", "A": "DOSE_MCU", "Y": "DOSE_5V", "VCC": "+5V", "GND": "GND"},
        (66.04, Y_DOSE - 25.4))
    s.retire("R31")                 # was the 100 Ohm to J6 (R77: J6 is now fibre's transmitter)
    refs["DOSE_GATE_PD"] = s.two_pin("Device", "R", "R", R_DOSE_GATE_PD, 132.08, Y_DOSE + 25.4,
                                     "DOSE_5V", "GND", FP_R)                  # R32, R126
    s.retire("J6")                  # was the dose jack
    s.retire("D2")                  # was its CDSOD323-T08LC (R46)

    # -- RWD_CMD: the tap after the buffer -------------------------------------------
    refs["RWD_BUF"], refs["BYPASS"]["RWD_BUF"] = logic(
        s, "74LVC1G17", "SN74LVC1G17DBVR", 88.9, Y_RWD, LVC,
        {"NC": None, "A": "DOSE_5V", "Y": "RWD_CMD", "VCC": "+3V3", "GND": "GND"},
        (66.04, Y_RWD - 25.4))

    # -- the witness front end ---------------------------------------------------------
    # WITNESS_IN's receiver and its 680 Ohm pull-up are on the fibre sheet (R77); the copper
    # front end's references are burnt where they were placed, so U6 and after keep theirs.
    s.retire("J7")                  # was the witness jack
    s.retire("D3")                  # was its ESD321 (R46)
    s.retire("R33")                 # was the 100 Ohm
    s.retire("D4")                  # was the BAT54S
    s.retire("R34")                 # was the 10k 0.1 % pull-up (R71)
    refs["WITNESS_BUF"], refs["BYPASS"]["WITNESS_BUF"] = logic(
        s, "74LVC1G17", "SN74LVC1G17DBVR", 139.7, Y_WIT, LVC,
        {"NC": None, "A": "WITNESS_IN", "Y": "WITNESS", "VCC": "+3V3", "GND": "GND"},
        (119.38, Y_WIT + 25.4))

    refs["WITNESS_PU"] = s.two_pin("Device", "R", "R", ohm(D["witness_open_pullup_kohm"] * 1e3),
                                   165.1, Y_WIT + 25.4, "MCU_3V3", "WITNESS", FP_R, ref="R71")   # R127, R134

    # -- the barcode output ------------------------------------------------------------
    refs["BARCODE_PD"] = s.two_pin("Device", "R", "R", R_BAR_PD, 40.64, Y_BAR + 25.4,
                                   "BARCODE", "GND", FP_R)
    refs["BARCODE_BUF"], refs["BYPASS"]["BARCODE_BUF"] = logic(
        s, "74LVC1G17", "SN74LVC1G17DBVR", 76.2, Y_BAR, LVC,
        {"NC": None, "A": "BARCODE", "Y": "BARCODE_DRV", "VCC": "+3V3", "GND": "GND"},
        (55.88, Y_BAR - 25.4))
    refs["BARCODE_SER"] = s.two_pin("Device", "R", "R", R_BAR_SER, 106.68, Y_BAR,
                                    "BARCODE_DRV", "BARCODE_BNC", FP_R)
    refs["BARCODE_BNC"] = jack(s, "BARCODE OUT", 132.08, Y_BAR, "BARCODE_BNC")
    refs["BARCODE_ESD"] = esd321(s, 132.08, Y_BAR + 25.4, "BARCODE_BNC")         # R46

    s.check_all_wired()
    note_block(s.sch, [
        "reward (plan Task 10; carrier-fibre Task 3). Values and their sources: gen_carrier_reward.py docstring.",
        "Fibre (R77): the transmitter, its FET and the witness receiver are on the fibre sheet. J6, J7, R31, R33, R34, D2-D4 retired.",
        "Dose: DOSE_MCU (10k down) -> SN74AHCT1G126 A; DOSE_OE (10k down: OE active high, R19) -> OE; +5V.",
        "Dose: Y = DOSE_5V -> the AO3400A gate on the fibre sheet, R32 4.7k down (R126: moisture). Buffer released: gate <= 36 mV, LED dark.",
        "RWD_CMD: DOSE_5V -> SN74LVC1G17 (+3V3, 5 V-tolerant input) -> Pi GPIO22. A disabled enable reads LOW.",
        "Witness: HFBR-2412TZ DATA (fibre sheet, 680R 1 % to +3V3) = WITNESS_IN -> SN74LVC1G17 -> WITNESS (Pi GPIO23, MCU GPIO19).",
        "WITNESS: 47k to the module's MCU_3V3 (R127, R134), so an open U6 output or a dead +3V3 reads HIGH, a fault. Both computers keep their own pulls off.",
        "Barcode: Pi GPIO17 (BARCODE, 100k down; MCU GPIO20 on it) -> SN74LVC1G17 (+3V3) -> 100R -> BNC.",
        "Jack (R76): SMA, Wurth 60312002114503; a short cable takes it to a BNC on the box. 100 nF on every IC.",
        "ESD at the BNC (R46): ESD321 (VRWM 3.6 V, <= 50 nA). The barcode level is referenced to the jack's shell, our GND.",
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
