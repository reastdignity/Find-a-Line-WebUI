# How Find-a-Line finds lines

For athletes who want to know what a search computes and how far to trust it: the clearance rules, then each step of a search.

## Maximum elevation formula

Due to deflection, the further an athlete travels from the nearest anchor the lower elevation required. The maximum safe elevation for a hypothetical 0 metre highline is 6 metres lower than the anchors- this is to account for a leash fall. From there we require 15cm more clearance for every metre longer the line is. This slope was calculated based on 155kg athlete walking a median stretch webbing tensioned at 2kN.

The formula for safe elevation at any given point on a highline can be described as

<img width="387" height="25" alt="e\index{c}⩽ min{e\index{a1},e\index{a2}}-0.15(min{d\index{a1},d\index{a2}})-6" src="https://github.com/user-attachments/assets/934ce642-292b-414e-8606-2816852c1835" />

| Symbol | Meaning |
| --- | --- |
| a<sub>1</sub>, a<sub>2</sub> | Anchor 1, anchor 2 |
| c | The current point |
| d | Distance from the current point to an anchor (metres) |
| e | Elevation (metres) |

This can also be visualised as a slope below the line that is always exactly 6 metres below the line at maximum deflection.

<img width="1361" height="224" alt="visualisation" src="https://github.com/user-attachments/assets/5147f16f-768c-4a63-89b6-105c0c6ea8bd" />

Please be aware that our formula **does not** take into account the additional height required for a safe mainline failure. Because our formula always takes into account the elevation of the lowest anchor, the lines may be off-level, or required to be rigged shorter than shown on the map.

## Sag Estimator

Instead of the formula above, lines can be checked against a physical estimate of the webbing (`--model sag`). Inspired by the [Highline Sag Calculator](https://sagcalc.krw.sk), the webbing is modelled as an elastic catenary. For every position of the athlete along the line the webbing shape is solved, which gives the *sag envelope*: how low the webbing is under the athlete at each point.

| Option | In the model | Default |
| --- | --- | --- |
| `--webbing-weight` | The webbing's own weight, g/m | 70 |
| `--stretch` | How much the webbing stretches under load, % at 10 kN | 5 |
| `--pretension` | Pretension, kN. With the span and the height difference of the anchors it gives the webbing's unstretched length. | 2.5 |
| `--athlete-mass` | The athlete, a point load, kg | 80 |
| `--fall-zone` | A zone below the sag envelope that must stay free of terrain, and of trees and buildings with NMPT, m | 6 |

Anchors are taken at ground level, as with the formula, unless the line is rigged on A-frames ([below](#no-fall-zone-and-a-frames)). With the default values the estimator is less strict than the formula for most lengths, so it finds more lines: two to three times as many in the Polish valleys of the regression tests R2–R5. Tune the values to your setup.

The interactive map always shows the estimator in the line profile, whichever model was used for the search.

## No-fall zone and A-frames

Two options let the terrain come closer to the webbing, with either model: `--end-zone` near the anchors, `--anchor-lift` along the whole line. Both are off by default on the command line (0), while the app's starting rig has a no-fall zone of 5 m; either finds many more lines and takes longer.

| Option | What it does |
| --- | --- |
| `--end-zone` | A no-fall zone at both ends, 0 to 20 m. Within this distance of each anchor, and at most a quarter of the line's length, the terrain need only stay below the loaded webbing, not the leash fall or fall zone below it. With the formula, the webbing is the formula's limit plus those 6 m. |
| `--anchor-lift` | The height of an A-frame at both anchors, 0 to 3 m. The webbing starts this much above each anchor, so the limit is this much higher along the whole line. The line's heights above the terrain include it. |

## How a search runs

The search first downloads the elevation data of the search area in tiles from the data source (see [Data sources](data.md#data-sources)) and resamples it to the working resolution (`--resolution`). Tiles are cached, so a second run over the same area does not download anything. Then:

1. Anchors. Slope is computed from the terrain model, or read from your own slope raster (`--slope-file`). Pixels steeper than `--slope-threshold` degrees become possible anchors: by default 45, and 35 on 30 m data (a working grid of 30 m or coarser, whatever the source), where a pixel averages a wall with the ground beside it and few reach 45°. A threshold you give always holds.
2. Pairs. Two anchors are a possible line when they are at the right distance (`--min-length`, `--max-length`). They may differ in elevation by at most 5 % of the line's length, and never more than 50 m (`--max-anchor-diff`, `--max-anchor-diff-m`).
3. Clearance. Every pixel under the line is compared with the formula or the sag estimator ([below](#the-clearance-of-a-line)).
4. Trees and buildings. The same check is repeated against the surface model ([below](#trees-and-buildings)).
5. Spots. Lines with almost the same anchors are grouped into one spot (`--group-distance`): see [The command line](command-line.md#spots-how-lines-are-grouped).

The list of valid lines is then converted into GPS coordinates, printed, and displayed on a map.

### The clearance of a line

A line between two anchors is "drawn" with a DDA (Digital Differential Analyzer) algorithm, which gives every raster pixel between them. For each pixel the maximum acceptable elevation is calculated using our formula (or the sag estimator), and the pixel's actual elevation is subtracted from it to get the clearance.

A **positive** clearance means the pixel is **lower** than the required maximum; if every pixel has a positive clearance, the line is valid.

Checking every pair of anchors this way would be slow (a 1 km circle at 1 m has around 100 million pairs), but almost all of them fail within a few metres of an anchor: the terrain right next to it has to be about 6 m lower. So the search skips what cannot pass, without losing any valid line.

### Trees and buildings

The same check is repeated against the surface model (treetops, roofs), unless `--nmpt off`. In `mark` mode lines that fail it are kept but drawn in orange; in `reject` mode they are dropped.

| Case | What counts as an obstacle |
| --- | --- |
| A pixel of the surface model | Only where it stands more than 1 m above the highest terrain within 2 pixels (5 × 5) |
| Water filled where the terrain model has no data (the foot of a sea cliff) | Never counts |
| Trees right next to higher rock | Count only where they stand above it, so a forest reaching the rim just below an anchor may go unmarked |
| FABDEM + Copernicus (30 m) | Compared as they are: their difference is the trees and buildings FABDEM removed |
