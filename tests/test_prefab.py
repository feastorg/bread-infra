"""Tests for the pre-fab check in scripts/validate_board.py. Run: python3 -m unittest discover tests"""

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "validate_board", Path(__file__).resolve().parent.parent / "scripts" / "validate_board.py"
)
assert SPEC is not None and SPEC.loader is not None
vb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vb)


def symbol(refs: list[str], fields: dict[str, str], in_bom="yes", on_board="yes", dnp="no") -> str:
    props = "".join(f'\t\t(property "{k}" "{v}" (at 0 0 0))\n' for k, v in {"Reference": refs[0], **fields}.items())
    paths = "".join(f'\t\t\t\t(path "/{i}" (reference "{r}") (unit 1))\n' for i, r in enumerate(refs))
    return (
        f'\t(symbol (lib_id "Device:R") (at 0 0 0) (unit 1)\n'
        f"\t\t(in_bom {in_bom}) (on_board {on_board}) (dnp {dnp})\n{props}"
        f'\t\t(instances (project "b"\n{paths}\t\t))\n\t)\n'
    )


PADS = {
    "smd": ['smd roundrect (at 0 0) (size 1 1) (layers "F.Cu" "F.Mask" "F.Paste")'] * 2,
    "smd_no_paste": ['smd roundrect (at 0 0) (size 1 1) (layers "F.Cu" "F.Mask")'] * 2,
    "tht": ['thru_hole circle (at 0 0) (size 2 2) (drill 1) (layers "*.Cu" "*.Mask")'] * 2,
    "npth": ['np_thru_hole circle (at 0 0) (size 5 5) (drill 5) (layers "*.Cu" "*.Mask")'],
    "none": [],
}


def footprint(ref: str, lib: str, attr: str, fields: dict[str, str] | None = None, pads: str | None = None) -> str:
    """A footprint; its pads follow its type (SMD with paste, through-hole) unless pads names a PADS set."""
    props = "".join(f'\t\t(property "{k}" "{v}" (at 0 0 0))\n' for k, v in {"Reference": ref, **(fields or {})}.items())
    attr_s = f"\t\t(attr {attr})\n" if attr else ""
    pads = pads or ("tht" if "through_hole" in attr else "smd")
    pad_s = "".join(f'\t\t(pad "{i + 1}" {p})\n' for i, p in enumerate(PADS[pads]))
    return f'\t(footprint "{lib}" (layer "F.Cu") (at 0 0)\n{props}{attr_s}{pad_s}\t)\n'


