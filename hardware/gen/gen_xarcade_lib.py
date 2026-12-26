"""Generator for hardware/lib/wl-xarcade.kicad_sym: the carrier's custom schematic
symbols, for every part KiCad 10's installed libraries lack or cannot place.

Written from datasheet-params.toml (Task 4) and nothing else: every pin number and name
below is read out of that file at generation time, not retyped, so a symbol cannot
disagree with the file the test compares it against by a typo. Where the file has no pin
table, it gets one (AO3400A's was added at Task 9).

WHICH PARTS, AND WHY (checked against the installed libraries, KiCad 10.0.5):

- PGA2350: absent from every stock library. Pad names and GPIO pads from
  datasheet_params.pga2350 (Pimoroni pga2350.sch, connector U$1).
- ADS131M02 (TSSOP-20): stock has only ADS131M04xPW and ADS131M08xPBS.
- TLV3201 (SOT-23-5): absent. Stock has no TLV3201 in Comparator.
- CDC6CE008192 (VSON-4): absent. TI part with OE on pin 1, not the stock Oscillator
  pin order.
- TPS7B8150DRV (R83): a copy of the stock Regulator_Linear:TPS7B8150DRV, its parent
  TPS7B8133DRV resolved so it stands alone, with ONE change: pin 1 (IN) is typed passive,
  not power_in. +12V has no on-board driver (it enters through J4, the PTC and the Schottky,
  all passive), so a power_in on it is an ERC error, and the house allows no PWR_FLAG
  (tests/test_netlist.py::test_no_power_flags_or_power_symbols_anywhere). Pins, names,
  graphics and the default footprint are KiCad's; tests/test_custom_lib.py compares them.
- CP2105 (QFN-24, ruling R124): absent; stock Interface_USB stops at the CP2102N and CP2108.
  VDD is typed power_out, because with REGIN fed it is the regulator's output, and VIO
  power_in. REGIN and VBUS are passive for TPS7B8150DRV's reason: VBUS enters through a
  connector and a fuse.
- AO3400A: present in Transistor_FET but it is a derived symbol, and the vendored
  kicad_sch.extract_symbol() refuses it (it cannot flatten a child that overrides
  ki_fp_filters). Sch.place() therefore cannot place the stock one. The pin order is the
  SOT-23 drawing on page 1 of the AOS datasheet (top view: pin-1 dot beside G, S beside it,
  D opposite), recorded as datasheet_params.ao3400a.pins.

PARTS THAT ARE STOCK AND USED AS THEY ARE (pin numbers checked against the toml in
tests/test_custom_lib.py): SN74AHCT1G126
(74xGxx:74AHCT1G126), SN74LVC1G17 (74xGxx:74LVC1G17), SN74LVC1G97 (74xGxx:74LVC1G97), OPA376 (Amplifier_Operational:
OPA376xxDBV), BPW34, TLP291, BAT54S. The Pi header is Connector:Raspberry_Pi_4, whose
40-pin header is the Pi 5's. Front-module (M12 8-pos), camera (2-pos) and 12 V connectors
are Connector_Generic / Screw_Terminal symbols: their pin allocation is a Task 11 [call].

Format and geometry follow wl-xreward's gen_wl_juicer_lib.py: symbols are written bare
(no library prefix; extract_symbol() adds "wl-xarcade:" on read), child units are
"<Name>_0_1" (body) and "<Name>_1_1" (pins), and every coordinate is a multiple of
1.27 mm.
"""
from __future__ import annotations

import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kicad_sch import unit_pins  # noqa: E402 -- the self-check reuses the placement parser
import kicad_sch as _kicad_sch_lib  # noqa: E402
_kicad_sch_lib.LOCAL_SYMDIR = Path(__file__).resolve().parents[1] / "lib"  # ruling R80: our library folder

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "hardware" / "lib" / "wl-xarcade.kicad_sym"
PARAMS = REPO / "hardware" / "datasheet-params.toml"

PITCH = 2.54
PAD = 1.27
PIN_LEN = 5.08


