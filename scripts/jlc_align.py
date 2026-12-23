#!/usr/bin/env python3
"""Align each JLC-placed part with the footprint JLC places it by, and gate the CPL on it.

Usage:
    jlc_align.py fetch <board repo> [C25804 ...] [--store DIR] [--table FILE]
    jlc_align.py check <board repo> [--table FILE] [--kibot FILE] [--report FILE] [--hand FILE]

JLC places a part by the EasyEDA footprint of its LCSC number, not by our KiCad footprint. Where the two
differ in origin or orientation, the CPL needs a correction (docs/jlc-ordering.md, "Placement alignment").

`fetch` runs locally, never in CI. For every C-number on the board (or the ones named) it asks EasyEDA's
Pro host for the part's footprint and symbol, keeps each answer as delivered in the answer store (a private
file library with an index.csv; --store or $JLC_ANSWER_STORE), aligns our footprint's pads onto JLC's with
the vendored jlcfootprint resolver, and writes one row per (LCSC number, footprint, footprint hash) to
data/jlc-placement.csv.

`check` runs in CI and reads only that table. It fails when a part has no row, when its footprint changed
since the row was written, when the resolver could not fit or orient it, when the pads still miss by more
than RESIDUAL_TOLERANCE_MM after the correction, or when pin 1 or the polarity does not land on the matching
pad. It writes the per-board report and the KiBot config whose `jlc_rotations` filter carries one
rotations_and_offsets rule per C-number, and the hand-assembly list: every part to buy that JLC does not
place, by the pre-fab check's rule for what is a part, with the schematic's parts that have no footprint.

A footprint that merges pads JLC draws apart, such as a FET's drain leads and tab, or the other way round, is
judged with the pads of each pin taken together (merged_row).
"""

from __future__ import annotations

import argparse
import csv
import datetime
import hashlib
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "vendor"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import validate_board  # noqa: E402
from jlcfootprint.boardfile import footprint_pads, parse_kicad_pcb  # noqa: E402
from jlcfootprint.easyeda_client import DEVICES_URL, DOCUMENT_URL, EasyEdaClient  # noqa: E402
from jlcfootprint.easyeda_parse import (  # noqa: E402
    ComponentRecord,
    assemble_record,
    parse_devices_response,
    parse_pro_pads,
    parse_puuid_response,
    parse_symbol_response,
)
from jlcfootprint.fit import MIN_OVERLAP, Placement, align, group_fit, package_origin, signal_name, transformed  # noqa: E402
from jlcfootprint.geometry import (  # noqa: E402
    EASYEDA_UNIT_MM,
    Pad,
    ccw_correction,
    easyeda_pads_to_mm,
    mirror_box,
    mirror_y,
    normal_number,
    pad_geom,
    rotate,
)
from jlcfootprint.polarity import is_no_function  # noqa: E402
from jlcfootprint.resolver import Verdict  # noqa: E402
from jlcfootprint.resolving import resolve_record  # noqa: E402
from jlcfootprint.verdicts import verdict_key  # noqa: E402

TABLE = ROOT / "data" / "jlc-placement.csv"
# The pads' RMS centre distance after the correction. The resolver's fit grade already requires every JLC pad to
# land on our copper of its number; the residual adds a bound on how far the two land patterns differ. A DPAK's
# or an MSOP's lead pads sit 0.3 mm further out on KiCad's footprint than on JLC's (0.306 mm on HEAT's C400894).
RESIDUAL_TOLERANCE_MM = 0.5
# The fetch names itself, never a browser; JLC_USER_AGENT overrides it.
USER_AGENT = os.environ.get("JLC_USER_AGENT", "bread-infra-jlc-align/1.0")
# One request every two seconds: the pace kicad-jlcpcb-tools keeps for its batch lookups, and slower than the one
# per 1 to 1.2 s it keeps for documents.
REQUEST_GAP_S = 2.0
# The grid the merged-pad check samples copper on.
SAMPLE_MM = 0.04
MILS_PER_UNIT = 10.0  # EasyEDA Pro's mils to its classic canvas unit
LCSC_PART = re.compile(r"^C\d+$")
FETCH_HINT = "just jlc-fetch <path to {repo}> {lcsc}"


Point = tuple[float, float]
Outline = list[Point]


@dataclass
class Part:
    """A fitted part JLC places: its board facts and its footprint's pads in the footprint's own frame."""

    ref: str
    lcsc: str
    footprint: str
    bottom: bool
    placed: float
    pads: list[Pad]
    courtyard: tuple[float, float, float, float] | None
    key: str
    # A custom pad's copper by (number, x, y), None when it is not made of straight-edged polygons.
    outlines: dict[tuple[str, float, float], list[Outline] | None] = field(default_factory=dict)
    nets: dict[str, set[str]] = field(default_factory=dict)  # the nets each pad number is on


@dataclass
class Row:
    """One row of data/jlc-placement.csv: the verdict for one LCSC number on one footprint.

    angle is the correction KiBot adds to the placed angle (after mirroring a bottom part's). offset_x_mm and
    offset_y_mm are where JLC's package origin sits in our footprint's own frame (KiCad axes, y down, a bottom
    part read as if on top): the point JLC's Mid X/Y must name."""

    lcsc: str
    footprint: str
    footprint_hash: str
    package: str = ""
    status: str = "unknown"
    fit: str = ""
    method: str = ""
    angle: str = ""
    offset_x_mm: str = ""
    offset_y_mm: str = ""
    residual_mm: str = ""
    pin1: str = "unknown"
    notes: str = ""
    checked: str = ""

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.lcsc, self.footprint, self.footprint_hash)


COLUMNS = [f.name for f in fields(Row)]


def natural(ref: str) -> tuple:
    m = re.match(r"^(\D*)(\d*)", ref)
    return (m.group(1), int(m.group(2) or 0), ref) if m else (ref, 0, ref)


