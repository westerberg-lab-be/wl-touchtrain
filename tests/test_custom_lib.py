"""The carrier's custom symbols (hardware/lib/wl-touchtrain.kicad_sym, built by
hardware/gen/gen_touchtrain_lib.py) against hardware/datasheet-params.toml.

Pin numbers are what join a symbol to a footprint and a netlist to a datasheet. The
generator reads the toml to write each symbol, so a symbol-versus-toml check alone would be
circular; these tests read the WRITTEN library back through kicad_sch.py's placement parser
and compare pin by pin, and they also check the stock KiCad symbols the carrier uses
unchanged (ADS1220, 74AHCT1G126, OPA376, ...) against the same toml.
"""
import re
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GEN = REPO / "hardware" / "gen"
sys.path.insert(0, str(GEN))

import gen_touchtrain_lib as lib  # noqa: E402
from kicad_sch import extract_symbol, unit_pins  # noqa: E402
import kicad_sch as _kicad_sch_lib  # noqa: E402
_kicad_sch_lib.LOCAL_SYMDIR = Path(__file__).resolve().parents[1] / "hardware" / "lib"  # ruling R80: our library folder

SYM_LIB = REPO / "hardware" / "lib" / "wl-touchtrain.kicad_sym"
P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))


def _norm(name: str) -> str:
    """Stock names carry overbars and slashes: '~{CS}', 'DOUT/~{DRDY}' -> 'CS', 'DOUT_DRDY'."""
    return re.sub(r"[~{}]", "", name).replace("/", "_")


def custom(sym: str) -> dict:
    return unit_pins(extract_symbol("wl-touchtrain", sym), sym, 1)


def stock(libname: str, sym: str) -> dict:
    return unit_pins(extract_symbol(libname, sym), sym, 1)


def test_library_on_disk_is_what_the_generator_produces():
    assert SYM_LIB.is_file(), "run hardware/gen/gen_touchtrain_lib.py"
    assert SYM_LIB.read_text() == lib.library_text(), (
        "wl-touchtrain.kicad_sym has drifted from its generator; re-run gen_touchtrain_lib.py"
    )


def test_every_symbol_has_its_declared_pin_count():
    for name, n in lib._EXPECTED_PIN_COUNTS.items():
        assert len(custom(name)) == n, name


# --- PGA2350 ---------------------------------------------------------------

def test_pga2350_gpio_pads_match_the_toml():
    pins = custom("PGA2350")
    for gpio, pad in P["pga2350"]["gpio_pads"].items():
        assert pins[pad].name == f"GP{gpio}", f"GP{gpio} should be on pad {pad}"
    assert len(P["pga2350"]["gpio_pads"]) == 48


def test_pga2350_power_control_and_gnd_pads_match_the_toml():
    pins = custom("PGA2350")
    for name, pad in P["pga2350"]["pads"].items():
        assert pins[pad].name == name
    for pad in P["pga2350"]["gnd_pads"]:
        assert pins[pad].name == "GND"
        # power_in, not passive, so ERC checks that the module's ground is driven.
        assert pins[pad].etype == "power_in", pad


def test_pga2350_has_no_pad_outside_the_toml_and_covers_the_ring():
    pins = custom("PGA2350")
    g = P["pga2350"]
    expected = set(g["gpio_pads"].values()) | set(g["pads"].values()) | set(g["gnd_pads"])
    assert set(pins) == expected
    # The true ring: rows A, B, I, J in full, and columns 1, 2, 9, 10 of rows C-H. Two pads
    # deep on every side of a 10 x 10 grid, the 6 x 6 interior empty: 40 + 24 = 64 pads.
    ring = ({f"{r}{c}" for r in "ABIJ" for c in range(1, 11)}
            | {f"{r}{c}" for r in "CDEFGH" for c in (1, 2, 9, 10)})
    assert len(ring) == 64
    assert expected == ring


def test_pga2350_carries_every_gpio_the_plan_uses():
    names = {p.name for p in custom("PGA2350").values()}
    for n in range(0, 25):
        assert f"GP{n}" in names
    for n in range(32, 39):
        assert f"GP{n}" in names


