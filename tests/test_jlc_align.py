"""Tests for scripts/jlc_align.py. Run: python3 -m unittest discover tests

No network and no answer store: JLC's footprints are built here from our own pads, turned, moved or mirrored by
a known amount, and the check must find that amount or refuse the part."""

import contextlib
import io
import math
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import jlc_align as ja  # noqa: E402  (it puts vendor/ on the path for jlcfootprint)
from jlcfootprint.easyeda_parse import ComponentRecord  # noqa: E402
from jlcfootprint.records import SymbolPin  # noqa: E402

UNIT = 0.254  # EasyEDA's canvas unit, mm

# Our footprints, pads as (number, x, y, w, h) in the footprint's own frame (KiCad's library footprints).
DPAK = [("1", -5.04, -2.28, 2.2, 1.2), ("2", 1.26, 0.0, 6.4, 5.8), ("3", -5.04, 2.28, 2.2, 1.2)]
SOT23 = [("1", -0.9375, -0.95, 1.475, 0.6), ("2", -0.9375, 0.95, 1.475, 0.6), ("3", 0.9375, 0.0, 1.475, 0.6)]
SMA = [("1", -2.0, 0.0, 2.5, 1.8), ("2", 2.0, 0.0, 2.5, 1.8)]
# A USB-C's signal row, as on HRO's TYPE-C-31-M-12: pads named A1...B12, none named 1, all on one line, and the four
# shell pads off it, which are SH on ours and 1...4 on JLC's.
USBC_ROW = [
    (n, x, -4.045, 0.3, 1.0)
    for n, x in (
        ("A5", -1.25),
        ("B8", -1.75),
        ("A6", -0.25),
        ("B7", -0.75),
        ("A7", 0.25),
        ("B6", 0.75),
        ("A8", 1.25),
        ("B5", 1.75),
    )
]
SHELL = [(-4.32, -3.13), (4.32, -3.13), (-4.32, 1.05), (4.32, 1.05)]
USBC = USBC_ROW + [("SH", x, y, 1.0, 1.8) for x, y in SHELL]
USBC_JLC = USBC_ROW + [(str(i), x, y, 1.0, 1.8) for i, (x, y) in enumerate(SHELL, 1)]


def screen_rot(x: float, y: float, deg: float) -> tuple[float, float]:
    """KiCad's rotation in its y-down frame: positive is counter-clockwise on screen (validate_board._rot)."""
    a = math.radians(deg)
    return x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)


def jlc_drawing(pads, angle: float, origin: tuple[float, float], numbers: dict | None = None) -> list[dict]:
    """JLC's drawing of our footprint for a part that needs CPL correction `angle` with its origin at `origin` in our
    frame: JLC puts its drawing's (0, 0) on the CPL point and turns it by the CPL angle, so each JLC pad j lands on
    our pad k where k = origin + R(angle) j. Raw EasyEDA canvas units; numbers renames pads."""
    out = []
    for n, x, y, w, h in pads:
        jx, jy = screen_rot(x - origin[0], y - origin[1], -angle)
        if angle % 180:
            w, h = h, w
        out.append({"number": (numbers or {}).get(n, n), "x": jx / UNIT, "y": jy / UNIT, "w": w / UNIT, "h": h / UNIT})
    return out


def record(lcsc, package, pads, pins) -> ComponentRecord:
    return ComponentRecord(
        lcsc=lcsc,
        status="ok",
        package_name=package,
        pads=pads,
        symbol_pins=[SymbolPin(n, label) for n, label in pins],
    )


def part(pads, functions: dict | None = None, ref="Q1", lcsc="C1", footprint="Package_TO_SOT_SMD:TO-252-2"):
    geom = [ja.Pad(n, x, y, w, h, pin_function=(functions or {}).get(n, "")) for n, x, y, w, h in pads]
    return ja.Part(ref, lcsc, footprint, False, 0.0, geom, None, ja.verdict_key(geom))


def kibot_cpl(
    x: float, y: float, placed: float, bottom: bool, angle: float, off_x: float, off_y: float
) -> tuple[float, float, float]:
    """KiBot 1.9.0's CPL row for one part: fil_rot_footprint.py's apply_rotation_angle and apply_offset_value for a
    rotations_and_offsets rule (not bennymeg mode), with negative_bottom false and mirror_bottom true, then
    out_position.py: centre plus pos_offset, y negated. Millimetres throughout (from_mm is a unit change)."""
    rot = placed
    if bottom:
        rot = 180 - rot  # mirror_bottom
        rot += angle  # negative_bottom false
    else:
        rot += angle
    rot %= 360
    ox, oy, a = off_x, off_y, rot
    if bottom:  # mirror_bottom
        ox, a = -ox, -a
    r = math.radians(a)
    px, py = ox * math.cos(r) - oy * math.sin(r), ox * math.sin(r) + oy * math.cos(r)
    px, py = -px, py
    return x + px, -(y + py), rot


class KiBotOffset(unittest.TestCase):
    def test_the_rule_puts_jlcs_origin_on_the_cpl_point_on_both_sides(self):
        # Where JLC's origin lands on the board: our footprint at (x, y) turned `placed`, its own-frame point o
        # (on the bottom, KiCad stores the footprint mirrored in y). The CPL must name that point.
        x, y = 100.0, 50.0
        for bottom in (False, True):
            for placed in (0.0, 90.0, 180.0, -90.0, 37.0):
                for angle in (0, 90, 180, 270):
                    for o in ((-1.843, 0.0), (0.4, -0.3)):
                        with self.subTest(bottom=bottom, placed=placed, angle=angle, o=o):
                            local = (o[0], -o[1]) if bottom else o
                            dx, dy = screen_rot(*local, placed)
                            rule = ja.kibot_offset(angle, *o)
                            cx, cy, _ = kibot_cpl(x, y, placed, bottom, angle, *rule)
                            self.assertAlmostEqual(cx, x + dx, places=9)
                            self.assertAlmostEqual(cy, -(y + dy), places=9)

    def test_no_origin_no_offset(self):
        for angle in (0, 90, 180, 270):
            dx, dy = ja.kibot_offset(angle, 0.0, 0.0)
            self.assertEqual((abs(dx), abs(dy)), (0.0, 0.0))


