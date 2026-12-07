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

## Connections

<!-- Every connector a user wires to, in the order they sit on the board. Leave out
the bus socket (J1), which every Slice shares. Say which pin is 1 and how the
silkscreen marks it, wherever a wrong guess would damage something. -->

| Ref | Label on the board | What it carries |
| --- | --- | --- |
| J2 | <label> | <pin 1: …, pin 2: …> |

## Status

<!-- Has this board been built? Tested, and how far? Link the bench records in
docs/bench/. State what is known not to work, and link the open issues for it. -->

- Built: <yes / no; which generation and revision>
- Tested: <what, with a link to docs/bench/>
- Known issues: <link to issues, or "none open">

## Use

<!-- Optional. Anything beyond plugging it into a Loaf: jumpers to set, calibration,
firmware to flash, settings in software. Leave the section out if there is nothing. -->
