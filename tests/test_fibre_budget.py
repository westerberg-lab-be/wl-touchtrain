"""The carrier's fibre links, budgeted from datasheet-params.toml alone (rulings R77, R79, R81, R82).

Every number is computed from the TOML. The contract is wl-xreward's docs/fiber-interface-draft.md at
9e935a2 (s2.1 transmitter, s2.2 receiver and pull-up rule); part-selection s17 carries the prose.
"""
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D = P["design"]
TX, RX, MCP, REG, RES = P["hfbr_1414tz"], P["hfbr_2412tz"], P["mcp2221a"], P["tps7b8150"], P["rc2512"]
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


def test_status_pullup_meets_the_rule_at_urx():
    # VDD and the pull-up share +3V3: R <= (V - 0.8 V - guard) / (IOH + iil_max)
    r_max = (V33_LOW * (1 - MCP["vih_urx_frac_vdd"]) - GUARD_V) / (
        (RX["ioh_max_ua"] + MCP["iil_max_ua"]) * 1e-6)
    r = D["fib_status_pullup_ohm"]
    assert 1.98e3 <= r_max <= 2.0e3                                # ~1.99 kOhm
    assert R_MIN_LIT(V33_HIGH) <= r * 0.99 and r * 1.01 <= r_max


def test_status_lit_still_reads_low_at_urx():
    # lit: VOL (max, at 8 mA; the actual current is lower) must sit under VIL = 0.2 VDD less the guard
    assert RX["vol_max_v"] <= MCP["vil_urx_frac_vdd"] * V33_LOW - GUARD_V


def test_gate_stays_off_with_the_buffer_released():
    # IOZ (AHCT, Hi-Z) + II (LVC1G17 tap) + IGSS, into the gate pull-down
    v = (P["sn74ahct1g126"]["ioz_max_ua"] + P["sn74lvc1g17"]["ii_max_ua"]
         + FET["igss_max_na"] / 1e3) * 1e-6 * D["fib_gate_pulldown_kohm"] * 1e3
    assert v <= FET["vgs_th_min_v"] - 0.25
    assert v <= P["sn74lvc1g17"]["vt_neg_min_v_3v"] - GUARD_V      # the tap still reads LOW
    # The margin the copper design held at the tap (test_spice_reward's deleted
    # test_dose_line_reads_low_with_the_juicer_unplugged: VT- min less 0.5 V). U4, U5 and R32
    # all survive, so the bound stays: 0.357 V against 0.39 V.
    assert v <= P["sn74lvc1g17"]["vt_neg_min_v_3v"] - 0.5
    # and the spec's first figure, 100 kOhm, would not have: R81
    v100 = v * 100.0 / D["fib_gate_pulldown_kohm"]
    assert v100 > FET["vgs_th_min_v"]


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
    for key in ("hfbr_1414tz", "hfbr_2412tz", "mcp2221a", "tps7b8150", "rc2512", "ck_472706201"):
        s = P[key]
        for field in ("document", "retrieved", "url", "sha256", "feeds"):
            assert s.get(field), f"[{key}] has no {field}"
        assert len(s["sha256"]) == 64
    assert MCP["pins_sl"]["URX"] == 5 and len(MCP["pins_sl"]) == 14
    assert REG["pins_drv"]["OUT"] == 6