class Resolve(unittest.TestCase):
    """The mutation checks: JLC's drawing is our footprint turned, moved or mirrored by a known amount."""

    def row(self, p, rec):
        return ja.resolve_row(p, rec, "2026-12-10")

    def test_an_offset_origin_is_found(self):
        rec = record("C1", "TO-252-2_L6.6-W6.1-P4.57-LS9.9-TL", jlc_drawing(DPAK, 0, (-1.843, 0.0)), [])
        row = self.row(part(DPAK), rec)
        self.assertEqual((row.status, row.angle), ("green", "0"))
        self.assertEqual((row.offset_x_mm, row.offset_y_mm), ("-1.843", "0.000"))
        self.assertEqual(row.residual_mm, "0.000")
        self.assertIsNone(ja.row_problem(row))

    def test_a_turned_pad_set_is_found_at_every_quarter_turn(self):
        for angle in (90, 180, 270):
            with self.subTest(angle=angle):
                rec = record("C1", "SOT-23-3_L2.9-W1.3-P1.90-LS2.4", jlc_drawing(SOT23, angle, (0.1, -0.2)), [])
                row = self.row(part(SOT23, footprint="Package_TO_SOT_SMD:SOT-23"), rec)
                self.assertEqual((row.status, row.angle), ("green", str(angle)))
                self.assertEqual((row.offset_x_mm, row.offset_y_mm), ("0.100", "-0.200"))
                self.assertEqual(row.pin1, "ok")

    def test_the_turned_dpak_of_heat_q1(self):
        # HEAT's C400894: JLC draws the TO-252 with its tab on the left, pin 1 bottom right.
        rec = record("C400894", "TO-252-3_L6.6-W6.1-P4.57-LS9.9-BR-CW", jlc_drawing(DPAK, 180, (-1.782, 0.0)), [])
        row = self.row(part(DPAK), rec)
        self.assertEqual((row.angle, row.offset_x_mm, row.offset_y_mm), ("180", "-1.782", "0.000"))

    def test_a_mirrored_pin_order_is_refused(self):
        # Pins 1 and 2 swapped: the package fits only as a mirror image, which no rotation makes.
        rec = record("C1", "SOT-23-3_L2.9-W1.3-P1.90-LS2.4", jlc_drawing(SOT23, 0, (0, 0), {"1": "2", "2": "1"}), [])
        row = self.row(part(SOT23, footprint="Package_TO_SOT_SMD:SOT-23"), rec)
        self.assertEqual(row.status, "red")
        self.assertEqual(row.angle, "")
        self.assertIsNotNone(ja.row_problem(row))

    def test_a_mirrored_diode_is_turned_by_its_cathode(self):
        # Same pads, but JLC's part has its cathode on pad 2: the band must go to our pad 1 (K), half a turn.
        diode = part(SMA, {"1": "K", "2": "A"}, ref="D3", footprint="Diode_SMD:D_SMA")
        same = record("C85098", "SMA_L4.4-W2.6-LS5.0-RD", jlc_drawing(SMA, 0, (0, 0)), [("1", "K"), ("2", "A")])
        flipped = record("C85098", "SMA_L4.4-W2.6-LS5.0-FD", jlc_drawing(SMA, 0, (0, 0)), [("1", "A"), ("2", "K")])
        self.assertEqual(self.row(diode, same).angle, "0")
        row = self.row(diode, flipped)
        # Yellow: the turn is right, but JLC's pin-1 mark (its pad 1, the anode) sits on our pad 2.
        self.assertEqual((row.status, row.angle), ("yellow", "180"))
        self.assertEqual(row.pin1, "ok, JLC's pin-1 mark is on the other terminal")
        self.assertIsNone(ja.row_problem(row))

    def test_a_diode_whose_schematic_names_no_cathode_is_refused(self):
        # HEAT's D2: a bidirectional TVS symbol (A1, A2) on a unidirectional part.
        tvs = part(SMA, {"1": "A1", "2": "A2"}, ref="D2", footprint="Diode_SMD:D_SMB")
        rec = record("C19077569", "SMB_L4.3-W3.6-LS5.3-RD", jlc_drawing(SMA, 0, (0, 0)), [("1", "K"), ("2", "A")])
        row = self.row(tvs, rec)
        self.assertEqual(row.status, "unknown")
        self.assertIn("contradictory pin functions", ja.row_problem(row) or "")

    def test_a_part_easyeda_does_not_have_is_refused(self):
        row = self.row(part(DPAK), ComponentRecord(lcsc="C1", status="none"))
        self.assertEqual(row.status, "unknown")
        self.assertIn("EasyEDA has no footprint", ja.row_problem(row) or "")

    def test_a_part_with_no_pad_one_is_confirmed_by_its_pad_names(self):
        usbc = part(USBC, ref="J1", footprint="KMLib_Connectors:HRO_TYPE-C-31-M-12")
        row = self.row(usbc, record("C165948", "USB-C", jlc_drawing(USBC_JLC, 0, (0, 0)), []))
        self.assertEqual(row.status, "green")
        self.assertEqual(row.pin1, "ok, no pad 1: 8 pads pair by name, the mirror image does not fit")
        self.assertIsNone(ja.row_problem(row))
        # Turned half a turn by JLC, it is confirmed at 180.
        row = self.row(usbc, record("C165948", "USB-C", jlc_drawing(USBC_JLC, 180, (0, 0)), []))
        self.assertEqual((row.angle, row.pin1[:2]), ("180", "ok"))

    def test_names_on_one_line_do_not_confirm_a_part_with_no_pad_one(self):
        # The signal row alone fits its own mirror image, so the names cannot tell which way round JLC draws it.
        row = self.row(part(USBC_ROW, ref="J1"), record("C1", "USB-C", jlc_drawing(USBC_ROW, 0, (0, 0)), []))
        self.assertEqual(row.pin1, "unknown, no pad 1 and the mirror image fits too")
        self.assertIn("pin 1 or polarity not confirmed", ja.row_problem(row) or "")
        # A DFN-6 sharing only IN and OUT, on its symmetry line, which JLC draws mirrored: its other four pins
        # would land on the wrong pads (the case that brought the mirror check).
        dfn = [
            ("IN", -1.0, 0.0, 0.8, 0.35),
            ("OUT", 1.0, 0.0, 0.8, 0.35),
            ("X1", -1.0, -0.65, 0.8, 0.35),
            ("X2", -1.0, 0.65, 0.8, 0.35),
            ("X3", 1.0, -0.65, 0.8, 0.35),
            ("X4", 1.0, 0.65, 0.8, 0.35),
        ]
        jlc = [({"X1": "P1", "X2": "P2", "X3": "P3", "X4": "P4"}.get(n, n), -x, y, w, h) for n, x, y, w, h in dfn]
        row = self.row(part(dfn, ref="U1"), record("C1", "DFN-6", jlc_drawing(jlc, 0, (0, 0)), []))
        self.assertFalse(row.pin1.startswith("ok"), row.pin1)

    def test_names_on_one_line_do_not_confirm_a_part_with_pad_one(self):
        # A DFN-6 numbered 1 and 2 on its symmetry line, which JLC draws mirrored with other names for the rest.
        pads = [("1", -1.0, 0.0), ("2", 1.0, 0.0), ("X1", -1.0, -0.65), ("X2", -1.0, 0.65), ("X3", 1.0, -0.65)]
        dfn = [(n, x, y, 0.8, 0.35) for n, x, y in [*pads, ("X4", 1.0, 0.65)]]
        jlc = [(n.replace("X", "P"), -x, y, w, h) for n, x, y, w, h in dfn]
        row = self.row(part(dfn, ref="U1"), record("C1", "DFN-6", jlc_drawing(jlc, 0, (0, 0)), []))
        self.assertEqual(row.pin1, "unknown, some pads do not pair by name and the mirror image fits too")
        self.assertIn("pin 1 or polarity not confirmed", ja.row_problem(row) or "")
        # A resonator's three pads lie on one line and all pair by name: its mirror image is the same part.
        line = [("1", -1.2, 0.0, 0.4, 1.9), ("2", 0.0, 0.0, 0.4, 1.9), ("3", 1.2, 0.0, 0.4, 1.9)]
        row = self.row(part(line, ref="Y1"), record("C1", "RES-3", jlc_drawing(line, 0, (0, 0)), []))
        self.assertEqual(row.pin1, "ok")

    def test_pads_paired_by_pin_function_do_not_confirm_a_part_with_no_pad_one(self):
        # JLC names A and K the other way round and its symbol's labels pair them back: the pairs are by function,
        # even where a pair's names agree, so they say nothing about the part's orientation.
        four = [
            ("A", -1.0, 0.0, 0.6, 0.6),
            ("K", 1.0, 0.0, 0.6, 0.6),
            ("G", 0.0, 1.5, 0.6, 0.6),
            ("H", 0.0, -1.5, 0.6, 0.6),
        ]
        functions = {"A": "A", "K": "K", "G": "G", "H": "H"}
        rec = record(
            "C1",
            "X",
            jlc_drawing(four, 0, (0, 0), {"A": "K", "K": "A"}),
            [("K", "A"), ("A", "K"), ("G", "G"), ("H", "H")],
        )
        row = self.row(part(four, functions, ref="U1"), rec)
        self.assertEqual(row.pin1, "unknown")

    def test_pin_one_not_paired_fails(self):
        # A fitted part whose JLC pad 1 paired with nothing: the turn may be right, pin 1 is not confirmed.
        v = ja.Verdict(status="green", method="geometry", rotation=0)
        v.paired_numbers = {"2": "2", "3": "3"}
        self.assertEqual(ja.pin1_verdict(v), "unknown")
        v.paired_numbers = {"1": "3", "3": "1"}
        self.assertEqual(ja.pin1_verdict(v), "ok, JLC pad 1 pairs with our pad 3 by pin function")
        # Pad 1 on our footprint, so its names prove nothing about it.
        self.assertEqual(
            ja.pin1_verdict(v, frozenset({"1", "2", "3"})), "ok, JLC pad 1 pairs with our pad 3 by pin function"
        )
        v.paired_numbers, v.paired_by_name = {"2": "2", "3": "3"}, True
        self.assertEqual(ja.pin1_verdict(v, frozenset({"1", "2", "3"})), "unknown")
        # No pad 1, and pads paired by name: the mirror check in resolve_row then decides.
        v.paired_numbers, v.paired_by_name = {"A": "A", "K": "K"}, True
        self.assertEqual(ja.pin1_verdict(v, frozenset({"A", "K"}))[:2], "ok")
        # The same pairs made by pin function, as when JLC's A and K are swapped back by the labels: not by name.
        v.paired_by_name = False
        self.assertEqual(ja.pin1_verdict(v, frozenset({"A", "K"})), "unknown")
        row = self.row(part(DPAK), record("C1", "TO-252-2", jlc_drawing(DPAK, 0, (0, 0)), []))
        row.pin1 = "unknown"
        self.assertIn("pin 1 or polarity not confirmed", ja.row_problem(row) or "")

    def test_pads_beyond_the_tolerance_fail(self):
        row = self.row(part(DPAK), record("C1", "TO-252-2", jlc_drawing(DPAK, 0, (0, 0)), []))
        self.assertIsNone(ja.row_problem(row))
        row.residual_mm = f"{ja.RESIDUAL_TOLERANCE_MM + 0.001:.3f}"
        self.assertIn("pads miss by", ja.row_problem(row) or "")


