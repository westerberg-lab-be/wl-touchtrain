"""Plan Task 12: the Pi map, the MCU map and the firmware's pin map agree, everywhere.

Four sources say which GPIO carries which net, and each could drift from the others:

  1. the plan's net table and "Pin maps (contract)" (docs/superpowers/plans/
     2026-12-06-carrier-and-bridge.md);
  2. the generators' own tables (MCU_GPIO_NETS, PI_GPIO_NETS, each sheet's CONTRACT_NETS),
     IMPORTED here, not parsed: MCU_GPIO_NETS is built with comprehensions;
  3. firmware/target/pins.h, which is what the RP2350 actually drives;
  4. KiCad's own netlist of the whole carrier, which is what will be built.

Each test below reads (4) and compares it with one of the others. The Pi map is the brief's
dict, typed out verbatim: it is the recorder's view of the board (wl-sync's kiosk profile
captures every Pi GPIO, mapped or not, and expects zero edges at idle on the unmapped ones).
Being typed, it is held to wl-sync's own KIOSK profile where a ../wl-sync checkout exists
(test_pi_map_is_wl_syncs_kiosk_profile).
"""
import ast
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SYNC = REPO.parent / "wl-sync"
sys.path.insert(0, str(REPO / "hardware" / "gen"))
sys.path.insert(0, str(REPO / "tests"))

import check_carrier_netlist as chk  # noqa: E402
import gen_carrier_pi_mcu  # noqa: E402
from carrier_netlist import netlist  # noqa: E402

# The brief's Step 1, verbatim.
BRIEF_PI_MAP = {**{i: f"CODE{i}" for i in range(16)}, 16: "STROBE", 17: "BARCODE",
                20: "PD_COMP", 22: "RWD_CMD", 23: "WITNESS", 24: "LICK", 25: "ADC_DRDY",
                27: "CAM_FRAME"}


@pytest.fixture(scope="module")
def nl():
    return netlist()


# --- the net table ----------------------------------------------------------------

def test_contract_union_is_exactly_the_table(nl):
    """The five sheets' CONTRACT_NETS, unioned, are exactly the plan's net table: no sheet
    owns a name another sheet owns, every name has an owner, and every name is a real net
    on the board with at least two nodes."""
    table = chk.plan_net_table()
    assert len(table) == 45, sorted(table)          # 4 + 17 + 6 + 3 + 8 + 3 + 4
    # The fibre revision (carrier-fibre plan Task 3): WITNESS_IN (reward's, now shared with the
    # fibre sheet's receiver) and +5V_FIB (the fibre sheet's). The 2026-12-06 plan's table is a
    # record of that plan, so the two are added here rather than to it.
    # Board revision 2: the load cell's nets are gone (R123), LICK_MOD has come (R129), and
    # the module's own 3.3 V reaches the reward sheet (R134).
    table = (table | {"WITNESS_IN", "+5V_FIB", "LICK_MOD", "MCU_3V3"}) - {"LC_CS_N", "LC_DRDY"}
    owned = chk.contract_nets_by_sheet()
    assert sorted(owned) == ["fibre", "pi_mcu", "power_light", "reward", "scales", "sensors"]
    union: set[str] = set()
    for sheet, names in owned.items():
        assert not (union & names), f"{sheet} owns names another sheet owns: {union & names}"
        union |= names
    assert union == table, f"missing {sorted(table - union)}, extra {sorted(union - table)}"
    for name in table:
        assert len(nl.nets.get(name, ())) >= 2, f"{name}: not a joined net on the board"


def test_every_consumed_net_is_owned_by_another_sheet():
    owned = chk.contract_nets_by_sheet()
    for sheet, consumed in chk.consumed_nets_by_sheet().items():
        others = set().union(*(v for k, v in owned.items() if k != sheet))
        assert consumed <= others, f"{sheet} consumes unowned {sorted(consumed - others)}"


# --- the Pi map -------------------------------------------------------------------

def test_pi_gpio_map_matches_spec_6_2(nl):
    """Pi header pin -> net, read from KiCad's netlist, against the brief's dict."""
    assert chk.pi_map(nl) == BRIEF_PI_MAP
    assert gen_carrier_pi_mcu.PI_GPIO_NETS == BRIEF_PI_MAP


# wl-sync's slot names for the kiosk's lines, against our net names: the interface note's §8
# table (docs/wl-xcon-interface-note.md), which reads the names from wl-sync's KIOSK profile.
SYNC_NAME_TO_NET = {**{f"evt_d{i}": f"CODE{i}" for i in range(16)}, "evt_strobe": "STROBE",
                    "barcode_out": "BARCODE", "pd1_comp": "PD_COMP", "rwd_cmd": "RWD_CMD",
                    "rwd_dlvr": "WITNESS", "lick": "LICK", "scale_drdy": "ADC_DRDY",
                    "cam_frame_beh": "CAM_FRAME"}