def symbol_pin_names(hw: Path) -> dict[str, dict[str, str]]:
    """Each schematic reference's pin names by pin number, from the symbols the schematic embeds.

    A board whose pads carry no pin functions (KiCad writes them only on an update from the schematic) still
    has them in the schematic; the resolver needs them to tell a diode's cathode or a MOSFET's drain. A name
    of `~` is no name."""
    vb = validate_board
    out: dict[str, dict[str, str]] = {}
    root = vb.root_sheet_uuid(hw)
    for sch in sorted(hw.glob("*.kicad_sch")):
        try:
            tree = vb.parse_sexpr(sch.read_text(errors="ignore"))
        except (IndexError, ValueError):
            continue
        lib = {s[1]: s for s in vb._kids(vb._kid(tree, "lib_symbols") or ["lib_symbols"], "symbol")}

        def pins(node: list) -> dict[str, str]:
            found = {}
            for kid in node:
                if isinstance(kid, list) and kid and kid[0] == "pin":
                    name, number = vb._kid(kid, "name"), vb._kid(kid, "number")
                    if name and number and name[1] not in ("", "~"):
                        found[number[1]] = name[1]
                elif isinstance(kid, list) and kid and kid[0] == "symbol":
                    found.update(pins(kid))
            return found

        for sym in vb._kids(tree, "symbol"):
            lib_id = vb._kid(sym, "lib_id")
            if not lib_id or lib_id[1] not in lib:
                continue
            names = pins(lib[lib_id[1]])
            for ref in vb.symbol_refs(sym, root):
                out.setdefault(ref, {}).update(names)
    return out


def custom_outlines(pad: list, turn: float) -> list[Outline] | None:
    """A custom pad's copper in its footprint's frame: its anchor and its filled polygons. None when it has any other
    primitive, an anchor that is not a rectangle, or an angle that is not a quarter turn."""
    vb = validate_board
    at, size = vb._kid(pad, "at"), vb._kid(pad, "size")
    options = vb._kid(pad, "options") or []
    if not at or not size or (vb._kid(options, "anchor") or ["", "circle"])[1] != "rect" or turn % 90:
        return None
    w, h = float(size[1]) / 2, float(size[2]) / 2
    local: list[Outline] = [[(-w, -h), (w, -h), (w, h), (-w, h)]]
    for shape in vb._kid(pad, "primitives") or []:
        if not isinstance(shape, list):
            continue
        pts = vb._kid(shape, "pts") or []
        width, fill = vb._kid(shape, "width"), vb._kid(shape, "fill")
        if shape[0] != "gr_poly" or any(p[0] != "xy" for p in pts[1:]):
            return None
        if (width and float(width[1])) or (fill and fill[1] not in ("yes", "solid")):
            return None
        local.append([(float(p[1]), float(p[2])) for p in pts[1:]])
    x, y = float(at[1]), float(at[2])
    turned = [[validate_board._rot(px, py, turn) for px, py in outline] for outline in local]
    return [[(x + px, y + py) for px, py in outline] for outline in turned]


def pad_copper(fp: list) -> tuple[dict, dict[str, set[str]]]:
    """What the resolver's pads leave out: Part.outlines and Part.nets, from a board's footprint node."""
    vb = validate_board
    fp_at = vb._kid(fp, "at") or []
    placed = float(fp_at[3]) if len(fp_at) > 3 else 0.0
    outlines, nets = {}, {}
    for pad in vb._kids(fp, "pad"):
        at, net = vb._kid(pad, "at"), vb._kid(pad, "net")
        if not at or not any(layer.endswith(".Cu") for layer in (vb._kid(pad, "layers") or [])[1:]):
            continue
        number = normal_number(pad[1])
        if net:
            nets.setdefault(number, set()).add(net[-1])
        if pad[3] == "custom":
            turn = (float(at[3]) if len(at) > 3 else 0.0) - placed
            outlines[(number, float(at[1]), float(at[2]))] = custom_outlines(pad, turn)
    return outlines, nets


def sides(outline: Outline) -> list[tuple[Point, Point]]:
    return list(zip(outline, outline[1:] + outline[:1], strict=True))


def rounded(point: Point) -> list[float]:
    return [round(v, 3) + 0.0 for v in point]


def part_key(pads: list[Pad], outlines: dict) -> str:
    """The row's footprint hash: the resolver's, which covers pads and pin functions, with the custom pads' outlines,
    which it leaves out."""
    key = verdict_key(pads)
    if not outlines:
        return key
    # Edges with their ends in order, so that a flipped footprint, whose outlines run the other way, keys the same.
    edges = [
        [n, *rounded((x, y)), shapes and sorted(sorted([rounded(a), rounded(b)]) for s in shapes for a, b in sides(s))]
        for (n, x, y), shapes in sorted(outlines.items())
    ]
    return hashlib.blake2b(json.dumps([key, edges]).encode(), digest_size=8).hexdigest()


def board_parts(repo: Path) -> tuple[list[Part], list[str]]:
    """The board's fitted parts with a C-number in LCSC, as KiBot's jlc_parts filter picks them, and problems.

    A pad with no pin function takes its symbol pin's name from the schematic."""
    hw = repo / "hardware"
    fitted, _ = validate_board.prefab_parts(hw)
    wanted = {p["ref"]: p["lcsc"] for p in fitted if LCSC_PART.match(p["lcsc"])}
    names = symbol_pin_names(hw)
    parts, problems = [], []
    for pcb in sorted(hw.glob("*.kicad_pcb")):
        copper = {}
        for node in validate_board._kids(validate_board.parse_sexpr(pcb.read_text(errors="ignore")), "footprint"):
            for prop in validate_board._kids(node, "property"):
                if prop[1] == "Reference" and prop[2] in wanted:
                    copper[prop[2]] = pad_copper(node)
        for fp in parse_kicad_pcb(str(pcb)):
            lcsc = wanted.pop(fp.reference, None)
            if lcsc is None:
                continue
            pin_names = names.get(fp.reference, {})
            pads, courtyard = footprint_pads(fp), fp.courtyard
            pads = [p if p.pin_function else p._replace(pin_function=pin_names.get(p.number, "")) for p in pads]
            outlines, nets = copper.get(fp.reference, ({}, {}))
            if fp.is_bottom:
                pads = mirror_y(pads)
                outlines = {
                    (n, x, -y): shapes and [[(px, -py) for px, py in s] for s in shapes]
                    for (n, x, y), shapes in outlines.items()
                }
                courtyard = None if courtyard is None else mirror_box(courtyard)
            parts.append(
                Part(
                    fp.reference,
                    lcsc,
                    fp.footprint_name,
                    fp.is_bottom,
                    fp.placed_rotation,
                    pads,
                    courtyard,
                    part_key(pads, outlines),
                    outlines,
                    nets,
                )
            )
    problems += [f"{ref}: no footprint on the board to align" for ref in sorted(wanted, key=natural)]
    return sorted(parts, key=lambda p: natural(p.ref)), problems


