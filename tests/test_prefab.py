"""Tests for the pre-fab check in scripts/validate_board.py. Run: python3 -m unittest discover tests"""

import contextlib
import csv
import importlib.util
import io
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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

    def test_a_near_via_warns_and_fails_nothing(self):
        def lines(x: float, paste: bool = True) -> tuple[list[str], str]:
            pad = smd("1", 0, 0, 0, 2, 2, paste=paste)
            self.footprints = [fp_at("TP1", 0, 0, 0, [pad]), via(1.44, 5, size=0.6), via(x, 0, size=0.6)]
            self.write()
            problems: list[str] = []
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                vb.check_prefab(self.hw, problems, enforce=True)
            return [p for p in problems if "via" in p], buf.getvalue()

        problems, out = lines(1.4)
        self.assertEqual(problems, [])
        self.assertIn("prefab warning: TP1 pad 1 has a via at (1.4, 0) 0.100 mm from it", out)
        self.assertNotIn("prefab warning", lines(1.45)[1])  # 0.15 mm, the limit
        self.assertNotIn("prefab warning", lines(1.4, paste=False)[1])
        problems, out = lines(1.2)  # it touches the pad: a problem, not a warning
        self.assertEqual(len(problems), 1)
        self.assertNotIn("prefab warning", out)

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

    def test_a_schematic_only_part_is_checked_too(self):
        """A part with no footprint is still bought: it needs an MPN, and JLC cannot place it, so no C-number."""
        self.part("R1", "Resistor_SMD:R_0805", "smd", {"MPN": "x", "LCSC": "C17414"})
        self.symbols.append(symbol(["J1H"], {"Value": "Housing"}, on_board="no"))
        self.symbols.append(symbol(["U9"], {"MPN": "x", "LCSC": "C7171"}, on_board="no"))
        self.write()
        parts = vb.prefab_parts(self.hw)[0] + vb.schematic_only_parts(self.hw)
        self.assertEqual(
            dict(vb.prefab_findings(parts)),
            {"J1H": "no MPN", "U9": "C-number with no footprint: JLC cannot place it"},
        )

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

    def test_an_untyped_net_tie_has_nothing_to_buy(self):
        # KiCad's NetTie-2_SMD_Pad2.0mm has no type attribute: its SMD pads, none with paste, decide it.
        self.part("NT1", "NetTie:NetTie-2_SMD_Pad2.0mm", "exclude_from_pos_files", {}, pads="smd_no_paste")
        self.part("U1", "Package_SO:SOIC-8", "exclude_from_pos_files", {}, pads="smd")
        self.part("R1", "Resistor_SMD:R_0805", "through_hole", {}, pads="smd_no_paste")
        self.write()
        parts, skipped = vb.prefab_parts(self.hw)
        self.assertEqual([p["ref"] for p in parts], ["R1"])
        self.assertEqual(skipped, [("NT1", "no pad takes paste"), ("U1", "footprint type unspecified")])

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

    def test_another_projects_instances_are_not_this_boards_parts(self):
        # The fleet's core sheet came from an "Ingredients" project: its C2 still carries that project's
        # instance, which named it C1, and it sits in the file before our C1.
        root = "66043bca-a260-4915-9fce-8a51d324c687"

        def placed(ref: str, old_ref: str, fields: dict[str, str]) -> str:
            props = "".join(f'\t\t(property "{k}" "{v}" (at 0 0 0))\n' for k, v in {"Reference": ref, **fields}.items())
            return (
                '\t(symbol (lib_id "Device:C") (at 0 0 0) (unit 1)\n'
                f"\t\t(in_bom yes) (on_board yes) (dnp no)\n{props}"
                f'\t\t(instances (project "b" (path "/{root}" (reference "{ref}") (unit 1)))\n'
                f'\t\t\t(project "Ingredients" (path "/f365b6a7-e6ac-433f-bafa-d173330fa0b6"'
                f' (reference "{old_ref}") (unit 1))))\n\t)\n'
            )

        (self.hw / "b.kicad_pro").write_text("{}\n")
        (self.hw / "b.kicad_sch").write_text(
            f'(kicad_sch (version 20260306)\n\t(uuid "{root}")\n'
            + placed("C2", "C1", {"MPN": "CL31B104KBCNNNC", "LCSC": "C24497"})
            + placed("C1", "C4", {"MPN": "CL31A226KAHNNNE", "LCSC": "C12891"})
            + ")\n"
        )
        (self.hw / "b.kicad_pcb").write_text(
            "(kicad_pcb (version 20260206)\n"
            + "".join(footprint(r, "Capacitor_SMD:C_1206", "smd") for r in ("C1", "C2"))
            + ")\n"
        )
        parts, _ = vb.prefab_parts(self.hw)
        self.assertEqual(
            [(p["ref"], p["mpn"], p["lcsc"]) for p in parts],
            [("C1", "CL31A226KAHNNNE", "C12891"), ("C2", "CL31B104KBCNNNC", "C24497")],
        )

    def test_parts_in_reference_order(self):
        for ref in ("R10", "C2", "R2", "R1"):
            self.part(ref, "Resistor_SMD:R_0805", "smd", {})
        self.assertEqual(list(self.findings()), ["C2", "R1", "R2", "R10"])

    def run_check(self, enforce: bool, aligned: bool = True) -> tuple[list[str], str]:
        """check_prefab's problems and output; aligned stands in for jlc_align's table (tests/test_jlc_align.py)."""
        self.write()
        problems: list[str] = []
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            if aligned:
                with mock.patch.object(vb, "jlc_alignment", return_value=[]):
                    vb.check_prefab(self.hw, problems, enforce=enforce)
            else:
                vb.check_prefab(self.hw, problems, enforce=enforce)
        return problems, buf.getvalue()

    def test_flag_fails_a_part_not_aligned_with_jlcs_footprint(self):
        self.part("R1", "Resistor_SMD:R_0805", "smd", {"MPN": "x", "LCSC": "C17414"})
        problems, out = self.run_check(enforce=True, aligned=False)
        self.assertEqual(len(problems), 1, out)
        self.assertIn("prefab R1 C17414 on Resistor_SMD:R_0805: not checked against JLC's footprint", problems[0])
        self.assertIn("just jlc-fetch", problems[0])
        problems, out = self.run_check(enforce=False, aligned=False)
        self.assertEqual(problems, [])
        self.assertIn("1 JLC part(s) not aligned with JLC's footprint", out)

    def test_prefab_fails_a_schematic_only_part(self):
        """--prefab checks the parts with no footprint as well as the fitted ones."""
        self.part("R1", "Resistor_SMD:R_0805", "smd", {"MPN": "x", "LCSC": "C17414"})
        self.symbols.append(symbol(["J1H"], {"Value": "Housing"}, on_board="no"))
        problems, out = self.run_check(enforce=True)
        self.assertEqual([p for p in problems if "J1H" in p], ["prefab J1H: no MPN"], out)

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


