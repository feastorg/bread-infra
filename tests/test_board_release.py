"""Tests for scripts/board_release.py and its workflow. Run: python3 -m unittest discover tests"""

import contextlib
import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import board_release  # noqa: E402

REPO = "feastorg/Slice_RLAY"
STAMP = f"github.com/{REPO} G3 r1 ed1e7ac"
SHEET = f"Ready to order\n\n# Slice_RLAY: JLC order sheet\n\n- Commit: ed1e7ac\n- Stamp on the silkscreen: {STAMP}\n"
PACKAGED = {
    "Slice_RLAY_JLC_order.md": "JLC",
    "Slice_RLAY_JLC_gerbers.zip": "JLC",
    "Slice_RLAY_JLC_BOM.csv": "JLC",
    "Slice_RLAY_JLC_CPL.csv": "JLC",
    "Slice_RLAY_hand_assembly.csv": "JLC",
    "Slice_RLAY_JLC_alignment.csv": "JLC",
    "Slice_RLAY_JLC_panel_top.png": "JLC",
    "Slice_RLAY_JLC_panel_bottom.png": "JLC",
    "Schematic.pdf": "",
    "PCB.pdf": "",
    "BREAD_Slice-ibom.html": "BoM",
    "board_top.png": "Images",
    "board_bottom.png": "Images",
}
LEFT_OUT = ["kibot.log", "Gerbers/BREAD_Slice-F_Cu.gbr", "Panel/Slice_RLAY_panel.kicad_pcb", "BoM/BREAD_Slice-bom.html"]


