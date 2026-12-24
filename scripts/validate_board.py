#!/usr/bin/env python3
"""Validate a BREAD board's hardware against the fleet conventions.

Usage:
    python validate_board.py <repo-root> [--master-lib <path>] [--format report|enforce] [--prefab]

Checks that a board repo is actually aligned with BREADS, not merely that it
opens in KiCad. Each check exists because the defect it catches is invisible
from inside KiCad and silently passes CI:

  1. KiCad file format is version 10.
     A board saved by KiCad 9 still opens fine; the version stamp is the only
     signal. Note the converse is not true -- being on 10 does not mean a board
     was migrated properly (see check 3).

  2. `footprint_symbol_mismatch` DRC severity is `error`.
     KiCad's stock DEFAULT is `warning`, and KiBot's DRC preflight only fails on
     errors. So `schematic_parity: true` runs the check and can never fail it.
     Until this is `error`, the parity gate is decorative.

  3. Every symbol and footprint reference resolves against KiCad-Master-Lib, or,
     for a stock library, against KiCad's installed stock libraries.
     KiCad embeds footprint geometry in the .kicad_pcb, so a board renders and
     fabricates perfectly long after its library reference has rotted. The rot
     only surfaces on update-from-library -- or when a generator tries to resolve
     a nickname. A stock name can rot too: KiCad renames symbols between
     versions (KiCad 10 has no Connector:Conn_01x10_Female), and KiCad reports
     the missing symbol only as an ERC warning.

  4. hardware/Makefile does not have its ERC and DRC targets swapped.
     KiBot's `-s`/`--skip-pre` SKIPS the named preflight, so `drc: kibot -s drc`
     skips DRC. Both checks still run, but under each other's names.

  5. .gitignore ignores .history/ and *.kicad_prl.
     KiCad 10's Local History runs git_repository_init() on <project>/.history,
     so it is a nested git repo. The .gitignore KiCad writes inside it governs
     KiCad's history repo, not the board repo -- which still sees an embedded
     repository. Committing it adds a broken gitlink.

  6. KiBot plots every copper layer the board has.
     A 4-layer board on a 2-layer config emits gerbers with no In1.Cu/In2.Cu.
     KiBot plots what it is asked for and says nothing; the fab then builds a
     board with no internal copper.

  7. Every schematic actually LOADS, and its symbol sub-units are well-formed.
     `kicad-cli` prints "Failed to load schematic" and still EXITS 0, so a
     completely unloadable schematic reads as "zero ERC violations" to any script
     that trusts the exit code. A board can therefore look perfectly clean while
     KiCad refuses to open it. Never trust kicad-cli's exit status to tell you a
     schematic is well-formed.

  8. The board meets the format its slice.yaml declares (spec/slice/formats.yaml):
     outline, corner radius, holes, bus row, the MCU core's parts, and the zones.
     A board drifts from its template one moved part at a time, and nothing in
     KiCad says so. Report only by default; --format enforce fails on a finding.
     See spec/slice/formats.md.

  9. Pre-fab: every fitted part has an MPN, and every fitted SMD part an LCSC of a
     JLC/LCSC C-number or `hand` (docs/jlc-ordering.md). SMD or through-hole is the
     footprint's KiCad attribute, never its name. Most of the fleet has no MPN yet,
     so by default this is one advisory line; --prefab lists each part, by
     reference, and fails on one. --prefab also fails on a JLC-placed part not
     aligned with JLC's own footprint (scripts/jlc_align.py).

 10. Copper weight: the stackup's outer copper is 0.035 mm (1 oz). JLC takes the weight
     from the order form, not the board files, so nothing else sees a stackup that differs
     from the fleet's 1 oz; and JLC's Economic assembly is 1 oz only. A warning, never a
     failure; the manifest's hardware.exceptions item `copper` declares a board's reason.

 11. JLC side: no JLC-placed part (LCSC a C-number) on B.Cu. One such part makes the
     order a two-sided Standard assembly. A warning, never a failure; the manifest's
     hardware.exceptions item `jlc_side:<ref>` declares each part's reason.
     docs/jlc-ordering.md, "Copper weight and assembly side".
 12. Pre-fab: the board carries the source stamp, a text on a silkscreen layer holding
     ${SOURCE_STAMP}, which the build fills with the repo, revision and commit
     (scripts/source_stamp.py), or, on a board too narrow for one line, two texts holding
     ${SOURCE_STAMP_PATH} and ${SOURCE_STAMP_REV}. Without it a fabricated board cannot be traced to the
     files it was made from. Advisory, with or without --prefab, until the fleet's
     templates and boards carry the text; a later release makes --prefab fail on it.

 13. Fabrication baseline: the board file says 1.6 mm, lead-free HASL, green mask and white
     silkscreen (spec/slice/design-constraints.md, "Fabrication Baseline"), and slice.yaml
     states the same thickness. The order form is filled from these values, and nothing else
     reads them. A warning, never a failure; the manifest's hardware.exceptions items
     `fab.thickness`, `fab.finish`, `fab.mask` and `fab.silk` declare a board's reason.
     The manifest is slice.yaml, grain.yaml or loaf.yaml, whichever the repo has.

 14. Pre-fab: the copper ring round every plated hole of a part is at least JLC's minimum for
     the board's layers and copper weight. KiCad's DRC checks a pad's ring only against the
     board's own rule, which nobody sets to JLC's figure. --prefab fails below the minimum and
     notes a ring below the recommended value; without it, a count on the advisory line.

 15. Pre-fab: every pin goes into its hole with the hole at the small end of JLC's tolerance. The
     pins are in data/pin-sizes.csv, by MPN; a part that sits in a socket has the socket's pins.
     --prefab fails on a size from the maker's sheet, notes one from a model or a sister part, and
     names the parts the table does not have; without it, a count on the advisory line.

Requires: KiCad-Master-Lib, via --master-lib or $KICAD_MASTER_LIB.
"""

import argparse
import csv
import json
import math
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable
from fnmatch import fnmatchcase
from pathlib import Path

try:
    import yaml
except ImportError:  # only the format check needs PyYAML; the other checks run without it
    yaml = None

KICAD10_PCB = 20260206
KICAD10_SCH = 20260306

# Libraries that ship with KiCad. Anything else must come from KiCad-Master-Lib.
STOCK = re.compile(
    r"^(4xxx|74x|Amplifier|Analog|Audio|Auxiliary_Items|Battery|Buffer|Button|Buzzer|CPLD_|CPU"
    r"|Calibration|Capacitor|Choke|Comparator|Connector|Converter|Crystal|DSP_|Device|Diode"
    r"|Display|Driver|FPGA_|Fiber_Optic|Fiducial|Filter|Fuse|GPU|Graphic|Heatsink|Inductor"
    r"|Interface|Isolator|Jumper|LED|Logic|MCU|Mechanical|Memory|Module|Motor|Mounting|NetTie"
    r"|OptoDevice|Oscillator|Package|Pin|Potentiometer|Power|RF|Reference|Regulator|Relay"
    r"|Resistor|Security|Sensor|Simulation|Socket|Switch|Symbol|TerminalBlock|TestPoint|Timer"
    r"|Transformer|Transistor|Triac|Valve|Varistor|Video|power)"
)

LIB_RE = re.compile(r'\(name "([^"]+)"\)\(type "KiCad"\)\(uri "([^"]+)"\)')

# Where KiCad's stock libraries are installed: the Debian/Ubuntu packages (and
# the KiBot CI image), and the Flatpak library runtimes.
STOCK_SYM_DIRS = [
    "/usr/share/kicad/symbols",
    "/var/lib/flatpak/runtime/org.kicad.KiCad.Library.Symbols/*/stable/active/files/symbols",
]
STOCK_FP_DIRS = [
    "/usr/share/kicad/footprints",
    "/var/lib/flatpak/runtime/org.kicad.KiCad.Library.Footprints/*/stable/active/files/footprints",
]


def find_stock_dir(env: str, candidates: list[str]) -> Path | None:
    if os.environ.get(env):
        return Path(os.environ[env])
    for pattern in candidates:
        for d in sorted(Path("/").glob(pattern.lstrip("/"))):
            if d.is_dir():
                return d
    return None


def load_tables(master_lib: Path) -> tuple[dict, dict]:
    def parse(name: str) -> dict:
        f = master_lib / name
        if not f.is_file():
            sys.exit(f"error: {name} not found in {master_lib}")
        return {n: Path(u.replace("${KICAD_MASTER_LIB}", str(master_lib))) for n, u in LIB_RE.findall(f.read_text())}

    return parse("kmlib.fp-lib-table"), parse("kmlib.sym-lib-table")


def check_versions(hw: Path, problems: list[str]) -> None:
    for pcb in hw.glob("*.kicad_pcb"):
        m = re.search(r"\(version (\d+)\)", pcb.read_text(errors="ignore"))
        if m and int(m.group(1)) < KICAD10_PCB:
            problems.append(f"{pcb.name}: KiCad file format {m.group(1)}, expected {KICAD10_PCB} (v10)")
    for sch in hw.glob("*.kicad_sch"):
        m = re.search(r"\(version (\d+)\)", sch.read_text(errors="ignore"))
        if m and int(m.group(1)) < KICAD10_SCH:
            problems.append(f"{sch.name}: KiCad file format {m.group(1)}, expected {KICAD10_SCH} (v10)")


def check_drc_severity(hw: Path, problems: list[str]) -> None:
    for pro in hw.glob("*.kicad_pro"):
        try:
            sev = json.loads(pro.read_text()).get("board", {}).get("design_settings", {}).get("rule_severities", {})
        except json.JSONDecodeError as e:
            problems.append(f"{pro.name}: not valid JSON ({e})")
            continue
        got = sev.get("footprint_symbol_mismatch", "absent")
        if got != "error":
            problems.append(
                f"{pro.name}: rule_severities.footprint_symbol_mismatch is '{got}', must be "
                "'error' — otherwise the schematic-parity gate can never fail"
            )


def check_symbol_units(hw: Path, problems: list[str]) -> None:
    """Every symbol sub-unit must be named "<parent item>_<unit>_<style>".

    In a schematic's lib_symbols block:

        (symbol "LIB:ITEM"
            (symbol "ITEM_0_1" ...)

    The sub-units carry the BARE item name. Rename a symbol's item without also
    renaming its sub-units and KiCad refuses to open the schematic:

        Invalid symbol unit name prefix AP63205_0_1

    Checked structurally, in pure Python, so it works with no KiCad present --
    and because kicad-cli cannot be trusted to report a load failure (see
    check_schematics_load).
    """
    parent = re.compile(r'^(\t\t)\(symbol "([^"]+)"', re.M)
    child = re.compile(r'^(\t\t\t)\(symbol "([^"]+)"', re.M)

    for sch in sorted(hw.glob("*.kicad_sch")):
        src = sch.read_text(errors="ignore")
        for m in parent.finditer(src):
            if ":" not in m.group(2):
                continue
            item = m.group(2).split(":", 1)[1]
            depth, end = 0, len(src)
            for j in range(m.start(), len(src)):
                if src[j] == "(":
                    depth += 1
                elif src[j] == ")":
                    depth -= 1
                    if depth == 0:
                        end = j + 1
                        break
            for c in child.finditer(src[m.start() : end]):
                um = re.match(r"^(.*)_(\d+)_(\d+)$", c.group(2))
                if um and um.group(1) != item:
                    problems.append(
                        f"{sch.name}: symbol unit '{c.group(2)}' does not match its parent "
                        f"'{m.group(2)}' — KiCad will refuse to open this schematic "
                        f"(expected '{item}_{um.group(2)}_{um.group(3)}')"
                    )