def load_params() -> dict:
    with open(PARAMS, "rb") as f:
        return tomllib.load(f)


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _prop(name: str, value: str, x: float, y: float, hide: bool = True) -> str:
    hide_txt = "\n\t\t\t(hide yes)" if hide else ""
    return (
        f'\t\t(property "{name}" "{_esc(value)}"\n'
        f"\t\t\t(at {x} {y} 0)\n"
        f"\t\t\t(show_name no)\n"
        f"\t\t\t(do_not_autoplace no){hide_txt}\n"
        f"\t\t\t(effects\n"
        f"\t\t\t\t(font\n"
        f"\t\t\t\t\t(size 1.27 1.27)\n"
        f"\t\t\t\t)\n"
        f"\t\t\t)\n"
        f"\t\t)"
    )


def _pin(number: str, name: str, etype: str, x: float, y: float, rot: int) -> str:
    return (
        f"\t\t\t(pin {etype} line\n"
        f"\t\t\t\t(at {x} {y} {rot})\n"
        f"\t\t\t\t(length {PIN_LEN})\n"
        f'\t\t\t\t(name "{_esc(name)}"\n'
        f"\t\t\t\t\t(effects (font (size 1.27 1.27)))\n"
        f"\t\t\t\t)\n"
        f'\t\t\t\t(number "{_esc(number)}"\n'
        f"\t\t\t\t\t(effects (font (size 1.27 1.27)))\n"
        f"\t\t\t\t)\n"
        f"\t\t\t)"
    )


def _rows_y(n: int) -> list[float]:
    top = (n - 1) * PITCH / 2
    return [top - i * PITCH for i in range(n)]


Pin = tuple[str, str, str]  # (number, name, electrical type)


def build_ic(
    symname: str,
    ref_prefix: str,
    value: str,
    description: str,
    keywords: str,
    datasheet: str,
    left: list[Pin],
    right: list[Pin],
    half_w: float = 10.16,
) -> str:
    """A two-sided box symbol: `left` pins on the left edge (top to bottom), `right` on
    the right edge. Pin `(at ...)` is the connection point, the free end of the stub."""
    rows = max(len(left), len(right))
    ys = _rows_y(rows)
    body_top = ys[0] + PAD
    body_bot = ys[-1] - PAD
    pins_txt = [
        _pin(num, name, et, -(half_w + PIN_LEN), ys[i], 0)
        for i, (num, name, et) in enumerate(left)
    ] + [
        _pin(num, name, et, half_w + PIN_LEN, ys[i], 180)
        for i, (num, name, et) in enumerate(right)
    ]
    header = (
        f'(symbol "{symname}"\n'
        f"\t\t(pin_names\n"
        f"\t\t\t(offset 1.016)\n"
        f"\t\t)\n"
        f"\t\t(exclude_from_sim no)\n"
        f"\t\t(in_bom yes)\n"
        f"\t\t(on_board yes)\n"
        f"\t\t(in_pos_files yes)\n"
        f"\t\t(duplicate_pin_numbers_are_jumpers no)\n"
        f'{_prop("Reference", ref_prefix, -half_w, body_top + 2.54, hide=False)}\n'
        f'{_prop("Value", value, -half_w, body_bot - 2.54, hide=False)}\n'
        f'{_prop("Footprint", "", 0, 0)}\n'
        f'{_prop("Datasheet", datasheet, 0, 0)}\n'
        f'{_prop("Description", description, 0, 0)}\n'
        f'{_prop("ki_keywords", keywords, 0, 0)}'
    )
    body = (
        f'\t\t(symbol "{symname}_0_1"\n'
        f"\t\t\t(rectangle\n"
        f"\t\t\t\t(start {-half_w} {body_top})\n"
        f"\t\t\t\t(end {half_w} {body_bot})\n"
        f"\t\t\t\t(stroke\n\t\t\t\t\t(width 0.254)\n\t\t\t\t\t(type default)\n\t\t\t\t)\n"
        f"\t\t\t\t(fill\n\t\t\t\t\t(type background)\n\t\t\t\t)\n"
        f"\t\t\t)\n"
        f"\t\t)"
    )
    pins_block = f'\t\t(symbol "{symname}_1_1"\n' + "\n".join(pins_txt) + "\n\t\t)"
    return f"\t{header}\n{body}\n{pins_block}\n\t\t(embedded_fonts no)\n\t)"


def _by_number(table: dict[str, int | str]) -> list[tuple[str, str]]:
    """{name: number} (the toml's orientation) -> [(number, name)] sorted by pin number."""
    return sorted(((str(n), name) for name, n in table.items()), key=lambda t: int(t[0]))


