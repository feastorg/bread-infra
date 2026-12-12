"""Tests for the board format check in scripts/validate_board.py. Run: python3 -m unittest discover tests

The fixtures are minimal synthetic .kicad_pcb files built from spec/slice/formats.yaml itself,
so a conforming fixture also shows the table is self-consistent.
"""

import contextlib
import importlib.util
import io
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("validate_board", ROOT_DIR / "scripts" / "validate_board.py")
assert SPEC is not None and SPEC.loader is not None
vb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vb)


def edge_cuts(ox: float, oy: float, w: float, h: float, r: float) -> str:
    """A rounded-rectangle outline with its top-left corner at KiCad (ox, oy)."""
    x0, y0, x1, y1 = ox, oy, ox + w, oy + h
    k = r * (1 - math.sqrt(0.5))
    lines = [
        ((x0 + r, y0), (x1 - r, y0)),
        ((x1, y0 + r), (x1, y1 - r)),
        ((x1 - r, y1), (x0 + r, y1)),
        ((x0, y1 - r), (x0, y0 + r)),
    ]
    arcs = [
        ((x0, y0 + r), (x0 + k, y0 + k), (x0 + r, y0)),
        ((x1 - r, y0), (x1 - k, y0 + k), (x1, y0 + r)),
        ((x1, y1 - r), (x1 - k, y1 - k), (x1 - r, y1)),
        ((x0 + r, y1), (x0 + k, y1 - k), (x0, y1 - r)),
    ]
    out = [f'\t(gr_line (start {a[0]} {a[1]}) (end {b[0]} {b[1]}) (layer "Edge.Cuts"))' for a, b in lines]
    out += [
        f'\t(gr_arc (start {s[0]} {s[1]}) (mid {m[0]} {m[1]}) (end {e[0]} {e[1]}) (layer "Edge.Cuts"))'
        for s, m, e in arcs
    ]
    return "\n".join(out)


def footprint(
    lib: str,
    ref: str,
    at: tuple[float, float],
    rot: float = 0.0,
    side: str = "F",
    pads: list[str] | None = None,
    crt: tuple[float, float, float, float] | None = (-0.5, -0.5, 0.5, 0.5),
    crt_other: tuple[float, float, float, float] | None = None,
) -> str:
    """One footprint at KiCad (x, y). crt is a local courtyard rect; None for a footprint without one."""
    pads = pads if pads is not None else ['(pad "1" smd rect (at 0 0) (size 0.8 0.8) (layers "F.Cu"))']
    body = [f'\t(footprint "{lib}" (layer "{side}.Cu") (at {at[0]} {at[1]} {rot})']
    body.append(f'\t\t(property "Reference" "{ref}" (at 0 0 0) (layer "{side}.SilkS"))')
    body += [f"\t\t{p}" for p in pads]
    if crt is not None:
        body.append(f'\t\t(fp_rect (start {crt[0]} {crt[1]}) (end {crt[2]} {crt[3]}) (layer "{side}.CrtYd"))')
    if crt_other is not None:  # courtyard on the other side too
        o, c = "B" if side == "F" else "F", crt_other
        body.append(f'\t\t(fp_rect (start {c[0]} {c[1]}) (end {c[2]} {c[3]}) (layer "{o}.CrtYd"))')
    body.append("\t)")
    return "\n".join(body)


SOCKET_PADS = [
    f'(pad "{n + 1}" thru_hole circle (at 0 {n * 2.54}) (size 1.7 1.7) (drill 1) (layers "*.Cu"))' for n in range(10)
]
HOLE_PAD = ['(pad "" np_thru_hole circle (at 0 0) (size 5 5) (drill 5) (layers "*.Cu"))']


def pcb(
    w: float,
    h: float,
    parts: list[tuple],
    origin: tuple[float, float] = (100.0, 40.0),
    row: tuple[float, float] = (3.6, 50.0),
    holes: list[tuple[float, float]] | None = None,
    r: float = 5.0,
) -> str:
    """A board w x h. parts are (lib, ref, x, y, rot, side[, crt]) in the board frame
    (x from the bus edge, y up from the bottom edge); the file is in KiCad coordinates at origin."""
    ox, oy = origin

    def kc(x: float, y: float) -> tuple[float, float]:
        return round(ox + x, 4), round(oy + h - y, 4)

    holes = holes if holes is not None else [(5.0, 5.0), (5.0, h - 5.0), (w - 5.0, 5.0), (w - 5.0, h - 5.0)]
    fps = [
        footprint(
            "Connector_PinSocket_2.54mm:PinSocket_1x10_P2.54mm_Horizontal",
            "J1",
            kc(row[0], row[1] + 4.5 * 2.54),
            pads=SOCKET_PADS,
            crt=(-10.0, -1.3, 1.3, 24.2),
        )
    ]
    fps += [
        footprint("MountingHole:MountingHole_5mm", f"H{i + 1}", kc(*xy), pads=HOLE_PAD, crt=(-5.25, -5.25, 5.25, 5.25))
        for i, xy in enumerate(holes)
    ]
    for p in parts:
        lib, ref, x, y, rot, side = p[:6]
        kw = {"crt": p[6]} if len(p) > 6 else {}
        if len(p) > 7:
            kw["crt_other"] = p[7]
        fps.append(footprint(lib, ref, kc(x, y), rot, side, **kw))
    return "(kicad_pcb\n\t(version 20260206)\n" + edge_cuts(ox, oy, w, h, r) + "\n" + "\n".join(fps) + "\n)\n"


