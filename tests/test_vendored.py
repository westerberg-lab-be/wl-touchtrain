"""The carrier's generator framework is vendored, not written here.

VENDORING CHAIN (each hop checked below)

    wl-sync   2a2df15  hardware/gen/kicad_sch.py, kicad_pcb.py     (origin)
      -> wl-juicer 3c5d4f4 (branch wl-juicer-build), the last commit that touched either
         file there; it prepends a four-line provenance header naming wl-sync @ 2a2df15
      -> wl-touchtrain hardware/gen/  (this repository), byte-identical to wl-juicer's
         3c5d4f4 blobs, header included

Two checks: the sha256 of each file equals the one recorded here for wl-juicer 3c5d4f4
(always runs), and, when the sibling checkouts are present, the file equals
`git show 3c5d4f4:hardware/gen/<name>` in ../wl-juicer, and with its header stripped
equals `git show 2a2df15:hardware/gen/<name>` in ../wl-sync. A sibling that is absent
skips its check rather than passing it.

To re-vendor: pick a new wl-juicer commit, `git show <c>:hardware/gen/<name>`, update
COMMIT and SHA256 together.
"""
import hashlib
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
GEN = ROOT / "hardware" / "gen"
JUICER = ROOT.parent / "wl-juicer"
SYNC = ROOT.parent / "wl-sync"

COMMIT = "3c5d4f4"      # wl-juicer, branch wl-juicer-build
SYNC_COMMIT = "2a2df15"
SHA256 = {
    "kicad_sch.py": "af64750511789880ac45abfbf0af88b1ef7aef03952890e1143701adbf3a3242",
    "kicad_pcb.py": "6096e9b4b63da33930b9470500e507d2bd65a9dc7690bbb21e1894531a72e5bf",
}
HEADER = (
    "# Vendored from wl-sync @ 2a2df15 (hardware/gen/). Do not edit locally without\n"
    "# back-porting: fixes found here belong upstream, and drift between the two copies\n"
    "# is the failure mode this note exists to make visible.\n"
    "#   diff hardware/gen/{name} ../wl-sync/hardware/gen/{name}\n"
)


def _git_show(repo: pathlib.Path, commit: str, name: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(repo), "show", f"{commit}:hardware/gen/{name}"],
        check=True, capture_output=True,
    ).stdout


@pytest.mark.parametrize("name", sorted(SHA256))
def test_vendored_file_is_the_named_wl_juicer_commit_byte_for_byte(name):
    got = hashlib.sha256((GEN / name).read_bytes()).hexdigest()
    assert got == SHA256[name], (
        f"{name} differs from wl-juicer {COMMIT}. Do not edit a vendored file here; "
        f"fix it upstream and re-vendor."
    )


@pytest.mark.parametrize("name", sorted(SHA256))
def test_vendored_file_starts_with_the_wl_sync_provenance_header(name):
    assert (GEN / name).read_bytes().startswith(HEADER.format(name=name).encode())


@pytest.mark.parametrize("name", sorted(SHA256))
def test_vendored_file_equals_git_show_in_wl_juicer(name):
    if not (JUICER / ".git").exists():
        pytest.skip(f"no wl-juicer checkout at {JUICER}")
    assert (GEN / name).read_bytes() == _git_show(JUICER, COMMIT, name)


@pytest.mark.parametrize("name", sorted(SHA256))
def test_vendored_file_minus_header_equals_wl_sync_origin(name):
    if not (SYNC / ".git").exists():
        pytest.skip(f"no wl-sync checkout at {SYNC}")
    body = (GEN / name).read_bytes()[len(HEADER.format(name=name).encode()):]
    assert body == _git_show(SYNC, SYNC_COMMIT, name)
