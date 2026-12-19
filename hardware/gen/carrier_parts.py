"""The carrier's orderable parts: (symbol, value) -> MPN, manufacturer and BOM comment.

Plan Task 13 (review.md SS-001, DS-001, LC-007: "Task 13 adds them when it writes the fab
outputs"). carrier_sheet.Sheet.place() looks every placed part up here and writes the
result as the symbol's MPN, Manufacturer and BOM Comments properties, so the schematic is
the one source of the BOM (kicad-happy's bom skill: "BoM data lives in KiCad schematic
symbol properties"). A part with no row fails the generator: nothing reaches the board
without a buying decision.

Every MPN was looked up in the DigiKey Product Information API v4 on 2026-12-07 and was an
exact match there, with the status given; hardware/carrier/procurement-check.md records the
lookup row by row. An MPN of "" would be a line with no orderable part; procurement-check.md
would list it as a blocker. Since ruling R56 there is none.
"""
from __future__ import annotations

YAGEO_RC = "RC0603FR-07{}L"     # Yageo RC0603, 1 %, 0.1 W thick film

# The PGA2350 fits its 64 holes four ways round, and the other three put the board's +5V (pad
# A3) on GP44, GP28 or GP14. Pimoroni's pinout diagram has A1 (a GND pad) in the corner with GP1
# and GP2 beside it and GP0 just inside; wl-touchtrain.pretty's PGA2350 has its one square pad
# and its silkscreen corner mark there. Said wherever PCBWay reads about U1: here (the BOM
# comment), export_fab.CONSIGNED (PCBWay's own BOM) and procurement-check.md's assembly note.
U1_ORIENTATION = (
    "ORIENTATION: module pad A1 (the corner next to GP0/GP1/GP2) goes to U1's square pad, at the "
    "corner mark on the silkscreen. Any other way round puts +5V on a GPIO and destroys the module")

