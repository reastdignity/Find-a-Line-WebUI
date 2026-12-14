---
paths:
  - "viewer/src/app/PlaceMap.ts"
  - "viewer/src/app/startView.ts"
  - "viewer/src/app/zonePlaces.json"
  - "viewer/src/app/placeMoves.ts"
  - "viewer/src/search/NameBox.tsx"
  - "viewer/src/search/PlaceBox.tsx"
  - "viewer/src/search/useSearch.ts"
  - "tools/zone_places.py"
  - "tools/start_view.py"
  - "tests/test_start_view.py"
  - "tests/test_zone_places.py"
  - "tests/test_name_pickers.py"
  - "tools/android_lists.py"
---
# The place map's first view, and the area pickers

The code: docs/code-map/viewer.md (PlaceMap, startView, NameBox, placeMoves) and docs/code-map/tools.md. The user's
decisions: docs/roadmap.md ("The place map's start and the area pickers") and docs/DESIGN.md row 138.

## Must stay in sync

### The zone table

- `app/zonePlaces.json` follows the installed tzdata.
- `tools/zone_places.py` writes it. Its `OWN_ZONE` maps CLDR's spellings whose tzdata link leads to another
  country's zone.
- `tests/test_zone_places.py` compares the file byte for byte (LF by `.gitattributes`) and checks that every zone
  Edge reports lands in its country.
- After a tzdata upgrade, run the tool and rebuild dist.

### The remembered view

- `findaline.map.view` is read and written only by `app/startView.ts`. Its `VIEW_KEY` equals `tools/start_view.py`
  `KEY`, and the value is JSON `{lat, lon, zoom}`.
- It is written at the end of a move (a `moveend` after a `movestart`), never after the map's `unload`.
- A test or tool that opens a place map pins the view with `start_view.SCRIPT`. The pins today:
  - `tests/test_web.py` `CSP_STUB`, and the stubs built on it;
  - `ui_shots` `pass_context` and `ui_walks` `_context`;
  - `tests/test_name_pickers.py` `PIN`;
  - `tools/android_lists.py` `_load`.

  Only `tests/test_start_view.py` opens unpinned.
- `startView.ts` imports no Leaflet code, since Node bundles it.

### Longitudes

- A longitude a place map hands on goes through `startView.wrapLon`, never Leaflet's `wrap()`. `wrap()` adds a
  float's noise to an in-range value, which changes the request's bytes.
- `PlaceMap.viewBox` gives a box within ±180, at the world start too.
- The map keeps `worldCopyJump`.

### The lookup combobox

- `NameBox` is the one lookup combobox: "Go to a place" and both pickers use it.
- Tests drive the place box by `.s-placebox input` and `.s-placebox-list li b`.
- Its list lies under the field in the form's flow on every screen (the user's answer of 2026-11-28 in place of
  P9 c). Never `position: fixed`: on the user's iPhone a fixed list stood apart from its field once the form scrolled.
- On a phone the form scrolls a lookup's list into sight once (`NameBox` `inSight`). The part in sight is the form's
  rect cut by the visual viewport, whose top is the root's rect plus `visualViewport.pageTop`, never `offsetTop`
  (that iPhone's keyboard panned the page 291 px). `<html>` keeps no margin, border or transform.
- Android's Chrome pans the same way (Gboard on the emulator: 312 px, 360 with the autofill strip). The list's measure
  `LIST_IN_SIGHT` and the scroll's rule `follows_rule` live once, in `tools/android_lists.py`, which drives the real
  keyboard; `tests/test_name_pickers.py` imports both.

### The commit rule and the fits

- Only a picker's committed text reaches the request (no estimate while typing: D12).
- Code that sets that text goes through `setCommitted`, which counts a commit; a commit asks the estimate at once. A
  pick passes its match's object (`refOf`): the request names it (`objectSpec`) while the committed text is the picked
  name; every other commit drops it, and a pick of another object under the same text is a commit too. "Sea cliffs"
  keeps Limit to's pick beside the text it remembers (`pickBefore` beside `where.before`), and another goal gives both
  back (`tests/test_name_pickers.py`).
- It also goes through the fit-once refs `pending` and `fitted` (`takeMapView`, `whereFor`, `clear`).
- `placeKey` and `placeKeyOf` change together: `placeKey` builds its key with `areaValue`/`withinValue`, the functions
  `buildRequest` uses.
- The user's own move drops a waiting fit (`placeMoves.watchUserMoves`). The signals: a drag, the wheel, keys, the
  zoom buttons, a double click, a pinch, a box zoom, and a "Go to a place" pick.
- Every fit goes through `placeMoves`, which waits for a running zoom animation to end.
