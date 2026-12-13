"""Generator for hardware/carrier/sheets/power_light.kicad_sch (plan Task 9): the carrier's
rails and the three-colour status light.

House idiom (carrier_sheet.py; wl-juicer's gen_juicer_interface.py): a global label at every
pin, no wires.

+12V. J (Phoenix MC 1,5/2-G-3,81, part-selection s11) -> VIN_12V_RAW -> F, a Bourns
MF-MSMF050/24X PTC -> VIN_12V_FUSED -> D, an MBRS140T3G Schottky in series -> +12V.
  - The fuse. Patlite's wiring diagrams put an "External Fuse 1A" in the light's supply
    (patlite_le.fuse_a). The PTC trips by 1.00 A (mf_msmf050_24x.itrip_a_23c) and holds
    0.25 A even at 85 C (ihold_a_85c), above the LE-301's 2.2 W / 12 V = 0.183 A
    (patlite_le.power_w_le301, supply_v). Vmax 24 V (vmax_v) covers 12 V and spec s10's
    24 V ceiling. Resettable, so a shorted light lead does not need a soldering iron.
  - Reverse polarity. A series Schottky blocks a reversed supply outright (40 V,
    mbrs140.vrrm_v; 1 A, if_av_a). Its cost is the drop: at most 0.6 V at 1 A
    (vf_max_v_1a_25c), less at 0.18 A, plus 0.24 V across the PTC (r1max_ohm x 0.183 A).
    The light therefore sees 11.2-11.6 V from a 12.0 V supply. Patlite's sheet gives no
    voltage tolerance for the 12 V model: UNVERIFIED (report concern).
  - <= 12 V toward the front module. Only series elements sit between the input and +12V,
    so +12V never exceeds the input; and +12V reaches only the light connector on this sheet.
    No front-module conductor carries it (part-selection s11's allocation is all <= 5 V).
  - Bulk: 10 uF 50 V X7R at the light connector [call] (design.light_12v_bulk_uf); none of
    the three datasheets asks for one.

+3V3. A Diodes AP2112K-3.3 LDO from the Pi's +5V (brief: "+3V3 comes from +5V (Pi header)
through an LDO"). part-selection.md does not say the PGA2350's own 3V3 output feeds the
carrier, so the module's regulator is left to the module (pi_mcu leaves its 3V3 pad open).
EN is tied to VIN (VEN high 1.5-6.0 V, ap2112k_3v3.ven_high_*). 1 uF X7R on VIN and on VOUT,
the datasheet's Typical Applications Circuit and Note 4 (cin_uf, cout_uf). The carrier's
+3V3 load (ADCs, buffers, comparator, oscillator, load-cell excitation 8 mA) is tens of mA
against 600 mA (iout_max_ma); dropout at 300 mA is 200 mV max (vdrop_max_mv_300ma), so a
5 V input has 1.5 V of headroom.

+5V and GND come from the Pi header on pi_mcu (Pi 5V pin is a power output there; GND too).

THE LIGHT. Patlite LE-301, steady, AC/DC 12 V (part-selection s10.1). Its black wire is the
supply +, and each colour wire is switched to - by an NPN-type output (patlite_le.wiring).
Each colour: MCU LIGHT_x -> 100 Ohm -> gate of an AO3400A, 10 kOhm gate to GND, source to
GND, drain to that colour's wire. [call] values (design.light_gate_series_ohm,
light_gate_pulldown_kohm).
  - The pull-down holds the light dark through reset and boot (RP2350 pins also reset with
    their own 36-113 kOhm pull-down, rp2350.reset_pull).
  - Gate drive: VOH >= 2.62 V at full drive current (rp2350.voh_min_v), divided by
    10k/(10k + 100) -> 2.59 V at the gate, above the 2.5 V at which RDS(on) <= 48 mOhm is
    guaranteed (ao3400a.rds_on_max_mohm_2v5, at ID 3 A, rds_on_2v5_test_id_a) and far
    above VGS(th) max 1.45 V (vgs_th_max_v). At VGS 3.3 V the margin is larger still.
  - Current: red and amber 50 mA, green 40 mA (patlite_le.signal_ma_*), against 3 A at the
    RDS(on) test point and 4.7 A continuous at 70 C (id_max_a_70c). Dissipation
    0.05^2 x 0.048 = 0.12 mW per switch. VDS 12 V against 30 V (vds_max_v).
  Light connector [call]: Phoenix MC 1,5/4-G-3,81, pin 1 +12V (black), 2 red, 3 amber
  (orange wire), 4 green.

Run: `python3 hardware/gen/gen_carrier_power_light.py`, after gen_carrier_pi_mcu.py.
"""
from __future__ import annotations