# ---------------------------------------------------------------------------
# The table
# ---------------------------------------------------------------------------


def read_table(path: Path) -> dict[tuple[str, str, str], Row]:
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            raise SystemExit(f"{path}: header is {reader.fieldnames}, expected {COLUMNS}")
        rows = [Row(**r) for r in reader]
    return {r.key: r for r in rows}


def write_table(path: Path, rows: dict[tuple[str, str, str], Row]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLUMNS)
        for key in sorted(rows, key=lambda k: (int(k[0][1:]), k[1], k[2])):
            r = rows[key]
            w.writerow([getattr(r, c) for c in COLUMNS])


def pin1_verdict(v: Verdict, kicad_numbers: frozenset[str] | None = None) -> str:
    """Whether pin 1, or a polarized part's reference terminal, lands on the pad of the same meaning.

    `ok`: it does. `ok, ...`: it does, with the caveat named. Anything else fails the check. A part with no pad 1
    among `kicad_numbers` (a USB-C's A1...B12) has no pin 1 to find: a fit that paired its pads by name gives
    `ok, no pad 1: ...`, which resolve_row keeps only if JLC's drawing mirrored does not fit too."""
    if v.status not in ("green", "yellow"):
        return "unknown"
    if v.method == "polarity":
        if v.polarity_light == "green":
            return "ok"
        if v.polarity_light == "yellow":
            return "ok, JLC's pin-1 mark is on the other terminal"
        return "unknown"
    if v.method in ("axis", "shape"):
        return "n/a, not polarized"
    paired = v.paired_numbers
    if paired.get("1") == "1":
        return "ok"
    if "1" in paired:
        return f"ok, JLC pad 1 pairs with our pad {paired['1']} by pin function"
    if kicad_numbers is not None and "1" not in kicad_numbers and v.paired_by_name and len(paired) >= 2:
        return f"ok, no pad 1: {len(paired)} pads pair by name, the mirror image does not fit"
    return "unknown"


def mirrored(record: ComponentRecord) -> ComponentRecord:
    pads = [{**p, "x": -p["x"], "rotation": -p.get("rotation", 0.0)} for p in record.pads]
    for p in pads:
        if "outline" in p:
            p["outline"] = [(-x, y) for x, y in p["outline"]]
    return replace(record, pads=pads, footprint_shapes=[], symbol_shapes=[])


def mirror_fits(part: Part, record: ComponentRecord) -> bool:
    """Does JLC's drawing, mirrored, fit our footprint too? Names on one line fit a mirror image as well as the
    part, so only the pads off that line tell them apart."""
    v = resolve_record(part.pads, part.footprint.split(":")[-1], mirrored(record), kicad_courtyard=part.courtyard)
    return v.status in ("green", "yellow")


# ---------------------------------------------------------------------------
# Merged pads
# ---------------------------------------------------------------------------


class Refused(Exception):
    """Why a part does not fit with its merged pads paired by pin name."""


class NotComparable(Refused):
    """Why its pads cannot be paired by pin name at all: this says nothing about a part the resolver fitted."""


@dataclass
class Copper:
    """One pad, ours or JLC's, for the merged check: its number, pin name, outlines and their box."""

    number: str
    name: str
    outlines: list[Outline]

    @property
    def box(self) -> Pad:
        return outline_box([self], self.number)