def check_schematics_load(hw: Path, problems: list[str]) -> None:
    """Actually open every schematic with KiCad.

    kicad-cli EXITS 0 when it fails to load a schematic, so its exit status is
    useless here -- the output has to be read. A scripted ERC sweep that trusts
    the exit code will score an unloadable schematic as "zero violations".
    """
    cli = shlex.split(os.environ.get("KICAD_CLI", "kicad-cli"))
    try:
        subprocess.run([*cli, "version"], capture_output=True, timeout=60, check=True)
    except (OSError, subprocess.SubprocessError):
        print("  note: kicad-cli unavailable — skipping the schematic load check")
        return

    with tempfile.TemporaryDirectory() as tmp:
        for sch in sorted(hw.glob("*.kicad_sch")):
            r = subprocess.run(
                [*cli, "sch", "erc", "-o", str(Path(tmp) / "erc.rpt"), str(sch)],
                capture_output=True,
                text=True,
                timeout=300,
            )
            if "failed to load" in (r.stdout + r.stderr).lower():
                problems.append(f"{sch.name}: KiCad cannot load this schematic")


def stock_found(kind: str, lib: str, item: str, stock_sym: Path, stock_fp: Path) -> str | None:
    """Why a stock reference does not resolve, or None if it does."""
    if kind == "fp":
        pretty = stock_fp / f"{lib}.pretty"
        if not pretty.is_dir():
            return f"no such stock library '{lib}'"
        return None if (pretty / f"{item}.kicad_mod").is_file() else f"'{item}' not in stock library '{lib}'"
    path = stock_sym / f"{lib}.kicad_sym"
    if not path.is_file():
        return f"no such stock library '{lib}'"
    top_level = re.compile(rf'^\t\(symbol "{re.escape(item)}"', re.M)
    found = top_level.search(path.read_text(errors="ignore")) is not None
    return None if found else f"'{item}' not in stock library '{lib}'"


def check_libraries(
    hw: Path,
    fp: dict,
    sym: dict,
    problems: list[str],
    stock_sym: Path | None = None,
    stock_fp: Path | None = None,
) -> None:
    refs: set[tuple[str, str]] = set()
    for f in hw.glob("*.kicad_pcb"):
        refs |= {(r, "fp") for r in re.findall(r'^\s*\(footprint "([^"]+)"', f.read_text(errors="ignore"), re.M)}
    for f in hw.glob("*.kicad_sch"):
        refs |= {(r, "sym") for r in re.findall(r'\(lib_id "([^"]+)"\)', f.read_text(errors="ignore"))}

    for ref, kind in sorted(refs):
        lib, _, item = ref.partition(":")
        if not lib:
            continue
        if STOCK.match(lib):
            if stock_sym and stock_fp:
                why = stock_found(kind, lib, item, stock_sym, stock_fp)
                if why:
                    problems.append(f"unresolvable {kind}: {ref} — {why}")
            continue
        table = fp if kind == "fp" else sym
        if lib not in table:
            problems.append(f"unresolvable {kind}: {ref} — no such library '{lib}'")
            continue
        path = table[lib]
        found = (
            (path / f"{item}.kicad_mod").is_file()
            if kind == "fp"
            else path.is_file() and f'"{item}"' in path.read_text(errors="ignore")
        )
        if not found:
            problems.append(f"unresolvable {kind}: {ref} — '{item}' not in library '{lib}'")


def check_kibot_layers(hw: Path, problems: list[str]) -> None:
    """KiBot must plot every copper layer the board actually has.

    A 4-layer board on a 2-layer config produces a gerber set with no In1.Cu or
    In2.Cu. KiBot does not complain -- it plots what it was asked for. The fab
    then builds a board with no internal copper, and nothing upstream said a word.
    """
    cfg = hw / "config.kibot.yaml"
    if not cfg.is_file():
        problems.append("hardware/config.kibot.yaml: missing")
        return

    text = cfg.read_text()
    for pcb in hw.glob("*.kicad_pcb"):
        copper = len(re.findall(r'\(\d+ "(?:F|B|In\d+)\.Cu" signal\)', pcb.read_text(errors="ignore")))
        if copper <= 2:
            continue
        for n in range(1, copper - 1):
            if not re.search(rf"^\s+- layer: In{n}\.Cu", text, re.M):
                problems.append(
                    f"config.kibot.yaml: {pcb.name} has {copper} copper layers, but In{n}.Cu "
                    "is not plotted — the gerbers would omit an internal copper layer"
                )


def check_gitignore(repo: Path, problems: list[str]) -> None:
    """.history/ must be ignored.

    KiCad 10's Local History feature runs git_repository_init() on <project>/.history,
    making it a nested git repository. KiCad writes a .gitignore *inside* it, but that
    governs KiCad's own history repo -- the board repo still sees an embedded repository
    and reports it untracked. Committing it puts a broken gitlink in the repo.
    """
    gitignore = repo / ".gitignore"
    if not gitignore.is_file():
        problems.append(".gitignore: missing")
        return
    rules = {line.strip() for line in gitignore.read_text().splitlines()}
    if not rules & {".history/", ".history"}:
        problems.append(
            ".gitignore: does not ignore '.history/' — KiCad 10 creates it as a nested "
            "git repo; committing it would add a broken gitlink"
        )
    if not rules & {"*.kicad_prl", "*.kicad_prl "}:
        problems.append(
            ".gitignore: does not ignore '*.kicad_prl' — KiCad rewrites it on every open, "
            "so tracking it dirties the tree constantly (it is per-developer local state, "
            "not design intent)"
        )


def check_makefile(hw: Path, problems: list[str]) -> None:
    mk = hw / "Makefile"
    if not mk.is_file():
        return
    text = mk.read_text()
    for target, skip_of_other in (("erc", "drc"), ("drc", "erc")):
        m = re.search(rf"^{target}:.*?\n((?:\t.*\n)+)", text, re.M)
        if m and f"-s {target}" in m.group(1):
            problems.append(
                f"Makefile: target '{target}' passes '-s {target}', which SKIPS {target.upper()} "
                f"and runs {skip_of_other.upper()} instead — the targets are swapped"
            )


def parse_sexpr(text: str) -> list:
    """A KiCad S-expression as nested lists of str; strings are unquoted."""
    stack: list[list] = [[]]
    for m in re.finditer(r'\(|\)|"((?:[^"\\]|\\.)*)"|[^\s()"]+', text):
        tok = m.group(0)
        if tok == "(":
            stack.append([])
        elif tok == ")":
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(m.group(1).replace('\\"', '"') if m.group(1) is not None else tok)
    return stack[0][0]


def _kids(node: list, name: str) -> list[list]:
    return [k for k in node if isinstance(k, list) and k and k[0] == name]


def _kid(node: list, name: str) -> list | None:
    return next(iter(_kids(node, name)), None)


def _rot(x: float, y: float, deg: float) -> tuple[float, float]:
    """KiCad rotation: positive is counter-clockwise on screen, where y points down."""
    a = math.radians(deg)
    return x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)


def board_geometry(text: str) -> dict:
    """The board in the format frame: x mm from the bus edge (the Edge.Cuts minimum x), y mm up from
    the bottom edge (the Edge.Cuts maximum KiCad y). Footprint positions are origins, rot is KiCad's
    footprint rotation, box is the courtyard bounding box, or the pads' where there is no courtyard.
    loops are the courtyard outlines as edge lists, and loop_sides gives each one's side ("F" or "B");
    tht_box bounds the through-hole pads, whose leads come out on the other side, or is None. pad_loops are the
    pads' own outlines, as loops: what a part with no courtyard is judged by; pads, each [name, x, y], their centres
    (the case's panel legend places its rules and labels by them). placed is False for a
    footprint KiCad leaves out of placement (exclude_from_pos_files, board_only): a hole, a solder jumper, a test
    pad."""
    pcb = parse_sexpr(text)
    pts, radii = [], []
    for g in pcb:
        if not (isinstance(g, list) and g and g[0].startswith("gr_")):
            continue
        layer = _kid(g, "layer")
        if not layer or layer[1] != "Edge.Cuts":
            continue
        p3 = [(float(p[1]), float(p[2])) for k in ("start", "mid", "end") if (p := _kid(g, k))]
        pts += p3
        if g[0] == "gr_arc" and len(p3) == 3:  # circumradius through start, mid and end
            (ax, ay), (bx, by), (cx, cy) = p3
            area2 = abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay))
            if area2 > 1e-9:
                radii.append(math.dist(p3[1], p3[2]) * math.dist(p3[0], p3[2]) * math.dist(p3[0], p3[1]) / (2 * area2))
    if not pts:
        raise ValueError("no Edge.Cuts outline")
    x0, y1 = min(p[0] for p in pts), max(p[1] for p in pts)

    def frame(x: float, y: float) -> tuple[float, float]:
        return x - x0, y1 - y

    out: dict = {
        "size": [max(p[0] for p in pts) - x0, y1 - min(p[1] for p in pts)],
        "corner_r": min(radii) if radii else 0.0,
        "holes": [],
        "fps": [],
        "bus": None,
    }
    for fp in _kids(pcb, "footprint"):
        at = _kid(fp, "at") or ["at", "0", "0"]
        fx, fy, fr = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
        ref = next((p[2] for p in _kids(fp, "property") if p[1] == "Reference"), None)
        if ref is None:
            ref = next((t[2] for t in _kids(fp, "fp_text") if t[1] == "reference"), "?")
        side = "B" if (_kid(fp, "layer") or ["", "F.Cu"])[1] == "B.Cu" else "F"

        def world(px: float, py: float, fx=fx, fy=fy, fr=fr) -> tuple[float, float]:
            dx, dy = _rot(px, py, fr)
            return frame(fx + dx, fy + dy)

        pads, named, pad_box, tht_pts, pad_loops, tht = [], [], [], [], [], False
        for pad in _kids(fp, "pad"):
            pa, size = _kid(pad, "at"), _kid(pad, "size")
            if not pa:
                continue
            cx, cy = world(float(pa[1]), float(pa[2]))
            pads.append((cx, cy))
            named.append([str(pad[1]), round(cx, 4), round(cy, 4)])
            tht = tht or pad[2] == "thru_hole"
            if size:
                hw, hh, pr = float(size[1]) / 2, float(size[2]) / 2, float(pa[3]) if len(pa) > 3 else 0.0
                for sx, sy in ((hw, hh), (-hw, hh), (hw, -hh), (-hw, -hh)):
                    dx, dy = _rot(sx, sy, pr)
                    if pad[2] == "thru_hole":
                        tht_pts.append((cx + dx, cy - dy))
                shape = [(cx + dx, cy - dy) for dx, dy in (_rot(sx, sy, pr) for sx, sy in _pad_outline(pad[3], hw, hh))]
                pad_box += shape
                pad_loops.append(list(zip(shape, shape[1:] + shape[:1], strict=True)))
            drill = _kid(pad, "drill")
            if drill and len(drill) > 1 and drill[1] != "oval" and float(drill[1]) >= 2.5:
                out["holes"].append((cx, cy, float(drill[1])))
        crt, loops, loop_sides, open_edges, crt_sides = [], [], [], {}, set()
        for item in fp:
            if not (isinstance(item, list) and item and str(item[0]).startswith("fp_")):
                continue
            layer = _kid(item, "layer")
            if not layer or layer[1] not in ("F.CrtYd", "B.CrtYd"):  # both: a part may reach both sides
                continue
            crt_sides.add(layer[1][0])
            if item[0] == "fp_circle" and (c := _kid(item, "center")) and (e := _kid(item, "end")):
                r = math.dist((float(c[1]), float(c[2])), (float(e[1]), float(e[2])))
                crt += [world(float(c[1]) + u, float(c[2]) + v) for u, v in ((r, 0), (-r, 0), (0, r), (0, -r))]
                rg = r * _GROW
                loop = [world(float(c[1]) + rg * math.cos(t), float(c[2]) + rg * math.sin(t)) for t in _ANGLES]
                loops.append(list(zip(loop, loop[1:] + loop[:1], strict=True)))
                loop_sides.append(layer[1][0])
                continue
            corners = [(float(p[1]), float(p[2])) for k in ("start", "mid", "end") if (p := _kid(item, k))]
            if item[0] == "fp_rect" and len(corners) == 2:
                (a, b), (c2, d) = corners
                corners = [(a, b), (c2, b), (c2, d), (a, d)]
            if (poly := _kid(item, "pts")) is not None:
                corners += [(float(xy[1]), float(xy[2])) for xy in _kids(poly, "xy")]
            crt += [world(*p) for p in corners]
            pts = _arc_points(*corners) if item[0] == "fp_arc" and len(corners) == 3 else corners
            w_pts = [world(*p) for p in pts]
            if item[0] in ("fp_rect", "fp_poly"):  # a closed shape is its own loop
                loops.append(list(zip(w_pts, w_pts[1:] + w_pts[:1], strict=True)))
                loop_sides.append(layer[1][0])
            else:  # lines and arcs close up with each other, one group per side
                open_edges.setdefault(layer[1], []).extend(zip(w_pts[:-1], w_pts[1:], strict=True))
        box_pts, box_from = (crt, "courtyard") if crt else (pad_box, "pads")
        xs, ys = [p[0] for p in box_pts], [p[1] for p in box_pts]
        box = [min(xs), min(ys), max(xs), max(ys)] if box_pts else None
        x, y = frame(fx, fy)
        lib = fp[1].split(":")[-1]
        out["fps"].append(
            {
                "ref": ref,
                "lib": lib,
                "x": x,
                "y": y,
                "rot": fr % 360,
                "side": side,
                "tht": tht,
                "both_sides": tht or len(crt_sides) == 2,
                "box": box,
                "box_from": box_from,
                "loops": loops + list(open_edges.values()) if crt else None,
                "loop_sides": loop_sides + [k[0] for k in open_edges] if crt else None,
                "tht_box": [
                    min(p[0] for p in tht_pts),
                    min(p[1] for p in tht_pts),
                    max(p[0] for p in tht_pts),
                    max(p[1] for p in tht_pts),
                ]
                if tht_pts
                else None,
                "placed": not {"exclude_from_pos_files", "board_only"} & set((_kid(fp, "attr") or ["attr"])[1:]),
                "pad_loops": pad_loops,
                "pads": named,
            }
        )
        if "PinSocket_1x10" in lib and "Horizontal" in lib and pads:
            row = (sum(p[0] for p in pads) / len(pads), sum(p[1] for p in pads) / len(pads))
            if out["bus"] is None or row[0] < out["bus"]["x"]:
                out["bus"] = {"ref": ref, "x": row[0], "y": row[1]}
    return out


