# Carrier fibre revision Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the carrier's copper links to wl-juicer (J6 dose, J7 witness) with the fibre parts of
wl-juicer's contract, and add the status receiver with its own USB-serial chip and USB-C. Then
re-place, re-route, review and export the board for PCBWay.

**Architecture:**
- **Generators.** The existing generators are extended (`hardware/gen/`).
- **A new sheet.** Every new part goes on a new sixth sheet, `fibre`, generated last, so that every
  existing reference designator keeps its number.
- **The reward sheet.** It gives up the copper parts with `Sheet.retire()`, which burns their numbers
  in place.
- **The pipeline.** Placement, routing (`route_carrier.py`) and the fab export are re-run through
  the pipeline the first carrier used.

**Tech Stack:** Python 3.12 generators. KiCad 10 (`kicad-cli`, pcbnew under KiCad's Python),
Freerouting, wl-pcbr's finish, pytest, ngspice (only for the decks that stay).

**Spec:** `docs/superpowers/specs/2026-12-19-carrier-fibre-revision-design.md` (approved 2026-12-19).
- **The contract it meets** is wl-juicer's `docs/fiber-interface-draft.md` at `9e935a2`, read in
  `../wl-juicer` with `git show 9e935a2:docs/fiber-interface-draft.md`.
- **The first carrier's plan,** `docs/superpowers/plans/2026-12-06-carrier-and-bridge.md`, documents
  the pipeline each task re-runs.

## Global Constraints

**Process**
- The existing tests are added to, never loosened. There is one exception: a test that pins a part
  this design removes (J6, J7, R31, R33, R34, D2, D3, D4, and their copper analysis) may be deleted
  or narrowed. Every such change is listed in the task's report under "Tests changed for removed
  parts", with the test's name and what it pinned.
- Every number a design value rests on is in `hardware/datasheet-params.toml`, read from an opened
  primary document with `document`, `retrieved`, `url` and `sha256`. A value that cannot be read
  is UNVERIFIED in `hardware/part-selection.md`, never guessed.
- Every part carries its MPN through `hardware/gen/carrier_parts.py`, or the generator stops.
- Each engineering call becomes a ruling in `docs/rulings.md` (R81 onward) in the commit that
  carries it out.
- `hardware/gen/kicad_sch.py` and `kicad_pcb.py` are vendored from wl-pcbr: never edit them.
- A rebuild never re-runs `gen_carrier.py` unless the task says so. Until Task 3 it writes the root
  with fresh UUIDs.
- Never commit `.superpowers/`. Stage files by name.

**Contract values** (the spec §2, verbatim)
- **Reward transmitter.**
  - An HFBR-1414TZ, its anode through **43 Ω 1 % ≥ 1 W** (RC2512FK-0743RL) from `+5V_FIB`, its
    cathode to an **AO3400A** drain, source to GND.
  - 10 µF + 100 nF at the resistor.
  - Lit = command. ≥ 1 ms lit, ≥ 5 ms dark between commands. Dark through every power edge.
- **Witness receiver.**
  - An HFBR-2412TZ, VCC from `+5V_FIB`, **100 nF to pin 3, leads ≤ 20 mm**.
  - DATA through **680 Ω 1 % to +3V3** into the existing LVC1G17 (U6) → `WITNESS`.
  - Lit = armed and idle; dark, unpowered or pulled reads HIGH, a fault.
- **Status receiver.**
  - An HFBR-2412TZ, VCC from `+5V_FIB` with 100 nF.
  - DATA through **1.8 kΩ 1 % to +3V3** into an **MCP2221A** URx.
  - The MCP2221A is self-powered at +3V3, VDD and VUSB both on +3V3, VBUS unconnected.
  - Its own USB-C (GCT USB4105-GF-A, the J2 part) with 5.1 kΩ Rd on CC1 and CC2, and a TPD2E2U06
    on D+ and D−.
  - 115200 8N1, dark = mark, no inversion.
- **`+5V_FIB`.**
  - A 5.0 V linear regulator from `+12V`, ±2 % or better.
  - Load about 110 mA: up to 89 mA for the LED, ≤ 10 mA per receiver.
  - The owner accepted that the fibre links need the 12 V supply.
- **Ports.**
  - Threaded ST, Broadcom keyed cut-out Ø 9.80 mm with 8.0 mm flats.
  - C&K 472706201 nut with no washer: wall ≤ 2.81 mm. With nut and washer: wall + nut + washer ≤ 5.1 mm.
- **What stays.** J8 (barcode) and J12 (mass) stay SMA, with **two** insulated BNC feedthroughs per
  kiosk, not four.

## Review Focus

1. **A dose the animal did not earn.** The reward LED must not light during carrier power-up or
   power-down, an MCU reset, an unflashed MCU, or `+5V_FIB` up with `+5V` down. Expect it dark in
   all five.
   - Task 1 pins the gate node's leakage budget.
   - Task 3 pins that the gate node has exactly four members.
   - Task 8 adds the bench row.
2. **Room light at an empty receiver port reads "armed, idle".** Expect caps on every port that has
   no fibre.
   - Task 5 puts the ST dust caps in the order.
   - Task 8's bench row checks a capped port reads HIGH.
3. **Silent renumbering of existing parts** would make every existing test and document name the
   wrong part. Expect every surviving reference to keep its pins' nets. Task 3's frozen-reference
   test pins it.
4. **The status port inverted or at the wrong baud,** so wl-xcon's `cfg=<N>rev` check never
   passes. Expect it to enumerate as a CDC port that reads wl-juicer's status lines.
   - Task 4 pins the no-inversion wiring: DATA to URx directly, with no inverter.
   - Task 8 has the bench row.
5. **ST noses that do not reach the box wall, or a wall too thick for the nut.** Expect each housing
   face flush with one board edge. Task 6 pins it and writes the wall limits into `floorplan.md`.

---

### Task 1: Parameters, parts and budgets

**Files:**
- Modify: `hardware/datasheet-params.toml` (new sections; new `[design]` keys)
- Modify: `hardware/gen/carrier_parts.py` (new MPN entries)
- Modify: `hardware/part-selection.md` (new §17 "Fibre parts (R77, R79)")
- Modify: `docs/superpowers/specs/2026-12-19-carrier-fibre-revision-design.md` §2.1 (the gate pull-down: see Step 3)
- Modify: `docs/rulings.md` (R81, R82)
- Create: `tests/test_fibre_budget.py`

**Interfaces:**
- Produces new TOML sections:
  - `[hfbr_1414tz]`, `[hfbr_2412tz]` (Broadcom AV02-0176EN);
  - `[mcp2221a]` (Microchip DS20005565);
  - `[tps7b8150]` (TI TPS7B81-Q1 data sheet);
  - `[rc2512]` (YAGEO RC2512FK-0743RL);
  - `[ck_472706201]` (the nut).
- Each section carries `document`, `retrieved`, `url`, `sha256`, `feeds`, and the keys the tests
  below read.
- Produces `[design]` keys:
  - `fib_led_ohm = 43.0`, `fib_led_r_tol_pct = 1.0`;
  - `fib_witness_pullup_ohm = 680.0`, `fib_status_pullup_ohm = 1800.0`;
  - `fib_gate_pulldown_kohm = 47.0`;
  - `fib_supply_v = 5.0`;
  - `v12_in_max_v = 12.6`;
  - `fib_thermal_ambient_max_c = 66.0` (a conservative bound: wl-juicer's box interior, above this carrier's R38(c) 40 °C; renamed in review);
  - `fib_rx_bypass_nf = 100.0`, `fib_tx_bulk_uf = 10.0`.
- Produces `carrier_parts.PARTS` entries for:
  - HFBR-1414TZ, HFBR-2412TZ;
  - MCP2221A-I/SL;
  - TPS7B8150QDRVRQ1;
  - RC2512FK-0743RL;
  - 680 Ω 1 % and 1.8 kΩ 1 % 0603 resistors;
  - a second USB4105-GF-A and TPD2E2U06DRLR (their existing entries are reused if the lookup is
    by part, not by reference).

- [ ] **Step 1: Read the documents and fill the sections.**
  - Fetch each data sheet (kicad-happy `datasheets` / `digikey` skills), keep the PDF under
    `.superpowers/sdd/2026-12-06-carrier-and-bridge/datasheets/`, and record its sha256.
  - **Keys the tests read:**
    - `hfbr_1414tz`: `vf_min_v`, `vf_max_v` (at the 60 mA row), `if_dc_max_ma`.
    - `hfbr_2412tz`: `vcc_min_v`, `vcc_max_v`, `icc_max_ma`, `ioh_max_ua` (250), `vol_max_v`,
      `iol_ma` (8).
    - `mcp2221a`: `vih_urx_frac_vdd` (0.8), `iil_max_ua`, and the pin numbers for SOIC-14 (`pins_sl`).
    - `tps7b8150`: `vin_max_v`, `iout_max_ma`, `vout_tol_pct`, `theta_ja_c_w` (DRV),
      `tj_max_op_c`, `cin_uf`, `cout_uf`, the stability range of COUT, and `pins_drv`.
    - `rc2512`: `power_w`.
  - Cross-check the HFBR values against wl-juicer's contract §2.1–§2.2. A difference is reported,
    not resolved here.
- [ ] **Step 2: Write `tests/test_fibre_budget.py` with these tests.** Each reads only the TOML.

```python
def test_led_current_meets_the_contracts_60_ma_at_the_low_corner():
    # VCC 5.0*(1 - vout_tol), VF max, R +1 %, RDS(on) 48 mOhm at VGS 2.5 V
    assert i_led_min_ma >= 60.0

def test_led_current_stays_under_the_abs_max_at_the_high_corner():
    # VCC 5.0*(1 + vout_tol), VF min, R -1 %, RDS(on) 0
    assert i_led_max_ma <= p["hfbr_1414tz"]["if_dc_max_ma"]
    assert i_led_max_ma <= 89.0      # the contract's figure

def test_led_resistor_runs_under_half_its_rating_lit_continuously():
    assert (i_led_max_ma / 1e3) ** 2 * 43.0 * 0.99 <= 0.5 * p["rc2512"]["power_w"]

def test_witness_pullup_meets_the_contract_rule_with_our_leakage():
    # R <= (3.3*(1-0.015) - 2.74 - 0.15) / (250e-6 + 10e-6);  R >= 3.3*1.015 / 8e-3
    assert 419 <= 680 * 0.99 and 680 * 1.01 <= 1380

def test_status_pullup_meets_the_rule_at_urx():
    # VDD and pull-up share +3V3: R <= (V - 0.8 V - 0.15) / (250e-6 + iil_max)
    assert 419 <= 1800 * 0.99 and 1800 * 1.01 <= r_max   # r_max ~ 1.99 kOhm

def test_gate_stays_off_with_the_buffer_released():
    # IOZ 2.5 uA (AHCT) + II 5 uA (LVC1G17 tap) + IGSS 0.1 uA, into 47 kOhm
    v = (2.5 + 5.0 + 0.1) * 1e-6 * 47e3
    assert v <= p["ao3400a"]["vgs_th_min_v"] - 0.25           # 0.36 V <= 0.40 V
    assert v <= p["sn74lvc1g17"]["vt_neg_min_v_3v"] - 0.15    # the tap still reads LOW

def test_regulator_junction_stays_in_its_operating_range_lit_continuously():
    pd = (12.6 - 5.0) * (i_led_max_ma + 2 * icc_max_ma) / 1e3
    assert 66.0 + pd * theta_ja <= tj_max_op_c
    assert i_led_max_ma + 2 * icc_max_ma <= iout_max_ma
    assert vin_max_v >= 24.0      # the input fuse's own rating; a 24 V supply must not kill it

def test_the_input_ptc_holds_the_light_and_the_fibre_load_at_66_c():
    # ihold interpolated between the 60 C and 85 C rows of [mf_msmf050_24x]
    assert 0.183 + fibre_load_a <= ihold_66c
```

- [ ] **Step 3: Run them; fix the values, not the tests.**
  - Expected: all pass with the parts above.
  - If the regulator test fails, take TI's DRV θJA with the plan's copper. If it still fails, stop
    and report: the fallback is a buck, which is a new ruling for the controller.
  - **The gate pull-down.** The spec's §2.1 says "100 kΩ to GND at the gate". With the RWD_CMD
    tap's 5 µA on that node, 100 kΩ gives 0.76 V, above the AO3400A's VGS(th) min of 0.65 V.
    - Write ruling **R81**: the gate pull-down is 47 kΩ, the existing R32, re-netted from
      `DOSE_BNC` to `DOSE_5V`, keeping its reference and value.
    - Correct the spec's §2.1 sentence to match, citing R81.
  - Write ruling **R82**: TPS7B8150 from `+12V`, the thermal case, the PTC check.
- [ ] **Step 4: Add part-selection §17** with each part, its source, and each derivation above
  in prose. Add the `carrier_parts.py` entries.
- [ ] **Step 5: Run the suite.**
  - Run: `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_fibre_budget.py tests/test_bom_matches_netlist.py`
  - Expected: PASS.
- [ ] **Step 6: Commit** (`git add` the files above by name): "Fibre parts: parameters, budgets, R81-R82".

---

### Task 2: Library: HFBR symbols and footprints

**Files:**
- Modify: `hardware/gen/gen_touchtrain_lib.py`, `hardware/gen/gen_touchtrain_footprints.py`
- Regenerate: `hardware/lib/wl-touchtrain.kicad_sym`, `hardware/lib/wl-touchtrain.pretty/HFBR_ST_Tx.kicad_mod`, `HFBR_ST_Rx.kicad_mod`
- Test: `tests/test_custom_lib.py`

**Interfaces:**
- Consumes: the `[hfbr_1414tz]` and `[hfbr_2412tz]` pin and drawing keys from Task 1.
- Produces:
  - symbols `wl-touchtrain:HFBR-1414TZ` and `wl-touchtrain:HFBR-2412TZ`;
  - footprints `wl-touchtrain:HFBR_ST_Tx` and `wl-touchtrain:HFBR_ST_Rx`;
  - `hfbr_st_pad_positions() -> dict[str, tuple[float, float]]` and
    `hfbr_housing_face_x() -> float` in `gen_touchtrain_footprints.py`. The latter is the distance from
    the footprint origin to the housing face that seats on the wall, in footprint coordinates.
  - Renamed in review from `hfbr_nose_tip_y()` (controller ruling R-T2): the face is at x = 8.89, along the port axis (+X), not a nose tip and not a y value.

- [ ] **Step 1: Write the failing tests** in `tests/test_custom_lib.py`:
  - `test_hfbr_symbols_have_the_data_sheet_pins`: pin numbers and names equal
    `[hfbr_*].pins`, for every pin including the mounting posts' numbers.
  - `test_hfbr_footprints_have_the_drawings_pads_and_posts`: pad positions and drill sizes equal
    `hfbr_st_pad_positions()` and the TOML's drawing values.
  - `test_hfbr_footprint_marks_the_housing_face`: an `F.Fab` line at `hfbr_housing_face_x()` spans
    the housing width.
- [ ] **Step 2: Run them.** Expected FAIL: the symbols don't exist yet.
- [ ] **Step 3: Port the definitions.**
  - Port wl-sync's definitions at `0567003ec5b5712f661c455a0b927e596c1f1f91`:
    `hardware/gen/gen_wl_sync_lib.py` lines 1105–1135 (symbols) and
    `hardware/gen/gen_wl_sync_footprints.py` lines 708–770 (footprints), read in
    `../wl-sync/.worktrees/breakout-rev-b`.
  - Each block's header comment names that file and sha. Pin numbers and geometry are checked
    against the Broadcom drawing in the TOML, not taken on trust. A difference becomes a ruling and
    a message to wl-sync.
- [ ] **Step 4: Regenerate and run.**
  - Run: `.venv/bin/python hardware/gen/gen_touchtrain_lib.py && .venv/bin/python hardware/gen/gen_touchtrain_footprints.py && .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_custom_lib.py`
  - Expected: PASS, and the existing custom parts' bytes are unchanged (`git diff --stat hardware/lib` shows only additions).
- [ ] **Step 5: Commit:** "Library: HFBR-1414TZ / HFBR-2412TZ symbols and ST footprints (from wl-sync 0567003)".

---

### Task 3: Schematic: retire the copper, add the `fibre` sheet (regulator, transmitter, witness)

**Files:**
- Modify: `hardware/gen/carrier_sheet.py` (add `Sheet.retire`)
- Modify: `hardware/gen/gen_carrier.py` (sixth sheet; keep the existing sheets' UUIDs)
- Modify: `hardware/gen/gen_carrier_reward.py` (retire parts; re-net R32; docstring and note block)
- Create: `hardware/gen/gen_carrier_fibre.py`
- Create: `tests/test_sheet_fibre.py`, `tests/data/carrier-refs-before-fibre.json`
- Modify: `tests/test_sheet_reward.py`, `tests/test_carrier_root.py`, `tests/test_sheet_power_light.py`, `tests/test_spice_reward.py`
- Delete: `hardware/spice/dose_out.cir`, `hardware/spice/witness_in.cir` (only once no remaining test reads them)
- Regenerate: `hardware/carrier/carrier.kicad_sch`, `hardware/carrier/sheets/{reward,fibre}.kicad_sch`, `hardware/carrier/carrier.net`

**Interfaces:**
- Consumes: Task 1's `[design]` keys and parts, and Task 2's symbols.
- Produces:
  - `Sheet.retire(ref: str) -> None` in `carrier_sheet.py`. It asserts `self.sch.next_ref(prefix) == ref`,
    which also advances the counter, and records the reference in `self.retired`.
  - `gen_carrier_fibre.py`:
    - `NAME = "fibre"`;
    - `SEED_FROM = ["pi_mcu", "power_light", "reward", "sensors", "scales"]`;
    - `build() -> tuple[Sheet, dict]` with refs keys `REG5`, `REG5_CIN`, `REG5_COUT`, `TX`,
      `TX_R`, `TX_Q`, `TX_C_BULK`, `TX_C_HF`, `WIT_RX`, `WIT_RX_C`, `WIT_RX_PU` (Task 4 adds the
      status keys).
  - Nets:
    - `+5V_FIB`;
    - `FIB_LED_A` (resistor to anode) and `FIB_LED_K` (cathode to drain);
    - `DOSE_5V`, now the FET gate;
    - `WITNESS_IN`, now a contract net shared by `reward` and `fibre`.

- [ ] **Step 1: Freeze the references.**
  - Before changing any generator, write `tests/data/carrier-refs-before-fibre.json` from the
    committed `carrier.net`: `{ref: {"value": v, "pins": {pin: net}}}` for every component.
  - Write `test_every_surviving_part_keeps_its_value_and_pin_nets` in `tests/test_sheet_fibre.py`.
    - Every reference in the frozen file that is not in
      `RETIRED = {"R31", "R33", "R34", "J6", "J7", "D2", "D3", "D4"}` is in today's netlist with the
      same value and the same pin→net map.
    - There is one allowed change, `CHANGED = {("R32", "1"): "DOSE_5V"}`, or whichever pin R32 had
      on `DOSE_BNC`.
- [ ] **Step 2: Write the failing sheet tests** in `tests/test_sheet_fibre.py`, on the root netlist
  as `tests/carrier_netlist.py` builds it:
  - `test_fib_supply_is_the_regulator_from_12v_with_its_data_sheet_capacitors`: REG5 VIN on `+12V`,
    VOUT on `+5V_FIB`, EN tied to VIN, CIN and COUT values from `[tps7b8150]`.
  - `test_the_led_is_43_ohm_from_fib_supply_to_the_anode_and_the_fet_switches_the_cathode`:
    `TX_R` 43 Ω between `+5V_FIB` and `FIB_LED_A`; TX anode pins on `FIB_LED_A`, cathode on
    `FIB_LED_K`; `TX_Q` drain `FIB_LED_K`, source GND, gate `DOSE_5V`; 10 µF and 100 nF from
    `+5V_FIB` to GND.
  - `test_the_gate_node_has_exactly_the_buffer_the_pulldown_the_tap_and_the_gate`: the pins on
    `DOSE_5V` are exactly U4 Y, R32, U5 A and `TX_Q` G (Review Focus 1).
  - `test_the_witness_receiver_feeds_u6_through_680_ohm_to_3v3`: `WIT_RX` VCC on `+5V_FIB` with
    `WIT_RX_C` 100 nF to GND; DATA on `WITNESS_IN`; `WIT_RX_PU` "680 1%" between `+3V3` and
    `WITNESS_IN`; the pins on `WITNESS_IN` are exactly `WIT_RX` DATA, `WIT_RX_PU` and U6 A.
  - `test_no_retired_reference_is_in_the_netlist` and `test_dose_bnc_and_witness_bnc_nets_are_gone`.
  - In `test_carrier_root.py`, add `test_regenerating_the_root_keeps_the_existing_sheets_ids`: run
    `gen_carrier.build()` twice. The renders are byte-identical, and the five existing sheets'
    UUIDs equal those in `git show HEAD:hardware/carrier/carrier.kicad_sch` as of this task's base.
- [ ] **Step 3: Run them.** Expected FAIL: there is no `fibre` sheet yet.
- [ ] **Step 4: Implement.**
  - **`gen_carrier.py`.** Append `"fibre"` to `SHEET_NAMES`, generated last. Keep the IDs by reading
    the committed root and reusing each named sheet's UUID: `carrier_sheet.keep_ids` or the
    equivalent. Run it once, in this task.
  - **`gen_carrier_reward.py`.**
    - At each removed part's old place in `build()`, call `s.retire(<its ref>)` in the old
      order: R31, J6, D2, J7, D3, R33, D4, R34.
    - Place R32 on `DOSE_5V`, keeping `dose_bnc_pulldown_kohm`, and say R81 in the docstring.
    - Move `WITNESS_IN` from `LOCAL_NETS` to `CONTRACT_NETS`. Drop `DOSE_BNC` and `WITNESS_BNC`.
    - Rewrite the docstring's dose and witness sections and the note block to describe the fibre
      parts on `fibre`, citing R77 and R81.
  - **`gen_carrier_fibre.py`.**
    - Idiom: a label at every pin, as the other sheets do.
    - `CONSUMED_NETS = {"+12V", "+3V3", "GND"}`.
    - `CONTRACT_NETS = {"DOSE_5V", "WITNESS_IN", "+5V_FIB"}`.
    - `LOCAL_NETS = {"FIB_LED_A", "FIB_LED_K"}`.
  - **`test_sheet_power_light.py`.** In `test_12v_is_only_the_diode_cathode_the_bulk_cap_and_the_light_common`,
    add exactly REG5 VIN and REG5_CIN to the allowed set. List it in the report: it is the
    owner-approved new `+12V` consumer, not a removed part.
  - **Removed-part tests.** In `test_sheet_reward.py` and `test_spice_reward.py`, delete or narrow
    the tests that pin removed parts, and list each one in the report. Keep every test of U4, U5,
    U6, R29, R30, the barcode and J8.
- [ ] **Step 5: Regenerate in order and run.**
  - Run, in order:
    - `gen_touchtrain_lib.py`;
    - the five existing sheet generators in their order, then `gen_carrier_fibre.py`;
    - `gen_carrier.py`, this once;
    - `python3 hardware/gen/check_carrier_netlist.py`;
    - `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_sheet_*.py tests/test_carrier_root.py tests/test_netlist.py tests/test_pin_maps_agree.py tests/test_spice_reward.py`.
  - Expected: PASS, with ERC clean (`test_root_erc_has_no_errors`).
- [ ] **Step 6: Commit:** "Carrier schematic: fibre sheet (regulator, reward Tx, witness Rx); J6/J7 copper retired (R77, R81)".

---

### Task 4: Schematic: status receiver, MCP2221A and its USB-C

**Files:**
- Modify: `hardware/gen/gen_carrier_fibre.py`
- Modify: `tests/test_sheet_fibre.py`
- Regenerate: `hardware/carrier/sheets/fibre.kicad_sch`, `hardware/carrier/carrier.net`

**Interfaces:**
- Consumes: Task 3's `fibre` sheet and `[mcp2221a]`.
- Produces:
  - refs keys `STAT_RX`, `STAT_RX_C`, `STAT_RX_PU`, `USBSER`, `USBSER_C`, `USBSER_RST_PU`,
    `USBSER_I2C_PU`, `JUSB_STAT`, `JUSB_STAT_RD`, `USB_STAT_ESD`;
  - nets `STATUS_RX`, `USB_STAT_DP`, `USB_STAT_DM`, `USB_STAT_CC1`, `USB_STAT_CC2`, `USBSER_RST`,
    `USBSER_SDA`, `USBSER_SCL`.

- [ ] **Step 1: Write the failing tests:**
  - `test_status_receiver_feeds_urx_directly_through_1k8_to_3v3`: the pins on `STATUS_RX` are
    exactly `STAT_RX` DATA, `STAT_RX_PU` ("1.8k 1%") and `USBSER` URx, with no inverter
    (Review Focus 4). `STAT_RX` VCC is on `+5V_FIB` with 100 nF.
  - `test_mcp2221a_is_self_powered_at_3v3`: VDD and VUSB on `+3V3`, nothing on any receptacle VBUS
    pin but a no-connect, and the decoupling the data sheet's 3.3 V figure gives (`[mcp2221a]`).
  - `test_mcp2221a_unused_pins_are_handled`:
    - RST is 10 kΩ to `+3V3`;
    - SDA and SCL are 10 kΩ to `+3V3` each;
    - UTx and GP0–GP3 are no-connect.
    - Any GP pin the data sheet's factory default makes an input gets 10 kΩ to GND instead. Record
      the default read from DS20005565 in `[mcp2221a]`.
  - `test_status_usb_c_is_terminated_and_protected_like_j2`: 5.1 kΩ on each CC to GND;
    `USB_STAT_DP` and `USB_STAT_DM` each reach the TPD2E2U06's IO pins and the MCP2221A's D+/D−,
    with shield and GND as J2 has them.
- [ ] **Step 2: Run them.** Expected FAIL.
- [ ] **Step 3: Implement** in `gen_carrier_fibre.py`.
  - Symbol `Interface_USB:MCP2221AxSL`, footprint `Package_SO:SOIC-14_3.9x8.7mm_P1.27mm`.
  - The receptacle and ESD use the same symbols and footprints as `gen_carrier_pi_mcu.py`'s J2
    and U2: import its constants, don't copy them.
- [ ] **Step 4: Regenerate fibre, root netlist; run.**
  - Run: `.venv/bin/python hardware/gen/gen_carrier_fibre.py && python3 hardware/gen/check_carrier_netlist.py && .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_sheet_fibre.py tests/test_netlist.py tests/test_sheet_reward.py`
  - Expected: PASS, ERC clean.
- [ ] **Step 5: Commit:** "Carrier schematic: status receiver, MCP2221A and its USB-C (R79)".

**Controller step after Task 4, before Task 7.** Send wl-juicer the circuit as one message: the
fibre sheet's parts, values, the two pull-up derivations, R81, and the `+5V_FIB` regulator. Ask it
to check the circuit against its contract. Tasks 5 and 6 may run meanwhile. Task 7 (routing) waits
for its answer. A finding becomes a ruling and a fix before Task 7.

---

### Task 5: BOM, order files and off-board items

**Files:**
- Regenerate: the BOM outputs `export_fab.py bom` writes
- Modify: `hardware/carrier/carrier-bom-order.csv` (or wherever the order lines live; `test_bom_matches_netlist.py` names it)
- Modify: `hardware/procurement-check.md`
- Test: `tests/test_bom_matches_netlist.py`

- [ ] **Step 1: Write the failing test.** Add to `test_the_off_board_items_are_in_the_order`, adding
  only:
  - ST dust caps (L-com) for the two receivers' ports, ×2 per kiosk;
  - C&K 472706201 nuts, ×3;
  - fibre cords, 50/125 µm OM2–OM4 ST–ST: one duplex (reward + witness) and one simplex (status);
  - a USB-C cable for the status port;
  - BNC insulated feedthroughs, ×2, no longer ×4.
  The ×4 assertion, if one exists, is a removed-part change: list it.
- [ ] **Step 2: Run.** Expected FAIL.
- [ ] **Step 3: Regenerate and edit.**
  - Run `.venv/bin/python hardware/gen/export_fab.py bom`.
  - Update the order file and procurement-check §7. PCBWay: 5 boards, 1 assembled.
  - The HFBR parts are through-hole: state on the PCBWay BOM whether they are assembled or
    consigned, as U1's line does.
- [ ] **Step 4: Run.**
  - Run: `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_bom_matches_netlist.py`
  - Expected: PASS.
- [ ] **Step 5: Commit:** "Carrier BOM and order: fibre parts, caps, cords, two BNC feedthroughs".

---

### Task 6: Placement

**Files:**
- Modify: `hardware/gen/gen_carrier_pcb.py`
- Modify: `docs/floorplan.md` (or `hardware/floorplan.md`, whichever exists: a new section, "Fibre ports and the box wall")
- Regenerate: `hardware/carrier/carrier.kicad_pcb`, `carrier.kicad_dru` if rules change
- Test: `tests/test_placement.py`

**Interfaces:**
- Consumes: Task 2's `hfbr_housing_face_x()` and Task 3/4's refs (resolve the actual designators from the netlist by refs key, never hard-code a guess).

- [ ] **Step 1: Write the failing tests:**
  - `test_the_st_ports_share_one_edge_with_their_housing_faces_flush`: all three HFBR parts' housing
    faces, from `hfbr_housing_face_x()` transformed by each footprint's position and rotation, lie on
    one outline edge within ±0.2 mm, and the noses point out of the board (Review Focus 5).
  - `test_the_st_ports_are_spaced_for_the_nut_and_a_finger`: centre spacing ≥ the nut's
    across-corners width plus 3 mm, from `[ck_472706201]`.
  - `test_the_status_usb_c_is_on_the_bottom_edge_beside_j2` (a [call]: both USB cables go to the IO
    Board's ports). Its non-shield pads are on the bottom edge, per `_edge_of`.
  - `test_each_receivers_bypass_capacitor_is_within_10_mm_of_its_vcc_pin` (contract: leads ≤ 20 mm;
    Task 7 checks the track).
  - `CLAMPS`: add `USB_STAT_ESD` against the new receptacle's A6. Drop D2, D3 and D4 (removed
    parts).
  - In `test_the_bncs_are_on_one_edge`, change `bncs` to `("J8", "J12")` (removed parts).
  - Every existing IO-Board clearance test must pass with the new through-hole parts:
    `test_no_through_hole_tail_lands_on_an_io_board_part`, the post tests, and the cooler test.
- [ ] **Step 2: Run.** Expected FAIL.
- [ ] **Step 3: Implement the placement.**
  - **Preferred edge:** the top edge, where J6 and J7 stood. It already faces the box's connector
    wall (R65, R76).
  - **If the IO Board's stack or the posts rule the top edge out,** take another edge and write
    ruling R83 with the reason. Either way, R83 records the edge.
  - **The regulator** sits with copper for its θJA case (Task 1) and clear of the scale ADCs, as
    `floorplan.md` keeps the 12 V entry.
  - **Write the floorplan section:** the wall position relative to the board, each cut-out centre in
    board coordinates, and the wall-thickness limit (≤ 2.81 mm with nut only).
- [ ] **Step 4: Regenerate and run.**
  - Run: `.venv/bin/python hardware/gen/gen_carrier_pcb.py --force && .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_placement.py`
  - Expected: PASS. `test_drc_finds_nothing_but_the_unrouted_connections` passes too.
- [ ] **Step 5: Commit:** "Carrier placement: ST ports on one edge, status USB-C, +5V_FIB (R83)".

---

### Task 7: Routing and DRC

Waits for wl-juicer's answer (controller step after Task 4).

**Files:**
- Modify: `hardware/gen/route_carrier.py`
  - the clamp and USB stub lists: add `JUSB_STAT` → `USB_STAT_ESD`, as J2 → U2 is;
  - the power-width net class: add `+5V_FIB`, `FIB_LED_A` and `FIB_LED_K`;
  - empty `JACK_REDRAWS` if the new route no longer holds those runs, as its docstring says.
- Regenerate: `hardware/carrier/routes/special.json`, `freerouting.json`, `pcbr.json`, `hardware/carrier/routed/`
- Test: `tests/test_routing.py`

- [ ] **Step 1: Write the failing tests:**
  - `test_status_usb_data_pads_reach_their_esd_before_the_mcp2221a`, the same shape as
    `test_usb_data_pads_reach_u2_before_u1`.
  - `test_each_receivers_bypass_track_is_at_most_20_mm`: the track length from `WIT_RX` and
    `STAT_RX` VCC to their capacitor, and from the capacitor to GND, is ≤ 20 mm each.
  - Extend the power-net list of `test_power_nets_are_at_least_0_5_mm_wide` with the three nets
    above. This adds nets and loosens nothing.
- [ ] **Step 2: Run.** Expected FAIL (stale route files).
- [ ] **Step 3: Route.**
  - Run, under KiCad's Python:
    - `route_carrier.py special`;
    - `route_carrier.py route --jar <the pinned Freerouting jar>`, which includes wl-pcbr's
      finish;
    - `route_carrier.py build`.
  - Then refill and DRC, as the module docstring says.
- [ ] **Step 4: Run the routing and placement tests and the judge.**
  - Run: `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_routing.py tests/test_placement.py && .venv/bin/python hardware/gen/judge_carrier.py`
  - Expected:
    - DRC: no error, no warning, no unconnected item;
    - parity clean;
    - every routing rule passes.
- [ ] **Step 5: Commit:** "Carrier routed with the fibre parts".

---

### Task 8: Fab set, bench rows and documents

**Files:**
- Regenerate: `hardware/carrier/fab/` (`export_fab.py fab`)
- Modify: `docs/bench-day.md`
- Modify: `docs/wl-xcon-interface-note.md` (r6: a section "The juicer status port")
- Modify: `docs/wl-juicer-counterpart-note.md` (r4: short; cites the contract and the spec; retires §1–§4's copper analysis)
- Modify: `docs/rulings.md`, `wl.yaml` (`status`, `next`)
- Modify: every other document that still names J6, J7, R34, the BAT54S on the witness, `DOSE_BNC` or `WITNESS_BNC` as current (`grep -rn` over `docs/ hardware/ firmware/ README.md`, excluding rulings history)
- Test: `tests/test_export_fab.py`

- [ ] **Step 1: Export the fab set and run its tests.**
  - Run: `.venv/bin/python hardware/gen/export_fab.py fab && .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_export_fab.py`
  - Expected: PASS.
- [ ] **Step 2: Bench rows** in `bench-day.md`, as numbered steps in sections B and C, with
  pass levels:
  - `+5V_FIB` at 4.90–5.10 V with the LED lit continuously, and the regulator's case temperature
    after 10 min;
  - the reward LED current, a scope across the 43 Ω, stays at 0 through power-up, power-down,
    an MCU reset (RUN low), an unflashed MCU (BOOTSEL), and 12 V present with the CM5 off;
  - `WITNESS` reads HIGH with the receiver unpowered (no 12 V), with the port capped, and with the
    fibre pulled;
  - the status port enumerates on the CM5 as a CDC port and reads wl-juicer's status lines at
    115200 8N1, including `cfg=<N>rev`.
  - In section F, retire step 20 (the witness pull-up lifted) for the fibre case. A lifted 680 Ω
    leaves `WITNESS_IN` floating.
  - Replace step 20 with: lift the 680 Ω, and `WITNESS` must read HIGH within the LVC1G17's
    leakage. If it does not, the row says so as the known failure the pull-up prevents.
- [ ] **Step 3: Notes.**
  - **Interface note r6:** the status port is the carrier's second USB-C. It is an MCP2221A CDC
    port at 115200 8N1, no inversion, and its line format is wl-juicer's.
  - **Counterpart note r4:** two pages at most. It says what we send and receive, by citing the
    contract's sections, and cites R77, R79, R81.
  - Compute both notes' sha256.
  - **Before committing,** the controller sends wl-xcon the r6 hash and the section text, since
    `HelloAck`'s note reference is its contract.
- [ ] **Step 4: Document sweep.**
  - Fix every stale mention the grep finds.
  - Rulings: add R84 onward for any call made in Tasks 5–8.
  - `wl.yaml`: `status` says the fibre carrier is routed and reviewed; `next` names the owner's
    pre-order items (procurement §7, B5 caliper, the box wall).
- [ ] **Step 5: Full suite and manifest.**
  - Run: `.venv/bin/python -m pytest -q -p no:cacheprovider && .venv/bin/wl-check`
  - Expected: all pass (the one pioasm skip stays); `wl.yaml: no findings`.
- [ ] **Step 6: Commit:** "Carrier fibre revision: fab set, bench rows, notes r6/r4".

**After Task 8 (controller):** the final whole-branch review on the most capable model. It runs as
an independent hardware review (`kicad-happy:kicad` analysis of the routed board and schematic,
against the contract) and a code review. Then the finishing skill: merge locally, and ask the owner
before any push or order.