# --- the other custom symbols ---------------------------------------------

def _toml_pins(table: dict) -> dict[str, str]:
    return {str(num): name for name, num in table.items()}


def test_ads131m02_pins_match_the_toml():
    g = P["ads131m02"]
    pins = custom("ADS131M02")
    want = _toml_pins(g["pins_tssop"])
    for num in g["nc_pins_tssop"]:
        want[str(num)] = "NC"
    assert {n: p.name for n, p in pins.items()} == want
    assert all(pins[str(n)].etype == "no_connect" for n in g["nc_pins_tssop"])


def test_ads1220_pins_match_the_toml_and_the_stock_types_except_dout():
    """The custom ADS1220 differs from the stock one only in DOUT/DRDY's type (Task 11)."""
    pins = custom("ADS1220")
    assert {n: p.name for n, p in pins.items()} == _toml_pins(P["ads1220"]["pins_tssop"])
    st = stock("Analog_ADC", "ADS1220xPW")
    for n, p in pins.items():
        want = "tri_state" if p.name == "DOUT_DRDY" else st[n].etype
        assert p.etype == want, (n, p.name)


def test_shared_miso_pins_are_tri_state():
    """Both ADCs drive SPI0's MISO only while selected (SBAS853A s8.5.1.1, SBAS501D
    s8.5.1.5); typed tri_state, ERC accepts two on one net."""
    assert P["ads131m02"]["dout_hiz_when_cs_high"] and P["ads1220"]["dout_hiz_when_cs_high"]
    m02 = {p.name: p.etype for p in custom("ADS131M02").values()}
    lc = {p.name: p.etype for p in custom("ADS1220").values()}
    assert m02["DOUT"] == "tri_state" and lc["DOUT_DRDY"] == "tri_state"


def test_tlv3201_pins_match_the_toml():
    assert {n: p.name for n, p in custom("TLV3201").items()} == _toml_pins(P["tlv3201"]["pins_dbv"])


def test_cdc6c_pins_match_the_toml():
    assert {n: p.name for n, p in custom("CDC6CE008192").items()} == _toml_pins(P["cdc6c_8m192"]["pins"])


def test_ao3400a_pins_match_the_toml():
    # [ao3400a] pins: the datasheet's SOT23 top view, pin-1 dot beside G.
    assert {n: p.name for n, p in custom("AO3400A").items()} == _toml_pins(P["ao3400a"]["pins"])
    assert _toml_pins(P["ao3400a"]["pins"]) == {"1": "G", "2": "S", "3": "D"}


# --- stock symbols used unchanged -----------------------------------------

def test_stock_ads1220_pins_match_the_toml():
    got = {n: _norm(p.name) for n, p in stock("Analog_ADC", "ADS1220xPW").items()}
    assert got == _toml_pins(P["ads1220"]["pins_tssop"])


def test_stock_dose_buffer_pins_match_the_toml():
    p = stock("74xGxx", "74AHCT1G126")
    t = _toml_pins(P["sn74ahct1g126"]["pins_dbv"])
    assert set(p) == set(t)
    assert p["3"].name == t["3"] == "GND" and p["5"].name == t["5"] == "VCC"
    # Stock leaves 1, 2, 4 unnamed; their electrical type must still agree with OE, A, Y.
    assert (p["1"].etype, p["2"].etype, p["4"].etype) == ("input", "input", "tri_state")


def test_stock_opa376_pins_are_out_1_vminus_2_inp_3_inn_4_vplus_5():
    p = stock("Amplifier_Operational", "OPA376xxDBV")
    assert p["2"].name == "V-" and p["5"].name == "V+"
    assert (p["1"].etype, p["3"].name, p["4"].name) == ("output", "+", "-")


def test_stock_ao3400a_cannot_be_placed_which_is_why_it_is_custom():
    """If a future vendored kicad_sch.py can flatten this, the custom AO3400A is
    unnecessary and this test says so by failing."""
    with pytest.raises(Exception):
        extract_symbol("Transistor_FET", "AO3400A")