FORMATS = Path(__file__).resolve().parent.parent / "spec" / "slice" / "formats.yaml"


# A courtyard circle, as 32 points. A circle or arc's samples are pushed out to the circumscribed polygon, so
# the test never shrinks a courtyard.
_ANGLES = [2 * math.pi * k / 32 for k in range(32)]
_GROW = 1 / math.cos(math.pi / 32)


def _pad_outline(shape: str, hw: float, hh: float) -> list[tuple[float, float]]:
    """A pad's outline about its centre, unrotated: a circle as a 32-gon around it, an oval as a stadium around it,
    anything else as its size rectangle. That holds a rect or roundrect, not a trapezoid's flare or a custom pad's
    primitives past its size; no courtyard-less part on the Slices has either."""
    if shape in ("circle", "oval"):
        r, half = min(hw, hh) * _GROW, abs(hw - hh)  # circumscribed: the polygon holds the curve
        ends = [math.pi * k / 16 - math.pi / 2 for k in range(17)]  # a half turn, -90 to +90 degrees
        arc = [(half + r * math.cos(t), r * math.sin(t)) for t in ends]  # the +x end
        pts = arc + [(-x, -y) for x, y in arc]  # and the -x end, round the other way
        return pts if hw >= hh else [(-y, x) for x, y in pts]  # long along y: turned a quarter
    return [(hw, hh), (-hw, hh), (-hw, -hh), (hw, -hh)]


def _arc_points(start: tuple, mid: tuple, end: tuple) -> list[tuple[float, float]]:
    """Points along a three-point arc, outside it by at most the sampling error, so the arc's bulge is kept."""
    (ax, ay), (bx, by), (cx, cy) = start, mid, end
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return [start, end]
    ux = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay) + (cx**2 + cy**2) * (ay - by)) / d
    uy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx) + (cx**2 + cy**2) * (bx - ax)) / d
    r = math.dist((ux, uy), start)
    t0, tm, t1 = (math.atan2(p[1] - uy, p[0] - ux) for p in (start, mid, end))
    sweep = (t1 - t0) % (2 * math.pi)
    if (tm - t0) % (2 * math.pi) > sweep:  # the arc runs the other way round
        sweep -= 2 * math.pi
    n = max(2, math.ceil(abs(sweep) / (math.pi / 16)))
    step = sweep / n
    grow = 1 / math.cos(step / 2)
    pts = [start]
    for k in range(n):
        t = t0 + step * (k + 0.5)
        pts.append((ux + r * grow * math.cos(t), uy + r * grow * math.sin(t)))
    return pts + [end]


def _seg_dist(p: tuple, a: tuple, b: tuple) -> float:
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.dist(p, (ax + t * dx, ay + t * dy))


def _encloses(edges: list, p: tuple) -> bool:
    """Whether point p is inside the region one loop of edges bounds (even-odd ray cast)."""
    x, y, inside = p[0], p[1], False
    for (ax, ay), (bx, by) in edges:
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return inside


def _seg_hits_rect(a: tuple, b: tuple, rect: list[float]) -> bool:
    """Whether segment a-b reaches into the rect's interior (Liang-Barsky clip)."""
    t0, t1 = 0.0, 1.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    for p, q in ((-dx, a[0] - rect[0]), (dx, rect[2] - a[0]), (-dy, a[1] - rect[1]), (dy, rect[3] - a[1])):
        if p == 0:
            if q <= 0:
                return False
        elif p < 0:
            t0 = max(t0, q / p)
        else:
            t1 = min(t1, q / p)
        if t0 >= t1:
            return False
    return True


def _hits(f: dict, shape: list[float], kind: str) -> bool:
    """Whether a part reaches into a rect or circle. Its box decides, and where the box hits and the part has a
    courtyard, the courtyard's own edges decide: a rotated part's box covers ground its courtyard does not."""
    if not _overlaps(f["box"], shape, kind):
        return False
    loops = f.get("loops") or f.get("pad_loops")  # a part with no courtyard is judged by its pads' own shapes
    if not loops:
        return True
    edges = [e for loop in loops for e in loop]
    eps = 1e-3
    # Each loop is enclosure-tested on its own: shapes that overlap, or the same courtyard drawn on both sides,
    # would cancel in one even-odd count.
    if kind == "circle":
        x, y, r = shape
        return any(_encloses(lp, (x, y)) for lp in loops) or any(_seg_dist((x, y), a, b) < r - eps for a, b in edges)
    inner = [shape[0] + eps, shape[1] + eps, shape[2] - eps, shape[3] - eps]
    centre = ((shape[0] + shape[2]) / 2, (shape[1] + shape[3]) / 2)
    return any(_encloses(lp, centre) for lp in loops) or any(_seg_hits_rect(a, b, inner) for a, b in edges)


def _overlaps(box: list[float], shape: list[float], kind: str) -> bool:
    """Whether a box [x0, y0, x1, y1] reaches into a rect or a circle [x, y, r]; touching is not."""
    eps = 1e-3
    if kind == "circle":
        x, y, r = shape
        return math.dist((x, y), (min(max(x, box[0]), box[2]), min(max(y, box[1]), box[3]))) < r - eps
    return box[0] < shape[2] - eps and box[2] > shape[0] + eps and box[1] < shape[3] - eps and box[3] > shape[1] + eps


def _inside(box: list[float], rect: list[float]) -> bool:
    eps = 1e-3
    return box[0] >= rect[0] - eps and box[1] >= rect[1] - eps and box[2] <= rect[2] + eps and box[3] <= rect[3] + eps


def _fmt_box(f: dict) -> str:
    b = f["box"]
    return f"{f['box_from']} x {b[0]:.2f}..{b[2]:.2f}, y {b[1]:.2f}..{b[3]:.2f}"


def _core_findings(geom: dict, parts: dict[str, dict], tol: dict) -> list[tuple[str, str]]:
    out = []
    for role, part in parts.items():
        refs = [part["ref"]] if isinstance(part["ref"], str) else part["ref"]
        cands = [f for f in geom["fps"] if f["ref"] in refs]
        want = part.get("footprint", "")
        if not cands:
            out.append((f"core.{role}", f"{'/'.join(refs)} missing"))
            continue
        x, y, rot = part["at"]
        # the one with the expected footprint, else the nearest
        f = min(cands, key=lambda f: (want not in f["lib"], math.dist((f["x"], f["y"]), (x, y))))
        dx, dy = f["x"] - x, f["y"] - y
        drot = (f["rot"] - rot + 180) % 360 - 180
        wrong = []
        if want not in f["lib"]:
            wrong.append(f"footprint {f['lib']}, expected {want}")
        if math.hypot(dx, dy) > tol["pos"]:
            wrong.append(f"offset ({dx:+.2f}, {dy:+.2f})")
        if abs(drot) > tol["rot"]:
            wrong.append(f"rot {f['rot']:g}, expected {rot:g}")
        if f["side"] != part["side"]:
            wrong.append(f"side {f['side']}, expected {part['side']}")
        if wrong:
            out.append((f"core.{role}", f"{f['ref']} at ({f['x']:.2f}, {f['y']:.2f}): " + "; ".join(wrong)))
    return out


# Exception items that belong to the warning checks (copper weight, JLC side, fabrication), not the format check.
WARNING_ITEMS = ("copper", "jlc_side", "fab")


def _matches(e: str, item: str) -> bool:
    """An exception covers its item and the items under it."""
    return item == e or item.startswith(e + ".") or item.startswith(e + ":")


def _warning_item(e: str) -> bool:
    return any(_matches(root, e) for root in WARNING_ITEMS)