def via(x: float, y: float, size: float = 0.6, layers: str = '"F.Cu" "B.Cu"', net: str = "GND") -> str:
    return f'\t(via (at {x} {y}) (size {size}) (drill {size / 2}) (layers {layers}) (net "{net}"))\n'


def fp_at(ref: str, x: float, y: float, rot: float, pads: list[str], side: str = "F.Cu", attr: str = "") -> str:
    """A footprint at (x, y), turned rot; pads are written as given."""
    body = "".join(f"\t\t(pad {p})\n" for p in pads)
    attr_s = f"\t\t(attr {attr})\n" if attr else ""
    return (
        f'\t(footprint "Lib:{ref}" (layer "{side}") (at {x} {y} {rot})\n'
        f'\t\t(property "Reference" "{ref}" (at 0 0 0))\n{attr_s}{body}\t)\n'
    )


def smd(
    name: str,
    x: float,
    y: float,
    angle: float,
    w: float,
    h: float,
    paste: bool = True,
    shape: str = "rect",
    side: str = "F",
    net: str = "N1",
    extra: str = "",
) -> str:
    layers = f'"{side}.Cu" "{side}.Mask"' + (f' "{side}.Paste"' if paste else "")
    return f'"{name}" smd {shape} (at {x} {y} {angle}) (size {w} {h}) {extra}(layers {layers}) (net "{net}")'


