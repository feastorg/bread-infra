<!--
Copy to README.md in a Slice repo, fill in each section, and delete these comments.

Keep it short: what someone landing on the repo needs to know before they open the
schematic. Facts that live in slice.yaml (format, MCU, generation, voltages) are linked,
not copied, so the two cannot disagree. Slice_SOLR's README is a fuller example.
-->

# <Board name> (<CODE>)

<!-- One paragraph: what the board does, for what kind of experiment, and its main
part (sensor, driver, interface IC). -->

**Board:** <format, e.g. S, 70 × 100 mm> · **MCU:** <e.g. Arduino Nano, socketed> ·
**Generation:** <e.g. G3> · details in [`slice.yaml`](slice.yaml)

**Site:** [schematic, board renders, fab outputs and case](https://feastorg.github.io/<repo>/)

<!-- Only for a board that switches mains or carries high current (VCAC, RLAY, RLHT):
give its rating and link its hazard notes. Delete this line on every other board. -->
**Safety:** <e.g. switches 230 V AC at up to 10 A; read [the hazard notes](docs/…) before wiring.>

## Connections

<!-- Every connector a user wires to, in the order they sit on the board. Leave out
the bus socket (J1), which every Slice shares. Say which pin is 1 and how the
silkscreen marks it, wherever a wrong guess would damage something. -->

| Ref | Label on the board | What it carries |
| --- | --- | --- |
| J2 | <label> | <pin 1: …, pin 2: …> |

## Nano pin map

<!-- Optional, but include it on any board with firmware: the MCU pin, the net it
drives or reads, and what for. D2 is the e-stop on every Slice. Rename the section
for a Pico or Nucleo board. -->

| Pin | Net | Purpose |
| --- | --- | --- |
| D2 | ESTOP | E-stop input, LOW = stop, through the buffer U2 |

## Status

<!-- Has this board been built? Tested, and how far? Link the bench records in
docs/bench/. State what is known not to work, and link the open issues for it.
Give the revision as the silkscreen title shows it, so the README and the board
agree. -->

- Built: <yes / no; the revision on the silkscreen title, e.g. G3 r1 MM-YYYY>
- Tested: <what, with a link to docs/bench/>
- Known issues: <link to issues, or "none open">

## Before ordering

<!-- The pre-fab checklist (bread-infra #82) is in bread-infra's
https://github.com/feastorg/bread-infra/blob/main/docs/jlc-ordering.md#pre-fab-checklist,
with how to order from JLC. Run it before the board's first order and after any change,
and give the commit that passed. -->

- [ ] Pre-fab checklist passed on commit <sha>, <YYYY-MM-DD>

## Use

<!-- Anything beyond plugging it into a Loaf: jumpers to set, calibration, settings in
software. Always say where the firmware lives. -->

Firmware: <`firmware/` in this repo, or the repo that holds it>. It reads the e-stop
(D2 on a Nano) with no internal pull-up, as [Slice firmware](https://github.com/feastorg/bread-infra/blob/main/spec/slice/firmware.md#e-stop-input)
requires of a G3 board.

<!-- For a Nano board; put this board's own buffer reference for U2. On a Pico or Nucleo board the
e-stop pin has no buffer and reaches the bus line: name that pin, and say instead that a sketch
which drives it HIGH can keep other Slices at run. -->

**D2 is the stack's e-stop.** Never make it an output and never switch its pull-up on: U2 keeps such
a sketch from holding the other Slices at run, but this Slice would no longer see a stop. Do not run
example sketches that use pins 2 to 5: D3, D4 and D5 are INT, SYNC and the status LED.