def format_findings(repo: Path, table: dict) -> tuple[list[dict], list[str]]:
    """Check the board in repo/hardware against the format and core its slice.yaml declares.

    Returns (findings, notes). A finding is {item, level, msg}; level is "finding", "advisory" (a
    zone marked enforced: false) or "excepted" (matched by slice.yaml hardware.exceptions). A note
    says what was skipped and why."""
    assert yaml is not None
    manifest = repo / "slice.yaml"
    if not manifest.is_file():
        return [], ["format: skipped, no slice.yaml"]
    hw = (yaml.safe_load(manifest.read_text()) or {}).get("hardware") or {}
    pattern = (hw.get("mounting") or {}).get("pattern")
    if pattern is None:
        return [], ["format: skipped, hardware.mounting.pattern is null (the board meets no format)"]
    fmt = table["formats"].get(pattern)
    if fmt is None:
        return [], [f"format: skipped, pattern {pattern!r} has no entry in formats.yaml"]
    pcbs = sorted((repo / "hardware").glob("*.kicad_pcb"))
    if len(pcbs) != 1:
        return [], [f"format: skipped, {len(pcbs)} .kicad_pcb files in hardware/, expected 1"]
    geom = board_geometry(pcbs[0].read_text(errors="ignore"))
    tol, (w, h) = fmt["tolerance"], fmt["board"]
    raw: list[tuple[str, str, bool]] = []  # item, message, enforced

    def add(item: str, msg: str, enforced: bool = True) -> None:
        raw.append((item, msg, enforced))

    size = geom["size"]
    if abs(size[0] - w) > tol or abs(size[1] - h) > tol:
        add("outline", f"{size[0]:.2f} x {size[1]:.2f}, expected {w:g} x {h:g}")
    if abs(geom["corner_r"] - fmt["corner_r"]) > tol:
        add("corner_r", f"R{geom['corner_r']:.2f}, expected R{fmt['corner_r']:g}")
    bus = geom["bus"]
    if bus is None:
        add("bus", f"no {fmt['bus']['footprint']}")
    elif math.dist((bus["x"], bus["y"]), fmt["bus"]["row"]) > tol:
        rx, ry = fmt["bus"]["row"]
        add("bus", f"{bus['ref']} row centre at ({bus['x']:.2f}, {bus['y']:.2f}), expected ({rx:g}, {ry:g})")
    hl, inset = fmt["holes"], fmt["holes"]["inset"]
    want_holes = [(x, y) for x in (inset, w - inset) for y in (inset, h - inset)]
    for x, y in want_holes:
        near = min(geom["holes"], key=lambda c: math.dist(c[:2], (x, y)), default=None)
        if near is None or math.dist(near[:2], (x, y)) > tol or abs(near[2] - hl["d"]) > tol:
            got = "none" if near is None else f"nearest d{near[2]:g} at ({near[0]:.2f}, {near[1]:.2f})"
            add("holes", f"d{hl['d']:g} at ({x:g}, {y:g}): {got}")

    # Footprints the zone rules look at: not the mounting holes, and only those with a box.
    placed = [f for f in geom["fps"] if f["box"] and "MountingHole" not in f["lib"]]

    def is_bus(f: dict) -> bool:
        return bus is not None and f["ref"] == bus["ref"]

    for f in placed:
        for x, y in want_holes:
            if not is_bus(f) and _hits(f, [x, y, hl["keepout_r"]], "circle"):
                msg = f"{_fmt_box(f)} within r{hl['keepout_r']:g} of the hole at ({x:g}, {y:g})"
                add(f"holes.keepout:{f['ref']}", msg)

    mcu = (hw.get("mcu") or {}).get("form_factor")
    notes = []
    core = fmt.get("cores", {}).get(mcu) if mcu else None
    version = hw.get("core", "v0")
    if core is None:
        notes.append(f"format: core skipped, no {mcu} core in {pattern}" if mcu else "format: core skipped, no MCU")
    elif version not in table["core_versions"]:
        add("core", f"hardware.core {version!r} has no entry in formats.yaml")
    else:
        parts = core["parts"] | table["core_versions"][version]
        for role, over in (core.get("versions") or {}).get(version, {}).items():  # this core's own, per version
            parts[role] = parts[role] | over
        for item, msg in _core_findings(geom, parts, core["tolerance"]):
            add(item, msg)

    for name, zone in fmt.get("zones", {}).items():
        enforced = zone.get("enforced", True)
        if "holds" in zone:  # judged on the board: a part may leave through the edge
            for f in placed:
                on_board = [max(f["box"][0], 0.0), max(f["box"][1], 0.0), min(f["box"][2], w), min(f["box"][3], h)]
                if re.match(zone["holds"], f["ref"]) and not is_bus(f) and not _inside(on_board, zone["rect"]):
                    add(f"zones.{name}:{f['ref']}", f"{_fmt_box(f)} outside {name}", enforced)
            continue
        shapes = [("rect", r) for r in zone.get("rects", [])] + [("circle", c) for c in zone.get("circles", [])]
        if "rect" in zone:
            shapes.append(("rect", zone["rect"]))
        if zone.get("beyond") == "bus_edge":
            shapes.append(("rect", [-1e6, -1e6, 0.0, 1e6]))
        if "beyond_x" in zone:  # everything past a line parallel to the front edge
            shapes.append(("rect", [zone["beyond_x"], -1e6, 1e6, 1e6]))
        side = zone.get("side", "both")
        for f in placed:
            if "bus" in zone.get("allow", []) and is_bus(f):
                continue
            if side != "both" and f["side"] != side and not f["both_sides"]:
                continue
            if any(_hits(f, s, k) for k, s in shapes):
                add(f"zones.{name}:{f['ref']}", f"{_fmt_box(f)} in {name}", enforced)

    exceptions = [e for e in hw.get("exceptions") or [] if not _warning_item(e["item"])]
    findings = []
    for item, msg, enforced in raw:
        exc = next((e for e in exceptions if _matches(e["item"], item)), None)
        if exc is not None:
            findings.append({"item": item, "level": "excepted", "msg": f"{msg}; excepted: {exc['reason']}"})
        else:
            findings.append({"item": item, "level": "finding" if enforced else "advisory", "msg": msg})
    for e in exceptions:
        if not any(_matches(e["item"], item) for item, _, _ in raw):
            findings.append({"item": "exceptions", "level": "finding", "msg": f"{e['item']} matches no finding"})
    return findings, notes


def check_format(repo: Path, problems: list[str], enforce: bool = False, table: dict | None = None) -> None:
    """The board against its declared format (spec/slice/formats.yaml). Report mode prints the
    findings; enforce mode also makes each one a problem. Advisory and excepted findings never fail."""
    if yaml is None:
        print("  note: PyYAML unavailable — skipping the format check")
        if enforce:
            problems.append("format: not checked, PyYAML is not installed")
        return
    findings, notes = format_findings(repo, table if table is not None else yaml.safe_load(FORMATS.read_text()))
    for n in notes:
        print(f"  {n}")
    if not findings:
        if not any(n.startswith("format: skipped") for n in notes):
            print("  format: no findings")
        return
    print(f"  format ({'enforce' if enforce else 'report only'}): {len(findings)} finding(s)")
    for f in findings:
        print(f"    {f['level']:9s} {f['item']}: {f['msg']}")
        if enforce and f["level"] == "finding":
            problems.append(f"format {f['item']}: {f['msg']}")


LCSC_PART = re.compile(r"^C\d+$")


def root_sheet_uuid(hw: Path) -> str | None:
    """The uuid of the project's root sheet (the schematic named after a .kicad_pro), or None without one."""
    for pro in sorted(hw.glob("*.kicad_pro")):
        root = pro.with_suffix(".kicad_sch")
        if root.exists():
            try:
                uuid = _kid(parse_sexpr(root.read_text(errors="ignore")), "uuid")
            except (IndexError, ValueError):
                return None
            return uuid[1] if uuid else None
    return None


def symbol_refs(sym: list, root: str | None) -> set[str]:
    """A placed symbol's references in this project: its instance paths under the root sheet.

    A symbol copied in from another project keeps that project's instances beside ours, and their references
    can name other parts here (a C2 that was C1 there). With no root sheet to tell, every instance counts. A
    symbol with no instances at all takes its Reference property."""
    insts = _kids(sym, "instances")
    if not insts:
        props = {p[1]: p[2] for p in _kids(sym, "property") if len(p) > 2}
        return {props.get("Reference", "")}
    return {
        r[1]
        for inst in insts
        for proj in _kids(inst, "project")
        for path in _kids(proj, "path")
        if (root is None or path[1] == f"/{root}" or path[1].startswith(f"/{root}/")) and (r := _kid(path, "reference"))
    }


def _symbol_fields(hw: Path) -> dict[str, dict]:
    """Each schematic reference's fields and its in_bom, on_board and dnp flags, from every sheet."""
    out: dict[str, dict] = {}
    root = root_sheet_uuid(hw)
    for sch in sorted(hw.glob("*.kicad_sch")):
        try:
            tree = parse_sexpr(sch.read_text(errors="ignore"))
        except (IndexError, ValueError):
            continue
        for sym in _kids(tree, "symbol"):
            if not _kid(sym, "lib_id"):
                continue
            fields = {p[1]: p[2] for p in _kids(sym, "property") if len(p) > 2}
            flags = {k: (_kid(sym, k) or [k, ""])[1] for k in ("in_bom", "on_board", "dnp")}
            for ref in symbol_refs(sym, root):
                entry = out.setdefault(ref, {"fields": {}, "flags": flags})
                for k, v in fields.items():  # a multi-unit part: the first unit to fill a field wins
                    if v and not entry["fields"].get(k):
                        entry["fields"][k] = v
    return out


def nothing_to_buy(fp: list, attr: set[str]) -> str | None:
    """Why a footprint has no part to buy or place, judged from its pads and attributes, or None.

    No copper pad: an NPTH mounting hole, a logo. `allow_soldermask_bridges`: a solder jumper, whose pads are
    bridged with solder. SMD with no pad on a paste layer: a solder jumper, test pad, thermal pad or net tie; a
    placed SMD part always takes paste. A footprint is SMD by its attribute, or, with no type, when every copper
    pad is an SMD pad (a net tie)."""
    copper = [p for p in _kids(fp, "pad") if len(p) > 2 and p[2] != "np_thru_hole"]
    if not copper:
        return "no copper pads"
    if "allow_soldermask_bridges" in attr:
        return "solder jumper"
    smd = "smd" in attr or ("through_hole" not in attr and all(p[2] == "smd" for p in copper))
    if smd and not any(
        str(layer).endswith(".Paste") for p in copper for layer in (_kid(p, "layers") or ["layers"])[1:]
    ):
        return "no pad takes paste"
    return None


def bare_board(hw: Path) -> bool:
    """Does JLC place no part on the board: no fitted part with a C-number? A bare board is ordered as a plain PCB
    (docs/jlc-ordering.md, "A bare board")."""
    fitted, _ = prefab_parts(hw)
    return not any(LCSC_PART.match(p["lcsc"]) for p in fitted)


def prefab_parts(hw: Path) -> tuple[list[dict], list[tuple[str, str]]]:
    """The board's fitted parts, each {ref, type, mpn, lcsc, value, footprint, description, layer}, and (ref, why) for
    each fitted footprint skipped.

    A part is fitted when its footprint is on the board, in the BOM and not DNP, and so is its symbol. A
    footprint with nothing to buy (nothing_to_buy) is skipped. A part's type is the footprint's KiCad attribute,
    `smd` or `through_hole`; one with neither is skipped too, and both are only noted. MPN and LCSC come from
    the schematic symbol, as KiBot's BOM reads them, or from the footprint when no symbol has its reference; so
    do Value and Description. The footprint is the board's library reference, and layer its side, F.Cu or B.Cu."""
    symbols = _symbol_fields(hw)
    parts, skipped = [], []
    for pcb in sorted(hw.glob("*.kicad_pcb")):
        for fp in _kids(parse_sexpr(pcb.read_text(errors="ignore")), "footprint"):
            props = {p[1]: p[2] for p in _kids(fp, "property") if len(p) > 2}
            ref = props.get("Reference", "")
            attr = set((_kid(fp, "attr") or ["attr"])[1:])
            if not ref or ref.startswith("#") or attr & {"dnp", "exclude_from_bom", "board_only"}:
                continue
            sym = symbols.get(ref, {"fields": props, "flags": {}})
            if sym["flags"].get("dnp") == "yes" or "no" in (sym["flags"].get("in_bom"), sym["flags"].get("on_board")):
                continue
            if why := nothing_to_buy(fp, attr):
                skipped.append((ref, why))
                continue
            kind = "smd" if "smd" in attr else "through_hole" if "through_hole" in attr else None
            if kind is None:
                skipped.append((ref, "footprint type unspecified"))
                continue
            fields = sym["fields"]
            parts.append(
                {
                    "ref": ref,
                    "type": kind,
                    "mpn": fields.get("MPN", "").strip(),
                    "lcsc": fields.get("LCSC", "").strip(),
                    "value": fields.get("Value", ""),
                    "footprint": str(fp[1]) if len(fp) > 1 else "",
                    "description": fields.get("Description", ""),
                    "layer": str((_kid(fp, "layer") or ["layer", "F.Cu"])[1]),
                }
            )

    def natural(ref: str) -> tuple:
        m = re.match(r"^(\D*)(\d*)", ref)
        return (m.group(1), int(m.group(2) or 0), ref) if m else (ref, 0, ref)

    return sorted(parts, key=lambda p: natural(p["ref"])), sorted(skipped, key=lambda s: natural(s[0]))


