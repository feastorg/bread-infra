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

## The core's 5 V buck

Each Slice makes its 5 V from the bus with U1, an AP63205. A new Slice copies this block from its
template. The format check looks at the buck's own parts, not at the diode and the two resistors.

    +12V -> Schottky diode (B340A) -> +12V_BUCK -> C1 and U1's VIN (pin 3)
    +12V -> 100k -> U1's EN (pin 2) -> 18k -> GND

- **The diode** keeps USB's 5 V off the bus ([Power](slice-interface-1.md#power)).
- **The enable divider** turns U1 on when the bus passes 7.2 to 8.1 V, and off at 6.0 to 7.4 V
  (calculated, over the limits of EN and 1 % resistors). A dip below about 7.4 V can therefore
  reset the Slice.

**Why the divider.** Without it, U1 already runs from about 3.5 V. With USB in one Slice and the
Loaf off, the bus sits at 4 to 4.6 V, and U1 runs at full duty because it cannot reach 5 V. When
the 12 V comes back, +5V overshoots before U1 regulates: to 5.2 to 5.7 V if the supply is switched
on, and to 5.6 to 7.7 V if a live supply is plugged in. The Nano's ATmega328P and U1's own FB pin
take 6.0 V at most. A bus that dips under 5 V and returns does the same. With the divider U1 starts
softly every time, and the peak stays under 5.1 V. These voltages are estimated, not measured: the
testing page of Slice_TEMP_NANO_S2L has the step that measures the peak.

**Layout rules for the divider:**

1. Both resistors sit within 3 mm of pin 2, on pin 2's side of U1.
2. EN's track goes straight to them, with no via, and never past SW, L1, C2 or BST.
3. The 100k taps +12V ahead of the diode, or the bus net itself on a board without the diode.
4. EN (pin 2) and VIN (pin 3) are neighbours and were tied. Cut them apart on the copper as well as
   on the sheet.
5. A board that cannot keep rules 1 and 2 adds 1 nF from EN to ground at pin 2. No more than that:
   a large capacitor keeps EN up after the bus has gone, and U1 then does not start softly.

**Which boards have it.** Slice_TEMP_NANO_S2L, both Nucleo templates and the four PRTO boards have
the diode and the divider (main, 2026-12-24). The other Nano Slices and Slice_FPSG get the divider
one by one: a board has it if its schematic shows 100k and 18k at U1's pin 2. The Pico templates and
Slice_STPC have neither. Their own USB does not reach +5V, but their U1 still runs on a bus that
another Slice's USB feeds. **If any Slice
on the Loaf lacks the divider, unplug USB from every Slice before you switch the Loaf off, and plug
it in again only when the Loaf is on.**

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