class ViaInPad(unittest.TestCase):
    """Pad centres turn with the footprint by KiCad's convention, checked against the tracks of the fleet's boards:
    a pad at (1, 0) on a footprint turned 90 sits at (0, -1) from it, y pointing down. The pad's own angle in the
    file already includes the footprint's."""

    def hits(self, *items: str) -> list[tuple[str, str, bool]]:
        text = "(kicad_pcb (version 20260206)\n" + "".join(items) + ")\n"
        return [(v["ref"], v["pad"], v["paste"]) for v in vb.vias_in_pads(text)]

    def test_via_in_a_pad_with_paste(self):
        self.assertEqual(self.hits(fp_at("C1", 10, 10, 0, [smd("1", 1, 0, 0, 1, 1)]), via(11, 10)), [("C1", "1", True)])

    def test_via_in_a_pad_without_paste_is_reported_apart(self):
        pad = smd("1", 0, 0, 0, 12, 12, paste=False)
        self.assertEqual(self.hits(fp_at("HS1", 10, 10, 0, [pad]), via(13, 12)), [("HS1", "1", False)])

    def test_touching_counts_and_a_gap_does_not(self):
        pad = fp_at("C1", 0, 0, 0, [smd("1", 0, 0, 0, 2, 2)])
        self.assertEqual(len(self.hits(pad, via(1.3, 0, size=0.6))), 1)  # ring edge on the pad edge
        self.assertEqual(self.hits(pad, via(1.31, 0, size=0.6)), [])

    def test_a_gap_lists_the_near_vias_with_their_distance(self):
        text = "(kicad_pcb (version 20260206)\n" + fp_at("C1", 0, 0, 0, [smd("1", 0, 0, 0, 2, 2)]) + "{})\n"
        near = vb.vias_in_pads(text.format(via(1.4, 0, size=0.6)), 0.15)
        self.assertEqual([(v["ref"], round(v["gap"], 3)) for v in near], [("C1", 0.1)])
        self.assertEqual(vb.vias_in_pads(text.format(via(1.4, 0, size=0.6))), [])  # not asked for
        self.assertEqual(vb.vias_in_pads(text.format(via(1.45, 0, size=0.6)), 0.15), [])  # at the limit
        self.assertEqual(vb.vias_in_pads(text.format(via(1.2, 0, size=0.6)), 0.15)[0]["gap"], 0.0)

    def windowed(self, *vias: str, gap: float = 0.0, rot: float = 0) -> list[tuple[str, bool, float]]:
        """A 3.4 mm heat pad with no paste of its own and four 1.2 mm paste windows, 0.8 mm between them."""
        windows = [
            f'"" smd rect (at {x} {y} {rot}) (size 1.2 1.2) (layers "F.Paste")' for x in (-1, 1) for y in (-1, 1)
        ]
        part = fp_at("U1", 10, 10, rot, [smd("81", 0, 0, rot, 3.4, 3.4, paste=False), *windows])
        text = "(kicad_pcb (version 20260206)\n" + part + "".join(vias) + ")\n"
        return [(v["pad"], v["paste"], round(v["gap"], 3)) for v in vb.vias_in_pads(text, gap)]

    def test_a_via_between_a_heat_pads_paste_windows_takes_no_paste(self):
        self.assertEqual(self.windowed(via(10, 10, size=0.5), gap=0.15), [("81", False, 0.0)])
        self.assertEqual(self.windowed(via(10, 11, size=0.5), gap=0.15), [("81", False, 0.0)])

    def test_a_via_in_or_touching_a_paste_window_takes_paste(self):
        self.assertEqual(self.windowed(via(11, 11, size=0.5)), [("81", True, 0.0)])
        self.assertEqual(self.windowed(via(10.15, 11, size=0.5)), [("81", True, 0.0)])

    def test_a_via_near_a_paste_window_is_listed_with_its_distance(self):
        near = via(10.05, 11, size=0.5)
        self.assertEqual(self.windowed(near, gap=0.15), [("81", True, 0.1)])
        self.assertEqual(self.windowed(near), [("81", False, 0.0)])  # the order sheet asks for no gap

    def test_paste_windows_turn_with_the_footprint(self):
        self.assertEqual(self.windowed(via(10, 10, size=0.5), rot=45), [("81", False, 0.0)])
        self.assertEqual(self.windowed(via(10, 11.4, size=0.5), rot=45), [("81", True, 0.0)])

    def test_pad_centre_turns_with_the_footprint(self):
        part = fp_at("U1", 10, 10, 90, [smd("1", 1, 0, 90, 0.4, 0.4)])
        self.assertEqual(len(self.hits(part, via(10, 9, size=0.2))), 1)
        self.assertEqual(self.hits(part, via(10, 11, size=0.2)), [])  # where the other sense would put it

    def test_pad_outline_turns_with_its_angle(self):
        # A 3 x 0.4 pad at 90 runs along y.
        part = fp_at("U1", 0, 0, 90, [smd("1", 0, 0, 90, 3, 0.4)])
        self.assertEqual(len(self.hits(part, via(0, 1.2, size=0.2))), 1)
        self.assertEqual(self.hits(part, via(1.2, 0, size=0.2)), [])

    def test_bottom_side_pad(self):
        part = fp_at("U1", 10, 10, 90, [smd("1", 1, 0, 90, 0.4, 0.4, side="B")], side="B.Cu")
        self.assertEqual(self.hits(part, via(10, 9, size=0.2)), [("U1", "1", True)])

    def test_roundrect_corner_and_circle(self):
        rr = fp_at("C1", 0, 0, 0, [smd("1", 0, 0, 0, 2, 2, shape="roundrect", extra="(roundrect_rratio 0.25) ")])
        self.assertEqual(self.hits(rr, via(1.05, 1.05, size=0.2)), [])  # in the square's corner, off the round one
        self.assertEqual(len(self.hits(rr, via(0.9, 0.9, size=0.2))), 1)
        circle = fp_at("TP1", 0, 0, 0, [smd("1", 0, 0, 0, 2, 2, shape="circle")])
        self.assertEqual(self.hits(circle, via(0.9, 0.9, size=0.2)), [])

    def test_plated_hole_of_another_net(self):
        pad = smd("1", 0, 0, 0, 3, 3, net="N1")
        hole = '"1" thru_hole circle (at 0.5 0) (size 1.5 1.5) (drill 0.8) (layers "*.Cu" "*.Mask") (net "{}")'
        other = self.hits(fp_at("U1", 0, 0, 0, [pad]), fp_at("J1", 0, 0, 0, [hole.format("N2")]))
        self.assertEqual(other, [("U1", "1", True)])
        self.assertEqual(self.hits(fp_at("U1", 0, 0, 0, [pad]), fp_at("J1", 0, 0, 0, [hole.format("N1")])), [])

    def heat_pad(
        self, hole_x: float, *, side: str = "F", rot: float = 0, margin: float = 0, mask: tuple[str, ...] | None = None
    ) -> list[dict]:
        """A 3.4 mm heat pad with four paste windows and one plated hole of the part's own at (hole_x, 1), 0.3 mm drill,
        as KiCad's ThermalVias have. `mask` draws the mask opening in place of the pad's own."""
        pad = smd("81", 0, 0, rot, 3.4, 3.4, paste=False, side=side)
        windows = [
            f'"" smd rect (at {x} {y} {rot}) (size 1.2 1.2) (layers "{side}.Paste")' for x in (-1, 1) for y in (-1, 1)
        ]
        hole = f'"81" thru_hole circle (at {hole_x} 1 {rot}) (size 0.6 0.6) (drill 0.3) (layers "*.Cu") (net "N1")'
        part = fp_at("U1", 10, 10, rot, [pad if mask is None else pad.replace(f' "{side}.Mask"', ""), *windows, hole])
        for graphic in mask or ():
            part = part[: part.rindex("\t)")] + f'\t\t({graphic} (layer "{side}.Mask"))\n\t)\n'
        setup = f"\t(setup (pad_to_mask_clearance {margin}))\n"
        return vb.vias_in_pads("(kicad_pcb (version 20260206)\n" + setup + part + ")\n", 0.15)

    # The heat pad's opening in two polygons that meet at x = 1, with an island of 0.6 mm left out at (1, 1).
    ISLAND = (
        "fp_poly (pts (xy -1.7 -1.7) (xy 1 -1.7) (xy 1 0.7) (xy 0.7 0.7) (xy 0.7 1.3) (xy 1 1.3) (xy 1 1.7) "
        "(xy -1.7 1.7))",
        "fp_poly (pts (xy 1 -1.7) (xy 1.7 -1.7) (xy 1.7 1.7) (xy 1 1.7) (xy 1 1.3) (xy 1.3 1.3) (xy 1.3 0.7) "
        "(xy 1 0.7))",
    )

    def test_a_parts_own_hole_open_under_its_paste(self):
        for side in ("F", "B"):
            with self.subTest(side):
                (v,) = self.heat_pad(1, side=side)
                self.assertEqual((v["ref"], v["pad"], v["paste"], v["own"], v["gap"]), ("U1", "81", True, True, 0))
                self.assertEqual(v["what"], "plated hole of its own at (11, 11)")

    def test_a_parts_own_hole_open_beside_its_paste(self):
        (v,) = self.heat_pad(0)  # between the windows, but solder wets the whole opening
        self.assertEqual((v["paste"], v["gap"]), (True, 0))

    def test_a_parts_own_hole_under_mask_passes_with_paste_over_it(self):
        for side in ("F", "B"):
            for rot in (0, 90, 30):
                with self.subTest(side=side, rot=rot):
                    self.assertEqual(self.heat_pad(1, side=side, rot=rot, mask=self.ISLAND), [])
                    (v,) = self.heat_pad(-1, side=side, rot=rot, mask=self.ISLAND)  # no island over this one
                    self.assertEqual(v["gap"], 0)

    def test_an_opening_joined_to_a_pasted_one_counts(self):
        # The strip has no paste of its own; it touches the opening that has.
        strip = "fp_rect (start 1.7 0.5) (end 3 1.5)"
        self.assertEqual(len(self.heat_pad(2.5, mask=(*self.ISLAND, strip))), 1)
        self.assertEqual(self.heat_pad(2.5, mask=(*self.ISLAND, strip.replace("1.7", "1.9"))), [])

    def test_a_circle_opens_the_mask(self):
        self.assertEqual(len(self.heat_pad(1, mask=("fp_circle (center 0 0) (end 1.5 0)",))), 1)
        self.assertEqual(self.heat_pad(1, mask=("fp_circle (center 0 0) (end 1.1 0)",)), [])

    def test_an_island_too_small_for_the_tolerances_is_a_near_miss(self):
        small = tuple(
            p.replace("0.7 ", "0.75 ").replace(" 0.7)", " 0.75)").replace("1.3 ", "1.25 ").replace(" 1.3)", " 1.25)")
            for p in self.ISLAND
        )
        self.assertEqual([round(v["gap"], 3) for v in self.heat_pad(1, mask=small)], [0.1])

    def test_the_mask_beside_a_parts_own_hole(self):
        # The opening ends at x = 1.7, or 1.75 with the board's margin; the drill's edge is 0.15 mm from the centre.
        self.assertEqual([v["gap"] for v in self.heat_pad(1.85)], [0])
        self.assertEqual([round(v["gap"], 3) for v in self.heat_pad(1.95)], [0.1])
        self.assertEqual(self.heat_pad(2), [])
        self.assertEqual([round(v["gap"], 3) for v in self.heat_pad(2, margin=0.05)], [0.1])
        self.assertEqual(self.heat_pad(2.05, margin=0.05), [])

    def test_a_parts_own_slot_counts_by_its_width(self):
        # A USB-C socket's shield tab: a 1.7 x 0.6 mm slot along y, beside a lead pad 0.5 mm from its centre line.
        def tab(x: float, rot: float) -> list[tuple[str, str, bool]]:
            slot = f'"SH" thru_hole oval (at 0 0 {rot}) (size 1 2.1) (drill oval 0.6 1.7) (layers "*.Cu" "*.Mask")'
            return self.hits(fp_at("J1", 0, 0, rot, [smd("A1", x, 0, rot, 0.6, 1), slot]))

        for rot in (0, 90, 180):
            with self.subTest(rot):
                self.assertEqual(tab(0.9, rot), [])  # pad edge at 0.6, the slot's opening ends at 0.5
                self.assertEqual(tab(0.55, rot), [("J1", "SH", True)])  # pad edge at 0.25, slot edge at 0.3

    def test_a_parts_own_hole_in_its_pasted_pad(self):
        hole = '"1" thru_hole circle (at 0.5 0) (size 1.5 1.5) (drill 0.8) (layers "*.Cu") (net "N1")'
        self.assertEqual(self.hits(fp_at("U1", 0, 0, 0, [smd("1", 0, 0, 0, 3, 3), hole])), [("U1", "1", True)])

    def test_a_parts_own_hole_fails_only_where_jlc_solders_the_part(self):
        hole = '"9" thru_hole circle (at 0 0) (size 0.6 0.6) (drill 0.3) (layers "*.Cu") (net "N1")'
        pads = [smd("9", 0, 0, 0, 3, 3), hole]
        for lcsc, attr, fails in (("C123", "smd", True), ("hand", "smd", False), ("C123", "smd dnp", False)):
            with self.subTest(lcsc=lcsc, attr=attr), tempfile.TemporaryDirectory() as d:
                hw = Path(d)
                (hw / "b.kicad_sch").write_text("(kicad_sch (version 20260306))\n")
                fields = f'\t\t(property "MPN" "x" (at 0 0 0))\n\t\t(property "LCSC" "{lcsc}" (at 0 0 0))\n'
                part = fp_at("U1", 20, 20, 0, pads, attr=attr).replace("(at 0 0 0))\n", "(at 0 0 0))\n" + fields, 1)
                (hw / "b.kicad_pcb").write_text("(kicad_pcb (version 20260206)\n" + part + ")\n")
                problems, out = vb_check(hw, enforce=True)
                self.assertEqual(len(problems), int(fails), out)
                if fails:
                    self.assertIn(
                        "prefab U1: pad 9 has paste and a plated hole of its own at (20, 20) open in", problems[0]
                    )
                else:
                    self.assertIn("prefab info: U1 pad 9 (not soldered by JLC) has a plated hole of its own", out)

    def test_blind_via_on_the_other_side(self):
        part = fp_at("U1", 0, 0, 0, [smd("1", 0, 0, 0, 2, 2, side="B")], side="B.Cu")
        self.assertEqual(self.hits(part, via(0, 0, layers='"F.Cu" "In1.Cu"')), [])
        self.assertEqual(len(self.hits(part, via(0, 0, layers='"In2.Cu" "B.Cu"'))), 1)

    def test_paste_only_aperture_gives_its_pad_paste(self):
        tab = smd("2", 0, 0, 0, 6, 6, paste=False)
        aperture = '"" smd rect (at 1 1 0) (size 2 2) (layers "F.Paste")'
        self.assertEqual(self.hits(fp_at("Q1", 0, 0, 0, [tab, aperture]), via(2, 2)), [("Q1", "2", True)])

    def test_check_fails_on_paste_and_notes_the_rest(self):
        with tempfile.TemporaryDirectory() as d:
            hw = Path(d)
            (hw / "b.kicad_sch").write_text("(kicad_sch (version 20260306))\n")
            ready = fp_at("R1", 0, 0, 0, [smd("1", 0, 0, 0, 1, 1)], attr="smd")
            (hw / "b.kicad_pcb").write_text(
                "(kicad_pcb (version 20260206)\n"
                + ready.replace(
                    "(at 0 0 0))\n",
                    '(at 0 0 0))\n\t\t(property "MPN" "x" (at 0 0 0))\n\t\t(property "LCSC" "C17414" (at 0 0 0))\n',
                    1,
                )
                + fp_at("HS1", 50, 50, 0, [smd("1", 0, 0, 0, 12, 12, paste=False)], attr="smd exclude_from_bom")
                + via(50, 50)
                + fp_at("TP9", 70, 70, 0, [smd("1", 0, 0, 0, 1, 1)])
                + via(70, 70)
                + ")\n"
            )
            problems, out = vb_check(hw, enforce=True)
            self.assertEqual(len(problems), 1, out)
            self.assertIn("prefab TP9: pad 1 has paste and a via at (70, 70)", problems[0])
            self.assertIn("prefab info: HS1 pad 1 (no paste) has a via at (50, 50)", out)
            problems, out = vb_check(hw, enforce=False)
            self.assertEqual(problems, [])
            self.assertIn("1 via(s) in pads with paste", out)