def outline_box(pads: list[Copper], number: str = "") -> Pad:
    points = [p for pad in pads for outline in pad.outlines for p in outline]
    x0, x1 = min(x for x, _ in points), max(x for x, _ in points)
    y0, y1 = min(y for _, y in points), max(y for _, y in points)
    return Pad(number, (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0)


def pad_box(pad: Pad) -> list[Outline]:
    if pad.rotation % 90:
        raise NotComparable(f"pad {pad.number} is turned {pad.rotation:g} degrees")
    x, y, w, h = pad_geom(pad)
    w, h = w / 2, h / 2
    return [[(x - w, y - h), (x + w, y - h), (x + w, y + h), (x - w, y + h)]]


def on_copper(point: Point, pads: list[Copper]) -> bool:
    x, y = point
    for outline in (o for pad in pads for o in pad.outlines):
        inside = False
        for (x0, y0), (x1, y1) in sides(outline):
            if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                inside = not inside
        if inside:
            return True
    return False


def samples(pad: Copper) -> list[Point]:
    """Points over the pad's copper, SAMPLE_MM apart."""
    box = pad.box
    nx, ny = max(1, round(box.width / SAMPLE_MM)), max(1, round(box.height / SAMPLE_MM))
    x0, y0 = box.x - box.width / 2, box.y - box.height / 2
    grid = [(x0 + box.width * (i + 0.5) / nx, y0 + box.height * (j + 0.5) / ny) for i in range(nx) for j in range(ny)]
    return [p for p in grid if on_copper(p, [pad])]


def share_on(pad: Copper, others: list[Copper]) -> float:
    """The share of the pad's copper that lies on the others'."""
    points = samples(pad)
    return sum(on_copper(p, others) for p in points) / len(points) if points else 0.0


def touch(a: Copper, b: Copper) -> bool:
    p, q = a.box, b.box
    if abs(p.x - q.x) >= (p.width + q.width) / 2 or abs(p.y - q.y) >= (p.height + q.height) / 2:
        return False
    return share_on(a, [b]) > 0 or share_on(b, [a]) > 0


def pin_name(label: str, number: str) -> str:
    return "" if is_no_function(label) else signal_name(label, number)


def our_copper(part: Part) -> tuple[list[Copper], list[Copper]]:
    """Our pads, and the unnumbered copper that touches none of them. An unnumbered pad on a numbered pad's copper
    belongs to its pin; the resolver's pads already leave out paste-only ones."""
    numbered, blank = [], []
    for p in part.pads:
        outlines = part.outlines.get((p.number, p.x, p.y)) if p.shape == "custom" else pad_box(p)
        if outlines is None:
            raise NotComparable(f"our custom pad {p.number or 'with no number'} has an outline that cannot be read")
        name = pin_name(p.pin_function, p.number)
        if p.number and not name:
            raise NotComparable(f"our pad {p.number} has no pin name")
        (numbered if p.number else blank).append(Copper(p.number, name, outlines))
    loose = []
    for pad in blank:
        names = {p.name for p in numbered if touch(pad, p)}
        if len(names) > 1:
            raise Refused(f"unnumbered copper joins {' and '.join(sorted(names))}")
        if names:
            numbered.append(Copper("", names.pop(), pad.outlines))
        else:
            loose.append(pad)
    return numbered, loose


def jlc_copper(record: ComponentRecord) -> list[Copper]:
    labels: dict[str, set[str]] = {}
    for pin in record.symbol_pins:
        labels.setdefault(pin.number, set()).add(pin_name(pin.label, pin.number))
    out = []
    for raw, pad in zip(record.pads, easyeda_pads_to_mm(record.pads), strict=True):
        if not pad.number:
            raise NotComparable("JLC's footprint has a pad with no number")
        names = labels.get(pad.number, set())
        if len(names) != 1 or "" in names:
            raise NotComparable(f"JLC's symbol does not name pad {pad.number}")
        outline = raw.get("outline")
        if not outline and "POLY" in pad.shape.upper():
            raise NotComparable(f"JLC pad {pad.number} is a polygon with no outline")
        outlines = [[(x * EASYEDA_UNIT_MM, y * EASYEDA_UNIT_MM) for x, y in outline]] if outline else pad_box(pad)
        out.append(Copper(pad.number, next(iter(names)), outlines))
    return out


def net_problem(part: Part) -> str | None:
    """Pads merged by pin name must share a net on this board. The footprint hash does not cover nets, so `check`
    asks again."""
    nets: dict[str, set[str]] = {}
    for p in part.pads:
        if p.number:
            nets.setdefault(pin_name(p.pin_function, p.number), set()).update(part.nets.get(p.number, ()))
    split = sorted(name for name, on in nets.items() if len(on) > 1)
    return f"our {', '.join(split)} pads are on different nets" if split else None


@dataclass
class Merge:
    """Our pads and JLC's, paired: `single` by number, one pad on each side; `merged` by pin name."""

    single: dict[str, tuple[Copper, Copper]]
    merged: dict[str, tuple[list[Copper], list[Copper]]]
    ours: list[Copper]
    loose: list[Copper]

    def placement(self) -> Placement:
        """JLC's drawing on our pads: each single pad is a point, and each merged pin the centre of its box, counted
        once per pad it merges, so that a FET's drain weighs against its leads as it does when drawn as pads."""
        ours = {n: k.box for n, (k, _) in self.single.items()}
        jlc = {n: j.box for n, (_, j) in self.single.items()}
        for name, (k, j) in self.merged.items():
            for i in range(max(len(k), len(j))):
                ours[f"pin {name} {i}"], jlc[f"pin {name} {i}"] = outline_box(k), outline_box(j)
        return align(ours, jlc)

    def judge(self, at: Placement) -> None:
        """Raise Refused unless every pad fits at the placement: a single pad as the resolver grades it, its centre
        inside our pad of its number; a merged pin's JLC pads each by centre and half their copper on ours; each of
        our pads of a merged pin half under JLC's; and no JLC pad on another pin's copper."""

        def moved(pad: Copper) -> Copper:
            def move(p: Point) -> Point:
                x, y = rotate(*p, at.rotation_deg)
                return x + at.offset_x, y + at.offset_y

            return Copper(pad.number, pad.name, [[move(p) for p in o] for o in pad.outlines])

        ours = [moved(p) for p in self.ours]
        loose = [moved(p) for p in self.loose]
        for number, (k, j) in self.single.items():
            if group_fit([transformed(k.box, at)], j.box)[0] != 2 or not on_copper((j.box.x, j.box.y), [moved(k)]):
                raise Refused(f"JLC pad {number} misses our pad {number}")
        for name, (_, theirs) in self.merged.items():
            own = [p for p in ours if p.name == name]
            for j in theirs:
                if not on_copper((j.box.x, j.box.y), own) or share_on(j, own) < MIN_OVERLAP:
                    raise Refused(f"JLC pad {j.number} misses our {name} copper")
            for k in own:
                if share_on(k, theirs) < MIN_OVERLAP:
                    raise Refused(f"our pad {k.number or 'with no number'} ({name}) has no JLC pad on it")
        for j in [j for _, j in self.single.values()] + [j for _, theirs in self.merged.values() for j in theirs]:
            for k in [p for p in ours if p.name != j.name] + loose:
                if touch(j, k):
                    raise Refused(f"JLC pad {j.number} ({j.name}) touches our {k.name or 'unnumbered'} copper")


def pair_merged(part: Part, record: ComponentRecord) -> Merge:
    """Pair the pads by pin name. A name with the same numbers on both sides, each one pad, pairs by number. One
    whose pads are drawn as another count is merged. Pad 1 must pair by number, so pin 1 is always one pad on one."""
    ours, loose = our_copper(part)
    theirs = jlc_copper(record)
    names, jlc_names = {p.name for p in ours}, {p.name for p in theirs}
    if names != jlc_names:
        raise NotComparable(f"pin names differ: ours {', '.join(sorted(names))}, JLC's {', '.join(sorted(jlc_names))}")
    single, merged, clash = {}, {}, net_problem(part)
    for name in sorted(names):
        k = [p for p in ours if p.name == name]
        j = [p for p in theirs if p.name == name]
        kn, jn = [p.number for p in k], [p.number for p in j]
        if "" not in kn and len(k) == len(set(kn)) == len(j) == len(set(jn)):
            if set(kn) != set(jn):
                clash = clash or f"{name} is pad {', '.join(sorted(kn))} on ours and {', '.join(sorted(jn))} on JLC's"
                continue
            single.update({p.number: (p, next(q for q in j if q.number == p.number)) for p in k})
        else:
            merged[name] = (k, j)
    if not merged:
        raise NotComparable("no pin has its pads merged")
    if clash:
        raise Refused(clash)
    if "1" not in single or len(single) < 2:
        raise NotComparable("pad 1 and another pad must each be one pad of the same pin on both sides")
    return Merge(single, merged, ours, loose)


def merged_placement(part: Part, record: ComponentRecord) -> tuple[Placement, Merge]:
    merge = pair_merged(part, record)
    at = merge.placement()
    if at.is_underdetermined or at.is_mirrored:
        raise Refused("the pads fit only as a mirror image" if at.is_mirrored else "the pads give no angle")
    merge.judge(at)
    return at, merge


def judged(part: Part, record: ComponentRecord, at: Placement) -> bool:
    """Does the resolver's own placement stand? It pairs a merged pin by whichever of its pads share a number, and
    does not check a custom pad, so where a pin is merged every pad must fit there too, and a custom pad whose pins do
    not pair by name is refused."""
    try:
        merge = pair_merged(part, record)
    except NotComparable:
        return not any(p.shape == "custom" for p in part.pads)
    try:
        merge.judge(at)
    except Refused:
        return False
    return True


def merged_row(part: Part, record: ComponentRecord, row: Row, name_angle: int | None) -> Row:
    """The row for a part whose pads the resolver counts differently from JLC's, judged with the pads of one pin
    taken together: a FET whose drain leads and tab are one pad on one side and five on the other. Yellow when JLC's
    package name puts pin 1 at another corner than its drawing does. Raises Refused."""
    at, merge = merged_placement(part, record)
    try:
        merged_placement(part, mirrored(record))
    except Refused:
        pass
    else:
        raise Refused("the mirror image fits too")
    origin = package_origin(at)

    def numbers(pads: list[Copper]) -> str:
        return ", ".join(sorted({p.number for p in pads if p.number}, key=natural))

    angle = ccw_correction(at.rotation_deg)
    pins = "; ".join(f"{n} is our {numbers(k)} and JLC's {numbers(j)}" for n, (k, j) in merge.merged.items())
    notes = f"merged pads paired by pin name: {pins}"
    odd_name = name_angle is not None and name_angle != angle
    if odd_name:
        notes += f"; JLC's package name says {name_angle}°, its drawing {angle}°"
    return replace(
        row,
        status="yellow" if odd_name else "green",
        fit="fits",
        method="merged",
        angle=str(angle),
        offset_x_mm=mm(origin[0]),
        offset_y_mm=mm(origin[1]),
        residual_mm=mm(at.residual),
        pin1="ok",
        notes=notes,
    )


def resolve_row(part: Part, record: ComponentRecord, checked: str) -> Row:
    """The table row for one part, from its EasyEDA record."""
    v = resolve_record(part.pads, part.footprint.split(":")[-1], record, kicad_courtyard=part.courtyard)
    row = Row(
        lcsc=part.lcsc,
        footprint=part.footprint,
        footprint_hash=part.key,
        package=record.package_name,
        status=v.status,
        fit=v.fit,
        method=v.method,
        pin1=pin1_verdict(v, frozenset(p.number for p in part.pads)),
        notes=v.note_text if record.status != "none" else "EasyEDA has no footprint for this part",
        checked=checked,
    )
    if row.pin1.startswith("ok, no pad 1"):
        if mirror_fits(part, record):
            row.pin1 = "unknown, no pad 1 and the mirror image fits too"
    elif row.pin1.startswith("ok") and v.method != "polarity":
        # With every pad paired by name, a part that fits its mirror image is symmetric, and either way round is right.
        by_name = {p["number"] for p in record.pads} == {p.number for p in part.pads if p.number}
        if not (by_name and v.paired_by_name) and mirror_fits(part, record):
            row.pin1 = "unknown, some pads do not pair by name and the mirror image fits too"
    origin = v.origin
    if v.rotation is not None and origin is not None:
        row.angle = str(v.rotation % 360)
        row.offset_x_mm, row.offset_y_mm = mm(origin[0]), mm(origin[1])
        row.residual_mm = mm(v.residual_mm)
    if (v.status, v.fit) == ("red", "count") or (v.method == "geometry" and v.placement):
        try:
            if v.method == "geometry" and v.placement and judged(part, record, v.placement):
                return row
            return merged_row(part, record, row, v.name_rotation)
        except Refused as why:
            blank = {c: "" for c in ("angle", "offset_x_mm", "offset_y_mm", "residual_mm")}
            notes = "; ".join(n for n in (row.notes, f"with merged pads: {why}") if n)
            return replace(row, status="red", method="none", pin1="unknown", notes=notes, **blank)
    return row


def mm(value: float) -> str:
    """A length to the micrometre, never `-0.000`."""
    return f"{round(value, 3) + 0.0:.3f}"


def row_problem(row: Row) -> str | None:
    """Why a row fails the check, or None."""
    if row.status not in ("green", "yellow") or not row.angle:
        return f"{row.status}: {row.notes or 'no alignment'}"
    if float(row.residual_mm) > RESIDUAL_TOLERANCE_MM:
        return f"pads miss by {row.residual_mm} mm RMS after the correction (tolerance {RESIDUAL_TOLERANCE_MM} mm)"
    if not row.pin1.startswith(("ok", "n/a")):
        return f"pin 1 or polarity not confirmed ({row.pin1})"
    return None


# ---------------------------------------------------------------------------
# check: CI
# ---------------------------------------------------------------------------


def kibot_offset(angle: int, ox: float, oy: float) -> tuple[float, float]:
    """The offset_x/offset_y to give KiBot 1.9.0's rot_footprint rule so the CPL names JLC's package origin.

    KiBot (fil_rot_footprint.py, apply_offset_value) turns a rule's offset by the part's final CPL angle and
    negates its x; on the bottom, with mirror_bottom, it negates x and the angle first. Run backwards, both sides
    come to the same rule: our origin (ox, oy) with x negated, turned by -angle. tests/test_jlc_align.py replays
    KiBot's arithmetic on both sides."""
    a = math.radians(angle)
    x, y = -ox, oy
    return (x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a))


