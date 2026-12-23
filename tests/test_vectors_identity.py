"""The identity feed's vector file and note are what wl-xcon builds against. These tests keep both
true to the code, and complete."""

import dataclasses
import json
from pathlib import Path

import pytest

from wl_touchtrain.faceid import answers, feed, service, vectors
from wl_touchtrain.faceid.feed import FeedError, decode, encode

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "docs" / "identity-vectors" / "identity-v1.json"
NOTE = ROOT / "docs" / "identity-feed-note.md"


@pytest.fixture(scope="module")
def data():
    return json.loads(FILE.read_text())


def test_the_file_is_what_the_generator_writes():
    assert FILE.read_text() == vectors.render(vectors.identity_vectors())


def test_every_line_decodes_as_recorded(data):
    for v in data["valid"]:
        msg = decode(vectors.line_of(v), v["sender"])
        assert vectors.to_json(msg) == v["msg"]
        assert decode(encode(msg), v["sender"]) == msg
    for v in data["invalid"]:
        with pytest.raises(FeedError) as caught:
            decode(vectors.line_of(v), v["sender"])
        assert caught.value.kind == v["kind"], v


def test_every_scenario_replays(data):
    for s in data["scenarios"]:
        assert vectors.replay(s) == s["answers"], s["name"]


def test_each_scenario_shows_what_its_name_says(data):
    """The outcomes written by hand, so a wrong rule cannot regenerate itself into the file."""
    got = {s["name"]: [(a["drank"]["n"], a["drank"]["reason"] or a["drank"]["animal"] or "nobody")
                       for a in s["answers"]] for s in data["scenarios"]}
    assert got == {
        "animal": [(1, "m07")],
        "nobody": [(1, "nobody")],
        "view_blocked": [(1, "view_blocked")],
        "stall": [(1, "camera_stopped")],
        "cut_short": [(1, "cut_short"), (2, "nobody")],
        "animal_then_cut_short": [(1, "m07"), (2, "nobody")],
        "next_dose_at_the_end": [(1, "nobody"), (2, "nobody")],
        "next_dose_before_this_dose_end": [(1, "m07"), (2, "m08")],
        "several": [(1, "several")],
        "several_with_an_unknown": [(1, "several")],
        "unsure": [(1, "unsure")],
        "unknown_face": [(1, "not_enrolled")],
        "outside_the_session": [(1, "not_enrolled")],
        "missing_dose_end": [(1, "nobody")],
        "no_looks": [(1, "camera_stopped")],
        "judge_off": [(1, "judge_off")],
        "restarted": [(1, "restarted")],
        "resend": [(1, "m07"), (1, "m07")],
        "reused_number": [(1, "m07"), (1, "nobody")],
        "new_session": [(1, "nobody")],
        "reconnect_two_rewards": [(1, "cut_short"), (2, "m08")],
        "reconnect_missed_dose_end": [(1, "nobody")],
        "reconnect_answer_lost": [(1, "m07"), (1, "m07")],
    }


def test_every_type_kind_and_reason_is_covered(data):
    assert {(v["sender"], v["msg"]["type"]) for v in data["valid"]} == {
        ("host", "hello"), ("host", "dose"), ("host", "dose_end"), ("service", "hello"),
        ("service", "reading"), ("service", "drank"), ("service", "error")}
    assert {v["msg"]["seen"] for v in data["valid"] if v["msg"]["type"] == "reading"} \
        == set(feed.SEEN)
    assert {v["kind"] for v in data["invalid"]} == set(feed.KINDS)
    reasons = {a["drank"]["reason"] for s in data["scenarios"] for a in s["answers"]}
    assert reasons == {None, *feed.REASONS}
    assert {v["msg"]["reason"] for v in data["valid"] if v["msg"]["type"] == "drank"} \
        == {None, *feed.REASONS}


def test_the_note_names_every_field_reason_and_constant():
    note = NOTE.read_text()
    names = {f.name for cls in (feed.HostHello, feed.Unanswered, feed.Dose, feed.DoseEnd, feed.ServiceHello,
                                feed.Reading, feed.Drank, feed.Error)
             for f in dataclasses.fields(cls)}
    words = {*feed.SEEN, *feed.GIVEN, *feed.RESULTS, *feed.REASONS, *feed.CLOSE_REASONS}
    assert [w for w in sorted(names | words) if f"`{w}`" not in note] == []
    for value in (service.SOCKET, f"{feed.MAX_LINE} bytes", f"{feed.MAX_JPEG} bytes",
                  f"`stale_ms` | {answers.STALE_NS // 10**6}",
                  f"`answer_ms` | {answers.ANSWER_NS // 10**6}",
                  f"soonest answer | {answers.SETTLE_NS // 10**6} ms after",
                  f"judging a reward heard of late | {answers.KEEP_LOOKS_NS // (60 * 10**9)} minutes",
                  f"after `dose_end` | {answers.WINDOW_NS // 10**9} s",
                  f"missing `dose_end` | {answers.NO_END_NS // 10**9} s",
                  f"most often | every {service.PICTURE_NS // 10**9} s",
                  f"unknown face | {service.NEW_FACE_NS // 10**9} s"):
        assert value in note, value