def vb_check(hw: Path, enforce: bool) -> tuple[list[str], str]:
    problems: list[str] = []
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), mock.patch.object(vb, "jlc_alignment", return_value=[]):
        vb.check_prefab(hw, problems, enforce=enforce)
    return problems, buf.getvalue()


def tht(
    name: str = "1",
    shape: str = "circle",
    size: str = "2 2",
    drill: str = "1",
    at: str = "0 0",
    net: str = "N1",
    extra: str = "",
) -> str:
    net_s = f' (net "{net}")' if net else ""
    return f'"{name}" thru_hole {shape} (at {at}) (size {size}) (drill {drill}) (layers "*.Cu" "*.Mask"){net_s} {extra}'


class HoleRing(unittest.TestCase):
    def board(self, *pads: str, layers: int = 2, copper: tuple[float, float] | None = (0.035, 0.035), **at) -> str:
        names = ["F.Cu", *(f"In{i}.Cu" for i in range(1, layers - 1)), "B.Cu"]
        table = "".join(f'({i} "{n}" signal)' for i, n in enumerate([*names, "F.Mask", "B.Mask"]))
        stack = "".join(
            f'(layer "{n}" (type "copper") (thickness {t}))'
            for n, t in zip(("F.Cu", "B.Cu"), copper or (), strict=False)
        )
        setup = f"(setup (stackup {stack}))" if copper else "(setup)"
        part = fp_at(at.get("ref", "J1"), 10, 20, at.get("rot", 0), list(pads), attr=at.get("attr", ""))
        return f"(kicad_pcb (version 20260206) (layers {table}) {setup}\n{part})\n"

    def levels(self, *pads: str, **kwargs) -> list[str]:
        return [level for level, _, _ in vb.hole_rings(self.board(*pads, **kwargs))]

    def ring(self, ring: float, **kwargs) -> list[str]:
        return self.levels(tht(size=f"{1 + 2 * ring:.4f} {1 + 2 * ring:.4f}"), **kwargs)

    def test_two_layers(self):
        self.assertEqual(self.ring(0.175), ["error"])
        self.assertEqual(self.ring(0.18), ["note"])
        self.assertEqual(self.ring(0.249), ["note"])
        self.assertEqual(self.ring(0.25), [])

    def test_more_layers(self):
        self.assertEqual(self.ring(0.149, layers=4), ["error"])
        self.assertEqual(self.ring(0.15, layers=4), ["note"])
        self.assertEqual(self.ring(0.199, layers=4), ["note"])
        self.assertEqual(self.ring(0.2, layers=4), [])

    def test_two_oz_has_one_figure_whatever_the_layers(self):
        for layers in (2, 4):
            self.assertEqual(self.ring(0.25, copper=(0.07, 0.07), layers=layers), ["error"])
            self.assertEqual(self.ring(0.254, copper=(0.07, 0.07), layers=layers), [])

    def test_the_heavier_side_counts(self):
        self.assertEqual(self.ring(0.25, copper=(0.035, 0.07)), ["error"])
        self.assertEqual(self.ring(0.25, copper=(0.07, 0.035)), ["error"])

    def test_the_message_names_the_copper_weight(self):
        for copper, words in ((0.07, "2 layers, 2 oz"), (0.105, "over 1 oz, taken as 2 oz")):
            found = vb.hole_rings(self.board(tht(size="1.3 1.3"), copper=(copper, copper)))
            self.assertIn(f"{words})", found[0][2])

    def test_no_stackup_is_taken_as_one_oz_and_said(self):
        self.assertEqual(self.ring(0.25, copper=None), [])
        found = vb.hole_rings(self.board(tht(size="1.3 1.3"), copper=None))
        self.assertIn("no stackup, taken as 1 oz", found[0][2])

    def test_the_narrow_side_counts(self):
        self.assertEqual(self.levels(tht(shape="oval", size="1.3 3")), ["error"])
        self.assertEqual(self.levels(tht(shape="rect", size="3 1.3")), ["error"])
        self.assertEqual(self.levels(tht(shape="oval", size="1.6 3")), [])

    def test_a_slot_along_either_axis(self):
        self.assertEqual(self.levels(tht(shape="oval", size="1.6 2.6", drill="oval 1 2")), [])
        self.assertEqual(self.levels(tht(shape="oval", size="1.6 2.3", drill="oval 1 2")), ["error"])
        self.assertEqual(self.levels(tht(shape="oval", size="2.3 1.6", drill="oval 2 1")), ["error"])
        self.assertEqual(self.levels(tht(shape="oval", size="2.6 1.6", drill="oval 2 1")), [])

    def test_a_slot_in_a_round_pad_is_nearest_at_its_ends(self):
        # The slot's ends are round, so 0.3 mm is left at them and more beside them.
        self.assertEqual(self.levels(tht(size="2.6 2.6", drill="oval 1 2")), [])
        self.assertEqual(self.levels(tht(size="2.3 2.3", drill="oval 1 2")), ["error"])

    def test_the_drill_offset_counts_on_either_side(self):
        for offset in ("0.15 0", "-0.15 0", "0 0.15", "0 -0.15"):
            self.assertEqual(self.levels(tht(size="1.6 1.6", drill=f"1 (offset {offset})")), ["error"], offset)
            slot = f"oval 2 1 (offset {offset})" if offset.endswith(" 0") else f"oval 1 2 (offset {offset})"
            size = "2.6 1.6" if offset.endswith(" 0") else "1.6 2.6"
            self.assertEqual(self.levels(tht(shape="oval", size=size, drill=slot)), ["error"], offset)
        # Along a long pad it costs nothing.
        self.assertEqual(self.levels(tht(shape="oval", size="1.6 3", drill="1 (offset 0 0.6)")), [])

    def test_a_rounded_corner_counts(self):
        def corner(shape: str, extra: str = "") -> list[str]:
            return self.levels(tht(shape=shape, size="2 2", drill="1 (offset 0.24 0.24)", extra=extra))

        self.assertEqual(corner("rect"), [])
        self.assertEqual(corner("roundrect", "(roundrect_rratio 0.25)"), [])
        self.assertEqual(corner("roundrect", "(roundrect_rratio 0.5)"), ["error"])

    def test_a_hole_past_its_pad_has_no_ring(self):
        self.assertIn("ring 0.000 mm", vb.hole_rings(self.board(tht(size="0.9 0.9")))[0][2])

    def test_a_custom_pad_by_its_anchor(self):
        def custom(size: str, anchor: str = "circle", drill: str = "1") -> list[tuple[str, str, str]]:
            extra = f"(options (clearance outline) (anchor {anchor}))"
            return vb.hole_rings(self.board(tht(shape="custom", size=size, drill=drill, extra=extra)))

        self.assertEqual(custom("1.6 1.6"), [])
        self.assertEqual(custom("2 2", "rect", "1 (offset 0.24 0.24)"), [])
        self.assertEqual(len(custom("2 2", "circle", "1 (offset 0.24 0.24)")), 1)
        (level, _, msg) = custom("1.2 1.2")[0]
        self.assertEqual(level, "note")
        self.assertIn("not measured", msg)

    def test_shapes_it_cannot_measure_are_noted(self):
        for shape, extra in (
            ("trapezoid", "(rect_delta 0 0.5)"),
            ("roundrect", "(roundrect_rratio 0.1) (chamfer_ratio 0.2) (chamfer top_left)"),
            ("circle", '(padstack (mode front_inner_back) (layer "B.Cu" (size 1.1 1.1)))'),
        ):
            found = vb.hole_rings(self.board(tht(shape=shape, size="3 3", extra=extra)))
            self.assertEqual([f[0] for f in found], ["note"], shape)
            self.assertIn("not measured", found[0][2])

    def test_a_pad_left_out_on_the_outer_layers_is_noted(self):
        def found(extra: str) -> list[str]:
            return [msg for _, _, msg in vb.hole_rings(self.board(tht(size="2 2", extra=extra)))]

        for extra in (
            "(remove_unused_layers yes)",
            "(remove_unused_layers)",
            "(remove_unused_layers yes) (keep_end_layers no)",
        ):
            (msg,) = found(extra)
            self.assertIn("ring not measured (pad left out on unused outer layers)", msg)
        for extra in ("(remove_unused_layers no)", "(remove_unused_layers yes) (keep_end_layers yes)"):
            self.assertEqual(found(extra), [])

    def heat(self, pad: str = "", net: str = "GND", number: str = "9", via_net: str = "GND", **kwargs) -> list[str]:
        """A hole with a 0.1 mm ring, 1 mm off centre, in a 3 x 1 mm SMD pad unless `pad` says otherwise."""
        hole = tht("9", size="0.5 0.5", drill=kwargs.pop("drill", "0.3"), at=kwargs.pop("at", "1 0"), net=via_net)
        bigger = pad or smd(number, 0, 0, kwargs.get("rot", 0), 3, 1, net=net)
        if not net:
            bigger = bigger.replace(' (net "")', "")
        return self.levels(hole, bigger, **kwargs)

    def test_a_heat_via_does_not_count(self):
        self.assertEqual(self.heat(), [])
        self.assertEqual(self.heat(rot=90), [])  # the pad's angle in the file includes the footprint's
        self.assertEqual(self.heat(net="", via_net=""), [])

    def test_a_heat_via_in_a_turned_footprint(self):
        """The far end of the pad, so a wrong sign or the footprint's angle left out moves the hole off it."""
        for rot in (30, 45, -30, 200):
            self.assertEqual(self.heat(at=f"1 0 {rot}", rot=rot), [], rot)
            self.assertEqual(self.heat(at=f"1 0.6 {rot}", rot=rot), ["note"], rot)  # its edge is in the pad
            self.assertEqual(self.heat(at=f"1 0.7 {rot}", rot=rot), ["error"], rot)  # beside it
        # A pad turned on its footprint: 45 in a footprint at 30 is 75 in the file.
        turned = smd("9", 0, 0, 75, 3, 1, net="GND")
        self.assertEqual(self.heat(pad=turned, at="0.7 -0.7 30", rot=30), [])
        self.assertEqual(self.heat(pad=turned, at="0.7 0.7 30", rot=30), ["error"])

    def test_a_hole_that_may_be_a_heat_via_is_noted(self):
        def found(at: str = "1.3 0", **kwargs) -> list[tuple[str, str, str]]:
            hole = tht("9", size="0.5 0.5", drill=kwargs.get("drill", "0.3"), at=at, net="GND")
            pad = kwargs.get("pad") or smd("9", 0, 0, 0, 3, 1, net="GND")
            return vb.hole_rings(self.board(hole, pad))

        custom = smd("9", 0, 0, 0, 0.2, 0.2, net="GND", shape="custom", extra="(options (anchor rect))")
        for case in ({}, {"at": "1.6 0"}, {"at": "2 2", "pad": custom}):
            ((level, _, msg),) = found(**case)
            self.assertEqual(level, "note", case)
            self.assertIn("ring 0.100 mm, JLC's minimum is 0.18 mm (2 layers, 1 oz); may be a heat via", msg)
        self.assertEqual(found(at="1.7 0")[0][0], "error")
        self.assertEqual(found(drill="0.45")[0][0], "error")
        self.assertEqual(found(at="2 2", pad=custom.replace("GND", "VIN"))[0][0], "error")

    def test_a_custom_heat_pad_holds_a_via_only_by_its_anchor(self):
        def pad(anchor: str) -> str:
            return smd("9", 0, 0, 0, 3, 3, net="GND", shape="custom", extra=f"(options (anchor {anchor}))")

        self.assertEqual(self.heat(pad=pad("rect"), at="1.1 1.1"), [])
        self.assertEqual(self.heat(pad=pad("circle"), at="1.1 1.1"), ["note"])

    def test_a_heat_vias_own_ring_on_the_far_side(self):
        def found(size: float, *pads: str) -> list[tuple[str, str, str]]:
            hole = tht("9", size=f"{size} {size}", drill="0.3", net="GND")
            return vb.hole_rings(self.board(hole, *pads))

        front, back = smd("9", 0, 0, 0, 3, 3, net="GND"), smd("9", 0, 0, 0, 3, 3, net="GND", side="B")
        self.assertEqual(found(0.5, front), [])
        ((level, _, msg),) = found(0.48, front)
        self.assertEqual(level, "note")
        self.assertIn("heat via with a ring of 0.090 mm on B.Cu, under 0.1 mm", msg)
        self.assertIn("on F.Cu", found(0.48, back)[0][2])
        self.assertEqual(found(0.48, front, back), [])

    def test_a_small_hole_that_is_no_heat_via_counts(self):
        self.assertEqual(self.levels(tht(size="0.5 0.5", drill="0.3")), ["error"])  # no bigger pad
        self.assertEqual(self.heat(net="VIN"), ["error"])
        self.assertEqual(self.heat(net="", via_net="", number="1"), ["error"])
        self.assertEqual(self.heat(at="0 1"), ["error"])  # beside it
        self.assertEqual(self.heat(pad=smd("9", 0, 0, 0, 3, 1, net="GND").replace('"F.Cu" ', "")), ["error"])
        self.assertEqual(self.heat(pad=tht("9", shape="rect", size="3 1", drill="0.4", net="GND")), ["error"])

    def test_a_leads_hole_in_an_smd_pad_counts(self):
        self.assertEqual(self.heat(drill="0.4"), ["note"])  # a heat via, with 0.05 mm of its own on the back
        self.assertEqual(self.heat(drill="0.45"), ["error"])
        self.assertEqual(self.heat(drill="oval 0.3 0.4"), ["error"])

    def test_unfitted_parts_count_and_npth_and_vias_do_not(self):
        thin = tht(size="1.2 1.2")
        self.assertEqual(self.levels(thin, attr="through_hole dnp exclude_from_bom"), ["error"])
        self.assertEqual(self.levels(thin.replace("thru_hole", "np_thru_hole")), [])
        self.assertEqual(vb.hole_rings("(kicad_pcb " + via(0, 0) + ")"), [])

    def test_holes_are_grouped_by_part_and_ring(self):
        pads = [tht(str(i), size="1.2 1.2") for i in range(1, 9)] + [tht("9", size="1.4 1.4")]
        found = vb.hole_rings(self.board(*pads))
        self.assertEqual([(level, part) for level, part, _ in found], [("error", "J1"), ("note", "J1")])
        self.assertTrue(
            found[0][2].startswith("8 plated hole(s), pad 1, 2, 3, 4, 5, 6 ...: ring 0.100 mm"), found[0][2]
        )
        self.assertIn("(2 layers, 1 oz)", found[0][2])

    def test_a_part_with_no_reference_goes_by_its_footprint(self):
        text = self.board(tht(size="1.2 1.2"), ref="SSOP").replace('"Reference" "SSOP"', '"Reference" ""')
        self.assertEqual(vb.hole_rings(text)[0][1], "SSOP")

    def test_check_fails_below_the_minimum_and_notes_the_rest(self):
        with tempfile.TemporaryDirectory() as d:
            hw = Path(d)
            (hw / "b.kicad_sch").write_text("(kicad_sch (version 20260306))\n")

            def check(size: str, enforce: bool) -> tuple[list[str], str]:
                (hw / "b.kicad_pcb").write_text(self.board(tht(size=size), attr="exclude_from_bom"))
                return vb_check(hw, enforce)

            problems, out = check("1.3 1.3", True)
            self.assertEqual(len(problems), 1, out)
            self.assertIn("prefab J1: 1 plated hole(s), pad 1: ring 0.150 mm, JLC's minimum is 0.18 mm", problems[0])
            problems, out = check("1.4 1.4", True)
            self.assertEqual(problems, [])
            self.assertIn("prefab note: J1: 1 plated hole(s), pad 1: ring 0.200 mm, JLC recommends 0.25 mm", out)
            problems, out = check("1.3 1.3", False)
            self.assertEqual(problems, [])
            self.assertIn("1 part(s) with a hole's copper ring below JLC's minimum", out)
            self.assertIn("are ready to order", check("1.4 1.4", False)[1])


