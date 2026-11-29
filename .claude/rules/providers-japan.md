---
paths:
  - "sources/catalogue/japan.py"
  - "sources/catalogue/japan_forest.py"
  - "tools/forest_files.py"
  - "tools/miyagi_sheets.py"
  - "tools/tokyo_sheets.py"
---
# Providers in Japan: the prefectures' sheets and the Forestry Agency's files

What each module holds: docs/code-map/sources.md. `providers.md` (credits, adding a source, `MetricCellTiling`) and
`sources.md` load with the catalogue's files too. What is built and why: docs/roadmap.md ("Batch 6", "Built");
what was researched and what is not built: docs/source-survey/asia.md.

## Pitfalls

- **Tokyo and Shizuoka** (batch 6, 2026-11-15/16): Tokyo's bucket answers 403 for a key it does not have, so the
  static table (`tokyo_sheets.npz`, `tools/tokyo_sheets.py`) decides what exists and a listed 403 is asked once and
  is an error; the wards' sheets name no EPSG code and are point-registered; 85 sheets lie in both folders (2024
  first, 2023 fills). Shizuoka: LP grids only (the ALB grids hold the seabed), surveys composed newest first; one
  owner index tile per sheet (the 0.25° tile of its centre) decides its sets, key, prune and 404; ETags change in
  place (they are in the sheet's key); the CSV variant "n,x,y,z,flag" keeps every row.
  Tokyo's island sheets take a -1 m floor (`TokyoSheets.floor_of`), the mainland never (land to -4.42 m).
- **The prefectures and the Forestry Agency** (2026-11-24/28): read on demand into the cache; no hosted copy on the
  project's data server without the planning body's approval (the Survey Act's Article 43: the roadmap,
  docs/source-survey/asia.md). Kanagawa's `.lem` grids: -9999 and -1111 are no data, the two subfolders of 2020 go
  the fuller first. Miyagi's bucket answers 403 for a missing key and its folders do not follow the code, so
  `miyagi_sheets.npz` (`tools/miyagi_sheets.py`) decides; its rows flagged -9999 hold interpolated heights and are
  kept (the user's decision). Forestry Agency (`japan_forest.py`): the table and the masks only by
  `tools/forest_files.py`, records that touch in one run; the CRS from each file's tags (a record's notes may name
  another: Kitaise); a block's folder names the edition only (a re-published file is not read again); a record off
  the blocks' pixels (`offset_px`) needs the user's word before a slack (tokushima 0.055 px), and a changed slack
  needs a new folder (a block's key is its files' names). Areas per prefecture and offline boxes from
  OpenStreetMap's outlines: Natural Earth's are kilometres off in Japan.
- **Off the public site** until the user's word (2026-11-28): `catalogue.HELD_COUNTRIES` ("jp") makes them
  `HELD_SOURCES` (no public auto, the form and profiles for administrators only, out of the coverage map, rows of
  the area download). Turning on: empty it, `tools/coverage_data.py`, `node build.mjs`, `coverage_media.py readme`
  with `README_LEFT_OUT` emptied, East Asia's image in docs/data.md, docs/public-site.md's sentence, the roadmap's row and
  `tests/test_held_sources.py` (it expects 14).
