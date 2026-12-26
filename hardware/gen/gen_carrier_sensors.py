"""Generator for hardware/carrier/sheets/sensors.kicad_sch (plan Task 11): the photodiode chain
to PD_COMP, the lick front end to LICK, the isolated camera exposure input to CAM_FRAME, and the
front module's two connectors.

House idiom (carrier_sheet.py): a global label at every pin, no wires. pi_mcu already labels
PD_COMP, LICK and CAM_FRAME at Pi GPIO20, GPIO24 and GPIO27; this sheet labels the same names at
its own parts, and the nets join. Every value is read from hardware/datasheet-params.toml; the
key is named beside it here. part-selection s8, s9, s11 and s16 hold the reasoning.

THE FRONT MODULE'S TWO CABLES (spec s5.2, part-selection s11, s16; rulings R41, R44). The
photodiode has its own cable (R44); the lick module keeps the M12. Nothing exceeds +5V; no +12V.
  - The lick module: the front module's Phoenix 1556854 is an M12 panel feed-through with
    solder cups, wired to the board; the board carries an 8-pole MC 1,5/8-G-3,81 header
    [call], pin n to M12 pin n. The cable between the units is Phoenix 1407285 class (M12
    A-coded, 8 cores, shielded; [phoenix_1407285]). Pins (design.front_module_pins [call]):
    3 FM_5V (lick emitter and receiver), 5 LICK_RAW (the receiver's open collector), 7 GND,
    8 GND (a second ground core), 4 LICK_MOD (ruling R129: a 38 kHz square wave from MCU GPIO23
    through 330 Ohm, for a lick sensor that the camera's infrared lamp cannot blind), 1, 2 and 6
    spare, unconnected (1 and 2 carried PD_K and PD_BIAS until R44). LICK_MOD has 100 kOhm to GND
    here (design.lick_mod_pulldown_kohm), so it is LOW until firmware drives it.
  - The photodiode: its own Belden 8761 (one 22 AWG pair, foil shield 100 %, drain;
    [belden_8761]) through a Neutrik NC3FD-LX-BAG XLR 3-pole panel receptacle
    ([neutrik_nc3fd_lx_bag]), wired by a short 8761 pigtail to a 3-pole MC 1,5/3-G-3,81
    header [call], pin n to XLR pin n. Pins (design.pd_pins [call]): 1 GND (the drain:
    the shield is bonded to carrier GND here and left open at the front module), 2 PD_K
    (cathode), 3 PD_BIAS (anode). The receptacle's optional pin-1-to-shell link is not
    fitted. The cable's plug into that receptacle is a Neutrik NC3MXX, its shell not linked
    to pin 1 (procurement-check.md s4; review.md K7; part-selection s16.4).
  - FM_5V (R41): +5V -> Bourns MF-MSMF014 PTC (1812) -> FM_5V. The front module draws about
    40 mA (design.fm_5v_load_ma: the emitter's 20 mA, adafruit_breakbeam.emitter_ma_5v, plus
    the receiver, ASSUMED 20 mA; the photodiode draws nothing from +5V). It holds 0.12 A at
    40 C (mf_msmf014.ihold_a_40c; >= 2 x 40 mA) and trips by 0.34 A (itrip_a_23c), under
    the M12's 2 A (phoenix_1556854.rated_a_40c). R1max 6.5 Ohm: 0.26 V at 40 mA.

THE PHOTODIODE CHAIN (part-selection s8; the dynamics in hardware/spice/pd_comp.cir and
tests/test_spice_pd.py).
  - BPW34 on the front module (Vishay 81521), at zero bias: anode on PD_BIAS, cathode on PD_K.
  - TIA: TI OPA376AIDBVR on +3V3 (SBOS406G; opa376.pins_dbv: 1 OUT, 2 V-, 3 +IN, 4 -IN, 5 V+).
    -IN = PD_INN, +IN = PD_BIAS, OUT = PD_TIA. PD_K (the connector, its ESD321) reaches -IN
    through 1 kOhm (design.pd_k_series_ohm; ruling R49): with the ESD321 clamping a strike at
    6.8-9 V, it holds the current into -IN to <= 8.7 mA, under the 10 mA absolute maximum
    (opa376.iin_abs_max_ma, SBOS406G s6.1); without it the -IN diode, conducting from about
    V+ + 0.5 V, below the ESD321's VBRF 4.5 V min, took the strike. Rf 200 kOhm
    (design.pd_rf_kohm) parallel Cf 22 pF C0G (design.pd_cf_pf; ruling R44), both from PD_TIA
    to PD_INN: the smallest E12 value above two floors. The loop's: the OPA376 drives Cf in
    series with PD_INN's capacitance, and through the 1 kOhm PD_K's (CD 70 pF, 150 pF/m of 8761
    over the 2.3 m run, the receptacle's 4 pF, the ESD321), through its 150 Ohm open-loop
    output impedance (opa376.ro_ohm_typ); 4.7 pF gives 45 deg (hardware/spice/pd_loop.cir).
    The lick residual's: what couples LICK_RAW into PD_K across the two cables, connectors and
    board, 1 pF ASSUMED (design.pd_lick_residual_pf), moves PD_TIA by at most 3.3 V x 1 pF / Cf,
    which must leave 0.1 V of the 0.275 V to the band: 18.9 pF. At 22 pF the loop has 121 deg
    at 2.3 m and 119 deg at 25 m of 8761 (design.pd_cable_len_max_m). Rf Cf = 4.4 us, and the
    1 kOhm with PD_K's capacitance adds a pole of 0.42 us at 2.3 m (3.8 us at 25 m): both
    PD_COMP edges come 4.3-5.7 us after the light at 2.3 m, about 11.6 us at 25 m, the same
    each way (test_spice_pd.py).
    100 nF bypass (opa376.bypass_uf, s10.1).
  - PD_BIAS [call]: +3V3 -> 7.5 kOhm -> PD_BIAS -> 1 kOhm -> GND, 1 uF to GND
    (design.pd_bias_top_kohm, pd_bias_bottom_kohm, pd_bias_cap_uf). 0.388 V. A white brighter
    than Rf can take saturates the TIA; the excess photocurrent then forward-biases the
    diode, which holds -IN at about PD_BIAS - 0.35 V (bpw34.vo_mv_1mw), inside the OPA376's
    (V-) - 0.1 V input range (opa376.vcm_below_vminus_v). Grounding the anode instead would
    put -IN at -0.35 V, outside it, where SBOS406G says nothing about phase reversal.
  - Comparator: TI TLV3201AIDBVR on +3V3 (SBOS561C; tlv3201.pins_dbv), non-inverting with
    external hysteresis (s8.1.2.2, Figure 8-5): R1 10 kOhm PD_TIA -> IN+ (design.pd_hys_in_kohm),
    R2 220 kOhm OUT -> IN+ (design.pd_hys_fb_kohm). Band at the TIA output
    VCC R1/R2 = 150 mV (Eq. 6), against its 3 mV offset. OUT = PD_COMP -> Pi GPIO20, push-pull,
    driven directly (part-selection s8.3). 100 nF bypass (tlv3201.bypass_uf, s8.4.1).
  - Threshold on IN-: +3V3 -> 8.2 kOhm -> 10 kOhm trimmer -> 3.3 kOhm -> GND, wiper = PD_VTH,
    100 nF to GND (design.pd_vth_top_kohm, pd_vth_pot_kohm, pd_vth_bottom_kohm,
    pd_vth_cap_nf; all [call]). Wiper 0.51-2.04 V nominal. Commissioning: set
    VTH = ((V_dark + V_white)/2 + 150 mV/2) / (1 + R1/R2), from the TIA levels measured on
    the bench. The trimmer is Bourns 3314J class, 10 kOhm: NO TRIMMER DATASHEET WAS OPENED
    (its tolerance, +-20 %, is ASSUMED in tests/test_spice_pd.py).
  - THE PHOTOCURRENT IS AN ASSUMPTION: full white at the patch is 2-50 uA
    (design.pd_iph_white_min_ua, pd_iph_white_max_ua). No screen luminance was opened.

THE LICK FRONT END (part-selection s9.1, spec s6.3). Adafruit 2168's receiver is an open
collector: 10 kOhm to +3V3 on the carrier (adafruit_breakbeam.pullup_suggested_kohm) on
LICK_RAW, 1 kOhm (design.lick_series_ohm; ruling R52, was 100 Ohm) to LICK_IN, BAT54S-7-F (pin 1
anode to GND, pin 2 cathode to +3V3, pin 3 common on LICK_IN; bat54s.pins_sot23_bat54s),
SN74LVC1G17 on +3V3 -> LICK -> Pi GPIO24. The 5 V supply never reaches the signal. The 1 kOhm
into LICK_IN's 27.5 pF (the buffer's CI 4.5 pF typical, the BAT54S's two diodes at 10 pF max
each, 3 pF of trace ASSUMED) is a 28 ns time constant, against a beam break of milliseconds and
the 10 kOhm pull-up's own rise into the M12 cable; the buffer's and the clamp's leakage
(<= 7 uA) drop 7 mV across it. A strike that the T08LC clamps at 13.4 V (1 A) puts at most
(13.4 - 3.6) V / 1 kOhm = 10 mA into the BAT54S.

THE CAMERA EXPOSURE INPUT (rulings R22, R26; part-selection s9.2). Isolated and driven from
the camera side. A 2-pole Phoenix MSTBA 2,5/2-G-5,08 (Task 13, review K6: 5.08 mm, so the
12 V input's 3.81 mm MC plug cannot be pushed onto it) carries only CAM_IN_P (the LED's anode
side) and CAM_IN_N (its cathode). LED side: R_s 1.0 kOhm 1 %, 2512, >= 1 W (design.cam_in_rs_ohm;
0.53 W at 24 V) CAM_IN_P -> CAM_LED_A; R_sh 4.7 kOhm across the LED (design.cam_in_rsh_ohm);
D_r a single BAT54 antiparallel to it (anode on CAM_IN_N, cathode on CAM_LED_A). TLP291 rank GB
(Toshiba 2014-09-22; tlp291.pins: 1 anode, 2 cathode, 3 emitter, 4 collector) on Toshiba's
SO4 (11-3C1, 4.55 x 2.6 mm; Package_SO:SOIC-4_4.55x2.6mm_P1.27mm). Carrier side: emitter to
GND, collector CAM_C pulled to +3V3 by 22 kOhm (design.cam_in_pullup_kohm), SN74LVC1G17
(the Schmitt buffer s9.2 calls for) -> CAM_FRAME -> Pi GPIO27. An active camera output pulls
CAM_FRAME LOW. Constant-current drive is not used: s9.2 opened no CCR datasheet.
  - D_r: Diodes BAT54-7-F, SOT23, pin 1 anode, pin 3 cathode, pin 2 not connected
    (bat54s.pins_sot23_bat54, DS11005 p.1). KiCad's Diode library has no single-BAT54 SOT-23
    symbol; Diode:BAT54W has the same pin numbering (1 A, 2 NC, 3 K) and is drawn here with
    the SOT-23 footprint.

ESD AT THE CONNECTORS (ruling R46; Task 12 review). Every conductor that leaves the carrier
gets a clamp at its connector:
  - PD_K, PD_BIAS (XLR, J "PHOTODIODE"): TI ESD321DYAR to GND (esd321; SLVSEN8C): 0.9 pF
    typical, 1.1 pF max (cline_*), <= 50 nA at 3.6 V across temperature
    (ileak_max_na_vrwm_temp). PD_K feeds the TIA's summing node through 1 kOhm (R49): the
    clamp's leakage, drawn from it, is read as photocurrent, so it moves PD_TIA by at most
    50 nA x 200 kOhm = 10 mV
    (against the 150 mV band and the 0.275 V room at the weakest white; commissioning sets
    VTH from levels that already contain the leakage at that temperature, so only its drift
    counts). Its 1.1 pF joins PD_K's ~420 pF, behind the 1 kOhm (pd_loop.cir). On
    PD_BIAS (882 Ohm Thevenin, 1 uF) the same 50 nA is 44 uV.
  - LICK_RAW (M12 pin 5), LICK_MOD (pin 4) and FM_5V (M12 pin 3): Bourns CDSOD323-T08LC (VWM 8 V,
    cdsod323_t08lc), the part on the dose BNC. LICK_RAW's was an ESD321 until ruling R51: the
    two share the M12 cable, and a short between them would hold an ESD321 (VBRF 4.5 V min)
    in breakdown from FM_5V through the polyfuse, up to ~0.7 W in a SOD-523. The T08LC does
    not conduct at 5 V. 5 V on LICK_RAW is otherwise tolerated: the 10 kOhm pull-up passes
    0.2 mA back into +3V3; the 1 kOhm (ruling R52) and the BAT54S hold LICK_IN at most 0.40 V
    above +3V3 (bat54s.vf_max_mv_10ma: 2 mA lies between the 1 mA and 10 mA rows, so the 10 mA
    row bounds it), passing <= 2.0 mA (FM_5V taken at 5.25 V, the rail at
    3.25 V, the diode drop at 0); the SN74LVC1G17 takes 5.5 V at its input at any VCC
    (sn74lvc1g17.vi_max_v). So the short back-feeds <= 2.2 mA into +3V3, which the AP2112K
    cannot sink; at 100 Ohm it was ~20 mA.
  - THE CAMERA (J "CAMERA EXPOSURE IN"): Bourns CDSOD323-T24LC (cdsod323_t24lc), bidirectional,
    VWM 24 V, VBR >= 26.7 V, ACROSS the pair (CAM_IN_P to CAM_IN_N), so the input stays
    floating and the isolation test still holds. It takes a differential strike: behind it
    the 1 kOhm, the BAT54 and the LED see the clamp (43 V at 1 A, vc_max_v_1a), 42 mA into
    the 1 kOhm. A common-mode strike, the whole input against carrier GND, it does not take:
    that stands on the TLP291's barrier, BVS 3750 Vrms (tlp291), about 5.3 kV peak, below an
    8 kV contact discharge. Recorded in hardware/carrier/review.md (J11). Since Task 13 the
    common-mode strike fires two PCB spark gaps, SG1/SG2 at J11, 0.2 mm to GND (ruling R50;
    copper only, so not on this sheet: gen_carrier_pcb.py, floorplan.md s5).
  ESD321 pins: DYA 1 GND, 2 IO (esd321.pins_dya). Every clamp is drawn with KiCad's two-pin
  Device:D_TVS (numbered, not polarised); pad 1 against the ESD321's GND is Task 13's check.

BYPASS. 100 nF X7R on every IC's VCC (sn74lvc1g17.bypass_uf, SCES351Y s8.3; opa376.bypass_uf;
tlv3201.bypass_uf).

Run: `python3 hardware/gen/gen_carrier_sensors.py`, after gen_carrier_pi_mcu.py,
gen_carrier_power_light.py and gen_carrier_reward.py (SEED_FROM).
"""
from __future__ import annotations