class Prefab(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.hw = Path(self.tmp.name) / "hardware"
        self.hw.mkdir()
        self.symbols: list[str] = []
        self.footprints: list[str] = []

    def tearDown(self):
        self.tmp.cleanup()

    def part(self, ref, lib, attr, fields, pads=None, **flags):
        self.symbols.append(symbol([ref], fields, **flags))
        self.footprints.append(footprint(ref, lib, attr, pads=pads))

    def write(self):
        (self.hw / "b.kicad_sch").write_text("(kicad_sch (version 20260306)\n" + "".join(self.symbols) + ")\n")
        (self.hw / "b.kicad_pcb").write_text("(kicad_pcb (version 20260206)\n" + "".join(self.footprints) + ")\n")

    def findings(self) -> dict[str, str]:
        self.write()
        parts, _ = vb.prefab_parts(self.hw)
        return dict(vb.prefab_findings(parts))

    def test_ready_parts_pass(self):
        self.part("R1", "Resistor_SMD:R_0805", "smd", {"MPN": "RC0805FR-0710KL", "LCSC": "C17414"})
        self.part("J1", "Connector_JST:JST_SH", "smd", {"MPN": "SM04B-SRSS-TB", "LCSC": "hand"})
        self.part("J2", "TerminalBlock:PT_1x08", "through_hole", {"MPN": "1984840"})
        self.assertEqual(self.findings(), {})

    def test_every_fitted_part_needs_an_mpn(self):
        self.part("R1", "Resistor_SMD:R_0805", "smd", {"LCSC": "C17414"})
        self.part("J2", "TerminalBlock:PT_1x08", "through_hole", {"MPN": ""})
        self.assertEqual(self.findings(), {"R1": "no MPN", "J2": "no MPN"})

    def test_smd_part_needs_an_lcsc(self):
        self.part("R1", "Resistor_SMD:R_0805", "smd", {"MPN": "RC0805FR-0710KL"})
        self.assertIn("SMD with no LCSC", self.findings()["R1"])

    def test_through_hole_part_needs_no_lcsc(self):
        self.part("J2", "TerminalBlock:PT_1x08", "through_hole", {"MPN": "1984840"})
        self.assertEqual(self.findings(), {})

    def test_malformed_lcsc_is_a_finding_on_any_part(self):
        self.part("R1", "Resistor_SMD:R_0805", "smd", {"MPN": "x", "LCSC": "C 17414"})
        self.part("J2", "TerminalBlock:PT_1x08", "through_hole", {"MPN": "x", "LCSC": "by hand"})
        f = self.findings()
        self.assertIn("'C 17414' is neither", f["R1"])
        self.assertIn("'by hand' is neither", f["J2"])

    def test_both_findings_on_one_line(self):
        self.part("U1", "Package_SO:SOIC-8", "smd", {})
        self.assertEqual(self.findings(), {"U1": "no MPN; SMD with no LCSC (a C-number, or `hand`)"})

    def test_smd_or_tht_comes_from_the_attribute_not_the_name(self):
        # An SMD-sounding name with a through-hole attribute needs no LCSC; the reverse does.
        self.part("R1", "Resistor_SMD:R_0805", "through_hole", {"MPN": "x"})
        self.part("J1", "Connector_THT:PinHeader_1x02", "smd", {"MPN": "x"})
        self.assertEqual(list(self.findings()), ["J1"])

    def test_dnp_and_unbuilt_parts_are_skipped(self):
        self.part("R1", "Resistor_SMD:R_0805", "smd", {}, dnp="yes")
        self.part("R2", "Resistor_SMD:R_0805", "smd", {}, in_bom="no")
        self.part("R3", "Resistor_SMD:R_0805", "smd", {}, on_board="no")
        self.part("R4", "Resistor_SMD:R_0805", "smd dnp", {})
        self.part("NT1", "NetTie:NetTie-2", "smd exclude_from_pos_files exclude_from_bom", {})
        self.footprints.append(footprint("Logo1", "Symbol:OSHW", "board_only exclude_from_pos_files exclude_from_bom"))
        self.assertEqual(self.findings(), {})

    def test_untyped_footprints_are_noted_not_checked(self):
        self.part("H1", "MountingHole:MountingHole_3.2mm_M3_Pad", "exclude_from_pos_files", {}, pads="tht")
        self.write()
        parts, skipped = vb.prefab_parts(self.hw)
        self.assertEqual(parts, [])
        self.assertEqual(skipped, [("H1", "footprint type unspecified")])

    def test_footprints_with_nothing_to_buy_are_skipped(self):
        # Each is typed, and named like a part, so only its pads and attributes can tell.
        self.part("U1", "Package_SO:SOIC-8", "through_hole", {}, pads="npth")
        self.part("U2", "Package_SO:SOIC-8", "smd", {}, pads="none")
        self.part("R1", "Resistor_SMD:R_0805", "smd allow_soldermask_bridges", {})
        self.part("R2", "Resistor_SMD:R_0805", "smd", {}, pads="smd_no_paste")
        self.part("R3", "Resistor_SMD:R_0805", "smd", {"MPN": "x", "LCSC": "C17414"})
        self.write()
        parts, skipped = vb.prefab_parts(self.hw)
        self.assertEqual([p["ref"] for p in parts], ["R3"])
        self.assertEqual(
            skipped,
            [("R1", "solder jumper"), ("R2", "no pad takes paste"), ("U1", "no copper pads"), ("U2", "no copper pads")],
        )

    def test_real_parts_are_not_skipped_for_their_name(self):
        # Named like a mounting hole and a jumper, but with paste and plated pads: parts to buy.
        self.part("H1", "MountingHole:MountingHole_5mm", "smd", {})
        self.part("JP1", "Jumper:SolderJumper-2", "through_hole", {})
        self.assertEqual(list(self.findings()), ["H1", "JP1"])

    def test_heat_style_mounting_hole_and_jumper(self):
        # Slice_HEAT: H1 is an NPTH hole excluded from positions, JP1 a solder jumper with no type.
        self.part("H1", "MountingHole:MountingHole_5mm", "exclude_from_pos_files", {}, pads="npth")
        self.part(
            "JP1",
            "Jumper:SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm",
            "exclude_from_pos_files allow_soldermask_bridges",
            {},
            pads="smd_no_paste",
        )
        self.write()
        self.assertEqual(vb.prefab_parts(self.hw), ([], [("H1", "no copper pads"), ("JP1", "solder jumper")]))

    def test_fields_come_from_the_schematic(self):
        # The footprint's own copy is stale; KiBot's BOM reads the schematic, and so does the check.
        self.symbols.append(symbol(["R1"], {"MPN": "RC0805FR-0710KL", "LCSC": "C17414"}))
        self.footprints.append(footprint("R1", "Resistor_SMD:R_0805", "smd", {"MPN": "", "LCSC": ""}))
        self.assertEqual(self.findings(), {})

    def test_footprint_fields_when_no_symbol_has_the_reference(self):
        self.footprints.append(footprint("R9", "Resistor_SMD:R_0805", "smd", {"MPN": "x", "LCSC": "C17414"}))
        self.assertEqual(self.findings(), {})

    def test_each_instance_of_a_reused_sheet_is_a_part(self):
        self.symbols.append(symbol(["R1", "R101"], {"MPN": "x", "LCSC": "C17414"}))
        self.footprints += [footprint(r, "Resistor_SMD:R_0805", "smd") for r in ("R1", "R101")]
        self.write()
        parts, _ = vb.prefab_parts(self.hw)
        self.assertEqual([(p["ref"], p["lcsc"]) for p in parts], [("R1", "C17414"), ("R101", "C17414")])

    def test_parts_in_reference_order(self):
        for ref in ("R10", "C2", "R2", "R1"):
            self.part(ref, "Resistor_SMD:R_0805", "smd", {})
        self.assertEqual(list(self.findings()), ["C2", "R1", "R2", "R10"])

    def run_check(self, enforce: bool) -> tuple[list[str], str]:
        self.write()
        problems: list[str] = []
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            vb.check_prefab(self.hw, problems, enforce=enforce)
        return problems, buf.getvalue()

    def test_advisory_by_default(self):
        self.part("R1", "Resistor_SMD:R_0805", "smd", {})
        self.part("J2", "TerminalBlock:PT_1x08", "through_hole", {"MPN": "x"})
        problems, out = self.run_check(enforce=False)
        self.assertEqual(problems, [])
        self.assertIn("prefab (advisory): 2 fitted parts, 1 without an MPN, 1 with a missing or malformed LCSC", out)
        self.assertNotIn("R1", out)

    def test_flag_lists_each_reference_and_fails(self):
        self.part("R1", "Resistor_SMD:R_0805", "smd", {})
        self.part("R2", "Resistor_SMD:R_0805", "smd", {"MPN": "x", "LCSC": "C17414"})
        self.part("H1", "MountingHole:MountingHole_5mm", "exclude_from_pos_files", {}, pads="npth")
        problems, out = self.run_check(enforce=True)
        self.assertEqual(problems, ["prefab R1: no MPN; SMD with no LCSC (a C-number, or `hand`)"])
        self.assertIn("    R1: no MPN", out)
        self.assertIn("not checked: H1 (no copper pads)", out)

    def test_flag_passes_a_ready_board(self):
        self.part("R1", "Resistor_SMD:R_0805", "smd", {"MPN": "x", "LCSC": "C17414"})
        problems, out = self.run_check(enforce=True)
        self.assertEqual(problems, [])
        self.assertIn("0 not ready to order", out)


if __name__ == "__main__":
    unittest.main()
