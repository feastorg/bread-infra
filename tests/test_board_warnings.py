"""Tests for the copper weight, JLC side and fabrication warnings in scripts/validate_board.py.
Run: python3 -m unittest discover tests"""

import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

SPEC = importlib.util.spec_from_file_location(
    "validate_board", Path(__file__).resolve().parent.parent / "scripts" / "validate_board.py"
)
assert SPEC is not None and SPEC.loader is not None
vb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vb)


def stackup(copper: dict[str, float]) -> str:
    """A setup block whose stackup has these copper layers and thicknesses, a core between each pair."""
    layers = []
    for i, (name, t) in enumerate(copper.items()):
        if i:
            layers.append(f'\t\t\t(layer "dielectric {i}" (type "core") (thickness 1.4))\n')
        layers.append(f'\t\t\t(layer "{name}" (type "copper") (thickness {t}))\n')
    mask = '\t\t\t(layer "F.Mask" (type "Top Solder Mask") (thickness 0.01))\n'
    return f"\t(setup\n\t\t(stackup\n{mask}{''.join(layers)}\t\t)\n\t)\n"


def footprint(ref: str, lcsc: str, layer: str = "F.Cu", attr: str = "smd", paste: bool = True) -> str:
    side = layer[0]
    layers = f'"{side}.Cu" "{side}.Mask"' + (f' "{side}.Paste"' if paste else "")
    pad = f'\t\t(pad "1" smd roundrect (at 0 0) (size 1 1) (layers {layers}))\n'
    props = "".join(
        f'\t\t(property "{k}" "{v}" (at 0 0 0))\n' for k, v in {"Reference": ref, "MPN": "x", "LCSC": lcsc}.items()
    )
    return f'\t(footprint "Resistor_SMD:R_0805" (layer "{layer}") (at 0 0)\n{props}\t\t(attr {attr})\n{pad}{pad}\t)\n'


ONE_OZ = {"F.Cu": 0.035, "B.Cu": 0.035}
TWO_OZ = {"F.Cu": 0.07, "B.Cu": 0.07}


