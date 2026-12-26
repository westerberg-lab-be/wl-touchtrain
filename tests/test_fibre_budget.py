"""The carrier's fibre links, budgeted from datasheet-params.toml alone (rulings R77, R79, R81, R82).

Every number is computed from the TOML. The contract is wl-xreward's docs/fiber-interface-draft.md at
9e935a2 (s2.1 transmitter, s2.2 receiver and pull-up rule); part-selection s17 carries the prose. The
status pull-up and the stop light are in test_stop_budget.py (R124, R125).
"""
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D = P["design"]
TX, RX, REG, RES = P["hfbr_1414tz"], P["hfbr_2412tz"], P["tps7b8150"], P["rc2512"]
FET = P["ao3400a"]
LDO3 = P["ap2112k_3v3"]

R_LED = D["fib_led_ohm"]
R_TOL = D["fib_led_r_tol_pct"] / 100
V_FIB = D["fib_supply_v"]
V_TOL = REG["vout_tol_pct"] / 100
RDS_ON = FET["rds_on_max_mohm_2v5"] / 1e3        # the gate sees >= 3.8 V; the 2.5 V row bounds it

I_LED_MIN_MA = (V_FIB * (1 - V_TOL) - TX["vf_max_v"]) / (R_LED * (1 + R_TOL) + RDS_ON) * 1e3
I_LED_MAX_MA = (V_FIB * (1 + V_TOL) - TX["vf_min_v"]) / (R_LED * (1 - R_TOL)) * 1e3

V33_LOW = 3.3 * (1 - LDO3["vout_tol_pct"] / 100)
V33_HIGH = 3.3 * (1 + LDO3["vout_tol_pct"] / 100)
GUARD_V = D["witness_low_guard_v"]
R_MIN_LIT = lambda v: v / (RX["iol_ma"] / 1e3)    # a lit fibre must reach VOL at 8 mA

# The load on +5V_FIB: the LED lit continuously, the witness and status receivers lit.
LOAD_MA = I_LED_MAX_MA + 2 * RX["icc_max_ma"]


def test_led_current_meets_the_contracts_60_ma_at_the_low_corner():
    assert I_LED_MIN_MA >= TX["if_launch_ma"]


def test_led_current_stays_under_the_abs_max_at_the_high_corner():
    assert I_LED_MAX_MA <= TX["if_dc_max_ma"]
    assert I_LED_MAX_MA <= 89.0      # the contract's figure (s2.1, 5 V +-5 %)


def test_led_resistor_runs_under_half_its_rating_lit_continuously():
    p_w = (I_LED_MAX_MA / 1e3) ** 2 * R_LED * (1 + R_TOL)
    assert p_w <= 0.5 * RES["power_w"]


def test_witness_pullup_meets_the_contract_rule_with_our_leakage():
    # R <= (V_pu,min - V_IH - guard) / (IOH + Ioff of the LVC1G17); R >= V_pu,max / 8 mA
    lvc = P["sn74lvc1g17"]
    r_max = (V33_LOW - lvc["vt_pos_max_v_4v5"] - GUARD_V) / ((RX["ioh_max_ua"] + lvc["ioff_max_ua"]) * 1e-6)
    r_min = R_MIN_LIT(V33_HIGH)
    r = D["fib_witness_pullup_ohm"]
    assert 418 < r_min < 420 and 1380 <= r_max < 1390     # 419 ohm and 1.38 kOhm
    assert r_min <= r * 0.99 and r * 1.01 <= r_max


def test_gate_stays_off_with_the_buffer_released():
    # IOZ (AHCT, Hi-Z) + II (LVC1G17 tap) + IGSS, into the gate pull-down
    v = (P["sn74ahct1g126"]["ioz_max_ua"] + P["sn74lvc1g17"]["ii_max_ua"]
         + FET["igss_max_na"] / 1e3) * 1e-6 * D["fib_gate_pulldown_kohm"] * 1e3
    assert v <= FET["vgs_th_min_v"] - 0.25
    assert v <= P["sn74lvc1g17"]["vt_neg_min_v_3v"] - GUARD_V      # the tap still reads LOW
    assert v <= P["sn74lvc1g17"]["vt_neg_min_v_3v"] - 0.5
    assert v <= 0.04                                               # R126: 36 mV, 0.36 V before
    # and the spec's first figure, 100 kOhm, would not have: R81
    v100 = v * 100.0 / D["fib_gate_pulldown_kohm"]
    assert v100 > FET["vgs_th_min_v"]


