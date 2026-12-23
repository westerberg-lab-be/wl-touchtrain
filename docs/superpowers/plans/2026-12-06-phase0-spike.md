# Phase 0 spike — host and touch panel, measured Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Host changed 2026-12-23 (spec D13):** a PC the lab builds, with an NVIDIA RTX 5050 8 GB, replaces the
> Minisforum UM890 Pro. The steps below are updated; the parts are in `spike/phase0/README.md`.

**Goal:** Measure, before anything else is bought, whether the built PC (RTX 5050 8 GB) on Fedora 44
gives `wlx-display` a timing-valid direct path at 60 Hz, and what the Beetronics 19TS7M's touch
latency is on that host, with a written verdict for D11 and D13.

**Architecture:** This is a throwaway spike. Nothing here becomes product code. Display timing is
measured with wl-xcon's own first-light tool, unchanged. Touch latency is measured with a small
rig: a Raspberry Pi Pico 2 fires a solenoid tapper at the glass and timestamps the impact with a
piezo disc, and a host script reads evdev on `CLOCK_MONOTONIC` and aligns the two clocks by
round-trip pings over USB serial.

**Tech Stack:** Fedora 44, NVIDIA's driver from RPM Fusion; wl-xcon `display/` (Rust) and
`tools/display_first_light.sh`; MicroPython on the Pico 2 (spike only); Python 3.12 with
`python-evdev` and `pyserial` on the host.

**Spec:** [`../specs/2026-12-06-wl-touchtrain-kiosk-design.md`](../specs/2026-12-06-wl-touchtrain-kiosk-design.md)
§4.2, §7, §11 and §13 (Phase 0), and §15.

## Global Constraints

- **Throwaway.** Code lives under `spike/phase0/` and nothing imports it. CI does not run it.
  Only `spike/phase0/REPORT.md` and the raw result files survive the spike.
- **No compositor or display manager while measuring.** `wlx-display direct` must own
  `/dev/dri/card*` as DRM master (spec §3.1, §7).
