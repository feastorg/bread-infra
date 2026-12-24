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
dropped from both. A part with no footprint, such as a connector's housing, goes there too,
and cannot take a C-number: JLC places by footprint. The pre-fab check (below) still asks for a value on every SMD part,
so leaving one empty is never a decision nobody made. Before giving a part a C-number,
check the LCSC listing's package against the footprint.

Every part to buy, fitted or only in the schematic, also needs an `MPN`: the hand-assembly
list is a shopping list.

A part marked DNP in KiCad is in none of the JLC files.

## The files

`make pcb_fab` (the KiBot CI Fab job) writes them to `hardware/Generated/JLC/`. They are
in each CI run's `kibot-site` artifact, and on the board's site under `kibot/`.

| File | What it is | Where it goes |
| --- | --- | --- |
| `<board>_JLC_order.md` | the order sheet (below): whether the board is ready to order, and every value the order form asks for | not uploaded: read it first |
| `<board>_JLC_gerbers.zip` | Gerbers and drill files of the JLC panel (below) | JLC's order page, "Add gerber file" |
| `<board>_JLC_BOM.csv` | Comment, Designator, Footprint, LCSC Part #: the parts whose `LCSC` is a C-number | PCB Assembly, "Add BOM file" |
| `<board>_JLC_CPL.csv` | Designator, Mid X, Mid Y, Layer, Rotation for the same parts, in panel coordinates | PCB Assembly, "Add CPL file" |
| `<board>_hand_assembly.csv` | Reference, Value, Footprint, MPN, Description: every other fitted part with something to buy, by the pre-fab check's rule (a net tie, a solder jumper or an NPTH hole is not), and the schematic's parts with no footprint, such as a connector's housing | not uploaded: buy these, and solder those with a footprint |
| `<board>_JLC_alignment.csv` | each JLC part's check against JLC's own footprint (below) | not uploaded: read it before the preview |
| `<board>_JLC_panel_top.png`, `<board>_JLC_panel_bottom.png` | the panel, each side | not uploaded: to check the rails |

`<board>` is the board's repo name, e.g. `Slice_HEAT_JLC_BOM.csv`, so the files of boards
ordered together never mix. `hardware/Makefile` passes it to KiBot as `-E BOARD=...`: the
GitHub repo in CI, otherwise the name of the folder above `hardware/`, and `make pcb_fab
BOARD=<name>` sets it by hand. KiBot run without it falls back to the KiCad file name.

The BOM has one line per C-number. The CPL's rotations and positions come from the
placement alignment below, per C-number.

## The order sheet

`make pcb_fab` ends with `scripts/jlc_order.py`, which writes `<board>_JLC_order.md` from the
files the build made. Its first line is `Ready to order` or `DO NOT ORDER`, with the reasons:

- the source stamp is not a commit. A commit says what the files were built from, not that
  it is on the default branch: order from a release, which checks that ("Releasing a board");
- a value is not set in the board file, is not the same on both sides, or is a copper weight
  it does not know. The sheet shows what it found, never the baseline in its place;
- a "Fabrication baseline" or copper weight warning that the manifest does not except. An
  excepted one is listed with its reason, and the board stays orderable;
- exceptions in a second manifest, which are not read: the repo has more than one of
  `slice.yaml`, `grain.yaml` and `loaf.yaml`, and only the first counts;
- a part the pre-fab check finds not ready, a via in a pad with paste, a part's hole whose copper ring is
  below JLC's minimum, or a pin too large for its hole. What these two checks only note, and the parts
  with no pin size, are under "Holes to check by hand" and do not block the order;
- the CPL and the BOM do not name the same parts. KiBot cannot filter a footprint whose
  reference is blank or has no number, such as `REF**`, so it goes into the CPL unless it
  is excluded from position files.

A reason never fails the build. A missing file does, and so does a second Gerber job file.

When the stamp is not a commit ("Source stamp" below), the Gerber zip is named
`<board>_JLC_gerbers_NOT_FOR_ORDER.zip`. The other files keep their names, for review.

## Placement alignment