# A FET whose drain is one pad on ours (KiCad's TDSON-8-1) and four leads and a tab on JLC's, both numbered 1-4 S S S G.
LEADS = [(str(i + 1), -2.9, -1.905 + 1.27 * i, 0.85, 0.5) for i in range(4)]
FET = [*LEADS, ("5", 1.05, 0.0, 4.55, 4.41)]
FET_JLC = [*LEADS, *((str(8 - i), 3.0, -1.905 + 1.27 * i, 1.0, 0.7) for i in range(4)), ("9", 0.8, 0.0, 4.0, 4.4)]
FET_PINS = {"1": "S", "2": "S", "3": "S", "4": "G", "5": "D"}
FET_LABELS = [("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), *((n, "D") for n in "56789")]
# A dual FET whose drains are three pads each on ours, numbered 5-8, and one pad each on JLC's, numbered 5 and 6.
DUAL_LEADS = [(str(i + 1), -2.67, -1.905 + 1.27 * i, 1.27, 0.61) for i in range(4)]
DUAL = [
    *DUAL_LEADS,
    ("5", 2.795, 1.905, 1.02, 0.61),
    ("6", 0.69, 1.1425, 3.81, 1.625),
    ("6", 2.795, 0.635, 1.02, 0.61),
    ("7", 0.69, -1.1425, 3.81, 1.625),
    ("7", 2.795, -0.635, 1.02, 0.61),
    ("8", 2.795, -1.905, 1.02, 0.61),
]
DUAL_JLC = [*DUAL_LEADS, ("5", 1.045, 1.27, 4.52, 1.9), ("6", 1.045, -1.27, 4.52, 1.9)]
DUAL_PINS = {"1": "S1", "2": "G1", "3": "S2", "4": "G2", "5": "D2", "6": "D2", "7": "D1", "8": "D1"}
DUAL_LABELS = [("1", "S1"), ("2", "G1"), ("3", "S2"), ("4", "G2"), ("5", "D2"), ("6", "D1")]


class MergedPads(unittest.TestCase):
    """Parts whose pads JLC and we draw as another count for one pin."""

    def fet(self, pads=FET, functions=None, nets=None):
        p = part(pads, functions or FET_PINS, footprint="Package_TO_SOT_SMD:TDSON-8-1")
        p.nets = nets or {}
        return p

    def rec(self, pads=FET_JLC, labels=FET_LABELS, angle=0, origin=(0.0, 0.0), package="VSON-8"):
        return record("C1", package, jlc_drawing(pads, angle, origin), labels)

    def row(self, p, rec):
        return ja.resolve_row(p, rec, "2026-12-23")

    def refused(self, p, rec, why):
        row = self.row(p, rec)
        self.assertEqual((row.status, row.angle), ("red", ""), row)
        self.assertIn(why, row.notes)
        self.assertIsNotNone(ja.row_problem(row))

    def test_a_merged_drain_is_found_at_every_quarter_turn(self):
        for angle in (0, 90, 180, 270):
            with self.subTest(angle=angle):
                row = self.row(self.fet(), self.rec(angle=angle, origin=(0.4, -0.3)))
                self.assertEqual((row.status, row.method, row.angle, row.pin1), ("green", "merged", str(angle), "ok"))
                self.assertAlmostEqual(float(row.offset_x_mm), 0.4, delta=0.1)
                self.assertEqual(row.offset_y_mm, "-0.300")
                self.assertIn("D is our 5 and JLC's 5, 6, 7, 8, 9", row.notes)
                self.assertIsNone(ja.row_problem(row))

    def test_a_drain_jlc_merges_is_found_whatever_its_number(self):
        # Pad 6 is D2 on ours and D1 on JLC's: the pin name pairs them, not the number.
        p = part(DUAL, DUAL_PINS)
        for angle in (0, 90, 180, 270):
            with self.subTest(angle=angle):
                row = self.row(p, self.rec(DUAL_JLC, DUAL_LABELS, angle, (-1.1, 0.0)))
                self.assertEqual((row.status, row.angle, row.offset_x_mm), ("green", str(angle), "-1.100"))
                self.assertIn("D1 is our 7, 8 and JLC's 6; D2 is our 5, 6 and JLC's 5", row.notes)
        swapped = [(n, {"D1": "D2", "D2": "D1"}.get(name, name)) for n, name in DUAL_LABELS]
        self.refused(p, self.rec(DUAL_JLC, swapped), "JLC pad 5 misses our D1 copper")

    def test_a_wrong_placement_is_refused(self):
        # The placement is solved, so a part turned, or moved by a pitch, is judged here at the wrong place.
        p, rec = self.fet(), self.rec()
        at, merge = ja.merged_placement(p, rec)
        self.assertEqual(at.rotation_deg, 0)
        merge.judge(at)
        wrong = {f"turned {a}": ja.replace(at, rotation_deg=a) for a in (90, 180, 270)}
        for dx, dy in ((1.27, 0), (-1.27, 0), (0, 1.27), (0, -1.27)):
            wrong[f"moved {dx}, {dy}"] = ja.replace(at, offset_x=at.offset_x + dx, offset_y=at.offset_y + dy)
        for name, placement in wrong.items():
            with self.subTest(name), self.assertRaises(ja.Refused):
                merge.judge(placement)

    def test_a_mirrored_drawing_is_refused(self):
        for flip in ((-1, 1), (1, -1)):
            pads = [(n, x * flip[0], y * flip[1], w, h) for n, x, y, w, h in FET_JLC]
            with self.subTest(flip=flip):
                self.refused(self.fet(), self.rec(pads), "with merged pads: the pads fit only as a mirror image")

    def test_leads_a_pitch_off_the_drain_are_refused(self):
        for step in (1.27, -1.27):
            pads = [(n, x, y + (step if n in "1234" else 0), w, h) for n, x, y, w, h in FET_JLC]
            with self.subTest(step=step):
                self.refused(self.fet(), self.rec(pads), "with merged pads: JLC pad 4 misses our pad 4")

    def test_leads_at_the_drains_end_are_refused(self):
        # JLC's pads 1 to 4 where the drain's leads are: the part would sit half a turn round.
        pads = [(n, -x if n in "1234" else x, -y if n in "1234" else y, w, h) for n, x, y, w, h in FET_JLC]
        self.refused(self.fet(), self.rec(pads), "with merged pads: JLC pad 4 misses our pad 4")

    def test_gate_and_source_swapped_are_refused(self):
        swapped = {"1": "G", "2": "S", "3": "S", "4": "S", "5": "D"}
        self.refused(self.fet(functions=swapped), self.rec(), "G is pad 1 on ours and 4 on JLC's")
        labels = [("1", "G"), ("2", "S"), ("3", "S"), ("4", "S"), *FET_LABELS[4:]]
        self.refused(self.fet(), self.rec(labels=labels), "G is pad 4 on ours and 1 on JLC's")
        # The right numbers and names, with JLC's gate pad drawn in pad 1's place.
        pads = [({"1": "4", "4": "1"}.get(n, n), x, y, w, h) for n, x, y, w, h in FET_JLC]
        self.refused(self.fet(), self.rec(pads), "with merged pads: JLC pad 4 misses our pad 4")

    def test_two_leads_of_one_pin_swapped_are_refused(self):
        # Pads 1 and 2 are both the source, so only their numbers tell that JLC's pad 1 is not on ours.
        pads = [({"1": "2", "2": "1"}.get(n, n), x, y, w, h) for n, x, y, w, h in FET_JLC]
        self.refused(self.fet(), self.rec(pads), "JLC pad 1 misses our pad 1")

    def test_a_jlc_pad_off_the_merged_copper_is_refused(self):
        far = [(n, x, y + (4 if n == "5" else -4 if n == "8" else 0), w, h) for n, x, y, w, h in FET_JLC]
        self.refused(self.fet(), self.rec(far), "misses our D copper")

    def test_a_pad_of_ours_with_no_jlc_pad_is_refused(self):
        pads = [*FET, ("5", 1.05, 4.0, 0.5, 0.5), ("5", 1.05, -4.0, 0.5, 0.5)]
        self.refused(self.fet(pads), self.rec(), "our pad 5 (D) has no JLC pad on it")

    def test_a_merged_pad_does_not_swallow_another_pin(self):
        # JLC's tab over our source leads, then our drain pad over the gate's: both still land on their own copper.
        wide = [*FET_JLC[:8], ("9", 1.05, 0.0, 7.3, 4.4)]
        self.refused(self.fet(), self.rec(wide), "JLC pad 9 (D) touches our S copper")
        ours = [*LEADS, ("5", 1.05, 0.0, 4.55, 4.41), ("5", 1.05, 1.905, 8.2, 0.3)]
        self.refused(self.fet(ours), self.rec(), "JLC pad 4 (G) touches our D copper")

    def test_unnumbered_copper_is_part_of_the_pin_it_touches_and_no_other(self):
        on_drain = [*FET, ("", 3.3, 0.635, 0.6, 0.5)]
        self.assertEqual(self.row(self.fet(on_drain), self.rec()).status, "green")
        self.refused(self.fet([*FET, ("", -2.0, 0.0, 2.0, 4.0)]), self.rec(), "unnumbered copper joins D and G and S")
        beside = [*FET, ("", 1.05, 2.6, 0.5, 0.3)]
        self.assertEqual(self.row(self.fet(beside), self.rec()).status, "green")
        tall = [*FET_JLC[:8], ("9", 0.8, 0.0, 4.0, 5.4)]
        self.refused(self.fet(beside), self.rec(tall), "touches our unnumbered copper")

    def test_pads_of_one_name_on_two_nets_are_refused(self):
        nets = {"1": {"GND"}, "2": {"GND"}, "3": {"GND"}, "4": {"GATE"}, "5": {"VM"}}
        self.assertEqual(self.row(self.fet(nets=nets), self.rec()).status, "green")
        self.refused(self.fet(nets={**nets, "2": {"VM"}}), self.rec(), "our S pads are on different nets")

    def test_pin_names_decide_or_the_part_is_refused(self):
        self.refused(self.fet(functions={"1": "S", "4": "G", "5": "D"}), self.rec(), "our pad 2 has no pin name")
        self.refused(self.fet(), self.rec(labels=FET_LABELS[:-1]), "JLC's symbol does not name pad 9")
        labels = [*FET_LABELS[:-1], ("9", "EP")]
        self.refused(self.fet(), self.rec(labels=labels), "pin names differ")
        # Pad 1 in a merged pin is not one pad on one pad, so nothing shows where pin 1 lands.
        one = [("1", -2.9, -0.635, 0.85, 3.04), *FET[3:]]
        self.refused(self.fet(one), self.rec(), "pad 1 and another pad must each be one pad")

    def test_a_merged_part_that_fits_its_mirror_image_is_refused(self):
        # Pads 1 and 2 on the symmetry line, and a pin of two pads astride it that JLC numbers 3 and 4.
        ours = [("1", 0.0, -2.0, 0.8, 0.8), ("2", 0.0, 2.0, 0.8, 0.8), ("3", -2.0, 0.0, 0.8, 0.8)]
        ours.append(("3", 2.0, 0.0, 0.8, 0.8))
        jlc = [*ours[:3], ("4", 2.0, 0.0, 0.8, 0.8)]
        labels = [("1", "A"), ("2", "B"), ("3", "C"), ("4", "C")]
        p = part(ours, {"1": "A", "2": "B", "3": "C"})
        rec = self.rec(jlc, labels)
        ja.merged_placement(p, rec)
        with self.assertRaisesRegex(ja.Refused, "the mirror image fits too"):
            ja.merged_row(p, rec, ja.Row("C1", "x", "x"), None)

    def test_a_package_name_that_puts_pin_1_elsewhere_is_yellow(self):
        fits = self.row(self.fet(), self.rec(angle=270, package="VSON-8_L6.0-W5.0-P1.27-BL"))
        self.assertEqual((fits.status, fits.angle), ("green", "270"))
        row = self.row(self.fet(), self.rec(angle=270, package="VSON-8_L6.0-W5.0-P1.27-BR"))
        self.assertEqual((row.status, row.angle), ("yellow", "270"))
        self.assertIn("JLC's package name says 180°, its drawing 270°", row.notes)

    def test_a_jlc_polygon_pad_is_read_by_its_outline(self):
        # As on C126988: the pad's own x, y (0, 10 mil up) is not the middle of its outline (0 to 40 by 0 to 80).
        line = '["PAD","e1",0,"",1,"5",0,10,0,null,["POLY",[0,0,"L",40,0,40,80,0,80,0,0]],[],0,0,0,1,0]'
        rec = record("C1", "X", ja.parse_pro_pads([line])[0], [("5", "D")])
        rec.footprint_shapes = ['["CANVAS",0,0]', line]
        ja.add_outlines(rec)
        box = ja.jlc_copper(rec)[0].box
        self.assertEqual([round(v, 3) for v in box[1:5]], [0.508, -1.016, 1.016, 2.032])
        flipped = ja.jlc_copper(ja.mirrored(rec))[0].box
        self.assertEqual([round(v, 3) for v in flipped[1:5]], [-0.508, -1.016, 1.016, 2.032])


SCH_LIB = """\t(lib_symbols
\t\t(symbol "Device:D" (symbol "D_1_1"
\t\t\t(pin passive line (at 0 0 0) (length 1) (name "K") (number "1"))
\t\t\t(pin passive line (at 0 0 0) (length 1) (name "A") (number "2"))))
\t\t(symbol "Device:Q" (symbol "Q_1_1"
\t\t\t(pin input line (at 0 0 0) (length 1) (name "G") (number "1"))
\t\t\t(pin passive line (at 0 0 0) (length 1) (name "D") (number "2"))
\t\t\t(pin passive line (at 0 0 0) (length 1) (name "S") (number "3"))))
\t\t(symbol "Device:FET8" (symbol "FET8_1_1"
\t\t\t(pin passive line (at 0 0 0) (length 1) (name "S") (number "1"))
\t\t\t(pin passive line (at 0 0 0) (length 1) (name "S") (number "2"))
\t\t\t(pin passive line (at 0 0 0) (length 1) (name "S") (number "3"))
\t\t\t(pin passive line (at 0 0 0) (length 1) (name "G") (number "4"))
\t\t\t(pin passive line (at 0 0 0) (length 1) (name "D") (number "5"))))
\t)
"""


def sch_symbol(ref: str, lib: str, lcsc: str) -> str:
    return (
        f'\t(symbol (lib_id "{lib}") (at 0 0 0) (unit 1) (in_bom yes) (on_board yes) (dnp no)\n'
        f'\t\t(property "Reference" "{ref}" (at 0 0 0))\n\t\t(property "MPN" "x" (at 0 0 0))\n'
        f'\t\t(property "LCSC" "{lcsc}" (at 0 0 0))\n'
        f'\t\t(instances (project "b" (path "/1" (reference "{ref}") (unit 1))))\n\t)\n'
    )


def pcb_footprint(ref: str, lib: str, lcsc: str, pads, bottom: bool = False) -> str:
    side = "B" if bottom else "F"
    pad_s = "".join(
        f'\t\t(pad "{n}" smd roundrect (at {x} {-y if bottom else y}) (size {w} {h}) '
        f'(layers "{side}.Cu" "{side}.Paste" "{side}.Mask"))\n'
        for n, x, y, w, h in pads
    )
    return (
        f'\t(footprint "{lib}" (layer "{side}.Cu") (at 10 10)\n'
        f'\t\t(property "Reference" "{ref}" (at 0 0 0))\n\t\t(property "LCSC" "{lcsc}" (at 0 0 0))\n'
        f"\t\t(attr smd)\n{pad_s}\t)\n"
    )


class Check(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "Slice_TEST"
        self.hw = self.repo / "hardware"
        self.hw.mkdir(parents=True)
        self.write([("Q1", "Device:Q", "C99124", "Package_TO_SOT_SMD:TO-252-2", DPAK, False)])

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, parts):
        sch = "".join(sch_symbol(ref, lib, lcsc) for ref, lib, lcsc, *_ in parts)
        pcb = "".join(pcb_footprint(ref, fp, lcsc, pads, bottom) for ref, _, lcsc, fp, pads, bottom in parts)
        (self.hw / "b.kicad_sch").write_text(f"(kicad_sch (version 20260306)\n{SCH_LIB}{sch})\n")
        (self.hw / "b.kicad_pcb").write_text(f"(kicad_pcb (version 20260206)\n{pcb})\n")
        (self.hw / "config.kibot.yaml").write_text(
            "kibot:\n  version: 1\nfilters:\n  - name: jlc_parts\n    type: generic\n"
            "  - name: jlc_rotations\n    type: rot_footprint\noutputs: []\n"
        )

    def table(self, angle_origin=(0, (-1.843, 0.0))) -> dict:
        parts, problems = ja.board_parts(self.repo)
        self.assertEqual(problems, [])
        angle, origin = angle_origin
        rows = {}
        for p in parts:
            rec = record(p.lcsc, "TO-252-2", jlc_drawing(DPAK, angle, origin), [("1", "G"), ("2", "D"), ("3", "S")])
            row = ja.resolve_row(p, rec, "2026-12-10")
            rows[row.key] = row
        return rows

    def test_pad_functions_come_from_the_schematic(self):
        parts, _ = ja.board_parts(self.repo)
        self.assertEqual([q.pin_function for q in parts[0].pads], ["G", "D", "S"])

    def test_pin_names_ignore_another_projects_instances(self):
        # A diode copied in from another project, where it was Q1, must not rename our Q1's pins.
        root = "66043bca-a260-4915-9fce-8a51d324c687"

        def placed(ref: str, lib: str, path: str) -> str:
            return (
                f'\t(symbol (lib_id "{lib}") (at 0 0 0) (unit 1) (in_bom yes) (on_board yes) (dnp no)\n'
                f'\t\t(property "Reference" "{ref}" (at 0 0 0))\n\t\t(property "MPN" "x" (at 0 0 0))\n'
                f'\t\t(property "LCSC" "C99124" (at 0 0 0))\n'
                f'\t\t(instances (project "p" (path "{path}" (reference "Q1") (unit 1))))\n\t)\n'
            )

        (self.hw / "b.kicad_pro").write_text("{}\n")
        (self.hw / "b.kicad_sch").write_text(
            f'(kicad_sch (version 20260306)\n\t(uuid "{root}")\n{SCH_LIB}'
            + placed("Q1", "Device:Q", f"/{root}")
            + placed("D7", "Device:D", "/f365b6a7-e6ac-433f-bafa-d173330fa0b6")
            + ")\n"
        )
        self.assertEqual(ja.symbol_pin_names(self.hw), {"Q1": {"1": "G", "2": "D", "3": "S"}})

    def custom_fet(self, angle: float = 0, bottom: bool = False, outline=None, nets=None) -> ja.Part:
        """A board with FET, its drain a custom pad: an anchor and a polygon that make FET's pad 5 together, and paste
        and mask pads with no number, as KiCad's NexFET and LFPAK56 footprints have. A pad's angle on a board is the
        footprint's plus its own; the drain's own is a quarter turn."""
        side, flip = ("B", -1) if bottom else ("F", 1)
        nets = nets or {"1": "GND", "2": "GND", "3": "GND", "4": "GATE", "5": "VM"}
        # Pad 5 is 4.55 by 4.41 at (1.05, 0), one corner cut. Its own +x is our -y and its +y our +x, as KiCad turns
        # counter-clockwise. A flipped footprint stores its pads' y, their own angle and their polygons' y negated.
        outline = outline or [(-2.205, 0.0), (2.205, 0.0), (2.205, 2.975), (-2.205, 3.275)]
        points = " ".join(f"(xy {px} {py * flip})" for px, py in outline)
        pads = "".join(
            f'(pad "{n}" smd rect (at {x} {y * flip} {angle}) (size {w} {h}) (layers "{side}.Cu") (net "{nets[n]}"))\n'
            for n, x, y, w, h in LEADS
        )
        pads += (
            f'(pad "" smd rect (at -2.9 0 {angle}) (size 0.5 4) (layers "{side}.Paste"))\n'
            f'(pad "5" smd custom (at 0.05 0 {angle + 90 * flip}) (size 4.41 2.55) (layers "{side}.Cu" "{side}.Mask")\n'
            f'(net "{nets["5"]}") (options (clearance outline) (anchor rect))\n'
            f"(primitives (gr_poly (pts {points}) (width 0) (fill yes))))\n"
        )
        (self.hw / "b.kicad_sch").write_text(
            f"(kicad_sch (version 20260306)\n{SCH_LIB}{sch_symbol('Q1', 'Device:FET8', 'C1')})\n"
        )
        (self.hw / "b.kicad_pcb").write_text(
            f'(kicad_pcb (version 20260206)\n(footprint "X:FET" (layer "{side}.Cu") (at 10 10 {angle})\n'
            f'(property "Reference" "Q1" (at 0 0 0))\n(attr smd)\n{pads}))\n'
        )
        parts, problems = ja.board_parts(self.repo)
        self.assertEqual(problems, [])
        return parts[0]

    def test_a_custom_pad_is_judged_by_its_outline(self):
        rec = record("C1", "VSON-8", jlc_drawing(FET_JLC, 270, (0.0, 0.0)), FET_LABELS)
        keys = set()
        for bottom in (False, True):
            for angle in (0, 90, -90, 180):
                with self.subTest(bottom=bottom, angle=angle):
                    p = self.custom_fet(angle, bottom)
                    box = ja.outline_box([c for c in ja.our_copper(p)[0] if c.number == "5"])
                    self.assertEqual([round(v, 3) for v in box[1:5]], [1.05, 0.0, 4.55, 4.41])
                    row = ja.resolve_row(p, rec, "2026-12-23")
                    self.assertEqual((row.status, row.method, row.angle), ("green", "merged", "270"), row)
                    keys.add(p.key)
        self.assertEqual(len(keys), 1)
        # The same anchor with its polygon on the far side covers the leads: another hash, and refused.
        over = self.custom_fet(outline=[(-2.205, 0.0), (2.205, 0.0), (2.205, -3.275), (-2.205, -3.275)])
        self.assertNotIn(over.key, keys)
        self.assertEqual(ja.resolve_row(over, rec, "2026-12-23").status, "red")
        # A shape that cannot be read is refused, not taken for its anchor.
        text = (self.hw / "b.kicad_pcb").read_text()
        (self.hw / "b.kicad_pcb").write_text(text.replace("(gr_poly (pts", "(gr_curve (pts"))
        row = ja.resolve_row(ja.board_parts(self.repo)[0][0], rec, "2026-12-23")
        self.assertIn("our custom pad 5 has an outline that cannot be read", row.notes)

    def test_the_resolvers_fit_on_an_unchecked_custom_pad_is_judged(self):
        # KiCad's NexFET footprint with JLC's leads a pitch off its drain: the resolver pairs pad 5 with a drain
        # lead, does not check the custom pad, and finds a placement 0.45 mm RMS off. (CSD19537Q3, C478469.)
        rows = [-0.975, -0.325, 0.325, 0.975]
        leads = [(str(i + 1), -1.44, y, 0.63, 0.5) for i, y in enumerate(rows)]
        p = part([*leads, ("5", 0.385, 0.0, 1.9, 2.45)], FET_PINS)
        p.pads[-1] = p.pads[-1]._replace(shape="custom")
        p.outlines = {("5", 0.385, 0.0): [[(-0.565, -1.225), (1.755, -1.225), (1.755, 1.225), (-0.565, 1.225)]]}
        drain = [*((str(8 - i), 1.46, y, 0.6, 0.4) for i, y in enumerate(rows)), ("9", 0.31, 0.0, 2.0, 2.45)]
        rec = record("C1", "DFN-8", jlc_drawing([*leads, *drain], 270, (0, 0)), FET_LABELS)
        self.assertEqual(ja.resolve_row(p, rec, "2026-12-23").method, "merged")
        off = [(n, x, y + 0.65, w, h) for n, x, y, w, h in leads]
        rec = record("C1", "DFN-8", jlc_drawing([*off, *drain], 270, (0, 0)), FET_LABELS)
        v = ja.resolve_record(p.pads, "X", rec)
        self.assertEqual((v.status, v.residual_mm < ja.RESIDUAL_TOLERANCE_MM), ("green", True))
        row = ja.resolve_row(p, rec, "2026-12-23")
        self.assertEqual((row.status, row.angle, row.residual_mm, row.pin1), ("red", "", "", "unknown"))
        self.assertIn("JLC pad", ja.row_problem(row) or "")
        # Where the names do not pair, nothing can judge the custom pad, so the resolver's fit does not stand.
        for name in ("EP", "DRAIN"):
            labels = [*FET_LABELS[:-1], ("9", name)]
            rec = record("C1", "DFN-8", jlc_drawing([*off, *drain], 270, (0, 0)), labels)
            self.assertEqual(ja.resolve_row(p, rec, "2026-12-23").status, "red", name)

    def test_a_merged_pin_the_resolver_fits_keeps_its_row(self):
        # KiCad's SOT-223 numbers the tab 2 like the middle lead; JLC numbers it 4. Both are the drain.
        ours = [("1", -3.15, -2.3, 2.0, 1.5), ("2", -3.15, 0.0, 2.0, 1.5), ("3", -3.15, 2.3, 2.0, 1.5)]
        tab = (3.15, 0.0, 2.0, 3.8)
        p = part([*ours, ("2", *tab)], {"1": "G", "2": "D", "3": "S"})
        labels = [("1", "G"), ("2", "D"), ("3", "S"), ("4", "D")]
        rec = record("C1", "SOT-223-4", jlc_drawing([*ours, ("4", *tab)], 180, (0, 0)), labels)
        row = ja.resolve_row(p, rec, "2026-12-23")
        self.assertEqual((row.status, row.method, row.angle, row.residual_mm), ("green", "geometry", "180", "0.000"))

    def test_check_refuses_a_merged_row_on_a_board_that_splits_the_pins_net(self):
        rec = record("C1", "VSON-8", jlc_drawing(FET_JLC, 0, (0.0, 0.0)), FET_LABELS)
        row = ja.resolve_row(self.custom_fet(), rec, "2026-12-23")
        self.assertEqual(ja.check(self.repo, {row.key: row})[1], [])
        self.custom_fet(nets={"1": "GND", "2": "VM", "3": "GND", "4": "GATE", "5": "VM"})
        _, problems, rules = ja.check(self.repo, {row.key: row})
        self.assertEqual(len(problems), 1)
        self.assertIn("our S pads are on different nets", problems[0])
        self.assertEqual(rules, {})

    def test_a_part_with_no_row_fails_and_names_the_command(self):
        lines, problems, rules = ja.check(self.repo, {})
        self.assertEqual(rules, {})
        self.assertEqual(len(problems), 1)
        self.assertIn("not checked against JLC's footprint", problems[0])
        self.assertIn("just jlc-fetch <path to Slice_TEST> C99124", problems[0])
        self.assertTrue(lines[0]["result"].startswith("FAIL"))

    def test_a_changed_footprint_fails(self):
        table = self.table()
        moved = [(n, x + 0.5 if n == "2" else x, y, w, h) for n, x, y, w, h in DPAK]
        self.write([("Q1", "Device:Q", "C99124", "Package_TO_SOT_SMD:TO-252-2", moved, False)])
        _, problems, _ = ja.check(self.repo, table)
        self.assertEqual(len(problems), 1)
        self.assertIn("footprint changed since it was checked", problems[0])

    def test_an_aligned_board_passes_and_gives_one_rule_per_part_number(self):
        self.write(
            [
                ("Q1", "Device:Q", "C99124", "Package_TO_SOT_SMD:TO-252-2", DPAK, False),
                ("Q2", "Device:Q", "C99124", "Package_TO_SOT_SMD:TO-252-2", DPAK, True),
            ]
        )
        table = self.table()
        self.assertEqual(len(table), 1)  # a bottom part reads as if on top: one row for both
        lines, problems, rules = ja.check(self.repo, table)
        self.assertEqual(problems, [])
        self.assertEqual([line["result"] for line in lines], ["ok", "ok"])
        self.assertEqual([line["side"] for line in lines], ["top", "bottom"])
        self.assertEqual(list(rules), ["C99124"])

        config = ja.kibot_config(rules, self.hw / "config.kibot.yaml")
        doc = yaml.safe_load(config)
        self.assertEqual(doc["import"][0]["filters"], ["jlc_parts"])
        rot = doc["filters"][0]
        self.assertEqual(
            (rot["name"], rot["type"], rot["negative_bottom"], rot["mirror_bottom"]),
            ("jlc_rotations", "rot_footprint", False, True),
        )
        rule = rot["rotations_and_offsets"][0]
        self.assertEqual((rule["field"], rule["regex"], rule["angle"]), ("_field_lcsc_part", "^C99124$", 0))
        self.assertEqual((rule["offset_x"], rule["offset_y"]), (1.843, 0.0))

    def test_one_part_number_needing_two_corrections_fails(self):
        self.write(
            [
                ("Q1", "Device:Q", "C99124", "Package_TO_SOT_SMD:TO-252-2", DPAK, False),
                ("Q2", "Device:Q", "C99124", "Package_TO_SOT_SMD:TO-252-2_Other", DPAK, False),
            ]
        )
        table = self.table()
        other = next(r for r in table.values() if r.footprint.endswith("_Other"))
        other.angle = "90"
        _, problems, _ = ja.check(self.repo, table)
        self.assertEqual(len(problems), 1)
        self.assertIn("KiBot's rule is per C-number", problems[0])

    def test_a_refused_row_fails_with_its_reason(self):
        table = self.table()
        for row in table.values():
            row.status, row.angle, row.notes = "red", "", "pin order is mirrored"
        _, problems, _ = ja.check(self.repo, table)
        self.assertIn("red: pin order is mirrored", problems[0])

    def test_report_and_cli(self):
        table_path = Path(self.tmp.name) / "t.csv"
        ja.write_table(table_path, self.table())
        self.assertEqual(ja.read_table(table_path), self.table())
        report, kibot = Path(self.tmp.name) / "r.csv", Path(self.tmp.name) / "k.yaml"
        argv = ["check", str(self.repo), "--table", str(table_path), "--report", str(report), "--kibot", str(kibot)]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ja.main(argv), 0)
        self.assertIn("1 JLC parts, 1 C-numbers, 1 with a correction", out.getvalue())
        self.assertEqual(report.read_text().splitlines()[0], ",".join(ja.REPORT_COLUMNS))
        self.assertIn("^C99124$", kibot.read_text())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ja.main(["check", str(self.repo), "--table", str(Path(self.tmp.name) / "none.csv")]), 1)