- **NVIDIA's driver must offer `VK_EXT_present_timing`** on `VK_KHR_display`. 615.71.09 does on the RTX 4080
  SUPER (wl-xcon's 2026-10-07 vulkan-spike report). Record the version used.
- **Touch stamps on `CLOCK_MONOTONIC`**, via `EVIOCSCLOCKID` (spec §6.5 condition 2).
- **60 Hz** is the panel's refresh. The engine takes it as given (spec §3.1).
- **No number is reported beyond what the result files contain.** These are driver timestamps,
  not light, unless a photodiode was used, and the report says which.
- **The gate** (spec §13): a timing-valid direct display is measured, and touch works with
  measured latency. If the display fails, the report recommends the fallback in the spec (a larger
  NVIDIA card). It does not try alternatives itself.

## Review Focus

1. **A desktop session still holds the display.** `wlx-display` refuses cleanly. The step must
   say how to verify `loginctl show-seat seat0 -p ActiveSession` is empty.
2. **The panel enumerates as a mouse-emulating single-touch device**, not HID multitouch. Then
   evdev carries `ABS_X`/`BTN_TOUCH` instead of `ABS_MT_*`; the latency script handles both and
   the report records which.
3. **The solenoid tip does not register on PCAP.** A non-conductive or floating tip gives no
   touch. The tip must be conductive rubber, grounded to the host's USB ground through the Pico.
4. **Clock alignment drifts over a run.** Ping alignment is repeated every 2 s and the fit is
   linear, not a single offset.
5. **The card's power management clocks down during the run.** Lock the clocks as wl-xcon's RUN-ME says
   (`nvidia-smi -lgc`), and record the setting for each run.
6. **The screen is plugged into the motherboard,** so the processor's own graphics drive it. The cable goes
   to the graphics card, and `wlx-display list` must name the RTX 5050.

## Who executes what

- **[human]**: ordering, installing the OS, cabling the rig, sitting at the text console.
- **[agent]**: the Pico firmware, the host latency script, the analysis, the report. A run is
  also [agent] over SSH once the human has the console free (wl-xcon RUN-ME's remote pattern).

## File structure

| Path | Responsibility |
|---|---|
| `spike/phase0/README.md` | Buy list, wiring, and the exact sitting steps |
| `spike/phase0/pico/main.py` | MicroPython: fire solenoid, timestamp piezo impact, answer pings |
| `spike/phase0/touch_latency.py` | Host: evdev reader (monotonic), ping alignment, CSV writer |
| `spike/phase0/analyse.py` | Clock fit, latency distribution, summary JSON |
| `spike/phase0/results/<UTC>/` | Raw files and `SHA256SUMS` per run |
| `spike/phase0/REPORT.md` | Verdict for D11 and D13, with numbers only from results |

---

### Task 1: Buy list and host bring-up [human, agent writes the steps]

**Files:**
- Create: `spike/phase0/README.md`

- [ ] **Step 1: Write the buy list into the README**

  - the built PC's parts (spec D13);
  - Beetronics 19TS7M;
  - Raspberry Pi Pico 2;
  - a 5 V push-pull solenoid of about 10 mm stroke, with a 1N4148 flyback diode and a logic-level
    MOSFET (e.g. IRLZ44N or AO3400);
  - a conductive rubber stylus tip;
  - a 27 mm piezo disc, a 1 MΩ resistor, and a BAT54S clamp to the Pico's 3.3 V;
  - a Fedora 44 Workstation USB stick.

  State that prices are in spec §17.

- [ ] **Step 2: Write the bring-up sitting into the README, with the expected output of each command**

  1. Install Fedora 44.
  2. Set BIOS "Restore on AC power loss = Power On".
  3. Run `sudo systemctl set-default multi-user.target`, then reboot.
  4. Install NVIDIA's driver as wl-stack `catalog/nvidia-driver.md` says, with its Secure Boot step at the
     console. Expected: `nvidia-smi` names the RTX 5050. Record the driver version.
  5. Run `vulkaninfo 2>/dev/null | grep -E "VK_KHR_display|VK_EXT_display_control|VK_EXT_present_timing|VK_EXT_acquire_drm_display"`. Expected: all four listed.
  6. Run `loginctl show-seat seat0 -p ActiveSession`. Expected: empty.
  7. Run `evtest`. Expected: the Beetronics device is listed. Record its name and whether
     `ABS_MT_POSITION_X` is present. Also record whether it reports `ABS_MT_TOUCH_MAJOR`
     (and `ABS_MT_WIDTH_MAJOR`), with their ranges and resolution; touch a fingertip and a
     thumb and record the values. wl-xcon's touch trial (its Task 13b) asked for contact size;
     if the panel does not report it, contact size is measured by caliper at enrollment.
  8. Power-loss test: pull the plug for 30 s and restore it. Expected: the box boots unattended.

- [ ] **Step 3: [human] Run the sitting and paste each output into `spike/phase0/results/bringup.txt`**

- [ ] **Step 4: Commit**

```bash
git add spike/phase0/README.md spike/phase0/results/bringup.txt
git commit -m "Phase 0: buy list and host bring-up record"
```

### Task 2: Display first light on the built PC [human-led]

**Files:**
- Modify: `spike/phase0/README.md` (add the sitting)
- Create: `spike/phase0/results/first-light/<UTC>/` (copied from wl-xcon's output)

**Interfaces:**
- Consumes: wl-xcon `display/` and `tools/display_first_light.sh`, at the commit the `xcon`
  session names as current. Ask it before the sitting, and record the hash in the README.

- [ ] **Step 1: Write the sitting into the README, following wl-xcon `display/RUN-ME.txt`'s first-light section, with two additions**

  Its `nvidia-smi -lgc` clock lock applies here, with a clock this card supports.

  1. Build `wlx-display` with `cargo build --release` in wl-xcon's `display/`.
  2. Run `wlx-display list` first, and save its output as `list.txt`.

- [ ] **Step 2: [human] Run `wlx-display list`, then `bash <wl-xcon>/tools/display_first_light.sh`, at the text console or over SSH**

  Expected: two 10 s runs. The first is paced by present timing, the second with
  `--no-present-timing`. The output ends with "first light: results in ...".

- [ ] **Step 3: Copy the results folder into `spike/phase0/results/first-light/` the same minute, and check `SHA256SUMS`**

  Run: `cd spike/phase0/results/first-light/<UTC> && sha256sum -c SHA256SUMS`
  Expected: every line `OK`.

- [ ] **Step 4: Read the STOP condition from the results**

  Read `on_time_not_shown_next_count` and `shown_at_another_refresh` from the peer's
  `summary.json` and direct's lines. Expected: both 0 for a pass. Any other value: stop, and
  record it for the report (Task 5). Do not retry with changed settings.

- [ ] **Step 5: Commit**

```bash
git add spike/phase0/README.md spike/phase0/results/first-light
git commit -m "Phase 0: first light on the built PC, results as recorded"
```

> **Built 2026-12-23, differently in places (Tasks 3 and 4).** The firmware is C (`pico/main.c`, `pico/tap.c`), not
> MicroPython, and the piezo is on the ADC because of erratum E9. An impact counts only while the coil is on (40 ms),
> so the return stroke is not taken for one. The tap command carries a threshold and a blanking time, and its reply the
> baseline, peak and longest sampling gap. The host reads the kernel's events without python-evdev, and pings five
> times before each tap. `spike/phase0/README.md` is current; the text below is the original.

### Task 3: Touch latency rig [agent, then human wiring]

**Files:**
- Create: `spike/phase0/pico/main.py`
- Create: `spike/phase0/touch_latency.py`

**Interfaces:**
- Produces:
  - **Pico serial protocol**, newline-delimited ASCII at 115200:
    - host `P<n>\n` → Pico `p<n> <t_us>\n` (ping, Pico `time.ticks_us()` at receipt);
    - host `T<n>\n` → Pico `t<n> <t_fire_us> <t_impact_us>\n` (tap: solenoid on for 40 ms;
      the impact is the first piezo edge after fire, or `-1` if none within 100 ms).
  - **Host CSV** `taps.csv`, columns `n,t_fire_pico_us,t_impact_pico_us,t_touch_host_ns,touch_kind`,
    where `touch_kind` is `mt` or `st`; plus `pings.csv`, columns
    `n,t_send_host_ns,t_pico_us,t_recv_host_ns`.

- [ ] **Step 1: Write `pico/main.py`**

  It answers both commands above. The piezo is read on a GPIO with an IRQ on the rising edge,
  with the disc across 1 MΩ and clamped by the BAT54S.

- [ ] **Step 2: Write `touch_latency.py`**

  - Open the Beetronics evdev node and call
    `dev.set_clock_id(time.CLOCK_MONOTONIC)` (python-evdev's `EVIOCSCLOCKID`).
  - Every 2 s, send 5 pings, keeping `time.monotonic_ns()` at send and receive.
  - Every 1.5 s, send a tap, and take the first touch-down event after it: `BTN_TOUCH` 1 or a
    new `ABS_MT_TRACKING_ID`. Use the event's own timestamp, not the time it is read.
  - Flags: `--taps N` (default 500) and `--out DIR`.

- [ ] **Step 3: Dry-run with the Pico on USB and no panel**

  Run: `python spike/phase0/touch_latency.py --taps 5 --out /tmp/dry`
  Expected: `pings.csv` has 5 rows per 2 s interval. `taps.csv` has 5 rows with
  `t_touch_host_ns` empty, and no crash.

- [ ] **Step 4: [human] Mount the solenoid over the panel centre, with the grounded conductive tip resting 3 mm above the glass and the piezo disc glued beside the tip on the panel bezel; wire the rig per the README**

- [ ] **Step 5: Commit**

```bash
git add spike/phase0/pico/main.py spike/phase0/touch_latency.py spike/phase0/README.md
git commit -m "Phase 0: solenoid-and-piezo touch latency rig"
```

### Task 4: Measure touch latency, bare glass and through a front pane [human-led]

**Files:**
- Create: `spike/phase0/analyse.py`
- Create: `spike/phase0/results/touch/<UTC>-bare/`, `.../<UTC>-pane4mm/`

**Interfaces:**
- Consumes: Task 3's CSVs.
- Produces: `summary.json` per run, with keys
  `n_taps, n_touched, n_impact_missing, fit_slope, fit_resid_us_p99, latency_ms_{p5,p50,p95,max}, touch_kind`.

- [ ] **Step 1: Write the test for the fit**

```python
# spike/phase0/test_analyse.py
def test_fit_recovers_known_offset_and_drift():
    pings = synth_pings(offset_us=12_345, drift_ppm=40, jitter_us=150, n=200)
    slope, intercept, resid_p99 = fit_clock(pings)
    assert abs(slope - (1 + 40e-6)) < 5e-6
    assert resid_p99 < 400

def test_latency_uses_impact_not_fire():
    rows = [dict(t_fire_pico_us=0, t_impact_pico_us=8_000, t_touch_host_ns=to_host(20_000))]
    assert latency_ms(rows, identity_fit)[0] == 12.0
```

  `fit_clock` uses the half-round-trip midpoint `(t_send+t_recv)/2` against `t_pico`, and
  keeps the lowest-RTT 50% of pings.

- [ ] **Step 2: Run it to make sure it fails**

  Run: `pytest spike/phase0/test_analyse.py -v`
  Expected: FAIL, because `fit_clock` is not defined.

- [ ] **Step 3: Implement `fit_clock(pings) -> (slope, intercept, resid_p99_us)`, `latency_ms(rows, fit) -> list[float]` and the `summary.json` writer in `analyse.py`**

- [ ] **Step 4: Run it to make sure it passes**

  Run: `pytest spike/phase0/test_analyse.py -v`
  Expected: PASS.

- [ ] **Step 5: [human] Run 500 taps on bare glass, then 500 through a 4 mm toughened glass pane laid on the panel**

  If the pane gives `n_touched` = 0, record that as "no touch-through" and do not try other
  thicknesses. Also run a negative control: 100 taps with the tip lifted 10 mm (it never
  contacts). Expected: `n_touched` = 0.

- [ ] **Step 6: Run `python spike/phase0/analyse.py spike/phase0/results/touch/*`, check the `SHA256SUMS`, and commit**

```bash
git add spike/phase0/analyse.py spike/phase0/test_analyse.py spike/phase0/results/touch
git commit -m "Phase 0: touch latency on bare glass and through a 4 mm pane, with the no-contact control"
```

### Task 5: The report, and the verdicts for D11 and D13 [agent]

**Files:**
- Create: `spike/phase0/REPORT.md`
- Modify: `docs/superpowers/specs/2026-12-06-wl-touchtrain-kiosk-design.md` §15 (strike what was measured; link the report)

- [ ] **Step 1: Write `REPORT.md`**

  It contains:
  - what was measured, on what, with which commits, and which `power_dpm` level;
  - a first-light table taken from the result files;
  - a touch-latency table (bare, pane, control);
  - `touch_kind`;
  - a **verdict line for D13**: pass, or fail with the spec's fallback named;
  - a **verdict line for D11**: touch works, latency p50/p95, touch-through yes or no. If no,
    the spec's "the monitor is the wear part, a spare is budgeted" applies.
  
  Every number is a value copied from a results file, with that file's path.

- [ ] **Step 2: Update spec §15**

  Strike the RTX 5050 and Beetronics unknowns that the spike resolved, and add a link to the
  report.

- [ ] **Step 3: Send the `xcon` session the first-light folder path and the D13 verdict.** They asked to measure before trusting.

- [ ] **Step 4: Commit**

```bash
git add spike/phase0/REPORT.md docs/superpowers/specs/2026-12-06-wl-touchtrain-kiosk-design.md
git commit -m "Phase 0 report: display and touch on the built PC and Beetronics 19TS7M"
```
