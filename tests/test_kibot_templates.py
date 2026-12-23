"""Tests for the board KiBot templates. Run: python3 -m unittest discover tests"""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
CONFIGS = ["config.kibot.2layer.yaml", "config.kibot.4layer.yaml"]
JLC = {"jlc_zip", "jlc_bom", "jlc_cpl"}
PANEL = {"jlc_panel", "jlc_panel_top", "jlc_panel_bottom", "jlc_gerbers", "jlc_drill"}


def documents(name: str) -> list[dict]:
    """The config, then its default definitions: two YAML documents in one file."""
    return list(yaml.safe_load_all((TEMPLATES / name).read_text()))


def outputs(name: str) -> dict[str, dict]:
    return {o["name"]: o for o in documents(name)[0]["outputs"]}


def make_value(name: str, *args: str, cwd: Path | None = None) -> str:
    """A variable's value as GNU make sees it in the template, with these command-line settings."""
    run = subprocess.run(
        [
            "make",
            "--no-print-directory",
            "-f",
            str(TEMPLATES / "hardware.Makefile"),
            "--eval",
            f"v: ; @echo '$({name})'",
            "v",
            *args,
        ],
        capture_output=True,
        text=True,
        cwd=cwd,
        check=True,
    )
    return run.stdout.strip()


def make_runs(bare: bool = False) -> dict[str, list[tuple[str, list[str]]]]:
    """Each Makefile target that makes outputs, as its KiBot runs: (the -b board, the output names after
    `-d $(OUT_DIR)`), for a board with JLC parts or a bare one. The erc and drc targets name a preflight to skip
    and make no outputs."""
    text = (TEMPLATES / "hardware.Makefile").read_text()
    for name in ("BOARD_JLC", "PANEL_JLC"):
        text = text.replace(f"$({name})", make_value(name, f"BARE={'bare' if bare else ''}", "SOURCE_STAMP=x"))
    out = {}
    for m in re.finditer(r"^(\w+):\n((?:\t.*\n)+)", text, re.M):
        runs = []
        for cmd in m.group(2).replace("\\\n", " ").splitlines():
            if "-d $(OUT_DIR)" not in cmd:
                continue
            words = cmd.split("-d $(OUT_DIR)", 1)[1].split()
            if words and not words[0].startswith("-"):
                runs.append((cmd.split(" -b ", 1)[1].split()[0], words))
        if runs:
            out[m.group(1)] = runs
    return out


def make_targets() -> dict[str, list[str]]:
    """Every output name each target makes, over all its runs."""
    return {t: [o for _, outs in runs for o in outs] for t, runs in make_runs().items()}


