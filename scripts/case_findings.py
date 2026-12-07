#!/usr/bin/env python3
"""Write a Slice's format-check findings for the case library (the build-case workflow).

Usage:
    python scripts/case_findings.py <repo-root> --out findings.json [--geometry geometry.json]

Runs the format check (validate_board.format_findings) against this repo's spec/slice/formats.yaml and writes
its findings as a JSON list of {item, level, msg}. Exit 0 written; 1 the check skipped the board (no format
declared, no format entry, or not exactly one board file): such a board gets no case, and the case library could
not tell a skipped check from a board with nothing to report.

--geometry also writes the board as the check reads it (validate_board.board_geometry): outline, holes, bus row and
every footprint's courtyard, for the case library to check the board's own parts against the case.
"""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("validate_board", ROOT / "scripts" / "validate_board.py")
assert _spec is not None and _spec.loader is not None
vb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vb)


def case_findings(repo: Path, table: dict) -> tuple[list[dict], list[str]]:
    """The board's findings, and the notes saying the check skipped it (empty when it ran)."""
    found, notes = vb.format_findings(repo, table)
    return found, [n for n in notes if n.startswith("format: skipped")]


def main() -> int:
    ap = argparse.ArgumentParser(description="Write a Slice's format-check findings for the case library.")
    ap.add_argument("repo", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--geometry", type=Path, help="also write the board's geometry as JSON")
    a = ap.parse_args()
    table = yaml.safe_load((ROOT / "spec" / "slice" / "formats.yaml").read_text(encoding="utf-8"))
    found, skipped = case_findings(a.repo, table)
    if skipped:
        print("no case:", *skipped, sep="\n  ", file=sys.stderr)
        return 1
    a.out.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
    print(f"{len(found)} findings -> {a.out}")
    if a.geometry:
        (pcb,) = sorted((a.repo / "hardware").glob("*.kicad_pcb"))  # exactly one: the check did not skip
        geometry = vb.board_geometry(pcb.read_text(encoding="utf-8"))
        a.geometry.write_text(json.dumps(geometry) + "\n", encoding="utf-8")
        print(f"{len(geometry['fps'])} footprints -> {a.geometry}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
