"""The reward sheet's dose timing and its OE default, after the fibre revision.

Until carrier-fibre Task 3 this file simulated the two BNC loops between this carrier and
wl-xreward under ngspice: hardware/spice/dose_out.cir (our dose drive into wl-xreward's opto
input, through J6) and hardware/spice/witness_in.cir (wl-xreward's opto sink into our front end,
through J7). Ruling R77 took J6 and J7 off the board, with R31, R33, R34, D2, D3 and D4, and
the analysis that rested on wl-xreward's old opto went with them (carrier-fibre spec s2.1,
s2.2): the decks are deleted. What replaced it is arithmetic on the fibre parts, in
tests/test_fibre_budget.py (the LED current, the witness and status pull-ups, the gate's
leakage budget, the regulator), and the circuit is pinned in tests/test_sheet_fibre.py.

Two tests here were narrowed rather than deleted, because they pin parts that stay (U4 and
R30) and the bridge's timing against wl-xreward's rule; their copper-loop halves are gone.
"""
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from wl_xarcade.bridge.policy import DOSE_HIGH_US, DOSE_LOW_MIN_US  # noqa: E402

P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D, J = P["design"], P["wl_juicer"]
AHCT = P["sn74ahct1g126"]
LEAK_OE = P["rp2350"]["iin_max_ua"] + AHCT["ii_max_ua"]          # 2 uA into DOSE_OE


def test_dose_low_with_oe_released():
    """DOSE_OE floating at the MCU (reset, or unflashed), every leakage sourced into it: R30
    holds it far under the buffer's VIL, so U4 stays Hi-Z and the gate's pull-down keeps the
    reward LED dark (the gate's own budget: test_fibre_budget.py::
    test_gate_stays_off_with_the_buffer_released). Narrowed: the LED-current half ran
    dose_out.cir through J6 into wl-xreward's opto, which R77 removed."""
    voe = LEAK_OE * 1e-6 * D["dose_oe_pulldown_kohm"] * 1e3
    assert voe < AHCT["vil_max_v"] - 0.5                     # ~20 mV against VIL 0.8 V


def test_dose_line_falls_within_microseconds_and_the_low_meets_5_ms():
    """wl-xreward needs >= 5 ms dark between commands and >= 1 ms lit (its s3.1, s4.1; the
    fibre contract's s5 keeps both): the bridge holds the line LOW for DOSE_LOW_MIN_US = 50 ms,
    ten times the rule, and its pulses are 10 ms. Narrowed: the falling-edge half ran
    dose_out.cir through J6, which R77 removed."""
    assert DOSE_LOW_MIN_US >= 10 * J["input_min_low_between_commands_ms"] * 1000
    assert DOSE_HIGH_US >= 1000                              # spec s3.5: pulses >= 1 ms
