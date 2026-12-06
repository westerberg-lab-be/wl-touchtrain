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

P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
SHEET = "pi_mcu.kicad_sch"

# The plan's pin-map contract, retyped here on purpose (docs/superpowers/plans/
# 2026-12-06-carrier-and-bridge.md, "Pin maps (contract)").
PLAN_MCU = {**{n: f"CODE{n}" for n in range(16)}, 16: "STROBE", 17: "DOSE_MCU", 18: "DOSE_OE",
            19: "WITNESS", 20: "BARCODE", 21: "ADC_DRDY", 22: "ADC_SYNC_RST_N", 23: "LC_CS_N",
            24: "LC_DRDY", 32: "ADC_MISO", 33: "ADC_CS_N", 34: "ADC_SCLK", 35: "ADC_MOSI",
            36: "LIGHT_R", 37: "LIGHT_G", 38: "LIGHT_A"}
PLAN_PI = {**{n: f"CODE{n}" for n in range(16)}, 16: "STROBE", 17: "BARCODE", 20: "PD_COMP",
           22: "RWD_CMD", 23: "WITNESS", 24: "LICK", 25: "ADC_DRDY", 27: "CAM_FRAME"}
PLAN_NETS = ({"+12V", "+5V", "+3V3", "GND"} | {f"CODE{n}" for n in range(16)} | {"STROBE"}
             | {"DOSE_MCU", "DOSE_OE", "DOSE_5V", "RWD_CMD", "WITNESS", "BARCODE"}
             | {"PD_COMP", "LICK", "CAM_FRAME"}
             | {"ADC_DRDY", "ADC_SCLK", "ADC_MOSI", "ADC_MISO", "ADC_CS_N", "ADC_SYNC_RST_N",
                "LC_CS_N", "LC_DRDY"}
             | {"LIGHT_R", "LIGHT_G", "LIGHT_A"} | {"USB_DP", "USB_DM", "VBUS_HOST"})


@pytest.fixture(scope="module")
def nl():
    return netlist()


@pytest.fixture(scope="module")
def u(nl):
    refs = nl.refs("wl-touchtrain:PGA2350")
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
        want = f"{net}_MCU" if gpio <= 16 else net
        assert nl.net_of(u, pad(gpio)) == want, gpio


def test_every_pi_gpio_in_the_table_is_on_its_net(nl, pi):
    for gpio, net in g.PI_GPIO_NETS.items():
        assert nl.net_of(pi, str(phys(gpio))) == net, gpio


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
    # The Pi's 3V3 and the module's own 3V3 output are regulators: neither joins +3V3.
    for p in P["rpi_header"]["pins_3v3"]:
        assert nl.net_of(pi, str(p)).startswith("unconnected-")
    assert nl.net_of(u, P["pga2350"]["pads"]["3V3"]).startswith("unconnected-")


# --- USB -------------------------------------------------------------------

@pytest.fixture(scope="module")
def usb(nl):
    refs = nl.refs("Connector:USB_C_Receptacle_USB2.0_16P")
    assert len(refs) == 1
    return refs[0]


def test_usb_data_goes_straight_to_the_module(nl, u, usb):
    pads = P["pga2350"]["pads"]
    assert nl.nets["USB_DP"] == {(u, pads["USB_DP"]), (usb, "A6"), (usb, "B6")}
    assert nl.nets["USB_DM"] == {(u, pads["USB_DM"]), (usb, "A7"), (usb, "B7")}


@pytest.mark.parametrize("cc", ["A5", "B5"])
def test_each_cc_pin_has_its_own_rd_to_gnd(nl, usb, cc):
    net = nl.net_of(usb, cc)
    (r,) = [ref for ref, _ in nl.nets[net] if ref != usb]
    assert len(nl.nets[net]) == 2
    assert nl.comps[r] == ("5.1k", "Device:R")
    assert P["usb_typec"]["rd_kohm"] == 5.1
    other = "2" if (r, "1") in nl.nets[net] else "1"
    assert nl.net_of(r, other) == "GND"


def test_vbus_host_never_reaches_the_pi_5v(nl, usb):
    """The module runs from the Pi's +5V; the host's VBUS stops at the connector."""
    assert nl.nets["VBUS_HOST"] == {(usb, p) for p in ("A4", "A9", "B4", "B9")}
    for p in ("A1", "A12", "B1", "B12", "SH"):
        assert nl.net_of(usb, p) == "GND"


# --- the sheet's nets ------------------------------------------------------

def test_contract_nets_are_the_code_bus_and_usb():
    assert g.CONTRACT_NETS == {f"CODE{n}" for n in range(16)} | {"STROBE", "USB_DP", "USB_DM",
                                                                "VBUS_HOST"}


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