class Warnings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "Slice_TEST"
        self.hw = self.repo / "hardware"
        self.hw.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def board(
        self,
        copper: dict[str, float] | None = ONE_OZ,
        parts: list[str] | None = None,
        exceptions=None,
        manifest: str = "slice.yaml",
    ):
        setup = stackup(copper) if copper is not None else ""
        body = setup + "".join(parts or [])
        (self.hw / "BREAD_Slice.kicad_pcb").write_text(f"(kicad_pcb (version 20260206)\n{body})\n")
        if exceptions is not None:
            hw = {"mounting": {"pattern": None}, "exceptions": exceptions}
            (self.repo / manifest).write_text(yaml.safe_dump({"schema_version": "2.1", "hardware": hw}))

    def copper(self) -> tuple[list[tuple[str, str]], list[str]]:
        exceptions, _ = vb.manifest_exceptions(self.repo)
        found, notes = vb.copper_findings(self.hw, exceptions)
        return [(f["item"], f["level"]) for f in found], notes

    def side(self) -> list[tuple[str, str]]:
        exceptions, _ = vb.manifest_exceptions(self.repo)
        parts, _ = vb.prefab_parts(self.hw)
        return [(f["item"], f["level"]) for f in vb.jlc_side_findings(parts, exceptions)]

    def output(self) -> str:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            vb.check_warnings(self.repo, self.hw)
        return buf.getvalue()

    # copper weight

    def test_one_oz_passes(self):
        self.board(ONE_OZ)
        self.assertEqual(self.copper(), ([], []))
        self.assertNotIn("copper:", self.output())

    def test_two_oz_warns(self):
        self.board(TWO_OZ)
        self.assertEqual(self.copper()[0], [("copper", "warning")])
        want = "copper: BREAD_Slice.kicad_pcb: outer copper F.Cu 0.07 mm, B.Cu 0.07 mm, expected 0.035 mm (1 oz)"
        self.assertIn(f"warning   {want}", self.output())

    def test_one_outer_layer_off_is_named_alone(self):
        self.board({"F.Cu": 0.035, "B.Cu": 0.07})
        self.assertIn("outer copper B.Cu 0.07 mm, expected", self.output())
        self.assertNotIn("F.Cu 0.035", self.output())

    def test_inner_layers_are_not_judged(self):
        self.board({"F.Cu": 0.035, "In1.Cu": 0.0175, "In2.Cu": 0.07, "B.Cu": 0.035})
        self.assertEqual(self.copper(), ([], []))

    def test_no_stackup_is_a_note(self):
        self.board(None)
        found, notes = self.copper()
        self.assertEqual(found, [])
        self.assertEqual(notes, ["copper: BREAD_Slice.kicad_pcb has no stackup, so its copper weight is not checked"])

    def test_declared_copper_is_excepted_with_its_reason(self):
        self.board(TWO_OZ, exceptions=[{"item": "copper", "reason": "7 A heater path needs 2 oz"}])
        self.assertEqual(self.copper()[0], [("copper", "excepted")])
        self.assertIn("excepted: 7 A heater path needs 2 oz", self.output())

    def test_stale_copper_exception_warns(self):
        self.board(ONE_OZ, exceptions=[{"item": "copper", "reason": "was 2 oz"}])
        self.assertEqual(self.copper()[0], [("exceptions", "warning")])
        self.assertIn("copper matches no finding", self.output())

    # JLC side

    def test_a_bare_board_has_no_jlc_part(self):
        """Bare: no fitted part has a C-number, so JLC places nothing and the board is ordered as a plain PCB."""
        cases = (
            ([footprint("R1", "C17414")], False),
            ([footprint("R1", "hand"), footprint("R2", "C17414", "B.Cu")], False),
            ([footprint("R1", "hand"), footprint("J1", "")], True),
            ([footprint("R1", "C17414", attr="smd dnp")], True),
            ([footprint("TP1", "C17414", paste=False)], True),
            ([], True),
        )
        for i, (parts, bare) in enumerate(cases):
            with self.subTest(case=i):
                self.board(parts=parts)
                self.assertEqual(vb.bare_board(self.hw), bare)

    def test_jlc_part_on_bottom_warns(self):
        self.board(parts=[footprint("R1", "C17414", "B.Cu"), footprint("R2", "C17414", "F.Cu")])
        self.assertEqual(self.side(), [("jlc_side:R1", "warning")])
        self.assertIn("warning   jlc_side:R1: C17414 on B.Cu", self.output())

    def test_hand_and_empty_lcsc_on_bottom_pass(self):
        self.board(parts=[footprint("R1", "hand", "B.Cu"), footprint("R2", "", "B.Cu")])
        self.assertEqual(self.side(), [])

    def test_nothing_to_buy_on_bottom_passes(self):
        # an SMD footprint with no paste is a test pad or a net tie: nothing for JLC to place
        self.board(parts=[footprint("TP1", "C17414", "B.Cu", paste=False)])
        self.assertEqual(self.side(), [])

    def test_dnp_on_bottom_passes(self):
        self.board(parts=[footprint("R1", "C17414", "B.Cu", attr="smd dnp")])
        self.assertEqual(self.side(), [])

    def test_each_part_is_excepted_by_reference(self):
        self.board(
            parts=[footprint("C11", "C2918502", "B.Cu"), footprint("C12", "C2918502", "B.Cu")],
            exceptions=[{"item": "jlc_side:C11", "reason": "7.7 mm tall, too tall for the top"}],
        )
        self.assertEqual(self.side(), [("jlc_side:C11", "excepted"), ("jlc_side:C12", "warning")])

    def test_stale_side_exception_warns(self):
        self.board(parts=[footprint("R1", "C17414", "F.Cu")], exceptions=[{"item": "jlc_side:R1", "reason": "x"}])
        self.assertEqual(self.side(), [("exceptions", "warning")])

    def test_grain_and_loaf_manifests_hold_exceptions(self):
        bottom = [footprint("C11", "C2918502", "B.Cu")]
        for manifest in ("grain.yaml", "loaf.yaml"):
            with self.subTest(manifest):
                for name in ("slice.yaml", "grain.yaml", "loaf.yaml"):
                    (self.repo / name).unlink(missing_ok=True)
                self.board(parts=bottom, exceptions=[], manifest=manifest)
                self.assertEqual(self.side(), [("jlc_side:C11", "warning")])
                why = [{"item": "jlc_side:C11", "reason": "bottom side, as on the Nano"}]
                self.board(parts=bottom, exceptions=why, manifest=manifest)
                self.assertEqual(self.side(), [("jlc_side:C11", "excepted")])

    def test_a_second_manifest_with_exceptions_is_noted(self):
        self.board(exceptions=[], manifest="slice.yaml")
        (self.repo / "grain.yaml").write_text("hardware:\n  exceptions: [{item: copper, reason: x}]\n")
        self.assertEqual(
            vb.manifest_exceptions(self.repo), ([], ["exceptions read from slice.yaml; those in grain.yaml ignored"])
        )
        for text in ("id: x\n", "hardware:\n  exceptions: []\n", ""):
            with self.subTest(text):
                (self.repo / "grain.yaml").write_text(text)
                self.assertEqual(vb.manifest_exceptions(self.repo), ([], []))


