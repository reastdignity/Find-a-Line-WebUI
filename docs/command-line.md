# The command line

For anyone who runs searches from a terminal and reads a run's files. A first search in the browser is in [Getting started](../getting-started.md); the result in the app is in [Using the app](using-the-app.md).

## Install

1. Get the code: `git clone https://github.com/reastdignity/Find-a-Line-WebUI.git`.
2. Go into its folder: `cd Find-a-Line-WebUI`.
3. Install the dependencies with [uv](https://docs.astral.sh/uv/): `uv sync`. It also installs Python 3.12 or newer if needed; `pyproject.toml` and `uv.lock` pin the tested versions.
4. Search around a centre: `uv run findaline.py --lat 49.2320 --lon 19.9817`.

Without uv, install the libraries listed under `dependencies` in `pyproject.toml` with pip into a Python 3.12+ environment and run `python findaline.py ...`. The examples below use `python findaline.py`; with uv write `uv run findaline.py`.

No data files are needed: everything is downloaded into the `cache` folder. The `cache`, `runs` and `work` folders are kept in the folder of the script; `--data-dir` or `FINDALINE_DATA` moves all three elsewhere, for example to another disk.

## Choose where to search

### A circle

A search is a circle of `--radius` metres around its centre. Give the centre in WGS84, as Google Maps or a GPS shows it, or in PL-1992 (EPSG:2180), in metres:

```
python findaline.py --lat 49.2320 --lon 19.9817
python findaline.py --northing 152074 --easting 571448
```

To search several places with one command, use `--point`: see its row under [Options](#options).

### An area

`--area` searches any area in place of a circle. Both anchors of a line lie inside it; the webbing may leave it, over a bay for example.

| `--area` | What it searches | Example |
| --- | --- | --- |
| `coast` | Within `--buffer` metres of the OpenStreetMap coastline of the `--within` area and of everything within `--max-length` of it: islets off its coast, the sea side of the coastline and the cliff edges are included (the named area itself is only the land of the island). Coastline a little further away is reported. A box, `--within S,W,N,E`, clips the band instead. | `--area coast --buffer 100 --within osm:"Gozo"` |
| `cliffs` | Within `--buffer` metres of OpenStreetMap cliffs (`natural=cliff`) and crags (`climbing=crag`) | `--area cliffs --buffer 50 --within 50.14,19.73,50.18,19.78` |
| A GeoJSON, KML or GPX file | Its polygons as they are, its points and lines grown by `--buffer` | `--area my-area.geojson` |
| `osm:<name>` | A named OpenStreetMap area, found through Nominatim (its first match with an outline) | `--area osm:"Ojcowski Park Narodowy"` |
| `osm:<type>/<id>` | One OpenStreetMap object by its type and id, looked up through Nominatim: what the web app's pickers send for a picked area. An area is a `way` or a `relation`; a `node` is a point, which has no outline and is refused. A name may follow after a colon, `osm:<type>/<id>:<name>`, for people only; the id alone decides. | `--area osm:relation/7118334` (the island of Malta; `osm:Malta` finds the country) |

A search may wait for another search's requests to Nominatim or Overpass: all searches of a data folder share their limits, which are in [Data](data.md).

### Before the search starts

The script shows the size of the area, the number of tiles and the download, and asks to go on. `--yes` skips the question.

A large area is computed in square tiles. By default a tile is as large as half of the free memory allows, at most 100 million pixels with its margin, in steps of 500 m; `--tile-size` sets its side. Each tile also reads `--max-length` around it, but looks for lines only from the anchors inside it.

Every finished tile is saved in the run's folder, so the same command run again after an interruption carries on where it stopped.

## Options

| Option | Default | Description |
| --- | --- | --- |
| `--lat` | | Latitude, WGS84 (for example 49.2320) |
| `--lon` | | Longitude, WGS84 (for example 19.9817) |
| `--northing` | | PL-1992 (EPSG:2180) northing in metres; geoportal shows it as X |
| `--easting` | | PL-1992 (EPSG:2180) easting in metres; geoportal shows it as Y |
| `--point` | | `LAT,LON[,NAME]` (WGS84): search around this point; repeat for several places (one run each), searched one after another with the same options. Example: `--point 50.15595,19.75627,"Żabi Koń" --point 50.17332,19.74092` |
| `--area` / `--buffer` / `--within` | – / 100 / – | Search an area instead of a circle: `coast`, `cliffs`, a GeoJSON/KML/GPX file, `osm:<name>` or `osm:<type>/<id>` (one object, e.g. `osm:relation/7118334`); `--buffer` around coastline, cliffs, points and lines; `--within` (needed for `coast` and `cliffs`): `osm:<name>` or `osm:<type>/<id>` takes the coastline or cliffs within `--max-length` of that area, a box `S,W,N,E` clips the band |
| `--tile-size` | from the free memory | Side of the square tiles a large area is computed in, metres |
| `--ortho-detail` | 50 for an area, all for a circle; swisstopo and Iceland: 20 | Detailed orthophoto only around this many best groups; the others load it online |
| `--source` | `auto` | Data source: <!-- source-ids:start -->`auto`, `czechia`, `geoportal`, `france`, `france_rgealti`, `france_guadeloupe`, `france_martinique`, `france_guiana`, `france_spm`, `france_mayotte`, `france_reunion`, `france_reunion_rgealti`, `swisstopo`, `slovakia`, `malta`, `malta2012`, `porto_santo`, `desertas`, `selvagens`, `madeira`, `spain_canarias`, `spain`, `mexico`, `alaska`, `alaska_ifsar`, `usa`, `usa_opr`, `usgs10m`, `greenland`, `svalbard`, `nunavut`, `british_columbia`, `ontario`, `canada`, `canada_2m`, `mrdem30`, `slovenia`, `austria`, `northern_ireland`, `northern_ireland_10m`, `scotland`, `wales`, `england`, `saba`, `sint_eustatius`, `bonaire`, `netherlands`, `hesse`, `mecklenburg_vorpommern`, `saxony_anhalt`, `hamburg`, `bremen`, `bremerhaven`, `lower_saxony`, `saxony`, `baden_wurttemberg`, `bavaria`, `saarland`, `rhineland_palatinate`, `north_rhine_westphalia`, `brandenburg`, `schleswig_holstein`, `south_tyrol`, `trento`, `sardinia`, `aosta_valley`, `tuscany`, `tinitaly`, `luxembourg`, `denmark`, `finland`, `norway`, `new_zealand`, `nz8m`, `tasmania`, `queensland`, `queensland_demh`, `australia`, `iceland`, `islandsdem10`, `uruguay`, `faroe_islands`, `cyprus`, `estonia`, `rio_de_janeiro`, `mie`, `yamagata`, `nagano`, `hiroshima`, `okayama`, `toyama`, `ishikawa`, `niigata`, `tokushima`, `kanagawa`, `yamanashi`, `tokyo`, `shizuoka`, `miyagi`, `hong_kong`, `wallonia`, `europe`, `copernicus`, `nasadem`, `files`<!-- source-ids:end --> (see [Data sources](data.md#data-sources)) |
| `--elevation-file` / `--surface-file` | | Your own terrain / surface raster (GeoTIFF, ASC...) |
| `--water` | `fill` | Fill the sea and lakes where the data has none (`off` to skip) |
| `--coastline` | `overpass` | Where the sea is: `overpass`, `world` or `copernicus` (see [Sea, lakes and gaps](data.md#sea-lakes-and-gaps-in-the-data)) |
| `--shore-buffer` | 20 | Metres around the sea where pixels without data are still taken as water, or as the cliff's face where the surface model has data |
| `--fill-gaps` | `on` | Fill gaps in the data on land from other sources, in turn (each source's are in [Data sources](data.md#data-sources)) |
| `--opentopo-key` | `OPENTOPOGRAPHY_API_KEY` (environment or Docker secret) | OpenTopography API key for `--source nasadem` |
| `--radius` | 1000 | Search radius around the centre, in metres |
| `--resolution` | the data's own, at least 1 | Working resolution in metres, at least 1 (each source's default is in [Data sources](data.md#data-sources)) |
| `--min-length` / `--max-length` | 30 / 1000 | Line length constraints, in metres |
| `--slope-threshold` | 45, 35 on 30 m data | Minimum terrain slope (degrees) for an anchor; without it, 35 on a working grid of 30 m or coarser (whatever the source), 45 on any other |
| `--min-elevation` / `--max-elevation` | | Keep only lines whose anchors both lie at least / at most this many metres above sea level (in the height system of the data source); anchors outside are left out before the pairs are searched |
| `--max-anchor-diff` / `--max-anchor-diff-m` | 5 / 50 | Maximum height difference of the anchors: % of the line length / metres (whichever is smaller) |
| `--slope-file` | | Your own slope raster in degrees (GeoTIFF or ASC) instead of computing it from NMT |
| `--nmpt` | `mark` | `mark` or `reject` lines that pass too close to trees or buildings; `off` skips the check and the NMPT download |
| `--high-above` | 20 | Height of the webbing above the terrain, in metres, from which a part of a line counts as high (`high_pct`) |
| `--min-height` / `--min-mean-height` | | Keep only lines whose webbing gets at least this many metres above the terrain somewhere / on average (see [Height above the terrain](#height-above-the-terrain)) |
| `--min-high-share` | | Keep only lines at least `--high-above` above the terrain over this % of their length |
| `--max-wall-angle` | | Keep only lines that leave both anchors at most this many degrees from the downslope direction (0: straight out over the drop, 90: along the wall) |
| `--min-prominence` / `--min-prominence-both` | | Keep only lines with one anchor / both anchors at least this many metres prominent (see [Prominence and drop](#prominence-and-drop)) |
| `--prominence-span` | 300 | Width in metres from which terrain no longer counts as the anchor's own rock |
| `--min-drop` / `--drop-radius` | / 50 | Keep only lines whose anchors are both at least this many metres above the lowest terrain within `--drop-radius` metres |
| `--access` | off (on in the web app's form) | Mark whether an athlete can walk to each anchor: easy access, cannot tell or hard access (`access1`, `access2` in the CSV export: 2, 1, 0), read from the terrain alone; no line is filtered out (see [Access to the anchors](#access-to-the-anchors)) |
| `--threads` | CPU count - 1 | Number of threads for the line search (at most a container's CPU quota by default) |
| `--model` | `formula` | Clearance model for the search: `formula` or `sag` (see [Sag Estimator](how-it-works.md#sag-estimator)) |
| `--pretension` / `--stretch` | 2.5 / 5 | Pretension in kN / webbing stretch at 10 kN in % |
| `--webbing-weight` / `--athlete-mass` | 70 / 80 | Webbing weight in g/m / athlete mass in kg |
| `--fall-zone` | 6 | Height below the sagged webbing that must stay free, in metres |
| `--end-zone` / `--anchor-lift` | 0 / 0 | No-fall zone at both ends: within this many metres of each anchor (at most a quarter of the line's length) the terrain need only stay below the loaded webbing, not the fall zone or leash fall below it, 0 to 20 m / height of an A-frame at both anchors, the webbing that much above each anchor, 0 to 3 m; 0: off. Either finds many more lines and takes longer |
| `--same-line-square` | 0 | The square rule: of all valid lines between the same two anchor squares only one is kept (the one that needs the least rigging: no no-fall zone and no A-frames, then no A-frames; then the highest mean height above the terrain), and it knows how many found lines it stands for. The squares' side in metres, on data coarser than 1 m in pixels (5: 5 m squares at 1 m, 10 m at 2 m); 2 to 20, 0: off, every line is kept. See [One line per pair of anchor squares](#one-line-per-pair-of-anchor-squares) |
| `--data-dir` | `FINDALINE_DATA`, else the folder of the script | Folder holding `cache/` (downloaded data), `runs/` (saved runs) and `work/` (working grids of a search, deleted when it ends) |
| `--update` | | `stale` or `all`: check the cached data of the search area before the search (see [Keeping the cache up to date](data.md#keeping-the-cache-up-to-date)) |
| `--group-distance` | 20 (2 × resolution if more) | Group similar lines: both anchors within this many metres |
| `--group-by` | `clearance` | Line shown for each group: `clearance` (largest), `longest` or `height` (highest above the terrain) |
| `--all-lines` | | List every line instead of one line per group |
| `--name` | place name from OpenStreetMap | Name of the run |
| `--ortho` | `auto` | Orthophoto tiles for offline use of the map: `auto` asks when they would take more than 30 min (`--yes` downloads them), `always`, or `never` (the map loads them online) |
| `--no-html` / `--no-plot` | | Skip the interactive map page (the lines are saved all the same: `findaline.py export`) / the matplotlib window |
| `-y`, `--yes` | | Do not ask for confirmation before long runs |

Run `python findaline.py --help` for the full list.

## While it runs

The search runs in five steps: data, slopes, anchor pairs, coordinates and groups and profiles, saving. Each has its stages: anchor pairs, checking lines, coordinates, over water and filled gaps, line profiles, grouping, saving results.

Two progress bars at the bottom of the terminal show downloads (elevation and orthophoto tiles) and computations (stitching tiles, finding anchors, evaluating anchor pairs, profiles, grouping), each with the current stage, speed and remaining time.

When the output goes to a file instead of a terminal, a line of text with the progress is printed every 10 seconds. `FINDALINE_PROGRESS=bars` or `FINDALINE_PROGRESS=text` forces one of the two.

## Results

### In the terminal

The lines' coordinates are printed in WGS84 (latitude and longitude), one line per group with the number of similar lines. The search ends by printing the command that opens its run: `View it: findaline.py view <run>`.

A static map is shown in a separate window, with one line per group; close it to finish the program. `--no-plot` skips it.

### In the app

`findaline.py view` opens a run in the app, and the app's Home lists all runs: see [Using the app](using-the-app.md#the-result).

### The run's folder

Every run is saved in its own folder, `runs/<date>_<time>_<place>_<random>/`. Runs are named after the nearest rock, peak or valley in OpenStreetMap and the locality, for example "Żabi Koń, Gaj Kobylański"; `--name` chooses your own.

| File | What it holds |
| --- | --- |
| `lines.arrow` | The run's lines, a row per line. With `profiles.arrow` it is the run's store. |
| `profiles.arrow` | The saved terrain profiles, a row per profile |
| `map.html` | The interactive map's page (not with `--no-html`). Opened from disk with a double-click it does not load the run: it says to run `findaline.py view`. |
| `run.json` | The parameters and the summary, written last |
| `ATTRIBUTION.txt` | The licences and notices of the data used |
| `progress.json` | An area searched in tiles: its state, `running` until the run is saved, then `done`, with what its tiles were cut from (the grid, the tiles, the area's outline, the obstacle rule, the results version of the program). The same command resumes a run that is still `running` when all of these are as they were; otherwise (the area file edited, an OpenStreetMap area whose outline moved, a program whose results changed, or a run begun before these were kept) it leaves that run as it is and starts a run of its own. It does the same with a run that another process is computing at that moment, and with a run that was saved already. |
| `tiles/` | An area searched in tiles: each finished tile's lines (`<k>.table.pkl.gz`), which a resumed search skips |
| `data_used.json`, `shore.json`, `terrain_sources.json` | An area searched in tiles: what saving the run needs of step 1 (the record of the data used, of every session of a resumed search; the shore; where the terrain came from), so a resumed search with no tile left skips step 1 |

The viewer of the maps is shared by all runs, in `runs/_viewer/`. `runs/_locks/` holds a small lock file for each area that is being searched in tiles: it marks the run as in use by a running search.

The store holds every line, and so do the CSV and GeoJSON exports. In an area, and in a circle whose profiles would take more than 500 MB (about 26 000 lines at 1 m), only the line shown for each group has its terrain profile saved.

### Commands for saved runs

`<run>` is a run's folder, or its id in the data folder (`--data-dir`).

| Command | What it does |
| --- | --- |
| `python findaline.py view [<run>]` | Opens the run in the app; without `<run>`, the newest run |
| `python findaline.py export <run> --format csv\|geojson [--out FILE]` | Writes the run's lines as CSV or GeoJSON, made from its `lines.arrow`. The file goes to `<run id>.csv` or `<run id>.geojson` in the current folder unless `--out` names another, never into the run folder. |
| `python findaline.py runs remove-old --dry-run` | Lists the old runs with their size, and in the app's data folder their favourite lines. Deletes nothing. |
| `python findaline.py runs remove-old --yes` | Deletes the old runs with their favourite lines and prints the list of what it deleted. The searches that saved them leave the list on Home. |

When the app already runs on its port (8765, `--port`) and holds the run, `view` opens it there in the browser. When nothing runs there, `view` starts the app as `findaline.py web` does; it keeps running until you close its window or press Ctrl+C. An app of another data folder on the port is left alone, with a message. With `--port 0`, `view` asks no app and starts one on a free port, which its first line names.

An old run is one saved by an older version of Find-a-Line: its folder has no store of today's format, or a store without the columns the result page reads. `remove-old` leaves a run whole and names it when another program holds one of its files open; run the command again later. A run whose store cannot be read at that moment is never taken for an old one.

To keep the favourite lines of an old run, save them first with *Export for the trip* on the *Favourites* page. A run's lines can be saved with `findaline.py export` before.

### Columns of the export

The CSV has one row per line, group by group, each group's representative first. The GeoJSON has one feature per line, from anchor to anchor, with the same columns as its properties. A column ending in `_m` is in metres; `length_m` is the line's length.

| Column | What it holds |
| --- | --- |
| `group` | The number of the line's group (its spot) |
| `representative` | Whether the line is the one shown for its group (`--group-by`) |
| `group_size` | The number of lines in the group |
| `clearance_m` | The smallest clearance over the terrain (NMT): how far the terrain stays below the safety limit used by the search, where it comes closest |
| `clearance_nmpt_m` | The same over trees and buildings (NMPT); empty where the surface model was not used |
| `lift_needed_m`, `lift_no_zone_m` | Runs with `--end-zone` or `--anchor-lift`: the smallest A-frame height at both ends that makes the line valid, with the no-fall zone and without it; 0 for a line valid without A-frames |
| `over_trees_buildings` | Whether the line passes too close to trees or buildings: `clearance_nmpt_m` 0 or less, with `--nmpt mark` |
| `water_m` | The length of the line over water |
| `filled_m` | The length of the line over data filled from another source |
| `height_max_m`, `height_mean_m`, `high_pct` | See [Height above the terrain](#height-above-the-terrain) |
| `anchor1_lat`, `anchor1_lon` | Anchor 1 in WGS84 |
| `anchor1_elev_m` | The terrain's height (NMT) at anchor 1, in the height system of the data source |
| `anchor1_northing`, `anchor1_easting` | Anchor 1 in the coordinate system of the search's grid |
| `anchor1_wall_angle` | See [Angle to the wall](#angle-to-the-wall) |
| `anchor1_prominence_m`, `anchor1_drop_m` | See [Prominence and drop](#prominence-and-drop) |
| `anchor2_lat` to `anchor2_drop_m` | The same eight columns for anchor 2 |
| `access1`, `access2` | Runs with `--access`: see [Access to the anchors](#access-to-the-anchors) |
| `stands_for` | Runs with `--same-line-square`, the last column: see [One line per pair of anchor squares](#one-line-per-pair-of-anchor-squares) |

### Spots: how lines are grouped

A steep rock face produces many near-identical lines, with anchors shifted by a metre or two. Such lines are grouped into one spot: two lines belong to the same group when both of their anchors are within `--group-distance` metres of each other. Lines over trees or buildings are grouped apart from clear lines.

### One line per pair of anchor squares

Most lines of a steep face are the same line with an anchor moved by a pixel or two. A large area may find tens of millions of them, more than fit into memory or a browser.

With `--same-line-square` one line of all those between the same two anchor squares is kept, and the others are counted, not kept. The run says how many lines it found (`summary.found` in `run.json`), and every line how many found lines it stands for (`stands_for`, the last column of the export; *Stands for* in the line's details).

The whole coast of Gozo with a no-fall zone of 5 m and A-frames of 2 m keeps 503 651 of 24 480 100 lines this way.

What it costs: a few small spots lose their only line to a neighbouring spot (each still has a kept line within 8 m), and the best-clearance line of a spot may be the one dropped.

Squares of 3 m lose less and keep about three times as many lines; from 10 m some dropped lines have no kept line near them. The spots are formed of the kept lines.

### Height above the terrain

Every line has the largest and the mean height of its webbing above the terrain, and the share of its length that is at least `--high-above` (20 m) above it: `height_max_m`, `height_mean_m` and `high_pct`.

The webbing is the one of the clearance model: with `--model sag` the chord between the anchors minus the sag under the athlete, so the heights follow the rigging values of the search; with the formula the minimum elevation formula without its leash fall (lower anchor − 0.15 × distance to the nearer anchor).

A line that stays high from anchor to anchor has a high mean and `high_pct`; a line that is high only over one gully has a large maximum only.

In steep mountains, where a search finds millions of lines, `--min-height`, `--min-mean-height` and `--min-high-share` keep only the high ones already in the search. The others are dropped right after the clearance check, before they are grouped and saved, which saves memory and time. These are the same lines as the map's filters would leave, but the groups are formed of the kept lines only.

### Angle to the wall

At each anchor, the angle between the line and the direction in which the terrain falls there, the gradient of the 3 by 3 pixels around the anchor: `anchor1_wall_angle` and `anchor2_wall_angle`. 0° means the line leaves the edge straight out over the drop. 90° means it runs along the wall, which usually means it starts on a ledge or skims the face.

`--max-wall-angle` limits the larger of the two angles in the search, before the pixels of a pair are checked.

### Prominence and drop

They tell how far the anchors stand out. The prominence is the height of the anchor above the level at which the rock it stands on joins terrain wider than `--prominence-span` (300 m). Imagine water rising from the valley, and the level at which the anchor's island becomes smaller than 300 m across.

A free-standing tower gets its height above the saddle that joins it to the rest. The edge of a plateau, or of a wall that goes on uphill, gets about 0; a ridge narrower than the span gets the height of the ridge.

A tower joined to a hillside by a high saddle is only a few metres prominent (Żabi Koń: mostly 0–6 m, at most 17 m). Its exposure shows in the drop instead: the anchor's height above the lowest terrain within `--drop-radius` (50 m; 25–50 m at Żabi Koń).

Both are in the export: `anchor1_prominence_m`, `anchor1_drop_m` and the same for anchor 2.

`--min-prominence`, `--min-prominence-both` and `--min-drop` leave out the anchors that cannot reach them before the pairs are searched, which is where these limits save the most. The grid of every search reaches `max(--prominence-span, --drop-radius)` beyond the area, so the values do not depend on where the area ends; the data of that margin is downloaded too.

### Access to the anchors

`--access` is off by default on the command line. It gives every anchor one of three marks, read from the terrain alone: `access1` and `access2` of the CSV and GeoJSON exports. Runs made without the option have no such columns.

| Mark | Value | When |
| --- | --- | --- |
| *easy access* | 2 | You can walk to the anchor on foot, over ground of at most 40° without knife-edge crests, at most 500 m from open ground (under 30°, not water, a connected area of at least 1 ha), to within 3 m of the anchor (2 m below to 3 m above it). |
| *hard access* | 0 | No such walk, not even over ground of up to 50° (scrambling): an anchor that hangs in the face. |
| *cannot tell* | 1 | Only the steeper walk reaches it; or the heights are whole metres and lightly smoothed heights give the other answer; or no walk reaches it but its ground comes within 500 m of the end of the data (open ground may lie beyond), which near the edge of the search's grid happens more often; or open ground is under 5 % of the land within 250 m (on alpine walls the measure is not sure enough to say *hard access*). |

An anchor on data filled from a coarser model, or on a sea cliff's face taken from the surface model where the terrain model has none, gets the answer of the ground around it: those pixels are no ground to walk on.

The map cannot see paths, fences, private land or trees, nor tell rock from grass: *easy access* means the ground allows a walk. No line is filtered out.

A search whose memory cannot hold the measure runs without the mark, and says so: the anchors' access is not marked because the area is too wide (`access_skipped` in `run.json` and the map's data).

On the command line and in the local app that memory is the memory free when the search starts, so the same search may be marked on one day and not on another. On the public site it is a compute slot's.

## Aerial photos for offline use

Orthophoto tiles for the map are saved in the source's folder, for example `cache/poland/ortho/live/wm256`, so the aerial photos also work without internet. They cover the whole search area up to zoom 16, and a 30 m strip around each group's line up to the maximum zoom (21).

Detailed tiles are kept for the best `--ortho-detail` groups only; its value for swisstopo and Iceland, 20, holds for circles too. Beyond the cached tiles the map loads the orthophoto online.

They are downloaded after the run and its map are saved. In the app that is after the search is done, so the result is shown meanwhile and the map loads online whatever is not cached yet. `--ortho` decides whether they are downloaded.

The first run in an area can download a couple of thousand tiles, for example about 1700 tiles, 26 MB and 8 minutes for 66 spots within 1 km; later runs reuse them. Maps find the tiles through a relative path, so keep the `runs` and `cache` folders where they are; a map moved elsewhere loads everything online.

## Run time and data size

With the defaults (1 km radius at 1 m, NMPT on) the first run in Poland downloads about 100 MB and takes a minute or two, mostly downloading NMPT, which is much slower than NMT. In Switzerland it is about 300 MB, which downloads in seconds.

The line search itself takes seconds. Larger areas grow quickly in data: a 20 km radius at 2 m is about 1.5 GB for NMT alone.

If it is too slow, compromise by doing at least one of these:
- Use a smaller `--radius`.
- Use a coarser `--resolution`: 2 metres finds the longer lines with a quarter of the pixels; 5 or 10 metres is good for a first look at a large area.
- Raise `--slope-threshold`.
- Change your minimum or maximum line lengths.

## A whole country

A whole country can be counted offline and shown as the *Highline layer* of the app. How to count one is in [The highline layer](highline-layer.md).