import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from carrier_sheet import Sheet, child_sch, label_names, note_block, sheet_path, write_sheet  # noqa: E402

NAME = "power_light"
SEED_FROM = ["pi_mcu"]   # generation order: pi_mcu, power_light, then Tasks 10-11
PARAMS = tomllib.load(open(Path(__file__).resolve().parents[1] / "datasheet-params.toml", "rb"))

CONTRACT_NETS = {"+12V", "+5V", "+3V3", "GND", "LIGHT_R", "LIGHT_G", "LIGHT_A"}
CONSUMED_NETS: set[str] = set()
PLUS12_PATH = ["VIN_12V_RAW", "VIN_12V_FUSED", "+12V"]
LOCAL_NETS = ({"VIN_12V_RAW", "VIN_12V_FUSED"}
              | {f"LIGHT_{c}_GATE" for c in "RGA"} | {f"LIGHT_{c}_SINK" for c in "RGA"})
LIGHT_PINS = {"COMMON": 1, "R": 2, "A": 3, "G": 4}

D = PARAMS["design"]
AP = PARAMS["ap2112k_3v3"]
QP = {k: str(v) for k, v in PARAMS["ao3400a"]["pins"].items()}

FP_R = "Resistor_SMD:R_0603_1608Metric"
FP_C1U = "Capacitor_SMD:C_0603_1608Metric"
FP_C10U = "Capacitor_SMD:C_1210_3225Metric"
FP_PTC = "Fuse:Fuse_1812_4532Metric"
FP_SMB = "Diode_SMD:D_SMB"
FP_SOT23_5 = "Package_TO_SOT_SMD:SOT-23-5"
FP_SOT23 = "Package_TO_SOT_SMD:SOT-23"
FP_J2 = "Connector_Phoenix_MC:PhoenixContact_MC_1,5_2-G-3.81_1x02_P3.81mm_Horizontal"
FP_J4 = "Connector_Phoenix_MC:PhoenixContact_MC_1,5_4-G-3.81_1x04_P3.81mm_Horizontal"

Y_12V = 50.8
Y_LDO = 114.3
Y_LIGHT = 177.8
X_NOTE, Y_NOTE = 254.0, 30.48


