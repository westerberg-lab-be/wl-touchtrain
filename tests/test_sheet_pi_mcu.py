"""The pi_mcu sheet (hardware/gen/gen_carrier_pi_mcu.py): the PGA2350, the Pi 5 header, the
code bus between them, and the host USB-C port.

Connectivity is read from KiCad's own netlist of the whole carrier (carrier_netlist.py), not
from the generator's tables, so these tests fail on a mislabelled pin as well as on a wrong
table. The tables themselves are checked against their primary sources: the plan's pin map,
firmware/target/pins.h, and datasheet-params.toml (Pi header numbering, Type-C Rd).
"""
import re
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
sys.path.insert(0, str(REPO / "tests"))

import gen_carrier_pi_mcu as g  # noqa: E402
from carrier_netlist import erc_violations, netlist  # noqa: E402
from kicad_sch import extract_symbol, unit_pins  # noqa: E402
import kicad_sch as _kicad_sch_lib  # noqa: E402
_kicad_sch_lib.LOCAL_SYMDIR = Path(__file__).resolve().parents[1] / "hardware" / "lib"  # ruling R80: our library folder

P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
SHEET = "pi_mcu.kicad_sch"

# The plan's pin-map contract, retyped here on purpose (docs/superpowers/plans/
# 2026-12-06-carrier-and-bridge.md, "Pin maps (contract)").
PLAN_MCU = {**{n: f"CODE{n}" for n in range(16)}, 16: "STROBE", 17: "DOSE_MCU", 18: "DOSE_OE",
            19: "WITNESS", 20: "BARCODE", 21: "ADC_DRDY", 22: "ADC_SYNC_RST_N", 23: "LICK_MOD",
            25: "VBUS_SENSE", 32: "ADC_MISO", 33: "ADC_CS_N", 34: "ADC_SCLK", 35: "ADC_MOSI",
            36: "LIGHT_R", 37: "LIGHT_G", 38: "LIGHT_A"}
PLAN_PI = {**{n: f"CODE{n}" for n in range(16)}, 16: "STROBE", 17: "BARCODE", 20: "PD_COMP",
           22: "RWD_CMD", 23: "WITNESS", 24: "LICK", 25: "ADC_DRDY", 27: "CAM_FRAME"}
PLAN_NETS = ({"+12V", "+5V", "+3V3", "GND"} | {f"CODE{n}" for n in range(16)} | {"STROBE"}
             | {"DOSE_MCU", "DOSE_OE", "DOSE_5V", "RWD_CMD", "WITNESS", "BARCODE"}
             | {"PD_COMP", "LICK", "CAM_FRAME"}
             | {"ADC_DRDY", "ADC_SCLK", "ADC_MOSI", "ADC_MISO", "ADC_CS_N", "ADC_SYNC_RST_N"}
             | {"LIGHT_R", "LIGHT_G", "LIGHT_A"} | {"USB_DP", "USB_DM", "VBUS_HOST", "VBUS_SENSE"}
             # The fibre revision (carrier-fibre plan Task 3; R77, R82): WITNESS_IN now joins the
             # reward sheet to the fibre sheet, which owns +5V_FIB.
             | {"WITNESS_IN", "+5V_FIB"}
             # Board revision 2 (R123, R129): the load cell's two nets are gone, the lick
             # sensor's flicker has come.
             | {"LICK_MOD"}
             # R134: the module's own 3.3 V holds WITNESS up on the reward sheet.
             | {"MCU_3V3"})


@pytest.fixture(scope="module")
def nl():
    return netlist()


@pytest.fixture(scope="module")
def u(nl):
    refs = nl.refs("wl-xarcade:PGA2350")
    assert len(refs) == 1
    return refs[0]


@pytest.fixture(scope="module")
def pi(nl):
    refs = nl.refs("Connector:Raspberry_Pi_4")
    assert len(refs) == 1
    return refs[0]


def pad(gpio: int) -> str:
    return P["pga2350"]["gpio_pads"][str(gpio)]


def phys(gpio: int) -> int:
    return P["rpi_header"]["gpio_pins"][str(gpio)]


# --- the tables ------------------------------------------------------------

def test_pin_tables_are_the_plans():
    assert g.MCU_GPIO_NETS == PLAN_MCU
    assert g.PI_GPIO_NETS == PLAN_PI


