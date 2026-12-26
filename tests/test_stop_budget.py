"""The stop and unlock light and the status port on the kiosk PC's USB (rulings R124, R125), from
datasheet-params.toml and the netlist's own values.

THE RULE ABOVE ALL: this light must be dark whenever nobody asked for it. Light for 3 s is a stop, and a
run of characters is an unlock, so a light that comes on by itself stops a pump in mid-session, and one
that flickers may confuse it. Each way the chip can be absent, dead or not yet awake has its test here;
tests/test_sheet_fibre.py holds the parts and nets these sums rest on.

Since R132 the light needs two things at once: TXD LOW, and the chip awake (SUSPEND HIGH).
"""
import re
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
sys.path.insert(0, str(REPO / "tests"))

from carrier_netlist import netlist  # noqa: E402

P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D, U19, GATE, BUF, FET = P["design"], P["cp2105"], P["sn74lvc1g97"], P["sn74lvc1g17"], P["ao3400a"]
TX, RX, PTC, RES = P["hfbr_1414tz"], P["hfbr_2412tz"], P["mf_msmf050_24x"], P["rc2512"]

R_LO, R_HI = (D["stop_led_ohm"] * (1 + s * D["fib_led_r_tol_pct"] / 100) for s in (-1, 1))
R_GATE, R_TXD = D["stop_gate_pulldown_kohm"] * 1e3, D["stop_txd_pullup_kohm"] * 1e3
VIO_MIN, VIO_MAX = U19["vdd_reg_min_v"], U19["vdd_reg_max_v"]
I_MIN = (D["stop_vbus_min_v"] - TX["vf_max_v"] - D["stop_switch_drop_v"]) / R_HI
I_MAX = (D["stop_vbus_max_v"] - TX["vf_min_v"]) / R_LO
VT_NEG, VT_POS = GATE["vt_neg_min_v_3v"], GATE["vt_pos_max_v_4v5"]


# --- the light's current ----------------------------------------------------------------------

def test_the_led_gets_51_to_94_ma_over_every_vbus():
    assert I_MIN * 1e3 == pytest.approx(51.0, abs=0.5)
    assert I_MAX * 1e3 == pytest.approx(94.4, abs=0.5)
    assert I_MAX * 1e3 < TX["if_dc_max_ma"]
    assert I_MAX ** 2 * R_HI < 0.4 * RES["power_w"]


def test_the_fuse_and_the_fet_stay_inside_the_0_1_v_the_budget_gives_them():
    """The fuse at its R1max carries the LED and the chip; the FET's row is the one at 2.5 V."""
    i = I_MIN + (U19["idd_max_ma"] + U19["ipu_max_ma"]) / 1e3
    drop = i * PTC["r1max_ohm"] + I_MIN * FET["rds_on_max_mohm_2v5"] / 1e3
    assert drop <= D["stop_switch_drop_v"]


def test_the_gate_turns_the_fet_fully_on():
    """Its VOH at the gate's 0.77 mA, on the line between the data sheet's rows at 0.1 and 16 mA."""
    i_ma = VIO_MAX / R_GATE * 1e3 / 0.99
    drop = GATE["voh_drop_max_v_100ua"] + (3.0 - GATE["voh_min_v_3v_16ma"]) * i_ma / 16
    assert i_ma < 1.0
    assert VIO_MIN - drop >= 2.5 + 0.5              # the FET's RDS(on) is given at 2.5 V


# --- dark ---------------------------------------------------------------------------------------

def gate_v(leak_ua: float) -> float:
    return (leak_ua + FET["igss_max_na"] / 1e3) * 1e-6 * R_GATE


def light(txd: str, awake: str) -> str:
    """U21's output from its data sheet's truth table and the nets on its pins."""
    nl = netlist()
    level = {"GND": "L", "+3V45_USB": "H", "STOP_TXD": txd, "STOP_AWAKE": awake}
    key = "".join(level[nl.net_of("U21", str(GATE["pins_dbv"][n]))] for n in "CBA")
    assert nl.net_of("U21", str(GATE["pins_dbv"]["Y"])) == "STOP_GATE"
    return GATE["truth_cba"][key]


def test_lit_only_with_txd_low_and_the_chip_awake():
    assert {(t, a): light(t, a) for t in "LH" for a in "LH"} == {
        ("L", "H"): "H", ("L", "L"): "L", ("H", "H"): "L", ("H", "L"): "L"}


def test_asleep_in_reset_or_not_yet_set_up_the_chip_reads_as_not_awake():
    """SUSPEND is LOW in suspend and until the PC has set the chip up (data sheet s5). During the reset
    itself it floats with a weak pull-up, and with its joint open only 10 kOhm is left."""
    r = D["stop_awake_pulldown_kohm"] * 1e3
    assert U19["suspend_default"] == "push-pull, active-low"
    assert (U19["weak_pullup_max_ua"] + GATE["ii_max_ua"]) * 1e-6 * r * 1.01 <= VT_NEG - 0.25
    # and awake it drives the 10 kOhm well over the threshold
    assert VIO_MAX / r * 1e3 < 3.0 and VIO_MIN - U19["voh_drop_max_v_3ma"] >= VT_POS + 0.3