# ---------------------------------------------------------------------------
# 1. PGA2350. Pin NUMBER is the pad name (A1..J10), as the Pimoroni schematic names it.
#    Left edge GP0-GP31; right edge GP32-GP47, then the ten named pads, then six GND.
# ---------------------------------------------------------------------------
def sym_pga2350(p: dict) -> tuple[str, list[Pin], list[Pin]]:
    g = p["pga2350"]
    left = [(pad, f"GP{n}", "bidirectional") for n, pad in sorted(g["gpio_pads"].items(), key=lambda t: int(t[0])) if int(n) <= 31]
    right = [(pad, f"GP{n}", "bidirectional") for n, pad in sorted(g["gpio_pads"].items(), key=lambda t: int(t[0])) if int(n) >= 32]
    etypes = {"VBUS": "passive", "3V3": "passive", "3V3_EN": "passive", "ADC_VREF": "passive",
              "RUN": "passive", "SWCLK": "passive", "SWDIO": "passive", "BOOTSEL": "passive",
              "USB_DP": "passive", "USB_DM": "passive"}
    for name in ["VBUS", "3V3", "3V3_EN", "ADC_VREF", "RUN", "BOOTSEL", "SWCLK", "SWDIO", "USB_DP", "USB_DM"]:
        right.append((g["pads"][name], name, etypes[name]))
    # GND is power_in (Task 9), so ERC requires the module's ground to be driven.
    for pad in g["gnd_pads"]:
        right.append((pad, "GND", "power_in"))
    sym = build_ic(
        "PGA2350", "U", "PGA2350",
        "Pimoroni PGA2350 (PIM722): RP2350B, 16 MB flash, 8 MB PSRAM, 3.3 V regulator, "
        "25.4 mm square, 64 pins at 2.54 mm. Pin numbers are the pad names of the Pimoroni "
        "schematic's connector U$1. GND pads A1, A10, B2, B9, J1, J10 are read from "
        "Pimoroni's pinout diagram (part-selection.md s14.1) and typed power_in. GP47 is the "
        "PSRAM chip-select by a cuttable trace: not free. Power and control pads are "
        "passive: the module regulates internally.",
        "RP2350B PGA2350 Pimoroni module",
        g["url"], left, right, half_w=10.16,
    )
    return sym, left, right


# ---------------------------------------------------------------------------
# 2. ADS131M02, TSSOP-20 (PW). Pins 1-10 left top-down, 20-11 right top-down.
# ---------------------------------------------------------------------------
_ADS131_TYPES = {
    "AVDD": "power_in", "AGND": "power_in", "DGND": "power_in", "DVDD": "power_in",
    "AIN0P": "input", "AIN0N": "input", "AIN1N": "input", "AIN1P": "input",
    "SYNC_RESET": "input", "CS": "input", "SCLK": "input", "DIN": "input", "CLKIN": "input",
    # DOUT is high impedance while CS is high (SBAS853A s8.5.1.1): tri_state, so the MISO it
    # shared with another ADC (ruling R18, until R123) passes ERC. Task 11.
    "DRDY": "output", "DOUT": "tri_state", "CAP": "passive",
}


def sym_ads131m02(p: dict) -> tuple[str, list[Pin], list[Pin]]:
    g = p["ads131m02"]
    named = dict((n, nm) for n, nm in _by_number(g["pins_tssop"]))
    for nc in g["nc_pins_tssop"]:
        named[str(nc)] = "NC"
    pins = {n: (n, nm, "no_connect" if nm == "NC" else _ADS131_TYPES[nm]) for n, nm in named.items()}
    assert sorted(pins, key=int) == [str(i) for i in range(1, 21)]
    left = [pins[str(i)] for i in range(1, 11)]
    right = [pins[str(i)] for i in range(20, 10, -1)]
    sym = build_ic(
        "ADS131M02", "U", "ADS131M02IPWR",
        "TI ADS131M02 two-channel 24-bit simultaneous-sampling delta-sigma ADC, TSSOP-20 "
        "(SBAS853A). ch1, the mass module. Pins 7-10 are no-connect. SPI mode 1.",
        "ADC delta-sigma 24-bit ADS131M02", g["url"], left, right,
    )
    return sym, left, right


