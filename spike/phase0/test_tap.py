"""The rig's tap logic (pico/tap.c), compiled for this computer and fed made-up piezo signals."""
import ctypes as C
import pathlib
import subprocess

import pytest

HERE = pathlib.Path(__file__).parent
ENV = 1000
FIRE = 5_000_000_000  # past 32 bits: the Pico's clock must not wrap


class Cmd(C.Structure):
    _fields_ = [("op", C.c_char), ("n", C.c_uint32), ("threshold", C.c_uint32), ("blank_us", C.c_uint32)]


class Tap(C.Structure):
    _fields_ = [("fire_us", C.c_uint64), ("last_us", C.c_uint64), ("impact_us", C.c_int64),
                ("blank_us", C.c_uint32), ("max_gap_us", C.c_uint32), ("baseline", C.c_uint16),
                ("threshold", C.c_uint16), ("peak", C.c_uint16), ("env", C.c_uint16 * ENV)]


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    out = tmp_path_factory.mktemp("tap") / "tap.so"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o", out,
                    HERE / "pico/tap.c"], check=True)
    so = C.CDLL(str(out))
    so.tap_size.restype = C.c_size_t
    assert so.tap_size() == C.sizeof(Tap)
    so.tap_parse.restype = so.tap_sample.restype = so.tap_coil_on.restype = C.c_bool
    so.tap_begin.argtypes = [C.POINTER(Tap), C.c_uint64, C.c_uint16, C.c_uint16, C.c_uint32]
    so.tap_sample.argtypes = [C.POINTER(Tap), C.c_uint64, C.c_uint16]
    so.tap_coil_on.argtypes = [C.POINTER(Tap), C.c_uint64]
    return so


def run(lib, signal, threshold=200, blank_us=1000, step=10):
    t = Tap()
    lib.tap_begin(t, FIRE, 2048, threshold, blank_us)
    dt = step
    while lib.tap_sample(t, FIRE + dt, signal(dt)):
        dt += step
    return t, dt


def test_impact_is_the_first_sample_past_the_threshold(lib):
    t, _ = run(lib, lambda dt: 2600 if dt >= 8000 else 2048)
    assert t.impact_us == FIRE + 8000
    assert t.peak == 552


def test_a_downward_first_swing_counts(lib):
    t, _ = run(lib, lambda dt: 1500 if dt >= 8000 else 2048)
    assert t.impact_us == FIRE + 8000


def test_no_impact_is_minus_one(lib):
    t, dt = run(lib, lambda dt: 2048 + 199)
    assert t.impact_us == -1
    assert dt == 100_000


def test_the_coils_own_click_is_blanked(lib):
    t, _ = run(lib, lambda dt: 4000 if dt < 900 or dt >= 9000 else 2048)
    assert t.impact_us == FIRE + 9000


def test_the_return_stroke_is_not_an_impact(lib):
    t, _ = run(lib, lambda dt: 4000 if dt >= 45_000 else 2048)
    assert t.impact_us == -1
    assert t.env[450] == 4000 - 2048  # but the waveform shows it


def test_the_coil_is_on_for_40_ms_and_no_longer(lib):
    t = Tap()
    lib.tap_begin(t, FIRE, 2048, 200, 1000)
    assert lib.tap_coil_on(t, FIRE)
    assert lib.tap_coil_on(t, FIRE + 39_999)
    assert not lib.tap_coil_on(t, FIRE + 40_000)
    assert not lib.tap_coil_on(t, FIRE + 10**9)


def test_the_longest_gap_between_samples_is_kept(lib):
    t = Tap()
    lib.tap_begin(t, FIRE, 2048, 200, 1000)
    for dt in (10, 20, 270, 280):
        lib.tap_sample(t, FIRE + dt, 2048)
    assert t.max_gap_us == 250


@pytest.mark.parametrize("line, want", [
    (b"P7", (b"P", 7, 0, 0)),
    (b"T12 200 1000", (b"T", 12, 200, 1000)),
    (b"W", (b"W", 0, 0, 0)),
    (b"V", (b"V", 0, 0, 0)),
])
def test_commands(lib, line, want):
    c = Cmd()
    assert lib.tap_parse(line, C.byref(c))
    assert (c.op, c.n, c.threshold, c.blank_us) == want


@pytest.mark.parametrize("line", [
    b"", b"P", b"T1", b"T1 200", b"T1 0 1000", b"T1 2049 1000", b"T1 200 40000", b"T1 200 1000 5",
    b"P-1", b"P4294967296", b"AT+GCAP", b"P1x", b"W1", b"T1  200 1000",
])
def test_anything_else_is_refused(lib, line):
    assert not lib.tap_parse(line, C.byref(Cmd()))
