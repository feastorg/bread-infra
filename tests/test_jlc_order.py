"""Tests for scripts/jlc_order.py. Run: python3 -m unittest discover tests"""

import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import jlc_order  # noqa: E402
from test_board_warnings import baseline, footprint  # noqa: E402

STAMP = "github.com/feastorg/Slice_RLAY G3 r1 464f702"
STAMP_TEXT = '(gr_text "${SOURCE_STAMP}" (at 0 0) (layer "F.SilkS"))\n'
# The parts of Slice_RLAY's job file (KiCad 10) the sheet reads.
JOB = {
    "GeneralSpecs": {
        "ProjectId": {"Name": "BREAD_Slice", "Revision": "G3 r1"},
        "Size": {"X": 70.05, "Y": 100.05},
        "LayerNumber": 2,
        "BoardThickness": 1.6,
        "Finish": "HAL lead-free",
    },
    "MaterialStackup": [
        {"Type": "Legend", "Color": "White", "Name": "Top Silk Screen"},
        {"Type": "SolderMask", "Color": "Green", "Thickness": 0.01, "Name": "Top Solder Mask"},
        {"Type": "Copper", "Thickness": 0.035, "Name": "F.Cu"},
        {"Type": "Dielectric", "Thickness": 1.51, "Material": "FR4", "Name": "F.Cu/B.Cu"},
        {"Type": "Copper", "Thickness": 0.035, "Name": "B.Cu"},
        {"Type": "SolderMask", "Color": "Green", "Thickness": 0.01, "Name": "Bottom Solder Mask"},
        {"Type": "Legend", "Color": "White", "Name": "Bottom Silk Screen"},
    ],
}
TWO_OZ = baseline(core="1.44").replace("0.035", "0.07")
# A part JLC places, so the board is not bare.
JLC_PART = footprint("R1", "C17414")


