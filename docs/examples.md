# Examples

A search on the command line from start to end, at Żabi Koń in Poland, and a few more commands to start from. Every option is explained in [The command line](command-line.md).

## Żabi Koń, Dolina Kobylańska

Żabi Koń is a limestone rock in Dolina Kobylańska near Kraków. This search looks within 1 km of it with a 2 m grid (`--resolution 2`; the default is 1 m) and the other settings at their defaults:

```
python findaline.py --lat 50.1559508 --lon 19.7562722 --resolution 2
```

The terminal shows the settings, the progress of every step and finally the spots found (shortened):

```
Centre: 50.155951, 19.756272 (WGS84) / E 554008, N 254576 (EPSG:2180)
Data: geoportal.gov.pl (the centre is in PL) - GUGiK (Poland): NMT and NMPT sheets of 1 m or finer, newest survey, PL-EVRF2007-NH
Radius: 1000m, resolution: 2m (1301 x 1301 px)
Length constraints: 30m - 1000m
Anchor height difference: at most 5% of the length and 50m
Slope threshold: 45 degrees
NMPT (trees/buildings): mark
Clearance model: maximum elevation formula
...
Found 8900 potential anchors to evaluate
Anchors with an open direction: 1261 of 8900
...
Found 1248 valid lines in 109 spots (lines with both anchors within 20m are grouped, ...)
GPS Coordinates (lat, lon):
  Spot 1: 102m, min. clearance 8.0m
    137 similar lines, 90-113m
    Anchor 1: 50.156507, 19.755129
    Anchor 2: 50.155960, 19.756268
  Spot 2: 101m, min. clearance 5.8m
    30 similar lines, 95-113m
    Anchor 1: 50.156774, 19.755637
    Anchor 2: 50.155960, 19.756268
  ...
Run "Żabi Koń, Gaj Kobylański" saved to ...
View it: findaline.py view 2026-11-24_201625_Zabi-Kon-Gaj-Kobylanski_03e989eef7547ac3
```

On a 24-core PC the line search took a fraction of a second, plus a few seconds to compile the search code on the very first run. The first run in an area also downloads about 100 MB of elevation data and a few thousand orthophoto tiles.

### The result in the app

Of the 109 spots, 24 are clear over the trees as well (pink, *Clear*); the other 85 only over the terrain (orange, *Over trees or buildings*). `findaline.py view` opens the run in the app: the spots in a list, the best ones in view numbered on the map.

![The run around Żabi Koń in the app](images/zabi-kon-overview.jpg)

Selecting a line opens its details and the terrain profile. The terminal's Spot 1 (*Spot 3.1* in the app) is a 102 m line from the slope north-west of the rock to the top of Żabi Koń, with 8.0 m to spare below the safety limit (dashed red).

The sag estimator shows the webbing would sag about 5.6 m below the straight line between the anchors with an 80 kg athlete in the middle (2.5 kN pretension):

![The 102 m line to Żabi Koń with its profile](images/zabi-kon-profile.png)

With the geoportal orthophoto as the map (the layers' button) you can check the rocks and trees at the anchors:

![The same line over the orthophoto](images/zabi-kon-ortho.jpg)

*3D view* shows the line over the terrain with the orthophoto draped on it, the webbing sagging under the athlete:

![The 102 m line in the 3D view](images/zabi-kon-3d.jpg)

### The result as CSV

`findaline.py export 2026-11-24_201625_Zabi-Kon-Gaj-Kobylanski_03e989eef7547ac3 --format csv` gives one row per line, for example (selected columns):

| group | representative | group_size | length_m | clearance_m | clearance_nmpt_m | anchor1_lat | anchor1_lon | anchor2_lat | anchor2_lon |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | True | 137 | 101.6 | 8.03 | 8.03 | 50.1565072 | 19.7551285 | 50.15596 | 19.7562682 |
| 2 | True | 30 | 101.1 | 5.81 | 5.81 | 50.1567738 | 19.7556369 | 50.15596 | 19.7562682 |

## More examples

```
# The same place, but checked with the sag estimator for your own setup
python findaline.py --lat 50.1559508 --lon 19.7562722 --model sag --pretension 3 --stretch 4 --athlete-mass 75 --fall-zone 4

# Centre given in PL-1992 coordinates (as shown on geoportal.gov.pl: X = northing, Y = easting)
python findaline.py --northing 254576 --easting 554008

# A first look at a larger area: coarser grid, only long lines, no NMPT
python findaline.py --lat 50.17332 --lon 19.74092 --radius 5000 --resolution 5 --min-length 100 --nmpt off

# Every pixel (1 m), steep rock only, short lines too, with your own name for the run
python findaline.py --lat 50.1528584 --lon 19.7846212 --resolution 1 --slope-threshold 60 --min-length 15 --name "Brama Bolechowicka"
```