def pin(mpn: str, width: str = "", thickness: str = "", **kwargs) -> dict[str, str]:
    diagonal = f"{math.hypot(float(width or 0), float(thickness or 0)):.3f}"
    row = {"mpn": mpn, "pads": "", "solders": "", "width_mm": width, "thickness_mm": thickness}
    return {**row, "diagonal_mm": diagonal, "basis": "sheet", "maker_hole_mm": "", **kwargs}


class PinFit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hw = Path(tmp.name)

    def fits(
        self, *pads: str, table: list[dict] | None = None, attr: str = "through_hole", fields=None, dnp: str = "no"
    ) -> tuple[list[tuple[str, str, str]], list[str]]:
        fields = {"MPN": "P1"} if fields is None else fields
        (self.hw / "b.kicad_sch").write_text("(kicad_sch\n" + symbol(["J1"], fields, dnp=dnp) + ")\n")
        (self.hw / "b.kicad_pcb").write_text("(kicad_pcb\n" + fp_at("J1", 5, 5, 0, list(pads), attr=attr) + ")\n")
        return vb.pin_fits(self.hw, table)

    def levels(self, drill: str, width: str, thickness: str = "", **kwargs) -> list[str]:
        found, unknown = self.fits(tht(size="4 4", drill=drill), table=[pin("P1", width, thickness, **kwargs)])
        self.assertEqual(unknown, [])
        return [level for level, _, _ in found]

    def test_a_round_pin_against_the_hole_at_its_smallest(self):
        self.assertEqual(self.levels("1", "0.92"), [])
        self.assertEqual(self.levels("1", "0.921"), ["error"])

    def test_a_flat_pin_by_its_diagonal(self):
        self.assertEqual(self.levels("0.8", "0.75", "0.40"), ["error"])  # 0.85 mm across, 0.72 mm hole
        self.assertEqual(self.levels("0.94", "0.75", "0.40"), [])
        self.assertEqual(self.levels("0.92", "0.75", "0.40"), ["error"])
        self.assertEqual(self.levels("1", "0.40", "0.95"), ["error"])  # thicker than the hole

    def test_a_blade_in_a_slot(self):
        # The barrel jack: the round ends leave 2.87 mm of a 3 x 1 mm slot to a blade 0.3 mm thick.
        for slot in ("oval 3 1", "oval 1 3"):
            self.assertEqual(self.levels(slot, "2.86", "0.3"), [], slot)
            self.assertEqual(self.levels(slot, "2.88", "0.3"), ["error"], slot)
            self.assertEqual(self.levels(slot, "0.3", "2.86"), [], slot)
        self.assertEqual(self.levels("oval 3 1", "2.05", "0.9"), [])  # the straight length and what the ends add
        self.assertEqual(self.levels("oval 3 1", "2.6", "0.9"), ["error"])
        self.assertEqual(self.levels("oval 3 1", "1.5", "0.93"), ["error"])  # thicker than the slot is wide
        self.assertEqual(self.levels("oval 3 1", "0.92"), [])
        self.assertEqual(self.levels("oval 3 1", "0.93"), ["error"])  # a round pin

    def test_only_a_makers_sheet_fails(self):
        for basis in ("push fit", "model", "drawn", "sister"):
            self.assertEqual(self.levels("1", "1", basis=basis), ["note"], basis)

    def test_the_message(self):
        table = [pin("P1", "0.75", "0.40", maker_hole_mm="1.02")]
        found, _ = self.fits(tht("1", drill="0.8"), tht("2", drill="0.8"), table=table)
        want = (
            "2 plated hole(s), pad 1, 2: hole 0.8 mm, 0.720 mm at JLC's -0.08 mm, for a pin of 0.75 x 0.40 mm, "
            "0.850 mm across (P1, maker's sheet size; the maker asks for 1.02 mm)"
        )
        self.assertEqual(found, [("error", "J1", want)])
        found, _ = self.fits(tht("1", drill="oval 3 1"), table=[pin("P1", "3.1", "0.3")])
        self.assertIn(
            "slot 3 x 1 mm, room for 2.870 mm at JLC's -0.08 mm, for a pin of 3.10 x 0.30 mm (P1", found[0][2]
        )

    def test_pins_by_pad_number(self):
        table = [pin("P1", "1.5", pads="1 G1"), pin("P1", "0.5")]
        found, _ = self.fits(*(tht(n) for n in ("1", "2", "G1", "G")), table=table)
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0][2].startswith("2 plated hole(s), pad 1, G1:"))
        # A row for some pads leaves the others unknown.
        found, unknown = self.fits(tht("1"), tht("2"), tht("3"), table=table[:1])
        self.assertEqual((len(found), unknown), (1, ["P1 (J1 pad 2/3)"]))
        self.assertEqual(self.fits(tht("1"), tht("2"), tht("2"), table=table[:1])[1], ["P1 (J1 pad 2)"])
        self.assertEqual(self.fits(tht("1"), tht("2"), table=[])[1], ["P1 (J1)"])

    def test_a_pattern_and_an_exact_row(self):
        table = [pin("P*", "1.5"), pin("P1", "0.5")]
        self.assertEqual(self.fits(tht(), table=table)[0], [])
        self.assertEqual(len(self.fits(tht(), table=table, fields={"MPN": "P2"})[0]), 1)
        self.assertEqual(self.fits(tht(), table=table, fields={"MPN": "Q"})[1], ["Q (J1)"])

    def test_a_module_has_its_sockets_pins(self):
        table = [pin("1182", solders="PPTC081"), pin("PPTC*", "1.5"), pin("PRPC*", "0.5")]
        found, _ = self.fits(tht(), table=table, fields={"MPN": "1182"})
        self.assertIn("(PPTC081, maker's sheet size)", found[0][2])
        # The symbol's Socket field wins.
        self.assertEqual(self.fits(tht(), table=table, fields={"MPN": "1182", "Socket": "PRPC008"}), ([], []))
        self.assertEqual(self.fits(tht(), table=table, fields={"MPN": "1182", "Socket": "X"})[1], ["X (J1)"])

    def test_what_is_not_checked(self):
        table = [pin("P1", "1.5")]
        self.assertEqual(self.fits(tht(), table=table, attr="through_hole dnp"), ([], []))
        self.assertEqual(self.fits(tht(), table=table, dnp="yes"), ([], []))
        self.assertEqual(self.fits(tht(), table=table, fields={}), ([], []))
        self.assertEqual(self.fits(tht().replace("thru_hole", "np_thru_hole"), table=table), ([], []))
        self.assertEqual(self.fits(smd("1", 0, 0, 0, 3, 3), tht(size="0.5 0.5", drill="0.3"), table=table), ([], []))
        self.assertEqual(len(self.fits(tht(size="0.5 0.5", drill="0.3"), table=table)[0]), 1)

    def test_check_fails_notes_and_names_the_unknown(self):
        def check(mpn: str, drill: str, enforce: bool = True) -> tuple[list[str], str]:
            self.fits(tht(size="3 3", drill=drill), fields={"MPN": mpn})
            return vb_check(self.hw, enforce)

        problems, out = check("PPTC081LFBN-RC", "0.8")  # the table in data/
        self.assertEqual(len(problems), 1, out)
        self.assertIn("prefab J1: 1 plated hole(s), pad 1: hole 0.8 mm", problems[0])
        problems, out = check("PPTC081LFBN-RC", "0.8", enforce=False)
        self.assertEqual(problems, [])
        self.assertIn("1 with a pin too large for its hole", out)
        self.assertEqual(check("PPTC081LFBN-RC", "1.02")[0], [])
        problems, out = check("1715721", "1.3")
        self.assertEqual(problems, [])
        self.assertIn("prefab note: J1: 1 plated hole(s), pad 1: hole 1.3 mm", out)
        problems, out = check("NOT-FILED", "0.8")
        self.assertEqual(problems, [])
        self.assertIn("1 part(s) with a hole whose pin size is not in the table: NOT-FILED (J1)", out)

    def test_a_kinked_leg_is_noted(self):
        """The shield legs of PJ-063AH, 0.7 mm over the kink, in the maker's own 2.5 x 1.0 mm slot."""
        pads = [tht(n, size="4 4", drill=d) for n, d in (("1", "oval 3 1"), ("2", "oval 2.3 1"), ("MP", "oval 1 2.5"))]
        found, unknown = self.fits(*pads, fields={"MPN": "PJ-063AH"})
        self.assertEqual(([f[:2] for f in found], unknown), ([("note", "J1")], []))
        self.assertIn("pad MP: slot 2.5 x 1 mm, room for 2.097 mm", found[0][2])
        self.assertIn("(PJ-063AH, push fit, maker's sheet size; the maker asks for 2.5 x 1.0 mm)", found[0][2])


