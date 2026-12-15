"""Tests for scripts/validate_manifest.py and the v2 schemas. Run: python3 -m unittest discover tests"""

import copy
import importlib.util
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("validate_manifest", ROOT / "scripts" / "validate_manifest.py")
assert SPEC is not None and SPEC.loader is not None
validate_manifest = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validate_manifest)

SLICE_V2 = {
    "schema_version": "2.0",
    "id": "slice-dcmt",
    "name": "DC Motor Controller",
    "summary": "Two brushed DC motor channels.",
    "category": "actuation",
    "status": "development",
    "hardware": {
        "hw_gen_current": 3,
        "interface": "SI1",
        "pcb": {"layers": 2, "dimensions": "70mm x 100mm", "thickness": "1.6mm"},
        "mounting": {"pattern": "slice-S-v0"},
        "mcu": {"form_factor": "nano"},
    },
    "interfaces": {"host": {"address_default": 18}},
    "metadata": {"tags": ["motor"]},
}

LOAF_V2 = {
    "schema_version": "2.0",
    "id": "loaf-x004",
    "name": "Four-slot backplane",
    "summary": "Four Slice slots and a chain connector.",
    "role": "backplane",
    "status": "development",
    "hardware": {"hw_gen_current": 3, "interface": "SI1", "pcb": {"layers": 2}},
    "interconnect": {"slice_slots": 4, "bus": {"type": "i2c"}},
}

GRAIN = {
    "grain_schema_version": "1.0",
    "id": "nano-328p",
    "name": "Nano 328P",
    "category": "module",
    "status": "prototype",
    "summary": "Nano-format ATmega328P board.",
    "license": {"hardware": "CERN-OHL-S-2.0"},
    "repository": {"url": "https://github.com/feastorg/nano-328p"},
    "hardware": {"form_factor": "arduino-nano", "pcb_layers": 2},
}

BAD_EXCEPTIONS = {
    "no reason": {"item": "holes"},
    "no item": {"reason": "why"},
    "empty item": {"item": "", "reason": "why"},
    "unknown key": {"item": "holes", "reason": "why", "owner": "me"},
}


