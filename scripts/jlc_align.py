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
from dataclasses import dataclass, fields, replace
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
    parse_puuid_response,
    parse_symbol_response,
)
from jlcfootprint.geometry import Pad, mirror_box, mirror_y  # noqa: E402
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
LCSC_PART = re.compile(r"^C\d+$")
FETCH_HINT = "just jlc-fetch <path to {repo}> {lcsc}"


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


def board_parts(repo: Path) -> tuple[list[Part], list[str]]:
    """The board's fitted parts with a C-number in LCSC, as KiBot's jlc_parts filter picks them, and problems.

    A pad with no pin function takes its symbol pin's name from the schematic."""
    hw = repo / "hardware"
    fitted, _ = validate_board.prefab_parts(hw)
    wanted = {p["ref"]: p["lcsc"] for p in fitted if LCSC_PART.match(p["lcsc"])}
    names = symbol_pin_names(hw)
    parts, problems = [], []
    for pcb in sorted(hw.glob("*.kicad_pcb")):
        for fp in parse_kicad_pcb(str(pcb)):
            lcsc = wanted.pop(fp.reference, None)
            if lcsc is None:
                continue
            pin_names = names.get(fp.reference, {})
            pads, courtyard = footprint_pads(fp), fp.courtyard
            pads = [p if p.pin_function else p._replace(pin_function=pin_names.get(p.number, "")) for p in pads]
            if fp.is_bottom:
                pads = mirror_y(pads)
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
                    verdict_key(pads),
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


def mirror_fits(part: Part, record: ComponentRecord) -> bool:
    """Does JLC's drawing, mirrored, fit our footprint too? Names on one line fit a mirror image as well as the
    part, so only the pads off that line tell them apart."""
    pads = [{**p, "x": -p["x"], "rotation": -p.get("rotation", 0.0)} for p in record.pads]
    mirrored = replace(record, pads=pads, footprint_shapes=[], symbol_shapes=[])
    v = resolve_record(part.pads, part.footprint.split(":")[-1], mirrored, kicad_courtyard=part.courtyard)
    return v.status in ("green", "yellow")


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
        why = row_problem(row)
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
        return assemble_record(lcsc, hit, footprint, symbol)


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