class Geometry(unittest.TestCase):
    def test_board_frame(self):
        g = vb.board_geometry(pcb(70.0, 100.0, [("Device:R", "R1", 20.0, 30.0, 90.0, "B")]))
        self.assertAlmostEqual(g["size"][0], 70.0, places=3)
        self.assertAlmostEqual(g["size"][1], 100.0, places=3)
        self.assertAlmostEqual(g["corner_r"], 5.0, places=3)
        self.assertAlmostEqual(g["bus"]["x"], 3.6, places=3)
        self.assertAlmostEqual(g["bus"]["y"], 50.0, places=3)
        self.assertEqual(
            sorted((round(x, 3), round(y, 3)) for x, y, _ in g["holes"]), [(5, 5), (5, 95), (65, 5), (65, 95)]
        )
        r1 = next(f for f in g["fps"] if f["ref"] == "R1")
        self.assertEqual((round(r1["x"], 3), round(r1["y"], 3), r1["rot"], r1["side"]), (20.0, 30.0, 90.0, "B"))
        # a 1 x 1 courtyard rotated 90 is still 1 x 1, centred on the origin
        self.assertEqual([round(v, 3) for v in r1["box"]], [19.5, 29.5, 20.5, 30.5])
        self.assertEqual(r1["box_from"], "courtyard")

    def test_origin_shift_moves_nothing(self):
        parts = [("Device:R", "R1", 20.0, 30.0, 0.0, "F")]
        a = vb.board_geometry(pcb(70.0, 100.0, parts))
        b = vb.board_geometry(pcb(70.0, 100.0, parts, origin=(-37.3, 212.9)))
        ra = next(f for f in a["fps"] if f["ref"] == "R1")
        rb = next(f for f in b["fps"] if f["ref"] == "R1")
        self.assertAlmostEqual(ra["x"], rb["x"], places=6)
        self.assertAlmostEqual(ra["y"], rb["y"], places=6)
        self.assertAlmostEqual(a["bus"]["y"], b["bus"]["y"], places=6)

    def test_pads_are_named_and_placed(self):
        g = vb.board_geometry(pcb(70.0, 100.0, []))
        j1 = next(f for f in g["fps"] if f["ref"] == "J1")
        # the bus socket's ten pads, 1 to 10 at 2.54 pitch down from 50 + 4.5 * 2.54
        self.assertEqual([p[0] for p in j1["pads"]], [str(n) for n in range(1, 11)])
        self.assertAlmostEqual(j1["pads"][0][2], 50.0 + 4.5 * 2.54, places=3)
        self.assertAlmostEqual(j1["pads"][9][2], 50.0 - 4.5 * 2.54, places=3)
        self.assertTrue(all(abs(p[1] - 3.6) < 1e-3 for p in j1["pads"]))

    def test_pad_box_without_courtyard(self):
        g = vb.board_geometry(pcb(70.0, 100.0, [("Device:R", "R1", 20.0, 30.0, 0.0, "F", None)]))
        r1 = next(f for f in g["fps"] if f["ref"] == "R1")
        self.assertEqual(r1["box_from"], "pads")
        self.assertEqual([round(v, 3) for v in r1["box"]], [19.6, 29.6, 20.4, 30.4])

    def test_each_courtyard_loop_has_its_side(self):
        # a top-side part with a courtyard on the back too (a carrier, an edge-mount jack): one loop each side
        g = vb.board_geometry(
            pcb(70.0, 100.0, [("Device:R", "R1", 20.0, 30.0, 0.0, "F", (-1.0, -1.0, 1.0, 1.0), (-2.0, -2.0, 2.0, 2.0))])
        )
        r1 = next(f for f in g["fps"] if f["ref"] == "R1")
        self.assertEqual(len(r1["loops"]), len(r1["loop_sides"]))
        sizes = {
            s: round(max(a[0] for a, _ in lp) - min(a[0] for a, _ in lp), 3)
            for lp, s in zip(r1["loops"], r1["loop_sides"], strict=True)
        }
        self.assertEqual(sizes, {"F": 2.0, "B": 4.0})
        # on the back, KiCad flips the layers: its own courtyard is B.CrtYd
        g = vb.board_geometry(pcb(70.0, 100.0, [("Device:R", "R2", 20.0, 30.0, 0.0, "B")]))
        self.assertEqual(next(f for f in g["fps"] if f["ref"] == "R2")["loop_sides"], ["B"])

    def test_tht_box_bounds_the_through_hole_pads_only(self):
        g = vb.board_geometry(pcb(70.0, 100.0, []))
        j1 = next(f for f in g["fps"] if f["ref"] == "J1")
        # ten 1.7 mm pads at 2.54 pitch, centred on the row at (3.6, 50): 50 +- (4.5 * 2.54 + 0.85)
        self.assertEqual([round(v, 3) for v in j1["tht_box"]], [2.75, 37.72, 4.45, 62.28])
        self.assertIsNone(next(f for f in g["fps"] if f["ref"] == "H1")["tht_box"])  # a bare hole has no leads

    def test_placed_follows_the_footprint_attributes(self):
        g = vb.board_geometry(pcb(70.0, 100.0, [("Device:R", "R1", 20.0, 30.0, 0.0, "F")]))
        self.assertTrue(next(f for f in g["fps"] if f["ref"] == "R1")["placed"])
        jumper = pcb(70.0, 100.0, [("Jumper:SolderJumper", "JP1", 20.0, 30.0, 0.0, "F")]).replace(
            '(property "Reference" "JP1"', '(attr smd exclude_from_pos_files)\n\t\t(property "Reference" "JP1"'
        )
        self.assertFalse(next(f for f in vb.board_geometry(jumper)["fps"] if f["ref"] == "JP1")["placed"])