import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from carrier_sheet import Sheet, child_sch, label_names, note_block, sheet_path, write_sheet  # noqa: E402

NAME = "sensors"
SEED_FROM = ["pi_mcu", "power_light", "reward"]   # generation order: ..., reward, sensors, scales
PARAMS = tomllib.load(open(Path(__file__).resolve().parents[1] / "datasheet-params.toml", "rb"))

CONTRACT_NETS = {"PD_COMP", "LICK", "CAM_FRAME"}
CONSUMED_NETS = {"+5V", "+3V3", "GND", "LICK_MOD"}
LOCAL_NETS = {"FM_5V", "PD_K", "PD_INN", "PD_BIAS", "PD_TIA", "PD_HYS", "PD_VTH", "PD_VTH_TOP", "PD_VTH_BOT",
              "LICK_RAW", "LICK_IN", "CAM_IN_P", "CAM_IN_N", "CAM_LED_A", "CAM_C"}

D = PARAMS["design"]
LVC = {k: str(v) for k, v in PARAMS["sn74lvc1g17"]["pins_dbv"].items()}
OPA = {k: str(v) for k, v in PARAMS["opa376"]["pins_dbv"].items()}
CMP = {k: str(v) for k, v in PARAMS["tlv3201"]["pins_dbv"].items()}
TLP = {k: str(v) for k, v in PARAMS["tlp291"]["pins"].items()}
B54 = {k: str(v) for k, v in PARAMS["bat54s"]["pins_sot23_bat54"].items()}
B54S = {k: str(v) for k, v in PARAMS["bat54s"]["pins_sot23_bat54s"].items()}
FM = {k: str(v) for k, v in D["front_module_pins"].items()}
PDJ = {k: str(v) for k, v in D["pd_pins"].items()}