def kibot_config(rules: dict[str, Row], config: Path) -> str:
    """The panel run's KiBot config: config.kibot.yaml's outputs and filters, with jlc_rotations replaced by
    one rule per C-number."""
    import yaml  # KiBot's own dependency: present wherever KiBot runs

    doc = next(yaml.safe_load_all(config.read_text()))
    names = [f["name"] for f in doc.get("filters", []) if f.get("name") != "jlc_rotations"]
    lines = [
        "# Made by bread-infra scripts/jlc_align.py from data/jlc-placement.csv for the JLC panel run.",
        "# Do not edit: make pcb_fab writes it again.",
        "kibot:",
        "  version: 1",
        "",
        "import:",
        f"  - file: {json.dumps(str(config.resolve()))}",
        f"    filters: {json.dumps(names)}",
        "",
        "filters:",
        "  - name: jlc_rotations",
        '    comment: "JLC\'s rotations and origins per C-number, from bread-infra data/jlc-placement.csv"',
        "    type: rot_footprint",
        "    negative_bottom: false",
        "    mirror_bottom: true",
        "    rotations_and_offsets:",
    ]
    if not rules:
        lines[-1] = "    rotations_and_offsets: []"
    for lcsc in sorted(rules, key=lambda c: int(c[1:])):
        row = rules[lcsc]
        angle = int(row.angle)
        dx, dy = kibot_offset(angle, float(row.offset_x_mm), float(row.offset_y_mm))
        lines += [
            "      - field: _field_lcsc_part",
            f"        regex: '^{lcsc}$'",
            f"        angle: {angle}",
            f"        offset_x: {mm(dx)}",
            f"        offset_y: {mm(dy)}",
        ]
    return "\n".join(lines) + "\n"