# ---------------------------------------------------------------------------
# 3. TLV3201, SOT-23-5 (DBV).
# ---------------------------------------------------------------------------
def sym_tlv3201(p: dict) -> tuple[str, list[Pin], list[Pin]]:
    g = p["tlv3201"]
    n = {name: str(num) for name, num in g["pins_dbv"].items()}
    left = [(n["INP"], "INP", "input"), (n["INN"], "INN", "input")]
    right = [(n["VCC"], "VCC", "power_in"), (n["OUT"], "OUT", "output"), (n["GND"], "GND", "power_in")]
    sym = build_ic(
        "TLV3201", "U", "TLV3201AIDBVR",
        "TI TLV3201 push-pull output comparator, SOT-23-5 (SBOS561C). Pin 3 is the "
        "non-inverting input (INP), pin 4 the inverting (INN).",
        "comparator TLV3201", g["url"], left, right, half_w=7.62,
    )
    return sym, left, right


# ---------------------------------------------------------------------------
# 4. CDC6CE008192ADLER, VSON-4: OE 1, GND 2, CLK 3, VDD 4.
# ---------------------------------------------------------------------------
def sym_cdc6c(p: dict) -> tuple[str, list[Pin], list[Pin]]:
    g = p["cdc6c_8m192"]
    n = {name: str(num) for name, num in g["pins"].items()}
    left = [(n["OE"], "OE", "input"), (n["GND"], "GND", "power_in")]
    right = [(n["VDD"], "VDD", "power_in"), (n["CLK"], "CLK", "output")]
    sym = build_ic(
        "CDC6CE008192", "X", "CDC6CE008192ADLER",
        "TI CDC6C 8.192 MHz LVCMOS oscillator, 3.2 x 2.5 mm VSON-4 (SNAS843D). The 'E' "
        "option: OE active high or NC. Clocks the ADS131M02 CLKIN.",
        "oscillator 8.192 MHz CDC6C", g["url"], left, right, half_w=7.62,
    )
    return sym, left, right


# ---------------------------------------------------------------------------
# 5. AO3400A, SOT-23: G 1, S 2, D 3, from datasheet_params.ao3400a.pins.
# ---------------------------------------------------------------------------
def sym_ao3400a(p: dict) -> tuple[str, list[Pin], list[Pin]]:
    g = p["ao3400a"]
    n = {name: str(num) for name, num in g["pins"].items()}
    left = [(n["G"], "G", "input")]
    right = [(n["D"], "D", "passive"), (n["S"], "S", "passive")]
    sym = build_ic(
        "AO3400A", "Q", "AO3400A",
        "AOS AO3400A 30 V N-channel MOSFET, SOT-23 (Rev 3.1). Stands in for the stock "
        "Transistor_FET:AO3400A, which Sch.place() cannot extract. Pin order from the "
        "datasheet's SOT-23 top-view drawing (pin-1 dot beside G): 1 G, 2 S, 3 D, "
        "as datasheet-params.toml [ao3400a] pins.",
        "nmos mosfet AO3400A", g["url"], left, right, half_w=5.08,
    )
    return sym, left, right


# ---------------------------------------------------------------------------
# 6. HFBR-1414TZ / HFBR-2412TZ, threaded-ST 820 nm transmitter and 5 MBd receiver.
#    Ported from wl-sync, hardware/gen/gen_wl_sync_lib.py lines 1105-1135 at
#    sha 0567003ec5b5712f661c455a0b927e596c1f1f91. Pin numbers and names are read from
#    datasheet-params.toml [hfbr_1414tz].pins / [hfbr_2412tz].pins (Broadcom AV02-0176EN p.19 and
#    p.25) instead of retyped; pins 1, 4, 5 and 8 are the data sheet's NC pins, electrically
#    connected to each other (and to the port on the C and M options), so they carry the data
#    sheet's name NC where wl-sync called them PORT. The footprints are
#    gen_xarcade_footprints.build_hfbr_st.
# ---------------------------------------------------------------------------
def _hfbr_pins(pins: dict, types: dict) -> tuple[list[Pin], list[Pin]]:
    """Left: the signal pins in data-sheet order of `types`; right: the NC pins 1, 4, 5, 8."""
    num = lambda v: [v] if isinstance(v, int) else list(v)  # noqa: E731
    left = [(str(n), key.upper(), types[key]) for key, v in pins.items() if key != "nc" for n in num(v)]
    order = sorted(left, key=lambda t: list(types).index(t[1].lower()) * 10 + int(t[0]))
    right = [(str(n), "NC", "passive") for n in pins["nc"]]
    return order, right