def ohm(v: float) -> str:
    """Value spelling: 100 -> '100', 10000 -> '10k', 7500 -> '7.5k'."""
    return f"{v / 1e3:g}k" if v >= 1e3 else f"{v:g}"


def farad(f: float, dielectric: str) -> str:
    """1e-7 -> '100nF X7R', 3.3e-11 -> '33pF C0G', 1e-6 -> '1uF X7R'."""
    for unit, scale in (("uF", 1e-6), ("nF", 1e-9), ("pF", 1e-12)):
        if f >= scale * 0.999:
            return f"{round(f / scale, 6):g}{unit} {dielectric}"
    raise ValueError(f)


assert PARAMS["opa376"]["bypass_uf"] == PARAMS["tlv3201"]["bypass_uf"] \
    == PARAMS["sn74lvc1g17"]["bypass_uf"]
C_BYPASS = farad(PARAMS["sn74lvc1g17"]["bypass_uf"] * 1e-6, "X7R")

FP_R = "Resistor_SMD:R_0603_1608Metric"
FP_R2512 = "Resistor_SMD:R_2512_6332Metric"
FP_C = "Capacitor_SMD:C_0603_1608Metric"
FP_SOT23_5 = "Package_TO_SOT_SMD:SOT-23-5"     # TI DBV
FP_SOT23 = "Package_TO_SOT_SMD:SOT-23"         # BAT54S-7-F, BAT54-7-F
FP_SO4 = "Package_SO:SOIC-4_4.55x2.6mm_P1.27mm"   # TLP291, Toshiba 11-3C1
FP_TRIM = "Potentiometer_SMD:Potentiometer_Bourns_3314J_Vertical"
FP_FRONT = "Connector_Phoenix_MC:PhoenixContact_MC_1,5_8-G-3.81_1x08_P3.81mm_Horizontal"
FP_PD = "Connector_Phoenix_MC:PhoenixContact_MC_1,5_3-G-3.81_1x03_P3.81mm_Horizontal"
FP_PTC = "Fuse:Fuse_1812_4532Metric"           # Bourns MF-MSMF, 1812
# Task 13 (review K6): 5.08 mm MSTBA, so the 3.81 mm 12 V plug cannot mate it (phoenix-1757019.pdf)
FP_CAM = "Connector_Phoenix_MSTB:PhoenixContact_MSTBA_2,5_2-G-5,08_1x02_P5.08mm_Horizontal"
FP_SOD323 = "Diode_SMD:D_SOD-323"              # Bourns CDSOD323-T08LC, -T24LC
FP_TP = "TestPoint:TestPoint_Pad_D1.5mm"
FP_SOD523 = "Diode_SMD:D_SOD-523"              # TI ESD321DYAR (DYA)
ESD321 = {k: str(v) for k, v in PARAMS["esd321"]["pins_dya"].items()}