REPORT_COLUMNS = [
    "ref",
    "lcsc",
    "footprint",
    "side",
    "package",
    "status",
    "angle",
    "offset_x_mm",
    "offset_y_mm",
    "residual_mm",
    "pin1",
    "result",
    "notes",
]


def check(repo: Path, table: dict[tuple[str, str, str], Row]) -> tuple[list[dict], list[str], dict[str, Row]]:
    """Each part's report line, the problems, and the row each C-number's rule comes from."""
    parts, problems = board_parts(repo)
    by_name = {(r.lcsc, r.footprint) for r in table.values()}
    lines, rules = [], {}
    for p in parts:
        row = table.get((p.lcsc, p.footprint, p.key))
        line = {"ref": p.ref, "lcsc": p.lcsc, "footprint": p.footprint, "side": "bottom" if p.bottom else "top"}
        if row is None:
            why = (
                "footprint changed since it was checked"
                if (p.lcsc, p.footprint) in by_name
                else "not checked against JLC's footprint"
            )
            hint = FETCH_HINT.format(repo=repo.resolve().name, lcsc=p.lcsc)
            msg = f"{p.ref} {p.lcsc} on {p.footprint}: {why}; run `{hint}` in bread-infra"
            problems.append(msg)
            lines.append({**line, "result": f"FAIL: {why}"})
            continue
        line.update({c: getattr(row, c) for c in REPORT_COLUMNS if hasattr(row, c) and c not in line})
        why = row_problem(row) or (net_problem(p) if row.method == "merged" else None)
        rule = rules.get(p.lcsc)
        if (
            why is None
            and rule
            and (rule.angle, rule.offset_x_mm, rule.offset_y_mm)
            != (
                row.angle,
                row.offset_x_mm,
                row.offset_y_mm,
            )
        ):
            why = f"{p.lcsc} needs another correction on another footprint of this board; KiBot's rule is per C-number"
        if why:
            problems.append(f"{p.ref} {p.lcsc} on {p.footprint}: {why}")
            line["result"] = f"FAIL: {why}"
        else:
            rules[p.lcsc] = row
            line["result"] = "ok" if row.status == "green" else "ok, check it in JLC's preview"
        lines.append(line)
    return lines, problems, rules


def write_report(path: Path, lines: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, REPORT_COLUMNS, restval="", lineterminator="\n")
        w.writeheader()
        w.writerows(lines)


HAND_COLUMNS = ["Reference", "Value", "Footprint", "MPN", "Description"]


def hand_list(repo: Path) -> list[list[str]]:
    """The hand-assembly list's rows: every part to buy that JLC does not place (LCSC `hand`, empty or anything but
    a C-number), one row per value, footprint, MPN, LCSC and description, references in order.

    The parts are the pre-fab check's (validate_board.prefab_parts): a footprint with nothing to buy, such as a
    net tie, a solder jumper or an NPTH hole, is on neither. Parts with no footprint, such as a connector's housing,
    come from the schematic (validate_board.schematic_only_parts)."""
    fitted, _ = validate_board.prefab_parts(repo / "hardware")
    groups: dict[tuple[str, ...], list[str]] = {}
    for p in fitted + validate_board.schematic_only_parts(repo / "hardware"):
        if LCSC_PART.match(p["lcsc"]):
            continue
        key = (p["value"], p["footprint"], p["mpn"], p["lcsc"], p["description"])
        groups.setdefault(key, []).append(p["ref"])
    rows = []
    for (value, footprint, mpn, _lcsc, description), refs in groups.items():
        refs.sort(key=natural)
        rows.append([" ".join(refs), value, footprint.split(":", 1)[-1], mpn, description])
    return sorted(rows, key=lambda r: natural(r[0].split()[0]))