def sym_hfbr_1414tz(p: dict) -> tuple[str, list[Pin], list[Pin]]:
    g = p["hfbr_1414tz"]
    left, right = _hfbr_pins(g["pins"], {"anode": "passive", "cathode": "passive"})
    sym = build_ic(
        "HFBR-1414TZ", "U", "HFBR-1414TZ",
        "Broadcom HFBR-1414TZ 820 nm LED transmitter, threaded ST port. Anode 2/6/7, cathode 3; "
        "1/4/5/8 NC (connected to each other). AV02-0176EN p.19.",
        "fiber optic transmitter ST Broadcom", g["url"], left, right,
    )
    return sym, left, right


def sym_hfbr_2412tz(p: dict) -> tuple[str, list[Pin], list[Pin]]:
    g = p["hfbr_2412tz"]
    left, right = _hfbr_pins(g["pins"], {"vcc": "power_in", "common": "power_in", "data": "open_collector"})
    sym = build_ic(
        "HFBR-2412TZ", "U", "HFBR-2412TZ",
        "Broadcom HFBR-2412TZ 5 MBd TTL receiver, open-collector DATA (6), threaded ST port. VCC 2, "
        "COMMON 3/7, 100 nF from pin 2 to pin 3; 1/4/5/8 NC (connected to each other). "
        "AV02-0176EN p.25.",
        "fiber optic receiver ST Broadcom", g["url"], left, right,
    )
    return sym, left, right


# ---------------------------------------------------------------------------
# 7. TPS7B8150DRV, the +5V_FIB regulator (ruling R83): KiCad's stock symbol, flattened, with
#    pin 1 (IN) typed passive. Read from the installed library at generation time, so the
#    copy carries KiCad's own pins, graphics and footprint.
# ---------------------------------------------------------------------------
TPS7B8150_STOCK = ("Regulator_Linear", "TPS7B8150DRV")
TPS7B8150_DESCRIPTION = (
    "IN typed passive: +12V has no on-board driver (it enters through J4, the PTC and the "
    "Schottky, all passive), and the house allows no PWR_FLAG "
    "(test_no_power_flags_or_power_symbols_anywhere). Otherwise KiCad's stock symbol.")


def sym_tps7b8150drv(p: dict) -> tuple[str, list[Pin], list[Pin]]:
    import re
    lib, name = TPS7B8150_STOCK
    block = _kicad_sch_lib.extract_symbol(lib, name)
    head = f'(symbol "{lib}:{name}"'
    assert block.startswith(head) and "(extends" not in block
    block = "\t" + block.replace(head, f'(symbol "{name}"', 1)
    # pin 1, IN: the only change
    at = block.index('(name "IN"')
    pin = block.rindex("(pin ", 0, at)
    assert block.startswith("(pin power_in line", pin), block[pin:pin + 40]
    assert re.match(r'\(name "IN"(?:.|\n)*?\(number "1"', block[at:]), "IN is not pin 1"
    block = block[:pin] + "(pin passive line" + block[pin + len("(pin power_in line"):]
    block, n = re.subn(r'(\(property "Description" )"[^"]*"',
                       lambda m: f'{m.group(1)}"{_esc(TPS7B8150_DESCRIPTION)}"', block, count=1)
    assert n == 1
    pins = unit_pins(block, name, 1)
    left = [(q.number, q.name, q.etype) for q in pins.values()]
    return block, left, []


# ---------------------------------------------------------------------------
# 8. CP2105-F01-GM, QFN-24, from datasheet_params.cp2105.pins_qfn24 (Table 7, Figure 2).
# ---------------------------------------------------------------------------
_CP2105_TYPES = {
    "GND": "power_in", "EP": "power_in", "VIO": "power_in", "VDD": "power_out",
    "REGIN": "passive", "VBUS": "passive", "RST": "bidirectional", "D_P": "bidirectional",
    "D_N": "bidirectional", "TXD_ECI": "output", "RTS_ECI": "output", "TXD_SCI": "output",
    "RTS_SCI": "output", "RXD_ECI": "input", "CTS_ECI": "input", "RXD_SCI": "input",
    "CTS_SCI": "input", "SUSPEND_SCI": "bidirectional", "SUSPEND_ECI": "bidirectional",
    "NC_VPP": "passive", **{f"GPIO{i}_SCI": "bidirectional" for i in range(3)},
    **{f"GPIO{i}_ECI": "bidirectional" for i in range(2)},
}


