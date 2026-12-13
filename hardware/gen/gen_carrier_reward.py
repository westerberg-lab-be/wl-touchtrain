"""Generator for hardware/carrier/sheets/reward.kicad_sch (plan Task 10): the dose drive to
wl-juicer, its copy to the recorder, the witness front end, and the barcode output.

House idiom (carrier_sheet.py; wl-juicer's gen_juicer_interface.py): a global label at every
pin, no wires. pi_mcu already labels DOSE_MCU, DOSE_OE, WITNESS and BARCODE at the MCU's pads
and RWD_CMD, WITNESS and BARCODE at the Pi's header pins; this sheet labels the same names
at its own parts, and the nets join.

EVERY LEVEL IS REFERENCED TO THE BNC SHELL, WHICH IS OUR DGND. Each BNC's shell (pin 2) is on
GND. wl-juicer returns both of its loops to its own BNC shells (Step 9f; read at
wl-juicer-build a7c1132, its spec s4.1 and s2.3), so through the braid each loop closes on our GND.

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
  - Output: Y -> DOSE_5V -> 100 Ohm (design.dose_series_ohm; spec s6.5, wl-juicer s2.1) ->
    DOSE_BNC -> the dose BNC's centre pin.
  - A weak pull-down at the BNC side: 47 kOhm (design.dose_bnc_pulldown_kohm [call]). With
    the buffer Hi-Z and wl-juicer unplugged it holds the line, and the RWD_CMD tap, LOW
    against the worst leakage sourced in (IOZ 2.5 uA, sn74ahct1g126.ioz_max_ua, plus the
    tap's II 5 uA, sn74lvc1g17.ii_max_ua): 7.5 uA x 47k = 0.35 V, under the tap's VT- min
    0.89 V (sn74lvc1g17.vt_neg_min_v_3v). It costs the LED about 2 uA: 0.682 mA, not 0.684,
    in the nominal-VF case (dose_out.cir). 100 kOhm would leave the tap 0.14 V of margin; 47 kOhm leaves 0.54 V.
  - The LED current this drives at wl-juicer (dose_out.cir, tests/test_spice_reward.py),
    all at the buffer's guaranteed VOH 3.8 V (s5.5, IOH -8 mA, VCC 4.5 V, -40 to 125 C;
    sn74ahct1g126.voh_min_v_vcc4v5_ioh8ma). The requirement is wl-juicer s12's "switches at
    <= 0.5 mA" (a7c1132). Bounded worst case (ruling R37): 0.613 mA, 23 % over it, with
    the LED at TLP291 VF max 1.4 V plus the 10 C cold corner (tlp291.vf_max_v_10ma,
    tlp291.vf_dvdt_mv_c_06ma), 1 % resistors (design.dose_r_tol_pct) and the 47k's draw.
    Nominal VF (wl-juicer s4.1 arithmetic, VF 1.2 V): 0.682 mA (R25's 0.68 mA). About
    1.02 mA at 5 V. VCC >= 4.5 V at the buffer (design.dose_vcc_min_v, the VOH row's
    VCC). R65: the header's +5V is the CM5 IO Board's 5 V net, the CM5's own input, and the
    CM5 datasheet s3.1 requires it: "The 5 V rail should rise monotonically to at least
    4.75 V and remain above this level during operation." That leaves 0.25 V for the J8/J1
    contacts and the carrier's trace; measured on the bench (docs/bench-day.md step 13).
    With DOSE_OE released: under 1 nA.
  - Firmware (firmware/target/dose.c) drives both pins LOW, latch first, before the clocks
    run, and again after the SDK's early resets; it never enters a core power-down, whose
    pad isolation latches would hold a HIGH (part-selection s5's caveat).

RWD_CMD (plan Global Constraints: "tapped after the dose buffer, so the recorder sees the line
as driven"). DOSE_5V -> SN74LVC1G17 on +3V3 -> RWD_CMD -> Pi GPIO22. The LVC1G17 input takes
5.5 V at any VCC (sn74lvc1g17.vi_max_v), so the 5 V line goes straight in and only 3.3 V
reaches the Pi (part-selection s2's rule). A disabled enable shows LOW.

THE WITNESS (spec s6.3; rulings R21, R35, R36). Witness BNC -> 100 Ohm
(design.witness_series_ohm) -> WITNESS_IN: BAT54S-7-F (Diodes DS11005, SOT23 series pair:
pin 1 anode to GND, pin 2 cathode to +3V3, pin 3 common on the node), 10 kOhm to +3V3
(design.witness_pullup_kohm), SN74LVC1G17 input. Its output is WITNESS, which pi_mcu fans to
Pi GPIO23 and MCU GPIO19. Unplugged, the pull-up reads HIGH: a fault, as wl-juicer's decoder
wants. The fitted pull-up (10 kOhm 1 %, design.witness_pullup_tol_pct) must clear max(our
derived floor, wl-juicer's floor) (ruling R38(a)). wl-juicer's floor is a requirement, 10 kOhm
nominal with +-1 % allowed, so >= 9.90 kOhm actual (its spec s2.3, rulings R-L65 and R-L71,
a7c1132; 4.7 kOhm under R-L64). Our derived floor, from its sink at the x0.25 ageing design
case (design.witness_k_age, R38(b)) and 66 C in tests/test_spice_reward.py, is ~8.2 kOhm (set
by keeping U9 in saturation); wl-juicer's is the larger, so it binds, and 10 kOhm 1 % meets
it. (At x0.5 ours would be ~4.0 kOhm, reported only.) LOW at our pin at x0.25 (witness_in.cir): 0.365 V at
25 C, 0.425 V at 66 C, against VT- min 0.89 V. Released HIGH at 66 C: 2.99 V against VT+
max 2.74 V with the leakages interpolated to 66 C; on the unscaled 85 C rows it would be
2.35 V (part-selection s15.4).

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

BYPASS. 100 nF X7R on each IC's VCC (SCLS380L s8.3, SCES351Y s8.3: "0.1 uF";
sn74ahct1g126.bypass_uf, sn74lvc1g17.bypass_uf).

JACKS (ruling R76): the board carries SMA jacks, Wurth 60312002114503 on
Connector_Coaxial:SMA_Wurth_60312002114503_Vertical, and a short cable takes each to an insulated
BNC bulkhead on the back box, where people plug in. The nets keep the name of the line they
carry, *_BNC, and "BNC" below means that line's connector at the box.

ESD AT EACH BNC (ruling R46; Task 12 review). wl-juicer's own TVS at its end (R35) protects
its board, not ours, and nothing at all while the cable is unplugged. Each centre gets a clamp
to the shell (GND), at the connector:
  - DOSE_BNC (0-5 V): Bourns CDSOD323-T08LC, bidirectional, VWM 8 V (cdsod323_t08lc.vwm_v),
    the part already on the ch1 BNC (R42). >= 2.75 V above the 5.25 V the buffer can reach.
    Leakage <= 2 uA at 8 V (id_max_ua_vwm), drawn from the line: it costs the LED nothing
    measurable (dose_out.cir; tests/test_spice_reward.py), and it helps the OE-released LOW.
  - WITNESS_BNC, BARCODE_BNC (0-3.3 V): TI ESD321DYAR, unidirectional snapback, SOD-523
    (esd321; SLVSEN8C). VRWM 3.6 V with <= 50 nA across temperature (ileak_max_na_vrwm_temp),
    above the 3.35 V the +3V3 rail can reach (AP2112K +1.5 %); its holding voltage 5.1 V
    (vhold_typ_v) is above anything on the line, so a strike cannot latch it on. Clamp 6.8 V
    at 16 A TLP (vclamp_typ_v_16a_tlp). Behind it the 100 Ohm limits what reaches the
    BAT54S (witness) or the LVC1G17's output (barcode): (6.8 - 3.6) V / 100 Ohm = 32 mA at
    16 A, inside the BAT54S's 300 mA IFRM (bat54s.ifrm_ma). Its <= 50 nA costs the witness
    pull-up 0.5 mV (witness_in.cir).
  Pin numbers: ESD321 DYA 1 GND, 2 IO (esd321.pins_dya, Table 4-2). Both are drawn with
  KiCad's two-pin Device:D_TVS, whose pins are numbered, not polarised; the footprint's
  pad 1 against the ESD321's GND pin is Task 13's check.

Run: `python3 hardware/gen/gen_carrier_reward.py`, after gen_carrier_pi_mcu.py and
gen_carrier_power_light.py (SEED_FROM).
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

CONTRACT_NETS = {"DOSE_MCU", "DOSE_OE", "DOSE_5V", "RWD_CMD", "WITNESS", "BARCODE"}
CONSUMED_NETS = {"+5V", "+3V3", "GND"}
LOCAL_NETS = {"DOSE_BNC", "WITNESS_BNC", "WITNESS_IN", "BARCODE_DRV", "BARCODE_BNC"}

D = PARAMS["design"]
AHCT = {k: str(v) for k, v in PARAMS["sn74ahct1g126"]["pins_dbv"].items()}
LVC = {k: str(v) for k, v in PARAMS["sn74lvc1g17"]["pins_dbv"].items()}


def ohm(v: float) -> str:
    """Value spelling: 100 -> '100', 10000 -> '10k'."""
    return f"{v / 1e3:g}k" if v >= 1e3 else f"{v:g}"


R_DOSE_SER = ohm(D["dose_series_ohm"])
R_DOSE_IN_PD = ohm(D["dose_in_pulldown_kohm"] * 1e3)
R_DOSE_OE_PD = ohm(D["dose_oe_pulldown_kohm"] * 1e3)
R_DOSE_BNC_PD = ohm(D["dose_bnc_pulldown_kohm"] * 1e3)
R_WIT_SER = ohm(D["witness_series_ohm"])
# Ruling R71: R34 is 0.1 %, and its Value says so ("10k 0.1%"), so it has its own BOM line.
R_WIT_PU = f'{ohm(D["witness_pullup_kohm"] * 1e3)} {D["witness_pullup_tol_pct"]:g}%'
R_BAR_SER = ohm(D["barcode_series_ohm"])
R_BAR_PD = ohm(D["barcode_pulldown_kohm"] * 1e3)
C_BYPASS = f'{PARAMS["sn74lvc1g17"]["bypass_uf"] * 1e3:g}nF X7R'
assert PARAMS["sn74ahct1g126"]["bypass_uf"] == PARAMS["sn74lvc1g17"]["bypass_uf"]

FP_R = "Resistor_SMD:R_0603_1608Metric"
FP_C = "Capacitor_SMD:C_0603_1608Metric"
FP_SOT23_5 = "Package_TO_SOT_SMD:SOT-23-5"     # TI DBV
FP_SOT23 = "Package_TO_SOT_SMD:SOT-23"         # BAT54S-7-F
FP_SMA = "Connector_Coaxial:SMA_Wurth_60312002114503_Vertical"   # ruling R76
FP_SOD323 = "Diode_SMD:D_SOD-323"              # Bourns CDSOD323-T08LC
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
    refs["DOSE_SER"] = s.two_pin("Device", "R", "R", R_DOSE_SER, 116.84, Y_DOSE,
                                 "DOSE_5V", "DOSE_BNC", FP_R)
    refs["DOSE_BNC_PD"] = s.two_pin("Device", "R", "R", R_DOSE_BNC_PD, 132.08, Y_DOSE + 25.4,
                                    "DOSE_BNC", "GND", FP_R)
    refs["DOSE_BNC"] = jack(s, "DOSE OUT", 160.02, Y_DOSE, "DOSE_BNC")
    refs["DOSE_TVS"] = s.two_pin("Device", "D_TVS", "D", "CDSOD323-T08LC", 160.02,
                                 Y_DOSE + 25.4, "DOSE_BNC", "GND", FP_SOD323)   # R46

    # -- RWD_CMD: the tap after the buffer -------------------------------------------
    refs["RWD_BUF"], refs["BYPASS"]["RWD_BUF"] = logic(
        s, "74LVC1G17", "SN74LVC1G17DBVR", 88.9, Y_RWD, LVC,
        {"NC": None, "A": "DOSE_5V", "Y": "RWD_CMD", "VCC": "+3V3", "GND": "GND"},
        (66.04, Y_RWD - 25.4))

    # -- the witness front end ---------------------------------------------------------
    refs["WITNESS_BNC"] = jack(s, "WITNESS IN", 33.02, Y_WIT, "WITNESS_BNC")
    refs["WITNESS_ESD"] = esd321(s, 33.02, Y_WIT + 25.4, "WITNESS_BNC")           # R46
    refs["WITNESS_SER"] = s.two_pin("Device", "R", "R", R_WIT_SER, 53.34, Y_WIT,
                                    "WITNESS_BNC", "WITNESS_IN", FP_R)
    d, pins = s.place("Diode", "BAT54S", "D", "BAT54S-7-F", 78.74, Y_WIT + 17.78, FP_SOT23)
    s.wire(d, 78.74, Y_WIT + 17.78, pins, {"1": "GND", "2": "+3V3", "3": "WITNESS_IN"})
    refs["WITNESS_CLAMP"] = d
    refs["WITNESS_PU"] = s.two_pin("Device", "R", "R", R_WIT_PU, 101.6, Y_WIT - 17.78,
                                   "+3V3", "WITNESS_IN", FP_R)
    refs["WITNESS_BUF"], refs["BYPASS"]["WITNESS_BUF"] = logic(
        s, "74LVC1G17", "SN74LVC1G17DBVR", 139.7, Y_WIT, LVC,
        {"NC": None, "A": "WITNESS_IN", "Y": "WITNESS", "VCC": "+3V3", "GND": "GND"},
        (119.38, Y_WIT + 25.4))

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
        "reward (plan Task 10). Values and their sources: gen_carrier_reward.py docstring.",
        "Every level is referenced to the BNC shell, which is our GND (wl-juicer returns each loop to its own shell).",
        "Dose: DOSE_MCU (10k down) -> SN74AHCT1G126 A; DOSE_OE (10k down: OE active high, R19) -> OE; +5V.",
        "Dose: Y = DOSE_5V -> 100R -> BNC, 47k down at the BNC side. OE released: LED < 1 nA. On: >= 0.61 mA bounded (R37).",
        "RWD_CMD: DOSE_5V -> SN74LVC1G17 (+3V3, 5 V-tolerant input) -> Pi GPIO22. A disabled enable reads LOW.",
        "Witness: BNC -> 100R -> BAT54S (GND, +3V3) + 10k to +3V3 -> SN74LVC1G17 -> WITNESS (Pi GPIO23, MCU GPIO19).",
        "Witness: 10k 0.1 % fitted >= max(ours 8.2k at x0.25 ageing, wl-juicer 10k nom. +-1 %) (R38, R-L71, R71). LOW 0.43 V at 66 C.",
        "Barcode: Pi GPIO17 (BARCODE, 100k down; MCU GPIO20 on it) -> SN74LVC1G17 (+3V3) -> 100R -> BNC.",
        "Jacks (R76): SMA, Wurth 60312002114503; a short cable takes each to a BNC on the box. 100 nF on every IC.",
        "ESD at each BNC (R46): dose CDSOD323-T08LC (VWM 8 V); witness, barcode ESD321 (VRWM 3.6 V, <= 50 nA).",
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
