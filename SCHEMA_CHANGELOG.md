# Schema Changelog

All notable changes to BREAD manifest schemas.

Format: [Keep a Changelog](https://keepachangelog.com/)

---

## [Unreleased]

---

## schema-v2.5 — 2026-12-15

### Added

- Grain schema 1.1 and loaf schema 2.1: `hardware.exceptions` in
  `schemas/grain.schema.json` and `schemas/loaf.schema.v2.json`, the same
  entries as the slice's, for the copper weight, JLC side and fabrication
  warnings (#171). An `item` is only `copper`, `jlc_side[:<ref>]` or
  `fab[.<item>]`: nothing reads another on a Grain or a Loaf, which have no
  format check. Optional; a manifest that uses it says
  `grain_schema_version: "1.1"` or `schema_version: "2.1"`.
  `grain_schema_version` accepts `"1.0"` and `"1.1"`.

### Changed

- Slice and loaf schema 2.x: the description of `status` says `released` means
  a full GitHub release of the board's tag, not a tag alone (#147). Validation
  is unchanged.

---

## schema-v2.4 — 2026-12-08

### Added

- Slice schema 2.4: `hardware.legend` in `schemas/slice.schema.v2.json`, the
  text the case engraves on the front panel: a `name` and `groups`, each a
  `header` over its `refs`' pads with optional pin `labels` of 3 characters or
  fewer (#65). Optional: without it the panel carries the name alone. A
  manifest that uses it says `schema_version: "2.4"`.

---

## schema-v2.3 — 2026-12-07

### Added

- Slice schema 2.3: `hardware.heights` in `schemas/slice.schema.v2.json`, a
  map of part reference to how far the part stands off the board on its own
  side, in mm, for a part its 3D model does not show. The case build checks it
  against the case (bread-mechanical#40). Optional, so every 2.0 to 2.2
  manifest stays valid; a manifest that uses it says `schema_version: "2.3"`.

---

## schema-v2.2 — 2026-12-04

### Added

- Slice schema 2.2: `hardware.core` in `schemas/slice.schema.v2.json`, `v0` or
  `v1`, the version of the board's core in `spec/slice/formats.yaml`. The
  format check in `validate_board.py` reads it. Optional, `v0` when absent, so
  every 2.0 and 2.1 manifest stays valid; a manifest that uses it says
  `schema_version: "2.2"`.

---

## schema-v2.1 — 2026-12-03

### Added

- Slice schema 2.1: `hardware.exceptions` in `schemas/slice.schema.v2.json`,
  a list of `{item, reason, retire_by, issue}` (`item` and `reason`
  required) naming where a board knowingly differs from its format in
  `spec/slice/formats.yaml`. The format check in `validate_board.py` reports
  a matching finding as excepted. Optional, so every 2.0 manifest stays
  valid; a manifest that uses it says `schema_version: "2.1"`.

---

## schema-v2.0 — 2026-11-27

### Added

- Slice and loaf schema 2.0: `schemas/slice.schema.v2.json` and
  `schemas/loaf.schema.v2.json`. 2.0 keeps the 1.0 fields a tool reads or a
  reader needs, under the same paths, and removes the rest. It adds
  `hardware.interface` (`SI1`), gives `status` the lifecycle values
  `concept · development · built · released · retired`, and limits
  `mounting.pattern` to `slice-S-v0`, `slice-L-v0` or null. Loaf 2.0 has no
  `hw_gen_supported`. 1.0 is unchanged; the validator picks 2.0 when
  `schema_version` is `2.x`.

### Changed

- `hw_gen_current` and `hw_gen_supported` in the slice and loaf schemas are
  defined as the fleet-wide generation (G1, G2, G3…), not a per-board design
  counter. A design in `hardware/` carries the generation it is heading for.
  The types are unchanged; the values in existing manifests are updated
  separately (#24). Definitions in `spec/terminology.md`.

---

## grain-v1.0 — 2026-06-12

Initial GRAIN manifest schema.

### Added

- `schemas/grain.schema.json` — new schema for `grain.yaml` GRAIN manifests
- Required fields: `grain_schema_version`, `id`, `name`, `category`, `status`,
  `summary`, `license.hardware`, `repository.url`
- Optional fields: `version.hardware`, `compatibility`, `related_slices`,
  `hardware.form_factor`, `hardware.pcb_layers`, `firmware.language`,
  `firmware.framework`, `license.firmware`, `license.documentation`,
  `metadata.tags`, `metadata.updated`
- Category enum: `shield | card | adapter | module`
- Status enum: `concept | prototype | released | deprecated`
- Separate from `slice.schema.json` — no shared base (see grain-decisions.md D6)

---

## [1.0] — 2026-05-19

Initial stable schema release.

### Added

- All top-level sections: identity, version, compatibility, hardware, electrical, interfaces, capabilities, firmware, protocol, software, artifacts, manufacturing, validation, safety, dependencies, related, maintainers, license, repository, metadata
- MCU expanded object model (`type`, `form_factor`, `primary`, `supported[]`)
- Bus address exclusively under `interfaces.host` (not duplicated in electrical)
- Category enum aligned with BREADS taxonomy
- Status lifecycle enum
- Nullable pattern for optional/unknown fields
