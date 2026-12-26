"""deploy/host's device rules: both ports of the pump's USB chip have fixed names, as the note for wl-xcon
gives them, and ModemManager leaves them alone (R132). deploy/host/tests/run.sh tries the files in Fedora."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = "72-wl-xarcade-pump.rules"


def rules() -> list[dict[str, str]]:
    lines = (ROOT / "deploy" / "host" / "files" / FILE).read_text().splitlines()
    return [dict(re.findall(r'([\w{}]+)\s*\+?={1,2}"([^"]*)"', ln)) for ln in lines if ln and not ln.startswith("#")]


def test_each_port_has_its_name_by_its_interface_and_not_by_its_order():
    ports = {r["ENV{ID_USB_INTERFACE_NUM}"]: r for r in rules() if "ENV{ID_USB_INTERFACE_NUM}" in r}
    assert {n: r["SYMLINK"] for n, r in ports.items()} == {"00": "wl-xarcade-pump-stop", "01": "wl-xarcade-pump-status"}
    for r in ports.values():
        assert (r["SUBSYSTEM"], r["ATTRS{idVendor}"], r["ATTRS{idProduct}"]) == ("tty", "10c4", "ea70")
        assert (r["GROUP"], r["MODE"]) == ("wl-kiosk", "0660")


def test_modem_manager_leaves_both_ports_alone():
    """It writes to a new serial port to see whether it is a modem. On the stop port each byte is light."""
    device = [r for r in rules() if r.get("ENV{DEVTYPE}") == "usb_device"]
    assert [(r["ATTR{idVendor}"], r["ATTR{idProduct}"], r["ENV{ID_MM_DEVICE_IGNORE}"]) for r in device] == [("10c4", "ea70", "1")]
    ports = [r for r in rules() if r["SUBSYSTEM"] == "tty"]
    assert len(ports) == 2 and all(r["ENV{ID_MM_PORT_IGNORE}"] == "1" for r in ports)


def test_the_installer_puts_it_there_and_the_note_names_the_ports():
    assert f'put {FILE} "$lib/udev/rules.d/{FILE}"' in (ROOT / "deploy" / "host" / "install.sh").read_text()
    note = (ROOT / "docs" / "wl-xcon-interface-note.md").read_text()
    for name in ("/dev/wl-xarcade-pump-stop", "/dev/wl-xarcade-pump-status"):
        assert name in note
