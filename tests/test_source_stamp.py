"""Tests for scripts/source_stamp.py. Run: python3 -m unittest discover tests"""

import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("source_stamp", ROOT / "scripts" / "source_stamp.py")
assert SPEC is not None and SPEC.loader is not None
source_stamp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(source_stamp)

PCB = '(kicad_pcb\n\t(version 20250114)\n\t(title_block\n\t\t(title "Relay")\n\t\t(rev "G3 r1")\n\t)\n)\n'
PRO = {"board": {"design_settings": {"rules": {"min_clearance": 0.2}}}, "text_variables": {}}
LOCAL: dict[str, str] = {}


def run(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


class Fixture(unittest.TestCase):
    """A board repo with one commit: hardware/<board>.kicad_pcb with a title-block rev, and a .kicad_pro."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "Slice_X"
        hw = self.repo / "hardware"
        hw.mkdir(parents=True)
        (hw / "BREAD_Slice.kicad_pcb").write_text(PCB)
        (hw / "BREAD_Slice.kicad_pro").write_text(json.dumps(PRO, indent=2) + "\n")
        run(self.repo, "init", "-q", "-b", "main")
        run(self.repo, "remote", "add", "origin", "git@github.com:feastorg/Slice_X.git")
        run(self.repo, "add", "-A")
        run(self.repo, "commit", "-q", "-m", "board")
        self.sha = run(self.repo, "rev-parse", "HEAD")[:7]

    def tearDown(self):
        self.tmp.cleanup()

    def pro(self) -> Path:
        return self.repo / "hardware" / "BREAD_Slice.kicad_pro"

    def kibot_writes(self, value: str) -> None:
        """What KiBot's set_text_variables does: each variable the templates set, in text_variables, written back
        with sorted keys, indent 2 and no final newline."""
        data = json.loads(self.pro().read_text())
        path, rev = value.split(" ", 1)
        data["text_variables"].update(SOURCE_STAMP=value, SOURCE_STAMP_PATH=path, SOURCE_STAMP_REV=rev)
        self.pro().write_text(json.dumps(data, sort_keys=True, indent=2))


class Stamp(Fixture):
    def test_local_clean_build_stamps_the_commit(self):
        self.assertEqual(source_stamp.stamp(self.repo, LOCAL), f"github.com/feastorg/Slice_X G3 r1 {self.sha}")

    def test_kibots_own_write_is_not_dirty(self):
        """A second build in the same tree: the first one's stamp in .kicad_pro must not mark it dirty."""
        self.kibot_writes(f"github.com/feastorg/Slice_X G3 r1 {self.sha}")
        self.assertNotIn("+dirty", source_stamp.stamp(self.repo, LOCAL))

    def kibot_saved_board(self, change: str = "") -> None:
        """Commit a board with stamp board properties, as nano-io-shield has SOURCE_STAMP and nano-328p the two runs,
        and the stamp text among others; then save it as KiBot's set_text_variables does (Loaf_x004, 2026-12-15):
        the stamp variables' board properties gone and the stamp text moved to another place in the file. `change`
        makes one edit more."""
        stamp = '\t(gr_text "${SOURCE_STAMP}"\n\t\t(layer "F.SilkS")\n\t)\n'
        other = '\t(gr_text "INT"\n\t\t(layer "F.SilkS")\n\t)\n'
        props = "".join(
            f'\t(property "{name}" "{value}")\n'
            for name, value in (("SOURCE_STAMP", "UNSTAMPED"), ("SOURCE_STAMP_PATH", "UNSTAMPED"), ("OTHER", "x"))
        )
        head = PCB.rstrip().removesuffix(")")
        pcb = self.repo / "hardware" / "BREAD_Slice.kicad_pcb"
        pcb.write_text(head + props + stamp + other + ")\n")
        run(self.repo, "commit", "--allow-empty", "-qam", "board with the stamp property")
        self.sha = run(self.repo, "rev-parse", "HEAD")[:7]
        saved = head + '\t(property "OTHER" "x")\n' + other + stamp + ")\n"
        if change == "text":
            saved = saved.replace('"INT"', '"INT2"')
        elif change == "duplicate":
            saved = saved.removesuffix(")\n") + other + ")\n"
        elif change == "unparsable":
            saved = saved.removesuffix(")\n")
        elif change == "schematic":
            saved = saved.replace("(kicad_pcb", "(kicad_sch", 1)
        elif change == "property":
            saved = saved.replace('\t(property "OTHER" "x")\n', "")
        pcb.write_text(saved)

    def test_kibots_board_save_is_not_dirty(self):
        """KiBot drops the stamp's board properties and moves the stamp text: nothing a fab sees changes."""
        self.kibot_saved_board()
        self.assertEqual(source_stamp.stamp(self.repo, LOCAL), f"github.com/feastorg/Slice_X G3 r1 {self.sha}")

    def test_a_real_board_change_after_kibots_save_is_dirty(self):
        for change in ("text", "property", "duplicate", "unparsable", "schematic"):
            with self.subTest(change):
                self.kibot_saved_board(change)
                self.assertTrue(source_stamp.stamp(self.repo, LOCAL).endswith("+dirty"))

    def test_another_kicad_pro_change_is_dirty(self):
        data = json.loads(self.pro().read_text())
        data["board"]["design_settings"]["rules"]["min_clearance"] = 0.15
        self.pro().write_text(json.dumps(data, indent=2) + "\n")
        self.assertTrue(source_stamp.stamp(self.repo, LOCAL).endswith(f"{self.sha}+dirty"))

    def test_a_board_change_is_dirty(self):
        pcb = self.repo / "hardware" / "BREAD_Slice.kicad_pcb"
        pcb.write_text(pcb.read_text().replace(")\n)", ')\n\t(gr_text "x")\n)'))
        self.assertTrue(source_stamp.stamp(self.repo, LOCAL).endswith("+dirty"))

    def test_untracked_files_are_not_dirty(self):
        """What a build leaves behind: KiBot's -bak, CI's library and bread-infra checkouts, outputs."""
        (self.repo / "hardware" / "BREAD_Slice.kicad_pro-bak").write_text("{}")
        (self.repo / "_bread-infra").mkdir()
        (self.repo / "_bread-infra" / "x").write_text("x")
        (self.repo / "hardware" / "Generated").mkdir()
        (self.repo / "hardware" / "Generated" / "out.zip").write_text("x")
        self.assertNotIn("+dirty", source_stamp.stamp(self.repo, LOCAL))

    def test_tracked_generated_outputs_are_not_dirty(self):
        gen = self.repo / "hardware" / "Generated"
        gen.mkdir()
        (gen / "kibot.log").write_text("old")
        run(self.repo, "add", "hardware/Generated/kibot.log")
        run(self.repo, "commit", "-q", "-m", "outputs")
        (gen / "kibot.log").write_text("new")
        self.assertNotIn("+dirty", source_stamp.stamp(self.repo, LOCAL))

    def test_board_name_when_given(self):
        self.assertEqual(
            source_stamp.stamp(self.repo, LOCAL, board="Relay"),
            f"github.com/feastorg/Slice_X Relay G3 r1 {self.sha}",
        )

    def test_a_quote_is_refused(self):
        pcb = self.repo / "hardware" / "BREAD_Slice.kicad_pcb"
        pcb.write_text(PCB.replace('(rev "G3 r1")', '(rev "G3 \\"r1\\"")'))
        with self.assertRaises(ValueError):
            source_stamp.stamp(self.repo, LOCAL)

    def test_a_dollar_or_backtick_is_refused(self):
        for ch in ("$", "`", "\\"):
            with self.subTest(ch=ch):
                pcb = self.repo / "hardware" / "BREAD_Slice.kicad_pcb"
                pcb.write_text(PCB.replace('(rev "G3 r1")', f'(rev "G3 {ch}r1")'))
                with self.assertRaises(ValueError):
                    source_stamp.stamp(self.repo, LOCAL)

    def test_no_title_block_rev_is_an_error(self):
        (self.repo / "hardware" / "BREAD_Slice.kicad_pcb").write_text("(kicad_pcb\n)\n")
        with self.assertRaises(ValueError):
            source_stamp.stamp(self.repo, LOCAL)


class Ci(Fixture):
    def env(self, ref: str, default: str = "main", **extra: str) -> dict[str, str]:
        event = Path(self.tmp.name) / "event.json"
        event.write_text(json.dumps({"repository": {"default_branch": default}}))
        env = {
            "GITHUB_ACTIONS": "true",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_REPOSITORY": "feastorg/Slice_X",
            "GITHUB_REF": ref,
            "GITHUB_REF_NAME": ref.rsplit("/", 1)[-1],
            "GITHUB_EVENT_PATH": str(event),
        }
        env.update(extra)
        return env

    def test_default_branch_push_stamps_the_commit(self):
        self.assertEqual(
            source_stamp.stamp(self.repo, self.env("refs/heads/main")),
            f"github.com/feastorg/Slice_X G3 r1 {self.sha}",
        )

    def test_tag_stamps_the_commit(self):
        self.assertTrue(source_stamp.stamp(self.repo, self.env("refs/tags/g3-r1")).endswith(self.sha))

    def test_pull_request_stamps_a_placeholder(self):
        """Short, so it fits a narrow board's second run; its last word never reads as a commit."""
        self.assertEqual(
            source_stamp.stamp(self.repo, self.env("refs/pull/12/merge")),
            "github.com/feastorg/Slice_X G3 r1 PR-12",
        )

    def test_other_branch_stamps_its_commit(self):
        """A manual run on another branch builds a commit that exists in the repository, so it stamps that commit
        (OpenHPID decision 7). Only a pull request's merge commit, which never lands, gets a placeholder."""
        for ref, name in (("refs/heads/feat/x", "feat/x"), ("refs/heads/x", "fix/$(id)`x`"), ("refs/heads/y", "")):
            with self.subTest(ref=ref, name=name):
                env = self.env(ref, GITHUB_REF_NAME=name)
                self.assertEqual(source_stamp.stamp(self.repo, env), f"github.com/feastorg/Slice_X G3 r1 {self.sha}")

    def test_repo_comes_from_the_ci_not_the_remote(self):
        """A fork's build names the fork; another server names its own host."""
        env = self.env("refs/heads/main", GITHUB_REPOSITORY="someone/Slice_X")
        env["GITHUB_SERVER_URL"] = "https://ghe.example.org/"
        self.assertTrue(source_stamp.stamp(self.repo, env).startswith("ghe.example.org/someone/Slice_X "))


STAMP = "github.com/feastorg/nano-328p r1 3049e3c"
RUNS = {"SOURCE_STAMP": STAMP, "SOURCE_STAMP_PATH": "github.com/feastorg/nano-328p", "SOURCE_STAMP_REV": "r1 3049e3c"}


def texts(*items: str) -> str:
    """A board or panel file holding these gr_text items, in KiCad 10's layout."""
    return "(kicad_pcb\n" + "".join(f'\t(gr_text "{t}"\n\t\t(layer "F.SilkS")\n\t)\n' for t in items) + ")\n"


class OnPanel(unittest.TestCase):
    """pcb_fab's check: each stamp text on the board reached the JLC panel, as KiKit bakes it."""

    def missing(self, board: list[str], panel: list[str]) -> list[str]:
        return source_stamp.missing_on_panel(texts(*board), texts(*panel), RUNS)

    def test_each_stamp_text_must_be_on_the_panel(self):
        one, path, rev = "${SOURCE_STAMP}", "${SOURCE_STAMP_PATH}", "${SOURCE_STAMP_REV}"
        cases = (
            ([one], [STAMP], []),
            ([one], ["nothing"], [one]),
            (["src: " + one], ["src: " + STAMP], []),
            ([path, rev], [RUNS["SOURCE_STAMP_PATH"], RUNS["SOURCE_STAMP_REV"]], []),
            ([path, rev], [RUNS["SOURCE_STAMP_PATH"]], [rev]),
            ([path, rev], [RUNS["SOURCE_STAMP_REV"]], [path]),
            # Both runs dropped, the one line kept: a run is a part of the one line, never found inside it.
            ([one, path, rev], [STAMP], [path, rev]),
            # The path run dropped, the repo printed elsewhere as plain text that is not the run's own text.
            (
                [path, rev, "see github.com/feastorg/nano-328p"],
                ["see github.com/feastorg/nano-328p", "r1 3049e3c"],
                [path],
            ),
            (["no stamp on this board"], ["nothing"], []),
            # KiKit fills every variable, so another one in a stamp text matches whatever it became.
            (["${SOURCE_STAMP} ${REVISION}"], [STAMP + " r1"], []),
            (["${SOURCE_STAMP} ${REVISION}"], ["github.com/x/y r9 0000000 r1"], ["${SOURCE_STAMP} ${REVISION}"]),
        )
        for board, panel, missing in cases:
            with self.subTest(board=board, panel=panel):
                self.assertEqual(self.missing(board, panel), missing)

    def test_a_text_box_reaches_the_panel_unbaked(self):
        """KiKit bakes only plain texts: a text box keeps ${SOURCE_STAMP}, and the panel's copied text variables
        fill it when it is plotted."""
        box = '(kicad_pcb\n\t(gr_text_box "%s"\n\t\t(layer "F.SilkS")\n\t)\n)\n'
        for on_panel, missing in (("${SOURCE_STAMP}", []), (STAMP, []), ("nothing", ["${SOURCE_STAMP}"])):
            with self.subTest(on_panel):
                found = source_stamp.missing_on_panel(box % "${SOURCE_STAMP}", box % on_panel, RUNS)
                self.assertEqual(found, missing)

    def test_unset_values_are_named(self):
        with tempfile.TemporaryDirectory() as d:
            board = Path(d) / "b.kicad_pcb"
            board.write_text(texts("${SOURCE_STAMP}"))
            run = subprocess.run(
                ["python3", str(ROOT / "scripts" / "source_stamp.py"), "--on-panel", str(board), str(board)],
                capture_output=True,
                text=True,
                env={"PATH": "/usr/bin:/bin"},
            )
            self.assertEqual(run.returncode, 1)
            self.assertIn("SOURCE_STAMP is not set", run.stderr)

    def test_the_command_exits_1_and_names_what_is_missing(self):
        with tempfile.TemporaryDirectory() as d:
            board, panel = Path(d) / "b.kicad_pcb", Path(d) / "p.kicad_pcb"
            board.write_text(texts("${SOURCE_STAMP_PATH}", "${SOURCE_STAMP_REV}"))
            for on_panel, code in ((["r1 3049e3c"], 1), (["github.com/feastorg/nano-328p", "r1 3049e3c"], 0)):
                with self.subTest(on_panel):
                    panel.write_text(texts(*on_panel))
                    run = subprocess.run(
                        ["python3", str(ROOT / "scripts" / "source_stamp.py"), "--on-panel", str(board), str(panel)],
                        capture_output=True,
                        text=True,
                        env={"PATH": "/usr/bin:/bin", **RUNS},
                    )
                    self.assertEqual(run.returncode, code, run.stderr)
                    if code:
                        self.assertIn("${SOURCE_STAMP_PATH}", run.stderr)


class RepoPath(unittest.TestCase):
    def test_remote_forms(self):
        cases = {
            "https://github.com/feastorg/Slice_X.git": "github.com/feastorg/Slice_X",
            "https://github.com/feastorg/Slice_X": "github.com/feastorg/Slice_X",
            "git@github.com:feastorg/Slice_X.git": "github.com/feastorg/Slice_X",
            "ssh://git@codeberg.org:2222/owner/repo.git": "codeberg.org/owner/repo",
            "https://gitlab.com/group/sub/repo.git": "gitlab.com/group/sub/repo",
            "https://user@gitlab.com/group/sub/repo": "gitlab.com/group/sub/repo",
        }
        for url, want in cases.items():
            with self.subTest(url):
                self.assertEqual(source_stamp.repo_path(url), want)

    def test_only_a_stamp_ending_in_a_commit_is_orderable(self):
        head = "github.com/feastorg/Slice_X G3 r1"
        self.assertTrue(source_stamp.orderable(f"{head} 3049e3c"))
        for tail in (
            "3049e3c+dirty",
            "PR-12",
            "PR-1234567",
            "3049e3c preview",
            "3049e3",
            "3049e3c1",
            "3049e3g",
            "3049e3c\n",
        ):
            with self.subTest(tail=tail):
                self.assertFalse(source_stamp.orderable(f"{head} {tail}"))
        for text in ("UNSTAMPED", "", "3049e3c"):
            with self.subTest(text=text):
                self.assertFalse(source_stamp.orderable(text))

    def test_a_path_is_not_a_remote(self):
        with self.assertRaises(ValueError):
            source_stamp.repo_path("/srv/git/board")


if __name__ == "__main__":
    unittest.main()