TABLE = yaml.safe_load((ROOT_DIR / "spec" / "slice" / "formats.yaml").read_text())


CORES = [(pattern, mcu) for pattern, fmt in TABLE["formats"].items() for mcu in fmt["cores"]]


def core_parts(pattern: str, mcu: str, version: str = "v0") -> dict[str, tuple]:
    """The core of one format and MCU as fixture parts, keyed by role, exactly where the table puts them."""
    core = TABLE["formats"][pattern]["cores"][mcu]
    parts = core["parts"] | TABLE["core_versions"][version]
    for role, over in (core.get("versions") or {}).get(version, {}).items():
        parts[role] = parts[role] | over
    out = {}
    for role, p in parts.items():
        ref = p["ref"] if isinstance(p["ref"], str) else p["ref"][-1]
        out[role] = (f"Package:{p['footprint']}", ref, p["at"][0], p["at"][1], p["at"][2], p["side"])
    return out


class FormatCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)

    def board(
        self,
        pattern: str | None = "slice-S-v0",
        mcu: str | None = "nano",
        change: dict | None = None,
        drop: tuple = (),
        extra: list | None = None,
        exceptions: list | None = None,
        origin: tuple[float, float] = (100.0, 40.0),
        built: str = "v0",
        declared: str | None = None,
    ) -> Path:
        """A slice repo: slice.yaml and a board with the table's core, changed by role. built is the core
        version on the board, declared the one in slice.yaml (None leaves the field out)."""
        w, h = TABLE["formats"][pattern or "slice-S-v0"]["board"]
        cores = TABLE["formats"][pattern or "slice-S-v0"]["cores"]
        core = core_parts(
            pattern or "slice-S-v0", mcu if mcu is not None and mcu in cores else next(iter(cores)), built
        )
        core.update(change or {})
        # a diode with the reference the LED does not use, listed first
        parts: list[tuple] = [("Diode:D_SOD-123F", "D1" if built == "v0" else "D2", 30.0, 70.0, 0.0, "F")]
        parts += [p for role, p in core.items() if role not in drop]
        parts += extra or []
        hw = {"mounting": {"pattern": pattern}, "mcu": {"form_factor": mcu} if mcu else None}
        if declared is not None:
            hw["core"] = declared
        if exceptions is not None:
            hw["exceptions"] = exceptions
        (self.repo / "slice.yaml").write_text(yaml.safe_dump({"schema_version": "2.1", "hardware": hw}))
        (self.repo / "hardware").mkdir(exist_ok=True)
        (self.repo / "hardware" / "BREAD_Slice.kicad_pcb").write_text(pcb(w, h, parts, origin=origin))
        return self.repo

    def findings(self, repo: Path) -> tuple[list[dict], list[str]]:
        return vb.format_findings(repo, TABLE)

    def items(self, repo: Path, level: str = "finding") -> list[str]:
        return [f["item"] for f in self.findings(repo)[0] if f["level"] == level]

    def test_conforming(self):
        for pattern, mcu in CORES:
            for built, declared in (("v0", None), ("v0", "v0"), ("v1", "v1")):
                with self.subTest(pattern=pattern, mcu=mcu, built=built, declared=declared):
                    found, notes = self.findings(self.board(pattern, mcu, built=built, declared=declared))
                    self.assertEqual(found, [])
                    self.assertEqual(notes, [])

    def test_v1_board_declared_v0(self):
        for pattern, mcu in CORES:
            for declared in (None, "v0"):
                with self.subTest(pattern=pattern, mcu=mcu, declared=declared):
                    found, _ = self.findings(self.board(pattern, mcu, built="v1", declared=declared))
                    self.assertEqual([f["item"] for f in found], ["core.led"])
                    self.assertIn("footprint WS2812B-4020, expected WS2812-5050-4PIN", found[0]["msg"])

    def test_v0_board_declared_v1(self):
        for pattern, mcu in CORES:
            with self.subTest(pattern=pattern, mcu=mcu):
                # a v0 nano board's Nano is soldered; v1 takes the socketed one only
                want = (["core.mcu"] if mcu == "nano" else []) + ["core.led", "core.led_c"]
                self.assertEqual(self.items(self.board(pattern, mcu, declared="v1")), want)

    def test_v1_parts(self):
        got = {p["ref"]: (p["footprint"], p["at"], p["side"]) for p in TABLE["core_versions"]["v1"].values()}
        self.assertEqual(
            got,
            {"D1": ("WS2812B-4020", [50.5, 1.45, 270], "F"), "C7": ("C_0805", [51.1125, 4.675, 0], "B")},
        )

    def test_5050_led_is_not_the_v1_led(self):
        led = core_parts("slice-S-v0", "nano", "v1")["led"]
        repo = self.board(change={"led": ("KMLib_IC_SMD:WS2812-5050-4PIN", *led[1:])}, built="v1", declared="v1")
        found, _ = self.findings(repo)
        self.assertEqual([f["item"] for f in found], ["core.led"])
        self.assertIn("footprint WS2812-5050-4PIN, expected WS2812B-4020", found[0]["msg"])

    def test_unknown_core_version(self):
        found, _ = self.findings(self.board(declared="v9"))
        self.assertEqual([f["item"] for f in found], ["core"])
        self.assertIn("v9", found[0]["msg"])

    def test_origin_shift_still_passes(self):
        self.assertEqual(self.findings(self.board(origin=(-12.34, 250.5)))[0], [])

    def test_led_moved(self):
        led = core_parts("slice-S-v0", "nano")["led"]
        found, _ = self.findings(self.board(change={"led": (*led[:2], led[2] + 0.3, led[3], *led[4:])}))
        self.assertEqual([f["item"] for f in found], ["core.led"])
        self.assertIn("offset (+0.30, +0.00)", found[0]["msg"])

    def test_led_accepts_d1(self):
        led = core_parts("slice-S-v0", "nano")["led"]
        repo = self.board(change={"led": (led[0], "D1", *led[2:])})
        self.assertEqual(self.items(repo), [])

    def test_buck_part_missing(self):
        found, _ = self.findings(self.board(drop=("buck_l",)))
        self.assertEqual([f["item"] for f in found], ["core.buck_l"])
        self.assertIn("missing", found[0]["msg"])

    def test_wrong_footprint(self):
        u = core_parts("slice-S-v0", "nano")["buck_u"]
        found, _ = self.findings(self.board(change={"buck_u": ("Package:TSOT-23-6", *u[1:])}))
        self.assertEqual([f["item"] for f in found], ["core.buck_u"])
        self.assertIn("TSOT-23-6", found[0]["msg"])

    def test_4020_led_is_not_the_v0_led(self):
        led = core_parts("slice-S-v0", "nano")["led"]
        found, _ = self.findings(self.board(change={"led": ("KMLib_IC_SMD:WS2812B-4020", *led[1:])}))
        self.assertEqual([f["item"] for f in found], ["core.led"])
        self.assertIn("footprint WS2812B-4020, expected WS2812-5050-4PIN", found[0]["msg"])

    def test_wrong_side(self):
        u = core_parts("slice-S-v0", "nano")["buck_u"]
        found, _ = self.findings(self.board(change={"buck_u": (*u[:5], "F")}))
        self.assertIn("core.buck_u", [f["item"] for f in found])
        self.assertIn("side F, expected B", next(f["msg"] for f in found if f["item"] == "core.buck_u"))

    def test_rotated(self):
        u = core_parts("slice-S-v0", "nano")["buck_l"]
        found, _ = self.findings(self.board(change={"buck_l": (*u[:4], 90.0, u[5])}))
        self.assertEqual([f["item"] for f in found], ["core.buck_l"])
        self.assertIn("rot 90, expected 0", found[0]["msg"])

    def test_connector_outside_front_io_is_advisory(self):
        repo = self.board(extra=[("Connector:Screw_Terminal", "J2", 40.0, 50.0, 0.0, "F")])
        found, _ = self.findings(repo)
        self.assertEqual([(f["item"], f["level"]) for f in found], [("zones.front_io:J2", "advisory")])
        problems: list[str] = []
        with contextlib.redirect_stdout(io.StringIO()):
            vb.check_format(repo, problems, enforce=True, table=TABLE)
        self.assertEqual(problems, [])

    def test_connector_inside_front_io(self):
        repo = self.board(extra=[("Connector:Screw_Terminal", "J2", 64.0, 50.0, 0.0, "F")])
        self.assertEqual(self.findings(repo)[0], [])

    def test_connector_leaving_the_front_edge(self):
        # a terminal whose courtyard crosses the far edge is inside front_io (judged on the board), but reaches 71.0,
        # past the panel face's back at W + 0.3 (front-panel.md): one front_edge finding, nothing else
        repo = self.board(extra=[("Connector:Screw_Terminal", "J2", 66.0, 50.0, 0.0, "F", (-5.0, -3.0, 5.0, 3.0))])
        self.assertEqual([f["item"] for f in self.findings(repo)[0]], ["zones.front_edge:J2"])

    def test_part_in_bus_strip(self):
        repo = self.board(extra=[("Device:R", "R9", 0.6, 80.0, 0.0, "B")])
        self.assertEqual(self.items(repo), ["zones.bus_edge_strip:R9"])

    def test_zone_says_pads_without_courtyard(self):
        repo = self.board(extra=[("Device:R", "R9", 0.6, 80.0, 0.0, "B", None)])
        found, _ = self.findings(repo)
        self.assertIn("pads", found[0]["msg"])

    def test_part_in_bus_window(self):
        self.assertEqual(
            self.items(self.board(extra=[("Device:R", "R9", 4.0, 45.0, 0.0, "F")])), ["zones.bus_window:R9"]
        )
        # the window is top side only
        self.assertEqual(self.items(self.board(extra=[("Device:R", "R9", 4.0, 45.0, 0.0, "B")])), [])

    def test_overhang(self):
        repo = self.board(extra=[("Device:R", "R9", 0.2, 80.0, 0.0, "F")])
        self.assertIn("zones.bus_edge_overhang:R9", self.items(repo))

    def test_core_v1_takes_the_socketed_nano_only(self):
        # bread-infra#71: the case's USB port and plug are checked against a Nano on headers
        for pattern in ("slice-S-v0", "slice-L-v0"):
            mcu = core_parts(pattern, "nano", "v1")["mcu"]
            soldered = ("Module:Arduino_Nano", *mcu[1:])
            with self.subTest(pattern=pattern):
                self.assertEqual(mcu[0], "Package:Arduino_Nano_Headers")
                self.assertEqual(self.items(self.board(pattern, built="v1", declared="v1")), [])
                repo = self.board(pattern, change={"mcu": soldered}, built="v1", declared="v1")
                self.assertEqual(self.items(repo), ["core.mcu"])
                # core v0 is judged as before: either Nano passes
                self.assertEqual(self.items(self.board(pattern, change={"mcu": soldered})), [])

    def test_front_edge(self):
        # a jack whose courtyard reaches 70.4, past W + 0.3 on the S board (the panel face's back): a finding, on
        # either format, and an exception makes it excepted
        jack = ("Connector:BNC", "J9", 67.4, 50.0, 0.0, "F", (-2.0, -5.0, 3.0, 5.0))
        self.assertIn("zones.front_edge:J9", self.items(self.board(extra=[jack])))
        flush = ("Connector:BNC", "J9", 67.2, 50.0, 0.0, "F", (-2.0, -5.0, 3.0, 5.0))  # 70.2: short of the line
        self.assertNotIn("zones.front_edge:J9", self.items(self.board(extra=[flush])))
        under = ("Device:R", "R9", 67.4, 50.0, 0.0, "B", (-2.0, -5.0, 3.0, 5.0))  # the bottom side too
        self.assertIn("zones.front_edge:R9", self.items(self.board(extra=[under])))
        excepted = self.board(extra=[jack], exceptions=[{"item": "zones.front_edge:J9", "reason": "a BNC jack"}])
        self.assertIn("zones.front_edge:J9", self.items(excepted, "excepted"))
        l_jack = ("Connector:BNC", "J9", 97.4, 70.0, 0.0, "F", (-2.0, -5.0, 3.0, 5.0))
        self.assertIn("zones.front_edge:J9", self.items(self.board(pattern="slice-L-v0", extra=[l_jack])))

    def test_hole_keepout_and_boss(self):
        repo = self.board(extra=[("Device:R", "R9", 8.0, 8.0, 0.0, "F")])
        self.assertEqual(self.items(repo), ["holes.keepout:R9", "zones.boss_keepout:R9"])

    def test_rotated_courtyard_judged_by_its_shape(self):
        # A 6 x 6 courtyard turned 45 degrees is a diamond. Near the -A corner tower its bounding box reaches into
        # the tower and the hole keep-out, but the diamond does neither.
        square = (-3.0, -3.0, 3.0, 3.0)
        clear = self.board(extra=[("Device:R", "R9", 56.0, 13.0, 45.0, "F", square)])
        self.assertEqual(self.items(clear), [])
        # moved 4 mm toward the front edge, its lower corner is in the tower
        inside = self.board(extra=[("Device:R", "R9", 60.0, 13.0, 45.0, "F", square)])
        self.assertEqual(self.items(inside), ["zones.corner_towers:R9"])

    def test_pads_judged_by_their_shape(self):
        # bread-infra#62: a part with no courtyard is judged by its pads. A round pad, d 2.06, on a footprint turned
        # 45 degrees: its size square, turned, reaches 1.46 from the centre, the copper 1.03. The bus window ends at
        # x 6.4, so a pad at x 7.6 has its square in the window and its copper clear of it; at x 7.3, both in it.
        pad = '(pad "1" thru_hole circle (at 0 0 45) (size 2.06 2.06) (drill 1) (layers "*.Cu"))'

        def part(x):
            repo = self.board()
            pcb_file = repo / "hardware" / "BREAD_Slice.kicad_pcb"
            text = pcb_file.read_text()
            ox, oy, h = 100.0, 40.0, 100.0
            fp = footprint(
                "Connector:Pad", "P9", (round(ox + x, 4), round(oy + h - 60.0, 4)), 45.0, pads=[pad], crt=None
            )
            pcb_file.write_text(text[: text.rindex(")")] + fp + "\n)\n")
            return repo

        self.assertNotIn("zones.bus_window:P9", self.items(part(7.6)))
        self.assertIn("zones.bus_window:P9", self.items(part(7.3)))
        # an oval pad, 3 x 1.5 turned 90 with the footprint: long along y, so 0.75 wide in x
        oval = '(pad "1" thru_hole oval (at 0 0 90) (size 3 1.5) (drill 0.8) (layers "*.Cu"))'
        g = vb.board_geometry(
            footprint("Connector:Pad", "P8", (110.0, 50.0), 90.0, pads=[oval], crt=None).join(
                ["(kicad_pcb\n" + edge_cuts(100.0, 40.0, 70.0, 100.0, 5.0) + "\n", "\n)\n"]
            )
        )
        (loop,) = next(f for f in g["fps"] if f["ref"] == "P8")["pad_loops"]
        xs, ys = [a[0] for a, _ in loop], [a[1] for a, _ in loop]
        self.assertAlmostEqual(max(xs) - min(xs), 1.5, delta=0.02)
        self.assertAlmostEqual(max(ys) - min(ys), 3.0, delta=0.02)

    def test_a_box_that_reaches_a_zone_is_not_a_finding_when_the_pads_do_not(self):
        # two small pads on a diagonal: their box reaches the bus window (x <= 6.4, y 34.6..65.4) at its corner,
        # neither pad does, so the part is judged by its pads' own outlines (_hits with pad_loops)
        pads = [
            '(pad "1" smd rect (at -2 2 0) (size 1 1) (layers "F.Cu"))',
            '(pad "2" smd rect (at 2 3.7 0) (size 1 1) (layers "F.Cu"))',
        ]
        repo = self.board()
        pcb_file = repo / "hardware" / "BREAD_Slice.kicad_pcb"
        text = pcb_file.read_text()
        # centre at board (8.2, 68.2): pad 1 spans x 5.7..6.7, y 65.7..66.7 (above the window), pad 2 x 9.7..10.7,
        # y 64.0..65.0 (right of it); their box, x 5.7..10.7, y 64.0..66.7, takes in the window's corner
        fp = footprint("Connector:Pad", "P7", (108.2, 71.8), 0.0, pads=pads, crt=None)
        pcb_file.write_text(text[: text.rindex(")")] + fp + "\n)\n")
        g = vb.board_geometry(pcb_file.read_text())
        box = next(f for f in g["fps"] if f["ref"] == "P7")["box"]
        self.assertLess(box[0], 6.4)  # the box reaches into the window ...
        self.assertLess(box[1], 65.4)
        self.assertNotIn("zones.bus_window:P7", self.items(repo))

    def test_a_round_pad_outline_holds_its_circle(self):
        # every edge of the 32-gon is outside the circle: the closest point of each edge to the centre is >= r
        r = 1.03
        pts = vb._pad_outline("circle", r, r)
        edges = list(zip(pts, pts[1:] + pts[:1], strict=True))
        self.assertGreaterEqual(min(vb._seg_dist((0.0, 0.0), a, b) for a, b in edges), r - 1e-9)
        stadium = vb._pad_outline("oval", 2.0, 1.0)  # its round ends too
        edges = list(zip(stadium, stadium[1:] + stadium[:1], strict=True))
        self.assertGreaterEqual(min(vb._seg_dist((1.0, 0.0), a, b) for a, b in edges), 1.0 - 1e-9)

    def test_an_oval_pad_turns_the_right_way(self):
        # an oval 3 x 1.5 at 30 degrees on an unrotated footprint: its long axis runs up-right in the board frame
        oval = '(pad "1" thru_hole oval (at 0 0 30) (size 3 1.5) (drill 0.8) (layers "*.Cu"))'
        g = vb.board_geometry(
            footprint("Connector:Pad", "P6", (110.0, 50.0), 0.0, pads=[oval], crt=None).join(
                ["(kicad_pcb\n" + edge_cuts(100.0, 40.0, 70.0, 100.0, 5.0) + "\n", "\n)\n"]
            )
        )
        (loop,) = next(f for f in g["fps"] if f["ref"] == "P6")["pad_loops"]
        far = max((a for a, _ in loop), key=lambda p: (p[0] - 10.0) ** 2 + (p[1] - 90.0) ** 2)
        # KiCad turns counter-clockwise as seen on the board, y up: the far end of the long axis is at +x, +y
        self.assertGreater(far[0], 10.0)
        self.assertGreater(far[1], 90.0)

    def test_rotated_courtyard_against_a_hole(self):
        square = (-3.0, -3.0, 3.0, 3.0)
        # the diamond's nearest point is 6.9 from the hole at (5, 5); its box is 3.9
        clear = self.board(extra=[("Device:R", "R9", 12.0, 12.0, 45.0, "F", square)])
        self.assertEqual(self.items(clear), [])
        inside = self.board(extra=[("Device:R", "R9", 9.0, 9.0, 45.0, "F", square)])
        self.assertEqual(self.items(inside), ["holes.keepout:R9", "zones.boss_keepout:R9"])

    def test_courtyard_on_both_sides(self):
        # an SMD part on the back, with a courtyard on the front too, reaches the top-side bus window
        small, front = (-0.5, -0.5, 0.5, 0.5), (-1.0, -1.0, 1.0, 1.0)
        repo = self.board(extra=[("Device:R", "R9", 4.0, 45.0, 0.0, "B", small, front)])
        self.assertEqual(self.items(repo), ["zones.bus_window:R9"])

    def test_hole_inside_a_courtyard_on_both_sides(self):
        huge = (-12.0, -12.0, 12.0, 12.0)  # hole at (5, 5) is 7 mm from every edge
        repo = self.board(extra=[("Device:R", "R9", 10.0, 10.0, 0.0, "F", huge, huge)])
        self.assertIn("holes.keepout:R9", self.items(repo))

    def test_outline_bus_and_holes(self):
        repo = self.board()
        pcb_file = repo / "hardware" / "BREAD_Slice.kicad_pcb"
        pcb_file.write_text(
            pcb(
                70.2,
                100.0,
                list(core_parts("slice-S-v0", "nano").values()),
                row=(3.6, 50.43),
                holes=[(5, 5), (5, 95), (65, 5), (65.3, 95)],
                r=4.0,
            )
        )
        self.assertEqual(self.items(repo), ["outline", "corner_r", "bus", "holes"])

    def test_excepted(self):
        led = core_parts("slice-S-v0", "nano")["led"]
        repo = self.board(
            change={"led": (*led[:2], led[2] + 0.3, *led[3:])},
            exceptions=[{"item": "core.led", "reason": "LED moved for the light pipe"}],
        )
        found, _ = self.findings(repo)
        self.assertEqual([(f["item"], f["level"]) for f in found], [("core.led", "excepted")])
        self.assertIn("LED moved for the light pipe", found[0]["msg"])
        problems: list[str] = []
        with contextlib.redirect_stdout(io.StringIO()):
            vb.check_format(repo, problems, enforce=True, table=TABLE)
        self.assertEqual(problems, [])

    def test_exception_covers_a_zone_by_prefix(self):
        repo = self.board(
            extra=[("Connector:Screw_Terminal", "J2", 40.0, 50.0, 0.0, "F")],
            exceptions=[{"item": "zones.front_io", "reason": "terminals on the top edge"}],
        )
        self.assertEqual(self.items(repo, "excepted"), ["zones.front_io:J2"])

    def test_stale_exception(self):
        repo = self.board(exceptions=[{"item": "core.mcu", "reason": "was moved", "retire_by": "never"}])
        found, _ = self.findings(repo)
        self.assertEqual([(f["item"], f["level"]) for f in found], [("exceptions", "finding")])
        self.assertIn("core.mcu", found[0]["msg"])

    def test_warning_exceptions_are_not_format_items(self):
        # the copper weight, JLC side and fabrication warnings own these (tests/test_board_warnings.py)
        exceptions = [
            {"item": "copper", "reason": "2 oz path"},
            {"item": "jlc_side:R1", "reason": "too tall"},
            {"item": "fab.mask", "reason": "white board"},
        ]
        found, _ = self.findings(self.board(exceptions=exceptions))
        self.assertEqual(found, [])

    def test_pattern_null_skips(self):
        found, notes = self.findings(self.board(pattern=None))
        self.assertEqual(found, [])
        self.assertEqual(len(notes), 1)
        self.assertIn("pattern is null", notes[0])

    def test_unknown_pattern_skips(self):
        repo = self.board()
        (repo / "slice.yaml").write_text(yaml.safe_dump({"hardware": {"mounting": {"pattern": "slice-standard-v0"}}}))
        found, notes = self.findings(repo)
        self.assertEqual(found, [])
        self.assertIn("slice-standard-v0", notes[0])

    def test_mcu_without_core_skips_only_the_core(self):
        found, notes = self.findings(self.board(pattern="slice-L-v0", mcu="esp32"))
        self.assertEqual(found, [])
        self.assertEqual(len(notes), 1)
        self.assertIn("no esp32 core", notes[0])

    def test_report_and_enforce(self):
        led = core_parts("slice-S-v0", "nano")["led"]
        repo = self.board(change={"led": (*led[:2], led[2] + 0.3, *led[3:])})
        for enforce, n in ((False, 0), (True, 1)):
            with self.subTest(enforce=enforce):
                problems: list[str] = []
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    vb.check_format(repo, problems, enforce=enforce, table=TABLE)
                self.assertEqual(len(problems), n)
                self.assertIn("core.led", out.getvalue())

    def test_without_pyyaml(self):
        repo = self.board()
        for enforce, n in ((False, 0), (True, 1)):
            with self.subTest(enforce=enforce):
                problems: list[str] = []
                out = io.StringIO()
                with mock.patch.object(vb, "yaml", None), contextlib.redirect_stdout(out):
                    vb.check_format(repo, problems, enforce=enforce)
                self.assertEqual(len(problems), n)
                self.assertIn("PyYAML unavailable", out.getvalue())


