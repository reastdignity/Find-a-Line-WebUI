# Using the app

Find-a-Line is one app in two places: on your own computer, and on a public site such as [findaline.lukawski.org](https://findaline.lukawski.org). It is the same app in both; this page says where they differ.

The app explains itself as you go: every setting has a "?", and *How a search works* and the map's "i" explain the rest. This page holds what the app does not say. For a first search, step by step, see [Getting started](../getting-started.md).

## Start and stop

On your own computer, start it with `uv run findaline.py web`, or with the start script of your system (`start.bat`, `start.command`, `./start.sh`). The app opens in your browser at `http://127.0.0.1:8765/` and is served from your computer only.

| Option | What it does |
| --- | --- |
| `--port` | Another port than 8765; `0`: a free port the app picks itself and names in its first line (`--metrics-port 0` still means no metrics) |
| `--no-browser` | Do not open the browser |
| `--data-dir` | Keep `cache`, `runs` and `work` in another folder |
| `--no-worker` | Run no searches itself: start `uv run findaline.py worker` separately, with the same `--data-dir`. The page says when no worker runs. |

To stop it, close the server's window or press Ctrl+C. A search running at that moment is stopped; a large area resumes where it stopped when you start the search again (after an update of the program that changed its results, or when the area's outline changed, it starts from the beginning).

In the local app the account menu has *OpenStreetMap extracts*, for downloading a country's OpenStreetMap data once: see [Data](data.md#openstreetmap-extracts). In the local app and on the public site the account menu also has the *Highline layer*, where whole countries were searched ahead of time: how many lines and spots each cell of the map holds, with filters ([Highline layer](highline-layer.md)).

## On the public site

You sign in with one of the accounts the site offers (GitHub, Google or Microsoft). A new account may have to wait for an administrator's approval. You see only your own searches and runs.