def test_pin_table_agrees_with_firmware_pins_h():
    text = (REPO / "firmware" / "target" / "pins.h").read_text()
    defs = {m[0]: int(m[1]) for m in re.findall(r"#define PIN_(\w+) (\d+)u", text)}
    want = {net: gpio for gpio, net in g.MCU_GPIO_NETS.items() if not net.startswith("CODE")}
    assert {k: v for k, v in defs.items() if k != "CODE0"} == want
    assert defs["CODE0"] == 0 and all(g.MCU_GPIO_NETS[n] == f"CODE{n}" for n in range(16))


def test_stock_pi_symbol_numbering_matches_raspberry_pis_own_figure():
    """Connector:Raspberry_Pi_4 against the Pi 5's header as Raspberry Pi documents it
    (datasheet-params.toml [rpi_header]): every BCM GPIO, and the power pins."""
    pins = unit_pins(extract_symbol("Connector", "Raspberry_Pi_4"), "Raspberry_Pi_4", 1)
    for gpio, pin in P["rpi_header"]["gpio_pins"].items():
        assert re.search(rf"GPIO{int(gpio):02d}(\b|/|$)", pins[str(pin)].name), (gpio, pin)
    assert len(P["rpi_header"]["gpio_pins"]) == 28
    for pin in P["rpi_header"]["pins_5v"]:
        assert pins[str(pin)].name == "5V"
    for pin in P["rpi_header"]["pins_3v3"]:
        assert pins[str(pin)].name == "3V3"
    for pin in P["rpi_header"]["pins_gnd"]:
        assert pins[str(pin)].name == "GND"
    assert len(pins) == 40


# --- the code bus ----------------------------------------------------------

@pytest.mark.parametrize("n", range(17))
def test_code_line_joins_mcu_pin_n_to_pi_pin_n_through_33_ohm(nl, u, pi, n):
    net = "STROBE" if n == 16 else f"CODE{n}"
    mcu_net = nl.net_of(u, pad(n))
    assert mcu_net == f"{net}_MCU"
    (r,) = [ref for ref, _ in nl.nets[mcu_net] if ref != u]
    assert nl.comps[r] == ("33", "Device:R")
    assert nl.nets[mcu_net] == {(u, pad(n)), (r, "1")}
    pi_side = {(r, "2"), (pi, str(phys(n)))}
    if n == 16:
        # Ruling R30: one 10 kOhm pull-down at the Pi side of STROBE's 33 Ohm.
        extra = nl.nets[net] - pi_side
        assert len(extra) == 1
        ((rpd, pin),) = extra
        assert nl.comps[rpd] == ("10k", "Device:R")
        assert nl.net_of(rpd, "2" if pin == "1" else "1") == "GND"
    else:
        assert nl.nets[net] == pi_side


# --- every other pin -------------------------------------------------------

def test_every_mcu_gpio_in_the_table_is_on_its_net(nl, u):
    for gpio, net in g.MCU_GPIO_NETS.items():
        want = f"{net}_MCU" if gpio <= 16 or net == "LICK_MOD" else net
        assert nl.net_of(u, pad(gpio)) == want, gpio


def test_every_pi_gpio_in_the_table_is_on_its_net(nl, pi):
    for gpio, net in g.PI_GPIO_NETS.items():
        assert nl.net_of(pi, str(phys(gpio))) == net, gpio


def test_the_flicker_leaves_gpio23_through_330_ohm(nl, u):
    """R129: GPIO23 -> 330 Ohm -> LICK_MOD, and nothing else at the pad. A wire of the front
    module's cable that touches FM_5V then drives at most 5.25 V / 330 Ohm = 16 mA into a pad
    held LOW, and a pad left an input takes it (FT, 5.5 V with IOVDD up)."""
    r = P["design"]["lick_mod_series_ohm"]
    ((ref, pin),) = nl.nets["LICK_MOD_MCU"] - {(u, pad(23))}
    assert nl.comps[ref] == (f"{r:g}", "Device:R") and r == 330
    assert nl.net_of(ref, "2" if pin == "1" else "1") == "LICK_MOD"
    assert P["rp2350"]["ft_gpio_first"] <= 23 <= P["rp2350"]["ft_gpio_last"]
    assert P["design"]["vbus_max_v"] <= P["rp2350"]["vpin_ft_max_v_iovdd_3v3"]


def test_unused_mcu_and_pi_gpios_are_unconnected(nl, u, pi):
    for gpio, p in P["pga2350"]["gpio_pads"].items():
        if int(gpio) not in g.MCU_GPIO_NETS:
            assert nl.net_of(u, p).startswith("unconnected-"), gpio
    for gpio, p in P["rpi_header"]["gpio_pins"].items():
        if int(gpio) not in g.PI_GPIO_NETS:
            assert nl.net_of(pi, str(p)).startswith("unconnected-"), gpio