def write_hand_list(path: Path, rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(HAND_COLUMNS)
        w.writerows(rows)


def cmd_check(args: argparse.Namespace) -> int:
    lines, problems, rules = check(args.repo, read_table(args.table))
    if args.report:
        write_report(args.report, lines)
    if args.hand:
        write_hand_list(args.hand, hand_list(args.repo))
    if args.kibot:
        args.kibot.parent.mkdir(parents=True, exist_ok=True)
        args.kibot.write_text(kibot_config(rules, args.repo / "hardware" / "config.kibot.yaml"))
    corrected = sum(
        1 for r in rules.values() if r.angle != "0" or abs(float(r.offset_x_mm)) + abs(float(r.offset_y_mm)) > 0
    )
    print(f"jlc_align: {len(lines)} JLC parts, {len(rules)} C-numbers, {corrected} with a correction")
    if problems:
        print(f"jlc_align: FAIL, {len(problems)} part(s) not aligned with JLC's footprint:")
        for p in problems:
            print(f"  {p}")
        return 1
    return 0


# ---------------------------------------------------------------------------
# fetch: local only
# ---------------------------------------------------------------------------


class _Response:
    """What EasyEdaClient reads of a response: the status, the headers and the JSON body."""

    def __init__(self, status: int, headers: object, body: bytes) -> None:
        self.status_code = status
        self.headers = headers
        self.body = body

    def json(self) -> object:
        return json.loads(self.body)


class Http:
    """urllib calls for EasyEdaClient, with our User-Agent, paced, keeping the last body as delivered."""

    def __init__(self, gap_s: float = REQUEST_GAP_S) -> None:
        self.gap_s = gap_s
        self.last_at = 0.0
        self.last: tuple[str, bytes] | None = None

    def acquire(self) -> bool:
        wait = self.last_at + self.gap_s - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.last_at = time.monotonic()
        return True

    def _open(self, req: urllib.request.Request, timeout: float) -> _Response:
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                self.last = (req.full_url, body)
                return _Response(resp.status, resp.headers, body)
        except urllib.error.HTTPError as e:
            return _Response(e.code, e.headers, e.read())

    def get(self, url: str, headers: dict, timeout: float) -> _Response:
        return self._open(
            urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}), timeout
        )

    def post(self, url: str, headers: dict, json_body: object, timeout: float) -> _Response:
        req = urllib.request.Request(
            url,
            data=json.dumps(json_body).encode(),
            headers={"User-Agent": USER_AGENT, "Accept": "application/json", "Content-Type": "application/json"},
        )
        return self._open(req, timeout)


EDA_DIR = "footprints/easyeda"
INDEX_COLUMNS = [
    "path",
    "maker",
    "mpn",
    "kind",
    "title",
    "revision",
    "source_url",
    "retrieved",
    "sha256",
    "licence_note",
    "used_by",
]
LICENCE_NOTE = "EasyEDA library data from an undocumented endpoint; no licence stated"


