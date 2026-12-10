"""Tests for the board KiBot templates. Run: python3 -m unittest discover tests"""

import re
import unittest
from pathlib import Path

import yaml

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
CONFIGS = ["config.kibot.2layer.yaml", "config.kibot.4layer.yaml"]
JLC = {"jlc_zip", "jlc_bom", "jlc_cpl", "hand_assembly"}


def documents(name: str) -> list[dict]:
    """The config, then its default definitions: two YAML documents in one file."""
    return list(yaml.safe_load_all((TEMPLATES / name).read_text()))


def outputs(name: str) -> dict[str, dict]:
    return {o["name"]: o for o in documents(name)[0]["outputs"]}


def make_targets() -> dict[str, list[str]]:
    """The KiBot output names of each Makefile target that makes outputs: the words after `-d $(OUT_DIR)`.
    The erc and drc targets name a preflight to skip and make no outputs."""
    text = (TEMPLATES / "hardware.Makefile").read_text()
    out = {}
    for m in re.finditer(r"^(\w+):\n((?:\t.*\n)+)", text, re.M):
        recipe = m.group(2).replace("\\\n", " ")
        words = recipe.split("-d $(OUT_DIR)", 1)[1].split() if "-d $(OUT_DIR)" in recipe else []
        if words and not words[0].startswith("-"):
            out[m.group(1)] = words
    return out


class KiBotTemplates(unittest.TestCase):
    def test_every_make_target_output_is_defined(self):
        targets = make_targets()
        self.assertEqual(set(targets), {"sch_fab", "pcb_fab", "erc_and_fab", "drc_and_fab"})
        self.assertLessEqual(JLC, set(targets["pcb_fab"]))
        for cfg in CONFIGS:
            names = set(outputs(cfg))
            for target, outs in targets.items():
                with self.subTest(cfg=cfg, target=target):
                    self.assertLessEqual(set(outs), names)

    def test_jlc_outputs_are_the_same_in_both_configs(self):
        two, four = outputs(CONFIGS[0]), outputs(CONFIGS[1])
        for name in JLC | {"jlc_gerbers", "jlc_drill"}:
            with self.subTest(name=name):
                self.assertEqual(two[name], four[name])

    def test_jlc_file_names_are_their_own(self):
        # Site staging flattens the artifact by file name, first match wins.
        names = {o: outputs(CONFIGS[0])[o]["options"]["output"] for o in JLC}
        self.assertEqual(
            names,
            {
                "jlc_zip": "@BOARD@_JLC_gerbers.%x",
                "jlc_bom": "@BOARD@_JLC_BOM.%x",
                "jlc_cpl": "@BOARD@_JLC_CPL.%x",
                "hand_assembly": "@BOARD@_hand_assembly.%x",
            },
        )

    def test_board_name_comes_from_the_makefile(self):
        # Two boards' files never share a name: the Makefile passes the repo name, and the config falls back to
        # the KiCad file name when run without it.
        for cfg in CONFIGS:
            with self.subTest(cfg=cfg):
                self.assertEqual(documents(cfg)[1], {"definitions": {"BOARD": "%f"}})
        mk = (TEMPLATES / "hardware.Makefile").read_text()
        self.assertRegex(mk, r"(?m)^EXTRA_OPS=.* -E BOARD=\$\(BOARD\)")
        self.assertIn("$(GITHUB_REPOSITORY)", mk)

    def test_jlc_bom_has_one_line_per_lcsc_number(self):
        self.assertEqual(outputs(CONFIGS[0])["jlc_bom"]["options"]["group_fields"], ["LCSC", "value"])

    def test_cpl_holds_the_bom_parts_with_jlc_rotations(self):
        out = outputs(CONFIGS[0])
        cpl, bom = out["jlc_cpl"]["options"], out["jlc_bom"]["options"]
        self.assertEqual(cpl["pre_transform"], "_rot_footprint_jlcpcb")
        self.assertIn(cpl["exclude_filter"], bom["exclude_filter"])
        self.assertFalse(cpl["only_smd"])
        # The CPL and the Gerbers share an origin.
        self.assertEqual(cpl["use_aux_axis_as_origin"], out["jlc_gerbers"]["options"]["use_aux_axis_as_origin"])


if __name__ == "__main__":
    unittest.main()
