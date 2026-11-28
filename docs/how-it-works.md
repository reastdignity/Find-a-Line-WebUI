# How Find-a-Line finds lines

## Maximum Elevation Formula
Due to deflection, the further an athlete travels from the nearest anchor the lower elevation required. The maximum safe elevation for a hypothetical 0 metre highline is 6 metres lower than the anchors- this is to account for a leash fall. From there we require 15cm more clearance for every metre longer the line is. This slope was calculated based on 155kg athlete walking a median stretch webbing tensioned at 2kN.

The formula for safe elevation at any given point on a highline can be described as

<img width="387" height="25" alt="e\index{c}⩽ min{e\index{a1},e\index{a2}}-0.15(min{d\index{a1},d\index{a2}})-6" src="https://github.com/user-attachments/assets/934ce642-292b-414e-8606-2816852c1835" />

- a<sub>1</sub> = anchor 1
- a<sub>2</sub> = anchor 2
- c = current point
- d = distance from the current point to an anchor (metres)
- e = elevation (metres)

This can also be visualised as a slope below the line that is always exactly 6 metres below the line at maximum deflection.
<img width="1361" height="224" alt="visualisation" src="https://github.com/user-attachments/assets/5147f16f-768c-4a63-89b6-105c0c6ea8bd" />

## Sag Estimator
Instead of the formula above, lines can be checked against a physical estimate of the webbing (`--model sag`). Inspired by the [Highline Sag Calculator](https://sagcalc.krw.sk), the webbing is modelled as an elastic catenary:
- the webbing has its own weight (`--webbing-weight`, g/m) and stretches under load (`--stretch`, % at 10 kN);
- its unstretched length follows from the pretension (`--pretension`, kN) for the given span and height difference of the anchors;
- the athlete (`--athlete-mass`, kg) is a point load. For every position of the athlete along the line the webbing shape is solved, which gives the *sag envelope*: how low the webbing is under the athlete at each point;
- below the envelope a *fall zone* (`--fall-zone`, m) must stay free of terrain (and of trees/buildings with NMPT).

Anchors are taken at ground level, as with the formula. With the default values (2.5 kN, 5% @ 10 kN, 70 g/m, 80 kg, 6 m) the estimator is less strict than the formula for most lengths, so it finds more lines (two to three times as many in the Polish valleys of the regression tests R2–R5; with a fall zone of 3 m, the default until 2026-11-14, 27 to 36 times as many); tune the values to your setup. The interactive map always shows the estimator in the line profile, whichever model was used for the search.

## Algorithm Breakdown
- Elevation data for a circle around the given point is downloaded in tiles from the data source (see *Data sources*) and resampled to the working resolution (`--resolution`). Tiles are cached, so a second run over the same area does not download anything.
- Slope is computed from the terrain model (or read from your own slope raster, `--slope-file`). Pixels steeper than `--slope-threshold` degrees become promising anchors.
- A line between two anchors is "drawn" with a DDA (Digital Differential Analyzer) algorithm, which gives every raster pixel between them. For each pixel the maximum acceptable elevation is calculated using our formula (or the sag estimator), and the pixel's actual elevation is subtracted from it to get the clearance. A **positive** clearance means the pixel is **lower** than the required maximum; if every pixel has a positive clearance, the line is valid.
- Checking every pair of anchors this way would be slow (a 1 km circle at 1 m has around 100 million pairs), but almost all of them fail within a few metres of an anchor: the terrain right next to it has to be about 6 m lower. So the search skips what cannot pass, without losing any valid line:
  - For every anchor and 64 directions, it checks how far a line could leave the anchor before the terrain is certainly too high for any partner. Anchors with no open direction are dropped (usually most of them).
  - Partners are anchors at the right distance, at most 5% of the line length or 50 m apart in height, and with both anchors open towards each other. Each pair is looked at once, and whole groups of nearby anchors that cannot hold a partner (too far away, or beyond what the anchor's open directions reach) are skipped.
  - The pixels of the remaining lines are checked from both anchors inwards, stopping at the first one that is too high. Lines of 130 to 1024 pixels test two pixels at each end and then their middle in a spread-out order, since long lines over a valley or a bay often fail in the middle.
  - This runs as compiled code (numba) on all CPU cores; the lines found are checked once more pixel by pixel to compute their clearances.
- The same check is repeated against the surface model (treetops, roofs), unless `--nmpt off`. In `mark` mode lines that fail it are kept but drawn in orange; in `reject` mode they are dropped.
  - A pixel of the surface model counts only where it stands more than 1 m above the highest terrain within 2 pixels (5 × 5). On a steep face a pixel of the surface model holds the highest point of its area (the rim, the face's upper part) while the terrain model holds the ground at the pixel's centre, and the rims of the surface model often reach a pixel or two beyond those of the terrain model: that is rock, not a tree, and without this rule nearly every line from a wall was marked. Water filled where the terrain model has no data (the foot of a sea cliff) never counts. Trees right next to higher rock count only where they stand above it, so a forest reaching the rim just below an anchor may go unmarked. FABDEM + Copernicus (30 m) are compared as they are: their difference is the trees and buildings FABDEM removed.
- The list of valid lines is then converted into GPS coordinates, printed, and displayed on a map.
