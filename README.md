# Find-a-Line

Finds possible highlines in elevation data: it puts anchors on steep ground, checks every pair for clearance under the webbing, and shows what is left on a map.

![A result: the spots on the map, the values of one line and its terrain profile](docs/images/start-result.jpg)

## Run it

**Without installing anything:** [findaline.lukawski.org](https://findaline.lukawski.org), with a GitHub or Google sign-in.

**On your own computer** you need [uv](https://docs.astral.sh/uv/). It fetches Python (3.12 or newer) and the libraries by itself.

```
git clone https://github.com/reastdignity/Find-a-Line-WebUI.git
cd Find-a-Line-WebUI
uv run findaline.py web
```

The app opens in your browser at `http://127.0.0.1:8765/`, served from your computer only. Press *New search*, click the map, press *Start search*. The first start takes a few minutes while uv downloads what it needs.

Prefer a double-click? `start.bat` (Windows) and `start.command` (macOS) do the same; on Linux run `./start.sh`.

**From the command line**, without the browser:

```
uv run findaline.py --lat 50.15595 --lon 19.75627 --no-plot    # 1 km around this point
uv run findaline.py view                                       # open the result in the app
uv run findaline.py --help                                     # every option
```

No data files are needed. Elevation data and aerial photos are downloaded as a search needs them and kept in the `cache` folder; every search is kept in `runs`.

New to all of this? [Getting started](getting-started.md) goes through a first search step by step, with pictures.

## Where it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/coverage-dark.gif">
  <img src="docs/images/coverage-light.gif" alt="Where Find-a-Line sees in detail: the countries and regions with 1 m and 2–10 m data on a world map, everywhere else 30 m">
</picture>

It works anywhere on land, but how well depends on the data of the place:

| Data of the place | What it finds |
| --- | --- |
| Detailed national data, 0.5 to 2 m | Short lines too; trees and buildings are seen where the place also has a surface model |
| National data of 2.5 to 10 m | Longer lines: at 2.5 m lines under about 15 m are not reliable, at 5 m lines under about 30 m |
| Everywhere else: global 30 m models | Long lines only, about 100 m and more |

The source is picked from the place of the search. Which country has what: the [coverage map](https://findaline.lukawski.org/coverage) (no sign-in needed) and the table in [docs/data.md](docs/data.md).

## What a result is, and is not

A result is a list of candidates. The search reads terrain data and nothing else:

- It does not see loose rock, small trees or new buildings.
- Please be aware that our formula **does not** take into account the additional height required for a safe mainline failure.
- Because our formula always takes into account the elevation of the lowest anchor, the lines may be off-level, or required to be rigged shorter than shown on the map.
- The math behind line dynamics is very nuanced and somewhat complex. By default we use a simple formula; the sag estimator (`--model sag`) models the webbing physically.
- Land ownership and local rules are not part of it.

Check every line on the spot before you rig it.

## How it finds lines

| Step | What happens |
| --- | --- |
| 1. Anchors | Every pixel steeper than a limit (45° by default, 35° on 30 m data) can hold an anchor. |
| 2. Pairs | Every two anchors within the wanted length are a possible line. |
| 3. Clearance | A line stays when the ground under it is low enough: by the simple *maximum elevation formula*, or by the *sag estimator*, which works out how far your webbing hangs with an athlete on it at your tension. |
| 4. Trees and buildings | Where a surface model exists, a line that clears the ground but not the trees is marked, or left out. |
| 5. Spots | Lines with almost the same anchors are put together into a spot, so the map stays readable. |

The formula, the sag estimator and each step in detail: [docs/how-it-works.md](docs/how-it-works.md).

## Documentation

| You want to | Read |
| --- | --- |
| Do a first search, step by step | [getting-started.md](getting-started.md) |
| Know every part of the app: the search form, the result, the 3D view | [docs/using-the-app.md](docs/using-the-app.md) |
| Search from a terminal: areas, all options, a run's files, exports | [docs/command-line.md](docs/command-line.md) |
| See a worked example with pictures | [docs/examples.md](docs/examples.md) |
| Know where the heights come from, how fresh they are, and their licences | [docs/data.md](docs/data.md) |
| Count the lines of a whole country, for the app's highline layer | [docs/highline-layer.md](docs/highline-layer.md) |
| Run a public site for others: accounts, limits, the server | [docs/public-site.md](docs/public-site.md), [docs/deployment.md](docs/deployment.md) |
| Add a country's data | [docs/data-sources.md](docs/data-sources.md) |
| Work on the code | [docs/workflow.md](docs/workflow.md), [docs/code-map/](docs/code-map/), [docs/regression-tests.md](docs/regression-tests.md) |

## Data and credits

The elevation models, aerial photos and map data belong to their providers and come under their licences. Every search records the credits of the data it used: on its map, and in `ATTRIBUTION.txt` in its folder. The full list is in [docs/data.md](docs/data.md#credits-and-licences).

The global 30 m model FABDEM is free for non-commercial use only (CC BY-NC-SA 4.0).

## Licence

The code is under the [Apache License 2.0](LICENSE); see also [NOTICE](NOTICE).

It is based on [Find-a-Line](https://github.com/ptarmagain/Find-a-Line) by Andrew Purchase (ptarmagain), who released the original into the public domain.

The data a search downloads are not part of the code and keep their own licences: see *Data and credits* above.

## Learn more

- [ISA calculators](https://www.slackline.app)
- [BC Tension calculator](https://www.balancecommunity.com/pages/tension-calculator)
- [Geoportal elevation data (NMT/NMPT)](https://www.geoportal.gov.pl/pl/dane/numeryczny-model-terenu-nmt/)