class PinTable(unittest.TestCase):
    def setUp(self):
        with vb.PIN_TABLE.open(encoding="utf-8", newline="") as f:
            self.rows = list(csv.DictReader(f))

    def test_each_row_is_whole(self):
        seen = set()
        for row in self.rows:
            with self.subTest(row["mpn"], pads=row["pads"]):
                self.assertNotIn(None, row)  # an unquoted comma makes a column with no name
                self.assertNotIn((row["mpn"], row["pads"]), seen)
                seen.add((row["mpn"], row["pads"]))
                if row["solders"]:
                    self.assertTrue(vb.pin_rows(row["mpn"], self.rows)[1])
                    self.assertEqual(row["width_mm"] + row["thickness_mm"] + row["diagonal_mm"] + row["basis"], "")
                    continue
                self.assertIn(row["basis"], vb.PIN_BASIS)
                self.assertTrue(row["source"])
                across = math.hypot(float(row["width_mm"]), float(row["thickness_mm"] or 0))
                self.assertEqual(row["diagonal_mm"], f"{across:.3f}")

    def test_the_rows_found(self):
        for mpn, name, width in (
            ("1182", "PPTC081LFBN-RC", "0.75"),
            ("A000005", "PPTC151LFBN-RC", "0.75"),
            ("0001.2515", "3517", "1.524"),
            ("2.54-2*8P", "2.54-2*8P", "0.64"),
            ("PREC005SAAN-RC", "PREC005SAAN-RC", "0.64"),
            ("B4B-XH-A(LF)(SN)", "B4B-XH-A(LF)(SN)", "0.64"),
            ("PEC03SAAN", "PEC03SAAN", "0.64"),
            ("PEC36DAAN", "PEC36DAAN", "0.64"),
        ):
            found, rows = vb.pin_rows(mpn, self.rows)
            self.assertEqual((found, rows[0]["width_mm"]), (name, width))

    def test_a_pattern_takes_no_other_makers_part(self):
        for encoder in ("PEC11R-4215F-S0024", "PEC12R-4222F-S0024", "PEC16-4220F-S0024"):
            self.assertEqual(vb.pin_rows(encoder, self.rows)[1], [], encoder)

    def test_the_two_way_xh_header_has_its_own_hole(self):
        holes = [vb.pin_rows(f"B{n}B-XH-A(LF)(SN)", self.rows)[1][0]["maker_hole_mm"] for n in (2, 3, 12)]
        self.assertEqual(holes, ["1.0 +/-0.05", "0.9 +0.1", "0.9 +0.1"])


