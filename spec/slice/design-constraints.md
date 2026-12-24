# Design Constraints

## General PCB Constraints

| **Parameter**                      | **Constraint**                      |
| ---------------------------------- | ----------------------------------- |
| PCB Dimensions                     | 100 mm x 70 mm                      |
| Mounting Hole Size                 | Ø5 mm, 5 mm inset at each corner    |
| Minimum Trace Size                 | 0.5 mm                              |
| Minimum Feature Spacing            | 0.2 mm                              |
| Pad Copper Width                   | Greater than 0.5 mm                 |
| Recommended Component Package Size | 1206 or greater \*                  |

\* see table at end for info on package sizes

\*\* see [design-constraints-legacy](./design-constraints-legacy.md) for original constraints for 2-layer boards, kept for reference and legacy purposes.

## Component Placement and Sizing Constraints

| **Parameter**                | **Constraint**                                                                                                         |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| Standard Component Placement | Components should have clearance for easy soldering and heat dissipation                                               |
| Through-hole Components      | Should remain on the top layer                                                                                         |
| Surface-mount Components     | On the top layer. Boards on core v1 still have the buck converter on the bottom; it moves to the top in r2             |
| Component Sizing Constraints | Components should be grouped by sub-circuit, with large components on the top layer and clearance for heat dissipation |
| Standard Components          | Arduino Nano, interface connector, power filtering capacitors                                                          |
| Hand-soldered Pads           | Keep JLC-placed parts 0.7 mm or more away, see [below](#parts-beside-hand-soldered-pads)                               |

### Parts beside hand-soldered pads

Keep the body of a part JLC places 0.7 mm or more from every pad of a part whose
`LCSC` field is `hand`, on the side where that pad is soldered:

- For a through-hole part that is the side opposite its body: the back for the Nano,
  terminals and pots.
- For a surface-mount part it is its own side.

Where the circuit needs a part closer, such as a capacitor at a pin, solder the hand
part with a fine tip and check that spot.

This is a recommendation. `validate_board.py` does not check it.

**Not yet met,** on main at 2026-12-24. Distances are from the body outline on the Fab
layer to the edge of the pad. Slice_LVAI and Slice_THRM_31856 have more such spots; the
table gives the closest.

| Board            | Part and pad           | Distance |
| ---------------- | ---------------------- | -------- |
| Slice_IOCT       | D17 to JP1.3           | 0.24 mm  |
| Slice_LVAI       | C10 to RV6.3           | 0.27 mm  |
| Slice_DCMT       | D20 to C5.1            | 0.30 mm  |
|                  | D21 to C10.1           | 0.30 mm  |
| Slice_THRM_31856 | R1 to J4.1             | 0.32 mm  |
| Slice_RLHT       | C5 to J2.1             | 0.44 mm  |
|                  | C9 to J3.1             | 0.44 mm  |
| Slice_THRM_31855 | U7 to A1.22 and A1.23  | 0.52 mm  |
|                  | R7 to A1.20            | 0.62 mm  |
|                  | C8 to J6.1 and J6.2    | 0.65 mm  |
| Slice_SOLR       | Q201 to R206.2 (front) | 0.56 mm  |
| Slice_STEP       | R17 to A4.14           | 0.63 mm  |

## Routing and Layer Constraints

| **Parameter**                     | **Constraint**                                                                                                    |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| Routing for Single-layer Boards   | All routing on the bottom layer                                                                                   |
| Vias for Two-layer Boards         | Aim to keep traces on bottom later; use large enough vias (1 mm) with pads to allow for wire bridges if necessary |
| Vias beside Pasted Pads           | The ring stays 0.15 mm or more from a pad that takes paste. Check again when a part changes side: KiCad's DRC does not flag it, the [pre-fab check](../../docs/jlc-ordering.md#order-form-settings) does |
| Copper Ring of Plated Part Holes  | At least 0.25 mm on 2 layers, 0.20 mm on more, and 0.254 mm on a 2 oz board. JLC's minimum on 1 oz is 0.18 mm on 2 layers and 0.15 mm on more; for 2 oz it gives one figure ([capabilities](https://jlcpcb.com/capabilities/pcb-capabilities), "PTH annular ring", read 2026-12-24). The [pre-fab check](../../docs/jlc-ordering.md#copper-ring-of-a-parts-hole) fails below the minimum |
| Holes for Pins                    | 0.08 mm or more over the pin's diagonal at its largest: JLC's finished hole is +0.13/-0.08 mm (the same page). A slot's round ends take some of its length. Pin sizes are in [`data/pin-sizes.csv`](../../data/pin-sizes.csv), and the [pre-fab check](../../docs/jlc-ordering.md#pins-and-their-holes) compares them |
| Power Planes for Two-layer Boards | Ground plane on top, dominant supply voltage on the bottom layer                                                  |
| Plane Usage                       | Minimize use of planes due to redundant milling issues with CAM software                                          |

## Labeling and Configuration Constraints

| **Parameter**            | **Constraint**                                                                                              |
| ------------------------ | ----------------------------------------------------------------------------------------------------------- |
| Jumper Configuration     | Clearly labeled, with a recommended configuration table                                                     |
| Labeling Requirements    | All device designators should be in the same orientation, clear labeling for all connectors and test points |
| Loaf Interface Connector | Standard 10-pin female header on the left side of the PCB, placed as in [Slice board formats](formats.md)   |
| External Connector Pitch | 2.54 mm (0.1")                                                                                              |

## Manufacturing and Compatibility Constraints

| **Parameter**                        | **Constraint**                                                                         |
| ------------------------------------ | -------------------------------------------------------------------------------------- |
| Digital Manufacturing Compatibility  | Boards should be manufacturable on commonly available circuit milling machines         |
| Mechanical Definition - Slice Casing | 3D printed, solid infill, layer height under 0.5 mm                                    |
| Emergency Stop Interlock Chain       | Must be wired such that "open state" indicates the device should be in an E-Stop State |
| Component Selection                  | Prefer through-hole, socket-able chips for easy soldering and replacement              |

## Choosing Parts

Choose parts that are common and will stay available, so a board can still be built and repaired years from now. This applies to every BREAD and FEAST design.

- The maker lists the part as active. Avoid parts marked "not for new designs", last-time-buy or obsolete.
- More than one large distributor stocks it.
- Other boards or modules already use it, or another part fits the same footprint.

Weigh this by what the part does in the design. A resistor is easy to replace. A part that sets what the board does, its footprint or its firmware deserves more care.

Sort each part into a tier by how hard it would be to replace:

| Tier | Meaning | Examples | Rule |
| ---- | ------- | -------- | ---- |
| 1. Jellybean | Several makers sell the same part in the same footprint | 2N7002, 1N4148, 0805 resistors and capacitors | Use by default |
| 2. Common | One maker, but active and widely stocked, with a close substitute | IFX007T half-bridge (BTN8982TA fits the same footprint) | Check its status and stock, and name the substitute in the README |
| 3. Specialty | One maker, and nothing fits in its place | MAX31855K thermocouple converter | Use it only when no lower tier does the job, and say why in the README |

The more a board depends on a part, the harder to try for a lower tier.

Sometimes a specialty part is unavoidable. Use it, and say in the board's README why, and what could replace it.

## Component Footprint Sizes

The numbers in the **Imperial** and **Metric** columns refer to the dimensions of the component package in thousandths of an inch (Imperial) and tenths of a millimeter (Metric), respectively. For example: **0402 (Imperial) / 1005 (Metric):** This package size is 0.04 inches (1.0 mm) long and 0.02 inches (0.5 mm) wide. This should give a sense of physical size when assigning footprints to a schematic.

| **Footprint (Imperial)** | **Footprint (Metric)** | **Acceptable for BREADS** | **Comment**                                                                            |
| ------------------------ | ---------------------- | ------------------------- | -------------------------------------------------------------------------------------- |
| 0402                     | 1005                   | No                        | Very small; difficult to solder manually; not recommended for DIY projects.            |
| 0603                     | 1608                   | Sometimes                 | Small; acceptable for some advanced DIY but not ideal for ease of assembly.            |
| 0805                     | 2012                   | Yes                       | Preferred minimum size for BREADS; better than 0603 but still small for DIY soldering. |
| 1206                     | 3216                   | Yes                       | Very easy to handle and solder manually.                                               |
| 1210                     | 3225                   | Yes                       | Slightly larger than 1206; still easy to solder, provides better thermal dissipation.  |
| 1812                     | 4532                   | Yes                       | Larger footprint; good for power components or higher current requirements.            |
| 2220                     | 5650                   | Yes                       | Very large; suitable for high power, larger components.                                |

## Fabrication Baseline

Every BREAD and FEAST board is made the same way, prototype or production, whatever its layer count:

| **Parameter**      | **Value**                  | **In the KiCad stackup**                     |
| ------------------ | -------------------------- | -------------------------------------------- |
| Solder mask        | Green, both sides          | `F.Mask` and `B.Mask` color `Green`          |
| Silkscreen         | White, both sides          | `F.SilkS` and `B.SilkS` color `White`        |
| Surface finish     | Lead-free HASL             | Copper finish `HAL lead-free`                |
| Board thickness    | 1.6 mm                     | Board thickness 1.6 mm, and layers adding up to it |
| Outer copper       | 1 oz                       | `F.Cu` and `B.Cu` 0.035 mm                   |

The board file is where these values live. The order form is filled from them, and `validate_board.py` warns when a board differs.

Color carries no meaning. The silkscreen title gives the board, generation and revision, and the source stamp gives the commit it was made from. A color for prototypes and another for production would also change the board file between the board that was tested and the board that is released.

Green is the color that fits every board. JLC's one-sided Economic assembly, the cheapest way to have a board assembled, lists it for every board thickness it takes and from 2 boards up. Other colors are missing for some boards, need 5 or more, or come only with leaded HASL ([assembly capabilities](https://jlcpcb.com/capabilities/pcb-assembly-capabilities), read 2026-12-12). At 1 oz, green also keeps a solder mask bridge between pads 0.10 mm apart, where black and white need 0.13 mm ([PCB capabilities](https://jlcpcb.com/capabilities/pcb-capabilities)).

A board that needs something else says why in its `slice.yaml`, for example a white mask on an LED board that has to reflect light, or ENIG on a board of 6 or more layers, which JLC does not make with HASL. See [Ordering from JLC](../../docs/jlc-ordering.md#fabrication-baseline).