def schematic_only_parts(hw: Path) -> list[dict]:
    """The parts to buy that have no footprint, such as a connector's housing or a jumper's cap: each schematic
    symbol in the BOM and not DNP that is marked not on the board, or has no Footprint field, and whose reference no
    footprint has. A symbol with a footprint that is not on the board yet is a layout behind its schematic, not one
    of these. In prefab_parts' shape with an empty layer and type, and `schematic_only` set. A power symbol (`#`
    reference) is none."""
    on_board = set()
    for pcb in sorted(hw.glob("*.kicad_pcb")):
        for fp in _kids(parse_sexpr(pcb.read_text(errors="ignore")), "footprint"):
            on_board.add({p[1]: p[2] for p in _kids(fp, "property") if len(p) > 2}.get("Reference", ""))
    parts = []
    for ref, sym in _symbol_fields(hw).items():
        flags, fields = sym["flags"], sym["fields"]
        if ref.startswith("#") or ref in on_board or flags.get("in_bom") == "no" or flags.get("dnp") == "yes":
            continue
        if flags.get("on_board") != "no" and fields.get("Footprint"):
            continue
        parts.append(
            {
                "ref": ref,
                "type": "",
                "mpn": fields.get("MPN", "").strip(),
                "lcsc": fields.get("LCSC", "").strip(),
                "value": fields.get("Value", ""),
                "footprint": fields.get("Footprint", ""),
                "description": fields.get("Description", ""),
                "layer": "",
                "schematic_only": True,
            }
        )
    return parts


def prefab_findings(parts: list[dict]) -> list[tuple[str, str]]:
    """(ref, what is missing) for each part not ready to order: every part needs an MPN, and every SMD part an LCSC
    of a C-number or `hand`. An LCSC that is neither is a finding on any part, and a C-number on a part with no
    footprint (schematic_only_parts) too: JLC places by footprint."""
    out = []
    for p in parts:
        msgs = []
        if not p["mpn"]:
            msgs.append("no MPN")
        if p["lcsc"] and p["lcsc"] != "hand" and not LCSC_PART.match(p["lcsc"]):
            msgs.append(f"LCSC '{p['lcsc']}' is neither a C-number nor `hand`")
        elif p.get("schematic_only") and LCSC_PART.match(p["lcsc"]):
            msgs.append("C-number with no footprint: JLC cannot place it")
        elif not p["lcsc"] and p["type"] == "smd":
            msgs.append("SMD with no LCSC (a C-number, or `hand`)")
        if msgs:
            out.append((p["ref"], "; ".join(msgs)))
    return out


def _pad_distance(pad: list, px: float, py: float) -> float:
    """Distance from (px, py), in the pad's own frame (centre at 0, 0, unrotated), to the pad's copper outline:
    negative inside. A roundrect's corners are rounded; a trapezoid, chamfered or custom pad is taken as its
    rectangle."""
    size = _kid(pad, "size") or ["size", "0", "0"]
    hw, hh = float(size[1]) / 2, float(size[2]) / 2
    shape = pad[3] if len(pad) > 3 else "rect"
    x, y = abs(px), abs(py)
    if shape == "circle":
        return math.hypot(x, y) - hw
    if shape == "oval":
        r = min(hw, hh)
        x, y = max(x - (hw - r), 0.0), max(y - (hh - r), 0.0)
        return math.hypot(x, y) - r
    r = 0.0
    if shape == "roundrect" and (ratio := _kid(pad, "roundrect_rratio")):
        r = float(ratio[1]) * 2 * min(hw, hh)
    qx, qy = x - (hw - r), y - (hh - r)
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r


VIA_PAD_GAP_MM = 0.15  # least ring-to-pad gap to a pad with paste (docs/jlc-ordering.md, "Order form settings"; #209)


OWN_HOLE_MASK_MM = 0.15  # least mask between a part's own hole and an opening with paste: room for the tolerances


def _mask_openings(fp: list, side: str, board_margin: float) -> list[tuple[Callable[[float, float], float], list]]:
    """The solder mask openings a footprint draws on `side` ("F" or "B") that take solder paste, or join one that
    does, in the footprint's own unrotated frame: for each its distance function, negative inside, and points on it.
    They come from its pads, larger by the mask margin when they have copper, and its polygons, rectangles and
    circles on the mask layer, by their fill: a line's width is left out."""
    at = _kid(fp, "at") or ["at"]
    turn = float(at[3]) if len(at) > 3 else 0.0

    def shape_of(pad: list, margin: float) -> tuple[Callable[[float, float], float], list]:
        pa, size = _kid(pad, "at") or ["at", "0", "0"], _kid(pad, "size") or ["size", "0", "0"]
        cx, cy, angle = float(pa[1]), float(pa[2]), (float(pa[3]) if len(pa) > 3 else 0.0) - turn
        hw, hh = float(size[1]) / 2 + margin, float(size[2]) / 2 + margin
        nx, ny = math.ceil(hw / 0.05), math.ceil(hh / 0.05)
        grid = [(hw * i / nx, hh * j / ny) for i in range(-nx, nx + 1) for j in range(-ny, ny + 1)]
        points = [(cx + ox, cy + oy) for x, y in grid for ox, oy in (_rot(x, y, angle),)]

        def distance(x: float, y: float) -> float:
            return _pad_distance(pad, *_rot(x - cx, y - cy, -angle)) - margin

        return distance, [q for q in points if distance(*q) <= 1e-6]

    def polygon(corners: list[tuple[float, float]]) -> tuple[Callable[[float, float], float], list]:
        edges = list(zip(corners, corners[1:] + corners[:1], strict=True))

        def distance(x: float, y: float) -> float:
            d = min(_seg_dist((x, y), a, b) for a, b in edges)
            return -d if _encloses(edges, (x, y)) else d

        return distance, corners

    pads = [(p, [str(x) for x in (_kid(p, "layers") or ["layers"])[1:]]) for p in _kids(fp, "pad") if len(p) > 3]
    paste = [shape_of(p, 0.0) for p, layers in pads if p[2] == "smd" and f"{side}.Paste" in layers]
    if not paste:
        return []
    shapes = []
    for pad, layers in pads:
        if f"{side}.Mask" in layers or "*.Mask" in layers:
            own = _kid(pad, "solder_mask_margin") or _kid(fp, "solder_mask_margin")
            copper = any(x.endswith(".Cu") for x in layers)
            shapes.append(shape_of(pad, (float(own[1]) if own else board_margin) if copper else 0.0))
    for kind in ("fp_poly", "fp_rect", "fp_circle"):
        for g in _kids(fp, kind):
            if (_kid(g, "layer") or ["layer", ""])[1] != f"{side}.Mask":
                continue
            if kind == "fp_poly":
                shapes.append(polygon([(float(p[1]), float(p[2])) for p in _kids(_kid(g, "pts") or [], "xy")]))
                continue
            a, b = (_kid(g, "start"), _kid(g, "end")) if kind == "fp_rect" else (_kid(g, "center"), _kid(g, "end"))
            if not (a and b):
                continue
            ax, ay, bx, by = float(a[1]), float(a[2]), float(b[1]), float(b[2])
            if kind == "fp_rect":
                shapes.append(polygon([(ax, ay), (bx, ay), (bx, by), (ax, by)]))
            else:
                r = math.dist((ax, ay), (bx, by))
                turns = [2 * math.pi * i / 64 for i in range(64)]
                shapes.append(polygon([(ax + r * math.cos(w), ay + r * math.sin(w)) for w in turns]))

    boxes: dict[int, tuple[float, float, float, float]] = {}
    for _, points in shapes + paste:
        xs, ys = [x for x, _ in points], [y for _, y in points]
        boxes[id(points)] = (min(xs), min(ys), max(xs), max(ys))

    def meet(a: tuple, b: tuple) -> bool:
        p, q = boxes[id(a[1])], boxes[id(b[1])]
        if p[0] > q[2] + 1e-6 or q[0] > p[2] + 1e-6 or p[1] > q[3] + 1e-6 or q[1] > p[3] + 1e-6:
            return False
        return any(a[0](*q) <= 1e-6 for q in b[1]) or any(b[0](*q) <= 1e-6 for q in a[1])

    out = [s for s in shapes if any(meet(s, w) for w in paste)]
    rest = [s for s in shapes if s not in out]
    for s in out:  # grows while it is read: an opening joined to a pasted one takes its solder too
        joined = [r for r in rest if meet(s, r)]
        out += joined
        rest = [r for r in rest if r not in joined]
    return out