JLC places each part by the EasyEDA footprint of its C-number, not by our KiCad footprint.
Where the two are drawn turned or with their origins apart, the part comes out turned or
moved: on HEAT, C400894's DPAK is drawn half a turn from KiCad's `TO-252-2`, and
C99124's origin sits 1.84 mm from KiCad's, towards the leads. KiBot's built-in table goes
by package name and cannot see either.

`scripts/jlc_align.py` aligns our footprint's pads onto JLC's, by pad number, with the
`jlcfootprint` resolver from kicad-jlcpcb-tools (`vendor/jlcfootprint/VENDORED.md`). For
each part it finds the quarter turn and the origin offset that put JLC's pads on ours,
and checks that pin 1, a diode's cathode or a capacitor's positive terminal lands on the
pad of the same name. A pad with no pin function on the board takes the schematic
symbol's pin name. A part with no pad named `1`, such as a USB-C's `A1`...`B12`, is
confirmed by two pads or more paired by name, if JLC's footprint mirrored does not fit
too: names on one line fit a mirror image as well as the part.

Some footprints draw one pin as another number of pads than JLC does: KiCad's `TDSON-8-1`
has one pad for a FET's drain where JLC draws four leads and a tab. When the pad counts
differ and the resolver finds no fit, the script pairs by pin name, ours from the
schematic and JLC's from its symbol, and takes a pin's pads together (`method` is
`merged`). It refuses the part unless:

- both sides have the same pin names, and every pad has one;
- each pin whose pads are not merged has the same pad numbers on both sides, and pad 1
  is one of them;
- each unmerged JLC pad lands on our pad of its number, and each pad of a merged pin has
  its centre and half its copper on ours;
- each of our pads of a merged pin has JLC pads over half of it;
- no JLC pad touches the copper of another pin, or unnumbered copper that belongs to none;
- the pads of a merged pin are on one net on the board;
- JLC's footprint mirrored does not fit.

Where the resolver does fit a part with a merged pin, its placement must pass the same
pad rules. Custom and polygon pads count by their outline. A row is yellow when JLC's package name
puts pin 1 at another corner than its drawing does.