def _sync_kiosk_map(src: str) -> dict[str, int]:
    """wl-sync's KIOSK profile, name -> GPIO, from the text of its wl_sync/pins.py, without
    importing wl-sync. Only the constants the profile is built from are evaluated: the pin
    numbers, FIXED_SLOTS (a dict display with a comprehension) and the mapping passed to
    `_profile("kiosk", ...)`. Nothing else in the file runs, and only `range` is a builtin."""
    tree = ast.parse(src)
    wanted = {"CODE_DATA_BASE", "CODE_DATA_COUNT", "CODE_STROBE_PIN", "BARCODE_PIN",
              "FIXED_SLOTS"}
    body: list[ast.stmt] = []
    kiosk = None
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = {t.id for t in targets if isinstance(t, ast.Name)}
            if names & wanted:            # an annotation is dropped, never evaluated
                body.append(ast.Assign(targets=targets, value=node.value))
            if "KIOSK" in names:
                call = node.value
                assert isinstance(call, ast.Call) and getattr(call.func, "id", "") == "_profile"
                assert isinstance(call.args[0], ast.Constant) and call.args[0].value == "kiosk"
                kiosk = call.args[1]
    assert kiosk is not None, "no KIOSK = _profile('kiosk', ...) in wl_sync/pins.py"
    body.append(ast.Assign(targets=[ast.Name("KIOSK_MAP", ast.Store())], value=kiosk))
    module = ast.fix_missing_locations(ast.Module(body=body, type_ignores=[]))
    ns: dict = {"__builtins__": {"range": range}}
    exec(compile(module, "wl-sync wl_sync/pins.py (KIOSK)", "exec"), ns)
    return dict(ns["KIOSK_MAP"])


@pytest.mark.parametrize("rev", ["72da929", "origin/main"])
def test_pi_map_is_wl_syncs_kiosk_profile(rev):
    """Drift guard for BRIEF_PI_MAP, which is typed by hand: wl-sync's KIOSK profile
    (wl_sync/pins.py), at the commit the interface note's §8 read and on wl-sync's
    origin/main, names the same GPIOs, each with the net our map puts there. Needs a sibling
    ../wl-sync checkout; without one it skips rather than passes."""
    if not (SYNC / ".git").exists():
        pytest.skip("no ../wl-sync checkout")
    src = subprocess.run(["git", "-C", str(SYNC), "show", f"{rev}:wl_sync/pins.py"],
                         capture_output=True, text=True)
    if src.returncode != 0:
        pytest.skip(f"wl-sync has no {rev} here")
    kiosk = _sync_kiosk_map(src.stdout)
    assert set(kiosk) == set(SYNC_NAME_TO_NET), rev
    assert {gpio: SYNC_NAME_TO_NET[name] for name, gpio in kiosk.items()} == BRIEF_PI_MAP, rev
    # What the profile leaves unnamed is what the carrier leaves unconnected.
    assert set(range(28)) - set(kiosk.values()) == {18, 19, 21, 26}, rev


@pytest.mark.parametrize("gpio", [21, 26])
def test_pi_gpio21_and_gpio26_are_unconnected(nl, gpio):
    """wl-sync's kiosk profile captures GPIO21 and GPIO26 unnamed and expects zero edges at
    idle. Anything on either pin breaks that."""
    assert gpio in chk.pi_unconnected(nl)


def test_every_pi_gpio_not_in_the_map_is_unconnected(nl):
    """All 28 BCM GPIOs are either in the map or touch nothing at all on the carrier."""
    unmapped = set(range(28)) - set(BRIEF_PI_MAP)
    assert unmapped == {18, 19, 21, 26}
    assert chk.pi_unconnected(nl) == unmapped


# --- the MCU map ------------------------------------------------------------------

def test_mcu_map_matches_pins_h(nl):
    """MCU GPIO -> net, read from KiCad's netlist (through the 33 Ohm for GPIO 0-16), equals
    firmware/target/pins.h exactly: every PIN_* define, and nothing pins.h does not name."""
    fw = chk.pins_h_map()
    assert fw[25] == "VBUS_SENSE" and fw[23] == "LICK_MOD" and 24 not in fw
    assert chk.mcu_map(nl) == fw
    assert gen_carrier_pi_mcu.MCU_GPIO_NETS == fw


def test_every_pins_h_define_is_a_wired_mcu_pin(nl):
    """Each `#define PIN_<NAME> <n>u` names net <NAME> on GPIO n (CODE0 opens the 16-line
    bus). A define with no copper, or copper with no define, fails here."""
    defines = chk.pins_h_defines()
    assert len(defines) == 17
    board = chk.mcu_map(nl)
    for name, gpio in defines.items():
        assert board.get(gpio) == name, f"PIN_{name} {gpio}u: board has {board.get(gpio)!r}"


def test_every_mcu_gpio_not_in_pins_h_is_unconnected(nl):
    assert chk.mcu_unconnected(nl) == set(range(48)) - set(chk.pins_h_map())


def test_shared_nets_land_on_the_same_name_at_both_ends(nl):
    """The nets both computers touch (code bus, STROBE, BARCODE, WITNESS, ADC_DRDY) are the
    same name on the MCU map and the Pi map, so the 33 Ohm fold-through and the header pin
    agree about which net they are."""
    mcu, pi = chk.mcu_map(nl), chk.pi_map(nl)
    shared = set(mcu.values()) & set(pi.values())
    assert shared == {f"CODE{n}" for n in range(16)} | {"STROBE", "BARCODE", "WITNESS",
                                                        "ADC_DRDY"}
    for n in range(17):
        assert mcu[n] == pi[n]