def vias_in_pads(text: str, gap: float = 0.0) -> list[dict]:
    """Each via, or plated hole of another net, inside or touching an SMD pad: {ref, pad, paste, what, gap}. With
    `gap`, each via whose ring is nearer than that to the pad as well; the entry's gap is 0 when it touches.

    A pad's centre is its footprint's position plus its offset turned by the footprint's rotation; its outline is
    turned by the pad's own angle, which the .kicad_pcb stores including the footprint's rotation. Both use
    KiCad's convention (_rot). A via counts where its copper reaches the pad and it spans the pad's layer; a
    plated hole where its drill does. paste is whether the pad has a paste layer, so JLC's stencil puts solder
    on it, and the hole wicks it away. A pad with no paste layer of its own takes paste only at its footprint's
    paste-only pads centred on it (the stencil windows of a TO-252 tab or a QFN's heat pad): a via in it is measured
    to the nearest window, so one that clears them all has paste False. A paste-only pad is not a pad to check.

    A footprint's own plated hole whose drill reaches into a mask opening that takes paste, such as a heat via in a
    heat pad, is an entry too, with `own` True and the hole's pad number: melted solder wets the whole opening, also
    beside the paste. Under mask on that side it is none, whatever is printed over it. With `gap`, so is one with less
    than OWN_HOLE_MASK_MM of mask between them."""
    pcb = parse_sexpr(text)
    holes = []  # (x, y, radius, net, layers, what)
    own = []  # (footprint, ref, pad number, x, y, radius, points along the drill)
    for v in _kids(pcb, "via"):
        at, size = _kid(v, "at"), _kid(v, "size")
        if not (at and size):
            continue
        layers = [str(x) for x in (_kid(v, "layers") or ["layers", "F.Cu", "B.Cu"])[1:]]
        through = len(layers) < 2 or {layers[0], layers[-1]} == {"F.Cu", "B.Cu"}
        net = (_kid(v, "net") or ["net", ""])[-1]
        what = f"via at ({float(at[1]):g}, {float(at[2]):g})"
        holes.append((float(at[1]), float(at[2]), float(size[1]) / 2, net, None if through else set(layers), what))
    pads = []  # (ref, footprint, pad)
    for fp in _kids(pcb, "footprint"):
        ref = next((p[2] for p in _kids(fp, "property") if len(p) > 2 and p[1] == "Reference"), "?")
        at = _kid(fp, "at") or ["at", "0", "0"]
        fx, fy, fr = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
        for pad in _kids(fp, "pad"):
            pa = _kid(pad, "at")
            if not pa or len(pad) < 3:
                continue
            dx, dy = _rot(float(pa[1]), float(pa[2]), fr)
            cx, cy, angle = fx + dx, fy + dy, float(pa[3]) if len(pa) > 3 else 0.0
            net = (_kid(pad, "net") or ["net", ""])[-1]
            pads.append((ref, pad, cx, cy, angle, net, fp))
            drill = _kid(pad, "drill")
            if pad[2] == "thru_hole" and drill:
                dims = [float(d) for d in drill[1:] if not isinstance(d, list) and d != "oval"]
                if dims:
                    holes.append((cx, cy, max(dims) / 2, net, None, f"plated hole {ref} pad {pad[1]}"))
                    # A slot is its width's circle moved along its length: the points are 0.05 mm apart or less.
                    half, slot = (max(dims) - min(dims)) / 2, 0.0 if dims[0] >= dims[-1] else 90.0
                    steps = math.ceil(2 * half / 0.05)
                    line = [half * (2 * i / steps - 1) for i in range(steps + 1)] if steps else [0.0]
                    along = [(cx + ox, cy + oy) for ox, oy in (_rot(s, 0.0, angle + slot) for s in line)]
                    own.append((fp, ref, str(pad[1]), cx, cy, min(dims) / 2, along))

    def pad_layers(pad: list) -> list[str]:
        return [str(x) for x in (_kid(pad, "layers") or ["layers"])[1:]]

    paste_only = [
        (fp, pad, cx, cy, angle)
        for _, pad, cx, cy, angle, _, fp in pads
        if not any(x.endswith(".Cu") for x in pad_layers(pad))
    ]
    out = []
    for ref, pad, cx, cy, angle, net, fp in pads:
        copper = next((x for x in pad_layers(pad) if x.endswith(".Cu")), None)
        if pad[2] != "smd" or copper is None:
            continue
        paste = any(x.endswith(".Paste") for x in pad_layers(pad))
        windows = [
            (w, wx, wy, wa)
            for f, w, wx, wy, wa in paste_only
            if not paste and f is fp and _pad_distance(pad, *_rot(wx - cx, wy - cy, -angle)) < 0
        ]
        for hx, hy, hr, hnet, hlayers, what in holes:
            if what.startswith("plated hole") and (what.startswith(f"plated hole {ref} ") or (net and hnet == net)):
                continue  # a part's own holes, or a hole of the pad's net
            if hlayers is not None and copper not in hlayers:
                continue
            lx, ly = _rot(hx - cx, hy - cy, -angle)
            d = _pad_distance(pad, lx, ly) - hr
            least = gap if what.startswith("via") else 0.0
            if windows:
                to_paste = min(_pad_distance(w, *_rot(hx - wx, hy - wy, -wa)) for w, wx, wy, wa in windows) - hr
                if to_paste <= 1e-6 or to_paste < least - 1e-6:
                    out.append({"ref": ref, "pad": str(pad[1]), "paste": True, "what": what, "gap": max(to_paste, 0.0)})
                    continue
                least = 0.0  # clear of the paste: only a hole in the pad itself is listed
            if d <= 1e-6 or d < least - 1e-6:
                out.append({"ref": ref, "pad": str(pad[1]), "paste": paste, "what": what, "gap": max(d, 0.0)})
    setup = _kid(pcb, "setup") or []
    margin = float((_kid(setup, "pad_to_mask_clearance") or ["", "0"])[1])
    openings: dict[tuple[int, str], list] = {}
    for fp, ref, name, hx, hy, hr, along in own:
        at = _kid(fp, "at") or ["at", "0", "0"]
        fx, fy, fr = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
        points = [_rot(x - fx, y - fy, -fr) for x, y in along]
        for side in ("F", "B"):
            if (id(fp), side) not in openings:
                openings[id(fp), side] = _mask_openings(fp, side, margin)
            d = min((s[0](*q) for s in openings[id(fp), side] for q in points), default=math.inf) - hr
            if d <= 1e-6 or d < min(gap, OWN_HOLE_MASK_MM) - 1e-3:
                what = f"plated hole of its own at ({hx:g}, {hy:g})"
                out.append({"ref": ref, "pad": name, "paste": True, "what": what, "gap": max(d, 0.0), "own": True})
    return out


def not_by_jlc(v: dict, parts: list[dict]) -> bool:
    """Is a vias_in_pads entry a part's own hole, on a part JLC does not solder: one by hand, or not fitted? A person
    adds the solder such a joint needs, so the hole is listed and does not fail. `parts` is from prefab_parts."""
    return bool(v.get("own")) and not any(p["ref"] == v["ref"] and re.fullmatch(r"C\d+", p["lcsc"]) for p in parts)


# The copper ring round a plated part hole, (minimum, recommended) in mm, from "PTH annular ring" on
# https://jlcpcb.com/capabilities/pcb-capabilities, read 2026-12-24. For 2 oz the page has one figure.
RING_1OZ_2_LAYERS = (0.18, 0.25)
RING_1OZ_MULTILAYER = (0.15, 0.20)
RING_2OZ = (0.254, 0.254)

HEAT_VIA_DRILL_MM = 0.4  # the largest drill taken for a heat via: no lead of ours goes through a hole this small
HEAT_VIA_RING_MM = 0.1  # the least own ring of a heat via where no SMD pad holds it: our figure, not JLC's


def _drill(pad: list) -> list[float]:
    return [float(d) for d in (_kid(pad, "drill") or [])[1:] if not isinstance(d, list) and d != "oval"]


def _net(pad: list) -> tuple[str, str]:
    """A pad's net, or its number when it has none: what two joined pads of one footprint share."""
    name = str((_kid(pad, "net") or ["net", ""])[-1])
    return (name, "") if name else ("", str(pad[1]))


def _anchored(pad: list) -> list:
    """The pad, a custom one as its anchor, to which its shapes only add."""
    if pad[3] != "custom":
        return pad
    return [*pad[:3], (_kid(_kid(pad, "options") or [], "anchor") or ["", "circle"])[1], *pad[4:]]


def _ring(pad: list) -> tuple[float | None, str]:
    """The least copper round a pad's plated hole, in mm, and why that is not exact ("" when it is). A slot is its
    width's circle moved along its length: a convex pad is nearest to it at one of the two ends. The drill offset
    moves the copper, not the hole. A custom pad is measured on its anchor. A padstack, a trapezoid, a chamfered pad
    and a pad whose outer layers KiCad may leave out are not measured (None)."""
    dims = _drill(pad)

    def on(name: str) -> bool:
        flag = _kid(pad, name)
        return flag is not None and (len(flag) == 1 or flag[1] == "yes")

    if on("remove_unused_layers") and not on("keep_end_layers"):
        return None, "pad left out on unused outer layers"
    if pad[3] == "trapezoid" or _kid(pad, "padstack") or _kid(pad, "chamfer") or not dims:
        return None, f"{pad[3]} pad"
    offset = _kid(_kid(pad, "drill") or [], "offset") or ["offset", "0", "0"]
    ox, oy = float(offset[1]), float(offset[2])
    half = (max(dims) - min(dims)) / 2
    ex, ey = (half, 0.0) if dims[0] >= dims[-1] else (0.0, half)
    ends = [_pad_distance(_anchored(pad), s * ex - ox, s * ey - oy) for s in (1, -1)]
    return -max(ends) - min(dims) / 2, "custom pad" if pad[3] == "custom" else ""


def _heat_via(fp: list, pad: list, least: float) -> tuple[bool, set[str]]:
    """Can a plated hole be a heat via and not a lead's, and the copper layers on which an SMD pad shows that it is.
    It can when it is round, HEAT_VIA_DRILL_MM or smaller, and touches an SMD pad of the same footprint and net, or
    the footprint has a custom SMD pad of that net, whose outline is not read. It is one on each layer where such a
    pad gives it `least` of copper all round."""
    dims = _drill(pad)
    if not dims or max(dims) > HEAT_VIA_DRILL_MM + 1e-6 or min(dims) != max(dims):
        return False, set()
    at = _kid(fp, "at") or ["at"]
    turn = float(at[3]) if len(at) > 3 else 0.0
    here = _kid(pad, "at") or ["at", "0", "0"]
    may, shown = False, set()
    for other in _kids(fp, "pad"):
        copper = {str(x) for x in (_kid(other, "layers") or [])[1:] if str(x).endswith(".Cu")}
        if other[2] != "smd" or not copper or _net(other) != _net(pad):
            continue
        oa = _kid(other, "at") or ["at", "0", "0"]
        angle = (float(oa[3]) if len(oa) > 3 else 0.0) - turn
        x, y = _rot(float(here[1]) - float(oa[1]), float(here[2]) - float(oa[2]), -angle)
        inside = -_pad_distance(_anchored(other), x, y)
        if other[3] == "custom" or inside + dims[0] / 2 >= -1e-6:
            may = True
        if inside - dims[0] / 2 >= least - 1e-6:
            shown |= copper
    return may, shown


def _grouped(found: dict[tuple[str, str, str], list[str]]) -> list[tuple[str, str, str]]:
    """(level, part, message) with its pad numbers, each hole once, as entries in reference order."""
    out = []
    in_order = sorted(found.items(), key=lambda f: re.sub(r"\d+", lambda n: n.group().zfill(4), f[0][1]))
    for (level, part, msg), pads in in_order:
        names = list(dict.fromkeys(p for p in pads if p))
        which = f", pad {', '.join(names[:6])}{' ...' if len(names) > 6 else ''}" if names else ""
        out.append((level, part, f"{len(pads)} plated hole(s){which}: {msg}"))
    return out


def hole_rings(text: str) -> list[tuple[str, str, str]]:
    """The plated part holes whose copper ring JLC does not make or does not recommend, as (level, part, message):
    level "error" below the minimum, "note" below the recommended value or not measured. Holes of one part with the
    same ring are one entry; a part with no reference goes by its footprint's name. Every footprint counts, also one
    that is not fitted: its holes are drilled all the same. Vias do not count. Neither does a heat via (_heat_via),
    but for a note when its own ring is under HEAT_VIA_RING_MM on a side where no SMD pad holds it."""
    pcb = parse_sexpr(text)
    layers = max(sum(isinstance(x, list) and str(x[1]).endswith(".Cu") for x in _kid(pcb, "layers") or []), 2)
    copper = _outer_copper(pcb)
    thickest = max((copper or {}).values(), default=ONE_OZ_MM)
    heavy = thickest > ONE_OZ_MM + 1e-6
    least, better = RING_2OZ if heavy else RING_1OZ_2_LAYERS if layers == 2 else RING_1OZ_MULTILAYER
    weight = "1 oz" if copper else "no stackup, taken as 1 oz"
    if heavy:
        weight = "2 oz" if abs(thickest - 2 * ONE_OZ_MM) < 1e-6 else "over 1 oz, taken as 2 oz"
    board = f"{layers} layers, {weight}"
    found: dict[tuple[str, str, str], list[str]] = {}
    for fp in _kids(pcb, "footprint"):
        ref = next((p[2] for p in _kids(fp, "property") if len(p) > 2 and p[1] == "Reference"), "")
        part = ref or str(fp[1]).split(":")[-1]
        for pad in _kids(fp, "pad"):
            if len(pad) < 4 or pad[2] != "thru_hole":
                continue
            ring, why = _ring(pad)
            may, shown = _heat_via(fp, pad, least)
            level = "note"
            if shown:
                if ring is None or ring >= HEAT_VIA_RING_MM - 1e-6 or shown >= {"F.Cu", "B.Cu"}:
                    continue
                far = " and ".join(sorted({"F.Cu", "B.Cu"} - shown))
                msg = f"heat via with a ring of {max(ring, 0):.3f} mm on {far}, under {HEAT_VIA_RING_MM:g} mm"
            elif ring is None or (why and ring < better - 1e-6):
                msg = f"ring not measured ({why}): check it by hand against {least:g} mm"
            elif ring >= better - 1e-6:
                continue
            elif ring >= least - 1e-6:
                msg = f"ring {ring:.3f} mm, JLC recommends {better:g} mm or more ({board})"
            else:
                msg = f"ring {max(ring, 0):.3f} mm, JLC's minimum is {least:g} mm ({board})"
                if may:
                    msg += "; may be a heat via, check it by hand"
                else:
                    level = "error"
            found.setdefault((level, part, msg), []).append(str(pad[1]))
    return _grouped(found)