def run_main(*argv: str) -> tuple[int, dict[str, str], str]:
    """Exit code, the name=value lines, and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = board_release.main(list(argv))
    return code, dict(line.split("=", 1) for line in out.getvalue().splitlines()), err.getvalue()


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


class Find(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        (self.repo / "hardware").mkdir()
        self.board("G3 r1")
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "board")
        self.sha = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "update-ref", "refs/remotes/origin/main", self.sha)
        self.releases: list[dict] = []
        self.runs = [self.a_run(7)]
        self.artifacts = {7: [{"expired": False}]}
        self.calls: list[str] = []
        for patch in (
            mock.patch.object(board_release, "api", self.api),
            mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": REPO, "GITHUB_ACTIONS": "false"}),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def board(self, rev: str) -> None:
        (self.repo / "hardware" / "B.kicad_pcb").write_text(f'(kicad_pcb (title_block (rev "{rev}")))')

    def a_run(self, n: int, **changes) -> dict:
        run = {"id": n, "head_sha": self.sha, "head_branch": "main", "event": "push", "conclusion": "success"}
        return run | changes

    def api(self, path: str):
        self.calls.append(path)
        if path.startswith(f"repos/{REPO}/releases?"):
            return self.releases
        if path.startswith(f"repos/{REPO}/actions/workflows/docs-pipeline.yml/runs?head_sha={self.sha}"):
            return {"workflow_runs": self.runs}
        m = re.fullmatch(rf"repos/{REPO}/actions/runs/(\d+)/artifacts\?name=kibot-site", path)
        assert m, path
        return {"artifacts": self.artifacts.get(int(m.group(1)), [])}

    def find(self, tag: str = "g3-r1"):
        return run_main("find", str(self.repo), "--branch", "main", "--tag", tag)

    def refused(self, reason: str, tag: str = "g3-r1") -> None:
        code, outputs, err = self.find(tag)
        self.assertEqual((code, outputs), (1, {}))
        self.assertIn(reason, err)

    def test_a_tag_on_main_finds_its_build(self):
        code, outputs, err = self.find()
        self.assertEqual((code, err), (0, ""))
        stamp = f"github.com/{REPO} G3 r1 {self.sha[:7]}"
        self.assertEqual(outputs, {"stamp": stamp, "title": "Slice_RLAY G3 r1", "run_id": "7"})

    def test_a_tag_that_is_not_the_revision(self):
        for tag in ("g3-r2", "g2-r1", "G3-r1", "g3-r1-rc1", "r1", "v1.0.0", "g3-r1\nrun_id=1", "$(id)"):
            with self.subTest(tag=tag):
                self.refused("is not the board's revision, G3 r1: expected g3-r1", tag)

    def test_a_revision_that_names_no_tag(self):
        for rev in ("R0 2021", "G3", "G3 r1 11-2026", "g3 r1", "r1"):
            with self.subTest(rev=rev):
                self.board(rev)
                git(self.repo, "commit", "-qam", "rev")
                self.refused("does not name a revision")

    def grain(self, rev: str) -> None:
        (self.repo / "grain.yaml").write_text('grain_schema_version: "1.1"\n')
        self.board(rev)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "grain")
        self.sha = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "update-ref", "refs/remotes/origin/main", self.sha)
        self.runs = [self.a_run(7)]

    def test_a_grain_is_tagged_with_its_revision_alone(self):
        self.grain("r1")
        code, outputs, err = self.find("r1")
        self.assertEqual((code, err), (0, ""))
        stamp = f"github.com/{REPO} r1 {self.sha[:7]}"
        self.assertEqual(outputs, {"stamp": stamp, "title": "Slice_RLAY r1", "run_id": "7"})
        for tag in ("r2", "g3-r1", "R1", "r1-rc1"):
            with self.subTest(tag=tag):
                self.refused("is not the board's revision, r1: expected r1", tag)

    def test_a_repo_with_a_grain_and_another_manifest(self):
        for other in ("slice.yaml", "loaf.yaml"):
            with self.subTest(other):
                for name in ("slice.yaml", "loaf.yaml"):
                    (self.repo / name).unlink(missing_ok=True)
                (self.repo / other).write_text('schema_version: "2.1"\n')
                self.grain("r1")
                self.refused(f"both {other} and grain.yaml", "r1")

    def test_a_grain_revision_has_no_generation(self):
        for rev in ("G3 r1", "R1", "r1 2026", "1"):
            with self.subTest(rev=rev):
                self.grain(rev)
                self.refused("does not name a revision like `r1`", "r1")

    def test_a_changed_tree(self):
        pcb = self.repo / "hardware" / "B.kicad_pcb"
        pcb.write_text(pcb.read_text().removesuffix(")") + ' (gr_text "x"))')
        self.refused("+dirty' does not name a revision")

    def test_a_commit_off_the_default_branch(self):
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "not on main")
        self.sha = git(self.repo, "rev-parse", "HEAD")
        self.runs = [self.a_run(7)]
        self.refused("is not on main")

    def test_an_older_commit_of_the_default_branch(self):
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "later")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.repo, "switch", "-q", "--detach", self.sha)
        self.assertEqual(self.find()[0], 0)

    def test_already_released(self):
        self.releases = [{"tag_name": "g2-r1"}]
        self.assertEqual(self.find()[0], 0)
        self.releases.append({"tag_name": "g3-r1"})
        self.refused("g3-r1 is already released; a change is a new revision")

    def test_a_dry_run_needs_no_tag_and_asks_for_no_release(self):
        self.releases = [{"tag_name": "g3-r1"}]
        self.assertEqual(self.find(tag="")[0], 0)
        self.assertFalse([c for c in self.calls if "/releases" in c])

    def test_runs_that_are_not_mains_build_of_the_commit(self):
        for changes in (
            {"event": "pull_request"},  # a fork's branch called main
            {"event": "pull_request_target"},
            {"head_branch": "feature"},
            {"head_sha": "0" * 40},
            {"conclusion": "failure"},
            {"conclusion": None},  # still running
        ):
            with self.subTest(changes):
                self.runs = [self.a_run(7, **changes)]
                self.refused("run Docs Pipeline on main")
        self.runs = []
        self.refused("run Docs Pipeline on main")

    def test_a_run_started_by_hand_counts(self):
        self.runs = [self.a_run(7, event="workflow_dispatch")]
        self.assertEqual(self.find()[0], 0)

    def test_expired_or_missing_files(self):
        for artifacts in ([{"expired": True}], []):
            with self.subTest(artifacts):
                self.artifacts = {7: artifacts}
                self.refused("run Docs Pipeline on main")

    def test_the_newest_run_that_still_has_its_files(self):
        self.runs = [self.a_run(7), self.a_run(9), self.a_run(8)]
        self.artifacts = {7: [{"expired": False}], 8: [{"expired": False}], 9: [{"expired": True}]}
        self.assertEqual(self.find()[1]["run_id"], "8")

    def test_a_failed_api_call_is_shown(self):
        error = subprocess.CalledProcessError(1, "gh", stderr="HTTP 403")
        with mock.patch.object(board_release, "api", side_effect=error):
            self.refused("HTTP 403")


class Package(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo, self.build, self.out = (Path(tmp.name) / d for d in ("repo", "build", "out"))
        self.repo.mkdir()
        (self.repo / "LICENSE").write_text("the license")
        for name in [f"{folder}/{name}".lstrip("/") for name, folder in PACKAGED.items()] + LEFT_OUT:
            path = self.build / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"contents of {name}")
        self.sheet = self.build / "JLC" / "Slice_RLAY_JLC_order.md"
        self.sheet.write_text(SHEET)

    def package(self, stamp: str = STAMP):
        with mock.patch.dict(os.environ, {"SOURCE_STAMP": stamp}):
            return run_main("package", str(self.repo), "--build", str(self.build), "--out", str(self.out))

    def refused(self, reason: str, stamp: str = STAMP) -> None:
        code, outputs, err = self.package(stamp)
        self.assertEqual((code, outputs), (1, {}))
        self.assertIn(reason, err)
        self.assertFalse(self.out.exists())

    def test_the_package(self):
        code, outputs, err = self.package()
        self.assertEqual((code, err), (0, ""))
        asset = self.out / "Slice_RLAY-g3-r1-jlc.zip"
        self.assertEqual(outputs, {"asset": str(asset), "sheet": str(self.sheet)})
        with zipfile.ZipFile(asset) as z:
            contents = {i.filename: z.read(i) for i in z.infolist()}
            self.assertEqual({i.external_attr >> 16 for i in z.infolist()}, {0o644})
        sums = contents.pop("SHA256SUMS").decode()
        self.assertEqual(set(contents), {*PACKAGED, "LICENSE"})
        self.assertEqual(contents["LICENSE"], b"the license")
        for name, folder in PACKAGED.items():
            self.assertEqual(contents[name], (self.build / folder / name).read_bytes())
        self.assertEqual(
            sorted(sums.splitlines()), sorted(f"{hashlib.sha256(d).hexdigest()}  {n}" for n, d in contents.items())
        )

    def test_the_same_build_gives_the_same_bytes(self):
        self.package()
        asset = self.out / "Slice_RLAY-g3-r1-jlc.zip"
        first = asset.read_bytes()
        for path in self.build.rglob("*"):
            os.utime(path, (2e9, 2e9))
        with mock.patch("time.time", return_value=2e9), mock.patch("time.localtime", return_value=(2033, 5, 18, 3, 33)):
            self.package()
        self.assertEqual(asset.read_bytes(), first)

    def test_every_file_is_required(self):
        for path in [self.repo / "LICENSE", *(self.build / d / n for n, d in PACKAGED.items())]:
            with self.subTest(path.name):
                data = path.read_bytes()
                path.unlink()
                self.refused("ibom.html" if "ibom" in path.name else path.name)
                path.write_bytes(data)

    def test_a_build_with_no_order_sheet(self):
        self.sheet.unlink()
        self.refused("the build has no Slice_RLAY_JLC_order.md: its Docs Pipeline run made no order files (pcb_fab)")

    def test_a_bare_board_leaves_out_what_only_assembly_needs(self):
        """A bare board is ordered as the board itself: no BOM, CPL or alignment for JLC, and no panel renders."""
        self.sheet.write_text(SHEET + "- Delivery format: Single PCB\n")
        assembly_only = {
            "Slice_RLAY_JLC_BOM.csv",
            "Slice_RLAY_JLC_CPL.csv",
            "Slice_RLAY_JLC_alignment.csv",
            "Slice_RLAY_JLC_panel_top.png",
            "Slice_RLAY_JLC_panel_bottom.png",
        }
        for name in assembly_only:
            (self.build / "JLC" / name).unlink()
        code, outputs, err = self.package()
        self.assertEqual((code, err), (0, ""))
        with zipfile.ZipFile(self.out / "Slice_RLAY-g3-r1-jlc.zip") as z:
            names = set(z.namelist())
        self.assertEqual(names, {*PACKAGED, "LICENSE", "SHA256SUMS"} - assembly_only)

    def test_only_a_bare_sheet_leaves_them_out(self):
        """v1.21.0 wrote "none, a bare board" for any empty CPL, with the panel's form: that is not a bare order."""
        self.sheet.write_text(
            SHEET
            + "- PCB assembly: none, a bare board: JLC places no part\n- Delivery format: Panel by Customer, 1 x 1\n"
        )
        code, outputs, err = self.package()
        self.assertEqual((code, err), (0, ""))
        with zipfile.ZipFile(self.out / "Slice_RLAY-g3-r1-jlc.zip") as z:
            self.assertEqual(set(z.namelist()), {*PACKAGED, "LICENSE", "SHA256SUMS"})

    def test_two_iboms(self):
        (self.build / "BoM" / "other-ibom.html").write_text("")
        self.refused("expected one BoM/*-ibom.html in the build, found 2")

    def test_a_not_for_order_file(self):
        (self.build / "JLC" / "Slice_RLAY_JLC_gerbers_NOT_FOR_ORDER.zip").write_text("")
        self.refused("the build is not for order: Slice_RLAY_JLC_gerbers_NOT_FOR_ORDER.zip")

    def test_a_sheet_that_is_not_ready(self):
        for text in ("DO NOT ORDER\n\n" + SHEET, "\n" + SHEET, SHEET.replace("order\n", "order?\n", 1), ""):
            with self.subTest(text[:20]):
                self.sheet.write_text(text)
                self.refused("does not start with `Ready to order`")

    def test_a_sheet_for_another_build(self):
        commit, silk = "- Commit: ed1e7ac\n", f"- Stamp on the silkscreen: {STAMP}\n"
        for line, changed in (
            (commit, "- Commit: ed1e7ad\n"),
            (commit, "- Commit: ed1e7ac+dirty\n"),
            (commit, ""),
            (commit, commit + "- Commit: 0000000\n"),
            (silk, silk.replace("r1", "r2")),
            (silk, "- Stamp on the silkscreen: none on this board\n"),
            (silk, ""),
        ):
            with self.subTest(changed):
                self.sheet.write_text(SHEET.replace(line, changed))
                self.refused(f"expected `{line.strip()}`")

    def test_a_stamp_that_is_no_commit(self):
        for stamp in ("", "UNSTAMPED", STAMP + "+dirty", STAMP.replace("ed1e7ac", "PR-30")):
            with self.subTest(stamp):
                self.refused("does not name a revision", stamp)

    def test_a_grain_package_is_named_by_its_revision(self):
        (self.repo / "grain.yaml").write_text('grain_schema_version: "1.1"\n')
        grain = STAMP.replace("G3 r1", "r1")
        self.sheet.write_text(SHEET.replace(STAMP, grain))
        self.refused("does not name a revision like `r1`")
        code, outputs, err = self.package(grain)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(outputs["asset"], str(self.out / "Slice_RLAY-r1-jlc.zip"))