The results live in `data/jlc-placement.csv`, one row per C-number, footprint and
footprint hash (the pads, their pin functions and a custom pad's outline):

| Column | Meaning |
| --- | --- |
| `angle` | degrees KiBot adds to the placed angle (a bottom part's is mirrored first, as for JLC) |
| `offset_x_mm`, `offset_y_mm` | where JLC's package origin sits in our footprint's own frame (KiCad axes, y down, a bottom part read as if on top) |
| `residual_mm` | RMS distance between paired pad centres after the correction; a merged pin counts by the centre of its pads' box, once per pad |
| `status`, `fit`, `method` | the resolver's verdict; `notes` says why |
| `pin1` | `ok`; `ok, ...` with a caveat; `n/a` for a part with no polarity; anything else fails |
| `checked` | the date the row was written |

`make pcb_fab` starts with `jlc_align.py check`, which reads only the table. It fails,
and names the command to run, when a JLC part:

- has no row: the part, or its footprint, was never checked;
- has a row for another hash: its footprint or pin functions changed since;
- has a verdict other than green or yellow: its pads do not fit JLC's, its pin order is
  mirrored, its polarity is contradictory or unknown, or EasyEDA has no footprint for it;
- misses by more than 0.5 mm RMS after the correction. The fit already requires every
  JLC pad to land at least half on our copper of its number; the residual bounds how far
  the land patterns differ. Our footprints' lead pads often sit further out than JLC's:
  0.306 mm on HEAT's DPAKs (C400894), 0.300 mm on its MSOP-8 (C139356);
- has pin 1 or its polarity unconfirmed;
- was paired by pin name, and this board puts one pin's pads on different nets;
- shares its C-number with a part on another footprint that needs another correction
  (KiBot's rule is per C-number).

Otherwise it writes `<board>_JLC_alignment.csv` and `Generated/jlc_align.kibot.yaml`, a
KiBot config that imports `config.kibot.yaml` and replaces its `jlc_rotations` filter with
one `rotations_and_offsets` rule per C-number (KiBot 1.9.0's `rot_footprint` filter,
fields `field: _field_lcsc_part`, `regex`, `angle`, `offset_x`, `offset_y`:
<https://github.com/INTI-CMNB/KiBot/blob/v1.9.0/docs/source/configuration/filters/rot_footprint.rst>). The
panel run uses it with `-c`, so the CPL names JLC's origin and angle for every part. A
yellow part passes, marked "check it in JLC's preview" in the report.
`validate_board.py --prefab` runs the same check.

`hardware/Makefile` finds the script in `INFRA`, `../_bread-infra` as CI checks it out;
for a local `make pcb_fab`, set `INFRA` to a bread-infra clone.

### Checking a new part

The fetch is local and never runs in CI. It keeps EasyEDA's answers in an answer store:
a private file library with an `index.csv` (path, maker, mpn, kind, title, revision,
source_url, retrieved, sha256, licence_note, used_by), named by `JLC_ANSWER_STORE` or
`--store`. The answers never go into this repo. In bread-infra:

```sh
just jlc-fetch <path to Slice_X>            # every JLC part on the board
just jlc-fetch <path to Slice_X> C99124     # only this C-number
```

For each C-number not yet fetched it asks EasyEDA's Pro host for the part's device
record, footprint and symbol, one request every 2 s, with the User-Agent
`bread-infra-jlc-align/1.0` (`JLC_USER_AGENT` overrides it), never a browser's. These
endpoints are undocumented: they are the ones kicad-jlcpcb-tools uses. The answers are
kept as delivered in the store under `footprints/easyeda/` (`lookup/<C-number>.json`,
`documents/<uuid>.json`) and indexed in its `index.csv`.
A refusal (403, 429) ends the run: do not retry it another way. The command then writes
the board's rows to `data/jlc-placement.csv`. Commit the answers in the store and the
table here.

## The JLC panel

JLC's Standard PCBA needs edge rails and fiducials. We add our own, the same on every
board, so JLC adds nothing. The `jlc_panel` output (KiBot's `panelize`, which runs KiKit)
puts the one board in a panel with:

- 5 mm rails on the two side edges, 2 mm from the board: the board's top and bottom in
  KiCad, since x runs from the bus edge to the front edge (`spec/slice/formats.yaml`,
  "Board frame"). No rail on the bus or front edge;
- tabs 5.5 mm wide, over JLC's 5 mm minimum for a breakaway with mouse bites, at most
  25 mm apart, joined to the board by mouse bites: 8 holes of 0.5 mm per tab, 0.29 mm
  apart (JLC recommends 0.5-0.8 mm holes, 0.2-0.3 mm apart; the boards' hole-to-hole rule
  is 0.25 mm), tangent to the board edge, so the board's outline, notches and holes stay as
  drawn, arcs included. No V-cut. KiKit spreads `int(tab / spacing) + 1` holes evenly over
  each tab, so the 0.75 mm spacing set is a minimum, not the pitch: a 5 mm tab could have
  only 0.21 or 0.33 mm between holes;
- 3 fiducials on each side, on the rails at three of the four corners: 1 mm copper, 2 mm
  mask opening, 3.85 mm from the panel's top or bottom edge and 15 mm from its end;
- 4 tooling holes of 2 mm, on the rails, 2.5 mm from the edge and 5 mm from the end.

`pcb_fab` makes the panel's PCB in `hardware/Generated/Panel/`, then runs KiBot again on it
for the Gerber zip, the CPL and the two renders; the BOM comes from the board, and the
hand-assembly list from `jlc_align.py check --hand`. After assembly, snap the rails off at the mouse bites and sand the stubs.

Most boards still have SMD parts on both sides, since the buck converter sits on the
bottom, so the order is a two-sided assembly until the board meets "Copper weight and
assembly side" below.

A board takes these files once its `hardware/config.kibot.yaml` and `hardware/Makefile`
are the current templates (`templates/config.kibot.2layer.yaml` or `4layer`, and
`templates/hardware.Makefile`). Copy both: the Makefile names outputs only the new config
defines.

### A bare board

A board with no part for JLC to place, no fitted part whose `LCSC` is a C-number, is
ordered as the board itself: no panel, no assembly. `hardware/Makefile` asks
`jlc_order.py --is-bare` when it starts, and for a bare board the board run makes the Gerber
zip from the board's own Gerbers and drill files, in JLC's format; the panel run makes only
the CPL, which stays empty. The order sheet lists the Gerber zip alone, with "Single PCB"
and none of the rail, BOM, CPL or assembly settings, and a release leaves out the BOM, the
CPL, the alignment report and the panel renders. If KiBot's CPL still names a part, the
sheet reads `DO NOT ORDER`: the board and its CPL disagree. So it does when the Gerber zip
is not what the board needs: the panel's (files named `<board>_panel-*`) for a bare board,
whose `hardware/Makefile` predates bare boards, or the board's own for one JLC assembles;
and when a board with JLC parts has an empty CPL. Copy `templates/hardware.Makefile` with
the pin bump that brings this in.

## Copper weight and assembly side

Two rules keep an order on JLC's one-sided Economic assembly:

- **Copper weight: 1 oz.** The stackup's outer copper (F.Cu and B.Cu) is 0.035 mm. JLC
  does not offer Economic assembly on a 2 oz board.
- **JLC side: top.** Every JLC-placed part (`LCSC` a C-number) is on F.Cu. Economic takes
  one side, either one, so JLC parts on both sides make the order a two-sided Standard
  assembly. A part soldered by hand may sit on either side.

The reason is cost. Two-sided Standard costs about C$98 in setup and stencil per design
per order, against about C$14 for one-sided Economic.

Top rather than bottom: the case leaves 3.23 mm under a slice (`spec/slice/formats.yaml`,
`height.bottom`), and parts on F.Cu have 21.57 mm. With no reflowed parts on B.Cu, the
solder side is clear for the iron.

A board that needs to break a rule says why in its manifest, under
`hardware.exceptions`: `slice.yaml` ([manifest spec](../spec/slice/slice-manifest-spec.md)),
`grain.yaml` ([spec](../spec/grain/grain-manifest-spec.md)) or `loaf.yaml`
([spec](../spec/loaf/loaf-manifest-spec.md)):

```yaml
hardware:
  exceptions:
    - item: copper
      reason: the 7 A heater path is over a 10 K rise at 1 oz
    - item: jlc_side:C11
      reason: r1 is ordered as laid out; the part moves to F.Cu in r2
      retire_by: r2 layout
```

`copper` covers the board's copper weight; `jlc_side:<ref>` covers one JLC part on B.Cu.
Name each part: a bare `jlc_side` would cover every part on the board.

`validate_board.py` warns on each rule and never fails on it, since most boards do not
meet them yet. A matched warning is reported as excepted, with its reason, and an
exception that matches nothing is a warning, so a fixed board drops its exception. A
board with no stackup in its `.kicad_pcb` gets a note: KiCad has no copper weight for it.
The parts it judges are the pre-fab check's, so a footprint with nothing to buy (a net
tie, a solder jumper, a test pad) is never a JLC part.

## Fabrication baseline

Every board is 1.6 mm with lead-free HASL, a green mask and white silkscreen
([Design Constraints](../spec/slice/design-constraints.md#fabrication-baseline)). The
board file carries the values, set in KiCad under Board Setup, Physical Stackup and Board
Finish, and the order form is filled from them. `validate_board.py` warns when one
differs and never fails on it, since most boards do not carry them yet:

| Item | Warns when |
| --- | --- |
| `fab.thickness` | the board thickness is not 1.6 mm |
| `fab.manifest` | the board thickness is not `slice.yaml`'s `hardware.pcb.thickness`, which the case is built to |
| `fab.stackup` | there is no stackup, or its layers do not add up to the board thickness |
| `fab.finish` | the copper finish is not `HAL lead-free`, KiCad's name for lead-free HASL |
| `fab.mask` | the mask color is not `Green` on both sides |
| `fab.silk` | the silkscreen color is not `White` on both sides |

Declare a reason as for copper weight, by item:

```yaml
hardware:
  exceptions:
    - item: fab.mask
      reason: a white mask reflects the LEDs' light
```

Fix `fab.manifest` and `fab.stackup` rather than except them: the files contradict
themselves.

## Source stamp

The silkscreen names the files a board was made from: a text on F.SilkS or B.SilkS
holding `${SOURCE_STAMP}`, which the build fills with the repo, the title-block revision
and the commit, for example `github.com/feastorg/Slice_RLAY G3 r1 3049e3c`
(`scripts/source_stamp.py`).

- A board adds the text once, and sets `SOURCE_STAMP` to `UNSTAMPED` in its `.kicad_pro`
  text variables, so a plot made outside the build says it is unstamped.
- A board too narrow for the stamp on one line prints it as two runs instead (OpenHPID
  decision 14): `${SOURCE_STAMP_PATH}`, the repo, and `${SOURCE_STAMP_REV}`, the revision
  and commit, for example `github.com/feastorg/nano-328p` and `r1 3049e3c`. The runs may
  sit apart or on opposite sides, and are read path first; set both to `UNSTAMPED` in the
  `.kicad_pro`. `hardware/Makefile` splits the stamp at its first space, so a stamp made
  with `source_stamp.py --board` (none is yet) is not split where the board name ends.
- CI computes the stamp once per job, before anything writes to the board's tree. A push
  to the default branch or a tag stamps the commit. A pull request builds a merge commit
  that never lands, so it stamps `PR-<n>`, no commit to order from. A run by hand on
  another branch stamps that branch's commit.
- A local build stamps the commit, with `+dirty` if a tracked file differs from it.
- The pre-fab check reports a board with no `${SOURCE_STAMP}` text, or with one run and
  not the other, as an advisory line for now; a later release makes `--prefab` fail on it.
- Leave room for the longest stamp. KiKit drops any text that crosses the board outline
  when it makes the JLC panel, without a word, so a stamp that fits as a commit can vanish
  as `PR-<n>` or with `+dirty`. `make pcb_fab` fails when a board-level stamp text
  (`gr_text` or `gr_text_box`, not a footprint's) is not on the panel. KiCad's font is
  proportional, so measure the longest stamp rather than multiply: a character is 0.80 to
  0.90 times the text height on real stamps (0.86 on nano-328p's: 0.69 mm per character at
  0.8 mm text), more with digits or wide letters. With descenders and `/`, 0.8 mm text
  inks about 1.26 mm tall.
- A narrow board needs the two runs. On nano-328p (43.2 × 18 mm) the one-line stamp is
  27.6 mm at 0.8 mm text. The longest strip 1.26 mm tall, 0.15 mm clear of the board's
  other silkscreen and its parts' courtyards, 0.1 mm of its mask openings and 0.3 mm of
  its edge, is 19.8 mm on the bottom and 11.0 mm on the top, where the pin labels run the
  board's length. The path run is 19.9 mm at 0.8 mm text, just over the bottom strip, and
  18.7 mm at 0.75 mm; the second run is 6.9 mm with a commit, 10.5 mm with `+dirty` and
  7.3 mm as `PR-123` (OpenHPID's figures,
  [openhpid#40](https://github.com/openhpid/openhpid/issues/40)). A run with no room is
  made room for, or printed smaller; the stamp is not split anywhere else, and the host
  stays (#173).

## Order form settings

JLC reads none of these from the Gerbers: set each on the order form. The values are on the
board's order sheet; this table gives the reasons.

| Setting | Why |
| --- | --- |
| Layers | the board's copper layer count; `hardware/config.kibot.yaml` is the 2- or 4-layer template to match |
| Copper weight | "Copper weight and assembly side" above |
| PCB thickness | the case is built around the baseline thickness, and the slot takes 1.4 to 1.8 mm (`spec/slice/formats.yaml`) |
| Via covering | the Gerbers tent every via (`tent_vias: true`). JLC may propose Epoxy Filled & Capped when vias sit in pads with no paste, such as a heatsink pad or a net tie: set it back to the sheet's value |
| Surface finish | chosen for the fleet. Two-sided assembly means two reflows, then hand-soldered through-hole parts; OSP's budget of thermal cycles and its 3 to 6 month shelf life are tighter, and JLC recommends HASL for hand-soldered and through-hole boards. ENIG costs more and gains nothing at these boards' pitches. OSP or ENIG only for a future fine-pitch or BGA board built soon after delivery |
| PCB color, silkscreen | "Fabrication baseline" above |
| PCB assembly | JLC parts on one side, top or bottom, of a 1 oz board can go Economic; both sides, or another copper weight, need Standard. The sheet reads the CPL's `Layer` column |
| Delivery format | the Gerber zip is already a panel of one board |
| Edge rails, fiducials and tooling holes | the panel carries our own |
| Remove the rails | the rails are snapped off by hand after assembly |
| Other options | not set by our files: check on the form |

The pre-fab check fails on a via in or touching an SMD pad that takes paste: the hole
draws the solder away from the joint. A pad whose stencil opens only in windows, such as a
QFN's heat pad, takes paste only there: a via in it is measured to the nearest window, so heat
vias between the windows pass and are listed as information only. Melted solder still reaches a
via that stands open in the heat pad's mask opening. A footprint's own plated holes count too: see "Holes
in a heat pad" below. A via in a pad with no paste is listed as information only. A via whose ring is under 0.15 mm from a pad with paste is listed as a
warning. Our Gerbers tent the ring, but on most boards a pad's mask opening is larger than the pad, so a
close ring can end up in the opening, or under a mask edge too thin to hold the solder back.
0.15 mm is our own margin, not a JLC figure.

### Holes in a heat pad

`tent_vias` covers vias only, on both sides. A footprint's own hole is a pad: the Gerbers leave it
open on each side where a mask opening reaches it, its own or another pad's. KiCad's
`_ThermalVias` footprints give the holes no opening, so the back is tented, but on the part's side
they stand in the heat pad's opening. Melted solder wets that whole opening, so moving the paste
aside does not keep it out of the holes.

Cover each such hole on the part's side with a round island of mask, 0.6 mm over a 0.3 mm hole and
0.5 mm over a 0.2 mm one, and print the paste over it. On the board's copy of the footprint:

- Take `F.Mask` off the heat pad, or delete the pad that only opens the mask, and draw the opening as
  filled `fp_poly` shapes on `F.Mask` with the islands left out. A polygon cannot have a hole in it:
  cut it through the islands' centers. The board's mask margin does not apply to a drawn shape.
- Where an island comes near the opening's edge, run the mask out to the edge.
- Paste: on a part with leads, what its maker prints, because the leads can hold the body off the board;
  on a QFN, windows over 50 to 60 % of the pad.

0.15 mm of mask round the drill leaves room for the hole's and the mask's tolerance. JLC's page
([capabilities](https://jlcpcb.com/capabilities/pcb-capabilities), read 2026-12-24) gives no limit for the hole a tent can span. Its option to fill vias with mask is not for these holes: it asks
for 0.35 mm to the next opening.

The check fails on an own hole that is open to an opening with paste, under the paste or beside it, and
warns when less than 0.15 mm of mask lies between them. On a part JLC does not solder, one with LCSC `hand`
or not fitted, it is listed as information only: the person who solders it adds what the joint needs. An
opening drawn on the board and not in the footprint is not seen.

### Copper ring of a part's hole

The ring is the least copper between a plated hole's edge and its pad's edge, with a slot, the drill
offset and the pad's shape counted. JLC's figures
([capabilities](https://jlcpcb.com/capabilities/pcb-capabilities), "PTH annular ring", read 2026-12-24):

| Board | Minimum | Recommended |
| --- | --- | --- |
| 2 layers, 1 oz | 0.18 mm | 0.25 mm |
| 4 layers or more, 1 oz | 0.15 mm | 0.20 mm |
| 2 oz | 0.254 mm, the only figure | |

The check fails below the minimum and notes a ring below the recommended value. The weight is the
heavier outer copper in the board's stackup: anything over 1 oz takes the 2 oz figure, and a board
with no stackup is taken as 1 oz.

Vias are not checked, and neither are heat vias drawn as pads: a round hole of 0.4 mm or less, in an
SMD pad of the same footprint and net that gives it the minimum ring. A custom pad is measured on its
anchor. If that is too small, or the pad is a trapezoid, is chamfered, has a padstack or is left out
on unused outer layers, the check says that it did not measure it: check that one by hand.

Two notes are about heat vias. One names a round hole of 0.4 mm or less with too small a ring that
only touches such an SMD pad, or whose part has a custom SMD pad of the same net: it may be a heat
via. The other names a heat via whose own ring is under 0.1 mm on a side where no SMD pad holds it.
0.1 mm is our own figure, not JLC's.

To fix one, enlarge the pad. Make the hole smaller only if the lead still fits: JLC's finished hole
is +0.13/-0.08 mm.

### Pins and their holes

JLC's finished plated hole is +0.13/-0.08 mm, so the check takes each hole and slot 0.08 mm small and
asks whether the pin still goes in. A flat or square pin needs its diagonal. A blade in a slot of
length L and width W gets L - W + sqrt(W² - t²), where t is the blade's thickness, because the slot's
ends are round: 2.87 mm in a 3.0 x 1.0 mm slot for a blade 0.3 mm thick.

The pins are in [`data/pin-sizes.csv`](../data/pin-sizes.csv), by MPN:

| Column | Holds |
| --- | --- |
| `mpn` | the part number, or a pattern for a family (`PPTC*`; write a real `*` as `[*]`). An exact row wins, then the first pattern that fits |
| `pads` | the pads the row is for; empty for all others |
| `solders` | the part that goes into the holes instead: a module's sockets, a fuse's clips. The other columns stay empty |
| `width_mm`, `thickness_mm` | the pin at the largest its own tolerance allows; no thickness for a round pin. A drawing's general tolerance is not counted, and the note says so |
| `diagonal_mm` | what the hole has to take |
| `basis` | `sheet`, the maker's sheet; `push fit`, the maker's sheet for a leg kinked to hold itself in the hole; `model`, the maker's 3D model; `drawn`, a model someone else drew; `sister`, a similar part |
| `maker_hole_mm`, `source`, `note` | the hole the maker asks for, the maker and sheet title, and how the size was read |

A pin too large fails the check when its size is from the maker's sheet, and is a note otherwise: get
the sheet, then decide. It fails also where the hole is the maker's own size, because JLC may make that
hole smaller: drill it larger. A part that is not in the table is named on one line and does not fail,
with its pads if only some are missing. Add a row when you choose a part with leads.

**A module in a socket** keeps the module's MPN on the board. The table says what is soldered in: an
Arduino Nano, a Pico, a Nucleo-32 and a Pololu 1182 have Sullins sockets. A board that solders in
something else says so in a `Socket` field on the symbol, with that part's MPN.

Not checked: parts that are not fitted, unplated holes, and the positions of the pins.

## Pre-fab checklist

Before a board's first order, and after any change to it, check the commit to be ordered
against every line, and fix what fails. Record the commit that passed in the README's
"Before ordering".

- [ ] **Build and order sheet.** Its Docs Pipeline run on main is green, and the
      `<board>_JLC_order.md` in its `kibot-site` artifact starts `Ready to order`, with
      that commit in the stamp (`gh run list -R feastorg/<board> --branch main --workflow
      "Docs Pipeline" --limit 1`, then `gh run download <id> -n kibot-site`).
- [ ] **BOM.** `python3 scripts/validate_board.py <board repo> --master-lib
      <KiCad-Master-Lib> --prefab` passes: every fitted part has an `MPN`, every SMD part
      an `LCSC` of a C-number or `hand`, every C-number a placement row, every part's hole
      JLC's minimum copper ring, and every pin in the table goes into its hole. Look up each
      part the check does not know. Each C-number's LCSC package matches its footprint, and
      each hand part's MPN is buyable.
- [ ] **DRC and ERC.** `kicad-cli pcb drc --schematic-parity --severity-all` and
      `kicad-cli sch erc --severity-all`: no unconnected items, no parity issues, and
      every error explained.
- [ ] **Case and outline.** `validate_board.py ... --format enforce` passes, and the
      site's `case/case.json` says `height_checked: true`: a part with no model has its
      height in `slice.yaml`, `hardware.heights`.
- [ ] **Footprints.** Every footprint new or changed since the last check has its pads
      compared with the maker's datasheet land pattern.
- [ ] **Silkscreen.** Connector pin labels, polarity and pin-1 marks agree with the
      schematic's nets: the bus order, `+`/`-` on power inputs, diodes and LEDs.
- [ ] **Open issues.** No open issue on the board's repo affects its fabrication or
      assembly (`gh issue list -R feastorg/<board>`).
- [ ] **Renders.** `Images/board_top.png` and `Images/board_bottom.png` from the same
      artifact are signed off.

Without `--prefab` the validator prints one advisory line on the BOM check and does not
fail on it. Footprints with nothing to buy are skipped and listed: no copper pad (an NPTH
mounting hole, a logo), a solder jumper (`allow_soldermask_bridges`), or an SMD footprint
with no pad on a paste layer (a test or thermal pad).

## Ordering

1. Pass the pre-fab checklist above, and record the commit in the README's "Before
   ordering".
2. Release the revision ("Releasing a board" below) and take the files from the release. A
   board without `release.yml` takes them from the CI run of the commit being ordered, a
   default-branch push. Order only if the first line of `<board>_JLC_order.md` is
   `Ready to order`.
3. On JLC, upload the Gerber zip and set the form's options from the order sheet.
4. Upload the BOM and the CPL. On the BOM import, map the "LCSC Part #" column as the part
   number, so every line takes our C-number instead of a match by its comment. Check that
   every BOM line matched a part, and that no part JLC reports as missing should have been
   on the hand-assembly list.
5. Check every part's placement and rotation in JLC's placement preview, and fix any that
   is off before paying, starting with the parts `<board>_JLC_alignment.csv` marks "check
   it in JLC's preview". The alignment comes from EasyEDA's footprint for each C-number;
   the preview is the check that JLC places by the same one.
6. Order the hand-assembly parts from the list.

## Releasing a board

A release keeps the files a revision was ordered from. The board needs
[`templates/release.yml`](../templates/release.yml) at `.github/workflows/release.yml`, and
the source stamp on its silkscreen. Both must be in the commit you tag: GitHub runs the
workflow file of the tagged commit, and without one the tag does nothing.

1. Read the order sheet of main's newest build: it must say `Ready to order`. Running the
   board's Release workflow by hand on main makes the package as an artifact and releases
   nothing.
2. Tag that commit with the board's revision, `g3-r1` for a title-block `rev` of `G3 r1`.
   A Grain has no generation: its `rev` is `r1` and its tag `r1`
   ([Grain manifest](../spec/grain/grain-manifest-spec.md#title-block-and-releases)).

   ```sh
   git tag -a g3-r1 -m "G3 r1" <commit>
   git push origin g3-r1
   ```

   The tag publishes a pre-release with `<board>-g3-r1-jlc.zip`: the files above, the
   schematic and board PDFs, the interactive BoM, the board renders, the license and
   `SHA256SUMS`.
3. Order from that zip. `sha256sum -c SHA256SUMS` checks the unpacked files.
4. When the boards arrive, test them; for a Slice, write a
   [bench record](../spec/slice/bench-records.md).
5. Once the board passes, make the pre-release a full release on GitHub (clear "Set as a
   pre-release") and set `status: released` in the board's manifest (`slice.yaml`,
   `grain.yaml` or `loaf.yaml`).

The files are the ones main's Docs Pipeline run built for that commit. They are never
rebuilt, since KiCad-Master-Lib moves and a rebuild can differ. If no successful run has
them, or they have expired, the release fails: run Docs Pipeline on main, then run the
release again. That builds main's newest commit, so it helps only when the tag is on it.

A released tag is never published again: a change to the board is a new revision. A build
with no order sheet, such as a board whose `hardware/Makefile` predates `pcb_fab`'s order
files, cannot be released this way.