Y_PD, Y_LICK, Y_CAM = 76.2, 190.5, 292.1
X_NOTE, Y_NOTE = 342.9, 30.48


def bypass(s: Sheet, x: float, y: float, rail: str) -> str:
    return s.two_pin("Device", "C", "C", C_BYPASS, x, y, rail, "GND", FP_C)


def esd321(s: Sheet, x: float, y: float, line: str) -> str:
    """TI ESD321DYAR from `line` to GND, pins as the DYA package numbers them (R46)."""
    ref, pins = s.place("Device", "D_TVS", "D", "ESD321DYAR", x, y, FP_SOD523)
    s.wire(ref, x, y, pins, {ESD321["IO"]: line, ESD321["GND"]: "GND"})
    return ref


def lvc1g17(s: Sheet, x: float, y: float, a: str, yout: str,
            cap_xy: tuple[float, float]) -> tuple[str, str]:
    u, pins = s.place("74xGxx", "74LVC1G17", "U", "SN74LVC1G17DBVR", x, y, FP_SOT23_5)
    s.wire(u, x, y, pins, {LVC["NC"]: None, LVC["A"]: a, LVC["Y"]: yout,
                           LVC["VCC"]: "+3V3", LVC["GND"]: "GND"})
    return u, bypass(s, *cap_xy, "+3V3")