HOLE_UNDER_MM = 0.08  # JLC's finished plated hole is +0.13 / -0.08 mm, on the page RING_1OZ_2_LAYERS names
PIN_TABLE = Path(__file__).resolve().parent.parent / "data" / "pin-sizes.csv"
# The table's `basis`: what its size comes from. Only a maker's sheet fails a board, and not for a leg that is kinked
# to hold itself in the hole.
PIN_BASIS = {
    "sheet": "maker's sheet",
    "push fit": "push fit, maker's sheet",
    "model": "maker's 3D model",
    "drawn": "a drawn model, not the maker's",
    "sister": "a sister part's",
}


def pin_rows(mpn: str, table: list[dict]) -> tuple[str, list[dict]]:
    """What goes into the holes of a part, and its rows in the pin table: the rows of that MPN, or of the first
    pattern (`PPTC*`) that fits it. A row that names another part in `solders`, as a module's row names its socket,
    leads to that part's rows."""
    rows = [r for r in table if r["mpn"] == mpn]
    if not rows and (hit := next((r["mpn"] for r in table if fnmatchcase(mpn, r["mpn"])), None)):
        rows = [r for r in table if r["mpn"] == hit]
    if rows and rows[0]["solders"]:
        return pin_rows(rows[0]["solders"], table)
    return mpn, rows


def pin_room(length: float, width: float, thickness: float) -> float:
    """The widest blade of this thickness that goes into a slot, or into a round hole, whose length is its width. The
    slot's ends are round, so a thick blade gets less of its length."""
    return length - width + math.sqrt(width**2 - thickness**2) if thickness <= width else 0.0


def pin_fits(hw: Path, table: list[dict] | None = None) -> tuple[list[tuple[str, str, str]], list[str]]:
    """The plated part holes that a pin may not go into, with the hole HOLE_UNDER_MM small, as hole_rings gives them:
    level "error" when the pin's size is from the maker's sheet, else "note". And the MPNs, with their references,
    that have a plated hole with no pin in data/pin-sizes.csv, with the pads when other pads of the part have one. The
    part in the holes is the symbol's `Socket` field, else its MPN. Parts that are not fitted or have no MPN, and heat
    vias, are left out."""
    if table is None:
        with PIN_TABLE.open(encoding="utf-8", newline="") as f:
            table = list(csv.DictReader(f))
    symbols = _symbol_fields(hw)
    found: dict[tuple[str, str, str], list[str]] = {}
    unknown: dict[str, dict[str, list[str]]] = {}
    for pcb in sorted(hw.glob("*.kicad_pcb")):
        for fp in _kids(parse_sexpr(pcb.read_text(errors="ignore")), "footprint"):
            props = {p[1]: p[2] for p in _kids(fp, "property") if len(p) > 2}
            ref = props.get("Reference", "")
            sym = symbols.get(ref, {"fields": props, "flags": {}})
            mpn = (sym["fields"].get("Socket", "").strip() or sym["fields"].get("MPN", "")).strip()
            if not mpn or "dnp" in (_kid(fp, "attr") or []) or sym["flags"].get("dnp") == "yes":
                continue
            name, rows = pin_rows(mpn, table)
            for pad in _kids(fp, "pad"):
                dims = _drill(pad)
                if pad[2] != "thru_hole" or not dims or _heat_via(fp, pad, 0.0)[1]:
                    continue
                number = str(pad[1])
                row = next((r for r in rows if number in r["pads"].split()), None)
                row = row or next((r for r in rows if not r["pads"]), None)
                if row is None:
                    pads = unknown.setdefault(name, {}).setdefault(ref, [])
                    if rows and number not in pads:
                        pads.append(number)
                    continue
                long, short = max(dims) - HOLE_UNDER_MM, min(dims) - HOLE_UNDER_MM
                wide = float(row["width_mm"])
                if row["thickness_mm"]:
                    thick = float(row["thickness_mm"])
                    wide, thick = max(wide, thick), min(wide, thick)
                    room, pin = pin_room(long, short, thick), f"{wide:.2f} x {thick:.2f} mm"
                else:
                    room, pin = short, f"{wide:.2f} mm round"
                if wide <= room + 1e-6:
                    continue
                if long > short + 1e-6:
                    hole = f"slot {max(dims):g} x {min(dims):g} mm, "
                    hole += f"room for {room:.3f} mm at JLC's -{HOLE_UNDER_MM:g} mm"
                else:
                    hole = f"hole {min(dims):g} mm, {short:.3f} mm at JLC's -{HOLE_UNDER_MM:g} mm"
                    if row["thickness_mm"]:
                        pin += f", {float(row['diagonal_mm']):.3f} mm across"
                asks = f"; the maker asks for {row['maker_hole_mm']} mm" if row["maker_hole_mm"] else ""
                msg = f"{hole}, for a pin of {pin} ({name}, {PIN_BASIS[row['basis']]} size{asks})"
                level = "error" if row["basis"] == "sheet" else "note"
                found.setdefault((level, ref, msg), []).append(number)
    names = []
    for name, refs in sorted(unknown.items()):
        where = [f"{ref} pad {'/'.join(pads)}" if pads else ref for ref, pads in refs.items()]
        names.append(f"{name} ({', '.join(where)})")
    return _grouped(found), names


def jlc_alignment(hw: Path) -> list[str]:
    """Each JLC-placed part not aligned with JLC's own footprint, by bread-infra's data/jlc-placement.csv
    (scripts/jlc_align.py, docs/jlc-ordering.md "Placement alignment")."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import jlc_align  # beside this script; it imports this module, so not at the top

    _, problems, _ = jlc_align.check(hw.parent, jlc_align.read_table(jlc_align.TABLE))
    return problems


# A board prints ${SOURCE_STAMP} on one line, or, too narrow for that, ${SOURCE_STAMP_PATH} and ${SOURCE_STAMP_REV}
# (OpenHPID decision 14).
STAMP_RUNS = ("SOURCE_STAMP_PATH", "SOURCE_STAMP_REV")
STAMP_TEXTS = {
    name: re.compile(
        r'\((?:gr_text|gr_text_box)\s+"(?:[^"\\]|\\.)*\$\{' + name + r'\}(?:[^"\\]|\\.)*"[^()]*'
        r'(?:\((?!layer\b)[^()]*(?:\([^()]*\)[^()]*)*\)\s*)*\(layer\s+"[FB]\.SilkS"'
    )
    for name in ("SOURCE_STAMP", *STAMP_RUNS)
}


def stamp_texts(text: str) -> set[str]:
    """The stamp variables the board has as a text on F.SilkS or B.SilkS."""
    return {name for name, pattern in STAMP_TEXTS.items() if pattern.search(text)}


def has_source_stamp(text: str) -> bool:
    """Does the board's silkscreen carry the whole stamp: ${SOURCE_STAMP}, or both of its runs?"""
    found = stamp_texts(text)
    return "SOURCE_STAMP" in found or set(STAMP_RUNS) <= found


def check_source_stamp(hw: Path) -> None:
    """Pre-fab: the silkscreen carries ${SOURCE_STAMP}, or its two runs (scripts/source_stamp.py). Advisory for
    now, with or without --prefab: no board carries it yet, and a --prefab pass is the first step of an order."""
    pcbs = sorted(hw.glob("*.kicad_pcb"))
    texts = [pcb.read_text(errors="ignore") for pcb in pcbs]
    if not pcbs or any(has_source_stamp(text) for text in texts):
        return
    for text in texts:
        found = stamp_texts(text) & set(STAMP_RUNS)
        if found:
            (present,) = found
            (missing,) = set(STAMP_RUNS) - found
            print(f"  prefab (advisory): ${{{present}}} with no ${{{missing}}} on a silkscreen layer; the stamp's")
            print('    other run is missing (docs/jlc-ordering.md, "Source stamp")')
            return
    print("  prefab (advisory): no ${SOURCE_STAMP} text on a silkscreen layer; the board cannot be traced to its")
    print('    source commit (docs/jlc-ordering.md, "Source stamp")')


def check_prefab(hw: Path, problems: list[str], enforce: bool = False) -> None:
    """Is every fitted part ready to order from JLC (docs/jlc-ordering.md)? Without --prefab, one advisory line;
    with it, each part not ready, by reference, and each one a problem."""
    try:
        parts, skipped = prefab_parts(hw)
    except (IndexError, ValueError) as e:
        print(f"  prefab: board not read ({e})")
        if enforce:
            problems.append(f"prefab: board not read ({e})")
        return
    findings = prefab_findings(parts + schematic_only_parts(hw))
    no_mpn = sum(1 for _, m in findings if "no MPN" in m)
    no_lcsc = len(findings) - sum(1 for _, m in findings if m == "no MPN")
    near = [
        v
        for pcb in sorted(hw.glob("*.kicad_pcb"))
        for v in vias_in_pads(pcb.read_text(errors="ignore"), VIA_PAD_GAP_MM)
    ]
    vias = [v for v in near if v["gap"] <= 1e-6]
    near = [v for v in near if v["gap"] > 1e-6 and v["paste"]]
    in_paste = [v for v in vias if v["paste"] and not not_by_jlc(v, parts)]
    aligned = jlc_alignment(hw)
    rings = [r for pcb in sorted(hw.glob("*.kicad_pcb")) for r in hole_rings(pcb.read_text(errors="ignore"))]
    pins, unknown = pin_fits(hw)
    thin = [(part, msg) for level, part, msg in rings if level == "error"]
    tight = [(part, msg) for level, part, msg in pins if level == "error"]
    if not enforce:
        if findings or in_paste or aligned or thin or tight:
            print(
                f"  prefab (advisory): {len(parts)} fitted parts, {no_mpn} without an MPN, {no_lcsc} with a "
                f"missing or malformed LCSC, {len(in_paste)} via(s) in pads with paste, {len(aligned)} JLC part(s) "
                f"not aligned with JLC's footprint, {len(thin)} part(s) with a hole's copper ring below JLC's minimum, "
                f"{len(tight)} with a pin too large for its hole; "
                "--prefab lists them and fails"
            )
        else:
            print(f"  prefab (advisory): all {len(parts)} fitted parts are ready to order")
        return
    smd = sum(1 for p in parts if p["type"] == "smd")
    print(f"  prefab: {len(parts)} fitted parts ({smd} SMD), {len(findings)} not ready to order")
    for ref, msg in findings:
        print(f"    {ref}: {msg}")
        problems.append(f"prefab {ref}: {msg}")
    for v in in_paste:
        where = "open in its solder mask opening" if v.get("own") else "in or touching it"
        msg = f"pad {v['pad']} has paste and a {v['what']} {where}; the hole wicks the solder away"
        print(f"    {v['ref']}: {msg}")
        problems.append(f"prefab {v['ref']}: {msg}")
    for msg in aligned:
        print(f"    {msg}")
        problems.append(f"prefab {msg}")
    for part, msg in thin + tight:
        print(f"    {part}: {msg}")
        problems.append(f"prefab {part}: {msg}")
    for level, part, msg in rings + pins:
        if level == "note":
            print(f"  prefab note: {part}: {msg}")
    if unknown:
        print(f"  prefab: {len(unknown)} part(s) with a hole whose pin size is not in the table: {'; '.join(unknown)}")
    for v in sorted(near, key=lambda v: v["gap"]):
        print(f"  prefab warning: {v['ref']} pad {v['pad']} has a {v['what']} {v['gap']:.3f} mm from it")
    for v in vias:
        if not v["paste"]:
            print(f"  prefab info: {v['ref']} pad {v['pad']} (no paste) has a {v['what']} in or touching it")
        elif v not in in_paste:
            print(f"  prefab info: {v['ref']} pad {v['pad']} (not soldered by JLC) has a {v['what']} open to its paste")
    if skipped:
        print(f"  prefab: not checked: {', '.join(f'{ref} ({why})' for ref, why in skipped)}")


