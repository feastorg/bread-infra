# Ordering a board from JLC

JLC makes the board and places the stocked SMD parts. Everything else is soldered by
hand: through-hole parts, connectors, modules (Nano, Pico, Nucleo and other carriers),
parts JLC does not stock, and parts JLC prices far above the distributors'. CI makes the
files for both halves from the schematic.

## The `LCSC` field

Each fitted symbol carries one field, `LCSC`, holding one of:

| Value | Meaning |
| --- | --- |
| a JLC/LCSC part number, e.g. `C17414` | JLC places it |
| `hand` | soldered by hand |

A part whose `LCSC` is empty also goes on the hand-assembly list, so a part is never
dropped from both. The pre-fab check (below) still asks for a value on every SMD part,
so leaving one empty is never a decision nobody made. Before giving a part a C-number,
check the LCSC listing's package against the footprint.

Every fitted part also needs an `MPN`: the hand-assembly list is a shopping list.

A part marked DNP in KiCad is in none of the JLC files.

## The files

`make pcb_fab` (the KiBot CI Fab job) writes them to `hardware/Generated/JLC/`. They are
in each CI run's `kibot-site` artifact, and on the board's site under `kibot/`.

| File | What it is | Where it goes |
| --- | --- | --- |
| `<board>_JLC_gerbers.zip` | Gerbers and drill files of the JLC panel (below) | JLC's order page, "Add gerber file" |
| `<board>_JLC_BOM.csv` | Comment, Designator, Footprint, LCSC Part #: the parts whose `LCSC` is a C-number | PCB Assembly, "Add BOM file" |
| `<board>_JLC_CPL.csv` | Designator, Mid X, Mid Y, Layer, Rotation for the same parts, in panel coordinates | PCB Assembly, "Add CPL file" |
| `<board>_hand_assembly.csv` | Reference, Value, Footprint, MPN, Description: every other fitted part | not uploaded: buy and solder these |
| `<board>_JLC_panel_top.png`, `<board>_JLC_panel_bottom.png` | the panel, each side | not uploaded: to check the rails |

`<board>` is the board's repo name, e.g. `Slice_HEAT_JLC_BOM.csv`, so the files of boards
ordered together never mix. `hardware/Makefile` passes it to KiBot as `-E BOARD=...`: the
GitHub repo in CI, otherwise the name of the folder above `hardware/`, and `make pcb_fab
BOARD=<name>` sets it by hand. KiBot run without it falls back to the KiCad file name.

The BOM has one line per C-number. The CPL rotations carry KiBot's built-in JLC
corrections (`_rot_footprint_jlcpcb`), which cover common packages only.

## The JLC panel

JLC's Standard PCBA needs edge rails and fiducials. We add our own, the same on every
board, so JLC adds nothing. The `jlc_panel` output (KiBot's `panelize`, which runs KiKit)
puts the one board in a panel with:

- 5 mm rails on the two side edges, 2 mm from the board: the board's top and bottom in
  KiCad, since x runs from the bus edge to the front edge (`spec/slice/formats.yaml`,
  "Board frame"). No rail on the bus or front edge;
- tabs 3 mm wide, at most 25 mm apart, joined to the board by mouse bites: 0.5 mm holes at
  0.8 mm, tangent to the board edge, so the board's outline, notches and holes stay as
  drawn, arcs included. No V-cut;
- 3 fiducials on each side, on the rails at three of the four corners: 1 mm copper, 2 mm
  mask opening, 3.85 mm from the panel's top or bottom edge and 15 mm from its end;
- 4 tooling holes of 2 mm, on the rails, 2.5 mm from the edge and 5 mm from the end.

`pcb_fab` makes the panel's PCB in `hardware/Generated/Panel/`, then runs KiBot again on it
for the Gerber zip, the CPL and the two renders; the BOM and the hand-assembly list come
from the board. After assembly, snap the rails off at the mouse bites and sand the stubs.

Most boards have SMD parts on both sides, since the buck converter sits on the bottom, so
the order is a two-sided assembly.

A board takes these files once its `hardware/config.kibot.yaml` and `hardware/Makefile`
are the current templates (`templates/config.kibot.2layer.yaml` or `4layer`, and
`templates/hardware.Makefile`). Copy both: the Makefile names outputs only the new config
defines.

## Order form settings

JLC reads none of these from the Gerbers: set each on the order form. A value marked
"check on the form" is not confirmed from the board or our configs.

| Setting | Value | Why |
| --- | --- | --- |
| Layers | the board's copper layer count: 2, or 4 on a 4-layer board | `hardware/config.kibot.yaml` is the 2- or 4-layer template to match |
| PCB thickness | 1.6 mm | the case is built around a 1.6 mm board, and the slot takes 1.4 to 1.8 mm (`spec/slice/formats.yaml`). The KiCad stackups say 1.6 or 1.67 mm; the form is what counts |
| Via covering | Tented | the Gerbers tent every via (`tent_vias: true`). JLC may propose Epoxy Filled & Capped when vias sit in pads with no paste, such as a heatsink pad or a net tie: set it back to Tented |
| Surface finish | lead-free HASL | chosen for the fleet. Most boards' KiCad stackups still say Immersion gold; the form is what counts |
| PCB Assembly | on, both sides | every core-v1 board has SMD parts on the bottom (bread-infra #117); confirm with the CPL's `Layer` column |
| Assembly files | `<board>_JLC_BOM.csv` and `<board>_JLC_CPL.csv` | the Gerber zip goes on the PCB part of the form |
| Edge rails and fiducials | added by customer (label: check on the form) | the panel carries our own rails and fiducials |
| Tooling holes | added by customer (label: check on the form) | the panel carries our own 4 tooling holes |
| Remove the rails | not selected | the rails are snapped off by hand after assembly |
| Other options (colour, PCBA type) | check on the form | not set by our files |

The pre-fab check fails on a via in or touching an SMD pad that takes paste: the hole
draws the solder away from the joint. A via in a pad with no paste is listed as
information only.

## Ordering

1. Run the pre-fab check, and fix what it lists:

   ```sh
   python3 scripts/validate_board.py <board repo> --master-lib <KiCad-Master-Lib> --prefab
   ```

   Without `--prefab` the validator prints one advisory line on the same check and does
   not fail on it. Footprints with nothing to buy are skipped and listed: no copper pad
   (an NPTH mounting hole, a logo), a solder jumper (`allow_soldermask_bridges`), or an
   SMD footprint with no pad on a paste layer (a test or thermal pad).
2. Tick the README's "Before ordering" checklist.
3. Take the four files from the CI run of the commit being ordered.
4. On JLC, upload the Gerber zip and set the options in "Order form settings" above.
5. Upload the BOM and the CPL. Check that every BOM line matched a part, and that no part
   JLC reports as missing should have been on the hand-assembly list.
6. Check every part's placement and rotation in JLC's placement preview, and fix any that
   is off before paying. This step is not automated: the rotation corrections are a table
   of common packages, and a part outside it, or a footprint drawn in another orientation,
   comes out turned.
7. Order the hand-assembly parts from the list.