def test_the_dose_buffer_still_lifts_the_gate():
    """R126: R32 draws 1.17 mA of U4 at 5.5 V. VOH is given at 8 mA (3.8 V), so the gate keeps more
    than the 2.5 V at which the FET's resistance is specified, and the tap (U5) reads HIGH."""
    ahct = P["sn74ahct1g126"]
    i_ma = 5.5 / D["fib_gate_pulldown_kohm"] / 0.99
    assert i_ma < 8.0 / 6
    assert ahct["voh_min_v_vcc4v5_ioh8ma"] >= 2.5 + 1.0
    assert ahct["voh_min_v_vcc4v5_ioh8ma"] > P["sn74lvc1g17"]["vt_pos_max_v_4v5"] + 1.0


MCU33_LOW = 3.3 * (1 - D["mcu_3v3_tol_pct"] / 100)
MCU33_HIGH = 3.3 * (1 + D["mcu_3v3_tol_pct"] / 100)
R_WITNESS = D["witness_open_pullup_kohm"] * 1e3


def witness_with_u6_gone(leak_ua: float, pulldown_kohm: float | None) -> float:
    """WITNESS on its pull-up to the module's own 3.3 V alone."""
    r = R_WITNESS * 1.01
    v = MCU33_LOW - leak_ua * 1e-6 * r
    return v if pulldown_kohm is None else MCU33_HIGH * pulldown_kohm * 1e3 / (pulldown_kohm * 1e3 + R_WITNESS)


def test_a_witness_buffer_that_let_go_reads_high_a_fault():
    """R127: with U6's output open (a cracked joint) WITNESS used to float at the last level it had,
    which can be LOW, "armed and idle". The pull-up makes it HIGH, dark, a fault, at both computers
    (VIH 2.0 V at the RP2350, Table 1683, and at the CM5's RP1)."""
    mcu = P["rp2350"]
    v = witness_with_u6_gone(mcu["iin_max_ua"], None)
    assert v >= mcu["vih_min_v"] + 1.0                             # 3.15 V
    # what the CM5's pad and the board may leak besides before HIGH is lost: more than 10 uA
    assert (v - mcu["vih_min_v"]) / D["witness_open_pullup_kohm"] * 1e3 > 20
    # It holds only while both computers' own pull-downs are off. With either on it reads LOW or
    # nothing defined:
    assert witness_with_u6_gone(0, mcu["pulldown_min_kohm"]) < mcu["vih_min_v"]
    assert witness_with_u6_gone(0, P["rpi_header"]["rp1_pull_min_kohm"]) < mcu["vih_min_v"]


def test_a_dead_3v3_rail_reads_not_ready():
    """R134. +3V3 shorted to GND, or open and drained by its loads: U6 has no supply, and all it can do is
    leak its Ioff. The pull-up is the module's, so WITNESS reads HIGH. On +3V3 it would have read LOW."""
    lvc, mcu = P["sn74lvc1g17"], P["rp2350"]
    leak = lvc["ioff_max_ua"] + mcu["iin_max_ua"]
    v = witness_with_u6_gone(leak, None)
    assert v >= mcu["vih_min_v"] + 0.5                             # 2.68 V
    # 100 kOhm, R127's value, would leave under 0.1 V for the CM5's own leak
    assert MCU33_LOW - leak * 1e-6 * 101e3 < mcu["vih_min_v"] + 0.1


