"""The carrier's generator framework is vendored, not written here.

VENDORING CHAIN (ruling R80, 2026-12-19; each hop checked below)

    wl-sync   a49ee29  hardware/gen/kicad_sch.py, kicad_pcb.py     (the code's origin)
      -> wl-pcbr  b0f0358  wl_pcbr/kicad_sch.py, kicad_pcb.py, where the lab keeps them now.
         Its one change: the local library folder is the caller's (LOCAL_SYMDIR,
         LOCAL_FPROOT), not wl-sync's hardware/lib.
      -> wl-touchtrain hardware/gen/  (this repository): a four-line provenance header
         naming wl-pcbr @ b0f0358, then wl-pcbr's file byte for byte. Every importer here
         sets the library folder to hardware/lib.

Until R80 the chain ran wl-sync 2a2df15 -> wl-juicer 3c5d4f4 -> here. A generated board,
schematic, netlist and fab set were checked byte-identical across the change.

Checks: the sha256 of each file equals the one recorded here (always runs); the file starts
with HEADER; and, when the sibling checkout is present, the file with its header stripped
equals `git show b0f0358:wl_pcbr/<name>` in ../wl-pcbr. A sibling that is absent skips its
check rather than passing it.

To re-vendor: pick a new wl-pcbr commit, write HEADER + `git show <c>:wl_pcbr/<name>`, and
update PCBR_COMMIT, HEADER and SHA256 together, with wl.yaml's forked_from.
"""
import hashlib
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
GEN = ROOT / "hardware" / "gen"
PCBR = ROOT.parent / "wl-pcbr"

PCBR_COMMIT = "b0f0358299b1ce3a0d82fba6322158a0babc8257"
SHA256 = {
    "kicad_sch.py": "f37591e4f26726b15221efe26d1edd246e344007dd3b0275d8906e5fc1ec67d2",
    "kicad_pcb.py": "fea9ac5d18078b2b30ffc35d8290d6954cb8a15de1754e5515cc2244475ffea3",
}
HEADER = (
    "# Vendored from wl-pcbr @ b0f0358299b1ce3a0d82fba6322158a0babc8257"
    " (wl_pcbr/{stem}.py), ruling R80.\n"
    "# Do not edit locally without back-porting: fixes found here belong upstream.\n"
    "#   diff hardware/gen/{stem}.py <(git -C ../wl-pcbr show b0f0358:wl_pcbr/{stem}.py)\n"
    "# The local library folder is the caller's: every importer here sets it to hardware/lib.\n"
)


def _header(name: str) -> bytes:
    return HEADER.format(stem=name.removesuffix(".py")).encode()


def _git_show(repo: pathlib.Path, commit: str, path: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(repo), "show", f"{commit}:{path}"],
        check=True, capture_output=True,
    ).stdout


@pytest.mark.parametrize("name", sorted(SHA256))
def test_vendored_file_is_the_recorded_bytes(name):
    got = hashlib.sha256((GEN / name).read_bytes()).hexdigest()
    assert got == SHA256[name], (
        f"{name} differs from the copy of wl-pcbr {PCBR_COMMIT[:7]} recorded here. Do not "
        f"edit a vendored file here; fix it upstream and re-vendor."
    )


@pytest.mark.parametrize("name", sorted(SHA256))
def test_vendored_file_starts_with_the_wl_pcbr_provenance_header(name):
    assert (GEN / name).read_bytes().startswith(_header(name))


@pytest.mark.parametrize("name", sorted(SHA256))
def test_vendored_file_minus_header_equals_wl_pcbr(name):
    if not (PCBR / ".git").exists():
        pytest.skip(f"no wl-pcbr checkout at {PCBR}")
    body = (GEN / name).read_bytes()[len(_header(name)):]
    assert body == _git_show(PCBR, PCBR_COMMIT, f"wl_pcbr/{name}")


def test_wl_yaml_names_the_same_wl_pcbr_commit():
    """The manifest's forked_from and this test pin one commit, so re-vendoring cannot move
    one and leave the other."""
    manifest = (ROOT / "wl.yaml").read_text()
    for name in SHA256:
        stanza = (f"      package: wl-pcbr\n      at: wl_pcbr/{name}\n"
                  f"      commit: {PCBR_COMMIT}\n")
        assert stanza in manifest, f"wl.yaml's forked_from for {name} is not wl-pcbr {PCBR_COMMIT}"


@pytest.mark.parametrize("name", sorted(SHA256))
def test_every_importer_sets_the_library_folder(name):
    """wl-pcbr's default library folder is None (stock KiCad only). Each module here that
    imports the copy must point it at hardware/lib, or a custom part is not found."""
    stem = name.removesuffix(".py")
    attr = {"kicad_sch": "LOCAL_SYMDIR", "kicad_pcb": "LOCAL_FPROOT"}[stem]
    missing = []
    for path in sorted([*GEN.glob("*.py"), *(ROOT / "tests").glob("test_*.py")]):
        if path.name == name:
            continue
        text = path.read_text()
        if f"import {stem}" in text or f"from {stem} import" in text:
            if f"_{stem}_lib.{attr} = " not in text:
                missing.append(path.relative_to(ROOT).as_posix())
    assert not missing, f"set {stem}.{attr} to hardware/lib in: {missing}"