class RawStore:
    """EasyEDA's answers in the answer store, each kept as delivered and indexed in its index.csv.

    footprints/easyeda/lookup/<C-number>.json   the batch lookup's answer for that one number
    footprints/easyeda/documents/<uuid>.json    a footprint or symbol document"""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.index_path = root / "index.csv"

    def lookup_path(self, lcsc: str) -> Path:
        return self.root / EDA_DIR / "lookup" / f"{lcsc}.json"

    def document_path(self, uuid: str) -> Path:
        return self.root / EDA_DIR / "documents" / f"{uuid}.json"

    def save(self, path: Path, body: bytes, mpn: str, title: str, url: str, used_by: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        self.index(path, mpn, title, url, used_by)

    def index(self, path: Path, mpn: str, title: str, url: str, used_by: str) -> None:
        rel = path.relative_to(self.root).as_posix()
        with self.index_path.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        old = next((r for r in rows if r["path"] == rel), None)
        users = sorted({u for u in ((old or {}).get("used_by", "").split(";") + [used_by]) if u})
        row = {
            "path": rel,
            "maker": "easyeda",
            "mpn": mpn,
            "kind": "footprint",
            "title": title,
            "revision": "",
            "source_url": url,
            "retrieved": (old or {}).get("retrieved") or datetime.date.today().isoformat(),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "licence_note": LICENCE_NOTE,
            "used_by": ";".join(users),
        }
        # Rewrite only this file's line, so every other row keeps its text, quoting included.
        buf = io.StringIO()
        csv.DictWriter(buf, INDEX_COLUMNS, lineterminator="\n").writerow(row)
        lines = self.index_path.read_text(encoding="utf-8").splitlines(keepends=True)
        at = next((i for i, line in enumerate(lines) if line.startswith(rel + ",")), None)
        if at is None:
            if lines and not lines[-1].endswith("\n"):
                lines[-1] += "\n"
            lines.append(buf.getvalue())
        else:
            lines[at] = buf.getvalue()
        self.index_path.write_text("".join(lines), encoding="utf-8")

    def record(self, lcsc: str) -> ComponentRecord | None:
        """The part's record from the kept answers, or None when an answer is missing."""
        path = self.lookup_path(lcsc)
        if not path.exists():
            return None
        devices = parse_devices_response(json.loads(path.read_bytes()), [lcsc])
        if devices.error:
            raise SystemExit(f"{path}: {devices.error}")
        hit = devices.hits.get(lcsc)
        if hit is None:
            return ComponentRecord(lcsc=lcsc, status="none")
        fp_path = self.document_path(hit.puuid)
        if not fp_path.exists():
            return None
        footprint = parse_puuid_response(json.loads(fp_path.read_bytes()), hit.puuid)
        symbol = None
        if hit.symbol_uuid:
            sym_path = self.document_path(hit.symbol_uuid)
            if not sym_path.exists():
                return None
            symbol = parse_symbol_response(json.loads(sym_path.read_bytes()), hit.symbol_uuid)
        record = assemble_record(lcsc, hit, footprint, symbol)
        add_outlines(record)
        return record


def add_outlines(record: ComponentRecord) -> None:
    """Give each polygon pad its outline, in canvas units with y down. The parser keeps the outline's size but
    centres it on the pad's own x, y, which need not be its middle: C126988's drain pads are 0.56 mm off."""
    pads = iter(record.pads)
    for line in record.footprint_shapes:
        if not parse_pro_pads([line])[0]:
            continue
        pad, shape = next(pads), json.loads(line)[10]
        if shape[0] == "POLY":
            v = [float(n) / MILS_PER_UNIT for n in shape[1] if not isinstance(n, str)]
            pad["outline"] = [(x, -y) for x, y in zip(v[::2], v[1::2], strict=True)]


def fetch_part(client: EasyEdaClient, http: Http, store: RawStore, lcsc: str, used_by: str) -> None:
    """Fetch and keep the answers one part still lacks. Any failed request ends the run: a refusal is not
    asked again in another way."""
    path = store.lookup_path(lcsc)
    title = f"EasyEDA Pro device lookup for {lcsc} (POST)"
    if path.exists():
        store.index(path, lcsc, title, DEVICES_URL, used_by)
    else:
        http.last = None
        lookup = client.search_by_codes([lcsc])
        if lookup.failed or http.last is None:
            raise SystemExit(f"jlc_align: EasyEDA lookup for {lcsc} failed: {lookup.error}; stopping")
        store.save(path, http.last[1], lcsc, title, DEVICES_URL, used_by)
    devices = parse_devices_response(json.loads(path.read_bytes()), [lcsc])
    hit = devices.hits.get(lcsc)
    if hit is None:
        print(f"  {lcsc}: EasyEDA has no device for it")
        return
    docs = [("footprint", hit.puuid, lambda uuid: client.fetch_footprint(uuid))]
    if hit.symbol_uuid:
        docs.append(("symbol", hit.symbol_uuid, client.fetch_symbol))
    for kind, uuid, fetch in docs:
        path = store.document_path(uuid)
        if path.exists():
            store.index(path, *_index_names(store, path, kind), DOCUMENT_URL.format(uuid=uuid), used_by)
            continue
        http.last = None
        doc = fetch(uuid)
        if doc.failed or doc.transient or http.last is None:
            raise SystemExit(f"jlc_align: EasyEDA {kind} {uuid} for {lcsc} failed: {doc.error}; stopping")
        name = getattr(doc.record, "package_name", "") or getattr(doc.record, "title", "")
        store.save(
            path,
            http.last[1],
            name or uuid,
            f"EasyEDA Pro {kind} document: {name or uuid}",
            DOCUMENT_URL.format(uuid=uuid),
            used_by,
        )
        print(f"  {lcsc}: {kind} {uuid} {name}")


def _index_names(store: RawStore, path: Path, kind: str) -> tuple[str, str]:
    rel = path.relative_to(store.root).as_posix()
    with store.index_path.open(newline="", encoding="utf-8") as f:
        old = next((r for r in csv.DictReader(f) if r["path"] == rel), None)
    if old:
        return old["mpn"], old["title"]
    return path.stem, f"EasyEDA Pro {kind} document: {path.stem}"


def cmd_fetch(args: argparse.Namespace) -> int:
    parts, problems = board_parts(args.repo)
    for p in problems:
        print(f"jlc_align: {p}")
    codes = args.lcsc or sorted({p.lcsc for p in parts}, key=lambda c: int(c[1:]))
    if not args.store:
        raise SystemExit("jlc_align: no answer store; pass --store DIR or set JLC_ANSWER_STORE")
    store = RawStore(args.store)
    if not store.index_path.exists():
        raise SystemExit(f"jlc_align: {store.index_path} not found; --store names the store's root")
    http = Http()
    client = EasyEdaClient(get=http.get, post=http.post, acquire=http.acquire, backoff=())
    used_by = args.repo.resolve().name
    for code in codes:
        if not LCSC_PART.match(code):
            raise SystemExit(f"jlc_align: {code} is not a C-number")
        fetch_part(client, http, store, code, used_by)
    table = read_table(args.table)
    today = datetime.date.today().isoformat()
    for p in parts:
        if p.lcsc not in codes:
            continue
        record = store.record(p.lcsc)
        if record is None:
            raise SystemExit(f"jlc_align: no kept answer for {p.lcsc}")
        row = resolve_row(p, record, today)
        table[row.key] = row
        why = row_problem(row)
        print(
            f"  {p.ref:5} {p.lcsc:10} {row.status:7} angle {row.angle or '-':>3} origin ({row.offset_x_mm or '-'},"
            f" {row.offset_y_mm or '-'}) residual {row.residual_mm or '-'} pin1 {row.pin1}"
            + (f"  FAIL: {why}" if why else "")
        )
    write_table(args.table, table)
    print(f"jlc_align: wrote {args.table}; commit the new answers in {args.store} and the table here")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Align JLC-placed parts with JLC's footprints.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="local: fetch JLC's footprints and write the table rows for a board")
    f.add_argument("repo", type=Path, help="the board repo (holding hardware/)")
    f.add_argument("lcsc", nargs="*", help="only these C-numbers (default: every one on the board)")
    f.add_argument("--store", type=Path, default=os.environ.get("JLC_ANSWER_STORE"), help="the answer store's root")
    f.add_argument("--table", type=Path, default=TABLE)
    c = sub.add_parser("check", help="CI: check a board against the table; write the report and KiBot rules")
    c.add_argument("repo", type=Path, help="the board repo (holding hardware/)")
    c.add_argument("--table", type=Path, default=TABLE)
    c.add_argument("--kibot", type=Path, help="write the panel run's KiBot config here")
    c.add_argument("--report", type=Path, help="write the per-part report (CSV) here")
    c.add_argument("--hand", type=Path, help="write the hand-assembly list (CSV) here")
    args = ap.parse_args(argv)
    return cmd_fetch(args) if args.cmd == "fetch" else cmd_check(args)


if __name__ == "__main__":
    sys.exit(main())
