"""Tests for scripts/stage_board_site.py. Run: python3 -m unittest discover tests"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("stage_board_site", ROOT / "scripts" / "stage_board_site.py")
assert SPEC is not None and SPEC.loader is not None
stage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stage)

HUB = "https://feastorg.github.io/hardware/Slice_X/"


def write(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def target(page: Path) -> str:
    """The URL a staged redirect page points at."""
    text = page.read_text()
    return text.split('rel="canonical" href="', 1)[1].split('"', 1)[0]


class StageBoardSite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.art, self.docs, self.case, self.out = t / "art", t / "docs", t / "case", t / "site"
        # The kibot-site artifact, as KiBot lays it out.
        for f in (
            "Schematic.pdf",
            "PCB.pdf",
            "kibot.log",
            "BoM/BREAD_Slice-bom.html",
            "BoM/BREAD_Slice-ibom.html",
            "Images/board_top.png",
            "Images/board_bottom.png",
            "Gerbers/board-F_Cu.gbr",
        ):
            write(self.art / f)
        self.config = write(
            self.docs / "kibot" / "config.kibot.site.yml",
            "artifacts:\n  - Schematic.pdf\n  - PCB.pdf\n  - kibot.log\n  - BoM/*.html\n"
            "images:\n  - board_top.png\n  - board_bottom.png\n",
        )
        write(self.docs / "_config.yml")
        write(self.docs / "index.md", "# Welcome\n")
        write(self.docs / "README.md", "# docs\n")
        write(self.docs / "architecture.md", "---\ntitle: Architecture\n---\n# Architecture\n")
        write(self.docs / "firmware" / "index.md", "---\ntitle: Firmware\npermalink: /firmware/\n---\nText\n")
        write(self.docs / "bench" / "README.md", "# Bench\n")
        write(self.docs / "bench" / "2026-12-01-rig.md", "# Rig\n")
        write(self.docs / "kibot" / "index.md", "# KiBot\n")
        write(self.case / "case.json", json.dumps({"case": ["tray", "lid"]}))
        write(self.case / "tray.stl")
        write(self.case / "lid.stl")

    def tearDown(self):
        self.tmp.cleanup()

    def run_stage(self, *extra):
        args = [
            "--repo",
            "Slice_X",
            "--artifacts",
            str(self.art),
            "--config",
            str(self.config),
            "--docs",
            str(self.docs),
            "--commit",
            "abc123",
            "--out",
            str(self.out),
            *extra,
        ]
        return stage.main(args)

    def test_outputs_renders_and_case(self):
        self.assertEqual(self.run_stage("--case", str(self.case)), 0)
        manifest = json.loads((self.out / "outputs.json").read_text())
        self.assertEqual(
            manifest["outputs"],
            [
                "kibot/Schematic.pdf",
                "kibot/PCB.pdf",
                "kibot/kibot.log",
                "kibot/BREAD_Slice-bom.html",
                "kibot/BREAD_Slice-ibom.html",
            ],
        )
        self.assertEqual(manifest["renders"], ["renders/board_top.png", "renders/board_bottom.png"])
        self.assertEqual(manifest["case"], ["tray", "lid"])
        self.assertEqual(manifest["commit"], "abc123")
        for f in manifest["outputs"] + manifest["renders"] + ["case/tray.stl", "case/lid.stl", ".nojekyll"]:
            self.assertTrue((self.out / f).is_file(), f)
        # Gerbers are not listed in the config, so not published.
        self.assertFalse(list(self.out.rglob("*.gbr")))

    def test_ibom_found_when_the_config_does_not_list_it(self):
        write(self.config, "artifacts:\n  - Schematic.pdf\nimages: []\n")
        self.assertEqual(self.run_stage(), 0)
        manifest = json.loads((self.out / "outputs.json").read_text())
        self.assertEqual(manifest["outputs"], ["kibot/Schematic.pdf", "kibot/BREAD_Slice-ibom.html"])

    def test_jlc_files_found_when_the_config_does_not_list_them(self):
        for f in (
            "BREAD_Slice_JLC_order.md",
            "BREAD_Slice_JLC_gerbers.zip",
            "BREAD_Slice_JLC_BOM.csv",
            "BREAD_Slice_JLC_CPL.csv",
            "BREAD_Slice_hand_assembly.csv",
            "BREAD_Slice_JLC_panel_top.png",
            "BREAD_Slice_JLC_panel_bottom.png",
        ):
            write(self.art / "JLC" / f)
        self.assertEqual(self.run_stage(), 0)
        manifest = json.loads((self.out / "outputs.json").read_text())
        self.assertEqual(
            manifest["outputs"][-7:],
            [
                "kibot/BREAD_Slice_JLC_order.md",
                "kibot/BREAD_Slice_JLC_gerbers.zip",
                "kibot/BREAD_Slice_JLC_BOM.csv",
                "kibot/BREAD_Slice_JLC_CPL.csv",
                "kibot/BREAD_Slice_hand_assembly.csv",
                "kibot/BREAD_Slice_JLC_panel_top.png",
                "kibot/BREAD_Slice_JLC_panel_bottom.png",
            ],
        )
        for f in manifest["outputs"]:
            self.assertTrue((self.out / f).is_file(), f)

    def test_the_not_for_order_zip_is_staged_under_its_own_name(self):
        write(self.art / "JLC" / "BREAD_Slice_JLC_gerbers_NOT_FOR_ORDER.zip")
        self.assertEqual(self.run_stage(), 0)
        outputs = json.loads((self.out / "outputs.json").read_text())["outputs"]
        self.assertEqual([o for o in outputs if "gerbers" in o], ["kibot/BREAD_Slice_JLC_gerbers_NOT_FOR_ORDER.zip"])

    def test_jlc_files_listed_in_the_config_are_staged_once(self):
        write(self.art / "JLC" / "BREAD_Slice_JLC_BOM.csv")
        write(self.config, "artifacts:\n  - Schematic.pdf\n  - JLC/*.csv\nimages: []\n")
        self.assertEqual(self.run_stage(), 0)
        outputs = json.loads((self.out / "outputs.json").read_text())["outputs"]
        self.assertEqual(outputs.count("kibot/BREAD_Slice_JLC_BOM.csv"), 1)

    def test_no_jlc_files_on_a_board_without_them(self):
        self.assertEqual(self.run_stage(), 0)
        outputs = json.loads((self.out / "outputs.json").read_text())["outputs"]
        self.assertFalse([o for o in outputs if "JLC" in o or "hand_assembly" in o])
        # The plain BoM CSV is not taken for a JLC file.
        write(self.art / "BoM" / "BREAD_Slice-bom.csv")
        self.assertEqual(self.run_stage(), 0)
        outputs = json.loads((self.out / "outputs.json").read_text())["outputs"]
        self.assertNotIn("kibot/BREAD_Slice-bom.csv", outputs)

    def test_no_case_without_the_artifact(self):
        self.assertEqual(self.run_stage(), 0)
        self.assertEqual(json.loads((self.out / "outputs.json").read_text())["case"], [])
        self.assertFalse((self.out / "case").exists())

    def test_redirects_point_at_the_hub(self):
        self.run_stage()
        self.assertEqual(target(self.out / "index.html"), HUB)
        self.assertEqual(target(self.out / "kibot" / "index.html"), HUB + "#design-files")
        self.assertEqual(target(self.out / "architecture" / "index.html"), HUB + "architecture/")
        # A page that pinned its own permalink keeps its old URL, and goes to its path on the hub.
        self.assertEqual(target(self.out / "firmware" / "index.html"), HUB + "firmware/")
        # A folder's README is that folder's page.
        self.assertEqual(target(self.out / "bench" / "index.html"), HUB + "bench/")
        self.assertEqual(target(self.out / "bench" / "2026-12-01-rig" / "index.html"), HUB + "bench/2026-12-01-rig/")

    def test_permalink_elsewhere_redirects_from_the_permalink(self):
        write(self.docs / "notes.md", "---\npermalink: /old-notes/\n---\n# Notes\n")
        self.run_stage()
        self.assertEqual(target(self.out / "old-notes" / "index.html"), HUB + "notes/")
        self.assertFalse((self.out / "notes").exists())

    def test_files_that_built_the_old_site_get_no_page(self):
        self.run_stage()
        for gone in ("_config", "README", "index"):
            self.assertFalse((self.out / gone).exists(), gone)

    def test_fails_when_no_output_matches(self):
        write(self.config, "artifacts:\n  - Missing.pdf\nimages: []\n")
        for f in self.art.rglob("*ibom*"):
            f.unlink()
        self.assertEqual(self.run_stage(), 1)

    def test_redirect_escapes_its_target(self):
        page = stage.redirect_page('https://x/"><script>')
        self.assertNotIn("<script>", page)


if __name__ == "__main__":
    unittest.main()