def sym_cp2105(p: dict) -> tuple[str, list[Pin], list[Pin]]:
    g = p["cp2105"]
    n = {name: str(num) for name, num in g["pins_qfn24"].items()}
    assert set(n) == set(_CP2105_TYPES) and sorted(map(int, n.values())) == list(range(1, 26))
    pin = lambda name: (n[name], name, _CP2105_TYPES[name])  # noqa: E731
    left = [pin(k) for k in ("REGIN", "VBUS", "VDD", "VIO", "RST", "D_P", "D_N", "SUSPEND_SCI",
                             "SUSPEND_ECI", "NC_VPP", "GND", "EP")]
    right = [pin(k) for k in ("TXD_ECI", "RXD_ECI", "RTS_ECI", "CTS_ECI", "GPIO0_ECI", "GPIO1_ECI",
                              "TXD_SCI", "RXD_SCI", "RTS_SCI", "CTS_SCI", "GPIO0_SCI", "GPIO1_SCI",
                              "GPIO2_SCI")]
    sym = build_ic(
        "CP2105", "U", "CP2105-F01-GM",
        "Silicon Labs CP2105 USB to two UARTs, QFN-24 4 x 4 mm (data sheet Rev. 1.2, Table 7). "
        "ECI is the Enhanced interface (holds a line break), SCI the Standard. EP is the centre pad.",
        "USB UART bridge CP2105", g["url"], left, right, half_w=12.7,
    )
    return sym, left, right


_BUILDERS = {
    "PGA2350": sym_pga2350,
    "ADS131M02": sym_ads131m02,
    "TLV3201": sym_tlv3201,
    "CDC6CE008192": sym_cdc6c,
    "AO3400A": sym_ao3400a,
    "HFBR-1414TZ": sym_hfbr_1414tz,
    "HFBR-2412TZ": sym_hfbr_2412tz,
    "TPS7B8150DRV": sym_tps7b8150drv,
    "CP2105": sym_cp2105,
}
_SYMBOL_NAMES = list(_BUILDERS)


def build_all() -> dict[str, tuple[str, list[Pin], list[Pin]]]:
    p = load_params()
    return {name: fn(p) for name, fn in _BUILDERS.items()}


# Pin count each symbol must carry.
_EXPECTED_PIN_COUNTS = {"PGA2350": 64, "ADS131M02": 20, "TLV3201": 5, "CDC6CE008192": 4, "AO3400A": 3,
                        "HFBR-1414TZ": 8, "HFBR-2412TZ": 8, "TPS7B8150DRV": 7, "CP2105": 25}


def self_check(built: dict | None = None) -> None:
    """Round-trip every symbol through kicad_sch.py's own parser (the one place() uses)."""
    built = built or build_all()
    for name, (block, left, right) in built.items():
        assert block.startswith(f'\t(symbol "{name}"'), f"{name}: malformed header"
        pins = unit_pins(block, name, 1)
        assert len(pins) == _EXPECTED_PIN_COUNTS[name], (
            f"{name}: {len(pins)} pins, expected {_EXPECTED_PIN_COUNTS[name]}")
        assert len(pins) == len(left) + len(right), f"{name}: duplicate pin numbers"


def library_text() -> str:
    built = build_all()
    self_check(built)
    header = (
        "(kicad_symbol_lib\n"
        "\t(version 20251024)\n"
        '\t(generator "kicad_symbol_editor")\n'
        '\t(generator_version "10.0")\n'
    )
    return header + "\n".join(b for b, _, _ in built.values()) + "\n)\n"


def main() -> None:
    text = library_text()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text)
    print(f"wrote {OUT} ({len(text)} bytes), {len(_SYMBOL_NAMES)} symbols")
    for name in _SYMBOL_NAMES:
        print(f"  - {name}: {_EXPECTED_PIN_COUNTS[name]} pins")


if __name__ == "__main__":
    main()
