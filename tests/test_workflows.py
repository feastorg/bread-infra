"""Tests for the reusable workflows. Run: python3 -m unittest discover tests"""

import unittest
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
RUN = "${{ github.run_id }}"


def cache_steps() -> list[tuple[str, str, dict]]:
    """Every actions/cache step: (workflow, job, the step's `with`)."""
    found = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for job_id, job in yaml.safe_load(path.read_text())["jobs"].items():
            for step in job.get("steps", []):
                if step.get("uses", "").startswith("actions/cache@"):
                    found.append((path.name, job_id, step["with"]))
    return found


class TestCaches(unittest.TestCase):
    def test_3d_model_caches_save_every_run(self):
        # actions/cache never overwrites a key: a fixed key saves once, and an empty first entry stays
        # empty for good (#89). Key each run, and restore the newest entry of the same prefix.
        steps = cache_steps()
        self.assertIn(("build-case.yml", "board-step"), {(wf, job) for wf, job, _ in steps})
        for wf, job, step in steps:
            with self.subTest(workflow=wf, job=job):
                key = step["key"]
                self.assertTrue(key.endswith(RUN), key)
                prefix = key.removesuffix(RUN)
                self.assertEqual(step["restore-keys"].split(), [prefix])
                self.assertFalse("cache_3d-v1".startswith(prefix), "would restore the empty cache_3d-v1 entry")

    def test_fab_keeps_no_3d_model_cache(self):
        # Fab's outputs are all 2D, so it downloads no model: a cache there only saves an empty entry.
        self.assertNotIn(("kibot-ci.yml", "Fab"), {(wf, job) for wf, job, _ in cache_steps()})
        self.assertNotIn("KIBOT_3D_MODELS", (WORKFLOWS / "kibot-ci.yml").read_text())


if __name__ == "__main__":
    unittest.main()