# (lib:symbol, value): (MPN, Manufacturer, BOM comment)
PARTS: dict[tuple[str, str], tuple[str, str, str]] = {
    # -- capacitors -----------------------------------------------------------------------
    ("Device:C", "10uF 50V X7R"): ("CL32B106KBJNNNE", "Samsung Electro-Mechanics",
                                   "1210, 50 V X7R. Murata GRM32ER71H106KA12L is discontinued"),
    ("Device:C", "1uF X7R"): ("CL10B105KA8NNNC", "Samsung Electro-Mechanics", "0603, 25 V"),
    ("Device:C", "100nF X7R"): ("CL10B104KB8NNNC", "Samsung Electro-Mechanics", "0603, 50 V"),
    ("Device:C", "470nF X7R"): ("CL10B474KO8NNNC", "Samsung Electro-Mechanics",
                                "0603, 16 V: the MCP2221A's VUSB bypass, 0.22-0.47 uF (DS20005565C p.17); "
                                "the top of the range keeps 0.22 uF after X7R derating"),
    ("Device:C", "220nF X7R"): ("CL10B224KO8NNNC", "Samsung Electro-Mechanics", "0603, 16 V"),
    ("Device:C", "22pF C0G 1%"): ("CC0603FRNPO9BN220", "YAGEO",
                                  "TIA Cf: C0G and 1 % are the design, do not substitute X7R"),
    ("Device:C", "10nF C0G"): ("GRM1885C1H103JA01D", "Murata Electronics", "0603 C0G, 50 V"),
    ("Device:C", "470nF C0G"): ("GRM31C5C1E474JE01L", "Murata Electronics",
                                "1206 C0G 25 V; two in parallel are CDIF1 (ruling R56). C0G is the "
                                "design, do not substitute X7R"),
    ("Device:C", "100nF C0G"): ("C3216C0G1H104J160AA", "TDK",
                                "1206: no 100 nF C0G in 0805 was orderable (DigiKey, Newark, "
                                "2026-12-07)"),
    # -- resistors ------------------------------------------------------------------------
    **{("Device:R", v): (YAGEO_RC.format(code), "YAGEO", "0603, 1 %")
       for v, code in [("33", "33R"), ("100", "100R"), ("1k", "1K"), ("3.3k", "3K3"),
                       ("4.7k", "4K7"), ("5.1k", "5K1"), ("7.5k", "7K5"), ("1.8k", "1K8"), ("8.2k", "8K2"),
                       ("10k", "10K"), ("22k", "22K"), ("47k", "47K"), ("68k", "68K"),
                       ("100k", "100K"), ("200k", "200K"), ("220k", "220K")]},
    # The witness receiver's pull-up (contract s2.2, part-selection s17.3): its Value carries the
    # contract's 1 %, as the plan names it. The same 1 % RC0603 as every plain value above.
    # The status receiver's pull-up to the MCP2221A's URx (spec s2.3, part-selection s17.4).
    ("Device:R", "1.8k 1%"): ("RC0603FR-071K8L", "YAGEO", "0603, 1 %"),
    ("Device:R", "680 1%"): ("RC0603FR-07680RL", "YAGEO", "0603, 1 %"),
    ("Device:R", "100 0.1%"): ("RT0603BRD07100RL", "YAGEO", "0603 thin film, 0.1 %"),
    ("Device:R", "10k 0.1%"): ("RT0603BRB0710KL", "YAGEO",
                           "0603 thin film, 0.1 %, 10 ppm/K: the witness pull-up (ruling R71). "
                           "Do not substitute a 1 % part"),
    ("Device:R", "82.5k 0.1%"): ("RT0603BRD0782K5L", "YAGEO", "0603 thin film, 0.1 %"),
    ("Device:R", "22.1k 0.1%"): ("RT0603BRD0722K1L", "YAGEO", "0603 thin film, 0.1 %"),
    ("Device:R", "1k 1% 1W"): ("RC2512FK-071KL", "YAGEO",
                               "2512, 1 W: the camera LED's series resistor dissipates 0.53 W"),
    ("Device:R", "43 1% 1W"): ("RC2512FK-0743RL", "YAGEO",
                               "2512, 1 W standard power ('07' code; '7W' is the 2 W part): the HFBR-1414TZ "
                               "LED resistor, 0.31 W lit (R82). Do not substitute a 1/4 W part"),
    ("Device:R_Potentiometer_Trim", "10k"): ("3314J-1-103E", "Bourns Inc.",
                                             "photodiode threshold trimmer"),
    # -- diodes, fuses, FETs --------------------------------------------------------------
    ("Device:D_Schottky", "MBRS140T3G"): ("MBRS140T3G", "onsemi", ""),
    ("Device:D_TVS", "CDSOD323-T08LC"): ("CDSOD323-T08LC", "Bourns Inc.", "bidirectional"),
    ("Device:D_TVS", "CDSOD323-T24LC"): ("CDSOD323-T24LC", "Bourns Inc.", "bidirectional"),
    ("Device:D_TVS", "ESD321DYAR"): ("ESD321DYAR", "Texas Instruments",
                                     "polarised: pin 1 (the ID band) is GND, footprint pad 1"),
    ("Diode:BAT54S", "BAT54S-7-F"): ("BAT54S-7-F", "Diodes Incorporated", ""),
    ("Diode:BAT54W", "BAT54-7-F"): ("BAT54-7-F", "Diodes Incorporated",
                                    "single BAT54 in SOT-23 (symbol is a stand-in, review K5)"),
    ("Device:Polyfuse", "MF-MSMF050/24X"): ("MF-MSMF050/24X-2", "Bourns Inc.", ""),
    ("Device:Polyfuse", "MF-MSMF014"): ("MF-MSMF014-2", "Bourns Inc.",
                                        "DigiKey status Not For New Designs (2026-12-07)"),
    ("wl-touchtrain:AO3400A", "AO3400A"): ("AO3400A", "Alpha & Omega Semiconductor", ""),
    # -- ICs ------------------------------------------------------------------------------
    ("wl-touchtrain:PGA2350", "PGA2350"): (
        "PIM722", "Pimoroni",
        "CONSIGNED PRE-PINNED (ruling R57): the lab solders 2 x Samtec HTSW-110-07-G-D and "
        "2 x HTSW-106-07-G-D into the module (5.84 mm posts up through it, soldered on its top; "
        "its underside parts need the 2.54 mm insulator) and ships it; PCBWay inserts the "
        "2.54 mm tails into U1's 1.02 mm holes and solders them (THT). Not PCBWay-sourced. "
        + U1_ORIENTATION),
    # -- fibre (R77, R79, R82). Symbols are placed by the fibre sheets; USB4105-GF-A and
    #    TPD2E2U06DRLR above are looked up by part, so the status USB-C reuses their rows
    ("wl-touchtrain:HFBR-1414TZ", "HFBR-1414TZ"): (
        "HFBR-1414TZ", "Broadcom Limited",
        "820 nm transmitter, threaded ST, plastic T option (AV02-0176EN). Horizontal THT, nose "
        "through the box wall (design s4)"),
    ("wl-touchtrain:HFBR-2412TZ", "HFBR-2412TZ"): (
        "HFBR-2412TZ", "Broadcom Limited",
        "5 MBd TTL receiver, threaded ST, plastic T option. Open-collector DATA, no internal "
        "pull-up (contract s2.2)"),
    ("Interface_USB:MCP2221AxSL", "MCP2221A-I/SL"): (
        "MCP2221A-I/SL", "Microchip Technology",
        "14-SOIC USB-UART for wl-juicer's status (R79); self-powered, VDD and VUSB on +3V3"),
    ("wl-touchtrain:TPS7B8150DRV", "TPS7B8150QDRVRQ1"): (
        "TPS7B8150QDRVRQ1", "Texas Instruments",
        "+12V to +5V_FIB LDO, WSON-6 2x2 with thermal pad (R82). Solder the pad to GND copper; "
        "tie EN to IN"),
    ("Power_Protection:TPD2E2U06DRL", "TPD2E2U06DRLR"): ("TPD2E2U06DRLR", "Texas Instruments", ""),
    ("Regulator_Linear:AP2112K-3.3", "AP2112K-3.3TRG1"): ("AP2112K-3.3TRG1",
                                                          "Diodes Incorporated", ""),
    ("74xGxx:74AHCT1G126", "SN74AHCT1G126DBVR"): ("SN74AHCT1G126DBVR", "Texas Instruments", ""),
    ("74xGxx:74LVC1G17", "SN74LVC1G17DBVR"): ("SN74LVC1G17DBVR", "Texas Instruments",
                                              "TI only: DigiKey also lists a UMW part under "
                                              "this number"),
    ("Amplifier_Operational:OPA376xxDBV", "OPA376AIDBVR"): ("OPA376AIDBVR", "Texas Instruments", ""),
    ("wl-touchtrain:TLV3201", "TLV3201AIDBVR"): ("TLV3201AIDBVR", "Texas Instruments", ""),
    ("Isolator:TLP291", "TLP291(GB-TP,SE"): ("TLP291(GB-TP,SE", "Toshiba",
                                             "rank GB required, marked GB (Toshiba TLP291(SE "
                                             "Rev.3.0 p.3: procurement-check.md B1)"),
    ("wl-touchtrain:ADS131M02", "ADS131M02IPWR"): ("ADS131M02IPWR", "Texas Instruments", ""),
    ("wl-touchtrain:ADS1220", "ADS1220IPWR"): ("ADS1220IPWR", "Texas Instruments", ""),
    ("wl-touchtrain:CDC6CE008192", "CDC6CE008192ADLER"): ("CDC6CE008192ADLER",
                                                          "Texas Instruments", "DLE package"),
    # -- connectors and switches ----------------------------------------------------------
    ("Connector:Raspberry_Pi_4", "RPi5_GPIO_2x20"): (
        "ESQ-120-23-G-D", "Samtec Inc.",
        "BOTTOM SIDE. Elevated socket, body 13.59 mm: 16.1 mm board to board on the CM5 "
        "IO Board's 40-pin header J8 (ruling R65; 16 mm standoffs). Hand-solder after reflow"),
    ("Connector:USB_C_Receptacle_USB2.0_16P", "USB4105-GF-A"): ("USB4105-GF-A", "GCT", ""),
    ("Connector_Generic:Conn_01x03", "SWD"): (
        "HTSW-103-07-G-S", "Samtec Inc.",
        "bench debug. HTSW (LCP), lead-free solderable; TSW is Lead Wave Only (Samtec F-226, "
        "ruling R58)"),
    ("Connector_Generic:Conn_01x02", "12V_IN MC1,5/2-G-3,81"): (
        "1803277", "Phoenix Contact", "3.81 mm pitch; mates MC 1,5/2-ST-3,81 (1803578)"),
    ("Connector_Generic:Conn_01x04", "LIGHT MC1,5/4-G-3,81"): (
        "1803293", "Phoenix Contact", "mates MC 1,5/4-ST-3,81 (1803594)"),
    ("Connector_Generic:Conn_01x03", "PHOTODIODE (to NC3FD-LX-BAG)"): (
        "1803280", "Phoenix Contact", "mates MC 1,5/3-ST-3,81 (1803581)"),
    ("Connector_Generic:Conn_01x08", "FRONT MODULE (to 1556854)"): (
        "1803332", "Phoenix Contact", "mates MC 1,5/8-ST-3,81 (1803633)"),
    ("Connector_Generic:Conn_01x02", "CAMERA EXPOSURE IN (LED only)"): (
        "1757242", "Phoenix Contact",
        "5.08 mm pitch MSTBA, so the 12 V plug (3.81 mm) cannot mate it; mates MSTB 2,5/2-ST-5,08 "
        "(1757019)"),
    ("Connector_Generic:Conn_01x05", "LOAD CELL (Tedea 1004)"): (
        "1803303", "Phoenix Contact", "mates MC 1,5/5-ST-3,81 (1803604)"),
    # R76. The cable's plug: tighten by hand or with a thin 5/16 in wrench, J12 to J8 in order
    **{("Connector:Conn_Coaxial", f"{line} SMA Wurth 60312002114503"):
       ("60312002114503", "Würth Elektronik",
        "SMA jack, 50 Ohm, vertical THT (ruling R76). Cinch 142-0701-201 fits the same holes")
       for line in ("DOSE OUT", "WITNESS IN", "BARCODE OUT", "MASS IN")},
    ("Switch:SW_Push", "BOOTSEL"): ("PTS645SM43SMTR92 LFS", "C&K", ""),
    ("Switch:SW_Push", "RUN"): ("PTS645SM43SMTR92 LFS", "C&K", ""),
    # -- copper, not parts ----------------------------------------------------------------
    ("Device:NetTie_2", "NetTie_2"): ("", "", "PCB copper (net tie), nothing to buy"),
}


def props(lib: str, sym: str, value: str) -> dict[str, str]:
    """The MPN, Manufacturer and BOM Comments properties for one placed part."""
    key = (f"{lib}:{sym}", value)
    assert key in PARTS, f"no buying decision for {key}: add a row to carrier_parts.PARTS"
    mpn, mfr, note = PARTS[key]
    return {"MPN": mpn, "Manufacturer": mfr, "BOM Comments": note}