PAD = {
    "smd": 'smd roundrect (at {x} 0) (size 1 1) (layers "F.Cu" "F.Paste" "F.Mask")',
    "smd_no_paste": 'smd roundrect (at {x} 0) (size 1 1) (layers "F.Cu")',
    "tht": 'thru_hole circle (at {x} 0) (size 2 2) (drill 1) (layers "*.Cu" "*.Mask")',
    "npth": 'np_thru_hole circle (at {x} 0) (size 5 5) (drill 5) (layers "*.Cu" "*.Mask")',
}


def hand_part(ref, lib, attr, pad, fields, n_pads=2):
    """A schematic symbol and its footprint: attr is the footprint's attributes, pad the kind of its pads."""
    props = "".join(f'\t\t(property "{k}" "{v}" (at 0 0 0))\n' for k, v in {"Reference": ref, **fields}.items())
    sym = (
        f'\t(symbol (lib_id "Device:R") (at 0 0 0) (unit 1) (in_bom yes) (on_board yes) (dnp no)\n{props}'
        f'\t\t(instances (project "b" (path "/1" (reference "{ref}") (unit 1))))\n\t)\n'
    )
    pads = "".join(f'\t\t(pad "{i + 1}" {PAD[pad].format(x=2 * i)})\n' for i in range(n_pads))
    attr_s = f"\t\t(attr {attr})\n" if attr else ""
    ref_s = f'\t\t(property "Reference" "{ref}" (at 0 0 0))\n'
    fp = f'\t(footprint "{lib}" (layer "F.Cu") (at 0 0)\n{ref_s}{attr_s}{pads}\t)\n'
    return sym, fp