def make_var(name: str) -> str:
    m = re.search(rf"(?m)^{name}=(.*)$", (TEMPLATES / "hardware.Makefile").read_text())
    assert m, name
    return m.group(1)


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
        for name in JLC | PANEL:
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
            },
        )

    def test_board_name_comes_from_the_makefile(self):
        # Two boards' files never share a name: the Makefile passes the repo name, and the config falls back to
        # the KiCad file name when run without it.
        for cfg in CONFIGS:
            with self.subTest(cfg=cfg):
                self.assertEqual(documents(cfg)[1]["definitions"]["BOARD"], "%f")
        mk = (TEMPLATES / "hardware.Makefile").read_text()
        self.assertRegex(mk, r"(?m)^EXTRA_OPS=.* -E BOARD=\$\(BOARD\)")
        self.assertIn("$(GITHUB_REPOSITORY)", mk)

    def test_source_stamp_reaches_every_kibot_run(self):
        """The silkscreen's ${SOURCE_STAMP}: each config's set_text_variables fills it from @SOURCE_STAMP@,
        UNSTAMPED by default, and every KiBot run in the Makefile passes the stamp as one quoted argument."""
        for cfg in CONFIGS:
            with self.subTest(cfg=cfg):
                config, defaults = documents(cfg)
                self.assertIn(
                    {"name": "SOURCE_STAMP", "text": "@SOURCE_STAMP@"}, config["preflight"]["set_text_variables"]
                )
                self.assertEqual(defaults["definitions"]["SOURCE_STAMP"], "UNSTAMPED")
        mk = (TEMPLATES / "hardware.Makefile").read_text()
        for ops in ("EXTRA_OPS", "PANEL_OPS"):
            with self.subTest(ops=ops):
                self.assertRegex(mk, rf'(?m)^{ops}=.* -E "SOURCE_STAMP=\$\(SOURCE_STAMP\)"')
        self.assertNotRegex(mk, r"\$\(KIBOT\)(?!.*\$\((?:EXTRA|PANEL)_OPS\))", "a KiBot run without the stamp")

    def test_split_stamp_runs_reach_every_kibot_run(self):
        """A narrow board prints the stamp as two runs (OpenHPID decision 14): ${SOURCE_STAMP_PATH} and
        ${SOURCE_STAMP_REV}, filled like ${SOURCE_STAMP} and UNSTAMPED by default."""
        for cfg in CONFIGS:
            config, defaults = documents(cfg)
            for name in ("SOURCE_STAMP_PATH", "SOURCE_STAMP_REV"):
                with self.subTest(cfg=cfg, name=name):
                    self.assertIn({"name": name, "text": f"@{name}@"}, config["preflight"]["set_text_variables"])
                    self.assertEqual(defaults["definitions"][name], "UNSTAMPED")
        mk = (TEMPLATES / "hardware.Makefile").read_text()
        for ops in ("EXTRA_OPS", "PANEL_OPS"):
            for name in ("SOURCE_STAMP_PATH", "SOURCE_STAMP_REV"):
                with self.subTest(ops=ops, name=name):
                    self.assertRegex(mk, rf'(?m)^{ops}=.* -E "{name}=\$\({name}\)"')

    def make(self, target: str, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
        """Run the template Makefile with GNU make, with a target added by --eval."""
        return subprocess.run(
            ["make", "--no-print-directory", "-f", str(TEMPLATES / "hardware.Makefile"), "--eval", target, *args],
            capture_output=True,
            text=True,
            cwd=cwd,
        )

    def test_the_runs_split_the_stamp_between_the_path_and_the_revision(self):
        show = 'show: ; @printf "%s|%s\\n" "$$SOURCE_STAMP_PATH" "$$SOURCE_STAMP_REV"'
        for stamp, runs in (
            ("github.com/feastorg/nano-328p r1 3049e3c", "github.com/feastorg/nano-328p|r1 3049e3c"),
            ("github.com/feastorg/Slice_RLAY G3 r1 PR-12", "github.com/feastorg/Slice_RLAY|G3 r1 PR-12"),
            ("github.com/feastorg/nano-328p r1 3049e3c+dirty", "github.com/feastorg/nano-328p|r1 3049e3c+dirty"),
            ("UNSTAMPED", "UNSTAMPED|UNSTAMPED"),
            ("", "UNSTAMPED|UNSTAMPED"),
        ):
            with self.subTest(stamp):
                run = self.make(show, "show", f"SOURCE_STAMP={stamp}")
                self.assertEqual((run.returncode, run.stdout.strip()), (0, runs), run.stderr)

    def test_pcb_fab_checks_the_stamp_reached_the_panel(self):
        """After the board run makes the panel, before the panel run; the check is source_stamp.py --on-panel."""
        mk = (TEMPLATES / "hardware.Makefile").read_text()
        body = re.search(r"(?m)^pcb_fab:\n((?:\t.*\n)+)", mk)
        assert body
        cmds = body.group(1).replace("\\\n", " ").splitlines()
        check = "\tpython3 $(INFRA)/scripts/source_stamp.py --on-panel $(PRJ_PCB) $(PANEL_PCB)"
        self.assertEqual(cmds.index(check), len(cmds) - 3)

    def test_the_panel_check_is_not_a_substring_grep(self):
        """A run is part of the one-line stamp, so grepping the panel for its value passes when the run is gone."""
        mk = (TEMPLATES / "hardware.Makefile").read_text()
        self.assertNotIn("grep", mk)

    def test_jlc_bom_has_one_line_per_lcsc_number(self):
        self.assertEqual(outputs(CONFIGS[0])["jlc_bom"]["options"]["group_fields"], ["LCSC", "value"])

    def test_the_site_bom_tells_parts_of_one_value_apart(self):
        for config in CONFIGS:
            for name in ("bom_html", "bom_csv"):
                options = outputs(config)[name]["options"]
                self.assertIn("MPN", options["group_fields"])
                self.assertIn("MPN", options["columns"])

    def test_cpl_holds_the_bom_parts_with_jlc_rotations(self):
        out = outputs(CONFIGS[0])
        cpl, bom = out["jlc_cpl"]["options"], out["jlc_bom"]["options"]
        self.assertEqual(cpl["pre_transform"], "jlc_rotations")
        self.assertIn(cpl["exclude_filter"], bom["exclude_filter"])
        self.assertFalse(cpl["only_smd"])
        # The CPL and the Gerbers share an origin.
        self.assertEqual(cpl["use_aux_axis_as_origin"], out["jlc_gerbers"]["options"]["use_aux_axis_as_origin"])

    def test_jlc_rotations_is_kibots_jlc_rotator(self):
        # The same options as KiBot 1.9.0's internal _rot_footprint_jlcpcb (fil_base.py), so a run without the
        # alignment rules writes the CPL it always did.
        for cfg in CONFIGS:
            filters = {f["name"]: f for f in documents(cfg)[0]["filters"]}
            rot = filters["jlc_rotations"]
            self.assertEqual(rot["type"], "rot_footprint")
            self.assertIs(rot["negative_bottom"], False)
            self.assertIs(rot["mirror_bottom"], True)
            self.assertNotIn("extend", rot)  # KiBot's default, true: the built-in table stays under any rule

    def test_pcb_fab_starts_with_the_alignment_and_ends_with_the_order_sheet(self):
        mk = (TEMPLATES / "hardware.Makefile").read_text()
        body = re.search(r"(?m)^pcb_fab:\n((?:\t.*\n)+)", mk)
        assert body
        cmds = body.group(1).replace("\\\n", " ").splitlines()
        self.assertIn("$(INFRA)/scripts/jlc_align.py check .. --kibot $(JLC_ALIGN)", cmds[0])
        self.assertIn("--report $(OUT_DIR)/JLC/$(BOARD)_JLC_alignment.csv", cmds[0])
        # The hand-assembly list is jlc_align.py's, by the pre-fab rule; KiBot no longer makes one.
        self.assertIn("--hand $(OUT_DIR)/JLC/$(BOARD)_hand_assembly.csv", cmds[0])
        for cfg in CONFIGS:
            self.assertNotIn("hand_assembly", outputs(cfg))
        self.assertIn("$(PANEL_OPS) -c $(JLC_ALIGN) ", cmds[-2])  # the panel run takes its rules
        self.assertEqual(cmds[-1], "\tpython3 $(INFRA)/scripts/jlc_order.py .. --out $(OUT_DIR) --board $(BOARD)")
        self.assertRegex(mk, r"(?m)^export SOURCE_STAMP SOURCE_STAMP_PATH SOURCE_STAMP_REV$")
        self.assertRegex(mk, r"(?m)^INFRA\?=\.\./_bread-infra$")

    def test_a_bare_boards_gerbers_come_from_the_board(self):
        """No part for JLC to place: the Gerber zip is the board itself, and the panel run makes only the CPL."""
        board, panel = make_runs(bare=True)["pcb_fab"]
        self.assertEqual(board[0], "$(PRJ_PCB)")
        self.assertLessEqual({"jlc_bom", "jlc_panel", "jlc_gerbers", "jlc_drill", "jlc_zip"}, set(board[1]))
        self.assertEqual(panel, ("$(PANEL_PCB)", ["jlc_cpl"]))

    def test_bare_comes_from_the_board_file(self):
        sys.path.insert(0, str(ROOT / "tests"))
        from test_board_warnings import footprint

        for lcsc, bare in (("hand", "bare"), ("C17414", "")):
            with self.subTest(lcsc=lcsc), tempfile.TemporaryDirectory() as d:
                hw = Path(d) / "board" / "hardware"
                hw.mkdir(parents=True)
                (hw / "b.kicad_pcb").write_text(f"(kicad_pcb (version 20260206)\n{footprint('R1', lcsc)})\n")
                self.assertEqual(make_value("BARE", f"INFRA={ROOT}", "SOURCE_STAMP=x", cwd=hw), bare)

    def test_an_unknown_answer_warns_and_keeps_the_panel(self):
        """jlc_order.py not found or failing: make says so, and the board takes the panel flow, not a bare one."""
        with tempfile.TemporaryDirectory() as d:
            run = subprocess.run(
                [
                    "make",
                    "--no-print-directory",
                    "-f",
                    str(TEMPLATES / "hardware.Makefile"),
                    "--eval",
                    "v: ; @echo '[$(BARE)]'",
                    "v",
                    "INFRA=/nonexistent",
                    "SOURCE_STAMP=x",
                ],
                capture_output=True,
                text=True,
                cwd=d,
            )
        self.assertEqual((run.returncode, run.stdout.strip()), (0, "[]"))
        self.assertIn("could not tell whether the board is bare", run.stderr)

    def test_jlc_files_come_from_the_panel(self):
        # The first run makes the panel from the board; the second makes the Gerbers, the CPL and the renders
        # from the panel's PCB. The BOM stays on the board.
        board, panel = make_runs()["pcb_fab"]
        self.assertEqual(board[0], "$(PRJ_PCB)")
        self.assertLessEqual({"jlc_bom", "jlc_panel"}, set(board[1]))
        self.assertFalse({"jlc_zip", "jlc_cpl"} & set(board[1]))
        self.assertEqual(panel, ("$(PANEL_PCB)", ["jlc_zip", "jlc_cpl", "jlc_panel_top", "jlc_panel_bottom"]))
        out = outputs(CONFIGS[0])["jlc_panel"]
        self.assertEqual(make_var("PANEL_PCB"), f"$(OUT_DIR)/{out['dir']}/$(BOARD)_panel.kicad_pcb")
        self.assertEqual(out["options"]["output"], "@BOARD@_panel.%x")
        self.assertIn(" -s all", make_var("PANEL_OPS"))
        self.assertNotIn("kibot.log ", make_var("PANEL_OPS"))  # its own log, not the board run's

    def test_the_docs_pipeline_reruns_on_a_manifest_change(self):
        # build-case reads slice.yaml (format, heights): a manifest-only push must rebuild the case.
        wf = yaml.safe_load((TEMPLATES / "docs-pipeline.yml").read_text())
        on = wf[True]  # YAML 1.1 reads the bare key `on` as true
        self.assertLessEqual({"slice.yaml", "loaf.yaml", "grain.yaml"}, set(on["push"]["paths"]))

    def test_every_pull_request_reports_ok(self):
        # Branch protection requires `ok`: a path filter would leave some PRs with a check that never reports.
        wf = yaml.safe_load((TEMPLATES / "docs-pipeline.yml").read_text())
        self.assertIsNone(wf[True]["pull_request"])
        ok = wf["jobs"]["ok"]
        self.assertEqual(ok["if"], "always()")
        # Every job that runs on a pull request; deploy-pages never does.
        self.assertEqual(set(ok["needs"]), set(wf["jobs"]) - {"ok", "deploy-pages"})

    def test_mouse_bites_meet_jlcs_rules(self):
        """JLC's capabilities ("Outline", "Mouse bites Panel"): a breakaway with mouse bites at least 5 mm wide,
        holes of 0.5-0.8 mm recommended, 0.2-0.3 mm between them; and the boards' own 0.25 mm hole-to-hole rule.
        KiKit (panelize.py, makeMouseBites) spreads int(length / spacing) + 1 holes evenly over a cut as long as
        its tab, so the pitch is what that gives, not the spacing set."""
        for cfg_name in CONFIGS:
            with self.subTest(cfg=cfg_name):
                (cfg,) = outputs(cfg_name)["jlc_panel"]["options"]["configs"]
                tab, cuts = cfg["tabs"]["width"], cfg["cuts"]
                self.assertGreaterEqual(tab, 5)
                self.assertTrue(0.5 <= cuts["drill"] <= 0.8)
                for length in (tab - 0.01, tab, tab + 0.01):  # a cut a hair off its tab's width
                    holes = int(length / cuts["spacing"]) + 1
                    gap = length / (holes - 1) - cuts["drill"]
                    # 0.25: the boards' hole-to-hole rule, which KiCad's DRC holds the panel's holes to.
                    self.assertTrue(0.25 <= gap <= 0.3, f"{length} mm cut: {holes} holes, {gap:.3f} mm apart")

    def test_panel_rails_fiducials_and_tooling(self):
        (cfg,) = outputs(CONFIGS[0])["jlc_panel"]["options"]["configs"]
        self.assertEqual(cfg["layout"], {"type": "grid", "rows": 1, "cols": 1})
        # Rails on the side edges: the board's top and bottom in KiCad, x running bus edge to front edge.
        self.assertEqual(cfg["framing"]["type"], "railstb")
        rail = cfg["framing"]["width"]
        self.assertEqual(rail, 5)
        self.assertEqual(cfg["cuts"]["type"], "mousebites")
        self.assertLessEqual(cfg["cuts"]["offset"], -cfg["cuts"]["drill"] / 2)  # no bite into the board
        self.assertTrue(cfg["post"]["reconstructarcs"])  # the outline's arcs stay arcs
        fid, tool = cfg["fiducials"], cfg["tooling"]
        self.assertEqual((fid["type"], fid["coppersize"], fid["opening"]), ("3fid", 1, 2))
        self.assertGreaterEqual(min(fid["hoffset"], fid["voffset"]), 3.85)
        self.assertLessEqual(fid["voffset"] + fid["opening"] / 2, rail)  # on the rail
        self.assertEqual((tool["type"], tool["size"]), ("4hole", 2))
        self.assertLessEqual(tool["voffset"] + tool["size"] / 2, rail)

    def test_panel_renders(self):
        out = outputs(CONFIGS[0])
        top, bottom = out["jlc_panel_top"]["options"], out["jlc_panel_bottom"]["options"]
        self.assertEqual(top["output"], "@BOARD@_JLC_panel_top.png")
        self.assertEqual(bottom["output"], "@BOARD@_JLC_panel_bottom.png")
        self.assertTrue(bottom["bottom"])
        self.assertFalse(top.get("bottom", False))

    def test_bottom_renders_show_the_board_from_below(self):
        # pcbdraw's bottom view is already seen from below; mirror flips it back to a see-through view
        # from the front, where every back label reads backwards.
        for name in CONFIGS:
            out = outputs(name)
            for render in ("board_bottom_png", "jlc_panel_bottom"):
                with self.subTest(name=name, render=render):
                    self.assertTrue(out[render]["options"]["bottom"])
                    self.assertFalse(out[render]["options"].get("mirror", False))


if __name__ == "__main__":
    unittest.main()