def test_power_the_module_from_the_pi_5v_and_never_tie_the_pi_3v3(nl, u, pi):
    assert nl.net_of(u, P["pga2350"]["pads"]["VBUS"]) == "+5V"
    for p in P["pga2350"]["gnd_pads"]:
        assert nl.net_of(u, p) == "GND"
    for p in P["rpi_header"]["pins_5v"]:
        assert nl.net_of(pi, str(p)) == "+5V"
    for p in P["rpi_header"]["pins_gnd"]:
        assert nl.net_of(pi, str(p)) == "GND"
    # The Pi's 3V3 and the module's own 3V3 output are regulators: neither joins +3V3. The
    # module's feeds two pull-ups and nothing else: RUN's here, WITNESS's on the reward sheet (R128, R134).
    for p in P["rpi_header"]["pins_3v3"]:
        assert nl.net_of(pi, str(p)).startswith("unconnected-")
    v3 = nl.net_of(u, P["pga2350"]["pads"]["3V3"])
    others = {(nl.comps[r], nl.net_of(r, "2" if p == "1" else "1"))
              for r, p in nl.nets[v3] - {(u, P["pga2350"]["pads"]["3V3"])}}
    assert v3 == "MCU_3V3" and len(nl.nets[v3]) == 3
    assert others == {(("10k", "Device:R"), "MCU_RUN"), (("47k", "Device:R"), "WITNESS")}


def test_run_is_held_up_and_its_button_still_resets(nl, u):
    """R128: a long RUN trace with only the chip's ~50 kOhm can catch a spike and reset the MCU in a
    session. 10 kOhm to the module's own 3.3 V and 100 nF at the pad; the RUN button still takes it
    to GND, and BOOTSEL and SWD carry nothing new."""
    pads = P["pga2350"]["pads"]
    parts = {r: nl.comps[r] for r, _ in nl.nets["MCU_RUN"]}
    assert sorted(parts.values()) == sorted([("PGA2350", "wl-xarcade:PGA2350"), ("RUN", "Switch:SW_Push"),
                                             ("10k", "Device:R"), ("100nF X7R", "Device:C")])
    (c,) = [r for r, v in parts.items() if v[1] == "Device:C"]
    assert {nl.net_of(c, "1"), nl.net_of(c, "2")} == {"MCU_RUN", "GND"}
    d = P["design"]
    assert d["run_pullup_kohm"] * d["run_cap_nf"] * 1e-3 <= 1.0      # 1 ms after power or the button
    (sw,) = [r for r, v in nl.comps.items() if v == ("BOOTSEL", "Switch:SW_Push")]
    assert nl.nets["MCU_BOOTSEL"] == {(u, pads["BOOTSEL"]), (sw, "1")}
    (j,) = [r for r, v in nl.comps.items() if v == ("SWD", "Connector_Generic:Conn_01x03")]
    assert nl.nets["MCU_SWCLK"] == {(u, pads["SWCLK"]), (j, "1")}
    assert nl.nets["MCU_SWDIO"] == {(u, pads["SWDIO"]), (j, "3")}


# --- USB -------------------------------------------------------------------

@pytest.fixture(scope="module")
def usb(nl):
    # The fibre sheet's status port (carrier-fibre Task 4) is a second receptacle: this sheet's one.
    refs = [r for r in nl.refs("Connector:USB_C_Receptacle_USB2.0_16P")
            if nl.sheet_of[r] == "pi_mcu.kicad_sch"]
    assert len(refs) == 1
    return refs[0]


@pytest.fixture(scope="module")
def usb_esd(nl):
    (e,) = [r for r in nl.refs("Power_Protection:TPD2E2U06DRL")
            if nl.sheet_of[r] == "pi_mcu.kicad_sch"]
    return e


TPD = {k: str(v) for k, v in P["tpd2e2u06"]["pins_drl"].items()}


def test_usb_data_goes_straight_to_the_module(nl, u, usb, usb_esd):
    """No series part: the receptacle, the module and the ESD array (R46) only."""
    pads = P["pga2350"]["pads"]
    assert nl.nets["USB_DP"] == {(u, pads["USB_DP"]), (usb, "A6"), (usb, "B6"),
                                 (usb_esd, TPD["IO1"])}
    assert nl.nets["USB_DM"] == {(u, pads["USB_DM"]), (usb, "A7"), (usb, "B7"),
                                 (usb_esd, TPD["IO2"])}


