"""The carrier's custom symbols (hardware/lib/wl-xarcade.kicad_sym, built by
hardware/gen/gen_xarcade_lib.py) against hardware/datasheet-params.toml.

Pin numbers are what join a symbol to a footprint and a netlist to a datasheet. The
generator reads the toml to write each symbol, so a symbol-versus-toml check alone would be
circular; these tests read the WRITTEN library back through kicad_sch.py's placement parser
and compare pin by pin, and they also check the stock KiCad symbols the carrier uses
unchanged (74AHCT1G126, OPA376, ...) against the same toml.
"""
import re
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GEN = REPO / "hardware" / "gen"
sys.path.insert(0, str(GEN))

import gen_xarcade_lib as lib  # noqa: E402
from kicad_sch import extract_symbol, unit_pins  # noqa: E402
import kicad_sch as _kicad_sch_lib  # noqa: E402
_kicad_sch_lib.LOCAL_SYMDIR = Path(__file__).resolve().parents[1] / "hardware" / "lib"  # ruling R80: our library folder

SYM_LIB = REPO / "hardware" / "lib" / "wl-xarcade.kicad_sym"
P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))


def _norm(name: str) -> str:
    """Stock names carry overbars and slashes: '~{CS}', 'DOUT/~{DRDY}' -> 'CS', 'DOUT_DRDY'."""
    return re.sub(r"[~{}]", "", name).replace("/", "_")


def custom(sym: str) -> dict:
    return unit_pins(extract_symbol("wl-xarcade", sym), sym, 1)


def stock(libname: str, sym: str) -> dict:
    return unit_pins(extract_symbol(libname, sym), sym, 1)