Without an account, and while an account waits, you get a read-only page with the example runs and the sign-in buttons. An example's map is open to everyone, with what a share link's visitor gets: every line's profile, *Measure* and the 3D view of a line, within the example's limits (see [Sharing a run](#sharing-a-run)).

Three pages are linked from the sign-in page and from the app:

| Page | What it holds |
| --- | --- |
| *Privacy* | What the site stores, why and for how long |
| *About and data licences* | The credits and licences of every data source and of OpenStreetMap |
| *Data coverage* | Where the data is detailed. It is open to everyone, in the local app too. |

After every sign-in the site shows a notice once: it is an early beta, a break of the main (a fall onto the backup) is not part of the clearance, and how to report problems.

A site may limit how large a search can be and how many you run in a day. *How a search works* shows your limits; what an operator can set is in [Running a public site](public-site.md#limits-of-the-web-app).

## Home

Home lists your searches as cards, and your favourite lines beside them. One search computes at a time, and the next one already downloads its data meanwhile; a public site may compute several at once (`COMPUTE_SLOTS` in [Running a public site](public-site.md#limits-of-the-web-app)).

Three items of a card's ⋯ menu do more than their name says:

| Item | What it does |
| --- | --- |
| *Edit & run again* | Loads the search's place and options into a new search: on *Basic* when they fit a goal and the rig in use, else on *Advanced*. A large area resumes where it stopped. |
| *Rename…* | On the public site, for your own finished runs. The name changes on every list, in the map's title and in the credits file; the run's links and favourites stay. |
| *Remove…* | Takes a cancelled search off the list. It still counts toward a daily limit of searches. |

## A new search

A new search opens on *Basic*: a goal, a place and a rig. *Advanced* has every option of the command line except the file paths, filled from Basic.

| Part | Good to know |
| --- | --- |
| The goal *Sea cliffs* | Switches *Where* to the coast, with a band of 100 m, until another goal brings your place back |
| *Where* | A point (the centre of a circle whose radius starts at 500 m), a drawn or named area, the cliffs or coast of an area, or a GeoJSON, KML or GPX file |
| *Named OSM area* and *Limit to* | Enter, or the keyboard's search key on a phone, lists the areas of a name. An area you pick from the list is searched as that very area, even when another one has the same name (the country of Malta and the island of Malta). A name you type and leave without a pick is searched as typed: the first area OpenStreetMap finds by it. |
| Rigs | You can keep up to 10 and choose the one in use, which the browser remembers. On the public site a rig's no-fall zone and A-frames stay within the site's limits. |
| The size word in the bar | Apart from the rigging, it goes up for lines that span 900 m or more, or else for an area above 3.2 km² |
| Warnings in the bar | Notes on this search before it starts, such as data that could not be read today or parts left outside the area. On a desktop the first two are written out; beyond them, *Show 2 more warnings* opens the rest. A phone shows their count: tap it to read the first one, and *Show 1 more warning* or *Show 3 more warnings* opens the rest. Where more lies below the bottom edge of the opened bar, that edge fades: scroll it to read on. |
| *to download* in the bar | What the search still has to fetch. "at least" means the full size is known only once the download runs. |
| *of disk while it runs* in the bar | Shown only in the local app, for a search whose working files take more than 4 GB |

A Basic search is an ordinary search with every value written out, so it keeps its meaning if a default changes later. The values are the goal's, the sag model, the rig's seven values, the access mark and the square rule of 5 (`--same-line-square 5`).

## The result

A finished search opens in the app from its card on Home. A run made on the command line opens there too, with `findaline.py view`: see [The command line](command-line.md#results).

### The page

The page has the list on the left, the selected spot's details on the right and the map between them, with a line's terrain profile as a card over the bottom of the map. Drag a panel's edge or the card's edges to resize them, and fold them with the arrow on a panel's edge or the card's ▾. The browser remembers the sizes.

On a phone the result is the map with a sheet that slides up in three steps. A phone held sideways is asked to turn upright, and the page does not zoom outside the map.

*Download*, in the bar at the top, makes the run's lines as CSV or GeoJSON.

### The map and the list

| What you see | Good to know |
| --- | --- |
| A spot's line | The spot's best line by mean height above the terrain, among those that pass the filters. That need not be the line the CSV export and the terminal give for the spot. |
| The level *Area* | Coloured squares; a press on a square zooms to it |
| The level *Spots* | Each spot's shown line, the best ones bold and numbered B1, B2 … |
| The level *Lines* | The best spots' other lines too |
| The numbers B1, B2 … | A number too close to a better one is left out on the map; its row in the list keeps it |
| A right click on the map (on a phone: press and hold) | Opens *Lines from here*, the lines that end at that point |
| *Notices*, in the credits at the bottom | Opens the run's `ATTRIBUTION.txt` |
| The marks in the list | A line with less than 1 m of clearance (with the run's A-frames up) is marked, rounded down to 0.1 m, and a line over trees or buildings says so in words; nothing is hidden by these marks. |
| "Sector 1, south-east" | A part of the search area, named by its direction |
| The list's sort | The browser remembers it, and its direction |
| *Stands for*, in a line's details | In a run made with the square rule: how many found lines this one stands for. See [The command line](command-line.md#one-line-per-pair-of-anchor-squares). |

### A line's details and its profile

A spot's other lines can be shown in place of its shown line: step through them with ‹ › in the details, or click one of the thin lines of the selected spot on the map. The spots themselves stay the same.

*Copy link* gives the address of the line, `map.html#line=<lat1>,<lon1>,<lat2>,<lon2>`, with the anchors as in the CSV export; the page's address follows the selection too. If only *Top level only* hides the line, the chip is turned off. A line that is not in the run is measured as with *Measure*.

The profile shows the terrain (NMT), the trees and buildings (NMPT) and the safety limit used by the search, with the point of smallest clearance marked. Change the rigging values in its panel to see the effect at once.

In the result of an area search, and of a very large circle, only each spot's shown line has a saved profile. Any other line gets its profile computed when you open it, in about half a second.

### Filters

Filters hide lines; they never start a new search. The browser remembers them for every map, except *Top level only*, which is on at every start; *Clear all* clears all but *Top level only*. The spots are made when the run is saved, so the result has no grouping to set.

| Filter | Good to know |
| --- | --- |
| Anchor percentile | Where each anchor stands among the heights of the search area's land: the lower anchor's at least, the upper one's at most. Lines of a run saved without these statistics pass. |
| Angle to the wall | The filter takes the larger of the two anchors' angles |
| Any filter, with *Compare* | Applies to the lines of the other runs too, each run's percentiles against its own area |

What the values mean is in [The command line](command-line.md#results), which defines them with the columns of the export.

### Reaching the anchors

Every Basic search marks whether you can walk to each anchor. In *Advanced* it is the ticked field *Mark anchors you can walk to*, under *More settings*, *Anchors*.

The mark is read from the terrain alone. The map cannot see paths, fences, private land or trees, nor tell rock from grass: *easy access* means the ground allows a walk. No line is filtered out. The exact rules are in [The command line](command-line.md#access-to-the-anchors).

### Measure and Compare

| Tool | Good to know |
| --- | --- |
| *Measure*: what it shows | The profile between two points you pick, computed from the run's data like the profile of a found line. It shows why there is no line where you expected one: the sag, the anchors, or the terrain in the way. |
| *Measure*: the anchors | They are on the ground. In the profile, set how many metres above it each one is (a mast, a tree). |
| *Measure*: the length | May be outside the search's limits, up to 6000 pixels of the run's grid (6 km at 1 m) |
| *Measure*: where | In a map opened from the app, by a share link of the public site, or an example run's map there |
| *Compare*: what it shows | The lines of other saved runs, one line per spot, the runs within 20 km first. They are not counted in the list, and they cannot be selected. |
| *Compare*: where | Not on a phone, and not in a share link |

### Favourites

The app keeps your favourite lines, not the browser. A spot with a favourite shows it as its line.

| Topic | Rule |
| --- | --- |
| Limits | At most 10000 favourites per user, and 1000 folders, at most 8 deep |
| Moving | Favourite lines and folders can be dragged onto a folder |
| Deleting a folder | Deletes the folders and favourite lines in it |
| When a favourite goes | When you remove it, or when its run is deleted |
| Example runs (public site) | A favourite of an example run is listed only while the run is an example |
| Exports | *GeoJSON* and *CSV* export the chosen folder with the folders in it: the columns of the CSV export, with the run's id and name and the favourite's folder |
| Share links | A map opened by a share link has no favourites |

### Sharing a run

*Share…*, in a search's ⋯ menu and in its result, makes a link that opens the run's map and its credits for anyone who has it.

| A visitor of the link gets | And does not get |
| --- | --- |
| The map, every line's profile, *Measure* and the 3D view of a line | The other runs, favourite lines, downloads |

The site computes these within the link's own limits, shared by all visitors of the link: the rows `LINK_PROFILE_RATE`, `LINK_PATCH_RATE` and `LINK_REACH_RATE` in [Running a public site](public-site.md#limits-of-the-web-app). An example run's visitors without an account (or whose account waits) get the same, within the same limits: one budget per run, shared with its share link's visitors.

A new link replaces it (the old one stops working) and *Stop sharing* revokes it. The site stores only a hash of the link, so a link is shown once.

### Reporting a problem

On the public site there are three ways: GitHub issues (with templates for results, water levels and the interface), the site's e-mail, and *Report a problem* in the app. *Report this line*, in a line's details, sends its run and line with the report.

A report holds its kind (results, water level, interface, other), the text (at most 4000 characters), the page, the run and line, the window's size and the browser's User-Agent.

## The 3D view of a line

*3D view*, among a line's actions, opens the line in a page of its own: in the local app, on every map of the public site for signed-in users, and for the visitors of a share link or of an example run, within the link's limits. Their 3D view saves no line; its *Back* returns to the map they came from.

It is a visual preview: the imagery may be off by metres; check every line on the spot.

| Part | Good to know |
| --- | --- |
| The terrain | A patch of at least 1.5 km around the line (the line's length plus 500 m), from the same elevation data and resolution the search used |
| The webbing | Sags under an athlete as the sag estimator computes it |
| Data per view | About 1 to 1.5 MB at 1 m data on a desktop, a quarter of that on a phone; computed for the view and not stored. The trees and buildings (up to about 0.2 MB) come the same way, only when the view asks for them. |
| *Orthophoto* | The run's orthophoto: from the cache, and the tiles not cached from the service |
| *Satellite (Esri)* | Esri World Imagery, where a key is set ([below](#satellite-imagery-in-the-local-app)) |
| *Edges* | The shaded terrain on light paper, with its ridges, cliff edges and outlines as lines: a drawing of the relief |
| The terrain around the patch | A coarse ring of a few kilometres, where the site's operator has switched it on |
| Dragging an anchor | On a desktop, in the *Orbit* view only. Nothing is saved. A phone gets a simplified view without it, with half the samples in each direction. |
| *Athlete's eyes* | 60° wide: about what the eye takes in when judging distances on the spot. Zooms like binoculars, from about 110° wide to 8 times. |
| *Behind the athlete* | A few metres behind and above the person; zooms from 1.5 to 30 m behind |
| *Phone motion* | Turns the view as you turn the phone. iOS asks for permission; the readings stay in the browser. |
| Browser | Needs WebGL 2 |

## Satellite imagery in the local app

The maps and the 3D view offer Esri World Imagery only with an API key of [ArcGIS Location Platform](https://location.arcgis.com): its terms do not cover keyless use. The public site has its operator's key. The local app has none of its own, so it shows the layer only with yours. Without the key nothing changes: the orthophoto of the source and the other background maps.

1. Make an account at ArcGIS Location Platform. Leave pay-as-you-go off: the free tiles of a month are then a hard limit, so the layer stops until the next month and nothing is billed.
2. Make an API key credential with the *Basemaps* privilege only.
3. Restrict its referrers to `http://127.0.0.1:8765` and give it a short expiry.
4. Put the key into the environment variable `ESRI_API_KEY`:
   - Windows: `setx ESRI_API_KEY <key>`, then open a new terminal.
   - macOS and Linux: `export ESRI_API_KEY=<key>` in your shell's profile.
5. Start the app. It reads the key when `findaline.py web` starts.

The key goes into the page only, never into a run's files.

By using the satellite imagery you agree to Esri's terms of use for it ([ArcGIS Location Platform's legal terms](https://www.esri.com/content/dam/esrisites/en-us/media/legal/platform/platform-legal.pdf)): it may only be viewed in the map and in the 3D view, not downloaded, stored, copied or passed on.