class OrderSheet(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "Slice_RLAY"
        self.out = self.repo / "hardware" / "Generated"
        self.jlc = self.out / "JLC"
        self.jlc.mkdir(parents=True)
        (self.out / "Gerbers").mkdir()
        self.sheet = self.jlc / "Slice_RLAY_JLC_order.md"
        self.zip = self.jlc / "Slice_RLAY_JLC_gerbers.zip"
        self.not_for_order = self.jlc / "Slice_RLAY_JLC_gerbers_NOT_FOR_ORDER.zip"
        self.gerbers(panel=True)
        self.job = copy.deepcopy(JOB)
        self.board(baseline() + footprint("R1", "C17414") + STAMP_TEXT)
        self.cpl("top", "bottom")
        self.write("JLC_alignment", "ref,lcsc,result,notes\nR1,C17414,ok,\n")
        self.write("hand_assembly", "Reference,Value,Footprint,MPN,Description\nJ3 J4,x,x,x,\nA1,x,x,x,\n")

    def gerbers(self, panel: bool) -> bytes:
        """The Gerber zip, as KiBot's jlc_zip writes it: files named after the PCB they were plotted from, the
        panel's or the board's own."""
        stem = "Slice_RLAY_panel" if panel else "BREAD_Slice"
        with zipfile.ZipFile(self.zip, "w") as z:
            for name in (f"{stem}-F_Cu.gtl", f"{stem}-Edge_Cuts.gm1", f"{stem}-PTH.drl"):
                z.writestr(name, "G04*")
        return self.zip.read_bytes()

    def write(self, name: str, text: str) -> None:
        (self.jlc / f"Slice_RLAY_{name}.csv").write_text(text)

    def cpl(self, *sides: str) -> None:
        rows = [f'"R{n}",119.7000,-106.7000,{side},0.0000\n' for n, side in enumerate(sides, 1)]
        self.write("JLC_CPL", "Designator,Mid X,Mid Y,Layer,Rotation\n" + "".join(rows))
        self.bom(*(f"R{n}" for n in range(1, len(sides) + 1)))

    def bom(self, *refs: str) -> None:
        line = f'"10k","{",".join(refs)}","R_0805","C17414"\n' if refs else ""
        self.write("JLC_BOM", '"Comment","Designator","Footprint","LCSC Part #"\n' + line)

    def board(self, body: str, exceptions: list[dict] | None = None) -> None:
        pcb = self.repo / "hardware" / "BREAD_Slice.kicad_pcb"
        pcb.write_text(f"(kicad_pcb (version 20260206)\n{body})\n")
        hw = {"pcb": {"thickness": "1.6mm"}, "exceptions": exceptions or []}
        (self.repo / "slice.yaml").write_text(yaml.safe_dump({"hardware": hw}))

    def layer(self, name: str) -> dict:
        return next(layer for layer in self.job["MaterialStackup"] if layer["Name"] == name)

    def run_order(self, stamp: str = STAMP) -> tuple[int, str]:
        """The exit status, and what the run said on stderr."""
        (self.out / "Gerbers" / "BREAD_Slice-job.gbrjob").write_text(json.dumps(self.job))
        err = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"SOURCE_STAMP": stamp}),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(err),
        ):
            return jlc_order.main([str(self.repo), "--out", str(self.out), "--board", "Slice_RLAY"]), err.getvalue()

    def lines(self, stamp: str = STAMP) -> list[str]:
        status, err = self.run_order(stamp)
        self.assertEqual(status, 0, err)
        return self.sheet.read_text().splitlines()

    def reasons(self, lines: list[str]) -> list[str]:
        """What stands between DO NOT ORDER and the title; none on a sheet that is ready."""
        if lines[0] == "Ready to order":
            self.assertTrue(lines[2].startswith("# "))
            return []
        self.assertEqual(lines[0], "DO NOT ORDER")
        return [line[2:] for line in lines[2 : lines.index("# Slice_RLAY: JLC order sheet") - 1]]

    def assert_fails(self, message: str) -> None:
        self.sheet.write_text("Ready to order\n")
        status, err = self.run_order()
        self.assertEqual(status, 1)
        self.assertIn(message, err)
        self.assertFalse(self.sheet.exists(), "an earlier run's sheet is left behind")

    # the values

    def test_rlay_baseline(self):
        lines = self.lines()
        self.assertEqual(self.reasons(lines), [])
        start = lines.index("# Slice_RLAY: JLC order sheet") + 2
        self.assertEqual(
            lines[start : lines.index("## The same on every board") - 1],
            [
                "- Board: Slice_RLAY",
                "- Revision: G3 r1",
                "- Commit: 464f702",
                "- Source: <https://github.com/feastorg/Slice_RLAY/tree/464f702>",
                f"- Stamp on the silkscreen: {STAMP}",
                "- Layers: 2",
                "- PCB thickness: 1.6 mm",
                "- Surface finish: LeadFree HASL",
                "- Board size: 70.0 x 100.0 mm (JLC shows the larger panel)",
                "- PCB color: Green",
                "- Silkscreen: White",
                "- Outer copper weight: 1 oz",
                "- PCB assembly: Standard, both sides",
                "- BOM lines: 1",
                "- Parts JLC places: 2",
                "- Check first in JLC's preview: no part is marked",
                "- Parts by hand: 3, listed in `Slice_RLAY_hand_assembly.csv`",
                "",
                "## Files to upload",
                "",
                "- Gerber file: `Slice_RLAY_JLC_gerbers.zip`",
                "- BOM file: `Slice_RLAY_JLC_BOM.csv`",
                "- CPL file: `Slice_RLAY_JLC_CPL.csv`",
            ],
        )
        for label, value in jlc_order.FORM:
            self.assertIn(f"- {label}: {value}", lines)
        self.assertEqual(lines[-len(jlc_order.STEPS) :], [f"{n}. {s}" for n, s in enumerate(jlc_order.STEPS, 1)])

    def test_the_same_inputs_give_the_same_file(self):
        self.assertEqual(self.lines(), self.lines())

    def test_assembly_follows_the_cpl(self):
        for sides, want in (
            (["top", "top"], "Economic, top side"),
            (["bottom"], "Economic, bottom side"),
            (["top", "bottom"], "Standard, both sides"),
        ):
            with self.subTest(sides=sides):
                self.cpl(*sides)
                lines = self.lines()
                self.assertEqual(lines[0], "Ready to order")
                self.assertIn(f"- PCB assembly: {want}", lines)
                self.assertIn(f"- Parts JLC places: {len(sides)}", lines)

    def test_another_mask_may_need_standard(self):
        self.cpl("top")
        for side in ("Top", "Bottom"):
            self.layer(f"{side} Solder Mask")["Color"] = "Black"
        self.board(baseline(mask=("Black", "Black")) + JLC_PART, [{"item": "fab.mask", "reason": "optics"}])
        lines = self.lines()
        self.assertEqual(lines[0], "Ready to order")
        self.assertIn("- PCB color: Black", lines)
        self.assertIn("- PCB assembly: Economic, top side; use Standard if the form refuses Economic", lines)

    def test_four_layers_add_the_inner_copper(self):
        self.job["GeneralSpecs"].update(LayerNumber=4, Size={"X": 100.05, "Y": 145.05})
        self.assertIn("Inner copper weight: NOT SET", self.reasons(self.lines()))
        for name in ("In1.Cu", "In2.Cu"):
            self.job["MaterialStackup"].append({"Type": "Copper", "Thickness": 0.035, "Name": name})
        lines = self.lines()
        self.assertEqual(lines[0], "Ready to order")
        self.assertIn("- Layers: 4", lines)
        self.assertIn("- Inner copper weight: 1 oz", lines)
        self.assertIn("- Board size: 100.0 x 145.0 mm (JLC shows the larger panel)", lines)
        self.layer("In2.Cu")["Thickness"] = 0.07
        self.assertEqual(self.reasons(self.lines()), ["Inner copper weight: In1.Cu 1 oz, In2.Cu 2 oz"])

    def test_half_ounce_inner_copper(self):
        self.job["GeneralSpecs"].update(LayerNumber=4)
        for name in ("In1.Cu", "In2.Cu"):
            self.job["MaterialStackup"].append({"Type": "Copper", "Thickness": 0.0152, "Name": name})
        lines = self.lines()
        self.assertEqual(lines[0], "Ready to order")
        self.assertIn("- Inner copper weight: 0.5 oz", lines)
        self.layer("In1.Cu")["Thickness"] = self.layer("In2.Cu")["Thickness"] = 0.02
        self.assertEqual(self.reasons(self.lines()), ["Inner copper weight: UNKNOWN WEIGHT (0.02 mm)"])

    def test_parts_to_check_in_the_preview_are_named(self):
        self.write("JLC_alignment", 'ref,result\nR1,ok\nU1,"ok, check it in JLC\'s preview"\n')
        self.assertIn("- Check first in JLC's preview: U1", self.lines())

    def test_a_stamp_in_two_runs_is_on_the_silkscreen(self):
        runs = STAMP_TEXT.replace("SOURCE_STAMP", "SOURCE_STAMP_PATH") + STAMP_TEXT.replace(
            "SOURCE_STAMP", "SOURCE_STAMP_REV"
        ).replace("F.SilkS", "B.SilkS")
        self.board(baseline() + runs)
        self.assertIn(f"- Stamp on the silkscreen: {STAMP}", self.lines())
        self.board(baseline() + STAMP_TEXT.replace("SOURCE_STAMP", "SOURCE_STAMP_PATH"))
        self.assertIn("- Stamp on the silkscreen: none on this board", self.lines())

    def bare(self) -> None:
        """A board whose fitted parts are all by hand: an empty BOM and CPL, as KiBot writes them."""
        self.board(baseline() + footprint("R1", "hand") + STAMP_TEXT)
        self.cpl()
        self.write("JLC_BOM", '"Comment","Designator","Footprint","LCSC Part #"\n')
        self.write("JLC_alignment", "ref,lcsc,result,notes\n")
        self.gerbers(panel=False)

    def test_a_bare_board_is_ordered_as_a_plain_pcb(self):
        self.bare()
        lines = self.lines()
        self.assertEqual(lines[0], "Ready to order")
        self.assertIn("- PCB assembly: none, a bare board: JLC places no part", lines)
        self.assertIn("- Board size: 70.0 x 100.0 mm", lines)
        files = lines[lines.index("## Files to upload") + 2 : lines.index("## The same on every board") - 1]
        self.assertEqual(files, ["- Gerber file: `Slice_RLAY_JLC_gerbers.zip`, the board itself, not a panel"])
        form = lines[lines.index("## The same on every board") + 2 : lines.index("## By hand") - 1]
        self.assertEqual(
            form,
            [
                "- Delivery format: Single PCB",
                "- Via covering: Tented, no epoxy fill",
                "- Product description: Development Board, HS code 847330",
            ],
        )
        self.assertEqual(lines[lines.index("## By hand") + 2 :], ["1. Choose the quantity.", "2. Pay."])
        for gone in ("BOM lines", "Parts JLC places", "Check first in JLC's preview", "BOM and CPL", "rails"):
            with self.subTest(gone):
                self.assertFalse([line for line in lines if gone in line])
        self.assertIn("- Parts by hand: 3, listed in `Slice_RLAY_hand_assembly.csv`", lines)

    def test_a_schematic_only_part_is_checked_on_the_sheet(self):
        """A housing with no MPN is not ready to order, though it has no footprint."""
        sym = (
            '(symbol (lib_id "x:x") (at 0 0 0) (unit 1) (in_bom yes) (on_board no) (dnp no)\n'
            '\t(property "Reference" "J1H" (at 0 0 0))\n\t(property "Value" "Housing" (at 0 0 0))\n'
            '\t(instances (project "b" (path "/1" (reference "J1H") (unit 1)))))\n'
        )
        (self.repo / "hardware" / "BREAD_Slice.kicad_sch").write_text(f"(kicad_sch (version 20260306)\n{sym})\n")
        self.assertIn("J1H: no MPN", self.reasons(self.lines()))

    def test_a_cpl_on_a_bare_board_is_a_reason(self):
        self.bare()
        self.cpl("top")
        self.assertEqual(
            self.reasons(self.lines()),
            ["the CPL places 1 part(s), but the board is bare: no fitted part has a C-number"],
        )

    def test_a_board_with_jlc_parts_and_no_cpl_is_a_reason(self):
        self.cpl()
        self.assertIn("the board has JLC parts, but the CPL places none", self.reasons(self.lines()))

    def test_the_cpl_and_the_bom_must_name_the_same_parts(self):
        self.bom("R1", "R2", "C7")
        self.assertIn("1 part(s) the BOM has, but the CPL does not place: C7", "\n".join(self.lines()))
        self.bom("R1", "R2")
        cpl = self.jlc / "Slice_RLAY_JLC_CPL.csv"
        stray = ",119.7000,-106.7000,top,0.0000\n"
        cpl.write_text(cpl.read_text() + f'""{stray}""{stray}"J2"{stray}')
        lines = self.lines()
        self.assertIn("DO NOT ORDER", lines[0])
        self.assertIn("3 part(s) the CPL places, but the BOM does not have: (no reference), J2", "\n".join(lines))

    def test_the_gerber_zip_must_match_the_board(self):
        """A board whose hardware/Makefile predates bare boards still zips the panel: its sheet must not say the
        board itself. And an assembly order's zip is the panel's, with its rails and fiducials."""
        self.bare()
        self.gerbers(panel=True)
        self.assertIn(
            "the Gerber zip is the panel's, but the board is bare: copy templates/hardware.Makefile",
            self.reasons(self.lines()),
        )
        self.board(baseline() + JLC_PART + STAMP_TEXT)
        self.cpl("top")
        self.gerbers(panel=False)
        self.assertIn(
            "the Gerber zip is the board's own, but JLC places parts on it: it needs the panel",
            self.reasons(self.lines()),
        )

    def test_is_bare_answers_for_make(self):
        not_bare = lambda: self.board(baseline() + JLC_PART)  # noqa: E731
        for setup, answer in ((self.bare, "bare\n"), (not_bare, "assembled\n")):
            with self.subTest(answer=answer):
                setup()
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    status = jlc_order.main([str(self.repo), "--is-bare"])
                self.assertEqual((status, out.getvalue()), (0, answer))

    def test_is_bare_fails_with_no_board(self):
        for pcb in (self.repo / "hardware").glob("*.kicad_pcb"):
            pcb.unlink()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = jlc_order.main([str(self.repo), "--is-bare"])
        self.assertEqual((status, out.getvalue()), (1, ""))
        self.assertIn("no .kicad_pcb", err.getvalue())

    def test_no_stamp_on_the_silkscreen_is_a_note_only(self):
        self.board(baseline() + JLC_PART)
        lines = self.lines()
        self.assertEqual(lines[0], "Ready to order")
        self.assertIn("- Stamp on the silkscreen: none on this board", lines)

    # missing or contradictory

    def test_a_missing_input_fails(self):
        for name in ("JLC_gerbers.zip", "JLC_CPL.csv", "JLC_BOM.csv", "JLC_alignment.csv", "hand_assembly.csv"):
            with self.subTest(name=name):
                path = self.jlc / f"Slice_RLAY_{name}"
                data = path.read_bytes()
                path.unlink()
                self.assert_fails(path.name)
                path.write_bytes(data)

    def test_one_job_file_only(self):
        (self.out / "Gerbers" / "other-job.gbrjob").write_text("{}")
        self.assert_fails("found 2")

    def test_no_job_file_fails(self):
        with mock.patch.object(Path, "glob", return_value=iter([])):
            self.assert_fails("found 0")

    def test_a_cpl_side_that_is_neither_top_nor_bottom_fails(self):
        self.cpl("F.Cu")
        self.assert_fails("expected top or bottom")

    def test_an_unset_value_is_not_the_baseline(self):
        # As KiCad 10 writes them: no Color, and "None" for the finish.
        for label, unset in (
            ("Layers", lambda: self.job["GeneralSpecs"].pop("LayerNumber")),
            ("PCB thickness", lambda: self.job["GeneralSpecs"].pop("BoardThickness")),
            ("Surface finish", lambda: self.job["GeneralSpecs"].update(Finish="None")),
            ("Board size", lambda: self.job["GeneralSpecs"].pop("Size")),
            ("PCB color", lambda: [self.layer(f"{s} Solder Mask").pop("Color") for s in ("Top", "Bottom")]),
            ("Silkscreen", lambda: [self.layer(f"{s} Silk Screen").pop("Color") for s in ("Top", "Bottom")]),
            ("Outer copper weight", lambda: [self.layer(n).pop("Thickness") for n in ("F.Cu", "B.Cu")]),
        ):
            with self.subTest(label=label):
                self.job = copy.deepcopy(JOB)
                unset()
                lines = self.lines()
                self.assertEqual(self.reasons(lines), [f"{label}: NOT SET"])
                self.assertIn(f"- {label}: NOT SET", lines[lines.index("# Slice_RLAY: JLC order sheet") :])

    def test_sides_that_differ_show_both(self):
        self.layer("Bottom Solder Mask")["Color"] = "Black"
        self.layer("Bottom Silk Screen").pop("Color")
        self.layer("B.Cu")["Thickness"] = 0.07
        self.assertEqual(
            self.reasons(self.lines()),
            [
                "PCB color: Top Green, Bottom Black",
                "Silkscreen: Top White, Bottom NOT SET",
                "Outer copper weight: F.Cu 1 oz, B.Cu 2 oz",
            ],
        )

    def test_an_unknown_copper_weight(self):
        for name in ("F.Cu", "B.Cu"):
            self.layer(name)["Thickness"] = 0.05
        self.assertEqual(self.reasons(self.lines()), ["Outer copper weight: UNKNOWN WEIGHT (0.05 mm)"])

    def test_a_board_with_no_stackup_has_no_copper_weight(self):
        # KiCad's job file says 1 oz for it, so an excepted fab.stackup must not pass that on.
        self.board("(general (thickness 1.6))\n(setup)\n", [{"item": "fab.stackup", "reason": "old board"}])
        self.assertIn("Outer copper weight: NOT SET", self.reasons(self.lines()))

    # the board's own checks

    def test_a_baseline_warning_is_a_reason(self):
        self.job["GeneralSpecs"]["Finish"] = "Immersion gold"
        self.board(baseline(finish="Immersion gold") + JLC_PART)
        lines = self.lines()
        self.assertEqual(
            self.reasons(lines),
            ["fab.finish: BREAD_Slice.kicad_pcb: finish Immersion gold, expected HAL lead-free"],
        )
        self.assertIn("- Surface finish: Immersion gold", lines)

    def test_two_oz_needs_an_exception(self):
        for name in ("F.Cu", "B.Cu"):
            self.layer(name)["Thickness"] = 0.07
        self.cpl("top")
        self.board(TWO_OZ + JLC_PART)
        msg = "copper: BREAD_Slice.kicad_pcb: outer copper F.Cu 0.07 mm, B.Cu 0.07 mm, expected 0.035 mm (1 oz)"
        self.assertEqual(self.reasons(self.lines()), [msg])
        self.board(TWO_OZ + JLC_PART, [{"item": "copper", "reason": "7 A heater path"}])
        lines = self.lines()
        self.assertEqual(lines[0], "Ready to order")
        self.assertIn("- Outer copper weight: 2 oz", lines)
        self.assertIn("- PCB assembly: Standard, top side", lines)
        self.assertIn(f"- {msg}; excepted: 7 A heater path", lines)

    def test_a_part_not_ready_to_order_is_a_reason(self):
        self.board(baseline() + footprint("R1", "") + footprint("R2", "C17414"))
        self.assertEqual(self.reasons(self.lines()), ["R1: SMD with no LCSC (a C-number, or `hand`)"])

    def test_a_via_in_a_pasted_pad_is_a_reason(self):
        via = '(via (at 0 0) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu"))\n'
        self.board(baseline() + footprint("R1", "C17414") + via)
        self.assertIn("R1 pad 1: via at (0, 0) in a pad with paste", self.reasons(self.lines()))
        # A test pad has nothing to buy, so the board is bare and its CPL empty.
        self.board(baseline() + footprint("TP1", "C17414", paste=False) + via)
        self.cpl()
        self.gerbers(panel=False)
        self.assertEqual(self.lines()[0], "Ready to order")

    def test_a_hole_ring_below_jlcs_minimum_is_a_reason(self):
        def part(size: float) -> str:
            hole = f'(pad "1" thru_hole circle (at 0 0) (size {size} {size}) (drill 1) (layers "*.Cu") (net "N1"))'
            return f'(footprint "Lib:X" (layer "F.Cu") (at 9 9) (property "Reference" "TP1" (at 0 0 0)) {hole})\n'

        self.board(baseline() + footprint("R1", "C17414") + part(1.3))
        ring = "TP1: 1 plated hole(s), pad 1: ring 0.150 mm, JLC's minimum is 0.18 mm (2 layers, 1 oz)"
        self.assertIn(ring, self.reasons(self.lines()))
        self.board(baseline() + footprint("R1", "C17414") + part(1.4))
        self.assertEqual([r for r in self.reasons(self.lines()) if "ring" in r], [])

    def test_holes_to_check_do_not_block(self):
        def part(ref: str, mpn: str, drill: float) -> str:
            hole = f'(pad "9" thru_hole circle (at 5 5) (size 2 2) (drill {drill}) (layers "*.Cu") (net "N1"))'
            text = footprint(ref, "hand").replace('"MPN" "x"', f'"MPN" "{mpn}"')
            return text[: text.rindex(")")] + hole + ")\n"

        ready = baseline() + footprint("R1", "C17414")
        self.board(ready)
        self.assertNotIn("## Holes to check by hand", self.lines())
        self.board(ready + part("J1", "1715721", 1.3) + part("J2", "NOT-FILED", 1) + part("J3", "PPTC081LFBN-RC", 1.6))
        lines = self.lines()
        self.assertEqual(lines[0], "Ready to order")
        at = lines.index("## Holes to check by hand")
        look = lines[at + 2 : lines.index("", at + 2)]
        self.assertEqual(len(look), 3)
        self.assertIn("- J3: 1 plated hole(s), pad 9: ring 0.200 mm, JLC recommends", look[0])
        self.assertIn("- J1: 1 plated hole(s), pad 9: hole 1.3 mm", look[1])
        self.assertEqual(look[2], "- NOT-FILED (J2): pin size not in the table")

    def test_a_pin_too_large_for_its_hole_is_a_reason(self):
        part = footprint("J1", "hand").replace('"MPN" "x"', '"MPN" "PPTC081LFBN-RC"')
        hole = '(pad "9" thru_hole circle (at 5 5) (size 2 2) (drill 0.8) (layers "*.Cu") (net "N1"))'
        self.board(baseline() + footprint("R1", "C17414") + part[: part.rindex(")")] + hole + ")\n")
        self.assertEqual(
            [r.split(",")[0] for r in self.reasons(self.lines()) if "pin of" in r], ["J1: 1 plated hole(s)"]
        )
        self.assertNotIn("## Holes to check by hand", self.lines())  # it is a reason, not a note

    # the stamp and the zip

    def test_a_stamp_that_is_no_commit_renames_the_zip(self):
        for stamp in (
            "github.com/feastorg/Slice_RLAY G3 r1 PR-18",
            f"{STAMP}+dirty",
            "UNSTAMPED",
            "",
        ):
            with self.subTest(stamp=stamp):
                new = self.gerbers(panel=True)
                self.not_for_order.write_text("stale")
                lines = self.lines(stamp)
                want = f"source stamp: `{stamp or 'none'}` is not a commit to order from"
                self.assertEqual(self.reasons(lines), [want])
                self.assertIn("- Gerber file: `Slice_RLAY_JLC_gerbers_NOT_FOR_ORDER.zip`", lines)
                self.assertFalse([line for line in lines if line.startswith("- Source:")])
                self.assertFalse(self.zip.exists())
                self.assertEqual(self.not_for_order.read_bytes(), new)

    def test_a_good_stamp_removes_the_stale_zip_and_nothing_else(self):
        self.not_for_order.write_text("stale")
        other = self.jlc / "Slice_HEAT_JLC_gerbers_NOT_FOR_ORDER.zip"
        other.write_text("another board's")
        new = self.zip.read_bytes()
        self.lines()
        self.assertFalse(self.not_for_order.exists())
        self.assertEqual(self.zip.read_bytes(), new)
        self.assertTrue(other.exists())

    def test_only_the_stamp_renames_the_zip(self):
        self.board(baseline(finish="Immersion gold"))
        self.assertEqual(self.lines()[0], "DO NOT ORDER")
        self.assertTrue(self.zip.exists())
        self.assertFalse(self.not_for_order.exists())

    def test_a_board_name_is_no_path(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            jlc_order.main([str(self.repo), "--out", str(self.out), "--board", "../Slice_RLAY"])


if __name__ == "__main__":
    unittest.main()
