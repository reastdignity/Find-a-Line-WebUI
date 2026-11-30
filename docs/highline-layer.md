# The highline layer

For whoever counts a whole country for the app's *Highline layer*: the bands, the commands, the files. The maintainers' contract of the layer is [docs/country-precompute.md](country-precompute.md); its plans are in [docs/roadmap.md](roadmap.md), "Country layer".

## What the layer shows

A whole country is searched offline, keeping only how many lines and spots each cell of the map holds, for every combination of the filters' values. The app shows the counts as the *Highline layer*, in the account menu: in the local app, and on the public site for every signed-in user (unless the site keeps it for its administrators: `FINDALINE_LAYER=admins`).

| Part | Good to know |
| --- | --- |
| A cell | 30″ by 30″ of longitude and latitude, the same for every country: about 0.9 km north to south by 0.6 km east to west at Slovakia's latitude |
| A spot | A pair of anchor clusters of 1.5″ (about 46 by 30 m) with at least one line between them: coarser than the groups of a search |
| The filters | Among others length, prominence, wall angle, clearance, webbing height, drop, the anchors' heights, over trees or buildings, over water and the A-frame needed |

## The bands

Lines are counted in fixed tiles and length bands, each band on its own grid. All four bands are in the layer, and every one uses the sag estimator. The pretension grows with the span: 2.5 kN at 300 m, 6 kN at 1.5 km, 15 kN at 5 km, with Silk 99 webbing.

| Band | Lengths | Grid | Anchors on slopes of at least |
| --- | --- | --- | --- |
| S | 30–300 m | 1 m | 60° |
| M | 300–1000 m | 2 m | 60° |
| L1 | 1000–2000 m | 3 m | 55° |
| L2 | 2000–5000 m | 5 m | 45° |

## The countries

Only Slovakia (`slovakia`) is defined, from the source `slovakia`. Countries in one data folder share the map without overlapping, and `run` warns of any overlap left. A cell on a border is drawn, and its density counted, over its part inside the country. Its count uses the surface model, which marks the lines over trees or buildings. It counts with a no-fall zone of 5 m and A-frames of 2 m, so the layer holds the lines a search with smaller ones would find, too.

## Count a country

1. Start the count: `python findaline.py country run slovakia`. It asks before it starts; `--yes` skips the question.
2. Follow it with the progress line `run` prints every 30 s, or with `python findaline.py country status slovakia`.
3. When every tile of the layer's bands is counted, `run` builds the layer: open *Highline layer* in the app.

`run` first downloads what the country needs into the cache. For Slovakia that is the terrain and surface models' tiles (DMR 5.0 and DMP 1.0), copied from the local mirror (`FINDALINE_MIRROR`) or downloaded from the project's data server, and the Copernicus water mask. DMR 5.0 alone is about 60 GB.

It then counts the tiles in as many processes as the memory and the physical cores allow. `country run --help` lists its options.

## The commands

Every command takes the country's id and `--data-dir`.

| Command | What it does |
| --- | --- |
| `python findaline.py country run <id> [--processes K] [--bands S,M,L1,L2] [--max-tiles N] [--redo] [--retry-failed] [--yes]` | Counts the tiles still pending, then builds the layer's cube when every layer band is done |
| `python findaline.py country status <id>` | The tiles of each band by status, the lines, spots, seconds and errors |
| `python findaline.py country profile <id>` | Where the time and the memory of the counted tiles went, per band and stage, and the last run's timeline |
| `python findaline.py country build <id> [--partial]` | Builds the cube of the layer bands' tiles; `--partial` builds it while tiles are missing |
| `python findaline.py country compare <id> [--control C] [--against B]` | Compares a control band, one outside the layer, with the layer band that holds its lengths, and writes `compare.json`. The layer's bands include no control band, so for `slovakia` it stops with a message. |

## Stopping and starting again

`run` resumes where it stopped. Ctrl+C is safe: the tiles that were being counted are counted again at the next run.

`--redo` counts everything again. It is needed after a change of the country's configuration or outline.

`--retry-failed` puts the selected bands' failed tiles back to pending before the run, for example a tile where the USA's lidar source DEMs could not be read that day. The tiles already counted stay.

## Where its files go

Everything goes into `countries/<id>/` of the data folder, the processes' logs into `countries/<id>/logs/` and the result of `compare` into `compare.json` there. A tile's grids go into `work/country-<id>/` and are removed after each tile.
