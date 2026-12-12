---
title: "YYYY-MM-DD: short description"
parent: Bench Records
---

<!-- Copy to docs/bench/YYYY-MM-DD-<short-slug>.md and add a row to
     docs/bench/README.md. Guide: bread-infra spec/slice/bench-records.md.
     Delete these comments and any section that does not apply. -->

# YYYY-MM-DD: short description

**Verifies:** <issue or PR links>
**By:** <name>

## Setup

| | |
| --- | --- |
| Firmware | `<commit>`, env `<pio env>` <!-- note any uncommitted changes --> |
| Board | <generation and revision, e.g. G3 r1>, <MCU>, silkscreen stamp `<e.g. github.com/feastorg/Slice_RLAY G3 r1 ed1e7ac, or none>` <!-- and anything unusual about this board --> |
| Release | <link to the board's release, or to the CI run its files came from> |
| Fabrication | <fab>, received <YYYY-MM>, <n> built, <n> tested |
| Differences from the order sheet | <changed settings, substituted parts, rework, or none> |
| Controller | <what sends commands, and over what: serial, I2C> |
| Outputs | <what is connected: motors, encoders, heaters, nothing> |

## Steps and Results

| Step | Expected | Observed | Result |
| --- | --- | --- | --- |
| <command or action> | <what should happen> | <what you saw> | pass / fail / skipped |

## Raw Output

```text
<paste output here, or link docs/bench/assets/<record>/...>
```

## Not Checked

- <steps skipped, things not observable on this rig, limits of the result>

## Notes

<!-- Anything odd. Later corrections go here as dated notes; don't rewrite
     the results above. -->