def test_usb_esd_is_a_low_capacitance_array_to_gnd(nl, usb_esd):
    """R46: TPD2E2U06DRLR. 1.9 pF max per line is nothing to 12 Mb/s full speed; VRWM 5.5 V
    is above the 3.6 V a USB 2.0 data line can reach."""
    t = P["tpd2e2u06"]
    assert nl.comps[usb_esd] == ("TPD2E2U06DRLR", "Power_Protection:TPD2E2U06DRL")
    assert nl.net_of(usb_esd, TPD["GND"]) == "GND"
    for nc in ("NC1", "NC2"):
        assert nl.net_of(usb_esd, TPD[nc]).startswith("unconnected-")
    assert t["cl_max_pf"] < 5.0 and t["vrwm_v"] > 3.6


@pytest.mark.parametrize("cc", ["A5", "B5"])
def test_each_cc_pin_has_its_own_rd_to_gnd(nl, usb, cc):
    net = nl.net_of(usb, cc)
    (r,) = [ref for ref, _ in nl.nets[net] if ref != usb]
    assert len(nl.nets[net]) == 2
    assert nl.comps[r] == ("5.1k", "Device:R")
    assert P["usb_typec"]["rd_kohm"] == 5.1
    other = "2" if (r, "1") in nl.nets[net] else "1"
    assert nl.net_of(r, other) == "GND"


def divider(nl):
    """(top, bottom) resistors of the VBUS_SENSE divider, read from the netlist."""
    (top,) = [r for r, _ in nl.nets["VBUS_HOST"] if nl.comps[r][1] == "Device:R"]
    (bot,) = [r for r, _ in nl.nets["VBUS_SENSE"]
              if nl.comps[r][1] == "Device:R" and r != top]
    return top, bot


def test_vbus_host_reaches_only_the_receptacle_and_the_sense_divider(nl, usb):
    """The module runs from the Pi's +5V; the host's VBUS goes to the receptacle's pins, the
    top of the VBUS_SENSE divider (ruling R34) and, since ruling R75, its clamp, a T08LC to
    GND, never to +5V."""
    top, _ = divider(nl)
    pins = [p for r, p in nl.nets["VBUS_HOST"] if r == top]
    (clamp,) = [r for r, _ in nl.nets["VBUS_HOST"] if nl.comps[r][1] == "Device:D_TVS"]
    assert nl.comps[clamp] == ("CDSOD323-T08LC", "Device:D_TVS")
    c_pin = [p for r, p in nl.nets["VBUS_HOST"] if r == clamp]
    assert nl.net_of(clamp, "2" if c_pin[0] == "1" else "1") == "GND"
    assert nl.nets["VBUS_HOST"] == ({(usb, p) for p in ("A4", "A9", "B4", "B9")}
                                    | {(top, pins[0]), (clamp, c_pin[0])})
    assert "+5V" not in {nl.net_of(r, p) for r, p in nl.nets["VBUS_HOST"]}
    for p in ("A1", "A12", "B1", "B12", "SH"):
        assert nl.net_of(usb, p) == "GND"


def test_vbus_sense_is_the_divider_midpoint_and_the_gpio25_pad(nl, u):
    """Ruling R34: VBUS_HOST -> top -> VBUS_SENSE -> bottom -> GND, and MCU GPIO25."""
    top, bot = divider(nl)
    t_pin = [p for r, p in nl.nets["VBUS_SENSE"] if r == top]
    b_pin = [p for r, p in nl.nets["VBUS_SENSE"] if r == bot]
    assert nl.nets["VBUS_SENSE"] == {(top, t_pin[0]), (bot, b_pin[0]), (u, pad(25))}
    assert nl.net_of(bot, "2" if b_pin[0] == "1" else "1") == "GND"
    d = P["design"]
    assert nl.comps[top] == (f'{d["vbus_sense_top_kohm"]:g}k', "Device:R")
    assert nl.comps[bot] == (f'{d["vbus_sense_bottom_kohm"]:g}k', "Device:R")


def test_vbus_sense_divider_meets_r34_with_1_percent_parts():
    d, r = P["design"], P["rp2350"]
    tol = d["vbus_sense_tol_pct"] / 100
    top, bot = d["vbus_sense_top_kohm"], d["vbus_sense_bottom_kohm"]
    hi = d["vbus_max_v"] * bot * (1 + tol) / (top * (1 - tol) + bot * (1 + tol))
    lo = d["vbus_min_v"] * bot * (1 - tol) / (top * (1 + tol) + bot * (1 - tol))
    assert hi <= 3.3                                 # R34: <= 3.3 V at 5.25 V
    assert hi <= r["vpin_ft_max_v_iovdd_0v"]         # Table 1680: 3.63 V with the MCU unpowered
    assert lo >= r["vih_min_v"]                      # Table 1683: VIH 2.0 V at 4.4 V
    assert 80 <= top + bot <= 150                    # high impedance, ~100 kOhm
    assert r["ft_gpio_first"] <= 25 <= r["ft_gpio_last"]  # GPIO25 is 5 V tolerant (FT)


