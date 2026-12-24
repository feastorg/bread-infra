# Changelog

Notable changes to bread-infra workflows, scripts, and infrastructure.

Format: [Keep a Changelog](https://keepachangelog.com/)

For schema-specific changes, see [SCHEMA_CHANGELOG.md](SCHEMA_CHANGELOG.md).

---

## [Unreleased]

---

## v1.21.31 — 2026-12-24

Slice_RLHT follows the rules for `OFF` and serial lines. No workflow changes.

### Changed

- `spec/slice/firmware.md`: Slice_RLHT has an `OFF` for both heaters, and follows the rules on holds,
  cut lines and a full receive buffer. Two of its off commands on one line turn both heaters off.
- `templates/docs-pipeline.yml` and `templates/release.yml` call the reusable workflows at `@v1.21.30`.

---

## v1.21.30 — 2026-12-24

The pre-fab check reads the copper ring of plated part holes, and whether each pin goes into its hole.

### Added

- `spec/slice/firmware.md`: an `OFF` counts at the end of any line, also a cut one, and after a full
  receive buffer where I2C can turn an output on. A line that stops for 5 s before its end is dropped
  when the 5 s are over. Two `OFF`s on one line turn off all they name. A command takes exactly the
  numbers it uses. The page says which sketches follow this, and what Slice_DCMT does not do.
- `validate_board.py --prefab` fails when the copper ring round a part's plated hole is below JLC's
  minimum for the board's layers and copper weight, and notes one below the recommended value. Heat
  vias inside a bigger pad of the same net do not count. Without `--prefab` it is a count on the
  advisory line.
- `--prefab` also fails when a pin is larger than its hole at the small end of JLC's tolerance, slots
  included. A pin size from a model or a sister part gives a note, and parts with no size are named
  on one line.
- `data/pin-sizes.csv`: the pins of the fleet's parts with leads, by MPN, each with its source. A
  module's row names the socket that is soldered in; a `Socket` field on a symbol overrides it.
- `jlc_order.py`: such a hole or pin is a reason for `DO NOT ORDER`, so `board_release.py` refuses to
  release the board. Notes and parts with no pin size are listed under "Holes to check by hand" and
  do not block.
- `spec/slice/design-constraints.md` and `docs/jlc-ordering.md`: the figures and their source.

### Changed

- The workflow templates pin v1.21.29.

---

## v1.21.29 — 2026-12-24

The slice pages for the e-stop buffer on every Nano Slice and the enable divider on every Slice. No
workflow changes.

### Added

- `spec/slice/firmware.md`: how to tell a board made from older files, which may have no e-stop
  buffer, and what to expect of it.
- `spec/slice/design-constraints.md`: a recommendation to keep the parts JLC places 0.7 mm from every
  pad of a `hand` part, on the side where it is soldered, with a table of the boards that do not
  meet it yet. A via keeps 0.15 mm from a pasted pad, also when a part changes side.
- `templates/slice-README.md`: what a sketch must not do with D2.

### Changed

- The e-stop table: all 34 Nano Slices have the buffer. It keeps a sketch that drives D2 from
  holding the other Slices at run, but the Slice itself then misses a stop.
- `spec/slice/formats.md`, `slice-interface-1.md` and `stacking.md`: every Slice has the enable
  divider. +5V can still overshoot on boards made from older files.
- `spec/slice/firmware.md`: Slice_RLHT follows the rules on half-sent lines and on a full receive
  buffer. On main at 2026-12-24 (caf69c3) it refuses a stale off command, such as `R1TEMP=0`.
- `spec/slice/formats.yaml` names the current commits of the Pico templates.
- The workflow templates pin v1.21.28.

---

## v1.21.28 — 2026-12-24

One placement row for Slice_RLHT, and the slice pages for the new e-stop pins and the 5 V buck. No
workflow changes.

### Added

- A placement row for the 1 A fuse of Slice_RLHT (C3164649).
- `spec/slice/firmware.md`: the e-stop pin has no default role in the SDK or the core, is never an
  output and has no pull-up. One unbuffered Slice that drives it holds the whole stack at run.
- `spec/slice/formats.md`: the core's 5 V buck, with the diode that keeps USB off the bus, the enable
  divider that stops +5V from overshooting when the Loaf comes back, and the divider's layout rules.

### Changed

- The e-stop table follows the boards: Slice_TEMP_NANO_S2L and the four PRTO boards have a buffer,
  the Pico templates read the e-stop on GPIO2 and Slice_STPC on GPIO1. A new 5 V Slice fits the
  buffer.
- `spec/slice/slice-interface-1.md`: seven more Slices no longer feed an unpowered Loaf from USB,
  and all four PRTO boards have bus link jumpers.
- `spec/slice/stacking.md`: unplug USB before you switch the Loaf off. Slice_PRTO_CONN_S2L and
  Slice_PRTO_THTA_S2L pass 1.2 A of +12V at most.
- `spec/slice/formats.yaml` names the current commits of the five templates.
- The workflow templates pin v1.21.27.

---

## v1.21.27 — 2026-12-24

One placement row for the template and prototype boards. A board takes it with the pin bump; no
workflow changes.

### Added

- A placement row for the 18k 1 % 0805 (C17506). It keeps the 5 V buck off until the bus supply is
  there, on Slice_TEMP_NANO_S2L, both Nucleo templates and the four prototype boards.

### Changed

- The workflow templates pin v1.21.26.

---

## v1.21.26 — 2026-12-24

Placement rows for two boards. A board takes them with the pin bump; no workflow changes.

### Added

- Placement rows for the 2 A resettable fuse of Slice_IOCT (C545213), and the 4.7 uF capacitors
  (C107365) and the 49.9 ohm burden resistor (C865524) of Slice_VCAC.

### Changed

- The workflow templates pin v1.21.25.

---

## v1.21.25 — 2026-12-24

Placement rows for four boards. A board takes them with the pin bump; no workflow changes.

### Added

- Placement rows for the resettable fuse of Slice_IOCT (C438899), the 0.75 W 3.3k input resistors
  of Slice_IOAC (C2089480), the SMBJ30A (C83851) and the LMR51606YFDBVR (C22439294) of
  can-nano-shield-fieldbus, and the 49.9k 0.1 % resistor of Slice_FPSG (C469661).

### Changed

- The workflow templates pin v1.21.24.
- `spec/slice/firmware.md`: which Slices obey a stale `OFF` on main at 2026-12-24.

---

## v1.21.24 — 2026-12-24

The pre-fab check and the order sheet look at a part's own holes too. A board whose heat pad has
holes open to its solder fails with this pin until its footprint covers them with mask.
A new page says what to check before several Slices share a Loaf.

### Added

- `scripts/validate_board.py --prefab` and the order sheet report a footprint's own plated holes
  that are open in a mask opening with paste, as in KiCad's `_ThermalVias` footprints. Such a hole
  fails like a via in a pad with paste where JLC solders the part, and is information where the part is
  `hand` or not fitted. A hole under mask on the pasted side passes, with paste printed over it too;
  less than 0.15 mm of mask between the hole and the opening is a warning.
- `docs/jlc-ordering.md`, "Holes in a heat pad": what the Gerbers tent and on which side, and how to
  cover a heat pad's holes with mask.
- A placement row for the SMCJ5.0A (C224055), the 5 V clamp of Slice_USBP.
- `spec/slice/firmware.md`: an `OFF` is obeyed even when it was begun before a stop ended. The
  page says what counts as an `OFF`, and that every Slice with outputs needs one.
- `spec/slice/stacking.md`: what to check before several Slices share a Loaf. It has the 12 V current
  of each Slice, today's addresses and which collide, the I²C load, and what a stop leaves running.

### Changed

- The workflow templates pin v1.21.23.
- The slice pages match the boards on main at 2026-12-24: Slice_FPSG's level shifter, the READMEs
  that lacked part of the supply-terminal rule that day, which Slices obey a stale `OFF`, the panel
  notch for a cable-exit footprint, and the two Slices that do not fit under the lid.

---

## v1.21.23 — 2026-12-23

Placement rows for four boards. A board takes them with the pin bump; no workflow changes.

### Added

- Placement rows for the 10k 1206 input resistors of Slice_RLAY (C17902), the 2.2 nF oscillator
  capacitor of Slice_AQEC (C28260) and the 4.7 ohm pulse resistor of can-nano-shield-fieldbus
  (C2078454), and the 100M input resistors of Slice_FPSG (C169373).

### Changed

- The workflow templates pin v1.21.22.
- `spec/slice/formats.yaml` names the current board commits of the five templates.

---

## v1.21.22 — 2026-12-23

Placement rows for three boards' new resistors, and the Nucleo-32 placement with its USB at the
bottom edge. A board takes them with the pin bump; no workflow changes.

### Added

- Placement rows for the 0.5 W 1206 resistors of Slice_IOCT: 3.9k C414912, and 2.7k C54102243
  with C20166752 as a second source.
- Placement rows for the 100k 1206 divider resistor of Slice_VCDC (C137393) and the 8.2 ohm
  heater resistor of Slice_IAQM (C17830).

### Changed

- The `nucleo32` formats turn the Nucleo by 180 degrees, so that its USB faces the bottom edge
  as the format asks, and as Slice_TEMP_NUCL_S4L and Slice_TEMP_NUCL_L4L now have it. A Nucleo
  board with the old placement needs a `core.mcu` exception in its `slice.yaml` (Slice_FPSG).
- The workflow templates pin v1.21.21.

---

## v1.21.21 — 2026-12-23

A placement row for Slice_SERV's supervisor under its own symbol, and rules in the Slice spec
from this week's board reviews. A board takes the row with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: a row for C132016 (TLV803SDBZR) on
  `Package_TO_SOT_SMD:SOT-23` with KiCad-Master-Lib's symbol, whose pin names differ from the
  symbol Slice_SERV used before. Green, 180 degrees, like the row it joins.
- `spec/slice/slice-interface-1.md` asks a Slice with its own supply terminal for a fuse at the
  supply, and says why its own fuse and reverse protection do not help when two supplies share
  a negative. It gives the bus socket's rating, 3 A per contact.
- `spec/slice/firmware.md` says that nothing sent before a stop, a fault or a watchdog trip
  ended may act after it, what a full receive buffer means, and that the command received last
  counts.

### Changed
- The Slice pages follow Slice_IOAC (solder links, buffered e-stop) and Slice_SERV (a
  supervisor on its stop buffer), and name the ten Slices whose firmware reads the e-stop
  without a pull-up.

---

## v1.21.20 — 2026-12-23

Placement rows for Slice_RTDM's open-wire resistors and for Slice_STPC r3, and the
templates at v1.21.19. A board takes the rows with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: rows for C114525 (10M) and C17475 (15k) on the 0805 hand-solder
  land, and C315992 (SMBJ26A) on `Diode_SMD:D_SMB`, all green.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.19`, so a new board starts on the release.

---

## v1.21.19 — 2026-12-23

Placement rows for Slice_SERV's e-stop buffer, half-ounce inner copper in the order sheet,
and the templates at v1.21.18. A board takes them with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: rows for C132016 (TLV803SDBZR) on
  `Package_TO_SOT_SMD:SOT-23`, 180 degrees, and C17713 (47k) on the 0805 hand-solder land,
  both green, for Slice_SERV's e-stop buffer.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.18`, so a new board starts on the release.

### Fixed
- `scripts/jlc_order.py` knows 0.0152 mm inner copper as 0.5 oz. A board on a JLC stackup
  with it, such as JLC04161H-7628, got an order sheet that said DO NOT ORDER.

---

## v1.21.18 — 2026-12-23

A placement row for Slice_SERV's +5 V supervisor, the templates at v1.21.17 and the Slice
pages brought up to date. A board takes the row with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: a row for C48241 (TLV809K33DBVR) on
  `Package_TO_SOT_SMD:SOT-23-3`, green with a 180 degree correction.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.17`, so a new board starts on the release.
- The Slice pages follow Slice_SERV and Slice_USBP rev B and Slice_THMX r2: every Slice now
  meets its board format, nine Slices pass the front panel, eleven buffer the e-stop line,
  and the firmware page names the eight Slices whose firmware reads it.
- `spec/slice/firmware.md` says what the Nano's boot loaders do to D13, D0 and D1 before the
  firmware runs. `spec/slice/slice-interface-1.md` warns that USB in a Slice feeds an
  unpowered Loaf, and that a stop closes Slice_RLAY's NC contacts.

---

## v1.21.17 — 2026-12-23

Placement rows for stepper-encoder r1, can-nano-shield-fieldbus r2 and Slice_IOAC. A board
takes them with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: 34 rows, all green. For stepper-encoder: C962063 (AS5047P),
  C2671319 (THVD1451), C144183 (MCP1703A), C223993 (SMAJ6.0A) and C23631. For
  can-nano-shield-fieldbus: C33545953 (LMR51606), C10493 (Si2309CDS), C1976461 (SMBJ30A),
  C82544 (1N5819HW) and C17614. For Slice_IOAC: 24 parts, among them C2670428 (ADS7844E),
  C39851, C7378, C337768, C109030, C882648, C118299, C274612 and C2859547.

---

## v1.21.16 — 2026-12-23

A placement row for nano-2354b's inductor on its new footprint, and the templates at v1.21.15.
A board takes it with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: a row for C42411119 (AOTA-B201610S3R3-101-T) on
  `KMLib_Passives_SMD:Abracon_AOTA-B201610S`, green at 0 degrees. KiCad's own footprint for it is
  newer than the KiCad 10.0.4 image that CI runs.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.15`, so a new board starts on the release.

---

## v1.21.15 — 2026-12-23

Placement rows for can-nano-shield and Slice_THMX r2. A board takes them with the pin bump;
no workflow changes.

### Added
- `data/jlc-placement.csv`: rows for can-nano-shield's C12368 (MCP2515), C38695 (TJA1051T/3),
  C5736151 (ESD2CAN24), C13738 (16 MHz crystal), C107108, C1744 and C1790 (0805 capacitors)
  and C17784 (62 ohm 0805), and for Slice_THMX's C58011 (MMBT3904W), all green.

---

## v1.21.14 — 2026-12-23

Placement rows for the STM32G431CBU6 and the SMAJ18A, and the templates at v1.21.13. A board
takes them with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: rows for C529356 (STM32G431CBU6), C76884 (BLM15AG601SN1D), C25767
  (220k 0402) and C148219 (SMAJ18A), all green: the STM32 at 270 degrees, the rest at 0.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.13`, so a new board starts on the release.

---

## v1.21.13 — 2026-12-23

The pre-fab check measures a via to a heat pad's paste windows, and placement rows for
nano-2354b. A board takes them with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: rows for C39843328 (RP2354B), C42411119 (AOTA-B201610S3R3-101-T),
  C20625731 (ABM8-272-T3), C1548, C25105 and C23733, the last on two sets of pads, all green
  at 0 degrees. C42411119 has a marked end, which the tool does not check.

### Fixed
- `validate_board.py --prefab` and the order sheet took a pad's whole area as pasted when its
  stencil opens only in windows, so heat vias between the windows of a QFN failed. A via in
  such a pad is now measured to the nearest window: touching one fails, under 0.15 mm warns,
  and a via clear of them is listed as information.

---

## v1.21.12 — 2026-12-23

Rows for two substitutes, because JLC is nearly out of the parts they replace. A board takes
them with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: rows for C70462 (CC1206KKX7R8BB106, 10 µF 25 V X7R) on both 1206
  lands, for Slice_BUCK, GDHB, HEAT, LEPD and LOAD, and for C39755 (MCP6242-E/SN) for
  Slice_LEPD.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.11`, so a new board starts on the release.
- `spec/slice/slice-interface-1.md` and `spec/slice/front-panel.md` describe the boards on
  main at 2026-12-23: which Slices translate levels, what loads the bus and e-stop lines,
  and the one board, Slice_THMX, still off its format.
- `spec/slice/firmware.md` lists every Slice's e-stop circuit on main at 2026-12-23, what
  its MCU reads on an open line, and where the internal pull-up would defeat the stop.
- `spec/slice/design-constraints.md` gives the mounting holes and the bus socket's place as
  `formats.yaml` has them. `spec/terminology.md`, `spec/slice/naming.md` and the comments in
  `spec/slice/formats.yaml` drop statements the boards no longer match.

---

## v1.21.11 — 2026-12-23

The placement check fits parts whose footprints merge pads, and five boards get their rows.
A board takes it with the pin bump; no workflow changes.

### Added
- `jlc_align.py` checks a part whose KiCad footprint draws a pin as another number of pads
  than JLC does, such as a FET's merged drain. It pairs the pads by pin name and refuses a
  part that is mirrored, a pitch off or has its gate and source swapped, a merged pad that
  touches another pin, and a custom pad whose pins do not pair by name. C478469
  (CSD19537Q3), C2863663 (CSD18512Q5B) and C126988 (SI7288DP) now fit their footprints.
  A custom pad's outline is part of the footprint hash. (#208)
- `data/jlc-placement.csv`: rows for the parts of Slice_RLHT, Slice_SERV rev B, Slice_USBP
  rev B and Slice_FPSG's 0.1 % divider, and for Slice_SOLR's four power FETs and its 10 µF
  supply capacitor. SOLR's Q101 (C126988) is yellow: check it in JLC's preview,
  because JLC's package name and drawing disagree on pin 1.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.10`, so a new board starts on the release.

---

## v1.21.10 — 2026-12-23

The order sheet and the pre-fab check catch more, the site's parts lists show part numbers,
and 12 boards get their placement rows. A board takes the parts lists with the KiBot config
and the rest with the pin bump.

### Added
- `validate_board.py --prefab` lists each via whose ring is under 0.15 mm from a pad
  with paste, nearest first, as a warning that never fails a board. Before, only a via
  touching the pad was reported. (#209)
- `jlc_order.py` says `DO NOT ORDER` when the CPL and the BOM do not name the same parts.
  KiBot cannot filter a footprint whose reference is blank or has no number:
  Slice_PRTO_SMT_S2L's CPL held its 39 prototyping grids, which nothing would have flagged
  once the board had C-numbers.
- `data/jlc-placement.csv`: rows for C1804, C107143 and C282779 (0805 capacitors), C17633,
  C17801, C351544 and C2988934 (0805 resistors), C7377 (MCP6002T-I/SN), C12604
  (MF-MSMF030-2), C143318 (DS3234SN#T&R), C151375 (AP2127K-1.8TRG1), C2652946
  (TXB0104DR) and C89953 (BAS416) on `D_SOD-323`, all green.
- `data/jlc-placement.csv`: a row for C1019766 (AVR128DB48-I/PT, TQFP-48), green: 270
  degrees, residual 0.112 mm.
- `data/jlc-placement.csv`: rows for the parts of Slice_LEPD, Slice_FPSG, Slice_AOEM and
  Slice_SOLR, among them C2862610 (ADS131M08IPBSR), C666577 (LT3045EMSE), C41283
  (TL431BIDBZR), C53712 (BQ24650RVAR), C2876947 (BQ7791501PWR), C2941042
  (LM74700QDBVRQ1), C82079 (BSS84LT1G) and C208558 (ADM3260ARSZ). Slice_SOLR's four power
  FETs have no row yet: their pads are merged differently here and at JLC (#208).

### Fixed
- `jlc_align.py` refuses a part with a pad 1 when some of its pads do not pair by name and
  JLC's drawing fits mirrored too. Before, only a part with no pad 1 got this check. None
  of the 214 parts on the boards' main is affected. (#206)
- The site's parts lists (`bom_html`, `bom_csv`) group by MPN as well as value and
  footprint, and show the MPN and LCSC number. KiBot reads `100n 50V X7R` and
  `100n 100V X7R` as one value, so the CSV listed Slice_IOCT's 100 V capacitors as
  50 V. The HTML list normalizes values and shows no voltage; the MPN tells them apart.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.9`, so a new board starts on the release.

---

## v1.21.9 — 2026-12-23

A placement row for nano-328p's new USB-UART part number, and the templates at
v1.21.8. A board takes it with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: a row for C132160 (FT231XS-R, SSOP-20), green: 270
  degrees, residual 0.046 mm, the same as C89607 (FT231XS-U).

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.8`, so a new board starts on the release.

---

## v1.21.8 — 2026-12-23

Placement rows for 40 JLC parts on four Slices, and the templates at
v1.21.7. A board takes it with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: rows for 40 more parts, on Slice_AQEC, Slice_AQPH,
  Slice_VCDC and Slice_IOCT, all green.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.7`, so a new board starts on the release.

---

## v1.21.7 — 2026-12-23

Placement rows for 25 JLC parts on five Slices, and the templates at
v1.21.6. A board takes it with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: rows for 25 more parts, on Slice_LOAD, Slice_GDHB,
  Slice_AQOR, Slice_IOAC and Slice_RTDM: 24 green, and C78741 (SM4007PL) yellow,
  to check in JLC's preview.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.6`, so a new board starts on the release.

---

## v1.21.6 — 2026-12-23

Placement rows for 21 JLC parts on four Slices, and the templates at
v1.21.5. A board takes it with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: rows for 21 C-numbers on Slice_RTDM, Slice_AQDO,
  Slice_BUCK and Slice_THRM_31856, all green.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.5`, so a new board starts on the release.

---

## v1.21.5 — 2026-12-22

Placement rows for 30 of Slice_STPC r2's JLC parts, and the templates at
v1.21.4. A board takes it with the pin bump; no workflow changes.

### Added
- `data/jlc-placement.csv`: rows for 30 of Slice_STPC r2's C-numbers, all
  green: the SOIC-16, TSSOP-24, HTSSOP-20 and SM8 ICs at 270 degrees,
  the BSS138 (SOT-23) at 180, the passives, fuses, D2, D3 and the
  electrolytics at 0. Its other 12 C-numbers already had rows.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.4`, so a new board starts on the release.

---

## v1.21.4 — 2026-12-15

Placement rows for nano-4809's 24 JLC parts, and a part with no pad named `1`,
such as a USB-C, confirmed by its pad names when its mirror image does not fit.
A board takes it with the pin bump; no template changes.

### Added
- `data/jlc-placement.csv`: rows for 24 of nano-4809's C-numbers, all green:
  four ICs at 270 degrees, the passives, L1, D6 and D7 at 0, and J1
  (C165948, a USB-C on `KMLib_Connectors:HRO_TYPE-C-31-M-12`) at 0 with
  its origin 1.571 mm off. Its other 11 C-numbers already had rows.

### Changed
- `jlc_align.py` can confirm the orientation of a part with no pad named
  `1`, such as a USB-C's `A1`...`B12`, which failed as `pin 1 or polarity
  not confirmed` however well it fit. Its pin1 is `ok, no pad 1: <n> pads
  pair by name, the mirror image does not fit` when the fit paired two pads
  or more by name and JLC's drawing, mirrored, does not fit too: names on
  one line fit a mirror image as well as the part. Pads paired by pin
  function do not count toward it, and a part with a pad 1 is checked as
  before.
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.3`, so a new board starts on the release.

---

## v1.21.3 — 2026-12-15

A second local build no longer stamps `+dirty` because of KiBot's own save of
the board. A board takes it with the pin bump; no template changes.

### Fixed
- A second local build no longer stamps `+dirty` because of KiBot's own save
  of the board. KiBot's `set_text_variables` makes every local build clear the
  board's text-variable properties, such as the `SOURCE_STAMP` one a KiCad
  save bakes in (#175), and save the `.kicad_pcb`, which re-sorts items KiCad
  keeps in another order; `source_stamp.py` now compares a changed
  `.kicad_pcb` with HEAD's without the stamp variables' board properties and
  in any order. Seen on a Loaf_x004 copy with nano-io-shield's property: `R4
  7bcd70f+dirty` after one `make drc`, `R4 7bcd70f` with the fix.

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.2`, so a new board starts on the release.

---

## v1.21.2 — 2026-12-15

The JLC panel's mouse-bite tabs at 5.5 mm, over JLC's 5 mm minimum. A board
takes them by copying its KiBot config template with the pin bump.

### Fixed
- The JLC panel's mouse-bite tabs are 5.5 mm wide, over JLC's stated 5 mm
  minimum for a breakaway with mouse bites; they were 3 mm. The holes are set
  0.75 mm apart, which KiKit spreads to 8 per tab, 0.29 mm between holes:
  inside JLC's recommended 0.2-0.3 mm and over the boards' 0.25 mm
  hole-to-hole rule. The old 0.8 mm gave 4 per 3 mm tab, 0.5 mm apart. A
  board takes this by copying its KiBot config template (#195).

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.1`, so a new board starts on the release.

---

## v1.21.1 — 2026-12-15

Bare boards ordered as the board itself, schematic-only parts on the
hand-assembly list, and placement rows for nano-328p's JLC parts (#192). A
board takes the bare-board flow by copying `templates/hardware.Makefile` with
the pin bump.

### Added
- A bare board, with no fitted part whose `LCSC` is a C-number, is ordered as
  the board itself (#188). `hardware/Makefile` asks `jlc_order.py --is-bare`
  and makes such a board's Gerber zip from the board, not the panel; the
  order sheet lists the Gerber zip alone with "Single PCB" and no rail, BOM,
  CPL or assembly settings, and reads `DO NOT ORDER` if KiBot's CPL still
  names a part; `board_release.py package` leaves out the BOM, CPL,
  alignment report and panel renders. Its refusal of a build with no order
  sheet now names that cause rather than "a bare board". A board takes this
  by copying `templates/hardware.Makefile` with its next pin bump: the order
  sheet checks the Gerber zip is the panel's or the board's own as the board
  needs, and reads `DO NOT ORDER` on a board still on an older Makefile. A
  board with JLC parts and an empty CPL is now also a reason not to order.

### Fixed
- The hand-assembly list (`jlc_align.py check --hand`) also lists the
  schematic's parts that have no footprint, such as a connector's housing or
  a jumper's cap: in the BOM, not DNP, not a power symbol, and marked not on
  the board or with no `Footprint` field. They were on no list, so whoever
  bought from it missed them. The pre-fab check and the order sheet check
  them too: no MPN, or a C-number JLC cannot place, is a finding. The sheet
  says "Parts by hand" (#189).

### Changed
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.21.0`, and the Docs Pipeline validates manifests
  at `schema-v2.5`, so a new board starts on the release.

---

## v1.21.0 — 2026-12-15

As released in v1.21.0-rc.1 and piloted on Slice_RLAY with the candidate's
templates: `pcb_fab` checked the baked stamp on a panel KiKit made, and the
order sheet showed it. No board has printed the stamp in two runs yet.

### Added
- A board too narrow for the source stamp on one line can print it as two
  runs, `${SOURCE_STAMP_PATH}` (the repo) and `${SOURCE_STAMP_REV}` (the
  revision and commit), per OpenHPID decision 14. `hardware/Makefile` and the
  KiBot templates fill both; the pre-fab check and the order sheet take the
  one line or both runs. `make pcb_fab` checks that each stamp text reached
  the panel with `source_stamp.py --on-panel`, which matches each board-level
  stamp text whole, as KiKit leaves it: a run is part of the one line, so
  finding a value anywhere would pass with the run gone. A local build's
  `.kicad_pro` write of the runs does not mark the next build `+dirty` (#173).
- `board_release.py` takes a Grain's revision, `r1`, in a repo with a
  `grain.yaml`, and its tag is `r1`; a Slice or a Loaf keeps `G3 r1` and
  `g3-r1`. `templates/release.yml` also runs on `r[0-9]+` tags. A tag that
  is not the board's revision is still refused, and so is a repo with a
  `grain.yaml` beside a `slice.yaml` or `loaf.yaml`. The Grain title-block
  convention is in `spec/grain/grain-manifest-spec.md` (#172).
- `validate_board.py` and `jlc_order.py` read `hardware.exceptions` from
  `grain.yaml` or `loaf.yaml` when the repo has no `slice.yaml`, so a Grain
  or a Loaf can except a copper weight, JLC side or fabrication warning
  (#171). The format check stays the Slice's. A repo with more than one
  manifest reads the first of `slice.yaml`, `grain.yaml` and `loaf.yaml`; if
  another declares exceptions, validate_board says they are ignored and the
  order sheet lists that as a reason not to order.

### Removed
- `kibot-ci.yml`'s Fab job keeps no 3D model cache. Its outputs are all 2D
  (PDFs, Gerbers, drills, positions, BOMs, the panel and the pcbdraw
  renders), so KiBot downloads no model and the cache only ever held an
  empty directory: 228 B under `cache_3d-v1`, and 230 B per run under
  v1.20.0's `fab-3d-<run id>`. v1.20.0's note that every Fab run fetched
  every model again was wrong (#89). build-case's board-step job, which
  exports the board as STEP, keeps its cache.

### Changed
- A build run by hand on a branch other than the default stamps its commit,
  not `<branch> preview`: the commit exists in the repository (OpenHPID
  decision 7). Only a pull request's build, whose merge commit never lands,
  stamps a placeholder. Such a branch build's order sheet can now read
  `Ready to order`; a release still refuses a commit off the default branch,
  and `docs/jlc-ordering.md` says to order from one (#181).
- A pull request's build stamps `PR-<n>`, not `PR-<n> preview`: short enough
  for a narrow board's second run, and still no commit to order from (#173).
- `docs/jlc-ordering.md`, "Source stamp", says to measure the longest stamp
  and gives the font's measured width per character. On nano-328p the
  one-line stamp (27.6 mm at 0.8 mm text) fits neither side as laid out
  (19.8 mm free on the bottom, 11.0 mm on the top), which the two runs
  answer (#173).
- `templates/docs-pipeline.yml` and `templates/release.yml` call the
  reusable workflows at `@v1.20.0`, so a new board starts on the release.

---

## v1.20.0 — 2026-12-13

The ok gate, the pre-fab checklist, the bus socket's DRC rule and the Fab
job's 3D model cache. Boards take it by moving every bread-infra `uses:`
line to `@v1.20.0` and adding the rule in `hardware/BREAD_Slice.kicad_dru`.

### Added
- `templates/BREAD_Slice.kicad_dru`: one DRC rule that lets the bus socket's
  silk (`Connector_PinSocket_2.54mm:PinSocket_1x10_P2.54mm_Horizontal`)
  reach the board edge, and nothing else (#83). On Slice_AQDO and
  Slice_BUCK it removes the socket's 32 `silk_edge_clearance` warnings and
  leaves BUCK's terminal block J2 reported. A board takes it as
  `hardware/BREAD_Slice.kicad_dru`, or adds the rule to its own.

### Changed
- `templates/docs-pipeline.yml` runs on every pull request, with no path
  filter, and ends in an `ok` job that passes only when every other job
  passed or was skipped. Branch protection requires `ok` of a board
  (feastorg/.github#7). A push to main keeps its path filter.
- `templates/docs-pipeline.yml` validates the manifest itself, in a
  `validate-manifest` job behind `ok`.
- `templates/docs-pipeline.yml`, `templates/ci.yml` and
  `templates/release.yml` call the reusable workflows at `@v1.19.1`, so a
  new board starts with the bottom renders fix.
- The pre-fab checklist (#82) is in `docs/jlc-ordering.md`, "Pre-fab
  checklist", the first of the order steps: eight checks, from the order
  sheet to the renders, each with its command where a tool makes it.
  `templates/slice-README.md`'s "Before ordering" links it and records the
  commit that passed, in place of its own five lines.

### Removed
- `templates/ci.yml`. A board taking the new template deletes its
  `.github/workflows/ci.yml`.

### Fixed
- `kibot-ci.yml`'s Fab job saves its 3D model cache. Its fixed key,
  `cache_3d-v1`, already held an empty entry, which `actions/cache` never
  overwrites, so every run fetched every model again (#89). It now keys
  each run `fab-3d-<run id>` and restores the newest, as build-case's
  board-step job does (#88). A board takes it with the release.

---

## v1.19.1 — 2026-12-13

The bottom renders' fix. Boards take it by moving their pin and their
`hardware/config.kibot.yaml` copy to v1.19.1.

### Changed
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.19.0`, as `templates/release.yml` does, so a new board
  starts on the release.

### Fixed
- The bottom renders, `board_bottom.png` and the JLC panel's bottom, show
  the board from below, so its back labels read the right way. They were
  mirrored a second time, which showed the back as seen through the board
  from the front.

---

## v1.19.0 — 2026-12-12

Board releases, as released in v1.19.0-rc.1 and piloted on Slice_RLAY with a
dry run: it made the board's package from main's build and published
nothing. No board has published a release with it yet.

### Added
- Board releases. Pushing a tag such as `g3-r1` on a board publishes a GitHub
  pre-release with `<board>-g3-r1-jlc.zip`: the order sheet, the JLC files,
  the schematic, the renders and `SHA256SUMS`, taken from main's build of the
  tagged commit and never rebuilt. The tag must be the board's revision, on
  the default branch, with a `Ready to order` sheet whose stamp matches. A
  board adds `templates/release.yml`, which calls `board-release.yml`
  (`scripts/board_release.py`); run by hand, it is a dry run. Bare boards are
  not supported yet. `docs/jlc-ordering.md`, "Releasing a board".
- The bench record names the silkscreen stamp, the release, the fabrication
  and the differences from the order sheet.

### Changed
- `status: released` in a manifest means a full release of the board's tag. A
  pre-release is a board ordered but not proven.
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.18.0`, so a new board starts on the release.

---

## v1.18.0 — 2026-12-12

The fabrication baseline and the JLC order sheet, as released in
v1.18.0-rc.1 and piloted on Slice_RLAY: its pull request build said
`DO NOT ORDER` and named its Gerber zip `NOT_FOR_ORDER`, and its main build
said `Ready to order`. A board takes the release together with the current
`templates/hardware.Makefile`.

### Added
- One fabrication baseline for every board: green mask, white silkscreen,
  lead-free HASL, 1.6 mm, 1 oz (`spec/slice/design-constraints.md`,
  "Fabrication Baseline"). It replaces the colour chart, which gave
  prototypes, production boards and layer counts a colour each. The board
  file carries the values, and `validate_board.py` warns, and never fails,
  when its thickness, finish or colours differ, when its stackup is missing
  or does not add up to the board thickness, and when `slice.yaml` gives
  another thickness. A board declares its reason in `hardware.exceptions`,
  item `fab.<what>`. `docs/jlc-ordering.md`, "Fabrication baseline".
- `pcb_fab` writes an order sheet, `<board>_JLC_order.md`
  (`scripts/jlc_order.py`): every value JLC's order form asks for, under
  `Ready to order` or `DO NOT ORDER` with the reasons. It is published with
  the other JLC files. A board takes it with the current
  `templates/hardware.Makefile`. `docs/jlc-ordering.md`, "The order sheet".

### Changed
- A build whose source stamp is not a commit (a preview, `+dirty` or
  `UNSTAMPED`) names its Gerber zip `<board>_JLC_gerbers_NOT_FOR_ORDER.zip`.
- The slice and loaf manifest templates no longer carry
  `pcb_color_prototype` and `pcb_color_production`; the schemas still accept
  them.
- `spec/slice/design-constraints.md`: surface-mount parts go on the top
  layer, not the bottom.
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.17.0`, so a new board starts on the release.

---

## v1.17.0 — 2026-12-12

The source stamp, as released in v1.17.0-rc.1 and piloted on
Slice_RLAY: its pull request build stamped `PR-18 preview`, and its main
build stamped the merge commit on the board and the JLC panel.

### Added
- A source stamp on the silkscreen: a board's `${SOURCE_STAMP}` text is
  filled with the repo, the title-block revision and the commit it was
  built from. `scripts/source_stamp.py` computes it, once per CI job in
  `kibot-ci.yml` before anything writes to the board's tree; the
  Makefile and KiBot templates pass it to every KiBot run (default
  `UNSTAMPED`). A default-branch push or a tag stamps the commit; a pull
  request stamps `PR-<n> preview`. A `.kicad_pro` that differs only in
  the stamp KiBot writes is not counted as a change. `make pcb_fab`
  fails when the board has the text but the JLC panel does not: KiKit
  drops a text that crosses the board outline. `validate_board.py`
  reports a board with no `${SOURCE_STAMP}` text as an advisory line,
  with or without `--prefab`, until boards carry it.
  `docs/jlc-ordering.md`, "Source stamp".

### Changed
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.16.0`, so a new board starts on the release.

---

## v1.16.0 — 2026-12-11

### Added
- `validate_board.py` warns when the stackup's outer copper is not
  0.035 mm (1 oz), and on each JLC-placed part (`LCSC` a C-number) on
  B.Cu, judged on the pre-fab check's parts. Both are warnings that
  never fail a board. A board declares its reason in `slice.yaml`
  `hardware.exceptions`, item `copper` or `jlc_side:<ref>`; a matching
  exception is reported as excepted, and one that matches nothing is a
  warning. The format check leaves these items alone.
- `docs/jlc-ordering.md`, "Copper weight and assembly side": 1 oz and
  every JLC part on F.Cu, so an order is one-sided Economic (about C$14
  setup and stencil per design per order) rather than two-sided Standard
  (about C$98); JLC does not offer Economic at 2 oz. The order form
  table gains a copper weight row and picks the assembly by the side.

### Changed
- `build-case.yml` pins the case library at bread-mechanical v0.6.0. A board
  that excepts `core.led` gets the status window over its own LED, and a
  cable-exit marker (`Cable_Exit*`, no pads, not placed) that the board excepts
  takes a panel notch at its declared height. No board's case changes until it
  uses either one (bread-mechanical#25, #27).
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.15.3`, so a new board starts on the release.

---

## v1.15.3 — 2026-12-10

### Changed
- `jlc_align.py check --hand FILE` writes `<board>_hand_assembly.csv`
  from the pre-fab check's parts, so a footprint with nothing to buy (a
  net tie, a solder jumper, an NPTH hole) is on neither; the MPN column
  is filled. The KiBot `hand_assembly` output and its `hand_parts`
  filter are gone from the templates, and `pcb_fab` passes `--hand`.
  A footprint with no type counts as SMD when all its copper pads are.
- `templates/docs-pipeline.yml` reruns on `slice.yaml`, `loaf.yaml` and
  `grain.yaml`, so a manifest-only change rebuilds the case.
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.15.2`, so a new board starts on the release.

---

## v1.15.2 — 2026-12-10

### Added
- `data/jlc-placement.csv`: rows for the 14 (C-number, footprint) pairs
  that Slice_ACAR_L2L, Slice_ACAR_S2L, Slice_STEP and Slice_RLAY add
  (C4410, C11133, C15127, C17414, C17520, C17924, C20917, C109000,
  C145431, C178637, C576517, C2074262, C2918502, C7420333), all green.

### Changed
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.15.1`, so a new board starts on the release.

---

## v1.15.1 — 2026-12-10

### Added
- `data/jlc-placement.csv`: rows for the six C-numbers Slice_DCMT adds
  (C22392392, C844901, C352973, C402161, C7835, C2060768), all green.

### Changed
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.15.0`, so a new board starts on the release.

### Fixed
- `validate_board.py --prefab` and `jlc_align.py` read a schematic symbol's
  references from its instances under the board's root sheet only. A symbol
  copied from another project kept that project's references, which could
  name another part here: 27 of the 40 Slice boards read C1's fields from
  C2's symbol.

---

## v1.15.0 — 2026-12-10

### Added
- Placement alignment: `scripts/jlc_align.py` checks every JLC part against
  JLC's own footprint for its C-number, with the `jlcfootprint` resolver
  vendored from kicad-jlcpcb-tools at `a1231689` (MIT,
  `vendor/jlcfootprint/`). `data/jlc-placement.csv` holds each part's angle,
  origin offset, residual and pin-1 or polarity verdict, keyed by C-number,
  footprint and footprint hash. `just jlc-fetch <board repo> [C...]` fills
  it locally from EasyEDA, keeping EasyEDA's answers in a private answer
  store (`JLC_ANSWER_STORE`), never in this repo.
- `pcb_fab` fails on a JLC part with no row, a changed footprint, a refused
  fit, a residual above 0.5 mm, or an unconfirmed pin 1 or polarity, and
  names the command to run. It writes `<board>_JLC_alignment.csv`, published
  on the board's site, and gives the panel run one KiBot `rot_footprint`
  rule per C-number. `validate_board.py --prefab` runs the same check.

### Changed
- `docs/jlc-ordering.md` gives why the surface finish is lead-free HASL rather
  than OSP, and maps JLC's BOM import to the "LCSC Part #" column.
- The CPL's rotations and positions come from the alignment, per C-number,
  in place of KiBot's built-in table by package name. The template's
  `jlc_cpl` names a `jlc_rotations` filter, KiBot's JLC rotator, which the
  panel run replaces. A board takes this with the new `config.kibot.yaml`
  and `Makefile`, and its parts in `data/jlc-placement.csv`.
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.14.0`, so a new board starts on the release.

---

## v1.14.0 — 2026-12-10

### Added
- The JLC Gerbers and CPL come from a JLC panel of the board: 5 mm rails on
  its two side edges with mouse bites, 3 fiducials on each side and 4
  tooling holes, all on the rails, so JLC adds none. `pcb_fab` makes the
  panel with KiBot's `panelize` output (`jlc_panel`), then runs KiBot again
  on the panel's PCB for `<board>_JLC_gerbers.zip`, `<board>_JLC_CPL.csv`
  in panel coordinates, and `<board>_JLC_panel_top.png` and `_bottom.png`.
  The BOM, the hand-assembly list and the single-board outputs are
  unchanged. `stage_board_site.py` publishes the renders.
- `docs/jlc-ordering.md` describes the panel and the order form's rail,
  fiducial and tooling-hole settings.
- `validate_board.py --prefab` fails on a via, or a plated hole of another
  net, in or touching an SMD pad that takes paste: the hole draws the
  solder away from the joint. A via in a pad with no paste (a heatsink pad,
  a net tie) is listed as information. Pad positions and outlines turn by
  KiCad's convention, checked against the tracks of the fleet's boards.
- `docs/jlc-ordering.md` gains an "Order form settings" table: layers,
  thickness, tented vias, lead-free HASL, two-sided assembly, and the files
  to upload.

### Changed
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.13.0`, so a new board starts on the release.

---

## v1.13.0 — 2026-12-10

### Added
- The board KiBot templates make the files for a JLC assembly order, in
  `Generated/JLC/`: `<board>_JLC_gerbers.zip`, `<board>_JLC_BOM.csv` and
  `<board>_JLC_CPL.csv` for the parts whose `LCSC` field is a C-number, with
  one BOM line per C-number and KiBot's JLC rotation corrections in the CPL,
  and `<board>_hand_assembly.csv` for every other fitted part. `<board>` is
  the repo name, which the Makefile passes as `-E BOARD=...`. DNP parts are
  in none of them. `templates/hardware.Makefile`'s `pcb_fab` makes them, so they
  are in the `kibot-site` artifact; a board takes the new config and Makefile
  together. The existing outputs are unchanged. (#82)
- `stage_board_site.py` publishes the JLC files on a board's site without a
  `config.kibot.site.yml` entry, as it does the iBoM.
- `validate_board.py --prefab`: every fitted part needs an `MPN`, and every
  SMD part an `LCSC` of a C-number or `hand`, listed by reference. SMD or
  through-hole comes from the footprint's KiCad attribute. A footprint with
  nothing to buy (no copper pad, a solder jumper, SMD with no paste) is
  skipped and listed. Without the flag
  the validator prints one advisory line and does not fail on it: two-thirds
  of the fleet's parts have no MPN yet.
- `templates/slice-README.md` carries the pre-fab checklist from #82 under
  "Before ordering".
- `docs/jlc-ordering.md`: the `LCSC` field convention, and which file goes
  where on a JLC order.

### Changed
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.12.2`, so a new board starts on the release.

---

## v1.12.2 — 2026-12-09

### Changed
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.12.1`, so a new board starts on the release.

### Fixed
- `deploy-pages.yml` uploads the site in a `build` job and deploys it in
  a `deploy` job that needs it. Deploying in the job that uploaded failed
  on about 1 in 7 runs with no `github-pages` artifact found, and a re-run
  of that job then failed on a second `github-pages` artifact. A failed
  deploy can now be re-run on its own (#110).

---

## v1.12.1 — 2026-12-08

### Changed
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.12.0`, so a new board starts on the release. The
  pipeline has no `gen-kibot-index` job, so no job in it writes to the
  board's repository.

### Fixed
- `PCB.pdf` fits the page: `pcb_print` in `config.kibot.2layer.yaml` and
  `config.kibot.4layer.yaml` autoscales (`scaling: 0`) instead of drawing
  at 2.2×, which cut a 70 × 100 mm Slice off at the top and bottom. The
  autoscale margins (20 mm across, 50 mm down) keep the board inside the
  frame and above the title block. A board picks this up when its
  `hardware/config.kibot.yaml` is copied from the template again.
  Gerbers, drill and position files are unchanged (#102).

---

## v1.12.0 — 2026-12-08

### Changed
- `deploy-pages.yml` no longer builds a Jekyll docs site. A board's
  documentation is published on feastorg.github.io, under
  `/hardware/<repo>/`. The board's own Pages site keeps its KiBot outputs
  (`kibot/`), its renders (`renders/`), its case (`case/`) and an
  `outputs.json` listing them, staged by the new
  `scripts/stage_board_site.py`. Its root, `kibot/` and every page of the old
  docs site redirect to the matching page on feastorg.github.io (#101).
- `deploy-pages.yml` builds from the run's own commit: its `commit_sha` input
  is gone, along with the commit it named.
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.11.0`, and `templates/ci.yml` validates manifests against
  `schema-v2.4`, so a new board starts on the release.

### Removed
- `publish-kibot.yml`, which committed `📄 KiBot index + board renders (auto)`
  to every board's `main` on each build, and the scripts only it and the old
  docs site used: `generate_kibot_index.py` and `inject_feast_assets.py`.
  Boards pinned to an earlier release keep running that release's copies.

---

## v1.11.0 — 2026-12-08

### Added
- `build-case.yml` pins the case library at bread-mechanical v0.5.0, which
  engraves the Slice's legend on the panel: `hardware.legend`, or the id's name
  alone (bread-mechanical#50, #65).
- `board_geometry` gives each footprint its pads, `[name, x, y]`, which the case
  library's panel legend is placed by (#65).
- Slice schema 2.4: `hardware.legend`, the panel's engraved text (see
  SCHEMA_CHANGELOG).

### Fixed
- The format check judges a part with no courtyard by its pads' own shapes:
  a circle as a circle, an oval as a stadium, rotated with the pad, and any
  other pad by its size rectangle (#62). It took each pad's size rectangle,
  so a rotated round pad reached 41% further than its copper.
  `board_geometry` writes the outlines as `pad_loops`.

### Changed
- At core v1 the nano core takes only the socketed Nano
  (`Arduino_Nano_Headers`) for its MCU: a soldered `Arduino_Nano` is a
  `core.mcu` finding (#71). A core can now change parts per core version, under
  `versions` in `formats.yaml`. Core v0 is judged as before.
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.10.0`, so a new board starts on the release.

---

## v1.10.0 — 2026-12-07

### Added
- The format check finds a part that crosses W + 0.3, the back of the front
  panel's face (`zones.front_edge:<ref>`, a `beyond_x` zone in `formats.yaml`),
  so front-panel.md's rule is checked. A Slice that keeps one excepts it, and the
  case library notches the panel for it (bread-mechanical#26). On the 40 public
  Slices, the four AQ boards' J2, IAQM's U2-U5 and AOEM's J2-J9 gain it; none
  of them builds a case today.
- `build-case.yml` pins the case library at bread-mechanical v0.4.0, which
  notches the panel for each excepted `zones.front_edge` part (bread-mechanical#26).

### Fixed
- `templates/docs-pipeline.yml` sets the token's permissions: read at the top,
  contents write for `gen-kibot-index`, and pages and id-token write for
  `deploy-pages`, as the called workflows declare. Without them CodeQL raised
  `actions/missing-workflow-permissions` five times on every board.

### Changed
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.9.0`, and `templates/ci.yml` validates manifests against
  `schema-v2.3`, so a new board starts on the release.

---

## v1.9.0 — 2026-12-07

### Added
- `board_geometry` gives each courtyard loop its side (`loop_sides`, F or B)
  and each footprint the box of its through-hole pads (`tht_box`), so the case
  library can probe a part's back courtyard and its leads against the lid
  (bread-mechanical#42). Both are new keys; nothing else changes.
- `build-case.yml` checks each part's height against the case, with the case
  library at bread-mechanical v0.3.0 (bread-mechanical#40). A new `board-step`
  job exports the board as STEP with its 3D models placed, using KiBot in the
  Fab job's container, with its own 3D model cache and a config of its own
  (`kibot/board-step.kibot.yaml`), so no board's KiBot config changes. Stock
  models are fetched as `.step`, the only format KiCad 10's library has, and
  do-not-populate parts are exported too. The case library refuses a case a
  part stands out of, and `case.json` lists the parts with no height.
- `board_geometry` writes `placed`, false for a footprint KiCad leaves out of
  placement: a hole, a solder jumper, a test pad.
- Slice schema 2.3: `hardware.heights`, a part's height for when its 3D model
  does not show it (see SCHEMA_CHANGELOG).

### Changed
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.8.0`, so a new board starts on the release.

---

## v1.8.0 — 2026-12-07

### Added
- `build-case.yml` checks every part of the board against its case: `case_findings.py
  --geometry` writes the board as the format check reads it, and the case library
  (v0.2.0, pinned) refuses a case that a part would hit, naming the part
  (bread-mechanical#38).
- `templates/slice-README.md`: a short README for a Slice repo, what each
  section is for, with format and MCU linked to `slice.yaml` rather than
  copied, optional pin map and safety line, and where the firmware lives (#76).

### Changed
- `templates/docs-pipeline.yml` builds the board's case (`build-case`) and
  puts it on the site, as Slice_TEMP_NANO_S2L does since its #14 (#64).
- `front-panel.md`: the prototype Slices' headers and terminals are excepted
  from the front-edge rule as bench connectors, reached with the case open.
  Per board, the table gives their height and how far short of the panel they
  stop. This covers their `zones.front_io` advisories.
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.7.0`, so a new board starts on the release.

---

## v1.7.0 — 2026-12-07

### Added
- `build-case.yml`: a Slice builds its own case in its CI, from the format
  check's findings and bread-mechanical's case library at a pinned tag, and
  uploads it as the `slice-case` artifact (#64). `scripts/case_findings.py`
  writes the findings and refuses a board the check skipped.
  With its new `with_case` input, `deploy-pages.yml` puts the run's `slice-case`
  on the board's site under `case/`.

### Changed
- E-stop (firmware.md): the 5 V input is 1 kOhm in series with 100 kOhm to
  ground on the MCU side. A 3.3 V Slice divides the line instead (33 kOhm and
  68 kOhm on the templates). The table of what each board has is brought to
  main as of 2026-12-06.
- `formats.yaml` and Slice Interface 1 name the slot interface at its new
  path in bread-mechanical, `src/bread_case/slot-interface-v1.1.json` (#70).
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.6.0`, so a new board starts on the release.

---

## v1.6.0 — 2026-12-06

### Added
- `spec/slice/formats.yaml`: a nano core for slice-L-v0, the same parts at the
  same places as slice-S-v0's, since the bus row is the same distance from the
  bottom edge on both formats. An L board with a Nano was skipped before.
- `spec/slice/front-panel.md`: where the Slice case's removable front panel
  sits on an S or L board, and the rules for connectors behind it, with a
  dimensioned figure (#43). Connectors stay inside the case with their plugs
  in; only wires and cables leave, through the slot or a notch.
- `scripts/build_figures.sh` also builds `spec/*/figures/src/*.tex`.

### Changed
- E-stop (firmware.md, Slice Interface 1; #20): every Slice pulls pin 6 to
  ground through 100 kOhm and fits no pull-up, in hardware or firmware; the
  chain sources the run level through a 1 kOhm resistor. The pull-down moves from
  the Loaf to the Slice, which an unseated Slice needs. The rule is for G3;
  G2 boards in service keep their firmware pull-up and stop when the line is
  pulled LOW.
- Slice Interface 1: a Slice fits no I²C pull-ups, and the bus level is described
  for a direct Pi (3.3 V) and a level-shifted one (5 V). Slice_THRM_31856's
  pull-ups and Slice_SOLR's e-stop pull-down are listed.
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.5.1`, so a new board starts on the release.

### Fixed
- `validate_board.py` checks that a reference into a stock KiCad library names
  a symbol or footprint that exists, using the installed stock libraries
  (`/usr/share/kicad`, the Flatpak runtimes, or `KICAD10_SYMBOL_DIR` /
  `KICAD10_FOOTPRINT_DIR`). It used to pass any stock reference by library name
  alone, so `Connector:Conn_01x10_Female`, which KiCad 10 no longer has, passed.
  When no stock libraries are found it says so and skips the check, as before.

---

## v1.5.1 — 2026-12-06

### Added
- `spec/slice/design-constraints.md`, Choosing Parts: three tiers (jellybean,
  common, specialty) by how hard a part is to replace, with a rule for each.
- `spec/slice/design-constraints.md`, Choosing Parts: prefer parts that are common
  and will stay available, weighed by what the part does in the design.

### Changed
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.5.0`, and `templates/ci.yml` validates manifests against
  `schema-v2.2`, so a new board starts on the release.

### Fixed
- The format check judges a courtyard by its own shape, not its bounding box,
  and reads courtyards on both sides. A rotated part's box reached into zones
  and hole keep-outs its courtyard did not: on Slice_ACAR_S2L, the Atlas
  carrier's two findings (`zones.corner_towers`, `holes.keepout`) were false.
  A part with a courtyard on both sides now occupies both. Across every public
  Slice, those two findings are the only change.

---

## v1.5.0 — 2026-12-04

### Added
- Core v1 in `spec/slice/formats.yaml`: the status LED is a WS2812B-4020 (D1)
  at the bottom edge, and its 100 nF capacitor C7 has a set place on the back.
  A slice declares its core version in `hardware.core` (slice schema 2.2), `v0`
  when absent, and `validate_board.py` checks the board against that version.

### Fixed
- The format check tells the status LEDs apart: `formats.yaml` named the v0
  LED's footprint `WS2812`, which also matched a `WS2812B-4020`. Where no part
  has the expected footprint, the finding names the nearest one.

### Changed
- `templates/docs-pipeline.yml` and `templates/ci.yml` call the reusable
  workflows at `@v1.4.0`, and `templates/ci.yml` validates manifests against
  `schema-v2.1`, so a new board starts on the release.

---

## v1.4.0 — 2026-12-03

### Added
- `spec/slice/formats.yaml`: the slice-S-v0 and slice-L-v0 board formats as
  data, in the board frame: outline, corner radius, bus row, holes and their
  keep-out, the zones the case imposes (bus-edge strip, no overhang at the
  bus edge, bus window, boss keep-outs, front opening, corner towers), and
  the core placement for the nano, nucleo32 and pico templates. Explained in
  `spec/slice/formats.md`, linked from Slice Interface 1.
- `validate_board.py` checks a board against the format its slice.yaml
  declares. Report only by default, so slice CI stays green;
  `--format enforce` fails on a finding. `hardware.exceptions` in slice.yaml
  (schema 2.1) excepts a named finding.
- `templates/ci.yml`: a board's manifest validation against `schema-v2.0`,
  run when the manifest or the workflow changes. Of the 40 public Slices,
  only Slice_DCMT and Slice_RLHT checked their manifest in CI.

### Fixed
- `templates/docs-pipeline.yml` calls the reusable workflows at `@v1.3.0`. At
  `@v1.2.0` a new board ran main's scripts, the problem v1.3.0 fixed (#38).
  README "Releasing" now ends by pointing the templates at the new tag.
- `migrate_manifest_v2.py` matches a board to slice-S-v0 or slice-L-v0 within
  0.02 mm, Slice Interface 1's tolerance, not 0.5 mm. At 0.5 mm, Slice_AOEM,
  Slice_TEMP_NUCL_L4L and Slice_THMX (100.116 x 144.894 mm) were given
  slice-L-v0 and a nominal size. Its docstring says which dropped 1.0 field
  it reports, and to set a designed 1.0 `concept` to `development`.

### Changed
- Loaf_ESPT is renamed Ctrl_ESPT and archived as the G2 controller, and
  LOAF_X08 is imported from OSF as Loaf_x008, the archived G1 backplane.
  CITATION.md, Slice Interface 1, RFC 0001, firmware.md, the Loaf manifest
  spec (now with Loaf_x008 as a `hybrid` example) and the fleet worklist use
  the new names. OSF labels such as LOAF_X08 and LOAF_ESPC stay.
- Spec text corrected against the boards and repos:
  - firmware.md no longer lists the amber LED state as not yet met:
    bread-slice-core 0.2.0 added it (bread-slice-core#3), and Slice_DCMT and
    Slice_RLHT use it. Its DCMT driver-input gap cites the open Slice_DCMT#66,
    not the duplicate #83, and its e-stop note says bread-slice-core 0.2.0
    can read the line without the pull-up.
  - Slice Interface 1 counts the bus socket as J1 on 27 Slices and J2 on 11,
    lists the 11 JST-SH boards with the supply each carries (+5V on eight,
    +3V3 on the ACAR pair and Slice_THRM_31856), and gives a Raspberry Pi,
    not the archived Ctrl_ESPT, as today's controller.
  - RFC 0001's SYS-3 gives Loaf_x008 as its example of a loaf with its own
    controller; Ctrl_ESPT has no slots.
  - terminology.md records the release tags Loaf_x008 g1-r1 and Ctrl_ESPT
    g2-r1, and CITATION.md the import tie for x4yqj.

---

## v1.3.0 — 2026-11-27

### Added
- `scripts/migrate_manifest_v2.py` converts a 1.0 `slice.yaml` or `loaf.yaml`
  to schema 2.0, taking the board format from the board outline. Tested in
  `tests/test_migrate_manifest_v2.py`.
- Manifest schema 2.0 for Slices and Loaves (`schemas/*.schema.v2.json`),
  described in `slice-manifest-spec.md` and `loaf-manifest-spec.md`. The
  validator picks it by `schema_version`; 1.0 manifests validate as before.
  `tests/test_validate_manifest.py` covers both.
- `pyproject.toml` and `uv.lock` declare and lock the scripts' dependencies
  (PyYAML, jsonschema; ruff and pyright for development). A `justfile` runs
  `setup`, `check` and `test`, and `.github/workflows/ci.yml` runs them on
  this repository's pull requests; nothing ran `tests/` before. The scripts
  are formatted with ruff, except `validate_board.py` and its test, which
  #26 rewrites.
- `spec/terminology.md` — "Generations, Revisions And Interfaces": a
  generation is a release of BREADS-compatible hardware (G1 = BREAD v1,
  2021–2023; G2 = BREAD v2, 2024; G3 = the next release, which most
  `hardware/` designs are heading for), a revision counts respins within one
  from r1 ("G3 r1"), a release is a tag such as `g3-r1`, and the interface is
  named separately. The `hw_gen` fields in the schemas and manifest specs,
  `naming.md` (repo names no longer carry a revision), the bench-record guide
  and the manifest templates (`hw_gen_current: 3`) follow it.
- `spec/slice/slice-interface-1.md` — Slice Interface 1, the 10-pin bus
  every Slice and Loaf uses today: the slot pin map and who drives each
  signal, power, logic levels and pull-ups as built, e-stop, addressing,
  and the chain connector. Slice board formats (bus row, mounting holes,
  outline) are recorded per generation, with the boards that differ. An
  origins section traces the slot back to 2021.
- `CITATION.md` lists Oberloier's 2021 dissertation, whose Chapter 3 is an
  early version of the HardwareX paper.
- `rfcs/` and RFC 0001, a Draft of Slice Interface 2, the Slice and backplane
  standard that G4 boards are built to, written against Slice Interface 1:
  the 2×12 slot and chain connectors, the bus interface block, automatic
  addressing from SLOT_ID, the relay stop circuit, power and ground, the
  mechanical datums, the migration list, and the bench tests that gate its
  acceptance. Nothing in `spec/` changes until it is accepted.
- `scripts/build_figures.sh` — builds the TikZ and CircuiTikZ figure sources
  under `rfcs/*/figures/src/` into the committed SVGs.
- `spec/firmware-layering.md` — the layers of Slice firmware (Slice, the
  shared `bread-slice-core` library, contracts, CRUMBS, device libraries, this
  standard), what each may depend on, what may enter the core library, and how
  code moves into it.
- `spec/slice/firmware.md` — what every Slice's firmware does the same way:
  status LED states, e-stop sampling and boot, the command-watchdog latch, and
  serial console rules, with the e-stop polarity, the hold colours and the
  reset levels each Slice and Loaf has to meet, and the boards that do not
  meet them yet.
- `spec/slice/bench-records.md` and `templates/bench-record.md` — how to
  record a session of testing a Slice on real hardware: one file per session
  in the Slice's `docs/bench/`, with what was tested, on what, the raw output,
  and what wasn't checked, indexed in `docs/bench/README.md`.
- `docs/fleet-remediation.md` — the detailed critical path for the Slice fleet
  remediation: tier breakdown, suggested sequence, and the measurement method.
  Live status and the per-board checklist are tracked in the epic (#16).
- `CITATION.md` — how to cite BREAD (Oberloier et al., HardwareX 2023), the
  related papers and thesis, the master OSF project, and which OSF page each
  Slice and Loaf came from.

### Changed
- `loaf-manifest-spec.md`: a Loaf has no supported-generation list. What it
  works with is its `hardware.interface`, and `hw_gen_current` says which
  release it belongs to; Loaf 2.0 drops `hw_gen_supported` for good.
- Slice_PHDO is renamed Slice_ACAR_S2L, and Slice_ACAR_L2L is its two-channel
  L sibling. CITATION.md's repository link, Slice Interface 1's JST-SH list,
  RFC 0001's SNS-3 list and future-ideas.md use the new name. Historical
  labels such as G1's `SLC_PHDO` stay.
- Every reusable workflow that runs bread-infra's scripts takes them from
  `inputs.infra_ref`: `deploy-pages.yml` and `publish-kibot.yml` gain the
  input in place of a fixed `ref: main`. The default stays `main` on main.
  A release tag's commit sets it to the tag with `scripts/set_infra_ref.py`,
  so a board pinned at a tag runs that tag's scripts (README, "Releasing").
  CI checks the defaults: `main` on branches, the tag name on a tag push.
  Tags cut before this change (v1.0.0 to v1.2.0) still default to `main`;
  boards move off main's scripts when they pin the first tag cut this way.
  (#38)
- `templates/docs-pipeline.yml` calls the reusable workflows at `@v1.2.0`,
  the latest tag, in place of `@v1.1.0`. The CHANGELOG gains the v1.2.0
  section; its entries had stayed under Unreleased. (#39)
- `validate-manifest.yml` runs the validator on the locked dependencies
  (`uv run --locked`) when the bread-infra ref it checks out has `uv.lock`.
  Refs without one, including `schema-v1.0`, keep the unpinned
  `pip install`. `ci.yml` runs the workflow against each commit here.
- The template repos dropped their `-r1`/`-r2` suffixes: `Slice_TEMP_NANO_S2L`,
  `_NUCL_S4L`, `_NUCL_L4L`, `_PICO_S2L`, `_PICO_L4L`. The earlier Nano
  S2L template is merged into `Slice_TEMP_NANO_S2L` and is no longer
  public. README, CITATION.md, `concept.md`, `getting-started.md`
  (which now lists the two Pico templates) and `slice-interface-1.md` use
  the new names.

### Fixed
- `scripts/validate_board.py` failed boards that use KiCad's own logic and
  processor symbol libraries, such as `74xGxx` (Slice_HEAT's level shifters):
  its list of stock libraries missed `4xxx*`, `74x*`, `Auxiliary_Items`,
  `Buffer`, `CPLD_*`, `CPU*`, `DSP_*`, `FPGA_*`, `Fiber_Optic`, `GPU`, `LED`
  and `Security`. The list now covers every library in KiCad 10's stock symbol
  set; `tests/test_validate_board.py` checks it.

---

## v1.2.0 — 2026-07-13

### Added
- **Loaf tier.** `schemas/loaf.schema.json`, `templates/loaf.yaml.template`, and
  `spec/loaf/loaf-manifest-spec.md`. The Loaf tier was specified conceptually but
  had no schema, no manifest template, and no manifests -- Grain, with zero repos,
  had more infrastructure than Loaf, which has two real boards.

  A `role` field distinguishes the two kinds: `backplane` (provides Slice
  attachment), `controller` (provides the controller interface and chains onto a
  backplane, with no Slice slots of its own), and `hybrid`. The required
  `interconnect` section -- `slice_slots` and `bus` -- is what makes a board a Loaf
  rather than a carrier.
- `validate_manifest.py` resolves `loaf.yaml` to the Loaf schema.
- `templates/config.kibot.2layer.yaml` and `templates/config.kibot.4layer.yaml` —
  canonical KiBot configs. Boards had drifted into five variants; three differed
  only in trailing comments, and the two real variants are 2-layer vs 4-layer.
- `validate_board.py`: fail a board whose KiBot config does not plot every copper
  layer the board has.

  A 4-layer board on a 2-layer config emits a gerber set with **no In1.Cu or
  In2.Cu**. KiBot plots what it is asked for and reports nothing, so the fab
  builds a board with no internal copper. Three boards are currently in this
  state: `Slice_AOEM`, `Slice_STPC`, and `Slice_TEMP_PICO_L4L-r1` (a *released*
  template, so every 4-layer PICO Slice cloned from it inherits the fault).

---

## v1.1.0 — 2026-07-12

### Added
- `validate_board.py`: check that every schematic **loads**, and that symbol
  sub-unit names are well-formed.

  A symbol's sub-units carry the bare item name:

      (symbol "LIB:ITEM"
          (symbol "ITEM_0_1" ...)

  Rename a symbol's item without renaming its sub-units and KiCad refuses to
  open the schematic (`Invalid symbol unit name prefix`).

  **This was invisible to every existing check.** `kicad-cli` prints
  "Failed to load schematic" and still **exits 0**, so a scripted ERC sweep reads
  a completely unloadable schematic as "zero violations" — a board scores clean
  while KiCad cannot open it. Only the GUI surfaced it.

  Checked two ways: structurally in pure Python (works with no KiCad, gives a
  precise message), and by actually loading each sheet with kicad-cli.

### Changed
- `validate-board.yml` now runs inside the KiCad 10 container, so the load check
  can execute. The only way to know a schematic loads is to load it.

---

## v1.0.0 — 2026-07-12

First tagged release of the workflows and scripts. Board repos should pin this
tag rather than `@main`: an unpinned reusable workflow means a bread-infra commit
can silently change what every board's CI is gated on, which is the same class of
drift this repo exists to eliminate.

### Added
- `scripts/upgrade_kicad10.sh` — migrate a board's KiCad files to the KiCad 10
  format via `kicad-cli sch upgrade` / `pcb upgrade`. Note `sch upgrade` does
  NOT cascade into hierarchical sub-sheets, so upgrading only the root sheet
  leaves sub-sheets on the old format — a board that looks migrated and is not.
  This upgrades every sheet. Verified lossless on Slice_RLAY (identical netlist,
  footprint positions and routing) and idempotent on already-migrated boards.
- `templates/gitignore` — board `.gitignore`, including `.history/` and
  `*.kicad_prl`. KiCad rewrites `.kicad_prl` on every project open (open sheet,
  zoom, selection filter), so tracking it dirties the working tree constantly.
  It is per-developer local state, not design intent. Already-tracked files need
  `git rm --cached hardware/*.kicad_prl`. KiCad 10's
  Local History creates `<project>/.history` and runs `git_repository_init()` on
  it, so it is a nested git repository. The `.gitignore` KiCad writes inside it
  governs KiCad's own history repo, not the board repo — which still reports the
  directory untracked. Committing it would add a broken gitlink. No board
  `.gitignore` in the fleet covered this; all 42 will hit it on KiCad 10.
- `validate-board.yml` + `scripts/validate_board.py` — fails a board that is not
  aligned with BREADS: KiCad 10 file format, `footprint_symbol_mismatch` severity
  of `error`, all library references resolving against KiCad-Master-Lib,
  un-swapped Makefile targets, and `.history/` gitignored.
- `scripts/write_project_lib_tables.py` — generates project-level KiCad library
  tables from KiCad-Master-Lib's committed tables, so CI resolves `KMLib_*` and
  vendored nicknames without any global KiCad config.
- `templates/docs-pipeline.yml` and `templates/hardware.Makefile`.

### Changed
- **KiBot CI now runs KiCad 10**, not KiCad 9, against what are now KiCad 10
  projects. Images are pinned by tag *and* digest instead of `:latest`.
- KiBot CI checks out KiCad-Master-Lib and resolves libraries before running.
  Previously `KMLib_*` did not resolve in the container, producing ~100
  `lib_footprint_issues` warnings per board — noise that concealed real defects.

### Fixed
- `hardware/Makefile` ERC and DRC targets were inverted fleet-wide: KiBot's
  `-s`/`--skip-pre` *skips* the named preflight, so the `erc` target ran DRC and
  vice versa. Both checks still ran, but every violation was reported under the
  wrong job name. Corrected in `templates/hardware.Makefile`.
- `templates/docs-pipeline.yml` adds a `pull_request` trigger. Hardware checks
  previously ran only on `push: main`, i.e. only *after* a bad change had merged.

---

## 2026-06-12

### Added

- `schemas/grain.schema.json` — GRAIN manifest schema v1.0 (JSON Schema Draft 2020-12)
- `templates/grain.yaml.template` — copy-paste manifest starting point for GRAIN repos
- `spec/grain/index.md` — GRAIN hardware class spec
- `spec/grain/grain-manifest-spec.md` — field-by-field grain.yaml reference
- `TODO.md` — tracked open questions (GRAIN acronym, CRUST class definition)

### Changed

- `scripts/validate_manifest.py` — now auto-detects schema from manifest filename
  (`grain.yaml` → `grain.schema.json`, `slice.yaml` → `slice.schema.json`); `--schema`
  flag still overrides. Updated description strings.
- `.github/workflows/validate-manifest.yml` — removed hardcoded `--schema` flag
  (auto-detect in script handles it); updated `manifest_path` description to
  reflect support for both manifest types.

### Renamed

- `spec/crust/` → `spec/grain/` (directory was empty; GRAIN is the adopted name)

---

## 2026-05-19

### Added

- `spec/slice/` — Slice specification documents migrated from BREADS repo
- `spec/loaf/index.md` — Loaf spec stub
- `LICENSES/LICENSE_HW` and `LICENSES/LICENSE_SW` — canonical license files
- `scripts/validate_manifest.py` — local manifest validation tool
- `templates/slice.yaml.template` — copy-paste manifest starting point
- `.gitignore` and `.gitattributes` for cross-platform consistency

### Removed

- `LICENSE` (MIT) — superseded by dual-license model in `LICENSES/`

### Changed

- `README.md` — updated to describe expanded role (spec + infra)