class ExitCodes(unittest.TestCase):
    """validate_board.py's exit status: report mode keeps a slice's CI green, enforce fails it."""

    def test_report_vs_enforce(self):
        with tempfile.TemporaryDirectory() as d:
            lib = Path(d, "lib")
            lib.mkdir()
            (lib / "kmlib.fp-lib-table").write_text("(fp_lib_table)\n")
            (lib / "kmlib.sym-lib-table").write_text("(sym_lib_table)\n")
            repo = Path(d, "Slice_TEST")
            (repo / "hardware").mkdir(parents=True)
            (repo / ".gitignore").write_text(".history/\n*.kicad_prl\n")
            (repo / "hardware" / "config.kibot.yaml").write_text("outputs: []\n")
            (repo / "hardware" / "BREAD_Slice.kicad_pro").write_text(
                '{"board": {"design_settings": {"rule_severities": {"footprint_symbol_mismatch": "error"}}}}'
            )
            parts = list(core_parts("slice-S-v0", "nano").values())
            parts.append(("Device:R", "R9", 0.6, 80.0, 0.0, "B"))  # in the bus-edge strip
            (repo / "hardware" / "BREAD_Slice.kicad_pcb").write_text(pcb(70.0, 100.0, parts))
            (repo / "slice.yaml").write_text(
                yaml.safe_dump({"hardware": {"mounting": {"pattern": "slice-S-v0"}, "mcu": {"form_factor": "nano"}}})
            )
            for argv, code in (([], 0), (["--format", "report"], 0), (["--format", "enforce"], 1)):
                with self.subTest(argv=argv):
                    out = io.StringIO()
                    with (
                        mock.patch.object(
                            sys, "argv", ["validate_board.py", str(repo), "--master-lib", str(lib), *argv]
                        ),
                        mock.patch.dict(os.environ, {"KICAD_CLI": "kicad-cli-not-installed"}),
                        # the board's footprints are stand-ins, so leave the stock-library check out
                        mock.patch.object(vb, "find_stock_dir", return_value=None),
                        contextlib.redirect_stdout(out),
                    ):
                        self.assertEqual(vb.main(), code, out.getvalue())
                    self.assertIn("zones.bus_edge_strip:R9", out.getvalue())


if __name__ == "__main__":
    unittest.main()