ONE_OZ_MM = 0.035


def outer_copper(text: str) -> dict[str, float] | None:
    """F.Cu's and B.Cu's thickness in mm from the board's stackup, or None for a board with no stackup."""
    return _outer_copper(parse_sexpr(text))


def _outer_copper(pcb: list) -> dict[str, float] | None:
    stackup = _kid(_kid(pcb, "setup") or [], "stackup")
    if stackup is None:
        return None
    out = {}
    for layer in _kids(stackup, "layer"):
        thickness = _kid(layer, "thickness")
        if len(layer) > 1 and layer[1] in ("F.Cu", "B.Cu") and thickness:
            out[layer[1]] = float(thickness[1])
    return out or None


MANIFESTS = ("slice.yaml", "grain.yaml", "loaf.yaml")


def manifest_exceptions(repo: Path) -> tuple[list[dict], list[str]]:
    """The hardware.exceptions of the repo's manifest (slice.yaml, grain.yaml or loaf.yaml, the first found), and
    notes: when they could not be read, or when another manifest in the repo declares exceptions that are not read."""
    found = [repo / name for name in MANIFESTS if (repo / name).is_file()]
    if not found:
        return [], []
    if yaml is None:
        return [], ["exceptions not read: PyYAML unavailable"]

    def exceptions(manifest: Path) -> list[dict]:
        assert yaml is not None
        return ((yaml.safe_load(manifest.read_text()) or {}).get("hardware") or {}).get("exceptions") or []

    ignored = [m.name for m in found[1:] if exceptions(m)]
    notes = [f"exceptions read from {found[0].name}; those in {', '.join(ignored)} ignored"] if ignored else []
    return exceptions(found[0]), notes


def except_warnings(raw: list[tuple[str, str]], exceptions: list[dict], root: str) -> list[dict]:
    """Each (item, message) as a finding {item, level, msg}: "excepted" with its reason where an exception covers
    it, else "warning". An exception under root that covers nothing is a warning too."""
    mine = [e for e in exceptions if _matches(root, e["item"])]
    out = []
    for item, msg in raw:
        exc = next((e for e in mine if _matches(e["item"], item)), None)
        if exc is not None:
            out.append({"item": item, "level": "excepted", "msg": f"{msg}; excepted: {exc['reason']}"})
        else:
            out.append({"item": item, "level": "warning", "msg": msg})
    for e in mine:
        if not any(_matches(e["item"], item) for item, _ in raw):
            out.append({"item": "exceptions", "level": "warning", "msg": f"{e['item']} matches no finding"})
    return out


def copper_findings(hw: Path, exceptions: list[dict]) -> tuple[list[dict], list[str]]:
    """The stackup's outer copper against 1 oz (docs/jlc-ordering.md, "Copper weight and assembly side")."""
    raw, notes = [], []
    for pcb in sorted(hw.glob("*.kicad_pcb")):
        cu = outer_copper(pcb.read_text(errors="ignore"))
        if cu is None:
            notes.append(f"copper: {pcb.name} has no stackup, so its copper weight is not checked")
            continue
        off = {layer: t for layer, t in sorted(cu.items(), reverse=True) if abs(t - ONE_OZ_MM) > 1e-6}
        if off:
            got = ", ".join(f"{layer} {t:g} mm" for layer, t in off.items())
            raw.append(("copper", f"{pcb.name}: outer copper {got}, expected {ONE_OZ_MM:g} mm (1 oz)"))
    return except_warnings(raw, exceptions, "copper"), notes


# spec/slice/design-constraints.md, "Fabrication Baseline". The finish is KiCad's own name for lead-free HASL.
FAB_THICKNESS_MM = 1.6
FAB_FINISH = "HAL lead-free"
FAB_COLORS = {"fab.mask": ("F.Mask", "B.Mask", "Green"), "fab.silk": ("F.SilkS", "B.SilkS", "White")}


def manifest_thickness(repo: Path) -> float | None:
    """slice.yaml's hardware.pcb.thickness in mm, which the case is built to, or None where it gives none."""
    manifest = repo / "slice.yaml"
    if yaml is None or not manifest.is_file():
        return None
    hw = (yaml.safe_load(manifest.read_text()) or {}).get("hardware") or {}
    m = re.fullmatch(r"([\d.]+)mm", str((hw.get("pcb") or {}).get("thickness")))
    return float(m.group(1)) if m else None


def fab_findings(repo: Path, hw: Path, exceptions: list[dict]) -> list[dict]:
    """The board file's thickness, finish and colours against the fabrication baseline."""
    raw = []
    declared = manifest_thickness(repo)
    for pcb in sorted(hw.glob("*.kicad_pcb")):
        tree = parse_sexpr(pcb.read_text(errors="ignore"))
        thickness = _kid(_kid(tree, "general") or [], "thickness")
        board = float(thickness[1]) if thickness else None
        if board is None or abs(board - FAB_THICKNESS_MM) > 1e-6:
            got = "no board thickness" if board is None else f"board thickness {board:g} mm"
            raw.append(("fab.thickness", f"{pcb.name}: {got}, expected {FAB_THICKNESS_MM:g} mm"))
        if board is not None and declared is not None and abs(board - declared) > 1e-6:
            raw.append(
                ("fab.manifest", f"{pcb.name}: board thickness {board:g} mm, but slice.yaml says {declared:g} mm")
            )
        stackup = _kid(_kid(tree, "setup") or [], "stackup")
        if stackup is None:
            raw.append(("fab.stackup", f"{pcb.name}: no stackup, so the board file gives no finish or colours"))
            continue
        layers = {layer[1]: layer for layer in _kids(stackup, "layer")}
        total = sum(float(t[1]) for layer in layers.values() for t in _kids(layer, "thickness"))
        if board is not None and abs(total - board) > 0.005:
            raw.append(
                ("fab.stackup", f"{pcb.name}: stackup layers add up to {total:g} mm, board thickness is {board:g} mm")
            )
        finish = (_kid(stackup, "copper_finish") or ["", "unset"])[1]
        if finish != FAB_FINISH:
            raw.append(("fab.finish", f"{pcb.name}: finish {finish}, expected {FAB_FINISH}"))
        for item, (front, back, want) in FAB_COLORS.items():
            got = {name: (_kid(layers.get(name, []), "color") or ["", "unset"])[1] for name in (front, back)}
            off = ", ".join(f"{name} {color}" for name, color in got.items() if color != want)
            if off:
                raw.append((item, f"{pcb.name}: {off}, expected {want}"))
    return except_warnings(raw, exceptions, "fab")


def jlc_side_findings(parts: list[dict], exceptions: list[dict]) -> list[dict]:
    """Each JLC-placed part (LCSC a C-number) on B.Cu, among the pre-fab check's fitted parts."""
    raw = [
        (f"jlc_side:{p['ref']}", f"{p['lcsc']} on B.Cu")
        for p in parts
        if p["layer"] == "B.Cu" and LCSC_PART.match(p["lcsc"])
    ]
    return except_warnings(raw, exceptions, "jlc_side")


def check_warnings(repo: Path, hw: Path) -> None:
    """The copper weight, JLC side and fabrication checks: printed, never a problem, so no board fails on them."""
    exceptions, notes = manifest_exceptions(repo)
    found, more = copper_findings(hw, exceptions)
    notes += more
    try:
        parts, _ = prefab_parts(hw)
        found += jlc_side_findings(parts, exceptions)
    except (IndexError, ValueError) as e:
        notes.append(f"jlc side: board not read ({e})")
    found += fab_findings(repo, hw, exceptions)
    for n in notes:
        print(f"  {n}")
    if not found:
        print("  copper, jlc side and fabrication: no warnings")
        return
    print(f"  copper, jlc side and fabrication (warning only): {len(found)} finding(s)")
    for f in found:
        print(f"    {f['level']:9s} {f['item']}: {f['msg']}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", type=Path, nargs="?", default=Path("."))
    ap.add_argument("--master-lib", type=Path, default=os.environ.get("KICAD_MASTER_LIB"))
    ap.add_argument(
        "--format",
        choices=("report", "enforce"),
        default="report",
        help="board format check: report findings only (default), or fail on them",
    )
    ap.add_argument(
        "--prefab",
        action="store_true",
        help="pre-fab check: list each fitted part with no MPN, or an SMD part with no LCSC, and fail on one",
    )
    args = ap.parse_args()

    if not args.master_lib:
        sys.exit("error: pass --master-lib or set $KICAD_MASTER_LIB")
    master_lib = Path(args.master_lib).expanduser().resolve()

    hw = args.repo / "hardware"
    if not hw.is_dir():
        print(f"{args.repo}: no hardware/ directory — skipping")
        return 0

    fp, sym = load_tables(master_lib)
    stock_sym = find_stock_dir("KICAD10_SYMBOL_DIR", STOCK_SYM_DIRS)
    stock_fp = find_stock_dir("KICAD10_FOOTPRINT_DIR", STOCK_FP_DIRS)
    if not (stock_sym and stock_fp):
        print(
            "  note: KiCad's stock libraries not found (set KICAD10_SYMBOL_DIR and "
            "KICAD10_FOOTPRINT_DIR) — stock library references are not checked"
        )
    problems: list[str] = []
    check_versions(hw, problems)
    check_symbol_units(hw, problems)
    check_schematics_load(hw, problems)
    check_drc_severity(hw, problems)
    check_libraries(hw, fp, sym, problems, stock_sym, stock_fp)
    check_makefile(hw, problems)
    check_kibot_layers(hw, problems)
    check_gitignore(args.repo, problems)
    check_format(args.repo, problems, enforce=args.format == "enforce")
    check_prefab(hw, problems, enforce=args.prefab)
    check_source_stamp(hw)
    check_warnings(args.repo, hw)

    name = args.repo.resolve().name
    if problems:
        print(f"FAIL  {name} — {len(problems)} problem(s)")
        for p in problems:
            print(f"        {p}")
        return 1
    print(f"PASS  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
