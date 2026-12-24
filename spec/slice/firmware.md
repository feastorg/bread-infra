# Slice Firmware Conventions

What every BREADS Slice's firmware does the same way, whatever its function.
[`bread-slice-core`](https://github.com/feastorg/bread-slice-core) implements
it. Wire semantics (opcodes, refusals, the command watchdog) live in
[`bread-crumbs-contracts`](https://github.com/feastorg/bread-crumbs-contracts),
not here. How the firmware pieces depend on each other is in
[Firmware Layering](../firmware-layering.md).

Each rule below is what Slice_DCMT and Slice_RLHT do today, unless it is
marked **Not yet met**, which names the boards and libraries that fall short.

## Status LED

A Slice with the BREADS status LED (one WS2812B on D5) shows:

| State | Colour |
| --- | --- |
| Booting, through the boot wait | blue |
| Running | green |
| E-stop held | red |
| A firmware hold: a command-watchdog trip, or a latched fault such as an over-temperature | amber |

Red wins over amber: with the e-stop held and a trip latched, the LED is red.
Red means the hardware line needs attention; amber means the Slice is holding
on its own, and is cleared at the console or by the controller
(`CLEAR_WATCHDOG_TRIP`, `CLEAR_FAULTS`).

The LED is written only from the main loop, and only when its colour changes.

## E-stop Input

- **Sampling.** Sampled once per main-loop pass, not by interrupt. A single
  asserted sample asserts the stop. Release needs the line released
  continuously for the debounce time. The press count increments once per stop.
- **Boot.** For the first second after reset, the firmware samples the e-stop
  continuously. A line held at power-up is asserted before the first loop pass.
- **Loop bound.** No loop pass may block. The e-stop latency is one pass.
- **The pin is an input, with no pull-up, and nothing else.** Every Nano Slice has a buffer between
  the bus line and D2, so a sketch that drives D2 cannot hold the other Slices at run. **The buffer
  does not protect the Slice itself:** its sketch then reads its own output and misses a stop.
  Arduino's own examples do this: `ForLoopIteration` drives pins 2 to 7. Two kinds of board have no
  buffer, and there the pin reaches the line: the 3.3 V Slices (table below), and
  [older boards](#older-boards-without-a-buffer).
- **The e-stop pin has no default role in the SDK or the core.** A pin that the SDK or the Arduino
  core uses without being asked (serial, I2C, SPI, the on-board LED) can be driven by a sketch that
  never names it. On a Pico, GPIO0 is the default serial output: `stdio_init_all()` drives it. So
  the Pico templates read the e-stop on GPIO2. Slice_STPC uses all 26 GPIOs and reads it on GPIO1, the
  default serial input: the SDK never drives that pin, so it still reads the stop. If no free pin is
  left, use a default input, never a default output.
- **What a stop does** is defined per family and published in the contracts'
  `docs/capabilities.md`.

## E-stop Polarity

[Design Constraints](design-constraints.md) requires the interlock chain to be
wired so that "open state" means e-stop: a broken wire, an unplugged
connector or an unseated Slice must stop, not run. The e-stop line is bus
pin 6. To meet the rule:

- The chain sources the run level. +5V feeds the line through a 1 kOhm resistor
  and the chain's normally closed contacts in series. That holds the line at
  4.3 V against sixteen Slices' pull-downs, and anything that pulls the line LOW
  sinks only 5 mA. Never leave the resistor out: a stop that pulls LOW would then
  short the supply.
- Every Slice pulls the line to ground through 100 kOhm, so it reads LOW when
  any contact opens or the chain is unplugged. A pull-down on the Loaf cannot do
  this for a Slice that is unseated, or whose own connection is broken.
  A 5 V Slice fits 1 kOhm in series from pin 6 to a 74LVC1G17 buffer, with the
  100 kOhm to ground at the buffer's input, and 1 kOhm from the buffer to its MCU
  pin, as Slice_TEMP_NANO_S2L does. The sketch then cannot reach the line.
- A 3.3 V Slice (Pico, Nucleo) divides the line instead: a series resistor to
  the MCU pin and one from the pin to ground, summing to about 100 kOhm, so the
  line sees the same load. The 3.3 V templates fit 33 kOhm and 68 kOhm: at the
  4.3 V run level the pin sees 2.9 V, below its supply and above a CMOS
  input-high threshold of 0.7 × 3.3 V = 2.3 V (check the MCU's datasheet); with the line at a full 5 V it sees 3.4 V, which puts at most
  about 3 µA into the pin's clamp.
- A Slice asserts e-stop on LOW, as today, and fits no pull-up on the line, in
  hardware or firmware. Pull-ups in parallel (20 to 50 kOhm each inside an
  ATmega328P or ATmega4809) would hold an open line HIGH against the pull-downs.
- Anything else that stops the system, such as a controller, pulls the line
  LOW, as the contracts' `controller-compatibility.md` describes. It does so
  through an open-drain transistor, as Ctrl_ESPT's BSS138 does, and never drives
  the line HIGH: a pin driven HIGH would hold an open chain at run. The line is
  at 5 V, so a 3.3 V pin, such as a Raspberry Pi's, never connects to it directly.

**Not yet met.** What each board has on the line, from the board files in each
repo's `hardware/` (Ctrl_ESPT 2026-10-25, Loaf_x004 and the Slices on main
2026-12-24):

| Board | E-stop line |
| --- | --- |
| Loaf_x004 | `E_STOP_5V` passes bus pin 6 between the chain connectors (J2, J7) and the four Slice sockets, with no pull resistor |
| Ctrl_ESPT | `E_STOP_5V` has a 10 kOhm pull-up to +5V (R4), and a BSS138 level shifter (Q1) lets the ThingPlus pull it LOW |

Every Slice pulls the line down. With pin 6 open and the MCU's internal pull-up
off, the MCU pin reads LOW, which is stop, on all 40. No Slice inverts the line:
HIGH is run and LOW is stop at the MCU pin.

| Slices | From pin 6 to the MCU | Internal pull-up on the MCU pin |
| --- | --- | --- |
| Slice_FPSG, Slice_TEMP_NUCL_L4L, Slice_TEMP_NUCL_S4L (PA12), Slice_TEMP_PICO_L4L, Slice_TEMP_PICO_S2L (GPIO2) | 33 kOhm to the MCU pin, with 68 kOhm to ground there | lifts an open line above a valid LOW |
| Slice_SOLR | the same as the row after next, and a second 1 kOhm from the line to the gate of Q103 (the charger's enable), with another 100 kOhm to ground there | does not reach the line; D2 still reads LOW |
| Slice_SERV | the same as the next row, but 47 kOhm more in front of the buffer and a TLV803S that holds the buffer's input low while +5V is under 2.93 V; after +5V returns, the stop holds for another 0.12 to 0.28 s | does not reach the line; D2 still reads LOW |
| Slice_ACAR_L2L, Slice_ACAR_S2L, Slice_AOEM, Slice_AQDO, Slice_AQEC, Slice_AQOR, Slice_AQPH, Slice_BUCK, Slice_DCMT, Slice_GDHB, Slice_HEAT, Slice_IAQM, Slice_IOAC, Slice_IOCT, Slice_LEPD, Slice_LOAD, Slice_LVAI, Slice_PRTO_CONN_S2L, Slice_PRTO_SMT_S2L, Slice_PRTO_THTA_S2L, Slice_PRTO_THT_S2L, Slice_RLAY, Slice_RLHT, Slice_RTDM, Slice_STEP, Slice_TEMP_NANO_S2L, Slice_THMX, Slice_THRM_31855, Slice_THRM_31856, Slice_USBP, Slice_VCAC, Slice_VCDC | 1 kOhm to a 74LVC1G17 buffer, with 100 kOhm to ground at its input; the buffer drives D2 through 1 kOhm | does not reach the line; D2 still reads LOW |
| Slice_STPC | the same, with the buffer on +3V3 driving GPIO1 through 1 kOhm | does not reach the line; GPIO1 still reads LOW |

Behind a buffer, the internal pull-up of 20 to 50 kOhm works against 1 kOhm to a
driven LOW, and leaves D2 at 0.3 V or less. The five 3.3 V Slices have no buffer.
A pin driven HIGH there lifts an open line to about 2.5 V with two Slices on it,
and to 1.7 V with four (calculated), so another Slice may not see that stop.

Slice_SOLR loads the line twice, with two 100 kOhm. In a stack of sixteen Slices
that takes the run level from 4.32 to 4.28 V (calculated). Q103 hangs on the line
itself, not on the buffer: a stop switches the charger off also when the Slice has
no 5 V or no Nano.

On twelve Slices the buffer also gates the outputs in hardware: Slice_BUCK, Slice_DCMT,
Slice_GDHB, Slice_HEAT, Slice_IOAC, Slice_IOCT, Slice_RLAY, Slice_RLHT, Slice_SERV,
Slice_STEP, Slice_STPC and Slice_USBP. These have a BENCH solder jumper, open by default.
Closed, it adds a 10 kOhm pull-up to +5V on the line side of the buffer, which holds an
open line at run, so it is for the bench only.

So in a stack of these Slices on Loaf_x004 an open line reads stop, unless
something pulls the line up
([#20](https://github.com/feastorg/bread-infra/issues/20)): Ctrl_ESPT's
10 kOhm, a closed BENCH jumper, a 3.3 V Slice or an
[older board](#older-boards-without-a-buffer) whose firmware enables the internal
pull-up or drives the pin, or a G2 Slice_DCMT or Slice_RLHT (below).

`bread-slice-core` 0.2.0 reads the line without the pull-up
(`EStop::Input::NoPullUp`,
[feastorg/bread-slice-core#3](https://github.com/feastorg/bread-slice-core/issues/3)).
Slice_BUCK, Slice_LEPD, Slice_LVAI, Slice_RLAY, Slice_SERV, Slice_STEP,
Slice_THRM_31855, Slice_THRM_31856 and Slice_VCDC use it, and Slice_HEAT's own
code reads D2 with no pull-up; all ten take LOW as stop. Slice_DCMT and Slice_RLHT still use the default, which takes LOW as stop
and enables the pull-up. No other Slice's firmware reads the line yet.

**By generation.** The rule is for G3: every G3 Slice carries the pull-down, and
its firmware reads the line without a pull-up (`EStop::Input::NoPullUp`). No G3
board has been ordered, so each is designed to the rule before it is.

G2 boards in service (Slice_DCMT, Slice_RLHT) have no pull-down. They keep the
firmware pull-up, which stops an open line floating, and they stop when the line
is pulled LOW, as their bench records test. A stack that mixes G2 and G3 Slices
has no open-line stop: the G2 pull-up holds an open chain at run. Such a stack
stops by pulling the line LOW, or by cutting the Loaf's power.

### Older boards without a buffer

Every Nano Slice has the buffer on main since 2026-12-24. A board made from older
files may not have one, whichever Slice it is: D2 is then on the bus line through
1 kOhm or directly.

**To tell,** take the Slice off the Loaf, with no USB, and with the BENCH jumper open,
if it has one. Measure from pin 6 of the bus socket to the Nano's D2. The Nano can
stay in:

- about 1 kOhm or less, down to 0 Ohm: no buffer;
- over 100 kOhm: there is a buffer, a 5-pin 74LVC1G17 between two 1 kOhm resistors.

On a board without a buffer:

- A sketch that drives D2 HIGH holds an open line at about 4.85 V with four Slices
  (calculated). **The whole stack stays at run.**
- The internal pull-up holds an open D2 at 3.3 to 4.2 V when no other Slice shares
  the line. That is above the ATmega328P's input-high threshold of 0.6 × 5 V = 3.0 V,
  so the Slice reads run. With four Slices the line sits at 1.7 to 2.8 V, between the
  thresholds of 1.5 V and 3.0 V, and the stop is not assured.
- A Slice that loses its 5 V pulls the line down
  ([One dead Slice stops the bus](stacking.md#one-dead-slice-stops-the-bus)).

## Boot

- Outputs are driven to their safe state before the main loop starts.
- The hardware watchdog (WDT) is enabled after the boot wait.

Through reset and the bootloader, before firmware runs, every pin is a
high-impedance input, except a Nano's D13, D0 and D1 (below). So every output
that can actuate a load has a defined safe level from reset without firmware:
an external resistor to the level that leaves the load off, or a load that is
off when its pin is high-impedance.

**D13, D0 and D1 on a Nano.** The Arduino boot loaders for the ATmega328P Nano
drive the pin of the on-board LED, D13, and use D0 and D1 as the serial port, so
D1 is an output
([ArduinoCore-avr](https://github.com/arduino/ArduinoCore-avr/tree/master/bootloaders)):

| Boot loader (Arduino IDE name) | Runs | D13 |
| --- | --- | --- |
| optiboot (ATmega328P) | after an external reset: the reset button, or a PC opening the USB serial port | an output with three HIGH pulses of about 60 ms, then LOW; an input again when the firmware starts |
| ATmegaBOOT (ATmega328P (Old Bootloader)) | after every reset, power-on included | an output with one HIGH pulse of 100 ms, then LOW; still an output when the firmware starts |

A pull resistor cannot hold a pin that is driven. So a load switched from D13
switches at such a reset, whatever resistor is fitted. Where another output
drives D13 as an input to the Nano, the two outputs fight until the boot loader
is done, and a series resistor limits the current: Slice_USBP (R50) and Slice_DCMT (R27)
have 430 Ohm, at most 12 mA from 5 V.

Slice_RLHT meets the safe-level rule. On its current board 100 kOhm holds HTR_EN low,
which opens both relays and takes the supply from the triac's gate drive. On its older
boards each relay output drives an optocoupler LED (TCMT1100) through 180 Ohm, and an
undriven pin lights nothing. Slice_DCMT's
current board meets it too: 10 kOhm to +5V holds each BRAKE line high, and an inverter turns
that into a low INH on both half-bridges of the channel, which is off. Each PWM
line has 100 kOhm to ground. Its G2 boards do not: the PWM, DIRECTION and BRAKE
inputs of their LMD18200 drivers connect only to Nano pins
([feastorg/Slice_DCMT#66](https://github.com/feastorg/Slice_DCMT/issues/66)).

## Command Watchdog

The timer and trip latch behave the same in every Slice: a trip latches until
cleared, and clearing resumes nothing. What refreshes the watchdog is defined
in the contracts (`bread_watchdog.h`). The trip action is per family.

## Serial Console

- Numeric arguments are parsed strictly. The whole token must parse, values
  must be finite and in range, and anything else is refused with no change.
- A serial command never bypasses a check that the CRUMBS path applies.
- Each main-loop pass handles at most one serial line. A line ends with LF or CR LF.
- A command takes exactly the numbers it uses. With more or fewer it is refused: two
  lines whose line end was lost, such as `1,1` and `1,15`, are then no command.
- **Nothing sent before a hold ended acts after it, except an `OFF` (next rule).** A
  hold is a stop, a latched fault or a watchdog trip. A command sent without its line end stays in the
  buffer through a hold, and the next line end then runs it: relays closed and
  motors turned that way in simulation. So when a hold ends, every byte received
  before that moment is stale, whether the firmware has read it or it still waits
  in the receive buffer. A line with a stale byte is refused, with an answer that
  says to send it again. Clearing the line in hand at the stop is not enough.
- **An `OFF` always counts.** An `OFF` is a complete, valid command that can only take
  outputs to the state an e-stop gives them, such as `OFF`, `OFF 3` or `SET 2 OFF`.
  It is the one exception to the rule above: it is obeyed even when it is stale, and
  even when a newer command came over the other link, because refusing it leaves the
  outputs driven. It clears no stop, fault or latch, and starts nothing. A setpoint,
  speed, ramp, brake or direction is not an `OFF`, not even at zero: a Slice that has
  only those needs an `OFF` command.

  It counts at the end of any line, whatever stands before it: half a line that was
  cut, a line that is too long, or one with a zero byte. With anything but spaces
  behind it, it is no `OFF`. After a full receive buffer other input stays dropped,
  but an `OFF` at the end of a line still counts if anything but serial can turn an
  output on in that time, such as I2C. If only serial can, the outputs are already
  off, and the `OFF` may be dropped too.

  An `OFF` that covers one output must not hide another one on the same line behind a
  normal reply. When two are joined, as in `OFF 1OFF 2`, or have a damaged line end
  between them, turn off every output they name, or all of them.
- **A line that stops for 5 s before its end is dropped,** and the Slice says so. An
  `OFF` that waits like that is obeyed. Do both when the 5 s are over, not at the next
  byte. Take one `Serial.available()` for this check and read only that many bytes: a
  byte that arrives between two calls gets past it and completes the old line. If
  the rest of a dropped line can look like a command, as of `0,1,15` the `1,15`, refuse
  everything up to the next line end but an `OFF`.
- During a hold, a command that clears it, a setting or a query is taken only if
  all of its bytes came after the hold began. The clear itself is not stale.
- Once the receive buffer has been full, bytes are lost, and what is left can join
  up into a command that was never sent. The outputs, if the Slice has any, go to
  their safe state, and input, except such an `OFF`, is dropped until the line has
  been idle for 100 ms. If the buffer fills up again in that time, the outputs go to
  their safe state again.
- A stop, a fault or a clear leaves no target behind: outputs wait for a new
  command. With two command links, the command received last counts, whichever
  link it came over, except an `OFF`, which always counts.

Strict parsing and one line per pass are true in both Slices
(Slice_DCMT#60 and #49, Slice_RLHT#51 and #39). The second rule is not yet:
some commands are still implemented separately for serial and CRUMBS
([feastorg/.github#3](https://github.com/feastorg/.github/issues/3)).

**Not yet met by every Slice.** Who follows the rules on holds, `OFF`, cut lines and a
full receive buffer, on main at 2026-12-24: Slice_BUCK, Slice_HEAT, Slice_LEPD,
Slice_RLAY, Slice_SERV and Slice_STEP, with one gap: Slice_LEPD, Slice_RLAY, Slice_SERV
and Slice_STEP take a setting or a query that was begun before a stop and ends during
it. It moves nothing.

- Slice_STEP: a stop is `OFF`, or a number other than 0 to 3, also with more numbers
  behind it: `9,1,15` stops. Only `OFF` counts behind other text, up to the next line end
  after a cut, or during a `3` move.
- Two `OFF`s on one line, also with a damaged line end between them, as in
  `OFF 1;OFF 2`: Slice_HEAT turns both heaters off, Slice_SERV stops all servos and
  Slice_RLAY opens each relay they name. On Slice_BUCK, Slice_LEPD and Slice_STEP an
  `OFF` always means all.
- An `OFF` with a command behind it on the same line, such as `OFF 1;1,60,0`, is
  refused with an error, on Slice_BUCK with the help text. Send it again.
- Slice_BUCK also takes CR alone as a line end. On the others no line ends with it.

**Slice_RLHT** follows them but for `OFF`, a command it does not have. It takes
`R1TEMP=0`, `R2TEMP=0`, `R1TIME=0`, `R2TIME=0` and `MODE=CLOSED_LOOP` at the end of a
cut or too long line. `MODE=CLOSED_LOOP` turns the heaters off only from open loop. On
main at 2026-12-24 (caf69c3):

- Such a line is refused when it is stale or has a zero byte behind the command, and
  dropped when it stops for 5 s before its end or comes after a full receive buffer.
  Send it again.
- Of two on one line only the last counts.
- If the buffer fills up again while input is dropped, the heaters do not go off again.
- The 5 s check has a gap until
  [feastorg/Slice_RLHT#137](https://github.com/feastorg/Slice_RLHT/pull/137): it runs
  only when the next byte comes, and a byte that arrives between its two
  `Serial.available()` calls still completes the old line.

**Slice_DCMT follows none of them** (main at 2026-12-24, 358f306):

- It has no `OFF`. `BRAKE1=1` and `BRAKE2=1` come nearest, for one motor each, and are
  refused behind half a cut line.
- It runs a line that was begun before a hold ended. During the hold itself it refuses
  what could move a motor.
- It does not notice a full receive buffer: what is left can join up into a command.
- Half a line waits for its end for ever.
- Of a line over 63 characters it runs the first 63, and of a line with a zero byte the
  part before it, without saying so.

Three sketches take serial lines but switch no output: Slice_LVAI, Slice_THRM_31855 and
Slice_VCDC. None of the three refuses a half-sent line or drops one that stops, and only
Slice_VCDC drops input after a full buffer.