# --- the sheet's nets ------------------------------------------------------

def test_contract_nets_are_the_code_bus_and_usb():
    assert g.CONTRACT_NETS == {f"CODE{n}" for n in range(16)} | {"STROBE", "MCU_3V3", "USB_DP", "USB_DM",
                                                                "VBUS_HOST", "VBUS_SENSE", "LICK_MOD"}


def test_label_set_is_exactly_contract_plus_consumed_plus_local():
    labels = g.label_names(g.render())
    assert not (g.CONTRACT_NETS & g.CONSUMED_NETS)
    assert not ((g.CONTRACT_NETS | g.CONSUMED_NETS) & g.LOCAL_NETS)
    assert labels == g.CONTRACT_NETS | g.CONSUMED_NETS | g.LOCAL_NETS
    assert g.CONTRACT_NETS | g.CONSUMED_NETS <= PLAN_NETS
    assert not (g.LOCAL_NETS & PLAN_NETS)


def test_every_mcu_and_pi_net_from_another_sheet_is_labelled_here():
    others = {n for n in set(PLAN_MCU.values()) | set(PLAN_PI.values())} - g.CONTRACT_NETS
    assert others <= g.CONSUMED_NETS


def test_sheet_on_disk_carries_this_generators_labels():
    on_disk = (REPO / "hardware" / "carrier" / "sheets" / SHEET).read_text()
    assert g.label_names(on_disk) == g.label_names(g.render())


# --- ERC -------------------------------------------------------------------

def test_root_erc_has_no_errors():
    errors = erc_violations("error")
    assert errors == [], [v["description"] for v in errors]


# --- Task 13: the PGA2350's footprint ------------------------------------------------------

def test_pga2350_footprint_is_the_generated_pad_ring_and_every_pin_has_a_pad(u):
    """Task 13 item 8: the stand-in was no footprint at all. Every symbol pin number (A1..J10)
    must name a pad of wl-xarcade:PGA2350, and the pad count is the module's 64."""
    import kicad_pcb
    import kicad_pcb as _kicad_pcb_lib  # noqa: E402
    _kicad_pcb_lib.LOCAL_FPROOT = Path(__file__).resolve().parents[1] / "hardware" / "lib"  # ruling R80: our library folder
    assert g.FP_PGA2350 == "wl-xarcade:PGA2350"
    pads = kicad_pcb.footprint_pads("wl-xarcade", "PGA2350")
    assert len(pads) == 64
    sym = extract_symbol("wl-xarcade", "PGA2350")
    numbers = {p.number for p in unit_pins(sym, "PGA2350", 1).values()}
    assert numbers <= set(pads), sorted(numbers - set(pads))
    sheet, _ = g.build()
    assert sheet.sch.footprints[u] == "wl-xarcade:PGA2350"


def test_pga2350_holes_take_the_header_pins_it_is_mounted_on():
    """Ruling R57: the module has parts on its underside (Pimoroni's mechanical diagram, the
    second view), so it cannot sit flush. It is mounted on Samtec HTSW-110-07-G-D x 2 and
    HTSW-106-07-G-D x 2 (0.025" = 0.64 mm square posts, 2.54 mm insulator; DigiKey Active
    2026-12-07). Samtec's TSW/HTSW catalog (F-226) recommends a 1.02 +- 0.03 mm hole. The
    four headers' positions are the ring: rows A-B and I-J whole (2 x 10 each), columns 1-2
    and 9-10 over rows C-H (2 x 6 each)."""
    import re
    fp = (REPO / "hardware" / "lib" / "wl-xarcade.pretty" / "PGA2350.kicad_mod").read_text()
    drills = {float(d) for d in re.findall(r"\(drill ([\d.]+)\)", fp)}
    assert drills == {1.02}
    assert "flush" not in fp.lower()
    rows = "ABCDEFGHIJ"
    pads = set(re.findall(r'\(pad "([A-J]\d+)"', fp))
    strips = ({f"{r}{c}" for r in "AB" for c in range(1, 11)}
              | {f"{r}{c}" for r in "IJ" for c in range(1, 11)}
              | {f"{r}{c}" for r in rows[2:8] for c in (1, 2)}
              | {f"{r}{c}" for r in rows[2:8] for c in (9, 10)})
    assert pads == strips and len(strips) == 2 * 20 + 2 * 12
