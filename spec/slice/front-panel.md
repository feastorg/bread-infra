# Slice front panel

Field wiring leaves a Slice at its front edge, the edge opposite the bus. The
printed case closes that edge with a panel that slides off by hand, so the
terminals can be reached while the Slice stays on the Loaf. This page says
where the panel is and what a board designer keeps clear of it.

![Front end of a Slice in its case. Plan view: the opening is the last 11.1 mm before the front edge, between two corner towers that take the last 9.8 mm at each side. A terminal block sits in the opening with its wires going straight out; a jack further back keeps its plug inside and its cable leaves through a notch in the panel. Section: the panel's face hangs from the roof to 7.3 mm above the board, and wires leave through the slot below it.](figures/front-panel.svg)

## Where it is

Millimetres, in the [board frame](formats.md#frame): x from the bus edge, so
the front edge is at W (70 on S, 100 on L), and y from the bottom edge, up to
H. Heights are above the top copper. The distances are the same on S and L.

| | x | y | Height |
| --- | --- | --- | --- |
| Opening, under the removable panel | W − 11.1 to W | 9.8 to H − 9.8 | up to 21.6 |
| Corner towers | W − 11.1 to W | the first and last 9.8 | from the board to the roof |
| Panel face | W + 0.3 to W + 2.3 | the full width | from 7.3 up |
| Pull ridge | to W + 3.8 | between the towers | at the top of the face |
| Wire slot, under the face | W + 0.3 to W + 2.3 | between the towers | below 7.3 |

## Rules

- **Field connectors go along the front edge, in the opening.**
- **Connectors stay inside, with their plugs in.** Nothing rigid reaches past
  W + 0.3, the back of the panel face. Only wires and cables leave the case.
- **Put screws and levers in the opening**, so they can be reached with the
  panel off.
- **Wires leave through the slot.** A wire or cable that is below 7.3 where it
  reaches the panel needs nothing more.
- **A higher cable needs a notch in the panel**, open down into the slot. Make
  it 0.5 wider than the cable on each side, where the cable crosses the face.

Each Slice's panel is printed for it, so notches cost nothing extra. The board
file says where they go; nothing is added to `slice.yaml`:

- **A cable from a plug inside the case** is marked on the board with a
  cable-exit footprint at the front edge: no pads and not in the BOM, its
  courtyard the cable's width and height where it crosses the face.
- **A part that crosses W + 0.3** is a format-check finding. A Slice that keeps
  one declares it in `hardware.exceptions`, and the notch follows the part's
  courtyard.

The case library cuts the notch for an excepted part
([bread-mechanical#26](https://github.com/feastorg/bread-mechanical/issues/26)):
over the part's courtyard, 0.5 wider on each side, from the slot up to 0.5
above the part's height. The height must come from the part's 3D model;
`hardware.heights` can raise it, for a mated plug larger than the jack, but
cannot set it alone. Without a model height the notch runs the full height.
A cable-exit footprint has no model, so `hardware.heights` alone sets the top of
its notch, as on Slice_ACAR_S2L, Slice_ACAR_L2L and Slice_STPC
([bread-mechanical#27](https://github.com/feastorg/bread-mechanical/issues/27)).

[Slice_ACAR_S2L](https://github.com/feastorg/Slice_ACAR_S2L) is the worked
example. Its probe jack is turned toward the front and down, the mated plug
stays inside the case, and the cable leaves through a notch.

## Exceptions

A connector that people plug into from outside cannot keep its plug inside.
These nine Slices do not meet the rule today:

| Slice | What passes the panel |
| --- | --- |
| Slice_AQDO, Slice_AQEC, Slice_AQOR, Slice_AQPH | a BNC jack, 21 past the edge |
| Slice_FPSG | eight M8 connectors, 10 past the edge |
| Slice_AOEM | eight SMA jacks, 9 past the edge |
| Slice_IAQM | four gas sensors, 3 past the edge |
| Slice_USBP | the plugs of four USB-A sockets, and of a USB-C socket if its hub option is fitted |
| Slice_VCAC | the plug of a 3.5 mm audio jack |

Two Slices do not fit under the lid: J2 of Slice_GDHB and Slice_VCDC, a WAGO
2606-1104, stands 24.0 above the board (WAGO's 3D model) and the case leaves
21.57. Their READMEs say to leave the lid off.

The plugs of Slice_LEPD's PicoBlade headers have not been checked. The
[format check](formats.md#what-the-check-looks-at) finds a part that crosses
W + 0.3 (`zones.front_edge:<ref>`). It cannot see a plug, so it does not
find Slice_VCAC's. Each exception is declared in the
Slice's `slice.yaml` (`hardware.exceptions`).

The prototype Slices break the first rule by design. Their headers and
terminals are bench connectors: they sit back from the front edge, inside the
case, with no access through the panel, and the case is opened to reach them.
None comes near the panel, so the panel needs no notch for them. Distances are
from each part's courtyard on the S board (W = 70):

| Slice | Bench connectors | Height above board (mm) | Past W + 0.3 (mm) |
| --- | --- | --- | --- |
| Slice_PRTO_THTA_S2L | J1–J11, 1×2 to 1×8 pin headers | 8.5 | none, 16.8 short |
| Slice_PRTO_CONN_S2L | J3–J9, 2-way screw terminals along the top edge | 10.3 at most | none, 12.1 short |
| Slice_PRTO_CONN_S2L | J18–J20, 2×10 pin headers | 8.5 | none, 39.3 short |
| Slice_PRTO_SMT_S2L | J2–J6, 2×2 to 2×10 pin headers | 8.5 | none, 21.2 short |
| Slice_PRTO_THT_S2L | J2–J8, 1×2 to 1×6 pin headers | 8.5 | none, 24.8 short |

This one rule covers them, and the boards declare no exception in
`slice.yaml`. The
format check lists all of these connectors as `zones.front_io` advisories.

## Status

The numbers come from [`formats.yaml`](formats.yaml) and from the case model
in bread-mechanical (`src/bread_case/case.py`), which stay the source. The prototype Slices' heights come from the stock
KiCad 3D models of their pin headers, and that of CONN's TE 282834-2 terminal
blocks from TE drawing C-282834 rev D (10.0 ± 0.3).
The opening has not been measured on a printed case.
There is no printed L case yet
([bread-mechanical#17](https://github.com/feastorg/bread-mechanical/issues/17)).
