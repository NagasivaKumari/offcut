# Physical test log: Pen and brush cross divider

**Status: NOT BUILT.** Nothing in this file has been measured. Fill it in as you build. Do not edit the
cutting sheet by hand. If something has to change, change the inputs, regenerate with
`python prototype/pen-brush-divider/generate_sheet.py`, and record what changed and why under "Corrections".

Linked artifacts: `proposal.json`, `inventory.json`, `cutting-sheet.svg`, `generation-record.json` (design
`imported:94845234a86d0239`, stage "Layout verified").

What this test can show: that one two-strip cross divider cut from a layout Offcut generated fits together, and by how
much. What it cannot show: strength, stability, durability, or anything about other designs or materials.

## 1. Who, when, with what

| Item | Value |
|---|---|
| Builder | |
| Date | |
| Cutting tool (knife, laser, other) | |
| Blade or kerf notes | |
| Board (source, type) | |
| Flute direction relative to the long edge of the strips | |

## 2. Material measurements (before cutting)

Measure thickness at five points with calipers. If you only have a ruler, say so and give the resolution.

| Point | Thickness (mm) |
|---|---|
| 1 | |
| 2 | |
| 3 | |
| 4 | |
| 5 | |
| **Mean / min / max** | |
| Instrument and resolution | |

The sample proposal is built for 4.0 mm board and the engine accepts 3.7 to 4.2 mm. Outside that range, stop:
the design does not apply to your board. Regenerate with your measured thickness to see the engine's verdict.

| Piece size you used (mm) | |
|---|---|

## 3. Printing

| Check | Result |
|---|---|
| Printed at 100% / Actual size, "Fit to page" off | |
| **Printed calibration line, measured with a ruler (nominal 50 mm)** | |
| Printed strip length, measured (nominal 120 mm) | |
| Printed strip height, measured (nominal 50 mm) | |
| Printed slot width, measured (nominal 4.2 mm) | |

Stop if the calibration line is more than 0.5 mm from 50 mm. Fix the print scale first and record it.

## 4. Cutting

| Check | PANEL_A | PANEL_B |
|---|---|---|
| Cut length (nominal 120 mm) | | |
| Cut height (nominal 50 mm) | | |
| **Slot width as cut (nominal 4.2 mm)** | | |
| Slot depth as cut (nominal 25 mm) | | |
| Slot centred (distance from each end, nominal 60 mm) | | |
| Edge quality (tear-out, crushed corners) | | |
| Time to cut | | |

## 5. Fit

| Observation | Result |
|---|---|
| Does the strip enter the slot by hand? (loose, snug, forced, will not enter) | |
| **Gap between the board and each slot wall, measured** | |
| Are the top edges flush when joined? (difference in mm) | |
| Is the joint stable without glue? Does it rack or fall apart when lifted? | |
| Does it stand and hold the pens or brushes you intended? (describe, with photos) | |

## 6. Failures

List every failure, however small. A failure here is useful evidence. Do not omit them.

| # | What went wrong | Probable cause | Photo |
|---|---|---|---|
| | | | |

## 7. Corrections

Each correction must name what you changed and why, and must be a change to an input of the generator
(material thickness, piece size), a print setting, or a cutting technique. Never a hand edit of the SVG.

| # | Change | Reason | Result |
|---|---|---|---|
| | | | |

If the measured slot gap shows that the assumed 0.2 mm clearance is wrong for your board, record the measured
clearance here. It would replace the assumption for that material in a later version. It does not change what
is claimed about any other material.

## 8. Verdict

One paragraph, written after the build, saying what happened. State only what was measured.

## 9. Photographs

List file names. Include: the printed sheet with a ruler on the calibration line, the cut parts, the slot
measured, the joint, the finished object.