def baseline(
    general="1.6", core="1.51", finish: str | None = "HAL lead-free", mask=("Green", "Green"), silk=("White", "White")
) -> str:
    """A 1 oz, 2-layer board file's general and setup blocks, at the fabrication baseline unless told otherwise."""

    def layer(name, color=None, thickness=None):
        c = f' (color "{color}")' if color else ""
        t = f" (thickness {thickness})" if thickness else ""
        return f'(layer "{name}"{c}{t})\n'

    layers = (
        layer("F.SilkS", silk[0])
        + layer("F.Mask", mask[0], "0.01")
        + layer("F.Cu", None, "0.035")
        + layer("dielectric 1", None, core)
        + layer("B.Cu", None, "0.035")
        + layer("B.Mask", mask[1], "0.01")
        + layer("B.SilkS", silk[1])
    )
    copper_finish = f'(copper_finish "{finish}")' if finish else ""
    return f"(general (thickness {general}))\n(setup (stackup\n{layers}{copper_finish}))\n"


class Fabrication(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "Slice_TEST"
        self.hw = self.repo / "hardware"
        self.hw.mkdir(parents=True)

    def found(self, body: str, exceptions=None, thickness="1.6mm") -> list[tuple[str, str, str]]:
        (self.hw / "BREAD_Slice.kicad_pcb").write_text(f"(kicad_pcb (version 20260206)\n{body})\n")
        hw = {"pcb": {"thickness": thickness}, "exceptions": exceptions or []}
        (self.repo / "slice.yaml").write_text(yaml.safe_dump({"schema_version": "2.1", "hardware": hw}))
        found = vb.fab_findings(self.repo, self.hw, vb.manifest_exceptions(self.repo)[0])
        return [(f["item"], f["level"], f["msg"]) for f in found]

    def items(self, *args, **kwargs) -> list[tuple[str, str]]:
        return [(item, level) for item, level, _ in self.found(*args, **kwargs)]

    def test_baseline_passes(self):
        self.assertEqual(self.found(baseline()), [])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            vb.check_warnings(self.repo, self.hw)
        self.assertIn("copper, jlc side and fabrication: no warnings", out.getvalue())

    def test_finish_warns(self):
        self.assertEqual(
            self.found(baseline(finish="Immersion gold")),
            [("fab.finish", "warning", "BREAD_Slice.kicad_pcb: finish Immersion gold, expected HAL lead-free")],
        )
        self.assertIn("finish unset", self.found(baseline(finish=None))[0][2])

    def test_mask_names_only_the_side_that_is_off(self):
        self.assertEqual(
            self.found(baseline(mask=("Green", "Black"))),
            [("fab.mask", "warning", "BREAD_Slice.kicad_pcb: B.Mask Black, expected Green")],
        )

    def test_unset_silkscreen_colour_warns(self):
        self.assertEqual(
            self.found(baseline(silk=(None, None))),
            [("fab.silk", "warning", "BREAD_Slice.kicad_pcb: F.SilkS unset, B.SilkS unset, expected White")],
        )

    def test_board_thickness_off_the_baseline(self):
        body = baseline(general="0.8", core="0.71")
        self.assertEqual(self.items(body, thickness="0.8mm"), [("fab.thickness", "warning")])

    def test_stale_board_thickness_disagrees_with_stackup_and_manifest(self):
        self.assertEqual(
            self.items(baseline(general="1.67")),
            [("fab.thickness", "warning"), ("fab.manifest", "warning"), ("fab.stackup", "warning")],
        )

    def test_layers_that_do_not_add_up_warn(self):
        self.assertEqual(self.items(baseline(core="1.44")), [("fab.stackup", "warning")])

    def test_no_stackup_warns(self):
        self.assertEqual(self.items("(general (thickness 1.6))\n(setup)\n"), [("fab.stackup", "warning")])

    def test_exception_covers_its_item_alone(self):
        why = [{"item": "fab.mask", "reason": "white reflects the LEDs' light"}]
        body = baseline(mask=("White", "White"), finish="ENIG")
        self.assertEqual(self.items(body, why), [("fab.finish", "warning"), ("fab.mask", "excepted")])

    def test_stale_exception_warns(self):
        why = [{"item": "fab.finish", "reason": "was ENIG"}]
        self.assertEqual(self.items(baseline(), why), [("exceptions", "warning")])


class NeverFails(unittest.TestCase):
    """The checks warn only: a 2 oz board with no finish and every JLC part on B.Cu still passes validate_board.py."""

    def test_exit_status(self):
        with tempfile.TemporaryDirectory() as d:
            lib = Path(d, "lib")
            lib.mkdir()
            (lib / "kmlib.fp-lib-table").write_text("(fp_lib_table)\n")
            (lib / "kmlib.sym-lib-table").write_text("(sym_lib_table)\n")
            repo = Path(d, "Slice_TEST")
            hw = repo / "hardware"
            hw.mkdir(parents=True)
            (repo / ".gitignore").write_text(".history/\n*.kicad_prl\n")
            (hw / "config.kibot.yaml").write_text("outputs: []\n")
            (hw / "BREAD_Slice.kicad_pro").write_text(
                '{"board": {"design_settings": {"rule_severities": {"footprint_symbol_mismatch": "error"}}}}'
            )
            # The source stamp is present, so --prefab has nothing but the two warnings to report.
            stamp = '(gr_text "${SOURCE_STAMP}" (at 0 0) (layer "F.SilkS"))\n'
            body = stackup(TWO_OZ) + footprint("R1", "C17414", "B.Cu") + stamp
            (hw / "BREAD_Slice.kicad_pcb").write_text(f"(kicad_pcb (version 20260206)\n{body})\n")
            for argv in ([], ["--prefab"]):
                with self.subTest(argv=argv):
                    out = io.StringIO()
                    with (
                        mock.patch.object(
                            sys, "argv", ["validate_board.py", str(repo), "--master-lib", str(lib), *argv]
                        ),
                        mock.patch.dict(os.environ, {"KICAD_CLI": "kicad-cli-not-installed"}),
                        mock.patch.object(vb, "find_stock_dir", return_value=None),
                        mock.patch.object(vb, "jlc_alignment", return_value=[]),
                        contextlib.redirect_stdout(out),
                    ):
                        self.assertEqual(vb.main(), 0, out.getvalue())
                    self.assertIn("warning   copper:", out.getvalue())
                    self.assertIn("warning   jlc_side:R1:", out.getvalue())
                    self.assertIn("warning   fab.finish:", out.getvalue())


if __name__ == "__main__":
    unittest.main()