def test_library_on_disk_is_what_the_generator_produces():
    assert SYM_LIB.is_file(), "run hardware/gen/gen_xarcade_lib.py"
    assert SYM_LIB.read_text() == lib.library_text(), (
        "wl-xarcade.kicad_sym has drifted from its generator; re-run gen_xarcade_lib.py"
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


def test_the_adcs_miso_pin_is_tri_state():
    """The ADC drives SPI0's MISO only while selected (SBAS853A s8.5.1.1)."""
    assert P["ads131m02"]["dout_hiz_when_cs_high"]
    m02 = {p.name: p.etype for p in custom("ADS131M02").values()}
    assert m02["DOUT"] == "tri_state"


def test_tlv3201_pins_match_the_toml():
    assert {n: p.name for n, p in custom("TLV3201").items()} == _toml_pins(P["tlv3201"]["pins_dbv"])


def test_cdc6c_pins_match_the_toml():
    assert {n: p.name for n, p in custom("CDC6CE008192").items()} == _toml_pins(P["cdc6c_8m192"]["pins"])


def test_ao3400a_pins_match_the_toml():
    # [ao3400a] pins: the datasheet's SOT23 top view, pin-1 dot beside G.
    assert {n: p.name for n, p in custom("AO3400A").items()} == _toml_pins(P["ao3400a"]["pins"])
    assert _toml_pins(P["ao3400a"]["pins"]) == {"1": "G", "2": "S", "3": "D"}


# --- stock symbols used unchanged -----------------------------------------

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


# --- HFBR-1414TZ / HFBR-2412TZ and their ST footprints (carrier fibre revision, Task 2) ----------

def _expected_hfbr_pins(part: str) -> dict:
    """{pin number: name} from [hfbr_*].pins: the key is the name, upper-cased; a list is several pins."""
    out = {}
    for key, nums in P[part]["pins"].items():
        for n in ([nums] if isinstance(nums, int) else nums):
            out[str(n)] = key.upper()
    return out


# Drawing literals, AV02-0176EN p.10 (threaded ST port) and p.25 (bottom view numbering); written
# here, not read from the TOML or the generator, so the test does not share their inputs.
P10_PIN1_XY = (0.0, -3.81)      # p.10: column A 3.81 from the back face; 1.27 and 3.81 about the axis
P10_PIN8_XY = (2.54, -3.81)     # p.10: columns 2.54 apart; p.25: pin 8 opposite pin 1
P10_HOUSING_FACE_X = 8.89       # p.10: 12.7 body less the 3.81 to column A
P10_BODY_MM = 12.7              # p.10
P10_DRILL_MM = 1.1              # the board's drill: over p.10's 1.02 mm minimum finished hole
HFBR_ETYPES = {
    "HFBR-1414TZ": {"2": "passive", "6": "passive", "7": "passive", "3": "passive",
                    "1": "passive", "4": "passive", "5": "passive", "8": "passive"},
    "HFBR-2412TZ": {"2": "power_in", "3": "power_in", "7": "power_in", "6": "open_collector",
                    "1": "passive", "4": "passive", "5": "passive", "8": "passive"},
}


@pytest.mark.parametrize("sym", list(HFBR_ETYPES))
def test_hfbr_symbols_have_the_electrical_types(sym):
    assert {n: p.etype for n, p in custom(sym).items()} == HFBR_ETYPES[sym]


@pytest.mark.parametrize("sym,part", [("HFBR-1414TZ", "hfbr_1414tz"), ("HFBR-2412TZ", "hfbr_2412tz")])
def test_hfbr_symbols_have_the_data_sheet_pins(sym, part):
    pins = custom(sym)
    want = _expected_hfbr_pins(part)
    assert len(want) == 8
    assert {num: p.name for num, p in pins.items()} == want


import gen_xarcade_footprints as fps  # noqa: E402

PRETTY = REPO / "hardware" / "lib" / "wl-xarcade.pretty"


def _fp_pads(modname: str) -> dict:
    text = (PRETTY / f"{modname}.kicad_mod").read_text()
    pads = {}
    for m in re.finditer(r'\(pad "(\d+)" thru_hole (\w+)\s*\(at ([-\d.]+) ([-\d.]+)\)\s*'
                         r'\(size ([\d.]+) ([\d.]+)\)\s*\(drill ([\d.]+)\)', text):
        pads[m.group(1)] = dict(shape=m.group(2), xy=(float(m.group(3)), float(m.group(4))),
                                size=float(m.group(5)), drill=float(m.group(7)))
    return pads


@pytest.mark.parametrize("modname", ["HFBR_ST_Tx", "HFBR_ST_Rx"])
def test_hfbr_footprints_have_the_drawings_pads_and_posts(modname):
    d = P["hfbr_st_port"]
    pads = _fp_pads(modname)
    assert sorted(pads) == [str(i) for i in range(1, 9)]
    assert {n: p["xy"] for n, p in pads.items()} == fps.hfbr_st_pad_positions()
    pos = fps.hfbr_st_pad_positions()
    # p.10: two columns 2.54 apart, four pins at 2.54 pitch about the port axis, column A (1-4)
    # 3.81 from the back face; p.25 bottom view: column A reads 1-2-3-4, column B 8-7-6-5.
    assert {pos[str(i)][0] for i in (1, 2, 3, 4)} == {0.0}
    assert {pos[str(i)][0] for i in (5, 6, 7, 8)} == {d["row_spacing_mm"]}
    assert [pos[str(i)][1] for i in (1, 2, 3, 4)] == [pytest.approx(-1.5 * d["pin_pitch_mm"] + k * d["pin_pitch_mm"]) for k in range(4)]
    assert [pos[str(8 - k)][1] for k in range(4)] == [pos[str(k + 1)][1] for k in range(4)]
    for p in pads.values():
        assert p["drill"] == d["board_drill_mm"] >= d["finished_hole_min_mm"]
        assert p["size"] == d["board_pad_mm"]
    assert pads["1"]["shape"] == "rect" and all(p["shape"] == "circle" for n, p in pads.items() if n != "1")


@pytest.mark.parametrize("modname", ["HFBR_ST_Tx", "HFBR_ST_Rx"])
def test_hfbr_footprint_marks_the_housing_face(modname):
    d = P["hfbr_st_port"]
    face = fps.hfbr_housing_face_x()
    assert face == pytest.approx(d["body_depth_mm"] - d["back_face_to_column_a_mm"])
    text = (PRETTY / f"{modname}.kicad_mod").read_text()
    half = d["body_width_mm"] / 2
    lines = re.findall(r'\(fp_line\s*\(start ([-\d.]+) ([-\d.]+)\)\s*\(end ([-\d.]+) ([-\d.]+)\)'
                       r'\s*\(stroke \(width [\d.]+\) \(type solid\)\)\s*\(layer "F\.Fab"\)', text)
    spans = [(float(a), float(b), float(c), float(e)) for a, b, c, e in lines]
    # The port's axis is +X in this footprint, so the face is the line x = face, spanning the body.
    assert any(x1 == x2 == pytest.approx(face) and sorted((y1, y2)) == pytest.approx([-half, half])
               for x1, y1, x2, y2 in spans), spans


@pytest.mark.parametrize("modname", ["HFBR_ST_Tx", "HFBR_ST_Rx"])
def test_hfbr_footprints_match_the_drawing_literals(modname):
    pads = _fp_pads(modname)
    assert pads["1"]["xy"] == P10_PIN1_XY and pads["8"]["xy"] == P10_PIN8_XY
    assert all(p["drill"] == P10_DRILL_MM for p in pads.values())
    assert fps.hfbr_housing_face_x() == pytest.approx(P10_HOUSING_FACE_X)
    text = (PRETTY / f"{modname}.kicad_mod").read_text()
    m = re.search(r'\(fp_line\s*\(start ([-\d.]+) ([-\d.]+)\)\s*\(end ([-\d.]+) ([-\d.]+)\)'
                  r'\s*\(stroke \(width [\d.]+\) \(type solid\)\)\s*\(layer "F\.Fab"\)', text)
    x1, y1, x2, y2 = map(float, m.groups())
    assert x1 == x2 == P10_HOUSING_FACE_X and abs(y2 - y1) == pytest.approx(P10_BODY_MM)


@pytest.mark.parametrize("modname", ["HFBR_ST_Tx", "HFBR_ST_Rx"])
def test_hfbr_silk_stops_short_of_the_housing_face(modname):
    """The housing face is the board edge (R84), so silk drawn to the face is silk on the edge:
    KiCad's DRC warns (silk_edge_clearance) and PCBWay clips it. The body outline on F.SilkS ends
    0.3 mm (PCBWay's copper-to-edge figure, pcbway_edge) inside the face, less its own line."""
    text = (PRETTY / f"{modname}.kicad_mod").read_text()
    rects = re.findall(r'\(fp_rect\s*\(start ([-\d.]+) [-\d.]+\)\s*\(end ([-\d.]+) [-\d.]+\)'
                       r'\s*\(stroke \(width ([\d.]+)\) \(type solid\)\)\s*\(fill no\)\s*'
                       r'\(layer "F\.SilkS"\)', text)
    assert rects, text
    for x0, x1, w in rects:
        assert max(float(x0), float(x1)) + float(w) / 2 <= P10_HOUSING_FACE_X - 0.3 + 1e-9, (x0, x1, w)


# --- CP2105 (R124) ---------------------------------------------------------------------------

# Figure 2 of the data sheet (Rev. 1.2, p.9), read off the rendered page, counter-clockwise from pin 1.
CP2105_FIGURE_2 = ["SUSPEND_SCI", "GND", "D_P", "D_N", "VIO", "VDD",
                   "REGIN", "VBUS", "RST", "CTS_ECI", "RTS_ECI", "RXD_ECI",
                   "TXD_ECI", "GPIO1_ECI", "GPIO0_ECI", "NC_VPP", "SUSPEND_ECI", "CTS_SCI",
                   "RTS_SCI", "RXD_SCI", "TXD_SCI", "GPIO2_SCI", "GPIO1_SCI", "GPIO0_SCI", "EP"]


def test_cp2105_pins_are_the_data_sheets():
    pins = custom("CP2105")
    assert {int(n): p.name for n, p in pins.items()} == dict(enumerate(CP2105_FIGURE_2, 1))
    assert {k: v for k, v in P["cp2105"]["pins_qfn24"].items()} == {
        n: i for i, n in enumerate(CP2105_FIGURE_2, 1)}
    by = {p.name: p.etype for p in pins.values()}
    assert (by["TXD_ECI"], by["TXD_SCI"], by["RXD_SCI"], by["VDD"], by["VIO"]) == (
        "output", "output", "input", "power_out", "power_in")


def test_kicads_qfn24_covers_the_cp2105s_land_pattern():
    """Table 9 against the stock footprint: the centre pad exact, each lead pad over the drawn one
    and at most 0.1 mm longer at either end."""
    land = P["cp2105"]["land"]
    pads = _qfn24_pads()
    x, y, w, h = pads["1"]
    assert y == pytest.approx(-2.5 * land["pitch"]) and h == pytest.approx(land["x1"])
    inner, outer = abs(x) - w / 2, abs(x) + w / 2
    assert 0 <= (land["c"] - land["y1"]) / 2 - inner <= 0.1 and 0 <= outer - (land["c"] + land["y1"]) / 2 <= 0.1
    assert pads["25"] == pytest.approx((0, 0, land["ep"], land["ep"]))


def _qfn24_pads():
    text = (Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints/Package_DFN_QFN.pretty")
            / "QFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm.kicad_mod").read_text()
    return {m[0]: tuple(map(float, m[1:])) for m in re.findall(
        r'\(pad "(\d+)" smd \w+\s*\(at ([-\d.]+) ([-\d.]+)(?: [-\d.]+)?\)\s*\(size ([\d.]+) ([\d.]+)\)', text)}


def test_stock_1g97_pins_match_the_toml():
    """KiCad names the inputs In0 to In2, TI A to C: A is In0, B In1, C In2."""
    d = P["sn74lvc1g97"]["pins_dbv"]
    s = stock("74xGxx", "74LVC1G97")
    assert {n: (s[str(d[n])].name, s[str(d[n])].etype) for n in d} == {
        "A": ("IN0", "input"), "B": ("IN1", "input"), "C": ("IN2", "input"), "Y": ("Y", "output"),
        "GND": ("GND", "power_in"), "VCC": ("VCC", "power_in")}
    # Table 7-1 is a 2-to-1 selector: C LOW gives B, C HIGH gives A.
    assert P["sn74lvc1g97"]["truth_cba"] == {
        c + b + a: (b if c == "L" else a) for c in "LH" for b in "LH" for a in "LH"}


# --- TPS7B8150DRV: a local copy of the stock symbol (ruling R83) ---------------------------

def _prop(block: str, name: str) -> str:
    return re.search(rf'\(property "{name}" "([^"]*)"', block).group(1)


def test_tps7b8150drv_is_the_stock_symbol_but_for_in_typed_passive():
    """+12V has no on-board driver and the house allows no PWR_FLAG, so pin 1 (IN) is typed
    passive. Everything else must stay KiCad's: every pin's number, name, position, rotation
    and type, and the default footprint, so the copy cannot drift from the stock symbol."""
    ours, theirs = custom("TPS7B8150DRV"), stock("Regulator_Linear", "TPS7B8150DRV")
    assert set(ours) == set(theirs) == {"1", "2", "3", "4", "5", "6", "7"}
    for n, s in theirs.items():
        c = ours[n]
        assert (c.name, c.x, c.y, c.rot) == (s.name, s.x, s.y, s.rot), n
        if n == "1":
            assert (s.name, s.etype, c.etype) == ("IN", "power_in", "passive")
        else:
            assert c.etype == s.etype, n
    mine = extract_symbol("wl-xarcade", "TPS7B8150DRV")
    kicad = extract_symbol("Regulator_Linear", "TPS7B8150DRV")
    assert _prop(mine, "Footprint") == _prop(kicad, "Footprint") == \
        "Package_SON:WSON-6-1EP_2x2mm_P0.65mm_EP1x1.6mm"
    assert _prop(mine, "Description") == lib.TPS7B8150_DESCRIPTION
    # The pins the toml records (SBVS370F Table 4-1) are the symbol's.
    pd = P["tps7b8150"]["pins_drv"]
    assert {ours[str(pd[k])].name for k in ("IN", "EN", "OUT")} == {"IN", "EN", "OUT"}
    assert {ours[str(n)].name for n in pd["GND"]} == {"GND"}
    assert ours[str(pd["DNC"])].name == "NC"
    # Apart from pin 1's type and the description, the two blocks are the same text.
    norm = lambda b: re.sub(r'\(property "Description" "[^"]*"', "", b.split("\n", 1)[1])  # noqa: E731
    i = mine.index('(name "IN"')
    p1 = mine.rindex("(pin ", 0, i)
    assert norm(mine[:p1] + mine[p1:].replace("(pin passive line", "(pin power_in line", 1)) \
        == norm(kicad)