def test_the_witness_pull_up_harms_no_pin_with_one_side_unpowered():
    """R134: 47 kOhm joins the module's supply to a net of the recorder's, and passes 74 uA at most. The
    module's pins stand 3.63 V without their supply; the pull-up never brings more than 3.4."""
    assert MCU33_HIGH / (R_WITNESS * 0.99) <= 75e-6
    assert MCU33_HIGH < P["rp2350"]["vpin_ft_max_v_iovdd_0v"]
    assert V33_HIGH < P["rp2350"]["vpin_ft_max_v_iovdd_0v"]        # module dead, U6 drives its pin
    # the other way: +3V3 through U6 into a dead module's rail lifts nothing but microamperes
    assert V33_HIGH / (R_WITNESS * 0.99) <= 75e-6


def test_u6_still_drives_witness_low_against_the_pull_up():
    i_ua = MCU33_HIGH / (D["witness_open_pullup_kohm"] * 0.99) * 1e3
    lvc = P["sn74lvc1g17"]
    assert i_ua < 100 and lvc["vol_max_v_100ua"] == 0.1            # 73 uA: VOL <= 0.1 V
    assert lvc["vol_max_v_100ua"] <= P["rp2350"]["vil_max_v"] - 0.5


def test_regulator_junction_stays_in_its_operating_range_lit_continuously():
    pd_w = (D["v12_in_max_v"] - V_FIB * (1 - V_TOL)) * LOAD_MA / 1e3
    assert D["fib_thermal_ambient_max_c"] + pd_w * REG["theta_ja_c_w"] <= REG["tj_max_op_c"]
    assert LOAD_MA <= REG["iout_max_ma"]
    assert REG["vin_max_v"] >= P["mf_msmf050_24x"]["vmax_v"]       # a 24 V supply must not kill it
    assert D["v12_in_max_v"] - V_FIB * (1 + V_TOL) >= REG["vdropout_max_mv_150ma"] / 1e3


def test_the_thermal_ambient_is_a_conservative_bound_not_a_kiosk_figure():
    # 66 C is wl-xreward's box interior limit, above this carrier's own R38(c) 40 C
    assert D["fib_thermal_ambient_max_c"] == P["wl_juicer"]["interior_max_c"]
    assert D["fib_thermal_ambient_max_c"] >= D["carrier_ambient_max_c"]


def test_receiver_supply_stays_inside_its_characterised_range():
    # contract s2.2: the pull-up rule holds only with VCC inside 4.75-5.25 V
    assert RX["vcc_min_v"] <= V_FIB * (1 - V_TOL)
    assert V_FIB * (1 + V_TOL) <= RX["vcc_max_v"]


def test_regulator_output_capacitor_is_in_its_stable_range():
    assert REG["cout_uf_min"] <= REG["cout_uf"] <= REG["cout_uf_max"]
    assert D["fib_tx_bulk_uf"] >= REG["cout_uf_min"]     # the 10 uF at the LED resistor counts, effectively


def test_the_input_ptc_holds_the_light_and_the_fibre_load_at_66_c():
    ptc = P["mf_msmf050_24x"]
    a60, a85 = ptc["ihold_a_60c"], ptc["ihold_a_85c"]
    ihold_66c = a60 + (a85 - a60) * (D["fib_thermal_ambient_max_c"] - 60.0) / 25.0
    light_a = P["patlite_le"]["power_w_le301"] / P["patlite_le"]["supply_v"]     # 0.183 A
    assert light_a == pytest.approx(0.183, abs=1e-3)
    assert light_a + LOAD_MA / 1e3 <= ihold_66c


def test_the_part_sections_are_complete():
    for key in ("hfbr_1414tz", "hfbr_2412tz", "cp2105", "sn74lvc1g97", "tps7b8150", "rc2512", "ck_472706201"):
        s = P[key]
        for field in ("document", "retrieved", "url", "sha256", "feeds"):
            assert s.get(field), f"[{key}] has no {field}"
        assert len(s["sha256"]) == 64
    assert P["cp2105"]["pins_qfn24"]["RXD_SCI"] == 20 and len(P["cp2105"]["pins_qfn24"]) == 25
    assert REG["pins_drv"]["OUT"] == 6
