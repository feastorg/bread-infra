# grain.yaml — Manifest Spec

The `grain.yaml` file at the root of a Grain repo is the machine-readable
manifest that enables discovery, validation, and indexing on the FEAST site.

Validate with:

```sh
python bread-infra/scripts/validate_manifest.py grain.yaml
```

Schema: [`schemas/grain.schema.json`](../../schemas/grain.schema.json) (JSON Schema Draft 2020-12)  
Template: [`templates/grain.yaml.template`](../../templates/grain.yaml.template)

---

## Required fields

| Field | Type | Description |
|---|---|---|
| `grain_schema_version` | string | Schema version: `"1.0"`, or `"1.1"` for a manifest that uses `hardware.exceptions` |
| `id` | string | Repo name slug — lowercase, underscores → hyphens (e.g. `can-nano-shield`) |
| `name` | string | Human display name |
| `category` | enum | `shield` \| `card` \| `adapter` \| `module` |
| `status` | enum | `concept` \| `prototype` \| `released` \| `deprecated` |
| `summary` | string | One-line description (≤ 120 chars) |
| `license.hardware` | string | SPDX expression (e.g. `CERN-OHL-S-2.0`) |
| `repository.url` | string | HTTPS URL of the GitHub repo |

## Optional fields

| Field | Type | Description |
|---|---|---|
| `version.hardware` | string \| null | Hardware version string |
| `compatibility` | list[string] \| null | What this grain connects to or is designed for |
| `related_slices` | list[string] \| null | Slice repo names this grain works with (e.g. `Slice_STPC`) |
| `hardware.form_factor` | string \| null | Physical form descriptor (e.g. `arduino-nano-shield`, `pcie-edge`) |
| `hardware.pcb_layers` | integer \| null | Number of copper layers |
| `hardware.exceptions` | list | 1.1. Where the board knowingly differs from a fleet rule: a list of `item` (`copper` for outer copper other than 1 oz, `jlc_side:<ref>` for a JLC-placed part on B.Cu, `fab.mask` and the other `fab.*` items for the fabrication baseline), `reason`, and optionally `retire_by` and `issue`, as in the [Slice manifest](../slice/slice-manifest-spec.md). Read by `validate_board.py`'s copper weight, JLC side and fabrication warnings; see [Ordering from JLC](../../docs/jlc-ordering.md#copper-weight-and-assembly-side) |
| `firmware.language` | string \| null | Firmware language (e.g. `C++`) — omit section if no firmware |
| `firmware.framework` | string \| null | Firmware framework (e.g. `arduino`, `platformio`) |
| `license.firmware` | string \| null | SPDX expression for firmware license |
| `license.documentation` | string \| null | SPDX expression for documentation license |
| `metadata.tags` | list[string] \| null | Searchable tags |
| `metadata.updated` | string \| null | ISO 8601 date of last manifest update (e.g. `2026-06-12`) |

## Fields intentionally absent (vs slice.yaml)

The following fields from the Slice manifest are not present in grain.yaml
because Grains do not participate in the BREADS Slice interface:

- `interfaces.host` — no I2C address or bus role
- `capabilities` — no ADPP capability model
- `protocol` — no CRUMBS/ADPP
- `electrical.power_consumption` — Grains do not sit on the Slice bus power rail
- `hw_gen_current` / `hw_gen_supported` — Grains are not given a generation
- `compatibility.slice_spec` / `crumbs_protocol` / `anolis_provider_api`

## Title block and releases

With no generation, a Grain's revision is `r<n>` alone. The board's and the
schematic's title block give:

- title: the repo id, e.g. `nano-328p`;
- rev: `r1`, `r2`, ...;
- date: the date of the revision.

The source stamp carries that rev (`github.com/feastorg/nano-328p r1 3049e3c`),
and a release is tagged with it: `r1`, `r2`, ... (`scripts/board_release.py`,
[Releasing a board](../../docs/jlc-ordering.md#releasing-a-board)). A Slice's or
a Loaf's revision is `G3 r1`, tagged `g3-r1`.

---

## Example

```yaml
grain_schema_version: "1.0"

id: "can-nano-shield"
name: "CAN Nano Shield"
status: "released"
category: "shield"
summary: "Arduino Nano-form-factor CAN bus shield for the FEAST ecosystem."

version:
  hardware: "1.0.0"

license:
  hardware: "CERN-OHL-S-2.0"
  firmware: "MIT"
  documentation: "CC-BY-SA-4.0"

repository:
  url: "https://github.com/feastorg/can-nano-shield"

compatibility:
  - "Arduino Nano"
  - "Arduino Nano Every"

related_slices: null

hardware:
  form_factor: "arduino-nano-shield"
  pcb_layers: 2

firmware:
  language: "C++"
  framework: "arduino"

metadata:
  tags: ["can", "shield", "nano"]
  updated: "2026-06-12"
```
