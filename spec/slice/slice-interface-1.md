# Slice Interface 1

Slice Interface 1 (SI1) is what a BREADS Slice must do to plug into a Loaf
slot: the connector, the pin map and the signals on it. Every Slice and Loaf
in the fleet uses it. Apart from two early designs that swapped INT and SYNC,
the slot has not changed since the first boards of 2021 ([Origins](#origins)).

Where the bus socket and the mounting holes sit on a Slice board is recorded
separately, under [Slice board formats](#slice-board-formats). It changed in
2024 without changing the slot: a board in either format plugs into the same
Loaf header.

This page records SI1 as built. Each statement is what the board files show
at each repo's `main` on 2026-12-24 (Ctrl_ESPT, now archived: 2026-10-25),
unless it is marked **Not yet met** (it names the boards that differ) or
**Not defined** (no board settles it). Who drives pins 6–8 also draws on the
papers' pin table. RFC 0001
([#23](https://github.com/feastorg/bread-infra/pull/23)) proposes the
successor, Slice Interface 2.

Generations: G1 is the boards of the original OSF project (2021–2023), G2 the
2024 boards, and the designs in each repo's `hardware/` today are the next
round, not yet built. Labels such as "R0 2021" are quoted from board
silkscreen.

## Slot connector

- A Slice carries a 1x10 female socket at 2.54 mm pitch, right-angle (KiCad
  `PinSocket_1x10_P2.54mm_Horizontal`), on its bus edge. Its reference is
  not fixed: J1 on 30 Slices, J2 on 8, J4 on Slice_IOCT, J12 on
  Slice_PRTO_THTA_S2L.
- A Loaf carries a vertical 1x10 male header at each slot. Loaf_x004 uses
  KiCad-Master-Lib's `KMLib_Connectors:BREAD_Slice_Bus_10Pin`: the 1x10 row
  plus two Ø3.3 mm NPTH on the row's axis, 20 mm either side of the row
  centre, which locate the printed slot guide (below). LOAF_X08 (G1) used
  KiCad's `PinHeader_1x10_P2.54mm_Vertical`.
- Pin 1 is toward the Slice's top edge.

| Pin | Signal | Driven by | Use |
| --- | --- | --- | --- |
| 1 | GND | — | ground |
| 2 | +12V | the Loaf's supply input | supply |
| 3 | SCL | controller | I²C clock |
| 4 | SDA | controller, Slices | I²C data |
| 5 | GND | — | ground |
| 6 | E_STOP | the interlock chain (off the board), controller | the Slice stops on LOW ([E-stop](#e-stop)) |
| 7 | INT | Slices | interrupt toward the controller |
| 8 | SYNC | controller | synchronisation of the Slices |
| 9 | +12V | the Loaf's supply input | supply |
| 10 | GND | — | ground |

The papers' pin table (Oberloier 2021, Table 3.2; HardwareX 2023, Table 2)
says E_STOP and SYNC are "driven by loaf" and INT "driven by slice". In 2021
the controller sat on the Loaf, as LOAF_X08's own Arduino Nano. Today
Loaf_x004 is passive: it carries only the supply input and the 1x10
connectors, and the controller is a Raspberry Pi. In G2, Ctrl_ESPT, an ESP32
controller now archived, drove pins 6 and 8 and pulled pin 7 up
([Logic levels](#logic-levels-and-pull-ups)).

The pin numbers are the interface; net names are not. The fleet calls the
grounds `GND` or `GNDPWR`, the I²C lines `I2C_CLK`/`I2C_DAT` or
`SCL`/`SDA`, and the stop `E_STOP`, `ESTOP` or `ESTOP_BUS`. Loaf_x004 adds `_5V` to pins 3–8; Ctrl_ESPT uses `_3.3V` on
pins 3–4 and `_5V` on 6–8. Where a Slice calls the bus ground `GNDPWR`, its
logic ground is a separate net joined to it at one net tie, NT1.

A Slice's microcontroller joins pins 3, 4, 7 and 8 in one of three ways:

- directly: every Slice not named below;
- through solder "bus link" jumpers bridged by default: Slice_ACAR_L2L,
  Slice_ACAR_S2L, Slice_IOAC, Slice_IOCT, the four PRTO boards, Slice_SERV,
  Slice_SOLR, Slice_TEMP_NANO_S2L and Slice_USBP;
- through two PCA9306 level translators, one for SCL and SDA and one for INT
  and SYNC: Slice_FPSG (no jumpers), and, with bus link jumpers bridged by
  default, Slice_STPC (jumpers on the microcontroller's side),
  Slice_TEMP_NUCL_L4L, Slice_TEMP_NUCL_S4L, Slice_TEMP_PICO_L4L and
  Slice_TEMP_PICO_S2L (jumpers on the bus side).

**Not defined:** which of pins 6–8 a Slice must connect, and the timing of
INT and SYNC. What is proposed, and why not to use them yet, is in
[INT and SYNC](stacking.md#int-and-sync).

## Power

- +12V on pins 2 and 9, ground on pins 1, 5 and 10. There is no logic supply
  on the bus: each Slice makes its own from +12V.
- Loaf_x004 takes +12V from a barrel jack (J1) to pins 2 and 9 of every
  slot and chain connector, through an 8 A fuse (F1) and a P-channel FET
  against reverse polarity (Q1). +12V that arrives through a chain connector
  passes neither.
- **USB in a Slice feeds an unpowered Loaf.** With the +12V supply off, a USB
  cable in a Nano or Nucleo puts about 4 V on +12V, and so on every Slice of
  the stack: USB's 5 V reaches the Slice's +5V, and from there goes back through
  the inductor and the upper switch of the AP63205 buck, whose input is on +12V
  with no diode. The buck of today's Slices has an
  [enable divider](formats.md#the-cores-5-v-buck) and stays off at 4 V. A board made
  from older files runs, and the USB port supplies it. The 4 V is calculated from
  the diode drops, not measured. Every Slice does this but these ten
  (main, 2026-12-24):
  - Slice_TEMP_NANO_S2L, Slice_TEMP_NUCL_L4L, Slice_TEMP_NUCL_S4L and the four PRTO
    boards have a Schottky diode (D3) between +12V and the buck's input. A new Slice
    fits it too.
  - Slice_STPC, Slice_TEMP_PICO_L4L and Slice_TEMP_PICO_S2L have a diode (D2)
    between +5V and the Pico's VSYS.
- **A Slice with its own supply terminal** (motors, heaters, servos, field power)
  asks in its README for a fuse at that supply's +, for a polarity check, and for
  the minus wire to be connected first and removed last. The terminal's minus is the Slice's ground, and
  so the bus ground. If the supply also shares its negative with the Loaf's supply
  or a laptop's USB, swapped wires short it through pins 1, 5 and 10, and a loose
  minus sends the whole load current there. Reverse protection and fuses on the
  Slice sit in the + path and see neither. A README may say "blocks a reversed
  supply" only together with "while its negative is separate". A terminal isolated
  from the bus ground is not affected. **Not yet met** on
  2026-12-24: the READMEs of Slice_IOCT and Slice_IOAC asked for the fuse and for the
  minus first, but not for a polarity check, nor for the minus to be removed last.
  Slice_SOLR's asked for none of these at its panel terminal, J101.
- Loaf_x004's supply range and total current, what each Slice draws, and why no Slice
  goes in or out with the Loaf powered, are in
  [Several Slices on one Loaf](stacking.md#power).
- **Not defined:** the current one slot may draw. 39 of the 40 Slices record
  their bus socket's part number, PPTC101LGBN-RC, whose maker rates it 3 A per
  contact.

## Logic levels and pull-ups

- E_STOP, INT and SYNC are 5 V signals, the Arduino Nano's level. Loaf_x004
  names them `E_STOP_5V`, `INT_5V`, `SYNC_5V`. Ctrl_ESPT joins its ESP32 to
  them through BSS138 level shifters (Q1–Q3) with 10 kΩ pull-ups to +5V (R4,
  R5, R6).
- **A Slice fits no pull-ups on SDA and SCL.** The controller's side of the bus
  provides them. A pull-up to +5V on a Slice would lift a 3.3 V controller's pins.
- The bus level follows the controller:
  - **A Raspberry Pi wired straight to the Loaf: 3.3 V.** A 5 V Nano is only sure
    to read HIGH from 3.5 V (0.7 × VCC, ATmega328P datasheet, 2-wire serial
    interface), so this stack has no margin.
  - **A level shifter between the Pi and the Loaf: 5 V.** Nanos are in spec. Do
    not fit a Slice that puts 3.3 V parts on the bus with no level translation
    (the two listed below).
  - Slice Interface 2 settles it: 3.3 V, with a translating buffer on every Slice
    ([RFC 0001](../../rfcs/0001-slice-interface-2/03-bus.md)).
- What pulls SDA and SCL up today:
  - Ctrl_ESPT pulls them to +3.3V through 2.2 kΩ (R8, R9, behind solder
    jumpers JP3 and JP4, bridged by default) and adds an LTC4311 rise-time
    accelerator (U2). Its ESP32 drives pins 3–4 with no level translation.
  - Slice_AOEM has four 4.7 kΩ pull-ups to +5V on each line, reaching the
    bus only when its open jumpers JP1 and JP2 are bridged to the bus side.
  - Slice_THRM_31855 (R8, R9) and Slice_THRM_31856 (R33, R34) have places for
    4.7 kΩ to +5V, not fitted.
  - The Atlas carriers on Slice_ACAR_S2L and Slice_ACAR_L2L bring 4.7 kΩ to
    +3.3V, when SW1 (for the second channel of Slice_ACAR_L2L, SW2) is at
    `3V3 I2C`.
  - No other board has pull-ups on the bus lines themselves, Loaf_x004
    included. Nine Slices have them behind a translator, below.
- Nine Slices put a PCA9306 between the bus lines and 3.3 V parts. While a
  line is LOW the PCA9306 joins its two sides, so whatever holds the bus line
  LOW also sinks the current of the pull-up to +3V3 on the far side:

  | Slices | Behind the PCA9306 | Pull-up to +3V3 | Load on a LOW line |
  | --- | --- | --- | --- |
  | Slice_FPSG, Slice_STPC, Slice_TEMP_NUCL_L4L, Slice_TEMP_NUCL_S4L, Slice_TEMP_PICO_L4L, Slice_TEMP_PICO_S2L | the microcontroller, on SCL, SDA, INT and SYNC | 10 kΩ | 0.33 mA |
  | Slice_IAQM | the BME280 and ENS160, on SCL and SDA, by default (JP1, JP2) | 4.7 kΩ | 0.70 mA |
  | Slice_THRM_31855, Slice_THRM_31856 | the 4-pin I²C connector, on SCL and SDA | 4.7 kΩ | 0.70 mA |

  The load is 3.3 V over the resistor. How many such Slices a Loaf can take, with
  each controller wiring, is in [The I²C bus](stacking.md#the-ic-bus).
- Two Slices can put 3.3 V parts on the bus lines with no level translation: the
  Atlas carriers on Slice_ACAR_S2L and Slice_ACAR_L2L, when SW1 (or SW2) is at
  `3V3 I2C`.
- No Slice pulls INT up on the bus side by default. Slice_STPC (R19, JP22) and
  the four Nucleo and Pico templates (R9, JP5) have 10 kΩ to +5V behind a solder
  jumper that is open by default.
- Eight Slices have a 4-pin JST-SH connector carrying I²C:
  - with the bus SDA and SCL, +5V and ground: Slice_HEAT, Slice_IAQM,
    Slice_LVAI and Slice_RLAY;
  - with the bus SDA and SCL, +3V3 and ground: Slice_ACAR_L2L and
    Slice_ACAR_S2L;
  - with +3V3, ground, and a translated copy of the bus: Slice_THRM_31855
    (through U9) and Slice_THRM_31856 (through U10).
  A device plugged in there is on the slot bus. **Not defined:** what may be
  connected there.
- **Not defined:** the I²C clock rate. Use 50 kHz
  ([why](stacking.md#the-ic-bus)). The bench records in
  [Slice_DCMT](https://github.com/feastorg/Slice_DCMT) and
  [Slice_RLHT](https://github.com/feastorg/Slice_RLHT) `docs/bench/` run
  the bus at 50 kHz from a Raspberry Pi 4.

## E-stop

Pin 6 carries the e-stop. A Slice asserts the stop on LOW, and an open line
(a broken wire, an unplugged chain, an unseated Slice) must also stop. The
polarity rule is in
[Slice Firmware Conventions](firmware.md#e-stop-polarity), and the sampling
and boot rules in [E-stop Input](firmware.md#e-stop-input).

**Not yet met:** an open line reads as released wherever something pulls it up
([#20](https://github.com/feastorg/bread-infra/issues/20)).

- Loaf_x004 has no pull on pin 6.
- Ctrl_ESPT pulls it up to +5V through 10 kΩ (R4).
- The Slice_DCMT and Slice_RLHT firmware enables the Nano's internal
  pull-up. It reaches the line on their G2 boards; on today's designs a buffer
  stands between.
- Every Slice loads the line to ground through a series resistor and a
  pull-down: 33 kΩ and 68 kΩ on Slice_FPSG, Slice_TEMP_NUCL_L4L,
  Slice_TEMP_NUCL_S4L, Slice_TEMP_PICO_L4L and Slice_TEMP_PICO_S2L, and 1 kΩ
  and 100 kΩ on the other 35 (Slice_SOLR has two such pairs). With pin 6 open and
  the microcontroller's internal pull-up off, each one reads LOW, which is stop. [Slice Firmware
  Conventions](firmware.md#e-stop-polarity) lists each board's circuit, and
  where that pull-up matters.
- A relay that loses its coil supply closes its normally closed (NC) contact.
  On Slice_RLAY, the one Slice with NC contacts on its terminals, a stop cuts
  the supply of all four coils (U2, Q6 and Q5), as does a loss of power: a load
  wired to NO turns off, and a load wired to NC turns on.

## Addressing

Each Slice's I²C address is fixed in its firmware at build time, and every
Slice on one bus needs its own. The published Slice firmware has done this
since 2021 (`#define I2C_ADR` in SLC_CR10's and SLC_DCMT R0's firmware on
OSF). No board has hardware addressing: a Slice's position in a Loaf does
not set its address. Oberloier's 2021 dissertation describes Slices
receiving their address from the Loaf at start-up (printed p. 32); no
published board or firmware does that. Today's addresses, and which collide, are in
[Several Slices on one Loaf](stacking.md#addresses).

## Chain connector

Loaves chain through 1x10 connectors that carry the slot pin map, numbered
pin for pin with the slot, so every slot on every chained Loaf shares one
bus.

- Loaf_x004 has one at each end: J2, a right-angle male header, and J7, a
  right-angle female socket. Its slots are 30.4 mm apart.
- Ctrl_ESPT has no slots. Its only 1x10 is J3, a right-angle female socket
  (the same part as Loaf_x004's J7) on its back side.

## Slice board formats

A format fixes a Slice board's outline, where its bus socket sits, and its
mounting holes. It is not part of the slot: it sets how a board fits its
case and the printed slot guide that holds the case on the Loaf.

The formats as data, with the zones the case imposes and each MCU's core
placement, are in [`formats.yaml`](formats.yaml), explained in
[Slice board formats](formats.md); `validate_board.py` checks a board
against them.

Coordinates are in millimetres, in the board's own frame as a designer sees
it in KiCad: the bus edge (the edge the socket faces) on the left, x from
the bus edge, y up from the bottom edge. The row centre is the midpoint of
the ten pin centres, between pins 5 and 6. Hole positions are measured from
the board's own edges.

| | G1 (2021–2023) | G2 (2024) and today |
| --- | --- | --- |
| Bus row centre | x 7.00, y 49.57 | x 3.60, y 50.02 |
| Mounting holes | 4 × Ø3.2 plated (M3), centres 5 from each edge | 4 × Ø5.0 NPTH, centres 5 from each edge |
| Boards | every G1 Slice on OSF (SLC_PHDO: x 7.05) | the G2 boards and every Slice in the fleet |

Two outline sizes are in use with the G2 placement:

| Format | Board | Mounting holes |
| --- | --- | --- |
| S | 70 × 100 | (5, 5), (5, 95), (65, 5), (65, 95) |
| L | 100 × 145 | (5, 5), (5, 140), (95, 5), (95, 140) |

- Every G1 board is S-sized. Seven Slices are L-sized: Slice_ACAR_L2L,
  Slice_AOEM, Slice_FPSG, Slice_STPC, Slice_TEMP_NUCL_L4L,
  Slice_TEMP_PICO_L4L and Slice_THMX. The other 33 are S-sized, and every
  board meets its format.
- Slice board corners are R5.
- The mounting holes locate the case, not the Loaf. The case and the
  printed slot guide (bread-mechanical calls it the backplane part) are
  defined in [bread-mechanical](https://github.com/feastorg/bread-mechanical):
  the slot interface in `src/bread_case/slot-interface-v1.1.json`. Its case
  library builds a Slice's case from the formats in this repo's
  `spec/slice/formats.yaml` and the board's own `hardware.exceptions`.
- **Not defined:** a tolerance (every Slice's board matches its format's
  values to 0.02 mm), and board thickness (1.6 mm in every Slice's board file).

## Manifests

Every Slice manifest and Loaf_x004's name SI1 in `hardware.interface`
([Slice manifest](slice-manifest-spec.md),
[Loaf manifest](../loaf/loaf-manifest-spec.md)).

## Origins

The slot pin map is the one in the first published description:
Oberloier's 2021 dissertation (Table 3.2, printed p. 29) and the HardwareX
paper (Table 2, p. 10). The board files agree:

- G1:
  - SLC_CR10 "R0 2021" (OSF ajmbe).
  - SLC_DCMT "R0 2021" (Slice_DCMT `archive/hw_archive/g1-2021-06-08-mtu`).
  - The LOAF_X08 backplane, silkscreen "LOAF R0 2022" (OSF x4yqj; [Loaf_x008](https://github.com/feastorg/Loaf_x008)).
- G2:
  - SLC_DCMT "R1 2024" (Slice_DCMT `archive/hw_archive/g2-2024-02-13-finn`).
  - SLC_RLHT "R2 2024" (Slice_RLHT `archive/hw_archive/finn_recent`).
- Today: every Slice and Loaf in the fleet.

**Exception:** SLC_LVAI "R0 2021" (OSF 742ez) and the 2020 Slice template
(kept as a KiCad backup in SLC_PUMP's OSF files) put SYNC on pin 7 and INT
on pin 8. Slice_LVAI's current design uses the order above.

What changed around the slot:

| | G1 (2021–2023) | G2 (2024) | Today |
| --- | --- | --- | --- |
| Loaf | LOAF_X08: 8 slots and its own Arduino Nano | LOAF_x04: 4 slots, chainable; LOAF_ESPTP, an ESP32 controller | Loaf_x004 |
| Loaf to Loaf | the dissertation: two RJ45 jacks, "amplified" (printed pp. 32, 65); LOAF_X08 as published: a 3-pin connector carrying I²C (HardwareX pp. 3, 8) | a right-angle 1x10 at each end, signals in slot order (the male header's footprint numbers its pins in reverse) | 1x10 header and socket, numbered pin for pin with the slot |
| Addressing | fixed in firmware | fixed in firmware | fixed in firmware |
| Controller | LOAF_X08's Nano; then a Raspberry Pi or BeagleBone running OpenReactor (Electronics 2023) | the ESP32 Loaf controller running Butter (Technologies 2025) | a Raspberry Pi 4 |
| Slice board format | G1 placement | G2 placement | G2 placement |
| Board rules | one or two layers, millable, 1206 or larger, through-hole preferred ([design-constraints-legacy](design-constraints-legacy.md)) | not recorded | boards made by a PCB fab, up to four layers; [Design Constraints](design-constraints.md) mixes the milling rules with fab colour conventions |

The publications are listed in [CITATION.md](../../CITATION.md).
