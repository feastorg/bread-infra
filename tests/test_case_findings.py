"""Tests for scripts/case_findings.py. Run: python3 -m unittest discover tests"""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml
from test_board_format import TABLE, core_parts, pcb

ROOT_DIR = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("case_findings", ROOT_DIR / "scripts" / "case_findings.py")
assert SPEC is not None and SPEC.loader is not None
cf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cf)


class CaseFindings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)

    def repo_with(self, pattern: str | None = "slice-S-v0", boards: int = 1) -> Path:
        hw = {"mounting": {"pattern": pattern}, "mcu": {"form_factor": "nano"}}
        (self.repo / "slice.yaml").write_text(yaml.safe_dump({"schema_version": "2.1", "hardware": hw}))
        (self.repo / "hardware").mkdir(exist_ok=True)
        w, h = TABLE["formats"]["slice-S-v0"]["board"]
        for i in range(boards):
            board = pcb(w, h, list(core_parts("slice-S-v0", "nano").values()))
            (self.repo / "hardware" / f"Board{i}.kicad_pcb").write_text(board)
        return self.repo

    def run_main(self, repo):
        out = Path(self.tmp.name) / "findings.json"
        err = io.StringIO()
        argv = ["case_findings.py", str(repo), "--out", str(out)]
        with (
            mock.patch.object(sys, "argv", argv),
            contextlib.redirect_stderr(err),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            code = cf.main()
        return code, out, err.getvalue()

    def test_a_conforming_board_writes_its_findings(self):
        code, out, _ = self.run_main(self.repo_with())
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.read_text()), [])

    def test_geometry_is_the_checks_own(self):
        repo = self.repo_with()
        geo = Path(self.tmp.name) / "geometry.json"
        argv = ["case_findings.py", str(repo), "--out", str(Path(self.tmp.name) / "f.json"), "--geometry", str(geo)]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cf.main(), 0)
        board = next((repo / "hardware").glob("*.kicad_pcb")).read_text()
        self.assertEqual(json.loads(geo.read_text()), json.loads(json.dumps(cf.vb.board_geometry(board))))
        self.assertIsNotNone(json.loads(geo.read_text())["bus"])

    def test_a_skipped_check_is_no_case(self):
        for pattern, boards, why in ((None, 1, "meets no format"), ("slice-S-v0", 2, "2 .kicad_pcb files")):
            with self.subTest(why=why):
                code, out, err = self.run_main(self.repo_with(pattern, boards))
                self.assertEqual(code, 1)
                self.assertIn(why, err)
                self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