STAMP_TEXT = """\t(gr_text "${SOURCE_STAMP}"
\t\t(at 140 62 90)
\t\t(layer "%s")
\t\t(uuid "0e7a1d2c-0000-4000-8000-0000000000a1")
\t\t(effects
\t\t\t(font
\t\t\t\t(size 1.2 1.2)
\t\t\t\t(thickness 0.18)
\t\t\t)
\t\t)
\t)
"""


class SourceStamp(unittest.TestCase):
    """Check 12: the silkscreen carries ${SOURCE_STAMP}, in KiCad 10's gr_text layout. Advisory for now."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.hw = Path(self.tmp.name) / "hardware"
        self.hw.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def board(self, body: str) -> None:
        (self.hw / "b.kicad_pcb").write_text("(kicad_pcb\n\t(version 20260206)\n" + body + ")\n")

    def advisory(self) -> str:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            vb.check_source_stamp(self.hw)
        return buf.getvalue()

    def test_stamp_on_either_silkscreen_passes(self):
        for layer in ("F.SilkS", "B.SilkS"):
            with self.subTest(layer):
                self.board(STAMP_TEXT % layer)
                self.assertEqual(self.advisory(), "")

    def test_stamp_in_two_runs_passes(self):
        """A narrow board prints the path run and the revision run apart, even on opposite sides."""
        path = (STAMP_TEXT % "F.SilkS").replace("${SOURCE_STAMP}", "${SOURCE_STAMP_PATH}")
        rev = (STAMP_TEXT % "B.SilkS").replace("${SOURCE_STAMP}", "${SOURCE_STAMP_REV}")
        self.board(path + rev)
        self.assertEqual(self.advisory(), "")

    def test_one_run_alone_is_reported(self):
        for present, missing in (("SOURCE_STAMP_PATH", "SOURCE_STAMP_REV"), ("SOURCE_STAMP_REV", "SOURCE_STAMP_PATH")):
            with self.subTest(present):
                self.board((STAMP_TEXT % "F.SilkS").replace("${SOURCE_STAMP}", f"${{{present}}}"))
                self.assertIn(f"prefab (advisory): ${{{present}}} with no ${{{missing}}}", self.advisory())

    def test_stamp_within_other_text_passes(self):
        self.board((STAMP_TEXT % "F.SilkS").replace('"${SOURCE_STAMP}"', '"src: ${SOURCE_STAMP}"'))
        self.assertEqual(self.advisory(), "")

    def test_stamp_off_the_silkscreen_is_reported(self):
        """On copper or a fab layer it is not printed as the silkscreen the board is identified by."""
        for layer in ("F.Cu", "F.Fab", "Dwgs.User"):
            with self.subTest(layer):
                self.board(STAMP_TEXT % layer)
                self.assertIn("prefab (advisory): no ${SOURCE_STAMP}", self.advisory())

    def test_other_silkscreen_text_is_not_a_stamp(self):
        self.board((STAMP_TEXT % "F.SilkS").replace("${SOURCE_STAMP}", "G3 r1 11-2026"))
        self.assertIn("no ${SOURCE_STAMP}", self.advisory())

    def test_missing_stamp_never_fails_the_board(self):
        """Advisory with or without --prefab until boards carry the text: the run still passes."""
        self.board("")
        for argv in ([], ["--prefab"]):
            with self.subTest(argv=argv):
                problems: list[str] = []
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf), mock.patch.object(vb, "jlc_alignment", return_value=[]):
                    vb.check_prefab(self.hw, problems, enforce=bool(argv))
                    vb.check_source_stamp(self.hw)
                self.assertFalse([p for p in problems if "SOURCE_STAMP" in p])
                self.assertIn("prefab (advisory): no ${SOURCE_STAMP}", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