def build() -> tuple[Sheet, dict]:
    s = Sheet(child_sch(NAME, SEED_FROM))
    refs: dict = {}

    # -- +12V in: connector, PTC, series Schottky, bulk -------------------------------
    j, pins = s.place("Connector_Generic", "Conn_01x02", "J", "12V_IN MC1,5/2-G-3,81",
                      38.1, Y_12V, FP_J2)
    s.wire(j, 38.1, Y_12V, pins, {"1": "VIN_12V_RAW", "2": "GND"})
    refs["J12V"] = j
    refs["FUSE"] = s.two_pin("Device", "Polyfuse", "F", "MF-MSMF050/24X", 63.5, Y_12V,
                             "VIN_12V_RAW", "VIN_12V_FUSED", FP_PTC)
    d, pins = s.place("Device", "D_Schottky", "D", "MBRS140T3G", 88.9, Y_12V, FP_SMB)
    s.wire(d, 88.9, Y_12V, pins, {"2": "VIN_12V_FUSED", "1": "+12V"})   # 2 = A, 1 = K
    refs["DREV"] = d
    refs["C12V"] = s.two_pin("Device", "C", "C", f'{D["light_12v_bulk_uf"]:g}uF 50V X7R',
                             114.3, Y_12V, "+12V", "GND", FP_C10U)

    # -- +3V3 LDO off +5V ---------------------------------------------------------------
    u, pins = s.place("Regulator_Linear", "AP2112K-3.3", "U", "AP2112K-3.3TRG1",
                      76.2, Y_LDO, FP_SOT23_5)
    pp = {k: str(v) for k, v in AP["pins_sot25"].items()}
    s.wire(u, 76.2, Y_LDO, pins, {pp["VIN"]: "+5V", pp["EN"]: "+5V", pp["GND"]: "GND",
                                  pp["NC"]: None, pp["VOUT"]: "+3V3"})
    refs["LDO"] = u
    refs["LDO_CAPS"] = [
        s.two_pin("Device", "C", "C", f'{AP["cin_uf"]:g}uF X7R', 50.8, Y_LDO, "+5V", "GND",
                  FP_C1U),
        s.two_pin("Device", "C", "C", f'{AP["cout_uf"]:g}uF X7R', 101.6, Y_LDO, "+3V3", "GND",
                  FP_C1U),
    ]

    # -- the light: three low-side AO3400A ----------------------------------------------
    rs = f'{D["light_gate_series_ohm"]:g}'
    rpd = f'{D["light_gate_pulldown_kohm"]:g}k'
    refs["LIGHT_FETS"] = {}
    for i, c in enumerate("RGA"):
        x0 = 38.1 + i * 50.8
        s.two_pin("Device", "R", "R", rs, x0, Y_LIGHT, f"LIGHT_{c}", f"LIGHT_{c}_GATE", FP_R)
        s.two_pin("Device", "R", "R", rpd, x0 + 10.16, Y_LIGHT + 20.32,
                  f"LIGHT_{c}_GATE", "GND", FP_R)
        q, pins = s.place("wl-touchtrain", "AO3400A", "Q", "AO3400A", x0 + 30.48, Y_LIGHT,
                          FP_SOT23)
        s.wire(q, x0 + 30.48, Y_LIGHT, pins, {QP["G"]: f"LIGHT_{c}_GATE",
                                              QP["D"]: f"LIGHT_{c}_SINK", QP["S"]: "GND"})
        refs["LIGHT_FETS"][c] = q
    jl, pins = s.place("Connector_Generic", "Conn_01x04", "J", "LIGHT MC1,5/4-G-3,81",
                       195.58, Y_LIGHT + 40.64, FP_J4)
    s.wire(jl, 195.58, Y_LIGHT + 40.64, pins, {
        str(LIGHT_PINS["COMMON"]): "+12V", str(LIGHT_PINS["R"]): "LIGHT_R_SINK",
        str(LIGHT_PINS["A"]): "LIGHT_A_SINK", str(LIGHT_PINS["G"]): "LIGHT_G_SINK"})
    refs["JLIGHT"] = jl

    s.check_all_wired()
    note_block(s.sch, [
        "power_light (plan Task 9). Values and their sources: gen_carrier_power_light.py docstring.",
        "+12V: J -> PTC MF-MSMF050/24X (trips by 1 A, Patlite's External Fuse 1A) -> MBRS140 series Schottky -> +12V.",
        "Only series parts between the input and +12V: +12V never exceeds the input, and feeds only the light.",
        "+3V3: AP2112K-3.3 from the Pi's +5V, EN tied to VIN, 1 uF X7R in and out (DS39724 Typical Application).",
        "Light: Patlite LE-301, black wire +12V; each colour sunk by an AO3400A, 100R gate series, 10k gate pull-down.",
        "Gate: 2.62 V VOH x 10k/10.1k = 2.59 V >= 2.5 V (RDS(on) < 48 mOhm). 50 mA per colour max.",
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