class Workflow(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / ".github" / "workflows" / "board-release.yml").read_text()
        self.reusable = yaml.safe_load(self.text)
        self.steps = self.reusable["jobs"]["release"]["steps"]
        self.caller = yaml.safe_load((ROOT / "templates" / "release.yml").read_text())

    def step(self, text: str) -> dict:
        (step,) = [s for s in self.steps if text in s.get("run", "") + s.get("uses", "")]
        return step

    def test_the_caller_runs_on_a_revision_tag_or_by_hand(self):
        # YAML 1.1 reads the bare key `on` as true.
        tags = ["g[0-9]+-r[0-9]+", "r[0-9]+"]
        self.assertEqual(self.caller[True], {"push": {"tags": tags}, "workflow_dispatch": None})
        uses = self.caller["jobs"]["release"]["uses"]
        self.assertRegex(uses, r"^feastorg/bread-infra/\.github/workflows/board-release\.yml@v\d+\.\d+\.\d+$")

    def test_permissions(self):
        for workflow in (self.caller, self.reusable):
            self.assertEqual(workflow["permissions"], {"contents": "write", "actions": "read"})
            self.assertNotIn("permissions", workflow["jobs"]["release"])

    def test_no_other_template_runs_on_a_tag(self):
        # A push filtered by branches alone does not run for a tag.
        for name in ("docs-pipeline.yml",):
            with self.subTest(name):
                push = yaml.safe_load((ROOT / "templates" / name).read_text())[True]["push"]
                self.assertEqual(push["branches"], ["main"])
                self.assertNotIn("tags", push)

    def test_no_expression_in_a_run_block(self):
        for step in self.steps:
            self.assertNotIn("${{", step.get("run", ""))

    def test_only_actions_the_other_workflows_use(self):
        used = set()
        for path in (ROOT / ".github" / "workflows").glob("*.yml"):
            if path.name != "board-release.yml":
                used |= set(re.findall(r"uses: (\S+)", path.read_text()))
        self.assertLessEqual({s["uses"] for s in self.steps if "uses" in s}, used)

    def test_the_whole_history_is_checked_out(self):
        self.assertEqual(self.steps[0]["with"], {"fetch-depth": 0})

    def test_the_build_comes_from_the_run_found(self):
        step = self.step("download-artifact")
        self.assertEqual(step["with"]["name"], "kibot-site")
        self.assertEqual(step["with"]["run-id"], "${{ steps.find.outputs.run_id }}")
        self.assertEqual(step["with"]["github-token"], "${{ github.token }}")

    def test_only_a_push_publishes_and_never_over_a_release(self):
        job = self.reusable["jobs"]["release"]
        self.assertEqual(job["env"]["TAG"], "${{ github.event_name == 'push' && github.ref_name || '' }}")
        publish = self.step("gh release")
        self.assertEqual(publish["if"], "github.event_name == 'push'")
        self.assertEqual(
            publish["run"].replace("\\\n", "").split(),
            ["gh", "release", "create", '"$TAG"', "--verify-tag", "--prerelease"]
            + ["--title", '"$TITLE"', "--notes-file", '"$SHEET"', '"$ASSET"'],
        )
        self.assertEqual(self.step("upload-artifact")["if"], "github.event_name != 'push'")


if __name__ == "__main__":
    unittest.main()
