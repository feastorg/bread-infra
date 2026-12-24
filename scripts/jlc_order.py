#!/usr/bin/env python3
"""Write a board's JLC order sheet, and mark the Gerber zip of a build that names no commit as not for order.

Usage:
    jlc_order.py <board repo> --out <KiBot output folder> --board NAME    (reads $SOURCE_STAMP)
    jlc_order.py <board repo> --is-bare    (prints `bare` or `assembled`, for hardware/Makefile)

The last step of hardware/Makefile's pcb_fab. From the files the build just made it writes
JLC/<board>_JLC_order.md: the values JLC's order form asks for, so a board can be ordered without opening
KiCad (docs/jlc-ordering.md, "The order sheet"). The first line is `Ready to order` or `DO NOT ORDER`, then
the reasons. A reason never fails the build; a missing or unreadable input does.

When the source stamp names no commit, the Gerber zip is renamed to <board>_JLC_gerbers_NOT_FOR_ORDER.zip.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import zipfile
from collections import Counter
from decimal import ROUND_HALF_DOWN, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import source_stamp  # noqa: E402
import validate_board as vb  # noqa: E402

# The order form's settings that are the same for every board. Their only home: the docs give the reasons.
FORM = [
    ("Delivery format", "Panel by Customer, 1 x 1"),
    ("Via covering", "Tented, no epoxy fill"),
    ("Edge rails, fiducials and tooling holes", "added by customer"),
    ("Remove the rails", "no"),
    ("BOM and CPL", "Complete File"),
    ("Product description", "Development Board, HS code 847330"),
]
# A bare board, with no part for JLC to place, is ordered as the board itself: no panel, no assembly.
BARE = "none, a bare board: JLC places no part"
# board_release.py packages a bare board by this line, which only a bare board's sheet has.
SINGLE_PCB = ("Delivery format", "Single PCB")
FORM_BARE = [
    SINGLE_PCB,
    ("Via covering", "Tented, no epoxy fill"),
    ("Product description", "Development Board, HS code 847330"),
]
STEPS_BARE = ["Choose the quantity.", "Pay."]
STEPS = [
    "Choose the quantity.",
    'On the BOM import, map the "LCSC Part #" column as the part number.',
    "Check the stock of every part, and any substitution JLC proposes.",
    "Check every part's position and rotation in the placement preview.",
    "Read the assembly terms and tick their box.",
    "Pay.",
]
# 0.0152 mm is the half-ounce inner copper of JLC's own stackups, such as JLC04161H-7628.
OUNCES = {0.0152: "0.5 oz", 0.035: "1 oz", 0.07: "2 oz"}
# KiCad's job file says "None" for a finish that was never set, and leaves an unset color out.
UNSET = {None, "", "None", "Not specified"}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def ounces(mm: float | None) -> str | None:
    return OUNCES.get(mm, f"UNKNOWN WEIGHT ({mm:g} mm)") if mm else None


def order_sheet(repo: Path, out: Path, board: str, stamp: str) -> str:
    hw, jlc = repo / "hardware", out / "JLC"
    jobs = sorted((out / "Gerbers").glob("*.gbrjob"))
    if len(jobs) != 1:
        raise ValueError(f"expected one .gbrjob in {out / 'Gerbers'}, found {len(jobs)}")
    job = json.loads(jobs[0].read_text(encoding="utf-8"))
    specs = job.get("GeneralSpecs", {})
    stackup = {layer.get("Name"): layer for layer in job.get("MaterialStackup", [])}
    bom, cpl, alignment, hand = (
        read_csv(jlc / f"{board}_{name}.csv") for name in ("JLC_BOM", "JLC_CPL", "JLC_alignment", "hand_assembly")
    )
    sides = sorted({row["Layer"] for row in cpl}, reverse=True)
    if not set(sides) <= {"top", "bottom"}:
        raise ValueError(f"{board}_JLC_CPL.csv: Layer {sides}, expected top or bottom")
    pcb = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in hw.glob("*.kicad_pcb"))
    bare = vb.bare_board(hw)

    # KiBot names each Gerber after the PCB it was plotted from: <board>_panel-* for the panel.
    panel_zip = any(
        n.startswith(f"{board}_panel-") for n in zipfile.ZipFile(jlc / f"{board}_JLC_gerbers.zip").namelist()
    )

    reasons: list[str] = []
    if bare and panel_zip:
        reasons.append("the Gerber zip is the panel's, but the board is bare: copy templates/hardware.Makefile")
    if not bare and not panel_zip:
        reasons.append("the Gerber zip is the board's own, but JLC places parts on it: it needs the panel")
    if not bare and not cpl:
        reasons.append("the board has JLC parts, but the CPL places none")
    if bare and cpl:
        # The build made a plain-board zip, but KiBot's CPL has parts for JLC to place: order neither.
        reasons.append(f"the CPL places {len(cpl)} part(s), but the board is bare: no fitted part has a C-number")
    if not bare and cpl:
        bought = Counter(ref.strip() for row in bom for ref in row["Designator"].split(","))
        placed = Counter(row["Designator"].strip() for row in cpl)
        for what, extra in (
            ("the CPL places, but the BOM does not have", placed - bought),
            ("the BOM has, but the CPL does not place", bought - placed),
        ):
            if extra:
                names = ", ".join(sorted(ref or "(no reference)" for ref in extra))
                reasons.append(f"{extra.total()} part(s) {what}: {names}")
    fields: list[tuple[str, str]] = []

    def field(label: str, values: dict[str, str | None]) -> str:
        """Add a value the job file gives in one or more places. One not set, not known, or not the same in each
        place is shown as it is, and is a reason not to order."""
        shown = {where: "NOT SET" if v in UNSET else str(v) for where, v in values.items()}
        same = len(set(shown.values())) == 1
        text = next(iter(shown.values())) if same else ", ".join(f"{where} {v}" for where, v in shown.items())
        if not same or text == "NOT SET" or text.startswith("UNKNOWN"):
            reasons.append(f"{label}: {text}")
        fields.append((label, text))
        return text

    # The stamp: <host>/<owner>/<repo> <revision> <commit or placeholder>.
    ready = source_stamp.orderable(stamp)
    if not ready:
        reasons.append(f"source stamp: `{stamp or 'none'}` is not a commit to order from")
    m = re.fullmatch(r"(\S+) (.+?) (\S+)", stamp)
    url, revision, commit = m.groups() if m else ("", "NOT SET", "NOT SET")
    fields += [("Board", board), ("Revision", revision), ("Commit", commit)]
    if ready:
        fields.append(("Source", f"<https://{url}/tree/{commit}>"))
    fields.append(("Stamp on the silkscreen", stamp if vb.has_source_stamp(pcb) else "none on this board"))

    exceptions, notes = vb.manifest_exceptions(repo)
    copper, no_stackup = vb.copper_findings(hw, exceptions)
    reasons += notes + no_stackup

    layers, thickness, size = specs.get("LayerNumber"), specs.get("BoardThickness"), specs.get("Size", {})
    field("Layers", {"": str(layers) if layers else None})
    field("PCB thickness", {"": f"{thickness:g} mm" if thickness else None})
    finish = specs.get("Finish")
    field("Surface finish", {"": "LeadFree HASL" if finish == vb.FAB_FINISH else finish})
    # The job file's size includes the outline's 0.05 mm line: 70.05 is a 70.0 mm board.
    x, y = (size.get(k) and Decimal(str(size[k])).quantize(Decimal("0.1"), ROUND_HALF_DOWN) for k in "XY")
    panel = "" if bare else " (JLC shows the larger panel)"
    field("Board size", {"": f"{x} x {y} mm{panel}" if x and y else None})

    def colors(what: str) -> dict[str, str | None]:
        return {side: stackup.get(f"{side} {what}", {}).get("Color") for side in ("Top", "Bottom")}

    def weights(names: list[str]) -> dict[str, str | None]:
        # For a board file with no stackup, KiCad's job file says 1 oz all the same.
        return {n: None if no_stackup else ounces(stackup.get(n, {}).get("Thickness")) for n in names}

    mask = field("PCB color", colors("Solder Mask"))
    field("Silkscreen", colors("Silk Screen"))
    outer = field("Outer copper weight", weights(["F.Cu", "B.Cu"]))
    if inner := [f"In{n}.Cu" for n in range(1, (layers or 0) - 1)]:
        field("Inner copper weight", weights(inner))

    side = "both sides" if len(sides) == 2 else f"{''.join(sides)} side"
    if bare or not sides:
        assembly = BARE
    elif len(sides) == 2 or outer != "1 oz":
        assembly = f"Standard, {side}"
    else:
        assembly = f"Economic, {side}"
        if mask != "Green":
            assembly += "; use Standard if the form refuses Economic"
    preview = [row["ref"] for row in alignment if "check it in JLC's preview" in row["result"]]
    by_hand = sum(len(row["Reference"].split()) for row in hand)
    fields.append(("PCB assembly", assembly))
    if not bare:
        fields += [
            ("BOM lines", str(len(bom))),
            ("Parts JLC places", str(len(cpl))),
            ("Check first in JLC's preview", ", ".join(preview) or "no part is marked"),
        ]
    fields.append(("Parts by hand", f"{by_hand}, listed in `{board}_hand_assembly.csv`"))

    findings = vb.fab_findings(repo, hw, exceptions) + copper
    reasons += [f"{f['item']}: {f['msg']}" for f in findings if f["level"] == "warning"]
    excepted = [f"{f['item']}: {f['msg']}" for f in findings if f["level"] == "excepted"]
    parts = vb.prefab_parts(hw)[0] + vb.schematic_only_parts(hw)
    reasons += [f"{ref}: {msg}" for ref, msg in vb.prefab_findings(parts)]
    reasons += [
        f"{v['ref']} pad {v['pad']}: {v['what']} in a pad with paste"
        for v in vb.vias_in_pads(pcb)
        if v["paste"] and not vb.not_by_jlc(v, parts)
    ]
    pins, unknown = vb.pin_fits(hw)
    holes = vb.hole_rings(pcb) + pins
    reasons += [f"{part}: {msg}" for level, part, msg in holes if level == "error"]
    look = [f"{part}: {msg}" for level, part, msg in holes if level == "note"]
    look += [f"{part}: pin size not in the table" for part in unknown]

    gerbers = f"`{board}_JLC_gerbers{'' if ready else '_NOT_FOR_ORDER'}.zip`"
    if bare:
        files = [("Gerber file", f"{gerbers}, the board itself, not a panel")]
    else:
        files = [
            ("Gerber file", gerbers),
            ("BOM file", f"`{board}_JLC_BOM.csv`"),
            ("CPL file", f"`{board}_JLC_CPL.csv`"),
        ]

    def section(title: str, pairs: list[tuple[str, str]]) -> list[str]:
        return ["", title, "", *(f"- {label}: {value}" for label, value in pairs)]

    lines = ["DO NOT ORDER", "", *(f"- {r}" for r in reasons)] if reasons else ["Ready to order"]
    lines += section(f"# {board}: JLC order sheet", fields)
    if excepted:
        lines += ["", "## Off the baseline on purpose", "", *(f"- {e}" for e in excepted)]
    if look:
        lines += ["", "## Holes to check by hand", "", *(f"- {n}" for n in look)]
    lines += section("## Files to upload", files)
    lines += section("## The same on every board", FORM_BARE if bare else FORM)
    lines += ["", "## By hand", "", *(f"{n}. {step}" for n, step in enumerate(STEPS_BARE if bare else STEPS, 1))]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("repo", type=Path)
    ap.add_argument("--out", type=Path, help="KiBot's output folder, hardware/Generated")
    ap.add_argument("--board", help="the name the JLC files start with")
    ap.add_argument("--is-bare", action="store_true", help="print `bare` if JLC places no part, and stop")
    args = ap.parse_args(argv)
    if args.is_bare:
        hw = args.repo / "hardware"
        if not any(hw.glob("*.kicad_pcb")):
            print(f"jlc_order: no .kicad_pcb in {hw}", file=sys.stderr)
            return 1
        print("bare" if vb.bare_board(hw) else "assembled")
        return 0
    if args.out is None or args.board is None:
        ap.error("--out and --board are required")
    if not re.fullmatch(r"[\w.-]+", args.board):
        ap.error(f"--board {args.board!r} is not a plain file name")
    stamp = os.environ.get("SOURCE_STAMP", "")
    jlc = args.out / "JLC"
    sheet = jlc / f"{args.board}_JLC_order.md"
    gerbers = jlc / f"{args.board}_JLC_gerbers.zip"
    not_for_order = jlc / f"{args.board}_JLC_gerbers_NOT_FOR_ORDER.zip"
    sheet.unlink(missing_ok=True)  # a run that fails must not leave an earlier run's `Ready to order`
    try:
        if not gerbers.is_file():
            raise ValueError(f"{gerbers} is missing")
        text = order_sheet(args.repo, args.out, args.board, stamp)
    except (OSError, ValueError, KeyError) as e:
        print(f"jlc_order: {e}", file=sys.stderr)
        return 1
    if source_stamp.orderable(stamp):
        not_for_order.unlink(missing_ok=True)
    else:
        gerbers.replace(not_for_order)
    sheet.write_text(text, encoding="utf-8")
    print(f"jlc_order: {sheet}: {text.splitlines()[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
