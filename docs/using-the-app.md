# Using the app

Find-a-Line is one app in two places: on your own computer, and on a public site such as [findaline.lukawski.org](https://findaline.lukawski.org). It looks and works the same in both; this page says where they differ.

For a first search, step by step, see [Getting started](../getting-started.md). This page is the reference: every part of the app, in the order you meet it.

## Start and stop

On your own computer, start it with `uv run findaline.py web`, or with the start script of your system (`start.bat`, `start.command`, `./start.sh`). The app opens in your browser at `http://127.0.0.1:8765/` and is served from your computer only.

| Option | What it does |
| --- | --- |
| `--port` | Another port than 8765 |
| `--no-browser` | Do not open the browser |
| `--data-dir` | Keep `cache`, `runs` and `work` in another folder |
| `--no-worker` | Run no searches itself: start `uv run findaline.py worker` separately, with the same `--data-dir`. The page says when no worker runs. |

To stop it, close the server's window or press Ctrl+C. A search running at that moment is stopped; a large area resumes where it stopped when you start the search again.

In the local app the account menu has *OpenStreetMap extracts*, for downloading a country's OpenStreetMap data once: see [Data](data.md#openstreetmap-extracts).

## On the public site

You sign in with one of the accounts the site offers (GitHub, Google or Microsoft). A new account may have to wait for an administrator's approval. You see only your own searches and runs.

Without an account, and while an account waits, you get a read-only page with the example runs and the sign-in buttons. An example's map is open to everyone; once signed in you find the examples on Home, next to your own searches.

After every sign-in the site shows a notice once: it is an early beta, a break of the main (a fall onto the backup) is not part of the clearance, and how to report problems.

A site may limit how large a search can be and how many you run in a day. *How a search works*, on the search page, shows your limits; what the operator can set is in [Running a public site](public-site.md#limits-of-the-web-app).

Three pages are linked from the sign-in page and from the app:

- *Privacy*: what the site stores, why and for how long.
- *About and data licences*: the credits and licences of every data source and of OpenStreetMap.
- *Data coverage*: where the data is detailed. It is open to everyone, in the local app too.

## Home

Home lists your searches as cards with a small map, and your favourite lines beside them. A running search shows its step (and the tile of a large area) above the bar of its current stage. The page and the account menu also show the area you searched today, in the last 30 days and in total.

One search computes at a time; the next one already downloads its data meanwhile.

The ⋯ menu of a card:

| Item | What it does |
| --- | --- |
| *Open the result* | Opens the finished search |
| *Edit & run again* | Loads its place and options into a new search: on *Basic* when they fit a goal and the rig in use, else on *Advanced*. A large area resumes where it stopped. |
| *Share…* | Makes a link to the run's map: see [Sharing a run](#sharing-a-run) |
| *Rename…* | On the public site, for your own finished runs. The name changes on every list, in the map's title and in the credits file; the run's links and favourites stay. On a desktop the pencil after the name in the result does the same. |
| *Cancel the search* | Stops a search that waits or runs |
| *Remove…* | Takes a cancelled search off the list |
| *Delete…* | Deletes the run and its files |
| *Report a problem…* | See [Reporting a problem](#reporting-a-problem) |

## A new search

*New search* opens the search page on its *Basic* tab, with the goal *The best lines here* and the rig in use. The estimate at the bottom follows what you set; there is nothing to press for it.

### Basic

1. **What are you looking for?** Pick one of five goals: *The best lines here*, *Long and exposed*, *First highline*, *Sea cliffs* or *Everything*. Each card says what it sets. *Sea cliffs* also switches *Where* to the coast, with a band of 100 m, until another goal brings your place back.
2. **Where.** Type a place's name and press Enter to move the map there. Then say what to search:

   | Choice | What is searched |
   | --- | --- |
   | *Point* | A circle around the point you click. The radius starts at 500 m. |
   | *Area* | The polygons or rectangles you draw, or a named OpenStreetMap area |
   | *Along cliffs* | The OpenStreetMap cliffs or the coast, within an OpenStreetMap area, the map's view or a box `S,W,N,E` |
   | *File* | The shapes of a GeoJSON, KML or GPX file |

   *Clear the place* removes the point, the drawn shapes and the file.
3. **Rigged as.** The rig every Basic search uses: see [Rigs](#rigs).
4. **Start search** puts it in the queue.

A Basic search is an ordinary search with every value written out, so it keeps its meaning if a default changes later. The values are the goal's, the sag model, the rig's seven values, the access mark and the square rule of 5 m (`--same-line-square 5`).

### Rigs

Until you save one, Basic uses the starting rig; *Yes, save it* keeps it as *My rig*. You can keep up to 10 named rigs. Change, copy and delete them in the rig's window, and choose the one in use; the browser remembers that choice. On the public site a rig's no-fall zone and A-frames stay within the site's limits.

### Advanced

*Advanced* has every option of the command line except the file paths, filled from Basic: the goals as cards with *Custom*, the key fields, and *More settings* by topic. You also get there with *Show every setting*, or by pressing a part of the line above *Start search*, which opens its field.

*Clearance model* saves the rigging shown into the rig in use, or as a new rig. When you go back to *Basic* with values it cannot show, a dialog lists them.

### The bar under the form

The bar shows a rough size word, the area, the data source and the grid of the estimate, and what the search will do. On a phone it folds into one line. Apart from the rigging, the size word goes up for lines that span 900 m or more, or else for an area above 3.2 km².

## The result

A finished search opens in the app from its card on Home. A run made on the command line opens there too, with `findaline.py view`: see [The command line](command-line.md#results).

### The page

The page has a bar at the top, the list on the left, the selected spot's details on the right and the map between them. The terrain profile of a line is a card over the bottom of the map.

- Drag a side panel's edge to make it wider or narrower; the arrow on its edge folds it to a narrow strip.
- Drag the card's top edge for its height and its side edges for its width; ▾ folds it to its bar.
- The browser remembers these sizes.

On a phone the result is the map with a sheet that slides up from the bottom in three steps: low, half height, full height. A phone held sideways is asked to turn upright, and the page does not zoom outside the map.

The bar names the run, leads back to the app (a share link has no way back) and holds the run's actions: *Edit & run again*, *Measure*, *Compare*, *Share* and *Download*. On a phone they are icons in a pill, without *Compare*. *Download* makes the run's lines as CSV or GeoJSON for the browser to save.

### The map

The map draws a run at one of four levels, chosen at the top of the map:

| Level | What is drawn |
| --- | --- |
| *Area* | Coloured squares. A press on a square zooms to it. |
| *Spots* | Each spot's shown line, the best ones bold and numbered B1, B2 … |
| *Lines* | The best spots' other lines too |
| *Auto* | Follows the zoom |

*Best* sets how many spots get a number. The numbers stand on their lines, clear of the map's controls; a number too close to a better one is left out, and its row in the list keeps it. The map's "i" explains the levels and *Best*.

A spot's shown line is its best by mean height above the terrain, among those that pass the filters. That need not be the line the CSV export and the terminal give for the spot.

Also on the map:

- The search area is a dashed outline, a favourite line has a gold halo, and the legend at the bottom lists what is drawn.
- The layers button switches between OpenTopoMap, OpenStreetMap and the source's orthophoto.
- The credits and licences of the run's data are at the bottom, with *notices* opening the run's `ATTRIBUTION.txt`, beside the tile credits and OpenStreetMap's *report a map issue* link. On a phone, and while the profile card is open, they fold behind *Data credits*.
- A right click (on a phone: press and hold) opens *Lines from here*, the lines that end at that point.

### The list

The list starts with *Best in view*: the numbered best spots in the map's view, with a button that raises *Best*. At the *Area* level it shows *Start here* instead: a few picks such as *Highest on average*, *Highest above the ground* and *Most lines in one spot*, numbered P1 …

Under it, *All spots* lists every spot in a tree of sectors, parts of the area named by their direction ("Sector 1, south-east"), 20 rows a page and 40 more at a press.

A row shows the spot's number or name ("1.3"), its length, mean height above the terrain, clearance and the number of its lines. Two marks, neither of which hides anything:

- A line with less than 1 m of clearance (with the run's A-frames up) is marked, its clearance rounded down to 0.1 m.
- A line over trees or buildings says so in words.

*Sort by* sorts the tree by mean height (the default), clearance, length, highest point or lines, and the button beside it turns the order. A column's heading does the same: one press sorts by it, a second reverses it. *Best in view* always stays best first. The browser remembers the sort and its direction.

A selection on the map scrolls the list to its row. The "i" beside the headings and beside *Top level only* explains them.

### A line's details

Click a line, its number or its row. The right panel opens with its spot:

- the spot's name with a star, *Previous spot* and *Next spot* through the list's spots, and ×;
- the line's length, mean height, clearance and highest point;
- *Reaching the anchors*, in a run with the access mark;
- *‹ Line 1 of N ›*, through the spot's lines by mean height;
- *Stands for*, in a run made with the square rule: how many found lines this one stands for;
- *Lines from anchor A1* and *A2*;
- *3D view*, *Copy link* and, on the public site, *Report this line*;
- the facts of both anchors.

A spot's other lines that pass the filters can be shown in place of its shown line: step through them with ‹ ›, or click one of the thin lines of the selected spot on the map. The spots themselves stay the same.

*Copy link* gives the address of the line, `map.html#line=<lat1>,<lon1>,<lat2>,<lon2>`, with the anchors as in the CSV export; the page's address follows the selection too. The link opens the map with that line selected in its spot. A line that is not in the run is measured as with *Measure*, where the page may compute profiles.

A click beside the lines, Esc or × ends the selection.

### The profile

The profile is the line seen from the side. On a desktop it is the card over the bottom of the map; on a phone it stands under the line's four values. It shows:

- the terrain (NMT), and the trees and buildings (NMPT);
- the safety limit used by the search, with the point of smallest clearance marked;
- the highest point of the line above the terrain.

With the sag estimator it adds the webbing under its own weight, the sag envelope, the fall zone and, under the mouse cursor or your finger, the webbing with the athlete standing there. Each can be switched on and off. Change the rigging values in the panel to see the effect at once.

A profile closed with × comes back with *Profile*.

In the result of an area search, and of a very large circle, only each spot's shown line has a saved profile. Any other line gets its profile computed when you open it, in about half a second.

### Filters

Filters hide lines; they never start a new search. The chips under the list's summary set the main ones: length, clearance, height above the terrain and *Top level only*. A set chip shows its value and × removes it; *Clear all* clears all but *Top level only*, which is on at every start.

*More filters* holds the others, each with a slider and a number field:

| Filter | Limits |
| --- | --- |
| Length | From and to |
| Clearance | The smallest, over the terrain and over trees or buildings |
| Anchors | The largest height difference; the lowest anchor's height and the highest one's |
| Anchor percentile | Where each anchor stands among the heights of the search area's land: the lower anchor's at least, the upper one's at most. Lines of a run saved without these statistics pass. |
| Height above the terrain | The largest, the mean, and the share of the line at least `--high-above` above the terrain |
| Angle to the wall | The largest; the filter takes the larger of the two anchors' angles |
| Prominence and drop | The prominence of one or both anchors; the drop below both |
| Water | Lines over water only, or over land only |
| Data | No lines over filled gaps |
| Favourites | *Only favourite lines* |

What these values mean is in [The command line](command-line.md#results), which defines them with the columns of the export.

The spots are made when the run is saved, so the result has no grouping to set. The filters also apply to the lines of other runs drawn with *Compare* (each run's percentiles against its own area), and the browser remembers them for every map.

### Reaching the anchors

Every Basic search marks whether you can walk to each anchor. In *Advanced* it is the ticked field *Mark anchors you can walk to*, under *More settings*, *Anchors*.

| Dot | Meaning |
| --- | --- |
| Green, with a walking person | Easy access |
| Amber, with "?" | Cannot tell |
| Slate, with a person on a rope | Hard access |

The dots are in every row of the list (anchor 1, anchor 2), under *Reaching the anchors* in a line's details, on the selected line's two anchors on the map, and in the legend while one of them is in view.

The mark is read from the terrain alone. The map cannot see paths, fences, private land or trees, nor tell rock from grass: *easy access* means the ground allows a walk. No line is filtered out by it. The exact rules are under [`--access`](command-line.md#results).

### "Why so many?"

A search over a large area can find tens of millions of lines that are nearly the same. With the square rule it keeps one of them per pair of 5 m squares and counts the others. The head of the list then shows both numbers, for example "503 651 lines" and under it "24 480 100 found. *Why so many?*". Each line's *Stands for* says how many found lines it stands for. How the rule picks the line it keeps: [The command line](command-line.md#results).

### Measure

*Measure* is in the bar at the top (on a phone, in the pill). It works in a map opened from the app, or by a share link of the public site.

Pick two points, and the profile between them opens at the bottom, computed from the run's data like the profile of a found line. It shows why there is no line where you expected one: the sag, the anchors, or the terrain in the way.

- The anchors are on the ground. In the profile, set how many metres above it each one is (a mast, a tree).
- The title tells the smallest clearance and whether the line fits.
- The length may be outside the search's limits, up to 6000 pixels of the run's grid (6 km at 1 m).

Esc or *Cancel* stops measuring.

### Compare

*Compare* is in the bar at the top, not on a phone. It draws the lines of other saved runs on the map, each run in its own colour (dashed over trees or buildings), with its search area and a row of the legend. The runs within 20 km come first, the others under *Farther away*.

The other runs are drawn apart from this one: one line per spot, not counted in the levels, in *Best* or in the list, and they cannot be selected. A share link has no other runs.

### Favourites

The star in a spot's head, and the star of each row in the list, opens your folders: the top level, a folder, or *New folder*. For a line that is already a favourite, the same list moves it to another folder or has *Remove from favourites*.

Favourite lines are marked in the list and have a gold halo on the map, and a spot with a favourite shows it as its line. The app keeps them, not the browser. They work in a map opened from the app, on the public site for signed-in users; a map opened by a share link has none.

The *Favourites* page holds the favourite lines of all runs in folders, like a browser's bookmarks; folders and lines can be dragged onto a folder. There you can:

- sort the lines by any of their values, and open a line in its result;
- remove a line with ☆;
- export the chosen folder, with the folders in it, as *GeoJSON* or *CSV* (the columns of the CSV export, with the run's id and name and the favourite's folder).

The limits and rules:

- At most 10000 favourites per user, and 1000 folders, at most 8 deep.
- Deleting a folder deletes the folders and favourite lines in it.
- The app keeps a line's values with the favourite. A favourite goes when you remove it or its run is deleted.
- On the public site a favourite of an example run is listed only while the run is an example.

### Sharing a run

*Share…*, in a search's ⋯ menu and in its result, makes a link that opens the run's map and its credits for anyone who has it.

| A visitor of the link gets | And does not get |
| --- | --- |
| The map, every line's profile, *Measure* and the 3D view of a line | The other runs, favourite lines, downloads |

The site computes these within the link's own limits, shared by all visitors of the link: see the `LINK_…_RATE` rows in [Running a public site](public-site.md#limits-of-the-web-app).

A new link replaces the old one, which stops working, and *Stop sharing* revokes it. The site stores only a hash of the link, so a link is shown once.

### Reporting a problem

On the public site there are three ways:

- GitHub issues, with templates for results, water levels and the interface;
- the site's e-mail;
- *Report a problem*, which opens from the account menu, from a search's ⋯ menu, and from a line's details (*Report this line*: its run and line are sent with it).

A report holds its kind (results, water level, interface, other), the text (at most 4000 characters), the page, the run and line, the window's size and the browser's User-Agent.

### The earlier result page

The result page the app had before this one is one address away: put `?view=today` before the `#` of the page's address. The browser keeps that choice until `?view=b`.

## The 3D view of a line

*3D view*, among a line's actions, opens the line in a page of its own. It is there for signed-in users on the public site and in the local app, and for the visitors of a share link, within the link's limits. *Back to the map* returns to the result.

### What it shows

The view shows the terrain of the run around the line: a patch of at least 1.5 km (the line's length plus 500 m), from the same elevation data and resolution the search used. On it are the webbing, sagging under an athlete as the sag estimator computes it, and the line's length, sag and clearance.

The terrain is drawn with one of four kinds of imagery:

| Imagery | What it is |
| --- | --- |
| *Orthophoto* | The run's orthophoto: from the cache, and the tiles not cached from the service, as the map loads them |
| *Satellite (Esri)* | Esri World Imagery, where a key is set ([below](#satellite-imagery-in-the-local-app)) |
| *Shaded* | The terrain shaded |
| *Edges* | The shaded terrain on light paper (dark grey in the dark theme), with its ridges, cliff edges and outlines as lines: a drawing of the relief |

It is a visual preview: the imagery may be off by metres; check every line on the spot.

The heights are computed for the view and not stored. One view loads about 1 to 1.5 MB at 1 m data on a desktop, and a quarter of that on a phone. The trees and buildings (up to about 0.2 MB) and the places where the other anchor of a line may stand (a few KB) are loaded only when the view asks for them.

Where the site's operator has switched it on, the view also shows the terrain around its patch, as a coarse ring of a few kilometres.

The view needs WebGL 2.

### Moving the line and the athlete

On a desktop you can drag an anchor to move it; nothing is saved. You can also drag the athlete along the line, or let them walk.

A phone gets a simplified view: the view itself, the athlete's slider and the walk, without dragging anchors.

### The three views

| View | The camera | Zoom |
| --- | --- | --- |
| *Orbit* (the default) | Around the line. The only view where anchors are dragged. | |
| *Athlete's eyes* | From the eyes of the person on the webbing, looking along the line, 60° wide: about what the eye takes in when judging distances on the spot | Like binoculars, from about 110° wide to 8 times |
| *Behind the athlete* | A few metres behind and above the person | From 1.5 to 30 m behind |

The last two follow the athlete: the slider and the walk carry the camera, the webbing's sag included.

*Phone motion* turns the view as you turn the phone, where the browser offers it. iOS asks for permission; the readings stay in the browser.

## Satellite imagery in the local app

The maps and the 3D view offer Esri World Imagery only with an API key of [ArcGIS Location Platform](https://location.arcgis.com). The public site has its operator's key. The local app has none of its own, so it shows the layer only with yours. Without a key nothing else changes: the orthophoto of the source and the other background maps stay.

1. Make an account at ArcGIS Location Platform. Leave pay-as-you-go off: the free tiles of a month are then a hard limit, so the layer stops until the next month and nothing is billed.
2. Make an API key credential with the *Basemaps* privilege only.
3. Restrict its referrers to `http://127.0.0.1:8765` and give it a short expiry.
4. Put the key into the environment variable `ESRI_API_KEY`:
   - Windows: `setx ESRI_API_KEY <key>`, then open a new terminal.
   - macOS and Linux: `export ESRI_API_KEY=<key>` in your shell's profile.
5. Start the app. It reads the key when `findaline.py web` starts.

The key goes into the page only, never into a run's files.

By using the satellite imagery you agree to Esri's terms of use for it ([ArcGIS Location Platform's legal terms](https://www.esri.com/content/dam/esrisites/en-us/media/legal/platform/platform-legal.pdf)): it may only be viewed in the map and in the 3D view, not downloaded, stored, copied or passed on.