def build() -> tuple[Sheet, dict]:
    s = Sheet(child_sch(NAME, SEED_FROM))
    refs: dict = {"BYPASS": {}}

    # -- the front module's two connectors ----------------------------------------------
    x, y = 30.48, Y_PD - 35.56
    j, pins = s.place("Connector_Generic", "Conn_01x03", "J", "PHOTODIODE (to NC3FD-LX-BAG)",
                      x, y, FP_PD)
    s.wire(j, x, y, pins, {PDJ["SHIELD"]: "GND", PDJ["PD_K"]: "PD_K", PDJ["PD_A"]: "PD_BIAS"})
    refs["PD_J"] = j
    x, y = 30.48, Y_PD
    j, pins = s.place("Connector_Generic", "Conn_01x08", "J", "FRONT MODULE (to 1556854)",
                      x, y, FP_FRONT)
    nets = {FM["LICK_5V"]: "FM_5V", FM["LICK_GND"]: "GND", FM["GUARD_GND"]: "GND",
            FM["LICK_OUT"]: "LICK_RAW", FM["LICK_MOD"]: "LICK_MOD"}
    s.wire(j, x, y, pins, {n: nets.get(n) for n in pins})   # 1, 2, 6: no-connect
    refs["FRONT"] = j
    # ESD at the two connectors (R46).
    refs["PD_K_ESD"] = esd321(s, 60.96, 27.94, "PD_K")
    refs["PD_BIAS_ESD"] = esd321(s, 60.96, 43.18, "PD_BIAS")
    refs["LICK_TVS"] = s.two_pin("Device", "D_TVS", "D", "CDSOD323-T08LC", 60.96, 63.5,
                                 "LICK_RAW", "GND", FP_SOD323)                 # R51
    refs["FM_5V_TVS"] = s.two_pin("Device", "D_TVS", "D", "CDSOD323-T08LC", 60.96, 91.44,
                                  "FM_5V", "GND", FP_SOD323)
    refs["FM_FUSE"] = s.two_pin("Device", "Polyfuse", "F", "MF-MSMF014", 45.72, Y_PD + 38.1,
                                "+5V", "FM_5V", FP_PTC)

    # -- PD_BIAS ------------------------------------------------------------------------
    refs["PD_BIAS_TOP"] = s.two_pin("Device", "R", "R", ohm(D["pd_bias_top_kohm"] * 1e3),
                                    63.5, Y_PD + 38.1, "+3V3", "PD_BIAS", FP_R)
    refs["PD_BIAS_BOT"] = s.two_pin("Device", "R", "R", ohm(D["pd_bias_bottom_kohm"] * 1e3),
                                    76.2, Y_PD + 38.1, "PD_BIAS", "GND", FP_R)
    refs["PD_BIAS_C"] = s.two_pin("Device", "C", "C", farad(D["pd_bias_cap_uf"] * 1e-6, "X7R"),
                                  88.9, Y_PD + 38.1, "PD_BIAS", "GND", FP_C)

    # -- the TIA ------------------------------------------------------------------------
    x, y = 114.3, Y_PD
    u, pins = s.place("Amplifier_Operational", "OPA376xxDBV", "U", "OPA376AIDBVR", x, y,
                      FP_SOT23_5)
    s.wire(u, x, y, pins, {OPA["INN"]: "PD_INN", OPA["INP"]: "PD_BIAS", OPA["OUT"]: "PD_TIA",
                           OPA["VPLUS"]: "+3V3", OPA["VMINUS"]: "GND"})
    refs["TIA"] = u
    t, pins = s.place("Connector", "TestPoint", "TP", "PD_TIA", 139.7, Y_PD - 15.24, FP_TP, ref="TP5")
    s.wire(t, 139.7, Y_PD - 15.24, pins, {"1": "PD_TIA"})      # bench test pad (R130)
    refs["TP_PD_TIA"] = t
    refs["BYPASS"]["TIA"] = bypass(s, 101.6, Y_PD + 38.1, "+3V3")
    refs["PD_RF"] = s.two_pin("Device", "R", "R", ohm(D["pd_rf_kohm"] * 1e3),
                              101.6, Y_PD - 30.48, "PD_TIA", "PD_INN", FP_R)
    refs["PD_CF"] = s.two_pin("Device", "C", "C", farad(D["pd_cf_pf"] * 1e-12, "C0G 1%"),
                              127.0, Y_PD - 30.48, "PD_TIA", "PD_INN", FP_C)
    # R49: PD_K -> 1 kOhm -> IN-. Placed after Rf and Cf so their refdes do not move.
    refs["PD_RS"] = s.two_pin("Device", "R", "R", ohm(D["pd_k_series_ohm"]),
                              88.9, Y_PD - 30.48, "PD_K", "PD_INN", FP_R)

    # -- the comparator, its hysteresis, the threshold ------------------------------------
    refs["PD_HYS_IN"] = s.two_pin("Device", "R", "R", ohm(D["pd_hys_in_kohm"] * 1e3),
                                  152.4, Y_PD - 30.48, "PD_TIA", "PD_HYS", FP_R)
    refs["PD_HYS_FB"] = s.two_pin("Device", "R", "R", ohm(D["pd_hys_fb_kohm"] * 1e3),
                                  165.1, Y_PD - 30.48, "PD_COMP", "PD_HYS", FP_R)
    x, y = 190.5, Y_PD
    u, pins = s.place("wl-xarcade", "TLV3201", "U", "TLV3201AIDBVR", x, y, FP_SOT23_5)
    s.wire(u, x, y, pins, {CMP["INP"]: "PD_HYS", CMP["INN"]: "PD_VTH", CMP["OUT"]: "PD_COMP",
                           CMP["VCC"]: "+3V3", CMP["GND"]: "GND"})
    refs["CMP"] = u
    refs["BYPASS"]["CMP"] = bypass(s, 215.9, Y_PD - 30.48, "+3V3")
    refs["VTH_TOP"] = s.two_pin("Device", "R", "R", ohm(D["pd_vth_top_kohm"] * 1e3),
                                152.4, Y_PD + 38.1, "+3V3", "PD_VTH_TOP", FP_R)
    x, y = 165.1, Y_PD + 58.42
    p, pins = s.place("Device", "R_Potentiometer_Trim", "RV",
                      ohm(D["pd_vth_pot_kohm"] * 1e3), x, y, FP_TRIM)
    s.wire(p, x, y, pins, {"1": "PD_VTH_TOP", "2": "PD_VTH", "3": "PD_VTH_BOT"})
    refs["VTH_POT"] = p
    refs["VTH_BOT"] = s.two_pin("Device", "R", "R", ohm(D["pd_vth_bottom_kohm"] * 1e3),
                                152.4, Y_PD + 78.74, "PD_VTH_BOT", "GND", FP_R)
    refs["VTH_C"] = s.two_pin("Device", "C", "C", farad(D["pd_vth_cap_nf"] * 1e-9, "X7R"),
                              190.5, Y_PD + 58.42, "PD_VTH", "GND", FP_C)

    # -- the lick front end ---------------------------------------------------------------
    refs["LICK_PU"] = s.two_pin("Device", "R", "R",
                                ohm(PARAMS["adafruit_breakbeam"]["pullup_suggested_kohm"] * 1e3),
                                63.5, Y_LICK - 25.4, "+3V3", "LICK_RAW", FP_R)
    refs["LICK_SER"] = s.two_pin("Device", "R", "R", ohm(D["lick_series_ohm"]),
                                 76.2, Y_LICK, "LICK_RAW", "LICK_IN", FP_R)
    x, y = 101.6, Y_LICK + 20.32
    d, pins = s.place("Diode", "BAT54S", "D", "BAT54S-7-F", x, y, FP_SOT23)
    s.wire(d, x, y, pins, {B54S["A"]: "GND", B54S["K"]: "+3V3", B54S["COM"]: "LICK_IN"})
    refs["LICK_CLAMP"] = d
    refs["LICK_BUF"], refs["BYPASS"]["LICK_BUF"] = lvc1g17(
        s, 139.7, Y_LICK, "LICK_IN", "LICK", (119.38, Y_LICK + 25.4))

    # -- LICK_MOD: dark by itself, clamped at J10 (R129; the T08LC for R51's reason) -----------
    refs["LICK_MOD_PD"] = s.two_pin("Device", "R", "R", ohm(D["lick_mod_pulldown_kohm"] * 1e3),
                                    45.72, Y_LICK - 25.4, "LICK_MOD", "GND", FP_R, ref="R70")
    refs["LICK_MOD_TVS"] = s.two_pin("Device", "D_TVS", "D", "CDSOD323-T08LC", 30.48, Y_LICK - 25.4,
                                     "LICK_MOD", "GND", FP_SOD323, ref="D15")

    # -- the camera exposure input --------------------------------------------------------
    x, y = 30.48, Y_CAM
    j, pins = s.place("Connector_Generic", "Conn_01x02", "J", "CAMERA EXPOSURE IN (LED only)",
                      x, y, FP_CAM)
    s.wire(j, x, y, pins, {"1": "CAM_IN_P", "2": "CAM_IN_N"})
    refs["CAM_J"] = j
    refs["CAM_TVS"] = s.two_pin("Device", "D_TVS", "D", "CDSOD323-T24LC", 45.72, 309.88,
                                "CAM_IN_P", "CAM_IN_N", FP_SOD323)      # R46: across, floating
    refs["CAM_RS"] = s.two_pin("Device", "R", "R", ohm(D["cam_in_rs_ohm"]) + " 1% 1W",
                               55.88, Y_CAM - 12.7, "CAM_IN_P", "CAM_LED_A", FP_R2512)
    refs["CAM_RSH"] = s.two_pin("Device", "R", "R", ohm(D["cam_in_rsh_ohm"]),
                                76.2, Y_CAM + 12.7, "CAM_LED_A", "CAM_IN_N", FP_R)
    x, y = 96.52, Y_CAM + 12.7
    d, pins = s.place("Diode", "BAT54W", "D", "BAT54-7-F", x, y, FP_SOT23)
    s.wire(d, x, y, pins, {B54["A"]: "CAM_IN_N", B54["K"]: "CAM_LED_A", B54["NC"]: None})
    refs["CAM_DR"] = d
    x, y = 127.0, Y_CAM
    u, pins = s.place("Isolator", "TLP291", "U", "TLP291(GB-TP,SE", x, y, FP_SO4)
    s.wire(u, x, y, pins, {TLP["ANODE"]: "CAM_LED_A", TLP["CATHODE"]: "CAM_IN_N",
                           TLP["EMITTER"]: "GND", TLP["COLLECTOR"]: "CAM_C"})
    refs["CAM_OPTO"] = u
    refs["CAM_PU"] = s.two_pin("Device", "R", "R", ohm(D["cam_in_pullup_kohm"] * 1e3),
                               157.48, Y_CAM - 25.4, "+3V3", "CAM_C", FP_R)
    refs["CAM_BUF"], refs["BYPASS"]["CAM_BUF"] = lvc1g17(
        s, 190.5, Y_CAM, "CAM_C", "CAM_FRAME", (170.18, Y_CAM + 25.4))

    s.check_all_wired()
    note_block(s.sch, [
        "sensors (plan Task 11). Values and their sources: gen_carrier_sensors.py docstring; part-selection s8, s9, s16.",
        "Front module J (8-pole MC 1,5 = M12 pins): 3 FM_5V, 4 LICK_MOD, 5 LICK_RAW, 7 GND, 8 GND; 1, 2, 6 spare (R44: no photodiode here).",
        "Photodiode J (3-pole MC 1,5 = XLR pins, NC3FD-LX-BAG, Belden 8761): 1 GND (drain; shield bonded here only), 2 PD_K, 3 PD_BIAS.",
        "FM_5V: +5V through MF-MSMF014 (hold 0.12 A at 40 C, trip 0.34 A) for a ~40 mA front module (R41). Nothing above +5V.",
        "Photodiode: BPW34 (front module) at zero bias, anode on PD_BIAS (0.388 V), cathode on the OPA376's -IN.",
        "TIA: Rf 200k || Cf 22p C0G (R44), PD_K -> 1k -> IN- (R49, IN- <= 10 mA behind the ESD321): 121 deg at 2.3 m, 119 deg at 25 m.",
        "Rf Cf = 4.4 us + 1k x C(PD_K) 0.42 us: PD_COMP follows the light by 4.3-5.7 us (11.6 us at 25 m), the same both edges.",
        "Saturated, the diode holds -IN at ~PD_BIAS - 0.35 V, inside the OPA376's input range.",
        "Comparator: TLV3201, R1 10k from PD_TIA, R2 220k from OUT: 150 mV band (SBOS561C Eq. 6). PD_COMP -> Pi GPIO20.",
        "Threshold: 8.2k + 10k trimmer + 3.3k, wiper on IN-. Set VTH = ((Vdark+Vwhite)/2 + 75 mV) / (1 + 10/220).",
        "Photocurrent at full white ASSUMED 2-50 uA (no screen luminance opened). hardware/spice/pd_comp.cir: one edge each way.",
        "Lick: LICK_RAW 10k to +3V3 -> 1k (R52) -> BAT54S -> SN74LVC1G17 -> LICK (Pi GPIO24). 5 V never on the signal.",
        "LICK_MOD (R129): MCU GPIO23 through 330R (pi_mcu), 100k down and a T08LC here -> J10 pin 4. Dark until firmware drives it.",
        "Camera (R22, R26): isolated, driven from the camera side, 2.9-24 V. 1k 2512 + 4.7k shunt + BAT54 reverse -> TLP291 GB.",
        "Camera, carrier side: phototransistor to GND, 22k to +3V3 -> SN74LVC1G17 -> CAM_FRAME (Pi GPIO27). Active = LOW.",
        "D_r is a BAT54-7-F (SOT-23: 1 A, 2 NC, 3 K) drawn with KiCad's BAT54W symbol (same numbering).",
        "Layout (Task 13): LED-side copper (CAM_IN_P, CAM_IN_N, CAM_LED_A) kept clear of GND.",
        "Layout (Task 13, R44): PD_K short and guarded; unshielded PD_K and LICK_RAW runs <= 5 cm, >= 10 mm apart, over GND.",
        "ESD (R46, R51): ESD321 on PD_K, PD_BIAS (<= 50 nA: <= 10 mV on PD_TIA); T08LC on LICK_RAW, FM_5V; T24LC across CAM_IN_P/N.",
        "Camera: the T24LC takes differential strikes; common mode fires spark gaps SG1/SG2 at J11 (R50, PCB copper only).",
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
