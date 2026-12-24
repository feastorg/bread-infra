# Slice board formats

[`formats.yaml`](formats.yaml) holds every Slice fact drawn on the board: the
outline, the bus row, the mounting holes, the zones the case imposes, and
where each MCU's core parts sit. Each value names its source in a comment.
`scripts/validate_board.py` checks a board against it.

## Frame

Millimetres, in the board's own frame as a designer sees it in KiCad, as in
[Slice Interface 1](slice-interface-1.md#slice-board-formats): the bus edge on
the left, x from the bus edge toward the front edge, y up from the bottom
edge (the edge the MCU's USB faces).

The check puts a board in this frame from its Edge.Cuts outline: x from the
outline's left edge, y from its bottom edge. Where the board sits on KiCad's
page does not matter. Part positions are footprint origins, `rot` is KiCad's
footprint rotation, and `side` is `F` or `B`.

## One home per fact

A fact drawn in the board frame is written here once. bread-infra reads
nothing from other repositories. When a Slice's CI builds its case, the case
library in bread-mechanical reads this file, at the bread-infra version the
Slice pins. bread-mechanical keeps only what the case and backplane share, in
its slot interface. Where the case puts
a keep-out on the board (the bus window, the bosses, the front opening), the
number lives here. [Slice front panel](front-panel.md) explains the front
opening and its rules.

## Versions

A format's name carries its version. `slice-S-v0` and `slice-L-v0` are the
SI1 boards as built today, taken from the public templates. A changed outline
or zone is a new pattern, such as `slice-S-v1`, and a slice moves to it by
changing `hardware.mounting.pattern` in its `slice.yaml`. Nothing changes
under a board that has not moved.

The core has its own version, `hardware.core` (schema 2.2), `v0` when absent.
Core `v1` differs from `v0` in the status LED and its 100 nF capacitor, and
on the nano core in the Nano: `v1` takes the socketed Nano only
(`Arduino_Nano_Headers`), which the case's USB port and plug are checked
against. A core lists what its versions change under `versions`.

## What the check looks at

The check reads `hardware.mounting.pattern`, `hardware.mcu.form_factor` and
`hardware.core` from `slice.yaml`, and the one `.kicad_pcb` in `hardware/`.

- **Outline, corner radius, holes and bus row**, against the format, within
  its `tolerance`. The bus row is the centroid of the bus socket's pads.
- **Core**: each part of the MCU's core, found by reference (a list accepts
  any of them) and, where two match, the one with the expected footprint, else
  the nearest. It must be present, have that footprint, and sit at its
  position, rotation and side within the core's tolerance. A finding gives
  the offset.
- **Zones**: a keep-out zone may hold only what its `allow` lets in (`bus`,
  the bus socket). A zone with `holds` is where those parts go: a matching
  part outside it is a finding. A part's extent is its courtyard, on either
  side, or its pads' bounding box where it has no courtyard; the finding says
  which. A courtyard is judged by its own shape, so a rotated part's bounding
  box does not stand in for it. A part occupies its own side, and both sides
  if it has plated through-hole pads or a courtyard on both sides.
  Mounting-hole footprints are left out.
- **Front edge** (`zones.front_edge`): no part past W + 0.3, the back of the
  front panel's face ([front panel](front-panel.md)). A Slice that keeps one
  declares it in `hardware.exceptions`, and the case notches the panel for it.
- **Hole keep-out**: no part within `holes.keepout_r` of a hole centre.

Findings are named so an exception can match them: `outline`, `corner_r`,
`bus`, `holes`, `holes.keepout:R3`, `core.led`, `zones.bus_window:D1`.

A board with `pattern: null`, or a pattern with no entry here, is skipped
with a message. A board whose MCU has no core in its format is checked
without the core, and says so.

## Exceptions

Where a board knowingly differs from its format, its `slice.yaml` says so
(schema 2.1, [manifest spec](slice-manifest-spec.md)):

```yaml
hardware:
  exceptions:
    - item: core.led
      reason: LED moved beside the light pipe
      retire_by: core v1
      issue: 12
```

`item` matches a finding of that name, and the findings under it: `core`
covers `core.led`, and `zones.front_io` covers `zones.front_io:J2`. A matched
finding is reported as excepted, with its reason, and does not fail. An
exception that matches no finding is itself a finding, so a fixed board
drops its exception.

Some items are not the format check's: `copper` (outer copper other than
1 oz), `jlc_side:<ref>` (a JLC-placed part on B.Cu) and `fab.<what>` (a
thickness, finish or color off the fabrication baseline). `validate_board.py`
judges them as warnings that never fail, with the same matching; see
Ordering from JLC, [copper weight and assembly side](../../docs/jlc-ordering.md#copper-weight-and-assembly-side)
and [fabrication baseline](../../docs/jlc-ordering.md#fabrication-baseline).

## Modes

```sh
python3 scripts/validate_board.py <repo> --master-lib <KiCad-Master-Lib>                    # report
python3 scripts/validate_board.py <repo> --master-lib <KiCad-Master-Lib> --format enforce   # enforce
```

- **report** (the default) prints the findings and never fails, so a slice
  that has not met its format keeps a green CI.
- **enforce** fails on every finding that is not excepted. The templates run
  it; a slice moves to it once it meets its format.

A zone marked `enforced: false` is reported in both modes and never fails.
In v0 that is `front_io`: connectors outside the front opening are listed,
not failed, until the opening's width is settled on the real case.