class HandList(unittest.TestCase):
    """The hand-assembly list: fitted parts JLC does not place, by the pre-fab check's rule for what is a part."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "Slice_TEST"
        self.hw = self.repo / "hardware"
        self.hw.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def board(self, *parts):
        syms = "".join(s for s, _ in parts)
        fps = "".join(fp for _, fp in parts)
        (self.hw / "b.kicad_sch").write_text(f"(kicad_sch (version 20260306)\n{syms})\n")
        (self.hw / "b.kicad_pcb").write_text(f"(kicad_pcb (version 20260206)\n{fps})\n")

    def refs(self) -> list[str]:
        return [r for row in ja.hand_list(self.repo) for r in row[0].split()]

    def test_a_net_tie_is_not_on_the_list(self):
        # KiCad's NetTie-2_SMD_Pad2.0mm: no type attribute, two SMD pads with no paste, in the BOM, no LCSC.
        self.board(
            hand_part("NT1", "NetTie:NetTie-2_SMD_Pad2.0mm", "exclude_from_pos_files", "smd_no_paste", {}),
            hand_part("J1", "Connector:PinHeader_1x02", "through_hole", "tht", {"MPN": "x", "LCSC": "hand"}),
        )
        self.assertEqual(self.refs(), ["J1"])

    def test_a_solder_jumper_is_not_on_the_list(self):
        self.board(
            hand_part("JP1", "Jumper:SolderJumper-2", "smd allow_soldermask_bridges", "smd", {}),
            hand_part("J1", "Connector:PinHeader_1x02", "through_hole", "tht", {"MPN": "x", "LCSC": "hand"}),
        )
        self.assertEqual(self.refs(), ["J1"])

    def test_an_npth_hole_is_not_on_the_list(self):
        self.board(
            hand_part("H1", "MountingHole:MountingHole_5mm", "through_hole", "npth", {}, n_pads=1),
            hand_part("J1", "Connector:PinHeader_1x02", "through_hole", "tht", {"MPN": "x", "LCSC": "hand"}),
        )
        self.assertEqual(self.refs(), ["J1"])

    def test_a_tht_part_is_on_the_list_with_its_fields(self):
        fields = {"Value": "Conn_01x02", "MPN": "PREC002SAAN-RC", "LCSC": "hand", "Description": "2-pin header"}
        self.board(
            hand_part("J2", "Connector:PinHeader_1x02", "through_hole", "tht", fields),
            hand_part("J1", "Connector:PinHeader_1x02", "through_hole", "tht", fields),
            hand_part("A1", "Module:Nano", "through_hole", "tht", {"Value": "Nano", "MPN": "A000005"}),
            hand_part("R1", "Resistor_SMD:R_0805", "smd", "smd", {"Value": "1k", "MPN": "x", "LCSC": "C17513"}),
        )
        self.assertEqual(
            ja.hand_list(self.repo),
            [
                ["A1", "Nano", "Nano", "A000005", ""],
                ["J1 J2", "Conn_01x02", "PinHeader_1x02", "PREC002SAAN-RC", "2-pin header"],
            ],
        )

    def test_a_part_only_in_the_schematic_is_on_the_list(self):
        """A housing or a jumper cap: in the BOM with no footprint, so the board's footprints never list it."""

        def sch_only(ref: str, fields: dict, flags: str = "(in_bom yes) (on_board no) (dnp no)") -> tuple[str, str]:
            sym, _ = hand_part(ref, "x:x", "", "tht", fields)
            return sym.replace("(in_bom yes) (on_board yes) (dnp no)", flags), ""

        housing = {"Value": "Housing 1x02", "MPN": "50-57-9402", "Description": "crimp housing", "Footprint": ""}
        self.board(
            hand_part("J1", "Connector:PinHeader_1x02", "through_hole", "tht", {"Value": "Conn_01x02", "LCSC": "hand"}),
            sch_only("J1H", housing),
            sch_only("JP1C", {"Value": "Cap", "MPN": "x"}, "(in_bom yes) (on_board yes) (dnp no)"),  # no footprint
            sch_only("X1", {"Value": "not fitted"}, "(in_bom yes) (on_board no) (dnp yes)"),
            sch_only("X2", {"Value": "not bought"}, "(in_bom no) (on_board no) (dnp no)"),
            sch_only("#PWR01", {"Value": "GND"}),
        )
        self.assertEqual(
            ja.hand_list(self.repo),
            [
                ["J1", "Conn_01x02", "PinHeader_1x02", "", ""],
                ["J1H", "Housing 1x02", "", "50-57-9402", "crimp housing"],
                ["JP1C", "Cap", "", "x", ""],
            ],
        )

    def test_an_unplaced_part_is_not_schematic_only(self):
        """A symbol with a footprint that is not on the board yet, or under another reference, is a layout behind
        its schematic, not a part with no footprint: it stays off the list rather than being bought twice."""
        sym, _ = hand_part("R9", "x:x", "", "tht", {"Value": "1k", "MPN": "x", "LCSC": "hand"})
        sym = sym.replace(
            '(property "Reference" "R9" (at 0 0 0))',
            '(property "Reference" "R9" (at 0 0 0))\n\t\t(property "Footprint" "Resistor_SMD:R_0805" (at 0 0 0))',
        )
        self.board(
            hand_part("J1", "Connector:PinHeader_1x02", "through_hole", "tht", {"Value": "Conn_01x02", "LCSC": "hand"}),
            (sym, ""),
        )
        self.assertEqual(self.refs(), ["J1"])

    def test_a_schematic_only_part_keeps_its_footprint_field_and_jlcs_rule(self):
        def sch_only(ref: str, fields: dict) -> tuple[str, str]:
            sym, _ = hand_part(ref, "x:x", "", "tht", fields)
            return sym.replace("(on_board yes)", "(on_board no)"), ""

        self.board(
            sch_only("J1H", {"Value": "Housing", "MPN": "50-57-9402", "Footprint": "Connector_Molex:Housing_1x02"}),
            sch_only("U9", {"Value": "Buffer", "MPN": "x", "LCSC": "C7171"}),
        )
        self.assertEqual(ja.hand_list(self.repo), [["J1H", "Housing", "Housing_1x02", "50-57-9402", ""]])

    def test_cli_writes_the_list_beside_a_failing_check(self):
        self.board(
            hand_part("NT1", "NetTie:NetTie-2_SMD_Pad2.0mm", "exclude_from_pos_files", "smd_no_paste", {}),
            hand_part("J1", "Connector:PinHeader_1x02", "through_hole", "tht", {"Value": "a,b", "LCSC": "hand"}),
            hand_part("R1", "Resistor_SMD:R_0805", "smd", "smd", {"MPN": "x", "LCSC": "C17513"}),
        )
        hand = Path(self.tmp.name) / "Slice_TEST_hand_assembly.csv"
        argv = ["check", str(self.repo), "--table", str(Path(self.tmp.name) / "none.csv"), "--hand", str(hand)]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ja.main(argv), 1)  # R1 has no alignment row
        self.assertEqual(
            hand.read_text(),
            'Reference,Value,Footprint,MPN,Description\nJ1,"a,b",PinHeader_1x02,,\n',
        )


if __name__ == "__main__":
    unittest.main()