class Manifests(unittest.TestCase):
    def check(self, filename, manifest):
        """Write the manifest under its real filename and validate it the way CI does."""
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / filename
            path.write_text(yaml.safe_dump(manifest))
            schema = validate_manifest.find_schema(None, path)
            return schema.name, validate_manifest.validate(path, schema)

    def test_v2_slice_passes_against_v2(self):
        self.assertEqual(self.check("slice.yaml", SLICE_V2), ("slice.schema.v2.json", []))

    def test_v2_loaf_passes_against_v2(self):
        self.assertEqual(self.check("loaf.yaml", LOAF_V2), ("loaf.schema.v2.json", []))

    def test_v1_manifest_still_uses_v1(self):
        m = yaml.safe_load((ROOT / "templates" / "slice.yaml.template").read_text())
        self.assertEqual(self.check("slice.yaml", m), ("slice.schema.json", []))

    def test_minimal_slice_without_optional_fields(self):
        m = copy.deepcopy(SLICE_V2)
        for key in ("interfaces", "metadata"):
            del m[key]
        m["hardware"]["mcu"] = None
        m["hardware"]["mounting"]["pattern"] = None
        self.assertEqual(self.check("slice.yaml", m)[1], [])

    def test_exceptions(self):
        m = copy.deepcopy(SLICE_V2)
        m["schema_version"] = "2.1"
        m["hardware"]["exceptions"] = [
            {"item": "core.led", "reason": "LED moved for the light pipe", "retire_by": "slice-S-v1", "issue": 12},
            {"item": "zones.front_io:J2", "reason": "terminals on the top edge"},
        ]
        self.assertEqual(self.check("slice.yaml", m), ("slice.schema.v2.json", []))
        for label, entry in BAD_EXCEPTIONS.items():
            with self.subTest(label):
                m["hardware"]["exceptions"] = [entry]
                self.assertNotEqual(self.check("slice.yaml", m)[1], [])

    def test_grain_and_loaf_exceptions(self):
        grain = copy.deepcopy(GRAIN)
        grain["grain_schema_version"] = "1.1"
        loaf = copy.deepcopy(LOAF_V2)
        loaf["schema_version"] = "2.1"
        for filename, m, schema in (
            ("grain.yaml", grain, "grain.schema.json"),
            ("loaf.yaml", loaf, "loaf.schema.v2.json"),
        ):
            with self.subTest(filename):
                m["hardware"]["exceptions"] = [{"item": "jlc_side:C11", "reason": "bottom side", "issue": 5}]
                self.assertEqual(self.check(filename, m), (schema, []))
                for item in ("copper", "jlc_side", "jlc_side:C11", "fab", "fab.mask"):
                    with self.subTest(f"{filename}: {item}"):
                        m["hardware"]["exceptions"] = [{"item": item, "reason": "why"}]
                        self.assertEqual(self.check(filename, m), (schema, []))
                # Nothing reads another item on a Grain or a Loaf (no format check), so the schema refuses it.
                out_of_scope = {"format item": "holes", "typo": "jlc-side:C11", "fabx": "fabx", "fab colon": "fab:mask"}
                # An entry whose item is holes gets copper instead, so it fails for its own reason, not the pattern.
                malformed = {
                    k: {**e, "item": "copper"} if e.get("item") == "holes" else e for k, e in BAD_EXCEPTIONS.items()
                }
                for label, entry in {
                    **malformed,
                    **{k: {"item": v, "reason": "why"} for k, v in out_of_scope.items()},
                }.items():
                    with self.subTest(f"{filename}: {label}"):
                        m["hardware"]["exceptions"] = [entry]
                        self.assertNotEqual(self.check(filename, m)[1], [])

    def test_grain_schema_versions(self):
        for version, ok in (("1.0", True), ("1.1", True), ("1.2", False), ("2.0", False)):
            with self.subTest(version):
                m = copy.deepcopy(GRAIN)
                m["grain_schema_version"] = version
                self.assertEqual(self.check("grain.yaml", m)[1] == [], ok)

    def test_core(self):
        m = copy.deepcopy(SLICE_V2)
        m["schema_version"] = "2.2"
        for core in ("v0", "v1"):
            with self.subTest(core):
                m["hardware"]["core"] = core
                self.assertEqual(self.check("slice.yaml", m), ("slice.schema.v2.json", []))
        for core in ("v2", "", 1, None):
            with self.subTest(core):
                m["hardware"]["core"] = core
                self.assertNotEqual(self.check("slice.yaml", m)[1], [])

    def test_heights(self):
        m = copy.deepcopy(SLICE_V2)
        m["schema_version"] = "2.3"
        m["hardware"]["heights"] = {"J3": 45, "U1": 18.5}
        self.assertEqual(self.check("slice.yaml", m), ("slice.schema.v2.json", []))
        for label, heights in {
            "zero": {"J3": 0},
            "negative": {"J3": -1},
            "text": {"J3": "45 mm"},
            "blank ref": {"": 4},
            "ref with a space": {"J 3": 4},
            "list": [45],
        }.items():
            with self.subTest(label):
                m["hardware"]["heights"] = heights
                self.assertNotEqual(self.check("slice.yaml", m)[1], [])

    def test_legend(self):
        m = copy.deepcopy(SLICE_V2)
        m["schema_version"] = "2.4"
        m["hardware"]["legend"] = {
            "name": "AQPH",
            "groups": [
                {"header": "pH PROBE", "refs": ["J2"], "labels": [{"ref": "J3", "pads": [1, "2"], "text": "V+"}]}
            ],
        }
        self.assertEqual(self.check("slice.yaml", m), ("slice.schema.v2.json", []))
        bad = {
            "no header": {"groups": [{"refs": ["J2"]}]},
            "long label": {"groups": [{"header": "X", "labels": [{"ref": "J3", "text": "LONG"}]}]},
            "label without text": {"groups": [{"header": "X", "labels": [{"ref": "J3"}]}]},
            "unknown key": {"name": "A", "colour": "red"},
        }
        for label, legend in bad.items():
            with self.subTest(label):
                m["hardware"]["legend"] = legend
                self.assertNotEqual(self.check("slice.yaml", m)[1], [])

    def test_rejections(self):
        cases = {
            "dropped field": lambda m: m.update(license={"hardware": "CERN-OHL-S-2.0"}),
            "old status": lambda m: m.update(status="prototype"),
            "old pattern": lambda m: m["hardware"]["mounting"].update(pattern="slice-standard-v0"),
            "no interface": lambda m: m["hardware"].pop("interface"),
            "no thickness": lambda m: m["hardware"]["pcb"].pop("thickness"),
            "v1 mcu fields": lambda m: m["hardware"]["mcu"].update(primary="ATmega328P"),
        }
        for label, change in cases.items():
            with self.subTest(label):
                m = copy.deepcopy(SLICE_V2)
                change(m)
                self.assertNotEqual(self.check("slice.yaml", m)[1], [])


if __name__ == "__main__":
    unittest.main()