def test_dark_while_the_chip_is_in_reset_even_if_it_read_as_awake():
    """The second barrier. TXD_ECI floats: 10 kOhm to the chip's own 3.45 V holds U21's C HIGH against
    both leakages."""
    v = VIO_MIN - (U19["iil_max_ua"] + GATE["ii_max_ua"]) * 1e-6 * R_TXD
    assert v >= VT_POS + 0.4
    assert light("H", "H") == "L"
    assert GATE["vol_max_v_100ua"] < FET["vgs_th_min_v"] - 0.5


def test_dark_with_the_chip_missing_or_dead():
    """The 3.45 V is the chip's own, so without the chip U21 has no supply and its output lets
    go (Ioff). The gate's 4.7 kOhm holds it at 47 mV."""
    assert gate_v(GATE["ioff_max_ua"]) <= FET["vgs_th_min_v"] / 10


def test_dark_while_txd_idles_and_a_break_can_light_it():
    assert VIO_MIN - 0.2 >= VT_POS                 # Table 3: VOH >= VIO - 0.2 V at 3 mA
    sink_ma = VIO_MAX / R_TXD * 1e3
    assert sink_ma < 8.5 and 0.4 < GATE["vt_neg_min_v_3v"] - 0.4       # VOL <= 0.4 V at 8.5 mA


def test_the_stop_gate_stands_the_same_film_as_the_dose_gate():
    """R126's sum with this node's leakage: about 35 kOhm from 5.5 V."""
    v, th = D["stop_vbus_max_v"], FET["vgs_th_min_v"]
    film = (v - th) / (th / R_GATE - (GATE["ioff_max_ua"] + FET["igss_max_na"] / 1e3) * 1e-6)
    assert 33e3 < film < 40e3


# --- USB's own limits ------------------------------------------------------------------------------

def test_the_port_draws_far_less_than_500_ma():
    total = (I_MAX * 1e3 + U19["idd_max_ma"] + U19["ipu_max_ma"] + VIO_MAX / D["fib_status_pullup_ohm"] * 1e3
             + VIO_MAX / R_GATE * 1e3 + VIO_MAX / D["stop_awake_pulldown_kohm"] + VIO_MAX / (U19["rst_pullup_kohm"] * 1e3) * 1e3)
    assert 115 < total < 120
    assert total < D["usb_max_ma"] / 4
    assert total / 1e3 < PTC["ihold_a_60c"] / 3    # and the fuse never opens for it


def farads(value: str) -> float:
    n, unit = re.match(r"([\d.]+)([unp])F", value).groups()
    return float(n) * {"u": 1e-6, "n": 1e-9, "p": 1e-12}[unit]


def test_no_more_than_10_uf_meets_vbus_at_plug_in():
    """USB 2.0 s7.2.4.1. Counted from the netlist: every capacitor on the port's supplies, at its
    nominal value and 10 % over. The part behind the regulator counts too."""
    nl = netlist()
    caps = {r for net in ("USB_STAT_VBUS", "+5V_USB", "USBSER_5V", "+3V45_USB") for r, _ in nl.nets[net]
            if nl.comps[r][1] == "Device:C"}
    total = sum(farads(nl.comps[r][0]) for r in caps) * 1e6
    assert total == pytest.approx(8.1, abs=0.01)
    assert total * 1.1 < D["usb_max_bypass_uf"]
    # The plan's 10 uF at the LED would not have done.
    assert total - D["stop_bulk_uf"] + 10.0 > D["usb_max_bypass_uf"]


def test_the_chip_has_figure_8s_capacitors():
    nl = netlist()
    vdd = sorted(farads(nl.comps[r][0]) * 1e6 for r, _ in nl.nets["+3V45_USB"] if nl.comps[r][1] == "Device:C")
    assert vdd == pytest.approx([0.1, 0.1, 0.1, 1.0, 1.0])            # one 0.1 each: U19, U21, U23
    assert U19["vdd_cap_min_uf"] <= 2.0 <= U19["vdd_cap_max_uf"]


# --- the status receiver --------------------------------------------------------------------------

def test_the_status_pull_up_meets_the_witness_rule_at_its_own_supply():
    """R <= (V - VT+ - guard) / (IOH + the buffer's leakage); R >= V / 8 mA."""
    r, leak = D["fib_status_pullup_ohm"], (RX["ioh_max_ua"] + BUF["ioff_max_ua"]) * 1e-6
    assert r * 1.01 <= (VIO_MIN - BUF["vt_pos_max_v_4v5"] - D["witness_low_guard_v"]) / leak
    assert VIO_MAX / (RX["iol_ma"] / 1e3) <= r * 0.99
    assert RX["vol_max_v"] <= BUF["vt_neg_min_v_3v"] - D["witness_low_guard_v"]


def test_u19_could_not_read_the_receiver_without_the_buffer():
    """Why U23 is there: the receiver's LOW is 0.5 V at most, U19 reads LOW only up to 0.6 V."""
    assert U19["vil_max_v"] - RX["vol_max_v"] < D["witness_low_guard_v"]
    assert BUF["vol_max_v_100ua"] < U19["vil_max_v"] - 0.4
    assert VIO_MIN - 0.1 > U19["vih_frac_vio"] * VIO_MAX + 0.5
